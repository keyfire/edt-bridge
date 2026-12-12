"""Port-holder diagnostics, unknown-argument suggestions, and bilingual objectType handling."""
import json
import socket

import pytest

from edt_bridge_mcp import cli, server, toolsets


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in tuple(__import__("os").environ):
        if name.startswith("EDT_BRIDGE_"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(server, "load_plugin_tools", lambda: ({}, None))


def _recorder(monkeypatch, backend):
    srv = server.StdioServer(backend)
    frames = []
    monkeypatch.setattr(srv, "_send", frames.append)
    monkeypatch.setattr(srv, "_kick_background_start", lambda: None)
    return srv, frames


# -- 1. Port and process diagnostics -----------------------------------------


def test_parse_windows_netstat_prefers_loopback_and_handles_localized_state():
    sample = "\n".join([
        "  TCP    0.0.0.0:8770           0.0.0.0:0              LISTENING       1111",
        "  TCP    127.0.0.1:8770         0.0.0.0:0              LISTENING       2222",
        "  TCP    127.0.0.1:8770         127.0.0.1:51000        ESTABLISHED     3333",
        "  TCP    [::1]:8771             [::]:0                 ПРОСЛУШИВАНИЕ   4444",
    ])
    assert server._parse_windows_netstat(sample, 8770) == 2222
    assert server._parse_windows_netstat(sample, 8771) == 4444
    assert server._parse_windows_netstat(sample, 8772) is None


def test_parse_posix_ss_and_lsof_extract_pid_and_name():
    ss_out = (
        'LISTEN 0 50 127.0.0.1:8770 0.0.0.0:* users:(("1cedtc",pid=5432,fd=42))\n'
        'LISTEN 0 50 127.0.0.1:8771 0.0.0.0:* users:(pid=6789)\n'
    )
    assert server._parse_posix_ss(ss_out, 8770) == (5432, "1cedtc")
    assert server._parse_posix_ss(ss_out, 8771) == (6789, None)
    assert server._parse_posix_ss(ss_out, 8772) is None

    lsof_out = "p9876\ncjava\nn127.0.0.1:8770\n"
    assert server._parse_posix_lsof(lsof_out) == (9876, "java")


def test_busy_port_diagnostic_names_holder_and_commands_without_leaking_token(monkeypatch):
    monkeypatch.setenv("EDT_BRIDGE_PORT", "8770")
    monkeypatch.setenv("EDT_BRIDGE_PORT_SCAN", "0")
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")
    monkeypatch.setenv("EDT_BRIDGE_TOKEN", "top-secret-token-value")
    monkeypatch.setenv("EDT_BRIDGE_WORKSPACE", "/tmp/demo-ws")

    backend = server.Backend()
    monkeypatch.setattr(backend, "_listening", lambda port, timeout=None: True)
    monkeypatch.setattr(backend, "_target_status", lambda port, timeout=None: None)
    monkeypatch.setattr(backend, "_port_listener", lambda port: (4242, "1cedtc.exe"))

    ready, why = backend.ensure(wait=True)

    assert ready is False
    assert "not running" not in why
    assert "port 8770 accepts connections (held by PID 4242 (1cedtc.exe))" in why
    assert "status --all" in why
    assert "doctor" in why
    assert "shutdown --force" in why
    assert "top-secret-token-value" not in why


def test_down_diagnostic_reports_holder_or_free_port_without_leaking_token(monkeypatch):
    monkeypatch.setenv("EDT_BRIDGE_PORT", "8775")
    monkeypatch.setenv("EDT_BRIDGE_PORT_SCAN", "0")
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")
    monkeypatch.setenv("EDT_BRIDGE_TOKEN", "super-secret-bearer")

    backend = server.Backend()
    backend._other.add(8775)
    monkeypatch.setattr(backend, "status", lambda: None)
    monkeypatch.setattr(backend, "_listening", lambda port, timeout=None: True)
    monkeypatch.setattr(backend, "_port_listener", lambda port: (7777, "java.exe"))

    ready, why = backend.ensure(wait=True)
    assert ready is False
    assert why.startswith("bridge is not running and autostart is disabled")
    assert "PID 7777 (java.exe)" in why
    assert "status --all" in why
    assert "shutdown --force" in why
    assert "--port auto --workspace <scratch>" in why
    assert "edt-bridge-mcp validate" in why
    assert "1cedtcli" in why
    assert "super-secret-bearer" not in why

    backend_free = server.Backend()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        backend_free.port = backend_free._active_port = sock.getsockname()[1]
    monkeypatch.setattr(backend_free, "status", lambda: None)
    monkeypatch.setattr(backend_free, "_listening", lambda port, timeout=None: False)

    ready_free, why_free = backend_free.ensure(wait=True)
    assert ready_free is False
    assert why_free.startswith("bridge is not running and autostart is disabled")
    assert f"Nothing is listening on 127.0.0.1:{backend_free.port}" in why_free
    assert "super-secret-bearer" not in why_free


def test_down_diagnostic_reports_listening_port_when_holder_is_unknown(monkeypatch):
    import io
    import urllib.error

    monkeypatch.setenv("EDT_BRIDGE_PORT", "8776")
    monkeypatch.setenv("EDT_BRIDGE_PORT_SCAN", "0")
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")
    monkeypatch.setenv("EDT_BRIDGE_TOKEN", "secret-proxy-token")

    backend = server.Backend()
    monkeypatch.setattr(backend, "_listening", lambda port, timeout=None: True)
    monkeypatch.setattr(backend, "_port_listener", lambda port: None)

    def _raise_401(req, timeout=None):
        raise urllib.error.HTTPError(
            "http://127.0.0.1:8776/status", 401, "Unauthorized", {}, io.BytesIO(b""),
        )

    monkeypatch.setattr(server.urllib.request, "urlopen", _raise_401)

    ready, why = backend.ensure(wait=True)
    assert ready is False
    assert "Nothing is listening" not in why
    assert "Something is listening on 127.0.0.1:8776" in why
    assert "HTTP 401" in why
    assert "EDT_BRIDGE_TOKEN" in why
    assert "secret-proxy-token" not in why

    with pytest.raises(RuntimeError) as exc_info:
        backend.call_tool("edt_projects", {})
    err_text = str(exc_info.value)
    assert "Nothing is listening" not in err_text
    assert "Something is listening on 127.0.0.1:8776" in err_text
    assert "HTTP 401" in err_text
    assert "EDT_BRIDGE_TOKEN" in err_text
    assert "secret-proxy-token" not in err_text


def test_down_diagnostic_reports_http_code_and_non_bridge_without_holder(monkeypatch):
    import io
    import urllib.error

    monkeypatch.setenv("EDT_BRIDGE_PORT", "8777")
    monkeypatch.setenv("EDT_BRIDGE_PORT_SCAN", "0")
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")

    backend = server.Backend()
    monkeypatch.setattr(backend, "_listening", lambda port, timeout=None: True)
    monkeypatch.setattr(backend, "_port_listener", lambda port: None)

    def _raise_404(req, timeout=None):
        raise urllib.error.HTTPError(
            "http://127.0.0.1:8777/status", 404, "Not Found", {}, io.BytesIO(b""),
        )

    monkeypatch.setattr(server.urllib.request, "urlopen", _raise_404)
    ready, why = backend.ensure(wait=True)
    assert ready is False
    assert "Nothing is listening" not in why
    assert "Something is listening on 127.0.0.1:8777" in why
    assert "HTTP 404" in why
    assert "did not answer as the bridge of this workspace" in why

    backend_other = server.Backend()
    backend_other._other.add(8777)
    monkeypatch.setattr(backend_other, "status", lambda: None)
    monkeypatch.setattr(backend_other, "_listening", lambda port, timeout=None: True)
    monkeypatch.setattr(backend_other, "_port_listener", lambda port: None)
    ready_other, why_other = backend_other.ensure(wait=True)
    assert ready_other is False
    assert "Nothing is listening" not in why_other
    assert "Something is listening on 127.0.0.1:8777" in why_other
    assert "did not answer as the bridge of this workspace" in why_other

    # When PID is known and /status returned 401, both the holder and the HTTP 401 hint appear.
    monkeypatch.setattr(backend, "_port_listener", lambda port: (5150, "nginx"))
    ready_holder, why_holder = backend.ensure(wait=True)
    assert ready_holder is False
    assert "PID 5150 (nginx)" in why_holder
    assert "HTTP 401" not in why_holder  # backend saw 404 above
    assert "HTTP 404" in why_holder


def test_unavailable_backend_hints_cli_call_syntax_and_busy_port_workarounds(monkeypatch, capsys):
    monkeypatch.setenv("EDT_BRIDGE_PORT", "8770")
    monkeypatch.setenv("EDT_BRIDGE_PORT_SCAN", "0")
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")
    monkeypatch.setenv("EDT_BRIDGE_TOKEN", "do-not-leak-token")

    backend = server.Backend()
    monkeypatch.setattr(backend, "status", lambda: None)
    monkeypatch.setattr(backend, "_listening", lambda port, timeout=None: False)

    srv, frames = _recorder(monkeypatch, backend)
    srv.handle({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "edt_metadata_details", "arguments": {"projectName": "Demo", "fqn": "Catalog.Items"}},
    })
    mcp_text = frames[-1]["result"]["content"][0]["text"]
    assert frames[-1]["result"]["isError"] is True
    for expected in (
        "EDT_BRIDGE_AUTOSTART=0",
        "edt-bridge-mcp call <tool>",
        "--json",
        "--json-file",
        "--stdin",
        "no `--args`",
        "--port auto --workspace <scratch>",
        "edt-bridge-mcp validate",
        "1cedtcli",
    ):
        assert expected in mcp_text, f"missing {expected!r} in MCP error: {mcp_text}"
    assert "do-not-leak-token" not in mcp_text

    monkeypatch.setattr(server, "Backend", lambda: backend)
    rc = cli.run("call", ["edt_metadata_details"])
    err = capsys.readouterr().err
    assert rc == 1
    assert "no bridge to call:" in err
    assert "--json-file" in err
    assert "--port auto --workspace <scratch>" in err
    assert "edt-bridge-mcp validate" in err
    assert "1cedtcli" in err
    assert "do-not-leak-token" not in err


