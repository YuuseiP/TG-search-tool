"""Agent-friendly command line for a TeleScope archive.

JSON on stdout by default, progress and errors on stderr, non-zero exit codes on
failure. See ``ts --help`` and ``ts <command> --help``.
"""

from __future__ import annotations

import argparse
import sys
from contextlib import redirect_stderr, redirect_stdout
from typing import Any, Sequence, TextIO

from . import backends
from .backends import CliError, EXIT_ERROR
from .output import Progress, Result, describe_download, describe_sync, render

MEDIA_CHOICES = ("text", "image", "video", "document", "audio", "link")
DOWNLOAD_MEDIA = ("image", "video", "document", "audio")
MESSAGE_FIELDS = [
    "channel_id", "channel_username", "telegram_id", "sent_at", "media_type", "grouped_id", "tags", "text", "album_text", "permalink",
]
SEARCH_FIELDS = [
    "id", "channel_id", "channel_username", "channel_title", "telegram_id", "sent_at", "media_type",
    "grouped_id", "tags", "text", "album_text", "permalink", "bookmarked",
]
EPILOG = """\
backends:
  auto (default)  use a TeleScope service on 127.0.0.1:8000-8010 if one answers /api/status,
                  otherwise read data/telescope.db read-only (and open Telegram only for
                  sync / download / dialogs --scan, never while a service is running)
  api / local     force one of them; --url and --data-dir pick the target

exit codes: 0 ok, 1 error, 2 usage, 3 service problem (not running / needs restart / owns the
session), 4 not found

examples:
  ts status
  ts channels --format table
  ts search "ASMR" --channel @some_channel --media audio --limit 20 --fields telegram_id,text,permalink
  ts messages @some_channel --media audio,video --since-id 1200 --format jsonl
  ts download @some_channel 1234 1240 --out D:\\media\\asmr
"""


