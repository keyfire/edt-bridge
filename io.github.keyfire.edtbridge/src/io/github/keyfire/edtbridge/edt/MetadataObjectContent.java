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

import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EStructuralFeature;

import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.metadata.common.ApplicationUsePurpose;
import com._1c.g5.v8.dt.metadata.mdclass.AutoRegistrationChanges;
import com._1c.g5.v8.dt.metadata.mdclass.BasicFeature;
import com._1c.g5.v8.dt.metadata.mdclass.BasicForm;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.Constant;
import com._1c.g5.v8.dt.metadata.mdclass.ExchangePlan;
import com._1c.g5.v8.dt.metadata.mdclass.ExchangePlanContentItem;
import com._1c.g5.v8.dt.metadata.mdclass.FunctionalOption;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.v8.dt.metadata.mdclass.Subsystem;

import io.github.keyfire.edtbridge.core.AllowedValues;

/** Membership, location and use-purpose helpers for FunctionalOption, ExchangePlan and CommonForm. */
final class MetadataObjectContent {
    static final String LOCATION = "location";
    static final String CONTENT = "content";
    static final String ADD_CONTENT = "addContent";
    static final String REMOVE_CONTENT = "removeContent";
    static final String USE_PURPOSES = "usePurposes";

    record ExchangeEntry(MdObject object, AutoRegistrationChanges autoRecord) { }

    private MetadataObjectContent() { }

    static String fqnOf(MdObject md) {
        if (md == null) return null;
        if (md instanceof IBmObject bm && bm.bmGetEngine() != null && bm.bmIsTop()) {
            try {
                String fqn = bm.bmGetFqn();
                if (fqn != null && !fqn.isBlank()) return fqn;
            } catch (RuntimeException ignored) {
                // Fall back to EMF containment walk for detached or transient objects.
            }
        }
        EObject parent = md.eContainer();
        if (parent instanceof MdObject parentMd && !(parent instanceof Configuration)) {
            String parentFqn = fqnOf(parentMd);
            String segment = segmentOf(md);
            if (parentFqn != null && segment != null && md.getName() != null) {
                return parentFqn + "." + segment + "." + md.getName();
            }
        }
        return md.getName() == null ? md.eClass().getName() : md.eClass().getName() + "." + md.getName();
    }

    private static String segmentOf(MdObject md) {
        EStructuralFeature feature = md.eContainingFeature();
        if (feature != null) {
            return switch (feature.getName()) {
                case "attributes" -> "Attribute";
                case "resources" -> "Resource";
                case "dimensions" -> "Dimension";
                case "tabularSections" -> "TabularSection";
                case "enumValues" -> "EnumValue";
                case "forms" -> "Form";
                case "templates" -> "Template";
                case "commands" -> "Command";
                case "subsystems" -> "Subsystem";
                case "urlTemplates" -> "URLTemplate";
                case "methods" -> "Method";
                case "operations" -> "Operation";
                default -> md.eClass().getName();
            };
        }
        return md.eClass().getName();
    }

    static MdObject resolveTarget(IBmTransaction tx, String raw) {
        if (tx == null) {
            throw new IllegalStateException("metadata reference lookup requires a live transaction");
        }
        if (raw == null || raw.isBlank()) return null;
        String normalized = normalizeFqn(raw.trim());
        return MetadataWriteGateway.resolveMetadataTarget(tx, normalized);
    }

    static String normalizeFqn(String raw) {
        String withEnglishRoot = GatewaySupport.normalizeOwnerFqn(raw);
        String[] segments = withEnglishRoot.split("\\.", -1);
        if (segments.length <= 2) return withEnglishRoot;
        StringBuilder out = new StringBuilder(segments[0]).append('.').append(segments[1]);
        for (int i = 2; i < segments.length; i++) {
            String seg = segments[i];
            if (i % 2 == 0) {
                seg = switch (seg.toLowerCase(java.util.Locale.ROOT)) {
                    case "реквизит", "реквизиты" -> "Attribute";
                    case "ресурс", "ресурсы" -> "Resource";
                    case "измерение", "измерения" -> "Dimension";
                    case "табличнаячасть", "табличныечасти" -> "TabularSection";
                    case "значениеперечисления" -> "EnumValue";
                    case "форма", "формы" -> "Form";
                    case "макет", "макеты" -> "Template";
                    case "команда", "команды" -> "Command";
                    default -> seg;
                };
            }
            out.append('.').append(seg);
        }
        return out.toString();
    }

