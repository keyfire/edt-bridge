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
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.lang.reflect.Proxy;
import java.util.List;
import java.util.Map;

import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.eclipse.emf.ecore.InternalEObject;
import org.junit.jupiter.api.Test;

import com._1c.g5.v8.bm.core.IBmCrossReference;
import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.metadata.mdclass.AttributeUse;
import com._1c.g5.v8.dt.metadata.mdclass.Catalog;
import com._1c.g5.v8.dt.metadata.mdclass.CatalogAttribute;
import com._1c.g5.v8.dt.metadata.mdclass.CatalogTabularSection;
import com._1c.g5.v8.dt.metadata.mdclass.ChartOfCharacteristicTypes;
import com._1c.g5.v8.dt.metadata.mdclass.ChartOfCharacteristicTypesAttribute;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.Constant;
import com._1c.g5.v8.dt.metadata.mdclass.Document;
import com._1c.g5.v8.dt.metadata.mdclass.DocumentAttribute;
import com._1c.g5.v8.dt.metadata.mdclass.DocumentTabularSection;
import com._1c.g5.v8.dt.metadata.mdclass.FunctionalOption;
import com._1c.g5.v8.dt.metadata.mdclass.FunctionalOptionsParameter;
import com._1c.g5.v8.dt.metadata.mdclass.HierarchyType;
import com._1c.g5.v8.dt.metadata.mdclass.InformationRegister;
import com._1c.g5.v8.dt.metadata.mdclass.InformationRegisterDimension;
import com._1c.g5.v8.dt.metadata.mdclass.InformationRegisterResource;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassPackage;
import com._1c.g5.v8.dt.metadata.mdclass.ObjectBelonging;
import com._1c.g5.v8.dt.metadata.mdclass.TabularSectionAttribute;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

import io.github.keyfire.edtbridge.core.FunctionalOptionInfo;
import io.github.keyfire.edtbridge.tools.MetadataDetailsTool;

/** SDK tests for FunctionalOption reporting in edt_metadata_details. */
class MetadataFunctionalOptionsTest {

    private static final MdClassFactory MD = MdClassFactory.eINSTANCE;

