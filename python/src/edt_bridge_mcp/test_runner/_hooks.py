"""Internal facade hook lookup for preserving monkeypatch compatibility across refactored modules."""

from __future__ import annotations

import sys
from typing import TypeVar

T = TypeVar("T")


def facade_attr(module_name: str, attr: str, default: T) -> T:
    """Return ``attr`` from a loaded facade module if present, otherwise ``default``."""
    mod = sys.modules.get(module_name)
    if mod is None:
        return default
    return getattr(mod, attr, default)


class _PlaywrightUnavailableError(Exception):
    """Sentinel exception type used when optional playwright is not installed."""


def playwright_error_type() -> type[Exception]:
    """Return ``playwright.sync_api.Error`` when installed, otherwise a never-raised sentinel."""
    try:
        from playwright.sync_api import Error
        return Error
    except ImportError:
        return _PlaywrightUnavailableError