def test_busy_port_diagnostic_suggests_free_port_and_offline_validate(monkeypatch):
    monkeypatch.setenv("EDT_BRIDGE_PORT", "8770")
    monkeypatch.setenv("EDT_BRIDGE_PORT_SCAN", "0")
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")

    backend = server.Backend()
    monkeypatch.setattr(backend, "_listening", lambda port, timeout=None: True)
    monkeypatch.setattr(backend, "_target_status", lambda port, timeout=None: None)
    monkeypatch.setattr(backend, "_port_listener", lambda port: (9090, "1cedtc.exe"))

    ready, why = backend.ensure(wait=True)
    assert ready is False
    assert "PID 9090 (1cedtc.exe)" in why
    assert "--port auto --workspace <scratch>" in why
    assert "edt-bridge-mcp validate" in why
    assert "1cedtcli" in why


# -- 2. Unknown arguments and edt_support_status alias -----------------------


def test_nearest_argument_suggests_common_shorthands_and_typos():
    assert server.nearest_argument("project", ["projectName", "fqn"]) == "projectName"
    assert server.nearest_argument("object", ["projectName", "fqn"]) == "fqn"
    assert server.nearest_argument("fqn", ["projectName", "objectFqn"]) == "objectFqn"
    assert server.nearest_argument("object", ["projectName", "objectFqn"]) == "objectFqn"
    assert server.nearest_argument("project_name", ["projectName", "fqn"]) == "projectName"
    assert server.nearest_argument("whatever", ["projectName", "fqn"]) is None