    @Test
    void reportsFunctionalOptionsOnObjectAttributesTabularSectionAndItsAttributes() {
        Constant useOrdersFlag = MD.createConstant();
        useOrdersFlag.setName("UseCustomerOrders");
        Constant useCurrencyFlag = MD.createConstant();
        useCurrencyFlag.setName("UseCurrencyAccounting");

        Catalog organizations = MD.createCatalog();
        organizations.setName("Organizations");
        CatalogAttribute orgDiscounts = MD.createCatalogAttribute();
        orgDiscounts.setName("UseDiscounts");
        organizations.getAttributes().add(orgDiscounts);

        InformationRegister policy = MD.createInformationRegister();
        policy.setName("AccountingPolicy");
        InformationRegisterDimension companyDim = MD.createInformationRegisterDimension();
        companyDim.setName("Company");
        policy.getDimensions().add(companyDim);
        InformationRegisterResource priceKindsRes = MD.createInformationRegisterResource();
        priceKindsRes.setName("UsePriceKinds");
        policy.getResources().add(priceKindsRes);

        FunctionalOptionsParameter orgParam = MD.createFunctionalOptionsParameter();
        orgParam.setName("Organization");
        orgParam.getUse().add(organizations);

        FunctionalOptionsParameter companyParam = MD.createFunctionalOptionsParameter();
        companyParam.setName("CompanyParam");
        companyParam.getUse().add(companyDim);

        Document order = MD.createDocument();
        order.setName("CustomerOrder");
        DocumentAttribute currency = MD.createDocumentAttribute();
        currency.setName("DocumentCurrency");
        DocumentAttribute plainAttr = MD.createDocumentAttribute();
        plainAttr.setName("CommentText");
        order.getAttributes().addAll(List.of(currency, plainAttr));

        DocumentTabularSection goods = MD.createDocumentTabularSection();
        goods.setName("Goods");
        TabularSectionAttribute discount = MD.createTabularSectionAttribute();
        discount.setName("DiscountPercent");
        TabularSectionAttribute quantity = MD.createTabularSectionAttribute();
        quantity.setName("Quantity");
        goods.getAttributes().addAll(List.of(discount, quantity));
        order.getTabularSections().add(goods);

        FunctionalOption foOrders = MD.createFunctionalOption();
        foOrders.setName("CustomerOrders");
        foOrders.setLocation(useOrdersFlag);
        foOrders.getContent().add(order);

        FunctionalOption foCurrency = MD.createFunctionalOption();
        foCurrency.setName("CurrencyAccounting");
        foCurrency.setLocation(useCurrencyFlag);
        foCurrency.getContent().add(currency);

        FunctionalOption foGoodsUnstored = MD.createFunctionalOption();
        foGoodsUnstored.setName("GoodsSectionToggle");
        foGoodsUnstored.getContent().add(goods);

        FunctionalOption foDiscounts = MD.createFunctionalOption();
        foDiscounts.setName("ManualDiscounts");
        foDiscounts.setLocation(orgDiscounts);
        foDiscounts.getContent().add(discount);

        FunctionalOption foPriceKinds = MD.createFunctionalOption();
        foPriceKinds.setName("PriceKinds");
        foPriceKinds.setLocation(priceKindsRes);
        foPriceKinds.getContent().add(discount);

        IBmTransaction tx = mockTopTx(Map.of(
                MdClassPackage.Literals.FUNCTIONAL_OPTION,
                List.of(foOrders, foCurrency, foGoodsUnstored, foDiscounts, foPriceKinds),
                MdClassPackage.Literals.FUNCTIONAL_OPTIONS_PARAMETER,
                List.of(orgParam, companyParam)));

        MetadataReadGateway.MdDetails details = new MetadataReadGateway.MdDetails();
        details.fqn = "Document.CustomerOrder";
        MetadataReadGateway.populateDetails(tx, order, details);

        JsonObject json = MetadataDetailsTool.toJson(details);

        // Top-level object has CustomerOrders FO.
        JsonArray docFos = json.getAsJsonArray("functionalOptions");
        assertEquals(1, docFos.size());
        assertEquals("CustomerOrders", docFos.get(0).getAsJsonObject().get("name").getAsString());
        assertEquals("Constant.UseCustomerOrders", docFos.get(0).getAsJsonObject().get("location").getAsString());
        assertFalse(docFos.get(0).getAsJsonObject().has("parameters"));

        // Attribute with FO vs attribute without FO (key omitted).
        JsonObject attrsGroup = findGroup(json, "attributes");
        JsonObject currencyJson = findItem(attrsGroup, "DocumentCurrency");
        JsonArray currencyFos = currencyJson.getAsJsonArray("functionalOptions");
        assertEquals(1, currencyFos.size());
        assertEquals("CurrencyAccounting", currencyFos.get(0).getAsJsonObject().get("name").getAsString());
        assertEquals("Constant.UseCurrencyAccounting",
                currencyFos.get(0).getAsJsonObject().get("location").getAsString());

        JsonObject plainJson = findItem(attrsGroup, "CommentText");
        assertFalse(plainJson.has("functionalOptions"), "attribute without FO must omit functionalOptions");

        // TabularSection with FO lacking location.
        JsonObject tsGroup = findGroup(json, "tabularSections");
        JsonObject goodsJson = findItem(tsGroup, "Goods");
        JsonArray goodsFos = goodsJson.getAsJsonArray("functionalOptions");
        assertEquals(1, goodsFos.size());
        assertEquals("GoodsSectionToggle", goodsFos.get(0).getAsJsonObject().get("name").getAsString());
        assertFalse(goodsFos.get(0).getAsJsonObject().has("location"));
        assertFalse(goodsFos.get(0).getAsJsonObject().has("parameters"));

        // TabularSection attributes: parameterized FOs on DiscountPercent, omitted on Quantity.
        JsonObject tsAttrsGroup = findGroup(goodsJson, "attributes");
        JsonObject discountJson = findItem(tsAttrsGroup, "DiscountPercent");
        JsonArray discountFos = discountJson.getAsJsonArray("functionalOptions");
        assertEquals(2, discountFos.size());

        JsonObject firstFo = discountFos.get(0).getAsJsonObject();
        assertEquals("ManualDiscounts", firstFo.get("name").getAsString());
        assertEquals("Catalog.Organizations.Attribute.UseDiscounts", firstFo.get("location").getAsString());
        assertEquals("Organization", firstFo.getAsJsonArray("parameters").get(0).getAsString());

        JsonObject secondFo = discountFos.get(1).getAsJsonObject();
        assertEquals("PriceKinds", secondFo.get("name").getAsString());
        assertEquals("InformationRegister.AccountingPolicy.Resource.UsePriceKinds",
                secondFo.get("location").getAsString());
        assertEquals("CompanyParam", secondFo.getAsJsonArray("parameters").get(0).getAsString());

        JsonObject qtyJson = findItem(tsAttrsGroup, "Quantity");
        assertFalse(qtyJson.has("functionalOptions"), "tabular attribute without FO must omit functionalOptions");
    }

