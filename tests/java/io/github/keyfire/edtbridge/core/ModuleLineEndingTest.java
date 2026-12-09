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

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class ModuleLineEndingTest {

    private static final byte[] CRLF_XML = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\r\n<form/>\r\n"
            .getBytes(StandardCharsets.UTF_8);
    private static final byte[] LF_XML = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<mdo/>\n"
            .getBytes(StandardCharsets.UTF_8);

    @Test
    void textWithLinesKeepsItsOwnBreak() {
        assertEquals("\r\n", ModuleLineEnding.of("Процедура А()\r\nКонецПроцедуры"));
        assertEquals("\n", ModuleLineEnding.of("Процедура А()\nКонецПроцедуры"));
        assertEquals("\r\n", ModuleLineEnding.of("mixed\nlines\r\n"));
        assertNull(ModuleLineEnding.of(""));
        assertNull(ModuleLineEnding.of("// one line"));
        assertNull(ModuleLineEnding.of((String) null));
    }

    @Test
    void firstBreakOfAFileDecides() {
        assertEquals("\r\n", ModuleLineEnding.of(CRLF_XML));
        assertEquals("\n", ModuleLineEnding.of(LF_XML));
        assertEquals("\n", ModuleLineEnding.of("\nrest\r\n".getBytes(StandardCharsets.UTF_8)));
        assertNull(ModuleLineEnding.of(new byte[0]));
        assertNull(ModuleLineEnding.of((byte[]) null));
    }

    @Test
    void formModuleLooksAtItsFormFirst() {
        List<String> files = ModuleLineEnding.evidence("src/ExternalDataProcessors/Import/Forms/Main/Module.bsl");
        assertEquals("src/ExternalDataProcessors/Import/Forms/Main/Form.form", files.get(0));
        assertTrue(files.contains("src/ExternalDataProcessors/Import/Import.mdo"));
        assertFalse(files.contains("src/src.mdo") || files.contains("src/Form.form"),
                "the walk stops below src: " + files);
    }

    @Test
    void objectCommandCommonAndConfigurationModulesFindTheirMdo() {
        assertTrue(ModuleLineEnding.evidence("src/Catalogs/Items/ObjectModule.bsl")
                .contains("src/Catalogs/Items/Items.mdo"));
        assertTrue(ModuleLineEnding.evidence("src/Catalogs/Items/Commands/Print/CommandModule.bsl")
                .contains("src/Catalogs/Items/Items.mdo"));
        assertTrue(ModuleLineEnding.evidence("src/CommonModules/Tools/Module.bsl")
                .contains("src/CommonModules/Tools/Tools.mdo"));
        assertTrue(ModuleLineEnding.evidence("src\\Configuration\\ManagedApplicationModule.bsl")
                .contains("src/Configuration/Configuration.mdo"));
        assertTrue(ModuleLineEnding.evidence("").isEmpty());
    }

    @Test
    void newModuleTakesTheBreakOfItsOwnersMetadata() {
        Map<String, byte[]> project = Map.of(
                "src/ExternalDataProcessors/Import/Import.mdo", CRLF_XML,
                "src/ExternalDataProcessors/Import/Forms/Main/Form.form", CRLF_XML);
        String eol = ModuleLineEnding.choose("", "src/ExternalDataProcessors/Import/ObjectModule.bsl",
                project::get, () -> "\n");
        assertEquals("\r\n", eol);
        assertEquals("\r\n", ModuleLineEnding.choose("", "src/ExternalDataProcessors/Import/Forms/Main/Module.bsl",
                project::get, () -> "\n"));
    }

    @Test
    void existingLinesWinWithoutReadingAnyFile() {
        List<String> read = new ArrayList<>();
        String eol = ModuleLineEnding.choose("Процедура А()\nКонецПроцедуры\n", "src/Catalogs/Items/ObjectModule.bsl",
                file -> { read.add(file); return CRLF_XML; }, () -> "\r\n");
        assertEquals("\n", eol);
        assertTrue(read.isEmpty());
    }

    @Test
    void nearestFileWithABreakDecides() {
        Map<String, byte[]> project = Map.of(
                "src/Catalogs/Items/Forms/List/Form.form", new byte[0],
                "src/Catalogs/Items/Items.mdo", LF_XML);
        assertEquals("\n", ModuleLineEnding.choose("", "src/Catalogs/Items/Forms/List/Module.bsl",
                project::get, () -> "\r\n"));
    }

    @Test
    void projectWithoutEvidenceFallsBack() {
        assertEquals("\r\n", ModuleLineEnding.choose("", "src/Catalogs/Items/ObjectModule.bsl",
                file -> null, () -> "\r\n"));
        assertEquals("\n", ModuleLineEnding.choose("", "src/Catalogs/Items/ObjectModule.bsl",
                file -> null, () -> "\n"));
        assertEquals("\n", ModuleLineEnding.choose("// one line", "src/Catalogs/Items/ObjectModule.bsl",
                file -> null, () -> "\r"));
        assertEquals("\n", ModuleLineEnding.choose("", "src/Catalogs/Items/ObjectModule.bsl",
                file -> null, null));
    }
}
