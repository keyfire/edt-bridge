package io.github.keyfire.edtbridge.edt;

import static org.junit.jupiter.api.Assertions.*;
import java.lang.reflect.Proxy;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EObject;
import org.junit.jupiter.api.Test;
import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.metadata.dbview.AccumulationRegisterDbViewDefs;
import com._1c.g5.v8.dt.metadata.dbview.CatalogDbViewDefs;
import com._1c.g5.v8.dt.metadata.dbview.DbViewFactory;
import com._1c.g5.v8.dt.metadata.dbview.DbViewFieldFieldDef;
import com._1c.g5.v8.dt.metadata.dbview.DbViewFieldTableDef;
import com._1c.g5.v8.dt.metadata.dbview.DbViewTableDef;
import com._1c.g5.v8.dt.metadata.mdclass.AccumulationRegister;
import com._1c.g5.v8.dt.metadata.mdclass.Catalog;
import com._1c.g5.v8.dt.metadata.mdclass.CatalogAttribute;
import com._1c.g5.v8.dt.metadata.mdclass.CatalogCommand;
import com._1c.g5.v8.dt.metadata.mdclass.CatalogTabularSection;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.InformationRegister;
import com._1c.g5.v8.dt.metadata.mdclass.InformationRegisterDimension;
import com._1c.g5.v8.dt.metadata.mdclass.InformationRegisterResource;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;
import com._1c.g5.v8.dt.metadata.mdclass.Method;
import com._1c.g5.v8.dt.metadata.mdclass.ObjectBelonging;
import com._1c.g5.v8.dt.metadata.mdclass.Role;
import com._1c.g5.v8.dt.metadata.mdclass.TabularSectionAttribute;
import com._1c.g5.v8.dt.metadata.mdclass.URLTemplate;
import com._1c.g5.v8.dt.rights.IRightInfosService;
import com._1c.g5.v8.dt.rights.model.ObjectRight;
import com._1c.g5.v8.dt.rights.model.ObjectRights;
import com._1c.g5.v8.dt.rights.model.Right;
import com._1c.g5.v8.dt.rights.model.RightValue;
import com._1c.g5.v8.dt.rights.model.RightsFactory;
import com._1c.g5.v8.dt.rights.model.Rls;
import com._1c.g5.v8.dt.rights.model.RoleDescription;
import io.github.keyfire.edtbridge.core.RoleRightsEdit;

class RoleRightsGatewayTest {
    private final Right read = right("Read", "Чтение");
    private final Right view = right("View", "Просмотр");
    private final Right insert = right("Insert", "Добавление");

    @Test void anHttpMethodIsResolvedInItsOwnUrlTemplate() {
        var service = MdClassFactory.eINSTANCE.createHTTPService();
        service.setName("Payments");
        URLTemplate status = template("Status");
        URLTemplate refunds = template("Refunds");
        service.getUrlTemplates().addAll(List.of(status, refunds));
        String fqn = "HTTPService.Payments.URLTemplate.Refunds.Method.GET";
        IBmTransaction tx = transaction(Map.of("HTTPService.Payments", (IBmObject) service));

        assertSame(refunds.getMethods().get(0), RoleRightsGateway.object(tx, fqn));
        assertEquals(fqn, RoleRightsGateway.fqn(RoleRightsGateway.object(tx, fqn)));
        assertThrows(RoleRightsGateway.Missing.class,
                () -> RoleRightsGateway.object(tx, "HTTPService.Payments.URLTemplate.Missing.Method.GET"));
        assertThrows(RoleRightsGateway.Missing.class,
                () -> RoleRightsGateway.object(tx, "HTTPService.Payments.URLTemplate.Refunds.Method.POST"));

        Role role = role();
        RoleDescription rights = (RoleDescription) role.getRights();
        Right use = right("Use", "Использование");
        RoleRightsGateway.applyValues(role, rights, RoleRightsGateway.object(tx, fqn), fqn,
                Map.of(use, true), "Role.Manager", null);

        assertSame(refunds.getMethods().get(0), rights.getRights().get(0).getObject());
        assertTrue(RoleRightsGateway.states(role, rights, refunds.getMethods().get(0), List.of(use)).get(0).value);
        assertFalse(RoleRightsGateway.states(role, rights, status.getMethods().get(0), List.of(use)).get(0).value);

        RoleRightsGateway.applyValues(role, rights, refunds.getMethods().get(0), fqn,
                Map.of(use, false), "Role.Manager", null);
        assertTrue(rights.getRights().isEmpty());
        assertFalse(RoleRightsGateway.states(role, rights, refunds.getMethods().get(0), List.of(use)).get(0).value);
    }

