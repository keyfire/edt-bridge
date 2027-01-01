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

import io.github.keyfire.edtbridge.edt.FormWriteGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;

/**
 * MCP tool: edt_modify_form_attribute - WRITE (Phase 2). Changes an existing form attribute's value
 * type, title, main flag, fill checking or saved-in-settings paths. Renaming is not offered: item
 * bindings address an attribute by name, so a rename belongs to the refactoring engine, not a property edit.
 */
public final class ModifyFormAttributeTool implements McpTool {

    private final FormWriteGateway gateway = new FormWriteGateway();

    public String name() {
        return "edt_modify_form_attribute";
    }

    /** Write tool - the server gates this on a configured token. */
    public boolean isWrite() {
        return true;
    }

    public JsonObject descriptor() {
        JsonObject props = ToolJson.formMemberProps();
        props.add("name", ToolJson.strProp("Form attribute to change"));
        props.add("type", ToolJson.strProp("New value type, same grammar as edt_add_form_attribute. "
                + "Optional - omit to keep the current one."));
        props.add("titleRu", ToolJson.strProp("New Russian title; an empty string clears it. Optional."));
        props.add("main", ToolJson.boolProp("Whether this is the form's main attribute. Optional."));
        props.add("columnOf", ToolJson.strProp("Work on a COLUMN of this value-table form attribute instead of a form attribute, e.g. columnOf=Курсы addresses the columns of the Курсы attribute. Optional."));
        props.add("mainTable", ToolJson.strProp("Main table of a DynamicList attribute: metadata object FQN "
                + "(English or Russian prefix, e.g. Document.Order, Catalog.Products, Документ.Заказ); "
                + "an empty string clears mainTable. Optional; DynamicList only."));
        props.add("customQuery", ToolJson.boolProp("Enable or disable custom query mode on a DynamicList attribute "
                + "(false clears queryText). Optional; DynamicList only."));
        props.add("queryText", ToolJson.strProp("Custom query text for a DynamicList attribute; non-empty enables "
                + "customQuery=true, an empty string clears queryText. Optional; DynamicList only."));
        props.add("autoSaveUserSettings", ToolJson.boolProp("Automatically save user settings of a DynamicList "
                + "attribute. Optional; DynamicList only."));
        JsonObject useAlways = new JsonObject();
        useAlways.addProperty("type", "array");
        JsonObject useAlwaysItems = new JsonObject();
        useAlwaysItems.addProperty("type", "string");
        useAlways.add("items", useAlwaysItems);
        useAlways.addProperty("description", "Replace notDefaultUseAlwaysAttributes of a DynamicList attribute "
                + "(short field names such as Description or full paths such as Список.Description). "
                + "An empty array clears the list. Optional; DynamicList only.");
        props.add("useAlways", useAlways);
        JsonObject listSettings = new JsonObject();
        listSettings.addProperty("type", "object");
        listSettings.addProperty("description", "Update structured ListSettings.dcss sections of a DynamicList "
                + "attribute: order (array of {field, direction: Asc|Desc, use?}) and/or filter (array of "
                + "{field, comparison, value?, use?}). An empty array clears that section; omitted sections stay "
                + "unchanged. For full ListSettings.dcss XML, use edt_read_dcs / edt_replace_dcs with "
                + "<formFqn>.Attribute.<name>. Optional; DynamicList only.");
        JsonObject lsProps = new JsonObject();
        JsonObject orderArr = new JsonObject();
        orderArr.addProperty("type", "array");
        orderArr.addProperty("description", "Sort order items: {field, direction?: \"Asc\"|\"Desc\", use?: true}.");
        JsonObject orderItem = new JsonObject();
        orderItem.addProperty("type", "object");
        orderArr.add("items", orderItem);
        lsProps.add("order", orderArr);
        JsonObject filterArr = new JsonObject();
        filterArr.addProperty("type", "array");
        filterArr.addProperty("description", "Filter items: {field, comparison (e.g. Equal, NotEqual, Contains, Filled, NotFilled, InList), value?, use?: true}.");
        JsonObject filterItem = new JsonObject();
        filterItem.addProperty("type", "object");
        filterArr.add("items", filterItem);
        lsProps.add("filter", filterArr);
        listSettings.add("properties", lsProps);
        props.add("listSettings", listSettings);
        props.add("fillChecking", MetadataFieldToolOptions.fillChecking(AddFormAttributeTool.FILL_CHECKING));
        props.add("settingsSavedData", AddFormAttributeTool.settingsSavedData("Replace the paths of this "
                + "attribute the form keeps in its saved settings: the attribute itself (Период), a field of it "
                + "(Объект.Организация) or a short field name (Организация). An empty array clears them. "
                + AddFormAttributeTool.SAVED_DATA_NOTE + " Optional; not for a column."));
        props.add("apply", ToolJson.boolProp("false (default) = dry-run: validate and return the plan, "
                + "write nothing. true = apply the change and serialize Form.form (and ListSettings.dcss when changed)."));
        return ToolJson.descriptor(name(),
                "WRITE (Phase 2): change an existing form attribute - value type, title, main flag, "
                + "DynamicList settings (mainTable, customQuery, queryText, autoSaveUserSettings, useAlways "
                + "and structured listSettings order/filter in ListSettings.dcss), fill checking or the paths "
                + "kept in the form's saved settings. "
                + "Renaming is deliberately not offered: form items address an attribute by name, so a "
                + "rename is a refactoring, not a property edit. Dry-run by default; pass at least one "
                + "property to change. Requires a configured token.",
                "ЗАПИСЬ (Phase 2): изменить существующий реквизит формы – тип значения, заголовок, "
                + "признак основного, настройки DynamicList (mainTable, customQuery, queryText, "
                + "autoSaveUserSettings, useAlways и listSettings order/filter в ListSettings.dcss), "
                + "проверку заполнения или пути, которые форма сохраняет в настройках. "
                + "Переименование намеренно не предлагается: элементы формы адресуют реквизит по имени, "
                + "поэтому переименование – это рефакторинг, а не правка свойства. По умолчанию пробный запуск; "
                + "нужно передать хотя бы одно изменяемое свойство. Требует токен.",
                props, "projectName", "formFqn", "name");
    }