    static MdObject parseLocation(IBmTransaction tx, Object raw) {
        if (!(raw instanceof String text)) {
            throw new IllegalArgumentException(LOCATION + " must be an FQN string (empty string clears it)");
        }
        String trimmed = text.trim();
        if (trimmed.isEmpty()) return null;
        MdObject target = resolveTarget(tx, trimmed);
        if (target == null) {
            throw new IllegalArgumentException(LOCATION + " target not found: " + trimmed);
        }
        if (!(target instanceof Constant) && !(target instanceof BasicFeature)) {
            throw new IllegalArgumentException(LOCATION + " must reference a Constant, attribute or register resource, got "
                    + target.eClass().getName() + " (" + trimmed + ")");
        }
        return target;
    }

    static List<MdObject> computeFunctionalOptionContent(IBmTransaction tx, FunctionalOption option,
            boolean hasReplace, Object rawReplace,
            boolean hasAdd, Object rawAdd,
            boolean hasRemove, Object rawRemove) {
        if (hasReplace && (hasAdd || hasRemove)) {
            throw new IllegalArgumentException("pass either content or addContent/removeContent, not both");
        }
        if (hasReplace) {
            List<MdObject> replacement = resolveFunctionalOptionTargets(tx, rawReplace, CONTENT);
            rejectDuplicateTargets(replacement, CONTENT);
            return replacement;
        }
        List<MdObject> additions = hasAdd ? resolveFunctionalOptionTargets(tx, rawAdd, ADD_CONTENT) : List.of();
        List<MdObject> removals = hasRemove ? resolveFunctionalOptionTargets(tx, rawRemove, REMOVE_CONTENT) : List.of();
        rejectDuplicateTargets(additions, ADD_CONTENT);
        for (MdObject add : additions) {
            if (containsMd(removals, add)) {
                throw new IllegalArgumentException("target cannot be both added and removed: " + fqnOf(add));
            }
        }
        List<MdObject> result = new ArrayList<>(option.getContent());
        for (MdObject add : additions) {
            if (!containsMd(result, add)) result.add(add);
        }
        for (MdObject rem : removals) {
            result.removeIf(existing -> sameMd(existing, rem));
        }
        return result;
    }

    private static List<MdObject> resolveFunctionalOptionTargets(IBmTransaction tx, Object raw, String propertyName) {
        if (!(raw instanceof List<?> items)) {
            throw new IllegalArgumentException(propertyName + " must be an array of metadata FQNs");
        }
        List<MdObject> out = new ArrayList<>(items.size());
        for (Object elem : items) {
            if (!(elem instanceof String fqn) || fqn.isBlank()) {
                throw new IllegalArgumentException(propertyName + " must contain nonempty FQN strings");
            }
            MdObject target = resolveTarget(tx, fqn.trim());
            if (target == null || target instanceof Configuration) {
                throw new IllegalArgumentException(propertyName + " target not found: " + fqn.trim());
            }
            out.add(target);
        }
        return out;
    }

    static List<String> renderFunctionalOptionContent(List<MdObject> content) {
        List<String> out = new ArrayList<>(content.size());
        for (MdObject md : content) {
            String fqn = fqnOf(md);
            if (fqn != null) out.add(fqn);
        }
        return out;
    }

    static List<ExchangeEntry> computeExchangePlanContent(IBmTransaction tx, ExchangePlan plan,
            boolean hasReplace, Object rawReplace,
            boolean hasAdd, Object rawAdd,
            boolean hasRemove, Object rawRemove) {
        if (hasReplace && (hasAdd || hasRemove)) {
            throw new IllegalArgumentException("pass either content or addContent/removeContent, not both");
        }
        if (hasReplace) {
            List<ExchangeEntry> replacement = parseExchangeEntries(tx, rawReplace, CONTENT);
            rejectDuplicateExchangeEntries(replacement, CONTENT);
            return replacement;
        }
        List<ExchangeEntry> additions = hasAdd ? parseExchangeEntries(tx, rawAdd, ADD_CONTENT) : List.of();
        List<MdObject> removals = hasRemove ? parseExchangeRemovals(tx, rawRemove) : List.of();
        rejectDuplicateExchangeEntries(additions, ADD_CONTENT);
        for (ExchangeEntry add : additions) {
            if (containsMd(removals, add.object())) {
                throw new IllegalArgumentException("target cannot be both added and removed: " + fqnOf(add.object()));
            }
        }
        List<ExchangeEntry> result = new ArrayList<>();
        for (ExchangePlanContentItem item : plan.getContent()) {
            if (item.getMdObject() != null) {
                AutoRegistrationChanges mode = item.getAutoRecord() == null
                        ? AutoRegistrationChanges.DENY : item.getAutoRecord();
                result.add(new ExchangeEntry(item.getMdObject(), mode));
            }
        }
        for (ExchangeEntry add : additions) {
            int existingIndex = -1;
            for (int i = 0; i < result.size(); i++) {
                if (sameMd(result.get(i).object(), add.object())) {
                    existingIndex = i;
                    break;
                }
            }
            if (existingIndex >= 0) {
                result.set(existingIndex, add);
            } else {
                result.add(add);
            }
        }
        for (MdObject rem : removals) {
            result.removeIf(entry -> sameMd(entry.object(), rem));
        }
        return result;
    }