    @Test void aWebOperationIsResolvedByNameAndUnsupportedChildKindsAreRejected() {
        var service = MdClassFactory.eINSTANCE.createWebService();
        service.setName("Exchange");
        var operation = MdClassFactory.eINSTANCE.createOperation();
        operation.setName("ReadOrder");
        service.getOperations().add(operation);
        IBmTransaction tx = transaction(Map.of("WebService.Exchange", (IBmObject) service));

        assertSame(operation, RoleRightsGateway.object(tx, "WebService.Exchange.Operation.ReadOrder"));
        assertEquals("WebService.Exchange.Operation.ReadOrder", RoleRightsGateway.fqn(operation));
        assertThrows(RoleRightsGateway.Missing.class,
                () -> RoleRightsGateway.object(tx, "WebService.Exchange.Operation.Missing"));
        assertThrows(RoleRightsGateway.Missing.class,
                () -> RoleRightsGateway.object(tx, "WebService.Exchange.Attribute.ReadOrder"));
        assertThrows(IllegalArgumentException.class,
                () -> RoleRightsGateway.object(tx, "WebService.Exchange.Operation."));
        assertThrows(IllegalArgumentException.class,
                () -> RoleRightsGateway.object(tx, "Catalog.Products.Form.ItemForm"));
        assertThrows(IllegalArgumentException.class,
                () -> RoleRightsGateway.object(tx, "Catalog.Products.Bogus.Price"));
    }

    @Test void childMetadataObjectsAreResolvedAndGrantAndRevokeRights() {
        Catalog products = catalog();
        CatalogAttribute price = MdClassFactory.eINSTANCE.createCatalogAttribute();
        price.setName("Price");
        price.setUuid(UUID.randomUUID());
        products.getAttributes().add(price);

        CatalogTabularSection goods = MdClassFactory.eINSTANCE.createCatalogTabularSection();
        goods.setName("Goods");
        goods.setUuid(UUID.randomUUID());
        TabularSectionAttribute qty = MdClassFactory.eINSTANCE.createTabularSectionAttribute();
        qty.setName("Qty");
        qty.setUuid(UUID.randomUUID());
        goods.getAttributes().add(qty);
        products.getTabularSections().add(goods);

        CatalogCommand print = MdClassFactory.eINSTANCE.createCatalogCommand();
        print.setName("Print");
        print.setUuid(UUID.randomUUID());
        products.getCommands().add(print);

        var descriptionField = McoreFactory.eINSTANCE.createField();
        descriptionField.setName("Description");
        products.getFields().add(descriptionField);

        InformationRegister rates = MdClassFactory.eINSTANCE.createInformationRegister();
        rates.setName("Rates");
        rates.setUuid(UUID.randomUUID());
        InformationRegisterDimension currency = MdClassFactory.eINSTANCE.createInformationRegisterDimension();
        currency.setName("Currency");
        currency.setUuid(UUID.randomUUID());
        rates.getDimensions().add(currency);
        InformationRegisterResource rate = MdClassFactory.eINSTANCE.createInformationRegisterResource();
        rate.setName("Rate");
        rate.setUuid(UUID.randomUUID());
        rates.getResources().add(rate);

        IBmTransaction tx = transaction(Map.of(
                "Catalog.Products", (IBmObject) products,
                "InformationRegister.Rates", (IBmObject) rates));

        assertSame(price, RoleRightsGateway.object(tx, "Catalog.Products.Attribute.Price"));
        assertEquals("Catalog.Products.Attribute.Price", RoleRightsGateway.fqn(price));

        assertSame(goods, RoleRightsGateway.object(tx, "Catalog.Products.TabularSection.Goods"));
        assertEquals("Catalog.Products.TabularSection.Goods", RoleRightsGateway.fqn(goods));

        assertSame(qty, RoleRightsGateway.object(tx, "Catalog.Products.TabularSection.Goods.Attribute.Qty"));
        assertEquals("Catalog.Products.TabularSection.Goods.Attribute.Qty", RoleRightsGateway.fqn(qty));

        assertSame(print, RoleRightsGateway.object(tx, "Catalog.Products.Command.Print"));
        assertEquals("Catalog.Products.Command.Print", RoleRightsGateway.fqn(print));

        assertSame(descriptionField, RoleRightsGateway.object(tx, "Catalog.Products.StandardAttribute.Description"));
        assertEquals("Catalog.Products.StandardAttribute.Description", RoleRightsGateway.fqn(descriptionField));

        assertSame(currency, RoleRightsGateway.object(tx, "InformationRegister.Rates.Dimension.Currency"));
        assertEquals("InformationRegister.Rates.Dimension.Currency", RoleRightsGateway.fqn(currency));

        assertSame(rate, RoleRightsGateway.object(tx, "InformationRegister.Rates.Resource.Rate"));
        assertEquals("InformationRegister.Rates.Resource.Rate", RoleRightsGateway.fqn(rate));

        Role role = role();
        RoleDescription rights = (RoleDescription) role.getRights();
        rights.setSetForAttributesByDefault(true);
        Right edit = right("Edit", "Редактирование");

        // Default for attributes is true (setForAttributesByDefault=true), so revoking Edit writes explicit UNSET.
        RoleRightsGateway.applyValues(role, rights, price, "Catalog.Products.Attribute.Price",
                Map.of(edit, false), "Role.Manager", null);
        var revoked = RoleRightsGateway.states(role, rights, price, List.of(view, edit));
        assertEquals(Boolean.TRUE, revoked.get(0).value);
        assertFalse(revoked.get(0).explicit);
        assertEquals(Boolean.FALSE, revoked.get(1).value);
        assertTrue(revoked.get(1).explicit);

        // Restoring Edit to true removes the explicit entry and the empty ObjectRights.
        RoleRightsGateway.applyValues(role, rights, price, "Catalog.Products.Attribute.Price",
                Map.of(edit, true), "Role.Manager", null);
        assertTrue(rights.getRights().isEmpty());

        // Tabular section attribute revoke & restore.
        RoleRightsGateway.applyValues(role, rights, qty, "Catalog.Products.TabularSection.Goods.Attribute.Qty",
                Map.of(view, false), "Role.Manager", null);
        assertEquals(Boolean.FALSE, RoleRightsGateway.states(role, rights, qty, List.of(view)).get(0).value);
        RoleRightsGateway.applyValues(role, rights, qty, "Catalog.Products.TabularSection.Goods.Attribute.Qty",
                Map.of(view, true), "Role.Manager", null);
        assertTrue(rights.getRights().isEmpty());
    }

