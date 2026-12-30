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

import org.junit.jupiter.api.Test;

class ColorNamesTest {
    @Test
    void parsesHexRgbAutoAndNamedColorReferences() {
        assertNull(ColorNames.parse(""));
        assertNull(ColorNames.parse("   "));

        var auto = ColorNames.parse("Auto");
        assertEquals(ColorNames.Kind.AUTO, auto.kind());
        assertEquals(ColorNames.Kind.AUTO, ColorNames.parse("авто").kind());

        var hex = ColorNames.parse("#1a2B3c");
        assertEquals(ColorNames.Kind.RGB, hex.kind());
        assertEquals(0x1A, hex.red());
        assertEquals(0x2B, hex.green());
        assertEquals(0x3C, hex.blue());
        assertEquals("#1A2B3C", hex.hex());

        var rgb = ColorNames.parse("rgb(10, 200, 255)");
        assertEquals(ColorNames.Kind.RGB, rgb.kind());
        assertEquals(10, rgb.red());
        assertEquals(200, rgb.green());
        assertEquals(255, rgb.blue());

        var style = ColorNames.parse("StyleColor.AccentColor");
        assertEquals(ColorNames.Kind.STYLE, style.kind());
        assertEquals("AccentColor", style.name());

        var stylePlural = ColorNames.parse("StyleColors.AccentColor");
        assertEquals(ColorNames.Kind.STYLE, stylePlural.kind());
        assertEquals("AccentColor", stylePlural.name());

        var styleItem = ColorNames.parse("StyleItem.HighlightBackColor");
        assertEquals(ColorNames.Kind.STYLE, styleItem.kind());
        assertEquals("HighlightBackColor", styleItem.name());

        var styleRu = ColorNames.parse("ЦветСтиля.ОсновнойЦвет");
        assertEquals(ColorNames.Kind.STYLE, styleRu.kind());
        assertEquals("ОсновнойЦвет", styleRu.name());

        var styleRuPlural = ColorNames.parse("ЦветаСтиля.ОсновнойЦвет");
        assertEquals(ColorNames.Kind.STYLE, styleRuPlural.kind());
        assertEquals("ОсновнойЦвет", styleRuPlural.name());

        var styleItemRu = ColorNames.parse("ЭлементСтиля.ЦветФонаВыделения");
        assertEquals(ColorNames.Kind.STYLE, styleItemRu.kind());
        assertEquals("ЦветФонаВыделения", styleItemRu.name());

        var web = ColorNames.parse("WebColor.ForestGreen");
        assertEquals(ColorNames.Kind.WEB, web.kind());
        assertEquals("ForestGreen", web.name());

        var win = ColorNames.parse("WindowsColor.ButtonFace");
        assertEquals(ColorNames.Kind.WINDOWS, win.kind());
        assertEquals("ButtonFace", win.name());
    }

    @Test
    void rejectsMalformedColorsAndOutOfRangeChannels() {
        assertThrows(IllegalArgumentException.class, () -> ColorNames.parse("#123"));
        assertThrows(IllegalArgumentException.class, () -> ColorNames.parse("rgb(256, 0, 0)"));
        assertThrows(IllegalArgumentException.class, () -> ColorNames.parse("UnknownColor.Red"));
        assertThrows(IllegalArgumentException.class, () -> ColorNames.parse("StyleColor."));
        assertThrows(IllegalArgumentException.class, () -> ColorNames.parse("red"));
    }
}
