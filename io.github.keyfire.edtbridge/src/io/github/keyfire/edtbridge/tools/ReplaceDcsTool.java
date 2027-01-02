/*
 * Copyright 2026 edt-bridge contributors.
 * Licensed under the Apache License, Version 2.0.
 */
package io.github.keyfire.edtbridge.tools;

import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import io.github.keyfire.edtbridge.edt.HtmlTemplateGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;

/** Replace the complete source of one data composition schema template, exactly as supplied. */
public final class ReplaceDcsTool implements McpTool {
    private final HtmlTemplateGateway gateway = new HtmlTemplateGateway();
    public String name() { return "edt_replace_dcs"; }
    public boolean isWrite() { return true; }

    public JsonObject descriptor() {
        JsonObject properties = ReadDcsTool.identity();
        properties.add("text", ReadHtmlTemplateTool.property("string", "Complete designer XML of the schema "
                + "(root DataCompositionSchema) or of DynamicList ListSettings.dcss (root Settings), taken "
                + "literally (raw & inside <query>...</query> such as &Period is auto-escaped to &amp; before "
                + "parsing). Start from edt_read_dcs and edit it."));
        properties.add("expectedHash", ReadHtmlTemplateTool.property("string", "sourceHash from a current "
                + "edt_read_dcs or dry-run. Required for apply."));
        properties.add("apply", ReadHtmlTemplateTool.property("boolean", "false (default): return oldText/newText "
                + "and hashes without writing. true: write with the current expectedHash and force=true."));
        properties.add("force", ReadHtmlTemplateTool.property("boolean", "Required with apply=true. Does not bypass "
                + "dirty editors, a changed template or stale-source checks."));
        JsonObject descriptor = new JsonObject();
        descriptor.addProperty("name", name());
        descriptor.addProperty("description", "WRITE: replace the complete source of one existing DATA_COMPOSITION_SCHEMA "
                + "template (root DataCompositionSchema) or a DynamicList attribute's ListSettings.dcss (root Settings, "
                + "addressed as <formFqn>.Attribute.<attrName>); EDT reloads it from the file. Dry-run returns "
                + "oldText/newText, sourceHash and resultHash. Apply requires the current expectedHash and force=true, "
                + "writes only the target file and rereads it. The dry-run and the write validate the XML structure and "
                + "EDT's own DcsResource/DcssResource reader first: a text EDT cannot read is refused with the line and "
                + "column where it stops. After the write, revalidated says whether EDT has taken and checked it. "
                + "To change a part of a schema, edt_modify_dcs takes just the change; for DynamicList order/filter, "
                + "edt_modify_form_attribute accepts structured listSettings. Requires a configured write token.");
        descriptor.addProperty("descriptionRu", "ЗАПИСЬ: заменить полный текст существующего макета "
                + "DATA_COMPOSITION_SCHEMA (корень DataCompositionSchema) или файла ListSettings.dcss реквизита "
                + "DynamicList (корень Settings, адрес <formFqn>.Attribute.<attrName>); EDT перечитывает его из файла. "
                + "Dry-run возвращает oldText/newText, sourceHash и resultHash. Для apply нужны актуальный expectedHash и "
                + "force=true; записывается только целевой файл, результат перечитывается. Предпросмотр и запись сначала "
                + "проверяют структуру XML и чтение штатным DcsResource/DcssResource: текст, который EDT не прочитает, "
                + "отклоняется со строкой и колонкой. После записи revalidated говорит, принял ли EDT изменения и "
                + "проверил ли их. Часть схемы меняет edt_modify_dcs, а order/filter динамического списка – "
                + "edt_modify_form_attribute. Нужен токен записи.");
        descriptor.add("inputSchema", ReadDcsTool.schema(properties, true));
        return descriptor;
    }

    public JsonObject call(JsonObject arguments) {
        try {
            String project = ReadHtmlTemplateTool.value(arguments, "projectName");
            String fqn = ReadHtmlTemplateTool.value(arguments, "templateFqn");
            String text = ReadHtmlTemplateTool.value(arguments, "text");
            if (project == null || fqn == null || text == null) {
                return McpServer.toolError("projectName, templateFqn and text are required");
            }
            var result = gateway.replaceSchema(project, fqn, text, ReadHtmlTemplateTool.value(arguments, "expectedHash"),
                    ReadHtmlTemplateTool.flag(arguments, "apply"), ReadHtmlTemplateTool.flag(arguments, "force"));
            return McpServer.textResult(new GsonBuilder().disableHtmlEscaping().setPrettyPrinting().create().toJson(result));
        } catch (Exception exception) {
            return McpServer.toolError("edt_replace_dcs failed: " + exception.getMessage());
        }
    }
}