    @Test void roleFlagsAreReadAndAppliedAndAffectDefaults() {
        Role role = role();
        RoleDescription rights = (RoleDescription) role.getRights();
        rights.setSetForNewObjects(false);
        rights.setSetForAttributesByDefault(true);
        rights.setIndependentRightsOfChildObjects(false);

        assertEquals(Map.of(
                "setForNewObjects", false,
                "setForAttributesByDefault", true,
                "independentRightsOfChildObjects", false), RoleRightsGateway.flags(rights));

        var plan = RoleRightsEdit.planFlags(
                RoleRightsEdit.requestedFlags(Map.of(
                        "setForNewObjects", true,
                        "setForAttributesByDefault", false,
                        "independentRightsOfChildObjects", true)),
                RoleRightsGateway.flags(rights));
        assertEquals(3, plan.size());

        RoleRightsGateway.applyFlags(rights, plan);
        assertTrue(rights.isSetForNewObjects());
        assertFalse(rights.isSetForAttributesByDefault());
        assertTrue(rights.isIndependentRightsOfChildObjects());

        Catalog products = catalog();
        CatalogAttribute price = MdClassFactory.eINSTANCE.createCatalogAttribute();
        price.setName("Price");
        products.getAttributes().add(price);

        assertEquals(RightValue.SET, RoleRightsGateway.defaultValue(products, role));
        assertEquals(RightValue.UNSET, RoleRightsGateway.defaultValue(price, role));
    }

