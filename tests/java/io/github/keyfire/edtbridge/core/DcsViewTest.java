/*
 * Copyright 2026 edt-bridge contributors.
 * Licensed under the Apache License, Version 2.0.
 */
package io.github.keyfire.edtbridge.core;

import static org.junit.jupiter.api.Assertions.*;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

@SuppressWarnings("unchecked")
class DcsViewTest {
    private static final String SAMPLE_DCS = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
            + "<DataCompositionSchema xmlns=\"http://v8.1c.ru/8.1/data-composition-system/schema\" "
            + "xmlns:dcscom=\"http://v8.1c.ru/8.1/data-composition-system/common\" "
            + "xmlns:dcscor=\"http://v8.1c.ru/8.1/data-composition-system/core\" "
            + "xmlns:dcsset=\"http://v8.1c.ru/8.1/data-composition-system/settings\" "
            + "xmlns:v8=\"http://v8.1c.ru/8.1/data/core\" "
            + "xmlns:xs=\"http://www.w3.org/2001/XMLSchema\" "
            + "xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\">\n"
            + "\t<dataSource><name>ИсточникДанных1</name><dataSourceType>Local</dataSourceType></dataSource>\n"
            + "\t<dataSet xsi:type=\"DataSetQuery\">\n"
            + "\t\t<name>Продажи</name>\n"
            + "\t\t<field xsi:type=\"DataSetFieldField\">\n"
            + "\t\t\t<dataPath>Менеджер</dataPath>\n"
            + "\t\t\t<field>Менеджер</field>\n"
            + "\t\t\t<title xsi:type=\"v8:LocalStringType\"><v8:item><v8:lang>ru</v8:lang><v8:content>Менеджер</v8:content></v8:item></title>\n"
            + "\t\t</field>\n"
            + "\t\t<field xsi:type=\"DataSetFieldField\">\n"
            + "\t\t\t<dataPath>Выручка</dataPath>\n"
            + "\t\t\t<field>Выручка</field>\n"
            + "\t\t\t<appearance><dcscor:item xsi:type=\"dcsset:SettingsParameterValue\"><dcscor:parameter>Формат</dcscor:parameter><dcscor:value xsi:type=\"v8:LocalStringType\"><v8:item><v8:lang>ru</v8:lang><v8:content>ЧДЦ=2</v8:content></v8:item></dcscor:value></dcscor:item></appearance>\n"
            + "\t\t</field>\n"
            + "\t\t<dataSource>ИсточникДанных1</dataSource>\n"
            + "\t\t<query>ВЫБРАТЬ\n\tМенеджер,\n\tВыручка\nИЗ РегистрНакопления.Продажи.Обороты</query>\n"
            + "\t</dataSet>\n"
            + "\t<calculatedField><dataPath>СреднийЧек</dataPath><expression>Выручка / Количество</expression></calculatedField>\n"
            + "\t<totalField><dataPath>Выручка</dataPath><expression>Сумма(Выручка)</expression></totalField>\n"
            + "\t<parameter>\n"
            + "\t\t<name>Период</name>\n"
            + "\t\t<valueType><v8:Type>v8:StandardPeriod</v8:Type></valueType>\n"
            + "\t\t<value xsi:type=\"v8:StandardPeriod\"><v8:variant xsi:type=\"v8:StandardPeriodVariant\">ThisMonth</v8:variant></value>\n"
            + "\t\t<useRestriction>false</useRestriction>\n"
            + "\t</parameter>\n"
            + "\t<settingsVariant>\n"
            + "\t\t<dcsset:name>Основной</dcsset:name>\n"
            + "\t\t<dcsset:presentation xsi:type=\"v8:LocalStringType\"><v8:item><v8:lang>ru</v8:lang><v8:content>Основной</v8:content></v8:item></dcsset:presentation>\n"
            + "\t\t<dcsset:settings>\n"
            + "\t\t\t<dcsset:selection><dcsset:item xsi:type=\"dcsset:SelectedItemField\"><dcsset:field>Менеджер</dcsset:field></dcsset:item><dcsset:item xsi:type=\"dcsset:SelectedItemField\"><dcsset:field>Выручка</dcsset:field></dcsset:item></dcsset:selection>\n"
            + "\t\t\t<dcsset:item xsi:type=\"dcsset:StructureItemGroup\"><dcsset:groupItems><dcsset:item xsi:type=\"dcsset:GroupItemField\"><dcsset:field>Менеджер</dcsset:field></dcsset:item></dcsset:groupItems><dcsset:selection><dcsset:item xsi:type=\"dcsset:SelectedItemAuto\"/></dcsset:selection></dcsset:item>\n"
            + "\t\t</dcsset:settings>\n"
            + "\t</settingsVariant>\n"
            + "</DataCompositionSchema>\n";

