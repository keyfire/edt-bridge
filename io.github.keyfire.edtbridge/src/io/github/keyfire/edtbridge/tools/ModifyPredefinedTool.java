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
 * MCP tool: edt_modify_predefined - WRITE. Modifies a predefined item in place, addressed by
 * ownerFqn + itemPath (the slash path edt_predefined / edt_add_predefined return). Omitted
 * parameters keep their current values; the item's id UUID never changes. Fields EDT marks
 * non-editable (adopted/support-protected state) are refused with the field named. The CoCT value
 * type is editable too: it must be contained in the owner's characteristic type and cannot be
 * cleared. Dry-run by
 * default; apply=true writes and forces the owner's Predefined.xml export. Requires a configured
 * token; the caller must verify edt_support_status EDITABLE before apply.
 */
public final class ModifyPredefinedTool {

    private final PredefinedGateway gateway = new PredefinedGateway();

    public String name() {
        return "edt_modify_predefined";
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
        props.add("itemPath", strProp("Slash path of the item including its name, e.g. Группа/Подгруппа/Элемент, "
                + "as returned by edt_predefined / edt_add_predefined. Segments match case-insensitively."));
        props.add("newName", strProp("Optional new name (a valid 1C identifier); omit to keep the current one. "
                + "Checked against siblings only."));
        props.add("code", strProp("Optional new code; EDT normalizes it and checks tree-wide uniqueness "
                + "(the item's own code is not a conflict). Omit to keep the current one."));
        props.add("description", strProp("Optional new description; omit to keep the current one"));
        props.add("isFolder", boolProp("Optional folder flag change; omit to keep the current one. "
                + "true requires a folders-and-items hierarchy."));
        props.add("type", strProp("ChartOfCharacteristicTypes items only: the new characteristic value type, "
                + "e.g. Строка(10), Число(15,2), СправочникСсылка.Items; omit to keep the current one. Must be "
                + "contained in the owner's characteristic type (an empty owner type accepts any); cannot be "
                + "cleared; refused on folders and on items whose type EDT marks non-editable."));
        props.add("apply", boolProp("false (default) = dry-run: validate + return the plan, write nothing. "
                + "true = perform the write (set the fields in place and serialize Predefined.xml). Verify "
                + "edt_support_status EDITABLE first."));

        JsonArray req = new JsonArray();
        req.add("projectName");
        req.add("ownerFqn");
        req.add("itemPath");

        JsonObject schema = new JsonObject();
        schema.addProperty("type", "object");
        schema.add("properties", props);
        schema.add("required", req);

        JsonObject t = new JsonObject();
        t.addProperty("name", name());
        t.addProperty("description",
                "WRITE: modify a predefined item in place, addressed by ownerFqn + itemPath (slash path incl. "
                + "the item name, as returned by edt_predefined / edt_add_predefined). Omitted params keep "
                + "current values; the item id never changes. Fields EDT marks non-editable "
                + "(adopted/support-protected) are refused. type edits the ChartOfCharacteristicTypes value type "
                + "(contained in the owner's characteristic type, never cleared). Dry-run by default; apply=true writes and serializes "
                + "Predefined.xml. Requires a configured token; verify edt_support_status EDITABLE before any "
                + "apply. Add items with edt_add_predefined.");
        t.addProperty("descriptionRu",
                "ЗАПИСЬ: изменить предопределенный элемент на месте по ownerFqn + itemPath (путь через слэш "
                + "включая имя элемента, как возвращают edt_predefined / edt_add_predefined). Пропущенные "
                + "параметры сохраняют текущие значения; id элемента не меняется. Поля, недоступные для правки "
                + "по мнению EDT (принятые/защищенные поддержкой), отклоняются. type меняет тип значения элемента "
                + "ПланаВидовХарактеристик (входит в тип характеристики владельца, не очищается). По умолчанию пробный запуск; "
                + "apply=true записывает и сериализует Predefined.xml. Требуется настроенный токен; перед apply "
                + "проверить edt_support_status = EDITABLE. Добавление - edt_add_predefined.");
        t.add("inputSchema", schema);
        return t;
    }

    public JsonObject call(JsonObject args) {
        String project = getStr(args, "projectName");
        String ownerFqn = getStr(args, "ownerFqn");
        String itemPath = getStr(args, "itemPath");
        if (project == null || ownerFqn == null || itemPath == null) {
            return McpServer.toolError("projectName, ownerFqn and itemPath are required");
        }
        Boolean isFolder = args.has("isFolder") && !args.get("isFolder").isJsonNull()
                ? args.get("isFolder").getAsBoolean() : null;
        boolean apply = args.has("apply") && !args.get("apply").isJsonNull() && args.get("apply").getAsBoolean();
        try {
            PredefinedGateway.ModifyResult res = gateway.modifyPredefined(project, ownerFqn, itemPath,
                    getStr(args, "newName"), getStr(args, "code"), getStr(args, "description"), isFolder,
                    getStr(args, "type"), apply);
            JsonObject o = new JsonObject();
            o.addProperty("ok", res.ok);
            o.addProperty("applied", res.applied);
            o.addProperty("ownerFqn", res.ownerFqn);
            if (res.ownerType != null) {
                o.addProperty("ownerType", res.ownerType);
            }
            o.addProperty("itemPath", res.itemPath);
            if (res.nameAvailable != null) {
                o.addProperty("nameAvailable", res.nameAvailable.booleanValue());
            }
            if (res.codeAvailable != null) {
                o.addProperty("codeAvailable", res.codeAvailable.booleanValue());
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
            return McpServer.toolError("edt_modify_predefined failed: " + e.getMessage());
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
