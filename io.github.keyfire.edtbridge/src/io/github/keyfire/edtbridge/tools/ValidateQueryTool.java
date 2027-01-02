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

import io.github.keyfire.edtbridge.core.QueryLiterals;
import io.github.keyfire.edtbridge.core.QueryPresentationNesting;
import io.github.keyfire.edtbridge.core.TempTableFlow;
import io.github.keyfire.edtbridge.core.TempTableIndexing;
import io.github.keyfire.edtbridge.edt.BslGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

import java.util.List;

/**
 * MCP tool: edt_validate_query - validate a 1C query (QL) against the live project metadata using
 * EDT's own QL validator (syntax + semantics). Uniquely live: static parsing cannot resolve tables,
 * fields and types against the project's metadata model.
 *
 * <p>Two ways to name the query. Either pass the text itself, or address a MODULE (modulePath or
 * fqn, optionally narrowed to one method): the bridge then pulls the |-framed query literals out of
 * the live module and validates each of them. The second way exists because copying a long literal
 * out of a module and back doubles the context and lets the checked text drift from the stored one.
 *
 * <p>One thing EDT's validator does not look at is the batch itself: a query reading a temporary
 * table that no earlier query of the batch puts is valid to it and fails only when the platform
 * runs it. {@link TempTableFlow} closes that gap. With queryText the caller hands over the whole
 * batch, so such a read is an ERROR and the batch is not valid. A literal pulled out of a module
 * is a different matter: modules routinely pass temporary tables between query objects through a
 * shared temporary table manager, or assemble one batch from several literals, so there the same
 * read is reported as INFO with the verdict left to the caller.
 */
public final class ValidateQueryTool implements McpTool {

    private final BslGateway gateway = new BslGateway();

    public String name() {
        return "edt_validate_query";
    }

    public JsonObject descriptor() {
        JsonObject pn = new JsonObject();
        pn.addProperty("type", "string");
        pn.addProperty("description", "EDT project name – supplies the metadata scope for the query");

        JsonObject q = new JsonObject();
        q.addProperty("type", "string");
        q.addProperty("description",
                "1C query text (language of 1C:Enterprise queries), e.g. ВЫБРАТЬ Ссылка ИЗ Справочник.Контрагенты. "
                + "Omit it to validate the query literals of a module instead (modulePath/fqn)");

        JsonObject mp = new JsonObject();
        mp.addProperty("type", "string");
        mp.addProperty("description",
                "workspace-relative .bsl path of the module whose query literals to validate, "
                + "e.g. src/Documents/Заказ/ManagerModule.bsl");

        JsonObject fq = new JsonObject();
        fq.addProperty("type", "string");
        fq.addProperty("description",
                "metadata FQN of the module's owner instead of modulePath, e.g. CommonModule.Обмен "
                + "(with moduleType when the object has several modules)");

        JsonObject mt = new JsonObject();
        mt.addProperty("type", "string");
        mt.addProperty("description",
                "module kind for fqn resolution, e.g. ObjectModule | ManagerModule | Module");

        JsonObject me = new JsonObject();
        me.addProperty("type", "string");
        me.addProperty("description",
                "validate only the query literals inside this procedure/function");

        JsonObject bp = new JsonObject();
        bp.addProperty("type", "string");
        bp.addProperty("description",
                "optional base configuration project name for cross-project query validation: reads the module from "
                + "projectName (e.g. an extension) and validates queries against baseProjectName; when omitted for an "
                + "extension project, queries that fail in extension scope automatically fall back to its base project");

        JsonObject props = new JsonObject();
        props.add("projectName", pn);
        props.add("queryText", q);
        props.add("modulePath", mp);
        props.add("fqn", fq);
        props.add("moduleType", mt);
        props.add("method", me);
        props.add("baseProjectName", bp);

        JsonArray req = new JsonArray();
        req.add("projectName");

        JsonObject schema = new JsonObject();
        schema.addProperty("type", "object");
        schema.add("properties", props);
        schema.add("required", req);

        JsonObject t = new JsonObject();
        t.addProperty("name", name());
        t.addProperty("description",
                "Validate a 1C query against the live project metadata using EDT's own QL validator: "
                + "syntax plus semantics (unknown tables/fields, type errors). Returns issues with "
                + "severity and position. Impossible with static parsing. Takes either the query text, "
                + "or a module address (modulePath/fqn, optionally one method) - then the bridge pulls "
                + "the |-framed query literals out of the live module itself and validates each one. "
                + "The batch is also followed as a whole, which EDT does not do: a query reading a "
                + "temporary table that no earlier query of the batch puts (ПОМЕСТИТЬ/INTO), or that an "
                + "earlier query dropped, is an ERROR for queryText - the text is taken as a self-contained "
                + "batch - and an INFO note for a module literal, where a shared temporary table manager or "
                + "another literal may supply the table.");
        t.addProperty("descriptionRu", "Проверка запроса 1С против живых метаданных проекта валидатором EDT: синтаксис и семантика (несуществующие таблицы/поля, ошибки типов). Возвращает проблемы с уровнем и позицией. Статическим разбором невозможно. Принимает либо текст запроса, либо адрес модуля (modulePath/fqn, при желании один метод) – тогда мост сам достаёт из живого модуля литералы запросов с обрамлением | и проверяет каждый. Пакет проверяется и как целое, чего EDT не делает: чтение временной таблицы, которую ни один предыдущий запрос пакета не создаёт (ПОМЕСТИТЬ/INTO) или которую предыдущий запрос уничтожил, для queryText – ошибка (текст считается самодостаточным пакетом), для литерала модуля – заметка INFO: таблицу там может давать общий менеджер временных таблиц или другой литерал.");
        t.add("inputSchema", schema);
        return t;
    }

