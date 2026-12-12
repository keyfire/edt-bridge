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
package io.github.keyfire.edtbridge.edt;

import static org.junit.jupiter.api.Assertions.*;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import com._1c.g5.v8.dt.form.model.*;
import com._1c.g5.v8.dt.mcore.*;
import com._1c.g5.v8.dt.metadata.common.LinkedValueChangeMode;
import com.google.gson.JsonObject;
import io.github.keyfire.edtbridge.tools.AddFormItemTool;
import io.github.keyfire.edtbridge.tools.ModifyFormItemTool;

class FormItemExtendedPropertiesTest {

    @Test
    void passwordModeWorksOnInputAndLabelFieldsAndRefusesCheckBox() {
        FormField input = FormFactory.eINSTANCE.createFormField();
        input.setName("Secret");
        input.setType(ManagedFormFieldType.INPUT_FIELD);
        input.setExtInfo(FormFactory.eINSTANCE.createInputFieldExtInfo());

        FormItemEdits.applySettings(input, Map.of("passwordMode", true), type -> { });
        assertEquals(Boolean.TRUE, ((InputFieldExtInfo) input.getExtInfo()).getPasswordMode());
        assertEquals(Boolean.TRUE, FormItemEdits.readSettings(input).get("passwordMode"));
        assertTrue(FormItemEdits.describeSettings(input).stream()
                .anyMatch(s -> "passwordMode".equals(s.get("name")) && "boolean".equals(s.get("type"))));

        FormField label = FormFactory.eINSTANCE.createFormField();
        label.setName("SecretLabel");
        label.setType(ManagedFormFieldType.LABEL_FIELD);
        label.setExtInfo(FormFactory.eINSTANCE.createLabelFieldExtInfo());
        FormItemEdits.applySettings(label, Map.of("passwordMode", true), type -> { });
        assertEquals(Boolean.TRUE, ((LabelFieldExtInfo) label.getExtInfo()).getPasswordMode());

        FormField check = checkBox("Flag");
        assertThrows(IllegalArgumentException.class,
                () -> FormItemEdits.validateSettings(check, Map.of("passwordMode", true)));
    }

    @Test
    void choiceParametersAndChoiceParameterLinksApplyReadBackAndClear() {
        FormField input = FormFactory.eINSTANCE.createFormField();
        input.setName("Counterparty");
        input.setType(ManagedFormFieldType.INPUT_FIELD);
        InputFieldExtInfo info = FormFactory.eINSTANCE.createInputFieldExtInfo();
        input.setExtInfo(info);

        FormItemEdits.applySettings(input, Map.of(
                "choiceParameters", List.of(
                        Map.of("name", "Отбор.ПометкаУдаления", "value", false),
                        Map.of("name", "Отбор.Вид", "value", List.of("Покупатель", "Поставщик")),
                        Map.of("name", "Отбор.Уровень", "value", new BigDecimal("2"))),
                "choiceParameterLinks", List.of(
                        Map.of("name", "Отбор.Владелец", "dataPath", "Объект.Организация"),
                        Map.of("name", "Отбор.Договор", "dataPath", "Объект.Контрагент", "changeMode", "DontChange"))
        ), type -> { });

        assertEquals(3, info.getChoiceParameters().size());
        assertEquals("Отбор.ПометкаУдаления", info.getChoiceParameters().get(0).getName());
        assertInstanceOf(BooleanValue.class, info.getChoiceParameters().get(0).getValue());
        assertInstanceOf(FixedArrayValue.class, info.getChoiceParameters().get(1).getValue());
        assertInstanceOf(NumberValue.class, info.getChoiceParameters().get(2).getValue());

        assertEquals(2, info.getChoiceParameterLinks().size());
        assertEquals("Отбор.Владелец", info.getChoiceParameterLinks().get(0).getName());
        assertEquals(List.of("Объект", "Организация"), info.getChoiceParameterLinks().get(0).getDatapath().getSegments());
        assertEquals(LinkedValueChangeMode.CLEAR, info.getChoiceParameterLinks().get(0).getChangeMode());
        assertEquals(LinkedValueChangeMode.DONT_CHANGE, info.getChoiceParameterLinks().get(1).getChangeMode());

        Map<String, Object> read = FormItemEdits.readSettings(input);
        assertEquals(3, ((List<?>) read.get("choiceParameters")).size());
        assertEquals(2, ((List<?>) read.get("choiceParameterLinks")).size());

        assertTrue(FormItemEdits.describeSettings(input).stream().anyMatch(s -> "choiceParameters".equals(s.get("name"))));
        assertTrue(FormItemEdits.describeSettings(input).stream().anyMatch(s -> "choiceParameterLinks".equals(s.get("name"))));

        FormItemEdits.applySettings(input, Map.of("choiceParameters", List.of(), "choiceParameterLinks", List.of()), type -> { });
        assertTrue(info.getChoiceParameters().isEmpty());
        assertTrue(info.getChoiceParameterLinks().isEmpty());
        assertFalse(FormItemEdits.readSettings(input).containsKey("choiceParameters"));
        assertFalse(FormItemEdits.readSettings(input).containsKey("choiceParameterLinks"));

        assertThrows(IllegalArgumentException.class, () -> FormItemEdits.validateSettings(input,
                Map.of("choiceParameterLinks", List.of(Map.of("name", "Отбор.X", "dataPath", "Объект..Поле")))));
        assertThrows(IllegalArgumentException.class, () -> FormItemEdits.validateSettings(input,
                Map.of("choiceParameterLinks", List.of(Map.of("name", "Отбор.X", "dataPath", "Объект.Поле", "changeMode", "Invalid")))));
        assertThrows(IllegalArgumentException.class, () -> FormItemEdits.validateSettings(checkBox("Flag"),
                Map.of("choiceParameters", List.of())));
    }

