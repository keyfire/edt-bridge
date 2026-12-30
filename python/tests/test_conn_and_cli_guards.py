"""Tests for empty-workspace autostart, workspace-based port discovery/auto-port, and 1cedtcli hang guards."""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from edt_bridge_mcp import cli, headless, server, update


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    for name in tuple(os.environ):
        if name.startswith("EDT_BRIDGE_"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(server, "load_plugin_tools", lambda: ({}, None))
    # Isolate temporary port registry files so tests never touch real workspace state.
    monkeypatch.setattr(server.tempfile, "gettempdir", lambda: str(tmp_path))
    yield
    for name in tuple(os.environ):
        if name.startswith("EDT_BRIDGE_"):
            os.environ.pop(name, None)


@contextlib.contextmanager
def _status_server(payload: dict):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    try:
        yield http.server_address[1]
    finally:
        http.shutdown()
        http.server_close()
        thread.join()


# -- Task 1: empty workspace autostart ---------------------------------------------------------


def test_is_ready_allows_empty_workspace_when_explicitly_enabled(monkeypatch):
    backend = server.Backend()
    monkeypatch.setattr(backend, "status", lambda: {"name": "edt-bridge", "openProjects": []})

    assert backend.is_ready() is False
    assert backend.is_ready(allow_empty_workspace=True) is True

    monkeypatch.setenv("EDT_BRIDGE_ALLOW_EMPTY_WORKSPACE", "1")
    configured = server.Backend()
    monkeypatch.setattr(configured, "status", lambda: {"name": "edt-bridge", "openProjects": []})
    assert configured.is_ready() is True


def test_ensure_empty_workspace_uses_is_up_while_default_still_requires_open_projects(monkeypatch):
    backend = server.Backend()
    backend.start_timeout = 1
    launched = False

    def fake_launch():
        nonlocal launched
        launched = True
        return True, "launched"

    monkeypatch.setattr(backend, "_launch_headless", fake_launch)
    monkeypatch.setattr(backend, "is_up", lambda: launched)
    monkeypatch.setattr(backend, "is_ready", lambda: False)

    assert backend.ensure(wait=True, allow_empty_workspace=True) == (True, "started")

    launched = False
    ok, message = backend.ensure(wait=True, allow_empty_workspace=False)
    assert ok is False
    assert "did not become ready" in message


def test_mcp_import_project_allows_empty_workspace_and_other_tools_keep_default(monkeypatch):
    backend = server.Backend()
    calls = []

    def fake_ensure(wait, *, allow_empty_workspace=False):
        calls.append((wait, allow_empty_workspace))
        return True, "started"

    monkeypatch.setattr(backend, "ensure", fake_ensure)
    monkeypatch.setattr(backend, "forward", lambda msg: {"jsonrpc": "2.0", "id": msg["id"],
                                                         "result": {"content": []}})
    srv = server.StdioServer(backend)
    frames = []
    monkeypatch.setattr(srv, "_send", frames.append)

    srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "edt_import_project", "arguments": {}}})
    srv.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "edt_projects", "arguments": {}}})

    assert calls == [(True, True), (True, False)]


def test_cli_call_start_and_status_empty_workspace_behavior(monkeypatch, capsys):
    seen = []

    def fake_ensure(self, wait, *, allow_empty_workspace=False):
        seen.append((wait, allow_empty_workspace))
        return True, "started"

    monkeypatch.setattr(server.Backend, "ensure", fake_ensure)
    monkeypatch.setattr(server.Backend, "status", lambda _self: {"name": "edt-bridge", "openProjects": []})
    monkeypatch.setattr(server.Backend, "forward", lambda _self, _payload: {
        "jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "ok"}]}
    })
    monkeypatch.setattr(update, "_find_dropins", lambda: None)

    assert cli.run("call", ["edt_import_project"]) == 0
    assert cli.run("call", ["edt_projects"]) == 0
    assert cli.run("call", ["edt_projects", "--allow-empty-workspace"]) == 0
    capsys.readouterr()
    assert cli.run("start", ["--allow-empty-workspace"]) == 0
    start_out = json.loads(capsys.readouterr().out)
    assert start_out["port"] == 8770
    assert start_out["openProjects"] == []
    assert seen == [(True, True), (True, False), (True, True), (True, True)]

    assert cli.run("status", ["--allow-empty-workspace"]) == 0
    status_out = json.loads(capsys.readouterr().out)
    assert status_out["openProjects"] == []


# -- Cold-start servicesReady gating -----------------------------------------------------------


def test_services_ready_helper_is_backwards_compatible():
    assert server.services_ready(None) is False
    assert server.services_ready({"name": "edt-bridge", "openProjects": []}) is True
    assert server.services_ready({"name": "edt-bridge", "servicesReady": True}) is True
    assert server.services_ready({"name": "edt-bridge", "servicesReady": False}) is False


def test_is_ready_requires_services_ready_when_reported(monkeypatch):
    backend = server.Backend()
    monkeypatch.setattr(backend, "status", lambda: {
        "name": "edt-bridge", "servicesReady": False, "openProjects": [],
    })
    assert backend.is_ready() is False
    assert backend.is_ready(allow_empty_workspace=True) is False

    monkeypatch.setattr(backend, "status", lambda: {
        "name": "edt-bridge", "servicesReady": False, "openProjects": ["Demo"],
    })
    assert backend.is_ready() is False
    assert backend.is_ready(allow_empty_workspace=True) is False

    monkeypatch.setattr(backend, "status", lambda: {
        "name": "edt-bridge", "servicesReady": True, "openProjects": [],
    })
    assert backend.is_ready() is False
    assert backend.is_ready(allow_empty_workspace=True) is True

    monkeypatch.setattr(backend, "status", lambda: {
        "name": "edt-bridge", "servicesReady": True, "openProjects": ["Demo"],
    })
    assert backend.is_ready() is True


def test_ensure_waits_for_services_ready_after_launch_on_empty_workspace(monkeypatch):
    backend = server.Backend()
    backend.start_timeout = 5
    monkeypatch.setattr(server.time, "sleep", lambda _s: None)
    monkeypatch.setattr(backend, "_busy", lambda: False)
    statuses = iter([
        None,
        {"name": "edt-bridge", "servicesReady": False, "openProjects": []},
        {"name": "edt-bridge", "servicesReady": False, "openProjects": []},
        {"name": "edt-bridge", "servicesReady": True, "openProjects": []},
    ])
    polls = 0

    def fake_status():
        nonlocal polls
        polls += 1
        return next(statuses)

    launched = []
    monkeypatch.setattr(backend, "status", fake_status)
    monkeypatch.setattr(backend, "_launch_headless", lambda: launched.append(True) or (True, "launched"))

    assert backend.ensure(wait=True, allow_empty_workspace=True) == (True, "started")
    assert launched == [True]
    assert polls == 4


def test_ensure_waits_without_relaunching_when_bridge_answers_services_not_ready(monkeypatch):
    backend = server.Backend()
    backend.start_timeout = 5
    monkeypatch.setattr(server.time, "sleep", lambda _s: None)
    monkeypatch.setattr(backend, "_busy", lambda: False)
    monkeypatch.setattr(backend, "_launch_headless", lambda: pytest.fail("must not launch a second EDT"))

    # wait=False reports starting instead of up while servicesReady is False.
    monkeypatch.setattr(backend, "status", lambda: {
        "name": "edt-bridge", "servicesReady": False, "openProjects": [],
    })
    assert backend.ensure(wait=False, allow_empty_workspace=True) == (False, "starting")

    # wait=True waits for servicesReady to become True without relaunching.
    statuses = iter([
        {"name": "edt-bridge", "servicesReady": False, "openProjects": []},
        {"name": "edt-bridge", "servicesReady": False, "openProjects": []},
        {"name": "edt-bridge", "servicesReady": True, "openProjects": []},
    ])
    monkeypatch.setattr(backend, "status", lambda: next(statuses))
    assert backend.ensure(wait=True, allow_empty_workspace=True) == (True, "started")