    public JsonObject call(JsonObject args) {
        String project = optional(args, "projectName");
        String queryText = optional(args, "queryText");
        String modulePath = optional(args, "modulePath");
        String fqn = optional(args, "fqn");
        String baseProjectName = optional(args, "baseProjectName");
        if (project == null) {
            return McpServer.toolError("projectName is required");
        }
        if (queryText == null && modulePath == null && fqn == null) {
            return McpServer.toolError(
                    "pass queryText, or address a module with modulePath/fqn to validate its query literals");
        }
        try {
            if (queryText != null) {
                ValidatedQuery resolved = validateWithFallback(project, baseProjectName, queryText);
                BslGateway.QueryValidation v = resolved.result;
                if (v.error != null) {
                    return McpServer.toolError("edt_validate_query: " + v.error);
                }
                List<TempTableFlow.Problem> flow = TempTableFlow.check(queryText);
                List<QueryPresentationNesting.Problem> presentationIssues = QueryPresentationNesting.check(queryText);
                List<TempTableIndexing.Problem> indexingWarnings = TempTableIndexing.check(queryText);
                JsonArray issues = issuesOf(v);
                for (TempTableFlow.Problem p : flow) {
                    issues.add(flowIssue(p, "ERROR", p.message));
                }
                for (QueryPresentationNesting.Problem p : presentationIssues) {
                    issues.add(presentationIssue(p));
                }
                for (TempTableIndexing.Problem p : indexingWarnings) {
                    issues.add(indexingIssue(p));
                }
                JsonObject payload = new JsonObject();
                payload.addProperty("valid", v.valid && flow.isEmpty() && presentationIssues.isEmpty());
                payload.addProperty("errorCount", v.errorCount + flow.size() + presentationIssues.size());
                payload.addProperty("warningCount", v.warningCount + indexingWarnings.size());
                payload.addProperty("issueCount", issues.size());
                if (resolved.validatedAgainst != null && !resolved.validatedAgainst.equals(project)) {
                    payload.addProperty("validatedAgainstProject", resolved.validatedAgainst);
                }
                if (resolved.note != null) {
                    payload.addProperty("note", resolved.note);
                }
                String hint = combinedHint(project, v.baseProject, v.issues);
                if (hint != null) {
                    payload.addProperty("hint", hint);
                }
                payload.add("issues", issues);
                return McpServer.textResult(new GsonBuilder().setPrettyPrinting().create().toJson(payload));
            }
            return validateModule(project, baseProjectName, modulePath, fqn,
                    optional(args, "moduleType"), optional(args, "method"));
        } catch (Exception e) {
            return McpServer.toolError("edt_validate_query failed: " + e.getMessage());
        }
    }

