"""Tests for `edt-bridge-mcp call --project-path` and `--ephemeral`."""
from __future__ import annotations

import json
from pathlib import Path

from edt_bridge_mcp import cli, server


class _FakeBackend:
    def __init__(self, *, autostart=False, running_bridges=None, projects_by_port=None):
        self.autostart = autostart
        self.workspace = None
        self.port = 8770
        self.port_auto = False
        self._port_explicit = False
        self.allow_empty_workspace = False
        self.start_timeout = 10
        self._active_port = 8770
        self._confirmed_port = None
        self._running_bridges = running_bridges or []
        self._projects_by_port = projects_by_port or {}
        self.calls = []
        self.ensured = []
        self.shutdown_calls = []
        self.ephemeral_status_ready = True
        self._ephemeral_up = False

    @staticmethod
    def _path_key(path: str) -> str:
        return str(Path(path).resolve()).casefold()

    def _choose_free_port(self) -> int:
        return 8799

    def _clear_workspace_port(self) -> None:
        pass

    def status_all(self, ports=None):
        return list(self._running_bridges)

    def status(self):
        if not self._ephemeral_up:
            return None
        return {
            "name": "edt-bridge",
            "version": "0.70.1",
            "workspace": self.workspace,
            "servicesReady": True,
            "projects": [{"name": "Demo", "modelReady": self.ephemeral_status_ready}],
        }

    def headless_pids(self):
        return []

    def stop_headless(self, force=False, report=None):
        return True, []

    def ensure(self, wait: bool, *, allow_empty_workspace: bool = False):
        self.ensured.append((self.workspace, wait, allow_empty_workspace))
        if not self.autostart:
            return False, "autostart disabled"
        self._ephemeral_up = True
        return True, "started"

    def shutdown(self, force: bool = False):
        self.shutdown_calls.append((self._active_port, force))
        self._ephemeral_up = False
        return {"message": "shutting down"}

    def forward(self, payload: dict):
        params = payload.get("params") or {}
        tool = params.get("name")
        args = params.get("arguments") or {}
        self.calls.append((self._active_port, tool, args))
        if tool == "edt_projects":
            projs = self._projects_by_port.get(self._active_port, [])
            return {
                "jsonrpc": "2.0",
                "id": 1,
                "result": {"content": [{"type": "text", "text": json.dumps({"projects": projs})}]},
            }
        if tool == "edt_import_project":
            return {
                "jsonrpc": "2.0",
                "id": 1,
                "result": {"content": [{"type": "text", "text": json.dumps({"ok": True, "name": "Demo"})}]},
            }
        return {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {"content": [{"type": "text", "text": json.dumps({"called": tool, "port": self._active_port})}]},
        }


def test_call_project_path_attaches_to_running_bridge_with_autostart_off(monkeypatch, tmp_path, capsys):
    proj_dir = tmp_path / "DemoWorktree"
    proj_dir.mkdir()
    (proj_dir / ".project").write_text("<projectDescription/>", encoding="utf-8", newline="")

    fake = _FakeBackend(
        autostart=False,
        running_bridges=[
            {"port": 8770, "state": "bridge", "workspace": str(tmp_path / "ws-other")},
            {"port": 8772, "state": "bridge", "workspace": str(tmp_path / "ws-match")},
        ],
        projects_by_port={
            8770: [{"name": "Other", "location": str(tmp_path / "OtherProj")}],
            8772: [{"name": "Demo", "location": str(proj_dir)}],
        },
    )
    # Mark ensure to succeed when already matched (attached bridge is up).
    orig_ensure = fake.ensure
    fake.ensure = lambda wait, **kw: (True, "up") if fake._active_port == 8772 else orig_ensure(wait, **kw)
    monkeypatch.setattr(server, "Backend", lambda: fake)
    monkeypatch.setattr(server, "load_plugin_tools", lambda: ({}, None))

    code = cli.run("call", ["edt_metadata_objects", "--project-path", str(proj_dir)])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out == {"called": "edt_metadata_objects", "port": 8772}
    assert fake.shutdown_calls == []


