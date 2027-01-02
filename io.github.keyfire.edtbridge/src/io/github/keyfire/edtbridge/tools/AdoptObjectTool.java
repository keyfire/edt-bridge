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

import io.github.keyfire.edtbridge.edt.MetadataWriteGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;

/**
 * MCP tool: edt_adopt_object - WRITE (Phase 2). Adopts ("заимствует") an object of the base
 * configuration into an extension project through EDT's own {@code IModelObjectAdopter} - the step
 * that must happen before an extension can intercept anything on that object.
 */
public final class AdoptObjectTool implements McpTool {

    private final MetadataWriteGateway gateway = new MetadataWriteGateway();

    public String name() {
        return "edt_adopt_object";
    }

    /** Write tool - the server gates this on a configured token. */
    public boolean isWrite() {
        return true;
    }

    public JsonObject descriptor() {
        JsonObject props = new JsonObject();
        props.add("projectName", ToolJson.strProp("The EXTENSION project to adopt into"));
        props.add("fqn", ToolJson.strProp("Object of the BASE configuration to adopt, with an English "
                + "type prefix, e.g. Catalog.Контрагенты, CommonModule.ОбщегоНазначения, "
                + "HTTPService.Api, Document.Заказ, Language.English, or a member of one by kind and name: "
                + "Document.Заказ.Form.ФормаДокумента (the form comes with its form model, so its module "
                + "can intercept handlers), Document.Заказ.Attribute.ДатаОтгрузки, "
                + "Document.Заказ.TabularSection.Товары. Do NOT pass standard attributes (Date/Дата, "
                + "Number/Номер, Description/Наименование, Code/Код, Posted/Проведен, "
                + "DeletionMark/ПометкаУдаления, IsFolder/ЭтоГруппа, Parent/Родитель, Owner/Владелец, "
                + "Ref/Ссылка) - they are inherited automatically with the parent object."));
        props.add("extendModule", ToolJson.boolProp("true sets the adopted object's module extension control "
                + "to Extended and creates an empty extension module file when absent. Works ONLY for top-level "
                + "metadata objects (CommonModule, HTTPService, WebService, Catalog, Document, registers, "
                + "DataProcessor, Report, Constant, ExchangePlan, BusinessProcess, Task, charts, Enum, "
                + "DocumentJournal and CommonCommand). NOT allowed for nested forms (*.Form.*): adopting a form "
                + "already creates its extension form module ready for &Перед/&После/&Вместо handlers. "
                + "Optional, default false."));
        props.add("moduleType", ToolJson.strProp("Which module to extend when extendModule=true: Module, "
                + "ObjectModule, ManagerModule, RecordSetModule, ValueManagerModule, CommandModule or all. "
                + "Optional; omitted extends the object's primary module (Module, ObjectModule, "
                + "RecordSetModule, ValueManagerModule, ManagerModule or CommandModule)."));
        props.add("apply", ToolJson.boolProp("false (default) = dry-run: resolve the extension, its "
                + "base configuration and the object, report whether it is adoptable or already "
                + "adopted, and change nothing. true = perform the adopt."));
        return ToolJson.descriptor(name(),
                "WRITE (Phase 2): adopt an object of the base configuration into an extension project - "
                + "the step that has to happen before the extension can intercept anything on that "
                + "object, and the one that completes edt_create_extension. Runs EDT's own "
                + "IModelObjectAdopter, so the adopted copy gets the correct objectBelonging, the link "
                + "back to the base object's uuid and the per-property control block, and is attached to "
                + "the extension's configuration - none of which is safe to hand-write. Standard attributes "
                + "(Date/Дата, Number/Номер, Description/Наименование, Code/Код, Posted/Проведен, "
                + "DeletionMark/ПометкаУдаления, IsFolder/ЭтоГруппа, Parent/Родитель, Owner/Владелец, "
                + "Ref/Ссылка) are inherited automatically when the parent object is adopted and must not "
                + "be adopted separately. Dry-run by "
                + "default; additive, so no force, but a configured token is required.",
                "ЗАПИСЬ (Phase 2): заимствовать объект базовой конфигурации в проект расширения - шаг, "
                + "без которого расширение не может ничего перехватить у этого объекта, и который "
                + "достраивает edt_create_extension. Работает штатный IModelObjectAdopter EDT, поэтому "
                + "заимствованная копия получает верный objectBelonging, ссылку на uuid базового "
                + "объекта и блок пофайловых флагов управления свойствами, и привязывается к "
                + "конфигурации расширения - писать это руками небезопасно. Стандартные реквизиты "
                + "(Дата/Date, Номер/Number, Наименование/Description, Код/Code, Проведен/Posted, "
                + "ПометкаУдаления/DeletionMark, ЭтоГруппа/IsFolder, Родитель/Parent, Владелец/Owner, "
                + "Ссылка/Ref) наследуются автоматически с родительским объектом и отдельно не "
                + "заимствуются. По умолчанию dry-run; "
                + "аддитивно, force не нужен, но нужен токен.",
                props, "projectName", "fqn");
    }

    public JsonObject call(JsonObject args) {
        String project = ToolJson.getStr(args, "projectName");
        String fqn = ToolJson.getStr(args, "fqn");
        if (project == null || fqn == null) {
            return McpServer.toolError("projectName and fqn are required");
        }
        try {
            MetadataWriteGateway.AdoptResult res =
                    gateway.adoptObject(project, fqn, ToolJson.getBool(args, "extendModule"),
                            ToolJson.getStr(args, "moduleType"), ToolJson.getBool(args, "apply"));
            JsonObject o = new JsonObject();
            o.addProperty("ok", res.ok);
            o.addProperty("applied", res.applied);
            o.addProperty("project", res.project);
            if (res.baseProject != null) {
                o.addProperty("baseProject", res.baseProject);
            }
            o.addProperty("fqn", res.fqn);
            if (res.type != null) {
                o.addProperty("type", res.type);
            }
            o.addProperty("extensionFound", res.extensionFound);
            o.addProperty("objectFound", res.objectFound);
            if (res.adoptable != null) {
                o.addProperty("adoptable", res.adoptable.booleanValue());
            }
            if (res.alreadyAdopted != null) {
                o.addProperty("alreadyAdopted", res.alreadyAdopted.booleanValue());
            }
            if (!res.extendedModules.isEmpty()) {
                o.add("extendedModules", ToolJson.strArray(res.extendedModules));
            }
            if (!res.availableModules.isEmpty()) {
                o.add("availableModules", ToolJson.strArray(res.availableModules));
            }
            if (!res.modulePaths.isEmpty()) {
                o.add("modulePaths", ToolJson.strArray(res.modulePaths));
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
            return McpServer.textResult(new GsonBuilder().setPrettyPrinting().create().toJson(o));
        } catch (Exception e) {
            return McpServer.toolError("edt_adopt_object failed: " + e.getMessage());
        }
    }
}
