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

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

import com.google.gson.JsonObject;

class DynamicListAttributeToolTest {

    @Test
    void addFormAttributeExposesDynamicListParameters() {
        JsonObject props = new AddFormAttributeTool().descriptor()
                .getAsJsonObject("inputSchema")
                .getAsJsonObject("properties");

        assertNotNull(props.getAsJsonObject("mainTable"));
        assertEquals("string", props.getAsJsonObject("mainTable").get("type").getAsString());
        assertTrue(props.getAsJsonObject("mainTable").get("description").getAsString().contains("DynamicList"));

        assertNotNull(props.getAsJsonObject("customQuery"));
        assertEquals("boolean", props.getAsJsonObject("customQuery").get("type").getAsString());

        assertNotNull(props.getAsJsonObject("queryText"));
        assertEquals("string", props.getAsJsonObject("queryText").get("type").getAsString());

        assertNotNull(props.getAsJsonObject("autoSaveUserSettings"));
        assertEquals("boolean", props.getAsJsonObject("autoSaveUserSettings").get("type").getAsString());
    }

    @Test
    void modifyFormAttributeExposesDynamicListAndListSettingsParameters() {
        JsonObject props = new ModifyFormAttributeTool().descriptor()
                .getAsJsonObject("inputSchema")
                .getAsJsonObject("properties");

        assertEquals("string", props.getAsJsonObject("mainTable").get("type").getAsString());
        assertEquals("boolean", props.getAsJsonObject("customQuery").get("type").getAsString());
        assertEquals("string", props.getAsJsonObject("queryText").get("type").getAsString());
        assertEquals("boolean", props.getAsJsonObject("autoSaveUserSettings").get("type").getAsString());
        assertEquals("array", props.getAsJsonObject("useAlways").get("type").getAsString());
        assertEquals("object", props.getAsJsonObject("listSettings").get("type").getAsString());
        JsonObject lsProps = props.getAsJsonObject("listSettings").getAsJsonObject("properties");
        assertEquals("object", lsProps.getAsJsonObject("order").getAsJsonObject("items").get("type").getAsString());
        assertEquals("object", lsProps.getAsJsonObject("filter").getAsJsonObject("items").get("type").getAsString());
        assertTrue(new ReadDcsTool().descriptor().get("description").getAsString().contains("ListSettings.dcss"));
        assertTrue(new ReplaceDcsTool().descriptor().get("description").getAsString().contains("ListSettings.dcss"));
    }
}
