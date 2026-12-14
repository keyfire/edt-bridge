"""Multi-instance probes preserve workspace identity and never start EDT."""
import contextlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from edt_bridge_mcp import cli, server

@contextlib.contextmanager
def listener(payload):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *args): pass
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    try: yield http.server_address[1]
    finally:
        http.shutdown()
        http.server_close()
        thread.join()

def test_all_includes_other_workspaces_and_project_readiness():
    first = {"name": "edt-bridge", "version": "0.28.0", "workspace": "/work/a",
             "projects": [{"name": "A", "dtProject": True, "modelReady": False}]}
    second = {"name": "edt-bridge", "version": "0.29.0", "workspace": "/work/b",
              "projects": [{"name": "B", "dtProject": True, "modelReady": True}]}
    with listener(first) as a, listener(second) as b:
        backend = server.Backend()
        backend.workspace = "/work/a"
        active = backend._active_port
        rows = backend.status_all([b, a, b])
        assert [r["port"] for r in rows] == sorted([a, b])
        by_workspace = {r["workspace"]: r for r in rows}
        assert by_workspace["/work/a"]["projects"][0]["modelReady"] is False
        assert by_workspace["/work/b"]["projects"][0]["modelReady"] is True
        assert all(r["state"] == "bridge" for r in rows)
        assert backend._active_port == active

def test_all_separates_foreign_http_and_unavailable_port():
    with listener({"name": "another-service", "version": "1"}) as foreign:
        with listener({}) as closed: pass
        states = {r["port"]: r["state"] for r in server.Backend().status_all([foreign, closed])}
        assert states == {foreign: "foreign_http", closed: "unavailable"}

