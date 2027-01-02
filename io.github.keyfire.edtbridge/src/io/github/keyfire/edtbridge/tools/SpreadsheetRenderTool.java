/*
 * Copyright 2026 edt-bridge contributors.
 * Licensed under the Apache License, Version 2.0.
 */
package io.github.keyfire.edtbridge.tools;

import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import io.github.keyfire.edtbridge.edt.SpreadsheetGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;

/** A spreadsheet template drawn to a PNG, the way the template editor shows it. */
public final class SpreadsheetRenderTool implements McpTool {
    private final SpreadsheetGateway gateway = new SpreadsheetGateway();
    public String name() { return "edt_spreadsheet_render"; }

    public JsonObject descriptor() {
        JsonObject props = SpreadsheetTools.identity();
        props.add("outPath", ToolJson.strProp("Absolute PNG output path. Optional - a temporary file by default."));
        props.add("includeImage", ToolJson.boolProp("true (default) = also return the rendered PNG inline as an MCP "
                + "ImageContent block (when <= 4 MB), so multimodal clients can inspect it directly without reading the file."));
        return ToolJson.descriptor(name(),
                "READ: draw a SPREADSHEET_DOCUMENT template to a PNG the way the template editor shows it: column "
                + "widths, cell text, <Parameter> for a parameter, bold, alignment, borders, merged cells and the "
                + "names of the row areas on the left. Returns the PNG path, size, an inline MCP image block "
                + "(unless includeImage=false), and warnings for clipped/overflowing cell text or narrow columns; "
                + "unsupported names what the picture leaves out (pictures, colors, "
                + "drawings). Needs no platform and no display.",
                "ЧТЕНИЕ: нарисовать макет SPREADSHEET_DOCUMENT в PNG так, как его показывает редактор макетов: "
                + "ширины колонок, текст ячеек, <Параметр> для параметра, жирность, выравнивание, рамки, "
                + "объединения и имена областей строк слева. Возвращает путь к PNG, размер, встроенный блок "
                + "изображения MCP (если не задан includeImage=false) и warnings об обрезанном/переполненном тексте "
                + "ячеек или узких колонках; unsupported называет то, чего на картинке "
                + "нет (картинки, цвета, рисунки). Платформа и экран не нужны.",
                props, "projectName", "templateFqn");
    }

    public JsonObject call(JsonObject args) {
        try {
            boolean includeImage = !args.has("includeImage") || args.get("includeImage").isJsonNull()
                    || args.get("includeImage").getAsBoolean();
            var result = gateway.render(ReadHtmlTemplateTool.value(args, "projectName"),
                    ReadHtmlTemplateTool.value(args, "templateFqn"), ToolJson.getStr(args, "outPath"));
            JsonObject response = McpServer.textResult(
                    new GsonBuilder().disableHtmlEscaping().setPrettyPrinting().create().toJson(result));
            if (includeImage && result.ok && result.pngPath != null) {
                java.nio.file.Path png = java.nio.file.Path.of(result.pngPath);
                if (java.nio.file.Files.isRegularFile(png)) {
                    long size = java.nio.file.Files.size(png);
                    if (size > 0 && size <= 4L * 1024 * 1024) {
                        byte[] bytes = java.nio.file.Files.readAllBytes(png);
                        JsonObject img = new JsonObject();
                        img.addProperty("type", "image");
                        img.addProperty("mimeType", "image/png");
                        img.addProperty("data", java.util.Base64.getEncoder().encodeToString(bytes));
                        response.getAsJsonArray("content").add(img);
                    }
                }
            }
            return response;
        } catch (java.io.IOException | RuntimeException | LinkageError | java.awt.AWTError failure) {
            return McpServer.toolError("edt_spreadsheet_render failed: " + failure.getClass().getSimpleName() + ": " + failure.getMessage());
        }
    }
}
