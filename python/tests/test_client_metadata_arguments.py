"""Safe stripping of undeclared client UI metadata arguments (such as toolSummary)."""
import argparse
import json

import pytest

from edt_bridge_mcp import cli, plugins, server, toolsets


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in tuple(__import__("os").environ):
        if name.startswith("EDT_BRIDGE_"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(server, "load_plugin_tools", lambda: ({}, None))


def _recorder(monkeypatch, backend, plugin_map=None):
    if plugin_map is not None:
        monkeypatch.setattr(server, "load_plugin_tools", lambda: (dict(plugin_map), None))
    srv = server.StdioServer(backend)
    frames = []
    monkeypatch.setattr(srv, "_send", frames.append)
    monkeypatch.setattr(srv, "_kick_background_start", lambda: None)
    monkeypatch.setattr(srv, "_announce_when_ready", lambda: None)
    return srv, frames


def test_bridge_tool_strips_undeclared_tool_summary_before_forwarding(monkeypatch):
    backend = server.Backend()
    monkeypatch.setattr(backend, "ensure", lambda wait, **kw: (True, "up"))
    forwarded = []
    monkeypatch.setattr(
        backend,
        "forward",
        lambda payload: forwarded.append(payload) or {
            "jsonrpc": "2.0",
            "id": payload["id"],
            "result": {"content": [{"type": "text", "text": json.dumps({"ok": True})}]},
        },
    )
    srv, frames = _recorder(monkeypatch, backend)

    srv.handle({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "edt_projects",
            "arguments": {"details": True, "toolSummary": "List workspace projects"},
        },
    })
    assert forwarded[0]["params"]["arguments"] == {"details": True}
    assert not frames[-1]["result"].get("isError")

    srv.handle({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "edt_support_status",
            "arguments": {
                "projectName": "Demo",
                "fqn": "Catalog.Items",
                "toolSummary": "Check support mode",
            },
        },
    })
    assert forwarded[1]["params"]["arguments"] == {
        "projectName": "Demo",
        "objectFqn": "Catalog.Items",
    }
    assert not frames[-1]["result"].get("isError")


def test_bridge_tool_preserves_tool_summary_when_live_schema_declares_it(monkeypatch):
    backend = server.Backend()
    monkeypatch.setattr(backend, "is_up", lambda: True)
    monkeypatch.setattr(backend, "ensure", lambda wait, **kw: (True, "up"))
    forwarded = []

    def fake_forward(payload):
        if payload.get("method") == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": payload["id"],
                "result": {
                    "tools": [{
                        "name": "edt_custom_summary_tool",
                        "description": "Custom tool declaring toolSummary.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "projectName": {"type": "string"},
                                "toolSummary": {"type": "string"},
                            },
                        },
                    }],
                },
            }
        forwarded.append(payload)
        return {
            "jsonrpc": "2.0",
            "id": payload["id"],
            "result": {"content": [{"type": "text", "text": "{}"}]},
        }

    monkeypatch.setattr(backend, "forward", fake_forward)
    srv, frames = _recorder(monkeypatch, backend)
    srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    srv.handle({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "edt_custom_summary_tool",
            "arguments": {"projectName": "Demo", "toolSummary": "Keep me"},
        },
    })
    assert forwarded[0]["params"]["arguments"] == {
        "projectName": "Demo",
        "toolSummary": "Keep me",
    }
    assert not frames[-1]["result"].get("isError")


def test_local_tools_strip_tool_summary_and_reject_other_unknowns(monkeypatch):
    backend = server.Backend()
    opened = []
    monkeypatch.setattr(
        backend,
        "open_gui",
        lambda force=False, timeout=90: opened.append((force, timeout)) or (True, ["opened"]),
    )
    srv, frames = _recorder(monkeypatch, backend)

    srv.handle({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "edt_open_gui",
            "arguments": {"force": True, "toolSummary": "Open EDT GUI"},
        },
    })
    assert opened == [(True, 90)]
    reply = next(frame for frame in frames if frame.get("id") == 1)
    assert not reply["result"].get("isError")

    srv.handle({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "edt_open_gui",
            "arguments": {"toolSummary": "Open EDT GUI", "forced": True},
        },
    })
    assert frames[-1]["result"]["isError"] is True
    err_text = frames[-1]["result"]["content"][0]["text"]
    assert "'forced' (did you mean 'force'?)" in err_text
    assert "toolSummary" not in err_text

    assert server.unknown_arguments("edt_open_gui", {"toolSummary": "Open GUI"}) is None
    refusal = server.unknown_arguments("edt_open_gui", {"toolSummary": "Open GUI", "bogus": 1})
    assert refusal is not None
    assert "'bogus'" in refusal
    assert "toolSummary" not in refusal