    @Test
    void reportsFunctionalOptionsOnRegisterDimensionsAndResources() {
        Constant flag = MD.createConstant();
        flag.setName("UseProjects");

        InformationRegister reg = MD.createInformationRegister();
        reg.setName("ProjectRates");
        InformationRegisterDimension projectDim = MD.createInformationRegisterDimension();
        projectDim.setName("Project");
        InformationRegisterResource rateRes = MD.createInformationRegisterResource();
        rateRes.setName("Rate");
        reg.getDimensions().add(projectDim);
        reg.getResources().add(rateRes);

        FunctionalOption fo = MD.createFunctionalOption();
        fo.setName("ProjectAccounting");
        fo.setLocation(flag);
        fo.getContent().addAll(List.of(projectDim, rateRes));

        IBmTransaction tx = mockTopTx(Map.of(MdClassPackage.Literals.FUNCTIONAL_OPTION, List.of(fo)));
        MetadataReadGateway.MdDetails details = new MetadataReadGateway.MdDetails();
        details.fqn = "InformationRegister.ProjectRates";
        MetadataReadGateway.populateDetails(tx, reg, details);

        JsonObject json = MetadataDetailsTool.toJson(details);
        assertFalse(json.has("functionalOptions"));
        JsonObject dimJson = findItem(findGroup(json, "dimensions"), "Project");
        JsonObject resJson = findItem(findGroup(json, "resources"), "Rate");
        assertEquals("ProjectAccounting",
                dimJson.getAsJsonArray("functionalOptions").get(0).getAsJsonObject().get("name").getAsString());
        assertEquals("ProjectAccounting",
                resJson.getAsJsonArray("functionalOptions").get(0).getAsJsonObject().get("name").getAsString());
    }

    @Test
    void crossReferenceExtractionFiltersByFeatureAndExtractsParameters() {
        Constant flag = MD.createConstant();
        flag.setName("UseCurrency");
        FunctionalOption fo = MD.createFunctionalOption();
        fo.setName("CurrencyAccounting");
        fo.setLocation(flag);

        FunctionalOptionsParameter param = MD.createFunctionalOptionsParameter();
        param.setName("Organization");

        IBmCrossReference matchingFo = mockXref(MdClassPackage.Literals.FUNCTIONAL_OPTION__CONTENT, (IBmObject) fo);
        IBmCrossReference unrelatedRef = mockXref(MdClassPackage.Literals.SUBSYSTEM__CONTENT, (IBmObject) fo);
        IBmCrossReference matchingParam = mockXref(
                MdClassPackage.Literals.FUNCTIONAL_OPTIONS_PARAMETER__USE, (IBmObject) param);
        IBmCrossReference unrelatedParam = mockXref(
                MdClassPackage.Literals.SUBSYSTEM__CONTENT, (IBmObject) param);

        Document doc = MD.createDocument();
        doc.setName("Order");
        MetadataFunctionalOptions.Lookup lookup = MetadataFunctionalOptions.forTransaction(null, doc);

        List<FunctionalOptionInfo> options = lookup.optionsFromCrossReferences(List.of(unrelatedRef, matchingFo));
        assertEquals(1, options.size());
        assertEquals("CurrencyAccounting", options.get(0).name());
        assertEquals("Constant.UseCurrency", options.get(0).location());

        List<String> params = MetadataFunctionalOptions.Lookup.parametersFromCrossReferences(
                List.of(unrelatedParam, matchingParam));
        assertEquals(List.of("Organization"), params);
    }

