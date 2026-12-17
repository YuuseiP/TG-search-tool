"""Output formatting and stderr progress for the TeleScope CLI."""

from __future__ import annotations

import json
import time
import unicodedata
from dataclasses import dataclass
from typing import Any, TextIO


@dataclass
class Result:
    """A command result: ``data`` for JSON, ``rows``/``columns`` for tabular formats."""

    data: Any
    rows: list[dict[str, Any]] | None = None
    columns: list[str] | None = None
    exit_code: int = 0


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (list, tuple)):
        return " ".join(_cell(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def _char_width(char: str) -> int:
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1


def _width(text: str) -> int:
    return sum(_char_width(char) for char in text)


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if _width(text) <= limit:
        return text
    out, used = [], 0
    for char in text:
        size = _char_width(char)
        if used + size > limit - 1:
            break
        out.append(char)
        used += size
    return "".join(out) + "…"


def _columns(result: Result) -> list[str]:
    if result.columns:
        return result.columns
    keys: list[str] = []
    for row in result.rows or []:
        for key in row:
            if key not in keys:
                keys.append(key)
    return keys


def render(result: Result, fmt: str, stream: TextIO) -> None:
    if fmt == "json" or (result.rows is None and fmt != "jsonl"):
        stream.write(json.dumps(result.data, ensure_ascii=False, indent=2, default=str))
        stream.write("\n")
        return
    rows = result.rows if result.rows is not None else ([result.data] if isinstance(result.data, dict) else [])
    if fmt == "jsonl":
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, default=str))
            stream.write("\n")
        return
    columns = _columns(result)
    if fmt == "tsv":
        stream.write("\t".join(columns) + "\n")
        for row in rows:
            stream.write("\t".join(_cell(row.get(column)).replace("\t", " ").replace("\r", " ").replace("\n", "\\n") for column in columns))
            stream.write("\n")
        return
    # table
    cells = [[_clip(_cell(row.get(column)), 60) for column in columns] for row in rows]
    widths = [max([_width(column)] + [_width(line[index]) for line in cells]) for index, column in enumerate(columns)]

    def line(values: list[str]) -> str:
        return "  ".join(value + " " * (widths[index] - _width(value)) for index, value in enumerate(values)).rstrip()

    stream.write(line(columns) + "\n")
    stream.write(line(["-" * width for width in widths]) + "\n")
    for values in cells:
        stream.write(line(values) + "\n")


def human_bytes(value: int | None) -> str:
    if value is None:
        return "?"
    size = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


class Progress:
    """Single-line progress on a TTY; throttled plain lines otherwise."""

    def __init__(self, stream: TextIO, enabled: bool = True, interval: float = 2.0):
        self.stream = stream
        self.enabled = enabled
        self.interval = interval
        self.tty = bool(getattr(stream, "isatty", lambda: False)())
        self._last_key: Any = None
        self._last_time = 0.0
        self._width = 0

    def update(self, text: str, key: Any = None) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        if self.tty:
            padded = text + " " * max(0, self._width - _width(text))
            self._width = _width(text)
            self.stream.write("\r" + padded)
            self.stream.flush()
            return
        if key != self._last_key or now - self._last_time >= self.interval:
            self.stream.write(text + "\n")
            self.stream.flush()
            self._last_key = key
            self._last_time = now

    def done(self, text: str | None = None) -> None:
        if not self.enabled:
            return
        if self.tty and self._width:
            self.stream.write("\n")
            self._width = 0
        if text:
            self.stream.write(text + "\n")
        self.stream.flush()


def describe_download(snapshot: dict[str, Any]) -> tuple[str, Any]:
    current = snapshot.get("current") or {}
    done = snapshot.get("files_done", 0)
    total = snapshot.get("files_total", 0)
    if current:
        received, size = current.get("received"), current.get("total")
        percent = f" {received * 100 // size}%" if received is not None and size else ""
        text = f"[{done + 1}/{total}] {current.get('file')} {human_bytes(received)}/{human_bytes(size)}{percent}"
        key = (current.get("file"), (received or 0) * 20 // size if size else 0)
    else:
        text = f"[{done}/{total}] {snapshot.get('state')}"
        key = (snapshot.get("state"), done)
    return text, key


def describe_sync(snapshot: dict[str, Any]) -> tuple[str, Any]:
    current = snapshot.get("current") or {}
    head = f"[{snapshot.get('channels_completed', 0)}/{snapshot.get('channels_total', 0)}] {snapshot.get('state')}"
    if current:
        text = f"{head} {current.get('title')}: {current.get('processed', 0)} messages"
        key = (current.get("channel_id"), int(current.get("processed") or 0) // 1000)
    else:
        text = f"{head} total {snapshot.get('messages_processed', 0)} messages"
        key = (snapshot.get("state"), snapshot.get("channels_completed"))
    return text, key
