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
import java.util.Set;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EStructuralFeature;
import com._1c.g5.v8.dt.metadata.mdclass.CommonModule;
import com._1c.g5.v8.dt.metadata.mdclass.ReturnValuesReuse;
import com._1c.g5.v8.dt.metadata.mdclass.extension.CommonModuleExtension;
import com._1c.g5.v8.dt.metadata.mdclass.extension.type.MdPropertyState;
import io.github.keyfire.edtbridge.core.AllowedValues;
import io.github.keyfire.edtbridge.edt.MetadataSettingsGateway.Change;

/** Typed common-module settings, validated as one patch before any property is changed. */
final class CommonModuleSettings {
    private static final Set<String> FLAGS = Set.of("global", "server", "externalConnection",
            "clientManagedApplication", "clientOrdinaryApplication", "serverCall", "privileged");
    private record Assignment(EObject target, EStructuralFeature feature, Object value, String name) { }
    private CommonModuleSettings() { }

    static Map<String, Change> describe(CommonModule module, Map<String, Object> properties, boolean extendModule) {
        Map<String, Change> changes = new LinkedHashMap<>();
        for (Assignment assignment : prepare(module, properties, extendModule)) {
            Object before = printable(assignment.target.eGet(assignment.feature));
            Object after = printable(assignment.value);
            if (!Objects.equals(before, after)) changes.put(assignment.name, new Change(before, after));
        }
        return changes;
    }

    static void apply(CommonModule module, Map<String, Object> properties, boolean extendModule) {
        List<Assignment> patch = prepare(module, properties, extendModule);
        for (Assignment assignment : patch) assignment.target.eSet(assignment.feature, assignment.value);
    }

    private static List<Assignment> prepare(CommonModule module, Map<String, Object> properties, boolean extendModule) {
        if (module == null) throw new IllegalArgumentException("CommonModule is required");
        Map<String, Object> values = properties == null ? Map.of() : properties;
        if (!values.isEmpty() && module.getObjectBelonging() != null
                && "Adopted".equalsIgnoreCase(module.getObjectBelonging().toString())) {
            throw new IllegalArgumentException("Execution flags of an adopted module are controlled by its base; "
                    + "change an owned common module or use extendModule for the adopted module body");
        }
        List<Assignment> patch = new ArrayList<>();
        for (Map.Entry<String, Object> entry : values.entrySet()) {
            String name = entry.getKey();
            Object value = entry.getValue();
            if (FLAGS.contains(name)) {
                if (!(value instanceof Boolean)) throw new IllegalArgumentException(name + " must be a boolean");
            } else if ("returnValuesReuse".equals(name)) {
                if (!(value instanceof String)) throw new IllegalArgumentException(name + " must be an enum name");
                ReturnValuesReuse parsed = null;
                for (ReturnValuesReuse candidate : ReturnValuesReuse.VALUES) {
                    if (candidate.getName().equalsIgnoreCase((String) value)
                            || candidate.getLiteral().equalsIgnoreCase((String) value)) parsed = candidate;
                }
                if (parsed == null) {
                    throw new IllegalArgumentException(AllowedValues.unknownValue(name, value, reuseValues()));
                }
                value = parsed;
            } else {
                throw new IllegalArgumentException(AllowedValues.unsupportedName("CommonModule property", name,
                        propertyNames()));
            }
            EStructuralFeature feature = module.eClass().getEStructuralFeature(name);
            if (feature == null || !feature.isChangeable() || feature.isMany()) {
                throw new IllegalArgumentException("Property is not writable in this EDT: " + name);
            }
            patch.add(new Assignment(module, feature, value, name));
        }
        if (extendModule) {
            if (!(module.getExtension() instanceof CommonModuleExtension extension)) {
                throw new IllegalArgumentException("extendModule requires an adopted CommonModule with an extension control block");
            }
            EStructuralFeature feature = extension.eClass().getEStructuralFeature("module");
            patch.add(new Assignment(extension, feature, MdPropertyState.EXTENDED, "extension.module"));
        }
        return patch;
    }
    private static List<String> reuseValues() {
        List<String> values = new ArrayList<>();
        for (ReturnValuesReuse candidate : ReturnValuesReuse.VALUES) values.add(candidate.getLiteral());
        return values;
    }
    private static List<String> propertyNames() {
        List<String> names = new ArrayList<>(FLAGS.stream().sorted().toList());
        names.add("returnValuesReuse");
        return names;
    }

