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

import java.util.ArrayList;
import java.util.List;
import io.github.keyfire.edtbridge.edt.FormWriteGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;

/**
 * MCP tool: edt_add_form_item - WRITE (Phase 2). Adds a visual item (field, table, button, group,
 * decoration) to a managed form through EDT's own form item management service - the one the form
 * editor calls - so naming, ids, a field's actual type and a table's columns come from EDT.
 */
public final class AddFormItemTool implements McpTool {

    private final FormWriteGateway gateway = new FormWriteGateway();

    public String name() {
        return "edt_add_form_item";
    }

    /** Write tool - the server gates this on a configured token. */
    public boolean isWrite() {
        return true;
    }

    public JsonObject descriptor() {
        JsonObject props = ToolJson.formMemberProps();
        JsonObject singleItemProps = new JsonObject();
        singleItemProps.add("kind", ToolJson.strProp("What to add: field, table, button, group or decoration"));
        singleItemProps.add("name", ToolJson.strProp("Item name. Optional - omitted lets EDT pick a unique one."));
        singleItemProps.add("parent", ToolJson.strProp("Container item to place it in (a group or table, including "
                + "one created earlier in the same items batch). Optional - omitted puts it at the form root."));
        singleItemProps.add("dataPath", ToolJson.strProp("What a field or table binds to: a form attribute, "
                + "attribute.column for a table column (e.g. ДатаКурсов or Курсы.Курс), a property of an "
                + "attribute's value (e.g. Период.ДатаНачала of a СтандартныйПериод attribute, stored as "
                + "Период.StartDate), or "
                + "Items.<Table>.CurrentData.<Field> / Элементы.<Таблица>.ТекущиеДанные.<Поле> for "
                + "master-detail fields bound to a table's current row. Required for field and table."));
        singleItemProps.add("command", ToolJson.strProp("Form command a button runs. Required for button."));
        singleItemProps.add("groupType", ToolJson.strProp("Group kind: UsualGroup (default), Page (inside Pages), "
                + "Pages, CommandBar (button bar on form or inside UsualGroup), ButtonGroup (inside CommandBar only), "
                + "ColumnGroup (inside Table only), Popup (inside CommandBar only). Russian names accepted. "
                + "To place buttons on a form or inside a UsualGroup, use CommandBar (not ButtonGroup)."));
        JsonObject decorationType = ToolJson.strProp("Decoration type. Optional for kind=decoration. "
                + "Defaults to Picture where allowed by the container.");
        JsonArray decorationTypes = new JsonArray();
        decorationTypes.add("Label");
        decorationTypes.add("Picture");
        decorationType.add("enum", decorationTypes);
        singleItemProps.add("decorationType", decorationType);
        singleItemProps.add("titleRu", ToolJson.strProp("Russian title. Optional."));
        FormItemToolOptions.positionProps(singleItemProps, false);
        FormItemToolOptions.settingsProps(singleItemProps);

        for (String key : singleItemProps.keySet()) {
            props.add(key, singleItemProps.get(key).deepCopy());
        }
        JsonObject itemsBatch = new JsonObject();
        itemsBatch.addProperty("type", "array");
        itemsBatch.addProperty("description", "Batch mode: add multiple items in order in a single transaction and "
                + "one Form.form serialization (max 50 items; later items may reference a parent group/table added "
                + "earlier in the same batch). Each entry accepts the same fields as a single item (kind, name, "
                + "parent, dataPath, command, groupType, decorationType, titleRu, position and typed options such as "
                + "titleLocation, readOnly, width, autoMaxWidth, etc.). "
                + "Pass either kind (single item) or items (batch), not both.");
        JsonObject itemEntry = new JsonObject();
        itemEntry.addProperty("type", "object");
        itemEntry.add("properties", singleItemProps);
        JsonArray itemRequired = new JsonArray();
        itemRequired.add("kind");
        itemEntry.add("required", itemRequired);
        itemsBatch.add("items", itemEntry);
        props.add("items", itemsBatch);
        props.add("apply", ToolJson.boolProp("false (default) = dry-run: validate (form resolves, parent "
                + "exists, name free, data path and command resolve) and return the plan, add nothing. "
                + "true = add the item(s) and serialize Form.form."));
        return ToolJson.descriptor(name(),
                "WRITE (Phase 2): add one visual item (kind) or a batch of items (items: [...]) to a managed form - "
                + "field, table, button, group or decoration - through EDT's own IFormItemManagementService, the "
                + "service the form editor itself calls. Batch mode adds all items in one transaction and a single "
                + "Form.form serialization. Naming, ids, a field's actual type and a table's auto-filled columns are "
                + "decided by EDT, not assembled here. A table bound to a value-table attribute gets its "
                + "columns filled in. Use decorationType to create a Label or Picture. "
                + "index/beforeItem/afterItem select an exclusive insertion position. Typed group/field/table/button "
                + "options (including titleLocation, readOnly, passwordMode, choiceParameters, choiceParameterLinks, "
                + "editMode, showInHeader, showInFooter, autoCommandBarAutoFill, showRoot, toolTipRu and scalar "
                + "choiceList) are validated before writing; picture is rejected on kind=button (use "
                + "edt_add_form_command/edt_modify_form_command), tableAutoWidth is rejected on non-field items, and "
                + "autoMaxWidth is supported ONLY on InputField and LabelField (not on FormGroup or CheckBox/CheckBoxField). "
                + "If a batch fails on apply, the entire batch is rolled back (batchRolledBack=true). Dry-run by "
                + "default. Additive - no force - but requires a token.",
                "ЗАПИСЬ (Phase 2): добавить один элемент (kind) или пакет элементов (items: [...]) управляемой формы – "
                + "поле, таблицу, кнопку, группу или декорацию – через штатный IFormItemManagementService, который "
                + "вызывает редактор форм. Пакетный режим добавляет все элементы в одной транзакции и за одну "
                + "сериализацию Form.form. Имена, идентификаторы, фактический вид поля и автозаполнение колонок "
                + "таблицы определяет EDT. Таблица, связанная с реквизитом типа "
                + "ТаблицаЗначений, получает колонки автоматически. decorationType задает вид декорации Label или Picture. "
                + "index/beforeItem/afterItem задают одно место вставки. Свойства групп, полей, таблиц и кнопок "
                + "(включая titleLocation, readOnly, passwordMode, choiceParameters, choiceParameterLinks, editMode, "
                + "showInHeader, showInFooter, autoCommandBarAutoFill, showRoot, toolTipRu и choiceList) проверяются до "
                + "записи; picture отклоняется для kind=button (задается на команде через "
                + "edt_add_form_command/edt_modify_form_command), tableAutoWidth – для не-field элементов, а autoMaxWidth "
                + "поддерживается ТОЛЬКО для InputField и LabelField (не для FormGroup и не для CheckBox/CheckBoxField). "
                + "При ошибке записи пакета весь пакет откатывается (batchRolledBack=true). По умолчанию пробный запуск. "
                + "Аддитивно – force не нужен – но требует токен.",
                props, "projectName", "formFqn");
    }

