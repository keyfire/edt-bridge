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
package io.github.keyfire.edtbridge.core;

import java.util.ArrayList;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;

/**
 * Validation, canonicalization and change planning for role edits: object rights, role-level flags,
 * data access restrictions (RLS) and role restriction templates.
 *
 * A right is named in English or in Russian, the way EDT shows it, and case does not matter. The
 * value is {@code true} or {@code false}; a role keeps no third value a caller could ask for.
 */
public final class RoleRightsEdit {
    public static final List<String> ROLE_FLAGS = List.of(
            "setForNewObjects",
            "setForAttributesByDefault",
            "independentRightsOfChildObjects");

    private RoleRightsEdit() { }

    /** A right as EDT names it: {@code Read} and {@code Чтение}. */
    public record RightName(String name, String nameRu) { }

    /** An RLS field as EDT names it: {@code Price} and {@code Цена}, or {@code Goods.Price}. */
    public record FieldName(String name, String nameRu) { }

    /** One planned right change: {@code before} is null when the role has no value for the right yet. */
    public record Change(String right, Boolean before, boolean after) { }

    /** One planned role-level flag change. */
    public record FlagChange(String flag, Boolean before, boolean after) { }

    /** One data access restriction entry: non-empty query condition and optional field list. */
    public record RlsRule(String condition, List<String> fields) {
        public RlsRule {
            if (fields == null) {
                fields = List.of();
            } else {
                for (String field : fields) {
                    if (field == null) {
                        throw new IllegalArgumentException("RLS field name must not be null");
                    }
                }
                fields = List.copyOf(fields);
            }
        }
    }

    /** One planned RLS change on a right; empty list means no restrictions. */
    public record RlsChange(String right, List<RlsRule> before, List<RlsRule> after) {
        public RlsChange {
            before = before == null ? List.of() : List.copyOf(before);
            after = after == null ? List.of() : List.copyOf(after);
        }
    }

    /** One planned restriction template change; null before means added, null after means removed. */
    public record TemplateChange(String name, String before, String after) { }

    /** The requested values in the caller's order; every value must be a boolean. */
    public static LinkedHashMap<String, Boolean> requested(Map<String, ?> raw) {
        if (raw == null || raw.isEmpty()) {
            throw new IllegalArgumentException("rights must name at least one right, such as {\"Read\": true}");
        }
        return parseBooleans(raw, "rights", "right");
    }

    /** Optional rights map; null yields an empty map, an explicit empty map is rejected. */
    public static LinkedHashMap<String, Boolean> requestedOptional(Map<String, ?> raw) {
        if (raw == null) return new LinkedHashMap<>();
        return requested(raw);
    }

    private static LinkedHashMap<String, Boolean> parseBooleans(Map<String, ?> raw, String paramName, String itemKind) {
        LinkedHashMap<String, Boolean> values = new LinkedHashMap<>();
        for (Map.Entry<String, ?> entry : raw.entrySet()) {
            String name = entry.getKey() == null ? "" : entry.getKey().trim();
            if (name.isEmpty()) throw new IllegalArgumentException(paramName + " contains an empty " + itemKind + " name");
            if (!(entry.getValue() instanceof Boolean value)) {
                throw new IllegalArgumentException(itemKind + " " + name + " must be true or false, got: " + entry.getValue());
            }
            values.put(name, value);
        }
        return values;
    }

