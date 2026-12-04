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
import static org.junit.jupiter.api.Assertions.assertNotEquals;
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
import com._1c.g5.v8.dt.mcore.NumberQualifiers;
import com._1c.g5.v8.dt.mcore.NumberValue;
import com._1c.g5.v8.dt.mcore.StringQualifiers;
import com._1c.g5.v8.dt.mcore.StringValue;
import com._1c.g5.v8.dt.mcore.Type;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.metadata.common.AllowedLength;
import com._1c.g5.v8.dt.metadata.mdclass.Catalog;
import com._1c.g5.v8.dt.metadata.mdclass.CatalogCodeType;
import com._1c.g5.v8.dt.metadata.mdclass.CatalogPredefined;
import com._1c.g5.v8.dt.metadata.mdclass.CatalogPredefinedItem;
import com._1c.g5.v8.dt.metadata.mdclass.ChartOfCharacteristicTypes;
import com._1c.g5.v8.dt.metadata.mdclass.ChartOfCharacteristicTypesPredefined;
import com._1c.g5.v8.dt.metadata.mdclass.ChartOfCharacteristicTypesPredefinedItem;
import com._1c.g5.v8.dt.metadata.mdclass.Document;
import com._1c.g5.v8.dt.metadata.mdclass.HierarchyType;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;
import com._1c.g5.v8.dt.metadata.mdclass.PredefinedItem;
import com._1c.g5.v8.dt.metadata.mdtype.CatalogTypes;
import com._1c.g5.v8.dt.metadata.mdtype.MdTypeFactory;
import com._1c.g5.v8.dt.platform.version.Version;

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

    @Test
    void siblingNameConflictOnlyWithinParent() {
        Catalog catalog = hierarchicalCatalog("Товары");
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        CatalogPredefinedItem a = item("А", true);
        CatalogPredefinedItem b = item("Б", true);
        a.getContent().add(item("Элемент", false));
        container.getItems().add(a);
        container.getItems().add(b);
        IBmTransaction tx = transaction(Map.of("Catalog.Товары", catalog));

        PredefinedGateway.AddResult underB = PredefinedGateway.planAdd(tx, "Catalog.Товары",
                "Элемент", "Б", null, null, false, null, Version.LATEST);
        assertTrue(underB.ok, underB.message);
        assertEquals(Boolean.TRUE, underB.nameAvailable);
        assertEquals("Б/Элемент", underB.itemPath);

        PredefinedGateway.AddResult underA = PredefinedGateway.planAdd(tx, "Catalog.Товары",
                "Элемент", "А", null, null, false, null, Version.LATEST);
        assertFalse(underA.ok);
        assertEquals(Boolean.FALSE, underA.nameAvailable);
        assertTrue(underA.conflictingPaths.contains("А/Элемент"), underA.conflictingPaths.toString());
    }

    @Test
    void codeConflictIsTreeWide() {
        Catalog catalog = hierarchicalCatalog("Товары");
        catalog.setCheckUnique(true);
        assertTrue(PredefinedItemUtil.isCheckUnique(catalog));
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        CatalogPredefinedItem a = item("А", true);
        CatalogPredefinedItem existing = item("Существующий", false);
        existing.setCode(stringValue("001"));
        a.getContent().add(existing);
        container.getItems().add(a);
        container.getItems().add(item("Б", true));
        IBmTransaction tx = transaction(Map.of("Catalog.Товары", catalog));

        PredefinedGateway.AddResult result = PredefinedGateway.planAdd(tx, "Catalog.Товары",
                "Другой", "Б", "001", null, false, null, Version.LATEST);
        assertFalse(result.ok);
        assertEquals(Boolean.FALSE, result.codeAvailable);
        assertTrue(result.conflictingPaths.contains("А/Существующий"), result.conflictingPaths.toString());
    }

    @Test
    void numberCodeNormalized() {
        // Number-code owner: the code is stored as an mcore Value, never a raw String. EDT does
        // not zero-pad number codes in the model (probed offline): normalizeCode leaves "1" as "1".
        Catalog number = catalog("Нумерация");
        number.setCodeType(CatalogCodeType.NUMBER);
        number.setCodeLength(9);
        PredefinedItem created = PredefinedGateway.createAndAttach(number, null, "Первый", "1", null, false, null);
        Object stored = PredefinedItemUtil.getPredefinedItemCode(created);
        assertTrue(stored instanceof NumberValue, "number-code owner stores a Value, not a raw String");
        assertEquals(PredefinedItemUtil.normalizeCode(false, true, 9, "1"), PredefinedGateway.codeOf(created));

        // Fixed-string owner: normalization visibly changes the code (space-padded to length).
        Catalog fixed = catalog("Фиксированный");
        fixed.setCodeType(CatalogCodeType.STRING);
        fixed.setCodeAllowedLength(AllowedLength.FIXED);
        fixed.setCodeLength(9);
        PredefinedItem padded = PredefinedGateway.createAndAttach(fixed, null, "Первый", "1", null, false, null);
        assertTrue(PredefinedItemUtil.getPredefinedItemCode(padded) instanceof StringValue);
        assertEquals(PredefinedItemUtil.normalizeCode(true, false, 9, "1"), PredefinedGateway.codeOf(padded));
        assertNotEquals("1", PredefinedGateway.codeOf(padded), "the raw input must not be stored");

        // Auto-code path: null code goes through generatePredefinedItemUniqueCode AND
        // mapStringToValue - the stored object is the Value kind, not a String. (EDT's generator
        // returns "" offline; its live uniqueness semantics are pinned in the live task.)
        PredefinedItem auto = PredefinedGateway.createAndAttach(number, null, "Второй", null, null, false, null);
        Object autoStored = PredefinedItemUtil.getPredefinedItemCode(auto);
        assertTrue(autoStored instanceof NumberValue, "the auto-generated code goes through mapStringToValue too");
        assertNotNull(PredefinedGateway.codeOf(auto));
    }

    @Test
    void folderRulesFollowHierarchy() {
        Catalog flat = catalog("Плоский");
        IBmTransaction tx = transaction(Map.of("Catalog.Плоский", flat));

        PredefinedGateway.AddResult folder = PredefinedGateway.planAdd(tx, "Catalog.Плоский",
                "Группа", null, null, null, true, null, Version.LATEST);
        assertFalse(folder.ok);
        assertNotNull(folder.message);

        PredefinedGateway.AddResult parented = PredefinedGateway.planAdd(tx, "Catalog.Плоский",
                "Элемент", "Группа", null, null, false, null, Version.LATEST);
        assertFalse(parented.ok);
        assertNotNull(parented.message);
    }

    @Test
    void containerAutoCreatedWithId() {
        Catalog catalog = catalog("Пустой");
        assertNull(catalog.getPredefined());

        PredefinedItem created = PredefinedGateway.createAndAttach(catalog, null, "Первый", null, "описание", false, null);
        assertNotNull(catalog.getPredefined(), "the container is auto-created when null");
        assertNotNull(created.getId());
        assertEquals("Первый", created.getName());
        assertEquals("описание", created.getDescription());
        assertEquals(1, PredefinedItemUtil.getPredefinedChildItems(catalog.getPredefined()).size());
    }

    @Test
    void coctTypeViaSharedEntryPoint() {
        ChartOfCharacteristicTypes coct = MdClassFactory.eINSTANCE.createChartOfCharacteristicTypes();
        coct.setName("Характеристики");
        String fqn = "ChartOfCharacteristicTypes.Характеристики";
        IBmTransaction tx = transaction(Map.of(fqn, coct, "Catalog.Товары", refCatalog("Товары")));

        // Unparseable spec: typeDescriptionFor's null path becomes a validation message (offline).
        PredefinedGateway.AddResult bad = PredefinedGateway.planAdd(tx, fqn,
                "Цвет", null, null, null, false, "НеТип(", Version.LATEST);
        assertFalse(bad.ok);
        assertNotNull(bad.message);

        // A parseable reference spec resolves through the shared entry point against the transaction.
        PredefinedGateway.AddResult ok = PredefinedGateway.planAdd(tx, fqn,
                "Цвет", null, null, null, false, "СправочникСсылка.Товары", Version.LATEST);
        assertTrue(ok.ok, ok.message);

        // The item carries the TypeDescription; a hand-built Строка(10) renders exactly so.
        // (Platform-type parsing needs EDT's live provider registry - pinned in the live task.)
        Type string = McoreFactory.eINSTANCE.createType();
        string.setName("Строка");
        TypeDescription td = McoreFactory.eINSTANCE.createTypeDescription();
        td.getTypes().add(string);
        StringQualifiers qualifiers = McoreFactory.eINSTANCE.createStringQualifiers();
        qualifiers.setLength(10);
        td.setStringQualifiers(qualifiers);
        PredefinedItem created = PredefinedGateway.createAndAttach(coct, null, "Цвет", null, null, false, td);
        assertEquals("Строка(10)",
                GatewaySupport.renderType(((ChartOfCharacteristicTypesPredefinedItem) created).getType()));
    }

    @Test
    void treeRendersCoctItemType() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        ChartOfCharacteristicTypesPredefined container = MdClassFactory.eINSTANCE.createChartOfCharacteristicTypesPredefined();
        coct.setPredefined(container);
        ChartOfCharacteristicTypesPredefinedItem color = coctItem("Цвет", false);
        color.setType(stringType(10));
        container.getItems().add(color);
        container.getItems().add(coctItem("Группа", true));

        List<PredefinedGateway.ItemNode> nodes = PredefinedGateway.treeOf(container, 0);
        assertEquals(2, nodes.size());
        assertEquals("Строка(10)", nodes.get(0).type);
        assertNull(nodes.get(1).type, "a folder has no value type");

        Catalog catalog = catalog("Товары");
        CatalogPredefined catalogContainer = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(catalogContainer);
        catalogContainer.getItems().add(item("Элемент", false));
        assertNull(PredefinedGateway.treeOf(catalogContainer, 0).get(0).type, "Catalog items have no value type");
    }

    @Test
    void readTreeExposesOwnerCharacteristicType() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        coct.setType(stringType(10));
        String fqn = "ChartOfCharacteristicTypes.Характеристики";
        PredefinedGateway.PredefinedResult result = PredefinedGateway.readTree(
                transaction(Map.of(fqn, coct)), fqn, 200);
        assertTrue(result.ok, result.message);
        assertEquals("Строка(10)", result.characteristicType);

        PredefinedGateway.PredefinedResult catalogResult = PredefinedGateway.readTree(
                transaction(Map.of("Catalog.Товары", catalog("Товары"))), "Catalog.Товары", 200);
        assertTrue(catalogResult.ok);
        assertNull(catalogResult.characteristicType, "only CoCT owners have a characteristic type");
    }

    @Test
    void containmentSeamRules() {
        // Empty owner = any type.
        assertNull(PredefinedGateway.typeContainmentError(stringType(20), null));
        assertNull(PredefinedGateway.typeContainmentError(stringType(20), McoreFactory.eINSTANCE.createTypeDescription()));
        // Empty item type is refused.
        assertTrue(PredefinedGateway.typeContainmentError(null, stringType(10)).contains("item type is empty"));
        assertTrue(PredefinedGateway.typeContainmentError(McoreFactory.eINSTANCE.createTypeDescription(), stringType(10))
                .contains("item type is empty"));
        // String length must fit; 0 means unlimited and exceeds any finite owner length.
        assertNull(PredefinedGateway.typeContainmentError(stringType(10), stringType(10)));
        assertNull(PredefinedGateway.typeContainmentError(stringType(5), stringType(10)));
        assertTrue(PredefinedGateway.typeContainmentError(stringType(20), stringType(10)).contains("not contained"));
        assertTrue(PredefinedGateway.typeContainmentError(stringType(0), stringType(10)).contains("not contained"));
        // Owner without qualifiers imposes no length constraint.
        assertNull(PredefinedGateway.typeContainmentError(stringType(20), stringType(0)));
        // Number precision and scale must fit.
        assertNull(PredefinedGateway.typeContainmentError(numberType(10, 2), numberType(15, 2)));
        assertTrue(PredefinedGateway.typeContainmentError(numberType(15, 2), numberType(10, 2)).contains("not contained"));
        assertTrue(PredefinedGateway.typeContainmentError(numberType(10, 3), numberType(10, 2)).contains("not contained"));
        // Composite membership: every member must be in the owner set.
        TypeDescription owner = compositeType("Строка", "Число", "Булево");
        assertNull(PredefinedGateway.typeContainmentError(compositeType("Строка", "Число"), owner));
        assertTrue(PredefinedGateway.typeContainmentError(compositeType("Строка", "Дата"), owner).contains("not contained"));
    }

    @Test
    void coctItemRequiresTypeOnAdd() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        String fqn = "ChartOfCharacteristicTypes.Характеристики";
        IBmTransaction tx = transaction(Map.of(fqn, coct));
        PredefinedGateway.AddResult res = PredefinedGateway.planAdd(tx, fqn, "Цвет",
                null, null, null, false, null, Version.LATEST);
        assertFalse(res.ok);
        assertTrue(res.message.contains("type is required"), res.message);
    }

    @Test
    void folderRejectsTypeOnAdd() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        coct.setHierarchical(true);
        String fqn = "ChartOfCharacteristicTypes.Характеристики";
        IBmTransaction tx = transaction(Map.of(fqn, coct));
        PredefinedGateway.AddResult res = PredefinedGateway.planAdd(tx, fqn, "Группа",
                null, null, null, true, "Строка", Version.LATEST);
        assertFalse(res.ok);
        assertTrue(res.message.contains("folders"), res.message);
    }

    @Test
    void addEnforcesContainment() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        coct.setType(stringType(10));
        String fqn = "ChartOfCharacteristicTypes.Характеристики";
        Catalog goods = refCatalog("Товары");
        IBmTransaction tx = transaction(Map.of(fqn, coct, "Catalog.Товары", goods));
        PredefinedGateway.AddResult foreign = PredefinedGateway.planAdd(tx, fqn, "Цвет",
                null, null, null, false, "СправочникСсылка.Товары", Version.LATEST);
        assertFalse(foreign.ok);
        assertTrue(foreign.message.contains("not contained"), foreign.message);

        // Owner type built from the SAME TypeItem the shared parser resolves the reference spec to.
        ChartOfCharacteristicTypes refCoct = coct("Ссылочные");
        TypeDescription ownerType = McoreFactory.eINSTANCE.createTypeDescription();
        ownerType.getTypes().add(goods.getProducedTypes().getRefType().getType());
        refCoct.setType(ownerType);
        String refFqn = "ChartOfCharacteristicTypes.Ссылочные";
        IBmTransaction refTx = transaction(Map.of(refFqn, refCoct, "Catalog.Товары", goods));
        PredefinedGateway.AddResult contained = PredefinedGateway.planAdd(refTx, refFqn, "Товар",
                null, null, null, false, "СправочникСсылка.Товары", Version.LATEST);
        assertTrue(contained.ok, contained.message);
    }

    @Test
    void addTypeOnCatalogRejected() {
        Catalog catalog = catalog("Товары");
        IBmTransaction tx = transaction(Map.of("Catalog.Товары", catalog));
        PredefinedGateway.AddResult res = PredefinedGateway.planAdd(tx, "Catalog.Товары", "Элемент",
                null, null, null, false, "Строка", Version.LATEST);
        assertFalse(res.ok);
        assertTrue(res.message.contains("type is only supported for ChartOfCharacteristicTypes"), res.message);
    }

    @Test
    void containerAutoCreatedWithCoctType() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        assertNull(coct.getPredefined());
        PredefinedItem created = PredefinedGateway.createAndAttach(coct, null, "Цвет", null, null, false, stringType(10));
        assertNotNull(coct.getPredefined(), "the container is auto-created");
        assertNotNull(created.getId());
        assertEquals("Строка(10)",
                GatewaySupport.renderType(((ChartOfCharacteristicTypesPredefinedItem) created).getType()));
    }

    @Test
    void modifyBlankTypeRejected() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        ChartOfCharacteristicTypesPredefined container = MdClassFactory.eINSTANCE.createChartOfCharacteristicTypesPredefined();
        coct.setPredefined(container);
        ChartOfCharacteristicTypesPredefinedItem target = coctItem("Цвет", false);
        target.setId(java.util.UUID.randomUUID());
        container.getItems().add(target);
        String fqn = "ChartOfCharacteristicTypes.Характеристики";
        IBmTransaction tx = transaction(Map.of(fqn, coct));
        PredefinedGateway.ModifyResult res = PredefinedGateway.planModify(tx, fqn, "Цвет",
                null, null, null, null, "", Version.LATEST);
        assertFalse(res.ok);
        assertTrue(res.message.contains("type cannot be cleared"), res.message);
    }

    @Test
    void modifyTypeOnCatalogRejected() {
        Catalog catalog = hierarchicalCatalog("Товары");
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        CatalogPredefinedItem target = item("Элемент", false);
        target.setId(java.util.UUID.randomUUID());
        container.getItems().add(target);
        IBmTransaction tx = transaction(Map.of("Catalog.Товары", catalog));
        PredefinedGateway.ModifyResult res = PredefinedGateway.planModify(tx, "Catalog.Товары", "Элемент",
                null, null, null, null, "Строка", Version.LATEST);
        assertFalse(res.ok);
        assertTrue(res.message.contains("type is only supported for ChartOfCharacteristicTypes"), res.message);
    }

    @Test
    void modifyTypeContainmentRefused() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        coct.setType(stringType(10));
        ChartOfCharacteristicTypesPredefined container = MdClassFactory.eINSTANCE.createChartOfCharacteristicTypesPredefined();
        coct.setPredefined(container);
        ChartOfCharacteristicTypesPredefinedItem target = coctItem("Цвет", false);
        target.setId(java.util.UUID.randomUUID());
        target.setType(stringType(5));
        container.getItems().add(target);
        String fqn = "ChartOfCharacteristicTypes.Характеристики";
        IBmTransaction tx = transaction(Map.of(fqn, coct, "Catalog.Товары", refCatalog("Товары")));
        PredefinedGateway.ModifyResult res = PredefinedGateway.planModify(tx, fqn, "Цвет",
                null, null, null, null, "СправочникСсылка.Товары", Version.LATEST);
        assertFalse(res.ok);
        assertTrue(res.message.contains("not contained"), res.message);
    }

    @Test
    void modifyTypeRefusedWhenNonEditable() {
        Catalog goods = refCatalog("Товары");
        ChartOfCharacteristicTypes coct = coct("Ссылочные");
        TypeDescription ownerType = McoreFactory.eINSTANCE.createTypeDescription();
        ownerType.getTypes().add(goods.getProducedTypes().getRefType().getType());
        coct.setType(ownerType);
        ChartOfCharacteristicTypesPredefined container = MdClassFactory.eINSTANCE.createChartOfCharacteristicTypesPredefined();
        coct.setPredefined(container);
        ChartOfCharacteristicTypesPredefinedItem target = coctItem("Товар", false);
        target.setId(java.util.UUID.randomUUID());
        target.setType(ownerType);
        container.getItems().add(target);
        String fqn = "ChartOfCharacteristicTypes.Ссылочные";
        IBmTransaction tx = transaction(Map.of(fqn, coct, "Catalog.Товары", goods));
        PredefinedGateway.ModifyResult res = PredefinedGateway.planModify(tx, fqn, "Товар",
                null, null, null, null, "СправочникСсылка.Товары", Version.LATEST);
        assertFalse(res.ok, "offline the detached item is the protected state");
        assertTrue(res.message.contains("type is not editable"), res.message);
    }

    @Test
    void folderToItemRequiresType() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        coct.setHierarchical(true);
        ChartOfCharacteristicTypesPredefined container = MdClassFactory.eINSTANCE.createChartOfCharacteristicTypesPredefined();
        coct.setPredefined(container);
        ChartOfCharacteristicTypesPredefinedItem folder = coctItem("Группа", true);
        folder.setId(java.util.UUID.randomUUID());
        container.getItems().add(folder);
        String fqn = "ChartOfCharacteristicTypes.Характеристики";
        IBmTransaction tx = transaction(Map.of(fqn, coct));
        PredefinedGateway.ModifyResult res = PredefinedGateway.planModify(tx, fqn, "Группа",
                null, null, null, false, null, Version.LATEST);
        assertFalse(res.ok);
        assertTrue(res.message.contains("requires a non-empty type"), res.message);
    }

    @Test
    void itemToFolderRejectsTypeOnModify() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        coct.setHierarchical(true);
        ChartOfCharacteristicTypesPredefined container = MdClassFactory.eINSTANCE.createChartOfCharacteristicTypesPredefined();
        coct.setPredefined(container);
        ChartOfCharacteristicTypesPredefinedItem target = coctItem("Цвет", false);
        target.setId(java.util.UUID.randomUUID());
        target.setType(stringType(10));
        container.getItems().add(target);
        String fqn = "ChartOfCharacteristicTypes.Характеристики";
        IBmTransaction tx = transaction(Map.of(fqn, coct));
        PredefinedGateway.ModifyResult res = PredefinedGateway.planModify(tx, fqn, "Цвет",
                null, null, null, true, "Строка(5)", Version.LATEST);
        assertFalse(res.ok);
        assertTrue(res.message.contains("folders"), res.message);
    }

    @Test
    void compositeOwnerEnforcesStringAndNumberQualifiers() {
        TypeDescription owner = compositeType("Строка", "Число", "Булево");
        StringQualifiers sq = McoreFactory.eINSTANCE.createStringQualifiers();
        sq.setLength(10);
        owner.setStringQualifiers(sq);
        NumberQualifiers nq = McoreFactory.eINSTANCE.createNumberQualifiers();
        nq.setPrecision(15);
        nq.setScale(2);
        owner.setNumberQualifiers(nq);

        assertNull(PredefinedGateway.typeContainmentError(stringType(5), owner));
        assertTrue(PredefinedGateway.typeContainmentError(stringType(20), owner).contains("not contained"));
        assertTrue(PredefinedGateway.typeContainmentError(stringType(0), owner).contains("not contained"));
        assertNull(PredefinedGateway.typeContainmentError(numberType(10, 2), owner));
        assertTrue(PredefinedGateway.typeContainmentError(numberType(16, 2), owner).contains("not contained"));
        assertTrue(PredefinedGateway.typeContainmentError(numberType(10, 3), owner).contains("not contained"));

        // Composite owner without qualifiers still allows qualified items.
        TypeDescription unconstrained = compositeType("Строка", "Число", "Булево");
        assertNull(PredefinedGateway.typeContainmentError(numberType(10, 2), unconstrained));
        assertNull(PredefinedGateway.typeContainmentError(stringType(20), unconstrained));
    }

    @Test
    void renameAndTypeCompose() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        ChartOfCharacteristicTypesPredefined container = MdClassFactory.eINSTANCE.createChartOfCharacteristicTypesPredefined();
        coct.setPredefined(container);
        ChartOfCharacteristicTypesPredefinedItem target = coctItem("Цвет", false);
        target.setId(java.util.UUID.randomUUID());
        container.getItems().add(target);
        container.getItems().add(coctItem("Сосед", false));
        String fqn = "ChartOfCharacteristicTypes.Характеристики";
        IBmTransaction tx = transaction(Map.of(fqn, coct));
        PredefinedGateway.ModifyResult res = PredefinedGateway.planModify(tx, fqn, "Цвет",
                "Сосед", null, null, null, "Строка", Version.LATEST);
        assertFalse(res.ok);
        assertEquals(Boolean.FALSE, res.nameAvailable, "the name conflict is reported before the type checks");
        assertTrue(res.message.contains("name already exists"), res.message);
    }

    @Test
    void modifyInPlaceSetsTypeKeepingId() {
        ChartOfCharacteristicTypes coct = coct("Характеристики");
        ChartOfCharacteristicTypesPredefined container = MdClassFactory.eINSTANCE.createChartOfCharacteristicTypesPredefined();
        coct.setPredefined(container);
        ChartOfCharacteristicTypesPredefinedItem target = coctItem("Цвет", false);
        target.setId(java.util.UUID.randomUUID());
        target.setDescription("старое");
        container.getItems().add(target);
        java.util.UUID before = target.getId();

        PredefinedGateway.modifyInPlace(coct, target, null, null, null, null, stringType(10));
        assertEquals(before, target.getId(), "modify never changes the item id");
        assertEquals("Цвет", target.getName());
        assertEquals("старое", target.getDescription());
        assertEquals("Строка(10)", GatewaySupport.renderType(target.getType()));
    }

    @Test
    void modifyPreservesId() {
        Catalog catalog = hierarchicalCatalog("Товары");
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        CatalogPredefinedItem folder = item("А", true);
        CatalogPredefinedItem target = item("Элемент", false);
        target.setId(java.util.UUID.randomUUID());
        target.setCode(stringValue("001"));
        target.setDescription("старое");
        folder.getContent().add(target);
        container.getItems().add(folder);
        java.util.UUID before = target.getId();

        PredefinedGateway.modifyInPlace(catalog, target, null, "002", "новое", null, null);
        assertEquals(before, target.getId(), "modify never changes the item id");
        assertEquals("002", PredefinedGateway.codeOf(target));
        assertEquals("новое", target.getDescription());
        assertEquals("Элемент", target.getName());
    }

    @Test
    void renameChecksSiblingsOnly() {
        Catalog catalog = hierarchicalCatalog("Товары");
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        CatalogPredefinedItem a = item("А", true);
        a.getContent().add(item("Элемент", false));
        a.getContent().add(item("Сосед", false));
        CatalogPredefinedItem b = item("Б", true);
        b.getContent().add(item("Другой", false));
        container.getItems().add(a);
        container.getItems().add(b);
        IBmTransaction tx = transaction(Map.of("Catalog.Товары", catalog));

        PredefinedGateway.ModifyResult other = PredefinedGateway.planModify(tx, "Catalog.Товары",
                "А/Элемент", "Другой", null, null, null, null, Version.LATEST);
        assertTrue(other.ok, other.message);
        assertEquals(Boolean.TRUE, other.nameAvailable);

        PredefinedGateway.ModifyResult own = PredefinedGateway.planModify(tx, "Catalog.Товары",
                "А/Элемент", "Сосед", null, null, null, null, Version.LATEST);
        assertFalse(own.ok);
        assertEquals(Boolean.FALSE, own.nameAvailable);

        PredefinedGateway.ModifyResult same = PredefinedGateway.planModify(tx, "Catalog.Товары",
                "А/Элемент", "Элемент", null, null, null, null, Version.LATEST);
        assertTrue(same.ok, "keeping the own name is not a conflict: " + same.message);
    }

    @Test
    void nonEditableFieldRefused() {
        // NUMBER/FIXED code defaults: canCodeEdit is false offline for every code kind except
        // variable-length STRING (probed); descriptionLength 0 makes canDescriptionEdit false.
        // The live adopted/support-protected state is Task 6's pin.
        Catalog catalog = catalog("Товары");
        catalog.setCodeLength(9);
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        CatalogPredefinedItem target = item("Элемент", false);
        target.setId(java.util.UUID.randomUUID());
        container.getItems().add(target);
        assertFalse(PredefinedItemUtil.canCodeEdit(target));
        assertFalse(PredefinedItemUtil.canDescriptionEdit(target));
        IBmTransaction tx = transaction(Map.of("Catalog.Товары", catalog));

        PredefinedGateway.ModifyResult code = PredefinedGateway.planModify(tx, "Catalog.Товары",
                "Элемент", null, "009", null, null, null, Version.LATEST);
        assertFalse(code.ok);
        assertTrue(code.message.contains("code"), code.message);

        PredefinedGateway.ModifyResult description = PredefinedGateway.planModify(tx, "Catalog.Товары",
                "Элемент", null, null, "новое", null, null, Version.LATEST);
        assertFalse(description.ok);
        assertTrue(description.message.contains("description"), description.message);
    }

    @Test
    void codeConflictExcludesSelf() {
        Catalog catalog = hierarchicalCatalog("Товары");
        catalog.setCheckUnique(true);
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        CatalogPredefinedItem target = item("Элемент", false);
        target.setId(java.util.UUID.randomUUID());
        target.setCode(stringValue("001"));
        CatalogPredefinedItem other = item("Другой", false);
        other.setCode(stringValue("002"));
        container.getItems().add(target);
        container.getItems().add(other);
        IBmTransaction tx = transaction(Map.of("Catalog.Товары", catalog));

        PredefinedGateway.ModifyResult keep = PredefinedGateway.planModify(tx, "Catalog.Товары",
                "Элемент", null, "001", null, null, null, Version.LATEST);
        assertEquals(Boolean.TRUE, keep.codeAvailable, "keeping the own code is not a conflict");
        assertTrue(keep.ok, "a legitimate code change on an editable owner validates: " + keep.message);

        PredefinedGateway.ModifyResult clash = PredefinedGateway.planModify(tx, "Catalog.Товары",
                "Элемент", null, "002", null, null, null, Version.LATEST);
        assertEquals(Boolean.FALSE, clash.codeAvailable);
    }

    @Test
    void blankCodeKeepsCurrentOnModify() {
        Catalog catalog = hierarchicalCatalog("Товары");
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        CatalogPredefinedItem target = item("Элемент", false);
        target.setId(java.util.UUID.randomUUID());
        target.setCode(stringValue("001"));
        container.getItems().add(target);

        // MCP clients routinely send "" for optional strings: blank must mean omitted, exactly
        // as the plan stage treats it, not "clear the code".
        PredefinedGateway.modifyInPlace(catalog, target, null, "", null, null, null);
        assertEquals("001", PredefinedGateway.codeOf(target), "blank code keeps the current value");
        PredefinedGateway.modifyInPlace(catalog, target, null, "   ", null, null, null);
        assertEquals("001", PredefinedGateway.codeOf(target), "whitespace code keeps the current value");

        IBmTransaction tx = transaction(Map.of("Catalog.Товары", catalog));
        PredefinedGateway.ModifyResult planBlank = PredefinedGateway.planModify(tx, "Catalog.Товары",
                "Элемент", null, "   ", null, null, null, Version.LATEST);
        assertTrue(planBlank.ok, planBlank.message);
        assertFalse(planBlank.plan.contains("code ->"), "blank code must not appear as a planned code change: " + planBlank.plan);

        // Blank code must also pass when code is non-editable (treated as omitted).
        Catalog locked = catalog("Закрытый");
        locked.setCodeLength(9);
        CatalogPredefined lockedContainer = MdClassFactory.eINSTANCE.createCatalogPredefined();
        locked.setPredefined(lockedContainer);
        CatalogPredefinedItem lockedItem = item("Элемент", false);
        lockedItem.setId(java.util.UUID.randomUUID());
        lockedContainer.getItems().add(lockedItem);
        assertFalse(PredefinedItemUtil.canCodeEdit(lockedItem));
        PredefinedGateway.ModifyResult planNonEditableBlank = PredefinedGateway.planModify(
                transaction(Map.of("Catalog.Закрытый", locked)), "Catalog.Закрытый",
                "Элемент", "НовоеИмя", "", null, null, null, Version.LATEST);
        assertTrue(planNonEditableBlank.ok, planNonEditableBlank.message);
    }

    @Test
    void blankCodeMeansAutoGeneratedOnAdd() {
        Catalog number = catalog("Нумерация");
        number.setCodeType(CatalogCodeType.NUMBER);
        number.setCodeLength(9);
        PredefinedItem blank = PredefinedGateway.createAndAttach(number, null, "Первый", "", null, false, null);
        PredefinedItem omitted = PredefinedGateway.createAndAttach(number, null, "Второй", null, null, false, null);
        assertTrue(PredefinedItemUtil.getPredefinedItemCode(blank) instanceof NumberValue);
        assertEquals(PredefinedGateway.codeOf(omitted), PredefinedGateway.codeOf(blank),
                "blank code takes the auto-generation path, not a stored blank");
        IBmTransaction tx = transaction(Map.of("Catalog.Нумерация", number));
        PredefinedGateway.AddResult plan = PredefinedGateway.planAdd(tx, "Catalog.Нумерация",
                "Третий", null, "", null, false, null, Version.LATEST);
        assertTrue(plan.ok, plan.message);
        assertEquals("auto-generated", plan.properties.get("code"));
    }

    @Test
    void dryRunMessageKeepsValidationFailure() {
        assertEquals("name is not a valid 1C identifier",
                PredefinedGateway.dryRunMessage(false, null, "name is not a valid 1C identifier"));
        assertEquals("Add predefined item X to Catalog.Y – dry-run: nothing written",
                PredefinedGateway.dryRunMessage(true, "Add predefined item X to Catalog.Y", null));
    }

    @Test
    void foldersAndItemsHierarchyRequiresFolderParent() {
        Catalog catalog = hierarchicalCatalog("Товары");
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        CatalogPredefinedItem plain = item("Обычный", false);
        container.getItems().add(plain);
        IBmTransaction tx = transaction(Map.of("Catalog.Товары", catalog));

        PredefinedGateway.AddResult result = PredefinedGateway.planAdd(tx, "Catalog.Товары",
                "Ребенок", "Обычный", null, null, false, null, Version.LATEST);
        assertFalse(result.ok, "a plain item is not a valid parent in a folders-and-items hierarchy");
        assertNotNull(result.message);
    }

    @Test
    void populatedFolderCannotBecomeItem() {
        Catalog catalog = hierarchicalCatalog("Товары");
        CatalogPredefined container = MdClassFactory.eINSTANCE.createCatalogPredefined();
        catalog.setPredefined(container);
        CatalogPredefinedItem folder = item("Группа", true);
        folder.setId(java.util.UUID.randomUUID());
        folder.getContent().add(item("Ребенок", false));
        container.getItems().add(folder);
        IBmTransaction tx = transaction(Map.of("Catalog.Товары", catalog));

        PredefinedGateway.ModifyResult result = PredefinedGateway.planModify(tx, "Catalog.Товары",
                "Группа", null, null, null, false, null, Version.LATEST);
        assertFalse(result.ok, "a folder with children cannot become an item");
        assertNotNull(result.message);
    }

    private static ChartOfCharacteristicTypes coct(String name) {
        ChartOfCharacteristicTypes coct = MdClassFactory.eINSTANCE.createChartOfCharacteristicTypes();
        coct.setName(name);
        return coct;
    }

    private static ChartOfCharacteristicTypesPredefinedItem coctItem(String name, boolean folder) {
        ChartOfCharacteristicTypesPredefinedItem item = MdClassFactory.eINSTANCE.createChartOfCharacteristicTypesPredefinedItem();
        item.setName(name);
        item.setIsFolder(folder);
        return item;
    }

    /** Hand-built Строка(length) TypeDescription, the coctTypeViaSharedEntryPoint pattern. */
    private static TypeDescription stringType(int length) {
        Type string = McoreFactory.eINSTANCE.createType();
        string.setName("Строка");
        TypeDescription td = McoreFactory.eINSTANCE.createTypeDescription();
        td.getTypes().add(string);
        StringQualifiers qualifiers = McoreFactory.eINSTANCE.createStringQualifiers();
        qualifiers.setLength(length);
        td.setStringQualifiers(qualifiers);
        return td;
    }

    private static TypeDescription numberType(int precision, int scale) {
        Type number = McoreFactory.eINSTANCE.createType();
        number.setName("Число");
        TypeDescription td = McoreFactory.eINSTANCE.createTypeDescription();
        td.getTypes().add(number);
        NumberQualifiers qualifiers = McoreFactory.eINSTANCE.createNumberQualifiers();
        qualifiers.setPrecision(precision);
        qualifiers.setScale(scale);
        td.setNumberQualifiers(qualifiers);
        return td;
    }

    private static TypeDescription compositeType(String... names) {
        TypeDescription td = McoreFactory.eINSTANCE.createTypeDescription();
        for (String name : names) {
            Type type = McoreFactory.eINSTANCE.createType();
            type.setName(name);
            td.getTypes().add(type);
        }
        return td;
    }

    private static Catalog refCatalog(String name) {
        Catalog catalog = catalog(name);
        CatalogTypes types = MdTypeFactory.eINSTANCE.createCatalogTypes();
        types.setRefType(MdTypeFactory.eINSTANCE.createMdRefType());
        types.getRefType().setType(McoreFactory.eINSTANCE.createType());
        catalog.setProducedTypes(types);
        return catalog;
    }

    private static Catalog hierarchicalCatalog(String name) {
        Catalog catalog = catalog(name);
        catalog.setHierarchical(true);
        catalog.setHierarchyType(HierarchyType.HIERARCHY_FOLDERS_AND_ITEMS);
        catalog.setCodeType(CatalogCodeType.STRING);
        catalog.setCodeAllowedLength(AllowedLength.VARIABLE);
        catalog.setCodeLength(9);
        catalog.setDescriptionLength(100);
        return catalog;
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
