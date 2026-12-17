"""Explicit, user-requested media downloads shared by the service and the CLI.

TeleScope never downloads media during sync. This module only runs when a
caller names concrete Telegram message IDs and a target directory. The Telegram
boundary is injected: a gateway must provide

* ``resolve_media(config, channel_id, telegram_ids, include_album)`` returning a
  list of descriptor dicts (see ``MediaItem``) plus ``missing`` IDs, and
* ``download_media_item(config, item, path, progress)`` writing one file.
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from .storage import extract_tags, telegram_permalink


ProgressCallback = Callable[[dict[str, Any]], Any]

_SLUG_STRIP = re.compile(r"[^A-Za-z0-9._-]+")
_EXT_RE = re.compile(r"^[A-Za-z0-9]{1,10}$")
_MIME_EXTENSIONS = {
    "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/aac": "aac",
    "audio/ogg": "ogg", "audio/opus": "opus", "audio/flac": "flac", "audio/x-flac": "flac",
    "audio/wav": "wav", "audio/x-wav": "wav", "audio/webm": "weba",
    "video/mp4": "mp4", "video/quicktime": "mov", "video/x-matroska": "mkv", "video/webm": "webm",
    "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif",
    "application/zip": "zip", "application/x-rar-compressed": "rar", "application/vnd.rar": "rar",
    "application/x-7z-compressed": "7z", "application/pdf": "pdf",
}
_DEFAULT_EXTENSIONS = {"image": "jpg", "video": "mp4", "audio": "mp3", "document": "bin"}


def ascii_slug(value: str, *, limit: int = 60) -> str:
    """Reduce any file stem to a short ASCII-only token (may be empty)."""

    normalized = unicodedata.normalize("NFKD", str(value or ""))
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = _SLUG_STRIP.sub("-", ascii_text).strip("-._")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug[:limit].strip("-._")


def media_extension(original_name: str | None, mime_type: str | None, media_type: str, fallback: str | None = None) -> str:
    """Pick a lowercase ASCII extension from the name, MIME type or media kind."""

    if original_name:
        suffix = Path(original_name).suffix.lstrip(".")
        if _EXT_RE.match(suffix or ""):
            return suffix.lower()
    if fallback:
        clean = fallback.lstrip(".")
        if _EXT_RE.match(clean):
            return clean.lower()
    mime = (mime_type or "").split(";")[0].strip().lower()
    if mime in _MIME_EXTENSIONS:
        return _MIME_EXTENSIONS[mime]
    guessed = mimetypes.guess_extension(mime) if mime else None
    if guessed and _EXT_RE.match(guessed.lstrip(".")):
        return guessed.lstrip(".").lower()
    return _DEFAULT_EXTENSIONS.get(media_type, "bin")


def channel_prefix(username: str | None, channel_id: int) -> str:
    slug = ascii_slug(username or "", limit=40)
    return slug or f"c{abs(int(channel_id))}"


def media_file_name(
    username: str | None, channel_id: int, telegram_id: int, original_name: str | None,
    mime_type: str | None, media_type: str, *, index: int = 0, ext: str | None = None,
) -> str:
    """``<channel>_<telegram_id>[-<n>]_<slug>.<ext>`` using ASCII only."""

    stem = Path(original_name).stem if original_name else ""
    slug = ascii_slug(stem) or media_type or "media"
    extension = media_extension(original_name, mime_type, media_type, ext)
    number = f"{int(telegram_id)}" if not index else f"{int(telegram_id)}-{index + 1}"
    return f"{channel_prefix(username, channel_id)}_{number}_{slug}.{extension}"


@dataclass
class MediaItem:
    """One downloadable file attached to one Telegram message."""

    channel_id: int
    telegram_id: int
    media_type: str
    index: int = 0
    file_name: str | None = None
    mime_type: str | None = None
    ext: str | None = None
    size: int | None = None
    grouped_id: str | None = None
    text: str = ""
    sent_at: str | None = None
    handle: Any = None

    @classmethod
    def from_value(cls, value: Any, channel_id: int) -> "MediaItem":
        if isinstance(value, MediaItem):
            return value
        data = dict(value)
        size = data.get("size")
        return cls(
            channel_id=int(data.get("channel_id") or channel_id),
            telegram_id=int(data["telegram_id"]),
            media_type=str(data.get("media_type") or "document"),
            index=int(data.get("index") or 0),
            file_name=data.get("file_name") or None,
            mime_type=data.get("mime_type") or None,
            ext=data.get("ext") or None,
            size=int(size) if size not in (None, "") else None,
            grouped_id=str(data["grouped_id"]) if data.get("grouped_id") else None,
            text=str(data.get("text") or ""),
            sent_at=str(data["sent_at"]) if data.get("sent_at") else None,
            handle=data.get("handle"),
        )


@dataclass
class DownloadJob:
    """In-memory progress of one explicit download request."""

    job_id: str
    channel_id: int
    channel_title: str
    channel_username: str | None
    requested_ids: list[int]
    out_dir: str
    state: str = "queued"
    files_total: int = 0
    files_done: int = 0
    bytes_total: int = 0
    bytes_done: int = 0
    current: dict[str, Any] | None = None
    results: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def touch(self) -> None:
        self.updated_at = datetime.now(timezone.utc).isoformat()

    def snapshot(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "state": self.state,
            "channel_id": self.channel_id,
            "channel_title": self.channel_title,
            "channel_username": self.channel_username,
            "requested_ids": list(self.requested_ids),
            "out_dir": self.out_dir,
            "files_total": self.files_total,
            "files_done": self.files_done,
            "bytes_total": self.bytes_total,
            "bytes_done": self.bytes_done,
            "current": dict(self.current) if self.current else None,
            "results": [dict(item) for item in self.results],
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


async def _maybe_await(value: Any) -> Any:
    if hasattr(value, "__await__"):
        return await value
    return value


def _sidecar(item: MediaItem, job: DownloadJob, path: Path, row: dict[str, Any] | None, album_text: str) -> dict[str, Any]:
    text = (row or {}).get("text") or item.text or ""
    album = (row or {}).get("album_text") or album_text or ""
    tags_raw = (row or {}).get("tags")
    tags = str(tags_raw).split() if tags_raw else extract_tags(text or album)
    permalink = (row or {}).get("permalink") or telegram_permalink(job.channel_username, job.channel_id, item.telegram_id)
    return {
        "channel_id": job.channel_id,
        "channel_title": job.channel_title,
        "channel_username": job.channel_username,
        "telegram_id": item.telegram_id,
        "grouped_id": item.grouped_id or (row or {}).get("grouped_id"),
        "sent_at": (row or {}).get("sent_at") or item.sent_at,
        "media_type": item.media_type,
        "text": text,
        "album_text": album,
        "tags": tags,
        "permalink": permalink,
        "original_file_name": item.file_name,
        "mime_type": item.mime_type,
        "size": item.size,
        "file": path.name,
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
    }


def _write_json(path: Path, value: dict[str, Any]) -> None:
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


async def run_download(
    job: DownloadJob,
    gateway: Any,
    config: dict[str, Any],
    *,
    include_album: bool = True,
    media_types: list[str] | None = None,
    message_rows: Callable[[int, list[int]], dict[int, dict[str, Any]]] | None = None,
    on_progress: ProgressCallback | None = None,
    call: Callable[..., Awaitable[Any]] | None = None,
) -> DownloadJob:
    """Resolve and download every requested file; updates ``job`` in place."""

    async def invoke(method: Callable[..., Any], *args: Any) -> Any:
        if call is not None:
            return await call(method, config, *args)
        return await _maybe_await(method(config, *args))

    async def report() -> None:
        job.touch()
        if on_progress is not None:
            await _maybe_await(on_progress(job.snapshot()))

    resolve = getattr(gateway, "resolve_media", None)
    fetch = getattr(gateway, "download_media_item", None)
    if resolve is None or fetch is None:
        raise RuntimeError("The Telegram gateway cannot download media.")

    out_dir = Path(job.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    job.state = "running"
    await report()

    resolved = await invoke(resolve, job.channel_id, list(job.requested_ids), include_album)
    if isinstance(resolved, dict):
        raw_items, missing = resolved.get("items", []), resolved.get("missing", [])
        no_media = resolved.get("no_media", [])
    else:
        raw_items, missing, no_media = resolved or [], [], []
    items = [MediaItem.from_value(value, job.channel_id) for value in raw_items]
    wanted = {value for value in (media_types or []) if value}
    skipped_by_type = [item for item in items if wanted and item.media_type not in wanted]
    items = [item for item in items if not wanted or item.media_type in wanted]
    items.sort(key=lambda item: (item.telegram_id, item.index))

    rows = message_rows(job.channel_id, sorted({item.telegram_id for item in items})) if message_rows else {}
    album_captions: dict[str, str] = {}
    for item in items:
        if item.grouped_id and item.text and item.grouped_id not in album_captions:
            album_captions[item.grouped_id] = item.text

    for telegram_id in missing:
        job.results.append({"telegram_id": int(telegram_id), "state": "not_found", "file": None, "size": None, "error": None})
    for telegram_id in no_media:
        job.results.append({"telegram_id": int(telegram_id), "state": "no_media", "file": None, "size": None, "error": None})
    for item in skipped_by_type:
        job.results.append({
            "telegram_id": item.telegram_id, "index": item.index, "state": "filtered", "media_type": item.media_type,
            "file": None, "size": item.size, "error": None,
        })

    job.files_total = len(items)
    job.bytes_total = sum(item.size or 0 for item in items)
    await report()

    completed_bytes = 0
    for item in items:
        name = media_file_name(
            job.channel_username, job.channel_id, item.telegram_id, item.file_name, item.mime_type,
            item.media_type, index=item.index, ext=item.ext,
        )
        path = out_dir / name
        result: dict[str, Any] = {
            "telegram_id": item.telegram_id, "index": item.index, "media_type": item.media_type,
            "grouped_id": item.grouped_id, "file": str(path), "sidecar": str(path.with_suffix(path.suffix + ".json")),
            "size": item.size, "state": "running", "error": None,
        }
        job.current = {"telegram_id": item.telegram_id, "file": name, "received": 0, "total": item.size}
        await report()
        try:
            existing = path.stat().st_size if path.is_file() else None
            if existing is not None and (item.size is None and existing > 0 or existing == item.size):
                result["state"] = "skipped"
                result["size"] = existing
            else:
                partial = path.with_name(path.name + ".part")

                async def progress(received: int, total: int | None = None, *, _item: MediaItem = item) -> None:
                    job.current = {"telegram_id": _item.telegram_id, "file": name, "received": int(received), "total": total or _item.size}
                    job.bytes_done = completed_bytes + int(received)
                    await report()

                await invoke(fetch, item, str(partial), progress)
                if not partial.is_file():
                    raise RuntimeError("The Telegram download produced no file.")
                os.replace(partial, path)
                result["state"] = "downloaded"
                result["size"] = path.stat().st_size
            sidecar_path = Path(result["sidecar"])
            _write_json(sidecar_path, _sidecar(item, job, path, rows.get(item.telegram_id), album_captions.get(item.grouped_id or "", "")))
        except Exception as error:  # one failed file must not stop the rest
            result["state"] = "failed"
            result["error"] = str(error) or type(error).__name__
            with_part = path.with_name(path.name + ".part")
            if with_part.exists():
                try:
                    with_part.unlink()
                except OSError:
                    pass
        completed_bytes += int(result.get("size") or item.size or 0)
        job.bytes_done = completed_bytes
        job.files_done += 1
        job.results.append(result)
        await report()

    job.current = None
    failed = [item for item in job.results if item["state"] == "failed"]
    job.state = "failed" if failed and len(failed) == len(items) else "completed"
    if failed:
        job.error = f"{len(failed)} file(s) failed; see the per-file results."
    await report()
    return job
