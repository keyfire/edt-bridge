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
import com._1c.g5.v8.dt.form.model.Button;
import com._1c.g5.v8.dt.form.model.CommandActionPurpose;
import com._1c.g5.v8.dt.form.model.CurrentRowUse;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormCommand;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.FormPackage;
import com._1c.g5.v8.dt.form.model.ManagedFormFieldType;
import com._1c.g5.v8.dt.form.model.SelectedRowsUse;
import com._1c.g5.v8.dt.form.model.Table;
import com._1c.g5.v8.dt.mcore.ColorDef;
import com._1c.g5.v8.dt.mcore.ColorRef;
import com._1c.g5.v8.dt.mcore.ColorValue;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.PictureRef;
import com._1c.g5.v8.dt.mcore.StringQualifiers;
import com._1c.g5.v8.dt.mcore.StyleColor;
import com._1c.g5.v8.dt.mcore.Type;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.metadata.mdclass.CommonPicture;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;
import com._1c.g5.v8.dt.metadata.mdclass.StyleItem;
import com._1c.g5.v8.dt.platform.version.Version;

class FormPropertiesAndCommandsTest {
    @Test
    void commandPictureIsSetReadBackAndCleared() {
        Form form = FormFactory.eINSTANCE.createForm();
        FormCommand command = FormFactory.eINSTANCE.createFormCommand();
        command.setName("Post");
        CommonPicture logo = MdClassFactory.eINSTANCE.createCommonPicture();
        logo.setName("Logo");
        FormCommandEdits.Pictures pictures = raw -> {
            PictureRef reference = McoreFactory.eINSTANCE.createPictureRef();
            reference.setPicture(logo);
            return reference;
        };
        var set = new FormCommandEdits.Options(null, null, null, null, "CommonPicture.Logo");
        FormCommandEdits.validate(form, set, pictures);
        FormCommandEdits.apply(form, command, set, new Version(8, 3, 24), pictures);
        assertSame(logo, ((PictureRef) command.getPicture()).getPicture());
        assertEquals("CommonPicture.Logo", FormCommandEdits.readProperties(form, command).get("picture"));
        assertTrue(FormCommandEdits.reference(form, command, "Post").stream()
                .anyMatch(entry -> "picture".equals(entry.get("name")) && "CommonPicture.Logo".equals(entry.get("current"))));
        StringBuilder plan = new StringBuilder();
        FormCommandEdits.appendPlan(plan, set);
        assertEquals(" picture -> CommonPicture.Logo", plan.toString());

        FormCommandEdits.apply(form, command, new FormCommandEdits.Options(null, null, null, null, ""),
                new Version(8, 3, 24), pictures);
        assertNull(command.getPicture());
        assertNull(FormCommandEdits.readProperties(form, command).get("picture"));

        assertThrows(IllegalArgumentException.class, () -> FormCommandEdits.validate(form,
                new FormCommandEdits.Options(null, null, null, null, "Post"), pictures));
        assertThrows(IllegalStateException.class, () -> FormCommandEdits.validate(form, set));
        assertFalse(new FormCommandEdits.Options(null, null, null, null, "").isEmpty());
        assertTrue(new FormCommandEdits.Options(null, null, null, null).isEmpty());
    }


    @Test
    void formRootSettingsValidateDescribeAndApply() {
        Form form = FormFactory.eINSTANCE.createForm();
        form.setAutoTitle(true);
        Map<String, Object> patch = Map.of(
                "autoTitle", false,
                "showTitle", true,
                "showCloseButton", false,
                "allowFormCustomize", false,
                "titleRu", "Диалог выбора",
                "windowOpeningMode", "LockOwnerWindow",
                "scaleVariant", "Compact",
                "width", new BigDecimal("64"),
                "height", new BigDecimal("20")
        );

        var changes = FormSettings.describe(form, patch, true);
        assertEquals(false, changes.get("autoTitle").after());
        assertEquals("Диалог выбора", changes.get("titleRu").after());
        assertEquals("LockOwnerWindow", changes.get("windowOpeningMode").after());
        assertEquals("Compact", changes.get("scaleVariant").after());
        assertEquals(64, changes.get("width").after());

        FormSettings.apply(form, patch, true);
        assertFalse(form.isAutoTitle());
        assertEquals("Диалог выбора", form.getTitle().get("ru"));
        assertEquals(64, form.getWidth());
        assertEquals(20, form.getHeight());
        assertTrue(FormSettings.describe(form, patch, true).isEmpty());

        FormSettings.apply(form, Map.of("titleRu", ""), true);
        assertNull(form.getTitle().get("ru"));

        assertThrows(IllegalArgumentException.class,
                () -> FormSettings.apply(form, Map.of("unknownSetting", true), true));
        assertThrows(IllegalArgumentException.class,
                () -> FormSettings.apply(form, Map.of("width", -5), true));
        assertThrows(IllegalArgumentException.class,
                () -> FormSettings.apply(form, Map.of("scaleVariant", "Unknown"), true));

        List<Map<String, Object>> reference = FormSettings.reference(form);
        assertTrue(reference.stream().anyMatch(entry -> "autoTitle".equals(entry.get("name"))));
        assertTrue(reference.stream().anyMatch(entry -> "windowOpeningMode".equals(entry.get("name"))));
        assertTrue(reference.stream().anyMatch(entry -> "conditionalAppearance".equals(entry.get("name"))));
        assertTrue(reference.stream().anyMatch(entry -> "parameters".equals(entry.get("name"))));
    }

