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

import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Set;
import io.github.keyfire.edtbridge.edt.FormWriteGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;

/**
 * MCP tool: edt_modify_form_item - WRITE (Phase 2). Changes a form item's title, visibility or enabled
 * state. These are the design-time values; runtime BSL may still override them.
 */
public final class ModifyFormItemTool implements McpTool {

    private final FormWriteGateway gateway = new FormWriteGateway();

    public String name() {
        return "edt_modify_form_item";
    }

    /** Write tool - the server gates this on a configured token. */
    public boolean isWrite() {
        return true;
    }

    public JsonObject descriptor() {
        JsonObject props = ToolJson.formMemberProps();
        props.add("name", ToolJson.strProp("Form item to change"));
        props.add("newName", ToolJson.strProp("Rename the item to this (a valid 1C identifier, free "
                + "on the form). Optional. The handler procedures keep their own names - only the "
                + "item is renamed."));
        props.add("titleRu", ToolJson.strProp("New Russian title; an empty string clears it. Optional."));
        props.add("visible", ToolJson.boolProp("Design-time visibility. Optional."));
        props.add("enabled", ToolJson.boolProp("Design-time enabled state. Optional."));
        FormItemToolOptions.settingsProps(props);
        JsonObject wrappedProps = new JsonObject();
        wrappedProps.addProperty("type", "object");
        wrappedProps.addProperty("description", "Optional wrapper object containing flat modification fields "
                + "(titleRu, visible, enabled, newName, titleLocation, readOnly, width, etc.). Keys from "
                + "properties are merged into the top-level parameters; explicit top-level keys take precedence.");
        props.add("properties", wrappedProps);
        props.add("apply", ToolJson.boolProp("false (default) = dry-run: validate and return the plan, "
                + "write nothing. true = apply the change and serialize Form.form."));
        return ToolJson.descriptor(name(),
                "WRITE (Phase 2): rename a form item or change its title, visibility, enabled state or typed "
                + "group/field/table/button/command-bar options (including titleLocation, readOnly, passwordMode, "
                + "choiceParameters, choiceParameterLinks, editMode, showInHeader, showInFooter, width on CheckBoxField, "
                + "autoFill on AutoCommandBar, autoCommandBarAutoFill and showRoot on tables, toolTipRu, defaultButton "
                + "and buttonImportance on buttons; also accepts a wrapped properties: {...} object merged with flat "
                + "arguments, where explicit top-level fields take precedence). "
                + "Except for the name these are the DESIGN values stored in Form.form - runtime BSL "
                + "(ПриСозданииНаСервере and friends) can still override them. Dry-run by default; pass "
                + "at least one of newName/titleRu/visible/enabled or a typed option. Supports fieldType and scalar choiceList replacement. Requires a configured token.",
                "ЗАПИСЬ (Phase 2): переименовать элемент формы или изменить его заголовок, видимость, "
                + "доступность или типизированные свойства группы, поля, таблицы, кнопки или командной панели "
                + "(включая titleLocation, readOnly, passwordMode, choiceParameters, choiceParameterLinks, editMode, "
                + "showInHeader, showInFooter, width у CheckBoxField, autoFill у AutoCommandBar, "
                + "autoCommandBarAutoFill и showRoot у таблиц, toolTipRu, defaultButton и buttonImportance у кнопок; "
                + "поддерживается также обернутый объект properties: {...}, ключи которого сливаются с плоскими "
                + "параметрами с приоритетом явных плоских полей). Кроме имени это ПРОЕКТНЫЕ значения, "
                + "хранящиеся в Form.form – код (ПриСозданииНаСервере и подобные) может переопределить их во время "
                + "выполнения. По умолчанию пробный запуск; задать нужно хотя бы одно из newName / titleRu / visible / "
                + "enabled или типизированное свойство. Доступны fieldType и замена choiceList. Требует токен.",
                props, "projectName", "formFqn", "name");
    }

    private static final Set<String> TOP_LEVEL_WRAPPABLE = Set.of("newName", "titleRu", "visible", "enabled", "decorationType");

    /**
     * Merge a compatibility {@code properties: {...}} object into top-level modification arguments,
     * giving explicit top-level fields precedence over keys inside {@code properties}.
     */
    public static JsonObject unwrapProperties(JsonObject args) {
        if (args == null || !args.has("properties") || args.get("properties").isJsonNull()) {
            return args;
        }
        JsonElement raw = args.get("properties");
        if (!raw.isJsonObject()) {
            throw new IllegalArgumentException("properties must be a JSON object of form item properties");
        }
        JsonObject merged = new JsonObject();
        for (Map.Entry<String, JsonElement> entry : args.entrySet()) {
            if (!"properties".equals(entry.getKey())) {
                merged.add(entry.getKey(), entry.getValue());
            }
        }
        Set<String> allowed = new LinkedHashSet<>(TOP_LEVEL_WRAPPABLE);
        allowed.addAll(FormItemToolOptions.SETTING_KEYS);
        boolean topHasGroup = merged.has("group") || merged.has("groupDirection");
        JsonObject wrapped = raw.getAsJsonObject();
        for (Map.Entry<String, JsonElement> entry : wrapped.entrySet()) {
            String key = entry.getKey();
            if (!allowed.contains(key)) {
                throw new IllegalArgumentException("unknown property inside properties: '" + key
                        + "'. Pass supported form item modification properties (e.g. titleRu, visible, enabled, "
                        + "readOnly, titleLocation, width, autoMaxWidth, ...).");
            }
            if (topHasGroup && ("group".equals(key) || "groupDirection".equals(key))) {
                continue;
            }
            if (!merged.has(key)) {
                merged.add(key, entry.getValue());
            }
        }
        return merged;
    }

    public JsonObject call(JsonObject args) {
        String project = ToolJson.getStr(args, "projectName");
        String formFqn = ToolJson.getStr(args, "formFqn");
        String name = ToolJson.getStr(args, "name");
        if (project == null || formFqn == null || name == null) {
            return McpServer.toolError("projectName, formFqn and name are required");
        }
        try {
            JsonObject effective = unwrapProperties(args);
            if (effective.has("decorationType")) {
                return McpServer.toolError("decorationType is supported only when adding a decoration");
            }
            return McpServer.textResult(ToolJson.renderItem(gateway.modifyFormItem(project, formFqn, name,
                    ToolJson.getStr(effective, "newName"), ToolJson.getStr(effective, "titleRu"),
                    ToolJson.getBoolOrNull(effective, "visible"), ToolJson.getBoolOrNull(effective, "enabled"),
                    FormItemToolOptions.settings(effective), ToolJson.getBool(effective, "apply"))));
        } catch (Exception e) {
            return McpServer.toolError("edt_modify_form_item failed: " + e.getMessage());
        }
    }
}
