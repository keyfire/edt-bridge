"""The HTTP side of the wrapper: configuration, port discovery and request shape.

None of this touches the network - the probe and urlopen are substituted. What matters is that a
second EDT (which binds the next free port) is still found, that the port which answered is the one
used afterwards, and that the token really travels as a bearer header: without it every call against
a token-protected bridge comes back 401.
"""
import json

import pytest

from edt_bridge_mcp import server

_ENV = (
    "EDT_BRIDGE_PORT", "EDT_BRIDGE_TOKEN", "EDT_BRIDGE_AUTOSTART", "EDT_BRIDGE_PORT_SCAN",
    "EDT_BRIDGE_WORKSPACE", "EDT_BRIDGE_EDT_DIR", "EDT_BRIDGE_START_TIMEOUT",
)


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch):
    for name in _ENV:
        monkeypatch.delenv(name, raising=False)


def test_defaults():
    backend = server.Backend()
    assert backend.port == 8770
    assert backend.token is None
    assert backend.autostart is True


def test_environment_configures_the_backend(monkeypatch):
    monkeypatch.setenv("EDT_BRIDGE_PORT", "9001")
    monkeypatch.setenv("EDT_BRIDGE_TOKEN", "  secret  ")
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")

    backend = server.Backend()

    assert backend.port == 9001
    assert backend.token == "secret", "a token pasted with spaces must still work"
    assert backend.autostart is False


@pytest.mark.parametrize("value, expected", [("0", False), ("false", False), ("no", False),
                                             ("1", True), ("yes", True)])
def test_autostart_flag_spellings(monkeypatch, value, expected):
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", value)
    assert server.Backend().autostart is expected


def test_status_scans_upward_and_pins_the_port_that_answered(monkeypatch):
    """A second EDT instance binds the next free port, so the wrapper scans past the default."""
    backend = server.Backend()
    probed = []

    def _probe(port):
        probed.append(port)
        return {"openProjects": ["APP"]} if port == 8773 else None

    monkeypatch.setattr(backend, "_status_on", _probe)

    assert backend.status() == {"openProjects": ["APP"]}
    assert backend._active_port == 8773, "the live port must be remembered"
    assert probed[0] == 8770, "the configured port is probed first"

    probed.clear()
    backend.status()
    assert probed == [8773], "afterwards the pinned port is probed on its own"


def test_status_is_none_when_nothing_answers(monkeypatch):
    """Nothing answers and nothing listens, whatever runs on this machine: an EDT with the bridge on
    8770 would otherwise send is_up to the busy check, which asks /status with a timeout."""
    backend = server.Backend()
    monkeypatch.setattr(backend, "_status_on", lambda _port, _timeout=None: None)
    monkeypatch.setattr(backend, "_listening", lambda _port, timeout=None: False)
    assert backend.status() is None
    assert backend.is_up() is False


def test_ready_requires_an_open_project(monkeypatch):
    """A bridge whose model holds no project is up but useless - tools would resolve nothing."""
    backend = server.Backend()
    monkeypatch.setattr(backend, "status", lambda: {"openProjects": []})
    assert backend.is_ready() is False

    monkeypatch.setattr(backend, "status", lambda: {"openProjects": ["APP"]})
    assert backend.is_ready() is True


class _Response:
    def __init__(self, payload):
        self._payload = json.dumps(payload).encode("utf-8")

    def read(self, size: int = -1):
        return self._payload if size is None or size < 0 else self._payload[:size]

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def test_forward_sends_the_token_as_a_bearer_header(monkeypatch):
    monkeypatch.setenv("EDT_BRIDGE_TOKEN", "t0ken")
    backend = server.Backend()
    seen = {}

    def _urlopen(request, timeout=None):
        seen["url"] = request.full_url
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.data.decode("utf-8"))
        return _Response({"result": {"ok": True}})

    monkeypatch.setattr(server.urllib.request, "urlopen", _urlopen)

    answer = backend.forward({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})

    assert answer == {"result": {"ok": True}}
    assert seen["headers"]["Authorization"] == "Bearer t0ken"
    assert seen["url"].endswith("/mcp")
    assert seen["body"]["method"] == "tools/list"


def test_forward_without_a_token_sends_no_authorization(monkeypatch):
    backend = server.Backend()
    seen = {}

    def _urlopen(request, timeout=None):
        seen["headers"] = dict(request.headers)
        return _Response({"result": {}})

    monkeypatch.setattr(server.urllib.request, "urlopen", _urlopen)
    backend.forward({"jsonrpc": "2.0"})

    assert "Authorization" not in seen["headers"]