    private record ValidatedQuery(BslGateway.QueryValidation result, String validatedAgainst, String note) { }

    private ValidatedQuery validateWithFallback(String project, String explicitBaseProject, String queryText) {
        if (explicitBaseProject != null && !explicitBaseProject.isBlank()) {
            BslGateway.QueryValidation base = gateway.validateQuery(explicitBaseProject, queryText);
            return new ValidatedQuery(base, explicitBaseProject,
                    "validated against baseProjectName \"" + explicitBaseProject + "\"");
        }
        BslGateway.QueryValidation primary = gateway.validateQuery(project, queryText);
        if (primary.error != null || primary.valid || primary.baseProject == null || primary.baseProject.isBlank()) {
            return new ValidatedQuery(primary, project, null);
        }
        BslGateway.QueryValidation base = gateway.validateQuery(primary.baseProject, queryText);
        if (base.error == null && base.errorCount < primary.errorCount) {
            return new ValidatedQuery(base, primary.baseProject,
                    "extension project \"" + project + "\" reported " + primary.errorCount
                            + " scope error(s); auto-validated against base configuration \""
                            + primary.baseProject + "\" (" + base.errorCount + " error(s))");
        }
        return new ValidatedQuery(primary, project, null);
    }

    /** The module mode: pull the query literals out of the live module and validate each. */
    private JsonObject validateModule(String project, String baseProjectName, String modulePath, String fqn,
            String moduleType, String method) {
        BslGateway.ModuleTextResult mt =
                gateway.moduleText(project, fqn, moduleType, null, modulePath, true);
        if (!mt.found || mt.text == null) {
            String detail = mt.message != null ? mt.message : "module not resolved";
            if (!mt.availableModules.isEmpty()) {
                detail += "; modules of the object: " + String.join(", ", mt.availableModules);
            }
            return McpServer.toolError("edt_validate_query: " + detail);
        }
        if (method != null && mt.methods.stream().noneMatch(m -> method.equalsIgnoreCase(m.name))) {
            return McpServer.toolError("edt_validate_query: method not found in module: " + method);
        }
        List<QueryLiterals.Candidate> found = QueryLiterals.extract(mt.text);
        if (method != null) {
            found = found.stream()
                    .filter(c -> c.method != null && method.equalsIgnoreCase(c.method))
                    .toList();
        }
        JsonArray queries = new JsonArray();
        boolean allValid = true;
        int errors = 0;
        int warnings = 0;
        String firstHint = null;
        String validatedAgainst = null;
        for (QueryLiterals.Candidate candidate : found) {
            ValidatedQuery resolved = validateWithFallback(project, baseProjectName, candidate.text);
            BslGateway.QueryValidation v = resolved.result;
            if (v.error != null) {
                return McpServer.toolError("edt_validate_query: " + v.error);
            }
            List<QueryPresentationNesting.Problem> presentationIssues = QueryPresentationNesting.check(candidate.text);
            List<TempTableIndexing.Problem> indexingWarnings = TempTableIndexing.check(candidate.text);
            boolean candidateValid = v.valid && presentationIssues.isEmpty();
            int candidateErrors = v.errorCount + presentationIssues.size();
            int candidateWarnings = v.warningCount + indexingWarnings.size();
            JsonObject one = new JsonObject();
            if (candidate.method != null) {
                one.addProperty("method", candidate.method);
            }
            one.addProperty("line", candidate.line);
            one.addProperty("valid", candidateValid);
            one.addProperty("errorCount", candidateErrors);
            one.addProperty("warningCount", candidateWarnings);
            if (resolved.validatedAgainst != null && !resolved.validatedAgainst.equals(project)) {
                one.addProperty("validatedAgainstProject", resolved.validatedAgainst);
                if (validatedAgainst == null) {
                    validatedAgainst = resolved.validatedAgainst;
                }
            }
            if (resolved.note != null) {
                one.addProperty("note", resolved.note);
            }
            String hint = combinedHint(project, v.baseProject, v.issues);
            if (hint != null) {
                one.addProperty("hint", hint);
                if (firstHint == null) {
                    firstHint = hint;
                }
            }
            JsonArray issues = issuesOf(v);
            for (QueryPresentationNesting.Problem p : presentationIssues) {
                issues.add(presentationIssue(p));
            }
            for (TempTableIndexing.Problem p : indexingWarnings) {
                issues.add(indexingIssue(p));
            }
            // Inside a module the literal is not necessarily the whole batch: the table may come
            // from a shared temporary table manager or from another literal, so this is a note,
            // not a verdict - measured on a large working configuration, every such read was
            // legitimate, and an ERROR here would be noise the caller learns to ignore.
            for (TempTableFlow.Problem p : TempTableFlow.check(candidate.text)) {
                issues.add(flowIssue(p, "INFO", "Query " + p.query + " reads temporary table \""
                        + p.table + "\" that no earlier query of this literal puts - fine when a shared "
                        + "temporary table manager or another literal supplies it, an error otherwise"));
            }
            one.add("issues", issues);
            queries.add(one);
            allValid &= candidateValid;
            errors += candidateErrors;
            warnings += candidateWarnings;
        }
        JsonObject payload = new JsonObject();
        payload.addProperty("modulePath", mt.modulePath);
        if (validatedAgainst != null) {
            payload.addProperty("validatedAgainstProject", validatedAgainst);
        }
        if (method != null) {
            payload.addProperty("method", method);
        }
        payload.addProperty("queryCount", queries.size());
        payload.addProperty("valid", allValid);
        payload.addProperty("errorCount", errors);
        payload.addProperty("warningCount", warnings);
        if (firstHint != null) {
            payload.addProperty("hint", firstHint);
        }
        payload.add("queries", queries);
        if (queries.size() == 0) {
            payload.addProperty("message",
                    "no |-framed query literals found" + (method != null ? " in method " + method : "")
                    + "; a query built by concatenation cannot be validated from the module");
        }
        if (mt.textTruncated) {
            payload.addProperty("textTruncated", true);
            payload.addProperty("truncationNote",
                    "module text was capped, literals beyond the cap were not scanned");
        }
        return McpServer.textResult(new GsonBuilder().setPrettyPrinting().create().toJson(payload));
    }

