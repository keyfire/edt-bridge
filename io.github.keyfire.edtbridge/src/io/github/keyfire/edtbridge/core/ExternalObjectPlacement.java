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

import java.util.Collection;

/**
 * Checks for adding an external data processor or report to an external objects project that
 * already exists. The project fixes the base configuration and the built-in language variant of
 * every object in it, so a call may repeat them but not ask for others.
 */
public final class ExternalObjectPlacement {

    private ExternalObjectPlacement() {
    }

    /**
     * {@code null} when the requested base configuration project fits the project, otherwise why not.
     * An empty request fits any project.
     */
    public static String baseProjectConflict(String project, String requested, String actual) {
        if (requested == null || requested.isBlank() || requested.trim().equals(actual)) {
            return null;
        }
        return "the external objects project " + project + " is "
                + (actual == null ? "standalone" : "bound to the base configuration project " + actual)
                + ", and baseProjectName applies to a new project only - omit it";
    }

    /**
     * {@code null} when the requested built-in language variant is the project's own, otherwise why
     * not. An empty request fits any project, and any request fits a project whose variant is unknown.
     */
    public static String scriptVariantConflict(String project, String requested, String actual) {
        if (requested == null || requested.isBlank() || actual == null || requested.equalsIgnoreCase(actual)) {
            return null;
        }
        return "the external objects project " + project + " uses the " + actual
                + " script variant, and scriptVariant applies to a new project only - omit it";
    }

    /**
     * The object of the project that already holds the name, as {@code Type.Name}, or {@code null}.
     * Names compare as the platform compares them, ignoring case. The check covers both kinds, so one
     * name stays one object of the project.
     */
    public static String holderOf(String name, Collection<String> existing) {
        if (name == null || existing == null) {
            return null;
        }
        for (String fqn : existing) {
            int dot = fqn == null ? -1 : fqn.indexOf('.');
            if (dot > 0 && fqn.substring(dot + 1).equalsIgnoreCase(name)) {
                return fqn;
            }
        }
        return null;
    }
}
