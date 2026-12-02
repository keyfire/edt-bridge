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

import io.github.keyfire.edtbridge.edt.PredefinedGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

/**
 * MCP tool: edt_predefined - read the predefined item tree of a metadata object
 * (Catalog, ChartOfCharacteristicTypes, ChartOfAccounts, ChartOfCalculationTypes).
 */
public final class PredefinedTool {

    private static final int DEFAULT_LIMIT = 200;

    private final PredefinedGateway gateway = new PredefinedGateway();

    public String name() {
        return "edt_predefined";
    }

    public JsonObject descriptor() {
        JsonObject props = new JsonObject();
        props.add("projectName", strProp("EDT project name"));
        props.add("ownerFqn", strProp("Metadata owner FQN, e.g. Catalog.Items or "
                + "ChartOfCharacteristicTypes.Characteristics (Russian kind prefixes work too)"));
        JsonObject limit = new JsonObject();
        limit.addProperty("type", "integer");
        limit.addProperty("description", "Max item nodes returned (default " + DEFAULT_LIMIT
                + "; <= 0 = no cap). total/truncated report what was left out.");
        props.add("limit", limit);

        JsonArray req = new JsonArray();
        req.add("projectName");
        req.add("ownerFqn");

        JsonObject schema = new JsonObject();
        schema.addProperty("type", "object");
        schema.add("properties", props);
        schema.add("required", req);

        JsonObject t = new JsonObject();
        t.addProperty("name", name());
        t.addProperty("description",
                "Read the predefined items of a metadata object - Catalog, ChartOfCharacteristicTypes, "
                + "ChartOfAccounts, ChartOfCalculationTypes - as a tree: slash path, name, id (UUID), code, "
                + "description, isFolder and, for ChartOfCharacteristicTypes items, the value type (absent when "
                + "unset). A ChartOfCharacteristicTypes owner also returns characteristicType, its own value type. "
                + "total counts all nodes; truncated marks a capped output. "
                + "Add items with edt_add_predefined; change them with edt_modify_predefined.");
        t.addProperty("descriptionRu",
                "Прочитать предопределенные элементы объекта метаданных - Справочник, "
                + "ПланВидовХарактеристик, ПланСчетов, ПланВидовРасчета - деревом: путь через слэш, имя, "
                + "id (UUID), код, описание, isFolder и, для элементов ПланаВидовХарактеристик, тип значения "
                + "(отсутствует, если не задан). Владелец-ПланВидовХарактеристик также возвращает "
                + "characteristicType - свой тип значения. total считает все узлы; truncated отмечает обрезанный "
                + "вывод. Добавление - edt_add_predefined; изменение - edt_modify_predefined.");
        t.add("inputSchema", schema);
        return t;
    }

    public JsonObject call(JsonObject args) {
        String project = getStr(args, "projectName");
        String ownerFqn = getStr(args, "ownerFqn");
        if (project == null || ownerFqn == null) {
            return McpServer.toolError("projectName and ownerFqn are required");
        }
        int limit = DEFAULT_LIMIT;
        if (args.has("limit") && !args.get("limit").isJsonNull()) {
            try {
                limit = args.get("limit").getAsInt();
            } catch (RuntimeException ignored) {
                // keep default
            }
        }
        try {
            PredefinedGateway.PredefinedResult res = gateway.getPredefined(project, ownerFqn, limit);
            JsonObject o = new JsonObject();
            o.addProperty("ok", res.ok);
            o.addProperty("ownerFqn", res.ownerFqn);
            if (res.ownerType != null) {
                o.addProperty("ownerType", res.ownerType);
            }
            if (res.characteristicType != null) {
                o.addProperty("characteristicType", res.characteristicType);
            }
            o.addProperty("total", res.total);
            o.addProperty("truncated", res.truncated);
            JsonArray items = new JsonArray();
            for (PredefinedGateway.ItemNode node : res.items) {
                if (node.path.indexOf('/') < 0) {
                    items.add(node(node));
                }
            }
            o.add("items", items);
            if (res.message != null) {
                o.addProperty("message", res.message);
            }
            return McpServer.textResult(new GsonBuilder().setPrettyPrinting().create().toJson(o));
        } catch (Exception e) {
            return McpServer.toolError("edt_predefined failed: " + e.getMessage());
        }
    }

    private static JsonObject node(PredefinedGateway.ItemNode n) {
        JsonObject o = new JsonObject();
        o.addProperty("path", n.path);
        o.addProperty("name", n.name);
        if (n.id != null) {
            o.addProperty("id", n.id);
        }
        if (n.code != null) {
            o.addProperty("code", n.code);
        }
        if (n.description != null) {
            o.addProperty("description", n.description);
        }
        if (n.type != null) {
            o.addProperty("type", n.type);
        }
        o.addProperty("isFolder", n.isFolder);
        if (!n.children.isEmpty()) {
            JsonArray children = new JsonArray();
            for (PredefinedGateway.ItemNode child : n.children) {
                children.add(node(child));
            }
            o.add("children", children);
        }
        return o;
    }

    private static JsonObject strProp(String desc) {
        JsonObject o = new JsonObject();
        o.addProperty("type", "string");
        o.addProperty("description", desc);
        return o;
    }

    private static String getStr(JsonObject a, String k) {
        return (a.has(k) && !a.get(k).isJsonNull()) ? a.get(k).getAsString() : null;
    }
}
