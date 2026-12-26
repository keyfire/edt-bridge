"""Tests for platform_cli: platform binary discovery, `check` (ibcmd) and `run-update` (1cv8)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from edt_bridge_mcp import cli, headless, platform_cli


def _make_fake_bin(root: Path, version: str, *executables: str) -> Path:
    bin_dir = root / version / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for exe in executables:
        (bin_dir / exe).write_text("", encoding="utf-8", newline="")
    return bin_dir


def test_find_platform_executable_prefers_explicit_then_env_then_highest_version(tmp_path):
    explicit = _make_fake_bin(tmp_path / "explicit", "8.5.1.100", "ibcmd.exe", "ibcmd")
    found, err = platform_cli.find_platform_executable("ibcmd", platform_bin=explicit, environ={})
    assert err is None and found.parent == explicit

    env_dir = _make_fake_bin(tmp_path / "env", "8.5.1.200", "ibcmd.exe", "ibcmd")
    found, err = platform_cli.find_platform_executable(
        "ibcmd", environ={"EDT_BRIDGE_TEST_PLATFORM": str(env_dir)}, search_roots=[]
    )
    assert err is None and found.parent == env_dir

    scan_root = tmp_path / "1cv8"
    _make_fake_bin(scan_root, "8.3.25.1200", "ibcmd.exe", "ibcmd")
    newest = _make_fake_bin(scan_root, "8.5.1.1529", "ibcmd.exe", "ibcmd")
    _make_fake_bin(scan_root, "8.5.1.1600", "1cv8.exe", "1cv8")  # lacks ibcmd
    found, err = platform_cli.find_platform_executable(
        "ibcmd", environ={}, search_roots=[scan_root]
    )
    assert err is None and found.parent == newest.resolve()


def test_run_platform_process_closes_stdin_and_kills_tree_on_timeout(monkeypatch):
    captured = {}
    killed = []

    class _FakeProc:
        pid = 43210
        returncode = None
        stdout = None

        def communicate(self, timeout=None):
            if not killed:
                raise subprocess.TimeoutExpired("ibcmd", timeout)
            return b"partial secret123 output", None

        def kill(self):
            killed.append("kill")

    def _fake_popen(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return _FakeProc()

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)
    monkeypatch.setattr(headless, "kill_process_tree", lambda pid: killed.append(pid))

    res = platform_cli.run_platform_process(
        ["ibcmd", "config", "check", "--password=secret123"],
        timeout=1,
        secrets=("secret123",),
    )
    assert captured["kwargs"]["stdin"] is subprocess.DEVNULL
    assert res["timedOut"] is True
    assert res["exitCode"] is None
    assert 43210 in killed
    assert "--password=***" in res["command"]
    assert "secret123" not in " ".join(res["command"])
    assert "secret123" not in res["output"]
    assert "***" in res["output"]


def test_check_config_xml_dir_uses_disposable_infobase_and_cleans_up(tmp_path):
    xml_dir = tmp_path / "xml"
    xml_dir.mkdir()
    (xml_dir / "Configuration.xml").write_text("<MetaDataObject/>", encoding="utf-8", newline="")
    plat = _make_fake_bin(tmp_path / "plat", "8.5.1.1529", "ibcmd.exe", "ibcmd")

    calls = []
    temp_dirs_seen = []

    def _runner(argv, **kwargs):
        calls.append(list(argv))
        if kwargs.get("cwd") is not None:
            temp_dirs_seen.append(Path(kwargs["cwd"]))
        return {
            "exitCode": 0,
            "timedOut": False,
            "command": platform_cli.redact_command(argv, kwargs.get("secrets", ())),
            "output": "Check passed",
            "durationSec": 0.1,
        }

    result = platform_cli.check_config(
        xml_dir=xml_dir,
        platform_bin=plat,
        environ={"EDT_BRIDGE_AUTOSTART": "0"},
        runner=_runner,
    )
    assert result["ok"] is True
    assert result["exitCode"] == 0
    assert result["errors"] == []
    assert [c[1:3] for c in calls] == [
        ["infobase", "create"],
        ["config", "import"],
        ["config", "check"],
    ]
    assert str(xml_dir.resolve()) in calls[1]
    assert temp_dirs_seen and not temp_dirs_seen[0].exists()


def test_check_config_cfe_copies_infobase_without_modifying_source(tmp_path):
    ib_dir = tmp_path / "base"
    ib_dir.mkdir()
    (ib_dir / "1Cv8.1CD").write_bytes(b"original-base")
    cfe = tmp_path / "MyExt.cfe"
    cfe.write_bytes(b"cfe-bytes")
    plat = _make_fake_bin(tmp_path / "plat", "8.5.1.1529", "ibcmd.exe", "ibcmd")

    calls = []

    def _runner(argv, **kwargs):
        calls.append(list(argv))
        return {
            "exitCode": 0,
            "timedOut": False,
            "command": list(argv),
            "output": "OK",
            "durationSec": 0.05,
        }

    result = platform_cli.check_config(
        cfe=cfe,
        infobase=ib_dir,
        platform_bin=plat,
        environ={},
        runner=_runner,
    )
    assert result["ok"] is True
    assert [c[1:3] for c in calls] == [["config", "load"], ["config", "check"]]
    assert "--extension=MyExt" in calls[0]
    assert "--extension=MyExt" in calls[1]
    # Must operate on temporary copy, never source ib_dir
    assert not any(f"--db-path={ib_dir.resolve()}" == arg for arg in calls[0])
    assert (ib_dir / "1Cv8.1CD").read_bytes() == b"original-base"


def test_check_config_detects_auth_prompt_and_error_tag_even_on_exit_zero(tmp_path):
    ib_dir = tmp_path / "base"
    ib_dir.mkdir()
    (ib_dir / "1Cv8.1CD").write_bytes(b"base")
    plat = _make_fake_bin(tmp_path / "plat", "8.5.1.1529", "ibcmd.exe", "ibcmd")

    def _auth_runner(argv, **kwargs):
        return {
            "exitCode": 0,
            "timedOut": False,
            "command": platform_cli.redact_command(argv),
            "output": "Для выполнения операции требуется аутентификация в информационной базе\nИмя пользователя:",
            "durationSec": 0.05,
        }

    res_auth = platform_cli.check_config(infobase=ib_dir, platform_bin=plat, environ={}, runner=_auth_runner)
    assert res_auth["ok"] is False
    assert "authentication required" in res_auth["error"].lower()

    def _err_runner(argv, **kwargs):
        return {
            "exitCode": 0,
            "timedOut": False,
            "command": platform_cli.redact_command(argv),
            "output": "[ERROR] CommonModule.Test: syntax error on line 4",
            "durationSec": 0.05,
        }

    res_err = platform_cli.check_config(infobase=ib_dir, platform_bin=plat, environ={}, runner=_err_runner)
    assert res_err["ok"] is False
    assert any("syntax error" in line for line in res_err["errors"])


def test_check_config_project_path_rejects_mdo_without_xml(tmp_path):
    edt_proj = tmp_path / "DemoEdt"
    (edt_proj / "src" / "Configuration").mkdir(parents=True)
    (edt_proj / "src" / "Configuration" / "Configuration.mdo").write_text("<mdo/>", encoding="utf-8", newline="")
    res = platform_cli.check_config(project_path=edt_proj, environ={})
    assert res["ok"] is False
    assert res["stage"] == "validation"
    assert "Configuration.xml" in res["error"]


def test_run_infobase_update_captures_out_log_and_redacts_password(tmp_path):
    ib_dir = tmp_path / "file_ib"
    ib_dir.mkdir()
    epf = tmp_path / "Helper.epf"
    epf.write_bytes(b"epf")
    plat = _make_fake_bin(tmp_path / "plat", "8.5.1.1529", "1cv8.exe", "1cv8")

    captured = {}

    def _runner(argv, **kwargs):
        captured["argv"] = list(argv)
        out_idx = argv.index("/Out") + 1
        Path(argv[out_idx]).write_text(
            "Обновление завершено (token=TopSecretPwd!)\n", encoding="utf-8", newline=""
        )
        return {
            "exitCode": 0,
            "timedOut": False,
            "command": platform_cli.redact_command(argv, kwargs.get("secrets", ())),
            "output": "",
            "durationSec": 1.2,
        }

    res = platform_cli.run_infobase_update(
        ib_path=ib_dir,
        user="Admin",
        password_env="MY_IB_PWD",
        execute=epf,
        uc="UnlockCode",
        platform_bin=plat,
        environ={"MY_IB_PWD": "TopSecretPwd!"},
        runner=_runner,
    )
    assert res["ok"] is True
    assert res["exitCode"] == 0
    assert "/F" in captured["argv"]
    assert "/Execute" in captured["argv"]
    assert "/UC" in captured["argv"]
    assert "/C" in captured["argv"]
    assert platform_cli.DEFAULT_UPDATE_COMMAND in captured["argv"]
    assert "TopSecretPwd!" in captured["argv"]
    # Secret must NEVER appear in returned command or log
    assert "TopSecretPwd!" not in " ".join(res["command"])
    assert "***" in res["command"]
    assert "TopSecretPwd!" not in res["log"]
    assert "Обновление завершено" in res["log"]


def test_run_infobase_update_server_and_connection_string_targets(tmp_path):
    plat = _make_fake_bin(tmp_path / "plat", "8.5.1.1529", "1cv8.exe", "1cv8")
    seen = []

    def _runner(argv, **kwargs):
        seen.append(list(argv))
        return {
            "exitCode": 0,
            "timedOut": False,
            "command": platform_cli.redact_command(argv, kwargs.get("secrets", ())),
            "output": "",
            "durationSec": 0.2,
        }

    res_srv = platform_cli.run_infobase_update(
        ib_server="app-host:1541", ib_ref="demo_base", platform_bin=plat, environ={}, runner=_runner
    )
    assert res_srv["ok"] is True
    assert "/S" in seen[0] and r"app-host:1541\demo_base" in seen[0]

    res_conn = platform_cli.run_infobase_update(
        connection_string='Srvr="app-host";Ref="demo";Pwd=HiddenSecret;',
        platform_bin=plat, environ={}, runner=_runner,
    )
    assert res_conn["ok"] is True
    assert "/IBConnectionString" in seen[1]
    assert "HiddenSecret" not in " ".join(res_conn["command"])


def test_run_infobase_update_redacts_quoted_pwd_in_command_log_and_output(tmp_path):
    plat = _make_fake_bin(tmp_path / "plat", "8.5.1.1529", "1cv8.exe", "1cv8")

    def _runner(argv, **kwargs):
        out_idx = argv.index("/Out") + 1
        Path(argv[out_idx]).write_text(
            'Error with Pwd="MySecret" and plain MySecret\n', encoding="utf-8", newline=""
        )
        return {
            "exitCode": 1,
            "timedOut": False,
            "command": platform_cli.redact_command(argv, kwargs.get("secrets", ())),
            "output": platform_cli.redact_text("stderr MySecret", kwargs.get("secrets", ())),
            "durationSec": 0.1,
        }

    res = platform_cli.run_infobase_update(
        connection_string='Srvr="srv";Ref="db";Usr="Admin";Pwd="MySecret";',
        platform_bin=plat,
        environ={},
        runner=_runner,
    )
    assert res["ok"] is False
    assert "MySecret" not in " ".join(res["command"])
    assert "MySecret" not in res["log"]
    assert "MySecret" not in res["output"]
    assert "MySecret" not in res.get("error", "")


def test_empty_password_env_is_rejected(tmp_path):
    ib_dir = tmp_path / "base"
    ib_dir.mkdir()
    (ib_dir / "1Cv8.1CD").write_bytes(b"base")
    res_check = platform_cli.check_config(infobase=ib_dir, password_env="", environ={})
    assert res_check["ok"] is False
    assert "--password-env" in res_check["error"]

    res_upd = platform_cli.run_infobase_update(ib_path=ib_dir, password_env="", environ={})
    assert res_upd["ok"] is False
    assert "--password-env" in res_upd["error"]


def test_cli_check_and_run_update_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(platform_cli, "run_check", lambda args: {
        "ok": True, "exitCode": 0, "timedOut": False, "stage": "config_check",
        "command": ["ibcmd"], "errors": [], "output": "ok", "durationSec": 0.1,
    })
    assert cli.run("check", ["--infobase", "/tmp/base"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True

    assert cli._parse("check", ["--infobase", "/tmp/base", "--json"]).json is True
    assert cli.run("check", ["--infobase", "/tmp/base", "--json"]) == 0
    payload_json = json.loads(capsys.readouterr().out)
    assert payload_json["ok"] is True

    monkeypatch.setattr(platform_cli, "run_check", lambda args: {
        "ok": False, "exitCode": 1, "timedOut": False, "stage": "config_check",
        "command": ["ibcmd"], "errors": ["bad"], "output": "bad", "durationSec": 0.1, "error": "bad",
    })
    assert cli.run("check", ["--infobase", "/tmp/base"]) == 2
    capsys.readouterr()

    monkeypatch.setattr(platform_cli, "run_update", lambda args: {
        "ok": False, "exitCode": None, "timedOut": False, "stage": "validation",
        "command": [], "log": "", "output": "", "durationSec": 0.0, "error": "missing target",
    })
    assert cli.run("run-update", []) == 1
    capsys.readouterr()
