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
import java.util.List;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import io.github.keyfire.edtbridge.core.DcsEdit;
import io.github.keyfire.edtbridge.edt.HtmlTemplateGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;

/** Change a part of a data composition schema - a field, a parameter, a query, a fragment - without sending the whole XML. */
public final class ModifyDcsTool implements McpTool {
    private final HtmlTemplateGateway gateway = new HtmlTemplateGateway();

    public String name() { return "edt_modify_dcs"; }
    @Override
    public boolean isWrite() { return true; }

    @Override
    public boolean isWrite(JsonObject args) { return ReadHtmlTemplateTool.flag(args, "apply"); }

    public JsonObject descriptor() {
        JsonObject properties = ReadDcsTool.identity();
        JsonObject edits = new JsonObject();
        edits.addProperty("type", "array");
        edits.addProperty("description", "Changes, applied in order. addField: dataSet, dataPath, optional field "
                + "(defaults to dataPath) and titleRu - adds a field to a data set. addParameter: name, optional titleRu, "
                + "type - String(N), Number(D,F), Date, DateTime, Boolean or StandardPeriod (Russian names accepted; "
                + "default String), optional defaultValue (or value), useRestriction (boolean, default false), "
                + "expression, availableAsField (boolean) and use (Auto|Always or boolean). "
                + "addCalculatedField: dataPath, expression, optional titleRu, format, minWidth - adds a calculated "
                + "field (<calculatedField>) with optional appearance (Формат, МинимальнаяШирина). "
                + "addTotalField: dataPath, expression (e.g. Сумма(Остаток)) - adds a "
                + "schema resource (<totalField>). setQuery: dataSet, query - the whole new query text of a query data set. "
                + "replaceFragment: fragment, replacement, optional replaceAll (default false) - an exact piece of the "
                + "schema text, as edt_read_dcs returns it, replaced; refused when it matches no place or several "
                + "unless replaceAll=true. setField: dataSet (omit to target a calculatedField), dataPath, titleRu, "
                + "format (e.g. ЧДЦ=2 or ДФ=dd.MM.yyyy) and/or minWidth (integer, МинимальнаяШирина) - sets the title "
                + "or appearance of a field. removeField: dataSet, dataPath. removeTotalField: dataPath. "
                + "addGrouping: optional variant, fields (grouping fields; empty = detailed records), optional parentGroup, "
                + "includeDetails (default false), replaceStructure (default false). "
                + "setSelection: optional variant, fields (e.g. [\"Auto\"] or field names). "
                + "setOrder: optional variant, fields (e.g. [\"Сумма Убыв\", \"Номенклатура Возр\"] or [\"Auto\"]). "
                + "setOutputParameter: optional variant, name (e.g. Заголовок, ВыводитьЗаголовок, ВыводитьПараметрыДанных, "
                + "АвтоПозицияРесурсов, РасположениеПолейГруппировок, РасположениеРеквизитов, РасположениеИтогов, "
                + "РасположениеРесурсов, ФиксацияСлева, ФиксацияСверху), value, optional valueType (auto-typed for "
                + "known DCS enums or explicit LocalString, OutputType, Boolean, Number, String, or qualified xsi:type). "
                + "addQuickFilter: optional variant, field (or dataPath), optional comparison (Equal, InList, InHierarchy, "
                + "Contains, Filled, NotFilled, etc., Russian aliases accepted; default Equal), optional value, valueType, "
                + "use (boolean), titleRu, viewMode (QuickAccess|Normal|Inaccessible; default QuickAccess), userSettingID. "
                + "setDataParameter: optional variant, name (e.g. Период), optional value, valueType (String, Number, "
                + "Boolean, Date, DateTime, StandardPeriod), use (default true), viewMode or userSettingAppearance "
                + "(QuickAccess|Normal|Inaccessible; auto-generates UUID userSettingID for QuickAccess/Normal when omitted), "
                + "userSettingID. "
                + "Pass multiple changes in one edits array to apply them atomically with a single expectedHash. "
                + "A duplicate field, calculatedField, parameter or totalField is refused.");
        JsonObject edit = new JsonObject();
        edit.addProperty("type", "object");
        JsonObject editProperties = new JsonObject();
        JsonObject action = ReadHtmlTemplateTool.property("string", String.join(", ", DcsEdit.ACTIONS));
        JsonArray actions = new JsonArray();
        DcsEdit.ACTIONS.forEach(actions::add);
        action.add("enum", actions);
        editProperties.add("action", action);
        for (String key : List.of("dataSet", "dataPath", "field", "name", "titleRu", "type", "query", "fragment",
                "replacement", "format", "expression", "variant", "parentGroup", "valueType",
                "comparison", "viewMode", "userSettingAppearance", "userSettingID")) {
            editProperties.add(key, ReadHtmlTemplateTool.property("string", key));
        }
        JsonObject scalarTypes = new JsonObject();
        JsonArray scalarTypeArr = new JsonArray();
        scalarTypeArr.add("string");
        scalarTypeArr.add("number");
        scalarTypeArr.add("boolean");
        scalarTypes.add("type", scalarTypeArr);
        scalarTypes.addProperty("description", "Parameter or filter value (string, number or boolean).");
        editProperties.add("value", scalarTypes);
        JsonObject defaultValProp = new JsonObject();
        defaultValProp.add("type", scalarTypeArr.deepCopy());
        defaultValProp.addProperty("description", "For addParameter: default parameter value (alias of value).");
        editProperties.add("defaultValue", defaultValProp);
        editProperties.add("useRestriction", ReadHtmlTemplateTool.property("boolean",
                "For addParameter: restrict user access to the parameter (<useRestriction>, default false)."));
        JsonObject useProp = new JsonObject();
        JsonArray useTypes = new JsonArray();
        useTypes.add("boolean");
        useTypes.add("string");
        useProp.add("type", useTypes);
        useProp.addProperty("description", "For addQuickFilter / setDataParameter: boolean enable/disable; "
                + "for addParameter: Auto or Always (or boolean true=Always, false=Auto).");
        editProperties.add("use", useProp);
        editProperties.add("availableAsField", ReadHtmlTemplateTool.property("boolean",
                "For addParameter: whether the parameter is available as a field (<availableAsField>)."));
        JsonObject minWidthProp = new JsonObject();
        minWidthProp.addProperty("type", "integer");
        minWidthProp.addProperty("minimum", 0);
        minWidthProp.addProperty("description",
                "For setField / addCalculatedField: appearance minimum width (МинимальнаяШирина).");
        editProperties.add("minWidth", minWidthProp);
        JsonObject fieldsProp = new JsonObject();
        fieldsProp.addProperty("type", "array");
        JsonObject fieldItem = new JsonObject();
        fieldItem.addProperty("type", "string");
        fieldsProp.add("items", fieldItem);
        fieldsProp.addProperty("description", "Field list for addGrouping / setSelection / setOrder.");
        editProperties.add("fields", fieldsProp);
        editProperties.add("includeDetails", ReadHtmlTemplateTool.property("boolean",
                "For addGrouping: nest a detailed records group inside the created grouping (default false)."));
        editProperties.add("replaceStructure", ReadHtmlTemplateTool.property("boolean",
                "For addGrouping: replace existing top-level groupings in the settingsVariant (default false)."));
        editProperties.add("replaceAll", ReadHtmlTemplateTool.property("boolean",
                "For replaceFragment: replace all occurrences when the fragment matches more than once (default false)"));
        edit.add("properties", editProperties);
        JsonArray required = new JsonArray(); required.add("action");
        edit.add("required", required);
        edits.add("items", edit);
        properties.add("edits", edits);
        properties.add("expectedHash", ReadHtmlTemplateTool.property("string", "sourceHash of edt_read_dcs or of the "
                + "dry-run: the schema the changes are made to. Required for apply."));
        properties.add("apply", ReadHtmlTemplateTool.property("boolean", "false (default): return the plan, the changed "
                + "lines and sourceHash without writing. true: write; requires expectedHash and a configured token."));
        JsonObject descriptor = new JsonObject();
        descriptor.addProperty("name", name());
        descriptor.addProperty("description", "WRITE: change a part of an existing DATA_COMPOSITION_SCHEMA template "
                + "without sending the whole schema XML: add a field to a data set, a parameter or a resource "
                + "(totalField), set the query of a data set, replace an exact fragment, set the title or the format "
                + "of a field, remove a field or a resource. The "
                + "changes are made in the saved designer XML, the rest of the file keeps its bytes, and the answer "
                + "names the changed lines and resultHash, not the schema text. Apply directly with expectedHash = "
                + "sourceHash of edt_read_dcs, no dry-run needed. The changed schema is checked as edt_replace_dcs checks "
                + "it: a text EDT cannot read is not written, problems lists a data set without a data source and a "
                + "variant without structure; the build (edt_dump_external_object) checks the rest. Dry-run by default.");
        descriptor.addProperty("descriptionRu", "ЗАПИСЬ: изменить часть существующего макета DATA_COMPOSITION_SCHEMA, "
                + "не передавая XML схемы целиком: добавить поле набора данных, параметр или ресурс (totalField), "
                + "задать запрос набора, заменить точный фрагмент, задать заголовок или формат поля, удалить поле "
                + "или ресурс. Изменения вносятся в "
                + "сохраненный XML конфигуратора, остальная часть файла не меняется, ответ называет измененные строки и "
                + "resultHash без текста схемы. Запись сразу: expectedHash = sourceHash из edt_read_dcs, предпросмотр не "
                + "обязателен. Измененная схема проверяется так же, как в edt_replace_dcs: текст, который EDT не прочитает, "
                + "не записывается, problems называет набор без источника и вариант без структуры; остальное проверяет "
                + "сборка (edt_dump_external_object). По умолчанию предпросмотр.");
        JsonObject schema = ReadDcsTool.schema(properties, false);
        schema.getAsJsonArray("required").add("edits");
        descriptor.add("inputSchema", schema);
        return descriptor;
    }