    @Test void rlsRestrictionsCanBeSetUpdatedWithFieldsConfirmedAndCleared() {
        Role role = role();
        RoleDescription rights = (RoleDescription) role.getRights();
        Catalog products = catalogWithDbView();
        List<Right> allowed = List.of(read, view, insert);

        // 1. Grant Read=true and attach two RLS rules (all fields + Russian field names including tabular section).
        Map<String, List<RoleRightsEdit.RlsRule>> initialRls = new LinkedHashMap<>();
        initialRls.put("Чтение", List.of(
                new RoleRightsEdit.RlsRule("WHERE Owner = &CurrentUser", List.of()),
                new RoleRightsEdit.RlsRule("WHERE False", List.of("Цена", "Товары.Сумма"))));
        var plan = RoleRightsGateway.planObjectEdits(role, products, allowed,
                Map.of("Read", true), initialRls, null, "Catalog.Products", "Role.Manager");
        assertEquals(1, plan.changes.size());
        assertEquals(1, plan.restrictionChanges.size());
        assertEquals("Read", plan.restrictionChanges.get(0).right);
        assertEquals(2, plan.restrictionChanges.get(0).after.size());
        assertEquals(List.of("Price", "Goods.Amount"), plan.restrictionChanges.get(0).after.get(1).fields);

        RoleRightsGateway.applyObjectEdits(role, rights, products, "Catalog.Products",
                Map.of(read, true), Map.of(read, plan.resolvedRls.get("Read")), Set.of(read), "Role.Manager", null);

        var states = RoleRightsGateway.states(role, rights, products, allowed);
        var readState = states.get(0);
        assertEquals(Boolean.TRUE, readState.value);
        assertTrue(readState.restricted);
        assertEquals(List.of("WHERE Owner = &CurrentUser", "WHERE False"), readState.conditions);
        assertEquals(2, readState.restrictions.size());
        assertNull(readState.restrictions.get(0).fields);
        assertEquals(List.of("Price", "Goods.Amount"), readState.restrictions.get(1).fields);

        // 2. Idempotent plan produces no changes.
        var idemPlan = RoleRightsGateway.planObjectEdits(role, products, allowed,
                Map.of("Read", true), initialRls, null, "Catalog.Products", "Role.Manager");
        assertTrue(idemPlan.changes.isEmpty());
        assertTrue(idemPlan.restrictionChanges.isEmpty());

        // 3. Changing another right (View=true) leaves Read's RLS untouched.
        RoleRightsGateway.applyValues(role, rights, products, "Catalog.Products",
                Map.of(view, true), "Role.Manager", null);
        assertEquals(2, RoleRightsGateway.states(role, rights, products, List.of(read)).get(0).restrictions.size());

        // 4. Changing Read's boolean value without mentioning Read in restrictions/clearRestrictions is refused.
        assertThrows(IllegalArgumentException.class, () -> RoleRightsGateway.planObjectEdits(
                role, products, allowed, Map.of("Read", false), null, null, "Catalog.Products", "Role.Manager"));

        // 5. Changing Read's boolean value while confirming its RLS in restrictions preserves RLS.
        var keepPlan = RoleRightsGateway.planObjectEdits(role, products, allowed,
                Map.of("Read", false), initialRls, null, "Catalog.Products", "Role.Manager");
        assertEquals(1, keepPlan.changes.size());
        assertTrue(keepPlan.restrictionChanges.isEmpty());
        RoleRightsGateway.applyObjectEdits(role, rights, products, "Catalog.Products",
                Map.of(read, false), Map.of(), Set.of(read), "Role.Manager", null);
        var keptState = RoleRightsGateway.states(role, rights, products, List.of(read)).get(0);
        assertEquals(Boolean.FALSE, keptState.value);
        assertTrue(keptState.explicit);
        assertTrue(keptState.restricted);
        assertEquals(2, keptState.restrictions.size());

        // 6. Clearing RLS via clearRestrictions removes restrictions and drops the default-valued ObjectRight.
        var clearPlan = RoleRightsGateway.planObjectEdits(role, products, allowed,
                null, null, List.of("Read"), "Catalog.Products", "Role.Manager");
        assertEquals(1, clearPlan.restrictionChanges.size());
        assertTrue(clearPlan.restrictionChanges.get(0).after.isEmpty());
        RoleRightsGateway.applyObjectEdits(role, rights, products, "Catalog.Products",
                Map.of(), Map.of(read, List.of()), Set.of(read), "Role.Manager", null);
        var clearedState = RoleRightsGateway.states(role, rights, products, List.of(read)).get(0);
        assertEquals(Boolean.FALSE, clearedState.value);
        assertFalse(clearedState.explicit);
        assertFalse(clearedState.restricted);
        assertNull(clearedState.restrictions);
    }

