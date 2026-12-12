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
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import com._1c.g5.v8.dt.dcs.model.core.DataCompositionSortDirection;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionComparisonType;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionFilterItem;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionOrderItem;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionSettings;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionSettingsItemViewMode;
import com._1c.g5.v8.dt.dcs.util.DcsUtil;
import com._1c.g5.v8.dt.form.model.DynamicListExtInfo;
import com._1c.g5.v8.dt.form.model.FormAttribute;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.metadata.dbview.DbViewDef;
import com._1c.g5.v8.dt.metadata.dbview.DbViewFactory;
import io.github.keyfire.edtbridge.core.DcsCheck;

class DynamicListWriteTest {

    @Test
    void defaultListSettingsCarryTheFourStandardUserSettingIdsInNormalViewMode() {
        DataCompositionSettings settings = DcsUtil.createDefaultDataCompositionSettings();
        assertNotNull(settings);
        assertNotNull(settings.getFilter());
        assertEquals("dfcece9d-5077-440b-b6b3-45a5cb4538eb", settings.getFilter().getUserSettingID());
        assertEquals(DataCompositionSettingsItemViewMode.NORMAL, settings.getFilter().getViewMode());

        assertNotNull(settings.getOrder());
        assertEquals("88619765-ccb3-46c6-ac52-38e9c992ebd4", settings.getOrder().getUserSettingID());
        assertEquals(DataCompositionSettingsItemViewMode.NORMAL, settings.getOrder().getViewMode());

        assertNotNull(settings.getConditionalAppearance());
        assertEquals("b75fecce-942b-4aed-abc9-e6a02e460fb3",
                settings.getConditionalAppearance().getUserSettingID());
        assertEquals(DataCompositionSettingsItemViewMode.NORMAL,
                settings.getConditionalAppearance().getViewMode());

        assertEquals("911b6018-f537-43e8-a417-da56b22f9aec", settings.getItemsUserSettingID());
        assertEquals(DataCompositionSettingsItemViewMode.NORMAL, settings.getItemsViewMode());
    }

    @Test
    void populateDynamicListExtInfoAppliesFlagsMainTableAndQuery() {
        DynamicListExtInfo extInfo = FormFactory.eINSTANCE.createDynamicListExtInfo();
        DbViewDef table = DbViewFactory.eINSTANCE.createDbViewTableDef();
        table.setName("Document.Order");

        FormWriteGateway.populateDynamicListExtInfo(extInfo, table, true, "SELECT Ref FROM Document.Order", false);

        assertTrue(extInfo.isDynamicDataRead());
        assertTrue(extInfo.isAutoFillAvailableFields());
        assertFalse(extInfo.isAutoSaveUserSettings());
        assertTrue(extInfo.isGetInvisibleFieldPresentations());
        assertSame(table, extInfo.getMainTable());
        assertTrue(extInfo.isCustomQuery());
        assertEquals("SELECT Ref FROM Document.Order", extInfo.getQueryText());
    }

    @Test
    void recognizesDynamicListTypesAndValidatesDynamicListOptions() {
        assertTrue(FormWriteGateway.isDynamicListType("DynamicList"));
        assertTrue(FormWriteGateway.isDynamicListType(" ДинамическийСписок "));
        assertFalse(FormWriteGateway.isDynamicListType("DynamicList, String"));
        assertFalse(FormWriteGateway.isDynamicListType("Строка(100)"));

        var withMainTable = new FormWriteGateway.DynamicListOptions("Document.Order", null, null, null);
        assertNull(FormWriteGateway.dynamicListOptionsProblem(withMainTable, true, false));
        assertNull(FormWriteGateway.dynamicListOptionsProblem(FormWriteGateway.DynamicListOptions.EMPTY, false, true));

        String nonDynamic = FormWriteGateway.dynamicListOptionsProblem(withMainTable, false, false);
        assertNotNull(nonDynamic);
        assertTrue(nonDynamic.contains("DynamicList"), nonDynamic);

        String onColumn = FormWriteGateway.dynamicListOptionsProblem(withMainTable, true, true);
        assertNotNull(onColumn);
        assertTrue(onColumn.contains("column"), onColumn);

        String blankTable = FormWriteGateway.dynamicListOptionsProblem(
                new FormWriteGateway.DynamicListOptions("   ", null, null, null), true, false);
        assertNotNull(blankTable);
        assertTrue(blankTable.contains("blank"), blankTable);

        String conflictQuery = FormWriteGateway.dynamicListOptionsProblem(
                new FormWriteGateway.DynamicListOptions(null, Boolean.FALSE, "SELECT 1", null), true, false);
        assertNotNull(conflictQuery);
        assertTrue(conflictQuery.contains("customQuery=false"), conflictQuery);

        assertNull(FormWriteGateway.dynamicListOptionsProblem(
                new FormWriteGateway.DynamicListOptions(null, null, "SELECT 1", Boolean.FALSE), true, false));
    }