    @Test
    void checkBoxAndRadioButtonWidthAndHeightMapToItemWidthAndItemHeight() {
        FormField check = checkBox("SelectedColumn");
        FormItemEdits.applySettings(check, Map.of("width", 4, "height", 2), type -> { });
        CheckBoxFieldExtInfo chkInfo = (CheckBoxFieldExtInfo) check.getExtInfo();
        assertEquals(4, chkInfo.getItemWidth());
        assertEquals(2, chkInfo.getItemHeight());
        Map<String, Object> read = FormItemEdits.readSettings(check);
        assertEquals(4, read.get("width"));
        assertEquals(2, read.get("height"));
        assertTrue(FormItemEdits.describeSettings(check).stream()
                .anyMatch(s -> "width".equals(s.get("name")) && Integer.valueOf(4).equals(s.get("current"))));

        FormField radio = FormFactory.eINSTANCE.createFormField();
        radio.setName("Mode");
        radio.setType(ManagedFormFieldType.RADIO_BUTTON_FIELD);
        radio.setExtInfo(FormFactory.eINSTANCE.createRadioButtonsFieldExtInfo());
        FormItemEdits.applySettings(radio, Map.of("width", 12), type -> { });
        assertEquals(12, ((RadioButtonsFieldExtInfo) radio.getExtInfo()).getItemWidth());
        assertEquals(12, FormItemEdits.readSettings(radio).get("width"));
    }

