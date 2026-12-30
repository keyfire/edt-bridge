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
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

import io.github.keyfire.edtbridge.edt.FormWriteGateway;

class AddFormParameterToolTest {

    @Test
    void descriptorExposesParameterPropertiesAndWriteFlag() {
        AddFormParameterTool tool = new AddFormParameterTool();
        assertEquals("edt_add_form_parameter", tool.name());
        assertTrue(tool.isWrite());

        JsonObject descriptor = tool.descriptor();
        JsonObject props = descriptor.getAsJsonObject("inputSchema").getAsJsonObject("properties");
        assertNotNull(props.getAsJsonObject("projectName"));
        assertNotNull(props.getAsJsonObject("formFqn"));
        assertNotNull(props.getAsJsonObject("name"));
        assertEquals("string", props.getAsJsonObject("type").get("type").getAsString());
        assertEquals("array", props.getAsJsonObject("types").get("type").getAsString());
        assertEquals("boolean", props.getAsJsonObject("keyParameter").get("type").getAsString());
        assertEquals("string", props.getAsJsonObject("comment").get("type").getAsString());
        assertEquals("boolean", props.getAsJsonObject("apply").get("type").getAsString());
    }

    @Test
    void resolveTypeSpecAcceptsTypeOrTypesAndRefusesAmbiguity() {
        JsonObject single = JsonParser.parseString("{\"type\":\" Строка(100) \"}").getAsJsonObject();
        assertEquals("Строка(100)", AddFormParameterTool.resolveTypeSpec(single));

        JsonObject composite = JsonParser.parseString(
                "{\"types\":[\"Строка(100)\", \"СправочникСсылка.Контрагенты\"]}").getAsJsonObject();
        assertEquals("Строка(100), СправочникСсылка.Контрагенты",
                AddFormParameterTool.resolveTypeSpec(composite));

        assertThrows(IllegalArgumentException.class, () -> AddFormParameterTool.resolveTypeSpec(
                JsonParser.parseString("{\"type\":\"Булево\",\"types\":[\"Булево\"]}").getAsJsonObject()));
        assertThrows(IllegalArgumentException.class, () -> AddFormParameterTool.resolveTypeSpec(
                JsonParser.parseString("{}").getAsJsonObject()));
        assertThrows(IllegalArgumentException.class, () -> AddFormParameterTool.resolveTypeSpec(
                JsonParser.parseString("{\"type\":\"  \"}").getAsJsonObject()));
        assertThrows(IllegalArgumentException.class, () -> AddFormParameterTool.resolveTypeSpec(
                JsonParser.parseString("{\"types\":[]}").getAsJsonObject()));
        assertThrows(IllegalArgumentException.class, () -> AddFormParameterTool.resolveTypeSpec(
                JsonParser.parseString("{\"types\":[\"Булево\", \"\"]}").getAsJsonObject()));
    }

    @Test
    void renderUsesParametersKeyForFormParameterResults() {
        FormWriteGateway.FormMemberResult res = new FormWriteGateway.FormMemberResult();
        res.ok = true;
        res.applied = false;
        res.formFqn = "CommonForm.FilterDialog";
        res.member = "parameter";
        res.name = "FilterCode";
        res.type = "Строка(50)";
        res.formFound = true;
        res.nameValid = true;
        res.nameAvailable = Boolean.TRUE;
        res.members.add("ExistingParam");
        res.properties.put("keyParameter", Boolean.TRUE);
        res.plan = "Add parameter \"FilterCode\" : Строка(50) to CommonForm.FilterDialog (keyParameter=true)";

        JsonObject rendered = JsonParser.parseString(ToolJson.render(res)).getAsJsonObject();
        assertEquals("parameter", rendered.get("member").getAsString());
        assertFalse(rendered.has("commands"));
        assertFalse(rendered.has("attributes"));
        JsonArray params = rendered.getAsJsonArray("parameters");
        assertEquals(1, params.size());
        assertEquals("ExistingParam", params.get(0).getAsString());
        assertTrue(rendered.getAsJsonObject("properties").get("keyParameter").getAsBoolean());
    }
}