    @Test
    void extensionWithoutFunctionalOptionsOrWithProxyLocationDoesNotFail() {
        Configuration extConfig = MD.createConfiguration();
        extConfig.setName("MyExtension");
        extConfig.setObjectBelonging(ObjectBelonging.ADOPTED);

        Document adoptedDoc = MD.createDocument();
        adoptedDoc.setName("SalesOrder");
        adoptedDoc.setObjectBelonging(ObjectBelonging.ADOPTED);
        DocumentAttribute attr = MD.createDocumentAttribute();
        attr.setName("Currency");
        adoptedDoc.getAttributes().add(attr);

        // Extension with zero FunctionalOptions.
        IBmTransaction emptyTx = mockTopTx(Map.of());
        MetadataReadGateway.MdDetails emptyDetails = new MetadataReadGateway.MdDetails();
        emptyDetails.fqn = "Document.SalesOrder";
        MetadataReadGateway.populateDetails(emptyTx, adoptedDoc, emptyDetails);
        JsonObject emptyJson = MetadataDetailsTool.toJson(emptyDetails);
        assertFalse(emptyJson.has("functionalOptions"));
        assertFalse(findItem(findGroup(emptyJson, "attributes"), "Currency").has("functionalOptions"));

        // Adopted FunctionalOption with unresolved proxy location.
        Constant proxyLocation = MD.createConstant();
        ((InternalEObject) proxyLocation).eSetProxyURI(URI.createURI("bm://base/Constant.Missing"));
        assertTrue(proxyLocation.eIsProxy());

        FunctionalOption adoptedFo = MD.createFunctionalOption();
        adoptedFo.setName("AdoptedCurrencyOption");
        adoptedFo.setObjectBelonging(ObjectBelonging.ADOPTED);
        adoptedFo.setLocation(proxyLocation);
        adoptedFo.getContent().add(attr);

        IBmTransaction extTx = mockTopTx(Map.of(MdClassPackage.Literals.FUNCTIONAL_OPTION, List.of(adoptedFo)));
        MetadataReadGateway.MdDetails extDetails = new MetadataReadGateway.MdDetails();
        extDetails.fqn = "Document.SalesOrder";
        MetadataReadGateway.populateDetails(extTx, adoptedDoc, extDetails);
        JsonObject extJson = MetadataDetailsTool.toJson(extDetails);
        JsonObject attrJson = findItem(findGroup(extJson, "attributes"), "Currency");
        JsonArray fos = attrJson.getAsJsonArray("functionalOptions");
        assertEquals(1, fos.size());
        assertEquals("AdoptedCurrencyOption", fos.get(0).getAsJsonObject().get("name").getAsString());
        assertFalse(fos.get(0).getAsJsonObject().has("location"), "unresolved proxy location must be omitted");

        // Configuration itself skips FO lookup cleanly.
        MetadataReadGateway.MdDetails cfgDetails = new MetadataReadGateway.MdDetails();
        cfgDetails.fqn = "Configuration";
        MetadataReadGateway.populateDetails(extTx, extConfig, cfgDetails);
        assertFalse(MetadataDetailsTool.toJson(cfgDetails).has("functionalOptions"));
    }