    /**
     * When a query fails validation in an extension project, explain that extension QL scope only
     * sees own/adopted metadata and controlled properties (such as hierarchical/hierarchyType for
     * ЭтоГруппа/IsFolder and Родитель/Parent) and point to the base configuration project.
     */
    static String extensionScopeHint(String projectName, String baseProject, List<BslGateway.QueryIssue> issues) {
        if (baseProject == null || baseProject.isBlank() || issues == null || issues.isEmpty()) {
            return null;
        }
        boolean hasError = false;
        boolean mentionsHierarchyField = false;
        for (BslGateway.QueryIssue qi : issues) {
            if (!"ERROR".equalsIgnoreCase(qi.severity)) {
                continue;
            }
            hasError = true;
            if (qi.message != null) {
                String lower = qi.message.toLowerCase(java.util.Locale.ROOT);
                if (lower.contains("этогруппа") || lower.contains("isfolder")
                        || lower.contains("родитель") || lower.contains("parent")) {
                    mentionsHierarchyField = true;
                }
            }
        }
        if (!hasError) {
            return null;
        }
        if (mentionsHierarchyField) {
            return "Query was validated against extension project \"" + projectName
                    + "\": adopted catalogs/charts without controlled hierarchical/hierarchyType properties "
                    + "do not expose ЭтоГруппа/IsFolder or Родитель/Parent in the extension scope. "
                    + "Validate queries against base tables with projectName=\"" + baseProject
                    + "\", or enable hierarchical control on the adopted object.";
        }
        return "Query was validated against extension project \"" + projectName
                + "\": only own and adopted metadata/attributes are visible in extension scope. "
                + "For queries referencing base-configuration tables or unadopted fields, validate with "
                + "projectName=\"" + baseProject + "\".";
    }

    /** Combine extension-scope and syntax/semantic hints (e.g. unquoted date period kind keywords). */
    public static String combinedHint(String projectName, String baseProject, List<BslGateway.QueryIssue> issues) {
        String extHint = extensionScopeHint(projectName, baseProject, issues);
        String periodHint = periodTypeHint(issues);
        if (extHint != null && periodHint != null) {
            return periodHint + " " + extHint;
        }
        return periodHint != null ? periodHint : extHint;
    }