def _csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _media_list(value: str, allowed: Sequence[str]) -> list[str]:
    items = _csv(value)
    unknown = [item for item in items if item not in allowed]
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown media type(s) {', '.join(unknown)}; choose from {', '.join(allowed)}")
    return items


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ts", description="TeleScope command line: query the local Telegram archive and fetch media.",
        epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--format", "-f", choices=("json", "jsonl", "table", "tsv"), default=argparse.SUPPRESS,
                        help="output format (default json; jsonl/table/tsv print one row per item)")
    common.add_argument("--backend", choices=("auto", "api", "local"), default=argparse.SUPPRESS, help="where to read from (default auto)")
    common.add_argument("--url", default=argparse.SUPPRESS, help="TeleScope service URL, e.g. http://127.0.0.1:8000")
    common.add_argument("--data-dir", default=argparse.SUPPRESS, help="archive directory for the local backend (default ./data)")
    common.add_argument("--quiet", "-q", action="store_true", default=argparse.SUPPRESS, help="no progress on stderr")
    for action in common._actions:
        parser._add_action(action)
    commands = parser.add_subparsers(dest="command", metavar="<command>")
    commands.required = True

    def add(name: str, help_text: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, help=help_text, description=help_text, parents=[common])

    add("status", "backend in use, login/session state and the active sync job")

    sub = add("dialogs", "channels/groups found by the last Telegram scan")
    sub.add_argument("--filter", help="case-insensitive substring of title or username")
    sub.add_argument("--scan", action="store_true", help="rescan Telegram first (opens the session)")

    sub = add("channels", "synced sources with message counts and full-history state")
    sub.add_argument("--filter", help="case-insensitive substring of title or username")

    sub = add("sync", "archive messages of scanned sources (no media is downloaded)")
    sub.add_argument("sources", nargs="*", metavar="SOURCE", help="channel id, @username or exact title")
    group = sub.add_mutually_exclusive_group()
    group.add_argument("--limit", type=int, default=2000, help="newest messages per source (default 2000, max 10000)")
    group.add_argument("--all", action="store_true", help="whole history; the source then auto-updates on service start")
    sub.add_argument("--incremental", action="store_true", help="only messages newer than the archive; no SOURCE = all full-history sources")
    sub.add_argument("--wait", action="store_true", help="block until the job finishes (local backend always waits)")

    sub = add("sync-status", "one sync job, or all recent jobs")
    sub.add_argument("job_id", nargs="?")

    sub = add("search", "full-text + filter search (albums collapsed to one row, like the UI)")
    sub.add_argument("query", nargs="?", default="", help='FTS text; supports "quoted phrases", AND/OR and #tags')
    sub.add_argument("--channel", "-c", action="append", default=[], help="source id/@username/title; repeat or comma-separate")
    sub.add_argument("--media", "-m", type=lambda value: _media_list(value, MEDIA_CHOICES), default=[], help=f"comma list of {','.join(MEDIA_CHOICES)}")
    sub.add_argument("--tag", "-t", action="append", default=[], help="required #tag; repeatable")
    sub.add_argument("--from", dest="from_date", help="YYYY-MM-DD (inclusive)")
    sub.add_argument("--until", dest="until_date", help="YYYY-MM-DD (inclusive)")
    sub.add_argument("--sort", choices=("desc", "asc"), default="desc", help="by date (default newest first)")
    sub.add_argument("--limit", "-n", type=int, default=50, help="rows to return (default 50; paged 200 at a time)")
    sub.add_argument("--offset", type=int, default=0)
    sub.add_argument("--bookmarked", action="store_true", help="only bookmarked messages")
    sub.add_argument("--include-hidden-ads", action="store_true", help="keep repeated ad copies the UI hides")
    sub.add_argument("--fields", help=f"comma list or 'all' (default {','.join(SEARCH_FIELDS)})")

    sub = add("messages", "export every archived message of one source in Telegram id order (albums not collapsed)")
    sub.add_argument("channel", help="source id, @username or exact title")
    sub.add_argument("--since-id", type=int, default=0, help="only telegram_id > N")
    sub.add_argument("--until-id", type=int, default=0, help="only telegram_id < N")
    sub.add_argument("--media", "-m", type=lambda value: _media_list(value, MEDIA_CHOICES), default=[], help=f"comma list of {','.join(MEDIA_CHOICES)}")
    sub.add_argument("--limit", "-n", type=int, help="at most N rows")
    sub.add_argument("--newest-first", action="store_true")
    sub.add_argument("--fields", help=f"comma list or 'all' (default {','.join(MESSAGE_FIELDS)})")

    sub = add("tags", "#tag dictionary with message counts (most used first)")
    sub.add_argument("--filter", help="case-insensitive substring")
    sub.add_argument("--min-count", type=int, default=1)
    sub.add_argument("--sort", choices=("count", "name"), default="count")

    sub = add("download", "download the media files of specific messages (whole albums by default)")
    sub.add_argument("channel", help="source id, @username or exact title")
    sub.add_argument("telegram_ids", nargs="+", type=int, metavar="TELEGRAM_ID")
    sub.add_argument("--out", "-o", required=True, help="target directory (created if missing)")
    sub.add_argument("--no-album", action="store_true", help="only the named messages, not their album siblings")
    sub.add_argument("--media", "-m", type=lambda value: _media_list(value, DOWNLOAD_MEDIA), default=[], help=f"keep only {','.join(DOWNLOAD_MEDIA)}")
    sub.add_argument("--connections", type=int, default=8, help="parallel Telegram connections per file, 1-16 (default 8; 1 = sequential)")
    sub.add_argument("--parallel-files", type=int, default=1, help="files downloaded at once, 1-3 (default 1); total connections are capped at 16")
    return parser


def _option(args: argparse.Namespace, name: str, default: Any) -> Any:
    return getattr(args, name, default)


