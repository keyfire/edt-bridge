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
