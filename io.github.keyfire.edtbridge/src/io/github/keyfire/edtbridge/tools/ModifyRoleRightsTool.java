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
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import io.github.keyfire.edtbridge.core.RoleRightsEdit;
import io.github.keyfire.edtbridge.edt.RoleRightsGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;

/** Set role rights, role-level flags, data access restrictions (RLS) and restriction templates. */
public final class ModifyRoleRightsTool implements McpTool {
    public String name() { return "edt_modify_role_rights"; }
    public boolean isWrite() { return true; }

    public JsonObject descriptor() {
        JsonObject props = new JsonObject();
        props.add("projectName", ToolJson.strProp("EDT project name; in an extension, the extension project"));
        props.add("role", ToolJson.strProp("Role FQN, such as Role.Manager. In an extension the role must be the "
                + "extension's own or adopted with edt_adopt_object."));
        props.add("object", ToolJson.strProp(RoleRightsTool.OBJECT_FQN
                + " Required when setting rights, restrictions, or clearRestrictions; omit to change only "
                + "role-level flags or restrictionTemplates. In an extension, the object must belong to the "
                + "extension or be adopted."));

        JsonObject rights = new JsonObject();
        rights.addProperty("type", "object");
        rights.addProperty("description", "Right name to true or false, such as {\"Read\": true, \"View\": true}. "
                + "English or Russian names as edt_role_rights shows them; case does not matter. Changing the "
                + "boolean value of a right that has RLS requires also naming it in restrictions or clearRestrictions.");
        JsonObject boolVal = new JsonObject();
        boolVal.addProperty("type", "boolean");
        rights.add("additionalProperties", boolVal);
        props.add("rights", rights);

        JsonObject flags = new JsonObject();
        flags.addProperty("type", "object");
        flags.addProperty("description", "Role-level boolean flags to change: setForNewObjects, "
                + "setForAttributesByDefault, independentRightsOfChildObjects.");
        JsonObject flagProps = new JsonObject();
        flagProps.add("setForNewObjects", ToolJson.boolProp("Set rights for new objects"));
        flagProps.add("setForAttributesByDefault", ToolJson.boolProp("Set rights for attributes and tabular sections by default"));
        flagProps.add("independentRightsOfChildObjects", ToolJson.boolProp("Independent rights of child objects"));
        flags.add("properties", flagProps);
        flags.addProperty("additionalProperties", false);
        props.add("flags", flags);

        JsonObject rlsRule = new JsonObject();
        rlsRule.addProperty("type", "object");
        JsonObject rlsRuleProps = new JsonObject();
        rlsRuleProps.add("condition", ToolJson.strProp("Non-empty RLS query condition, such as \"WHERE Owner = &CurrentUser\""));
        rlsRuleProps.add("fields", ToolJson.strArrayProp("Optional field names the restriction applies to (English "
                + "or Russian, e.g. [\"Price\", \"Goods.Amount\"]). Omit or pass [] for all/other fields."));
        rlsRule.add("properties", rlsRuleProps);
        JsonArray rlsRequired = new JsonArray();
        rlsRequired.add("condition");
        rlsRule.add("required", rlsRequired);
        JsonObject rlsList = new JsonObject();
        rlsList.addProperty("type", "array");
        rlsList.add("items", rlsRule);
        JsonObject restrictions = new JsonObject();
        restrictions.addProperty("type", "object");
        restrictions.addProperty("description", "Data access restrictions (RLS) by right name (English or Russian, "
                + "case-insensitive). Each right maps to an array of {condition, fields?} entries replacing its "
                + "RLS list; pass [] to clear RLS on that right.");
        restrictions.add("additionalProperties", rlsList);
        props.add("restrictions", restrictions);

        props.add("clearRestrictions", ToolJson.strArrayProp("Right names (English or Russian, case-insensitive) "
                + "whose data access restrictions (RLS) should be removed."));

        JsonObject templates = new JsonObject();
        templates.addProperty("type", "object");
        templates.addProperty("description", "Role-level RLS restriction templates to add, update, or remove: "
                + "template name (such as \"ByOrg(OrgField)\") to a non-empty condition string, or null to remove.");
        JsonObject templateVal = new JsonObject();
        JsonArray templateTypes = new JsonArray();
        templateTypes.add("string");
        templateTypes.add("null");
        templateVal.add("type", templateTypes);
        templates.add("additionalProperties", templateVal);
        props.add("restrictionTemplates", templates);

        props.add("apply", ToolJson.boolProp("false (default) previews changes. true writes changes and exports the role."));
        return ToolJson.descriptor(name(), "WRITE: set role rights on one object (top-level or child metadata "
                + "object), role-level flags, data access restrictions (RLS), and restriction templates through "
                + "the live EDT model. Setting a right without RLS to its default value removes the explicit entry. "
                + "Changing a right's boolean value when it carries RLS is refused unless the right is also "
                + "addressed in restrictions or clearRestrictions. The response lists only changed items. An "
                + "unknown right, flag, or RLS field is rejected with the list of valid names. Dry-run by default.",
                "ЗАПИСЬ: задать права роли на один объект метаданных (верхнего уровня или дочерний), флаги роли, "
                + "ограничения доступа к данным (RLS) и шаблоны ограничений через модель EDT. Установка права без "
                + "RLS в значение по умолчанию удаляет явную запись. Изменение булева значения права с RLS без "
                + "указания его в restrictions или clearRestrictions отклоняется для защиты от случайной потери "
                + "ограничений. Ответ содержит только изменившиеся элементы. Неизвестное право, флаг или поле RLS "
                + "отклоняется со списком допустимых имен. По умолчанию dry-run.",
                props, "projectName", "role");
    }