def test_call_project_path_refuses_when_autostart_disabled_without_ephemeral(monkeypatch, tmp_path, capsys):
    proj_dir = tmp_path / "DemoWorktree"
    proj_dir.mkdir()
    (proj_dir / ".project").write_text("<projectDescription/>", encoding="utf-8", newline="")

    fake = _FakeBackend(autostart=False, running_bridges=[])
    monkeypatch.setattr(server, "Backend", lambda: fake)
    monkeypatch.setattr(server, "load_plugin_tools", lambda: ({}, None))

    code = cli.run("call", ["edt_metadata_objects", "--project-path", str(proj_dir)])
    assert code == 1
    err = capsys.readouterr().err
    assert "--ephemeral" in err
    assert fake.ensured == []


def test_call_project_path_ephemeral_imports_calls_and_cleans_up_workspace(monkeypatch, tmp_path, capsys):
    proj_dir = tmp_path / "DemoWorktree"
    proj_dir.mkdir()
    (proj_dir / ".project").write_text("<projectDescription/>", encoding="utf-8", newline="")

    fake = _FakeBackend(autostart=False, running_bridges=[])
    monkeypatch.setattr(server, "Backend", lambda: fake)
    monkeypatch.setattr(server, "load_plugin_tools", lambda: ({}, None))

    code = cli.run("call", ["edt_metadata_objects", "--project-path", str(proj_dir), "--ephemeral"])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out == {"called": "edt_metadata_objects", "port": 8799}
    assert fake.calls[0][1] == "edt_import_project"
    assert fake.calls[0][2]["path"] == str(proj_dir.resolve())
    assert fake.calls[0][2]["apply"] is True
    assert fake.calls[1][1] == "edt_metadata_objects"
    assert fake.shutdown_calls == [(8799, True)]
    # Ephemeral temporary workspace must be removed after the call
    assert fake.workspace is not None
    assert not Path(fake.workspace).exists()


def test_call_project_path_flag_conflicts(monkeypatch, tmp_path, capsys):
    proj_dir = tmp_path / "DemoWorktree"
    proj_dir.mkdir()
    fake = _FakeBackend(autostart=False)
    monkeypatch.setattr(server, "Backend", lambda: fake)
    monkeypatch.setattr(server, "load_plugin_tools", lambda: ({}, None))

    assert cli.run("call", ["edt_projects", "--ephemeral"]) == 1
    assert "--ephemeral requires --project-path" in capsys.readouterr().err

    assert cli.run("call", ["edt_projects", "--project-path", str(proj_dir), "--workspace", str(tmp_path)]) == 1
    assert "--project-path cannot be combined with --workspace" in capsys.readouterr().err

    assert cli.run("call", ["edt_projects", "--project-path", str(proj_dir), "--ephemeral", "--no-autostart"]) == 1
    assert "--ephemeral cannot be combined with --no-autostart" in capsys.readouterr().err


def test_ephemeral_bridge_cleans_up_on_keyboard_interrupt(tmp_path):
    proj_dir = tmp_path / "DemoWorktree"
    proj_dir.mkdir()
    (proj_dir / ".project").write_text("<projectDescription/>", encoding="utf-8", newline="")

    fake = _FakeBackend(autostart=True)
    orig_ensure = fake.ensure

    def _interrupt_ensure(wait, **kw):
        orig_ensure(wait, **kw)
        raise KeyboardInterrupt()

    fake.ensure = _interrupt_ensure
    import pytest
    with pytest.raises(KeyboardInterrupt):
        cli._start_ephemeral_project_bridge(fake, proj_dir)
    assert fake.shutdown_calls == [(8799, True)]
    assert fake.workspace is not None and not Path(fake.workspace).exists()
