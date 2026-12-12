/*
 * Copyright 2026 edt-bridge contributors.
 * Licensed under the Apache License, Version 2.0.
 */
package io.github.keyfire.edtbridge.core;

import static org.junit.jupiter.api.Assertions.*;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class RoleRightsEditTest {
    private static final List<RoleRightsEdit.RightName> CATALOG = List.of(
            new RoleRightsEdit.RightName("Read", "Чтение"),
            new RoleRightsEdit.RightName("View", "Просмотр"),
            new RoleRightsEdit.RightName("InteractiveInsert", "ИнтерактивноеДобавление"));

    private static final List<RoleRightsEdit.FieldName> FIELDS = List.of(
            new RoleRightsEdit.FieldName("Price", "Цена"),
            new RoleRightsEdit.FieldName("Goods.Amount", "Товары.Сумма"));

    @Test void aRightIsFoundByEitherNameWhateverTheCase() {
        assertEquals("Read", RoleRightsEdit.canonical("read", CATALOG, "Catalog.Products"));
        assertEquals("Read", RoleRightsEdit.canonical("ЧТЕНИЕ", CATALOG, "Catalog.Products"));
        assertEquals("InteractiveInsert",
                RoleRightsEdit.canonical("ИнтерактивноеДобавление", CATALOG, "Catalog.Products"));
    }

    @Test void anUnknownRightNamesTheObjectAndEveryAllowedRight() {
        var error = assertThrows(IllegalArgumentException.class,
                () -> RoleRightsEdit.canonical("Reed", CATALOG, "Catalog.Products"));
        assertEquals("unknown right of Catalog.Products: Reed; allowed: Read, View, InteractiveInsert",
                error.getMessage());
    }

    @Test void requestedValuesMustBeBooleansAndKeepTheirOrder() {
        Map<String, Object> raw = new LinkedHashMap<>();
        raw.put("View", true);
        raw.put("Read", false);
        assertEquals(List.of("View", "Read"), List.copyOf(RoleRightsEdit.requested(raw).keySet()));
        assertEquals(Boolean.FALSE, RoleRightsEdit.requested(raw).get("Read"));

        assertThrows(IllegalArgumentException.class, () -> RoleRightsEdit.requested(Map.of("Read", "yes")));
        Map<String, Object> withNull = new HashMap<>();
        withNull.put("Read", null);
        assertThrows(IllegalArgumentException.class, () -> RoleRightsEdit.requested(withNull));
        assertThrows(IllegalArgumentException.class, () -> RoleRightsEdit.requested(Map.of()));
        assertThrows(IllegalArgumentException.class, () -> RoleRightsEdit.requested(null));
        assertTrue(RoleRightsEdit.requestedOptional(null).isEmpty());
    }

    @Test void twoSpellingsOfOneRightCannotBeRequestedTogether() {
        Map<String, Object> raw = new LinkedHashMap<>();
        raw.put("Read", true);
        raw.put("Чтение", false);
        var error = assertThrows(IllegalArgumentException.class,
                () -> RoleRightsEdit.resolve(RoleRightsEdit.requested(raw), CATALOG, "Catalog.Products"));
        assertEquals("right Read of Catalog.Products is requested twice: Read, Чтение", error.getMessage());
    }

    @Test void thePlanLeavesOutRightsThatAlreadyHaveTheValue() {
        Map<String, Boolean> requested = new LinkedHashMap<>();
        requested.put("View", true);
        requested.put("Read", true);
        requested.put("InteractiveInsert", false);
        Map<String, Boolean> current = new HashMap<>();
        current.put("Read", true);
        current.put("InteractiveInsert", null);

        assertEquals(List.of(new RoleRightsEdit.Change("View", null, true),
                        new RoleRightsEdit.Change("InteractiveInsert", null, false)),
                RoleRightsEdit.plan(requested, current));
    }

    @Test void aRestrictedRightIsRefusedWithGuidanceOnRestrictionsAndClearRestrictions() {
        assertEquals("Read of Catalog.Products in Role.Manager carries a data access restriction (RLS); "
                        + "pass it in restrictions to update its RLS, or in clearRestrictions to remove its RLS",
                RoleRightsEdit.restrictedRefusal("Read", "Catalog.Products", "Role.Manager"));
    }

    @Test void roleFlagsAreValidatedCanonicalizedAndPlanned() {
        Map<String, Object> raw = new LinkedHashMap<>();
        raw.put("setfornewobjects", true);
        raw.put("independentRightsOfChildObjects", true);
        var requested = RoleRightsEdit.requestedFlags(raw);
        assertEquals(Map.of("setForNewObjects", true, "independentRightsOfChildObjects", true), requested);

        var plan = RoleRightsEdit.planFlags(requested, Map.of(
                "setForNewObjects", true,
                "setForAttributesByDefault", true,
                "independentRightsOfChildObjects", false));
        assertEquals(List.of(new RoleRightsEdit.FlagChange("independentRightsOfChildObjects", false, true)), plan);

        assertThrows(IllegalArgumentException.class,
                () -> RoleRightsEdit.requestedFlags(Map.of("unknownFlag", true)));
        assertThrows(IllegalArgumentException.class,
                () -> RoleRightsEdit.requestedFlags(Map.of("setForNewObjects", "true")));
        assertThrows(IllegalArgumentException.class,
                () -> RoleRightsEdit.requestedFlags(Map.of()));
        Map<String, Object> dup = new LinkedHashMap<>();
        dup.put("setForNewObjects", true);
        dup.put("SETFORNEWOBJECTS", false);
        assertThrows(IllegalArgumentException.class, () -> RoleRightsEdit.requestedFlags(dup));
    }

    @Test void restrictionsResolveRussianNamesFieldsAndClearRestrictions() {
        Map<String, List<RoleRightsEdit.RlsRule>> raw = new LinkedHashMap<>();
        raw.put("Чтение", List.of(
                new RoleRightsEdit.RlsRule("WHERE Owner = &CurrentUser", List.of()),
                new RoleRightsEdit.RlsRule("WHERE False", List.of("Цена", "Товары.Сумма"))));
        var resolved = RoleRightsEdit.resolveRestrictions(raw, List.of("Просмотр"), CATALOG, FIELDS, "Catalog.Products");
        assertEquals(List.of(
                new RoleRightsEdit.RlsRule("WHERE Owner = &CurrentUser", List.of()),
                new RoleRightsEdit.RlsRule("WHERE False", List.of("Price", "Goods.Amount"))), resolved.get("Read"));
        assertEquals(List.of(), resolved.get("View"));

        var plan = RoleRightsEdit.planRestrictions(resolved, Map.of(
                "Read", List.of(new RoleRightsEdit.RlsRule("WHERE Owner = &CurrentUser", List.of())),
                "View", List.of()));
        assertEquals(1, plan.size());
        assertEquals("Read", plan.get(0).right());
        assertEquals(2, plan.get(0).after().size());
    }

    @Test void invalidRestrictionsAndFieldConflictsAreRefused() {
        assertThrows(IllegalArgumentException.class, () -> RoleRightsEdit.resolveRestrictions(
                Map.of("Read", List.of(new RoleRightsEdit.RlsRule("   ", List.of()))),
                null, CATALOG, FIELDS, "Catalog.Products"));
        assertThrows(IllegalArgumentException.class, () -> RoleRightsEdit.resolveRestrictions(
                Map.of("Read", List.of(new RoleRightsEdit.RlsRule("WHERE True", List.of("NoSuchField")))),
                null, CATALOG, FIELDS, "Catalog.Products"));
        assertThrows(IllegalArgumentException.class, () -> RoleRightsEdit.resolveRestrictions(
                Map.of("Read", List.of(new RoleRightsEdit.RlsRule("WHERE True", List.of("Price", "Цена")))),
                null, CATALOG, FIELDS, "Catalog.Products"));
        assertThrows(IllegalArgumentException.class, () -> RoleRightsEdit.resolveRestrictions(
                Map.of("Read", List.of(new RoleRightsEdit.RlsRule("WHERE True", List.of()))),
                List.of("Чтение"), CATALOG, FIELDS, "Catalog.Products"));
        assertThrows(IllegalArgumentException.class, () -> RoleRightsEdit.resolveRestrictions(
                Map.of("Read", List.of(new RoleRightsEdit.RlsRule("WHERE True", List.of("Price")))),
                null, CATALOG, List.of(), "Catalog.Products"));
        List<String> fieldsWithNull = new java.util.ArrayList<>();
        fieldsWithNull.add("Price");
        fieldsWithNull.add(null);
        assertThrows(IllegalArgumentException.class,
                () -> new RoleRightsEdit.RlsRule("WHERE True", fieldsWithNull));
    }

    @Test void restrictionTemplatesSupportAddUpdateRemoveAndIdempotence() {
        Map<String, Object> raw = new LinkedHashMap<>();
        raw.put("ByOrg(Org)", "WHERE &Org = &CurrentOrg");
        raw.put("Obsolete", null);
        raw.put("Missing", null);
        raw.put("Unchanged", "WHERE True");
        var requested = RoleRightsEdit.requestedTemplates(raw);

        Map<String, String> current = new LinkedHashMap<>();
        current.put("Obsolete", "WHERE False");
        current.put("Unchanged", "WHERE True");

        var plan = RoleRightsEdit.planTemplates(requested, current);
        assertEquals(List.of(
                new RoleRightsEdit.TemplateChange("ByOrg(Org)", null, "WHERE &Org = &CurrentOrg"),
                new RoleRightsEdit.TemplateChange("Obsolete", "WHERE False", null)), plan);

        assertThrows(IllegalArgumentException.class,
                () -> RoleRightsEdit.requestedTemplates(Map.of("Empty", "   ")));
        assertThrows(IllegalArgumentException.class,
                () -> RoleRightsEdit.requestedTemplates(Map.of()));
    }
}
