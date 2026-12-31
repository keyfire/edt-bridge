"""The offline catalog says what edt_create_object can create and what name it gives.

The catalog is generated from the Java descriptors and shipped with the wrapper, so an agent reads
it before EDT is up. A role and the prefix of an extension are the parts of the tool a caller
cannot guess: without them an agent asks for an object type the tool refuses, expects the name it
passed, or looks for a way to give the new role rights that the tool leaves to another one.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _tools():
    catalog = json.loads((ROOT / "python/src/edt_bridge_mcp/tool_catalog.json").read_text(encoding="utf-8"))
    return {tool["name"]: tool for tool in catalog["tools"]}


def test_a_role_is_one_of_the_object_types():
    properties = _tools()["edt_create_object"]["inputSchema"]["properties"]
    kinds = properties["objectType"]["description"].split(":", 1)[1]
    assert "Роль" in [kind.strip() for kind in kinds.split(",")]


def test_the_name_warns_about_the_prefix_of_an_extension():
    name = _tools()["edt_create_object"]["inputSchema"]["properties"]["name"]["description"]
    assert "prefix" in name and "extension" in name


def test_both_descriptions_send_the_rights_of_a_new_role_to_the_tool_that_sets_them():
    tools = _tools()
    create = tools["edt_create_object"]
    for field in ("description", "descriptionRu"):
        assert "Rights.rights" in create[field], field
        assert "edt_modify_role_rights" in create[field], field
    assert "edt_modify_role_rights" in tools


def test_modify_object_catalog_mentions_description_length_alongside_code_length():
    props_desc = _tools()["edt_modify_object"]["inputSchema"]["properties"]["properties"]["description"]
    assert "codeLength" in props_desc
    assert "descriptionLength" in props_desc


def test_new_metadata_object_types_are_listed_in_create_object_catalog():
    properties = _tools()["edt_create_object"]["inputSchema"]["properties"]
    kinds = [kind.strip() for kind in properties["objectType"]["description"].split(":", 1)[1].split(",")]
    for expected in ("ПодпискаНаСобытие", "ФункциональнаяОпция", "ОбщаяФорма", "ОбщаяКоманда", "ПакетXDTO"):
        assert expected in kinds


def test_attribute_tools_catalog_exposes_field_and_choice_properties():
    tools = _tools()
    for tool_name in ("edt_add_attribute", "edt_modify_attribute"):
        props = tools[tool_name]["inputSchema"]["properties"]
        for expected in ("fullTextSearch", "fillChecking", "denyIncompleteValues",
                         "choiceParameters", "choiceParameterLinks"):
            assert expected in props, f"{tool_name} missing {expected}"


def test_modify_object_catalog_mentions_new_object_properties():
    props_desc = _tools()["edt_modify_object"]["inputSchema"]["properties"]["properties"]["description"]
    for expected in ("version", "predefined", "choiceParameters", "choiceParameterLinks",
                     "EventSubscription", "FunctionalOption", "ExchangePlan", "CommonForm", "XDTOPackage"):
        assert expected in props_desc, expected