    /**
     * When EDT reports {@code Wrong type period} or an equivalent date-function period-kind diagnostic,
     * explain that period kind in 1C QL date functions is an unquoted keyword (ДЕНЬ/DAY, МЕСЯЦ/MONTH, ГОД/YEAR, etc.).
     */
    public static String periodTypeHint(List<BslGateway.QueryIssue> issues) {
        if (issues == null || issues.isEmpty()) {
            return null;
        }
        for (BslGateway.QueryIssue qi : issues) {
            if (qi == null || qi.message == null) {
                continue;
            }
            String lower = qi.message.toLowerCase(java.util.Locale.ROOT);
            if (lower.contains("wrong type period")
                    || lower.contains("wrong period type")
                    || lower.contains("invalid period")
                    || lower.contains("неверный тип периода")
                    || lower.contains("неверный вид периода")
                    || lower.contains("недопустимый тип периода")
                    || lower.contains("недопустимый вид периода")
                    || (lower.contains("period") && (lower.contains("wrong type") || lower.contains("expected")))) {
                return "In 1C query date functions (ДОБАВИТЬКДАТЕ/DATEADD, РАЗНОСТЬДАТ/DATEDIFF, "
                        + "НАЧАЛОПЕРИОДА/BEGINOFPERIOD, КОНЕЦПЕРИОДА/ENDOFPERIOD), specify the period kind "
                        + "as an unquoted keyword (not a string literal): СЕКУНДА/SECOND, МИНУТА/MINUTE, "
                        + "ЧАС/HOUR, ДЕНЬ/DAY, НЕДЕЛЯ/WEEK, МЕСЯЦ/MONTH, КВАРТАЛ/QUARTER, ГОД/YEAR, "
                        + "ДЕКАДА/TENDAYS, ПОЛУГОДИЕ/HALFYEAR.";
            }
        }
        return null;
    }

    /** A temporary-table finding in the shape of the validator's own issues. */
    private static JsonObject flowIssue(TempTableFlow.Problem p, String severity, String message) {
        JsonObject o = new JsonObject();
        o.addProperty("severity", severity);
        o.addProperty("message", message);
        o.addProperty("code", p.code);
        o.addProperty("line", p.line);
        o.addProperty("column", p.column);
        o.addProperty("offset", p.offset);
        o.addProperty("length", p.length);
        return o;
    }

    private static JsonObject presentationIssue(QueryPresentationNesting.Problem p) {
        JsonObject o = new JsonObject();
        o.addProperty("severity", "ERROR");
        o.addProperty("message", p.message);
        o.addProperty("code", p.code);
        o.addProperty("line", p.line);
        o.addProperty("column", p.column);
        o.addProperty("offset", p.offset);
        o.addProperty("length", p.length);
        return o;
    }

    private static JsonObject indexingIssue(TempTableIndexing.Problem p) {
        JsonObject o = new JsonObject();
        o.addProperty("severity", "WARNING");
        o.addProperty("message", p.message);
        o.addProperty("code", p.code);
        o.addProperty("line", p.line);
        o.addProperty("column", p.column);
        o.addProperty("offset", p.offset);
        o.addProperty("length", p.length);
        return o;
    }

    private static JsonArray issuesOf(BslGateway.QueryValidation v) {
        JsonArray arr = new JsonArray();
        for (BslGateway.QueryIssue qi : v.issues) {
            JsonObject o = new JsonObject();
            o.addProperty("severity", qi.severity);
            o.addProperty("message", qi.message);
            if (qi.code != null) {
                o.addProperty("code", qi.code);
            }
            if (qi.line != null) {
                o.addProperty("line", qi.line);
            }
            if (qi.column != null) {
                o.addProperty("column", qi.column);
            }
            if (qi.offset != null) {
                o.addProperty("offset", qi.offset);
            }
            if (qi.length != null) {
                o.addProperty("length", qi.length);
            }
            arr.add(o);
        }
        return arr;
    }

    private static String optional(JsonObject args, String name) {
        if (!args.has(name) || args.get(name).isJsonNull()) {
            return null;
        }
        String value = args.get(name).getAsString();
        return value.isBlank() ? null : value;
    }
}
