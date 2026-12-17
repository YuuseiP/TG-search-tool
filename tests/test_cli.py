"""CLI, media download and new read-only API tests.

Every test uses a temporary archive, injected fake Telegram gateways and either
the in-memory ASGI transport or a uvicorn instance on a free ephemeral port.
Nothing reads ./data, opens a real Telegram session or leaves the machine.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import socket
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

import httpx

from telescope_cli import backends
from telescope_cli.main import main
from telescope_core.api import create_app
from telescope_core.media import ascii_slug, media_extension, media_file_name
from telescope_core.storage import Storage


TEST_TMP_ROOT = Path("D:/tmp")
TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)

DIALOGS = [
    {"id": 201, "title": "Voice room", "username": "voice_room", "kind": "channel"},
    {"id": 202, "title": "囁き部屋", "username": None, "kind": "group"},
]
MESSAGES = {
    201: [
        {"telegram_id": 10, "sent_at": "2026-08-01T00:00:00+00:00", "text": "ささやき #asmr #whisper", "media_type": "audio"},
        {"telegram_id": 11, "sent_at": "2026-08-01T01:00:00+00:00", "text": "album caption #asmr", "media_type": "audio",
         "grouped_id": "g1", "album_text": "album caption #asmr"},
        {"telegram_id": 12, "sent_at": "2026-08-01T01:00:01+00:00", "text": "", "media_type": "audio",
         "grouped_id": "g1", "album_text": "album caption #asmr"},
        {"telegram_id": 13, "sent_at": "2026-08-01T02:00:00+00:00", "text": "plain text only", "media_type": "text"},
        {"telegram_id": 14, "sent_at": "2026-08-01T03:00:00+00:00", "text": "cover picture #art", "media_type": "image"},
    ],
    202: [
        {"telegram_id": 1, "sent_at": "2026-08-02T00:00:00+00:00", "text": "group voice #asmr", "media_type": "audio"},
    ],
}
MEDIA = {
    (201, 10): [{"media_type": "audio", "file_name": "囁き 第1話.mp3", "mime_type": "audio/mpeg", "size": 100}],
    (201, 11): [{"media_type": "audio", "file_name": "part one.m4a", "mime_type": "audio/mp4", "size": 50}],
    (201, 12): [{"media_type": "audio", "file_name": None, "mime_type": "audio/ogg", "size": 60}],
    (201, 14): [{"media_type": "image", "file_name": None, "mime_type": "image/jpeg", "size": 30}],
    (202, 1): [{"media_type": "audio", "file_name": "voice.ogg", "mime_type": "audio/ogg", "size": 40}],
}


class FakeGateway:
    """Fake Telegram boundary: scanning, history and the two media methods."""

    def __init__(self) -> None:
        self.download_calls: list[tuple[int, int]] = []
        self.fail_ids: set[int] = set()
        self.closed = False

    def local_status(self, config: dict[str, Any]) -> dict[str, Any]:
        return {"configured": True, "authorized": True, "session_saved": True}

    async def status(self, config: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"configured": True, "authorized": True, "session_saved": True}

    async def scan_dialogs(self, config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        return [dict(item) for item in DIALOGS]

    async def iter_messages(self, dialog: Any, limit: int | None = None, min_id: int = 0, max_id: int = 0):
        rows = [dict(item) for item in MESSAGES.get(int(dialog["id"]), []) if item["telegram_id"] > min_id]
        if max_id:
            rows = [item for item in rows if item["telegram_id"] < max_id]
        rows.sort(key=lambda item: -item["telegram_id"])
        for item in rows if limit is None else rows[:limit]:
            yield item

    async def resolve_media(self, config: dict[str, Any], channel_id: int, telegram_ids: list[int], include_album: bool = True) -> dict[str, Any]:
        rows = {item["telegram_id"]: item for item in MESSAGES.get(int(channel_id), [])}
        wanted = [int(value) for value in telegram_ids]
        missing = [value for value in wanted if value not in rows]
        selected = {value for value in wanted if value in rows}
        if include_album:
            groups = {rows[value].get("grouped_id") for value in selected} - {None}
            selected |= {tid for tid, row in rows.items() if row.get("grouped_id") in groups}
        items, no_media = [], []
        for telegram_id in sorted(selected):
            files = MEDIA.get((int(channel_id), telegram_id), [])
            if not files and telegram_id in wanted:
                no_media.append(telegram_id)
            for index, media in enumerate(files):
                row = rows[telegram_id]
                items.append({
                    "channel_id": int(channel_id), "telegram_id": telegram_id, "index": index,
                    "grouped_id": row.get("grouped_id"), "text": row["text"], "sent_at": row["sent_at"],
                    "handle": (int(channel_id), telegram_id, index), **media,
                })
        return {"items": items, "missing": missing, "no_media": no_media}

    async def download_media_item(self, config: dict[str, Any], item: Any, path: str, progress: Any = None) -> str:
        channel_id, telegram_id, _ = item.handle
        self.download_calls.append((channel_id, telegram_id))
        if telegram_id in self.fail_ids:
            raise RuntimeError("fixture download failure")
        payload = bytes([telegram_id % 256]) * int(item.size or 1)
        with open(path, "wb") as stream:
            half = len(payload) // 2
            stream.write(payload[:half])
            if progress:
                result = progress(half, len(payload))
                if asyncio.iscoroutine(result):
                    await result
            stream.write(payload[half:])
        return path

    async def close(self) -> None:
        self.closed = True


def seed_archive(root: Path, *, synced: tuple[int, ...] = (201, 202)) -> None:
    store = Storage(root)
    store.initialize()
    store.save_scanned_dialogs(DIALOGS)
    for dialog in DIALOGS:
        if dialog["id"] in synced:
            store.upsert_messages(dialog, MESSAGES[dialog["id"]])
    store.save_config({"api_id": 1, "api_hash": "fixture", "phone": "+000", "proxy_type": "socks5", "proxy_host": "127.0.0.1", "proxy_port": 7890})


def run_cli(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class MediaNamingTests(unittest.TestCase):
    def test_slug_is_ascii_only_and_falls_back_for_non_latin_names(self) -> None:
        self.assertEqual(ascii_slug("Café Ünïcode 01"), "Cafe-Unicode-01")
        self.assertEqual(ascii_slug("囁き 第1話"), "1")
        self.assertEqual(ascii_slug("すべて日本語"), "")
        name = media_file_name("voice_room", 201, 10, "すべて日本語.MP3", "audio/mpeg", "audio")
        self.assertEqual(name, "voice_room_10_audio.mp3")
        self.assertTrue(name.isascii())

    def test_name_uses_channel_id_without_username_and_numbers_extra_files(self) -> None:
        self.assertEqual(media_file_name(None, 202, 1, "voice.ogg", None, "audio"), "c202_1_voice.ogg")
        self.assertEqual(media_file_name("chan", 5, 7, None, "image/jpeg", "image", index=1), "chan_7-2_image.jpg")

    def test_extension_prefers_name_then_telegram_hint_then_mime(self) -> None:
        self.assertEqual(media_extension("a.FLAC", "audio/mpeg", "audio"), "flac")
        self.assertEqual(media_extension(None, "audio/mpeg", "audio", ".oga"), "oga")
        self.assertEqual(media_extension(None, "audio/mp4", "audio"), "m4a")
        self.assertEqual(media_extension(None, None, "video"), "mp4")


class LocalBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = TemporaryDirectory(prefix="telescope-cli-", dir=TEST_TMP_ROOT)
        self.root = Path(self.temp.name) / "data"
        seed_archive(self.root, synced=(201,))
        self.gateway = FakeGateway()
        self.factory = patch.object(backends, "TELEGRAM_FACTORY", lambda _: self.gateway)
        self.factory.start()
        self.base = ["--backend", "local", "--data-dir", str(self.root), "--quiet"]

    def tearDown(self) -> None:
        self.factory.stop()
        self.temp.cleanup()

    def cli(self, *argv: str) -> tuple[int, Any, str]:
        code, out, err = run_cli(*argv[:1], *self.base, *argv[1:])
        try:
            data = json.loads(out) if out.strip().startswith(("{", "[")) else out
        except ValueError:
            data = out
        return code, data, err

    def test_read_only_commands_do_not_modify_the_archive(self) -> None:
        before = digest(self.root / "telescope.db")
        code, status, _ = self.cli("status")
        self.assertEqual(code, 0)
        self.assertEqual((status["backend"], status["channels"], status["messages"]), ("local", 1, 5))
        code, dialogs, _ = self.cli("dialogs", "--filter", "voice")
        self.assertEqual([item["id"] for item in dialogs], [201])
        code, channels, _ = self.cli("channels")
        self.assertEqual(channels[0]["message_count"], 5)
        self.assertIs(channels[0]["full_history_synced"], False)
        code, tags, _ = self.cli("tags")
        self.assertEqual(tags["items"][0], {"tag": "#asmr", "count": 2})
        code, _, _ = self.cli("sync-status")
        self.assertEqual(code, 0)
        self.assertEqual(before, digest(self.root / "telescope.db"))
        self.assertFalse((self.root / "telescope.db-journal").exists())

    def test_search_resolves_channels_and_projects_fields(self) -> None:
        code, data, err = self.cli("search", "caption", "--channel", "@voice_room", "--media", "audio", "--fields", "telegram_id,tags")
        self.assertEqual(code, 0, err)
        # Albums collapse to one representative row, as in the UI.
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"], [{"telegram_id": 11, "tags": ["#asmr"]}])
        code, data, _ = self.cli("search", "--tag", "#art", "--fields", "all")
        self.assertEqual([item["telegram_id"] for item in data["items"]], [14])
        self.assertIn("ad_fingerprint", data["items"][0])

    def test_search_pages_past_two_hundred_rows(self) -> None:
        store = Storage(self.root)
        many = [{"telegram_id": 1000 + index, "sent_at": f"2026-09-01T00:{index // 60:02d}:{index % 60:02d}+00:00", "text": f"bulk {index}"}
                for index in range(230)]
        store.upsert_messages(DIALOGS[0], many)
        code, data, _ = self.cli("search", "bulk", "--limit", "220", "--fields", "telegram_id")
        self.assertEqual(code, 0)
        self.assertEqual((data["total"], data["count"]), (230, 220))
        self.assertEqual(len({item["telegram_id"] for item in data["items"]}), 220)

    def test_messages_export_keeps_album_members_and_filters(self) -> None:
        code, data, _ = self.cli("messages", "201", "--media", "audio", "--since-id", "10")
        self.assertEqual(code, 0)
        self.assertEqual([item["telegram_id"] for item in data["items"]], [11, 12])
        first = data["items"][0]
        self.assertEqual(set(first), {"channel_id", "channel_username", "telegram_id", "sent_at", "media_type", "grouped_id", "tags", "text", "album_text", "permalink"})
        self.assertEqual(first["permalink"], "https://t.me/voice_room/11")
        code, data, _ = self.cli("messages", "Voice room", "--newest-first", "--limit", "1", "--fields", "telegram_id")
        self.assertEqual(data["items"], [{"telegram_id": 14}])

    def test_tabular_formats(self) -> None:
        code, out, _ = run_cli("channels", *self.base, "--format", "tsv")
        lines = out.strip().splitlines()
        self.assertEqual(lines[0].split("\t")[:3], ["id", "username", "title"])
        self.assertEqual(lines[1].split("\t")[:3], ["201", "voice_room", "Voice room"])
        code, out, _ = run_cli("messages", *self.base, "201", "-f", "jsonl", "--fields", "telegram_id")
        self.assertEqual([json.loads(line)["telegram_id"] for line in out.splitlines()], [10, 11, 12, 13, 14])
        code, out, _ = run_cli("--format", "table", "tags", *self.base)
        self.assertIn("#asmr", out)
        self.assertTrue(out.splitlines()[1].startswith("-"))

    def test_errors_go_to_stderr_with_distinct_exit_codes(self) -> None:
        code, out, err = run_cli("messages", *self.base, "@missing")
        self.assertEqual((code, out), (4, ""))
        self.assertIn("ts: error: Source not found", err)
        code, out, err = run_cli("messages", *self.base, "202")
        self.assertEqual(code, 4)
        self.assertIn("not synced", err)
        code, _, err = run_cli("search", *self.base, "--media", "sound")
        self.assertEqual(code, 2)
        code, _, err = run_cli("status", "--backend", "local", "--data-dir", str(Path(self.temp.name) / "absent"))
        self.assertEqual(code, 0)
        code, _, err = run_cli("channels", "--backend", "local", "--data-dir", str(Path(self.temp.name) / "absent"))
        self.assertEqual(code, 4)

    def test_local_sync_opens_telegram_and_waits(self) -> None:
        code, job, err = self.cli("sync", "202", "--all")
        self.assertEqual(code, 0, err)
        self.assertEqual((job["state"], job["mode"], job["channels_completed"]), ("completed", "full", 1))
        code, channels, _ = self.cli("channels")
        synced = {item["id"]: item for item in channels}
        self.assertTrue(synced[202]["full_history_synced"])
        self.assertTrue(self.gateway.closed)
        code, status, _ = self.cli("sync-status", job["job_id"])
        self.assertEqual(status["state"], "completed")
        code, job, _ = self.cli("sync", "--incremental")
        self.assertEqual((code, job["state"]), (0, "completed"))

    def test_local_download_writes_files_sidecars_and_skips_existing(self) -> None:
        out_dir = Path(self.temp.name) / "out"
        code, job, err = self.cli("download", "@voice_room", "10", "11", "13", "99", "--out", str(out_dir))
        self.assertEqual(code, 0, err)
        states = {(row["telegram_id"], row["state"]) for row in job["results"]}
        self.assertEqual(states, {(10, "downloaded"), (11, "downloaded"), (12, "downloaded"), (13, "no_media"), (99, "not_found")})
        names = sorted(path.name for path in out_dir.iterdir())
        self.assertEqual(names, [
            "voice_room_10_1.mp3", "voice_room_10_1.mp3.json", "voice_room_11_part-one.m4a", "voice_room_11_part-one.m4a.json",
            "voice_room_12_audio.ogg", "voice_room_12_audio.ogg.json",
        ])
        self.assertTrue(all(name.isascii() for name in names))
        self.assertEqual((out_dir / "voice_room_10_1.mp3").stat().st_size, 100)
        sidecar = json.loads((out_dir / "voice_room_12_audio.ogg.json").read_text(encoding="utf-8"))
        self.assertEqual(sidecar["album_text"], "album caption #asmr")
        # An album member without its own text inherits the album caption tags.
        self.assertEqual(sidecar["tags"], ["#asmr"])
        self.assertEqual(sidecar["permalink"], "https://t.me/voice_room/12")
        self.assertEqual(sidecar["grouped_id"], "g1")
        first = json.loads((out_dir / "voice_room_10_1.mp3.json").read_text(encoding="utf-8"))
        self.assertEqual((first["text"], first["tags"], first["original_file_name"]), ("ささやき #asmr #whisper", ["#asmr", "#whisper"], "囁き 第1話.mp3"))
        self.assertFalse(list(out_dir.glob("*.part")))

        # Same size on disk: skipped. Different size: downloaded again.
        (out_dir / "voice_room_11_part-one.m4a").write_bytes(b"short")
        self.gateway.download_calls.clear()
        code, job, _ = self.cli("download", "voice_room", "10", "11", "--out", str(out_dir))
        states = {(row["telegram_id"], row["state"]) for row in job["results"]}
        self.assertEqual(states, {(10, "skipped"), (11, "downloaded"), (12, "skipped")})
        self.assertEqual(self.gateway.download_calls, [(201, 11)])
        self.assertEqual((out_dir / "voice_room_11_part-one.m4a").stat().st_size, 50)

    def test_download_options_album_media_filter_and_partial_failure(self) -> None:
        out_dir = Path(self.temp.name) / "opts"
        code, job, _ = self.cli("download", "201", "11", "--no-album", "--out", str(out_dir))
        self.assertEqual([(row["telegram_id"], row["state"]) for row in job["results"]], [(11, "downloaded")])
        code, job, _ = self.cli("download", "201", "10", "14", "--media", "image", "--out", str(out_dir))
        self.assertEqual({(row["telegram_id"], row["state"]) for row in job["results"]}, {(10, "filtered"), (14, "downloaded")})
        self.gateway.fail_ids = {10}
        code, job, _ = self.cli("download", "201", "10", "14", "--out", str(out_dir / "fail"))
        self.assertEqual(code, 1)
        self.assertEqual({(row["telegram_id"], row["state"]) for row in job["results"]}, {(10, "failed"), (14, "downloaded")})
        self.assertFalse(list((out_dir / "fail").glob("*.part")))

    def test_download_progress_is_reported_on_stderr(self) -> None:
        out_dir = Path(self.temp.name) / "progress"
        code, out, err = run_cli("download", "--backend", "local", "--data-dir", str(self.root), "201", "10", "--out", str(out_dir))
        self.assertEqual(code, 0)
        self.assertIn("voice_room_10_1.mp3", err)
        self.assertNotIn("[", out.splitlines()[0])

    def test_session_commands_refuse_while_a_service_owns_the_session(self) -> None:
        backend = backends.LocalBackend(self.root, service_url_check=lambda: "http://127.0.0.1:8000")
        with self.assertRaises(backends.CliError) as caught:
            backend.download("201", [10], str(Path(self.temp.name) / "x"), include_album=True, media_types=[], on_progress=lambda _: None)
        self.assertEqual(caught.exception.code, backends.EXIT_SERVICE)
        with self.assertRaises(backends.CliError):
            backend.sync(["201"], 10, False)
        with self.assertRaises(backends.CliError):
            backend.dialogs(scan=True)
        self.assertEqual(self.gateway.download_calls, [])
        # Read-only commands still work beside a running service.
        self.assertEqual(len(backend.channels()), 1)


class BackendSelectionTests(unittest.TestCase):
    def test_auto_uses_local_archive_when_no_service_answers(self) -> None:
        with patch.object(backends, "PROBE_PORTS", []):
            backend = backends.select_backend("auto", None, None)
        self.assertIsInstance(backend, backends.LocalBackend)
        self.assertEqual(backend.data_dir, backends.DEFAULT_DATA_DIR.resolve())

    def test_api_mode_without_a_service_is_a_service_error(self) -> None:
        with patch.object(backends, "PROBE_PORTS", []):
            with self.assertRaises(backends.CliError) as caught:
                backends.select_backend("api", None, None)
        self.assertEqual(caught.exception.code, backends.EXIT_SERVICE)

    def test_custom_data_dir_never_collides_with_the_default_service(self) -> None:
        with TemporaryDirectory(dir=TEST_TMP_ROOT) as temp:
            with patch.object(backends, "find_service", side_effect=AssertionError("must not probe")):
                backend = backends.select_backend("auto", None, temp)
            self.assertIsInstance(backend, backends.LocalBackend)
            self.assertIsNone(backend._service_url_check())

    def test_old_service_without_download_route_asks_for_a_restart(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/channels":
                return httpx.Response(200, json=[{"id": 201, "title": "Voice room", "username": "voice_room"}])
            if request.url.path == "/api/dialogs":
                return httpx.Response(200, json=[])
            return httpx.Response(404, json={"detail": "Not Found"})

        client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://old")
        backend = backends.ApiBackend("http://old", client=client)
        with self.assertRaises(backends.CliError) as caught:
            backend.download("@voice_room", [1], "D:/tmp/never", include_album=True, media_types=[], on_progress=lambda _: None)
        self.assertEqual(caught.exception.code, backends.EXIT_SERVICE)
        self.assertIn("Restart the service", str(caught.exception))
        self.assertFalse(Path("D:/tmp/never").exists())


class RuntimeLogIsolationTests(unittest.TestCase):
    """Importing TeleScope (as every test module does) must not touch ./data/runtime."""

    REAL_DATA = (Path(__file__).resolve().parents[1] / "data").resolve()

    def _real_log_handlers(self) -> list[str]:
        import logging

        from telescope_core.observability import LOGGER_NAME

        paths = [Path(getattr(handler, "baseFilename", "")).resolve() for handler in logging.getLogger(LOGGER_NAME).handlers]
        return [str(path) for path in paths if self.REAL_DATA in path.parents]

    def test_imports_create_no_default_app_and_no_real_log_handler(self) -> None:
        import app as app_module
        import telescope_core
        import telescope_core.api as api_module

        # By now unittest discovery has imported every test module.
        self.assertIsNone(api_module._default_app)
        self.assertIsNone(app_module._app)
        self.assertNotIn("app", vars(telescope_core))
        self.assertEqual(self._real_log_handlers(), [])

    def test_server_entry_points_still_build_the_app_lazily(self) -> None:
        import subprocess
        import sys

        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(prefix="telescope-lazy-app-", dir=TEST_TMP_ROOT) as temp:
            script = (
                "import json, logging\n"
                "import telescope_core, telescope_cli, app\n"
                "from telescope_core.observability import LOGGER_NAME\n"
                "before = [h.baseFilename for h in logging.getLogger(LOGGER_NAME).handlers]\n"
                "import server\n"
                "from uvicorn.importer import import_from_string\n"
                "same = import_from_string('app:app') is server.app\n"
                "after = [h.baseFilename for h in logging.getLogger(LOGGER_NAME).handlers]\n"
                "print(json.dumps({'before': before, 'after': after, 'type': type(server.app).__name__, 'same': same}))\n"
            )
            env = {**__import__("os").environ, "TELESCOPE_DATA_DIR": temp}
            completed = subprocess.run(
                [sys.executable, "-c", script], cwd=root, env=env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(completed.stdout.strip().splitlines()[-1])
            self.assertEqual(result["before"], [])
            self.assertEqual((result["type"], result["same"]), ("FastAPI", True))
            self.assertEqual(len(result["after"]), 1)
            self.assertEqual(Path(result["after"][0]).resolve(), (Path(temp) / "runtime" / "network.log").resolve())


class ServiceApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.temp = TemporaryDirectory(prefix="telescope-cli-api-", dir=TEST_TMP_ROOT)
        self.root = Path(self.temp.name) / "data"
        seed_archive(self.root)
        self.gateway = FakeGateway()
        self.application = create_app(self.root, telegram_gateway=self.gateway, ai_gateway=object())
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.application), base_url="http://fixture")

    async def asyncTearDown(self) -> None:
        await self.application.state.service.stop()
        await self.client.aclose()
        self.temp.cleanup()

    async def test_channel_messages_route(self) -> None:
        response = await self.client.get("/api/channels/@voice_room/messages", params={"media": "audio,image", "since_id": 10})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([item["telegram_id"] for item in response.json()["items"]], [11, 12, 14])
        missing = await self.client.get("/api/channels/nobody/messages")
        self.assertEqual(missing.status_code, 404)

    async def test_media_download_job_runs_in_background(self) -> None:
        out_dir = Path(self.temp.name) / "api-out"
        relative = await self.client.post("/api/media/download", json={"channel": "201", "telegram_ids": [10], "out_dir": "relative"})
        self.assertEqual(relative.status_code, 400)
        response = await self.client.post("/api/media/download", json={"channel": "voice_room", "telegram_ids": [12], "out_dir": str(out_dir)})
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()["job_id"]
        for _ in range(200):
            status = (await self.client.get(f"/api/media/download/{job_id}")).json()
            if status["state"] in {"completed", "failed"}:
                break
            await asyncio.sleep(0.01)
        self.assertEqual(status["state"], "completed")
        self.assertEqual(sorted(row["telegram_id"] for row in status["results"]), [11, 12])
        self.assertEqual(status["bytes_done"], 110)
        self.assertTrue((out_dir / "voice_room_11_part-one.m4a.json").is_file())
        listing = (await self.client.get("/api/media/download")).json()
        self.assertEqual([item["job_id"] for item in listing["items"]], [job_id])
        unknown = await self.client.get("/api/media/download/nope")
        self.assertEqual(unknown.status_code, 404)


class LiveServiceCliTests(unittest.TestCase):
    """Drive the CLI against a real HTTP server on a free, non-default port."""

    @classmethod
    def setUpClass(cls) -> None:
        import uvicorn

        cls.temp = TemporaryDirectory(prefix="telescope-cli-live-", dir=TEST_TMP_ROOT)
        cls.root = Path(cls.temp.name) / "data"
        seed_archive(cls.root, synced=(201,))
        cls.gateway = FakeGateway()
        application = create_app(cls.root, telegram_gateway=cls.gateway, ai_gateway=object())
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            cls.port = probe.getsockname()[1]
        assert not 8000 <= cls.port <= 8010
        cls.server = uvicorn.Server(uvicorn.Config(application, host="127.0.0.1", port=cls.port, log_level="warning"))
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        deadline = time.monotonic() + 15
        while not cls.server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("test server did not start")
            time.sleep(0.05)
        cls.url = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.should_exit = True
        cls.thread.join(timeout=10)
        with socket.socket() as probe:
            probe.settimeout(0.5)
            assert probe.connect_ex(("127.0.0.1", cls.port)) != 0, "test server port still listening"
        cls.temp.cleanup()

    def cli(self, *argv: str) -> tuple[int, Any, str]:
        code, out, err = run_cli(*argv[:1], "--url", self.url, "--quiet", *argv[1:])
        return code, (json.loads(out) if out.strip() else None), err

    def test_status_channels_search_messages_tags_over_http(self) -> None:
        code, status, err = self.cli("status")
        self.assertEqual(code, 0, err)
        self.assertEqual((status["backend"], status["url"], status["authorized"]), ("api", self.url, True))
        code, channels, _ = self.cli("channels")
        self.assertEqual([item["id"] for item in channels], [201])
        code, dialogs, _ = self.cli("dialogs", "--filter", "囁き")
        self.assertEqual([item["id"] for item in dialogs], [202])
        code, found, _ = self.cli("search", "#whisper", "-c", "voice_room", "--fields", "telegram_id,tags")
        self.assertEqual(found["items"], [{"telegram_id": 10, "tags": ["#asmr", "#whisper"]}])
        code, messages, _ = self.cli("messages", "@voice_room", "--media", "image")
        self.assertEqual([item["telegram_id"] for item in messages["items"]], [14])
        self.assertNotIn("backend_note", messages)
        code, tags, _ = self.cli("tags", "--filter", "AS")
        self.assertEqual(tags["items"], [{"tag": "#asmr", "count": 2}])

    def test_sync_wait_and_status_over_http(self) -> None:
        code, job, err = self.cli("sync", "囁き部屋", "--limit", "5", "--wait")
        self.assertEqual(code, 0, err)
        self.assertEqual((job["state"], job["channels_completed"]), ("completed", 1))
        code, status, _ = self.cli("sync-status", job["job_id"])
        self.assertEqual(status["results"][0]["channel_id"], 202)
        code, listing, _ = self.cli("sync-status")
        self.assertIn(job["job_id"], [item["job_id"] for item in listing["items"]])
        code, _, err = self.cli("sync")
        self.assertEqual(code, 2)

    def test_download_over_http_uses_the_service_session(self) -> None:
        out_dir = Path(self.temp.name) / "http-out"
        code, job, err = self.cli("download", "@voice_room", "14", "--out", str(out_dir))
        self.assertEqual(code, 0, err)
        self.assertEqual([(row["telegram_id"], row["state"]) for row in job["results"]], [(14, "downloaded")])
        self.assertTrue((out_dir / "voice_room_14_image.jpg").is_file())


if __name__ == "__main__":
    unittest.main()
