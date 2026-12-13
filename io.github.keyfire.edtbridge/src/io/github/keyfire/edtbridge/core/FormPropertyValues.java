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

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Pure value normalization and modified-form tracking for managed-form edits. Kept free of EDT and
 * Eclipse types so boundary cases run under the plain-JDK test suite.
 */
public final class FormPropertyValues {
    private FormPropertyValues() { }

    /**
     * Normalize a caller's {@code actionPurpose} spelling before matching against EDT's
     * {@code CommandActionPurpose} literals ({@code Usual}, {@code Create}, {@code Finish}).
     * {@code Normal} is accepted as an alias for {@code Usual}.
     */
    public static String normalizeActionPurpose(String raw) {
        if (raw == null) return null;
        String trimmed = raw.trim();
        if (trimmed.isEmpty()) return "";
        if ("Normal".equalsIgnoreCase(trimmed)) return "Usual";
        return trimmed;
    }

    /** Parse a nonnegative integer property value from JSON/Java number input. */
    public static int parseNonNegativeInt(String key, Object value) {
        if (!(value instanceof Number)) {
            throw new IllegalArgumentException(key + " must be a nonnegative integer");
        }
        try {
            int parsed = new BigDecimal(value.toString()).intValueExact();
            if (parsed >= 0) return parsed;
        } catch (ArithmeticException | NumberFormatException ignored) {
        }
        throw new IllegalArgumentException(key + " must be a nonnegative integer");
    }

    /** Parsed {@code Items.<Table>.CurrentData.<Field>} / {@code Элементы.<Таблица>.ТекущиеДанные.<Поле>} data path. */
    public record ElementCurrentDataPath(
            String tableName,
            List<String> fieldSegments,
            boolean russian,
            List<String> allSegments) {
    }

    /**
     * Parse an element current-data path such as {@code Items.Список.CurrentData.Description} or
     * {@code Элементы.Список.ТекущиеДанные.Наименование}. Returns {@code null} when the path does
     * not start with {@code Items} / {@code Элементы} (normal attribute-based data path). Throws
     * {@link IllegalArgumentException} for malformed {@code Items.*} / {@code Элементы.*} paths.
     */
    public static ElementCurrentDataPath parseElementCurrentDataPath(String raw) {
        if (raw == null) return null;
        String trimmed = raw.trim();
        if (trimmed.isEmpty()) return null;
        String[] parts = trimmed.split("\\.", -1);
        String head = parts[0];
        boolean englishHead = "Items".equalsIgnoreCase(head);
        boolean russianHead = "Элементы".equalsIgnoreCase(head);
        if (!englishHead && !russianHead) {
            return null;
        }
        if (parts.length < 4) {
            throw new IllegalArgumentException(
                    "invalid element dataPath \"" + raw + "\": expected Items.<Table>.CurrentData.<Field> "
                            + "or Элементы.<Таблица>.ТекущиеДанные.<Поле>");
        }
        for (String segment : parts) {
            if (segment.isBlank()) {
                throw new IllegalArgumentException(
                        "invalid element dataPath \"" + raw + "\": segments cannot be blank");
            }
        }
        String third = parts[2];
        if (!"CurrentData".equalsIgnoreCase(third) && !"ТекущиеДанные".equalsIgnoreCase(third)) {
            throw new IllegalArgumentException(
                    "unsupported element dataPath \"" + raw + "\": expected CurrentData (ТекущиеДанные) "
                            + "after table \"" + parts[1] + "\"");
        }
        List<String> fields = new ArrayList<>();
        for (int i = 3; i < parts.length; i++) {
            fields.add(parts[i]);
        }
        return new ElementCurrentDataPath(parts[1], List.copyOf(fields), russianHead, List.of(parts));
    }

    /**
     * Normalize and deduplicate field paths for a {@code DynamicList} attribute's
     * {@code notDefaultUseAlwaysAttributes} list. Accepts short field names ({@code Ref},
     * {@code Owner.Description}) or full paths ({@code Список.Ref}); always returns canonical
     * {@code <attributeName>.<field...>} dotted strings in input order.
     */
    public static List<String> normalizeUseAlwaysPaths(String attributeName, List<String> entries) {
        if (attributeName == null || attributeName.isBlank()) {
            throw new IllegalArgumentException("attributeName is required");
        }
        if (entries == null) {
            return List.of();
        }
        String attr = attributeName.trim();
        Map<String, String> unique = new LinkedHashMap<>();
        for (String raw : entries) {
            if (raw == null || raw.isBlank()) {
                throw new IllegalArgumentException("useAlways entries must be nonempty field paths");
            }
            String trimmed = raw.trim();
            String[] parts = trimmed.split("\\.", -1);
            for (String segment : parts) {
                if (segment.isBlank()) {
                    throw new IllegalArgumentException("useAlways entry contains an empty segment: \"" + raw + "\"");
                }
            }
            String canonical;
            if (parts[0].equalsIgnoreCase(attr)) {
                if (parts.length < 2) {
                    throw new IllegalArgumentException(
                            "useAlways entry must name a field of \"" + attr + "\", got: \"" + raw + "\"");
                }
                StringBuilder sb = new StringBuilder(attr);
                for (int i = 1; i < parts.length; i++) {
                    sb.append('.').append(parts[i]);
                }
                canonical = sb.toString();
            } else {
                canonical = attr + "." + trimmed;
            }
            unique.putIfAbsent(canonical.toLowerCase(Locale.ROOT), canonical);
        }
        return new ArrayList<>(unique.values());
    }