    @Test
    void modifyDynamicListUpdatesMainTableCustomQueryQueryTextAndAutoSave() {
        DynamicListExtInfo extInfo = FormFactory.eINSTANCE.createDynamicListExtInfo();
        DbViewDef first = DbViewFactory.eINSTANCE.createDbViewTableDef();
        first.setName("Catalog.Products");
        DbViewDef second = DbViewFactory.eINSTANCE.createDbViewTableDef();
        second.setName("Document.Order");
        FormWriteGateway.populateDynamicListExtInfo(extInfo, first, false, null, true);

        // Passing non-blank queryText automatically enables customQuery=true and preserves mainTable when omitted.
        DynamicListSettingsEdits.applyDynamicListModify(extInfo, null, false, null, "SELECT Ref FROM Catalog.Products", false);
        assertSame(first, extInfo.getMainTable());
        assertTrue(extInfo.isCustomQuery());
        assertEquals("SELECT Ref FROM Catalog.Products", extInfo.getQueryText());
        assertFalse(extInfo.isAutoSaveUserSettings());

        // Switching mainTable and turning customQuery off clears queryText.
        DynamicListSettingsEdits.applyDynamicListModify(extInfo, second, false, false, null, true);
        assertSame(second, extInfo.getMainTable());
        assertFalse(extInfo.isCustomQuery());
        assertNull(extInfo.getQueryText());
        assertTrue(extInfo.isAutoSaveUserSettings());

        // Clearing mainTable explicitly with empty string removes it.
        DynamicListSettingsEdits.applyDynamicListModify(extInfo, null, true, true, "SELECT 1", null);
        assertNull(extInfo.getMainTable());
        assertTrue(extInfo.isCustomQuery());
        assertEquals("SELECT 1", extInfo.getQueryText());

        // Validation rejects whitespace-only mainTable and customQuery=false + queryText.
        assertNotNull(FormWriteGateway.dynamicListModifyProblem(
                new FormWriteGateway.DynamicListOptions("   ", null, null, null)));
        assertNull(FormWriteGateway.dynamicListModifyProblem(
                new FormWriteGateway.DynamicListOptions("", null, null, null)));
        assertNotNull(FormWriteGateway.dynamicListModifyProblem(
                new FormWriteGateway.DynamicListOptions(null, Boolean.FALSE, "SELECT 1", null)));
    }