    @Test
    void formParametersValidateDescribeApplyAndClear() {
        Form form = FormFactory.eINSTANCE.createForm();
        FormSettings.Types types = raw -> {
            if ("String(50)".equals(raw)) {
                TypeDescription td = McoreFactory.eINSTANCE.createTypeDescription();
                Type t = McoreFactory.eINSTANCE.createType();
                t.setName("String");
                t.setNameRu("Строка");
                td.getTypes().add(t);
                StringQualifiers sq = McoreFactory.eINSTANCE.createStringQualifiers();
                sq.setLength(50);
                td.setStringQualifiers(sq);
                return td;
            }
            if ("Boolean".equals(raw)) {
                TypeDescription td = McoreFactory.eINSTANCE.createTypeDescription();
                Type t = McoreFactory.eINSTANCE.createType();
                t.setName("Boolean");
                t.setNameRu("Булево");
                td.getTypes().add(t);
                return td;
            }
            return null;
        };

        assertTrue(FormSettings.describe(form, Map.of("parameters", List.of()), true, null, types).isEmpty());

        Map<String, Object> patch = Map.of("parameters", List.of(
                Map.of("name", "FilterCode", "type", "String(50)", "keyParameter", true, "comment", "Lookup key"),
                Map.of("name", "ReadOnlyMode", "type", "Boolean")
        ));
        var changes = FormSettings.describe(form, patch, true, null, types);
        assertTrue(changes.containsKey("parameters"));
        assertEquals(List.of(), changes.get("parameters").before());
        assertEquals(List.of(
                Map.of("name", "FilterCode", "type", "Строка(50)", "keyParameter", true, "comment", "Lookup key"),
                Map.of("name", "ReadOnlyMode", "type", "Булево")),
                changes.get("parameters").after());

        FormSettings.apply(form, patch, true, null, types);
        assertEquals(2, form.getParameters().size());
        assertEquals("FilterCode", form.getParameters().get(0).getName());
        assertTrue(form.getParameters().get(0).isKeyParameter());
        assertEquals("Lookup key", form.getParameters().get(0).getComment());
        assertEquals("ReadOnlyMode", form.getParameters().get(1).getName());
        assertFalse(form.getParameters().get(1).isKeyParameter());
        assertTrue(FormSettings.describe(form, patch, true, null, types).isEmpty());

        FormSettings.apply(form, Map.of("parameters", List.of()), true, null, types);
        assertTrue(form.getParameters().isEmpty());

        assertThrows(IllegalArgumentException.class, () -> FormSettings.apply(
                form, Map.of("parameters", List.of(Map.of("name", "1Bad", "type", "Boolean"))), true, null, types));
        assertThrows(IllegalArgumentException.class, () -> FormSettings.apply(
                form, Map.of("parameters", List.of(
                        Map.of("name", "Dup", "type", "Boolean"),
                        Map.of("name", "dup", "type", "Boolean"))), true, null, types));
        assertThrows(IllegalArgumentException.class, () -> FormSettings.apply(
                form, Map.of("parameters", List.of(Map.of("name", "Flag", "type", "UnknownType"))), true, null, types));
        assertThrows(IllegalArgumentException.class, () -> FormSettings.apply(
                form, Map.of("parameters", List.of(Map.of("name", "Flag", "type", "Boolean", "keyParameter", "yes"))),
                true, null, types));
        assertThrows(IllegalArgumentException.class, () -> FormSettings.apply(
                form, Map.of("parameters", List.of(Map.of("name", "Flag", "type", "Boolean", "extra", 1))),
                true, null, types));
        assertThrows(IllegalStateException.class, () -> FormSettings.apply(
                form, Map.of("parameters", List.of(Map.of("name", "Flag", "type", "Boolean"))), true, null, null));

        // Additive single-parameter helper used by edt_add_form_parameter.
        FormParameterEdits.addParameter(form, "FilterCode", types.resolve("String(50)"), true, "Lookup key");
        FormParameterEdits.addParameter(form, "ReadOnlyMode", types.resolve("Boolean"), false, "");
        assertEquals(2, form.getParameters().size());
        assertEquals("FilterCode", form.getParameters().get(0).getName());
        assertTrue(form.getParameters().get(0).isKeyParameter());
        assertEquals("Lookup key", form.getParameters().get(0).getComment());
        assertEquals("ReadOnlyMode", form.getParameters().get(1).getName());
        assertFalse(form.getParameters().get(1).isKeyParameter());
        assertNull(form.getParameters().get(1).getComment());

        assertThrows(IllegalArgumentException.class, () -> FormParameterEdits.addParameter(
                form, "filtercode", types.resolve("Boolean"), false, null));
        assertThrows(IllegalArgumentException.class, () -> FormParameterEdits.addParameter(
                form, "1Invalid", types.resolve("Boolean"), false, null));
        assertThrows(IllegalArgumentException.class, () -> FormParameterEdits.addParameter(
                form, "MissingType", null, false, null));
    }

