/*
 * Copyright 2026 edt-bridge contributors.
 * Licensed under the Apache License, Version 2.0.
 */
package io.github.keyfire.edtbridge.core;

import static org.junit.jupiter.api.Assertions.*;
import java.util.List;
import org.junit.jupiter.api.Test;

class TempTableIndexingTest {

    @Test void flagsUnindexedTempTableUsedInJoin() {
        String query = "ВЫБРАТЬ Т.Ссылка КАК Ссылка ПОМЕСТИТЬ ВТ_Товары ИЗ Справочник.Товары КАК Т;\n"
                + "ВЫБРАТЬ Д.Ссылка ИЗ Документ.Продажа КАК Д\n"
                + "ЛЕВОЕ СОЕДИНЕНИЕ ВТ_Товары КАК Т ПО Д.Товар = Т.Ссылка";
        List<TempTableIndexing.Problem> issues = TempTableIndexing.check(query);
        assertEquals(1, issues.size());
        assertEquals("SU151", issues.get(0).code);
        assertEquals("ВТ_Товары", issues.get(0).table);
        assertTrue(issues.get(0).message.contains("ИНДЕКСИРОВАТЬ ПО"), issues.get(0).message);
        assertTrue(issues.get(0).message.contains("JOIN"), issues.get(0).message);
    }

    @Test void flagsSingleLineAndMultiLineUnindexedTempTableWithoutJoin() {
        String oneLine = "ВЫБРАТЬ Т.Ссылка КАК Ссылка ПОМЕСТИТЬ ВТ_Товары ИЗ Справочник.Товары КАК Т";
        List<TempTableIndexing.Problem> oneLineIssues = TempTableIndexing.check(oneLine);
        assertEquals(1, oneLineIssues.size());
        assertEquals("SU151", oneLineIssues.get(0).code);
        assertEquals("ВТ_Товары", oneLineIssues.get(0).table);
        assertEquals(1, oneLineIssues.get(0).line);

        String oneLineBatch = "ВЫБРАТЬ Ссылка ПОМЕСТИТЬ ВТ_Товары ИЗ Справочник.Товары; ВЫБРАТЬ Ссылка ИЗ ВТ_Товары";
        List<TempTableIndexing.Problem> batchIssues = TempTableIndexing.check(oneLineBatch);
        assertEquals(1, batchIssues.size());
        assertEquals("SU151", batchIssues.get(0).code);
        assertEquals("ВТ_Товары", batchIssues.get(0).table);

        String multiLineNoJoin = "ВЫБРАТЬ\n\tТ.Ссылка КАК Ссылка\nПОМЕСТИТЬ ВТ_Срез\nИЗ\n\tСправочник.Товары КАК Т;\n"
                + "ВЫБРАТЬ\n\tСсылка\nИЗ\n\tВТ_Срез";
        List<TempTableIndexing.Problem> multiIssues = TempTableIndexing.check(multiLineNoJoin);
        assertEquals(1, multiIssues.size());
        assertEquals("SU151", multiIssues.get(0).code);
        assertEquals("ВТ_Срез", multiIssues.get(0).table);
        assertEquals(3, multiIssues.get(0).line);
    }

    @Test void ignoresIndexedTempTableAndQueriesWithoutTempTables() {
        String indexedMulti = "ВЫБРАТЬ Т.Ссылка КАК Ссылка ПОМЕСТИТЬ ВТ_Товары ИЗ Справочник.Товары КАК Т\n"
                + "ИНДЕКСИРОВАТЬ ПО Ссылка;\n"
                + "ВЫБРАТЬ Д.Ссылка ИЗ Документ.Продажа КАК Д\n"
                + "ЛЕВОЕ СОЕДИНЕНИЕ ВТ_Товары КАК Т ПО Д.Товар = Т.Ссылка";
        assertTrue(TempTableIndexing.check(indexedMulti).isEmpty());

        String indexedOneLine = "ВЫБРАТЬ Ссылка ПОМЕСТИТЬ ВТ_Товары ИЗ Справочник.Товары ИНДЕКСИРОВАТЬ ПО Ссылка";
        assertTrue(TempTableIndexing.check(indexedOneLine).isEmpty());

        String plain = "ВЫБРАТЬ Ссылка ИЗ Справочник.Товары";
        assertTrue(TempTableIndexing.check(plain).isEmpty());
    }

    @Test void worksWithEnglishKeywordsSingleLineAndBatch() {
        String oneLineEn = "SELECT T.Ref AS Ref INTO TT_Items FROM Catalog.Items AS T";
        List<TempTableIndexing.Problem> oneIssues = TempTableIndexing.check(oneLineEn);
        assertEquals(1, oneIssues.size());
        assertEquals("SU151", oneIssues.get(0).code);
        assertEquals("TT_Items", oneIssues.get(0).table);

        String indexedEn = "SELECT T.Ref AS Ref INTO TT_Items FROM Catalog.Items AS T INDEX BY Ref";
        assertTrue(TempTableIndexing.check(indexedEn).isEmpty());

        String query = "SELECT T.Ref AS Ref INTO TT_Items FROM Catalog.Items AS T;\n"
                + "SELECT D.Ref FROM Document.Sale AS D INNER JOIN TT_Items AS T ON D.Item = T.Ref";
        List<TempTableIndexing.Problem> issues = TempTableIndexing.check(query);
        assertEquals(1, issues.size());
        assertEquals("SU151", issues.get(0).code);
        assertEquals("TT_Items", issues.get(0).table);
    }
}