    public JsonObject call(JsonObject arguments) {
        try {
            String project = ReadHtmlTemplateTool.value(arguments, "projectName");
            String fqn = ReadHtmlTemplateTool.value(arguments, "templateFqn");
            if (project == null || fqn == null) {
                return errorPayload("projectName and templateFqn are required",
                        "Pass projectName and templateFqn (from edt_metadata_objects / edt_read_dcs).");
            }
            if (!arguments.has("edits") || !arguments.get("edits").isJsonArray()) {
                return errorPayload("edits must be an array of changes",
                        "Pass edits as a non-empty JSON array of edit objects, each with an action field.");
            }
            List<DcsEdit.Operation> operations = new ArrayList<>();
            for (JsonElement element : arguments.getAsJsonArray("edits")) {
                if (!element.isJsonObject()) {
                    return errorPayload("each edit must be an object",
                            "Every entry in edits[] must be a JSON object with an action field.");
                }
                JsonObject edit = element.getAsJsonObject();
                String paramValue = text(edit, "defaultValue") != null ? text(edit, "defaultValue") : text(edit, "value");
                operations.add(new DcsEdit.Operation(text(edit, "action"), text(edit, "dataSet"), text(edit, "dataPath"),
                        text(edit, "field"), text(edit, "name"), text(edit, "titleRu"), text(edit, "type"),
                        text(edit, "query"), text(edit, "fragment"), text(edit, "replacement"), text(edit, "format"),
                        ReadHtmlTemplateTool.flag(edit, "replaceAll"), text(edit, "expression"),
                        text(edit, "variant"), stringList(edit, "fields"), text(edit, "parentGroup"),
                        ReadHtmlTemplateTool.flag(edit, "includeDetails"),
                        ReadHtmlTemplateTool.flag(edit, "replaceStructure"),
                        paramValue, text(edit, "valueType"),
                        text(edit, "comparison"), optionalBool(edit, "use"),
                        text(edit, "viewMode"), text(edit, "userSettingID"),
                        optionalBool(edit, "availableAsField"), optionalString(edit, "use"),
                        optionalInt(edit, "minWidth"), text(edit, "userSettingAppearance"),
                        optionalBool(edit, "useRestriction")));
            }
            var result = gateway.editSchema(project, fqn, operations, ReadHtmlTemplateTool.value(arguments, "expectedHash"),
                    ReadHtmlTemplateTool.flag(arguments, "apply"));
            return renderResult(result);
        } catch (Exception exception) {
            return errorPayload("edt_modify_dcs failed: " + exception.getMessage(),
                    "Inspect the schema with edt_read_dcs, fix the edits[] arguments, and retry.");
        }
    }

