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

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import org.eclipse.emf.common.util.Enumerator;
import org.eclipse.emf.ecore.EStructuralFeature;

import com._1c.g5.v8.dt.metadata.common.ClientRunMode;
import com._1c.g5.v8.dt.metadata.mdclass.CompatibilityMode;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.ConfigurationExtensionPurpose;
import com._1c.g5.v8.dt.metadata.mdclass.InterfaceCompatibilityMode;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassPackage;
import com._1c.g5.v8.dt.metadata.mdclass.extension.ConfigurationExtension;
import com._1c.g5.v8.dt.metadata.mdclass.extension.type.MdPropertyState;

import io.github.keyfire.edtbridge.core.AllowedValues;
import io.github.keyfire.edtbridge.edt.MetadataSettingsGateway.Change;

/** Editable metadata of an extension project root ({@code Configuration.mdo}). */
final class ExtensionProjectSettings {
    static final List<String> PURPOSES = List.of("Customization", "AddOn", "Patch");
    static final String KEEP_MAPPING_BY_IDS = "keepMappingToExtendedConfigurationObjectsByIDs";
    static final String COMPATIBILITY_MODE = "compatibilityMode";
    static final String EXTENSION_COMPATIBILITY_MODE = "configurationExtensionCompatibilityMode";
    static final String INTERFACE_COMPATIBILITY_MODE = "interfaceCompatibilityMode";
    static final String DEFAULT_RUN_MODE = "defaultRunMode";
    static final String COMPATIBILITY_MODE_EXT = "compatibilityModeExtension";
    static final String INTERFACE_COMPATIBILITY_MODE_EXT = "interfaceCompatibilityModeExtension";
    static final String MAIN_SECTION_COMMAND_INTERFACE_EXT = "mainSectionCommandInterfaceExtension";
    static final String DEFAULT_RUN_MODE_EXT = "defaultRunModeExtension";
    static final String DONT_USE = "DontUse";

    private static final List<String> EXTENSION_CONTROL_KEYS = List.of(
            COMPATIBILITY_MODE_EXT,
            INTERFACE_COMPATIBILITY_MODE_EXT,
            MAIN_SECTION_COMMAND_INTERFACE_EXT,
            DEFAULT_RUN_MODE_EXT);

    private ExtensionProjectSettings() { }

    static Map<String, String> current(Configuration root) {
        Map<String, String> values = new LinkedHashMap<>();
        var language = root.getDefaultLanguage();
        if (language != null && language.getLanguageCode() != null) {
            values.put("synonym", root.getSynonym().get(language.getLanguageCode()));
        }
        values.put("comment", root.getComment());
        values.put("vendor", root.getVendor());
        values.put("version", root.getVersion());
        values.put("namePrefix", root.getNamePrefix());
        var purpose = root.getConfigurationExtensionPurpose();
        values.put("purpose", purpose == null ? null : purpose.getName());
        values.put(KEEP_MAPPING_BY_IDS, String.valueOf(root.isKeepMappingToExtendedConfigurationObjectsByIDs()));
        values.put(COMPATIBILITY_MODE, readCompatibilityMode(root.getCompatibilityMode()));
        values.put(EXTENSION_COMPATIBILITY_MODE, readCompatibilityMode(root.getConfigurationExtensionCompatibilityMode()));
        values.put(INTERFACE_COMPATIBILITY_MODE,
                root.getInterfaceCompatibilityMode() == null ? null : root.getInterfaceCompatibilityMode().getLiteral());
        values.put(DEFAULT_RUN_MODE,
                root.getDefaultRunMode() == null ? null : root.getDefaultRunMode().getLiteral());
        if (root.getExtension() instanceof ConfigurationExtension ext) {
            values.put(COMPATIBILITY_MODE_EXT, stateName(ext.getCompatibilityMode()));
            values.put(INTERFACE_COMPATIBILITY_MODE_EXT, stateName(ext.getInterfaceCompatibilityMode()));
            values.put(MAIN_SECTION_COMMAND_INTERFACE_EXT, stateName(ext.getMainSectionCommandInterface()));
            values.put(DEFAULT_RUN_MODE_EXT, stateName(ext.getDefaultRunMode()));
        }
        return values;
    }

    /** Properties exposed in {@code edt_metadata_details} for an extension's Configuration. */
    static Map<String, String> details(Configuration root) {
        Map<String, String> out = new LinkedHashMap<>();
        current(root).forEach((key, value) -> {
            if ("synonym".equals(key) || "comment".equals(key)) {
                return;
            }
            if (value != null && !value.isEmpty()) {
                out.put(key, value);
            }
        });
        return out;
    }