def test_help_options_suggests_close_argument_names():
    with pytest.raises(ValueError) as exc_info:
        toolsets.help_options({"tools": "edt_projects"})
    message = str(exc_info.value)
    assert "did you mean 'tool'?" in message
    assert "Arguments this tool takes: brief, tool" in message


def test_stdio_server_normalizes_support_status_fqn_alias_and_rejects_both(monkeypatch):
    backend = server.Backend()
    monkeypatch.setattr(backend, "ensure", lambda wait: (True, "up"))
    forwarded = []
    monkeypatch.setattr(
        backend,
        "forward",
        lambda payload: forwarded.append(payload) or {
            "jsonrpc": "2.0", "id": payload["id"],
            "result": {"content": [{"type": "text", "text": '{"status": "EDITABLE"}'}]},
        },
    )
    srv, frames = _recorder(monkeypatch, backend)

    srv.handle({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "edt_support_status", "arguments": {"projectName": "Demo", "fqn": "Catalog.Items"}},
    })
    assert forwarded[0]["params"]["arguments"] == {"projectName": "Demo", "objectFqn": "Catalog.Items"}
    assert not frames[-1]["result"].get("isError")

    srv.handle({
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {
            "name": "edt_support_status",
            "arguments": {"projectName": "Demo", "fqn": "Catalog.Items", "objectFqn": "Catalog.Items"},
        },
    })
    assert frames[-1]["result"]["isError"] is True
    assert "pass only one of 'objectFqn' and 'fqn'" in frames[-1]["result"]["content"][0]["text"]


