package io.github.keyfire.edtbridge.tools;

import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;

import io.github.keyfire.edtbridge.edt.MetadataSettingsGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;

/** Edits metadata of an existing EDT configuration extension project. */
public final class ModifyExtensionTool implements McpTool {
    public String name() { return "edt_modify_extension"; }
    public boolean isWrite() { return true; }

    public JsonObject descriptor() {
        JsonObject props = new JsonObject();
        props.add("projectName", ToolJson.strProp("EDT configuration extension project"));
        props.add("synonym", ToolJson.strProp("Synonym in the extension's default language. Empty removes it."));
        props.add("comment", ToolJson.strProp("Developer comment. An empty string clears it."));
        props.add("vendor", ToolJson.strProp("Vendor stored in the extension metadata."));
        props.add("version", ToolJson.strProp("Version stored in the extension metadata."));
        props.add("namePrefix", ToolJson.strProp("Prefix for extension-owned names, a valid 1C identifier."));
        props.add("purpose", ToolJson.strProp("Customization, AddOn or Patch."));
        props.add("keepMappingToExtendedConfigurationObjectsByIDs", ToolJson.boolProp(
                "true links adopted objects to base objects by UUID; false links by name (required for "
                + "detachable extensions)."));
        props.add("compatibilityMode", ToolJson.strProp(
                "Base configuration compatibility mode stored in Configuration.mdo (e.g. 8.3.24, 8.5.1, "
                + "or DontUse to unset)."));
        props.add("configurationExtensionCompatibilityMode", ToolJson.strProp(
                "Extension's own compatibility mode (e.g. 8.3.24, 8.5.1, or DontUse to unset)."));
        props.add("interfaceCompatibilityMode", ToolJson.strProp(
                "Interface compatibility mode: Taxi, TaxiEnableVersion8_5, Version8_5EnableTaxi, "
                + "Version8_5, Version8_2, Version8_2EnableTaxi or TaxiEnableVersion8_2."));
        props.add("defaultRunMode", ToolJson.strProp(
                "Default client run mode: Auto, ManagedApplication or OrdinaryApplication."));
        props.add("compatibilityModeExtension", ToolJson.strProp(
                "Extension control state for compatibilityMode in Configuration.mdo: None (alias DontUse), "
                + "Checked, Extended or Notify."));
        props.add("interfaceCompatibilityModeExtension", ToolJson.strProp(
                "Extension control state for interfaceCompatibilityMode in Configuration.mdo: None (alias "
                + "DontUse), Checked, Extended or Notify."));
        props.add("mainSectionCommandInterfaceExtension", ToolJson.strProp(
                "Extension control state for mainSectionCommandInterface in Configuration.mdo: None (alias "
                + "DontUse), Checked, Extended or Notify."));
        props.add("defaultRunModeExtension", ToolJson.strProp(
                "Extension control state for defaultRunMode in Configuration.mdo: None (alias DontUse), "
                + "Checked, Extended or Notify."));
        props.add("apply", ToolJson.boolProp("false (default): show old and new values. true: save the changes."));
        return ToolJson.descriptor(name(),
                "WRITE: edit metadata and extension control settings in Configuration.mdo of an EDT "
                + "configuration extension project (synonym, comment, vendor, version, namePrefix, purpose, "
                + "keepMappingToExtendedConfigurationObjectsByIDs, compatibilityMode, "
                + "configurationExtensionCompatibilityMode, interfaceCompatibilityMode, defaultRunMode, "
                + "compatibilityModeExtension, interfaceCompatibilityModeExtension, "
                + "mainSectionCommandInterfaceExtension and defaultRunModeExtension). Preview by default; "
                + "apply=true saves the project metadata.",
                "ЗАПИСЬ: изменить свойства метаданных и флаги контроля в Configuration.mdo расширения "
                + "конфигурации в проекте EDT (синоним, комментарий, поставщик, версия, префикс имен, "
                + "назначение, keepMappingToExtendedConfigurationObjectsByIDs, compatibilityMode, "
                + "configurationExtensionCompatibilityMode, interfaceCompatibilityMode, defaultRunMode, "
                + "compatibilityModeExtension, interfaceCompatibilityModeExtension, "
                + "mainSectionCommandInterfaceExtension и defaultRunModeExtension). По умолчанию "
                + "предпросмотр, apply=true сохраняет изменения.",
                props, "projectName");
    }

    public JsonObject call(JsonObject args) {
        try {
            var patch = ToolJson.stringPatch(args, "synonym", "comment", "vendor", "version", "namePrefix",
                    "purpose", "compatibilityMode", "configurationExtensionCompatibilityMode",
                    "interfaceCompatibilityMode", "defaultRunMode", "compatibilityModeExtension",
                    "interfaceCompatibilityModeExtension", "mainSectionCommandInterfaceExtension",
                    "defaultRunModeExtension");
            var keepMapping = args.get("keepMappingToExtendedConfigurationObjectsByIDs");
            if (keepMapping != null && !keepMapping.isJsonNull()) {
                if (!keepMapping.isJsonPrimitive() || !keepMapping.getAsJsonPrimitive().isBoolean()) {
                    throw new IllegalArgumentException(
                            "keepMappingToExtendedConfigurationObjectsByIDs must be a boolean");
                }
                patch.put("keepMappingToExtendedConfigurationObjectsByIDs",
                        String.valueOf(keepMapping.getAsBoolean()));
            }
            var result = new MetadataSettingsGateway().modifyExtension(ToolJson.getStr(args, "projectName"),
                    patch, ToolJson.getBool(args, "apply"));
            return McpServer.textResult(new GsonBuilder().serializeNulls().setPrettyPrinting().create().toJson(result));
        } catch (RuntimeException failure) {
            return McpServer.toolError(name() + ": " + failure.getMessage());
        }
    }
}