    /** Role-level flags in caller order, canonicalized by name; null yields an empty map. */
    public static LinkedHashMap<String, Boolean> requestedFlags(Map<String, ?> raw) {
        if (raw == null) return new LinkedHashMap<>();
        if (raw.isEmpty()) {
            throw new IllegalArgumentException("flags must name at least one role flag: " + String.join(", ", ROLE_FLAGS));
        }
        LinkedHashMap<String, Boolean> resolved = new LinkedHashMap<>();
        Map<String, String> spelling = new LinkedHashMap<>();
        for (Map.Entry<String, ?> entry : raw.entrySet()) {
            String rawName = entry.getKey() == null ? "" : entry.getKey().trim();
            if (rawName.isEmpty()) throw new IllegalArgumentException("flags contains an empty flag name");
            String canonical = canonicalFlag(rawName);
            String earlier = spelling.putIfAbsent(canonical, entry.getKey());
            if (earlier != null) {
                throw new IllegalArgumentException("role flag " + canonical + " is requested twice: "
                        + earlier + ", " + entry.getKey());
            }
            if (!(entry.getValue() instanceof Boolean value)) {
                throw new IllegalArgumentException("role flag " + canonical + " must be true or false, got: "
                        + entry.getValue());
            }
            resolved.put(canonical, value);
        }
        return resolved;
    }

    /** Canonical role flag name, ignoring case. */
    public static String canonicalFlag(String requested) {
        String wanted = requested == null ? "" : requested.trim().toLowerCase(Locale.ROOT);
        for (String flag : ROLE_FLAGS) {
            if (wanted.equals(flag.toLowerCase(Locale.ROOT))) return flag;
        }
        throw new IllegalArgumentException("unknown role flag: " + requested + "; allowed: "
                + String.join(", ", ROLE_FLAGS));
    }

    /** Planned flag changes; unchanged flags are omitted. */
    public static List<FlagChange> planFlags(Map<String, Boolean> requested, Map<String, Boolean> current) {
        List<FlagChange> changes = new ArrayList<>();
        if (requested == null) return changes;
        for (Map.Entry<String, Boolean> entry : requested.entrySet()) {
            Boolean before = current == null ? null : current.get(entry.getKey());
            if (!Objects.equals(before, entry.getValue())) {
                changes.add(new FlagChange(entry.getKey(), before, entry.getValue()));
            }
        }
        return changes;
    }

    /** The English name of the requested right, or a refusal that names every right of the object. */
    public static String canonical(String requested, Collection<RightName> allowed, String object) {
        String wanted = requested == null ? "" : requested.trim().toLowerCase(Locale.ROOT);
        for (RightName right : allowed) {
            if (wanted.equals(lower(right.name())) || wanted.equals(lower(right.nameRu()))) return right.name();
        }
        List<String> names = new ArrayList<>();
        for (RightName right : allowed) names.add(right.name());
        throw new IllegalArgumentException("unknown right of " + object + ": " + requested + "; allowed: "
                + (names.isEmpty() ? "nothing" : String.join(", ", names)));
    }

    /** The requested values under their English names; two spellings of one right are refused. */
    public static LinkedHashMap<String, Boolean> resolve(Map<String, Boolean> requested,
            Collection<RightName> allowed, String object) {
        LinkedHashMap<String, Boolean> resolved = new LinkedHashMap<>();
        Map<String, String> spelling = new LinkedHashMap<>();
        for (Map.Entry<String, Boolean> entry : requested.entrySet()) {
            String name = canonical(entry.getKey(), allowed, object);
            String earlier = spelling.putIfAbsent(name, entry.getKey());
            if (earlier != null) {
                throw new IllegalArgumentException("right " + name + " of " + object + " is requested twice: "
                        + earlier + ", " + entry.getKey());
            }
            resolved.put(name, entry.getValue());
        }
        return resolved;
    }

    /** The changes in the requested order; a right that already has the value is left out. */
    public static List<Change> plan(Map<String, Boolean> requested, Map<String, Boolean> current) {
        List<Change> changes = new ArrayList<>();
        if (requested == null) return changes;
        for (Map.Entry<String, Boolean> entry : requested.entrySet()) {
            Boolean before = current == null ? null : current.get(entry.getKey());
            if (!Objects.equals(before, entry.getValue())) {
                changes.add(new Change(entry.getKey(), before, entry.getValue()));
            }
        }
        return changes;
    }

