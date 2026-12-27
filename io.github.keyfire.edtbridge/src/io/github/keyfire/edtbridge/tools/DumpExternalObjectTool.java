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

import io.github.keyfire.edtbridge.edt.MetadataWriteGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

/**
 * MCP tool: edt_dump_external_object - WRITE (Phase 2). Compiles an external data processor /
 * report of a project into a binary .epf/.erf via EDT's own IExternalObjectDumper. Requires a
 * locally installed 1C platform matching the project version. Dry-run by default; token-gated.
 */
public final class DumpExternalObjectTool {

    private final MetadataWriteGateway gateway = new MetadataWriteGateway();

    public String name() {
        return "edt_dump_external_object";
    }

    public boolean isWrite() {
        return true;
    }

    public JsonObject descriptor() {
        JsonObject props = new JsonObject();
        props.add("projectName", strProp("External object project name in the workspace"));
        props.add("objectName", strProp("The external data processor / report name inside the "
                + "project (usually equals the project name)"));
        props.add("kind", strProp("processor (default) or report"));
        props.add("targetPath", strProp("Absolute path of the .epf/.erf file to write"));
        props.add("logPath", strProp("Where to write the platform build log. Optional - defaults to "
                + "<targetPath>.log, next to the artefact. Only the on-disk build route produces a log; "
                + "read it when a build fails, that is where the platform reports why."));
        props.add("route", strProp("Which builder to use: auto (default) = EDT's own dumper, falling "
                + "back to the platform found on disk when EDT refuses; edt = EDT's dumper only; "
                + "disk = the on-disk platform only. The fallback matters for an object bound to a "
                + "base configuration: EDT's route then wants a developed application of an infobase, "
                + "which the project does not have, while the disk route builds the file anyway. The "
                + "disk route builds in a copy of the file infobase named by infobase or "
                + "EDT_BRIDGE_DUMP_INFOBASE, otherwise in an empty one, where types of the base "
                + "configuration (catalog or enumeration references) fail the import with an XDTO "
                + "exception."));
        props.add("infobase", strProp("File infobase that carries the base configuration, for the build "
                + "to run in a copy of: its name or uuid in edt_infobases, or its absolute path (the "
                + "directory, its 1Cv8.1CD, or File=\"<directory>\";). Types of the base configuration "
                + "then resolve; the infobase itself is neither opened nor changed. It takes the build to "
                + "the on-disk platform: with route auto the build goes straight there, route edt is "
                + "refused. Optional - defaults to EDT_BRIDGE_DUMP_INFOBASE, otherwise an empty infobase."));
        props.add("apply", boolProp("false (default) = dry-run: resolve the object and validate that "
                + "dump generation is available (local 1C platform). true = write the file."));

        JsonArray req = new JsonArray();
        req.add("projectName");
        req.add("objectName");
        req.add("targetPath");

        JsonObject schema = new JsonObject();
        schema.addProperty("type", "object");
        schema.add("properties", props);
        schema.add("required", req);

        JsonObject t = new JsonObject();
        t.addProperty("name", name());
        t.addProperty("description",
                "WRITE (Phase 2): compile an external data processor/report into a binary .epf/.erf "
                + "file via EDT's own IExternalObjectDumper (needs a locally installed 1C platform "
                + "matching the project version). When EDT's dumper refuses, the build falls back to "
                + "the platform found on disk (route pins it); a refusal also switches EDT's auto-dump "
                + "generation off for the project, and the tool switches it back. An object with types of "
                + "its base configuration builds on the disk in a copy of a file infobase that carries "
                + "that configuration (infobase). Dry-run by default: resolves the object and validates "
                + "dump availability; apply=true writes the file. Token-gated.");
        t.addProperty("descriptionRu",
                "ЗАПИСЬ (Phase 2): скомпилировать внешнюю обработку/отчёт в бинарный файл .epf/.erf "
                + "через штатный IExternalObjectDumper (нужна установленная платформа 1С, совместимая с "
                + "версией проекта). Когда штатный маршрут отказывает, сборка уходит на платформу, "
                + "найденную на диске (route задаёт маршрут явно); отказ вдобавок выключает у проекта "
                + "автогенерацию выгрузок, и инструмент включает её обратно. Объект с типами базовой "
                + "конфигурации собирается на диске в копии файловой базы с этой конфигурацией "
                + "(infobase). По умолчанию dry-run: находит объект и проверяет доступность выгрузки; "
                + "apply=true пишет файл. Требует токен.");
        t.add("inputSchema", schema);
        return t;
    }

    public JsonObject call(JsonObject args) {
        String projectName = getStr(args, "projectName");
        String objectName = getStr(args, "objectName");
        String targetPath = getStr(args, "targetPath");
        if (projectName == null || objectName == null || targetPath == null) {
            return McpServer.toolError("projectName, objectName and targetPath are required");
        }
        String kind = getStr(args, "kind");
        boolean apply = args.has("apply") && !args.get("apply").isJsonNull() && args.get("apply").getAsBoolean();
        try {
            MetadataWriteGateway.DumpExternalObjectResult res =
                    gateway.dumpExternalObject(projectName, objectName, kind, targetPath,
                            getStr(args, "logPath"), getStr(args, "route"), getStr(args, "infobase"), apply);
            JsonObject o = answer(res);
            return McpServer.textResult(new GsonBuilder().setPrettyPrinting().create().toJson(o));
        } catch (Exception e) {
            return McpServer.toolError("edt_dump_external_object failed: " + e.getMessage());
        }
    }

    /**
     * The answer of one call. A build that succeeded names the route it took and leaves out what EDT's own
     * dumper said before the disk route took over: that refusal is only news when the build failed.
     */
    static JsonObject answer(MetadataWriteGateway.DumpExternalObjectResult res) {
        JsonObject o = new JsonObject();
        o.addProperty("ok", res.ok);
        o.addProperty("applied", res.applied);
        o.addProperty("project", res.project);
        if (res.fqn != null) {
            o.addProperty("fqn", res.fqn);
        }
        o.addProperty("targetPath", res.targetPath);
        if (res.logPath != null && ((!res.applied && res.ok)
                || java.nio.file.Files.exists(java.nio.file.Path.of(res.logPath)))) {
            o.addProperty("logPath", res.logPath);
        }
        if (res.method != null) {
            o.addProperty("method", res.method);
        }
        if (res.route != null) {
            o.addProperty("route", res.route);
        }
        if (res.infobase != null) {
            o.addProperty("infobase", res.infobase);
            o.addProperty("infobaseSource", res.infobaseSource);
        }
        if (res.nativeError != null && !res.ok) {
            o.addProperty("nativeError", res.nativeError);
        }
        if (res.autoDumpRestored) {
            o.addProperty("autoDumpRestored", true);
        }
        if (res.validation != null && !res.validation.isEmpty()) {
            o.addProperty("validation", res.validation);
        }
        if (res.plan != null) {
            o.addProperty("plan", res.plan);
        }
        if (res.message != null) {
            o.addProperty("message", res.message);
        }
        return o;
    }

    private static JsonObject strProp(String desc) {
        JsonObject o = new JsonObject();
        o.addProperty("type", "string");
        o.addProperty("description", desc);
        return o;
    }

    private static JsonObject boolProp(String desc) {
        JsonObject o = new JsonObject();
        o.addProperty("type", "boolean");
        o.addProperty("description", desc);
        return o;
    }

    private static String getStr(JsonObject a, String k) {
        return (a.has(k) && !a.get(k).isJsonNull()) ? a.get(k).getAsString() : null;
    }
}
