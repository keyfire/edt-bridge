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
 * MCP tool: edt_add_predefined - WRITE. Adds a predefined item or folder to a catalog or chart.
 * Dry-run by default (apply=false): validates the planned item (identifier, sibling name,
 * tree-wide code, placement, CoCT type required for items and contained in the owner's
 * characteristic type) and returns the plan without writing. apply=true creates
 * the item (factory + UUID + BM attachment) and forces the owner's Predefined.xml export.
 * Requires a configured token (write tool, owner decision); the caller must verify
 * edt_support_status EDITABLE before apply.
 */
public final class AddPredefinedTool {

    private final PredefinedGateway gateway = new PredefinedGateway();

    public String name() {
        return "edt_add_predefined";
    }

    /** Write tool - the server gates this on a configured token. */
    public boolean isWrite() {
        return true;
    }

    public JsonObject descriptor() {
        JsonObject props = new JsonObject();
        props.add("projectName", strProp("EDT project name"));
        props.add("ownerFqn", strProp("Metadata owner FQN, e.g. Catalog.Items or "
                + "ChartOfCharacteristicTypes.Characteristics (Russian kind prefixes work too)"));
        props.add("name", strProp("New item name, a valid 1C identifier, e.g. Основной"));
        props.add("parent", strProp("Optional slash path of the parent folder(s), e.g. Группа/Подгруппа. "
                + "Omit for a top-level item. Hierarchical owners only."));
        props.add("code", strProp("Optional item code. EDT normalizes it (fixed-string padding, number "
                + "kind) and checks tree-wide uniqueness; omit to auto-generate a unique code."));
        props.add("description", strProp("Optional description (within the owner's description length)"));
        props.add("isFolder", boolProp("true = create a folder (hierarchical owners with folders-and-items "
                + "hierarchy only); false (default) = an item"));
        props.add("type", strProp("ChartOfCharacteristicTypes items only, required for items: the characteristic "
                + "value type, e.g. Строка(10), Число(15,2), СправочникСсылка.Items. Must be contained in the owner's "
                + "characteristic type (an empty owner type accepts any); refused on folders. Parsed by the shared "
                + "type grammar."));
        props.add("apply", boolProp("false (default) = dry-run: validate + return the plan, write nothing. "
                + "true = perform the write (create the item and serialize Predefined.xml). Verify "
                + "edt_support_status EDITABLE first."));

        JsonArray req = new JsonArray();
        req.add("projectName");
        req.add("ownerFqn");
        req.add("name");

        JsonObject schema = new JsonObject();
        schema.addProperty("type", "object");
        schema.add("properties", props);
        schema.add("required", req);

        JsonObject t = new JsonObject();
        t.addProperty("name", name());
        t.addProperty("description",
                "WRITE: add a predefined item or folder to a Catalog, ChartOfCharacteristicTypes, "
                + "ChartOfAccounts or ChartOfCalculationTypes. parent is a slash path of folders; code is "
                + "normalized and uniqueness-checked by EDT; type is required for ChartOfCharacteristicTypes items "
                + "and must be contained in the owner's characteristic type (an empty owner type accepts any); "
                + "folders take no type. Dry-run by default (apply=false): validate + plan, write nothing. apply=true creates "
                + "the item (UUID id) and serializes Predefined.xml. Requires a configured token; caller must "
                + "verify edt_support_status EDITABLE before any apply. Read the tree with edt_predefined; "
                + "change an item with edt_modify_predefined.");
        t.addProperty("descriptionRu",
                "ЗАПИСЬ: добавить предопределенный элемент или группу в Справочник, ПланВидовХарактеристик, "
                + "ПланСчетов или ПланВидовРасчета. parent - путь групп через слэш; код нормализуется и "
                + "проверяется на уникальность средствами EDT; type обязателен для элементов ПланаВидовХарактеристик "
                + "и должен входить в тип характеристики владельца (пустой тип владельца допускает любой); группам "
                + "тип не задается. "
                + "По умолчанию пробный запуск (apply=false): проверка + план, без записи. apply=true создает "
                + "элемент (UUID id) и сериализует Predefined.xml. Требуется настроенный токен; перед apply "
                + "вызывающий обязан проверить edt_support_status = EDITABLE. Чтение дерева - edt_predefined; "
                + "изменение элемента - edt_modify_predefined.");
        t.add("inputSchema", schema);
        return t;
    }

    public JsonObject call(JsonObject args) {
        String project = getStr(args, "projectName");
        String ownerFqn = getStr(args, "ownerFqn");
        String name = getStr(args, "name");
        if (project == null || ownerFqn == null || name == null) {
            return McpServer.toolError("projectName, ownerFqn and name are required");
        }
        Boolean isFolder = args.has("isFolder") && !args.get("isFolder").isJsonNull()
                ? args.get("isFolder").getAsBoolean() : null;
        boolean apply = args.has("apply") && !args.get("apply").isJsonNull() && args.get("apply").getAsBoolean();
        try {
            PredefinedGateway.AddResult res = gateway.addPredefined(project, ownerFqn, name,
                    getStr(args, "parent"), getStr(args, "code"), getStr(args, "description"),
                    isFolder, getStr(args, "type"), apply);
            JsonObject o = new JsonObject();
            o.addProperty("ok", res.ok);
            o.addProperty("applied", res.applied);
            o.addProperty("ownerFqn", res.ownerFqn);
            if (res.ownerType != null) {
                o.addProperty("ownerType", res.ownerType);
            }
            o.addProperty("name", res.name);
            if (res.parent != null) {
                o.addProperty("parent", res.parent);
            }
            if (res.itemPath != null) {
                o.addProperty("itemPath", res.itemPath);
            }
            if (res.nameAvailable != null) {
                o.addProperty("nameAvailable", res.nameAvailable.booleanValue());
            }
            if (res.codeAvailable != null) {
                o.addProperty("codeAvailable", res.codeAvailable.booleanValue());
            }
            if (!res.conflictingPaths.isEmpty()) {
                JsonArray conflicts = new JsonArray();
                res.conflictingPaths.forEach(conflicts::add);
                o.add("conflictingPaths", conflicts);
            }
            o.add("properties", new GsonBuilder().create().toJsonTree(res.properties));
            if (res.plan != null) {
                o.addProperty("plan", res.plan);
            }
            if (res.message != null) {
                o.addProperty("message", res.message);
            }
            return McpServer.textResult(new GsonBuilder().setPrettyPrinting().create().toJson(o));
        } catch (Exception e) {
            return McpServer.toolError("edt_add_predefined failed: " + e.getMessage());
        }
    }

    private static JsonObject strProp(String desc) {
        JsonObject o = new JsonObject();
        o.addProperty("type", "string");
        o.addProperty("description", desc);
        return o;
    }

    private static JsonObject boolProp(String desc) {
        JsonObject o = new JsonObject();
        o.addProperty("type", "boolean");
        o.addProperty("description", desc);
        return o;
    }

    private static String getStr(JsonObject a, String k) {
        return (a.has(k) && !a.get(k).isJsonNull()) ? a.get(k).getAsString() : null;
    }
}
