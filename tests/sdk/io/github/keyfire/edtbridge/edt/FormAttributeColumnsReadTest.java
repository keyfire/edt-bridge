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
package io.github.keyfire.edtbridge.edt;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;

import org.junit.jupiter.api.Test;

import com._1c.g5.v8.dt.form.model.DataPath;
import com._1c.g5.v8.dt.form.model.FormAttribute;
import com._1c.g5.v8.dt.form.model.FormAttributeAdditionalColumns;
import com._1c.g5.v8.dt.form.model.FormAttributeColumn;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.StringQualifiers;
import com._1c.g5.v8.dt.mcore.Type;
import com._1c.g5.v8.dt.mcore.TypeDescription;

/**
 * {@code edt_form_structure} listed a value table attribute without its columns, so a column and its
 * type could only be read from {@code Form.form}.
 */
class FormAttributeColumnsReadTest {

    @Test
    void aValueTableAttributeListsItsColumnsWithTheirTypes() {
        FormAttribute table = attribute("Таблица");
        table.getColumns().add(column("Номенклатура", string(100)));
        table.getColumns().add(column("Количество", null));

        FormGateway.FormAttr read = FormGateway.attributeOf(table, FormGateway.DEFAULT_QUERY_LIMIT);

        assertEquals(List.of("Номенклатура", "Количество"), read.columns.stream().map(c -> c.name).toList());
        assertEquals("Строка(100)", read.columns.get(0).valueType);
        assertNull(read.columns.get(1).valueType);
        assertTrue(read.additionalColumns.isEmpty());
    }

    @Test
    void additionalColumnsComeWithThePathOfTheirTable() {
        FormAttribute object = attribute("Объект");
        FormAttributeAdditionalColumns added = FormFactory.eINSTANCE.createFormAttributeAdditionalColumns();
        DataPath path = FormFactory.eINSTANCE.createDataPath();
        path.getSegments().addAll(List.of("Объект", "Состав"));
        added.setTablePath(path);
        added.getColumns().add(column("Картинка", string(10)));
        object.getAdditionalColumns().add(added);

        FormGateway.FormAttr read = FormGateway.attributeOf(object, FormGateway.DEFAULT_QUERY_LIMIT);

        assertTrue(read.columns.isEmpty());
        assertEquals(1, read.additionalColumns.size());
        FormGateway.FormAttrAdditionalColumns table = read.additionalColumns.get(0);
        assertEquals("Объект.Состав", table.tablePath);
        assertEquals(1, table.columns.size());
        assertEquals("Картинка", table.columns.get(0).name);
        assertEquals("Строка(10)", table.columns.get(0).valueType);
    }

    @Test
    void anAttributeWithoutColumnsListsNone() {
        FormGateway.FormAttr read = FormGateway.attributeOf(attribute("Период"), FormGateway.DEFAULT_QUERY_LIMIT);

        assertTrue(read.columns.isEmpty());
        assertTrue(read.additionalColumns.isEmpty());
    }

    private static FormAttribute attribute(String name) {
        FormAttribute attribute = FormFactory.eINSTANCE.createFormAttribute();
        attribute.setName(name);
        return attribute;
    }

    private static FormAttributeColumn column(String name, TypeDescription valueType) {
        FormAttributeColumn column = FormFactory.eINSTANCE.createFormAttributeColumn();
        column.setName(name);
        column.setValueType(valueType);
        return column;
    }

    private static TypeDescription string(int length) {
        Type type = McoreFactory.eINSTANCE.createType();
        type.setName("String");
        type.setNameRu("Строка");
        TypeDescription description = McoreFactory.eINSTANCE.createTypeDescription();
        description.getTypes().add(type);
        StringQualifiers qualifiers = McoreFactory.eINSTANCE.createStringQualifiers();
        qualifiers.setLength(length);
        description.setStringQualifiers(qualifiers);
        return description;
    }
}
