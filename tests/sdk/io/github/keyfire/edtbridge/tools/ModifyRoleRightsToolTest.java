/*
 * Copyright 2026 edt-bridge contributors.
 * Licensed under the Apache License, Version 2.0.
 */
package io.github.keyfire.edtbridge.tools;

import static org.junit.jupiter.api.Assertions.*;
import java.util.List;
import org.junit.jupiter.api.Test;
import com.google.gson.JsonParser;
import io.github.keyfire.edtbridge.core.RoleRightsEdit;
import io.github.keyfire.edtbridge.edt.RoleRightsGateway;

class ModifyRoleRightsToolTest {
    @Test void descriptorExposesRoleFlagsRestrictionsAndTemplatesWithoutRequiringObject() {
        var descriptor = new ModifyRoleRightsTool().descriptor();
        var schema = descriptor.getAsJsonObject("inputSchema");
        var props = schema.getAsJsonObject("properties");
        assertTrue(props.has("projectName"));
        assertTrue(props.has("role"));
        assertTrue(props.has("object"));
        assertTrue(props.has("rights"));
        assertTrue(props.has("flags"));
        assertTrue(props.has("restrictions"));
        assertTrue(props.has("clearRestrictions"));
        assertTrue(props.has("restrictionTemplates"));
        assertTrue(props.has("apply"));

        var required = schema.getAsJsonArray("required");
        assertEquals(2, required.size());
        assertEquals("projectName", required.get(0).getAsString());
        assertEquals("role", required.get(1).getAsString());
    }

    @Test void parsesRestrictionsClearRestrictionsAndTemplatesFromJson() {
        var args = JsonParser.parseString("""
                {
                  "restrictions": {
                    "Read": [
                      {"condition": "WHERE Owner = &CurrentUser"},
                      {"condition": "WHERE False", "fields": ["Price", "Goods.Amount"]}
                    ],
                    "View": []
                  },
                  "clearRestrictions": ["Update"],
                  "restrictionTemplates": {
                    "ByOrg(Org)": "WHERE &Org = &CurrentOrg",
                    "OldTemplate": null
                  }
                }
                """).getAsJsonObject();

        var restrictions = ModifyRoleRightsTool.restrictions(args);
        assertEquals(List.of(
                new RoleRightsEdit.RlsRule("WHERE Owner = &CurrentUser", List.of()),
                new RoleRightsEdit.RlsRule("WHERE False", List.of("Price", "Goods.Amount"))),
                restrictions.get("Read"));
        assertEquals(List.of(), restrictions.get("View"));
        assertEquals(List.of("Update"), ModifyRoleRightsTool.clearRestrictions(args));
        var templates = ModifyRoleRightsTool.restrictionTemplates(args);
        assertEquals("WHERE &Org = &CurrentOrg", templates.get("ByOrg(Org)"));
        assertTrue(templates.containsKey("OldTemplate"));
        assertNull(templates.get("OldTemplate"));
    }

    @Test void rejectsMalformedRestrictionsAndTemplateArguments() {
        assertThrows(IllegalArgumentException.class, () -> ModifyRoleRightsTool.restrictions(
                JsonParser.parseString("{\"restrictions\": {\"Read\": \"WHERE True\"}}").getAsJsonObject()));
        assertThrows(IllegalArgumentException.class, () -> ModifyRoleRightsTool.restrictions(
                JsonParser.parseString("{\"restrictions\": {\"Read\": null}}").getAsJsonObject()));
        assertThrows(IllegalArgumentException.class, () -> ModifyRoleRightsTool.restrictions(
                JsonParser.parseString("{\"restrictions\": {\"Read\": [{}]}}").getAsJsonObject()));
        assertThrows(IllegalArgumentException.class, () -> ModifyRoleRightsTool.restrictions(
                JsonParser.parseString("{\"restrictions\": {\"Read\": [{\"condition\": \"WHERE True\", \"fields\": \"Price\"}]}}").getAsJsonObject()));
        assertThrows(IllegalArgumentException.class, () -> ModifyRoleRightsTool.clearRestrictions(
                JsonParser.parseString("{\"clearRestrictions\": \"Read\"}").getAsJsonObject()));
        assertThrows(IllegalArgumentException.class, () -> ModifyRoleRightsTool.restrictionTemplates(
                JsonParser.parseString("{\"restrictionTemplates\": {\"T\": 42}}").getAsJsonObject()));
    }

    @Test void gatewayRejectsEmptyOrInconsistentModifyCombinationsBeforeTouchingModel() {
        var gateway = new RoleRightsGateway();
        var empty = gateway.modify("Demo", "Role.Manager", null, null, null, null, null, null, false);
        assertFalse(empty.ok);
        assertTrue(empty.message.contains("at least one of rights, restrictions, clearRestrictions, flags, or restrictionTemplates"),
                empty.message);

        var missingObject = gateway.modify("Demo", "Role.Manager", null, java.util.Map.of("Read", true),
                null, null, null, null, false);
        assertFalse(missingObject.ok);
        assertTrue(missingObject.message.contains("object is required"), missingObject.message);

        var danglingObject = gateway.modify("Demo", "Role.Manager", "Catalog.Products", null,
                java.util.Map.of("setForNewObjects", true), null, null, null, false);
        assertFalse(danglingObject.ok);
        assertTrue(danglingObject.message.contains("object requires at least one of rights, restrictions, or clearRestrictions"),
                danglingObject.message);
    }
}