    @Test void restrictionTemplatesAreReadAddedUpdatedAndRemoved() {
        Role role = role();
        RoleDescription rights = (RoleDescription) role.getRights();
        assertTrue(RoleRightsGateway.templates(rights).isEmpty());

        var addPlan = RoleRightsEdit.planTemplates(
                RoleRightsEdit.requestedTemplates(Map.of("ByOrg(Org)", "WHERE &Org = &CurrentOrg")),
                RoleRightsGateway.templateMap(rights));
        RoleRightsGateway.applyTemplates(rights, addPlan);
        assertEquals(1, RoleRightsGateway.templates(rights).size());
        assertEquals("ByOrg(Org)", RoleRightsGateway.templates(rights).get(0).name);
        assertEquals("WHERE &Org = &CurrentOrg", RoleRightsGateway.templates(rights).get(0).condition);

        var updatePlan = RoleRightsEdit.planTemplates(
                RoleRightsEdit.requestedTemplates(Map.of("byorg(org)", "WHERE &Org IN (&AllowedOrgs)")),
                RoleRightsGateway.templateMap(rights));
        RoleRightsGateway.applyTemplates(rights, updatePlan);
        assertEquals(1, RoleRightsGateway.templates(rights).size());
        assertEquals("WHERE &Org IN (&AllowedOrgs)", RoleRightsGateway.templates(rights).get(0).condition);

        Map<String, Object> removeReq = new LinkedHashMap<>();
        removeReq.put("ByOrg(Org)", null);
        var removePlan = RoleRightsEdit.planTemplates(
                RoleRightsEdit.requestedTemplates(removeReq),
                RoleRightsGateway.templateMap(rights));
        RoleRightsGateway.applyTemplates(rights, removePlan);
        assertTrue(RoleRightsGateway.templates(rights).isEmpty());
    }

    @Test void changingRoleFlagsWithUnchangedRestrictedRightPreservesRlsAndWritesNonDefaultOthers() {
        Role role = role();
        RoleDescription rights = (RoleDescription) role.getRights();
        Catalog products = catalog();
        List<Right> allowed = List.of(read, view);

        // Read=true with RLS, View=false (implicit default when setForNewObjects=false).
        RoleRightsGateway.applyObjectEdits(role, rights, products, "Catalog.Products",
                Map.of(read, true),
                Map.of(read, List.of(new RoleRightsGateway.ResolvedRls("WHERE Owner = &CurrentUser", List.of()))),
                Set.of(read), "Role.Manager", null);

        // Plan changing setForNewObjects -> true while passing Read=true (unchanged) and View=false.
        var flagPlan = RoleRightsEdit.planFlags(
                RoleRightsEdit.requestedFlags(Map.of("setForNewObjects", true)),
                RoleRightsGateway.flags(rights));
        var objectPlan = RoleRightsGateway.planObjectEdits(role, products, allowed,
                Map.of("Read", true, "View", false), null, null, "Catalog.Products", "Role.Manager");
        assertTrue(objectPlan.changes.isEmpty());

        // Apply mirrors RoleRightsGateway.modify: apply flags first, then apply all resolvedRights.
        RoleRightsGateway.applyFlags(rights, flagPlan);
        RoleRightsGateway.applyObjectEdits(role, rights, products, "Catalog.Products",
                Map.of(read, true, view, false), Map.of(), Set.of(), "Role.Manager", null);

        var states = RoleRightsGateway.states(role, rights, products, allowed);
        assertEquals(Boolean.TRUE, states.get(0).value);
        assertTrue(states.get(0).restricted);
        assertEquals(List.of("WHERE Owner = &CurrentUser"), states.get(0).conditions);
        assertEquals(Boolean.FALSE, states.get(1).value);
        assertTrue(states.get(1).explicit);
    }

