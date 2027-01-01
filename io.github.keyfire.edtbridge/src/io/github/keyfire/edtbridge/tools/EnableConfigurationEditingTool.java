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

import java.util.Locale;

import com.e1c.g5.v8.dt.distribution.model.UserSupportMode;
import com.google.gson.Gson;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

import io.github.keyfire.edtbridge.edt.ConfigurationSupportGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;

/** Enable editing in a project on full configuration support. */
public final class EnableConfigurationEditingTool implements McpTool {
    public String name() {
        return "edt_enable_configuration_editing";
    }

    @Override
    public boolean isWrite() {
        return true;
    }

    public JsonObject descriptor() {
        var props = new JsonObject();
        props.add("projectName", ToolJson.strProp("Name of the open EDT project"));
        props.add("changesAllowedMode", modeProp(
                "Initial user support mode for objects where the supplier allows changes. "
                        + "Default CHANGES_NOT_ALLOWED (pass CHANGES_ALLOWED to match the EDT 2027.1 dialog default)."));
        props.add("changesNotRecommendedMode", modeProp(
                "Initial user support mode for objects where the supplier does not recommend changes. "
                        + "Default CHANGES_NOT_ALLOWED."));
        props.add("apply", ToolJson.boolProp("false (default): preview. true: enable editing."));
        return ToolJson.descriptor(name(),
                "WRITE: enable editing for a project on full support through EDT."
                        + " By default locks objects of suppliers converted from full support (CHANGES_NOT_ALLOWED);"
                        + " pass changesAllowedMode / changesNotRecommendedMode to choose another initial mode."
                        + " A write token and apply=true are required.",
                "ЗАПИСЬ: включить возможность изменения проекта на полной поддержке через EDT."
                        + " По умолчанию правила переведенных объектов запрещают редактирование (CHANGES_NOT_ALLOWED);"
                        + " через changesAllowedMode и changesNotRecommendedMode можно задать другой начальный режим."
                        + " Для записи нужны токен и apply=true.",
                props, "projectName");
    }

    public JsonObject call(JsonObject args) {
        try {
            String project = ConfigurationSupportTool.required(args, "projectName");
            UserSupportMode allowedMode = parseMode(ToolJson.getStr(args, "changesAllowedMode"), "changesAllowedMode");
            UserSupportMode notRecommendedMode = parseMode(
                    ToolJson.getStr(args, "changesNotRecommendedMode"), "changesNotRecommendedMode");
            var result = ConfigurationSupportGateway.enableEditing(
                    project, allowedMode, notRecommendedMode, ConfigurationSupportTool.apply(args));
            return McpServer.textResult(new Gson().toJson(result));
        } catch (RuntimeException failure) {
            return McpServer.toolError(name() + ": " + failure.getMessage());
        } catch (LinkageError failure) {
            return McpServer.toolError(name() + ": this EDT version does not provide a compatible support API.");
        }
    }

    static UserSupportMode parseMode(String raw, String field) {
        if (raw == null || raw.isBlank()) {
            return UserSupportMode.CHANGES_NOT_ALLOWED;
        }
        String normalized = raw.trim().toUpperCase(Locale.ROOT);
        try {
            return UserSupportMode.valueOf(normalized);
        } catch (IllegalArgumentException invalid) {
            throw new IllegalArgumentException(field + " must be one of CHANGES_NOT_ALLOWED, CHANGES_ALLOWED, CANCELLED");
        }
    }

    private static JsonObject modeProp(String description) {
        JsonObject prop = ToolJson.strProp(description);
        JsonArray choices = new JsonArray();
        choices.add("CHANGES_NOT_ALLOWED");
        choices.add("CHANGES_ALLOWED");
        choices.add("CANCELLED");
        prop.add("enum", choices);
        return prop;
    }
}
