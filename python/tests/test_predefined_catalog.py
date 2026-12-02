"""The offline catalog must name the predefined tools and their plan/apply contract.

An agent reads the catalog before EDT is up. If it does not name the three predefined tools,
their required parameters and the dry-run/apply switch, the agent edits Predefined.xml behind
EDT's back, which is what these tools are there to avoid.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

NAMES = ("edt_predefined", "edt_add_predefined", "edt_modify_predefined")


def _tools():
    catalog = json.loads((ROOT / "python/src/edt_bridge_mcp/tool_catalog.json").read_text(encoding="utf-8"))
    return {tool["name"]: tool for tool in catalog["tools"]}


def test_the_three_predefined_tools_are_present():
    tools = _tools()
    for name in NAMES:
        assert name in tools, name


def test_the_reader_takes_owner_and_limit():
    schema = _tools()["edt_predefined"]["inputSchema"]
    assert set(schema["required"]) == {"projectName", "ownerFqn"}
    assert schema["properties"]["limit"]["type"] == "integer"
    assert "limit" not in schema.get("required", [])


def test_the_writers_take_their_required_params_and_apply():
    tools = _tools()
    add = tools["edt_add_predefined"]["inputSchema"]
    assert set(add["required"]) == {"projectName", "ownerFqn", "name"}
    assert add["properties"]["apply"]["type"] == "boolean"
    for optional in ("parent", "code", "description", "isFolder", "type", "apply"):
        assert optional in add["properties"], optional
        assert optional not in add["required"], optional
    modify = tools["edt_modify_predefined"]["inputSchema"]
    assert set(modify["required"]) == {"projectName", "ownerFqn", "itemPath"}
    assert modify["properties"]["apply"]["type"] == "boolean"
    for optional in ("newName", "code", "description", "isFolder", "apply"):
        assert optional in modify["properties"], optional
        assert optional not in modify["required"], optional


def test_every_description_cross_references_the_other_two():
    tools = _tools()
    for name in NAMES:
        for field in ("description", "descriptionRu"):
            text = tools[name][field]
            for other in NAMES:
                if other != name:
                    assert other in text, (name, field, other)


def test_the_writers_carry_the_token_and_editable_wording():
    tools = _tools()
    for name in ("edt_add_predefined", "edt_modify_predefined"):
        assert "token" in tools[name]["description"], name
        assert "EDITABLE" in tools[name]["description"], name
        assert "токен" in tools[name]["descriptionRu"], name
        assert "EDITABLE" in tools[name]["descriptionRu"], name
