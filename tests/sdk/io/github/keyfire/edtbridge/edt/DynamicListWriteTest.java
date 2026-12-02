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

import org.junit.jupiter.api.Test;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionSettings;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionSettingsItemViewMode;
import com._1c.g5.v8.dt.dcs.util.DcsUtil;
import com._1c.g5.v8.dt.form.model.DynamicListExtInfo;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.metadata.dbview.DbViewDef;
import com._1c.g5.v8.dt.metadata.dbview.DbViewFactory;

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
}