    @Test
    void formCommandOptionsApplyReadBackAndClearTable() {
        Form form = FormFactory.eINSTANCE.createForm();
        Table table = FormFactory.eINSTANCE.createTable();
        table.setName("ItemsTree");
        table.setId(42);
        form.getItems().add(table);

        FormCommand command = FormFactory.eINSTANCE.createFormCommand();
        command.setName("ApplySelection");
        command.getTitle().put("ru", "Применить");

        var options = new FormCommandEdits.Options("Finish", "ItemsTree", "Use", "DontUse");
        FormCommandEdits.validate(form, options);
        FormCommandEdits.apply(form, command, options, new Version(8, 5, 1));

        assertEquals(CommandActionPurpose.FINISH, command.getActionPurpose());
        assertEquals(CurrentRowUse.USE, command.getCurrentRowUse());
        assertEquals(SelectedRowsUse.DONT_USE, command.getSelectedRowsUse());
        assertEquals("ItemsTree", FormCommandEdits.associatedTableName(form, command));
        assertFalse(command.eIsSet(FormPackage.Literals.FORM_COMMAND__ASSOCIATED_TABLE_ELEMENT_ID));

        var described = new FormGateway().commandOf(form, command);
        assertEquals("Finish", described.actionPurpose);
        assertEquals("ItemsTree", described.associatedTable);
        assertEquals("Use", described.currentRowUse);
        assertEquals("DontUse", described.selectedRowsUse);

        FormCommandEdits.apply(form, command,
                new FormCommandEdits.Options("Normal", "", "Auto", "Auto"), new Version(8, 5, 1));
        assertEquals(CommandActionPurpose.USUAL, command.getActionPurpose());
        assertNull(FormCommandEdits.associatedTableName(form, command));

        FormCommandEdits.apply(form, command,
                new FormCommandEdits.Options(null, "ItemsTree", null, null), new Version(8, 3, 14));
        assertEquals("ItemsTree", FormCommandEdits.associatedTableName(form, command));
        assertTrue(command.eIsSet(FormPackage.Literals.FORM_COMMAND__ASSOCIATED_TABLE_ELEMENT_ID));

        assertThrows(IllegalArgumentException.class, () -> FormCommandEdits.validate(form,
                new FormCommandEdits.Options(null, "MissingTable", null, null)));
        assertThrows(IllegalArgumentException.class, () -> FormCommandEdits.validate(form,
                new FormCommandEdits.Options("Unknown", null, null, null)));

        List<Map<String, Object>> reference = FormCommandEdits.reference(form, command, "ApplyHandler");
        assertTrue(reference.stream().anyMatch(entry -> "actionPurpose".equals(entry.get("name"))));
        assertTrue(reference.stream().anyMatch(entry -> "associatedTable".equals(entry.get("name"))));
    }

