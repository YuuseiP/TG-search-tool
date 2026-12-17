"""Layered TeleScope backend package."""

from typing import Any

from .api import create_app

__all__ = ["app", "create_app"]


def __getattr__(name: str) -> Any:
    # ``app`` is created lazily by ``telescope_core.api`` on first access.
    if name == "app":
        from . import api

        return api.app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
