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

import io.github.keyfire.edtbridge.core.FunctionalOptionInfo;
import io.github.keyfire.edtbridge.edt.MetadataReadGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

/**
 * MCP tool: edt_metadata_details - core properties of a top-level metadata object from the
 * live EDT BM model (type, name, uuid, comment, ru synonym).
 */
public final class MetadataDetailsTool implements McpTool {

    private final MetadataReadGateway gateway = new MetadataReadGateway();

    public String name() {
        return "edt_metadata_details";
    }

    public JsonObject descriptor() {
        JsonObject pn = new JsonObject();
        pn.addProperty("type", "string");
        pn.addProperty("description", "EDT project name");

        JsonObject fqn = new JsonObject();
        fqn.addProperty("type", "string");
        fqn.addProperty("description", "Top object FQN with English type prefix, e.g. Catalog.Контрагенты, Document.МойДокумент, CommonModule.ОбщегоНазначения");

        JsonObject sections = new JsonObject();
        sections.addProperty("type", "array");
        JsonObject secItem = new JsonObject();
        secItem.addProperty("type", "string");
        sections.add("items", secItem);
        sections.addProperty("description",
                "Optional list of structure sections to include (e.g. [\"attributes\", \"tabularSections\"], "
                + "forms, commands, templates, dimensions, resources, enumValues, properties, content). "
                + "Omit to return all sections.");

        JsonObject props = new JsonObject();
        props.add("projectName", pn);
        props.add("fqn", fqn);
        props.add("sections", sections);

        JsonArray req = new JsonArray();
        req.add("projectName");
        req.add("fqn");

        JsonObject schema = new JsonObject();
        schema.addProperty("type", "object");
        schema.add("properties", props);
        schema.add("required", req);

        JsonObject t = new JsonObject();
        t.addProperty("name", name());
        t.addProperty("description",
                "Details of a top-level metadata object from the live EDT model: core properties "
                + "(type, name, uuid, comment, synonym) plus its structure grouped by feature "
                + "(attributes, tabularSections, forms, commands, templates, dimensions, resources, "
                + "enumValues, ...), with each attribute's value type, use (ForItem, ForFolder or "
                + "ForFolderAndItem on hierarchical catalog/chart attributes and tabular sections), "
                + "and functionalOptions (name, optional location and parameters) on the object and "
                + "any member controlled by a functional option. Catalog properties include "
                + "hierarchical and hierarchyType; AccumulationRegister properties include "
                + "registerType (\"Balance\" by default or \"Turnovers\"); ScheduledJob properties include use, methodName, "
                + "predefined, key, restartCountOnFailure and restartIntervalOnFailure, including "
                + "model defaults; property values are strings.");
        t.addProperty("descriptionRu", "Детали объекта метаданных верхнего уровня из живой модели EDT: основные свойства (тип, имя, uuid, комментарий, синоним) и структура по группам (реквизиты, табличные части, формы, команды, макеты, измерения, ресурсы, значения перечисления, ...), с типом значения каждого реквизита, свойством use (ForItem, ForFolder или ForFolderAndItem у реквизитов и табличных частей иерархических справочников и планов видов характеристик) и привязанными functionalOptions (имя, необязательные хранилище location и параметры parameters) на самом объекте и любом его элементе, входящем в состав функциональной опции. Для Catalog в properties возвращаются hierarchical и hierarchyType; для AccumulationRegister – registerType (\"Balance\" по умолчанию или \"Turnovers\"); для ScheduledJob – use, methodName, predefined, key, restartCountOnFailure и restartIntervalOnFailure, включая значения модели по умолчанию; значения свойств строковые.");
        t.add("inputSchema", schema);
        return t;
    }

    public JsonObject call(JsonObject args) {
        String project = (args.has("projectName") && !args.get("projectName").isJsonNull())
                ? args.get("projectName").getAsString() : null;
        String fqn = (args.has("fqn") && !args.get("fqn").isJsonNull())
                ? args.get("fqn").getAsString() : null;
        if (project == null || fqn == null) {
            return McpServer.toolError("projectName and fqn are required");
        }
        java.util.Set<String> sections = parseSections(args);
        try {
            MetadataReadGateway.MdDetails d = gateway.getMetadataDetails(project, fqn);
            return McpServer.textResult(new GsonBuilder().setPrettyPrinting().create().toJson(toJson(d, sections)));
        } catch (Exception e) {
            return McpServer.toolError("edt_metadata_details failed: " + e.getMessage());
        }
    }

    public static JsonObject toJson(MetadataReadGateway.MdDetails d) {
        return toJson(d, java.util.Set.of());
    }