    @Test
    void reportsCatalogHierarchyAndAttributeUseOnFolderHierarchicalObjects() {
        IBmTransaction emptyTx = mockTopTx(Map.of());

        // Folder-and-items hierarchical Catalog: reports hierarchical, hierarchyType, and use on every attribute/TS.
        Catalog products = MD.createCatalog();
        products.setName("Products");
        products.setHierarchical(true);
        products.setHierarchyType(HierarchyType.HIERARCHY_FOLDERS_AND_ITEMS);

        CatalogAttribute sku = MD.createCatalogAttribute();
        sku.setName("SKU");
        sku.setUse(AttributeUse.FOR_ITEM);
        CatalogAttribute folderNote = MD.createCatalogAttribute();
        folderNote.setName("FolderNote");
        folderNote.setUse(AttributeUse.FOR_FOLDER);
        CatalogAttribute sharedTag = MD.createCatalogAttribute();
        sharedTag.setName("SharedTag");
        sharedTag.setUse(AttributeUse.FOR_FOLDER_AND_ITEM);
        products.getAttributes().addAll(List.of(sku, folderNote, sharedTag));

        CatalogTabularSection extraProps = MD.createCatalogTabularSection();
        extraProps.setName("ExtraProps");
        extraProps.setUse(AttributeUse.FOR_ITEM);
        CatalogTabularSection groupRules = MD.createCatalogTabularSection();
        groupRules.setName("GroupRules");
        groupRules.setUse(AttributeUse.FOR_FOLDER_AND_ITEM);
        products.getTabularSections().addAll(List.of(extraProps, groupRules));

        MetadataReadGateway.MdDetails productsDetails = new MetadataReadGateway.MdDetails();
        productsDetails.fqn = "Catalog.Products";
        MetadataReadGateway.populateDetails(emptyTx, products, productsDetails);
        JsonObject productsJson = MetadataDetailsTool.toJson(productsDetails);

        JsonObject props = productsJson.getAsJsonObject("properties");
        assertEquals("true", props.get("hierarchical").getAsString());
        assertEquals("HierarchyFoldersAndItems", props.get("hierarchyType").getAsString());

        JsonObject attrs = findGroup(productsJson, "attributes");
        assertEquals("ForItem", findItem(attrs, "SKU").get("use").getAsString());
        assertEquals("ForFolder", findItem(attrs, "FolderNote").get("use").getAsString());
        assertEquals("ForFolderAndItem", findItem(attrs, "SharedTag").get("use").getAsString());

        JsonObject sections = findGroup(productsJson, "tabularSections");
        assertEquals("ForItem", findItem(sections, "ExtraProps").get("use").getAsString());
        assertEquals("ForFolderAndItem", findItem(sections, "GroupRules").get("use").getAsString());

        // Flat Catalog: reports hierarchical=false, omits hierarchyType and default ForItem use.
        Catalog flat = MD.createCatalog();
        flat.setName("Currencies");
        flat.setHierarchical(false);
        CatalogAttribute isoCode = MD.createCatalogAttribute();
        isoCode.setName("IsoCode");
        isoCode.setUse(AttributeUse.FOR_ITEM);
        flat.getAttributes().add(isoCode);

        MetadataReadGateway.MdDetails flatDetails = new MetadataReadGateway.MdDetails();
        flatDetails.fqn = "Catalog.Currencies";
        MetadataReadGateway.populateDetails(emptyTx, flat, flatDetails);
        JsonObject flatJson = MetadataDetailsTool.toJson(flatDetails);
        assertEquals("false", flatJson.getAsJsonObject("properties").get("hierarchical").getAsString());
        assertFalse(flatJson.getAsJsonObject("properties").has("hierarchyType"));
        assertFalse(findItem(findGroup(flatJson, "attributes"), "IsoCode").has("use"));

        // Items-only hierarchical Catalog: reports hierarchyType=HierarchyOfItems, omits default ForItem use.
        Catalog itemTree = MD.createCatalog();
        itemTree.setName("Departments");
        itemTree.setHierarchical(true);
        itemTree.setHierarchyType(HierarchyType.HIERARCHY_OF_ITEMS);
        CatalogAttribute manager = MD.createCatalogAttribute();
        manager.setName("Manager");
        manager.setUse(AttributeUse.FOR_ITEM);
        itemTree.getAttributes().add(manager);

        MetadataReadGateway.MdDetails treeDetails = new MetadataReadGateway.MdDetails();
        treeDetails.fqn = "Catalog.Departments";
        MetadataReadGateway.populateDetails(emptyTx, itemTree, treeDetails);
        JsonObject treeJson = MetadataDetailsTool.toJson(treeDetails);
        assertEquals("true", treeJson.getAsJsonObject("properties").get("hierarchical").getAsString());
        assertEquals("HierarchyOfItems", treeJson.getAsJsonObject("properties").get("hierarchyType").getAsString());
        assertFalse(findItem(findGroup(treeJson, "attributes"), "Manager").has("use"));

        // Hierarchical ChartOfCharacteristicTypes: reports hierarchical=true and attribute use.
        ChartOfCharacteristicTypes chart = MD.createChartOfCharacteristicTypes();
        chart.setName("ExtraProperties");
        chart.setHierarchical(true);
        ChartOfCharacteristicTypesAttribute chartAttr = MD.createChartOfCharacteristicTypesAttribute();
        chartAttr.setName("DisplayOrder");
        chartAttr.setUse(AttributeUse.FOR_ITEM);
        chart.getAttributes().add(chartAttr);

        MetadataReadGateway.MdDetails chartDetails = new MetadataReadGateway.MdDetails();
        chartDetails.fqn = "ChartOfCharacteristicTypes.ExtraProperties";
        MetadataReadGateway.populateDetails(emptyTx, chart, chartDetails);
        JsonObject chartJson = MetadataDetailsTool.toJson(chartDetails);
        assertEquals("true", chartJson.getAsJsonObject("properties").get("hierarchical").getAsString());
        assertEquals("ForItem", findItem(findGroup(chartJson, "attributes"), "DisplayOrder").get("use").getAsString());
    }