    /** Reference entries for {@code edt_property_reference} on an extension's Configuration. */
    static List<Map<String, Object>> reference(Configuration root) {
        List<Map<String, Object>> list = new ArrayList<>();
        current(root).forEach((name, value) -> {
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("name", name);
            switch (name) {
                case KEEP_MAPPING_BY_IDS -> {
                    entry.put("type", "boolean");
                    entry.put("note", "true links adopted objects by UUID; false links by name (detachable extension)");
                    entry.put("current", Boolean.valueOf(value));
                }
                case "purpose" -> {
                    entry.put("type", "enum");
                    entry.put("values", PURPOSES);
                    entry.put("note", "Alias: configurationExtensionPurpose");
                    if (value != null) entry.put("current", value);
                }
                case COMPATIBILITY_MODE, EXTENSION_COMPATIBILITY_MODE -> {
                    entry.put("type", "enum");
                    entry.put("values", compatibilityModeValues());
                    entry.put("note", "Version literal such as 8.3.24 or 8.5.1, or DontUse to unset");
                    if (value != null) entry.put("current", value);
                }
                case INTERFACE_COMPATIBILITY_MODE -> {
                    entry.put("type", "enum");
                    entry.put("values", literals(InterfaceCompatibilityMode.VALUES));
                    if (value != null) entry.put("current", value);
                }
                case DEFAULT_RUN_MODE -> {
                    entry.put("type", "enum");
                    entry.put("values", literals(ClientRunMode.VALUES));
                    if (value != null) entry.put("current", value);
                }
                case COMPATIBILITY_MODE_EXT, INTERFACE_COMPATIBILITY_MODE_EXT,
                     MAIN_SECTION_COMMAND_INTERFACE_EXT, DEFAULT_RUN_MODE_EXT -> {
                    entry.put("type", "enum");
                    entry.put("values", propertyStateValues());
                    if (MAIN_SECTION_COMMAND_INTERFACE_EXT.equals(name)) {
                        entry.put("note", "Extension control state in Configuration.mdo (alias: mainSectionCommandInterface); DontUse maps to None");
                    } else {
                        entry.put("note", "Extension control state in Configuration.mdo; DontUse maps to None");
                    }
                    if (value != null) entry.put("current", value);
                }
                default -> {
                    entry.put("type", "string");
                    if (value != null) entry.put("current", value);
                }
            }
            list.add(entry);
        });
        return list;
    }