    @Test
    void tableAndButtonSettingsValidateTypesAndReadBack() {
        Table table = FormFactory.eINSTANCE.createTable();
        table.setName("Tree");
        FormItemEdits.applySettings(table, Map.of(
                "selectionMode", "SingleRow",
                "initialTreeView", "ExpandAllLevels"
        ), type -> { });
        Map<String, Object> tableProps = FormItemEdits.readSettings(table);
        assertEquals("SingleRow", tableProps.get("selectionMode"));
        assertEquals("ExpandAllLevels", tableProps.get("initialTreeView"));

        Button button = FormFactory.eINSTANCE.createButton();
        button.setName("RunButton");
        FormItemEdits.applySettings(button, Map.of(
                "defaultButton", true,
                "buttonImportance", "Main"
        ), type -> { });
        Map<String, Object> buttonProps = FormItemEdits.readSettings(button);
        assertEquals(Boolean.TRUE, buttonProps.get("defaultButton"));
        assertEquals("Main", buttonProps.get("buttonImportance"));

        FormField field = FormFactory.eINSTANCE.createFormField();
        field.setType(ManagedFormFieldType.INPUT_FIELD);
        field.setExtInfo(FormFactory.eINSTANCE.createInputFieldExtInfo());
        assertThrows(IllegalArgumentException.class, () -> FormItemEdits.applySettings(
                field, Map.of("selectionMode", "MultiRow"), type -> { }));
        assertThrows(IllegalArgumentException.class, () -> FormItemEdits.applySettings(
                field, Map.of("defaultButton", true), type -> { }));
        assertThrows(IllegalArgumentException.class, () -> FormItemEdits.applySettings(
                table, Map.of("buttonImportance", "Main"), type -> { }));
    }