    public static JsonObject toJson(MetadataReadGateway.MdDetails d, java.util.Set<String> sections) {
        JsonObject o = new JsonObject();
        o.addProperty("found", d.found);
        o.addProperty("fqn", d.fqn);
        if (!d.found && d.fqn != null) {
            String[] parts = d.fqn.split("\\.");
            if (parts.length > 2) {
                String topFqn = parts[0] + "." + parts[1];
                String memberKind = parts[2];
                String hintSection = memberKind.equalsIgnoreCase("TabularSection")
                        || memberKind.equalsIgnoreCase("ТабличнаяЧасть") ? "tabularSections"
                        : memberKind.equalsIgnoreCase("Form") || memberKind.equalsIgnoreCase("Форма") ? "forms"
                        : memberKind.equalsIgnoreCase("Template") || memberKind.equalsIgnoreCase("Макет") ? "templates"
                        : memberKind.equalsIgnoreCase("Command") || memberKind.equalsIgnoreCase("Команда") ? "commands"
                        : "attributes";
                o.addProperty("hint", "edt_metadata_details inspects top-level metadata objects. "
                        + "Pass fqn=\"" + topFqn + "\" with sections=[\"" + hintSection + "\"] instead.");
            }
            return o;
        }
        if (d.found) {
            boolean all = sections == null || sections.isEmpty();
            o.addProperty("type", d.type);
            o.addProperty("name", d.name);
            o.addProperty("uuid", d.uuid);
            o.addProperty("comment", d.comment);
            o.addProperty("synonymRu", d.synonymRu);
            if ((all || sections.contains("properties")) && d.properties != null && !d.properties.isEmpty()) {
                JsonObject props = new JsonObject();
                d.properties.forEach(props::addProperty);
                o.add("properties", props);
            }
            if ((all || sections.contains("content")) && d.content != null && !d.content.isEmpty()) {
                JsonArray content = new JsonArray();
                for (MetadataReadGateway.ContentItem ci : d.content) {
                    JsonObject c = new JsonObject();
                    c.addProperty("fqn", ci.fqn);
                    c.addProperty("type", ci.type);
                    if (ci.autoRecord != null) {
                        c.addProperty("autoRecord", ci.autoRecord);
                    }
                    if (ci.use != null) {
                        c.addProperty("use", ci.use);
                    }
                    if (ci.conditionalSeparation != null) {
                        c.addProperty("conditionalSeparation", ci.conditionalSeparation);
                    }
                    content.add(c);
                }
                o.add("content", content);
            }
            if (!d.sourceTypes.isEmpty()) {
                JsonArray sources = new JsonArray();
                d.sourceTypes.forEach(sources::add);
                o.add("sourceTypes", sources);
            }
            if (d.functionalOptions != null && !d.functionalOptions.isEmpty()) {
                o.add("functionalOptions", functionalOptionsToJson(d.functionalOptions));
            }
            o.add("structure", groupsToJson(d.structure, sections));
            if (all && d.emptyStructuralFeatures != null && !d.emptyStructuralFeatures.isEmpty()) {
                JsonArray ef = new JsonArray();
                for (String f : d.emptyStructuralFeatures) {
                    ef.add(f);
                }
                o.add("emptyStructuralFeatures", ef);
            }
        }
        return o;
    }

    private static java.util.Set<String> parseSections(JsonObject args) {
        java.util.Set<String> out = new java.util.LinkedHashSet<>();
        if (!args.has("sections") || args.get("sections").isJsonNull()) {
            return out;
        }
        var el = args.get("sections");
        if (el.isJsonArray()) {
            for (var item : el.getAsJsonArray()) {
                if (item != null && item.isJsonPrimitive()) {
                    for (String part : item.getAsString().split(",")) {
                        String trimmed = part.trim().toLowerCase(java.util.Locale.ROOT);
                        if (!trimmed.isEmpty()) out.add(trimmed);
                    }
                }
            }
        } else if (el.isJsonPrimitive()) {
            for (String part : el.getAsString().split(",")) {
                String trimmed = part.trim().toLowerCase(java.util.Locale.ROOT);
                if (!trimmed.isEmpty()) out.add(trimmed);
            }
        }
        return out;
    }

    private static JsonArray functionalOptionsToJson(java.util.List<FunctionalOptionInfo> options) {
        JsonArray arr = new JsonArray();
        for (FunctionalOptionInfo fo : options) {
            JsonObject item = new JsonObject();
            item.addProperty("name", fo.name());
            if (fo.location() != null) {
                item.addProperty("location", fo.location());
            }
            if (!fo.parameters().isEmpty()) {
                JsonArray params = new JsonArray();
                fo.parameters().forEach(params::add);
                item.add("parameters", params);
            }
            arr.add(item);
        }
        return arr;
    }

    private static JsonArray groupsToJson(java.util.List<MetadataReadGateway.MdGroup> groups) {
        return groupsToJson(groups, java.util.Set.of());
    }

    private static JsonArray groupsToJson(java.util.List<MetadataReadGateway.MdGroup> groups,
            java.util.Set<String> sections) {
        JsonArray arr = new JsonArray();
        if (groups == null) {
            return arr;
        }
        boolean all = sections == null || sections.isEmpty();
        for (MetadataReadGateway.MdGroup g : groups) {
            if (!all && (g.feature == null || !sections.contains(g.feature.toLowerCase(java.util.Locale.ROOT)))) {
                continue;
            }
            JsonObject go = new JsonObject();
            go.addProperty("feature", g.feature);
            JsonArray items = new JsonArray();
            for (MetadataReadGateway.MdChild c : g.items) {
                items.add(childToJson(c));
            }
            go.addProperty("count", items.size());
            go.add("items", items);
            arr.add(go);
        }
        return arr;
    }

    private static JsonObject childToJson(MetadataReadGateway.MdChild c) {
        JsonObject o = new JsonObject();
        o.addProperty("name", c.name);
        o.addProperty("type", c.type);
        if (c.synonymRu != null) {
            o.addProperty("synonymRu", c.synonymRu);
        }
        if (c.valueType != null) {
            o.addProperty("valueType", c.valueType);
        }
        if (c.use != null) {
            o.addProperty("use", c.use);
        }
        if (c.functionalOptions != null && !c.functionalOptions.isEmpty()) {
            o.add("functionalOptions", functionalOptionsToJson(c.functionalOptions));
        }
        if (c.children != null && !c.children.isEmpty()) {
            o.add("structure", groupsToJson(c.children));
        }
        return o;
    }
}