    private static List<ExchangeEntry> parseExchangeEntries(IBmTransaction tx, Object raw, String propertyName) {
        if (!(raw instanceof List<?> items)) {
            throw new IllegalArgumentException(propertyName + " must be an array of FQN strings or {object, autoRecord?} objects");
        }
        List<ExchangeEntry> out = new ArrayList<>(items.size());
        for (int i = 0; i < items.size(); i++) {
            Object elem = items.get(i);
            String fqn;
            AutoRegistrationChanges mode = AutoRegistrationChanges.DENY;
            if (elem instanceof String s && !s.isBlank()) {
                fqn = s.trim();
            } else if (elem instanceof Map<?, ?> map) {
                for (Object key : map.keySet()) {
                    if (!"object".equals(key) && !"mdObject".equals(key) && !"fqn".equals(key)
                            && !"autoRecord".equals(key)) {
                        throw new IllegalArgumentException(propertyName + "[" + i + "] has unsupported key: " + key
                                + " (allowed: object, autoRecord)");
                    }
                }
                int fqnKeys = (map.containsKey("object") ? 1 : 0) + (map.containsKey("mdObject") ? 1 : 0)
                        + (map.containsKey("fqn") ? 1 : 0);
                if (fqnKeys != 1) {
                    throw new IllegalArgumentException(propertyName + "[" + i + "] must specify object (FQN string)");
                }
                Object objRaw = map.containsKey("object") ? map.get("object")
                        : map.containsKey("mdObject") ? map.get("mdObject") : map.get("fqn");
                if (!(objRaw instanceof String s) || s.isBlank()) {
                    throw new IllegalArgumentException(propertyName + "[" + i + "].object must be a nonempty FQN string");
                }
                fqn = s.trim();
                if (map.containsKey("autoRecord") && map.get("autoRecord") != null) {
                    mode = parseAutoRecord(map.get("autoRecord"), propertyName + "[" + i + "].autoRecord");
                }
            } else {
                throw new IllegalArgumentException(propertyName + "[" + i + "] must be an FQN string or {object, autoRecord?} object");
            }
            MdObject target = resolveExchangeMember(tx, fqn, propertyName);
            out.add(new ExchangeEntry(target, mode));
        }
        return out;
    }

    private static List<MdObject> parseExchangeRemovals(IBmTransaction tx, Object raw) {
        if (!(raw instanceof List<?> items)) {
            throw new IllegalArgumentException(REMOVE_CONTENT + " must be an array of FQN strings");
        }
        List<MdObject> out = new ArrayList<>(items.size());
        for (int i = 0; i < items.size(); i++) {
            Object elem = items.get(i);
            String fqn;
            if (elem instanceof String s && !s.isBlank()) {
                fqn = s.trim();
            } else if (elem instanceof Map<?, ?> map) {
                Object objRaw = map.containsKey("object") ? map.get("object")
                        : map.containsKey("mdObject") ? map.get("mdObject") : map.get("fqn");
                if (!(objRaw instanceof String s) || s.isBlank()) {
                    throw new IllegalArgumentException(REMOVE_CONTENT + "[" + i + "] must specify a nonempty FQN string");
                }
                fqn = s.trim();
            } else {
                throw new IllegalArgumentException(REMOVE_CONTENT + "[" + i + "] must be a nonempty FQN string");
            }
            out.add(resolveExchangeMember(tx, fqn, REMOVE_CONTENT));
        }
        return out;
    }

    private static MdObject resolveExchangeMember(IBmTransaction tx, String raw, String propertyName) {
        if (tx == null) {
            throw new IllegalStateException("metadata reference lookup requires a live transaction");
        }
        String normalized = GatewaySupport.normalizeOwnerFqn(raw);
        EObject target = tx.getTopObjectByFqn(normalized);
        if (!(target instanceof MdObject md) || target instanceof Configuration || target instanceof Subsystem) {
            throw new IllegalArgumentException(propertyName + " target must be an existing top-level metadata object: " + raw);
        }
        return md;
    }

    private static AutoRegistrationChanges parseAutoRecord(Object raw, String path) {
        if (raw instanceof String text) {
            String trimmed = text.trim();
            for (AutoRegistrationChanges literal : AutoRegistrationChanges.VALUES) {
                if (literal.getLiteral().equalsIgnoreCase(trimmed) || literal.getName().equalsIgnoreCase(trimmed)) {
                    return literal;
                }
            }
        }
        throw new IllegalArgumentException(path + " must be one of Allow, Deny");
    }

