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

/** Add one new language page to an existing HTML_DOCUMENT template through EDT's live model. */
public final class AddHtmlTemplateLanguageTool implements McpTool {
    private final HtmlTemplateGateway gateway = new HtmlTemplateGateway();

    public String name() { return "edt_add_html_template_language"; }
    public boolean isWrite() { return true; }

    public JsonObject descriptor() {
        JsonObject properties = ReadHtmlTemplateTool.identityProperties();
        properties.add("language", ReadHtmlTemplateTool.property("string",
                "Exact language code configured in the project to add, e.g. en or ru."));
        properties.add("text", ReadHtmlTemplateTool.property("string",
                "Optional starting UTF-8 source for the new language page (defaults to empty string). "
                + "All whitespace, line endings and any leading BOM are written literally."));
        properties.add("apply", ReadHtmlTemplateTool.property("boolean",
                "false (default): return current languages, project languages, target language, planned path, resultHash and planned changes without writing. "
                + "true: add the page to Template.htmldoc, create its HTML file and reread availableLanguages and sourceHash. Additive - no force needed. Verify edt_support_status=EDITABLE first."));
        JsonObject descriptor = new JsonObject();
        descriptor.addProperty("name", name());
        descriptor.addProperty("description",
                "WRITE: add a new language page to an existing HTML_DOCUMENT template through the live EDT model. "
                + "Dry-run (apply=false) reports availableLanguages, projectLanguages, language, resultingLanguages, path, documentPath, resultHash and planned changes without modifying anything. "
                + "apply=true adds the page to the HTML document model, exports Template.htmldoc, creates the UTF-8 page resource file with literal text (default empty) and rereads availableLanguages and sourceHash in one operation, leaving other language files and template metadata untouched. "
                + "Additive - no force required. Refuses languages already present in the template (use edt_replace_html_template to update them), invalid or unconfigured project language codes, non-HTML or missing templates, existing page files on disk, dirty editors and read-only or out-of-sync resources. "
                + "Requires a configured write token and caller verification of edt_support_status=EDITABLE.");
        descriptor.addProperty("descriptionRu",
                "ЗАПИСЬ: добавить новую языковую страницу в существующий макет HTML_DOCUMENT через живую модель EDT. "
                + "Предпросмотр (apply=false) возвращает availableLanguages, projectLanguages, language, resultingLanguages, path, documentPath, resultHash и список планируемых изменений без записи. "
                + "При apply=true добавляет страницу в модель HTML-документа, экспортирует Template.htmldoc, создает UTF-8 файл ресурса страницы с буквальным текстом из text (по умолчанию пустая строка) и перечитывает availableLanguages и sourceHash за одну операцию; файлы других языков и метаданные макета не изменяются. "
                + "Операция аддитивна, force не требуется. Отклоняет язык, который уже есть в макете (для обновления используйте edt_replace_html_template), некорректный или отсутствующий в проекте код языка, не-HTML или отсутствующий макет, уже существующий файл страницы на диске, несохраненный редактор, ресурс только для чтения и рассинхронизацию. "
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
            var result = gateway.addLanguage(project, fqn, language,
                    ReadHtmlTemplateTool.value(arguments, "text"),
                    ReadHtmlTemplateTool.flag(arguments, "apply"));
            return McpServer.textResult(new GsonBuilder().disableHtmlEscaping().setPrettyPrinting().create().toJson(result));
        } catch (Exception exception) {
            return McpServer.toolError("edt_add_html_template_language failed: " + exception.getMessage());
        }
    }
}