    public static JsonObject renderResult(HtmlTemplateGateway.EditResult result) {
        if (!result.ok) {
            if (result.error == null || result.error.isBlank()) {
                result.error = (result.message != null && !result.message.isBlank())
                        ? result.message : "edt_modify_dcs failed";
            }
            if (result.hint == null || result.hint.isBlank()) {
                result.hint = (result.batchHint != null && !result.batchHint.isBlank())
                        ? result.batchHint
                        : "Nothing was written. Inspect the schema with edt_read_dcs, fix the error, and retry.";
            }
            String json = new GsonBuilder().disableHtmlEscaping().setPrettyPrinting().create().toJson(result);
            return McpServer.toolError(json);
        }
        return McpServer.textResult(new GsonBuilder().disableHtmlEscaping().setPrettyPrinting().create().toJson(result));
    }

    private static JsonObject errorPayload(String error, String hint) {
        JsonObject payload = new JsonObject();
        payload.addProperty("ok", false);
        payload.addProperty("error", error);
        payload.addProperty("hint", hint);
        payload.addProperty("message", error);
        return McpServer.toolError(new GsonBuilder().disableHtmlEscaping().setPrettyPrinting().create().toJson(payload));
    }

    private static List<String> stringList(JsonObject object, String key) {
        JsonElement value = object.get(key);
        if (value == null || value.isJsonNull()) return null;
        List<String> out = new ArrayList<>();
        if (value.isJsonArray()) {
            for (JsonElement item : value.getAsJsonArray()) {
                if (item != null && item.isJsonPrimitive()) out.add(item.getAsString());
            }
        } else if (value.isJsonPrimitive()) {
            out.add(value.getAsString());
        }
        return out;
    }