    /**
     * Normalizes the paths a form attribute keeps in the form's saved settings. An entry is the attribute
     * itself ({@code Период}), a full path to a field of it ({@code Объект.Организация}) or a short field
     * name ({@code Организация}), which is read as a field of the attribute. Returns canonical dotted paths
     * that start with the attribute name, in input order and without repeats; an empty list clears them.
     */
    public static List<String> normalizeSettingsSavedPaths(String attributeName, List<String> entries) {
        if (attributeName == null || attributeName.isBlank()) {
            throw new IllegalArgumentException("attributeName is required");
        }
        if (entries == null) {
            return List.of();
        }
        String attr = attributeName.trim();
        Map<String, String> unique = new LinkedHashMap<>();
        for (String raw : entries) {
            if (raw == null || raw.isBlank()) {
                throw new IllegalArgumentException("settingsSavedData entries must be nonempty paths");
            }
            String trimmed = raw.trim();
            String[] parts = trimmed.split("\\.", -1);
            for (String segment : parts) {
                if (segment.isBlank()) {
                    throw new IllegalArgumentException(
                            "settingsSavedData entry contains an empty segment: \"" + raw + "\"");
                }
            }
            StringBuilder canonical = new StringBuilder(attr);
            for (int i = parts[0].trim().equalsIgnoreCase(attr) ? 1 : 0; i < parts.length; i++) {
                canonical.append('.').append(parts[i].trim());
            }
            unique.putIfAbsent(canonical.toString().toLowerCase(Locale.ROOT), canonical.toString());
        }
        return new ArrayList<>(unique.values());
    }

    /** Tri-state wrapper for nullable boolean properties whose unset state means {@code Auto}. */
    public record TriStateBoolean(Boolean value) {
        public boolean isAuto() {
            return value == null;
        }
    }

    /** Parse {@code showCommandBar}: accepts {@code true}, {@code false}, or {@code "Auto"} (unset). */
    public static TriStateBoolean parseShowCommandBar(Object raw) {
        if (raw instanceof Boolean bool) {
            return new TriStateBoolean(bool);
        }
        if (raw instanceof String text) {
            String trimmed = text.trim();
            if ("auto".equalsIgnoreCase(trimmed) || "авто".equalsIgnoreCase(trimmed)) {
                return new TriStateBoolean(null);
            }
            if ("true".equalsIgnoreCase(trimmed)) {
                return new TriStateBoolean(Boolean.TRUE);
            }
            if ("false".equalsIgnoreCase(trimmed)) {
                return new TriStateBoolean(Boolean.FALSE);
            }
        }
        throw new IllegalArgumentException("showCommandBar must be true, false or \"Auto\"");
    }

    /** Format a nullable {@code showCommandBar} value back for JSON output. */
    public static Object formatShowCommandBar(Boolean value) {
        return value == null ? "Auto" : value;
    }

    /**
     * Parse a dynamic-list settings FQN of the form {@code <formFqn>.Attribute.<attrName>}, where
     * {@code <formFqn>} is either {@code CommonForm.<Name>} or {@code <Owner>.Form.<Name>}.
     * Returns {@code null} when the FQN does not address a form attribute (for example a regular
     * schema template FQN).
     */
    public static String[] parseListSettingsTarget(String fqn) {
        if (fqn == null || fqn.isBlank()) return null;
        String trimmed = fqn.trim();
        int idx = trimmed.lastIndexOf(".Attribute.");
        if (idx <= 0) return null;
        String formPart = trimmed.substring(0, idx);
        String attrPart = trimmed.substring(idx + ".Attribute.".length());
        boolean looksLikeForm = formPart.contains(".Form.") || formPart.startsWith("CommonForm.");
        if (!looksLikeForm) return null;
        if (attrPart.isBlank() || attrPart.contains(".")) {
            throw new IllegalArgumentException("invalid dynamic-list attribute target: " + fqn
                    + " (expected <formFqn>.Attribute.<AttributeName>)");
        }
        return new String[] { formPart, attrPart };
    }

    /**
     * Normalize an Eclipse full workspace path for a BSL module target passed to EDT's check
     * scheduler (unencoded path with a leading slash, e.g. {@code /Proj/src/.../Module.bsl}).
     * Returns {@code null} when the path is blank or does not name a {@code .bsl} file.
     */
    public static String moduleTargetPath(String fullPath) {
        if (fullPath == null || fullPath.isBlank()) return null;
        String normalized = fullPath.trim().replace('\\', '/');
        if (!normalized.startsWith("/")) normalized = "/" + normalized;
        if (!normalized.toLowerCase(java.util.Locale.ROOT).endsWith(".bsl")) return null;
        return normalized;
    }

    /**
     * Forms whose {@code Form.form} changed through the bridge and whose form module should be
     * revalidated on the next unnarrowed {@code edt_project_errors refresh=true}.
     */
    public static final class PendingForms {
        private final Map<String, Set<String>> byProject = new ConcurrentHashMap<>();

        public void mark(String projectName, String formFqn) {
            if (projectName == null || projectName.isBlank() || formFqn == null || formFqn.isBlank()) {
                return;
            }
            byProject.computeIfAbsent(projectName, ignored -> ConcurrentHashMap.newKeySet())
                    .add(formFqn.trim());
        }

        public Set<String> snapshot(String projectName) {
            if (projectName == null || projectName.isBlank()) return Set.of();
            Set<String> set = byProject.get(projectName);
            if (set == null || set.isEmpty()) return Set.of();
            return Collections.unmodifiableSet(new LinkedHashSet<>(set));
        }

        public void acknowledge(String projectName, Collection<String> validated) {
            if (projectName == null || projectName.isBlank() || validated == null || validated.isEmpty()) {
                return;
            }
            Set<String> set = byProject.get(projectName);
            if (set == null) return;
            set.removeAll(validated);
            if (set.isEmpty()) {
                byProject.remove(projectName, set);
            }
        }
    }
}
