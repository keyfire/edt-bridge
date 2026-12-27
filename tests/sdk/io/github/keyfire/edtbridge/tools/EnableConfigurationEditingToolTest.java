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

import com.e1c.g5.v8.dt.distribution.model.UserSupportMode;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

class EnableConfigurationEditingToolTest {

    @Test
    void descriptorExposesInitialSupportModeOptions() {
        JsonObject props = new EnableConfigurationEditingTool().descriptor()
                .getAsJsonObject("inputSchema")
                .getAsJsonObject("properties");
        for (String key : List.of("changesAllowedMode", "changesNotRecommendedMode")) {
            assertTrue(props.has(key), "missing " + key);
            JsonArray choices = props.getAsJsonObject(key).getAsJsonArray("enum");
            List<String> values = new ArrayList<>();
            for (var el : choices) values.add(el.getAsString());
            assertEquals(List.of("CHANGES_NOT_ALLOWED", "CHANGES_ALLOWED", "CANCELLED"), values);
        }
    }

    @Test
    void parseModeDefaultsToChangesNotAllowedAndValidatesInput() {
        assertEquals(UserSupportMode.CHANGES_NOT_ALLOWED,
                EnableConfigurationEditingTool.parseMode(null, "changesAllowedMode"));
        assertEquals(UserSupportMode.CHANGES_NOT_ALLOWED,
                EnableConfigurationEditingTool.parseMode("  ", "changesAllowedMode"));
        assertEquals(UserSupportMode.CHANGES_ALLOWED,
                EnableConfigurationEditingTool.parseMode("changes_allowed", "changesAllowedMode"));
        assertEquals(UserSupportMode.CANCELLED,
                EnableConfigurationEditingTool.parseMode("CANCELLED", "changesNotRecommendedMode"));
        IllegalArgumentException ex = assertThrows(IllegalArgumentException.class,
                () -> EnableConfigurationEditingTool.parseMode("INVALID", "changesAllowedMode"));
        assertTrue(ex.getMessage().contains("changesAllowedMode"));
    }
}
