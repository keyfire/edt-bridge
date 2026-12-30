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

import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Pure parser and formatter for 1C color strings stored in {@code Form.form}:
 * {@code #RRGGBB}, {@code rgb(r, g, b)}, {@code Auto}, {@code StyleColor.<Name>} /
 * {@code StyleItem.<Name>}, {@code WebColor.<Name>} and {@code WindowsColor.<Name>}.
 * An empty string clears the color. Kept free of EDT and Eclipse types for plain-JDK tests.
 */
public final class ColorNames {
    private static final Pattern HEX = Pattern.compile("^#([0-9A-Fa-f]{6})$");
    private static final Pattern RGB = Pattern.compile("^rgb\\(\\s*(\\d{1,3})\\s*,\\s*(\\d{1,3})\\s*,\\s*(\\d{1,3})\\s*\\)$",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern IDENT = Pattern.compile("[\\p{L}_][\\p{L}\\p{N}_]*");

    private ColorNames() { }

    public enum Kind { AUTO, RGB, STYLE, WEB, WINDOWS }

    /** Parsed color specification; {@code null} from {@link #parse} means "clear color". */
    public record Spec(Kind kind, String name, int red, int green, int blue) {
        public String hex() {
            return formatHex(red, green, blue);
        }
    }

    public static String formatHex(int red, int green, int blue) {
        return String.format(Locale.ROOT, "#%02X%02X%02X", red & 0xFF, green & 0xFF, blue & 0xFF);
    }

    public static Spec parse(String raw) {
        String text = raw == null ? "" : raw.strip();
        if (text.isEmpty()) return null;
        if ("auto".equalsIgnoreCase(text) || "авто".equalsIgnoreCase(text)) {
            return new Spec(Kind.AUTO, null, 0, 0, 0);
        }
        Matcher hex = HEX.matcher(text);
        if (hex.matches()) {
            String digits = hex.group(1);
            int r = Integer.parseInt(digits.substring(0, 2), 16);
            int g = Integer.parseInt(digits.substring(2, 4), 16);
            int b = Integer.parseInt(digits.substring(4, 6), 16);
            return new Spec(Kind.RGB, null, r, g, b);
        }
        Matcher rgb = RGB.matcher(text);
        if (rgb.matches()) {
            int r = Integer.parseInt(rgb.group(1));
            int g = Integer.parseInt(rgb.group(2));
            int b = Integer.parseInt(rgb.group(3));
            if (r > 255 || g > 255 || b > 255) {
                throw new IllegalArgumentException("RGB color channels must be between 0 and 255; got: " + raw);
            }
            return new Spec(Kind.RGB, null, r, g, b);
        }
        int dot = text.indexOf('.');
        if (dot > 0) {
            String prefix = text.substring(0, dot).toLowerCase(Locale.ROOT);
            String name = text.substring(dot + 1).strip();
            Kind kind = switch (prefix) {
                case "stylecolor", "stylecolors", "styleitem", "styleitems",
                        "цветстиля", "цветастиля", "элементстиля", "элементыстиля" -> Kind.STYLE;
                case "webcolor", "webcolors", "webцвет", "webцвета" -> Kind.WEB;
                case "windowscolor", "windowscolors", "windowsцвет", "windowsцвета" -> Kind.WINDOWS;
                default -> null;
            };
            if (kind != null && !name.isEmpty() && IDENT.matcher(name).matches()) {
                return new Spec(kind, name, 0, 0, 0);
            }
        }
        throw new IllegalArgumentException(
                "color must be #RRGGBB, rgb(r, g, b), Auto, StyleColor.<Name>, StyleColors.<Name>, StyleItem.<Name>, "
                        + "WebColor.<Name> or WindowsColor.<Name>; an empty string clears it; got: " + raw);
    }
}