    @Test void rlsFieldsAreRejectedOnObjectsWithoutFieldLevelRlsSupport() {
        AccumulationRegister stock = MdClassFactory.eINSTANCE.createAccumulationRegister();
        stock.setName("Stock");
        stock.setUuid(UUID.randomUUID());
        AccumulationRegisterDbViewDefs defs = DbViewFactory.eINSTANCE.createAccumulationRegisterDbViewDefs();
        DbViewTableDef mainView = DbViewFactory.eINSTANCE.createDbViewTableDef();
        DbViewFieldFieldDef qtyField = DbViewFactory.eINSTANCE.createDbViewFieldFieldDef();
        qtyField.setName("Quantity");
        qtyField.setNameRu("Количество");
        qtyField.setMdObject(stock);
        mainView.getFields().add(qtyField);
        defs.setMainView(mainView);
        stock.setDbViewDefs(defs);

        assertTrue(RoleRightsGateway.rlsFields(stock).isEmpty());

        Role role = role();
        var error = assertThrows(IllegalArgumentException.class, () -> RoleRightsGateway.planObjectEdits(
                role, stock, List.of(read), null,
                Map.of("Read", List.of(new RoleRightsEdit.RlsRule("WHERE True", List.of("Quantity")))),
                null, "AccumulationRegister.Stock", "Role.Manager"));
        assertTrue(error.getMessage().contains("has no RLS fields"), error.getMessage());

        var wholeObjectPlan = RoleRightsGateway.planObjectEdits(
                role, stock, List.of(read), null,
                Map.of("Read", List.of(new RoleRightsEdit.RlsRule("WHERE True", List.of()))),
                null, "AccumulationRegister.Stock", "Role.Manager");
        assertEquals(1, wholeObjectPlan.restrictionChanges.size());
    }

    @Test void valuesAreWrittenAndADefaultValueRemovesTheExplicitEntry() {
        Role role = role();
        RoleDescription rights = (RoleDescription) role.getRights();
        Catalog products = catalog();

        RoleRightsGateway.applyValues(role, rights, products, "Catalog.Products", values(read, true, view, true), "Role.Manager", null);
        ObjectRights entry = rights.getRights().get(0);
        assertSame(products, entry.getObject());
        assertEquals(List.of(RightValue.SET, RightValue.SET), entry.getRights().stream().map(ObjectRight::getValue).toList());

        // The role sets no rights for new objects, so false is its default and leaves no entry behind.
        RoleRightsGateway.applyValues(role, rights, products, "Catalog.Products", values(view, false), "Role.Manager", null);
        assertEquals(List.of("Read"), entry.getRights().stream().map(r -> r.getRight().getName()).toList());

        var states = RoleRightsGateway.states(role, rights, products, List.of(read, view));
        assertEquals(Boolean.TRUE, states.get(0).value);
        assertTrue(states.get(0).explicit);
        assertEquals(Boolean.FALSE, states.get(1).value);
        assertFalse(states.get(1).explicit);
    }

    @Test void aRestrictedRightRefusesTheWholeChangeBeforeAnythingIsWritten() {
        Role role = role();
        RoleDescription rights = (RoleDescription) role.getRights();
        Catalog products = catalog();
        RoleRightsGateway.applyValues(role, rights, products, "Catalog.Products", values(insert, true), "Role.Manager", null);
        Rls rls = RightsFactory.eINSTANCE.createRls();
        rls.setCondition("WHERE Owner = &CurrentUser");
        rights.getRights().get(0).getRights().get(0).getRestrictionsByCondition().add(rls);

        var error = assertThrows(IllegalArgumentException.class, () -> RoleRightsGateway.applyValues(role, rights,
                products, "Catalog.Products", values(read, true, insert, false), "Role.Manager", null));
        assertTrue(error.getMessage().startsWith("Insert of Catalog.Products in Role.Manager carries a data access restriction"),
                error.getMessage());
        assertEquals(List.of("Insert"), rights.getRights().get(0).getRights().stream().map(r -> r.getRight().getName()).toList());

        var state = RoleRightsGateway.states(role, rights, products, List.of(insert)).get(0);
        assertTrue(state.restricted);
        assertEquals(List.of("WHERE Owner = &CurrentUser"), state.conditions);
    }

    @Test void thePlanReportsOnlyChangedValuesAndRefusesChangedRestrictedRights() {
        Role role = role();
        RoleDescription rights = (RoleDescription) role.getRights();
        Catalog products = catalog();
        RoleRightsGateway.applyValues(role, rights, products, "Catalog.Products", values(insert, true), "Role.Manager", null);
        rights.getRights().get(0).getRights().get(0).getRestrictionsByCondition()
                .add(RightsFactory.eINSTANCE.createRls());

        List<Right> allowed = List.of(read, view, insert);
        Map<String, Boolean> requested = Map.of("Read", true, "View", false, "Insert", true);
        var plan = RoleRightsGateway.changes(role, products, allowed, requested, "Catalog.Products", "Role.Manager");
        assertEquals(1, plan.size());
        assertEquals("Read", plan.get(0).right);
        assertEquals(Boolean.FALSE, plan.get(0).before);
        assertTrue(plan.get(0).after);
        assertThrows(IllegalArgumentException.class,
                () -> RoleRightsGateway.changes(role, products, allowed, Map.of("Insert", false),
                        "Catalog.Products", "Role.Manager"));

        RoleRightsGateway.applyValues(role, rights, products, "Catalog.Products", values(read, true), "Role.Manager", null);
        assertTrue(RoleRightsGateway.changes(role, products, allowed, requested, "Catalog.Products", "Role.Manager").isEmpty());
    }

