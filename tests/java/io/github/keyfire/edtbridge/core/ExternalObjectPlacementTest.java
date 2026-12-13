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

class ExternalObjectPlacementTest {
    @Test
    void theProjectsOwnBaseOrNoneFitsAndAnotherIsRefused() {
        assertNull(ExternalObjectPlacement.baseProjectConflict("DataProc", null, "SM"));
        assertNull(ExternalObjectPlacement.baseProjectConflict("DataProc", " ", "SM"));
        assertNull(ExternalObjectPlacement.baseProjectConflict("DataProc", " SM ", "SM"));
        String other = ExternalObjectPlacement.baseProjectConflict("DataProc", "Base", "SM");
        assertTrue(other.contains("bound to the base configuration project SM"), other);
        String standalone = ExternalObjectPlacement.baseProjectConflict("Tools", "SM", null);
        assertTrue(standalone.contains("Tools is standalone"), standalone);
    }

    @Test
    void theProjectsOwnScriptVariantOrNoneFitsAndAnotherIsRefused() {
        assertNull(ExternalObjectPlacement.scriptVariantConflict("DataProc", null, "Russian"));
        assertNull(ExternalObjectPlacement.scriptVariantConflict("DataProc", "russian", "Russian"));
        assertNull(ExternalObjectPlacement.scriptVariantConflict("DataProc", "English", null));
        String other = ExternalObjectPlacement.scriptVariantConflict("DataProc", "English", "Russian");
        assertTrue(other.contains("uses the Russian script variant"), other);
    }

    @Test
    void aNameIsHeldByAProcessorOrAReportOfAnyCase() {
        List<String> existing = List.of("ExternalDataProcessor.Импорт", "ExternalReport.Сверка");
        assertEquals("ExternalDataProcessor.Импорт", ExternalObjectPlacement.holderOf("ИМПОРТ", existing));
        assertEquals("ExternalReport.Сверка", ExternalObjectPlacement.holderOf("Сверка", existing));
        assertNull(ExternalObjectPlacement.holderOf("Выгрузка", existing));
        assertNull(ExternalObjectPlacement.holderOf("Импорт", List.of()));
    }
}
