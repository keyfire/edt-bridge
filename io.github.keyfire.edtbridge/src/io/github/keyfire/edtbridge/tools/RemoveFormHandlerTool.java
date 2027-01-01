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
import io.github.keyfire.edtbridge.mcp.McpServer;
import com.google.gson.JsonObject;

/**
 * MCP tool: edt_remove_form_handler - WRITE (Phase 2), DESTRUCTIVE. Removes an event handler entry
 * from {@code Form.form} without deleting the BSL procedure from the form module.
 */
public final class RemoveFormHandlerTool implements McpTool {

    private final FormWriteGateway gateway = new FormWriteGateway();

    public String name() {
        return "edt_remove_form_handler";
    }

    /** Write tool - the server gates this on a configured token. */
    public boolean isWrite() {
        return true;
    }

    public JsonObject descriptor() {
        JsonObject props = ToolJson.formMemberProps();
        props.add("event", ToolJson.strProp("Event whose handler binding to remove, by either name: "
                + "OnCreateAtServer or ПриСозданииНаСервере."));
        props.add("itemName", ToolJson.strProp("Form item the event belongs to (a field's "
                + "ПриИзменении). Optional - omitted, targets the form itself."));
        props.add("handler", ToolJson.strProp("Handler procedure name to disambiguate when several "
                + "extending handlers share the same event. Optional, case-insensitive."));
        props.add("callType", ToolJson.strProp("Extension call type to disambiguate when several "
                + "extending handlers share the same event: Before, After, Instead (Override) or "
                + "ChangeAndValidate, plus Russian aliases Перед, После, Вместо, ИзменениеИКонтроль. "
                + "Optional."));
        props.add("removeMethod", ToolJson.boolProp("Optional (default false): when apply=true, also delete the "
                + "handler procedure from the form module if no other event or command in the form references it."));
        props.add("force", ToolJson.boolProp("Required for apply: removing an event handler binding "
                + "stops the platform from invoking the procedure on that event."));
        props.add("apply", ToolJson.boolProp("false (default) = dry-run: locate the matching handler "
                + "entry and return the plan, remove nothing. true = remove the entry and serialize "
                + "Form.form (force must also be true)."));
        return ToolJson.descriptor(name(),
                "WRITE (Phase 2), DESTRUCTIVE: remove an event handler entry from a managed form or "
                + "one of its items in Form.form. The handler procedure in the form module is left "
                + "untouched; delete it separately with edt_delete_method if it is no longer needed. "
                + "When several extending handlers share the same event (for example Before and "
                + "After in a configuration extension), the call refuses with the candidate list "
                + "unless handler or callType selects a single one. Dry-run by default; force=true "
                + "required to apply; requires a configured token.",
                "ЗАПИСЬ (Phase 2), ДЕСТРУКТИВНО: удалить запись обработчика события управляемой "
                + "формы или ее элемента из Form.form. Процедура-обработчик в модуле формы не "
                + "трогается; если она больше не нужна, удалите ее отдельно через edt_delete_method. "
                + "Если на одном событии зарегистрировано несколько расширяющих обработчиков "
                + "(например, Before и After в расширении), вызов отказывает со списком кандидатов, "
                + "пока параметр handler или callType не выберет ровно один. По умолчанию dry-run; "
                + "для применения нужен force=true и токен.",
                props, "projectName", "formFqn", "event");
    }

    public JsonObject call(JsonObject args) {
        String project = ToolJson.getStr(args, "projectName");
        String formFqn = ToolJson.getStr(args, "formFqn");
        String event = ToolJson.getStr(args, "event");
        if (project == null || formFqn == null || event == null) {
            return McpServer.toolError("projectName, formFqn and event are required");
        }
        try {
            return McpServer.textResult(ToolJson.render(gateway.removeFormHandler(project, formFqn,
                    ToolJson.getStr(args, "itemName"), event, ToolJson.getStr(args, "handler"),
                    ToolJson.getStr(args, "callType"), ToolJson.getBool(args, "force"),
                    ToolJson.getBool(args, "apply"), ToolJson.getBool(args, "removeMethod"))));
        } catch (Exception e) {
            return McpServer.toolError("edt_remove_form_handler failed: " + e.getMessage());
        }
    }
}
