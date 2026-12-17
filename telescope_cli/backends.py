"""Two interchangeable backends: the running service's HTTP API, or the local archive.

The local backend never opens ``telegram.session`` while a TeleScope service is
reachable, because both processes would then drive the same Telegram session.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = ROOT / "data"
PROBE_PORTS = range(8000, 8011)
POLL_INTERVAL = 0.5

EXIT_ERROR = 1
EXIT_SERVICE = 3
EXIT_NOT_FOUND = 4


class CliError(RuntimeError):
    def __init__(self, message: str, code: int = EXIT_ERROR):
        super().__init__(message)
        self.code = code


def _probe(url: str, timeout: float = 0.6) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{url.rstrip('/')}/api/status", timeout=timeout) as response:
            if response.status != 200:
                return False
            payload = json.loads(response.read().decode("utf-8"))
            return isinstance(payload, dict) and "configured" in payload
    except (OSError, urllib.error.URLError, ValueError):
        return False


def find_service(explicit_url: str | None = None) -> str | None:
    """Return the base URL of a running TeleScope service, if any."""

    if explicit_url:
        return explicit_url.rstrip("/") if _probe(explicit_url, timeout=3) else None
    for port in PROBE_PORTS:
        url = f"http://127.0.0.1:{port}"
        if _probe(url):
            return url
    return None


def normalize_tags(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    return str(value or "").split()


def match_channel(reference: str | int, *sources: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Client-side mirror of ``Storage.resolve_channel`` over listed sources."""

    raw = str(reference).strip()
    username = raw[1:] if raw.startswith("@") else raw
    for prefix in ("https://t.me/", "http://t.me/", "t.me/"):
        if username.casefold().startswith(prefix):
            username = username[len(prefix):].split("/", 1)[0]
    numeric = int(raw) if re.fullmatch(r"-?\d+", raw) else None
    if numeric is not None and str(numeric).startswith("-100"):
        numeric = int(str(numeric)[4:])
    for index, items in enumerate(sources):
        for test in (
            lambda item: numeric is not None and int(item["id"]) == abs(numeric),
            lambda item: bool(username) and str(item.get("username") or "").casefold() == username.casefold(),
            lambda item: str(item.get("title") or "") == raw,
        ):
            for item in items:
                if test(item):
                    return {**item, "indexed": index == 0}
    return None


# --------------------------------------------------------------------------- HTTP


