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

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import org.junit.jupiter.api.Test;

class QueryPresentationNestingTest {

    @Test
    void catchesPresentationInsideCastSubstringLeftRightIsNullRuAndEn() {
        String query = "ВЫБРАТЬ\n"
                + "    ВЫРАЗИТЬ(ПРЕДСТАВЛЕНИЕ(Т.Контрагент) КАК СТРОКА(100)) КАК Имя1,\n"
                + "    ПОДСТРОКА(ПРЕДСТАВЛЕНИЕ(Т.Контрагент), 1, 50) КАК Имя2,\n"
                + "    ЛЕВ(ПРЕДСТАВЛЕНИЕ(Т.Контрагент), 20) КАК Имя3,\n"
                + "    ПРАВ(ПРЕДСТАВЛЕНИЕ(Т.Контрагент), 20) КАК Имя4,\n"
                + "    ЕСТЬNULL(ПРЕДСТАВЛЕНИЕ(Т.Контрагент), \"\") КАК Имя5\n"
                + "ИЗ Справочник.Договоры КАК Т";
        List<QueryPresentationNesting.Problem> found = QueryPresentationNesting.check(query);
        assertEquals(5, found.size());
        assertEquals("ВЫРАЗИТЬ", found.get(0).outerFunction);
        assertEquals(2, found.get(0).line);
        assertEquals(QueryPresentationNesting.CODE, found.get(0).code);
        assertTrue(found.get(0).message.contains("Несовместимые типы"));
        assertTrue(found.get(0).message.contains("ЛЕВОЕ СОЕДИНЕНИЕ"));
        assertEquals("ПОДСТРОКА", found.get(1).outerFunction);
        assertEquals("ЛЕВ", found.get(2).outerFunction);
        assertEquals("ПРАВ", found.get(3).outerFunction);
        assertEquals("ЕСТЬNULL", found.get(4).outerFunction);

        String enQuery = "SELECT CAST(PRESENTATION(T.Partner) AS STRING(100)) AS P1, "
                + "SUBSTRING(PRESENTATION(T.Partner), 1, 10) AS P2, "
                + "LEFT(PRESENTATION(T.Partner), 5) AS P3, "
                + "RIGHT(PRESENTATION(T.Partner), 5) AS P4 FROM Catalog.Contracts AS T";
        List<QueryPresentationNesting.Problem> enFound = QueryPresentationNesting.check(enQuery);
        assertEquals(4, enFound.size());
        assertEquals("CAST", enFound.get(0).outerFunction);
        assertEquals("SUBSTRING", enFound.get(1).outerFunction);
        assertEquals("LEFT", enFound.get(2).outerFunction);
        assertEquals("RIGHT", enFound.get(3).outerFunction);
    }

    @Test
    void allowsStandaloneCaseSubqueryStringsAndComments() {
        String valid = "// ВЫРАЗИТЬ(ПРЕДСТАВЛЕНИЕ(Т.Поле) КАК СТРОКА(10))\n"
                + "ВЫБРАТЬ\n"
                + "    ПРЕДСТАВЛЕНИЕ(Т.Контрагент) КАК Имя,\n"
                + "    (ПРЕДСТАВЛЕНИЕ(Т.Контрагент)) КАК ИмяВСкобках,\n"
                + "    ВЫБОР КОГДА Т.Контрагент ЕСТЬ НЕ NULL ТОГДА ПРЕДСТАВЛЕНИЕ(Т.Контрагент) ИНАЧЕ \"ПОДСТРОКА(ПРЕДСТАВЛЕНИЕ(X), 1, 2)\" КОНЕЦ КАК Ветка\n"
                + "ИЗ (ВЫБРАТЬ ПРЕДСТАВЛЕНИЕ(С.Ссылка) КАК П, С.Контрагент КАК Контрагент ИЗ Справочник.Договоры КАК С) КАК Т";
        assertTrue(QueryPresentationNesting.check(valid).isEmpty());
    }
}