    public JsonObject call(JsonObject args) {
        try {
            var result = new RoleRightsGateway().modify(
                    ToolJson.getStr(args, "projectName"),
                    ToolJson.getStr(args, "role"),
                    ToolJson.getStr(args, "object"),
                    booleanMap(args, "rights", "{\"Read\": true}"),
                    booleanMap(args, "flags", "{\"setForNewObjects\": false}"),
                    restrictions(args),
                    clearRestrictions(args),
                    restrictionTemplates(args),
                    ToolJson.getBool(args, "apply"));
            return McpServer.textResult(new GsonBuilder().setPrettyPrinting().create().toJson(result));
        } catch (RuntimeException error) {
            return McpServer.toolError("edt_modify_role_rights: " + error.getMessage());
        }
    }

    /** Parses a JSON object of string -> boolean; non-booleans pass through as text to be refused downstream. */
    static Map<String, Object> booleanMap(JsonObject args, String key, String example) {
        if (!args.has(key) || args.get(key).isJsonNull()) return null;
        if (!args.get(key).isJsonObject()) {
            throw new IllegalArgumentException(key + " must be an object such as " + example);
        }
        Map<String, Object> values = new LinkedHashMap<>();
        for (Map.Entry<String, JsonElement> entry : args.getAsJsonObject(key).entrySet()) {
            JsonElement element = entry.getValue();
            boolean flag = element.isJsonPrimitive() && element.getAsJsonPrimitive().isBoolean();
            values.put(entry.getKey(), flag ? Boolean.valueOf(element.getAsBoolean()) : String.valueOf(element));
        }
        return values;
    }

    static Map<String, List<RoleRightsEdit.RlsRule>> restrictions(JsonObject args) {
        if (!args.has("restrictions") || args.get("restrictions").isJsonNull()) return null;
        if (!args.get("restrictions").isJsonObject()) {
            throw new IllegalArgumentException(
                    "restrictions must be an object mapping right names to arrays of {condition, fields?}");
        }
        Map<String, List<RoleRightsEdit.RlsRule>> result = new LinkedHashMap<>();
        for (Map.Entry<String, JsonElement> entry : args.getAsJsonObject("restrictions").entrySet()) {
            String rightName = entry.getKey();
            JsonElement value = entry.getValue();
            if (value == null || !value.isJsonArray()) {
                throw new IllegalArgumentException(
                        "restrictions." + rightName + " must be an array of {condition, fields?} objects; "
                                + "pass [] or use clearRestrictions to remove RLS");
            }
            List<RoleRightsEdit.RlsRule> rules = new ArrayList<>();
            for (JsonElement item : value.getAsJsonArray()) {
                if (item == null || !item.isJsonObject()) {
                    throw new IllegalArgumentException(
                            "each entry in restrictions." + rightName + " must be an object with condition");
                }
                JsonObject obj = item.getAsJsonObject();
                JsonElement condEl = obj.get("condition");
                if (condEl == null || !condEl.isJsonPrimitive() || !condEl.getAsJsonPrimitive().isString()) {
                    throw new IllegalArgumentException(
                            "restrictions." + rightName + " entry requires a string condition");
                }
                List<String> fields = new ArrayList<>();
                if (obj.has("fields") && !obj.get("fields").isJsonNull()) {
                    if (!obj.get("fields").isJsonArray()) {
                        throw new IllegalArgumentException(
                                "restrictions." + rightName + " entry fields must be an array of field names");
                    }
                    for (JsonElement fieldEl : obj.getAsJsonArray("fields")) {
                        if (fieldEl == null || !fieldEl.isJsonPrimitive() || !fieldEl.getAsJsonPrimitive().isString()) {
                            throw new IllegalArgumentException(
                                    "restrictions." + rightName + " entry fields must contain strings");
                        }
                        fields.add(fieldEl.getAsString());
                    }
                }
                rules.add(new RoleRightsEdit.RlsRule(condEl.getAsString(), fields));
            }
            result.put(rightName, rules);
        }
        return result;
    }

    static List<String> clearRestrictions(JsonObject args) {
        if (!args.has("clearRestrictions") || args.get("clearRestrictions").isJsonNull()) return null;
        if (!args.get("clearRestrictions").isJsonArray()) {
            throw new IllegalArgumentException("clearRestrictions must be an array of right names");
        }
        List<String> rights = new ArrayList<>();
        for (JsonElement item : args.getAsJsonArray("clearRestrictions")) {
            if (item == null || !item.isJsonPrimitive() || !item.getAsJsonPrimitive().isString()) {
                throw new IllegalArgumentException("clearRestrictions must contain string right names");
            }
            rights.add(item.getAsString());
        }
        return rights;
    }

    static Map<String, Object> restrictionTemplates(JsonObject args) {
        if (!args.has("restrictionTemplates") || args.get("restrictionTemplates").isJsonNull()) return null;
        if (!args.get("restrictionTemplates").isJsonObject()) {
            throw new IllegalArgumentException(
                    "restrictionTemplates must be an object mapping template names to condition strings or null");
        }
        Map<String, Object> result = new LinkedHashMap<>();
        for (Map.Entry<String, JsonElement> entry : args.getAsJsonObject("restrictionTemplates").entrySet()) {
            JsonElement value = entry.getValue();
            if (value == null || value.isJsonNull()) {
                result.put(entry.getKey(), null);
            } else if (value.isJsonPrimitive() && value.getAsJsonPrimitive().isString()) {
                result.put(entry.getKey(), value.getAsString());
            } else {
                throw new IllegalArgumentException("restrictionTemplates." + entry.getKey()
                        + " must be a string condition or null to remove");
            }
        }
        return result;
    }
}
