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

import org.junit.jupiter.api.Test;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

import io.github.keyfire.edtbridge.edt.FormWriteGateway;

class FormButtonHintsToolTest {

    @Test
    void renderItemIncludesWarningOnlyWhenPresent() {
        FormWriteGateway.FormItemResult res = new FormWriteGateway.FormItemResult();
        res.ok = true;
        res.applied = false;
        res.formFqn = "DataProcessor.Sample.Form.Form";
        res.kind = "button";
        res.name = "RefreshButton";
        res.parent = "ItemsCommandBar";
        res.command = "Refresh";
        res.formFound = true;
        res.parentFound = true;
        res.nameAvailable = true;

        JsonObject withoutWarning = JsonParser.parseString(ToolJson.renderItem(res)).getAsJsonObject();
        assertFalse(withoutWarning.has("warning"));

        res.warning = "Button on a table command bar uses command \"Refresh\" with currentRowUse=Auto.";
        JsonObject withWarning = JsonParser.parseString(ToolJson.renderItem(res)).getAsJsonObject();
        assertEquals(res.warning, withWarning.get("warning").getAsString());
    }

    @Test
    void commandAndButtonDescriptorsDocumentPitfalls() {
        for (JsonObject descriptor : java.util.List.of(
                new AddFormCommandTool().descriptor(),
                new ModifyFormCommandTool().descriptor())) {
            String rowUse = descriptor.getAsJsonObject("inputSchema")
                    .getAsJsonObject("properties")
                    .getAsJsonObject("currentRowUse")
                    .get("description").getAsString();
            assertTrue(rowUse.contains("Auto") && rowUse.contains("DontUse"), rowUse);
            assertTrue(rowUse.contains("table command bar"), rowUse);
        }

        for (JsonObject descriptor : java.util.List.of(
                new AddFormItemTool().descriptor(),
                new ModifyFormItemTool().descriptor())) {
            String importance = descriptor.getAsJsonObject("inputSchema")
                    .getAsJsonObject("properties")
                    .getAsJsonObject("buttonImportance")
                    .get("description").getAsString();
            assertTrue(importance.contains("Version 8.5"), importance);
            assertTrue(importance.contains("Normal"), importance);
            assertTrue(importance.contains("defaultButton"), importance);
        }
    }
}