    private static String text(JsonObject object, String key) {
        JsonElement value = object.get(key);
        return value == null || value.isJsonNull() || !value.isJsonPrimitive() ? null : value.getAsString();
    }

    private static Boolean optionalBool(JsonObject object, String key) {
        JsonElement value = object.get(key);
        if (value == null || value.isJsonNull() || !value.isJsonPrimitive()) return null;
        if (value.getAsJsonPrimitive().isBoolean()) return Boolean.valueOf(value.getAsBoolean());
        return null;
    }

    private static String optionalString(JsonObject object, String key) {
        JsonElement value = object.get(key);
        if (value == null || value.isJsonNull() || !value.isJsonPrimitive()) return null;
        if (value.getAsJsonPrimitive().isString()) return value.getAsString();
        return null;
    }

    private static Integer optionalInt(JsonObject object, String key) {
        JsonElement value = object.get(key);
        if (value == null || value.isJsonNull() || !value.isJsonPrimitive()) return null;
        if (value.getAsJsonPrimitive().isNumber()) return Integer.valueOf(value.getAsInt());
        if (value.getAsJsonPrimitive().isString()) {
            try {
                return Integer.valueOf(Integer.parseInt(value.getAsString().trim()));
            } catch (NumberFormatException ignored) {
                return null;
            }
        }
        return null;
    }
}
