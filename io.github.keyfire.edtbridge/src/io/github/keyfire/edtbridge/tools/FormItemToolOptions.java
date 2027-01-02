/*
 * edt-bridge - a 1C:EDT bridge that exposes the live EDT model over MCP.
 * Copyright 2026 edt-bridge contributors.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
package io.github.keyfire.edtbridge.tools;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;

/** Typed form-item options shared by the add, modify and move tools. */
final class FormItemToolOptions {
    private FormItemToolOptions() { }
    static void positionProps(JsonObject props, boolean move) {
        JsonObject index = new JsonObject(); index.addProperty("type", "integer"); index.addProperty("minimum", 0);
        index.addProperty("description", "Zero-based sibling index after excluding the moved item. Exclusive with beforeItem/afterItem.");
        props.add("index", index);
        props.add("beforeItem", ToolJson.strProp("Insert before this direct sibling in the destination. Exclusive with index/afterItem."));
        props.add("afterItem", ToolJson.strProp("Insert after this direct sibling in the destination. Exclusive with index/beforeItem."));
        if (move) { props.add("parent", ToolJson.strProp("Destination container. Omitted keeps the current parent; an empty string selects the form root. Moves that would change the item kind or table data binding are refused.")); }
    }
    static void settingsProps(JsonObject props) {
        props.add("groupDirection", ToolJson.strProp("Child layout: Auto, Horizontal, Vertical, HorizontalIfPossible, AlwaysHorizontal or AutoScreenTypeSensitive for a page or usual group; Horizontal, Vertical or InCell for a column group. Optional."));
        props.add("group", ToolJson.strProp("Alias of groupDirection. Do not combine the two names."));
        props.add("scrollOnCompress", ToolJson.boolProp("Allow scrolling in a page or usual group when compressed. Optional."));
        props.add("representation", ToolJson.strProp("Representation enum supported by the current group or button, e.g. None/WeakSeparation/StrongSeparation for a usual group. Optional."));
        props.add("showTitle", ToolJson.boolProp("Show the title of a usual group or a column group. Optional."));
        props.add("united", ToolJson.boolProp("Keep usual-group children united. Optional."));
        props.add("titleLocation", ToolJson.strProp("Field title location (Auto/Left/Right/Top/Bottom/None), or usual-group child title location. The value must exist in the target EDT enum. Optional."));
        JsonObject maxHeight = new JsonObject(); maxHeight.addProperty("type", "integer"); maxHeight.addProperty("minimum", 0);
        maxHeight.addProperty("description", "Maximum input-field height; disables autoMaxHeight. Requires InputField. Optional."); props.add("maxHeight", maxHeight);
        props.add("verticalStretch", ToolJson.boolProp("Vertical stretch of a field, group or table, where supported. Optional."));
        JsonObject type = ToolJson.strProp("Field kind. EDT initializes the matching ext-info. Optional.");
        JsonArray types = new JsonArray(); types.add("InputField"); types.add("LabelField"); types.add("RadioButtonField"); types.add("CheckBoxField"); types.add("HTMLDocumentField"); type.add("enum", types); props.add("fieldType", type);
        for (String key : List.of("width", "height")) {
            JsonObject size = new JsonObject(); size.addProperty("type", "integer"); size.addProperty("minimum", 0);
            String units = "width".equals(key)
                    ? " in average characters (typical 10-40, NOT pixels)"
                    : " in lines/rows (NOT pixels)";
            size.addProperty("description", "Design-time " + key + units
                    + " of a field (including CheckBoxField/RadioButtonField itemWidth/itemHeight) or table. Optional; must exist on the target item.");
            props.add(key, size);
        }
        props.add("horizontalStretch", ToolJson.boolProp("Horizontal stretch of a field, group or table, where supported. Optional."));
        props.add("autoMaxWidth", ToolJson.boolProp("Use the field's automatic maximum width. Set false to allow stretching past that limit. Optional; supported ONLY on InputField and LabelField (NOT on FormGroup or CheckBox/CheckBoxField)."));
        props.add("format", ToolJson.strProp("Russian display format for an input field or label field. An empty string clears the Russian value. Optional."));
        props.add("editFormat", ToolJson.strProp("Russian editing format for an input field. An empty string clears the Russian value. Optional."));
        props.add("hyperlink", ToolJson.boolProp("Display as a hyperlink. Optional; LabelField, PictureField or decoration."));
        JsonObject checkBoxType = ToolJson.strProp("Check-box control presentation: Auto, CheckBox, Tumbler or Switcher. Optional; CheckBoxField only.");
        JsonArray checkBoxTypes = new JsonArray(); checkBoxTypes.add("Auto"); checkBoxTypes.add("CheckBox"); checkBoxTypes.add("Tumbler"); checkBoxTypes.add("Switcher");
        checkBoxType.add("enum", checkBoxTypes); props.add("checkBoxType", checkBoxType);
        JsonObject tableAutoWidth = ToolJson.strProp("Automatic column width mode in a table (autoWidthInTable): Auto, ByData, None or ByDataAndTitle. Optional; kind=field (table column) only, NOT kind=table.");
        JsonArray tableAutoWidths = new JsonArray(); tableAutoWidths.add("Auto"); tableAutoWidths.add("ByData"); tableAutoWidths.add("None"); tableAutoWidths.add("ByDataAndTitle");
        tableAutoWidth.add("enum", tableAutoWidths); props.add("tableAutoWidth", tableAutoWidth);
        props.add("choiceButton", ToolJson.boolProp("Show the input field's choice button. Optional."));
        props.add("clearButton", ToolJson.boolProp("Show the input field's clear button. Optional."));
        props.add("textEdit", ToolJson.boolProp("Allow typing in an input field. Optional."));
        props.add("listChoiceMode", ToolJson.boolProp("Restrict an input field to its choice list. Optional."));
        props.add("multiLine", ToolJson.boolProp("Multi-line input field; give it a height of 2 or more lines as well. Optional; InputField only."));
        props.add("wrap", ToolJson.boolProp("Wrap the text of an input field to its width. Optional; InputField only."));
        props.add("passwordMode", ToolJson.boolProp("Mask input characters as a password. Optional; InputField or LabelField."));
        JsonObject editMode = ToolJson.strProp("Table column edit mode: Directly, Enter, EnterOnInput or Auto. Optional; form field only.");
        JsonArray editModes = new JsonArray(); editModes.add("Directly"); editModes.add("Enter"); editModes.add("EnterOnInput"); editModes.add("Auto");
        editMode.add("enum", editModes); props.add("editMode", editMode);
        props.add("showInHeader", ToolJson.boolProp("Show a table column or column group in the table header. Optional; form field or column group."));
        props.add("showInFooter", ToolJson.boolProp("Show a table column in the table footer. Optional; form field only."));
        props.add("autoFill", ToolJson.boolProp("Autofill standard commands in an AutoCommandBar (form or table command bar). Optional; AutoCommandBar only."));
        props.add("autoCommandBarAutoFill", ToolJson.boolProp("Autofill standard commands in a table's autoCommandBar. Optional; table only."));
        props.add("showRoot", ToolJson.boolProp("Show root folder in a hierarchical dynamic-list table. Optional; DynamicList table only."));
        props.add("toolTipRu", ToolJson.strProp("Russian tooltip text (toolTip, or extendedTooltip title on buttons and groups); an empty string clears the Russian value. Optional."));
        props.add("picture", ToolJson.strProp("Picture of a picture decoration or embedded picture of an InputField: StdPicture.<Name> of the platform, CommonPicture.<Name> of the configuration or БиблиотекаКартинок.<Name>; an empty string removes it. Optional. NOT supported on kind=button (a button's picture is controlled by its FormCommand via edt_add_form_command or edt_modify_form_command)."));
        props.add("pictureColor", ToolJson.strProp("Picture color of a picture decoration or picture field: #RRGGBB, rgb(r, g, b), Auto, StyleColor.<Name>, StyleItem.<Name>, WebColor.<Name> or WindowsColor.<Name>; an empty string clears it. Optional."));
        JsonObject bgDisplay = ToolJson.strProp("Picture background display mode (backgroundShowMode): Auto, DontShow, ShowAndIncreaseSize or ShowAndDontIncreaseSize. Optional; picture decoration or picture field only.");
        JsonArray bgModes = new JsonArray(); bgModes.add("Auto"); bgModes.add("DontShow"); bgModes.add("ShowAndIncreaseSize"); bgModes.add("ShowAndDontIncreaseSize");
        bgDisplay.add("enum", bgModes); props.add("backgroundDisplay", bgDisplay);
        JsonObject folders = ToolJson.strProp("What an input field bound to a hierarchical reference lets the user choose: Auto, Items, Folders or FoldersAndItems. Optional; InputField only.");
        JsonArray folderModes = new JsonArray(); folderModes.add("Auto"); folderModes.add("Items"); folderModes.add("Folders"); folderModes.add("FoldersAndItems");
        folders.add("enum", folderModes); props.add("choiceFoldersAndItems", folders);
        props.add("readOnly", ToolJson.boolProp("Read-only field, table or table column. Optional."));
        props.add("changeRowSet", ToolJson.boolProp("Allow adding and deleting table rows. Optional; table only."));
        props.add("autoInsertNewRow", ToolJson.boolProp("Automatically insert a new table row. Optional; table only."));
        props.add("changeRowOrder", ToolJson.boolProp("Allow changing table row order. Optional; table only."));
        JsonObject selectionMode = ToolJson.strProp("Table row selection mode: SingleRow or MultiRow. Optional; table only.");
        JsonArray selectionModes = new JsonArray(); selectionModes.add("SingleRow"); selectionModes.add("MultiRow");
        selectionMode.add("enum", selectionModes); props.add("selectionMode", selectionMode);
        JsonObject initialTreeView = ToolJson.strProp("Initial expansion of a tree table: NoExpand, ExpandTopLevel or ExpandAllLevels. Optional; table only.");
        JsonArray treeViews = new JsonArray(); treeViews.add("NoExpand"); treeViews.add("ExpandTopLevel"); treeViews.add("ExpandAllLevels");
        initialTreeView.add("enum", treeViews); props.add("initialTreeView", initialTreeView);
        JsonObject initialRowActivation = ToolJson.strProp("Initial row activation of a table: Auto, Activate or NoActivate. Optional; table only.");
        JsonArray rowActivations = new JsonArray(); rowActivations.add("Auto"); rowActivations.add("Activate"); rowActivations.add("NoActivate");
        initialRowActivation.add("enum", rowActivations); props.add("initialRowActivation", initialRowActivation);
        JsonObject cellHyperlinks = ToolJson.strProp("Table cell hyperlinks representation: Auto, AutoForSingle, ForAll or DontShow. Optional; table only.");
        JsonArray cellHyperlinkModes = new JsonArray(); cellHyperlinkModes.add("Auto"); cellHyperlinkModes.add("AutoForSingle"); cellHyperlinkModes.add("ForAll"); cellHyperlinkModes.add("DontShow");
        cellHyperlinks.add("enum", cellHyperlinkModes); props.add("cellHyperlinksRepresentation", cellHyperlinks);
        props.add("header", ToolJson.boolProp("Show the table column header row. Optional; table only."));
        JsonObject showCmdBar = new JsonObject();
        JsonArray showCmdBarTypes = new JsonArray(); showCmdBarTypes.add("boolean"); showCmdBarTypes.add("string");
        showCmdBar.add("type", showCmdBarTypes);
        showCmdBar.addProperty("description", "Table command bar visibility: true, false or \"Auto\". Optional; table only.");
        props.add("showCommandBar", showCmdBar);
        props.add("showAsCard", ToolJson.boolProp("Display a usual group or button as a card in the Version 8.5 interface. Optional; usual group or button only."));
        props.add("defaultButton", ToolJson.boolProp("Mark as the form's default button. Optional; button only (including buttons in autoCommandBar)."));
        JsonObject importance = ToolJson.strProp("Button importance: Main, Normal or Supplementary. "
                + "In the Version 8.5 interface, the first visible button of a command bar without "
                + "buttonImportance=\"Normal\" (and without defaultButton=true) may be highlighted as the main "
                + "(yellow) button - pass Normal explicitly for ordinary buttons. Optional; button only "
                + "(including buttons in autoCommandBar).");
        JsonArray importances = new JsonArray(); importances.add("Main"); importances.add("Normal"); importances.add("Supplementary");
        importance.add("enum", importances); props.add("buttonImportance", importance);
        JsonObject choices = new JsonObject(); choices.addProperty("type", "array");
        choices.addProperty("description", "Replace the InputField/RadioButtonField choice list. Entries have a scalar string/number/boolean value and optional titleRu. Enum/reference/object values are not supported. An empty array clears the list.");
        JsonObject entry = new JsonObject(); entry.addProperty("type", "object"); entry.addProperty("additionalProperties", false);
        JsonObject fields = new JsonObject(); JsonObject value = new JsonObject(); JsonArray scalarTypes = new JsonArray();
        scalarTypes.add("string"); scalarTypes.add("number"); scalarTypes.add("boolean"); value.add("type", scalarTypes);
        fields.add("value", value); fields.add("titleRu", ToolJson.strProp("Russian choice presentation. Optional.")); entry.add("properties", fields);
        JsonArray required = new JsonArray(); required.add("value"); entry.add("required", required); choices.add("items", entry); props.add("choiceList", choices);
        JsonObject choiceParams = new JsonObject(); choiceParams.addProperty("type", "array");
        choiceParams.addProperty("description", "Replace InputField choiceParameters. Entries have {name, value} where value is a scalar string/number/boolean or an array of scalars. An empty array clears the list. Optional; InputField only.");
        JsonObject cpEntry = new JsonObject(); cpEntry.addProperty("type", "object"); cpEntry.addProperty("additionalProperties", false);
        JsonObject cpFields = new JsonObject();
        cpFields.add("name", ToolJson.strProp("Choice parameter name, e.g. Отбор.ПометкаУдаления."));
        JsonObject cpValue = new JsonObject(); JsonArray cpTypes = new JsonArray();
        cpTypes.add("string"); cpTypes.add("number"); cpTypes.add("boolean"); cpTypes.add("array"); cpValue.add("type", cpTypes);
        cpFields.add("value", cpValue);
        cpEntry.add("properties", cpFields);
        JsonArray cpReq = new JsonArray(); cpReq.add("name"); cpReq.add("value"); cpEntry.add("required", cpReq);
        choiceParams.add("items", cpEntry); props.add("choiceParameters", choiceParams);

        JsonObject choiceLinks = new JsonObject(); choiceLinks.addProperty("type", "array");
        choiceLinks.addProperty("description", "Replace InputField choiceParameterLinks. Entries have {name, dataPath, changeMode?} where changeMode is Clear (default) or DontChange. An empty array clears the list. Optional; InputField only.");
        JsonObject clEntry = new JsonObject(); clEntry.addProperty("type", "object"); clEntry.addProperty("additionalProperties", false);
        JsonObject clFields = new JsonObject();
        clFields.add("name", ToolJson.strProp("Choice parameter name, e.g. Отбор.Владелец."));
        clFields.add("dataPath", ToolJson.strProp("Bound form data path, e.g. Объект.Контрагент."));
        JsonObject clMode = ToolJson.strProp("Linked value change mode: Clear (default) or DontChange. Optional.");
        JsonArray clModes = new JsonArray(); clModes.add("Clear"); clModes.add("DontChange"); clMode.add("enum", clModes);
        clFields.add("changeMode", clMode);
        clEntry.add("properties", clFields);
        JsonArray clReq = new JsonArray(); clReq.add("name"); clReq.add("dataPath"); clEntry.add("required", clReq);
        choiceLinks.add("items", clEntry); props.add("choiceParameterLinks", choiceLinks);
    }
    static Integer index(JsonObject args) {
        if (!args.has("index") || args.get("index").isJsonNull()) { return null; }
        JsonElement value = args.get("index");
        if (!value.isJsonPrimitive() || !value.getAsJsonPrimitive().isNumber()) { throw new IllegalArgumentException("index must be an integer"); }
        try { return value.getAsBigDecimal().intValueExact(); }
        catch (ArithmeticException invalid) { throw new IllegalArgumentException("index must be an integer"); }
    }
    static final List<String> SETTING_KEYS = List.of(
            "groupDirection", "group", "scrollOnCompress", "representation", "showTitle", "united", "titleLocation",
            "maxHeight", "verticalStretch", "fieldType", "choiceList", "choiceParameters", "choiceParameterLinks",
            "width", "height", "horizontalStretch", "autoMaxWidth", "format", "editFormat", "hyperlink",
            "checkBoxType", "tableAutoWidth", "choiceButton", "clearButton", "textEdit", "listChoiceMode",
            "choiceFoldersAndItems", "readOnly", "passwordMode", "editMode", "showInHeader", "showInFooter",
            "changeRowSet", "autoInsertNewRow", "changeRowOrder", "selectionMode", "initialTreeView",
            "initialRowActivation", "cellHyperlinksRepresentation", "header", "showCommandBar", "autoFill",
            "autoCommandBarAutoFill", "showRoot", "toolTipRu", "showAsCard", "defaultButton", "buttonImportance",
            "multiLine", "wrap", "picture", "pictureColor", "backgroundDisplay");

    static Map<String, Object> settings(JsonObject args) {
        Map<String, Object> result = new LinkedHashMap<>();
        if (args.has("group") && args.has("groupDirection")) { throw new IllegalArgumentException("group and groupDirection are aliases; pass one"); }
        for (String key : SETTING_KEYS) {
            if (args.has(key)) {
                result.put("group".equals(key) ? "groupDirection" : key, value(args.get(key)));
            }
        }
        return result;
    }
    private static Object value(JsonElement element) {
        if (element == null || element.isJsonNull()) { throw new IllegalArgumentException("form item option values cannot be null"); }
        if (element.isJsonArray()) {
            List<Object> result = new ArrayList<>(); for (JsonElement entry : element.getAsJsonArray()) { result.add(value(entry)); } return result;
        }
        if (element.isJsonObject()) {
            Map<String, Object> result = new LinkedHashMap<>(); element.getAsJsonObject().entrySet().forEach(entry -> result.put(entry.getKey(), value(entry.getValue()))); return result;
        }
        JsonPrimitive value = element.getAsJsonPrimitive();
        if (value.isBoolean()) { return value.getAsBoolean(); }
        if (value.isNumber()) { return value.getAsBigDecimal(); }
        return value.getAsString();
    }
}
