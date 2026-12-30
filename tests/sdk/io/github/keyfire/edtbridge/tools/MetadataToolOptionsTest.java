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

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

class MetadataToolOptionsTest {

    @Test void attributeToolsExposeNewFieldOptionsAndDecodeNestedJson() {
        for (JsonObject descriptor : List.of(
                new AddAttributeTool().descriptor(),
                new ModifyAttributeTool().descriptor())) {
            JsonObject props = descriptor.getAsJsonObject("inputSchema").getAsJsonObject("properties");
            for (String key : List.of("fullTextSearch", "fillChecking", "denyIncompleteValues",
                    "choiceParameters", "choiceParameterLinks")) {
                assertNotNull(props.get(key), key);
            }
        }

        JsonObject args = JsonParser.parseString("""
                {
                  "fullTextSearch": "Use",
                  "fillChecking": "ShowError",
                  "denyIncompleteValues": true,
                  "choiceParameters": [
                    {"name": "Отбор.Флаг", "value": false},
                    {"name": "Отбор.Сумма", "value": 42.5}
                  ],
                  "choiceParameterLinks": [
                    {"name": "Отбор.Владелец", "dataPath": "Owner", "valueChange": "DontChange"}
                  ]
                }
                """).getAsJsonObject();

        Map<String, Object> parsed = MetadataFieldToolOptions.values(args);
        assertEquals("Use", parsed.get("fullTextSearch"));
        assertEquals("ShowError", parsed.get("fillChecking"));
        assertEquals(Boolean.TRUE, parsed.get("denyIncompleteValues"));
        assertEquals(List.of(
                Map.of("name", "Отбор.Флаг", "value", false),
                Map.of("name", "Отбор.Сумма", "value", new BigDecimal("42.5"))),
                parsed.get("choiceParameters"));
        assertEquals(List.of(
                Map.of("name", "Отбор.Владелец", "dataPath", "Owner", "valueChange", "DontChange")),
                parsed.get("choiceParameterLinks"));
    }

    @Test void modifyObjectToolDecodesStructuredArrayProperties() {
        JsonObject args = JsonParser.parseString("""
                {
                  "properties": {
                    "version": "1.0.2.3",
                    "usePurposes": ["PersonalComputer", "MobileDevice"],
                    "source": ["CatalogObject.Products", "DocumentObject.Order"],
                    "addContent": [
                      {"object": "Catalog.Products", "autoRecord": "Allow"}
                    ],
                    "choiceParameters": [
                      {"name": "Отбор.ПометкаУдаления", "value": false}
                    ],
                    "conditionalAppearance": [
                      {
                        "use": true,
                        "fields": ["Status"],
                        "filter": [{"field": "Posted", "comparison": "Equal", "value": true}],
                        "appearance": {"TextColor": "#008000"}
                      }
                    ],
                    "parameters": [
                      {"name": "OpeningMode", "type": "String", "keyParameter": true},
                      {"name": "ReadOnly", "type": "Boolean"}
                    ]
                  }
                }
                """).getAsJsonObject();

        Map<String, Object> parsed = ModifyObjectTool.properties(args);
        assertEquals("1.0.2.3", parsed.get("version"));
        assertEquals(List.of("PersonalComputer", "MobileDevice"), parsed.get("usePurposes"));
        assertEquals(List.of("CatalogObject.Products", "DocumentObject.Order"), parsed.get("source"));
        assertEquals(List.of(Map.of("object", "Catalog.Products", "autoRecord", "Allow")), parsed.get("addContent"));
        assertEquals(List.of(Map.of("name", "Отбор.ПометкаУдаления", "value", false)), parsed.get("choiceParameters"));
        assertEquals(List.of(Map.of(
                "use", true,
                "fields", List.of("Status"),
                "filter", List.of(Map.of("field", "Posted", "comparison", "Equal", "value", true)),
                "appearance", Map.of("TextColor", "#008000"))),
                parsed.get("conditionalAppearance"));
        assertEquals(List.of(
                Map.of("name", "OpeningMode", "type", "String", "keyParameter", true),
                Map.of("name", "ReadOnly", "type", "Boolean")),
                parsed.get("parameters"));
    }
}
