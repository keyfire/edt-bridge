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
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

/**
 * Small JSON helpers shared by the form-member tools: schema property builders, argument readers and
 * the common rendering of a {@link FormWriteGateway.FormMemberResult}. Kept package-private so it
 * stays an implementation detail of this package.
 */
final class ToolJson {

    private ToolJson() {
    }

    static JsonObject strProp(String desc) {
        return prop("string", desc);
    }

    static JsonObject boolProp(String desc) {
        return prop("boolean", desc);
    }

    static JsonObject intProp(String desc) {
        return prop("integer", desc);
    }

    static JsonObject strArrayProp(String desc) {
        JsonObject o = prop("array", desc);
        JsonObject items = new JsonObject();
        items.addProperty("type", "string");
        o.add("items", items);
        return o;
    }

    static JsonArray strArray(java.util.List<String> items) {
        JsonArray arr = new JsonArray();
        if (items != null) {
            items.forEach(arr::add);
        }
        return arr;
    }

    private static JsonObject prop(String type, String desc) {
        JsonObject o = new JsonObject();
        o.addProperty("type", type);
        o.addProperty("description", desc);
        return o;
    }

    static String getStr(JsonObject a, String k) {
        return (a.has(k) && !a.get(k).isJsonNull()) ? a.get(k).getAsString() : null;
    }

    static java.util.Map<String, String> stringPatch(JsonObject args, String... names) {
        var values = new java.util.LinkedHashMap<String, String>();
        for (String name : names) {
            var value = args.get(name);
            if (value == null || value.isJsonNull()) continue;
            if (!value.isJsonPrimitive() || !value.getAsJsonPrimitive().isString()) {
                throw new IllegalArgumentException(name + " must be a string");
            }
            values.put(name, value.getAsString());
        }
        return values;
    }

    static boolean getBool(JsonObject a, String k) {
        return getBool(a, k, false);
    }

    static boolean getBool(JsonObject a, String k, boolean def) {
        if (a.has(k) && !a.get(k).isJsonNull()) {
            try {
                return a.get(k).getAsBoolean();
            } catch (RuntimeException ignored) {
                // keep default
            }
        }
        return def;
    }

    static int getInt(JsonObject a, String k, int def) {
        if (a.has(k) && !a.get(k).isJsonNull()) {
            try {
                return a.get(k).getAsInt();
            } catch (RuntimeException ignored) {
                // keep default
            }
        }
        return def;
    }

    /** Tri-state read: {@code null} when the caller did not mention the flag at all. */
    static Boolean getBoolOrNull(JsonObject a, String k) {
        return (a.has(k) && !a.get(k).isJsonNull()) ? Boolean.valueOf(a.get(k).getAsBoolean()) : null;
    }

    /** Assemble the standard tool descriptor around a property set. */
    static JsonObject descriptor(String name, String description, String descriptionRu,
            JsonObject props, String... required) {
        JsonArray req = new JsonArray();
        for (String r : required) {
            req.add(r);
        }
        JsonObject schema = new JsonObject();
        schema.addProperty("type", "object");
        schema.add("properties", props);
        schema.add("required", req);

        JsonObject t = new JsonObject();
        t.addProperty("name", name);
        t.addProperty("description", description);
        t.addProperty("descriptionRu", descriptionRu);
        t.add("inputSchema", schema);
        return t;
    }

    /**
     * The form a call is about, under either name.
     *
     * <p>The tools that WRITE a form have always called it {@code formFqn}, while the two that READ
     * one called it {@code fqn} - and since an argument outside the schema now refuses the call, the
     * difference stopped being cosmetic. The family says {@code formFqn}; the old name is still read
     * here so calls written before the change keep working.
     */
    static String formFqn(JsonObject args) {
        String named = getStr(args, "formFqn");
        return named != null ? named : getStr(args, "fqn");
    }

    /** The properties every form-member tool takes. */
    static JsonObject formMemberProps() {
        JsonObject props = new JsonObject();
        props.add("projectName", strProp("EDT project name"));
        props.add("formFqn", strProp("Form FQN with English type prefixes, e.g. "
                + "Catalog.Контрагенты.Form.ФормаЭлемента, DataProcessor.X.Form.Форма, CommonForm.Y"));
        return props;
    }

    /** Render a form-item outcome as the tool's JSON result. */
    static String renderItem(FormWriteGateway.FormItemResult res) {
        JsonObject o = new JsonObject();
        o.addProperty("ok", res.ok);
        o.addProperty("applied", res.applied);
        if (res.structural) o.addProperty("structural", true);
        o.addProperty("formFqn", res.formFqn);
        if (res.kind != null && !res.kind.isBlank()) {
            o.addProperty("kind", res.kind);
        }
        o.addProperty("name", res.name);
        if (res.parent != null) {
            o.addProperty("parent", res.parent);
        }
        if (res.dataPath != null) {
            o.addProperty("dataPath", res.dataPath);
        }
        if (res.command != null) {
            o.addProperty("command", res.command);
        }
        if (res.id != null) {
            o.addProperty("id", res.id.intValue());
        }
        o.addProperty("formFound", res.formFound);
        if (res.parentFound != null) {
            o.addProperty("parentFound", res.parentFound.booleanValue());
        }
        if (res.nameAvailable != null) {
            o.addProperty("nameAvailable", res.nameAvailable.booleanValue());
        }
        if (res.present != null) {
            o.addProperty("present", res.present.booleanValue());
        }
        if (!res.createdColumns.isEmpty()) {
            JsonArray arr = new JsonArray();
            res.createdColumns.forEach(arr::add);
            o.add("nestedItems", arr);
        }
        if (!res.renamedChildren.isEmpty()) {
            JsonArray arr = new JsonArray();
            res.renamedChildren.forEach(arr::add);
            o.add("renamedChildren", arr);
        }
        if (!res.items.isEmpty()) {
            JsonArray arr = new JsonArray();
            res.items.forEach(arr::add);
            o.add("items", arr);
        }
        if (res.plan != null) {
            o.addProperty("plan", res.plan);
        }
        if (res.warning != null) {
            o.addProperty("warning", res.warning);
        }
        if (res.hint != null) {
            o.addProperty("hint", res.hint);
        }
        if (res.message != null) {
            o.addProperty("message", res.message);
        }
        o.add("properties", new GsonBuilder().create().toJsonTree(res.properties));
        return new GsonBuilder().setPrettyPrinting().create().toJson(o);
    }

