"""Thin application composition module for TeleScope."""

from __future__ import annotations

import os
from typing import Any

from telescope_core.api import create_app

__all__ = ["app", "create_app"]

_app: Any = None


def __getattr__(name: str) -> Any:
    """Create ``app`` on first access (``from app import app`` / ``uvicorn app:app``).

    A process-level ``TELESCOPE_DATA_DIR`` keeps browser and smoke-test
    instances independent from the user's long-lived archive; normal launches
    still use ./data. Importing this module alone (as the tests do) creates
    nothing and opens no runtime log.
    """

    global _app
    if name == "app":
        if _app is None:
            _app = create_app(os.environ.get("TELESCOPE_DATA_DIR") or None)
        return _app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
