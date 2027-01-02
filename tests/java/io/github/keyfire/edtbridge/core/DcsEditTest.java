/*
 * Copyright 2026 edt-bridge contributors.
 * Licensed under the Apache License, Version 2.0.
 */
package io.github.keyfire.edtbridge.core;

import static org.junit.jupiter.api.Assertions.*;
import java.util.List;
import org.junit.jupiter.api.Test;

class DcsEditTest {
    private static final String HEAD = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\r\n"
            + "<DataCompositionSchema xmlns=\"http://v8.1c.ru/8.1/data-composition-system/schema\" "
            + "xmlns:v8=\"http://v8.1c.ru/8.1/data/core\" xmlns:xs=\"http://www.w3.org/2001/XMLSchema\" "
            + "xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\">\r\n";
    private static final String SET = "\t<dataSet xsi:type=\"DataSetQuery\">\r\n"
            + "\t\t<name>Sales</name>\r\n"
            + "\t\t<field xsi:type=\"DataSetFieldField\">\r\n"
            + "\t\t\t<dataPath>Amount</dataPath>\r\n"
            + "\t\t\t<field>Amount</field>\r\n"
            + "\t\t</field>\r\n"
            + "\t\t<dataSource>Source</dataSource>\r\n"
            + "\t\t<query>SELECT 1 AS Amount, &amp;Period AS Period</query>\r\n"
            + "\t</dataSet>\r\n";
    private static final String SETTINGS = "\t<settingsVariant>\r\n\t\t<name>Main</name>\r\n\t</settingsVariant>\r\n";
    private static final String SCHEMA = HEAD + SET + SETTINGS + "</DataCompositionSchema>";

    private static DcsEdit.Operation field(String set, String path, String title) {
        return new DcsEdit.Operation("addField", set, path, null, null, title, null);
    }

    private static DcsEdit.Operation parameter(String name, String type) {
        return new DcsEdit.Operation("addParameter", null, null, null, name, null, type);
    }

    @Test void fieldGoesAfterTheLastFieldOfItsSetAndTheRestKeepsItsBytes() {
        var result = DcsEdit.apply(SCHEMA, List.of(field("sales", "Period", "Период & дата")));
        String text = result.text();
        int added = text.indexOf("<dataPath>Period</dataPath>");
        assertTrue(added > text.indexOf("<dataPath>Amount</dataPath>"));
        assertTrue(added < text.indexOf("<dataSource>Source</dataSource>"));
        assertTrue(text.contains("<v8:content>Период &amp; дата</v8:content>"));
        assertEquals(SCHEMA, text.replaceFirst("(?s)\r\n\t\t<field xsi:type=\"DataSetFieldField\">\r\n\t\t\t<dataPath>Period.*?\t\t</field>", ""));
        assertFalse(text.replace("\r\n", "").contains("\n"), "the CRLF file gets no bare line feeds");
        assertEquals(List.of("add field Period to data set Sales"), result.plan());
    }

    @Test void parameterGoesBeforeSettingsVariantsWithTypedValue() {
        String text = DcsEdit.apply(SCHEMA, List.of(parameter("Period", "StandardPeriod"),
                parameter("Limit", "Число(15,2)"))).text();
        int period = text.indexOf("<name>Period</name>");
        int limit = text.indexOf("<name>Limit</name>");
        assertTrue(period > text.indexOf("</dataSet>") && period < limit && limit < text.indexOf("<settingsVariant>"));
        assertTrue(text.contains("<v8:Type>v8:StandardPeriod</v8:Type>"));
        assertTrue(text.contains("<v8:Digits>15</v8:Digits>") && text.contains("<v8:FractionDigits>2</v8:FractionDigits>"));
        assertTrue(text.contains("<value xsi:type=\"xs:decimal\">0</value>"));
    }

    @Test void parameterOfAnEmptySchemaGoesBeforeTheRootEnd() {
        String empty = HEAD + "</DataCompositionSchema>";
        String text = DcsEdit.apply(empty, List.of(parameter("Flag", "Булево"))).text();
        assertTrue(text.indexOf("<name>Flag</name>") < text.indexOf("</DataCompositionSchema>"));
        assertTrue(text.contains("<value xsi:type=\"xs:boolean\">false</value>"));
    }