    /** Render the outcome of registering a form event handler. */
    static String render(FormWriteGateway.FormHandlerResult res) {
        JsonObject o = new JsonObject();
        o.addProperty("ok", res.ok);
        o.addProperty("applied", res.applied);
        o.addProperty("formFqn", res.formFqn);
        o.addProperty("owner", res.owner == null ? "form" : res.owner);
        o.addProperty("event", res.event);
        if (res.eventRu != null) {
            o.addProperty("eventRu", res.eventRu);
        }
        if (res.handler != null) {
            o.addProperty("handler", res.handler);
        }
        if (res.callType != null) {
            o.addProperty("callType", res.callType);
        }
        if (res.baseHandler != null) {
            o.addProperty("baseHandler", res.baseHandler);
        }
        if (res.signature != null) {
            o.addProperty("signature", res.signature);
        }
        if (res.directive != null) {
            o.addProperty("directive", res.directive);
        }
        if (res.modulePath != null) {
            o.addProperty("modulePath", res.modulePath);
        }
        o.addProperty("formFound", res.formFound);
        o.addProperty("ownerFound", res.ownerFound);
        if (res.eventKnown != null) {
            o.addProperty("eventKnown", res.eventKnown.booleanValue());
        }
        if (res.eventFree != null) {
            o.addProperty("eventFree", res.eventFree.booleanValue());
        }
        if (res.present != null) {
            o.addProperty("present", res.present.booleanValue());
        }
        if (res.existingHandler != null) {
            o.addProperty("existingHandler", res.existingHandler);
        }
        if (!res.candidates.isEmpty()) {
            JsonArray arr = new JsonArray();
            for (var c : res.candidates) {
                JsonObject co = new JsonObject();
                co.addProperty("name", c.name());
                if (c.callType() != null) {
                    co.addProperty("callType", c.callType());
                }
                arr.add(co);
            }
            o.add("candidates", arr);
        }
        // The allowed events help only the caller who named an event the target does not have; a
        // form allows some 35 of them, and repeating the list on every accepted call costs context.
        if (Boolean.FALSE.equals(res.eventKnown)) {
            JsonArray arr = new JsonArray();
            res.events.forEach(arr::add);
            o.add("allowedEvents", arr);
        } else if (!res.events.isEmpty()) {
            o.addProperty("allowedEventCount", res.events.size());
        }
        if (!res.items.isEmpty()) {
            JsonArray arr = new JsonArray();
            res.items.forEach(arr::add);
            o.add("items", arr);
        }
        if (res.plan != null) {
            o.addProperty("plan", res.plan);
        }
        if (res.warning != null) {
            o.addProperty("warning", res.warning);
        }
        if (res.message != null) {
            o.addProperty("message", res.message);
        }
        return new GsonBuilder().setPrettyPrinting().create().toJson(o);
    }

    /** Render a form-member outcome as the tool's JSON result. */
    static String render(FormWriteGateway.FormMemberResult res) {
        JsonObject o = new JsonObject();
        o.addProperty("ok", res.ok);
        o.addProperty("applied", res.applied);
        o.addProperty("formFqn", res.formFqn);
        o.addProperty("member", res.member);
        o.addProperty("name", res.name);
        if (res.columnOf != null && !res.columnOf.isBlank()) {
            o.addProperty("columnOf", res.columnOf);
        }
        if (res.type != null) {
            o.addProperty("type", res.type);
        }
        if (res.id != null) {
            o.addProperty("id", res.id.intValue());
        }
        if (res.handler != null) {
            o.addProperty("handler", res.handler);
        }
        if (res.modulePath != null) {
            o.addProperty("modulePath", res.modulePath);
        }
        if (res.properties != null && !res.properties.isEmpty()) {
            o.add("properties", new GsonBuilder().create().toJsonTree(res.properties));
        }
        o.addProperty("formFound", res.formFound);
        o.addProperty("nameValid", res.nameValid);
        if (res.nameAvailable != null) {
            o.addProperty("nameAvailable", res.nameAvailable.booleanValue());
        }
        if (res.present != null) {
            o.addProperty("present", res.present.booleanValue());
        }
        if (!res.members.isEmpty()) {
            JsonArray arr = new JsonArray();
            res.members.forEach(arr::add);
            String key = switch (res.member) {
                case "attribute" -> "attributes";
                case "parameter" -> "parameters";
                default -> "commands";
            };
            o.add(key, arr);
        }
        if (!res.boundItems.isEmpty()) {
            JsonArray arr = new JsonArray();
            res.boundItems.forEach(arr::add);
            o.add("boundItems", arr);
        }
        if (res.plan != null) {
            o.addProperty("plan", res.plan);
        }
        if (res.warning != null) {
            o.addProperty("warning", res.warning);
        }
        if (res.hint != null) {
            o.addProperty("hint", res.hint);
        }
        if (res.message != null) {
            o.addProperty("message", res.message);
        }
        return new GsonBuilder().setPrettyPrinting().create().toJson(o);
    }
}
