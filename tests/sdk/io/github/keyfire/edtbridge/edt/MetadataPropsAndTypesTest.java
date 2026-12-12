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

import java.lang.reflect.Proxy;
import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.eclipse.emf.ecore.EObject;
import org.junit.jupiter.api.Test;

import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.core.naming.ITopObjectFqnGenerator;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.mcore.BooleanValue;
import com._1c.g5.v8.dt.mcore.Field;
import com._1c.g5.v8.dt.mcore.FixedArrayValue;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.NumberValue;
import com._1c.g5.v8.dt.mcore.ReferenceValue;
import com._1c.g5.v8.dt.mcore.StringValue;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.metadata.common.ApplicationUsePurpose;
import com._1c.g5.v8.dt.metadata.common.FillChecking;
import com._1c.g5.v8.dt.metadata.common.LinkedValueChangeMode;
import com._1c.g5.v8.dt.metadata.mdclass.AutoRegistrationChanges;
import com._1c.g5.v8.dt.metadata.mdclass.Catalog;
import com._1c.g5.v8.dt.metadata.mdclass.CommonForm;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.Constant;
import com._1c.g5.v8.dt.metadata.mdclass.Document;
import com._1c.g5.v8.dt.metadata.mdclass.Enum;
import com._1c.g5.v8.dt.metadata.mdclass.EnumValue;
import com._1c.g5.v8.dt.metadata.mdclass.EventSubscription;
import com._1c.g5.v8.dt.metadata.mdclass.ExchangePlan;
import com._1c.g5.v8.dt.metadata.mdclass.FormPreferableInterface;
import com._1c.g5.v8.dt.metadata.mdclass.FullTextSearchUsing;
import com._1c.g5.v8.dt.metadata.mdclass.FunctionalOption;
import com._1c.g5.v8.dt.metadata.mdclass.InformationRegister;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;
import com._1c.g5.v8.dt.metadata.mdclass.ScheduledJob;
import com._1c.g5.v8.dt.metadata.mdclass.XDTOPackage;
import com._1c.g5.v8.dt.metadata.mdtype.MdTypeFactory;
import com._1c.g5.v8.dt.platform.version.Version;
import com._1c.g5.v8.dt.xdto.model.XdtoFactory;

class MetadataPropsAndTypesTest {
    private static final MdClassFactory MD = MdClassFactory.eINSTANCE;

    private static IBmTransaction mockTx(Map<String, EObject> topObjects) {
        return (IBmTransaction) Proxy.newProxyInstance(
                MetadataPropsAndTypesTest.class.getClassLoader(),
                new Class<?>[] { IBmTransaction.class },
                (proxy, method, args) -> {
                    if ("getTopObjectByFqn".equals(method.getName()) && args != null && args.length == 1) {
                        return topObjects.get(args[0]);
                    }
                    return null;
                });
    }