    @Test void duplicatesAndUnknownTargetsAreRefusedWithWhatExists() {
        var duplicate = assertThrows(IllegalArgumentException.class,
                () -> DcsEdit.apply(SCHEMA, List.of(field("Sales", "amount", null))));
        assertTrue(duplicate.getMessage().contains("already has a field"));
        var missing = assertThrows(IllegalArgumentException.class,
                () -> DcsEdit.apply(SCHEMA, List.of(field("Stock", "Qty", null))));
        assertTrue(missing.getMessage().endsWith("the schema has: Sales"));
        var twice = assertThrows(IllegalArgumentException.class,
                () -> DcsEdit.apply(SCHEMA, List.of(parameter("P", "Date"), parameter("p", "Date"))));
        assertTrue(twice.getMessage().contains("already has a parameter"));
    }

    @Test void badInputIsRefusedBeforeAnyChange() {
        assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(SCHEMA, List.of(parameter("P", "Money"))));
        assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(SCHEMA, List.of(parameter("1P", "Date"))));
        assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(SCHEMA, List.of(field("Sales", "a b", null))));
        assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(SCHEMA, List.of(
                new DcsEdit.Operation("renameField", "Sales", "Amount", null, null, null, null))));
        assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply("<root/>", List.of(parameter("P", "Date"))));
        assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(SCHEMA.replace("</dataSet>", ""), List.of(parameter("P", "Date"))));
    }

    @Test void schemaOnOneLineIsRefusedAsNotInTheDesignerLayout() {
        String flat = SCHEMA.replace("\r\n", "").replace("\t", "");
        var refusal = assertThrows(IllegalArgumentException.class,
                () -> DcsEdit.apply(flat, List.of(field("Sales", "Period", null))));
        assertTrue(refusal.getMessage().contains("designer layout"));
    }

    // EDT-DCS-02: changes of a part of the schema without its whole text.
    private static final String ROOT_PREFIXES = "xmlns:dcscor=\"http://v8.1c.ru/8.1/data-composition-system/core\" "
            + "xmlns:dcsset=\"http://v8.1c.ru/8.1/data-composition-system/settings\" ";
    private static final String FULL = SCHEMA.replace("xmlns:v8=", ROOT_PREFIXES + "xmlns:v8=");

    private static DcsEdit.Operation edit(String action, String set, String path) {
        return new DcsEdit.Operation(action, set, path, null, null, null, null);
    }

    @Test void setQueryReplacesTheQueryOfItsSetWithTheFileLineEndings() {
        var op = new DcsEdit.Operation("setQuery", "sales", null, null, null, null, null,
                "SELECT 2 AS Amount\nWHERE Amount > 0 AND &Period <> 0", null, null, null);
        var result = DcsEdit.apply(SCHEMA, List.of(op));
        assertTrue(result.text().contains("\t\t<query>SELECT 2 AS Amount\r\nWHERE Amount &gt; 0 AND &amp;Period &lt;&gt; 0</query>\r\n"));
        assertFalse(result.text().contains("SELECT 1 AS Amount"));
        assertEquals(SCHEMA, result.text().replaceFirst("(?s)<query>.*?</query>",
                "<query>SELECT 1 AS Amount, &amp;Period AS Period</query>"));
        assertEquals(List.of("set the query of data set Sales (2 lines)"), result.plan());
    }

    @Test void setQueryNeedsAQueryDataSet() {
        String objectSet = SCHEMA.replace("DataSetQuery", "DataSetObject").replace(
                "\t\t<query>SELECT 1 AS Amount, &amp;Period AS Period</query>\r\n", "");
        var refusal = assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(objectSet, List.of(
                new DcsEdit.Operation("setQuery", "Sales", null, null, null, null, null, "SELECT 1", null, null, null))));
        assertTrue(refusal.getMessage().contains("has no query"), refusal.getMessage());
    }

    @Test void replaceFragmentNeedsExactlyOneOccurrence() {
        var op = new DcsEdit.Operation("replaceFragment", null, null, null, null, null, null, null,
                "SELECT 1 AS Amount", "SELECT 3 AS Amount", null);
        var result = DcsEdit.apply(SCHEMA, List.of(op));
        assertEquals(SCHEMA.replace("SELECT 1", "SELECT 3"), result.text());

        var none = assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(SCHEMA, List.of(
                new DcsEdit.Operation("replaceFragment", null, null, null, null, null, null, null, "SELECT 9", "x", null))));
        assertTrue(none.getMessage().contains("not found"), none.getMessage());
        var many = assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(SCHEMA, List.of(
                new DcsEdit.Operation("replaceFragment", null, null, null, null, null, null, null, "Amount", "Total", null))));
        assertTrue(many.getMessage().contains("occurs 3 times"), many.getMessage());
        assertTrue(many.getMessage().contains("lines 6, 7, 10"), many.getMessage());
        assertTrue(many.getMessage().contains("replaceAll=true"), many.getMessage());

        var all = DcsEdit.apply(SCHEMA, List.of(
                new DcsEdit.Operation("replaceFragment", null, null, null, null, null, null, null, "Amount", "Total", null, true)));
        assertEquals(SCHEMA.replace("Amount", "Total"), all.text());
        assertTrue(all.plan().get(0).contains("replace 3 occurrences"), all.plan().toString());
    }

    @Test void aFragmentWrittenAsTheQueryReadsIsMatchedEscaped() {
        // The file keeps & < > escaped; a fragment copied from the query text is found all the same.
        var op = new DcsEdit.Operation("replaceFragment", null, null, null, null, null, null, null,
                "&Period AS Period", "&Period AS Start, Amount > 1 AS Big", null);
        var result = DcsEdit.apply(SCHEMA, List.of(op));
        assertTrue(result.text().contains("&amp;Period AS Start, Amount &gt; 1 AS Big</query>"));
        assertTrue(result.plan().get(0).contains("escaped"), result.plan().toString());
    }

    @Test void aReplacementThatBreaksTheXmlIsRefused() {
        var op = new DcsEdit.Operation("replaceFragment", null, null, null, null, null, null, null,
                "</query>", "</qery>", null);
        var refusal = assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(SCHEMA, List.of(op)));
        assertTrue(refusal.getMessage().contains("well-formed"), refusal.getMessage());
    }

    @Test void setFieldAddsATitleAndAFormatInTheirPlaces() {
        var op = new DcsEdit.Operation("setField", "Sales", "amount", null, null, "Сумма", null, null, null, null, "ЧДЦ=2");
        var result = DcsEdit.apply(FULL, List.of(op));
        String text = result.text();
        int title = text.indexOf("<v8:content>Сумма</v8:content>");
        int format = text.indexOf("<dcscor:parameter>Формат</dcscor:parameter>");
        assertTrue(text.indexOf("<field>Amount</field>") < title && title < format);
        assertTrue(format < text.indexOf("\t\t</field>"));
        assertTrue(text.contains("\t\t\t<appearance>\r\n\t\t\t\t<dcscor:item xsi:type=\"dcsset:SettingsParameterValue\">"));
        assertTrue(text.contains("<v8:content>ЧДЦ=2</v8:content>"));
        assertEquals(List.of("set title \"Сумма\" and format \"ЧДЦ=2\" of field Amount in data set Sales"), result.plan());

        // A second call changes the values in place instead of adding a second title or format.
        var again = DcsEdit.apply(text, List.of(new DcsEdit.Operation("setField", "Sales", "Amount", null, null,
                "Итого", null, null, null, null, "ЧДЦ=0"))).text();
        assertEquals(1, again.split("<title ", -1).length - 1);
        assertEquals(1, again.split("<dcscor:parameter>Формат", -1).length - 1);
        assertTrue(again.contains("<v8:content>Итого</v8:content>") && again.contains("<v8:content>ЧДЦ=0</v8:content>"));
        assertFalse(again.contains("Сумма") || again.contains("ЧДЦ=2"));
    }

    @Test void setFieldKeepsTheOtherLanguagesOfTheTitle() {
        String titled = FULL.replace("\t\t\t<field>Amount</field>\r\n", "\t\t\t<field>Amount</field>\r\n"
                + "\t\t\t<title xsi:type=\"v8:LocalStringType\">\r\n\t\t\t\t<v8:item>\r\n\t\t\t\t\t<v8:lang>en</v8:lang>\r\n"
                + "\t\t\t\t\t<v8:content>Amount</v8:content>\r\n\t\t\t\t</v8:item>\r\n\t\t\t</title>\r\n");
        String text = DcsEdit.apply(titled, List.of(new DcsEdit.Operation("setField", "Sales", "Amount", null, null,
                "Сумма", null, null, null, null, null))).text();
        assertTrue(text.contains("<v8:lang>en</v8:lang>") && text.contains("<v8:content>Amount</v8:content>"));
        assertTrue(text.indexOf("<v8:lang>ru</v8:lang>") > text.indexOf("<v8:lang>en</v8:lang>"));
        assertTrue(text.indexOf("<v8:content>Сумма</v8:content>") < text.indexOf("</title>"));
    }

    @Test void setFieldReplacesMultilineRussianContentWithoutChangingAnotherTitle() {
        String title = "\t\t\t<title xsi:type=\"v8:LocalStringType\">\r\n"
                + "\t\t\t\t<v8:item>\r\n\t\t\t\t\t<v8:lang>en</v8:lang>\r\n"
                + "\t\t\t\t\t<v8:content>Amount\r\n(including tax)</v8:content>\r\n\t\t\t\t</v8:item>\r\n"
                + "\t\t\t\t<v8:item>\r\n\t\t\t\t\t<v8:lang>ru</v8:lang>\r\n"
                + "\t\t\t\t\t<v8:content>Старая\r\nсумма</v8:content>\r\n\t\t\t\t</v8:item>\r\n"
                + "\t\t\t</title>\r\n";
        String schema = SCHEMA.replace("\t\t\t<field>Amount</field>\r\n", "\t\t\t<field>Amount</field>\r\n" + title);
        var edit = new DcsEdit.Operation("setField", "Sales", "Amount", null, null, "Сумма & налог", null);
        assertEquals(schema.replace("Старая\r\nсумма", "Сумма &amp; налог"), DcsEdit.apply(schema, List.of(edit)).text());
    }

    @Test void setFieldFillsTheExistingSelfClosingTitle() {
        String empty = "\t\t\t<title xsi:type=\"v8:LocalStringType\"/>\r\n";
        String filled = "\t\t\t<title xsi:type=\"v8:LocalStringType\">\r\n"
                + "\t\t\t\t<v8:item>\r\n\t\t\t\t\t<v8:lang>ru</v8:lang>\r\n"
                + "\t\t\t\t\t<v8:content>Сумма</v8:content>\r\n\t\t\t\t</v8:item>\r\n\t\t\t</title>\r\n";
        String schema = SCHEMA.replace("\t\t\t<field>Amount</field>\r\n", "\t\t\t<field>Amount</field>\r\n" + empty);
        var edit = new DcsEdit.Operation("setField", "Sales", "Amount", null, null, "Сумма", null);
        assertEquals(schema.replace(empty, filled), DcsEdit.apply(schema, List.of(edit)).text());
    }

    @Test void editingASchemaWithABomKeepsItAndTheOriginalLineEndings() {
        String schema = "\uFEFF" + SCHEMA;
        var edit = new DcsEdit.Operation("setQuery", "Sales", null, null, null, null, null,
                "SELECT 2 AS Amount", null, null, null);
        assertEquals(schema.replace("SELECT 1 AS Amount, &amp;Period AS Period", "SELECT 2 AS Amount"),
                DcsEdit.apply(schema, List.of(edit)).text());
    }

    @Test void setFieldNeedsATitleOrAFormatAndAnExistingField() {
        assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(FULL, List.of(edit("setField", "Sales", "Amount"))));
        var missing = assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(FULL, List.of(
                new DcsEdit.Operation("setField", "Sales", "Qty", null, null, "Кол-во", null, null, null, null, null))));
        assertTrue(missing.getMessage().contains("has no field Qty; its fields: Amount"), missing.getMessage());
    }

    @Test void removeFieldTakesOutItsLinesAndNamesWhereItIsStillUsed() {
        String used = SCHEMA.replace("\t\t<name>Main</name>\r\n", "\t\t<name>Main</name>\r\n\t\t<field>Amount</field>\r\n");
        var result = DcsEdit.apply(used, List.of(edit("removeField", "Sales", "Amount")));
        assertFalse(result.text().contains("<dataPath>Amount</dataPath>"));
        assertEquals(used.replace("\t\t<field xsi:type=\"DataSetFieldField\">\r\n\t\t\t<dataPath>Amount</dataPath>\r\n"
                + "\t\t\t<field>Amount</field>\r\n\t\t</field>\r\n", ""), result.text());
        assertTrue(result.plan().get(0).startsWith("remove field Amount from data set Sales"));
        assertTrue(result.plan().get(0).contains("still named"), result.plan().toString());
    }

    @Test void addAndRemoveTotalFieldPreserveDesignerOrderingAndRefuseDuplicates() {
        String withParam = DcsEdit.apply(SCHEMA, List.of(parameter("Period", "StandardPeriod"))).text();
        var addAmount = new DcsEdit.Operation("addTotalField", null, "Amount", null, null, null, null,
                null, null, null, null, false, "Сумма(Amount)");
        var addCount = new DcsEdit.Operation("addTotalField", null, "Qty", null, null, null, null,
                null, null, null, null, false, "Количество(Различные Amount)");
        var added = DcsEdit.apply(withParam, List.of(addAmount, addCount));
        String text = added.text();
        int firstTotal = text.indexOf("<totalField>");
        int secondTotal = text.indexOf("<dataPath>Qty</dataPath>");
        assertTrue(firstTotal > text.indexOf("</dataSet>"));
        assertTrue(firstTotal < secondTotal);
        assertTrue(secondTotal < text.indexOf("<parameter>"));
        assertTrue(text.contains("<expression>Сумма(Amount)</expression>"));

        var duplicate = assertThrows(IllegalArgumentException.class,
                () -> DcsEdit.apply(text, List.of(addAmount)));
        assertTrue(duplicate.getMessage().contains("already has a totalField for Amount"));

        var removeAmount = new DcsEdit.Operation("removeTotalField", null, "amount", null, null, null, null,
                null, null, null, null, false, null);
        var removed = DcsEdit.apply(text, List.of(removeAmount));
        assertFalse(removed.text().contains("<expression>Сумма(Amount)</expression>"));
        assertTrue(removed.text().contains("<dataPath>Qty</dataPath>"));

        var missing = assertThrows(IllegalArgumentException.class,
                () -> DcsEdit.apply(removed.text(), List.of(removeAmount)));
        assertTrue(missing.getMessage().contains("has no totalField amount; its total fields: Qty"));
    }

    @Test void replaceFragmentNormalizesMixedCrlfLfAndDoubleCrWithoutProducingCrCrLf() {
        // Mixed file with \r\r\n and bare \n inside a CRLF XML file.
        String corrupted = SCHEMA.replace(
                "<query>SELECT 1 AS Amount, &amp;Period AS Period</query>",
                "<query>SELECT\r\r\n\t1 AS Amount,\n\t&amp;Period AS Period</query>");
        var op = new DcsEdit.Operation("replaceFragment", null, null, null, null, null, null, null,
                "SELECT\n\t1 AS Amount,\n\t&Period AS Period",
                "SELECT\r\r\n\t2 AS Amount,\r\n\t&Period AS Period",
                null, false);
        var result = DcsEdit.apply(corrupted, List.of(op));
        assertFalse(result.text().contains("\r\r\n"), "must never produce \\r\\r\\n");
        assertTrue(result.text().contains("SELECT\r\n\t2 AS Amount,\r\n\t&amp;Period AS Period"));
    }

    @Test void addQuickFilterAndSetDataParameterBuildValidSettingsVariantXml() {
        var filterOp = new DcsEdit.Operation("addQuickFilter", null, null, "Контрагент", null, "Контрагент", null,
                null, null, null, null, false, null, null, null, null, false, false, null, null,
                "В списке", Boolean.FALSE, "QuickAccess", "11111111-1111-1111-1111-111111111111");
        var paramOp = new DcsEdit.Operation("setDataParameter", null, null, null, "Период", null, null,
                null, null, null, null, false, null, null, null, null, false, false, "ThisMonth", "StandardPeriod",
                null, Boolean.TRUE, "QuickAccess", "22222222-2222-2222-2222-222222222222");
        var result = DcsEdit.apply(DcsEdit.STARTER_SCHEMA, List.of(filterOp, paramOp));
        String xml = result.text();
        assertTrue(xml.contains("<dcsset:filter>"));
        assertTrue(xml.contains("<dcsset:left xsi:type=\"dcscor:Field\">Контрагент</dcsset:left>"));
        assertTrue(xml.contains("<dcsset:comparisonType>InList</dcsset:comparisonType>"));
        assertTrue(xml.contains("<dcsset:viewMode>QuickAccess</dcsset:viewMode>"));
        assertTrue(xml.contains("<dcsset:userSettingID>11111111-1111-1111-1111-111111111111</dcsset:userSettingID>"));
        assertTrue(xml.contains("<dcsset:dataParameters>"));
        assertTrue(xml.contains("<dcscor:parameter>Период</dcscor:parameter>"));
        assertTrue(xml.contains("<v8:variant xsi:type=\"v8:StandardPeriodVariant\">ThisMonth</v8:variant>"));
        assertTrue(xml.indexOf("<dcsset:filter>") < xml.indexOf("<dcsset:dataParameters>"));
        assertTrue(xml.indexOf("<dcsset:dataParameters>") < xml.indexOf("<dcsset:order>"));
        assertFalse(xml.contains("\r\r\n"));
    }

    @Test void setOutputParameterTypesKnownDcsEnumsCorrectly() {
        var autoPos = new DcsEdit.Operation("setOutputParameter", null, null, null, "АвтоПозицияРесурсов",
                null, null, null, null, null, null, false, null, null, null, null, false, false,
                "НеИспользовать", null);
        var totals = new DcsEdit.Operation("setOutputParameter", null, null, null, "РасположениеИтогов",
                null, null, null, null, null, null, false, null, null, null, null, false, false,
                "Начало", null);
        var grpPlace = new DcsEdit.Operation("setOutputParameter", null, null, null, "РасположениеПолейГруппировок",
                null, null, null, null, null, null, false, null, null, null, null, false, false,
                "ОтдельноИТолькоВИтогах", null);
        var fix = new DcsEdit.Operation("setOutputParameter", null, null, null, "ФиксацияСлева",
                null, null, null, null, null, null, false, null, null, null, null, false, false,
                "Использовать", null);
        String xml = DcsEdit.apply(DcsEdit.STARTER_SCHEMA, List.of(autoPos, totals, grpPlace, fix)).text();
        assertTrue(xml.contains("<dcscor:value xsi:type=\"dcsset:DataCompositionResourcesAutoPosition\">DontUse</dcscor:value>"), xml);
        assertTrue(xml.contains("<dcscor:value xsi:type=\"dcscor:DataCompositionTotalPlacement\">Begin</dcscor:value>"), xml);
        assertTrue(xml.contains("<dcscor:value xsi:type=\"dcsset:DataCompositionGroupFieldsPlacement\">SeparatelyAndInTotalsOnly</dcscor:value>"), xml);
        assertTrue(xml.contains("<dcscor:value xsi:type=\"dcsset:DataCompositionFixation\">Use</dcscor:value>"), xml);
    }

    @Test void addParameterSupportsExpressionAvailableAsFieldAndUse() {
        var op = new DcsEdit.Operation("addParameter", null, null, null, "НачалоПериода", "Начало периода", "DateTime",
                null, null, null, null, false, "&Период.ДатаНачала", null, null, null, false, false,
                null, null, null, null, null, null, Boolean.FALSE, "Always", null, null);
        String xml = DcsEdit.apply(DcsEdit.STARTER_SCHEMA, List.of(op)).text();
        assertTrue(xml.contains("<expression>&amp;Период.ДатаНачала</expression>"), xml);
        assertTrue(xml.contains("<availableAsField>false</availableAsField>"), xml);
        assertTrue(xml.contains("<use>Always</use>"), xml);
        assertTrue(xml.indexOf("<useRestriction>false</useRestriction>") < xml.indexOf("<expression>"));
        assertTrue(xml.indexOf("<expression>") < xml.indexOf("<availableAsField>"));
        assertTrue(xml.indexOf("<availableAsField>") < xml.indexOf("<use>Always</use>"));
    }

    @Test void setDataParameterAutoGeneratesUuidForQuickAccessAndNormalAndSupportsUserSettingAppearance() {
        var quick = new DcsEdit.Operation("setDataParameter", null, null, null, "Период", null, null,
                null, null, null, null, false, null, null, null, null, false, false, "ThisMonth", "StandardPeriod",
                null, Boolean.TRUE, null, null, null, null, null, "QuickAccess");
        var inaccessible = new DcsEdit.Operation("setDataParameter", null, null, null, "Скрытый", null, null,
                null, null, null, null, false, null, null, null, null, false, false, "1", "Number",
                null, Boolean.TRUE, "Inaccessible", null, null, null, null, null);
        String xml = DcsEdit.apply(DcsEdit.STARTER_SCHEMA, List.of(quick, inaccessible)).text();
        assertTrue(xml.contains("<dcsset:viewMode>QuickAccess</dcsset:viewMode>"), xml);
        assertTrue(xml.matches("(?s).*<dcscor:parameter>Период</dcscor:parameter>.*?<dcsset:userSettingID>[0-9a-f-]{36}</dcsset:userSettingID>.*"), xml);
        assertFalse(xml.matches("(?s).*<dcscor:parameter>Скрытый</dcscor:parameter>.*?<dcsset:userSettingID>.*?</dcscor:item>.*"), xml);
    }

    @Test void addCalculatedFieldAndSetFieldMinWidthAppearanceWork() {
        var calc = new DcsEdit.Operation("addCalculatedField", null, "Маржа", null, null, "Маржа, %", null,
                null, null, null, "ЧДЦ=2", false, "Прибыль / Выручка * 100", null, null, null, false, false,
                null, null, null, null, null, null, null, null, Integer.valueOf(12), null);
        var updateCalc = new DcsEdit.Operation("setField", null, "Маржа", null, null, null, null,
                null, null, null, null, false, null, null, null, null, false, false,
                null, null, null, null, null, null, null, null, Integer.valueOf(18), null);
        var dataFieldWidth = new DcsEdit.Operation("setField", "Sales", "Amount", null, null, null, null,
                null, null, null, "ЧДЦ=2", false, null, null, null, null, false, false,
                null, null, null, null, null, null, null, null, Integer.valueOf(15), null);
        String xml = DcsEdit.apply(FULL, List.of(calc, updateCalc, dataFieldWidth)).text();
        assertTrue(xml.contains("<calculatedField>"), xml);
        assertTrue(xml.contains("<dataPath>Маржа</dataPath>"), xml);
        assertTrue(xml.contains("<expression>Прибыль / Выручка * 100</expression>"), xml);
        assertTrue(xml.contains("<dcscor:parameter>МинимальнаяШирина</dcscor:parameter>\r\n\t\t\t\t<dcscor:value xsi:type=\"xs:decimal\">18</dcscor:value>"), xml);
        assertTrue(xml.contains("<dcscor:parameter>МинимальнаяШирина</dcscor:parameter>\r\n\t\t\t\t\t<dcscor:value xsi:type=\"xs:decimal\">15</dcscor:value>"), xml);
        assertTrue(xml.indexOf("<calculatedField>") < xml.indexOf("<settingsVariant>"));
    }

    @Test void escapeRawAmpersandsInQueriesEscapesParametersWithoutBreakingEntitiesOrCdata() {
        String rawXml = HEAD
                + "\t<dataSet xsi:type=\"DataSetQuery\">\r\n"
                + "\t\t<name>Sales</name>\r\n"
                + "\t\t<dataSource>Source</dataSource>\r\n"
                + "\t\t<query>ВЫБРАТЬ * ГДЕ Дата &gt;= &НачалоПериода И Дата &lt;= &Период И Отчет = &ДатаОтчета "
                + "И Метка = &amp;УжеЭкранирован И Знак = &quot;A&apos;&#10;&#x0A; "
                + "<![CDATA[&RawInsideCdata &Another]]></query>\r\n"
                + "\t</dataSet>\r\n"
                + SETTINGS + "</DataCompositionSchema>";

        String fixed = DcsEdit.escapeRawAmpersandsInQueries(rawXml);
        assertTrue(fixed.contains("&gt;= &amp;НачалоПериода"), fixed);
        assertTrue(fixed.contains("&lt;= &amp;Период"), fixed);
        assertTrue(fixed.contains("= &amp;ДатаОтчета"), fixed);
        assertTrue(fixed.contains("= &amp;УжеЭкранирован"), fixed);
        assertFalse(fixed.contains("&amp;amp;"), fixed);
        assertTrue(fixed.contains("&quot;A&apos;&#10;&#x0A;"), fixed);
        assertTrue(fixed.contains("<![CDATA[&RawInsideCdata &Another]]>"), fixed);

        // replaceFragment introducing raw &Param inside <query> auto-escapes and produces valid XML.
        var fragOp = new DcsEdit.Operation("replaceFragment", null, null, null, null, null, null, null,
                "SELECT 1 AS Amount", "SELECT &НачалоПериода AS StartDate, &ДатаОтчета AS ReportDate", null);
        String afterFrag = DcsEdit.apply(SCHEMA, List.of(fragOp)).text();
        assertTrue(afterFrag.contains("SELECT &amp;НачалоПериода AS StartDate, &amp;ДатаОтчета AS ReportDate"), afterFrag);
        assertFalse(afterFrag.contains("&amp;amp;"), afterFrag);
    }

    @Test void addParameterSupportsUseRestrictionAvailableAsFieldAndDefaultValues() {
        var restrictedDate = new DcsEdit.Operation("addParameter", null, null, null, "StartDate", "Start date", "Date",
                null, null, null, null, false, null, null, null, null, false, false,
                "2026-01-15", null, null, null, null, null, Boolean.FALSE, "Always", null, null, Boolean.TRUE);
        var numParam = new DcsEdit.Operation("addParameter", null, null, null, "Limit", null, "Number(10,2)",
                null, null, null, null, false, null, null, null, null, false, false,
                "42.5", null, null, null, null, null, Boolean.TRUE, null, null, null, Boolean.FALSE);
        var boolParam = new DcsEdit.Operation("addParameter", null, null, null, "OnlyActive", null, "Boolean",
                null, null, null, null, false, null, null, null, null, false, false,
                "true", null, null, null, null, null, null, null, null, null, Boolean.TRUE);
        var strParam = new DcsEdit.Operation("addParameter", null, null, null, "Label", null, "String(20)",
                null, null, null, null, false, null, null, null, null, false, false,
                "A & B", null, null, null, null, null, null, null, null, null, null);
        var periodParam = new DcsEdit.Operation("addParameter", null, null, null, "Period", null, "StandardPeriod",
                null, null, null, null, false, null, null, null, null, false, false,
                "ThisMonth", null, null, null, null, null, null, null, null, null, Boolean.FALSE);

        String xml = DcsEdit.apply(DcsEdit.STARTER_SCHEMA,
                List.of(restrictedDate, numParam, boolParam, strParam, periodParam)).text();

        assertTrue(xml.contains("<value xsi:type=\"xs:dateTime\">2026-01-15T00:00:00</value>"), xml);
        assertTrue(xml.contains("<useRestriction>true</useRestriction>"), xml);
        assertTrue(xml.contains("<availableAsField>false</availableAsField>"), xml);
        assertTrue(xml.contains("<value xsi:type=\"xs:decimal\">42.5</value>"), xml);
        assertTrue(xml.contains("<availableAsField>true</availableAsField>"), xml);
        assertTrue(xml.contains("<value xsi:type=\"xs:boolean\">true</value>"), xml);
        assertTrue(xml.contains("<value xsi:type=\"xs:string\">A &amp; B</value>"), xml);
        assertTrue(xml.contains("<v8:variant xsi:type=\"v8:StandardPeriodVariant\">ThisMonth</v8:variant>"), xml);

        var badNum = new DcsEdit.Operation("addParameter", null, null, null, "BadNum", null, "Number(10,0)",
                null, null, null, null, false, null, null, null, null, false, false,
                "not-a-number", null, null, null, null, null, null, null, null, null, null);
        assertThrows(IllegalArgumentException.class, () -> DcsEdit.apply(DcsEdit.STARTER_SCHEMA, List.of(badNum)));
    }
}