    /** The properties {@link #apply} takes, with their types, accepted values and current values. */
    static List<Map<String, Object>> reference(CommonModule module) {
        List<Map<String, Object>> result = new ArrayList<>();
        for (String name : propertyNames()) {
            EStructuralFeature feature = module.eClass().getEStructuralFeature(name);
            if (feature == null || !feature.isChangeable() || feature.isMany()) continue;
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("name", name);
            if ("returnValuesReuse".equals(name)) {
                entry.put("type", "enum");
                entry.put("values", reuseValues());
            } else {
                entry.put("type", "boolean");
            }
            entry.put("current", printable(module.eGet(feature)));
            result.add(entry);
        }
        return result;
    }
    /**
     * Non-blocking style hint when the effective execution flags violate standard 1C CommonModule
     * profiles (v8codestyle SU194 / SU215), or {@code null} when the combination is valid.
     */
    static String styleWarning(CommonModule base, String effectiveName, Map<String, Object> properties) {
        if (base != null && base.getObjectBelonging() != null
                && "Adopted".equalsIgnoreCase(base.getObjectBelonging().toString())) {
            return null;
        }
        Map<String, Object> values = properties == null ? Map.of() : properties;
        boolean server = flag(values, "server", base != null && base.isServer());
        boolean serverCall = flag(values, "serverCall", base != null && base.isServerCall());
        boolean externalConnection = flag(values, "externalConnection", base != null && base.isExternalConnection());
        boolean clientManaged = flag(values, "clientManagedApplication",
                base != null && base.isClientManagedApplication());
        boolean clientOrdinary = flag(values, "clientOrdinaryApplication",
                base != null && base.isClientOrdinaryApplication());
        boolean global = flag(values, "global", base != null && base.isGlobal());
        boolean privileged = flag(values, "privileged", base != null && base.isPrivileged());
        if (!server && !clientManaged && !clientOrdinary && !externalConnection) {
            return "CommonModule has no execution context enabled (server, clientManagedApplication, "
                    + "externalConnection and clientOrdinaryApplication are all false).";
        }
        if (serverCall) {
            if (!server) {
                return "v8codestyle (SU194): serverCall=true requires server=true.";
            }
            if (externalConnection || clientOrdinary || clientManaged) {
                return "v8codestyle (SU194): a serverCall CommonModule expects only server=true and serverCall=true "
                        + "(externalConnection, clientManagedApplication and clientOrdinaryApplication should be false).";
            }
            String name = effectiveName != null ? effectiveName : (base != null ? base.getName() : null);
            if (name != null && !name.endsWith("ВызовСервера") && !name.endsWith("ServerCall")) {
                return "v8codestyle (SU215): a CommonModule with serverCall=true should end with ВызовСервера "
                        + "(or ServerCall).";
            }
            return null;
        }
        if (server && !clientManaged && !global && !privileged && (!externalConnection || !clientOrdinary)) {
            return "v8codestyle (SU194): a server CommonModule without serverCall expects externalConnection=true "
                    + "and clientOrdinaryApplication=true (or set serverCall=true on a ...ВызовСервера module).";
        }
        return null;
    }

    private static boolean flag(Map<String, Object> values, String key, boolean fallback) {
        Object raw = values.get(key);
        return raw instanceof Boolean b ? b : fallback;
    }

    private static Object printable(Object value) {
        return value instanceof Enum<?> ? value.toString() : value;
    }
}
