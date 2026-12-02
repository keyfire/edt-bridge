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
package io.github.keyfire.edtbridge.mcp;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

import com.google.gson.JsonObject;

import org.junit.jupiter.api.Test;

import io.github.keyfire.edtbridge.edt.ProjectGateway;

class McpServiceReadinessTest {

    @Test
    void statusDetailReportsServicesReadyFalseWithoutCallingProjectReaderDuringColdStart() {
        AtomicBoolean readerCalled = new AtomicBoolean();
        JsonObject detail = McpServer.getInstance().readStatusDetail(
                () -> false,
                () -> {
                    readerCalled.set(true);
                    return List.of();
                },
                Map::of);

        assertFalse(detail.get("servicesReady").getAsBoolean());
        assertFalse(readerCalled.get(), "cold-start /status must not block in project listing");
        assertEquals(0, detail.getAsJsonArray("projects").size());
        assertTrue(detail.get("modelStatusHint").getAsString().contains("IBmModelManager"));
    }

    @Test
    void statusDetailReportsServicesReadyTrueAndProjectsOnceRegistered() {
        ProjectGateway.ProjInfo info = new ProjectGateway.ProjInfo();
        info.name = "Demo";
        info.open = true;
        info.dtProject = true;
        info.modelReady = true;

        JsonObject detail = McpServer.getInstance().readStatusDetail(
                () -> true,
                () -> List.of(info),
                Map::of);

        assertTrue(detail.get("servicesReady").getAsBoolean());
        assertEquals(1, detail.getAsJsonArray("projects").size());
        assertEquals("Demo", detail.getAsJsonArray("projects").get(0).getAsJsonObject().get("name").getAsString());
        assertFalse(detail.has("modelStatusHint"));
    }

    @Test
    void toolServiceGateWaitsBrieflyUntilServiceRegisters() {
        AtomicInteger attempts = new AtomicInteger();
        JsonObject result = McpServer.awaitServicesForTool(
                "edt_projects",
                () -> {
                    if (attempts.incrementAndGet() < 3) {
                        throw new IllegalStateException("IBmModelManager is unavailable or not registered");
                    }
                    return new Object();
                },
                1_000L,
                10L);

        assertNull(result, "gate must pass once IBmModelManager registers within the wait");
        assertEquals(3, attempts.get());
    }

    @Test
    void toolServiceGateReturnsRetryableErrorWhenServiceStaysUnavailable() {
        JsonObject result = McpServer.awaitServicesForTool(
                "edt_import_project",
                () -> {
                    throw new IllegalStateException("IBmModelManager is unavailable or not registered");
                },
                30L,
                10L);

        assertNotNull(result);
        assertTrue(result.get("isError").getAsBoolean());
        String text = result.getAsJsonArray("content").get(0).getAsJsonObject().get("text").getAsString();
        assertTrue(text.contains("edt_import_project"), text);
        assertTrue(text.contains("IBmModelManager"), text);
        assertTrue(text.contains("servicesReady=true"), text);
        assertTrue(text.contains("retry"), text);
    }
}