class ApiBackend:
    name = "api"

    def __init__(self, url: str, client: Any = None):
        import httpx

        self.url = url.rstrip("/")
        # trust_env=False: never route localhost calls through a system proxy.
        self.client = client or httpx.Client(base_url=self.url, timeout=httpx.Timeout(120.0, connect=5.0), trust_env=False)

    def close(self) -> None:
        self.client.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        import httpx

        try:
            response = self.client.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise CliError(f"TeleScope service at {self.url} did not answer {method} {path}: {type(error).__name__}", EXIT_SERVICE) from error
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail")
            except ValueError:
                detail = response.text[:200]
            if response.status_code in (404, 405) and detail in ("Not Found", "Method Not Allowed"):
                raise RouteMissing(path)
            code = EXIT_NOT_FOUND if response.status_code == 404 else EXIT_ERROR
            raise CliError(f"{method} {path} failed with HTTP {response.status_code}: {detail}", code)
        return response.json() if response.content else None

    def status(self) -> dict[str, Any]:
        status = self._request("GET", "/api/status")
        jobs = self._request("GET", "/api/sync")
        return {"backend": self.name, "url": self.url, **status, "active_sync": _sync_summary(jobs.get("active"))}

    def dialogs(self, scan: bool = False) -> list[dict[str, Any]]:
        if scan:
            return self._request("POST", "/api/channels/scan", timeout=180).get("items", [])
        return self._request("GET", "/api/dialogs")

    def channels(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/channels")

    def resolve_channel(self, reference: str | int, *, scanned_only: bool = False) -> dict[str, Any]:
        found = match_channel(reference, [] if scanned_only else self.channels(), self.dialogs())
        if found is None:
            raise CliError(f"Source not found: {reference} (run `ts dialogs` or `ts channels`)", EXIT_NOT_FOUND)
        return found

    def search(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/search", json=payload)

    def tags(self) -> dict[str, Any]:
        return self._request("GET", "/api/tags")

    def messages(self, reference: str, **options: Any) -> dict[str, Any]:
        channel = self.resolve_channel(reference)
        params: dict[str, Any] = {key: value for key, value in (
            ("since_id", options.get("since_id")), ("until_id", options.get("until_id")),
            ("limit", options.get("limit")), ("newest_first", str(bool(options.get("newest_first"))).lower()),
        ) if value}
        if options.get("media_types"):
            params["media"] = ",".join(options["media_types"])
        try:
            return self._request("GET", f"/api/channels/{channel['id']}/messages", params=params)
        except RouteMissing:
            # Older running service: read the same archive read-only (WAL allows it).
            local = LocalBackend(DEFAULT_DATA_DIR)
            result = local.messages(str(channel["id"]), **options)
            result["backend_note"] = "service predates /api/channels/{id}/messages; read data/telescope.db read-only"
            return result

    def sync(self, references: list[str], limit: int | None, incremental: bool) -> dict[str, Any]:
        if incremental and not references:
            return self._request("POST", "/api/sync/incremental")
        ids = [int(self.resolve_channel(ref, scanned_only=not incremental)["id"]) for ref in references]
        body = {"channel_ids": ids, "limit_per_channel": limit, "mode": "incremental" if incremental else "full"}
        return self._request("POST", "/api/sync", json=body)

    def sync_status(self, job_id: str | None) -> dict[str, Any]:
        if job_id:
            return self._request("GET", f"/api/sync/{job_id}")
        return self._request("GET", "/api/sync")

    def wait_sync(self, job_id: str, on_progress: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        while True:
            snapshot = self.sync_status(job_id)
            on_progress(snapshot)
            if snapshot.get("state") in {"completed", "failed"}:
                return snapshot
            time.sleep(POLL_INTERVAL)

    def download(self, reference: str, telegram_ids: list[int], out_dir: str, *, include_album: bool,
                 media_types: list[str], on_progress: Callable[[dict[str, Any]], None],
                 connections: int = 8, parallel_files: int = 1) -> dict[str, Any]:
        channel = self.resolve_channel(reference)
        body = {
            "channel": str(channel["id"]), "telegram_ids": telegram_ids, "out_dir": out_dir,
            "include_album": include_album, "media_types": media_types,
            "connections": connections, "parallel_files": parallel_files,
        }
        try:
            job = self._request("POST", "/api/media/download", json=body)
        except RouteMissing as error:
            raise CliError(
                f"The TeleScope service running at {self.url} was started before the media download API existed. "
                "Restart the service (sync jobs resume automatically) to enable `ts download`. "
                "The CLI will not open telegram.session itself while the service holds it.",
                EXIT_SERVICE,
            ) from error
        while job.get("state") not in {"completed", "failed"}:
            on_progress(job)
            time.sleep(POLL_INTERVAL)
            job = self._request("GET", f"/api/media/download/{job['job_id']}")
        on_progress(job)
        return job


class RouteMissing(CliError):
    def __init__(self, path: str):
        super().__init__(f"The running TeleScope service has no route for {path}; restart it to load the new API.", EXIT_SERVICE)


def _sync_summary(job: dict[str, Any] | None) -> dict[str, Any] | None:
    if not job:
        return None
    return {key: job.get(key) for key in ("job_id", "state", "mode", "channels_total", "channels_completed", "messages_processed", "current")}


# --------------------------------------------------------------------------- local


def _merged_config(raw: dict[str, Any]) -> dict[str, Any]:
    nested = raw.get("telegram")
    return {**raw, **nested} if isinstance(nested, dict) else raw


def default_telegram_factory(data_dir: Path) -> Any:
    from telescope_core.gateways import RealTelegramGateway

    return RealTelegramGateway(data_dir)


# Tests replace this with a fake gateway factory.
TELEGRAM_FACTORY: Callable[[Path], Any] = default_telegram_factory


class LocalBackend:
    """Read the archive directly; open Telegram only when no service is running."""

    name = "local"

    def __init__(self, data_dir: str | Path, service_url_check: Callable[[], str | None] | None = None):
        from telescope_core.storage import ReadOnlyStorage

        self.data_dir = Path(data_dir).expanduser().resolve()
        self.ro = ReadOnlyStorage(self.data_dir)
        self._service_url_check = service_url_check or find_service

    def close(self) -> None:
        return None

    def _require_archive(self) -> None:
        if not self.ro.db_path.is_file():
            raise CliError(f"No TeleScope archive at {self.ro.db_path}", EXIT_NOT_FOUND)

    def _guard_session(self) -> None:
        running = self._service_url_check()
        if running:
            raise CliError(
                f"A TeleScope service is running at {running}; it owns telegram.session. "
                "Use the API backend (default `--backend auto`) instead of opening the session twice.",
                EXIT_SERVICE,
            )

    def config(self) -> dict[str, Any]:
        path = self.data_dir / "config.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except (OSError, ValueError):
            value = {}
        return _merged_config(value if isinstance(value, dict) else {})

    def status(self) -> dict[str, Any]:
        config = self.config()
        session = self.data_dir / "telegram.session"
        result: dict[str, Any] = {
            "backend": self.name, "data_dir": str(self.data_dir),
            "configured": bool(config.get("api_id") and config.get("api_hash")),
            "session_saved": session.is_file() and session.stat().st_size > 0,
            "archive": self.ro.db_path.is_file(),
        }
        if result["archive"]:
            channels = self.ro.channels()
            result["channels"] = len(channels)
            result["messages"] = sum(int(item.get("message_count") or 0) for item in channels)
            jobs = [job.snapshot() for job in self.ro.list_sync_jobs(limit=50)]
            active = next((job for job in jobs if job["state"] in {"running", "queued"}), None)
            result["active_sync"] = _sync_summary(active)
        return result

    def dialogs(self, scan: bool = False) -> list[dict[str, Any]]:
        if scan:
            self._guard_session()
            return self._with_service(lambda service: service.scan_channels())["items"]
        self._require_archive()
        return self.ro.scanned_dialogs()

    def channels(self) -> list[dict[str, Any]]:
        self._require_archive()
        return self.ro.channels()

    def resolve_channel(self, reference: str | int, *, scanned_only: bool = False) -> dict[str, Any]:
        self._require_archive()
        if scanned_only:
            found = match_channel(reference, [], self.ro.scanned_dialogs())
        else:
            found = self.ro.resolve_channel(reference)
        if found is None:
            raise CliError(f"Source not found: {reference} (run `ts dialogs` or `ts channels`)", EXIT_NOT_FOUND)
        return found

    def search(self, payload: dict[str, Any]) -> dict[str, Any]:
        from telescope_core.models import SearchIn

        self._require_archive()
        raw = self.config().get("ad_filters", {})
        keywords = [str(item) for item in (raw.get("keywords", []) if isinstance(raw, dict) else []) if str(item).strip()]
        return self.ro.search(SearchIn.model_validate(payload), ad_keywords=keywords)

    def tags(self) -> dict[str, Any]:
        self._require_archive()
        return self.ro.tag_dictionary()

    def messages(self, reference: str, **options: Any) -> dict[str, Any]:
        channel = self.resolve_channel(reference)
        if not channel.get("indexed"):
            raise CliError(f"Source {reference} has been scanned but not synced yet.", EXIT_NOT_FOUND)
        items = self.ro.export_messages(
            int(channel["id"]), since_id=options.get("since_id") or 0, until_id=options.get("until_id") or 0,
            media_types=options.get("media_types") or None, limit=options.get("limit"),
            newest_first=bool(options.get("newest_first")),
        )
        return {"channel": channel, "items": items, "count": len(items)}

    def sync_status(self, job_id: str | None) -> dict[str, Any]:
        self._require_archive()
        if job_id:
            job = self.ro.load_sync_job(job_id)
            if job is None:
                raise CliError(f"Sync job not found: {job_id}", EXIT_NOT_FOUND)
            return job.snapshot()
        jobs = [job.snapshot() for job in self.ro.list_sync_jobs()]
        return {"items": jobs, "active": next((job for job in jobs if job["state"] == "running"), None)}

    # -- commands that open Telegram -------------------------------------------------

    def _with_service(self, action: Callable[[Any], Any]) -> Any:
        from telescope_core.services import TeleScopeService
        from telescope_core.storage import Storage

        async def run() -> Any:
            service = TeleScopeService(Storage(self.data_dir), telegram_gateway=TELEGRAM_FACTORY(self.data_dir), ai_gateway=_NoAI())
            service.store.initialize()
            try:
                return await action(service)
            finally:
                close = getattr(service.telegram, "close", None)
                if close:
                    await close()

        return _run(run())

    def sync(self, references: list[str], limit: int | None, incremental: bool,
             on_progress: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        from telescope_core.models import SyncIn, SyncJob

        self._guard_session()
        if incremental and not references:
            from telescope_core.storage import Storage

            ids = Storage(self.data_dir).auto_update_channel_ids()
            if not ids:
                return {"state": "completed", "channels_total": 0, "channels_completed": 0, "messages_processed": 0, "mode": "incremental"}
            limit = 10000
        else:
            ids = [int(self.resolve_channel(ref, scanned_only=not incremental)["id"]) for ref in references]

        async def action(service: Any) -> dict[str, Any]:
            payload = SyncIn(channel_ids=ids, limit_per_channel=limit, mode="incremental" if incremental else "full")
            job = SyncJob(
                job_id=uuid4().hex, channel_ids=list(dict.fromkeys(ids)), limit_per_channel=payload.limit_per_channel,
                mode=payload.mode, channels_total=len(set(ids)), fingerprint=service._fingerprint(payload),
            )
            service.store.save_sync_job(job)
            runner = asyncio.create_task(service._run_sync(job.job_id))
            while not runner.done():
                if on_progress:
                    snapshot = service.store.load_sync_job(job.job_id)
                    if snapshot:
                        on_progress(snapshot.snapshot())
                await asyncio.sleep(POLL_INTERVAL)
            await runner
            return service.store.load_sync_job(job.job_id).snapshot()

        return self._with_service(action)

    def download(self, reference: str, telegram_ids: list[int], out_dir: str, *, include_album: bool,
                 media_types: list[str], on_progress: Callable[[dict[str, Any]], None],
                 connections: int = 8, parallel_files: int = 1) -> dict[str, Any]:
        from telescope_core.media import DownloadJob, run_download

        self._guard_session()
        channel = self.resolve_channel(reference)
        target = Path(out_dir).expanduser().resolve()
        job = DownloadJob(
            job_id=uuid4().hex, channel_id=int(channel["id"]), channel_title=str(channel.get("title") or channel["id"]),
            channel_username=channel.get("username"), requested_ids=list(dict.fromkeys(telegram_ids)), out_dir=str(target),
        )
        gateway = TELEGRAM_FACTORY(self.data_dir)

        async def run() -> dict[str, Any]:
            try:
                await run_download(
                    job, gateway, self.config(), include_album=include_album, media_types=media_types,
                    message_rows=self.ro.message_rows, on_progress=on_progress,
                    connections=connections, parallel_files=parallel_files,
                )
            finally:
                close = getattr(gateway, "close", None)
                if close:
                    await close()
            return job.snapshot()

        try:
            return _run(run())
        except CliError:
            raise
        except Exception as error:
            raise CliError(f"Download failed: {error}") from error


class _NoAI:
    async def close(self) -> None:
        return None


def _run(coroutine: Any) -> Any:
    if os.name == "nt":
        # Telethon + python-socks work on the default Proactor loop; keep it.
        pass
    return asyncio.run(coroutine)


def select_backend(mode: str, url: str | None, data_dir: str | None) -> Any:
    """``auto``: use a running service if found, else the local archive."""

    local_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
    # A different archive has its own telegram.session, so a running service
    # (which always serves ./data) does not conflict with it.
    custom = bool(data_dir) and local_dir.resolve() != DEFAULT_DATA_DIR.resolve()
    if mode == "local" or (mode == "auto" and custom and not url):
        return LocalBackend(local_dir, service_url_check=(lambda: None) if custom else None)
    found = find_service(url)
    if found:
        return ApiBackend(found)
    if mode == "api" or url:
        raise CliError(f"No TeleScope service answered at {url or 'ports 8000-8010'}.", EXIT_SERVICE)
    return LocalBackend(local_dir)
