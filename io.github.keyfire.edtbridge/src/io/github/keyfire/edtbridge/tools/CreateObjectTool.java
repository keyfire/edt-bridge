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
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

/**
 * MCP tool: edt_create_object - WRITE (Phase 2). Creates a new top-level metadata object
 * (Catalog/Document/Enum/InformationRegister/Role/...) using EDT's own object factory + per-type initializer
 * (so it is born valid), registers it as a BM top object and links it into the Configuration. A role
 * gets its Rights.rights as well, and an object of an extension the extension's name prefix. Dry-run
 * by default. Adding an object is additive (non-breaking) → no force; still requires a
 * configured token, and the caller must verify edt_support_status EDITABLE before apply.
 */
public final class CreateObjectTool {

    private final MetadataWriteGateway gateway = new MetadataWriteGateway();

    public String name() {
        return "edt_create_object";
    }

    /** Write tool – the server gates this on a configured token. */
    public boolean isWrite() {
        return true;
    }

    public JsonObject descriptor() {
        JsonObject props = new JsonObject();
        props.add("projectName", strProp("EDT project name"));
        props.add("objectType", strProp("Object kind in Russian or the English metadata class name. Russian names: Справочник, Документ, Перечисление, "
                + "РегистрСведений, РегистрНакопления, РегистрБухгалтерии, РегистрРасчета, Отчет, Обработка, "
                + "ПланВидовХарактеристик, ПланСчетов, ПланВидовРасчета, БизнесПроцесс, Задача, ПланОбмена, "
                + "Константа, ОбщийМодуль, Роль, HTTPСервис, Подсистема, РегламентноеЗадание, "
                + "ПодпискаНаСобытие, ФункциональнаяОпция, ОбщаяФорма, ПакетXDTO"));
        props.add("name", strProp("New object name (a valid 1C identifier, Cyrillic allowed). In an extension "
                + "the extension's name prefix is added unless the name starts with it, skipPrefix=true is passed, "
                + "or the object is DataProcessor/CommonForm starting with НапарникИнструмент."));
        props.add("synonymRu", strProp("Russian synonym. Optional."));
        props.add("comment", strProp("Comment. Optional."));
        props.add("skipPrefix", boolProp("false (default) = in an extension, prepend the extension's name prefix "
                + "(automatically omitted for DataProcessor/CommonForm names starting with НапарникИнструмент). "
                + "true = keep name as passed without prepending the extension prefix."));
        JsonObject properties = new JsonObject(); properties.addProperty("type", "object");
        properties.addProperty("description", "Optional settings: rootURL for HTTPService, includeInCommandInterface "
                + "for Subsystem, methodName/predefined/use/description for ScheduledJob, source/event/handler for "
                + "EventSubscription, location/privilegedGetMode/content for FunctionalOption, usePurposes for CommonForm, "
                + "namespace for XDTOPackage, content for ExchangePlan, type/fillChecking/choiceParameters/choiceParameterLinks "
                + "for Constant, or execution flags and returnValuesReuse for CommonModule.");
        props.add("properties", properties);
        props.add("apply", boolProp("false (default) = dry-run: validate (type, name free, config feature) "
                + "and return the plan, create nothing. true = create the object (factory + attach + link + "
                + "serialize). Verify edt_support_status EDITABLE first."));

        JsonArray req = new JsonArray();
        req.add("projectName");
        req.add("objectType");
        req.add("name");

        JsonObject schema = new JsonObject();
        schema.addProperty("type", "object");
        schema.add("properties", props);
        schema.add("required", req);

        JsonObject t = new JsonObject();
        t.addProperty("name", name());
        t.addProperty("description",
                "WRITE: create a top-level metadata object, including HTTPService, Subsystem, ScheduledJob, "
                + "EventSubscription, FunctionalOption, CommonForm and XDTOPackage, registered in the "
                + "Configuration. In an extension the object is the extension's own and its name gets the "
                + "extension's prefix. A role gets its Rights.rights: in a configuration with the main window "
                + "modes and the analytics system client on the configuration, as the designer creates a role, "
                + "in an extension with no rights; set others with edt_modify_role_rights. Dry-run by default: "
                + "validates and returns the plan WITHOUT creating. apply=true creates it (object .mdo + "
                + "Configuration.mdo). Additive – no force needed – but requires a configured token. Verify "
                + "edt_support_status EDITABLE before apply.");
        t.addProperty("descriptionRu",
                "ЗАПИСЬ: создать объект метаданных, в том числе HTTP-сервис, подсистему, регламентное задание, "
                + "подписку на событие, функциональную опцию, общую форму или пакет XDTO, и зарегистрировать его в "
                + "Configuration. В расширении объект собственный, и к имени добавляется префикс расширения. "
                + "Роль получает Rights.rights: в конфигурации с режимами основного окна и клиентом системы "
                + "аналитики на конфигурацию, как роль создает конфигуратор, в расширении без прав; другие права "
                + "задает edt_modify_role_rights. По умолчанию пробный запуск: проверяет и возвращает план без "
                + "создания. apply=true создает (object .mdo + Configuration.mdo). Аддитивно – force не нужен – "
                + "но требует токен. Перед apply проверить edt_support_status = EDITABLE.");
        t.add("inputSchema", schema);
        return t;
    }