    @Test
    void columnEditModeHeaderFooterCommandBarAutoFillShowRootAndToolTipRu() {
        FormField col = checkBox("ActiveCol");
        FormItemEdits.applySettings(col, Map.of(
                "editMode", "Directly",
                "showInHeader", false,
                "showInFooter", true,
                "toolTipRu", "Признак активности"
        ), type -> { });
        assertEquals(TableFieldEditMode.DIRECTLY, col.getEditMode());
        assertFalse(col.isShowInHeader());
        assertTrue(col.isShowInFooter());
        assertEquals("Признак активности", col.getToolTip().get("ru"));

        Map<String, Object> colRead = FormItemEdits.readSettings(col);
        assertEquals("Directly", colRead.get("editMode"));
        assertEquals(Boolean.FALSE, colRead.get("showInHeader"));
        assertEquals(Boolean.TRUE, colRead.get("showInFooter"));
        assertEquals("Признак активности", colRead.get("toolTipRu"));

        FormItemEdits.applySettings(col, Map.of("toolTipRu", ""), type -> { });
        assertNull(col.getToolTip().get("ru"));
        assertFalse(FormItemEdits.readSettings(col).containsKey("toolTipRu"));

        // ColumnGroup also accepts showInHeader.
        FormGroup colGroup = FormWriteGateway.groupPrototype(ManagedFormGroupType.COLUMN_GROUP);
        colGroup.setName("GroupCols");
        FormItemEdits.applySettings(colGroup, Map.of("showInHeader", false), type -> { });
        assertFalse(((ColumnGroupExtInfo) colGroup.getExtInfo()).isShowInHeader());

        // Table autoCommandBarAutoFill and DynamicListTableExtInfo showRoot.
        Table dynTable = FormFactory.eINSTANCE.createTable();
        dynTable.setName("Список");
        AutoCommandBar tableBar = FormFactory.eINSTANCE.createAutoCommandBar();
        tableBar.setName("СписокКоманднаяПанель");
        tableBar.setAutoFill(true);
        dynTable.setAutoCommandBar(tableBar);
        dynTable.setExtInfo(FormFactory.eINSTANCE.createDynamicListTableExtInfo());

        FormItemEdits.applySettings(dynTable, Map.of(
                "autoCommandBarAutoFill", false,
                "showRoot", true,
                "toolTipRu", "Таблица списка"
        ), type -> { });
        assertFalse(tableBar.isAutoFill());
        assertTrue(((DynamicListTableExtInfo) dynTable.getExtInfo()).isShowRoot());
        assertEquals("Таблица списка", dynTable.getToolTip().get("ru"));
        assertEquals(Boolean.FALSE, FormItemEdits.readSettings(dynTable).get("autoCommandBarAutoFill"));
        assertEquals(Boolean.TRUE, FormItemEdits.readSettings(dynTable).get("showRoot"));

        // AutoCommandBar directly accepts autoFill, while Table rejects autoFill directly.
        FormItemEdits.applySettings(tableBar, Map.of("autoFill", true), type -> { });
        assertTrue(tableBar.isAutoFill());
        assertEquals(Boolean.TRUE, FormItemEdits.readSettings(tableBar).get("autoFill"));
        assertThrows(IllegalArgumentException.class,
                () -> FormItemEdits.validateSettings(dynTable, Map.of("autoFill", false)));

        // Non-DynamicList table rejects showRoot; table without autoCommandBar rejects autoCommandBarAutoFill on validate.
        Table plainTable = FormFactory.eINSTANCE.createTable();
        plainTable.setName("Строки");
        assertThrows(IllegalArgumentException.class,
                () -> FormItemEdits.validateSettings(plainTable, Map.of("showRoot", true)));
        assertThrows(IllegalArgumentException.class,
                () -> FormItemEdits.validateSettings(plainTable, Map.of("autoCommandBarAutoFill", false)));

        // Form root supports autoCommandBarAutoFill via FormSettings.
        Form form = FormFactory.eINSTANCE.createForm();
        AutoCommandBar formBar = FormFactory.eINSTANCE.createAutoCommandBar();
        formBar.setName("ФормаКоманднаяПанель");
        formBar.setAutoFill(true);
        form.setAutoCommandBar(formBar);
        FormSettings.apply(form, Map.of("autoCommandBarAutoFill", false), true);
        assertFalse(formBar.isAutoFill());
        assertTrue(FormSettings.reference(form).stream()
                .anyMatch(e -> "autoCommandBarAutoFill".equals(e.get("name")) && Boolean.FALSE.equals(e.get("current"))));

        // groupPrototype initializes extendedTooltip and accepts toolTipRu.
        FormGroup usualGroup = FormWriteGateway.groupPrototype(ManagedFormGroupType.USUAL_GROUP);
        usualGroup.setName("MainGroup");
        assertNotNull(usualGroup.getExtendedTooltip());
        FormItemEdits.applySettings(usualGroup, Map.of("toolTipRu", "Подсказка группы"), type -> { });
        assertEquals("Подсказка группы", FormItemEdits.readSettings(usualGroup).get("toolTipRu"));

        // Button without pre-existing extendedTooltip passes validateSettings and lazily creates extendedTooltip on apply.
        Button button = FormFactory.eINSTANCE.createButton();
        button.setName("RunBtn");
        assertNull(button.getExtendedTooltip());
        FormItemEdits.validateSettings(button, Map.of("toolTipRu", "Запустить обработку"));
        FormItemEdits.applySettings(button, Map.of("toolTipRu", "Запустить обработку"), type -> { });
        assertNotNull(button.getExtendedTooltip());
        assertEquals("Запустить обработку", button.getExtendedTooltip().getTitle().get("ru"));
        assertEquals("Запустить обработку", FormItemEdits.readSettings(button).get("toolTipRu"));
    }

    @Test
    void formItemToolsExposeAllExtendedPropertiesInSchema() {
        for (JsonObject descriptor : List.of(
                new AddFormItemTool().descriptor(),
                new ModifyFormItemTool().descriptor())) {
            JsonObject props = descriptor.getAsJsonObject("inputSchema").getAsJsonObject("properties");
            for (String key : List.of("passwordMode", "choiceParameters", "choiceParameterLinks",
                    "editMode", "showInHeader", "showInFooter", "autoFill", "autoCommandBarAutoFill",
                    "showRoot", "toolTipRu")) {
                assertNotNull(props.get(key), key);
            }
        }
    }

    private static FormField checkBox(String name) {
        FormField field = FormFactory.eINSTANCE.createFormField();
        field.setName(name);
        field.setType(ManagedFormFieldType.CHECK_BOX_FIELD);
        field.setExtInfo(FormFactory.eINSTANCE.createCheckBoxFieldExtInfo());
        return field;
    }
}
