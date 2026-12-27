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
package io.github.keyfire.edtbridge.mcp;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import org.junit.jupiter.api.Test;
import com.google.gson.JsonObject;
import io.github.keyfire.edtbridge.core.PersonalData;

class StructuredContentTest {

    @Test
    void textResultPopulatesStructuredContentForJsonObjectsOnly() {
        JsonObject obj = McpServer.textResult("{\"ok\": true, \"total\": 5}");
        assertTrue(obj.has("structuredContent"));
        assertTrue(obj.getAsJsonObject("structuredContent").get("ok").getAsBoolean());
        assertEquals(5, obj.getAsJsonObject("structuredContent").get("total").getAsInt());

        JsonObject plain = McpServer.textResult("ERROR  src/Mod.bsl:1  problem");
        assertFalse(plain.has("structuredContent"));

        JsonObject err = McpServer.toolError("something failed");
        assertTrue(err.get("isError").getAsBoolean());
        assertFalse(err.has("structuredContent"));
    }

    @Test
    void personalDataFilterResyncsStructuredContentWithMaskedValues() {
        JsonObject raw = McpServer.textResult("{\"user\": \"user@example.com\", \"count\": 1}");
        assertEquals("user@example.com",
                raw.getAsJsonObject("structuredContent").get("user").getAsString());

        PersonalData filter = new PersonalData(PersonalData.Mode.REDACT, "salt", List.of(), List.of());
        JsonObject masked = PersonalDataFilter.apply(raw, filter);
        assertTrue(masked.has("structuredContent"));
        JsonObject sc = masked.getAsJsonObject("structuredContent");
        assertFalse(sc.get("user").getAsString().contains("user@example.com"), sc.toString());
        assertTrue(sc.has("piiFilter"));
    }
}