def _project(items: list[dict[str, Any]], fields: str | None, default: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
    for item in items:
        if "tags" in item:
            item["tags"] = backends.normalize_tags(item["tags"])
    if fields and fields.strip().lower() == "all":
        columns: list[str] = []
        for item in items:
            columns.extend(key for key in item if key not in columns)
        return items, columns
    columns = _csv(fields) if fields else default
    return [{key: item.get(key) for key in columns} for item in items], columns


def _filter(items: list[dict[str, Any]], needle: str | None, *keys: str) -> list[dict[str, Any]]:
    if not needle:
        return items
    lowered = needle.casefold()
    return [item for item in items if any(lowered in str(item.get(key) or "").casefold() for key in keys)]


def cmd_status(backend: Any, args: argparse.Namespace, progress: Progress) -> Result:
    return Result(backend.status())


def cmd_dialogs(backend: Any, args: argparse.Namespace, progress: Progress) -> Result:
    items = _filter(backend.dialogs(scan=args.scan), args.filter, "title", "username")
    columns = ["id", "kind", "username", "title"]
    return Result(items, rows=items, columns=columns)


def cmd_channels(backend: Any, args: argparse.Namespace, progress: Progress) -> Result:
    items = _filter(backend.channels(), args.filter, "title", "username")
    for item in items:
        item["full_history_synced"] = bool(item.get("full_history_synced"))
        item["auto_update_enabled"] = bool(item.get("auto_update_enabled"))
    columns = ["id", "username", "title", "message_count", "full_history_synced", "last_telegram_id", "synced_at"]
    return Result(items, rows=items, columns=columns)


def cmd_sync(backend: Any, args: argparse.Namespace, progress: Progress) -> Result:
    if not args.sources and not args.incremental:
        raise CliError("Name at least one SOURCE, or use --incremental to update every full-history source.", 2)
    limit = None if args.all else args.limit
    if limit is not None and not 1 <= limit <= 10000:
        raise CliError("--limit must be between 1 and 10000 (use --all for the whole history).", 2)

    def report(snapshot: dict[str, Any]) -> None:
        text, key = describe_sync(snapshot)
        progress.update(text, key)

    if isinstance(backend, backends.LocalBackend):
        job = backend.sync(args.sources, limit, args.incremental, on_progress=report)
    else:
        job = backend.sync(args.sources, limit, args.incremental)
        if args.wait and job.get("job_id"):
            job = backend.wait_sync(job["job_id"], report)
    progress.done()
    return Result(job, exit_code=EXIT_ERROR if job.get("state") == "failed" else 0)


def cmd_sync_status(backend: Any, args: argparse.Namespace, progress: Progress) -> Result:
    data = backend.sync_status(args.job_id)
    if args.job_id:
        return Result(data, rows=data.get("results") or [], columns=["channel_id", "title", "state", "processed", "stored_total", "error"])
    rows = [{key: job.get(key) for key in ("job_id", "state", "mode", "channels_completed", "channels_total", "messages_processed", "error")}
            for job in data.get("items", [])]
    return Result(data, rows=rows)


def cmd_search(backend: Any, args: argparse.Namespace, progress: Progress) -> Result:
    channel_ids = [int(backend.resolve_channel(ref)["id"]) for raw in args.channel for ref in _csv(raw)]
    if args.limit < 1:
        raise CliError("--limit must be positive.", 2)
    payload = {
        "query": args.query, "channel_ids": channel_ids, "media_types": args.media, "from_date": args.from_date,
        "until_date": args.until_date, "sort_order": args.sort, "bookmarked_only": args.bookmarked,
        "selected_tags": args.tag, "include_hidden_ads": args.include_hidden_ads,
    }
    items: list[dict[str, Any]] = []
    total = hidden = 0
    offset = args.offset
    while len(items) < args.limit:
        page = min(200, args.limit - len(items))
        response = backend.search({**payload, "limit": page, "offset": offset})
        batch = response.get("items", [])
        total = int(response.get("total", 0))
        hidden = int(response.get("hidden_ad_count", 0))
        items.extend(batch)
        offset += len(batch)
        if len(batch) < page or offset >= total:
            break
    rows, columns = _project(items, args.fields, SEARCH_FIELDS)
    data = {"query": args.query, "total": total, "count": len(rows), "offset": args.offset, "hidden_ad_count": hidden, "items": rows}
    return Result(data, rows=rows, columns=columns)


def cmd_messages(backend: Any, args: argparse.Namespace, progress: Progress) -> Result:
    data = backend.messages(
        args.channel, since_id=args.since_id, until_id=args.until_id, media_types=args.media,
        limit=args.limit, newest_first=args.newest_first,
    )
    rows, columns = _project(data.get("items", []), args.fields, MESSAGE_FIELDS)
    result = {"channel": data.get("channel"), "count": len(rows), "items": rows}
    if data.get("backend_note"):
        result["backend_note"] = data["backend_note"]
    return Result(result, rows=rows, columns=columns)


def cmd_tags(backend: Any, args: argparse.Namespace, progress: Progress) -> Result:
    data = backend.tags()
    counts = data.get("counts") or {}
    rows = [{"tag": tag, "count": int(counts.get(tag, 0))} for tag in data.get("tags", [])]
    rows = [row for row in _filter(rows, args.filter, "tag") if row["count"] >= args.min_count]
    rows.sort(key=(lambda row: (-row["count"], row["tag"])) if args.sort == "count" else (lambda row: row["tag"].casefold()))
    return Result({"dictionary_version": data.get("dictionary_version"), "count": len(rows), "items": rows}, rows=rows, columns=["tag", "count"])


def cmd_download(backend: Any, args: argparse.Namespace, progress: Progress) -> Result:
    def report(snapshot: dict[str, Any]) -> None:
        text, key = describe_download(snapshot)
        progress.update(text, key)

    if not 1 <= args.connections <= 16:
        raise CliError("--connections must be between 1 and 16.", 2)
    if not 1 <= args.parallel_files <= 3:
        raise CliError("--parallel-files must be between 1 and 3.", 2)
    job = backend.download(
        args.channel, args.telegram_ids, args.out, include_album=not args.no_album, media_types=args.media, on_progress=report,
        connections=args.connections, parallel_files=args.parallel_files,
    )
    progress.done()
    rows = job.get("results", [])
    failed = sum(1 for row in rows if row.get("state") == "failed")
    return Result(job, rows=rows, columns=["telegram_id", "index", "state", "media_type", "size", "file", "error"],
                  exit_code=EXIT_ERROR if job.get("state") == "failed" or failed else 0)


COMMANDS = {
    "status": cmd_status, "dialogs": cmd_dialogs, "channels": cmd_channels, "sync": cmd_sync,
    "sync-status": cmd_sync_status, "search": cmd_search, "messages": cmd_messages, "tags": cmd_tags,
    "download": cmd_download,
}


def _utf8(stream: TextIO) -> TextIO:
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass
    return stream


def main(argv: Sequence[str] | None = None, stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    out = stdout or _utf8(sys.stdout)
    err = stderr or _utf8(sys.stderr)
    parser = build_parser()
    try:
        with redirect_stdout(out), redirect_stderr(err):
            args = parser.parse_args(argv)
    except SystemExit as exit_:
        return int(exit_.code or 0)
    fmt = _option(args, "format", "json")
    progress = Progress(err, enabled=not _option(args, "quiet", False))
    backend = None
    try:
        backend = backends.select_backend(_option(args, "backend", "auto"), _option(args, "url", None), _option(args, "data_dir", None))
        result = COMMANDS[args.command](backend, args, progress)
        render(result, fmt, out)
        out.flush()
        return result.exit_code
    except CliError as error:
        progress.done()
        err.write(f"ts: error: {error}\n")
        return error.code
    except KeyboardInterrupt:
        err.write("ts: interrupted\n")
        return 130
    except Exception as error:  # unexpected: keep the traceback type, not secrets
        err.write(f"ts: error: {type(error).__name__}: {error}\n")
        return EXIT_ERROR
    finally:
        if backend is not None:
            backend.close()
