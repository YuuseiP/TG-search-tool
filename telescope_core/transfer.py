"""Parallel, resumable chunk transfer independent of Telethon.

``parallel_fetch`` drives several *fetchers* (one per Telegram connection), each
an ``async fetch(offset, limit) -> bytes`` callable, and writes the chunks to a
stream strictly in order. Telegram's ``upload.getFile`` rules are respected:
``limit`` is 1 MiB (divisible by 4096, divides 1 MiB) and every offset is a
multiple of 1 MiB, so no request crosses a 1 MiB boundary.
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, BinaryIO, Callable

CHUNK_SIZE = 1024 * 1024
DEFAULT_CONNECTIONS = 8
MAX_CONNECTIONS = 16
MAX_TOTAL_CONNECTIONS = 16
PARALLEL_MIN_SIZE = 4 * CHUNK_SIZE
CHUNK_TIMEOUT = 90.0
CHUNK_RETRIES = 3
MAX_FLOOD_SLEEP = 300

Fetcher = Callable[[int, int], Awaitable[bytes]]
Progress = Callable[[int, int], Any]


class TransferAborted(RuntimeError):
    """The parallel transfer cannot continue; the stream holds a valid prefix."""


def aligned_resume_offset(existing: int, size: int | None, chunk: int = CHUNK_SIZE) -> int:
    """Where to resume a ``.part`` file: its length rounded down to a chunk.

    A file longer than the expected size cannot be a prefix, so it restarts.
    """

    if existing <= 0 or size is None or existing > size:
        return 0
    return (existing // chunk) * chunk


def connections_per_file(connections: int, parallel_files: int) -> int:
    connections = max(1, min(int(connections or 1), MAX_CONNECTIONS))
    files = max(1, int(parallel_files or 1))
    return max(1, min(connections, MAX_TOTAL_CONNECTIONS // files))


def classify_error(error: BaseException) -> str:
    """``flood`` (wait and retry), ``transient`` (retry elsewhere) or ``fatal``."""

    name = type(error).__name__
    if "Flood" in name and isinstance(getattr(error, "seconds", None), int):
        return "flood"
    if isinstance(error, (OSError, ConnectionError, TimeoutError, asyncio.TimeoutError)):
        return "transient"
    if getattr(error, "code", None) in (500, 503) or name in {"ServerError", "TimedOutError", "RpcCallFailError"}:
        return "transient"
    return "fatal"


async def _maybe_await(value: Any) -> Any:
    if hasattr(value, "__await__"):
        return await value
    return value


async def parallel_fetch(
    fetchers: list[Fetcher],
    size: int,
    stream: BinaryIO,
    *,
    start: int = 0,
    progress: Progress | None = None,
    chunk: int = CHUNK_SIZE,
    window: int | None = None,
    sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> int:
    """Fetch ``[start, size)`` with all fetchers and write it to ``stream`` in order.

    ``stream`` must already be positioned at ``start``. Returns the final size.
    On failure raises ``TransferAborted`` (or the fatal error) after writing
    every contiguous chunk that arrived, so callers can resume from
    ``stream.tell()``.
    """

    if not fetchers:
        raise TransferAborted("No download connections are available.")
    if start % chunk:
        raise ValueError("start must be chunk aligned")
    window = window or max(2, 2 * len(fetchers))
    state: dict[str, Any] = {"next": start, "written": start, "failure": None, "alive": len(fetchers)}
    retry: list[int] = []
    pending: dict[int, bytes] = {}
    condition = asyncio.Condition()

    def finished() -> bool:
        return state["written"] >= size or state["failure"] is not None

    def can_take() -> bool:
        return bool(retry) or (state["next"] < size and state["next"] < state["written"] + window * chunk)

    async def take() -> int | None:
        async with condition:
            await condition.wait_for(lambda: finished() or can_take())
            if finished():
                return None
            if retry:
                retry.sort()
                return retry.pop(0)
            offset = state["next"]
            state["next"] += chunk
            return offset

    async def store(offset: int, data: bytes) -> int | None:
        written_now = None
        async with condition:
            expected = min(chunk, size - offset)
            if len(data) != expected:
                state["failure"] = TransferAborted(
                    f"Telegram returned {len(data)} bytes at offset {offset}, expected {expected}."
                )
            else:
                pending[offset] = data
                while state["written"] in pending:
                    piece = pending.pop(state["written"])
                    stream.write(piece)
                    state["written"] += len(piece)
                    written_now = state["written"]
            condition.notify_all()
        return written_now

    async def worker(fetch: Fetcher) -> None:
        offset: int | None = None
        try:
            while True:
                offset = await take()
                if offset is None:
                    return
                attempts = 0
                floods = 0
                while True:
                    try:
                        data = await asyncio.wait_for(fetch(offset, chunk), timeout=CHUNK_TIMEOUT)
                        break
                    except asyncio.CancelledError:
                        raise
                    except Exception as error:
                        kind = classify_error(error)
                        floods += kind == "flood"
                        if kind == "flood" and floods > 20:
                            kind = "transient"
                            attempts = CHUNK_RETRIES
                        if kind == "flood":
                            await sleep(min(int(error.seconds) + 1, MAX_FLOOD_SLEEP))
                            continue
                        attempts += 1
                        if kind == "transient" and attempts < CHUNK_RETRIES:
                            await sleep(attempts)
                            continue
                        if kind == "transient":
                            # This connection looks dead: hand the chunk to the others.
                            async with condition:
                                retry.append(offset)
                                offset = None
                                state["alive"] -= 1
                                if state["alive"] <= 0 and state["failure"] is None:
                                    state["failure"] = TransferAborted("Every download connection failed.")
                                condition.notify_all()
                            return
                        async with condition:
                            if state["failure"] is None:
                                state["failure"] = error
                            condition.notify_all()
                        return
                written = await store(offset, data)
                offset = None
                if written is not None and progress is not None:
                    await _maybe_await(progress(written, size))
        except asyncio.CancelledError:
            raise

    tasks = [asyncio.create_task(worker(fetch)) for fetch in fetchers]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
    stream.flush()
    failure = state["failure"]
    if failure is not None:
        if isinstance(failure, TransferAborted):
            raise failure
        raise failure
    if state["written"] < size:
        raise TransferAborted("The transfer ended before the file was complete.")
    return state["written"]
