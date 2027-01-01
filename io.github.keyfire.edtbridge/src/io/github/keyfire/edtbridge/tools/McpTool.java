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
package io.github.keyfire.edtbridge.tools;

import com.google.gson.JsonObject;
import io.github.keyfire.edtbridge.core.ToolSets;

/**
 * Common contract implemented by every MCP tool registered in {@code McpServer}.
 *
 * <p>Having one polymorphic interface removes manual field/dispatch boilerplate from the server
 * and keeps write-tool classification ({@link #isWrite()} / {@link #isWrite(JsonObject)}) out of
 * fragile description-prefix heuristics.
 */
public interface McpTool {

    /** Tool identifier exposed via {@code tools/list} and {@code tools/call}. */
    String name();

    /** JSON-schema descriptor exposed via {@code tools/list} and the offline catalog. */
    JsonObject descriptor();

    /** Execute the tool with normalized arguments. */
    JsonObject call(JsonObject args);

    /**
     * Static write classification: true when this tool mutates workspace, infobase, or external
     * state. Used for write-scope enforcement and dashboard grouping.
     */
    default boolean isWrite() {
        return false;
    }

    /**
     * Per-call write check used for the write-token gate and dual-mode tools (such as
     * {@code edt_form_identifiers}, {@code edt_apply_fix}, {@code edt_applications}) whose
     * read-only invocations do not mutate state.
     */
    default boolean isWrite(JsonObject args) {
        return isWrite();
    }

    /**
     * Toolset-aware invocation hook for tools that annotate advisory hints according to the active
     * {@link ToolSets.Selection}.
     */
    default JsonObject call(JsonObject args, ToolSets.Selection toolset) {
        return call(args);
    }
}