def test_status_probes_send_bearer_token_when_configured(monkeypatch):
    monkeypatch.setenv("EDT_BRIDGE_TOKEN", "guard-token")
    backend = server.Backend()
    monkeypatch.setattr(backend, "_listening", lambda _port, timeout=None: True)
    requests = []

    def _urlopen(request, timeout=None):
        requests.append(request)
        return _Response({
            "name": "edt-bridge",
            "version": "0.64.1",
            "workspace": "/work/demo",
            "openProjects": ["Demo"],
        })

    monkeypatch.setattr(server.urllib.request, "urlopen", _urlopen)

    status = backend._status_on(8770)
    snapshot = backend._status_snapshot(8770)

    assert status["openProjects"] == ["Demo"]
    assert snapshot["state"] == "bridge"
    assert len(requests) == 2
    for req in requests:
        assert isinstance(req, server.urllib.request.Request)
        assert req.full_url == "http://127.0.0.1:8770/status"
        assert req.headers["Authorization"] == "Bearer guard-token"


def test_status_probes_without_token_send_no_authorization(monkeypatch):
    backend = server.Backend()
    monkeypatch.setattr(backend, "_listening", lambda _port, timeout=None: True)
    seen = []

    def _urlopen(request, timeout=None):
        seen.append(request)
        return _Response({
            "name": "edt-bridge",
            "version": "0.64.1",
            "workspace": "/work/demo",
            "openProjects": ["Demo"],
        })

    monkeypatch.setattr(server.urllib.request, "urlopen", _urlopen)

    assert backend._status_on(8770)["openProjects"] == ["Demo"]
    assert backend._status_snapshot(8770)["state"] == "bridge"
    assert seen == ["http://127.0.0.1:8770/status", "http://127.0.0.1:8770/status"]


def test_status_succeeds_through_authenticating_proxy_with_bearer_token(monkeypatch):
    import http.server
    import threading

    expected_auth = "Bearer proxy-secret"
    payload = {
        "name": "edt-bridge",
        "version": "0.64.1",
        "workspace": "/work/demo",
        "openProjects": ["Demo"],
    }

    class AuthStatusHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.headers.get("Authorization") != expected_auth:
                self.send_response(401)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), AuthStatusHandler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setenv("EDT_BRIDGE_PORT", str(port))
        monkeypatch.setenv("EDT_BRIDGE_PORT_SCAN", "0")
        monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")

        no_token = server.Backend()
        assert no_token.status() is None
        assert port in no_token._other
        assert no_token._other_http[port] == 401
        assert no_token.status_all([port])[0] == {"port": port, "state": "http_error", "httpStatus": 401}

        monkeypatch.setenv("EDT_BRIDGE_TOKEN", "proxy-secret")
        with_token = server.Backend()
        assert with_token.status() == payload
        assert with_token.is_up() is True
        assert with_token.status_all([port])[0]["state"] == "bridge"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


@pytest.mark.parametrize("name,arguments,expected_timeout", [
    ("edt_project_errors", {"refresh": True, "waitSeconds": 600}, 1200),
    ("edt_project_errors", {"refresh": True, "waitSeconds": 300}, 900),
    ("edt_project_errors", {"refresh": True}, 720),
    ("edt_project_errors", {"baseline": "save", "waitSeconds": 600}, 1200),
    ("edt_project_errors", {"baseline": "compare", "waitSeconds": 300}, 900),
    ("edt_project_errors", {"baseline": "save"}, 720),
    ("edt_project_errors", {"refresh": False, "waitSeconds": 600}, 600),
    ("edt_project_errors", {"waitSeconds": 600}, 600),
    ("edt_project_errors", {"refresh": True, "waitSeconds": 601}, 600),
    ("edt_project_errors", {"refresh": True, "waitSeconds": 0}, 600),
    ("edt_project_errors", {"refresh": True, "waitSeconds": "bad"}, 600),
    ("edt_project_errors", {"refresh": True, "waitSeconds": True}, 600),
    ("edt_projects", {"refresh": True, "waitSeconds": 600}, 600),
])
def test_validation_refresh_wait_keeps_transport_time_for_build_and_report(
        monkeypatch, name, arguments, expected_timeout):
    backend = server.Backend()
    seen = {}
    def urlopen(request, timeout):
        seen["timeout"] = timeout
        return _Response({"jsonrpc": "2.0", "id": 1, "result": {"content": []}})
    monkeypatch.setattr(server.urllib.request, "urlopen", urlopen)
    backend.forward({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                     "params": {"name": name, "arguments": arguments}})
    assert seen["timeout"] == expected_timeout
