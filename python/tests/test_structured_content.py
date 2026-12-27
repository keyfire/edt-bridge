"""Tests for MCP result.structuredContent population in server.py."""
from __future__ import annotations

import json

from edt_bridge_mcp import plugins, server


class _CaptureSession(server.StdioServer):
    """StdioServer with captured outbound frames and stubbed backend."""

    def __init__(self, backend):
        super().__init__(backend)
        self.sent: list[dict] = []

    def _send(self, payload: dict) -> None:
        self.sent.append(payload)


class _StubBackend:
    def __init__(self, reply: dict):
        self._reply = reply
        self.allow_empty_workspace = False
        self.start_timeout = 5

    def is_up(self) -> bool:
        return True

    def is_ready(self) -> bool:
        return True

    def ensure(self, wait: bool = True, allow_empty_workspace: bool = False):
        return True, "ok"

    def status(self):
        return {"name": "edt-bridge"}

    def forward(self, message: dict, timeout=None) -> dict:
        return json.loads(json.dumps(self._reply))

    def call_tool(self, name: str, arguments: dict) -> str:
        return "{}"


def test_attach_structured_content_parses_json_object_and_skips_plain_text():
    obj_result = {"content": [{"type": "text", "text": '{"ok": true, "count": 3}'}]}
    server._attach_structured_content(obj_result)
    assert obj_result["structuredContent"] == {"ok": True, "count": 3}

    plain_result = {
        "content": [{"type": "text", "text": "plain text summary"}],
        "structuredContent": {"stale": True},
    }
    server._attach_structured_content(plain_result)
    assert "structuredContent" not in plain_result

    array_result = {"content": [{"type": "text", "text": "[1, 2, 3]"}]}
    server._attach_structured_content(array_result)
    assert "structuredContent" not in array_result


def test_json_result_sets_structured_content_without_screenshot_data():
    sess = _CaptureSession(_StubBackend({}))
    sess._json_result(
        1,
        {"ok": True, "form": "Main", "screenshotData": "AAAA", "piiFilter": False},
    )
    res = sess.sent[0]["result"]
    assert res["structuredContent"] == {"ok": True, "form": "Main", "piiFilter": False}
    assert json.loads(res["content"][0]["text"]) == res["structuredContent"]
    assert res["content"][1]["type"] == "image"


def test_forward_or_error_populates_and_resyncs_structured_content():
    # Simulates an older bridge jar returning JSON text without structuredContent,
    # plus wrapper post-processing (_enhance_bridge_reply) updating the message.
    raw_payload = {
        "ok": False,
        "typeKnown": False,
        "objectType": "BogusType",
        "message": "unknown objectType: BogusType",
    }
    reply = {
        "jsonrpc": "2.0",
        "id": 7,
        "result": {"content": [{"type": "text", "text": json.dumps(raw_payload)}]},
    }
    sess = _CaptureSession(_StubBackend(reply))
    sess._forward_or_error(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "edt_create_object", "arguments": {"objectType": "BogusType"}},
        },
        7,
    )
    out = sess.sent[0]["result"]
    assert "structuredContent" in out
    assert out["structuredContent"] == json.loads(out["content"][0]["text"])
    assert "(ScheduledJob)" in out["structuredContent"]["message"]


def test_call_plugin_populates_structured_content_for_dict_and_json_str():
    sess = _CaptureSession(_StubBackend({}))

    dict_tool = plugins.Tool(
        name="demo_dict",
        description="demo",
        input_schema={"type": "object", "properties": {}},
        handler=lambda args: {"ok": True, "value": 42},
    )
    sess._call_plugin(1, dict_tool, {})
    assert sess.sent[0]["result"]["structuredContent"] == {"ok": True, "value": 42}

    str_tool = plugins.Tool(
        name="demo_str",
        description="demo",
        input_schema={"type": "object", "properties": {}},
        handler=lambda args: "plain text result",
    )
    sess._call_plugin(2, str_tool, {})
    assert "structuredContent" not in sess.sent[1]["result"]
