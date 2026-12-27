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

import java.io.FileNotFoundException;
import java.nio.file.AccessDeniedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class UnreadableFilesTest {

    @Test
    void readableTreeReportsNoUnreadableFiles(@TempDir Path tmp) throws Exception {
        Path src = Files.createDirectories(tmp.resolve("src/CommonModules/Mod"));
        Path bsl = src.resolve("Module.bsl");
        Files.writeString(bsl, "Procedure Test() Export\nEndProcedure\n");

        List<UnreadableFiles.Entry> found = UnreadableFiles.scan(tmp, tmp.resolve("src"), null, List.of());
        assertTrue(found.isEmpty());
        assertNull(UnreadableFiles.inspectFile(bsl, "src/CommonModules/Mod/Module.bsl"));
    }

    @Test
    void detectsPermissionFailureChainAndBuildsEntry(@TempDir Path tmp) throws Exception {
        Path bsl = tmp.resolve("Module.bsl");
        Files.writeString(bsl, "// test\n");

        Throwable nested = new RuntimeException("outer",
                new FileNotFoundException(bsl + " (Permission denied)"));
        assertTrue(UnreadableFiles.isPermissionFailure(nested));
        assertTrue(UnreadableFiles.isPermissionFailure(new AccessDeniedException(bsl.toString())));
        assertFalse(UnreadableFiles.isPermissionFailure(new IllegalArgumentException("bad arg")));

        UnreadableFiles.Entry entry = UnreadableFiles.inspectAfterFailure(bsl, "src/Module.bsl", nested);
        assertNotNull(entry);
        assertEquals("src/Module.bsl", entry.relativePath());
        String text = UnreadableFiles.describe(entry);
        assertTrue(text.contains("Permission denied"), text);
        assertTrue(text.contains("src/Module.bsl"), text);
    }

    @Test
    void describeIncludesOwnerAndPermissionsWhenPresent() {
        UnreadableFiles.Entry entry = new UnreadableFiles.Entry(
                "src/ExternalDataProcessors/Demo/Forms/Main/Module.bsl",
                "/workspace/Demo/src/ExternalDataProcessors/Demo/Forms/Main/Module.bsl",
                "agent",
                "rw-------",
                "file is not readable");
        String desc = UnreadableFiles.describe(entry);
        assertEquals(
                "File is not readable by EDT process (Permission denied): "
                        + "src/ExternalDataProcessors/Demo/Forms/Main/Module.bsl "
                        + "[owner=agent, permissions=rw-------]",
                desc);
    }
}