def test_ensure_timeout_reports_services_ready_false(monkeypatch):
    backend = server.Backend()
    backend.start_timeout = 1
    clock = iter([0.0, 0.0, 0.5, 2.0])
    monkeypatch.setattr(server.time, "monotonic", lambda: next(clock, 2.0))
    monkeypatch.setattr(server.time, "sleep", lambda _s: None)
    monkeypatch.setattr(backend, "_busy", lambda: False)
    monkeypatch.setattr(backend, "status", lambda: {
        "name": "edt-bridge", "servicesReady": False, "openProjects": [],
    })

    ok, message = backend.ensure(wait=True, allow_empty_workspace=True)
    assert ok is False
    assert "servicesReady=false" in message


# -- Task 2: workspace discovery regardless of port & auto free port ---------------------------


def test_port_option_parses_auto_and_integers_and_rejects_invalid(monkeypatch):
    assert cli._parse("start", ["--port", "8899"]).port == 8899
    assert cli._parse("start", ["--port", "auto"]).port == "auto"
    assert cli._parse("start", ["--port", "AUTO"]).port == "auto"
    for bad in ("0", "65536", "invalid"):
        with pytest.raises(SystemExit):
            cli._parse("start", ["--port", bad])

    monkeypatch.setenv("EDT_BRIDGE_PORT", "auto")
    auto_backend = server.Backend()
    assert auto_backend.port_auto is True
    assert auto_backend.port == 8770
    assert auto_backend._can_auto_port is True

    monkeypatch.setenv("EDT_BRIDGE_PORT", "9001")
    explicit_backend = server.Backend()
    assert explicit_backend.port_auto is False
    assert explicit_backend.port == 9001
    assert explicit_backend._can_auto_port is False


def test_status_discovers_running_bridge_by_workspace_from_registry_outside_scan_range(
        monkeypatch, tmp_path):
    ws = tmp_path / "ws-demo"
    ws.mkdir()
    payload = {"name": "edt-bridge", "version": "0.58.1", "workspace": str(ws), "openProjects": ["Demo"]}
    with _status_server(payload) as ephemeral_port:
        recorder = server.Backend()
        recorder.workspace = str(ws)
        recorder._record_workspace_port(ephemeral_port)

        # Default port (no --port flag) finds the workspace's bridge even outside 8770..8790.
        monkeypatch.setenv("EDT_BRIDGE_WORKSPACE", str(ws))
        monkeypatch.setenv("EDT_BRIDGE_PORT_SCAN", "0")
        found = server.Backend()
        assert found.status()["workspace"] == str(ws)
        assert found._active_port == ephemeral_port

        # --port auto also finds the already-running bridge for this workspace.
        monkeypatch.setenv("EDT_BRIDGE_PORT", "auto")
        found_auto = server.Backend()
        assert found_auto.status()["workspace"] == str(ws)
        assert found_auto._active_port == ephemeral_port

        # Explicit --port <N> with scan_range=0 preserves the explicit port contract.
        monkeypatch.setenv("EDT_BRIDGE_PORT", "1")
        pinned = server.Backend()
        assert pinned.status() is None


def test_status_discovers_running_bridge_by_workspace_from_process_command_line(monkeypatch, tmp_path):
    ws = tmp_path / "ws-proc"
    ws.mkdir()
    payload = {"name": "edt-bridge", "version": "0.58.1", "workspace": str(ws), "openProjects": ["Demo"]}
    with _status_server(payload) as ephemeral_port:
        monkeypatch.setenv("EDT_BRIDGE_WORKSPACE", str(ws))
        monkeypatch.setenv("EDT_BRIDGE_PORT_SCAN", "0")
        backend = server.Backend()
        monkeypatch.setattr(backend, "_edt_processes", lambda: [{
            "ProcessId": 777,
            "ExecutablePath": str(tmp_path / server.CLI_IMAGE),
            "CommandLine": f'"{tmp_path / server.CLI_IMAGE}" -data "{ws}" -vmargs -Dedt.bridge.port={ephemeral_port}',
        }])

        assert backend.status()["workspace"] == str(ws)
        assert backend._active_port == ephemeral_port
        assert backend._read_workspace_port() == ephemeral_port


def test_status_all_includes_registered_bridge_outside_default_scan_range(monkeypatch, tmp_path):
    ws = tmp_path / "ws-all"
    ws.mkdir()
    payload = {"name": "edt-bridge", "version": "0.58.1", "workspace": str(ws), "projects": []}
    with _status_server(payload) as ephemeral_port:
        backend = server.Backend()
        backend.scan_range = 0
        backend._record_workspace_port(ephemeral_port, workspace=str(ws))
        rows = backend.status_all()
        ports = {row["port"]: row for row in rows}
        assert ephemeral_port in ports
        assert ports[ephemeral_port]["state"] == "bridge"
        assert ports[ephemeral_port]["workspace"] == str(ws)


def _stub_launch_backend(monkeypatch, tmp_path, *, env_port: str | None = None):
    install = tmp_path / "edt"
    install.mkdir(exist_ok=True)
    (install / server.CLI_IMAGE).write_bytes(b"")
    ws = tmp_path / "ws-new"
    ws.mkdir(exist_ok=True)
    if env_port is not None:
        monkeypatch.setenv("EDT_BRIDGE_PORT", env_port)
    monkeypatch.setenv("EDT_BRIDGE_WORKSPACE", str(ws))
    monkeypatch.setenv("EDT_BRIDGE_EDT_DIR", str(install))
    backend = server.Backend()
    for name, value in (("_headless_cli_running", False), ("_workspace_owner", None),
                        ("_workspace_locked", False), ("_gui_edt_running", False)):
        monkeypatch.setattr(backend, name, lambda value=value: value)
    monkeypatch.setattr(backend, "_ensure_plugin_jar", lambda _path: (True, "present"))
    monkeypatch.setattr(update, "edt_java", lambda _dir: None)
    monkeypatch.setattr(update, "with_edt_java", lambda env, _dir: env)
    monkeypatch.setattr(update, "java_problem", lambda _dir, _env: None)
    launched = []

    def fake_popen(command, **kwargs):
        launched.append((command, kwargs))
        return object()

    monkeypatch.setattr(server.subprocess, "Popen", fake_popen)
    return backend, launched


def test_launch_headless_auto_picks_free_port_when_default_port_is_occupied(monkeypatch, tmp_path):
    backend, launched = _stub_launch_backend(monkeypatch, tmp_path)
    monkeypatch.setattr(backend, "_is_port_free", lambda port: port >= 8771)

    ok, msg = backend._launch_headless()
    assert (ok, msg) == (True, "launched")
    command, kwargs = launched[0]
    assert "-Dedt.bridge.port=8771" in command
    assert kwargs["env"]["EDT_BRIDGE_PORT"] == "8771"
    assert backend.port == 8771
    assert backend._active_port == 8771
    assert backend._read_workspace_port() == 8771


