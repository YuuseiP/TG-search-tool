"""External Telegram boundary with a strict saved-proxy policy."""

from __future__ import annotations

import asyncio
import os
import sqlite3
from contextlib import closing, suppress
from pathlib import Path
from typing import Any, Awaitable, Callable, Protocol

from .observability import network_logger


class GatewayError(RuntimeError):
    """An external gateway failure with no credential-bearing detail."""


class TelegramGateway(Protocol):
    async def status(self, config: dict[str, Any]) -> dict[str, Any]: ...

    async def send_code(self, config: dict[str, Any]) -> dict[str, Any]: ...

    async def verify(self, config: dict[str, Any], code: str, password: str | None) -> dict[str, Any]: ...

    async def scan_dialogs(self, config: dict[str, Any]) -> list[dict[str, Any]]: ...

    async def iter_messages(self, dialog: dict[str, Any], limit: int | None, min_id: int = 0, max_id: int = 0): ...

    async def preview_image(self, config: dict[str, Any], channel_id: int, telegram_id: int) -> tuple[bytes, str]: ...

    async def video_thumbnail(self, config: dict[str, Any], channel_id: int, telegram_id: int) -> tuple[bytes, str]: ...

    async def close(self) -> None: ...


def public_gateway_error(error: BaseException) -> str:
    """Map arbitrary client errors to messages that cannot contain secrets."""

    if isinstance(error, sqlite3.OperationalError) and "locked" in str(error).casefold():
        return "Telegram session is in use by another TeleScope window. Close the duplicate window and try again."
    if isinstance(error, (asyncio.TimeoutError, TimeoutError, OSError)):
        return "Telegram connection timed out; check the saved Clash proxy."
    return "Telegram gateway request failed. Check the saved connection settings."


def gateway_error_code(error: BaseException) -> str:
    """Return a diagnostic category without putting connection settings in logs."""

    if isinstance(error, sqlite3.OperationalError) and "locked" in str(error).casefold():
        return "session_database_locked"
    if isinstance(error, sqlite3.OperationalError):
        return "session_database_error"
    if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
        return "connection_timeout"
    if isinstance(error, OSError):
        return "connection_os_error"
    return type(error).__name__


def is_recoverable_history_error(error: BaseException) -> bool:
    """Identify connection resets that are safe to resume from the last ID."""

    if isinstance(error, (asyncio.TimeoutError, TimeoutError, OSError)):
        return True
    message = str(error).casefold()
    return any(marker in message for marker in (
        "wrong session id", "server closed the connection", "0 bytes read",
        "connection reset", "connection aborted", "incompleteread",
    ))


