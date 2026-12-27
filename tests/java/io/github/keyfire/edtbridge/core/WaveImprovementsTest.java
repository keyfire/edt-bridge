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

class WaveImprovementsTest {

    @Test
    void starterDcsSchemaIsValidWithoutErrorsOrWarnings() {
        List<DcsCheck.Problem> problems = DcsCheck.check(DcsEdit.STARTER_SCHEMA);
        assertTrue(problems.isEmpty(), "Expected clean starter schema, got: " + problems);
    }

    @Test
    void dcsCheckRejectsEmptyConnectionStringWithoutLocalDataSourceType() {
        String broken = DcsEdit.STARTER_SCHEMA.replace(
                "<dataSourceType>Local</dataSourceType>",
                "<connectionString/>");
        List<DcsCheck.Problem> problems = DcsCheck.check(broken);
        assertTrue(problems.stream().anyMatch(p -> p.error() && p.message().contains("Local")),
                "Expected error about missing Local dataSourceType, got: " + problems);
    }

    @Test
    @SuppressWarnings("unchecked")
    void dcsEditVariantOperationsWorkOnStarterSchemaAndRoundTripInDcsView() throws Exception {
        var ops = List.of(
                new DcsEdit.Operation("setQuery", "НаборДанных1", null, null, null, null, null,
                        "ВЫБРАТЬ Категория, Номенклатура, Сумма ИЗ РегистрПродаж",
                        null, null, null, false, null),
                new DcsEdit.Operation("addGrouping", null, null, null, null, null, null, null, null, null, null,
                        false, null, "Основной", List.of("Категория"), null, true, true, null, null),
                new DcsEdit.Operation("setSelection", null, null, null, null, null, null, null, null, null, null,
                        false, null, "Основной", List.of("Категория", "Номенклатура", "Сумма"), null, false, false, null, null),
                new DcsEdit.Operation("setOrder", null, null, null, null, null, null, null, null, null, null,
                        false, null, "Основной", List.of("Сумма Убыв", "Номенклатура Возр"), null, false, false, null, null),
                new DcsEdit.Operation("setOutputParameter", null, null, null, "Заголовок", null, null, null, null, null, null,
                        false, null, "Основной", null, null, false, false, "Анализ продаж", null),
                new DcsEdit.Operation("setOutputParameter", null, null, null, "ВыводитьЗаголовок", null, null, null, null, null, null,
                        false, null, "Основной", null, null, false, false, "Выводить", null),
                new DcsEdit.Operation("setOutputParameter", null, null, null, "ВыводитьПараметрыДанных", null, null, null, null, null, null,
                        false, null, "Основной", null, null, false, false, "DontOutput", null),
                // Overwrite existing output parameter in place
                new DcsEdit.Operation("setOutputParameter", null, null, null, "Заголовок", null, null, null, null, null, null,
                        false, null, "Основной", null, null, false, false, "Анализ продаж (итог)", null)
        );
        DcsEdit.Result edited = DcsEdit.apply(DcsEdit.STARTER_SCHEMA, ops);
        List<DcsCheck.Problem> problems = DcsCheck.check(edited.text());
        assertTrue(problems.isEmpty(), "Edited schema should pass DcsCheck cleanly: " + problems);

        Map<String, Object> view = DcsView.extract(edited.text(), "settings", null);
        List<Map<String, Object>> variants = (List<Map<String, Object>>) view.get("settingsVariants");
        assertEquals(1, variants.size());
        Map<String, Object> settings = (Map<String, Object>) variants.get(0).get("settings");
        assertEquals(List.of("Категория", "Номенклатура", "Сумма"), settings.get("selection"));
        assertEquals(List.of("Сумма Desc", "Номенклатура Asc"), settings.get("order"));

        List<Map<String, Object>> outParams = (List<Map<String, Object>>) settings.get("outputParameters");
        assertNotNull(outParams);
        assertEquals(3, outParams.size());
        assertEquals("Анализ продаж (итог)", outParams.get(0).get("value"));
        assertEquals("Output", outParams.get(1).get("value"));
        assertEquals("DontOutput", outParams.get(2).get("value"));

        List<Map<String, Object>> structure = (List<Map<String, Object>>) settings.get("structure");
        assertEquals(1, structure.size());
        assertEquals(List.of("Категория"), structure.get(0).get("groupFields"));
        List<Map<String, Object>> nested = (List<Map<String, Object>>) structure.get(0).get("items");
        assertEquals(1, nested.size());
        assertEquals(Boolean.TRUE, nested.get(0).get("detailedRecords"));
    }

    @Test
    void spreadsheetBorderBottomRoundTripsAndRenders() {
        var headerCell = new SpreadsheetLayout.Cell("Подпись", null, null, true, 10, "Left", null, null, null, true);
        var boxCell = new SpreadsheetLayout.Cell("Итого", null, null, true, 10, "Right", true, null, null, null);
        var layout = new SpreadsheetLayout.Layout(
                List.of(160, 120),
                List.of(new SpreadsheetLayout.Area("Footer", List.of(List.of(headerCell, boxCell)))),
                List.of());
        String xml = SpreadsheetLayout.write(layout);
        assertTrue(xml.contains("<bottomBorder>0</bottomBorder>"), xml);
        assertTrue(xml.contains("<border>0</border>"), xml);

        SpreadsheetLayout.Layout parsed = SpreadsheetLayout.parse(xml);
        assertTrue(parsed.unsupported().isEmpty(), "borderBottom must not be flagged unsupported: " + parsed.unsupported());
        SpreadsheetLayout.Cell p0 = parsed.areas().get(0).rows().get(0).get(0);
        SpreadsheetLayout.Cell p1 = parsed.areas().get(0).rows().get(0).get(1);
        assertNull(p0.border());
        assertEquals(Boolean.TRUE, p0.borderBottom());
        assertEquals(Boolean.TRUE, p1.border());
        assertNull(p1.borderBottom());

        byte[] png = SpreadsheetRender.png(parsed);
        assertTrue(png.length > 100);
    }

    @Test
    void immediateValidationSettleSettlesOnSingleIdleObservation() {
        ValidationSettle fast = ValidationSettle.immediate();
        assertFalse(fast.settled());
        assertTrue(fast.poll(0, true));
        assertEquals(1, fast.quietPolls());
        assertTrue(fast.settled());

        ValidationSettle normal = new ValidationSettle();
        assertFalse(normal.poll(0, true));
        assertFalse(normal.settled());
    }
}
