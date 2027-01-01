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

import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import io.github.keyfire.edtbridge.edt.HtmlTemplateGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;

/** Remove one existing language page of an HTML_DOCUMENT template through EDT's live model. */
public final class RemoveHtmlTemplateLanguageTool implements McpTool {
    private final HtmlTemplateGateway gateway = new HtmlTemplateGateway();

    public String name() { return "edt_remove_html_template_language"; }
    public boolean isWrite() { return true; }

    public JsonObject descriptor() {
        JsonObject properties = ReadHtmlTemplateTool.identityProperties();
        properties.add("expectedHash", ReadHtmlTemplateTool.property("string",
                "Optional sourceHash from edt_read_html_template or a dry-run of this tool; when provided, refuses if the page file changed."));
        properties.add("apply", ReadHtmlTemplateTool.property("boolean",
                "false (default): return current languages, target language, remaining languages and planned changes without modifying the model or files. "
                + "true: remove the language page from Template.htmldoc and delete its HTML page file (requires force=true). Verify edt_support_status=EDITABLE first."));
        properties.add("force", ReadHtmlTemplateTool.property("boolean",
                "Required with apply=true. Deleting a language page removes its HTML file and its entry in Template.htmldoc. "
                + "Does not bypass last-language, dirty-editor, changed-identity, read-only or stale-source checks."));
        JsonObject descriptor = new JsonObject();
        descriptor.addProperty("name", name());
        descriptor.addProperty("description",
                "WRITE, DESTRUCTIVE: remove one existing language page of an HTML_DOCUMENT template through the live EDT model. "
                + "Dry-run (apply=false) reports availableLanguages, language, remainingLanguages, path, documentPath, sourceHash and planned changes without modifying anything. "
                + "apply=true (with force=true) removes the page from the HTML document model, exports Template.htmldoc and deletes the page resource file in one operation, leaving other language files and template metadata untouched. "
                + "Refuses removing the last remaining language page, unknown languages (listing availableLanguages), non-HTML or missing templates, dirty text or metadata editors, read-only or out-of-sync resources and mismatched expectedHash. "
                + "Requires a configured write token and caller verification of edt_support_status=EDITABLE.");
        descriptor.addProperty("descriptionRu",
                "ЗАПИСЬ, ДЕСТРУКТИВНО: удалить одну существующую языковую страницу макета HTML_DOCUMENT через живую модель EDT. "
                + "Предпросмотр (apply=false) возвращает availableLanguages, language, remainingLanguages, path, documentPath, sourceHash и список планируемых изменений без записи. "
                + "При apply=true и force=true удаляет страницу из модели HTML-документа, экспортирует Template.htmldoc и удаляет файл ресурса страницы за одну операцию; файлы других языков и метаданные макета не изменяются. "
                + "Попытка удалить последнюю оставшуюся страницу, несуществующий язык (в ответе возвращается список availableLanguages), не-HTML или отсутствующий макет, несохраненный редактор, ресурс только для чтения, рассинхронизация и несовпадение expectedHash дают отказ. "
                + "Нужны токен записи и предварительная проверка вызывающим edt_support_status=EDITABLE.");
        descriptor.add("inputSchema", ReadHtmlTemplateTool.schema(properties, false));
        return descriptor;
    }

    public JsonObject call(JsonObject arguments) {
        try {
            String project = ReadHtmlTemplateTool.value(arguments, "projectName");
            String fqn = ReadHtmlTemplateTool.value(arguments, "templateFqn");
            String language = ReadHtmlTemplateTool.value(arguments, "language");
            if (project == null || fqn == null || language == null) {
                return McpServer.toolError("projectName, templateFqn and language are required");
            }
            var result = gateway.removeLanguage(project, fqn, language,
                    ReadHtmlTemplateTool.value(arguments, "expectedHash"),
                    ReadHtmlTemplateTool.flag(arguments, "apply"),
                    ReadHtmlTemplateTool.flag(arguments, "force"));
            return McpServer.textResult(new GsonBuilder().disableHtmlEscaping().setPrettyPrinting().create().toJson(result));
        } catch (Exception exception) {
            return McpServer.toolError("edt_remove_html_template_language failed: " + exception.getMessage());
        }
    }
}