    @Test void summaryExtractsAllSectionsCompactly() throws Exception {
        Map<String, Object> sum = DcsView.extract(SAMPLE_DCS, "summary", null);
        assertEquals("summary", sum.get("section"));
        assertEquals("DataCompositionSchema", sum.get("root"));
        assertEquals(1, ((List<?>) sum.get("dataSources")).size());
        List<Map<String, Object>> sets = (List<Map<String, Object>>) sum.get("dataSets");
        assertEquals(1, sets.size());
        Map<String, Object> ds = sets.get(0);
        assertEquals("Продажи", ds.get("name"));
        assertEquals(2, ds.get("fieldCount"));
        assertTrue(ds.containsKey("queryPreview"));
        assertFalse(ds.containsKey("query"));
        List<Map<String, Object>> resources = (List<Map<String, Object>>) sum.get("resources");
        assertEquals("Сумма(Выручка)", resources.get(0).get("expression"));
        assertEquals(1, ((List<?>) sum.get("calculatedFields")).size());
        List<Map<String, Object>> params = (List<Map<String, Object>>) sum.get("parameters");
        assertEquals("ThisMonth", params.get(0).get("value"));
        assertEquals(1, ((List<?>) sum.get("settingsVariants")).size());
    }

    @Test void queryAndFieldsSupportDataSetFilter() throws Exception {
        Map<String, Object> q = DcsView.extract(SAMPLE_DCS, "query", "Продажи");
        List<Map<String, Object>> sets = (List<Map<String, Object>>) q.get("dataSets");
        assertTrue(String.valueOf(sets.get(0).get("query")).contains("РегистрНакопления.Продажи.Обороты"));

        Map<String, Object> missing = DcsView.extract(SAMPLE_DCS, "query", "НетТакого");
        assertEquals(0, ((List<?>) missing.get("dataSets")).size());

        Map<String, Object> fields = DcsView.extract(SAMPLE_DCS, "fields", "Продажи");
        List<Map<String, Object>> arr = (List<Map<String, Object>>) fields.get("fields");
        assertEquals(2, arr.size());
        assertEquals("ЧДЦ=2", arr.get(1).get("format"));
    }

    @Test void settingsVariantCapturesGroupStructure() throws Exception {
        Map<String, Object> st = DcsView.extract(SAMPLE_DCS, "settings", null);
        List<Map<String, Object>> vars = (List<Map<String, Object>>) st.get("settingsVariants");
        assertEquals("Основной", vars.get(0).get("name"));
        Map<String, Object> settings = (Map<String, Object>) vars.get(0).get("settings");
        assertEquals(2, ((List<?>) settings.get("selection")).size());
        List<Map<String, Object>> struct = (List<Map<String, Object>>) settings.get("structure");
        assertEquals("StructureItemGroup", struct.get(0).get("type"));
        assertEquals(List.of("Менеджер"), struct.get(0).get("groupFields"));
    }

    @Test void rejectsUnknownSection() {
        assertThrows(IllegalArgumentException.class, () -> DcsView.normalizeSection("bogus"));
    }
}