    public JsonObject call(JsonObject args) {
        String project = ToolJson.getStr(args, "projectName");
        String formFqn = ToolJson.getStr(args, "formFqn");
        String name = ToolJson.getStr(args, "name");
        if (project == null || formFqn == null || name == null) {
            return McpServer.toolError("projectName, formFqn and name are required");
        }
        try {
            FormWriteGateway.DynamicListOptions dynamicList = new FormWriteGateway.DynamicListOptions(
                    ToolJson.getStr(args, "mainTable"),
                    ToolJson.getBoolOrNull(args, "customQuery"),
                    ToolJson.getStr(args, "queryText"),
                    ToolJson.getBoolOrNull(args, "autoSaveUserSettings"),
                    AddFormAttributeTool.stringList(args, "useAlways"));
            return McpServer.textResult(ToolJson.render(gateway.modifyFormAttribute(project, formFqn,
                    name, ToolJson.getStr(args, "type"), ToolJson.getStr(args, "titleRu"),
                    ToolJson.getBoolOrNull(args, "main"), ToolJson.getStr(args, "columnOf"),
                    dynamicList, objectMap(args, "listSettings"), AddFormAttributeTool.attributeOptions(args),
                    ToolJson.getBool(args, "apply"))));
        } catch (Exception e) {
            return McpServer.toolError("edt_modify_form_attribute failed: " + e.getMessage());
        }
    }

    private static Map<String, Object> objectMap(JsonObject args, String key) {
        if (!args.has(key) || args.get(key).isJsonNull()) {
            return null;
        }
        JsonElement raw = args.get(key);
        if (!raw.isJsonObject()) {
            throw new IllegalArgumentException(key + " must be a JSON object");
        }
        return toJavaMap(raw.getAsJsonObject());
    }

    private static Map<String, Object> toJavaMap(JsonObject obj) {
        Map<String, Object> out = new LinkedHashMap<>();
        for (Map.Entry<String, JsonElement> entry : obj.entrySet()) {
            out.put(entry.getKey(), toJavaValue(entry.getValue()));
        }
        return out;
    }

    private static Object toJavaValue(JsonElement el) {
        if (el == null || el.isJsonNull()) return null;
        if (el.isJsonObject()) return toJavaMap(el.getAsJsonObject());
        if (el.isJsonArray()) {
            List<Object> list = new ArrayList<>();
            for (JsonElement item : el.getAsJsonArray()) {
                list.add(toJavaValue(item));
            }
            return list;
        }
        JsonPrimitive prim = el.getAsJsonPrimitive();
        if (prim.isBoolean()) return prim.getAsBoolean();
        if (prim.isNumber()) return prim.getAsBigDecimal();
        return prim.getAsString();
    }
}
