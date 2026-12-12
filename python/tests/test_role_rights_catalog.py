"""The packaged tool catalog exposes role flags, RLS, templates, and child objects on role tools."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _tool(name: str) -> dict:
    catalog = json.loads((ROOT / "python/src/edt_bridge_mcp/tool_catalog.json").read_text(encoding="utf-8"))
    tools = {tool["name"]: tool for tool in catalog["tools"]}
    return tools[name]


def test_modify_role_rights_catalog_schema_covers_flags_rls_and_templates():
    tool = _tool("edt_modify_role_rights")
    schema = tool["inputSchema"]
    props = schema["properties"]

    assert schema["required"] == ["projectName", "role"]
    assert {"projectName", "role", "object", "rights", "flags", "restrictions",
            "clearRestrictions", "restrictionTemplates", "apply"} <= set(props)
    assert set(props["flags"]["properties"]) == {
        "setForNewObjects",
        "setForAttributesByDefault",
        "independentRightsOfChildObjects",
    }
    assert "Catalog.Products.Attribute.Price" in props["object"]["description"]
    assert "read-only" not in tool["description"].lower()
    assert "только для чтения" not in tool["descriptionRu"].lower()


def test_role_rights_catalog_mentions_flags_templates_and_child_objects():
    tool = _tool("edt_role_rights")
    props = tool["inputSchema"]["properties"]

    assert "Catalog.Products.Attribute.Price" in props["object"]["description"]
    assert "restrictionTemplates" in tool["description"]
    assert "restrictionTemplates" in tool["descriptionRu"]
