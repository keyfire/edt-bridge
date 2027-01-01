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
                + "(defaults to dataPath) and titleRu - adds a field to a data set. addParameter: name, optional titleRu "
                + "and type - String(N), Number(D,F), Date, DateTime, Boolean or StandardPeriod (Russian names "
                + "accepted; default String). addTotalField: dataPath, expression (e.g. Сумма(Остаток)) - adds a "
                + "schema resource (<totalField>). setQuery: dataSet, query - the whole new query text of a query data set. "
                + "replaceFragment: fragment, replacement, optional replaceAll (default false) - an exact piece of the "
                + "schema text, as edt_read_dcs returns it, replaced; refused when it matches no place or several "
                + "unless replaceAll=true. setField: dataSet, dataPath, titleRu "
                + "and/or format (a format string such as ЧДЦ=2 or ДФ=dd.MM.yyyy) - sets the title or the format of a "
                + "field. removeField: dataSet, dataPath. removeTotalField: dataPath. "
                + "addGrouping: optional variant, fields (grouping fields; empty = detailed records), optional parentGroup, "
                + "includeDetails (default false), replaceStructure (default false). "
                + "setSelection: optional variant, fields (e.g. [\"Auto\"] or field names). "
                + "setOrder: optional variant, fields (e.g. [\"Сумма Убыв\", \"Номенклатура Возр\"] or [\"Auto\"]). "
                + "setOutputParameter: optional variant, name (e.g. Заголовок, ВыводитьЗаголовок, ВыводитьПараметрыДанных), "
                + "value, optional valueType (LocalString, OutputType, Boolean, String). "
                + "A duplicate field, parameter or totalField is refused.");
        JsonObject edit = new JsonObject();
        edit.addProperty("type", "object");
        JsonObject editProperties = new JsonObject();
        JsonObject action = ReadHtmlTemplateTool.property("string", String.join(", ", DcsEdit.ACTIONS));
        JsonArray actions = new JsonArray();
        DcsEdit.ACTIONS.forEach(actions::add);
        action.add("enum", actions);
        editProperties.add("action", action);
        for (String key : List.of("dataSet", "dataPath", "field", "name", "titleRu", "type", "query", "fragment",
                "replacement", "format", "expression", "variant", "parentGroup", "value", "valueType")) {
            editProperties.add(key, ReadHtmlTemplateTool.property("string", key));
        }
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
            if (project == null || fqn == null) return McpServer.toolError("projectName and templateFqn are required");
            if (!arguments.has("edits") || !arguments.get("edits").isJsonArray()) {
                return McpServer.toolError("edits must be an array of changes");
            }
            List<DcsEdit.Operation> operations = new ArrayList<>();
            for (JsonElement element : arguments.getAsJsonArray("edits")) {
                if (!element.isJsonObject()) return McpServer.toolError("each edit must be an object");
                JsonObject edit = element.getAsJsonObject();
                operations.add(new DcsEdit.Operation(text(edit, "action"), text(edit, "dataSet"), text(edit, "dataPath"),
                        text(edit, "field"), text(edit, "name"), text(edit, "titleRu"), text(edit, "type"),
                        text(edit, "query"), text(edit, "fragment"), text(edit, "replacement"), text(edit, "format"),
                        ReadHtmlTemplateTool.flag(edit, "replaceAll"), text(edit, "expression"),
                        text(edit, "variant"), stringList(edit, "fields"), text(edit, "parentGroup"),
                        ReadHtmlTemplateTool.flag(edit, "includeDetails"),
                        ReadHtmlTemplateTool.flag(edit, "replaceStructure"),
                        text(edit, "value"), text(edit, "valueType")));
            }
            var result = gateway.editSchema(project, fqn, operations, ReadHtmlTemplateTool.value(arguments, "expectedHash"),
                    ReadHtmlTemplateTool.flag(arguments, "apply"));
            return McpServer.textResult(new GsonBuilder().disableHtmlEscaping().setPrettyPrinting().create().toJson(result));
        } catch (Exception exception) {
            return McpServer.toolError("edt_modify_dcs failed: " + exception.getMessage());
        }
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
}
