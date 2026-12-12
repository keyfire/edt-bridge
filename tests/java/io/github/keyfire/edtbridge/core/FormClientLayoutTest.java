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
package io.github.keyfire.edtbridge.core;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class FormClientLayoutTest {

    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> children(Map<String, Object> node) {
        return (List<Map<String, Object>>) node.get("children");
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> find(Map<String, Object> node, String name) {
        if (name.equals(node.get("name"))) {
            return node;
        }
        Object kids = node.get("children");
        if (kids instanceof List<?> list) {
            for (Object child : list) {
                if (child instanceof Map<?, ?> map) {
                    Map<String, Object> found = find((Map<String, Object>) map, name);
                    if (found != null) {
                        return found;
                    }
                }
            }
        }
        return null;
    }

    private static FormClientLayout.StandardCommandSpec stdCmd(String name, boolean important, boolean def) {
        FormClientLayout.StandardCommandSpec s = new FormClientLayout.StandardCommandSpec();
        s.name = name;
        s.important = important;
        s.defaultCommand = def;
        s.userVisible = true;
        return s;
    }

    @Test
    void partitionsFormCommandsIntoTopAndBottomInV85AndSingleTopBarInTaxi() {
        FormClientLayout.FormSpec spec = new FormClientLayout.FormSpec();
        spec.languageCode = "ru";
        spec.autoCommandBar = new FormClientLayout.CommandBarSpec();
        spec.autoCommandBar.name = "ФормаКоманднаяПанель";
        spec.autoCommandBar.autoFill = true;

        FormClientLayout.ItemSpec runBtn = new FormClientLayout.ItemSpec();
        runBtn.kind = "Button";
        runBtn.name = "Выполнить";
        runBtn.writtenTitle = "Выполнить";
        runBtn.defaultButton = true;
        runBtn.buttonImportance = "Main";
        runBtn.command = new FormClientLayout.CommandBindingSpec();
        runBtn.command.source = "FormCommand";
        runBtn.command.name = "Выполнить";
        spec.autoCommandBar.items.add(runBtn);

        FormClientLayout.ItemSpec extraBtn = new FormClientLayout.ItemSpec();
        extraBtn.kind = "Button";
        extraBtn.name = "Проверить";
        extraBtn.writtenTitle = "Проверить";
        extraBtn.buttonImportance = "Normal";
        extraBtn.command = new FormClientLayout.CommandBindingSpec();
        extraBtn.command.source = "FormCommand";
        extraBtn.command.name = "Проверить";
        spec.autoCommandBar.items.add(extraBtn);

        spec.standardCommands.add(stdCmd("WriteAndClose", true, true));
        spec.standardCommands.add(stdCmd("Create", true, false));
        spec.standardCommands.add(stdCmd("Help", true, false));
        // Dialog-return standard commands are never auto-filled into Form.autoCommandBar.
        spec.standardCommands.add(stdCmd("Close", true, false));
        spec.standardCommands.add(stdCmd("Yes", true, false));
        spec.standardCommands.add(stdCmd("No", true, false));
        spec.standardCommands.add(stdCmd("OK", true, false));
        spec.standardCommands.add(stdCmd("Cancel", true, false));
        spec.standardCommands.add(stdCmd("Abort", true, false));
        spec.standardCommands.add(stdCmd("Ignore", true, false));
        spec.standardCommands.add(stdCmd("Retry", true, false));

        FormClientLayout.BuildResult v85 = FormClientLayout.build(spec, true);
        assertFalse(v85.truncated);
        List<Map<String, Object>> rootKids = children(v85.lay);
        assertEquals(3, rootKids.size());
        assertEquals("FormTop", rootKids.get(0).get("location"));
        assertEquals("$scrl", rootKids.get(1).get("name"));
        assertEquals("FormBottom", rootKids.get(2).get("location"));

        List<Map<String, Object>> topCmds = children(rootKids.get(0));
        List<Map<String, Object>> bottomCmds = children(rootKids.get(2));
        assertTrue(topCmds.stream().anyMatch(c -> "Проверить".equals(c.get("name"))));
        assertTrue(topCmds.stream().anyMatch(c -> "Создать".equals(c.get("title"))));
        assertTrue(bottomCmds.stream().anyMatch(c -> "Выполнить".equals(c.get("name"))));
        assertTrue(bottomCmds.stream().anyMatch(c -> "Записать и закрыть".equals(c.get("title"))));
        assertFalse(bottomCmds.stream().anyMatch(c -> "Закрыть".equals(c.get("title")) || "Да".equals(c.get("title"))));

        FormClientLayout.BuildResult taxi = FormClientLayout.build(spec, false);
        List<Map<String, Object>> taxiKids = children(taxi.lay);
        assertEquals(2, taxiKids.size());
        assertEquals("FormTop", taxiKids.get(0).get("location"));
        assertEquals("$scrl", taxiKids.get(1).get("name"));
        assertEquals(5, children(taxiKids.get(0)).size());
    }

    @Test
    void explicitStandardButtonPreventsDuplicateAutoFilledCommand() {
        FormClientLayout.FormSpec spec = new FormClientLayout.FormSpec();
        spec.languageCode = "en";
        spec.autoCommandBar = new FormClientLayout.CommandBarSpec();
        spec.autoCommandBar.name = "Bar";
        spec.autoCommandBar.autoFill = true;

        FormClientLayout.ItemSpec customSave = new FormClientLayout.ItemSpec();
        customSave.kind = "Button";
        customSave.name = "CustomSave";
        customSave.writtenTitle = "Save now";
        customSave.defaultButton = true;
        customSave.command = new FormClientLayout.CommandBindingSpec();
        customSave.command.source = "standard";
        customSave.command.name = "WriteAndClose";
        spec.autoCommandBar.items.add(customSave);
        spec.standardCommands.add(stdCmd("WriteAndClose", true, true));

        FormClientLayout.BuildResult res = FormClientLayout.build(spec, false);
        List<Map<String, Object>> cmds = children(children(res.lay).get(0));
        assertEquals(1, cmds.size());
        assertEquals("Save now", cmds.get(0).get("title"));
    }

    @Test
    void buildsPagesGroupsFieldsControlsAndPropagatesReadOnlyAndDisabled() {
        FormClientLayout.FormSpec spec = new FormClientLayout.FormSpec();
        spec.languageCode = "ru";

        FormClientLayout.ItemSpec pages = new FormClientLayout.ItemSpec();
        pages.kind = "FormGroup";
        pages.itemType = "Pages";
        pages.name = "Страницы";
        pages.groupRepresentation = "TabsOnLeftHorizontal";

        FormClientLayout.ItemSpec page1 = new FormClientLayout.ItemSpec();
        page1.kind = "FormGroup";
        page1.itemType = "Page";
        page1.name = "Основное";
        page1.title = "Основное";
        page1.extendedTooltip = "Справка по странице";

        FormClientLayout.ItemSpec card = new FormClientLayout.ItemSpec();
        card.kind = "FormGroup";
        card.itemType = "UsualGroup";
        card.name = "Карточка";
        card.title = "Параметры";
        card.showTitle = true;
        card.showAsCard = true;
        card.verticalSpacing = "Half";
        card.readOnly = true;
        card.enabled = false;

        FormClientLayout.ItemSpec input = new FormClientLayout.ItemSpec();
        input.kind = "FormField";
        input.itemType = "InputField";
        input.name = "ДатаНачала";
        input.title = "Дата начала";
        input.dataPath = "Объект.ДатаНачала";
        input.valueKind = "date";
        input.width = 10;
        input.markRequiredComplete = true;
        input.choiceButton = true;
        input.openButton = true;
        input.showExtendedTooltipButton = true;
        input.extendedTooltip = "Укажите дату";
        card.children.add(input);

        FormClientLayout.ItemSpec switcher = new FormClientLayout.ItemSpec();
        switcher.kind = "FormField";
        switcher.itemType = "CheckBoxField";
        switcher.checkBoxKind = "Switcher";
        switcher.name = "Использовать";
        switcher.title = "Использовать";
        card.children.add(switcher);

        FormClientLayout.ItemSpec radio = new FormClientLayout.ItemSpec();
        radio.kind = "FormField";
        radio.itemType = "RadioButtonField";
        radio.radioButtonsType = "Tumbler";
        radio.name = "Режим";
        radio.title = "Режим";
        radio.choiceItems.add(new FormClientLayout.ChoiceItemSpec("Быстрый"));
        radio.choiceItems.add(new FormClientLayout.ChoiceItemSpec("Полный"));
        card.children.add(radio);

        FormClientLayout.ItemSpec btn = new FormClientLayout.ItemSpec();
        btn.kind = "Button";
        btn.itemType = "UsualButton";
        btn.name = "Проверить";
        btn.writtenTitle = "Проверить";
        btn.buttonImportance = "Normal";
        card.children.add(btn);

        FormClientLayout.ItemSpec link = new FormClientLayout.ItemSpec();
        link.kind = "Decoration";
        link.itemType = "Label";
        link.name = "СсылкаПомощь";
        link.title = "Подробнее";
        link.hyperlink = true;
        card.children.add(link);

        page1.children.add(card);
        pages.children.add(page1);
        spec.items.add(pages);

        FormClientLayout.BuildResult res = FormClientLayout.build(spec, true);
        assertFalse(res.truncated);

        Map<String, Object> pagesNode = find(res.lay, "Страницы");
        assertNotNull(pagesNode);
        assertEquals("HippoLayPages", pagesNode.get("_c"));
        assertEquals("TabsOnLeftHorizontal", pagesNode.get("representation"));

        Map<String, Object> pageTip = find(res.lay, "Основное#extTooltipBtn");
        assertNotNull(pageTip);
        assertEquals("Справка по странице", pageTip.get("extTooltip"));

        Map<String, Object> cardNode = find(res.lay, "Карточка");
        assertNotNull(cardNode);
        assertEquals(Boolean.TRUE, cardNode.get("showAsCard"));
        assertEquals(Boolean.TRUE, cardNode.get("showTitle"));
        assertEquals("Half", cardNode.get("verticalSpacing"));

        Map<String, Object> editNode = find(res.lay, "ДатаНачала");
        assertNotNull(editNode);
        assertEquals("HippoLayEdit", editNode.get("_c"));
        assertEquals(Boolean.TRUE, editNode.get("groupReadOnly"));
        assertEquals(Boolean.FALSE, editNode.get("groupEnabled"));
        assertEquals(Boolean.TRUE, editNode.get("markRequiredComplete"));
        assertNotNull(find(res.lay, "ДатаНачала#extTooltipBtn"));

        Map<String, Object> swNode = find(res.lay, "Использовать");
        assertNotNull(swNode);
        assertEquals("HippoLaySwitcher", swNode.get("_c"));
        assertEquals(Boolean.FALSE, swNode.get("groupEnabled"));

        Map<String, Object> tumblerNode = find(res.lay, "Режим");
        assertNotNull(tumblerNode);
        assertEquals("HippoLayTumbler", tumblerNode.get("_c"));

        Map<String, Object> btnNode = find(res.lay, "Проверить");
        assertNotNull(btnNode);
        assertEquals("HippoLayButton", btnNode.get("_c"));
        assertEquals("Normal", btnNode.get("buttonImportance"));

        Map<String, Object> decoNode = find(res.lay, "СсылкаПомощь");
        assertNotNull(decoNode);
        assertEquals("HippoLayStaticText", decoNode.get("_c"));
        assertEquals(Boolean.TRUE, decoNode.get("hyperlink"));
    }

    @Test
    void buildsTableWithColumnGroupsCommandBarAndSearchString() {
        FormClientLayout.FormSpec spec = new FormClientLayout.FormSpec();
        spec.languageCode = "ru";

        FormClientLayout.ItemSpec tbl = new FormClientLayout.ItemSpec();
        tbl.kind = "Table";
        tbl.name = "СписокТоваров";
        tbl.dataPath = "Объект.Товары";
        tbl.tableRepresentation = "Tree";
        tbl.selectionMode = "SingleRow";
        tbl.showHorLines = false;
        tbl.hasSearchStringInBar = true;
        tbl.standardCommands.add(stdCmd("Add", true, false));
        tbl.standardCommands.add(stdCmd("Delete", false, false));

        FormClientLayout.ItemSpec colGrp = new FormClientLayout.ItemSpec();
        colGrp.kind = "FormGroup";
        colGrp.itemType = "ColumnGroup";
        colGrp.name = "ГруппаКолонок";
        colGrp.title = "Свойства";
        colGrp.columnGrouping = "InCell";
        colGrp.showInHeader = true;

        FormClientLayout.ItemSpec chkCol = new FormClientLayout.ItemSpec();
        chkCol.kind = "FormField";
        chkCol.itemType = "CheckBoxField";
        chkCol.name = "Пометка";
        chkCol.showInHeader = false;
        colGrp.children.add(chkCol);

        FormClientLayout.ItemSpec nameCol = new FormClientLayout.ItemSpec();
        nameCol.kind = "FormField";
        nameCol.itemType = "InputField";
        nameCol.name = "Номенклатура";
        nameCol.title = "Номенклатура";
        nameCol.dataPath = "Объект.Товары.Номенклатура";
        nameCol.cellHyperlink = true;
        colGrp.children.add(nameCol);

        tbl.children.add(colGrp);
        spec.items.add(tbl);

        FormClientLayout.BuildResult res = FormClientLayout.build(spec, true);
        Map<String, Object> grid = find(res.lay, "СписокТоваров");
        assertNotNull(grid);
        assertEquals("HippoLayTable", grid.get("_c"));
        assertEquals("Tree", grid.get("representation"));
        assertEquals("SingleRow", grid.get("rowsSelectionMode"));
        assertEquals(Boolean.FALSE, grid.get("showHorLines"));

        Map<String, Object> bar = find(res.lay, "СписокТоваровКоманднаяПанель");
        assertNotNull(bar);
        assertEquals("HippoLayCommandBar", bar.get("_c"));
        assertNotNull(find(bar, "СписокТоваровСтрокаПоиска"));

        Map<String, Object> grpNode = find(grid, "ГруппаКолонок");
        assertNotNull(grpNode);
        assertEquals("HippoLayTableColumnsGroup", grpNode.get("_c"));
        assertEquals("InCell", grpNode.get("grouping"));

        Map<String, Object> chkNode = find(grpNode, "Пометка");
        assertNotNull(chkNode);
        assertEquals("Check", chkNode.get("columnMode"));
        assertEquals(Boolean.FALSE, chkNode.get("showInHeader"));

        Map<String, Object> nameNode = find(grpNode, "Номенклатура");
        assertNotNull(nameNode);
        assertEquals(Boolean.TRUE, nameNode.get("cellHyperlink"));
    }

    @Test
    void respectsNodeCapAndReportsTruncation() {
        FormClientLayout.FormSpec spec = new FormClientLayout.FormSpec();
        for (int i = 0; i < 10; i++) {
            FormClientLayout.ItemSpec f = new FormClientLayout.ItemSpec();
            f.kind = "FormField";
            f.itemType = "InputField";
            f.name = "Field" + i;
            f.title = "Field " + i;
            spec.items.add(f);
        }
        FormClientLayout.BuildResult res = FormClientLayout.build(spec, true, 5);
        assertTrue(res.truncated);
        assertNotNull(res.lay);
        assertNull(find(res.lay, "Field9"));
    }

    @Test
    void hidesUntitledGroupsNormalizesAutoScreenTypeSensitiveAndPropagatesStretch() {
        FormClientLayout.FormSpec spec = new FormClientLayout.FormSpec();
        spec.languageCode = "ru";

        FormClientLayout.ItemSpec mainRow = new FormClientLayout.ItemSpec();
        mainRow.kind = "FormGroup";
        mainRow.itemType = "UsualGroup";
        mainRow.name = "MainRow";
        mainRow.title = "Main row";
        mainRow.showTitle = false;
        mainRow.childrenGrouping = "AlwaysHorizontal";

        FormClientLayout.ItemSpec leftWrap = new FormClientLayout.ItemSpec();
        leftWrap.kind = "FormGroup";
        leftWrap.itemType = "UsualGroup";
        leftWrap.name = "LeftWrap";
        leftWrap.title = "Left wrap";
        leftWrap.showTitle = false;

        FormClientLayout.ItemSpec pages = new FormClientLayout.ItemSpec();
        pages.kind = "FormGroup";
        pages.itemType = "Pages";
        pages.name = "Pages";

        FormClientLayout.ItemSpec pMain = new FormClientLayout.ItemSpec();
        pMain.kind = "FormGroup";
        pMain.itemType = "Page";
        pMain.name = "PageMain";
        pMain.title = "Main";

        FormClientLayout.ItemSpec cols = new FormClientLayout.ItemSpec();
        cols.kind = "FormGroup";
        cols.itemType = "UsualGroup";
        cols.name = "FormColumns";
        cols.title = "Form columns";
        cols.showTitle = false;
        cols.childrenGrouping = "AutoScreenTypeSensitive";

        FormClientLayout.ItemSpec colLeft = new FormClientLayout.ItemSpec();
        colLeft.kind = "FormGroup";
        colLeft.itemType = "UsualGroup";
        colLeft.name = "ColLeft";
        colLeft.title = "Left column";
        colLeft.showTitle = false;
        colLeft.horizontalStretch = Boolean.FALSE;

        FormClientLayout.ItemSpec field = new FormClientLayout.ItemSpec();
        field.kind = "FormField";
        field.itemType = "InputField";
        field.name = "Code";
        field.title = "Code";
        colLeft.children.add(field);
        cols.children.add(colLeft);
        pMain.children.add(cols);

        FormClientLayout.ItemSpec pHidden = new FormClientLayout.ItemSpec();
        pHidden.kind = "FormGroup";
        pHidden.itemType = "Page";
        pHidden.name = "PageHidden";
        pHidden.title = "Hidden";
        pHidden.visible = false;

        pages.children.add(pMain);
        pages.children.add(pHidden);
        leftWrap.children.add(pages);
        mainRow.children.add(leftWrap);
        spec.items.add(mainRow);

        FormClientLayout.BuildResult res = FormClientLayout.build(spec, true);
        assertFalse(res.truncated);

        Map<String, Object> mainNode = find(res.lay, "MainRow");
        assertNotNull(mainNode);
        assertNull(mainNode.get("showTitle"));
        assertNull(find(mainNode, "MainRow#title"));
        assertEquals(Boolean.TRUE, mainNode.get("horStretchable"));

        Map<String, Object> leftNode = find(res.lay, "LeftWrap");
        assertNotNull(leftNode);
        assertNull(leftNode.get("showTitle"));
        assertEquals(Boolean.TRUE, leftNode.get("horStretchable"));
        assertEquals("Any", leftNode.get("stretchableMode"));

        Map<String, Object> colsNode = find(res.lay, "FormColumns");
        assertNotNull(colsNode);
        assertEquals("HorizontalIfPossible", colsNode.get("childrenGrouping"));
        assertNull(colsNode.get("showTitle"));

        Map<String, Object> colLeftNode = find(res.lay, "ColLeft");
        assertNotNull(colLeftNode);
        assertEquals(Boolean.FALSE, colLeftNode.get("horStretchable"));

        Map<String, Object> hiddenPage = find(res.lay, "PageHidden");
        assertNotNull(hiddenPage);
        assertEquals(Boolean.FALSE, hiddenPage.get("visible"));
    }

    @Test
    void tableColumnsPreserveMaxWidthAndAutoMaxWidth() {
        FormClientLayout.FormSpec spec = new FormClientLayout.FormSpec();
        FormClientLayout.ItemSpec table = new FormClientLayout.ItemSpec();
        table.kind = "Table";
        table.name = "Results";
        FormClientLayout.ItemSpec col = new FormClientLayout.ItemSpec();
        col.kind = "FormField";
        col.itemType = "InputField";
        col.name = "ResultsRef";
        col.title = "Item";
        col.width = 140;
        col.maxWidth = 30;
        col.autoMaxWidth = Boolean.TRUE;
        table.children.add(col);
        spec.items.add(table);

        FormClientLayout.BuildResult res = FormClientLayout.build(spec, true);
        Map<String, Object> colNode = find(res.lay, "ResultsRef");
        assertNotNull(colNode);
        assertEquals(140, colNode.get("width"));
        assertEquals(30, colNode.get("maxWidth"));
        assertEquals(Boolean.TRUE, colNode.get("autoMaxWidth"));
    }
}
