/*
 * Copyright 2026 edt-bridge contributors.
 * Licensed under the Apache License, Version 2.0.
 */
package io.github.keyfire.edtbridge.tools;

import static org.junit.jupiter.api.Assertions.*;
import com.google.gson.JsonObject;
import org.junit.jupiter.api.Test;

class HtmlTemplateToolRegressionTest {
    @Test void missingOrNonStringTextCannotBeCoercedIntoAnExactSourceReplacement() {
        var args = new JsonObject();
        args.addProperty("projectName", "Demo"); args.addProperty("templateFqn", "CommonTemplate.Notice");
        args.addProperty("language", "ru");
        assertTrue(new ReplaceHtmlTemplateTool().call(args).get("isError").getAsBoolean());
        assertNull(ReadHtmlTemplateTool.value(args, "text"));
        args.addProperty("text", "");
        assertEquals("", ReadHtmlTemplateTool.value(args, "text"));
        args.addProperty("text", 42);
        assertTrue(new ReplaceHtmlTemplateTool().call(args).get("isError").getAsBoolean());
        args.addProperty("text", "\ufeff \r\n<p>Keep every character</p>\n");
        assertEquals("\ufeff \r\n<p>Keep every character</p>\n", ReadHtmlTemplateTool.value(args, "text"));
        args.addProperty("apply", "true");
        assertThrows(IllegalArgumentException.class, () -> ReadHtmlTemplateTool.flag(args, "apply"));
    }

    @Test void removeHtmlTemplateLanguageToolValidatesRequiredArgumentsAndDescriptor() {
        var tool = new RemoveHtmlTemplateLanguageTool();
        assertEquals("edt_remove_html_template_language", tool.name());
        assertTrue(tool.isWrite());
        var descriptor = tool.descriptor();
        var props = descriptor.getAsJsonObject("inputSchema").getAsJsonObject("properties");
        assertTrue(props.has("projectName"));
        assertTrue(props.has("templateFqn"));
        assertTrue(props.has("language"));
        assertTrue(props.has("expectedHash"));
        assertTrue(props.has("apply"));
        assertTrue(props.has("force"));
        assertTrue(descriptor.get("description").getAsString().startsWith("WRITE"));

        var missing = new JsonObject();
        missing.addProperty("projectName", "Demo");
        missing.addProperty("templateFqn", "CommonTemplate.Notice");
        assertTrue(tool.call(missing).get("isError").getAsBoolean());

        var badFlag = new JsonObject();
        badFlag.addProperty("projectName", "Demo");
        badFlag.addProperty("templateFqn", "CommonTemplate.Notice");
        badFlag.addProperty("language", "en");
        badFlag.addProperty("apply", "yes");
        assertTrue(tool.call(badFlag).get("isError").getAsBoolean());
    }

    @Test void addHtmlTemplateLanguageToolValidatesRequiredArgumentsAndDescriptor() {
        var tool = new AddHtmlTemplateLanguageTool();
        assertEquals("edt_add_html_template_language", tool.name());
        assertTrue(tool.isWrite());
        var descriptor = tool.descriptor();
        var props = descriptor.getAsJsonObject("inputSchema").getAsJsonObject("properties");
        assertTrue(props.has("projectName"));
        assertTrue(props.has("templateFqn"));
        assertTrue(props.has("language"));
        assertTrue(props.has("text"));
        assertTrue(props.has("apply"));
        assertFalse(props.has("force"));
        assertTrue(descriptor.get("description").getAsString().startsWith("WRITE"));

        var missing = new JsonObject();
        missing.addProperty("projectName", "Demo");
        missing.addProperty("templateFqn", "CommonTemplate.Notice");
        assertTrue(tool.call(missing).get("isError").getAsBoolean());

        var badText = new JsonObject();
        badText.addProperty("projectName", "Demo");
        badText.addProperty("templateFqn", "CommonTemplate.Notice");
        badText.addProperty("language", "en");
        badText.addProperty("text", 123);
        assertTrue(tool.call(badText).get("isError").getAsBoolean());
    }
}
