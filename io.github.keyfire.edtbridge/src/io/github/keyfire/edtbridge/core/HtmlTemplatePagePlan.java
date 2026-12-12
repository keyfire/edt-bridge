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
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;

/** Pure validation and plan builders for adding or removing one language page of an HTML_DOCUMENT template. */
public final class HtmlTemplatePagePlan {
    /** Safe 1C/EDT language code (e.g. ru, en, uk, zh_CN, en-US); disallows path separators and spaces. */
    private static final Pattern LANGUAGE_CODE = Pattern.compile("^[A-Za-z][A-Za-z0-9_-]{0,31}$");

    private HtmlTemplatePagePlan() {}

    public record Plan(List<String> availableLanguages, String language, List<String> remainingLanguages,
            String pagePath, String documentPath, String sourceHash,
            List<String> plannedChanges, List<String> appliedChanges) {
        public Plan {
            availableLanguages = List.copyOf(availableLanguages);
            remainingLanguages = List.copyOf(remainingLanguages);
            plannedChanges = List.copyOf(plannedChanges);
            appliedChanges = List.copyOf(appliedChanges);
        }
    }

    public record AddPlan(List<String> availableLanguages, List<String> projectLanguages, String language,
            List<String> resultingLanguages, String pagePath, String documentPath, String resultHash,
            List<String> plannedChanges, List<String> appliedChanges) {
        public AddPlan {
            availableLanguages = List.copyOf(availableLanguages);
            projectLanguages = List.copyOf(projectLanguages);
            resultingLanguages = List.copyOf(resultingLanguages);
            plannedChanges = List.copyOf(plannedChanges);
            appliedChanges = List.copyOf(appliedChanges);
        }
    }

    /**
     * Validate that the requested language exists in {@code availableLanguages} and is not the last
     * remaining language page, then build the planned and applied change descriptions.
     */
    public static Plan plan(List<String> availableLanguages, String language, String pagePath, String documentPath) {
        if (language == null || language.isBlank()) {
            throw new IllegalArgumentException("an explicit existing language is required");
        }
        if (!language.equals(language.strip())) {
            throw new IllegalArgumentException("language must not have surrounding whitespace");
        }
        if (availableLanguages == null || availableLanguages.isEmpty()) {
            throw new IllegalArgumentException("HTML template has no language pages");
        }
        List<String> normalized = normalizeExisting(availableLanguages);
        if (!normalized.contains(language)) {
            throw new IllegalArgumentException("language not found: " + language
                    + "; available languages: " + normalized);
        }
        if (normalized.size() <= 1) {
            throw new IllegalArgumentException("cannot remove the last remaining language page of an HTML template: "
                    + language);
        }
        if (pagePath == null || pagePath.isBlank()) {
            throw new IllegalArgumentException("HTML language page path is unavailable for language: " + language);
        }
        if (documentPath == null || documentPath.isBlank()) {
            throw new IllegalArgumentException("HTML document resource path (Template.htmldoc) is unavailable");
        }
        List<String> remaining = new ArrayList<>(normalized.size() - 1);
        for (String existing : normalized) {
            if (!language.equals(existing)) {
                remaining.add(existing);
            }
        }
        List<String> planned = List.of(
                "Remove language page \"" + language + "\" from HTML document model and export " + documentPath,
                "Delete HTML language page resource " + pagePath);
        List<String> applied = List.of(
                "Removed language page \"" + language + "\" from HTML document model and exported " + documentPath,
                "Deleted HTML language page resource " + pagePath);
        return new Plan(normalized, language, remaining, pagePath, documentPath, null, planned, applied);
    }

    /** Verify an optional caller-supplied {@code expectedHash} against the current page's SHA-256 hash. */
    public static Plan withVerifiedHash(Plan plan, String sourceHash, String expectedHash) {
        if (sourceHash == null || sourceHash.isBlank()) {
            throw new IllegalArgumentException("current page sourceHash is unavailable");
        }
        if (expectedHash != null && !expectedHash.isBlank()) {
            String expected = expectedHash.strip().toLowerCase(Locale.ROOT);
            if (!expected.equals(sourceHash.toLowerCase(Locale.ROOT))) {
                throw new IllegalArgumentException("expectedHash does not match current saved sourceHash ("
                        + sourceHash + "); repeat the read or dry-run");
            }
        }
        return new Plan(plan.availableLanguages(), plan.language(), plan.remainingLanguages(),
                plan.pagePath(), plan.documentPath(), sourceHash, plan.plannedChanges(), plan.appliedChanges());
    }