    @Test void rightsFollowTheOrderEdtGivesAndKeepTheOnesItLeavesOut() {
        assertEquals(List.of(view, read, insert), RoleRightsGateway.ordered(new java.util.LinkedHashSet<>(List.of(read, insert, view)),
                Map.of(2, read, 1, view, 3, right("Posting", "Проведение")), "Catalog.Products"));
        assertThrows(IllegalArgumentException.class, () -> RoleRightsGateway.ordered(Set.of(), Map.of(), "Catalog.Products"));
    }

    @Test void aBaseDecidedValueIsReportedAsNull() {
        assertNull(RoleRightsGateway.value(RightValue.PROVIDED));
        assertEquals(Boolean.TRUE, RoleRightsGateway.value(RightValue.SET));
        assertEquals(Boolean.FALSE, RoleRightsGateway.value(RightValue.UNSET));
    }

    @Test void aNewRoleStartsWithTheDesignerFlagsAndTheGivenRightsOfTheConfiguration() {
        RoleDescription rights = RoleRightsGateway.newDescription();
        assertFalse(rights.isSetForNewObjects());
        assertTrue(rights.isSetForAttributesByDefault());
        assertFalse(rights.isIndependentRightsOfChildObjects());
        Role role = MdClassFactory.eINSTANCE.createRole();
        role.setName("Manager");
        role.setRights(rights);
        Configuration configuration = configuration(false);

        Right normal = right("MainWindowModeNormal", "РежимОсновногоОкнаОбычный");
        Right analytics = right("AnalyticsSystemClient", "КлиентСистемыАналитики");
        RoleRightsGateway.grant(role, rights, configuration, List.of(normal, analytics), "Role.Manager", null);

        ObjectRights entry = rights.getRights().get(0);
        assertSame(configuration, entry.getObject());
        assertEquals(List.of("MainWindowModeNormal", "AnalyticsSystemClient"),
                entry.getRights().stream().map(r -> r.getRight().getName()).toList());
        assertEquals(List.of(RightValue.SET, RightValue.SET), entry.getRights().stream().map(ObjectRight::getValue).toList());
    }

    @Test void anEmptyListGrantsNothing() {
        RoleDescription rights = RoleRightsGateway.newDescription();
        Role role = MdClassFactory.eINSTANCE.createRole();
        role.setRights(rights);
        RoleRightsGateway.grant(role, rights, configuration(false), List.of(), "Role.Manager", null);
        assertTrue(rights.getRights().isEmpty());
    }

    @Test void aConfigurationGivesANewRoleTheStartingRightsItHasAndAnExtensionNone() {
        Right administration = right("Administration", "Администрирование");
        Right kiosk = right("MainWindowModeKiosk", "РежимОсновногоОкнаКиоск");
        Right normal = right("MainWindowModeNormal", "РежимОсновногоОкнаОбычный");
        IRightInfosService infos = infos(Set.of(administration, kiosk, normal), Map.of(1, administration, 2, kiosk, 3, normal));

        assertEquals(List.of(normal, kiosk), RoleRightsGateway.startingConfigurationRights(infos, configuration(false)));
        assertEquals(List.of(), RoleRightsGateway.startingConfigurationRights(infos, configuration(true)));
        assertEquals(List.of(), RoleRightsGateway.startingConfigurationRights(infos, null));
    }