def test_tool_help_accepts_tool_summary_and_rejects_other_unknowns(monkeypatch):
    assert toolsets.help_options({"tool": "edt_open_gui", "toolSummary": "Read help"}) == (
        "edt_open_gui",
        False,
    )
    with pytest.raises(ValueError) as exc_info:
        toolsets.help_options({"tool": "edt_open_gui", "toolSummary": "Read help", "briefly": True})
    assert "'briefly' (did you mean 'brief'?)" in str(exc_info.value)
    assert "toolSummary" not in str(exc_info.value)

    backend = server.Backend()
    srv, frames = _recorder(monkeypatch, backend)
    srv.handle({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "edt_tool_help",
            "arguments": {"tool": "edt_open_gui", "brief": True, "toolSummary": "Inspect tool"},
        },
    })
    assert not frames[-1]["result"].get("isError")
    assert "edt_open_gui" in frames[-1]["result"]["content"][0]["text"]


def test_plugin_tools_strip_undeclared_tool_summary_and_preserve_declared(monkeypatch):
    received_docs = []
    docs_tool = plugins.Tool(
        name="edt_platform_doc_search",
        description="Search platform docs.",
        input_schema={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
        handler=lambda arguments: received_docs.append(dict(arguments)) or {"hits": []},
    )
    received_probe = []
    probe_tool = plugins.Tool(
        name="edt_probe_search",
        description="Search probe docs.",
        input_schema={
            "type": "object",
            "properties": {"query": {"type": "string"}},
        },
        handler=lambda arguments: received_probe.append(dict(arguments)) or {"hits": []},
    )
    received_declared = []
    declared_tool = plugins.Tool(
        name="edt_probe_with_summary",
        description="Plugin tool explicitly declaring toolSummary.",
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "toolSummary": {"type": "string"},
            },
        },
        handler=lambda arguments: received_declared.append(dict(arguments)) or {"echo": arguments},
    )

    backend = server.Backend()
    srv, frames = _recorder(
        monkeypatch,
        backend,
        plugin_map={
            docs_tool.name: docs_tool,
            probe_tool.name: probe_tool,
            declared_tool.name: declared_tool,
        },
    )

    srv.handle({
        "jsonrpc": "2.0",
        "id": 10,
        "method": "tools/call",
        "params": {
            "name": "edt_platform_doc_search",
            "arguments": {"query": "HTTPConnection", "toolSummary": "Search platform docs"},
        },
    })
    assert not frames[-1]["result"].get("isError")
    assert received_docs == [{"query": "HTTPConnection"}]

    srv.handle({
        "jsonrpc": "2.0",
        "id": 11,
        "method": "tools/call",
        "params": {
            "name": "edt_probe_search",
            "arguments": {"query": "query language", "toolSummary": "Search probe docs", "bogus": 1},
        },
    })
    assert frames[-1]["result"]["isError"] is True
    err_text = frames[-1]["result"]["content"][0]["text"]
    assert "'bogus'" in err_text
    assert "toolSummary" not in err_text
    assert received_probe == []

    srv.handle({
        "jsonrpc": "2.0",
        "id": 12,
        "method": "tools/call",
        "params": {
            "name": "edt_probe_with_summary",
            "arguments": {"query": "keep", "toolSummary": "Explicit value"},
        },
    })
    assert not frames[-1]["result"].get("isError")
    assert received_declared == [{"query": "keep", "toolSummary": "Explicit value"}]


def test_cli_call_plugin_tool_strips_undeclared_tool_summary(capsys):
    seen = []
    plugin_tool = plugins.Tool(
        name="edt_platform_doc_page",
        description="Read platform doc page.",
        input_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
        },
        handler=lambda arguments: seen.append(dict(arguments)) or {"ok": True},
    )
    args = argparse.Namespace(
        json_text=json.dumps({"path": "objects/HTTPConnection", "toolSummary": "Read doc page"}),
        json_file=None,
        stdin=False,
        raw=False,
    )
    rc = cli._call_plugin_tool(plugin_tool, args, server.Backend())
    assert rc == 0
    assert seen == [{"path": "objects/HTTPConnection"}]
    assert '"ok": true' in capsys.readouterr().out
