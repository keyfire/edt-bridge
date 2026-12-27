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
package io.github.keyfire.edtbridge.tools;

import static org.junit.jupiter.api.Assertions.*;

import java.util.ArrayList;
import java.util.List;

import org.junit.jupiter.api.Test;

import com._1c.g5.v8.dt.compare.matching.MatchingStrategy;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

class CompareConfigurationsToolTest {

    @Test
    void descriptorIncludesNameThenUuidAcrossEdtVersions() {
        JsonObject descriptor = new CompareConfigurationsTool().descriptor();
        JsonArray choices = descriptor.getAsJsonObject("inputSchema")
                .getAsJsonObject("properties")
                .getAsJsonObject("matching")
                .getAsJsonArray("enum");
        List<String> values = new ArrayList<>();
        for (var element : choices) {
            values.add(element.getAsString());
        }
        assertTrue(values.contains("UUID"));
        assertTrue(values.contains("NAME"));
        assertTrue(values.contains("UUID_THEN_NAME"));
        assertTrue(values.contains("NAME_THEN_UUID"));
        assertEquals(values.size(), new java.util.LinkedHashSet<>(values).size());
    }

    @Test
    void parseMatchingStrategyReportsVersionRequirementWhenNameThenUuidIsAbsent() {
        boolean hasNameThenUuid = java.util.Arrays.stream(MatchingStrategy.values())
                .anyMatch(s -> "NAME_THEN_UUID".equals(s.name()));
        if (hasNameThenUuid) {
            assertEquals("NAME_THEN_UUID", CompareConfigurationsTool.parseMatchingStrategy("name_then_uuid").name());
        } else {
            IllegalArgumentException ex = assertThrows(IllegalArgumentException.class,
                    () -> CompareConfigurationsTool.parseMatchingStrategy("NAME_THEN_UUID"));
            assertTrue(ex.getMessage().contains("2027.1"));
        }
        assertEquals(MatchingStrategy.UUID_THEN_NAME, CompareConfigurationsTool.parseMatchingStrategy(null));
        assertThrows(IllegalArgumentException.class,
                () -> CompareConfigurationsTool.parseMatchingStrategy("NO_SUCH_STRATEGY"));
    }
}
