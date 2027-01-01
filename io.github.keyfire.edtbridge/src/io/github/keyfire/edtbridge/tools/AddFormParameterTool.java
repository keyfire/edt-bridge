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

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;

import io.github.keyfire.edtbridge.edt.FormWriteGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;

/**
 * MCP tool: edt_add_form_parameter - WRITE (Phase 2). Adds a parameter ({@code FormParameter}) to a
 * managed form, parsing its value type with the same grammar {@code edt_add_form_attribute} uses.
 * Dry-run by default; additive, so no force.
 */
public final class AddFormParameterTool implements McpTool {

    private final FormWriteGateway gateway = new FormWriteGateway();

    public String name() {
        return "edt_add_form_parameter";
    }

    /** Write tool - the server gates this on a configured token. */
    public boolean isWrite() {
        return true;
    }

    public JsonObject descriptor() {
        JsonObject props = ToolJson.formMemberProps();
        props.add("name", ToolJson.strProp("New form parameter name (a valid 1C identifier)"));
        props.add("type", ToolJson.strProp("Value type, same grammar as edt_add_form_attribute: "
                + "Строка(150), Число(15, 2), Булево, Дата, a reference such as "
                + "СправочникСсылка.Контрагенты, or a comma-separated composite type. "
                + "Pass either type or types."));
        props.add("types", ToolJson.strArrayProp("Array of value types for a composite parameter type "
                + "(alternative to comma-separated type, e.g. [\"Строка(100)\", \"СправочникСсылка.Контрагенты\"]). "
                + "Pass either type or types."));
        props.add("keyParameter", ToolJson.boolProp("Mark as a key parameter of the form (ПараметрКлюч). "
                + "Optional, default false."));
        props.add("comment", ToolJson.strProp("Optional comment on the form parameter."));
        props.add("apply", ToolJson.boolProp("false (default) = dry-run: validate (form resolves, name "
                + "free, type parses) and return the plan, write nothing. true = add the parameter and "
                + "serialize Form.form."));
        return ToolJson.descriptor(name(),
                "WRITE (Phase 2): add a parameter to a managed form. The value type is parsed by the same "
                + "grammar edt_add_form_attribute uses (pass either type or types). Supports optional "
                + "keyParameter (default false) and comment, and refuses duplicate parameter names. "
                + "Dry-run by default: validates and returns the plan WITHOUT writing. apply=true adds "
                + "the parameter and serializes Form.form. Additive - no force needed - but requires a "
                + "configured token.",
                "ЗАПИСЬ (Phase 2): добавить параметр управляемой формы. Тип значения разбирается той же "
                + "грамматикой, что в edt_add_form_attribute (передайте type или types). Поддерживает "
                + "необязательные keyParameter (по умолчанию false) и comment, отклоняет дубликаты имен "
                + "параметров. По умолчанию dry-run: проверяет и возвращает план БЕЗ записи. apply=true "
                + "добавляет параметр и сериализует Form.form. Аддитивно - force не нужен - но требует токен.",
                props, "projectName", "formFqn", "name");
    }

    public JsonObject call(JsonObject args) {
        String project = ToolJson.getStr(args, "projectName");
        String formFqn = ToolJson.formFqn(args);
        String name = ToolJson.getStr(args, "name");
        if (project == null || formFqn == null || name == null) {
            return McpServer.toolError("projectName, formFqn and name are required");
        }
        try {
            String typeSpec = resolveTypeSpec(args);
            boolean keyParameter = ToolJson.getBool(args, "keyParameter");
            String comment = ToolJson.getStr(args, "comment");
            return McpServer.textResult(ToolJson.render(gateway.addFormParameter(
                    project, formFqn, name, typeSpec, keyParameter, comment, ToolJson.getBool(args, "apply"))));
        } catch (Exception e) {
            return McpServer.toolError("edt_add_form_parameter failed: " + e.getMessage());
        }
    }

    /** Combine {@code type} or {@code types} into one type specification string, refusing ambiguity. */
    static String resolveTypeSpec(JsonObject args) {
        boolean hasType = args.has("type") && !args.get("type").isJsonNull();
        boolean hasTypes = args.has("types") && !args.get("types").isJsonNull();
        if (hasType && hasTypes) {
            throw new IllegalArgumentException("pass only one of 'type' and 'types'");
        }
        if (!hasType && !hasTypes) {
            throw new IllegalArgumentException("type or types is required");
        }
        if (hasType) {
            JsonElement raw = args.get("type");
            if (!raw.isJsonPrimitive() || !raw.getAsJsonPrimitive().isString() || raw.getAsString().isBlank()) {
                throw new IllegalArgumentException("type must be a non-empty string");
            }
            return raw.getAsString().trim();
        }
        JsonElement raw = args.get("types");
        if (!raw.isJsonArray()) {
            throw new IllegalArgumentException("types must be a non-empty array of strings");
        }
        List<String> parts = new ArrayList<>();
        for (JsonElement item : raw.getAsJsonArray()) {
            if (!item.isJsonPrimitive() || !item.getAsJsonPrimitive().isString() || item.getAsString().isBlank()) {
                throw new IllegalArgumentException("types must contain only non-empty strings");
            }
            parts.add(item.getAsString().trim());
        }
        if (parts.isEmpty()) {
            throw new IllegalArgumentException("types must be a non-empty array of strings");
        }
        return String.join(", ", parts);
    }
}