    static Map<String, Change> update(Configuration root, Map<String, String> values, boolean apply) {
        if (values.isEmpty()) throw new IllegalArgumentException("Provide at least one extension property");
        var current = current(root);
        Map<String, Change> changes = new LinkedHashMap<>();
        ConfigurationExtensionPurpose purpose = null;
        Boolean keepMappingByIds = null;
        CompatibilityMode compatibilityMode = null;
        boolean setCompatibilityMode = false;
        CompatibilityMode extCompatibilityMode = null;
        boolean setExtCompatibilityMode = false;
        InterfaceCompatibilityMode interfaceCompatMode = null;
        ClientRunMode defaultRunMode = null;
        Map<String, MdPropertyState> extStates = new LinkedHashMap<>();
        ConfigurationExtension extension = root.getExtension() instanceof ConfigurationExtension ce ? ce : null;

        for (var entry : values.entrySet()) {
            String key = entry.getKey();
            String value = entry.getValue();
            if (EXTENSION_CONTROL_KEYS.contains(key) && extension == null) {
                throw new IllegalArgumentException(key + " requires a ConfigurationExtension control block");
            }
            if (!current.containsKey(key)) throw new IllegalArgumentException(key + " is not writable on this extension");
            boolean forceUnset = false;
            switch (key) {
                case "synonym":
                    if (value.isEmpty()) value = null;
                    break;
                case "namePrefix":
                    if (!MetadataWriteGateway.isIdentifier(value)) {
                        throw new IllegalArgumentException("namePrefix must be a valid 1C identifier");
                    }
                    break;
                case "purpose":
                    purpose = value.isBlank() ? null : MetadataWriteGateway.resolvePurpose(value);
                    if (purpose == null) throw new IllegalArgumentException("purpose must be Customization, AddOn or Patch");
                    value = purpose.getName();
                    break;
                case KEEP_MAPPING_BY_IDS:
                    if ("true".equalsIgnoreCase(value)) {
                        keepMappingByIds = Boolean.TRUE;
                        value = "true";
                    } else if ("false".equalsIgnoreCase(value)) {
                        keepMappingByIds = Boolean.FALSE;
                        value = "false";
                    } else {
                        throw new IllegalArgumentException(KEEP_MAPPING_BY_IDS + " must be true or false");
                    }
                    break;
                case COMPATIBILITY_MODE:
                    compatibilityMode = parseCompatibilityMode(key, value);
                    setCompatibilityMode = true;
                    if (compatibilityMode == null) {
                        forceUnset = root.eIsSet(MdClassPackage.Literals.CONFIGURATION__COMPATIBILITY_MODE);
                        value = readCompatibilityMode(defaultCompatibilityMode(
                                MdClassPackage.Literals.CONFIGURATION__COMPATIBILITY_MODE));
                    } else {
                        value = compatibilityMode.getLiteral();
                    }
                    break;
                case EXTENSION_COMPATIBILITY_MODE:
                    extCompatibilityMode = parseCompatibilityMode(key, value);
                    setExtCompatibilityMode = true;
                    if (extCompatibilityMode == null) {
                        forceUnset = root.eIsSet(
                                MdClassPackage.Literals.CONFIGURATION__CONFIGURATION_EXTENSION_COMPATIBILITY_MODE);
                        value = readCompatibilityMode(defaultCompatibilityMode(
                                MdClassPackage.Literals.CONFIGURATION__CONFIGURATION_EXTENSION_COMPATIBILITY_MODE));
                    } else {
                        value = extCompatibilityMode.getLiteral();
                    }
                    break;
                case INTERFACE_COMPATIBILITY_MODE:
                    interfaceCompatMode = parseInterfaceCompatibilityMode(key, value);
                    value = interfaceCompatMode.getLiteral();
                    break;
                case DEFAULT_RUN_MODE:
                    defaultRunMode = parseClientRunMode(key, value);
                    value = defaultRunMode.getLiteral();
                    break;
                case COMPATIBILITY_MODE_EXT, INTERFACE_COMPATIBILITY_MODE_EXT,
                     MAIN_SECTION_COMMAND_INTERFACE_EXT, DEFAULT_RUN_MODE_EXT:
                    MdPropertyState state = parsePropertyState(key, value);
                    extStates.put(key, state);
                    value = stateName(state);
                    break;
                default:
                    break;
            }
            if (!Objects.equals(current.get(key), value) || forceUnset) {
                changes.put(key, new Change(current.get(key), forceUnset && Objects.equals(current.get(key), value)
                        ? DONT_USE : value));
            }
        }
        if (apply) {
            if (changes.containsKey("comment")) root.setComment(values.get("comment"));
            if (changes.containsKey("vendor")) root.setVendor(values.get("vendor"));
            if (changes.containsKey("version")) root.setVersion(values.get("version"));
            if (changes.containsKey("namePrefix")) root.setNamePrefix(values.get("namePrefix"));
            if (changes.containsKey("purpose")) root.setConfigurationExtensionPurpose(purpose);
            if (changes.containsKey(KEEP_MAPPING_BY_IDS)) {
                root.setKeepMappingToExtendedConfigurationObjectsByIDs(keepMappingByIds.booleanValue());
            }
            if (setCompatibilityMode && changes.containsKey(COMPATIBILITY_MODE)) {
                if (compatibilityMode == null) {
                    root.eUnset(MdClassPackage.Literals.CONFIGURATION__COMPATIBILITY_MODE);
                } else {
                    root.setCompatibilityMode(compatibilityMode);
                }
            }
            if (setExtCompatibilityMode && changes.containsKey(EXTENSION_COMPATIBILITY_MODE)) {
                if (extCompatibilityMode == null) {
                    root.eUnset(MdClassPackage.Literals.CONFIGURATION__CONFIGURATION_EXTENSION_COMPATIBILITY_MODE);
                } else {
                    root.setConfigurationExtensionCompatibilityMode(extCompatibilityMode);
                }
            }
            if (changes.containsKey(INTERFACE_COMPATIBILITY_MODE)) {
                root.setInterfaceCompatibilityMode(interfaceCompatMode);
            }
            if (changes.containsKey(DEFAULT_RUN_MODE)) {
                root.setDefaultRunMode(defaultRunMode);
            }
            if (extension != null) {
                if (changes.containsKey(COMPATIBILITY_MODE_EXT)) {
                    extension.setCompatibilityMode(extStates.get(COMPATIBILITY_MODE_EXT));
                }
                if (changes.containsKey(INTERFACE_COMPATIBILITY_MODE_EXT)) {
                    extension.setInterfaceCompatibilityMode(extStates.get(INTERFACE_COMPATIBILITY_MODE_EXT));
                }
                if (changes.containsKey(MAIN_SECTION_COMMAND_INTERFACE_EXT)) {
                    extension.setMainSectionCommandInterface(extStates.get(MAIN_SECTION_COMMAND_INTERFACE_EXT));
                }
                if (changes.containsKey(DEFAULT_RUN_MODE_EXT)) {
                    extension.setDefaultRunMode(extStates.get(DEFAULT_RUN_MODE_EXT));
                }
            }
            var synonym = changes.get("synonym");
            if (synonym != null) {
                String language = root.getDefaultLanguage().getLanguageCode();
                if (synonym.after() == null) root.getSynonym().removeKey(language);
                else root.getSynonym().put(language, values.get("synonym"));
            }
        }
        return changes;
    }