def test_cli_all_never_ensures_or_starts_edt(monkeypatch, capsys):
    monkeypatch.setattr(server.Backend, "ensure", lambda *a, **k: pytest.fail("status must not start EDT"))
    payload = {"name": "edt-bridge", "version": "0.28.0", "workspace": "/work/a", "projects": []}
    with listener(payload) as port:
        assert cli.run("status", ["--all", "--ports", str(port)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["bridges"][0]["workspace"] == "/work/a"
    assert result["bridges"][0]["port"] == port
    assert result["otherServices"] == []
    assert result["unavailable"] == []

@pytest.mark.parametrize("text", ["0", "65536", "x", "8771-8770", "1-1000"])
def test_ports_reject_invalid_or_excessive_scan(text):
    with pytest.raises(SystemExit): cli._parse("status", ["--all", "--ports", text])

def test_ports_require_all():
    assert cli.run("status", ["--ports", "8770"]) == 1


def test_old_bridge_keeps_unknown_model_readiness_explicit():
    payload = {"name": "edt-bridge", "version": "0.27.0", "workspace": "/work/old", "openProjects": ["Demo"]}
    with listener(payload) as port:
        row = server.Backend().status_all([port])[0]
    assert row["projects"] == [{"name": "Demo", "modelReady": None}]
    assert row["edtVersion"] is None
    assert row["bridgeBundleVersion"] is None


def test_non_http_listener_is_not_a_bridge():
    import socketserver
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            # Closing with unread request bytes can produce a Windows TCP reset instead of the bad status line.
            self.request.settimeout(3)
            request = bytearray()
            while b"\r\n\r\n" not in request:
                chunk = self.request.recv(4096)
                if not chunk or len(request) + len(chunk) > 16384:
                    return
                request.extend(chunk)
            self.request.sendall(b"not HTTP\r\n")
    tcp = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=tcp.serve_forever, daemon=True)
    thread.start()
    try:
        row = server.Backend().status_all([tcp.server_address[1]])[0]
        assert row["state"] == "non_http"
    finally:
        tcp.shutdown()
        tcp.server_close()
        thread.join()


def test_ports_accept_ranges_and_deduplicate():
    args = cli._parse("status", ["--all", "--ports", "8772-8774,8770,8773"])
    assert args.ports == [8770, 8772, 8773, 8774]


def test_status_all_bounds_hung_tarpit_socket_within_timeout():
    import socket
    import time

    stop = threading.Event()
    tarpit = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tarpit.bind(("127.0.0.1", 0))
    tarpit.listen(5)
    tarpit.settimeout(0.2)
    conns: list[socket.socket] = []

    def _accept_and_hold():
        while not stop.is_set():
            try:
                conn, _ = tarpit.accept()
                conns.append(conn)
            except OSError:
                continue

    th = threading.Thread(target=_accept_and_hold, daemon=True)
    th.start()
    payload = {"name": "edt-bridge", "version": "0.73.0", "workspace": "/work/live", "projects": []}
    try:
        with listener(payload) as live_port:
            tarpit_port = tarpit.getsockname()[1]
            t0 = time.monotonic()
            rows = server.Backend().status_all([tarpit_port, live_port], timeout=0.6)
            elapsed = time.monotonic() - t0
            assert elapsed < 2.0
            by_port = {r["port"]: r["state"] for r in rows}
            assert by_port[live_port] == "bridge"
            assert by_port[tarpit_port] == "unresponsive"
    finally:
        stop.set()
        for c in conns:
            with contextlib.suppress(OSError):
                c.close()
        tarpit.close()


def test_status_all_handles_corrupt_oversized_and_stale_registry_fast(tmp_path, monkeypatch):
    import tempfile
    import time

    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    # Corrupt JSON, oversized file, invalid port types, and several stale closed ports
    (tmp_path / "edtbridge-corrupt.port.json").write_text("{broken json", encoding="utf-8")
    (tmp_path / "edtbridge-huge.port.json").write_text(" " * 32768, encoding="utf-8")
    (tmp_path / "edtbridge-badtype.port.json").write_text(
        json.dumps({"workspace": "/x", "port": "not-an-int"}), encoding="utf-8"
    )
    (tmp_path / "edtbridge-badport.port.json").write_text(
        json.dumps({"workspace": "/x", "port": 99999}), encoding="utf-8"
    )
    for idx in range(15):
        (tmp_path / f"edtbridge-stale-{idx}.port.json").write_text(
            json.dumps({"workspace": f"/stale/{idx}", "port": 49100 + idx}), encoding="utf-8"
        )

    payload = {"name": "edt-bridge", "version": "0.73.0", "workspace": "/work/reg", "projects": []}
    with listener(payload) as live_port:
        (tmp_path / "edtbridge-live.port.json").write_text(
            json.dumps({"workspace": "/work/reg", "port": live_port}), encoding="utf-8"
        )
        backend = server.Backend()
        backend.port = 49080
        backend.scan_range = 2
        t0 = time.monotonic()
        rows = backend.status_all(timeout=2.0)
        elapsed = time.monotonic() - t0
        assert elapsed < 3.0
        bridges = [r for r in rows if r["state"] == "bridge"]
        assert len(bridges) == 1
        assert bridges[0]["port"] == live_port
        # Stale unavailable registered ports must not bloat unavailable output
        assert all(r["port"] < 49100 or r["port"] == live_port for r in rows)


def test_port_listener_and_process_name_use_devnull_and_short_timeout(monkeypatch):
    import subprocess

    calls: list[dict] = []

    class _FakeCompleted:
        stdout = b""

    def _fake_run(cmd, **kwargs):
        calls.append({"cmd": cmd, "kwargs": kwargs})
        return _FakeCompleted()

    monkeypatch.setattr(subprocess, "run", _fake_run)
    server.port_listener(8770)
    assert calls, "expected subprocess.run to be called by port_listener"
    for call in calls:
        assert call["kwargs"].get("stdin") is subprocess.DEVNULL
        assert call["kwargs"].get("timeout", 99) <= server.SUBPROCESS_PROBE_TIMEOUT