    static List<Map<String, Object>> renderExchangePlanContent(ExchangePlan plan) {
        List<Map<String, Object>> out = new ArrayList<>();
        for (ExchangePlanContentItem item : plan.getContent()) {
            if (item.getMdObject() == null) continue;
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("object", fqnOf(item.getMdObject()));
            entry.put("autoRecord", item.getAutoRecord() == null ? "Deny" : item.getAutoRecord().getLiteral());
            out.add(entry);
        }
        return out;
    }

    static List<Map<String, Object>> renderExchangeEntries(List<ExchangeEntry> entries) {
        List<Map<String, Object>> out = new ArrayList<>(entries.size());
        for (ExchangeEntry entry : entries) {
            Map<String, Object> map = new LinkedHashMap<>();
            map.put("object", fqnOf(entry.object()));
            map.put("autoRecord", entry.autoRecord().getLiteral());
            out.add(map);
        }
        return out;
    }

    static void applyExchangePlanContent(ExchangePlan plan, List<ExchangeEntry> entries) {
        plan.getContent().clear();
        for (ExchangeEntry entry : entries) {
            ExchangePlanContentItem item = MdClassFactory.eINSTANCE.createExchangePlanContentItem();
            item.setMdObject(entry.object());
            item.setAutoRecord(entry.autoRecord());
            plan.getContent().add(item);
        }
    }

    static List<ApplicationUsePurpose> parseUsePurposes(Object raw) {
        if (!(raw instanceof List<?> items)) {
            throw new IllegalArgumentException(USE_PURPOSES + " must be an array of enum strings (PersonalComputer, MobileDevice)");
        }
        List<String> allowed = ApplicationUsePurpose.VALUES.stream().map(ApplicationUsePurpose::getLiteral).toList();
        List<ApplicationUsePurpose> out = new ArrayList<>(items.size());
        for (Object elem : items) {
            if (!(elem instanceof String text) || text.isBlank()) {
                throw new IllegalArgumentException(USE_PURPOSES + " must contain enum strings: " + String.join(", ", allowed));
            }
            String trimmed = text.trim();
            ApplicationUsePurpose matched = null;
            for (ApplicationUsePurpose literal : ApplicationUsePurpose.VALUES) {
                if (literal.getLiteral().equalsIgnoreCase(trimmed) || literal.getName().equalsIgnoreCase(trimmed)) {
                    matched = literal;
                    break;
                }
            }
            if (matched == null) {
                throw new IllegalArgumentException(AllowedValues.unknownValue(USE_PURPOSES, trimmed, allowed));
            }
            if (out.contains(matched)) {
                throw new IllegalArgumentException("duplicate " + USE_PURPOSES + " value: " + matched.getLiteral());
            }
            out.add(matched);
        }
        return out;
    }

    static List<String> renderUsePurposes(BasicForm form) {
        return form.getUsePurposes().stream().map(ApplicationUsePurpose::getLiteral).toList();
    }

    static List<String> renderUsePurposesList(List<ApplicationUsePurpose> purposes) {
        return purposes.stream().map(ApplicationUsePurpose::getLiteral).toList();
    }

    static boolean sameMd(MdObject left, MdObject right) {
        if (left == right) return true;
        if (left == null || right == null) return false;
        if (left.getUuid() != null && right.getUuid() != null) {
            return left.getUuid().equals(right.getUuid());
        }
        return left.eClass() == right.eClass() && Objects.equals(fqnOf(left), fqnOf(right));
    }

    private static boolean containsMd(List<MdObject> list, MdObject target) {
        return list.stream().anyMatch(item -> sameMd(item, target));
    }

    private static void rejectDuplicateTargets(List<MdObject> list, String propertyName) {
        for (int i = 0; i < list.size(); i++) {
            for (int j = i + 1; j < list.size(); j++) {
                if (sameMd(list.get(i), list.get(j))) {
                    throw new IllegalArgumentException("duplicate " + propertyName + " target: " + fqnOf(list.get(i)));
                }
            }
        }
    }

    private static void rejectDuplicateExchangeEntries(List<ExchangeEntry> list, String propertyName) {
        for (int i = 0; i < list.size(); i++) {
            for (int j = i + 1; j < list.size(); j++) {
                if (sameMd(list.get(i).object(), list.get(j).object())) {
                    throw new IllegalArgumentException("duplicate " + propertyName + " target: " + fqnOf(list.get(i).object()));
                }
            }
        }
    }
}