def test_launch_headless_with_port_auto_picks_first_free_port(monkeypatch, tmp_path):
    backend, launched = _stub_launch_backend(monkeypatch, tmp_path, env_port="auto")
    monkeypatch.setattr(backend, "_is_port_free", lambda port: port >= 8772)

    ok, msg = backend._launch_headless()
    assert (ok, msg) == (True, "launched")
    command, kwargs = launched[0]
    assert "-Dedt.bridge.port=8772" in command
    assert kwargs["env"]["EDT_BRIDGE_PORT"] == "8772"
    assert backend._active_port == 8772


def test_launch_headless_with_explicit_port_preserves_requested_port(monkeypatch, tmp_path):
    backend, launched = _stub_launch_backend(monkeypatch, tmp_path, env_port="9123")
    monkeypatch.setattr(backend, "_is_port_free", lambda _port: False)

    ok, msg = backend._launch_headless()
    assert (ok, msg) == (True, "launched")
    command, _ = launched[0]
    assert "-Dedt.bridge.port=9123" in command
    assert backend._active_port == 9123


def test_launch_headless_adopts_port_of_already_starting_same_workspace_cli(monkeypatch, tmp_path):
    install = tmp_path / "edt"
    install.mkdir()
    exe = install / server.CLI_IMAGE
    exe.write_bytes(b"")
    ws = tmp_path / "ws-shared"
    ws.mkdir()
    monkeypatch.setenv("EDT_BRIDGE_WORKSPACE", str(ws))
    monkeypatch.setenv("EDT_BRIDGE_EDT_DIR", str(install))
    backend = server.Backend()
    monkeypatch.setattr(backend, "_edt_processes", lambda: [{
        "ProcessId": 55,
        "ExecutablePath": str(exe),
        "CommandLine": f'"{exe}" -data "{ws}" -vmargs -Dedt.bridge.port=8775',
    }])

    ok, msg = backend._launch_headless()
    assert ok is True
    assert "already starting" in msg
    assert backend._active_port == 8775


# -- Task 3: non-interactive 1cedtcli hang guards & validate CLI -------------------------------


@pytest.mark.parametrize("bad_command", [[], [""], ["-data", "ws"]])
def test_run_cli_command_refuses_interactive_launch_without_command(tmp_path, bad_command):
    with pytest.raises(ValueError, match="-command"):
        headless.run_cli_command(tmp_path / "1cedtcli", tmp_path / "ws", bad_command)


