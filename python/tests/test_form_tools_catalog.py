"""The offline catalog describes what the form tools take.

An agent reads the catalog before EDT is up. A setting it does not find there is a setting the
agent works around by editing Form.form on disk, behind EDT's back.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _tools():
    catalog = json.loads((ROOT / "python/src/edt_bridge_mcp/tool_catalog.json").read_text(encoding="utf-8"))
    return {tool["name"]: tool for tool in catalog["tools"]}


def test_a_column_group_layout_is_described_on_both_item_tools():
    tools = _tools()
    for name in ("edt_add_form_item", "edt_modify_form_item"):
        properties = tools[name]["inputSchema"]["properties"]
        assert "InCell" in properties["groupDirection"]["description"], name
        assert "column group" in properties["showTitle"]["description"], name


def test_both_command_tools_take_a_picture_by_the_names_form_form_stores():
    tools = _tools()
    for name in ("edt_add_form_command", "edt_modify_form_command"):
        picture = tools[name]["inputSchema"]["properties"]["picture"]
        assert picture["type"] == "string", name
        assert "StdPicture." in picture["description"] and "CommonPicture." in picture["description"], name
    assert "removes it" in tools["edt_modify_form_command"]["inputSchema"]["properties"]["picture"]["description"]


def test_both_item_tools_make_an_input_field_multi_line():
    tools = _tools()
    for name in ("edt_add_form_item", "edt_modify_form_item"):
        properties = tools[name]["inputSchema"]["properties"]
        assert properties["multiLine"]["type"] == "boolean", name
        assert properties["wrap"]["type"] == "boolean", name


def test_both_item_tools_take_a_picture_for_a_picture_decoration():
    tools = _tools()
    for name in ("edt_add_form_item", "edt_modify_form_item"):
        picture = tools[name]["inputSchema"]["properties"]["picture"]
        assert picture["type"] == "string", name
        assert "StdPicture." in picture["description"] and "decoration" in picture["description"], name


def test_command_and_button_options_explain_table_row_use_and_85_importance():
    tools = _tools()
    for name in ("edt_add_form_command", "edt_modify_form_command"):
        row_use = tools[name]["inputSchema"]["properties"]["currentRowUse"]["description"]
        assert "Auto" in row_use and "DontUse" in row_use, name
        assert "table command bar" in row_use, name
    for name in ("edt_add_form_item", "edt_modify_form_item"):
        importance = tools[name]["inputSchema"]["properties"]["buttonImportance"]["description"]
        assert "Version 8.5" in importance and "Normal" in importance, name
        assert "defaultButton" in importance, name


def test_add_form_attribute_documents_dynamic_list_parameters():
    props = _tools()["edt_add_form_attribute"]["inputSchema"]["properties"]
    assert props["mainTable"]["type"] == "string"
    assert "DynamicList" in props["mainTable"]["description"]
    assert props["customQuery"]["type"] == "boolean"
    assert props["queryText"]["type"] == "string"
    assert props["autoSaveUserSettings"]["type"] == "boolean"
    assert props["useAlways"]["type"] == "array"


def test_add_form_parameter_is_in_catalog_with_expected_schema_and_toolsets():
    tool = _tools()["edt_add_form_parameter"]
    assert tool["toolsets"] == ["processor", "report", "extension"]
    props = tool["inputSchema"]["properties"]
    assert props["name"]["type"] == "string"
    assert props["type"]["type"] == "string"
    assert props["types"]["type"] == "array"
    assert props["keyParameter"]["type"] == "boolean"
    assert props["comment"]["type"] == "string"
    assert props["apply"]["type"] == "boolean"
    assert props["fqn"]["type"] == "string"


def test_v85_master_detail_and_form_item_properties_are_in_catalog():
    tools = _tools()
    assert tools["edt_modify_form_attribute"]["inputSchema"]["properties"]["useAlways"]["type"] == "array"
    add_props = tools["edt_add_form_item"]["inputSchema"]["properties"]
    assert "CurrentData" in add_props["dataPath"]["description"]
    for name in ("edt_add_form_item", "edt_modify_form_item"):
        props = tools[name]["inputSchema"]["properties"]
        assert "AutoScreenTypeSensitive" in props["groupDirection"]["description"], name
        assert "LabelField" in props["fieldType"]["enum"], name
        for key in ("hyperlink", "checkBoxType", "tableAutoWidth", "initialRowActivation",
                    "cellHyperlinksRepresentation", "header", "showCommandBar", "showAsCard",
                    "pictureColor", "backgroundDisplay"):
            assert key in props, (name, key)


def test_form_handler_call_type_and_remove_tool_are_in_catalog():
    tools = _tools()
    add_props = tools["edt_add_form_handler"]["inputSchema"]["properties"]
    assert add_props["callType"]["type"] == "string"
    assert "Before" in add_props["callType"]["description"]
    assert "Instead" in add_props["callType"]["description"]
    assert "edt_remove_form_handler" in tools
    rem_props = tools["edt_remove_form_handler"]["inputSchema"]["properties"]
    for key in ("projectName", "formFqn", "event", "itemName", "handler", "callType", "force", "apply"):
        assert key in rem_props, key
    assert "fqn" in rem_props


def test_dynamic_list_modify_and_list_settings_are_in_catalog():
    tools = _tools()
    mod_props = tools["edt_modify_form_attribute"]["inputSchema"]["properties"]
    for key, expected_type in (
        ("mainTable", "string"),
        ("customQuery", "boolean"),
        ("queryText", "string"),
        ("autoSaveUserSettings", "boolean"),
        ("useAlways", "array"),
        ("listSettings", "object"),
    ):
        assert mod_props[key]["type"] == expected_type, key
    assert "ListSettings.dcss" in tools["edt_read_dcs"]["description"]
    assert "ListSettings.dcss" in tools["edt_replace_dcs"]["description"]


def test_extended_form_item_properties_are_in_catalog():
    tools = _tools()
    for name in ("edt_add_form_item", "edt_modify_form_item"):
        props = tools[name]["inputSchema"]["properties"]
        for key in (
            "passwordMode",
            "choiceParameters",
            "choiceParameterLinks",
            "editMode",
            "showInHeader",
            "showInFooter",
            "autoFill",
            "autoCommandBarAutoFill",
            "showRoot",
            "toolTipRu",
        ):
            assert key in props, (name, key)
        assert "CheckBoxField" in props["width"]["description"], name


def test_extension_adopt_module_and_configuration_properties_are_in_catalog():
    tools = _tools()
    adopt_props = tools["edt_adopt_object"]["inputSchema"]["properties"]
    assert "HTTPService" in adopt_props["extendModule"]["description"]
    assert adopt_props["moduleType"]["type"] == "string"

    modify_obj_props = tools["edt_modify_object"]["inputSchema"]["properties"]
    assert "HTTPService" in modify_obj_props["extendModule"]["description"]
    assert modify_obj_props["moduleType"]["type"] == "string"

    ext_props = tools["edt_modify_extension"]["inputSchema"]["properties"]
    for key in ("compatibilityMode", "configurationExtensionCompatibilityMode",
                "interfaceCompatibilityMode", "defaultRunMode",
                "compatibilityModeExtension", "interfaceCompatibilityModeExtension",
                "mainSectionCommandInterfaceExtension", "mainSectionCommandInterface",
                "defaultRunModeExtension", "configurationExtensionPurpose"):
        assert key in ext_props, key
