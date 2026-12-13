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

/** Typed optional metadata field settings. */
final class MetadataFieldToolOptions {
    private static final List<String> STRINGS = List.of(
            "use", "indexing", "fullTextSearch", "fillChecking", "format", "editFormat", "createOnInput");
    private static final List<String> BOOLS = List.of("multiLine", "denyIncompleteValues");
    private static final List<String> ARRAYS = List.of("choiceParameters", "choiceParameterLinks");
    private MetadataFieldToolOptions() { }
    static void properties(JsonObject props) {
        JsonObject use = ToolJson.strProp("Hierarchical field use: ForFolder, ForItem or ForFolderAndItem. Optional; rejected on other fields.");
        JsonArray values = new JsonArray(); values.add("ForFolder"); values.add("ForItem"); values.add("ForFolderAndItem");
        use.add("enum", values); props.add("use", use);
        props.add("multiLine", ToolJson.boolProp("Allow multiline field input. Optional; the metadata field must support this property."));
        props.add("indexing", ToolJson.strProp("Indexing mode for fields that support it. See edt_property_reference."));
        JsonObject fts = ToolJson.strProp("Full-text search usage: Use or DontUse. Optional; rejected on fields that lack it.");
        JsonArray ftsValues = new JsonArray(); ftsValues.add("Use"); ftsValues.add("DontUse");
        fts.add("enum", ftsValues); props.add("fullTextSearch", fts);
        props.add("fillChecking", fillChecking("Fill checking mode: DontCheck or ShowError. Optional."));
        props.add("denyIncompleteValues", ToolJson.boolProp("Deny incomplete values (register dimensions only). Optional."));
        props.add("format", ToolJson.strProp("Russian display format. An empty string removes the format for Russian."));
        props.add("editFormat", ToolJson.strProp("Russian edit format. An empty string removes the edit format for Russian."));
        props.add("createOnInput", ToolJson.strProp("Create on input mode for fields that support it. See edt_property_reference."));
        JsonObject choiceParams = new JsonObject();
        choiceParams.addProperty("type", "array");
        choiceParams.addProperty("description", "Choice parameters: array of {name, value, valueType?}. "
                + "Values can be boolean, number, string, enum/predefined reference (e.g. Enum.Status.EnumValue.Open) "
                + "or an array of values. Replaces the list; empty array clears it.");
        props.add("choiceParameters", choiceParams);
        JsonObject choiceLinks = new JsonObject();
        choiceLinks.addProperty("type", "array");
        choiceLinks.addProperty("description", "Choice parameter links: array of {name, dataPath, valueChange?}. "
                + "dataPath names a field of the owner (or parent for tabular sections); valueChange is Clear (default) or DontChange. "
                + "Replaces the list; empty array clears it.");
        props.add("choiceParameterLinks", choiceLinks);
    }

    /** The fill checking property: the platform's two values, DontCheck and ShowError. */
    static JsonObject fillChecking(String description) {
        JsonObject property = ToolJson.strProp(description);
        JsonArray values = new JsonArray(); values.add("DontCheck"); values.add("ShowError");
        property.add("enum", values);
        return property;
    }
    static Map<String, Object> values(JsonObject args) {
        Map<String, Object> result = new LinkedHashMap<>();
        for (String key : STRINGS) {
            if (!args.has(key) || args.get(key).isJsonNull()) continue;
            var value = args.get(key);
            if (!value.isJsonPrimitive() || !value.getAsJsonPrimitive().isString()) {
                throw new IllegalArgumentException(key + " must be a string");
            }
            result.put(key, value.getAsString());
        }
        for (String key : BOOLS) {
            if (!args.has(key) || args.get(key).isJsonNull()) continue;
            var value = args.get(key);
            if (!value.isJsonPrimitive() || !value.getAsJsonPrimitive().isBoolean()) {
                throw new IllegalArgumentException(key + " must be boolean");
            }
            result.put(key, value.getAsBoolean());
        }
        for (String key : ARRAYS) {
            if (!args.has(key) || args.get(key).isJsonNull()) continue;
            var value = args.get(key);
            if (!value.isJsonArray()) {
                throw new IllegalArgumentException(key + " must be an array");
            }
            result.put(key, decodeJson(value));
        }
        return result;
    }

    static Object decodeJson(JsonElement element) {
        if (element == null || element.isJsonNull()) return null;
        if (element.isJsonPrimitive()) {
            var p = element.getAsJsonPrimitive();
            if (p.isBoolean()) return p.getAsBoolean();
            if (p.isString()) return p.getAsString();
            if (p.isNumber()) return p.getAsBigDecimal();
        }
        if (element.isJsonArray()) {
            List<Object> list = new ArrayList<>();
            for (JsonElement item : element.getAsJsonArray()) list.add(decodeJson(item));
            return list;
        }
        if (element.isJsonObject()) {
            Map<String, Object> map = new LinkedHashMap<>();
            for (var entry : element.getAsJsonObject().entrySet()) {
                map.put(entry.getKey(), decodeJson(entry.getValue()));
            }
            return map;
        }
        throw new IllegalArgumentException("Unsupported JSON value");
    }
}
