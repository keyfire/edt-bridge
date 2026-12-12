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
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeSet;

/**
 * Compact descriptor of a FunctionalOption controlling a metadata object or child member.
 * Optional fields ({@code location} and {@code parameters}) are omitted in JSON when absent.
 */
public record FunctionalOptionInfo(String name, String location, List<String> parameters) {

    private static final Comparator<String> STRING_ORDER = Comparator
            .comparing((String s) -> s.toLowerCase(Locale.ROOT))
            .thenComparing(Comparator.naturalOrder());

    private static final Comparator<FunctionalOptionInfo> NAME_ORDER = Comparator
            .comparing(FunctionalOptionInfo::name, STRING_ORDER);

    public FunctionalOptionInfo {
        name = normalizeText(name);
        location = normalizeText(location);
        parameters = normalizeParameters(parameters);
    }

    /** Deduplicate by option name, merge optional fields, and sort deterministically. */
    public static List<FunctionalOptionInfo> normalize(Collection<FunctionalOptionInfo> raw) {
        if (raw == null || raw.isEmpty()) {
            return List.of();
        }
        Map<String, FunctionalOptionInfo> byName = new LinkedHashMap<>();
        for (FunctionalOptionInfo item : raw) {
            if (item == null || item.name() == null) {
                continue;
            }
            byName.merge(item.name(), item, FunctionalOptionInfo::merge);
        }
        if (byName.isEmpty()) {
            return List.of();
        }
        List<FunctionalOptionInfo> out = new ArrayList<>(byName.values());
        out.sort(NAME_ORDER);
        return List.copyOf(out);
    }

    private static FunctionalOptionInfo merge(FunctionalOptionInfo left, FunctionalOptionInfo right) {
        String location = left.location() != null ? left.location() : right.location();
        List<String> combined = new ArrayList<>(left.parameters().size() + right.parameters().size());
        combined.addAll(left.parameters());
        combined.addAll(right.parameters());
        return new FunctionalOptionInfo(left.name(), location, combined);
    }

    private static List<String> normalizeParameters(Collection<String> raw) {
        if (raw == null || raw.isEmpty()) {
            return List.of();
        }
        TreeSet<String> sorted = new TreeSet<>(STRING_ORDER);
        for (String param : raw) {
            String normalized = normalizeText(param);
            if (normalized != null) {
                sorted.add(normalized);
            }
        }
        return sorted.isEmpty() ? List.of() : List.copyOf(sorted);
    }

    private static String normalizeText(String raw) {
        if (raw == null) {
            return null;
        }
        String trimmed = raw.trim();
        return trimmed.isEmpty() ? null : trimmed;
    }
}