    @Test
    void conditionalAppearanceFilterRoundTripDiffAndStyleItemColors() {
        Form form = FormFactory.eINSTANCE.createForm();
        StyleItem accentStyle = MdClassFactory.eINSTANCE.createStyleItem();
        accentStyle.setName("HighlightRow");
        ColorDef accentDef = McoreFactory.eINSTANCE.createColorDef();
        accentDef.setRed(255);
        accentDef.setGreen(243);
        accentDef.setBlue(205);
        StyleColor accentStyleColor = McoreFactory.eINSTANCE.createStyleColor();
        accentStyleColor.setColor(accentDef);
        accentStyle.setAppearanceItem(accentStyleColor);

        FormSettings.Colors colors = raw -> FormColors.resolve(
                null, raw, null, fqn -> "StyleItem.HighlightRow".equals(fqn) ? accentStyle : null);

        // Empty conditionalAppearance is idempotent on a blank form.
        assertTrue(FormSettings.describe(form, Map.of("conditionalAppearance", List.of()), true, null, null, colors).isEmpty());

        Map<String, Object> rule1 = Map.of(
                "use", true,
                "fields", List.of("Amount", "Status"),
                "filter", List.of(
                        Map.of("field", "Object.Amount", "comparison", "Less", "value", 0),
                        Map.of("field", "Object.Comment", "comparison", "NotFilled", "use", false)
                ),
                "appearance", Map.of("BackColor", "StyleItem.HighlightRow", "TextColor", "#cc0011")
        );
        Map<String, Object> patch = Map.of("conditionalAppearance", List.of(rule1));

        var changes = FormSettings.describe(form, patch, true, null, null, colors);
        assertTrue(changes.containsKey("conditionalAppearance"));
        assertEquals(List.of(), changes.get("conditionalAppearance").before());

        @SuppressWarnings("unchecked")
        List<Map<String, Object>> afterRules = (List<Map<String, Object>>) changes.get("conditionalAppearance").after();
        assertEquals(1, afterRules.size());
        assertEquals(List.of("Amount", "Status"), afterRules.get(0).get("fields"));
        assertEquals(
                List.of(
                        Map.of("field", "Object.Amount", "comparison", "Less", "value", BigDecimal.ZERO),
                        Map.of("use", false, "field", "Object.Comment", "comparison", "NotFilled")
                ),
                afterRules.get(0).get("filter"));
        assertEquals(
                Map.of("BackColor", "StyleItem.HighlightRow", "TextColor", "#CC0011"),
                afterRules.get(0).get("appearance"));

        // Apply and verify EMF structure + zero diff on re-describe.
        FormSettings.apply(form, patch, true, null, null, colors);
        assertEquals(1, form.getConditionalAppearance().getItems().size());
        var emfItem = form.getConditionalAppearance().getItems().get(0);
        assertNotNull(emfItem.getFilter());
        assertEquals(2, emfItem.getFilter().getItems().size());
        var firstParam = emfItem.getAppearance().getItems().stream()
                .filter(pv -> "BackColor".equals(pv.getParameter().getValue()))
                .findFirst().orElseThrow();
        assertInstanceOf(ColorValue.class, firstParam.getValues().get(0));
        ColorValue cv = (ColorValue) firstParam.getValues().get(0);
        assertInstanceOf(ColorRef.class, cv.getValue());
        assertSame(accentStyleColor, ((ColorRef) cv.getValue()).getColor());

        assertTrue(FormSettings.describe(form, patch, true, null, null, colors).isEmpty());

        // Russian and plural aliases resolve to the exact same StyleItem reference (idempotent).
        Map<String, Object> ruAliasPatch = Map.of("conditionalAppearance", List.of(Map.of(
                "use", true,
                "fields", List.of("Amount", "Status"),
                "filter", List.of(
                        Map.of("field", "Object.Amount", "comparison", "Less", "value", 0),
                        Map.of("field", "Object.Comment", "comparison", "NotFilled", "use", false)
                ),
                "appearance", Map.of("BackColor", "ЦветаСтиля.HighlightRow", "TextColor", "#CC0011")
        )));
        assertTrue(FormSettings.describe(form, ruAliasPatch, true, null, null, colors).isEmpty());

        Map<String, Object> pluralAliasPatch = Map.of("conditionalAppearance", List.of(Map.of(
                "use", true,
                "fields", List.of("Amount", "Status"),
                "filter", List.of(
                        Map.of("field", "Object.Amount", "comparison", "Less", "value", 0),
                        Map.of("field", "Object.Comment", "comparison", "NotFilled", "use", false)
                ),
                "appearance", Map.of("BackColor", "StyleColors.HighlightRow", "TextColor", "#CC0011")
        )));
        assertTrue(FormSettings.describe(form, pluralAliasPatch, true, null, null, colors).isEmpty());

        // Changing ONLY the filter must be detected by describe().
        Map<String, Object> changedFilterPatch = Map.of("conditionalAppearance", List.of(Map.of(
                "use", true,
                "fields", List.of("Amount", "Status"),
                "filter", List.of(
                        Map.of("field", "Object.Amount", "comparison", "LessOrEqual", "value", 100)
                ),
                "appearance", Map.of("BackColor", "StyleItem.HighlightRow", "TextColor", "#CC0011")
        )));
        var filterDiff = FormSettings.describe(form, changedFilterPatch, true, null, null, colors);
        assertTrue(filterDiff.containsKey("conditionalAppearance"));
        FormSettings.apply(form, changedFilterPatch, true, null, null, colors);
        assertTrue(FormSettings.describe(form, changedFilterPatch, true, null, null, colors).isEmpty());

        // Auto and style:<compositeId> also round-trip cleanly.
        Map<String, Object> autoAndCompositePatch = Map.of("conditionalAppearance", List.of(Map.of(
                "fields", List.of("Amount"),
                "appearance", Map.of("BackColor", "Auto", "TextColor", "style:10")
        )));
        FormSettings.apply(form, autoAndCompositePatch, true, null, null, colors);
        assertTrue(FormSettings.describe(form, autoAndCompositePatch, true, null, null, colors).isEmpty());

        // Invalid color value reports accepted formats clearly.
        IllegalArgumentException badColor = assertThrows(IllegalArgumentException.class, () -> FormSettings.describe(
                form,
                Map.of("conditionalAppearance", List.of(Map.of(
                        "fields", List.of("Amount"),
                        "appearance", Map.of("BackColor", "NotAColor")
                ))),
                true, null, null, colors));
        assertTrue(badColor.getMessage().contains("StyleItem.<Name>"));
        assertTrue(badColor.getMessage().contains("#RRGGBB"));
        assertTrue(badColor.getMessage().contains("style:<compositeId>"));

        // Reference documents the filter and StyleItem schema explicitly.
        Map<String, Object> caRef = FormSettings.reference(form).stream()
                .filter(e -> "conditionalAppearance".equals(e.get("name")))
                .findFirst().orElseThrow();
        String note = String.valueOf(caRef.get("note"));
        assertTrue(note.contains("filter?: [{field, comparison, value?, use?}]"));
        assertTrue(note.contains("StyleItem.<Name>"));
    }
}