    /**
     * Validate adding a new language page to an HTML_DOCUMENT template.
     * Refuses invalid language codes, languages already present (case-insensitive) and languages
     * absent from {@code projectLanguages} when the project declares languages.
     */
    public static AddPlan planAdd(List<String> availableLanguages, List<String> projectLanguages,
            String language, String pagePath, String documentPath, String resultHash) {
        if (language == null || language.isBlank()) {
            throw new IllegalArgumentException("an explicit language code is required");
        }
        if (!language.equals(language.strip())) {
            throw new IllegalArgumentException("language must not have surrounding whitespace");
        }
        if (!LANGUAGE_CODE.matcher(language).matches()) {
            throw new IllegalArgumentException("invalid language code: \"" + language
                    + "\" (expected an ASCII language code such as ru or en)");
        }
        List<String> normalized = availableLanguages == null ? List.of() : normalizeExisting(availableLanguages);
        for (String existing : normalized) {
            if (existing.equalsIgnoreCase(language)) {
                throw new IllegalArgumentException("language already exists in HTML template: " + existing
                        + "; use edt_replace_html_template to update it");
            }
        }
        List<String> configured = projectLanguages == null ? List.of() : List.copyOf(projectLanguages);
        if (!configured.isEmpty() && !configured.contains(language)) {
            throw new IllegalArgumentException("language '" + language
                    + "' is not configured in the project; project languages: " + configured);
        }
        if (documentPath == null || documentPath.isBlank()) {
            throw new IllegalArgumentException("HTML document resource path (Template.htmldoc) is unavailable");
        }
        if (pagePath == null || pagePath.isBlank()) {
            throw new IllegalArgumentException("HTML language page path could not be determined for language: " + language);
        }
        if (resultHash == null || resultHash.isBlank()) {
            throw new IllegalArgumentException("planned page resultHash is unavailable");
        }
        List<String> resulting = new ArrayList<>(normalized.size() + 1);
        resulting.addAll(normalized);
        resulting.add(language);
        List<String> planned = List.of(
                "Add language page \"" + language + "\" to HTML document model and export " + documentPath,
                "Create HTML language page resource " + pagePath);
        List<String> applied = List.of(
                "Added language page \"" + language + "\" to HTML document model and exported " + documentPath,
                "Created HTML language page resource " + pagePath);
        return new AddPlan(normalized, configured, language, resulting, pagePath, documentPath,
                resultHash, planned, applied);
    }

    /** Predict the project-relative path of a new language page based on {@code Template.htmldoc} and existing pages. */
    public static String predictPagePath(String documentPath, Map<String, String> existingPagePaths, String language) {
        if (documentPath == null || documentPath.isBlank() || language == null || language.isBlank()) {
            return null;
        }
        int slash = documentPath.lastIndexOf('/');
        String folder = slash < 0 ? "" : documentPath.substring(0, slash);
        String prefix = folder.isEmpty() ? "" : folder + "/";
        if (existingPagePaths != null) {
            for (var entry : existingPagePaths.entrySet()) {
                String existingLang = entry.getKey();
                String existingPath = entry.getValue();
                if (existingLang != null && !existingLang.isBlank() && existingPath != null && !existingPath.isBlank()) {
                    // Case 1: per-language subfolder, e.g. <dir>/<lang>/Template.html or <dir>/Template/<lang>/Template.html
                    String nestedSegment = "/" + existingLang + "/";
                    int nestedIndex = existingPath.lastIndexOf(nestedSegment);
                    if (nestedIndex >= 0) {
                        return existingPath.substring(0, nestedIndex + 1) + language
                                + existingPath.substring(nestedIndex + nestedSegment.length() - 1);
                    }
                    if (existingPath.startsWith(existingLang + "/")) {
                        return language + existingPath.substring(existingLang.length());
                    }
                    // Case 2: file named <lang>.html in the same folder or in a shared subfolder (e.g. Template/ru.html)
                    String langFile = existingLang + ".html";
                    if (existingPath.equals(langFile)) {
                        return language + ".html";
                    }
                    if (existingPath.endsWith("/" + langFile)) {
                        return existingPath.substring(0, existingPath.length() - langFile.length()) + language + ".html";
                    }
                }
            }
        }
        return prefix + language + ".html";
    }

    private static List<String> normalizeExisting(List<String> availableLanguages) {
        List<String> normalized = new ArrayList<>(availableLanguages.size());
        for (String existing : availableLanguages) {
            if (existing == null || existing.isBlank()
                    || normalized.stream().anyMatch(seen -> seen.equalsIgnoreCase(existing))) {
                throw new IllegalArgumentException("template has an empty or duplicate locale");
            }
            normalized.add(existing);
        }
        return normalized;
    }
}