def test_stdio_server_enriches_older_bridge_unknown_argument_reply(monkeypatch):
    backend = server.Backend()
    monkeypatch.setattr(backend, "ensure", lambda wait: (True, "up"))
    monkeypatch.setattr(
        backend,
        "forward",
        lambda payload: {
            "jsonrpc": "2.0",
            "id": payload["id"],
            "result": {
                "isError": True,
                "content": [{
                    "type": "text",
                    "text": (
                        "edt_metadata_details: unknown arguments 'project', 'object'. "
                        "Nothing was done - an argument that is not in the schema would be dropped, "
                        "and the answer would read as success. Arguments this tool takes: fqn, projectName"
                    ),
                }],
            },
        },
    )
    srv, frames = _recorder(monkeypatch, backend)

    srv.handle({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "edt_metadata_details", "arguments": {"project": "Demo", "object": "Catalog.Items"}},
    })
    text = frames[-1]["result"]["content"][0]["text"]
    assert "'project' (did you mean 'projectName'?)" in text
    assert "'object' (did you mean 'fqn'?)" in text
    assert "Arguments this tool takes: fqn, projectName" in text


# -- 3. Bilingual objectType in edt_create_object ----------------------------


@pytest.mark.parametrize("raw, expected", [
    ("РегламентноеЗадание", "ScheduledJob"),
    ("Регламентное задание", "ScheduledJob"),
    ("РегламентныеЗадания", "ScheduledJob"),
    ("ScheduledJob", "ScheduledJob"),
    ("ScheduledJobs", "ScheduledJob"),
    ("Отчёт", "Report"),
    ("HTTP-сервис", "HTTPService"),
    ("Бизнес-процесс", "BusinessProcess"),
    ("Общие модули", "CommonModule"),
    ("Справочник", "Catalog"),
])
def test_resolve_object_type_supports_bilingual_forms(raw, expected):
    assert server.resolve_object_type(raw) == expected


def test_unknown_object_type_message_gives_bilingual_hint():
    message = server.unknown_object_type_message("ScheduledJb")
    assert "did you mean 'ScheduledJob'" in message
    assert "РегламентноеЗадание (ScheduledJob)" in message
    assert "Справочник (Catalog)" in message