    /** Canonical English RLS field name for an object, accepting English or Russian names case-insensitively. */
    public static String canonicalField(String requested, Collection<FieldName> available, String object) {
        String wanted = requested == null ? "" : requested.trim().toLowerCase(Locale.ROOT);
        if (wanted.isEmpty()) throw new IllegalArgumentException("RLS field name must not be empty");
        if (available == null || available.isEmpty()) {
            throw new IllegalArgumentException("object " + object + " has no RLS fields; omit fields to apply "
                    + "the restriction to all fields");
        }
        for (FieldName field : available) {
            if (wanted.equals(lower(field.name())) || wanted.equals(lower(field.nameRu()))) return field.name();
        }
        List<String> names = new ArrayList<>();
        for (FieldName field : available) names.add(field.name());
        throw new IllegalArgumentException("unknown RLS field of " + object + ": " + requested + "; allowed: "
                + String.join(", ", names));
    }

    /**
     * Resolves requested restrictions and clearRestrictions into canonical right -> list of canonical RlsRule.
     * An empty list means removing all RLS entries from that right.
     */
    public static LinkedHashMap<String, List<RlsRule>> resolveRestrictions(
            Map<String, List<RlsRule>> rawRestrictions,
            Collection<String> rawClearRestrictions,
            Collection<RightName> allowedRights,
            Collection<FieldName> availableFields,
            String object) {
        LinkedHashMap<String, List<RlsRule>> resolved = new LinkedHashMap<>();
        Map<String, String> spelling = new LinkedHashMap<>();
        if (rawRestrictions != null) {
            if (rawRestrictions.isEmpty()) {
                throw new IllegalArgumentException("restrictions must name at least one right");
            }
            for (Map.Entry<String, List<RlsRule>> entry : rawRestrictions.entrySet()) {
                String rawKey = entry.getKey() == null ? "" : entry.getKey().trim();
                if (rawKey.isEmpty()) throw new IllegalArgumentException("restrictions contains an empty right name");
                String right = canonical(rawKey, allowedRights, object);
                String earlier = spelling.putIfAbsent(right, entry.getKey());
                if (earlier != null) {
                    throw new IllegalArgumentException("restrictions for right " + right + " of " + object
                            + " are requested twice: " + earlier + ", " + entry.getKey());
                }
                List<RlsRule> rawRules = entry.getValue();
                List<RlsRule> canonicalRules = new ArrayList<>();
                if (rawRules != null) {
                    for (RlsRule rule : rawRules) {
                        if (rule == null || rule.condition() == null || rule.condition().isBlank()) {
                            throw new IllegalArgumentException("restriction condition for right " + right + " of "
                                    + object + " must be a non-empty string");
                        }
                        List<String> canonicalFields = new ArrayList<>();
                        Map<String, String> seenFields = new LinkedHashMap<>();
                        for (String rawField : rule.fields()) {
                            String field = canonicalField(rawField, availableFields, object);
                            String prevField = seenFields.putIfAbsent(field, rawField);
                            if (prevField != null) {
                                throw new IllegalArgumentException("RLS field " + field + " of " + object
                                        + " is listed twice: " + prevField + ", " + rawField);
                            }
                            canonicalFields.add(field);
                        }
                        canonicalRules.add(new RlsRule(rule.condition(), canonicalFields));
                    }
                }
                resolved.put(right, List.copyOf(canonicalRules));
            }
        }
        if (rawClearRestrictions != null) {
            if (rawClearRestrictions.isEmpty()) {
                throw new IllegalArgumentException("clearRestrictions must name at least one right");
            }
            Set<String> seenClear = new LinkedHashSet<>();
            for (String rawRight : rawClearRestrictions) {
                if (rawRight == null || rawRight.isBlank()) {
                    throw new IllegalArgumentException("clearRestrictions contains an empty right name");
                }
                String right = canonical(rawRight, allowedRights, object);
                if (!seenClear.add(right)) {
                    throw new IllegalArgumentException("right " + right + " of " + object
                            + " is listed twice in clearRestrictions");
                }
                if (resolved.containsKey(right) && !resolved.get(right).isEmpty()) {
                    throw new IllegalArgumentException("right " + right + " of " + object
                            + " cannot be in both restrictions and clearRestrictions");
                }
                resolved.put(right, List.of());
            }
        }
        return resolved;
    }

