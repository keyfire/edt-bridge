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

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.lang.reflect.Proxy;
import java.util.List;
import java.util.Map;

import org.eclipse.emf.ecore.EObject;
import org.junit.jupiter.api.Test;

import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.md.PredefinedItemUtil;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.StringValue;
import com._1c.g5.v8.dt.metadata.mdclass.Catalog;
import com._1c.g5.v8.dt.metadata.mdclass.CatalogPredefined;
import com._1c.g5.v8.dt.metadata.mdclass.CatalogPredefinedItem;
import com._1c.g5.v8.dt.metadata.mdclass.Document;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;

/**
 * Offline regression for the predefined read path: real {@code MdClassFactory} EMF fixtures,
 * the BM boundary mocked with a {@link Proxy} transaction (the house
 * {@code MetadataAndFormRegressionTest} style). No live EDT is involved.
 */
class PredefinedGatewayTest {

    @Test
    void treeRendersNestedPathsWithCodeAndFolder() {
        Catalog catalog = catalog("Товары");
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        CatalogPredefinedItem folder = item("Группа", true);
        CatalogPredefinedItem child = item("Элемент", false);
        child.setCode(stringValue("001"));
        folder.getContent().add(child);
        container.getItems().add(folder);

        List<PredefinedGateway.ItemNode> nodes = PredefinedGateway.treeOf(container, 0);
        assertEquals(2, nodes.size());
        PredefinedGateway.ItemNode renderedFolder = nodes.get(0);
        PredefinedGateway.ItemNode renderedChild = nodes.get(1);
        assertEquals("Группа", renderedFolder.path);
        assertEquals("Группа", renderedFolder.name);
        assertTrue(renderedFolder.isFolder);
        assertEquals("Группа/Элемент", renderedChild.path);
        assertEquals("Элемент", renderedChild.name);
        assertFalse(renderedChild.isFolder);
        assertEquals("001", renderedChild.code);
        assertEquals("001", PredefinedGateway.codeOf(child));
        assertNull(renderedFolder.code);
        assertEquals(1, renderedFolder.children.size());
        assertEquals("Группа/Элемент", renderedFolder.children.get(0).path);
        assertTrue(renderedChild.children.isEmpty());
    }

    @Test
    void treeLimitMarksTruncatedOffline() {
        Catalog catalog = catalog("Товары");
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        for (int i = 0; i < 201; i++) {
            container.getItems().add(item("Элемент" + i, false));
        }
        // The Russian kind prefix goes through the shared normalizer on its way to the transaction.
        PredefinedGateway.PredefinedResult result = PredefinedGateway.readTree(
                transaction(Map.of("Catalog.Товары", catalog)), "Справочник.Товары", 200);
        assertTrue(result.ok);
        assertEquals(201, result.total);
        assertTrue(result.truncated);
        assertEquals(200, result.items.size());
        assertEquals("Catalog.Товары", result.ownerFqn);
    }

    @Test
    void unsupportedOwnerHasNoPredefined() {
        Document document = MdClassFactory.eINSTANCE.createDocument();
        document.setName("Заказ");
        assertFalse(PredefinedItemUtil.isPredefinedSupports(document));
        PredefinedGateway.PredefinedResult result = PredefinedGateway.readTree(
                transaction(Map.of("Document.Заказ", document)), "Document.Заказ", 200);
        assertFalse(result.ok);
        assertNotNull(result.message);
    }

    @Test
    void nullContainerReadsEmpty() {
        Catalog catalog = catalog("Пустой");
        PredefinedGateway.PredefinedResult result = PredefinedGateway.readTree(
                transaction(Map.of("Catalog.Пустой", catalog)), "Catalog.Пустой", 200);
        assertTrue(result.ok);
        assertEquals(0, result.total);
        assertFalse(result.truncated);
        assertTrue(result.items.isEmpty());
    }

    private static Catalog catalog(String name) {
        Catalog catalog = MdClassFactory.eINSTANCE.createCatalog();
        catalog.setName(name);
        return catalog;
    }

    private static CatalogPredefinedItem item(String name, boolean folder) {
        CatalogPredefinedItem item = MdClassFactory.eINSTANCE.createCatalogPredefinedItem();
        item.setName(name);
        item.setIsFolder(folder);
        return item;
    }

    private static StringValue stringValue(String value) {
        StringValue sv = McoreFactory.eINSTANCE.createStringValue();
        sv.setValue(value);
        return sv;
    }

    private static IBmTransaction transaction(Map<String, EObject> objects) {
        return (IBmTransaction) Proxy.newProxyInstance(IBmTransaction.class.getClassLoader(),
                new Class<?>[] {IBmTransaction.class}, (proxy, method, args) -> {
                    if ("getTopObjectByFqn".equals(method.getName())) {
                        return objects.get(args[0]);
                    }
                    throw new UnsupportedOperationException(method.getName());
                });
    }
}