def test_run_cli_command_closes_stdin_passes_command_and_uses_selected_java(monkeypatch, tmp_path):
    install = tmp_path / "edt"
    install.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    fake_cli = install / server.CLI_IMAGE
    fake_cli.write_bytes(b"")
    helper = tmp_path / "fake_edt_cli.py"
    helper.write_text(
        "import json, os, sys\n"
        "stdin_data = sys.stdin.read()\n"
        "print(json.dumps({'argv': sys.argv[1:], 'stdin': stdin_data, 'java': os.environ.get('JAVA_HOME')}))\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(update, "with_edt_java", lambda env, _dir: {**env, "JAVA_HOME": "/jdk/25"})
    monkeypatch.setattr(update, "java_problem", lambda _dir, _env: None)
    real_popen = subprocess.Popen

    def redirect_popen(argv, **kwargs):
        assert kwargs.get("stdin") is subprocess.DEVNULL
        return real_popen([sys.executable, str(helper), *argv[1:]], **kwargs)

    monkeypatch.setattr(headless.subprocess, "Popen", redirect_popen)

    report = headless.run_validate(
        fake_cli, ws, tmp_path / "out" / "report.tsv", projects=["Demo"], timeout=15, vmargs=["-Xmx2g"],
    )
    assert report["ok"] is True
    assert report["timedOut"] is False
    assert report["exitCode"] == 0
    seen = json.loads(report["stdout"])
    assert seen["stdin"] == ""
    assert seen["java"] == "/jdk/25"
    assert "-command" in seen["argv"]
    cmd_idx = seen["argv"].index("-command")
    assert seen["argv"][cmd_idx + 1:cmd_idx + 6] == [
        "validate", "--file", str(tmp_path / "out" / "report.tsv"), "--project-name-list", "Demo",
    ]
    assert seen["argv"][-2:] == ["-vmargs", "-Xmx2g"]


def test_build_validate_command_uses_file_flag_and_project_selectors(tmp_path):
    report = tmp_path / "report.tsv"
    by_name = headless.build_validate_command(report, projects=["Alpha", "Beta"])
    assert by_name == ["validate", "--file", str(report), "--project-name-list", "Alpha", "Beta"]
    assert "--output-file" not in by_name

    by_path = headless.build_validate_command(report, project_paths=[str(tmp_path / "proj")])
    assert by_path == ["validate", "--file", str(report), "--project-list", str(tmp_path / "proj")]

    with pytest.raises(ValueError, match="--project"):
        headless.build_validate_command(report)


def test_run_cli_command_refuses_before_spawn_when_java_is_incompatible(monkeypatch, tmp_path):
    install = tmp_path / "edt"
    install.mkdir()
    monkeypatch.setattr(update, "with_edt_java", lambda env, _dir: env)
    monkeypatch.setattr(update, "java_problem", lambda _dir, _env: "EDT requires Java 25")
    monkeypatch.setattr(headless.subprocess, "Popen", lambda *a, **k: pytest.fail("must not spawn"))

    result = headless.run_cli_command(install / "1cedtcli", tmp_path / "ws", ["validate"], timeout=10)
    assert result["ok"] is False
    assert result["timedOut"] is False
    assert result["exitCode"] is None
    assert "Java 25" in result["error"]


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        completed = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
            capture_output=True, timeout=5, check=False, stdin=subprocess.DEVNULL,
        )
        raw = completed.stdout.decode("utf-8", errors="replace")
        return f'"{pid}"' in raw
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def test_run_cli_command_enforces_hard_timeout_and_kills_process_tree(monkeypatch, tmp_path):
    install = tmp_path / "edt"
    install.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    grandchild_pid_file = tmp_path / "grandchild.pid"
    helper = tmp_path / "hang_tree.py"
    helper.write_text(
        "import subprocess, sys, time\n"
        "from pathlib import Path\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], "
        "stdin=subprocess.DEVNULL)\n"
        f"Path({str(grandchild_pid_file)!r}).write_text(str(child.pid), encoding='utf-8')\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(update, "with_edt_java", lambda env, _dir: env)
    monkeypatch.setattr(update, "java_problem", lambda _dir, _env: None)
    real_popen = subprocess.Popen

    def redirect_cli(argv, **kwargs):
        if Path(argv[0]).name == "1cedtcli":
            return real_popen([sys.executable, str(helper), *argv[1:]], **kwargs)
        return real_popen(argv, **kwargs)

    monkeypatch.setattr(headless.subprocess, "Popen", redirect_cli)

    started = time.monotonic()
    result = headless.run_cli_command(install / "1cedtcli", ws, ["validate"], timeout=1.2)
    elapsed = time.monotonic() - started

    assert result["ok"] is False
    assert result["timedOut"] is True
    assert result["exitCode"] is None
    assert "timed out" in result["error"]
    assert elapsed < 15
    if grandchild_pid_file.exists():
        gpid = int(grandchild_pid_file.read_text(encoding="utf-8").strip())
        deadline = time.monotonic() + 5
        while _pid_alive(gpid) and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not _pid_alive(gpid), f"grandchild process {gpid} survived process-tree termination"


def test_cli_validate_command_options_and_exit_codes(monkeypatch, tmp_path, capsys):
    assert cli.run("validate", []) == 1
    assert "--workspace" in capsys.readouterr().err

    ws = tmp_path / "ws"
    ws.mkdir()
    assert cli.run("validate", ["--workspace", str(ws)]) == 1
    assert "--project" in capsys.readouterr().err

    out_file = tmp_path / "report.tsv"
    assert cli.run("validate", ["--workspace", str(ws), "--output", str(out_file)]) == 1
    assert "--project" in capsys.readouterr().err

    monkeypatch.setattr(server.Backend, "_find_cli", lambda _self: tmp_path / "1cedtcli")
    seen = {}

    def fake_validate(cli_exe, workspace, output_file, *, projects, project_paths, timeout, vmargs):
        seen.update(cli_exe=cli_exe, workspace=workspace, output_file=output_file,
                    projects=projects, project_paths=project_paths, timeout=timeout, vmargs=vmargs)
        return {"ok": True, "timedOut": False, "exitCode": 0, "outputFile": str(output_file)}

    monkeypatch.setattr(headless, "run_validate", fake_validate)
    code = cli.run("validate", [
        "--workspace", str(ws), "--output", str(out_file),
        "--project", "Demo", "--timeout", "90", "--heap", "4g",
    ])
    assert code == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert seen["projects"] == ["Demo"]
    assert seen["timeout"] == 90
    assert seen["vmargs"] == ["-Xmx4g"]

    monkeypatch.setattr(
        headless, "run_validate",
        lambda *a, **k: {"ok": False, "timedOut": True, "exitCode": None, "error": "1cedtcli timed out"},
    )
    assert cli.run("validate", ["--workspace", str(ws), "--output", str(out_file), "--project", "Demo"]) == 2
    assert "timed out" in capsys.readouterr().err


def test_run_validate_auto_creates_and_removes_temp_workspace_for_project_path(monkeypatch, tmp_path):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    out_file = tmp_path / "out" / "report.tsv"
    seen: dict[str, object] = {}

    def fake_run_cli(cli_exe, workspace, tokens, *, timeout, vmargs, env):
        seen["workspace"] = workspace
        seen["tokens"] = tokens
        assert workspace.is_dir()
        assert workspace.name.startswith("edt-bridge-validate-")
        nested = workspace / ".metadata" / "readonly.txt"
        nested.parent.mkdir(parents=True, exist_ok=True)
        nested.write_text("lock", encoding="utf-8")
        os.chmod(nested, 0o444)
        return {
            "ok": True,
            "timedOut": False,
            "exitCode": 0,
            "timeoutSeconds": timeout,
            "command": tokens,
            "workspace": str(workspace),
            "edtInstall": str(cli_exe.parent),
            "stdout": "",
            "stderr": "",
        }

    monkeypatch.setattr(headless, "run_cli_command", fake_run_cli)
    result = headless.run_validate(tmp_path / "1cedtcli", None, out_file, project_paths=[str(proj)])

    ws = seen["workspace"]
    assert isinstance(ws, Path)
    assert result["ok"] is True
    assert result["temporaryWorkspace"] is True
    assert result["workspace"] == str(ws)
    assert result["outputFile"] == str(out_file)
    assert "cleanupWarning" not in result
    assert not ws.exists()


def test_run_validate_cleans_up_temp_workspace_on_failure_and_exception(monkeypatch, tmp_path):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    out_file = tmp_path / "report.tsv"
    created: list[Path] = []

    def fail_cli(cli_exe, workspace, tokens, **_kwargs):
        created.append(workspace)
        return {
            "ok": False,
            "timedOut": False,
            "exitCode": 1,
            "workspace": str(workspace),
        }

    monkeypatch.setattr(headless, "run_cli_command", fail_cli)
    failed = headless.run_validate(tmp_path / "1cedtcli", None, out_file, project_paths=[str(proj)])
    assert failed["ok"] is False
    assert failed["temporaryWorkspace"] is True
    assert not created[-1].exists()

    def crash_cli(cli_exe, workspace, tokens, **_kwargs):
        created.append(workspace)
        raise RuntimeError("cli crashed")

    monkeypatch.setattr(headless, "run_cli_command", crash_cli)
    with pytest.raises(RuntimeError, match="cli crashed"):
        headless.run_validate(tmp_path / "1cedtcli", None, out_file, project_paths=[str(proj)])
    assert not created[-1].exists()


def test_run_validate_preserves_result_when_temp_workspace_cleanup_fails(monkeypatch, tmp_path):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    out_file = tmp_path / "report.tsv"
    seen: dict[str, Path] = {}

    def ok_cli(cli_exe, workspace, tokens, **_kwargs):
        seen["workspace"] = workspace
        return {"ok": True, "timedOut": False, "exitCode": 0, "workspace": str(workspace)}

    real_rmtree = headless.shutil.rmtree

    def blocked_rmtree(path, *args, **kwargs):
        if kwargs.get("ignore_errors"):
            return None
        raise PermissionError("file is locked by another process")

    monkeypatch.setattr(headless, "run_cli_command", ok_cli)
    monkeypatch.setattr(headless.shutil, "rmtree", blocked_rmtree)
    monkeypatch.setattr(headless.time, "sleep", lambda _s: None)

    try:
        result = headless.run_validate(tmp_path / "1cedtcli", None, out_file, project_paths=[str(proj)])
        assert result["ok"] is True
        assert result["exitCode"] == 0
        assert result["temporaryWorkspace"] is True
        assert "file is locked" in result["cleanupWarning"]
    finally:
        if "workspace" in seen and seen["workspace"].exists():
            real_rmtree(seen["workspace"], ignore_errors=True)


def test_run_validate_requires_workspace_for_project_names_and_keeps_explicit_workspace(monkeypatch, tmp_path):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    out_file = tmp_path / "report.tsv"

    with pytest.raises(ValueError, match="--workspace"):
        headless.run_validate(tmp_path / "1cedtcli", None, out_file, projects=["Demo"])

    with pytest.raises(ValueError, match="--workspace"):
        headless.run_validate(tmp_path / "1cedtcli", None, out_file, projects=["Demo"], project_paths=[str(proj)])

    explicit_ws = tmp_path / "explicit-ws"
    explicit_ws.mkdir()
    marker = explicit_ws / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    monkeypatch.setattr(
        headless, "run_cli_command",
        lambda cli_exe, workspace, tokens, **_kwargs: {
            "ok": True, "timedOut": False, "exitCode": 0, "workspace": str(workspace),
        },
    )
    result = headless.run_validate(tmp_path / "1cedtcli", explicit_ws, out_file, project_paths=[str(proj)])
    assert result["ok"] is True
    assert "temporaryWorkspace" not in result
    assert result["workspace"] == str(explicit_ws)
    assert marker.exists()


def test_cli_validate_temp_workspace_and_explicit_workspace_modes(monkeypatch, tmp_path, capsys):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    out_file = tmp_path / "report.tsv"

    # --project without --workspace / EDT_BRIDGE_WORKSPACE is still refused.
    assert cli.run("validate", ["--output", str(out_file), "--project", "Demo"]) == 1
    assert "--workspace" in capsys.readouterr().err

    assert cli.run("validate", ["--output", str(out_file), "--project", "Demo", "--project-path", str(proj)]) == 1
    assert "--workspace" in capsys.readouterr().err

    monkeypatch.setattr(server.Backend, "_find_cli", lambda _self: tmp_path / "1cedtcli")
    observed: list[Path] = []

    def fake_run_cli(cli_exe, workspace, tokens, **_kwargs):
        assert workspace.is_dir()
        observed.append(workspace)
        return {
            "ok": True,
            "timedOut": False,
            "exitCode": 0,
            "command": tokens,
            "workspace": str(workspace),
        }

    monkeypatch.setattr(headless, "run_cli_command", fake_run_cli)

    # Auto-created temp workspace when only --project-path is given.
    code = cli.run("validate", ["--project-path", str(proj), "--output", str(out_file)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["temporaryWorkspace"] is True
    assert payload["workspace"] == str(observed[-1])
    assert not observed[-1].exists()

    # Cleanup warning does not override a successful exit code.
    monkeypatch.setattr(headless, "_remove_tree", lambda _p: "still locked")
    code_warn = cli.run("validate", ["--project-path", str(proj), "--output", str(out_file)])
    captured_warn = capsys.readouterr()
    assert code_warn == 0
    assert "still locked" in captured_warn.err
    # Manually clean the temp dir because _remove_tree was stubbed.
    headless.shutil.rmtree(observed[-1], ignore_errors=True)

    # Explicit --workspace with --project-path is used and preserved.
    explicit_ws = tmp_path / "ws-flag"
    explicit_ws.mkdir()
    (explicit_ws / "marker").write_text("ok", encoding="utf-8")
    code_flag = cli.run("validate", ["--workspace", str(explicit_ws), "--project-path", str(proj), "--output", str(out_file)])
    assert code_flag == 0
    payload_flag = json.loads(capsys.readouterr().out)
    assert payload_flag["workspace"] == str(explicit_ws)
    assert "temporaryWorkspace" not in payload_flag
    assert (explicit_ws / "marker").exists()

    # Explicit EDT_BRIDGE_WORKSPACE with --project-path is used and preserved.
    env_ws = tmp_path / "ws-env"
    env_ws.mkdir()
    (env_ws / "marker").write_text("ok", encoding="utf-8")
    monkeypatch.setenv("EDT_BRIDGE_WORKSPACE", str(env_ws))
    code_env = cli.run("validate", ["--project-path", str(proj), "--output", str(out_file)])
    assert code_env == 0
    payload_env = json.loads(capsys.readouterr().out)
    assert payload_env["workspace"] == str(env_ws)
    assert "temporaryWorkspace" not in payload_env
    assert (env_ws / "marker").exists()


def test_run_validate_auto_creates_reads_and_removes_temp_output(monkeypatch, tmp_path):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    seen: dict[str, object] = {}

    def fake_run_cli(cli_exe, workspace, tokens, *, timeout, vmargs, env):
        report_path = Path(tokens[tokens.index("--file") + 1])
        seen["report_path"] = report_path
        seen["workspace"] = workspace
        assert report_path.parent.name.startswith("edt-bridge-validate-out-")
        report_path.write_text(
            "ERROR\tCommonModule.Demo\tНеизвестная переменная\n"
            "WARNING\tCatalog.Items\tНеиспользуемый параметр\n",
            encoding="utf-8",
        )
        return {
            "ok": True,
            "timedOut": False,
            "exitCode": 0,
            "command": tokens,
            "workspace": str(workspace),
        }

    monkeypatch.setattr(headless, "run_cli_command", fake_run_cli)
    result = headless.run_validate(tmp_path / "1cedtcli", None, None, project_paths=[str(proj)])

    report_path = seen["report_path"]
    ws = seen["workspace"]
    assert isinstance(report_path, Path) and isinstance(ws, Path)
    assert result["ok"] is True
    assert result["temporaryWorkspace"] is True
    assert result["temporaryOutput"] is True
    assert "outputFile" not in result
    assert result["reportExists"] is True
    assert result["reportLines"] == 2
    assert "Неизвестная переменная" in result["report"]
    assert "Неиспользуемый параметр" in result["report"]
    assert "cleanupWarning" not in result
    assert not report_path.exists()
    assert not report_path.parent.exists()
    assert not ws.exists()


def test_run_validate_temp_output_missing_report_and_exception_cleanup(monkeypatch, tmp_path):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    created_dirs: list[Path] = []

    def fail_without_file(cli_exe, workspace, tokens, **_kwargs):
        report_path = Path(tokens[tokens.index("--file") + 1])
        created_dirs.append(report_path.parent)
        return {"ok": False, "timedOut": False, "exitCode": 2, "workspace": str(workspace)}

    monkeypatch.setattr(headless, "run_cli_command", fail_without_file)
    failed = headless.run_validate(tmp_path / "1cedtcli", tmp_path, None, projects=["Demo"])
    assert failed["ok"] is False
    assert failed["temporaryOutput"] is True
    assert failed["reportExists"] is False
    assert failed["reportLines"] == 0
    assert failed["report"] == ""
    assert not created_dirs[-1].exists()

    def crash_cli(cli_exe, workspace, tokens, **_kwargs):
        report_path = Path(tokens[tokens.index("--file") + 1])
        created_dirs.append(report_path.parent)
        raise RuntimeError("cli crashed")

    monkeypatch.setattr(headless, "run_cli_command", crash_cli)
    with pytest.raises(RuntimeError, match="cli crashed"):
        headless.run_validate(tmp_path / "1cedtcli", tmp_path, None, projects=["Demo"])
    assert not created_dirs[-1].exists()


def test_cli_validate_without_output_emits_report_json_and_keeps_explicit_output(monkeypatch, tmp_path, capsys):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(server.Backend, "_find_cli", lambda _self: tmp_path / "1cedtcli")
    seen_files: list[Path] = []

    def fake_run_cli(cli_exe, workspace, tokens, **_kwargs):
        report_path = Path(tokens[tokens.index("--file") + 1])
        seen_files.append(report_path)
        report_path.write_text("ERROR\tDemo\tBroken reference\n", encoding="utf-8")
        return {
            "ok": True,
            "timedOut": False,
            "exitCode": 0,
            "command": tokens,
            "workspace": str(workspace),
        }

    monkeypatch.setattr(headless, "run_cli_command", fake_run_cli)

    # Without --output and without --workspace: auto temp workspace + auto temp TSV report in JSON stdout
    assert cli.run("validate", ["--project-path", str(proj)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["temporaryWorkspace"] is True
    assert payload["temporaryOutput"] is True
    assert payload["reportExists"] is True
    assert payload["reportLines"] == 1
    assert "Broken reference" in payload["report"]
    assert "outputFile" not in payload
    assert not seen_files[-1].parent.exists()

    # With --workspace and --project but without --output
    assert cli.run("validate", ["--workspace", str(ws), "--project", "Demo"]) == 0
    payload_ws = json.loads(capsys.readouterr().out)
    assert payload_ws["ok"] is True
    assert payload_ws["temporaryOutput"] is True
    assert "temporaryWorkspace" not in payload_ws
    assert payload_ws["reportLines"] == 1
    assert not seen_files[-1].parent.exists()

    # With explicit --output: preserves existing behavior and leaves the file on disk
    explicit_out = tmp_path / "explicit.tsv"
    assert cli.run("validate", ["--workspace", str(ws), "--project", "Demo", "--output", str(explicit_out)]) == 0
    payload_exp = json.loads(capsys.readouterr().out)
    assert payload_exp["ok"] is True
    assert payload_exp["outputFile"] == str(explicit_out)
    assert "temporaryOutput" not in payload_exp
    assert "report" not in payload_exp
    assert explicit_out.is_file()


# -- Task 4: non-interactive 1cedtcli export ---------------------------------------------------


def test_build_export_command_maps_project_and_project_path_flags(tmp_path):
    out_dir = tmp_path / "xml-out"
    by_name = headless.build_export_command(out_dir, project="Demo")
    assert by_name == ["export", "--project-name", "Demo", "--configuration-files", str(out_dir)]

    proj_dir = tmp_path / "DemoProject"
    by_path = headless.build_export_command(out_dir, project_path=proj_dir)
    assert by_path == ["export", "--project", str(proj_dir), "--configuration-files", str(out_dir)]

    with pytest.raises(ValueError, match="exactly one"):
        headless.build_export_command(out_dir)
    with pytest.raises(ValueError, match="exactly one"):
        headless.build_export_command(out_dir, project="Demo", project_path=proj_dir)
    with pytest.raises(ValueError, match="--out"):
        headless.build_export_command("", project="Demo")


def test_run_export_end_to_end_uses_selected_java_and_closed_stdin(monkeypatch, tmp_path):
    install = tmp_path / "edt"
    install.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    fake_cli = install / server.CLI_IMAGE
    fake_cli.write_bytes(b"")
    helper = tmp_path / "fake_edt_export.py"
    helper.write_text(
        "import json, os, sys\n"
        "stdin_data = sys.stdin.read()\n"
        "print(json.dumps({'argv': sys.argv[1:], 'stdin': stdin_data, 'java': os.environ.get('JAVA_HOME')}))\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(update, "with_edt_java", lambda env, _dir: {**env, "JAVA_HOME": "/jdk/25"})
    monkeypatch.setattr(update, "java_problem", lambda _dir, _env: None)
    real_popen = subprocess.Popen

    def redirect_popen(argv, **kwargs):
        assert kwargs.get("stdin") is subprocess.DEVNULL
        return real_popen([sys.executable, str(helper), *argv[1:]], **kwargs)

    monkeypatch.setattr(headless.subprocess, "Popen", redirect_popen)

    out_dir = tmp_path / "nested" / "xml-out"
    report = headless.run_export(
        fake_cli, ws, out_dir, project="Demo", timeout=15, vmargs=["-Xmx4g"],
    )
    assert report["ok"] is True
    assert report["timedOut"] is False
    assert report["exitCode"] == 0
    assert report["configurationFiles"] == str(out_dir)
    assert out_dir.is_dir()
    seen = json.loads(report["stdout"])
    assert seen["stdin"] == ""
    assert seen["java"] == "/jdk/25"
    assert "-nl" in seen["argv"]
    assert seen["argv"][seen["argv"].index("-nl") + 1] == "en_US"
    cmd_idx = seen["argv"].index("-command")
    assert seen["argv"][cmd_idx + 1:cmd_idx + 6] == [
        "export", "--project-name", "Demo", "--configuration-files", str(out_dir),
    ]
    assert seen["argv"][-2:] == ["-vmargs", "-Xmx4g"]


def test_run_export_auto_creates_and_removes_temp_workspace_for_project_path(monkeypatch, tmp_path):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    out_dir = tmp_path / "xml" / "out"
    seen: dict[str, object] = {}

    def fake_run_cli(cli_exe, workspace, tokens, *, timeout, vmargs, env):
        seen["workspace"] = workspace
        seen["tokens"] = tokens
        assert workspace.is_dir()
        assert workspace.name.startswith("edt-bridge-export-")
        nested = workspace / ".metadata" / "readonly.txt"
        nested.parent.mkdir(parents=True, exist_ok=True)
        nested.write_text("lock", encoding="utf-8")
        os.chmod(nested, 0o444)
        return {
            "ok": True,
            "timedOut": False,
            "exitCode": 0,
            "timeoutSeconds": timeout,
            "command": tokens,
            "workspace": str(workspace),
            "edtInstall": str(cli_exe.parent),
            "stdout": "",
            "stderr": "",
        }

    monkeypatch.setattr(headless, "run_cli_command", fake_run_cli)
    result = headless.run_export(tmp_path / "1cedtcli", None, out_dir, project_path=proj)

    ws = seen["workspace"]
    assert isinstance(ws, Path)
    assert result["ok"] is True
    assert result["temporaryWorkspace"] is True
    assert result["workspace"] == str(ws)
    assert result["configurationFiles"] == str(out_dir)
    assert out_dir.is_dir()
    assert seen["tokens"] == ["export", "--project", str(proj), "--configuration-files", str(out_dir)]
    assert "cleanupWarning" not in result
    assert not ws.exists()


def test_run_export_cleans_up_temp_workspace_on_failure_exception_and_locked_cleanup(monkeypatch, tmp_path):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    out_dir = tmp_path / "xml-out"
    created: list[Path] = []

    def fail_cli(cli_exe, workspace, tokens, **_kwargs):
        created.append(workspace)
        return {"ok": False, "timedOut": False, "exitCode": 1, "workspace": str(workspace)}

    monkeypatch.setattr(headless, "run_cli_command", fail_cli)
    failed = headless.run_export(tmp_path / "1cedtcli", None, out_dir, project_path=proj)
    assert failed["ok"] is False
    assert failed["temporaryWorkspace"] is True
    assert not created[-1].exists()

    def crash_cli(cli_exe, workspace, tokens, **_kwargs):
        created.append(workspace)
        raise RuntimeError("cli crashed")

    monkeypatch.setattr(headless, "run_cli_command", crash_cli)
    with pytest.raises(RuntimeError, match="cli crashed"):
        headless.run_export(tmp_path / "1cedtcli", None, out_dir, project_path=proj)
    assert not created[-1].exists()

    seen: dict[str, Path] = {}

    def ok_cli(cli_exe, workspace, tokens, **_kwargs):
        seen["workspace"] = workspace
        return {"ok": True, "timedOut": False, "exitCode": 0, "workspace": str(workspace)}

    real_rmtree = headless.shutil.rmtree

    def blocked_rmtree(path, *args, **kwargs):
        if kwargs.get("ignore_errors"):
            return None
        raise PermissionError("file is locked by another process")

    monkeypatch.setattr(headless, "run_cli_command", ok_cli)
    monkeypatch.setattr(headless.shutil, "rmtree", blocked_rmtree)
    monkeypatch.setattr(headless.time, "sleep", lambda _s: None)
    try:
        warned = headless.run_export(tmp_path / "1cedtcli", None, out_dir, project_path=proj)
        assert warned["ok"] is True
        assert warned["temporaryWorkspace"] is True
        assert "file is locked" in warned["cleanupWarning"]
    finally:
        if "workspace" in seen and seen["workspace"].exists():
            real_rmtree(seen["workspace"], ignore_errors=True)


def test_run_export_requires_workspace_for_project_name_and_preserves_explicit_workspace(monkeypatch, tmp_path):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    out_dir = tmp_path / "xml-out"

    with pytest.raises(ValueError, match="--workspace"):
        headless.run_export(tmp_path / "1cedtcli", None, out_dir, project="Demo")

    explicit_ws = tmp_path / "explicit-ws"
    explicit_ws.mkdir()
    marker = explicit_ws / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    monkeypatch.setattr(
        headless, "run_cli_command",
        lambda cli_exe, workspace, tokens, **_kwargs: {
            "ok": True, "timedOut": False, "exitCode": 0, "workspace": str(workspace),
        },
    )
    result = headless.run_export(tmp_path / "1cedtcli", explicit_ws, out_dir, project_path=proj)
    assert result["ok"] is True
    assert "temporaryWorkspace" not in result
    assert result["workspace"] == str(explicit_ws)
    assert marker.exists()


def test_cli_export_validation_modes_and_exit_codes(monkeypatch, tmp_path, capsys):
    proj = tmp_path / "ProbeProject"
    proj.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    out_dir = tmp_path / "xml-out"

    # Missing selector
    assert cli.run("export", []) == 1
    assert "--project" in capsys.readouterr().err

    # Both --project and --project-path
    assert cli.run("export", ["--project", "Demo", "--project-path", str(proj), "--out", str(out_dir)]) == 1
    assert "not both" in capsys.readouterr().err

    # Missing --out / --configuration-files
    assert cli.run("export", ["--project-path", str(proj)]) == 1
    assert "--out" in capsys.readouterr().err

    # --project without --workspace or EDT_BRIDGE_WORKSPACE
    assert cli.run("export", ["--project", "Demo", "--out", str(out_dir)]) == 1
    assert "--workspace" in capsys.readouterr().err

    # Missing 1cedtcli
    monkeypatch.setattr(server.Backend, "_find_cli", lambda _self: None)
    assert cli.run("export", ["--project-path", str(proj), "--out", str(out_dir)]) == 1
    assert "1cedtcli not found" in capsys.readouterr().err

    # Valid invocation with --configuration-files alias, --workspace, --project, --timeout, --heap
    monkeypatch.setattr(server.Backend, "_find_cli", lambda _self: tmp_path / "1cedtcli")
    seen: dict[str, object] = {}

    def fake_export(cli_exe, workspace, configuration_files, *, project, project_path, timeout, vmargs):
        seen.update(
            cli_exe=cli_exe, workspace=workspace, configuration_files=configuration_files,
            project=project, project_path=project_path, timeout=timeout, vmargs=vmargs,
        )
        return {
            "ok": True,
            "timedOut": False,
            "exitCode": 0,
            "configurationFiles": str(configuration_files),
            "workspace": str(workspace),
        }

    monkeypatch.setattr(headless, "run_export", fake_export)
    code = cli.run("export", [
        "--workspace", str(ws), "--project", "Demo",
        "--configuration-files", str(out_dir), "--timeout", "120", "--heap", "4g",
    ])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["configurationFiles"] == str(out_dir)
    assert seen["project"] == "Demo"
    assert seen["project_path"] is None
    assert seen["timeout"] == 120
    assert seen["vmargs"] == ["-Xmx4g"]

    # Timeout -> exit code 2
    monkeypatch.setattr(
        headless, "run_export",
        lambda *a, **k: {"ok": False, "timedOut": True, "exitCode": None, "error": "1cedtcli timed out"},
    )
    assert cli.run("export", ["--project-path", str(proj), "--out", str(out_dir)]) == 2
    assert "timed out" in capsys.readouterr().err

    # Non-timeout launch/Java error -> exit code 1
    monkeypatch.setattr(
        headless, "run_export",
        lambda *a, **k: {"ok": False, "timedOut": False, "exitCode": None, "error": "EDT requires Java 25"},
    )
    assert cli.run("export", ["--project-path", str(proj), "--out", str(out_dir)]) == 1
    assert "Java 25" in capsys.readouterr().err

    # Non-zero 1cedtcli exit code without launch error -> exit code 2
    monkeypatch.setattr(
        headless, "run_export",
        lambda *a, **k: {"ok": False, "timedOut": False, "exitCode": 1},
    )
    assert cli.run("export", ["--project-path", str(proj), "--out", str(out_dir)]) == 2
    capsys.readouterr()

    # Auto-workspace + cleanupWarning still exits 0 and prints warning to stderr
    monkeypatch.setattr(
        headless, "run_export",
        lambda *a, **k: {
            "ok": True,
            "timedOut": False,
            "exitCode": 0,
            "temporaryWorkspace": True,
            "cleanupWarning": "still locked",
        },
    )
    assert cli.run("export", ["--project-path", str(proj), "--out", str(out_dir)]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["temporaryWorkspace"] is True
    assert "still locked" in captured.err

    # --output works as a synonym for --out
    seen.clear()
    monkeypatch.setattr(headless, "run_export", fake_export)
    assert cli.run("export", ["--project-path", str(proj), "--output", str(out_dir)]) == 0
    assert seen["configuration_files"] == out_dir
    capsys.readouterr()

    # Identical --out and --output values are accepted
    seen.clear()
    assert cli.run("export", [
        "--project-path", str(proj), "--out", str(out_dir), "--output", str(out_dir),
    ]) == 0
    assert seen["configuration_files"] == out_dir
    capsys.readouterr()

    # Conflicting --out / --output / --configuration-files values are refused before launch
    other_dir = tmp_path / "xml-other"
    for bad_pair in (
        ["--out", str(out_dir), "--output", str(other_dir)],
        ["--output", str(out_dir), "--configuration-files", str(other_dir)],
        ["--out", str(out_dir), "--configuration-files", str(other_dir)],
    ):
        assert cli.run("export", ["--project-path", str(proj), *bad_pair]) == 1
        assert "conflicting output paths" in capsys.readouterr().err


# -- Explicit start vs EDT_BRIDGE_AUTOSTART=0 and call --args-file alias -----------------------


def test_cli_start_ignores_env_autostart_zero_unless_no_autostart_flag(monkeypatch, capsys):
    seen_autostart = []

    def fake_ensure(self, wait, *, allow_empty_workspace=False):
        seen_autostart.append(self.autostart)
        if not self.autostart:
            return False, "bridge is not running and autostart is disabled (EDT_BRIDGE_AUTOSTART=0)"
        return True, "started"

    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")
    monkeypatch.setattr(server.Backend, "ensure", fake_ensure)
    monkeypatch.setattr(server.Backend, "status", lambda _self: {"name": "edt-bridge", "openProjects": ["Demo"]})
    monkeypatch.setattr(update, "_find_dropins", lambda: None)

    assert cli.run("start", []) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["openProjects"] == ["Demo"]
    assert seen_autostart == [True]

    # Explicit --no-autostart on CLI still blocks starting a headless bridge.
    assert cli.run("start", ["--no-autostart"]) == 1
    err = capsys.readouterr().err
    assert "autostart is disabled" in err
    assert seen_autostart == [True, False]


def test_cli_start_no_autostart_blocks_even_when_env_autostart_is_one(monkeypatch, capsys):
    seen_autostart = []

    def fake_ensure(self, wait, *, allow_empty_workspace=False):
        seen_autostart.append(self.autostart)
        if not self.autostart:
            return False, "bridge is not running and autostart is disabled (EDT_BRIDGE_AUTOSTART=0)"
        return True, "started"

    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "1")
    monkeypatch.setattr(server.Backend, "ensure", fake_ensure)

    assert cli.run("start", ["--no-autostart"]) == 1
    assert "autostart is disabled" in capsys.readouterr().err
    assert seen_autostart == [False]


def test_call_args_file_alias_reads_utf8_and_conflicts_with_other_sources(tmp_path):
    path = tmp_path / "args.json"
    path.write_text(json.dumps({"fqn": "Справочник.Товары"}, ensure_ascii=False), encoding="utf-8-sig")

    args = cli._parse("call", ["edt_projects", "--args-file", str(path)])
    assert args.json_file == str(path)
    assert cli._tool_arguments(args) == {"fqn": "Справочник.Товары"}

    with pytest.raises(SystemExit):
        cli._parse("call", ["edt_projects", "--args-file", str(path), "--json", "{}"])
    with pytest.raises(SystemExit):
        cli._parse("call", ["edt_projects", "--args-file", str(path), "--stdin"])
    assert server.split_command(["--args-file", str(path), "call", "edt_projects"]) == (
        "call", ["--args-file", str(path), "edt_projects"]
    )


def test_run_validate_timeout_adds_heap_hint_only_when_heap_not_explicit(monkeypatch, tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    out_file = tmp_path / "report.tsv"

    def fake_timeout(cli_exe, workspace, tokens, *, timeout, vmargs, env):
        return {
            "ok": False,
            "timedOut": True,
            "exitCode": None,
            "timeoutSeconds": timeout,
            "command": tokens,
            "workspace": str(workspace),
            "edtInstall": str(cli_exe.parent),
            "stdout": "",
            "stderr": "",
            "error": f"1cedtcli timed out after {timeout} s and its process tree was terminated",
        }

    monkeypatch.setattr(headless, "run_cli_command", fake_timeout)

    monkeypatch.setenv("EDT_BRIDGE_LANG", "en")
    en_res = headless.run_validate(tmp_path / "1cedtcli", ws, out_file, projects=["Demo"], timeout=60)
    assert "hint" in en_res
    assert "--heap 6g" in en_res["hint"]
    assert "--timeout" in en_res["hint"]

    monkeypatch.setenv("EDT_BRIDGE_LANG", "ru")
    ru_res = headless.run_validate(
        tmp_path / "1cedtcli", ws, out_file, projects=["Demo"], timeout=60, vmargs=["-Dfoo=bar"],
    )
    assert "hint" in ru_res
    assert "--heap 6g" in ru_res["hint"]
    assert "--timeout" in ru_res["hint"]
    assert ru_res["hint"] != en_res["hint"]

    # Explicit -Xmx in vmargs (from --heap, EDT_BRIDGE_HEAP, or --vmargs) suppresses the heap hint.
    with_heap = headless.run_validate(
        tmp_path / "1cedtcli", ws, out_file, projects=["Demo"], timeout=60, vmargs=["-Xmx4g"],
    )
    assert "hint" not in with_heap

    # Non-timeout failures and successful runs never add the timeout heap hint.
    monkeypatch.setattr(
        headless, "run_cli_command",
        lambda cli_exe, workspace, tokens, **_kwargs: {
            "ok": False, "timedOut": False, "exitCode": 1, "workspace": str(workspace),
        },
    )
    non_timeout = headless.run_validate(tmp_path / "1cedtcli", ws, out_file, projects=["Demo"])
    assert "hint" not in non_timeout


def test_cli_validate_prints_timeout_heap_hint_in_json_and_stderr(monkeypatch, tmp_path, capsys):
    ws = tmp_path / "ws"
    ws.mkdir()
    out_file = tmp_path / "report.tsv"
    monkeypatch.setattr(server.Backend, "_find_cli", lambda _self: tmp_path / "1cedtcli")
    monkeypatch.setenv("EDT_BRIDGE_LANG", "en")

    monkeypatch.setattr(
        headless, "run_cli_command",
        lambda cli_exe, workspace, tokens, *, timeout, vmargs, env: {
            "ok": False,
            "timedOut": True,
            "exitCode": None,
            "timeoutSeconds": timeout,
            "command": tokens,
            "workspace": str(workspace),
            "edtInstall": str(cli_exe.parent),
            "stdout": "",
            "stderr": "",
            "error": f"1cedtcli timed out after {timeout} s and its process tree was terminated",
        },
    )

    rc = cli.run("validate", ["--workspace", str(ws), "--output", str(out_file), "--project", "Demo"])
    captured = capsys.readouterr()
    assert rc == 2
    payload = json.loads(captured.out)
    assert "--heap 6g" in payload["hint"]
    assert "--timeout" in payload["hint"]
    assert "hint:" in captured.err and "--heap 6g" in captured.err

    rc_heap = cli.run(
        "validate",
        ["--workspace", str(ws), "--output", str(out_file), "--project", "Demo", "--heap", "6g"],
    )
    captured_heap = capsys.readouterr()
    assert rc_heap == 2
    payload_heap = json.loads(captured_heap.out)
    assert "hint" not in payload_heap
    assert "hint:" not in captured_heap.err


def test_cli_validate_and_export_accept_json_noop_flag(monkeypatch, tmp_path, capsys):
    ws = tmp_path / "ws"
    ws.mkdir()
    proj = tmp_path / "DemoProj"
    proj.mkdir()
    out_file = tmp_path / "report.tsv"
    xml_out = tmp_path / "xml"
    monkeypatch.setattr(server.Backend, "_find_cli", lambda _self: tmp_path / "1cedtcli")

    monkeypatch.setattr(
        headless, "run_validate",
        lambda *_a, **_k: {"ok": True, "timedOut": False, "exitCode": 0, "outputFile": str(out_file)},
    )
    assert cli._parse("validate", ["--project-path", str(proj), "--json"]).json is True
    rc_val = cli.run("validate", ["--workspace", str(ws), "--output", str(out_file), "--project", "Demo", "--json"])
    assert rc_val == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    monkeypatch.setattr(
        headless, "run_export",
        lambda *_a, **_k: {"ok": True, "timedOut": False, "exitCode": 0, "configurationFiles": str(xml_out)},
    )
    assert cli._parse("export", ["--project-path", str(proj), "--out", str(xml_out), "--json"]).json is True
    rc_exp = cli.run("export", ["--project-path", str(proj), "--out", str(xml_out), "--json"])
    assert rc_exp == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


def test_run_cli_command_isolates_windows_temp_and_cleans_up(monkeypatch, tmp_path):
    cli_exe = tmp_path / "1cedtcli.exe"
    cli_exe.write_bytes(b"")
    ws = tmp_path / "ws"
    ws.mkdir()
    seen = {}

    class _Proc:
        pid = 1234
        returncode = 0
        stdout = None
        stderr = None

        def communicate(self, timeout=None):
            return b"2027.1.0.609\n", b""

    def fake_popen(argv, *, cwd, env, stdin, stdout, stderr, **kwargs):
        seen["temp"] = env.get("TEMP") or env.get("Temp")
        seen["tmp"] = env.get("TMP") or env.get("Tmp")
        if seen["temp"]:
            seen["existed_during_run"] = Path(seen["temp"]).is_dir()
        return _Proc()

    monkeypatch.setattr(update, "with_edt_java", lambda env, _dir: env)
    monkeypatch.setattr(update, "java_problem", lambda _dir, _env: None)
    monkeypatch.setattr(headless.subprocess, "Popen", fake_popen)

    base_env = {"PATH": "", "TEMP": str(tmp_path), "TMP": str(tmp_path)}
    result = headless.run_cli_command(cli_exe, ws, ["version"], env=base_env)
    assert result["ok"] is True
    if os.name == "nt":
        assert seen["temp"] and seen["temp"] == seen["tmp"]
        assert Path(seen["temp"]) != tmp_path
        assert seen["existed_during_run"] is True
        assert not Path(seen["temp"]).exists()
    else:
        assert seen["temp"] == str(tmp_path)