def test_stdio_server_normalizes_create_object_type_and_enriches_unknown(monkeypatch):
    backend = server.Backend()
    monkeypatch.setattr(backend, "ensure", lambda wait: (True, "up"))
    forwarded = []

    def fake_forward(payload):
        forwarded.append(payload)
        obj_type = payload["params"]["arguments"].get("objectType")
        if obj_type == "ScheduledJob":
            return {
                "jsonrpc": "2.0", "id": payload["id"],
                "result": {"content": [{"type": "text", "text": json.dumps({"ok": True, "eClass": "ScheduledJob"})}]},
            }
        return {
            "jsonrpc": "2.0", "id": payload["id"],
            "result": {"content": [{"type": "text", "text": json.dumps({
                "ok": False, "typeKnown": False, "objectType": obj_type,
                "message": f'unknown objectType: "{obj_type}" (supported: Справочник/Документ)',
            }, ensure_ascii=False)}]},
        }

    monkeypatch.setattr(backend, "forward", fake_forward)
    srv, frames = _recorder(monkeypatch, backend)

    srv.handle({
        "jsonrpc": "2.0", "id": 10, "method": "tools/call",
        "params": {
            "name": "edt_create_object",
            "arguments": {"projectName": "Demo", "objectType": "РегламентноеЗадание", "name": "SyncJob"},
        },
    })
    assert forwarded[0]["params"]["arguments"]["objectType"] == "ScheduledJob"

    srv.handle({
        "jsonrpc": "2.0", "id": 11, "method": "tools/call",
        "params": {
            "name": "edt_create_object",
            "arguments": {"projectName": "Demo", "objectType": "ScheduledJb", "name": "SyncJob"},
        },
    })
    payload = json.loads(frames[-1]["result"]["content"][0]["text"])
    assert "did you mean 'ScheduledJob'" in payload["message"]
    assert "РегламентноеЗадание (ScheduledJob)" in payload["message"]


def test_metadata_objects_normalizes_project_namecontains_and_kind_aliases(monkeypatch):
    backend = server.Backend()
    monkeypatch.setattr(backend, "ensure", lambda wait: (True, "up"))
    forwarded: list[dict] = []
    monkeypatch.setattr(
        backend,
        "forward",
        lambda payload: forwarded.append(payload) or {
            "jsonrpc": "2.0", "id": payload["id"],
            "result": {"content": [{"type": "text", "text": "{}"}]},
        },
    )
    srv, frames = _recorder(monkeypatch, backend)
    srv.handle({
        "jsonrpc": "2.0", "id": 12, "method": "tools/call",
        "params": {
            "name": "edt_metadata_objects",
            "arguments": {"project": "Demo", "kind": "Report", "nameContains": "Заказ"},
        },
    })
    assert forwarded[0]["params"]["arguments"] == {
        "projectName": "Demo",
        "type": "Report",
        "nameFilter": "Заказ",
    }

    srv.handle({
        "jsonrpc": "2.0", "id": 13, "method": "tools/call",
        "params": {
            "name": "edt_metadata_objects",
            "arguments": {"projectName": "Demo", "metadataType": "Document"},
        },
    })
    assert forwarded[1]["params"]["arguments"] == {"projectName": "Demo", "type": "Document"}

    srv.handle({
        "jsonrpc": "2.0", "id": 14, "method": "tools/call",
        "params": {
            "name": "edt_metadata_objects",
            "arguments": {"project": "Demo", "projectName": "Demo"},
        },
    })
    assert frames[-1]["result"]["isError"] is True
    assert "pass only one of 'projectName' and 'project'" in frames[-1]["result"]["content"][0]["text"]
    assert server.nearest_argument("nameContains", ["limit", "nameFilter", "projectName", "type"]) == "nameFilter"