    @Test
    void structuredListSettingsOrderAndFilterApplyAndSummarizeOnFormGateway() {
        DataCompositionSettings settings = DcsUtil.createDefaultDataCompositionSettings();
        DynamicListSettingsEdits.Patch patch = DynamicListSettingsEdits.parse(Map.of(
                "order", List.of(
                        Map.of("field", "Date", "direction", "Desc"),
                        Map.of("field", "Number", "direction", "Asc", "use", false)),
                "filter", List.of(
                        Map.of("field", "Posted", "comparison", "Equal", "value", true),
                        Map.of("field", "Code", "comparison", "Filled"),
                        Map.of("field", "Amount", "comparison", "InList",
                                "value", List.of(new BigDecimal("10"), new BigDecimal("20"))))));
        DynamicListSettingsEdits.apply(settings, patch);

        assertEquals(2, settings.getOrder().getItems().size());
        DataCompositionOrderItem firstOrder = (DataCompositionOrderItem) settings.getOrder().getItems().get(0);
        assertEquals("Date", firstOrder.getField().getValue());
        assertEquals(DataCompositionSortDirection.DESC, firstOrder.getOrderType());
        assertTrue(firstOrder.isUse());
        DataCompositionOrderItem secondOrder = (DataCompositionOrderItem) settings.getOrder().getItems().get(1);
        assertFalse(secondOrder.isUse());

        assertEquals(3, settings.getFilter().getItems().size());
        DataCompositionFilterItem firstFilter = (DataCompositionFilterItem) settings.getFilter().getItems().get(0);
        assertEquals(DataCompositionComparisonType.EQUAL, firstFilter.getComparisonType());
        assertEquals(1, firstFilter.getRight().size());
        DataCompositionFilterItem filledFilter = (DataCompositionFilterItem) settings.getFilter().getItems().get(1);
        assertEquals(DataCompositionComparisonType.FILLED, filledFilter.getComparisonType());
        assertTrue(filledFilter.getRight().isEmpty());
        DataCompositionFilterItem inListFilter = (DataCompositionFilterItem) settings.getFilter().getItems().get(2);
        assertEquals(2, inListFilter.getRight().size());

        FormAttribute attr = FormFactory.eINSTANCE.createFormAttribute();
        attr.setName("Список");
        DynamicListExtInfo extInfo = FormFactory.eINSTANCE.createDynamicListExtInfo();
        extInfo.setAutoSaveUserSettings(false);
        extInfo.setListSettings(settings);
        attr.setExtInfo(extInfo);

        FormGateway.FormAttr read = FormGateway.attributeOf(attr, FormGateway.DEFAULT_QUERY_LIMIT);
        assertEquals(Boolean.FALSE, read.dynamicList.autoSaveUserSettings);
        assertNotNull(read.dynamicList.listSettings);
        assertEquals("Attributes/Список/ExtInfo/ListSettings.dcss", read.dynamicList.listSettings.get("path"));
        assertEquals(2, ((List<?>) read.dynamicList.listSettings.get("order")).size());
        assertEquals(3, ((List<?>) read.dynamicList.listSettings.get("filter")).size());

        // Single-element InList stays a list in summarize (not collapsed to scalar).
        DynamicListSettingsEdits.apply(settings, DynamicListSettingsEdits.parse(Map.of(
                "filter", List.of(Map.of("field", "Code", "comparison", "InList", "value", List.of("A"))))));
        Map<String, Object> singleSummary = DynamicListSettingsEdits.summarize("Список", settings);
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> singleFilters = (List<Map<String, Object>>) singleSummary.get("filter");
        assertEquals(List.of("A"), singleFilters.get(0).get("value"));

        // Clearing order leaves filter untouched.
        DynamicListSettingsEdits.apply(settings, DynamicListSettingsEdits.parse(Map.of("order", List.of())));
        assertTrue(settings.getOrder().getItems().isEmpty());
        assertEquals(1, settings.getFilter().getItems().size());

        // Validation catches bad sections, bad comparison, value on Filled, missing value on Equal.
        assertThrows(IllegalArgumentException.class, () -> DynamicListSettingsEdits.parse(Map.of()));
        assertThrows(IllegalArgumentException.class, () -> DynamicListSettingsEdits.parse(Map.of("unknown", List.of())));
        assertThrows(IllegalArgumentException.class, () -> DynamicListSettingsEdits.parse(Map.of(
                "filter", List.of(Map.of("field", "Code", "comparison", "Filled", "value", "X")))));
        assertThrows(IllegalArgumentException.class, () -> DynamicListSettingsEdits.parse(Map.of(
                "filter", List.of(Map.of("field", "Code", "comparison", "Equal")))));
    }

