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

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class HtmlTemplatePagePlanTest {
    private static final String PAGE = "src/CommonTemplates/Notice/en.html";
    private static final String DOC = "src/CommonTemplates/Notice/Template.htmldoc";

    @Test
    void buildsPlanForRemovingOneOfMultipleLanguages() {
        var plan = HtmlTemplatePagePlan.plan(List.of("ru", "en"), "en", PAGE, DOC);
        assertEquals(List.of("ru", "en"), plan.availableLanguages());
        assertEquals("en", plan.language());
        assertEquals(List.of("ru"), plan.remainingLanguages());
        assertEquals(PAGE, plan.pagePath());
        assertEquals(DOC, plan.documentPath());
        assertEquals(2, plan.plannedChanges().size());
        assertTrue(plan.plannedChanges().get(0).contains(DOC));
        assertTrue(plan.plannedChanges().get(1).contains(PAGE));
        assertTrue(plan.appliedChanges().get(0).contains("Removed"));
        assertTrue(plan.appliedChanges().get(1).contains("Deleted"));
    }

    @Test
    void refusesRemovingLastRemainingLanguagePage() {
        var failure = assertThrows(IllegalArgumentException.class,
                () -> HtmlTemplatePagePlan.plan(List.of("ru"), "ru", "src/CommonTemplates/Notice/ru.html", DOC));
        assertTrue(failure.getMessage().contains("last remaining language page"), failure.getMessage());
        assertTrue(failure.getMessage().contains("ru"), failure.getMessage());
    }

    @Test
    void refusesMissingLanguageAndCaseMismatchWithAvailableLanguagesHint() {
        var missing = assertThrows(IllegalArgumentException.class,
                () -> HtmlTemplatePagePlan.plan(List.of("ru", "en"), "de", PAGE, DOC));
        assertTrue(missing.getMessage().contains("language not found: de"), missing.getMessage());
        assertTrue(missing.getMessage().contains("[ru, en]"), missing.getMessage());

        var wrongCase = assertThrows(IllegalArgumentException.class,
                () -> HtmlTemplatePagePlan.plan(List.of("ru", "en"), "EN", PAGE, DOC));
        assertTrue(wrongCase.getMessage().contains("language not found: EN"), wrongCase.getMessage());
    }

    @Test
    void refusesBlankWhitespaceAndDuplicateLocales() {
        assertThrows(IllegalArgumentException.class,
                () -> HtmlTemplatePagePlan.plan(List.of("ru", "en"), "", PAGE, DOC));
        assertThrows(IllegalArgumentException.class,
                () -> HtmlTemplatePagePlan.plan(List.of("ru", "en"), " en ", PAGE, DOC));
        assertThrows(IllegalArgumentException.class,
                () -> HtmlTemplatePagePlan.plan(List.of("ru", "RU"), "ru", PAGE, DOC));
        assertThrows(IllegalArgumentException.class,
                () -> HtmlTemplatePagePlan.plan(List.of("ru", "en"), "en", PAGE, ""));
    }

    @Test
    void verifiesOptionalExpectedHashCaseInsensitively() {
        var base = HtmlTemplatePagePlan.plan(List.of("ru", "en"), "en", PAGE, DOC);
        String hash = ExactTextReplacement.hash("<p>Hello</p>");

        var withoutExpected = HtmlTemplatePagePlan.withVerifiedHash(base, hash, null);
        assertEquals(hash, withoutExpected.sourceHash());

        var withUpperExpected = HtmlTemplatePagePlan.withVerifiedHash(base, hash, " " + hash.toUpperCase() + " ");
        assertEquals(hash, withUpperExpected.sourceHash());

        var mismatch = assertThrows(IllegalArgumentException.class,
                () -> HtmlTemplatePagePlan.withVerifiedHash(base, hash, ExactTextReplacement.hash("<p>Other</p>")));
        assertTrue(mismatch.getMessage().contains("expectedHash"), mismatch.getMessage());
    }

    @Test
    void buildsAddPlanAndPredictsPagePaths() {
        String hash = ExactTextReplacement.hash("<p>Hello</p>");
        String flatPath = HtmlTemplatePagePlan.predictPagePath(DOC,
                Map.of("ru", "src/CommonTemplates/Notice/ru.html"), "en");
        assertEquals(PAGE, flatPath);

        String nestedPath = HtmlTemplatePagePlan.predictPagePath(DOC,
                Map.of("ru", "src/CommonTemplates/Notice/ru/Template.html"), "en");
        assertEquals("src/CommonTemplates/Notice/en/Template.html", nestedPath);

        String sharedSubfolderPath = HtmlTemplatePagePlan.predictPagePath(DOC,
                Map.of("ru", "src/CommonTemplates/Notice/Template/ru.html"), "en");
        assertEquals("src/CommonTemplates/Notice/Template/en.html", sharedSubfolderPath);

        var plan = HtmlTemplatePagePlan.planAdd(List.of("ru"), List.of("ru", "en"), "en", flatPath, DOC, hash);
        assertEquals(List.of("ru"), plan.availableLanguages());
        assertEquals(List.of("ru", "en"), plan.projectLanguages());
        assertEquals("en", plan.language());
        assertEquals(List.of("ru", "en"), plan.resultingLanguages());
        assertEquals(hash, plan.resultHash());
        assertEquals(2, plan.plannedChanges().size());
        assertTrue(plan.plannedChanges().get(0).contains(DOC));
        assertTrue(plan.plannedChanges().get(1).contains(PAGE));
        assertTrue(plan.appliedChanges().get(0).contains("Added"));
        assertTrue(plan.appliedChanges().get(1).contains("Created"));
    }

    @Test
    void refusesDuplicateUnconfiguredAndInvalidLanguagesOnAdd() {
        String hash = ExactTextReplacement.hash("");

        var duplicate = assertThrows(IllegalArgumentException.class,
                () -> HtmlTemplatePagePlan.planAdd(List.of("ru", "en"), List.of("ru", "en"), "en", PAGE, DOC, hash));
        assertTrue(duplicate.getMessage().contains("already exists"), duplicate.getMessage());
        assertTrue(duplicate.getMessage().contains("edt_replace_html_template"), duplicate.getMessage());

        var duplicateCase = assertThrows(IllegalArgumentException.class,
                () -> HtmlTemplatePagePlan.planAdd(List.of("ru", "en"), List.of("ru", "en", "EN"), "EN", PAGE, DOC, hash));
        assertTrue(duplicateCase.getMessage().contains("already exists"), duplicateCase.getMessage());

        var unconfigured = assertThrows(IllegalArgumentException.class,
                () -> HtmlTemplatePagePlan.planAdd(List.of("ru"), List.of("ru", "en"), "de",
                        "src/CommonTemplates/Notice/de.html", DOC, hash));
        assertTrue(unconfigured.getMessage().contains("not configured in the project"), unconfigured.getMessage());
        assertTrue(unconfigured.getMessage().contains("[ru, en]"), unconfigured.getMessage());

        for (String invalid : List.of("", " ", " en ", "../en", "en/ru", "123", "рус")) {
            assertThrows(IllegalArgumentException.class,
                    () -> HtmlTemplatePagePlan.planAdd(List.of("ru"), List.of("ru", "en"), invalid, PAGE, DOC, hash),
                    "invalid language: " + invalid);
        }
    }
}
