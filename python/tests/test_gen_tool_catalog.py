"""Tests for scripts/gen-tool-catalog.py JDK auto-selection and strict exit codes."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import struct
import subprocess
import types
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "gen-tool-catalog.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("gen_tool_catalog_mod", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_fake_jdk(root: Path, major: int) -> Path:
    suf = ".exe" if os.name == "nt" else ""
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    (bin_dir / f"java{suf}").write_text("", encoding="utf-8")
    (bin_dir / f"javac{suf}").write_text("", encoding="utf-8")
    (root / "release").write_text(f'JAVA_VERSION="{major}.0.2"\n', encoding="utf-8")
    return root


def _make_class_bytes(major_class_version: int) -> bytes:
    return b"\xca\xfe\xba\xbe" + struct.pack(">HH", 0, major_class_version)


def test_detect_pool_java_level_reads_class_major_version(tmp_path):
    mod = _load_module()
    pool = tmp_path / "plugins"
    pool.mkdir()
    jar = pool / "com._1c.g5.v8.dt.core_1.0.0.20260101.jar"
    with zipfile.ZipFile(jar, "w") as zf:
        zf.writestr("com/_1c/g5/v8/dt/core/Probe.class", _make_class_bytes(69))
    assert mod.detect_pool_java_level(pool) == 25


def test_resolve_jdk_auto_selects_edt_jdk25_when_env_is_jdk17(tmp_path, monkeypatch):
    mod = _load_module()
    jdk17 = _make_fake_jdk(tmp_path / "jdk17", 17)
    comp_root = tmp_path / "pf" / "1C" / "1CE" / "components"
    jdk25 = _make_fake_jdk(comp_root / "axiom-jdk-full-25.0.2+12-x86_64", 25)

    env = {
        "JAVA_HOME": str(jdk17),
        "PATH": str(jdk17 / "bin"),
        "ProgramFiles": str(tmp_path / "pf"),
    }
    monkeypatch.setattr(mod, "_jdk_search_roots", lambda _env=None: [comp_root])

    java_exe, javac_exe = mod.resolve_jdk(None, 25, env)
    assert Path(java_exe).parent.parent == jdk25
    assert Path(javac_exe).parent.parent == jdk25


def test_resolve_jdk_rejects_explicit_too_old_jdk_home(tmp_path):
    mod = _load_module()
    jdk17 = _make_fake_jdk(tmp_path / "jdk17", 17)
    with pytest.raises(RuntimeError, match="Java 25\\+"):
        mod.resolve_jdk(jdk17, 25, {})


def _make_compiled_mcp_server(classes_dir: Path, major_class_version: int = 61) -> Path:
    target = classes_dir / "io" / "github" / "keyfire" / "edtbridge" / "mcp" / "McpServer.class"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(_make_class_bytes(major_class_version))
    return target


def test_main_propagates_nonzero_returncode_on_javac_and_java_failure(tmp_path, monkeypatch, capsys):
    mod = _load_module()
    jdk25 = _make_fake_jdk(tmp_path / "jdk25", 25)
    pool = tmp_path / "pool"
    pool.mkdir()
    classes = tmp_path / "classes"
    _make_compiled_mcp_server(classes)

    # 1. javac fails with exit code 2 -> main returns 2
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kwargs: types.SimpleNamespace(returncode=2),
    )
    rc = mod.main(["--jdk-home", str(jdk25), "--pool", str(pool), "--classes", str(classes)])
    assert rc == 2
    assert "javac failed with exit code 2" in capsys.readouterr().err

    # 2. javac succeeds (0), java fails with exit code 3 -> main returns 3
    outcomes = iter([0, 3])
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kwargs: types.SimpleNamespace(returncode=next(outcomes)),
    )
    rc2 = mod.main(["--jdk-home", str(jdk25), "--pool", str(pool), "--classes", str(classes)])
    assert rc2 == 3
    assert "java failed with exit code 3" in capsys.readouterr().err

    # 3. Both exit 0, but tools.json is not created -> main returns 1
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kwargs: types.SimpleNamespace(returncode=0),
    )
    rc3 = mod.main(["--jdk-home", str(jdk25), "--pool", str(pool), "--classes", str(classes)])
    assert rc3 == 1
    assert "did not produce tools.json" in capsys.readouterr().err


def test_main_reports_missing_compiled_classes_without_invoking_javac(tmp_path, monkeypatch, capsys):
    mod = _load_module()
    jdk25 = _make_fake_jdk(tmp_path / "jdk25", 25)
    pool = tmp_path / "pool"
    pool.mkdir()
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("must not invoke javac/java"))

    # Missing directory altogether (typical fresh git worktree).
    missing_dir = tmp_path / "no-build-bin"
    rc_missing = mod.main(["--jdk-home", str(jdk25), "--pool", str(pool), "--classes", str(missing_dir)])
    err_missing = capsys.readouterr().err
    assert rc_missing == 1
    assert "io.github.keyfire.edtbridge.mcp.McpServer" in err_missing
    assert "build-nomaven.ps1" in err_missing
    assert "build-nomaven.sh" in err_missing
    assert "ClassNotFoundException" not in err_missing

    # Empty directory without compiled McpServer.class.
    empty_dir = tmp_path / "empty-bin"
    empty_dir.mkdir()
    rc_empty = mod.main(["--jdk-home", str(jdk25), "--pool", str(pool), "--classes", str(empty_dir)])
    err_empty = capsys.readouterr().err
    assert rc_empty == 1
    assert "build-nomaven.ps1" in err_empty


def test_main_formats_class_not_found_from_java_without_raw_stacktrace(tmp_path, monkeypatch, capsys):
    mod = _load_module()
    jdk25 = _make_fake_jdk(tmp_path / "jdk25", 25)
    pool = tmp_path / "pool"
    pool.mkdir()
    classes = tmp_path / "classes"
    _make_compiled_mcp_server(classes)

    java_trace = (
        'Exception in thread "main" java.lang.ClassNotFoundException: '
        "io.github.keyfire.edtbridge.mcp.McpServer\n"
        "\tat java.base/jdk.internal.loader.BuiltinClassLoader.loadClass(BuiltinClassLoader.java:641)\n"
        "\tat ExportToolCatalog.main(ExportToolCatalog.java:8)\n"
    )
    outcomes = iter([
        types.SimpleNamespace(returncode=0, stdout="", stderr=""),
        types.SimpleNamespace(returncode=1, stdout="", stderr=java_trace),
    ])
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kwargs: next(outcomes))

    rc = mod.main(["--jdk-home", str(jdk25), "--pool", str(pool), "--classes", str(classes)])
    err = capsys.readouterr().err
    assert rc == 1
    assert "io.github.keyfire.edtbridge.mcp.McpServer" in err
    assert "build-nomaven.ps1" in err
    assert "build-nomaven.sh" in err
    assert 'Exception in thread "main"' not in err
    assert "BuiltinClassLoader" not in err