    private static String readCompatibilityMode(CompatibilityMode value) {
        return value == null ? null : value.getLiteral();
    }

    private static CompatibilityMode defaultCompatibilityMode(EStructuralFeature feature) {
        Object def = feature.getDefaultValue();
        return def instanceof CompatibilityMode mode ? mode : CompatibilityMode.VALUES.get(0);
    }

    private static CompatibilityMode parseCompatibilityMode(String key, String raw) {
        String trimmed = raw == null ? "" : raw.trim();
        if (trimmed.isEmpty() || DONT_USE.equalsIgnoreCase(trimmed)
                || "DONT_USE".equalsIgnoreCase(trimmed) || "None".equalsIgnoreCase(trimmed)) {
            return null;
        }
        String dotted = trimmed.toLowerCase(java.util.Locale.ROOT).startsWith("version")
                ? trimmed.substring("version".length()).replace('_', '.')
                : trimmed;
        for (CompatibilityMode candidate : CompatibilityMode.VALUES) {
            if (candidate.getLiteral().equalsIgnoreCase(trimmed)
                    || candidate.getName().equalsIgnoreCase(trimmed)
                    || candidate.getLiteral().equalsIgnoreCase(dotted)) {
                return candidate;
            }
        }
        throw new IllegalArgumentException(AllowedValues.unknownValue(key, raw, compatibilityModeValues()));
    }

    private static InterfaceCompatibilityMode parseInterfaceCompatibilityMode(String key, String raw) {
        String trimmed = raw == null ? "" : raw.trim();
        for (InterfaceCompatibilityMode candidate : InterfaceCompatibilityMode.VALUES) {
            if (candidate.getLiteral().equalsIgnoreCase(trimmed)
                    || candidate.getName().equalsIgnoreCase(trimmed)) {
                return candidate;
            }
        }
        throw new IllegalArgumentException(
                AllowedValues.unknownValue(key, raw, literals(InterfaceCompatibilityMode.VALUES)));
    }

    private static ClientRunMode parseClientRunMode(String key, String raw) {
        String trimmed = raw == null ? "" : raw.trim();
        for (ClientRunMode candidate : ClientRunMode.VALUES) {
            if (candidate.getLiteral().equalsIgnoreCase(trimmed)
                    || candidate.getName().equalsIgnoreCase(trimmed)) {
                return candidate;
            }
        }
        throw new IllegalArgumentException(AllowedValues.unknownValue(key, raw, literals(ClientRunMode.VALUES)));
    }

    private static MdPropertyState parsePropertyState(String key, String raw) {
        String trimmed = raw == null ? "" : raw.trim();
        if (trimmed.isEmpty() || DONT_USE.equalsIgnoreCase(trimmed) || "DONT_USE".equalsIgnoreCase(trimmed)) {
            return MdPropertyState.NONE;
        }
        for (MdPropertyState candidate : MdPropertyState.VALUES) {
            if (candidate.getName().equalsIgnoreCase(trimmed)
                    || candidate.getLiteral().equalsIgnoreCase(trimmed)) {
                return candidate;
            }
        }
        throw new IllegalArgumentException(AllowedValues.unknownValue(key, raw, propertyStateValues()));
    }

    private static String stateName(MdPropertyState state) {
        if (state == null) {
            return null;
        }
        String literal = state.getLiteral();
        return (literal == null || literal.isBlank()) ? state.getName() : literal;
    }

    private static List<String> compatibilityModeValues() {
        List<String> values = new ArrayList<>();
        values.add(DONT_USE);
        values.addAll(literals(CompatibilityMode.VALUES));
        return values;
    }

    private static List<String> propertyStateValues() {
        List<String> values = new ArrayList<>();
        for (MdPropertyState state : MdPropertyState.VALUES) {
            values.add(stateName(state));
        }
        return values;
    }

    private static List<String> literals(List<? extends Enumerator> values) {
        List<String> out = new ArrayList<>();
        for (Enumerator value : values) {
            out.add(value.getLiteral());
        }
        return out;
    }
}