class RealTelegramGateway:
    """Telethon adapter; every connection is constructed with saved proxy data."""

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir)
        self.client: Any = None
        self.phone_code_hash: str | None = None
        self._active_config: dict[str, Any] = {}
        self._client_key: tuple[Any, ...] | None = None
        self._authorized = False

    def local_status(self, config: dict[str, Any]) -> dict[str, Any]:
        """Return startup-safe state without opening a Telegram connection."""

        return {
            "configured": bool(config.get("api_id") and config.get("api_hash")),
            "authorized": self._authorized,
            "session_saved": self.session_saved(),
        }

    def session_saved(self) -> bool:
        """Check for an authorized persistent Telethon session without network I/O."""

        path = self.data_dir / "telegram.session"
        if not path.is_file() or path.stat().st_size == 0:
            return False
        try:
            with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=0.05)) as database:
                row = database.execute("SELECT auth_key FROM sessions LIMIT 1").fetchone()
            return bool(row and row[0])
        except (OSError, sqlite3.Error):
            # A locked session is still a saved session. Keep its UI state and
            # let the normal restore request retry when the local lock clears.
            return True

    def _ensure_session_unlocked(self) -> None:
        """Raise sqlite's 'database is locked' immediately if another writer owns the session."""

        path = self.data_dir / "telegram.session"
        if not path.is_file():
            return
        database = sqlite3.connect(str(path), timeout=0, isolation_level=None)
        try:
            database.execute("BEGIN IMMEDIATE")
            database.execute("ROLLBACK")
        finally:
            database.close()

    @staticmethod
    def proxy_from_config(config: dict[str, Any]) -> tuple[Any, ...]:
        proxy_type = str(config.get("proxy_type") or "socks5").lower()
        host = str(config.get("proxy_host") or "").strip()
        port = config.get("proxy_port")
        if proxy_type not in {"socks5", "http"} or not host or not port:
            raise GatewayError("A saved Clash proxy is required.")
        try:
            port = int(port)
        except (TypeError, ValueError) as error:
            raise GatewayError("The saved Clash proxy port is invalid.") from error
        if not 1 <= port <= 65535:
            raise GatewayError("The saved Clash proxy port is invalid.")
        username = str(config.get("proxy_username") or "").strip() or None
        password = config.get("proxy_password") or None
        return (proxy_type, host, port, username, password, True)

    async def _connect(self, config: dict[str, Any]) -> Any:
        self._active_config = dict(config)
        if not config.get("api_id") or not config.get("api_hash"):
            raise GatewayError("Telegram API settings are incomplete.")
        proxy = self.proxy_from_config(config)
        client_key = (int(config["api_id"]), str(config["api_hash"]), proxy)
        try:
            from telethon import TelegramClient

            if self.client is not None and self._client_key != client_key:
                with suppress(Exception):
                    await self.client.disconnect()
                self.client = None
                self._client_key = None
            if self.client is None:
                self.data_dir.mkdir(parents=True, exist_ok=True)
                # Telethon opens its session with sqlite's 5s busy wait on the
                # event loop; fail fast instead when another process holds it.
                self._ensure_session_unlocked()
                self.client = TelegramClient(
                    str(self.data_dir / "telegram"), int(config["api_id"]), str(config["api_hash"]),
                    proxy=proxy, connection_retries=2, retry_delay=1, timeout=12,
                )
                self._client_key = client_key
            connected = self.client.is_connected()
            if not connected:
                network_logger().info("telegram_connect_start proxy_type=%s proxy_port=%s", proxy[0], proxy[2])
                await asyncio.wait_for(self.client.connect(), timeout=15)
                network_logger().info("telegram_connect_ready")
            return self.client
        except GatewayError:
            raise
        except Exception as error:
            with suppress(Exception):
                if self.client is not None:
                    await self.client.disconnect()
            self.client = None
            self._client_key = None
            network_logger().warning("telegram_connect_failed reason=%s", gateway_error_code(error))
            raise GatewayError(public_gateway_error(error)) from error

    async def _discard_client(self) -> None:
        """Discard protocol state after a transport reset before reconnecting."""

        if self.client is not None:
            with suppress(Exception):
                await self.client.disconnect()
        self.client = None
        self._client_key = None

    async def status(self, config: dict[str, Any]) -> dict[str, Any]:
        if not config.get("api_id") or not config.get("api_hash"):
            return {"configured": False, "authorized": False, "session_saved": self.session_saved()}
        try:
            client = await self._connect(config)
            self._authorized = bool(await client.is_user_authorized())
            return {"configured": True, "authorized": self._authorized, "session_saved": self.session_saved()}
        except Exception:
            return {"configured": True, "authorized": False, "session_saved": self.session_saved()}

    async def send_code(self, config: dict[str, Any]) -> dict[str, Any]:
        try:
            network_logger().info("telegram_send_code_start")
            client = await self._connect(config)
            self._authorized = bool(await client.is_user_authorized())
            if self._authorized:
                return {"authorized": True, "sent": False}
            sent = await asyncio.wait_for(client.send_code_request(config["phone"]), timeout=15)
            self.phone_code_hash = sent.phone_code_hash
            network_logger().info("telegram_send_code_ready")
            return {"authorized": False, "sent": True}
        except GatewayError:
            network_logger().warning("telegram_send_code_failed type=gateway")
            raise
        except Exception as error:
            network_logger().warning("telegram_send_code_failed type=%s", type(error).__name__)
            raise GatewayError(public_gateway_error(error)) from error

    async def verify(self, config: dict[str, Any], code: str, password: str | None) -> dict[str, Any]:
        try:
            network_logger().info("telegram_verify_start has_password=%s", bool(password))
            client = await self._connect(config)
            try:
                await asyncio.wait_for(
                    client.sign_in(phone=config["phone"], code=code, phone_code_hash=self.phone_code_hash), timeout=15
                )
            except Exception as error:
                from telethon.errors import SessionPasswordNeededError

                if isinstance(error, SessionPasswordNeededError) and password:
                    await asyncio.wait_for(client.sign_in(password=password), timeout=15)
                else:
                    raise GatewayError("Telegram verification failed.") from error
            self._authorized = True
            return {"authorized": True}
        except GatewayError:
            network_logger().warning("telegram_verify_failed type=gateway")
            raise
        except Exception as error:
            network_logger().warning("telegram_verify_failed type=%s", type(error).__name__)
            raise GatewayError(public_gateway_error(error)) from error

    async def scan_dialogs(self, config: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            client = await self._connect(config)
            if not await client.is_user_authorized():
                raise GatewayError("Telegram login is required.")
            items: list[dict[str, Any]] = []
            async for dialog in client.iter_dialogs():
                entity = dialog.entity
                if not (getattr(entity, "broadcast", False) or getattr(entity, "megagroup", False)):
                    continue
                items.append({
                    "id": int(entity.id), "title": str(dialog.name or entity.id),
                    "username": getattr(entity, "username", None),
                    "kind": "channel" if getattr(entity, "broadcast", False) else "group",
                })
            return sorted(items, key=lambda item: item["title"].casefold())
        except GatewayError:
            raise
        except Exception as error:
            raise GatewayError(public_gateway_error(error)) from error

    async def iter_messages(self, dialog: dict[str, Any], limit: int | None, min_id: int = 0, max_id: int = 0):
        """Read history with bounded reconnects and lossless archive deduplication."""

        remaining = limit
        window_max_id = max_id
        resume_max_id = window_max_id
        retries = 0
        while remaining is None or remaining > 0:
            try:
                client = await self._connect(getattr(self, "_active_config", {}))
                entity = await client.get_entity(dialog["id"])
                stream = client.iter_messages(entity, limit=remaining, min_id=min_id or 0, max_id=resume_max_id or 0)
                async for message in stream:
                    message_id = int(getattr(message, "id", 0) or 0)
                    if message_id:
                        resume_max_id = message_id
                    if remaining is not None:
                        remaining -= 1
                    yield message
                return
            except GatewayError:
                raise
            except Exception as error:
                if retries >= 2 or not is_recoverable_history_error(error):
                    network_logger().warning("telegram_history_failed channel_id=%s reason=%s", dialog["id"], gateway_error_code(error))
                    raise GatewayError(public_gateway_error(error)) from error
                retries += 1
                network_logger().warning(
                    "telegram_history_retry channel_id=%s retry=%s restart_window=%s reason=%s",
                    dialog["id"], retries, bool(resume_max_id), gateway_error_code(error),
                )
                # The caller commits message batches. A message yielded just
                # before a broken connection may still be waiting in memory,
                # so restart this window and let the unique archive key dedupe
                # it instead of advancing past an uncommitted message.
                resume_max_id = window_max_id
                remaining = limit
                await self._discard_client()
                await asyncio.sleep(retries)

    async def preview_image(self, config: dict[str, Any], channel_id: int, telegram_id: int) -> tuple[bytes, str]:
        """Fetch one visible Telegram photo into memory only; never write media to disk."""

        try:
            network_logger().info("telegram_preview_start channel_id=%s", channel_id)
            client = await self._connect(config)
            if not await client.is_user_authorized():
                raise GatewayError("Telegram login is required.")
            entity = await client.get_entity(channel_id)
            message = await asyncio.wait_for(client.get_messages(entity, ids=telegram_id), timeout=15)
            # Archived "image" records can be Telegram photos or image
            # documents. RichMessage posts keep their photos in a separate
            # list and leave the legacy `media` field empty.
            rich = getattr(message, "rich_message", None) if message is not None else None
            photos = getattr(rich, "photos", None) if rich is not None else None
            target = photos[0] if isinstance(photos, (list, tuple)) and photos else message
            if target is None or (target is message and not getattr(message, "media", None)):
                raise GatewayError("The requested Telegram image is unavailable.")
            content = await asyncio.wait_for(client.download_media(target, file=bytes), timeout=30)
            if not isinstance(content, bytes) or not content:
                raise GatewayError("The requested Telegram image is unavailable.")
            network_logger().info("telegram_preview_ready channel_id=%s bytes=%s", channel_id, len(content))
            return content, "image/jpeg"
        except GatewayError as error:
            network_logger().warning("telegram_preview_failed type=gateway reason=%s", str(error))
            raise
        except Exception as error:
            network_logger().warning("telegram_preview_failed type=%s", type(error).__name__)
            raise GatewayError(public_gateway_error(error)) from error

    async def video_thumbnail(self, config: dict[str, Any], channel_id: int, telegram_id: int) -> tuple[bytes, str]:
        """Fetch Telegram's largest available thumbnail, never the video payload."""

        try:
            network_logger().info("telegram_thumbnail_start channel_id=%s", channel_id)
            client = await self._connect(config)
            if not await client.is_user_authorized():
                raise GatewayError("Telegram login is required.")
            entity = await client.get_entity(channel_id)
            message = await asyncio.wait_for(client.get_messages(entity, ids=telegram_id), timeout=15)
            if message is None or not getattr(message, "media", None):
                raise GatewayError("The requested Telegram video thumbnail is unavailable.")
            # ``thumb=-1`` selects the largest thumbnail rendition. ``thumb=0``
            # selected the tiny placeholder layer responsible for blurry cards.
            content = await asyncio.wait_for(client.download_media(message, file=bytes, thumb=-1), timeout=20)
            if not isinstance(content, bytes) or not content:
                raise GatewayError("The requested Telegram video thumbnail is unavailable.")
            network_logger().info("telegram_thumbnail_ready channel_id=%s bytes=%s", channel_id, len(content))
            return content, "image/jpeg"
        except GatewayError as error:
            network_logger().warning("telegram_thumbnail_failed type=gateway reason=%s", str(error))
            raise
        except Exception as error:
            network_logger().warning("telegram_thumbnail_failed type=%s", type(error).__name__)
            raise GatewayError(public_gateway_error(error)) from error

    @staticmethod
    def _media_descriptors(message: Any, channel_id: int) -> list[dict[str, Any]]:
        """Describe the downloadable files of one message (never link previews)."""

        from .storage import _document_media_type, _message_date, _rich_message_text

        try:
            from telethon.tl.custom.file import File
            from telethon.tl.types import MessageMediaDocument, MessageMediaPhoto
        except ImportError:  # pragma: no cover - telethon is a hard dependency
            return []
        text = str(getattr(message, "message", "") or "") or _rich_message_text(message)
        grouped_id = getattr(message, "grouped_id", None)
        base = {
            "channel_id": int(channel_id),
            "telegram_id": int(message.id),
            "grouped_id": str(grouped_id) if grouped_id else None,
            "text": text,
            "sent_at": _message_date(getattr(message, "date", None)),
        }
        targets: list[tuple[Any, str]] = []
        media = getattr(message, "media", None)
        if isinstance(media, MessageMediaDocument) and getattr(media, "document", None) is not None:
            targets.append((media.document, _document_media_type(media.document)))
        elif isinstance(media, MessageMediaPhoto) and getattr(media, "photo", None) is not None:
            targets.append((media.photo, "image"))
        rich = getattr(message, "rich_message", None)
        if not targets and rich is not None:
            for photo in getattr(rich, "photos", None) or []:
                targets.append((photo, "image"))
            for document in getattr(rich, "documents", None) or []:
                targets.append((document, _document_media_type(document)))
        items: list[dict[str, Any]] = []
        for index, (target, media_type) in enumerate(targets):
            info = File(target)
            name = info.name
            if not name and media_type == "audio":
                parts = [str(value) for value in (info.performer, info.title) if value]
                name = " - ".join(parts) or None
            items.append({
                **base, "index": index, "media_type": media_type, "file_name": name,
                "mime_type": info.mime_type, "ext": info.ext, "size": info.size, "handle": target,
            })
        return items

    async def resolve_media(
        self, config: dict[str, Any], channel_id: int, telegram_ids: list[int], include_album: bool = True,
    ) -> dict[str, Any]:
        """Look up the requested messages (and their album siblings) on Telegram."""

        try:
            client = await self._connect(config)
            if not await client.is_user_authorized():
                raise GatewayError("Telegram login is required.")
            entity = await client.get_entity(int(channel_id))
            requested = list(dict.fromkeys(int(value) for value in telegram_ids))
            fetched = await asyncio.wait_for(client.get_messages(entity, ids=requested), timeout=60)
            messages: dict[int, Any] = {}
            missing: list[int] = []
            for telegram_id, message in zip(requested, fetched or []):
                if message is None or getattr(message, "id", None) is None:
                    missing.append(telegram_id)
                else:
                    messages[int(message.id)] = message
            groups = {getattr(message, "grouped_id", None) for message in messages.values()} - {None}
            if include_album and groups:
                # A Telegram album holds at most ten consecutive messages.
                window = sorted({
                    candidate for message in messages.values() if getattr(message, "grouped_id", None)
                    for candidate in range(int(message.id) - 9, int(message.id) + 10) if candidate > 0
                } - set(messages))
                if window:
                    siblings = await asyncio.wait_for(client.get_messages(entity, ids=window), timeout=60)
                    for message in siblings or []:
                        if message is not None and getattr(message, "grouped_id", None) in groups:
                            messages[int(message.id)] = message
            items: list[dict[str, Any]] = []
            no_media: list[int] = []
            for telegram_id in sorted(messages):
                found = self._media_descriptors(messages[telegram_id], int(channel_id))
                if found:
                    items.extend(found)
                elif telegram_id in requested:
                    no_media.append(telegram_id)
            network_logger().info("telegram_media_resolved channel_id=%s files=%s", channel_id, len(items))
            return {"items": items, "missing": missing, "no_media": no_media}
        except GatewayError:
            raise
        except Exception as error:
            network_logger().warning("telegram_media_resolve_failed type=%s", type(error).__name__)
            raise GatewayError(public_gateway_error(error)) from error

    async def _refresh_media_handle(self, client: Any, item: Any) -> Any:
        """Re-read one message after Telegram expired its file reference."""

        channel_id = int(item.channel_id if hasattr(item, "channel_id") else item["channel_id"])
        telegram_id = int(item.telegram_id if hasattr(item, "telegram_id") else item["telegram_id"])
        index = int((item.index if hasattr(item, "index") else item.get("index")) or 0)
        entity = await client.get_entity(channel_id)
        message = await asyncio.wait_for(client.get_messages(entity, ids=telegram_id), timeout=30)
        found = self._media_descriptors(message, channel_id) if message is not None else []
        if index >= len(found):
            raise GatewayError("The requested Telegram media is unavailable.")
        handle = found[index]["handle"]
        if hasattr(item, "handle"):
            item.handle = handle
        return handle

    async def _open_senders(self, client: Any, dc_id: int, count: int) -> list[Any]:
        """Open ``count`` extra MTProto connections to the file's DC.

        Same DC: reuse the session's auth key. Other DC: export the
        authorization once, import it on the first new connection and share
        that connection's freshly generated key with the rest.
        """

        from telethon.network import MTProtoSender
        from telethon.tl import functions
        from telethon.tl.alltlobjects import LAYER

        dc = await client._get_dc(dc_id)
        same_dc = int(dc_id) == int(client.session.dc_id)
        base = client._init_request

        def init(query: Any) -> Any:
            return functions.InvokeWithLayerRequest(LAYER, functions.InitConnectionRequest(
                api_id=base.api_id, device_model=base.device_model, system_version=base.system_version,
                app_version=base.app_version, system_lang_code=base.system_lang_code, lang_pack=base.lang_pack,
                lang_code=base.lang_code, query=query, proxy=base.proxy, params=getattr(base, "params", None),
            ))

        async def open_one(auth_key: Any, query: Any) -> Any:
            sender = MTProtoSender(auth_key, loggers=client._log, retries=2, delay=1)
            try:
                await asyncio.wait_for(sender.connect(client._connection(
                    dc.ip_address, dc.port, dc.id, loggers=client._log, proxy=client._proxy,
                    local_addr=getattr(client, "_local_addr", None),
                )), timeout=30)
                await asyncio.wait_for(sender.send(init(query)), timeout=30)
                return sender
            except BaseException:
                with suppress(Exception):
                    await sender.disconnect()
                raise

        if same_dc:
            first_query = functions.help.GetConfigRequest()
            first_key = client.session.auth_key
        else:
            exported = await client(functions.auth.ExportAuthorizationRequest(int(dc_id)))
            first_query = functions.auth.ImportAuthorizationRequest(id=exported.id, bytes=exported.bytes)
            first_key = None
        first = await open_one(first_key, first_query)
        results = await asyncio.gather(
            *(open_one(first.auth_key, functions.help.GetConfigRequest()) for _ in range(max(0, count - 1))),
            return_exceptions=True,
        )
        senders = [first] + [value for value in results if not isinstance(value, BaseException)]
        failed = sum(1 for value in results if isinstance(value, BaseException))
        network_logger().info("telegram_parallel_senders dc=%s same_dc=%s opened=%s failed=%s", dc_id, same_dc, len(senders), failed)
        return senders

    async def _parallel_document(
        self, client: Any, document: Any, size: int, stream: Any, start: int, progress: Any, connections: int,
    ) -> None:
        from telethon import utils
        from telethon.tl import functions

        from .transfer import CHUNK_SIZE, parallel_fetch

        dc_id, location = utils.get_input_location(document)
        senders = await self._open_senders(client, int(dc_id or client.session.dc_id), connections)

        def fetcher(sender: Any):
            async def fetch(offset: int, limit: int) -> bytes:
                result = await sender.send(functions.upload.GetFileRequest(
                    location=location, offset=offset, limit=limit, precise=False, cdn_supported=False,
                ))
                return bytes(getattr(result, "bytes", b"") or b"")
            return fetch

        try:
            await parallel_fetch([fetcher(sender) for sender in senders], size, stream, start=start, progress=progress, chunk=CHUNK_SIZE)
        finally:
            await asyncio.gather(*(sender.disconnect() for sender in senders), return_exceptions=True)

    async def _single_document(self, client: Any, document: Any, size: int | None, stream: Any, start: int, progress: Any) -> None:
        """One connection, resumable: Telethon's own iterator from ``start``."""

        received = start
        async for piece in client.iter_download(document, offset=start, request_size=512 * 1024, file_size=size):
            stream.write(piece)
            received += len(piece)
            if progress is not None:
                outcome = progress(received, size)
                if hasattr(outcome, "__await__"):
                    await outcome
        stream.flush()

    async def download_media_item(
        self, config: dict[str, Any], item: Any, path: str, progress: Callable[..., Any] | None = None,
        options: dict[str, Any] | None = None,
    ) -> str:
        """Write one resolved file into ``path`` (a ``.part`` file the caller renames).

        Documents resume from an existing ``.part`` (rounded down to 1 MiB) and
        use several connections in parallel; any failure falls back to one
        connection continuing from the last contiguous byte written.
        """

        from .transfer import DEFAULT_CONNECTIONS, PARALLEL_MIN_SIZE, aligned_resume_offset

        options = options or {}
        connections = int(options.get("connections") or DEFAULT_CONNECTIONS)
        handle = item.handle if hasattr(item, "handle") else item["handle"]
        size = item.size if hasattr(item, "size") else item.get("size")
        try:
            from telethon.errors import FileReferenceExpiredError
            from telethon.tl.types import Document

            client = await self._connect(config)
            if not isinstance(handle, Document) or not size:
                with open(path, "wb") as stream:
                    try:
                        await client.download_media(handle, file=stream, progress_callback=progress)
                    except FileReferenceExpiredError:
                        stream.seek(0)
                        stream.truncate()
                        handle = await self._refresh_media_handle(client, item)
                        await client.download_media(handle, file=stream, progress_callback=progress)
                return path

            existing = os.path.getsize(path) if os.path.isfile(path) else 0
            start = aligned_resume_offset(existing, int(size))
            if start:
                network_logger().info("telegram_media_resume bytes=%s of=%s", start, size)
            with open(path, "r+b" if start else "wb") as stream:
                stream.seek(start)
                stream.truncate()
                if start and progress is not None:
                    outcome = progress(start, size)
                    if hasattr(outcome, "__await__"):
                        await outcome
                refreshed = False
                while True:
                    position = stream.tell()
                    try:
                        if connections > 1 and int(size) - position >= PARALLEL_MIN_SIZE:
                            try:
                                await self._parallel_document(client, handle, int(size), stream, position, progress, connections)
                                return path
                            except FileReferenceExpiredError:
                                raise
                            except Exception as error:
                                network_logger().warning(
                                    "telegram_parallel_download_fallback reason=%s written=%s", type(error).__name__, stream.tell(),
                                )
                                stream.seek(stream.tell())
                        position = stream.tell()
                        await self._single_document(client, handle, int(size), stream, position, progress)
                        return path
                    except FileReferenceExpiredError:
                        if refreshed:
                            raise
                        refreshed = True
                        handle = await self._refresh_media_handle(client, item)
        except GatewayError:
            raise
        except Exception as error:
            network_logger().warning("telegram_media_download_failed type=%s", type(error).__name__)
            raise GatewayError(public_gateway_error(error)) from error

    async def sync(
        self,
        dialogs: list[dict[str, Any]],
        limit: int | None,
        on_message: Callable[[dict[str, Any], Any], Awaitable[None]],
        should_cancel: Callable[[], bool] | None = None,
    ) -> None:
        # This method is useful to fakes and keeps all Telethon iteration inside
        # the gateway boundary. The service normally uses iter_messages so each
        # channel can be persisted independently and resumed.
        config: dict[str, Any] = getattr(self, "_active_config", {})
        client = await self._connect(config)
        for dialog in dialogs:
            if should_cancel and should_cancel():
                raise asyncio.CancelledError
            entity = await client.get_entity(dialog["id"])
            async for message in client.iter_messages(entity, limit=limit):
                if should_cancel and should_cancel():
                    raise asyncio.CancelledError
                await on_message(dialog, message)

    async def close(self) -> None:
        if self.client is not None:
            with suppress(Exception):
                await self.client.disconnect()
            self.client = None
            self._client_key = None

    async def reset(self) -> None:
        """Drop the cached Telethon client after connection settings change."""

        await self.close()