    @Test void configurationVersionUpdatesWithDryRunAndValidation() {
        Configuration cfg = MD.createConfiguration();
        cfg.setVersion("1.0.0.1");

        var plan = MetadataObjectProperties.update(cfg, Map.of("version", "1.0.2.3"), ignored -> null, false);
        assertEquals(new MetadataSettingsGateway.Change("1.0.0.1", "1.0.2.3"), plan.get("version"));
        assertEquals("1.0.0.1", cfg.getVersion());

        MetadataObjectProperties.update(cfg, Map.of("version", "1.0.2.3"), ignored -> null, true);
        assertEquals("1.0.2.3", cfg.getVersion());
        assertTrue(MetadataObjectProperties.reference(cfg).stream()
                .anyMatch(e -> "version".equals(e.get("name")) && "1.0.2.3".equals(e.get("current"))));

        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                cfg, Map.of("version", 123), ignored -> null, true));
    }

    @Test void scheduledJobPropertiesWorkAndCatalogDoesNotExposePredefinedAsScalar() {
        ScheduledJob job = MD.createScheduledJob();
        Map<String, Object> props = Map.of(
                "methodName", "CommonModule.Jobs.Run",
                "predefined", true,
                "use", true,
                "description", "Nightly sync"
        );
        MetadataWriteGateway.createProperties(job, props, true);
        assertEquals("CommonModule.Jobs.Run", job.getMethodName());
        assertTrue(job.isPredefined());
        assertTrue(job.isUse());
        assertEquals("Nightly sync", job.getDescription());

        var ref = MetadataObjectProperties.reference(job);
        for (String expected : List.of("methodName", "predefined", "use", "description")) {
            assertTrue(ref.stream().anyMatch(e -> expected.equals(e.get("name"))), expected);
        }

        // Catalog has an EReference named "predefined", which must not be exposed as a scalar property.
        Catalog catalog = MD.createCatalog();
        assertFalse(MetadataObjectProperties.reference(catalog).stream()
                .anyMatch(e -> "predefined".equals(e.get("name"))));
        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                catalog, Map.of("predefined", true), ignored -> null, false));
    }

    @Test void attributeDimensionResourceAndTabularSectionFieldOptionsWork() {
        Catalog catalog = MD.createCatalog();
        catalog.setName("Contracts");
        Field ownerField = McoreFactory.eINSTANCE.createField();
        ownerField.setName("Owner");
        ownerField.setNameRu("Владелец");
        catalog.getFields().add(ownerField);

        Enum statusEnum = MD.createEnum();
        statusEnum.setName("OrderStatus");
        EnumValue activeVal = MD.createEnumValue();
        activeVal.setName("Active");
        EnumValue closedVal = MD.createEnumValue();
        closedVal.setName("Closed");
        statusEnum.getEnumValues().addAll(List.of(activeVal, closedVal));

        IBmTransaction tx = mockTx(Map.of("Catalog.Contracts", catalog, "Enum.OrderStatus", statusEnum));

        var attr = MD.createCatalogAttribute();
        attr.setName("Partner");
        catalog.getAttributes().add(attr);

        ChoiceProperties.Context ctx = ChoiceProperties.context(tx, catalog, attr);
        Map<String, Object> opts = new LinkedHashMap<>();
        opts.put("fullTextSearch", "DontUse");
        opts.put("fillChecking", "ShowError");
        opts.put("choiceParameters", List.of(
                Map.of("name", "Отбор.ПометкаУдаления", "value", false),
                Map.of("name", "Отбор.МаксСумма", "value", new BigDecimal("100.5")),
                Map.of("name", "Отбор.Префикс", "value", "RU"),
                Map.of("name", "Отбор.Статус", "value", "Enum.OrderStatus.EnumValue.Active"),
                Map.of("name", "Отбор.Статусы", "value", List.of("Перечисление.OrderStatus.Active", "Enum.OrderStatus.Closed"))
        ));
        opts.put("choiceParameterLinks", List.of(
                Map.of("name", "Отбор.Владелец", "dataPath", "Владелец", "valueChange", "DontChange")
        ));

        MetadataFields.applyOptions(attr, opts, ctx);
        assertEquals(FullTextSearchUsing.DONT_USE, attr.getFullTextSearch());
        assertEquals(FillChecking.SHOW_ERROR, attr.getFillChecking());
        assertEquals(5, attr.getChoiceParameters().size());
        assertFalse(((BooleanValue) attr.getChoiceParameters().get(0).getValue()).isValue());
        assertEquals(new BigDecimal("100.5"), ((NumberValue) attr.getChoiceParameters().get(1).getValue()).getValue());
        assertEquals("RU", ((StringValue) attr.getChoiceParameters().get(2).getValue()).getValue());
        assertSame(activeVal, ((ReferenceValue) attr.getChoiceParameters().get(3).getValue()).getValue());
        FixedArrayValue arr = assertInstanceOf(FixedArrayValue.class, attr.getChoiceParameters().get(4).getValue());
        assertEquals(2, arr.getValues().size());
        assertSame(activeVal, ((ReferenceValue) arr.getValues().get(0)).getValue());
        assertSame(closedVal, ((ReferenceValue) arr.getValues().get(1)).getValue());

        assertEquals(1, attr.getChoiceParameterLinks().size());
        assertSame(ownerField, attr.getChoiceParameterLinks().get(0).getField());
        assertEquals(LinkedValueChangeMode.DONT_CHANGE, attr.getChoiceParameterLinks().get(0).getChangeMode());

        Map<String, Object> read = MetadataFields.readOptions(attr);
        assertEquals("DontUse", read.get("fullTextSearch"));
        assertEquals("ShowError", read.get("fillChecking"));
        assertEquals(5, ((List<?>) read.get("choiceParameters")).size());
        assertEquals(List.of(Map.of("name", "Отбор.Владелец", "dataPath", "Owner", "valueChange", "DontChange")),
                read.get("choiceParameterLinks"));

        // Attributes do not support denyIncompleteValues (dimensions only).
        assertThrows(IllegalArgumentException.class, () -> MetadataFields.applyOptions(
                attr, Map.of("denyIncompleteValues", true), ctx));

        // Clearing choiceParameters and choiceParameterLinks with empty arrays.
        MetadataFields.applyOptions(attr, Map.of("choiceParameters", List.of(), "choiceParameterLinks", List.of()), ctx);
        assertTrue(attr.getChoiceParameters().isEmpty());
        assertTrue(attr.getChoiceParameterLinks().isEmpty());

        // Dimension supports denyIncompleteValues; resource does not.
        InformationRegister reg = MD.createInformationRegister();
        var dim = MD.createInformationRegisterDimension();
        dim.setName("Company");
        reg.getDimensions().add(dim);
        MetadataFields.applyOptions(dim, Map.of(
                "denyIncompleteValues", true,
                "fullTextSearch", "Use",
                "fillChecking", "ShowError"
        ), ChoiceProperties.context(tx, reg, dim));
        assertTrue(dim.isDenyIncompleteValues());
        assertEquals(FullTextSearchUsing.USE, dim.getFullTextSearch());
        assertEquals(FillChecking.SHOW_ERROR, dim.getFillChecking());

        var res = MD.createInformationRegisterResource();
        res.setName("Amount");
        reg.getResources().add(res);
        MetadataFields.applyOptions(res, Map.of("fullTextSearch", "DontUse", "fillChecking", "ShowError"),
                ChoiceProperties.context(tx, reg, res));
        assertEquals(FullTextSearchUsing.DONT_USE, res.getFullTextSearch());
        assertThrows(IllegalArgumentException.class, () -> MetadataFields.applyOptions(
                res, Map.of("denyIncompleteValues", true), ChoiceProperties.context(tx, reg, res)));

        // Tabular section attribute can link to both TS fields and parent Document fields,
        // disambiguating same-name fields with Object.<Name> (header) vs <TS>.<Name>.
        Document doc = MD.createDocument();
        doc.setName("Order");
        Field orgField = McoreFactory.eINSTANCE.createField();
        orgField.setName("Organization");
        Field headerOwner = McoreFactory.eINSTANCE.createField();
        headerOwner.setName("Owner");
        doc.getFields().addAll(List.of(orgField, headerOwner));
        var ts = MD.createDocumentTabularSection();
        ts.setName("Lines");
        Field itemField = McoreFactory.eINSTANCE.createField();
        itemField.setName("Item");
        Field tsOwner = McoreFactory.eINSTANCE.createField();
        tsOwner.setName("Owner");
        ts.getFields().addAll(List.of(itemField, tsOwner));
        doc.getTabularSections().add(ts);
        var tsAttr = MD.createTabularSectionAttribute();
        tsAttr.setName("Characteristic");
        ts.getAttributes().add(tsAttr);

        MetadataFields.applyOptions(tsAttr, Map.of("choiceParameterLinks", List.of(
                Map.of("name", "Отбор.Владелец", "dataPath", "Lines.Item"),
                Map.of("name", "Отбор.Организация", "dataPath", "Object.Organization"),
                Map.of("name", "Отбор.ОтветственныйШапки", "dataPath", "Object.Owner"),
                Map.of("name", "Отбор.ОтветственныйСтроки", "dataPath", "Lines.Owner")
        )), ChoiceProperties.context(tx, ts, tsAttr));
        assertEquals(4, tsAttr.getChoiceParameterLinks().size());
        assertSame(itemField, tsAttr.getChoiceParameterLinks().get(0).getField());
        assertSame(orgField, tsAttr.getChoiceParameterLinks().get(1).getField());
        assertSame(headerOwner, tsAttr.getChoiceParameterLinks().get(2).getField());
        assertSame(tsOwner, tsAttr.getChoiceParameterLinks().get(3).getField());
        assertEquals(List.of(
                Map.of("name", "Отбор.Владелец", "dataPath", "Lines.Item", "valueChange", "Clear"),
                Map.of("name", "Отбор.Организация", "dataPath", "Organization", "valueChange", "Clear"),
                Map.of("name", "Отбор.ОтветственныйШапки", "dataPath", "Owner", "valueChange", "Clear"),
                Map.of("name", "Отбор.ОтветственныйСтроки", "dataPath", "Lines.Owner", "valueChange", "Clear")),
                MetadataFields.readOptions(tsAttr).get("choiceParameterLinks"));
    }

    @Test void choiceParameterEmptyRefRoundTripsToObjectFqn() {
        Catalog items = MD.createCatalog();
        items.setName("Items");
        var catTypes = MdTypeFactory.eINSTANCE.createCatalogTypes();
        var refType = MdTypeFactory.eINSTANCE.createMdRefType();
        var emptyRef = MdTypeFactory.eINSTANCE.createEmptyRef();
        refType.setEmptyRef(emptyRef);
        catTypes.setRefType(refType);
        items.setProducedTypes(catTypes);

        IBmTransaction tx = mockTx(Map.of("Catalog.Items", items));
        var attr = MD.createCatalogAttribute();
        attr.setName("ParentItem");
        ChoiceProperties.Context ctx = ChoiceProperties.context(tx, items, attr);

        MetadataFields.applyOptions(attr, Map.of("choiceParameters", List.of(
                Map.of("name", "Отбор.Родитель", "value", "Catalog.Items.EmptyRef"),
                Map.of("name", "Отбор.Пустой", "value", "Справочник.Items.ПустаяСсылка")
        )), ctx);

        assertEquals(2, attr.getChoiceParameters().size());
        assertSame(emptyRef, ((ReferenceValue) attr.getChoiceParameters().get(0).getValue()).getValue());
        assertSame(emptyRef, ((ReferenceValue) attr.getChoiceParameters().get(1).getValue()).getValue());
        assertEquals(List.of(
                Map.of("name", "Отбор.Родитель", "value", "Catalog.Items.EmptyRef"),
                Map.of("name", "Отбор.Пустой", "value", "Catalog.Items.EmptyRef")),
                MetadataFields.readOptions(attr).get("choiceParameters"));
    }

    @Test void constantSupportsFillCheckingAndChoicePropertiesAndRejectsMissingFeatures() {
        Configuration cfg = MD.createConfiguration();
        Constant baseOrg = MD.createConstant();
        baseOrg.setName("MainOrganization");
        Field orgConstField = McoreFactory.eINSTANCE.createField();
        orgConstField.setName("Value");
        baseOrg.getFields().add(orgConstField);
        Constant defaultWarehouse = MD.createConstant();
        defaultWarehouse.setName("DefaultWarehouse");
        cfg.getConstants().addAll(List.of(baseOrg, defaultWarehouse));

        IBmTransaction tx = mockTx(Map.of("Configuration", cfg));

        var changes = MetadataObjectProperties.update(tx, defaultWarehouse, Map.of(
                "fillChecking", "ShowError",
                "choiceParameters", List.of(Map.of("name", "Отбор.ПометкаУдаления", "value", false)),
                "choiceParameterLinks", List.of(Map.of("name", "Отбор.Организация", "dataPath", "Constant.MainOrganization"))
        ), ignored -> null, true);

        assertEquals("ShowError", changes.get("fillChecking").after());
        assertEquals(FillChecking.SHOW_ERROR, defaultWarehouse.getFillChecking());
        assertEquals(1, defaultWarehouse.getChoiceParameters().size());
        assertEquals(1, defaultWarehouse.getChoiceParameterLinks().size());
        assertSame(orgConstField, defaultWarehouse.getChoiceParameterLinks().get(0).getField());
        assertEquals(LinkedValueChangeMode.CLEAR, defaultWarehouse.getChoiceParameterLinks().get(0).getChangeMode());

        // Constant lacks fullTextSearch and denyIncompleteValues in the EDT EMF model.
        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                tx, defaultWarehouse, Map.of("fullTextSearch", "Use"), ignored -> null, false));
        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                tx, defaultWarehouse, Map.of("denyIncompleteValues", true), ignored -> null, false));
    }

    @Test void eventSubscriptionConfigFeatureAndPropertiesWork() {
        Configuration cfg = MD.createConfiguration();
        EventSubscription sub = MD.createEventSubscription();
        assertEquals("eventSubscriptions", MetadataWriteGateway.findConfigFeature(cfg, sub.eClass()).getName());

        Catalog products = MD.createCatalog();
        products.setName("Products");
        var catTypes = MdTypeFactory.eINSTANCE.createCatalogTypes();
        var catObjType = MdTypeFactory.eINSTANCE.createMdObjectType();
        var catMcoreType = McoreFactory.eINSTANCE.createType();
        catMcoreType.setName("CatalogObject.Products");
        catObjType.setType(catMcoreType);
        catTypes.setObjectType(catObjType);
        products.setProducedTypes(catTypes);

        InformationRegister prices = MD.createInformationRegister();
        prices.setName("Prices");
        var regTypes = MdTypeFactory.eINSTANCE.createInformationRegisterTypes();
        var recSetType = MdTypeFactory.eINSTANCE.createMdRecordSetType();
        var regMcoreType = McoreFactory.eINSTANCE.createType();
        regMcoreType.setName("InformationRegisterRecordSet.Prices");
        recSetType.setType(regMcoreType);
        regTypes.setRecordSetType(recSetType);
        prices.setProducedTypes(regTypes);

        IBmTransaction tx = mockTx(Map.of("Catalog.Products", products, "InformationRegister.Prices", prices));

        MetadataWriteGateway gw = new MetadataWriteGateway();
        Map<String, Object> props = Map.of(
                "source", List.of("CatalogObject.Products", "РегистрСведенийНаборЗаписей.Prices"),
                "event", "BeforeWrite",
                "handler", "CommonModule.Events.ProductsBeforeWrite"
        );
        var applied = MetadataObjectProperties.update(tx, sub, props,
                spec -> gw.typeDescriptionFor(tx, spec, Version.LATEST, false), true);
        assertEquals("BeforeWrite", sub.getEvent());
        assertEquals("CommonModule.Events.ProductsBeforeWrite", sub.getHandler());
        assertNotNull(sub.getSource());
        assertEquals(2, sub.getSource().getTypes().size());
        assertTrue(applied.containsKey("source"));

        // Empty array clears source.
        MetadataObjectProperties.update(tx, sub, Map.of("source", List.of()), ignored -> null, true);
        assertNull(sub.getSource());
    }

    @Test void functionalOptionLocationPrivilegedGetModeAndContentWork() {
        Configuration cfg = MD.createConfiguration();
        FunctionalOption fo = MD.createFunctionalOption();
        assertEquals("functionalOptions", MetadataWriteGateway.findConfigFeature(cfg, fo.eClass()).getName());

        Constant flag = MD.createConstant();
        flag.setName("UseDiscounts");
        Catalog products = MD.createCatalog();
        products.setName("Products");
        var discountAttr = MD.createCatalogAttribute();
        discountAttr.setName("Discount");
        products.getAttributes().add(discountAttr);
        Document order = MD.createDocument();
        order.setName("Order");

        IBmTransaction tx = mockTx(Map.of(
                "Configuration", cfg,
                "Constant.UseDiscounts", flag,
                "Catalog.Products", products,
                "Document.Order", order
        ));

        MetadataObjectProperties.update(tx, fo, Map.of(
                "location", "Constant.UseDiscounts",
                "privilegedGetMode", true,
                "content", List.of("Catalog.Products", "Catalog.Products.Attribute.Discount")
        ), ignored -> null, true);

        assertSame(flag, fo.getLocation());
        assertTrue(fo.isPrivilegedGetMode());
        assertEquals(List.of(products, discountAttr), fo.getContent());

        // Incremental add and remove.
        var inc = MetadataObjectProperties.update(tx, fo, Map.of(
                "addContent", List.of("Document.Order"),
                "removeContent", List.of("Catalog.Products")
        ), ignored -> null, true);
        assertEquals(List.of(discountAttr, order), fo.getContent());
        assertTrue(inc.containsKey("content"));

        // Clear location.
        MetadataObjectProperties.update(tx, fo, Map.of("location", ""), ignored -> null, true);
        assertNull(fo.getLocation());

        // Validation errors: invalid location type, conflicting content + addContent, missing target.
        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                tx, fo, Map.of("location", "Catalog.Products"), ignored -> null, false));
        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                tx, fo, Map.of("content", List.of("Document.Order"), "addContent", List.of("Catalog.Products")),
                ignored -> null, false));
        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                tx, fo, Map.of("addContent", List.of("Catalog.Missing")), ignored -> null, false));
    }

    @Test void commonFormAndXdtoPackagePropertiesAndPartitioningWork() {
        Configuration cfg = MD.createConfiguration();
        CommonForm commonForm = MD.createCommonForm();
        commonForm.setName("SettingsDialog");
        assertEquals("commonForms", MetadataWriteGateway.findConfigFeature(cfg, commonForm.eClass()).getName());

        MetadataObjectProperties.update(commonForm, Map.of(
                "synonymRu", "Диалог настроек",
                "usePurposes", List.of("PersonalComputer"),
                "useStandardCommands", false,
                "includeHelpInContents", true,
                "useInInterfaceCompatibilityMode", "Version8_5"
        ), ignored -> null, true);
        assertEquals("Диалог настроек", commonForm.getSynonym().get("ru"));
        assertEquals(List.of(ApplicationUsePurpose.PERSONAL_COMPUTER), commonForm.getUsePurposes());
        assertFalse(commonForm.isUseStandardCommands());
        assertTrue(commonForm.isIncludeHelpInContents());
        assertEquals(FormPreferableInterface.VERSION85, commonForm.getUseInInterfaceCompatibilityMode());

        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                commonForm, Map.of("usePurposes", List.of("PersonalComputer", "PersonalComputer")), ignored -> null, false));
        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                commonForm, Map.of("usePurposes", List.of("Tablet")), ignored -> null, false));

        // CommonForm properties partition cleanly between metadata properties and Form content properties.
        Form formContent = FormFactory.eINSTANCE.createForm();
        Map<String, Object> mdProps = new LinkedHashMap<>();
        Map<String, Object> formProps = new LinkedHashMap<>();
        MetadataSettingsGateway.partitionCommonFormProperties(commonForm, formContent,
                Map.of("synonymRu", "Новое имя", "usePurposes", List.of("MobileDevice"),
                        "titleRu", "Заголовок формы", "windowOpeningMode", "LockOwnerWindow"),
                mdProps, formProps);
        assertEquals(Set.of("synonymRu", "usePurposes"), mdProps.keySet());
        assertEquals(Set.of("titleRu", "windowOpeningMode"), formProps.keySet());

        // XDTOPackage creation attaches and links Package, and namespace edits sync Package.nsUri.
        XDTOPackage xdto = MD.createXDTOPackage();
        xdto.setName("ExchangeSchema");
        xdto.setNamespace("http://initial.example.org");
        assertEquals("xDTOPackages", MetadataWriteGateway.findConfigFeature(cfg, xdto.eClass()).getName());

        Map<String, Object> attached = new LinkedHashMap<>();
        IBmTransaction xdtoTx = (IBmTransaction) Proxy.newProxyInstance(
                MetadataPropsAndTypesTest.class.getClassLoader(),
                new Class<?>[] { IBmTransaction.class },
                (proxy, method, args) -> {
                    if ("attachTopObject".equals(method.getName()) && args != null && args.length == 2) {
                        attached.put((String) args[1], args[0]);
                    }
                    return null;
                });
        ITopObjectFqnGenerator fqnGen = (ITopObjectFqnGenerator) Proxy.newProxyInstance(
                MetadataPropsAndTypesTest.class.getClassLoader(),
                new Class<?>[] { ITopObjectFqnGenerator.class },
                (proxy, method, args) -> "XDTOPackage.ExchangeSchema.Package");

        String pkgFqn = MetadataWriteGateway.attachNewXdtoPackage(xdtoTx, xdto, fqnGen);
        assertEquals("XDTOPackage.ExchangeSchema.Package", pkgFqn);
        assertNotNull(xdto.getPackage());
        assertSame(xdto.getPackage(), attached.get(pkgFqn));
        assertEquals("http://initial.example.org", xdto.getPackage().getNsUri());

        MetadataObjectProperties.update(xdto, Map.of(
                "namespace", "http://example.org/exchange/v1",
                "synonymRu", "Схема обмена"
        ), ignored -> null, true);
        assertEquals("http://example.org/exchange/v1", xdto.getNamespace());
        assertEquals("http://example.org/exchange/v1", xdto.getPackage().getNsUri());
        assertEquals("Схема обмена", xdto.getSynonym().get("ru"));
    }

    @Test void exchangePlanContentReplaceAddUpdateAutoRecordAndRemoveWork() {
        ExchangePlan plan = MD.createExchangePlan();
        plan.setName("FullSync");
        Catalog products = MD.createCatalog();
        products.setName("Products");
        Document order = MD.createDocument();
        order.setName("Order");
        Configuration cfg = MD.createConfiguration();

        IBmTransaction tx = mockTx(Map.of(
                "Configuration", cfg,
                "Catalog.Products", products,
                "Document.Order", order
        ));

        // Replace with string (defaults to Deny) and explicit Allow object.
        MetadataObjectProperties.update(tx, plan, Map.of("content", List.of(
                "Catalog.Products",
                Map.of("object", "Document.Order", "autoRecord", "Allow")
        )), ignored -> null, true);

        assertEquals(2, plan.getContent().size());
        assertSame(products, plan.getContent().get(0).getMdObject());
        assertEquals(AutoRegistrationChanges.DENY, plan.getContent().get(0).getAutoRecord());
        assertSame(order, plan.getContent().get(1).getMdObject());
        assertEquals(AutoRegistrationChanges.ALLOW, plan.getContent().get(1).getAutoRecord());

        // addContent updates autoRecord of existing item; removeContent drops Order.
        MetadataObjectProperties.update(tx, plan, Map.of(
                "addContent", List.of(Map.of("object", "Справочник.Products", "autoRecord", "Allow")),
                "removeContent", List.of("Document.Order")
        ), ignored -> null, true);
        assertEquals(1, plan.getContent().size());
        assertSame(products, plan.getContent().get(0).getMdObject());
        assertEquals(AutoRegistrationChanges.ALLOW, plan.getContent().get(0).getAutoRecord());

        // Validation: reject Configuration, missing objects, invalid autoRecord, and disjoint conflicts.
        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                tx, plan, Map.of("addContent", List.of("Configuration")), ignored -> null, false));
        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                tx, plan, Map.of("addContent", List.of("Catalog.Missing")), ignored -> null, false));
        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                tx, plan, Map.of("addContent", List.of(Map.of("object", "Catalog.Products", "autoRecord", "Maybe"))),
                ignored -> null, false));
        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(
                tx, plan, Map.of("addContent", List.of("Catalog.Products"), "removeContent", List.of("Catalog.Products")),
                ignored -> null, false));

        // Empty array clears content.
        MetadataObjectProperties.update(tx, plan, Map.of("content", List.of()), ignored -> null, true);
        assertTrue(plan.getContent().isEmpty());
    }
}