    @Test void aRoleWithoutItsOwnRightsSetsNothingAndAnAdoptedOneLeavesItToTheBase() {
        Catalog products = catalog();
        Role placeholder = MdClassFactory.eINSTANCE.createRole();
        placeholder.setRights(MdClassFactory.eINSTANCE.createAbstractRoleDescription());
        assertEquals(RightValue.UNSET, RoleRightsGateway.defaultValue(products, placeholder));
        assertEquals(RightValue.UNSET, RoleRightsGateway.defaultValue(products, MdClassFactory.eINSTANCE.createRole()));

        Role adopted = MdClassFactory.eINSTANCE.createRole();
        adopted.setObjectBelonging(ObjectBelonging.ADOPTED);
        assertEquals(RightValue.PROVIDED, RoleRightsGateway.defaultValue(products, adopted));

        var states = RoleRightsGateway.states(placeholder, null, products, List.of(read));
        assertEquals(Boolean.FALSE, states.get(0).value);
        assertFalse(states.get(0).explicit);
    }

    private static IRightInfosService infos(Set<Right> rights, Map<Integer, Right> order) {
        return new IRightInfosService() {
            @Override public Set<Right> getRights(EObject object) { return rights; }
            @Override public Set<Right> getEClassRights(EObject object, EClass eClass) { return rights; }
            @Override public Map<Integer, Right> getEClassRightsOrder(EObject object, EClass eClass) { return order; }
        };
    }

    private static IBmTransaction transaction(Map<String, IBmObject> topObjects) {
        return (IBmTransaction) Proxy.newProxyInstance(IBmTransaction.class.getClassLoader(),
                new Class<?>[] {IBmTransaction.class}, (proxy, method, args) -> {
                    if (method.getName().equals("getTopObjectByFqn")) return topObjects.get(args[0]);
                    throw new UnsupportedOperationException(method.getName());
                });
    }

    private static URLTemplate template(String name) {
        URLTemplate template = MdClassFactory.eINSTANCE.createURLTemplate();
        template.setName(name);
        Method method = MdClassFactory.eINSTANCE.createMethod();
        method.setName("GET");
        method.setUuid(UUID.randomUUID());
        template.getMethods().add(method);
        return template;
    }

    private static Configuration configuration(boolean extension) {
        Configuration configuration = MdClassFactory.eINSTANCE.createConfiguration();
        configuration.setName("Demo");
        configuration.setUuid(UUID.randomUUID());
        if (extension) configuration.setObjectBelonging(ObjectBelonging.ADOPTED);
        return configuration;
    }

    private static Map<Right, Boolean> values(Object... pairs) {
        Map<Right, Boolean> values = new LinkedHashMap<>();
        for (int i = 0; i < pairs.length; i += 2) values.put((Right) pairs[i], (Boolean) pairs[i + 1]);
        return values;
    }

    private static Right right(String name, String nameRu) {
        Right right = RightsFactory.eINSTANCE.createRight();
        right.setName(name);
        right.setNameRu(nameRu);
        return right;
    }

    private static Role role() {
        Role role = MdClassFactory.eINSTANCE.createRole();
        role.setName("Manager");
        role.setUuid(UUID.randomUUID());
        RoleDescription rights = RightsFactory.eINSTANCE.createRoleDescription();
        rights.setSetForNewObjects(false);
        role.setRights(rights);
        return role;
    }

    private static Catalog catalog() {
        Catalog catalog = MdClassFactory.eINSTANCE.createCatalog();
        catalog.setName("Products");
        catalog.setUuid(UUID.randomUUID());
        return catalog;
    }

    private static Catalog catalogWithDbView() {
        Catalog catalog = catalog();
        CatalogDbViewDefs defs = DbViewFactory.eINSTANCE.createCatalogDbViewDefs();
        DbViewTableDef mainView = DbViewFactory.eINSTANCE.createDbViewTableDef();
        DbViewFieldFieldDef priceField = DbViewFactory.eINSTANCE.createDbViewFieldFieldDef();
        priceField.setName("Price");
        priceField.setNameRu("Цена");
        mainView.getFields().add(priceField);

        DbViewFieldTableDef goodsTable = DbViewFactory.eINSTANCE.createDbViewFieldTableDef();
        goodsTable.setName("Goods");
        goodsTable.setNameRu("Товары");
        DbViewFieldFieldDef amountField = DbViewFactory.eINSTANCE.createDbViewFieldFieldDef();
        amountField.setName("Amount");
        amountField.setNameRu("Сумма");
        goodsTable.getFields().add(amountField);
        mainView.getFields().add(goodsTable);

        defs.setMainView(mainView);
        catalog.setDbViewDefs(defs);
        return catalog;
    }
}
