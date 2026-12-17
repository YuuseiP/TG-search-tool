"""Parallel chunk transfer, resume and gateway fallback tests (no network)."""

from __future__ import annotations

import asyncio
import io
import random
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from telescope_core import transfer
from telescope_core.gateways import RealTelegramGateway
from telescope_core.media import DownloadJob, run_download
from telescope_core.transfer import (
    CHUNK_SIZE, TransferAborted, aligned_resume_offset, classify_error, connections_per_file, parallel_fetch,
)


TEST_TMP_ROOT = Path("D:/tmp")
TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
KB = 1024


def payload(size: int) -> bytes:
    return bytes((index * 7 + index // 251) % 256 for index in range(size))


class FakeFlood(Exception):
    def __init__(self, seconds: int):
        super().__init__(f"flood {seconds}")
        self.seconds = seconds


FakeFlood.__name__ = "FloodWaitError"


class FakeFatal(Exception):
    code = 400


async def no_sleep(_: float) -> None:
    await asyncio.sleep(0)


class ParallelFetchTests(unittest.IsolatedAsyncioTestCase):
    async def test_chunks_arriving_out_of_order_are_written_in_order(self) -> None:
        data = payload(10 * 4 * KB + 123)
        chunk = 4 * KB
        calls: list[tuple[int, int]] = []

        def fetcher() -> Any:
            async def fetch(offset: int, limit: int) -> bytes:
                calls.append((offset, limit))
                await asyncio.sleep(random.random() / 200)
                return data[offset:offset + limit]
            return fetch

        stream = io.BytesIO()
        progress: list[int] = []
        size = await parallel_fetch([fetcher() for _ in range(4)], len(data), stream, chunk=chunk, progress=lambda done, total: progress.append(done))
        self.assertEqual(size, len(data))
        self.assertEqual(stream.getvalue(), data)
        self.assertTrue(all(offset % chunk == 0 and limit == chunk for offset, limit in calls))
        self.assertEqual(sorted(offset for offset, _ in calls), list(range(0, len(data), chunk)))
        self.assertEqual(progress, sorted(progress))
        self.assertEqual(progress[-1], len(data))

    async def test_resume_fetches_only_the_missing_tail_and_window_bounds_memory(self) -> None:
        chunk = 4 * KB
        data = payload(20 * chunk)
        start = 12 * chunk
        in_flight = peak = 0
        requested: list[int] = []

        async def fetch(offset: int, limit: int) -> bytes:
            nonlocal in_flight, peak
            in_flight += 1
            peak = max(peak, in_flight)
            requested.append(offset)
            await asyncio.sleep(0.001 if offset != start else 0.02)
            in_flight -= 1
            return data[offset:offset + limit]

        stream = io.BytesIO(data[:start])
        stream.seek(start)
        await parallel_fetch([fetch] * 3, len(data), stream, start=start, chunk=chunk, window=2)
        self.assertEqual(stream.getvalue(), data)
        self.assertEqual(min(requested), start)
        self.assertLessEqual(peak, 3)

    async def test_flood_wait_sleeps_then_retries_the_same_chunk(self) -> None:
        chunk = 4 * KB
        data = payload(3 * chunk)
        slept: list[float] = []
        flooded = {"done": False}

        async def fetch(offset: int, limit: int) -> bytes:
            if offset == chunk and not flooded["done"]:
                flooded["done"] = True
                raise FakeFlood(7)
            return data[offset:offset + limit]

        async def record(seconds: float) -> None:
            slept.append(seconds)

        stream = io.BytesIO()
        await parallel_fetch([fetch], len(data), stream, chunk=chunk, sleep=record)
        self.assertEqual(stream.getvalue(), data)
        self.assertEqual(slept, [8])

    async def test_a_dead_connection_hands_its_chunk_to_the_others(self) -> None:
        chunk = 4 * KB
        data = payload(8 * chunk)

        async def dead(offset: int, limit: int) -> bytes:
            raise ConnectionResetError("gone")

        async def good(offset: int, limit: int) -> bytes:
            await asyncio.sleep(0.001)
            return data[offset:offset + limit]

        stream = io.BytesIO()
        await parallel_fetch([dead, good, dead], len(data), stream, chunk=chunk, sleep=no_sleep)
        self.assertEqual(stream.getvalue(), data)

    async def test_total_failure_keeps_the_contiguous_prefix(self) -> None:
        chunk = 4 * KB
        data = payload(6 * chunk)

        async def breaks_later(offset: int, limit: int) -> bytes:
            if offset >= 3 * chunk:
                raise TimeoutError()
            return data[offset:offset + limit]

        stream = io.BytesIO()
        with self.assertRaises(TransferAborted):
            await parallel_fetch([breaks_later], len(data), stream, chunk=chunk, sleep=no_sleep)
        self.assertEqual(stream.getvalue(), data[:3 * chunk])
        self.assertEqual(aligned_resume_offset(stream.tell(), len(data), chunk), 3 * chunk)

    async def test_fatal_error_stops_every_connection(self) -> None:
        chunk = 4 * KB
        calls = 0

        async def fetch(offset: int, limit: int) -> bytes:
            nonlocal calls
            calls += 1
            raise FakeFatal("FILE_REFERENCE_EXPIRED")

        with self.assertRaises(FakeFatal):
            await parallel_fetch([fetch] * 4, 10 * chunk, io.BytesIO(), chunk=chunk)
        self.assertLessEqual(calls, 4)

    async def test_short_chunk_is_reported_instead_of_corrupting_the_file(self) -> None:
        chunk = 4 * KB

        async def fetch(offset: int, limit: int) -> bytes:
            return b"x" * (limit if offset == 0 else 10)

        with self.assertRaises(TransferAborted):
            await parallel_fetch([fetch], 3 * chunk, io.BytesIO(), chunk=chunk)

    def test_helpers(self) -> None:
        self.assertEqual(aligned_resume_offset(0, 100), 0)
        self.assertEqual(aligned_resume_offset(int(40.6 * CHUNK_SIZE), 85 * CHUNK_SIZE), 40 * CHUNK_SIZE)
        self.assertEqual(aligned_resume_offset(90 * CHUNK_SIZE, 85 * CHUNK_SIZE), 0)
        self.assertEqual(aligned_resume_offset(10, None), 0)
        self.assertEqual(connections_per_file(8, 1), 8)
        self.assertEqual(connections_per_file(8, 3), 5)
        self.assertEqual(connections_per_file(40, 1), 16)
        self.assertEqual(classify_error(FakeFlood(3)), "flood")
        self.assertEqual(classify_error(OSError()), "transient")
        self.assertEqual(classify_error(FakeFatal()), "fatal")


class ResumingGateway:
    """Fake gateway that honours an existing .part file like the real one."""

    def __init__(self, sizes: dict[int, int], fail_once_after: dict[int, int] | None = None, delay: float = 0.0):
        self.sizes = sizes
        self.fail_once_after = dict(fail_once_after or {})
        self.delay = delay
        self.starts: list[tuple[int, int]] = []
        self.options: list[dict[str, Any]] = []
        self.running = self.peak = 0

    async def resolve_media(self, config: dict[str, Any], channel_id: int, ids: list[int], include_album: bool = True) -> dict[str, Any]:
        items = [{"telegram_id": tid, "media_type": "audio", "file_name": f"track{tid}.mp3", "size": self.sizes[tid],
                  "handle": tid, "text": f"#voice track {tid}"} for tid in ids]
        return {"items": items, "missing": [], "no_media": []}

    async def download_media_item(self, config: dict[str, Any], item: Any, path: str, progress: Any = None, options: dict[str, Any] | None = None) -> str:
        self.options.append(dict(options or {}))
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            data = payload(item.size)
            existing = Path(path).stat().st_size if Path(path).is_file() else 0
            start = aligned_resume_offset(existing, item.size, 1024)
            self.starts.append((item.telegram_id, start))
            with open(path, "r+b" if start else "wb") as stream:
                stream.seek(start)
                stream.truncate()
                for offset in range(start, item.size, 1024):
                    limit = self.fail_once_after.pop(item.telegram_id, None)
                    if limit is not None and offset >= limit:
                        raise ConnectionError("proxy dropped")
                    if limit is not None:
                        self.fail_once_after[item.telegram_id] = limit
                    stream.write(data[offset:offset + 1024])
                    await asyncio.sleep(self.delay)
                    if progress:
                        await progress(min(offset + 1024, item.size), item.size)
            return path
        finally:
            self.running -= 1


class ResumeAndConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp = TemporaryDirectory(prefix="telescope-transfer-", dir=TEST_TMP_ROOT)
        self.out = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def job(self, ids: list[int]) -> DownloadJob:
        return DownloadJob(job_id="j", channel_id=5, channel_title="Chan", channel_username="chan", requested_ids=ids, out_dir=str(self.out))

    async def test_failed_file_keeps_part_and_next_run_resumes(self) -> None:
        gateway = ResumingGateway({1: 10 * 1024 + 300}, fail_once_after={1: 6 * 1024})
        job = await run_download(self.job([1]), gateway, {})
        self.assertEqual(job.results[0]["state"], "failed")
        part = self.out / "chan_1_track1.mp3.part"
        self.assertEqual(part.stat().st_size, 6 * 1024)
        self.assertEqual(job.results[0]["partial_bytes"], 6 * 1024)

        part.write_bytes(part.read_bytes() + b"garbage-tail")  # a torn last write
        job = await run_download(self.job([1]), gateway, {})
        result = job.results[0]
        self.assertEqual((result["state"], result["resumed_from"]), ("downloaded", 6 * 1024 + 12))
        self.assertEqual(gateway.starts, [(1, 0), (1, 6 * 1024)])
        self.assertEqual((self.out / "chan_1_track1.mp3").read_bytes(), payload(10 * 1024 + 300))
        self.assertFalse(part.exists())

    async def test_parallel_files_share_the_connection_budget(self) -> None:
        sizes = {tid: 4 * 1024 for tid in range(1, 6)}
        gateway = ResumingGateway(sizes, delay=0.002)
        seen_active: list[int] = []
        job = await run_download(
            self.job(list(sizes)), gateway, {}, connections=8, parallel_files=3,
            on_progress=lambda snapshot: seen_active.append(len(snapshot["active"])),
        )
        self.assertEqual([row["telegram_id"] for row in job.results], [1, 2, 3, 4, 5])
        self.assertTrue(all(row["state"] == "downloaded" for row in job.results))
        self.assertEqual(gateway.peak, 3)
        self.assertEqual(max(seen_active), 3)
        self.assertEqual({item["connections"] for item in gateway.options}, {5})
        self.assertEqual(job.bytes_done, 5 * 4 * 1024)
        self.assertEqual(job.snapshot()["active"], [])

    async def test_parallel_files_are_capped_at_three(self) -> None:
        sizes = {tid: 2 * 1024 for tid in range(1, 7)}
        gateway = ResumingGateway(sizes, delay=0.002)
        await run_download(self.job(list(sizes)), gateway, {}, parallel_files=10)
        self.assertEqual(gateway.peak, 3)


class FakeSender:
    def __init__(self, data: bytes):
        self.data = data
        self.requests: list[Any] = []
        self.disconnected = False

    def send(self, request: Any) -> Any:
        self.requests.append(request)

        async def answer() -> Any:
            await asyncio.sleep(0)
            return type("File", (), {"bytes": self.data[request.offset:request.offset + request.limit]})()

        return answer()

    async def disconnect(self) -> None:
        self.disconnected = True


class FakeClient:
    def __init__(self, data: bytes):
        self.data = data
        self.iter_calls: list[int] = []
        self.session = type("Session", (), {"dc_id": 2})()

    async def iter_download(self, document: Any, *, offset: int = 0, request_size: int = 0, file_size: int | None = None):
        self.iter_calls.append(offset)
        for start in range(offset, len(self.data), request_size):
            yield self.data[start:start + request_size]


def document(size: int, reference: bytes = b"ref") -> Any:
    from telethon.tl.types import Document

    return Document(id=7, access_hash=9, file_reference=reference, date=None, mime_type="audio/mpeg", size=size, dc_id=4, attributes=[])


class GatewayDownloadTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp = TemporaryDirectory(prefix="telescope-gateway-", dir=TEST_TMP_ROOT)
        self.part = Path(self.temp.name) / "file.mp3.part"
        self.size = 6 * CHUNK_SIZE + 4321
        self.data = payload(self.size)
        self.gateway = RealTelegramGateway(Path(self.temp.name))
        self.client = FakeClient(self.data)

        async def connect(config: dict[str, Any]) -> Any:
            return self.client

        self.gateway._connect = connect  # type: ignore[method-assign]

    def tearDown(self) -> None:
        self.temp.cleanup()

    def item(self) -> Any:
        return type("Item", (), {"handle": document(self.size), "size": self.size, "channel_id": 5, "telegram_id": 1, "index": 0})()

    async def test_parallel_requests_are_aligned_and_resume_from_the_part_file(self) -> None:
        self.part.write_bytes(self.data[:2 * CHUNK_SIZE + 5000])
        senders = [FakeSender(self.data) for _ in range(3)]
        opened: list[tuple[int, int]] = []

        async def open_senders(client: Any, dc_id: int, count: int) -> list[Any]:
            opened.append((dc_id, count))
            return senders

        self.gateway._open_senders = open_senders  # type: ignore[method-assign]
        progress: list[int] = []
        await self.gateway.download_media_item({}, self.item(), str(self.part), lambda done, total: progress.append(done), {"connections": 3})
        self.assertEqual(self.part.read_bytes(), self.data)
        self.assertEqual(opened, [(4, 3)])
        requests = [request for sender in senders for request in sender.requests]
        self.assertEqual(sorted(request.offset for request in requests), [offset * CHUNK_SIZE for offset in range(2, 7)])
        self.assertTrue(all(request.limit == CHUNK_SIZE and request.offset % CHUNK_SIZE == 0 for request in requests))
        self.assertEqual(requests[0].location.id, 7)
        self.assertTrue(all(sender.disconnected for sender in senders))
        self.assertEqual(progress[0], 2 * CHUNK_SIZE)
        self.assertEqual(self.client.iter_calls, [])

    async def test_parallel_failure_falls_back_to_one_connection_from_the_last_written_byte(self) -> None:
        async def broken(client: Any, document: Any, size: int, stream: Any, start: int, progress: Any, connections: int) -> None:
            stream.write(self.data[start:start + 3 * CHUNK_SIZE])
            raise TransferAborted("Every download connection failed.")

        self.gateway._parallel_document = broken  # type: ignore[method-assign]
        await self.gateway.download_media_item({}, self.item(), str(self.part), None, {"connections": 8})
        self.assertEqual(self.part.read_bytes(), self.data)
        self.assertEqual(self.client.iter_calls, [3 * CHUNK_SIZE])

    async def test_single_connection_mode_and_expired_reference_refresh(self) -> None:
        from telethon.errors import FileReferenceExpiredError

        calls = {"single": 0, "refresh": 0}
        original_single = self.gateway._single_document

        async def flaky_single(client: Any, handle: Any, size: Any, stream: Any, start: int, progress: Any) -> None:
            calls["single"] += 1
            if calls["single"] == 1:
                raise FileReferenceExpiredError(request=None)
            self.assertEqual(handle.file_reference, b"fresh")
            await original_single(client, handle, size, stream, start, progress)

        async def refresh(client: Any, item: Any) -> Any:
            calls["refresh"] += 1
            item.handle = document(self.size, b"fresh")
            return item.handle

        self.gateway._single_document = flaky_single  # type: ignore[method-assign]
        self.gateway._refresh_media_handle = refresh  # type: ignore[method-assign]
        await self.gateway.download_media_item({}, self.item(), str(self.part), None, {"connections": 1})
        self.assertEqual(self.part.read_bytes(), self.data)
        self.assertEqual(calls, {"single": 2, "refresh": 1})


class OpenSendersTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        from telethon.tl import functions

        self.created: list[Any] = []
        created = self.created

        class Sender:
            def __init__(self, auth_key: Any, **kwargs: Any):
                self.auth_key = auth_key if auth_key is not None else f"new-key-{len(created)}"
                self.sent: list[Any] = []
                self.connection = None
                created.append(self)

            async def connect(self, connection: Any) -> bool:
                self.connection = connection
                return True

            def send(self, request: Any) -> Any:
                request._bytes()  # must serialize: catches wrong field names/types
                self.sent.append(request)

                async def done() -> Any:
                    return True

                return done()

            async def disconnect(self) -> None:
                return None

        exported = type("Exported", (), {"id": 11, "bytes": b"secret"})()

        class Client:
            def __init__(self) -> None:
                self.session = type("Session", (), {"dc_id": 2, "auth_key": "main-key"})()
                self._init_request = functions.InitConnectionRequest(
                    api_id=1, device_model="PC", system_version="10", app_version="1", system_lang_code="en",
                    lang_pack="", lang_code="en", query=None, proxy=None,
                )
                self._log = None  # only handed to the (fake) sender
                self._proxy = ("socks5", "127.0.0.1", 7890)
                self.calls: list[Any] = []

            async def _get_dc(self, dc_id: int) -> Any:
                return type("Dc", (), {"ip_address": "10.0.0.1", "port": 443, "id": dc_id})()

            def _connection(self, *args: Any, **kwargs: Any) -> Any:
                return (args, kwargs)

            async def __call__(self, request: Any) -> Any:
                self.calls.append(request)
                return exported

        self.client = Client()
        self.patch = patch("telethon.network.MTProtoSender", Sender)
        self.patch.start()
        self.gateway = RealTelegramGateway(TEST_TMP_ROOT)

    async def asyncTearDown(self) -> None:
        self.patch.stop()

    async def test_same_dc_reuses_the_session_key_through_the_proxy(self) -> None:
        senders = await self.gateway._open_senders(self.client, 2, 4)
        self.assertEqual(len(senders), 4)
        self.assertEqual({sender.auth_key for sender in senders}, {"main-key"})
        self.assertEqual(self.client.calls, [])
        query = senders[0].sent[0].query.query
        self.assertEqual(type(query).__name__, "GetConfigRequest")
        self.assertEqual(senders[0].connection[1]["proxy"], ("socks5", "127.0.0.1", 7890))
        self.assertEqual(senders[0].connection[0][:3], ("10.0.0.1", 443, 2))

    async def test_other_dc_exports_once_and_shares_the_new_key(self) -> None:
        senders = await self.gateway._open_senders(self.client, 4, 3)
        self.assertEqual([type(call).__name__ for call in self.client.calls], ["ExportAuthorizationRequest"])
        self.assertEqual(self.client.calls[0].dc_id, 4)
        first_query = senders[0].sent[0].query.query
        self.assertEqual((type(first_query).__name__, first_query.id), ("ImportAuthorizationRequest", 11))
        self.assertEqual({sender.auth_key for sender in senders}, {"new-key-0"})
        self.assertEqual([type(sender.sent[0].query.query).__name__ for sender in senders[1:]], ["GetConfigRequest"] * 2)
        self.assertIsNone(self.client._init_request.query)


if __name__ == "__main__":
    unittest.main()
