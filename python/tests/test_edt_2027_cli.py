"""Tests for EDT 2027.1+ headless CLI wrappers: change-platform-version, clean-refs, fix-form-ids."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from edt_bridge_mcp import cli, headless, server


def _fake_edt(root: Path, build_id: str) -> Path:
    cli_exe = root / "1cedtcli.exe"
    cfg = root / "configuration" / "config.ini"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(f"eclipse.buildId={build_id}\n", encoding="utf-8")
    cli_exe.write_bytes(b"")
    return cli_exe


# -- require_edt_min_version ---------------------------------------------------


def test_require_edt_min_version_checks_recorded_build(tmp_path):
    cli26 = _fake_edt(tmp_path / "edt26", "2026.2.2.21")
    cli27 = _fake_edt(tmp_path / "edt27", "2027.1.0.609")
    bare = tmp_path / "bare" / "1cedtcli.exe"
    bare.parent.mkdir()
    bare.write_bytes(b"")

    err26 = headless.require_edt_min_version(cli26, (2027, 1, 0), "change-platform-version")
    assert err26 is not None and "2027.1.0" in err26 and "2026.2.2" in err26
    assert headless.require_edt_min_version(cli27, (2027, 1, 0), "change-platform-version") is None
    assert headless.require_edt_min_version(bare, (2027, 1, 0), "change-platform-version") is None


# -- change-platform-version ---------------------------------------------------


def test_build_change_platform_version_command_options_and_validation():
    tokens = headless.build_change_platform_version_command(
        "Demo",
        target_version="8.5.1",
        strict_conversion=True,
        change_compatibility_mode=True,
        use_fast_ibcmd=True,
        extensions=["ExtA", "ExtB"],
    )
    assert tokens == [
        "changePlatformVersion", "--project", "Demo",
        "--target-version", "8.5.1",
        "--strict-conversion", "true",
        "--change-compatibility-mode", "true",
        "--use-fast-ibcmd", "true",
        "--extensions", "ExtA", "ExtB",
    ]
    assert headless.build_change_platform_version_command("Demo", resume=True) == [
        "changePlatformVersion", "--project", "Demo", "--resume", "true",
    ]
    assert headless.build_change_platform_version_command("Demo", discard=True) == [
        "changePlatformVersion", "--project", "Demo", "--discard", "true",
    ]
    assert headless.build_change_platform_version_command("Demo", target_version="8.5.1", with_extensions=True) == [
        "changePlatformVersion", "--project", "Demo", "--target-version", "8.5.1", "--with-extensions", "true",
    ]
    with pytest.raises(ValueError, match="requires --project"):
        headless.build_change_platform_version_command("", target_version="8.5.1")
    with pytest.raises(ValueError, match="mutually exclusive"):
        headless.build_change_platform_version_command("Demo", resume=True, discard=True)
    with pytest.raises(ValueError, match="requires --target-version"):
        headless.build_change_platform_version_command("Demo")
    with pytest.raises(ValueError, match="mutually exclusive"):
        headless.build_change_platform_version_command(
            "Demo", target_version="8.5.1", with_extensions=True, extensions=["ExtA"]
        )


def test_run_change_platform_version_rejects_old_edt_without_spawning(monkeypatch, tmp_path):
    cli26 = _fake_edt(tmp_path / "edt26", "2026.2.2.21")
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(headless, "run_cli_command", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("spawned")))

    result = headless.run_change_platform_version(cli26, ws, "Demo", target_version="8.5.1")
    assert result["ok"] is False
    assert "2027.1.0" in result["error"]


def test_cli_change_platform_version_forwards_flags(monkeypatch, tmp_path, capsys):
    cli27 = _fake_edt(tmp_path / "edt27", "2027.1.0.609")
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(server.Backend, "_find_cli", lambda _self: cli27)
    seen = {}

    def fake_run(cli_exe, workspace, tokens, *, timeout, vmargs, env=None):
        seen["tokens"] = tokens
        seen["timeout"] = timeout
        return {
            "ok": True, "timedOut": False, "exitCode": 0, "timeoutSeconds": timeout,
            "command": tokens, "workspace": str(workspace), "edtInstall": str(cli_exe.parent),
            "stdout": "OK", "stderr": "",
        }

    monkeypatch.setattr(headless, "run_cli_command", fake_run)
    rc = cli.run("change-platform-version", [
        "--workspace", str(ws), "--project", "Demo", "--target-version", "8.5.1",
        "--use-fast-ibcmd", "--extension", "ExtA", "--json",
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["project"] == "Demo"
    assert seen["tokens"] == [
        "changePlatformVersion", "--project", "Demo", "--target-version", "8.5.1",
        "--use-fast-ibcmd", "true", "--extensions", "ExtA",
    ]


# -- clean-refs ----------------------------------------------------------------


def test_build_and_run_clean_refs_defaults_to_dry_run(monkeypatch, tmp_path, capsys):
    assert headless.build_clean_refs_command("Demo") == ["experimental:clean-refs", "--dry-run", "true", "Demo"]
    assert headless.build_clean_refs_command("Demo", apply=True, verbose=True, clean_spreadsheets=True) == [
        "experimental:clean-refs", "--verbose", "true", "--clean-spreadsheets", "true", "Demo"
    ]
    with pytest.raises(ValueError, match="requires --project"):
        headless.build_clean_refs_command("")

    cli27 = _fake_edt(tmp_path / "edt27", "2027.1.0.609")
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(server.Backend, "_find_cli", lambda _self: cli27)
    monkeypatch.setattr(
        headless, "run_cli_command",
        lambda cli_exe, workspace, tokens, *, timeout, vmargs, env=None: {
            "ok": True, "timedOut": False, "exitCode": 0, "timeoutSeconds": timeout,
            "command": tokens, "workspace": str(workspace), "edtInstall": str(cli_exe.parent),
            "stdout": "", "stderr": "",
        },
    )

    rc_dry = cli.run("clean-refs", ["--workspace", str(ws), "--project", "Demo", "--json"])
    assert rc_dry == 0
    out_dry = json.loads(capsys.readouterr().out)
    assert out_dry["dryRun"] is True and out_dry["applied"] is False

    rc_apply = cli.run("clean-refs", ["--workspace", str(ws), "--project", "Demo", "--apply", "--verbose"])
    assert rc_apply == 0
    out_apply = json.loads(capsys.readouterr().out)
    assert out_apply["dryRun"] is False and out_apply["applied"] is True
    assert "--dry-run" not in out_apply["command"]


# -- fix-form-ids --------------------------------------------------------------


def test_fix_form_ids_temp_workspace_and_cli(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("EDT_BRIDGE_WORKSPACE", raising=False)
    assert headless.build_fix_form_ids_command(project="Demo") == ["fix-form-element-ids", "--project-name", "Demo"]
    proj = tmp_path / "DemoProj"
    proj.mkdir()
    assert headless.build_fix_form_ids_command(project_path=proj) == ["fix-form-element-ids", "--project", str(proj)]
    with pytest.raises(ValueError, match="exactly one"):
        headless.build_fix_form_ids_command(project="Demo", project_path=proj)

    cli27 = _fake_edt(tmp_path / "edt27", "2027.1.0.609")
    monkeypatch.setattr(server.Backend, "_find_cli", lambda _self: cli27)
    seen = {}

    def fake_run(cli_exe, workspace, tokens, *, timeout, vmargs, env=None):
        seen["ws"] = Path(workspace)
        seen["existed"] = Path(workspace).is_dir()
        return {
            "ok": True, "timedOut": False, "exitCode": 0, "timeoutSeconds": timeout,
            "command": tokens, "workspace": str(workspace), "edtInstall": str(cli_exe.parent),
            "stdout": "Fixed", "stderr": "",
        }

    monkeypatch.setattr(headless, "run_cli_command", fake_run)
    rc = cli.run("fix-form-ids", ["--project-path", str(proj), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["temporaryWorkspace"] is True
    assert seen["existed"] is True
    assert not seen["ws"].exists()
