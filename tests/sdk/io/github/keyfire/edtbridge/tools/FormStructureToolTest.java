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
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;

import org.junit.jupiter.api.Test;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

import io.github.keyfire.edtbridge.edt.FormGateway;

class FormStructureToolTest {

    @Test
    void descriptorExposesFlatMaxDepthAndRootItem() {
        JsonObject props = new FormStructureTool().descriptor()
                .getAsJsonObject("inputSchema")
                .getAsJsonObject("properties");

        assertNotNull(props.getAsJsonObject("flat"));
        assertEquals("boolean", props.getAsJsonObject("flat").get("type").getAsString());

        assertNotNull(props.getAsJsonObject("maxDepth"));
        assertEquals("integer", props.getAsJsonObject("maxDepth").get("type").getAsString());

        assertNotNull(props.getAsJsonObject("rootItem"));
        assertEquals("string", props.getAsJsonObject("rootItem").get("type").getAsString());
    }

    @Test
    void flatNodesJsonProducesShallowPreorderListWithParentAndDepth() {
        FormGateway.FormNode root = new FormGateway.FormNode();
        root.id = 1;
        root.name = "HeaderGroup";
        root.kind = "FormGroup";

        FormGateway.FormNode child = new FormGateway.FormNode();
        child.id = 2;
        child.name = "NestedGroup";
        child.kind = "FormGroup";
        child.hasChildren = Boolean.TRUE;

        FormGateway.FormNode leaf = new FormGateway.FormNode();
        leaf.id = 3;
        leaf.name = "TotalField";
        leaf.kind = "FormField";

        child.children.add(leaf);
        root.children.add(child);

        JsonArray flat = FormStructureTool.flatNodesJson(List.of(root));
        assertEquals(3, flat.size());

        JsonObject first = flat.get(0).getAsJsonObject();
        assertEquals("HeaderGroup", first.get("name").getAsString());
        assertEquals(0, first.get("depth").getAsInt());
        assertFalse(first.has("parent"));
        assertFalse(first.has("items"));

        JsonObject second = flat.get(1).getAsJsonObject();
        assertEquals("NestedGroup", second.get("name").getAsString());
        assertEquals(1, second.get("depth").getAsInt());
        assertEquals("HeaderGroup", second.get("parent").getAsString());
        assertTrue(second.get("hasChildren").getAsBoolean());
        assertFalse(second.has("items"));

        JsonObject third = flat.get(2).getAsJsonObject();
        assertEquals("TotalField", third.get("name").getAsString());
        assertEquals(2, third.get("depth").getAsInt());
        assertEquals("NestedGroup", third.get("parent").getAsString());
        assertFalse(third.has("items"));
    }

    @Test
    void attributesCarryTheirColumnsAndTheColumnsTheFormAddsToTheirTables() {
        FormGateway.FormDetails details = new FormGateway.FormDetails();
        FormGateway.FormAttr table = new FormGateway.FormAttr();
        table.name = "Таблица";
        table.valueType = "ТаблицаЗначений";
        table.columns.add(column("Номенклатура", "Строка(100)"));
        table.columns.add(column("Отметка", null));
        FormGateway.FormAttr object = new FormGateway.FormAttr();
        object.name = "Объект";
        object.main = true;
        FormGateway.FormAttrAdditionalColumns added = new FormGateway.FormAttrAdditionalColumns();
        added.tablePath = "Объект.Состав";
        added.columns.add(column("Картинка", "Число(10)"));
        object.additionalColumns.add(added);
        FormGateway.FormAttr plain = new FormGateway.FormAttr();
        plain.name = "Период";
        details.attributes.addAll(List.of(table, object, plain));

        JsonArray attributes = FormStructureTool.attributesJson(details);

        JsonArray columns = attributes.get(0).getAsJsonObject().getAsJsonArray("columns");
        assertEquals(2, columns.size());
        assertEquals("Номенклатура", columns.get(0).getAsJsonObject().get("name").getAsString());
        assertEquals("Строка(100)", columns.get(0).getAsJsonObject().get("valueType").getAsString());
        assertFalse(columns.get(1).getAsJsonObject().has("valueType"));
        assertFalse(attributes.get(0).getAsJsonObject().has("additionalColumns"));
        JsonObject tableColumns = attributes.get(1).getAsJsonObject().getAsJsonArray("additionalColumns")
                .get(0).getAsJsonObject();
        assertEquals("Объект.Состав", tableColumns.get("tablePath").getAsString());
        assertEquals("Картинка", tableColumns.getAsJsonArray("columns").get(0).getAsJsonObject().get("name")
                .getAsString());
        assertFalse(attributes.get(1).getAsJsonObject().has("columns"));
        assertFalse(attributes.get(2).getAsJsonObject().has("columns"));
        assertFalse(attributes.get(2).getAsJsonObject().has("additionalColumns"));
    }

    @Test
    void parametersJsonIncludesKeyParameterAndCommentWhenPresent() {
        FormGateway.FormDetails details = new FormGateway.FormDetails();
        FormGateway.FormParam key = new FormGateway.FormParam();
        key.name = "FilterCode";
        key.valueType = "Строка(50)";
        key.keyParameter = true;
        key.comment = "Lookup key";

        FormGateway.FormParam plain = new FormGateway.FormParam();
        plain.name = "ReadOnlyMode";
        plain.valueType = "Булево";

        details.parameters.addAll(List.of(key, plain));

        JsonArray params = FormStructureTool.parametersJson(details);
        assertEquals(2, params.size());

        JsonObject first = params.get(0).getAsJsonObject();
        assertEquals("FilterCode", first.get("name").getAsString());
        assertEquals("Строка(50)", first.get("valueType").getAsString());
        assertTrue(first.get("keyParameter").getAsBoolean());
        assertEquals("Lookup key", first.get("comment").getAsString());

        JsonObject second = params.get(1).getAsJsonObject();
        assertEquals("ReadOnlyMode", second.get("name").getAsString());
        assertEquals("Булево", second.get("valueType").getAsString());
        assertFalse(second.has("keyParameter"));
        assertFalse(second.has("comment"));
    }

    private static FormGateway.FormAttrColumn column(String name, String valueType) {
        FormGateway.FormAttrColumn column = new FormGateway.FormAttrColumn();
        column.name = name;
        column.valueType = valueType;
        return column;
    }
}
