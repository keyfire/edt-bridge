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

import io.github.keyfire.edtbridge.edt.FormGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

/**
 * MCP tool: edt_form_render - build the client view model directly from EDT's BM form model
 * (engine "model") so the edt-bridge-mcp wrapper renders the managed form to PNG in the look of
 * the 1C client (engine "client", default), in TAXI (8.3) or VERSION8_5 and LIGHT/DARK theme.
 */
public final class FormRenderTool {

    private final FormGateway gateway = new FormGateway();

    public String name() {
        return "edt_form_render";
    }

    public JsonObject descriptor() {
        JsonObject props = new JsonObject();
        props.add("projectName", strProp("EDT project name"));
        props.add("formFqn", strProp("Form FQN, e.g. CommonForm.МояФорма, "
                + "Catalog.Контрагенты.Form.ФормаЭлемента"));
        props.add("fqn", strProp("The old name of formFqn. Still accepted, so calls written before the "
                + "form tools agreed on one name keep working; write formFqn in new ones."));
        props.add("variant", strProp("Interface variant: TAXI (8.3) or VERSION8_5 (default VERSION8_5)"));
        props.add("theme", strProp("Theme: LIGHT (default) or DARK"));
        props.add("outPath", strProp("Absolute PNG output path (used by the edt-bridge-mcp wrapper)"));
        props.add("engine", strProp("client (default): drawn by the edt-bridge-mcp wrapper in the look of the 1C "
                + "client. model: return the client view model JSON built directly from the BM form model without "
                + "SWT or a display server."));

        JsonArray req = new JsonArray();
        req.add("projectName");
        req.add("formFqn");

        JsonObject schema = new JsonObject();
        schema.addProperty("type", "object");
        schema.add("properties", props);
        schema.add("required", req);

        JsonObject t = new JsonObject();
        t.addProperty("name", name());
        t.addProperty("description",
                "Render a managed form in the look of the 1C client (TAXI 8.3 / VERSION8_5, LIGHT/DARK). "
                + "engine \"client\" (default) is drawn by the edt-bridge-mcp wrapper from the direct BM client "
                + "view model; engine \"model\" returns the raw client view model JSON directly from the bridge "
                + "without SWT or a display server.");
        t.addProperty("descriptionRu",
                "Отрендерить управляемую форму в оформлении клиента 1С (Такси 8.3 / Версия 8.5, светлая/темная "
                + "тема). Режим engine \"client\" (по умолчанию) рисуется обвязкой edt-bridge-mcp по прямой модели "
                + "формы; режим engine \"model\" возвращает саму JSON-модель напрямую из моста без SWT и дисплея.");
        t.add("inputSchema", schema);
        return t;
    }

    public JsonObject call(JsonObject args) {
        String project = getStr(args, "projectName");
        String fqn = ToolJson.formFqn(args);
        if (project == null || fqn == null) {
            return McpServer.toolError("projectName and formFqn are required");
        }
        String variant = getStr(args, "variant");
        String theme = getStr(args, "theme");
        String engine = getStr(args, "engine");
        if (engine == null || engine.isBlank() || "client".equalsIgnoreCase(engine)) {
            return McpServer.toolError("edt_form_render with engine \"client\" (the default) is drawn by the "
                    + "edt-bridge-mcp wrapper: call the tool through it (MCP or edt-bridge-mcp call), or pass "
                    + "engine \"model\" to fetch the raw client view model JSON");
        }
        if ("edt".equalsIgnoreCase(engine)) {
            return McpServer.toolError("edt_form_render engine \"edt\" (legacy EDT offscreen SWT renderer) has been "
                    + "removed; use engine \"client\" (the default in edt-bridge-mcp) or edt_test_form for live "
                    + "client screenshots");
        }
        if (!"model".equalsIgnoreCase(engine)) {
            return McpServer.toolError("unsupported engine \"" + engine
                    + "\": use \"client\" through edt-bridge-mcp, or \"model\" directly");
        }
        try {
            FormGateway.RenderResult res = gateway.buildClientModel(project, fqn, variant, theme);
            JsonObject o = new JsonObject();
            o.addProperty("ok", res.ok);
            o.addProperty("formFqn", res.fqn);
            o.addProperty("fqn", res.fqn);  // the old key, kept while callers move to formFqn
            if (res.ok) {
                if (res.variant != null) {
                    o.addProperty("variant", res.variant);
                }
                if (res.theme != null) {
                    o.addProperty("theme", res.theme);
                }
            } else {
                o.addProperty("message", res.message);
            }
            var gson = new GsonBuilder().setPrettyPrinting().create();
            if (res.layModel != null) {
                o.add("layModel", res.layModel);
            }
            if (res.diagnostics != null) {
                o.add("diagnostics", gson.toJsonTree(res.diagnostics));
            }
            return McpServer.textResult(gson.toJson(o));
        } catch (Exception e) {
            return McpServer.toolError("edt_form_render failed: " + e.getMessage());
        }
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