    @Test
    void readAndReplaceDcsSupportsDynamicListSettingsTargetWithValidation() {
        String initial = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
                + "<Settings xmlns=\"" + DcsCheck.SETTINGS_NS + "\"/>\n";
        String updated = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
                + "<Settings xmlns=\"" + DcsCheck.SETTINGS_NS + "\" "
                + "xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\">\n"
                + "\t<order>\n\t\t<item xsi:type=\"OrderItemField\">\n\t\t\t<field>Date</field>\n"
                + "\t\t\t<orderType>Desc</orderType>\n\t\t</item>\n\t</order>\n"
                + "</Settings>\n";
        String[] disk = { initial };
        long[] stamp = { 1L };
        String[] seenLanguage = { null };
        HtmlTemplateGateway gateway = new HtmlTemplateGateway(new HtmlTemplateGateway.Access() {
            @Override
            public HtmlTemplateGateway.Target resolve(String projectName, String fqn, String language) {
                seenLanguage[0] = language;
                String path = "src/Catalogs/Products/Forms/ListForm/Attributes/Список/ExtInfo/ListSettings.dcss";
                return new HtmlTemplateGateway.Target(projectName, fqn, "uuid-1", "LIST_SETTINGS",
                        language, List.of(language), Map.of(language, path), null, null, null);
            }
            @Override
            public HtmlTemplateGateway.Source read(HtmlTemplateGateway.Target target) {
                return new HtmlTemplateGateway.Source(disk[0], stamp[0], "UTF-8");
            }
            @Override public void requireSaved(HtmlTemplateGateway.Target target, String source) { }
            @Override public void requireWritable(HtmlTemplateGateway.Target target) { }
            @Override public void exclusive(HtmlTemplateGateway.Target target, Runnable op) { op.run(); }
            @Override
            public void write(HtmlTemplateGateway.Target target, byte[] bytes) {
                disk[0] = new String(bytes, StandardCharsets.UTF_8);
                stamp[0]++;
            }
            @Override
            public DcsCheck.Problem unreadableSchema(HtmlTemplateGateway.Target target, String text) {
                return text.contains("TRIGGER_EDT_ERROR")
                        ? new DcsCheck.Problem("error", "EDT cannot read the list settings: invalid element", 3, 2)
                        : null;
            }
        });

        String targetFqn = "Catalog.Products.Form.ListForm.Attribute.Список";
        var read = gateway.readSchema("Demo", targetFqn);
        assertTrue(read.ok, read.message);
        assertEquals(HtmlTemplateGateway.LIST_SETTINGS, seenLanguage[0]);
        assertEquals(initial, read.text);

        // Wrong root is flagged invalid on dry-run and refused on apply.
        var badDry = gateway.replaceSchema("Demo", targetFqn, "<DataCompositionSchema/>", null, false, false);
        assertTrue(badDry.ok);
        assertFalse(badDry.valid);
        var badApply = gateway.replaceSchema("Demo", targetFqn, "<DataCompositionSchema/>", read.sourceHash, true, true);
        assertFalse(badApply.ok);
        assertTrue(badApply.message.contains("list settings"), badApply.message);
        assertFalse(badApply.message.contains("this schema"), badApply.message);
        assertEquals(initial, disk[0]);

        // Structural Settings error (even when EDT reader does not throw) also refuses apply=true.
        String badStruct = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
                + "<Settings xmlns=\"" + DcsCheck.SETTINGS_NS + "\">\n"
                + "\t<unknownSection/>\n"
                + "</Settings>\n";
        var structDry = gateway.replaceSchema("Demo", targetFqn, badStruct, null, false, false);
        assertTrue(structDry.ok);
        assertFalse(structDry.valid);
        var structApply = gateway.replaceSchema("Demo", targetFqn, badStruct, read.sourceHash, true, true);
        assertFalse(structApply.ok);
        assertTrue(structApply.message.contains("list settings"), structApply.message);
        assertEquals(initial, disk[0]);

        // Valid Settings XML applies cleanly with expectedHash and force=true.
        var applied = gateway.replaceSchema("Demo", targetFqn, updated, read.sourceHash, true, true);
        assertTrue(applied.ok, applied.message);
        assertTrue(applied.applied);
        assertTrue(applied.valid);
        assertEquals(Boolean.TRUE, applied.revalidated);
        assertEquals(updated, disk[0]);
    }
}