    public JsonObject call(JsonObject args) {
        String project = ToolJson.getStr(args, "projectName");
        String formFqn = ToolJson.getStr(args, "formFqn");
        String kind = ToolJson.getStr(args, "kind");
        boolean hasBatch = args.has("items") && !args.get("items").isJsonNull();
        if (project == null || formFqn == null) {
            return McpServer.toolError("projectName and formFqn are required");
        }
        if (hasBatch && kind != null) {
            return McpServer.toolError("pass either kind (single item) or items (batch), not both");
        }
        if (!hasBatch && kind == null) {
            return McpServer.toolError("kind or items is required");
        }
        try {
            if (hasBatch) {
                if (!args.get("items").isJsonArray()) {
                    return McpServer.toolError("items must be an array of item objects");
                }
                List<FormWriteGateway.BatchItemSpec> specs = new ArrayList<>();
                for (JsonElement elem : args.getAsJsonArray("items")) {
                    if (!elem.isJsonObject()) {
                        return McpServer.toolError("each entry in items must be an object");
                    }
                    JsonObject item = elem.getAsJsonObject();
                    specs.add(new FormWriteGateway.BatchItemSpec(
                            ToolJson.getStr(item, "kind"),
                            ToolJson.getStr(item, "name"),
                            ToolJson.getStr(item, "parent"),
                            ToolJson.getStr(item, "dataPath"),
                            ToolJson.getStr(item, "command"),
                            ToolJson.getStr(item, "groupType"),
                            ToolJson.getStr(item, "titleRu"),
                            FormItemToolOptions.index(item),
                            ToolJson.getStr(item, "beforeItem"),
                            ToolJson.getStr(item, "afterItem"),
                            FormItemToolOptions.settings(item),
                            ToolJson.getStr(item, "decorationType")));
                }
                var batch = gateway.addFormItems(project, formFqn, specs, ToolJson.getBool(args, "apply"));
                return McpServer.textResult(new GsonBuilder().setPrettyPrinting().create().toJson(batch));
            }
            return McpServer.textResult(ToolJson.renderItem(gateway.addFormItem(project, formFqn, kind,
                    ToolJson.getStr(args, "name"), ToolJson.getStr(args, "parent"),
                    ToolJson.getStr(args, "dataPath"), ToolJson.getStr(args, "command"),
                    ToolJson.getStr(args, "groupType"), ToolJson.getStr(args, "titleRu"),
                    FormItemToolOptions.index(args), ToolJson.getStr(args, "beforeItem"),
                    ToolJson.getStr(args, "afterItem"), FormItemToolOptions.settings(args),
                    ToolJson.getStr(args, "decorationType"), ToolJson.getBool(args, "apply"))));
        } catch (Exception e) {
            return McpServer.toolError("edt_add_form_item failed: " + e.getMessage());
        }
    }
}