    /** Planned RLS changes; rights whose restriction list is unchanged are omitted. */
    public static List<RlsChange> planRestrictions(Map<String, List<RlsRule>> requested,
            Map<String, List<RlsRule>> current) {
        List<RlsChange> changes = new ArrayList<>();
        if (requested == null) return changes;
        for (Map.Entry<String, List<RlsRule>> entry : requested.entrySet()) {
            List<RlsRule> before = current == null ? List.of() : current.getOrDefault(entry.getKey(), List.of());
            List<RlsRule> after = entry.getValue() == null ? List.of() : entry.getValue();
            if (!Objects.equals(before, after)) {
                changes.add(new RlsChange(entry.getKey(), before, after));
            }
        }
        return changes;
    }

    /** Validates restrictionTemplates map: non-empty name -> non-empty condition string or null (remove). */
    public static LinkedHashMap<String, String> requestedTemplates(Map<String, ?> raw) {
        if (raw == null) return new LinkedHashMap<>();
        if (raw.isEmpty()) {
            throw new IllegalArgumentException("restrictionTemplates must name at least one template");
        }
        LinkedHashMap<String, String> resolved = new LinkedHashMap<>();
        Map<String, String> spelling = new LinkedHashMap<>();
        for (Map.Entry<String, ?> entry : raw.entrySet()) {
            String name = entry.getKey() == null ? "" : entry.getKey().trim();
            if (name.isEmpty()) throw new IllegalArgumentException("restrictionTemplates contains an empty template name");
            String key = lower(name);
            String earlier = spelling.putIfAbsent(key, name);
            if (earlier != null) {
                throw new IllegalArgumentException("restriction template " + name + " is requested twice: "
                        + earlier + ", " + name);
            }
            Object rawValue = entry.getValue();
            if (rawValue == null) {
                resolved.put(name, null);
            } else if (rawValue instanceof String condition && !condition.isBlank()) {
                resolved.put(name, condition);
            } else {
                throw new IllegalArgumentException("restriction template " + name
                        + " condition must be a non-empty string or null to remove");
            }
        }
        return resolved;
    }

    /** Planned restriction template changes; unchanged or already-absent removals are omitted. */
    public static List<TemplateChange> planTemplates(Map<String, String> requested, Map<String, String> current) {
        List<TemplateChange> changes = new ArrayList<>();
        if (requested == null) return changes;
        Map<String, Map.Entry<String, String>> existingByLower = new LinkedHashMap<>();
        if (current != null) {
            for (Map.Entry<String, String> entry : current.entrySet()) {
                existingByLower.put(lower(entry.getKey()), entry);
            }
        }
        for (Map.Entry<String, String> entry : requested.entrySet()) {
            Map.Entry<String, String> existing = existingByLower.get(lower(entry.getKey()));
            String before = existing == null ? null : existing.getValue();
            String after = entry.getValue();
            String displayName = existing != null && after == null ? existing.getKey() : entry.getKey();
            if (after == null) {
                if (existing != null) changes.add(new TemplateChange(displayName, before, null));
            } else if (existing == null || !Objects.equals(before, after) || !Objects.equals(existing.getKey(), entry.getKey())) {
                changes.add(new TemplateChange(entry.getKey(), before, after));
            }
        }
        return changes;
    }

    /** Why changing a right that carries RLS without addressing its RLS is refused. */
    public static String restrictedRefusal(String right, String object, String role) {
        return right + " of " + object + " in " + role + " carries a data access restriction (RLS); "
                + "pass it in restrictions to update its RLS, or in clearRestrictions to remove its RLS";
    }

    private static String lower(String value) {
        return value == null ? null : value.toLowerCase(Locale.ROOT);
    }
}
