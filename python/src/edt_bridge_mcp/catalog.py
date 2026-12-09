"""Versioned Java tool descriptors shipped with the wrapper for offline discovery."""
from importlib.resources import files
import json
from pathlib import Path

from . import __version__


def _catalog_file() -> Path | None:
    """Filesystem path to tool_catalog.json next to this module, when available."""
    candidate = Path(__file__).resolve().with_name("tool_catalog.json")
    return candidate if candidate.is_file() else None


def _is_dev_checkout() -> bool:
    """True when imported directly from a repository checkout (python/src/edt_bridge_mcp)."""
    package_dir = Path(__file__).resolve().parent
    return package_dir.parent.name == "src" and (package_dir.parent.parent / "pyproject.toml").is_file()


def _has_egg_info() -> bool:
    """True when editable build metadata (*.egg-info) is present next to the source package."""
    src_dir = Path(__file__).resolve().parent.parent
    return any(src_dir.glob("*.egg-info"))


def load_catalog() -> dict:
    """Read the raw tool_catalog.json payload next to this module."""
    local = _catalog_file()
    if local is not None:
        return json.loads(local.read_text(encoding="utf-8"))
    return json.loads(files(__package__).joinpath("tool_catalog.json").read_text(encoding="utf-8"))


def bridge_tools(*, allow_dev_mismatch: bool = False) -> list[dict]:
    catalog = load_catalog()
    if catalog["version"] != __version__:
        if _is_dev_checkout():
            if allow_dev_mismatch or not _has_egg_info():
                return catalog["tools"]
            raise RuntimeError(
                f"the bridge tool catalog version ({catalog['version']}) does not match "
                f"edt_bridge_mcp.__version__ ({__version__}) in this checkout; "
                "update it with scripts/gen-tool-catalog.py or reinstall with pip install -e python"
            )
        raise RuntimeError("the packaged bridge tool catalog does not match the wrapper version; "
                           "reinstall edt-bridge-mcp")
    return catalog["tools"]