    private static JsonObject findGroup(JsonObject owner, String feature) {
        for (var elem : owner.getAsJsonArray("structure")) {
            JsonObject g = elem.getAsJsonObject();
            if (feature.equals(g.get("feature").getAsString())) {
                return g;
            }
        }
        throw new AssertionError("group not found: " + feature);
    }

    private static JsonObject findItem(JsonObject group, String name) {
        for (var elem : group.getAsJsonArray("items")) {
            JsonObject item = elem.getAsJsonObject();
            if (name.equals(item.get("name").getAsString())) {
                return item;
            }
        }
        throw new AssertionError("item not found: " + name);
    }

    private static IBmTransaction mockTopTx(Map<EClass, List<?>> byClass) {
        return (IBmTransaction) Proxy.newProxyInstance(IBmTransaction.class.getClassLoader(),
                new Class<?>[] {IBmTransaction.class}, (proxy, method, args) -> {
                    if ("getTopObjectIterator".equals(method.getName()) && args != null && args.length == 1) {
                        List<?> list = byClass.getOrDefault(args[0], List.of());
                        return list.stream().map(IBmObject.class::cast).iterator();
                    }
                    throw new UnsupportedOperationException(method.getName());
                });
    }

    private static IBmCrossReference mockXref(EStructuralFeature feature, IBmObject source) {
        return (IBmCrossReference) Proxy.newProxyInstance(IBmCrossReference.class.getClassLoader(),
                new Class<?>[] {IBmCrossReference.class}, (proxy, method, args) -> switch (method.getName()) {
                    case "getFeature" -> feature;
                    case "getObject" -> source;
                    default -> throw new UnsupportedOperationException(method.getName());
                });
    }
}