    public JsonObject call(JsonObject args) {
        String project = getStr(args, "projectName");
        String objectType = getStr(args, "objectType");
        String name = getStr(args, "name");
        if (project == null || objectType == null || name == null) {
            return McpServer.toolError("projectName, objectType and name are required");
        }
        String synonymRu = getStr(args, "synonymRu");
        String comment = getStr(args, "comment");
        boolean skipPrefix = args.has("skipPrefix") && !args.get("skipPrefix").isJsonNull() && args.get("skipPrefix").getAsBoolean();
        boolean apply = args.has("apply") && !args.get("apply").isJsonNull() && args.get("apply").getAsBoolean();
        try {
            MetadataWriteGateway.CreateObjectResult res = gateway.createObject(
                    project, objectType, name, synonymRu, comment, ModifyObjectTool.properties(args), skipPrefix, apply);
            JsonObject o = new JsonObject();
            o.addProperty("ok", res.ok);
            o.addProperty("applied", res.applied);
            o.addProperty("objectType", res.objectType);
            if (res.eClass != null) {
                o.addProperty("eClass", res.eClass);
            }
            o.addProperty("name", res.name);
            if (res.requestedName != null) {
                o.addProperty("requestedName", res.requestedName);
            }
            if (res.namePrefix != null) {
                o.addProperty("namePrefix", res.namePrefix);
            }
            if (res.fqn != null) {
                o.addProperty("fqn", res.fqn);
            }
            o.addProperty("nameValid", res.nameValid);
            o.addProperty("typeKnown", res.typeKnown);
            if (res.nameAvailable != null) {
                o.addProperty("nameAvailable", res.nameAvailable.booleanValue());
            }
            o.addProperty("configFound", res.configFound);
            if (res.feature != null) {
                o.addProperty("feature", res.feature);
            }
            if (res.rights != null) {
                JsonArray rights = new JsonArray();
                for (String right : res.rights) {
                    rights.add(right);
                }
                o.add("rights", rights);
            }
            if (res.rightsFqn != null) {
                o.addProperty("rightsFqn", res.rightsFqn);
            }
            if (res.formFqn != null) {
                o.addProperty("formFqn", res.formFqn);
            }
            if (res.modulePath != null) {
                o.addProperty("modulePath", res.modulePath);
            }
            if (res.packageFqn != null) {
                o.addProperty("packageFqn", res.packageFqn);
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
            return McpServer.textResult(new GsonBuilder().setPrettyPrinting().create().toJson(o));
        } catch (Exception e) {
            return McpServer.toolError("edt_create_object failed: " + e.getMessage());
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
