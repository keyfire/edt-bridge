"""The wrapper version must be the one the package metadata reports.

0.5.0 fixed a two-release drift: `pyproject.toml` did not derive the version from the literal in
`__init__.py`, so `--version` and the MCP serverInfo both went on claiming 0.3.1 while the code had
long moved on. The plugin jar and the wrapper share one number, which makes a silent drift worse
than cosmetic - it is how you end up debugging the wrong build.
"""
import json
import re
from pathlib import Path

import pytest

from edt_bridge_mcp import __version__, catalog

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


def _is_editable_distribution(dist) -> bool:
    """True when importlib.metadata resolved an editable checkout rather than a built wheel."""
    dist_path = getattr(dist, "_path", None)
    if dist_path is not None:
        resolved = Path(dist_path).resolve()
        if resolved.name.endswith(".egg-info") and resolved.parent == (PYPROJECT.parent / "src").resolve():
            return True
    raw = dist.read_text("direct_url.json")
    if not raw:
        return False
    try:
        return bool(json.loads(raw).get("dir_info", {}).get("editable"))
    except ValueError:
        return False


def test_version_literal_is_a_release_number():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__), __version__


def test_pyproject_derives_the_version_from_the_package():
    """The single source of truth: setuptools must read the literal, not carry its own copy."""
    text = PYPROJECT.read_text(encoding="utf-8")
    assert 'dynamic = ["version"]' in text
    assert 'attr = "edt_bridge_mcp.__version__"' in text
    assert not re.search(r'^\s*version\s*=\s*"', text, re.MULTILINE), \
        "a literal version in pyproject.toml is exactly the drift this guards against"


def test_installed_metadata_matches_the_literal():
    metadata = pytest.importorskip("importlib.metadata")
    try:
        dist = metadata.distribution("edt-bridge-mcp")
    except metadata.PackageNotFoundError:
        pytest.skip("edt-bridge-mcp is not installed in this environment")
    if dist.version != __version__ and _is_editable_distribution(dist):
        pytest.skip(f"editable install metadata ({dist.version}) lags checkout ({__version__}); "
                    "refresh with pip install -e python")
    assert dist.version == __version__


def test_tool_catalog_version_matches_the_literal():
    payload = catalog.load_catalog()
    assert payload["version"] == __version__, (
        f"tool_catalog.json version ({payload['version']}) differs from __version__ ({__version__}); "
        "regenerate it with scripts/gen-tool-catalog.py"
    )


def test_bridge_tools_falls_back_in_dev_checkout_without_egg_info(monkeypatch):
    monkeypatch.setattr(catalog, "__version__", "9.9.9")
    monkeypatch.setattr(catalog, "_is_dev_checkout", lambda: True)
    monkeypatch.setattr(catalog, "_has_egg_info", lambda: False)

    tools = catalog.bridge_tools()
    assert any(tool["name"] == "edt_projects" for tool in tools)


def test_bridge_tools_rejects_catalog_mismatch_in_installed_package(monkeypatch):
    monkeypatch.setattr(catalog, "__version__", "9.9.9")
    monkeypatch.setattr(catalog, "_is_dev_checkout", lambda: False)

    with pytest.raises(RuntimeError, match="does not match the wrapper version; reinstall edt-bridge-mcp"):
        catalog.bridge_tools()
    with pytest.raises(RuntimeError, match="does not match the wrapper version; reinstall edt-bridge-mcp"):
        catalog.bridge_tools(allow_dev_mismatch=True)


def test_bridge_tools_dev_mismatch_reports_recovery_when_egg_info_exists(monkeypatch):
    monkeypatch.setattr(catalog, "__version__", "9.9.9")
    monkeypatch.setattr(catalog, "_is_dev_checkout", lambda: True)
    monkeypatch.setattr(catalog, "_has_egg_info", lambda: True)

    with pytest.raises(RuntimeError, match="pip install -e python"):
        catalog.bridge_tools()
    assert any(tool["name"] == "edt_projects" for tool in catalog.bridge_tools(allow_dev_mismatch=True))
