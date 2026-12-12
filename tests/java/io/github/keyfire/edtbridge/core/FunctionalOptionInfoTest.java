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

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Arrays;
import java.util.List;

import org.junit.jupiter.api.Test;

class FunctionalOptionInfoTest {

    @Test
    void normalizesTextAndParametersInRecordConstructor() {
        FunctionalOptionInfo info = new FunctionalOptionInfo(
                "  UseCurrency  ",
                "   ",
                Arrays.asList("Warehouse", " ", null, "organization", "Warehouse"));
        assertEquals("UseCurrency", info.name());
        assertNull(info.location());
        assertEquals(List.of("organization", "Warehouse"), info.parameters());
    }

    @Test
    void deduplicatesMergesAndSortsDeterministically() {
        List<FunctionalOptionInfo> normalized = FunctionalOptionInfo.normalize(Arrays.asList(
                null,
                new FunctionalOptionInfo("   ", "Constant.Ignored", List.of()),
                new FunctionalOptionInfo("UseWarehouses", "Constant.UseWarehouses", List.of()),
                new FunctionalOptionInfo("useDiscounts", null, List.of("Organization")),
                new FunctionalOptionInfo("useDiscounts", "Catalog.Organizations.Attribute.UseDiscounts",
                        List.of("Segment", "Organization")),
                new FunctionalOptionInfo("UseCurrency", "Constant.UseCurrency", List.of())));

        assertEquals(3, normalized.size());
        assertEquals("UseCurrency", normalized.get(0).name());
        assertEquals("Constant.UseCurrency", normalized.get(0).location());
        assertTrue(normalized.get(0).parameters().isEmpty());

        assertEquals("useDiscounts", normalized.get(1).name());
        assertEquals("Catalog.Organizations.Attribute.UseDiscounts", normalized.get(1).location());
        assertEquals(List.of("Organization", "Segment"), normalized.get(1).parameters());

        assertEquals("UseWarehouses", normalized.get(2).name());
        assertEquals("Constant.UseWarehouses", normalized.get(2).location());
    }

    @Test
    void returnsEmptyListForNullOrEmptyInput() {
        assertTrue(FunctionalOptionInfo.normalize(null).isEmpty());
        assertTrue(FunctionalOptionInfo.normalize(List.of()).isEmpty());
        assertTrue(FunctionalOptionInfo.normalize(List.of(new FunctionalOptionInfo("", null, null))).isEmpty());
    }
}
