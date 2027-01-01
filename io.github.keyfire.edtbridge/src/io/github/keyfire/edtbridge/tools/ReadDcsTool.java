/*
 * Copyright 2026 edt-bridge contributors.
 * Licensed under the Apache License, Version 2.0.
 */
package io.github.keyfire.edtbridge.tools;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import io.github.keyfire.edtbridge.core.DcsView;
import io.github.keyfire.edtbridge.edt.HtmlTemplateGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;

/** Read the exact saved source of one data composition schema template through the live EDT model. */
public final class ReadDcsTool implements McpTool {
    private final HtmlTemplateGateway gateway = new HtmlTemplateGateway();
    public String name() { return "edt_read_dcs"; }
    public boolean isWrite() { return false; }

    public JsonObject descriptor() {
        JsonObject descriptor = new JsonObject();
        descriptor.addProperty("name", name());
        descriptor.addProperty("description", "Read one existing DATA_COMPOSITION_SCHEMA template (root "
                + "DataCompositionSchema) or a DynamicList attribute's ListSettings.dcss (root Settings, addressed "
                + "as <formFqn>.Attribute.<attrName>) through EDT's live model. Returns path, sourceHash (for "
                + "edt_modify_dcs / edt_replace_dcs) and either the exact UTF-8 XML text (default section='xml') or "
                + "a compact structured JSON view (section: summary, datasets, query, fields, resources, "
                + "calculatedFields, parameters, settings; optional dataSet filter) so you do not need to slice raw XML.");
        descriptor.addProperty("descriptionRu", "Прочитать существующий макет DATA_COMPOSITION_SCHEMA (корень "
                + "DataCompositionSchema) или файл ListSettings.dcss реквизита DynamicList (корень Settings, адрес "
                + "<formFqn>.Attribute.<attrName>) по живой модели EDT. Возвращает path, sourceHash (для "
                + "edt_modify_dcs / edt_replace_dcs) и либо полный UTF-8 XML (по умолчанию section='xml'), либо "
                + "компактный структурированный JSON по разделам (section: summary, datasets, query, fields, "
                + "resources, calculatedFields, parameters, settings; опциональный фильтр dataSet) без ручного разбора XML.");
        JsonObject props = identity();
        props.add("section", ReadHtmlTemplateTool.property("string", "Optional projection: xml (default, full "
                + "saved XML), summary (compact overview of dataSources, dataSets, resources, calculatedFields, "
                + "parameters, settingsVariants without raw XML), datasets / query (full SQL query of data sets), "
                + "fields, resources, calculatedFields, parameters, or settings (variants and groupings)."));
        props.add("dataSet", ReadHtmlTemplateTool.property("string", "Optional data set name filter when "
                + "section is summary, datasets, query, or fields."));
        descriptor.add("inputSchema", schema(props, false));
        return descriptor;
    }

    public JsonObject call(JsonObject arguments) {
        try {
            String project = ReadHtmlTemplateTool.value(arguments, "projectName");
            String fqn = ReadHtmlTemplateTool.value(arguments, "templateFqn");
            if (project == null || fqn == null) {
                return McpServer.toolError("projectName and templateFqn are required");
            }
            String section = DcsView.normalizeSection(ReadHtmlTemplateTool.value(arguments, "section"));
            String dataSet = ReadHtmlTemplateTool.value(arguments, "dataSet");
            HtmlTemplateGateway.Result result = gateway.readSchema(project, fqn);
            Gson gson = new GsonBuilder().disableHtmlEscaping().setPrettyPrinting().create();
            if ("xml".equals(section) || !result.ok) {
                return McpServer.textResult(gson.toJson(result));
            }
            java.util.Map<String, Object> view = new java.util.LinkedHashMap<>();
            view.put("ok", result.ok);
            view.put("projectName", result.projectName);
            view.put("templateFqn", result.templateFqn);
            view.put("path", result.path);
            view.put("sourceHash", result.sourceHash);
            view.putAll(DcsView.extract(result.text, section, dataSet));
            return McpServer.textResult(gson.toJson(view));
        } catch (Exception exception) {
            return McpServer.toolError("edt_read_dcs failed: " + exception.getMessage());
        }
    }

    static JsonObject identity() {
        JsonObject properties = new JsonObject();
        properties.add("projectName", ReadHtmlTemplateTool.property("string", "Loaded EDT project name."));
        properties.add("templateFqn", ReadHtmlTemplateTool.property("string", "Existing schema template "
                + "(e.g. ExternalReport.Demo.Template.MainSchema, Report.Sales.Template.MainSchema) or "
                + "DynamicList attribute ListSettings.dcss target (e.g. Catalog.Products.Form.ListForm.Attribute.Список)."));
        return properties;
    }

    static JsonObject schema(JsonObject properties, boolean textRequired) {
        JsonArray required = new JsonArray();
        required.add("projectName");
        required.add("templateFqn");
        if (textRequired) required.add("text");
        JsonObject schema = new JsonObject();
        schema.addProperty("type", "object");
        schema.add("properties", properties);
        schema.add("required", required);
        return schema;
    }
}
