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

import io.github.keyfire.edtbridge.edt.FormGateway;
import io.github.keyfire.edtbridge.mcp.McpServer;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

/**
 * MCP tool: edt_form_structure - the structure of a managed form from the live EDT model: the
 * visual items tree (fields / groups / tables / buttons / decorations) with data bindings, plus
 * the form's attributes, commands, parameters and event handlers. The serialized .form file is a
 * complex EMF model that is painful to read statically; EDT resolves it for us.
 */
public final class FormStructureTool {

    private static final int DEFAULT_LIMIT = 500;

    private final FormGateway gateway = new FormGateway();

    public String name() {
        return "edt_form_structure";
    }

    public JsonObject descriptor() {
        JsonObject props = ToolJson.formMemberProps();
        props.add("fqn", strProp("The old name of formFqn. Still accepted, so calls written before the "
                + "form tools agreed on one name keep working; write formFqn in new ones."));
        props.add("limit", intProp("Max items in the visual tree (default " + DEFAULT_LIMIT + "; <=0 means no cap)"));
        props.add("flat", boolProp("Return the visual items as a flat preorder list with parent and depth fields instead of nested items arrays (keeps JSON depth shallow on large forms)."));
        props.add("maxDepth", intProp("Max visual-tree nesting depth from the root (<=0 means unlimited; 1 = top level only). Containers cut off by maxDepth carry hasChildren: true."));
        props.add("rootItem", strProp("Optional name of a form item to start the visual items subtree from instead of the whole form."));
        props.add("section", strProp("Optional section filter: summary, items, attributes, commands, standardCommands, autoCommandBar, parameters, handlers, conditionalAppearance (comma-separated for multiple). Omit for all sections."));
        props.add("kindFilter", strProp("Optional visual item kind/itemType filter (comma-separated, case-insensitive, e.g. Field,Table,Button). Keeps matching items (and their container path in tree mode)."));
        props.add("compact", boolProp("true = omit verbose item properties, standardCommands and autoCommandBar to keep large form answers small. Default false."));

        props.add("queryLimit", intProp("Maximum queryText characters per dynamic-list attribute (1-100000, default 20000). The response includes queryTextLength and queryTextTruncated."));

        JsonArray req = new JsonArray();
        req.add("projectName");
        req.add("formFqn");

        JsonObject schema = new JsonObject();
        schema.addProperty("type", "object");
        schema.add("properties", props);
        schema.add("required", req);

        JsonObject t = new JsonObject();
        t.addProperty("name", name());
        t.addProperty("description",
                "Structure of a managed form from the live EDT model: the visual items tree "
                + "(fields, groups, tables, buttons, decorations) with their data bindings, plus the "
                + "form's attributes (with value types, the columns of value table and tree attributes, the columns a form adds to an attribute's tables, "
                + "and bounded dynamic-list customQuery/mainTable/queryText/autoSaveUserSettings/useAlways/fields/listSettings), commands, parameters and event handlers "
                + "(form event -> BSL handler, with callType on extension handlers). Items also carry their static visible/enabled/readOnly "
                + "(DESIGN values from .form – runtime BSL e.g. ПриСозданииНаСервере may override them), "
                + "per-item event handlers (e.g. a table column's Selection/Выбор handler), a cellHyperlink "
                + "flag, for input fields the password/choice-button design props (passwordMode / choiceButton / "
                + "choiceButtonPicture – the reveal-eye secret idiom), and for buttons the wired command + "
                + "representation/placement (command -> button). The "
                + "form's declarative conditional appearance (УсловноеОформление: fields + filter + appearance) "
                + "is returned in conditionalAppearance when present. Cleaner than parsing the serialized .form.");
        t.addProperty("descriptionRu",
                "Структура управляемой формы из живой модели EDT: дерево элементов "
                + "(поля, группы, таблицы, кнопки, декорации) с их привязками к данным, а также "
                + "реквизиты формы (с типами значений, колонками таблиц и деревьев значений, колонками, которые форма добавляет к таблицам реквизита, "
                + "и настройками динамических списков customQuery/mainTable/queryText/autoSaveUserSettings/useAlways/fields/listSettings), команды, параметры и обработчики событий "
                + "(событие формы -> процедура BSL, с полем callType у расширяющих обработчиков). У элементов также: обработчики уровня элемента "
                + "(например, обработчик Выбор у колонки таблицы), флаг cellHyperlink, у полей ввода – "
                + "design-свойства пароля/кнопки выбора (passwordMode / choiceButton / choiceButtonPicture – "
                + "идиома \"глазика\" раскрытия секрета) и для кнопок – привязанная команда + "
                + "представление/размещение (команда -> кнопка). Декларативное "
                + "условное оформление (УсловноеОформление: поля + отбор + оформление) – в "
                + "conditionalAppearance, если задано. Чище, чем разбор сериализованного файла .form.");
        t.add("inputSchema", schema);
        return t;
    }

    public JsonObject call(JsonObject args) {
        String project = getStr(args, "projectName");
        String fqn = ToolJson.formFqn(args);
        if (project == null || fqn == null) {
            return McpServer.toolError("projectName and formFqn are required");
        }
        int limit = getInt(args, "limit", DEFAULT_LIMIT);
        boolean flat = getBool(args, "flat", false);
        boolean compact = getBool(args, "compact", false);
        int maxDepth = getInt(args, "maxDepth", 0);
        String rootItem = getStr(args, "rootItem");
        java.util.Set<String> sections = parseCsvSet(args, "section");
        java.util.Set<String> kindFilter = parseCsvSet(args, "kindFilter");
        try {
            int queryLimit = args.has("queryLimit") && !args.get("queryLimit").isJsonNull()
                    ? args.get("queryLimit").getAsBigDecimal().intValueExact() : FormGateway.DEFAULT_QUERY_LIMIT;
            FormGateway.FormDetails d = gateway.getFormStructure(project, fqn, limit, queryLimit, rootItem, maxDepth);
            JsonObject o = new JsonObject();
            o.addProperty("found", d.found);
            o.addProperty("formFqn", d.fqn);
            o.addProperty("fqn", d.fqn);  // the old key, kept while callers move to formFqn
            if (!d.found) {
                o.addProperty("type", d.type);
                o.addProperty("message", d.message);
                return McpServer.textResult(pretty(o));
            }
            o.addProperty("type", d.type);
            o.addProperty("titleRu", d.titleRu);
            o.addProperty("width", d.width);
            o.addProperty("height", d.height);
            o.addProperty("truncated", d.truncated);
            if (rootItem != null && !rootItem.isEmpty()) {
                o.addProperty("rootItem", rootItem);
            }
            if (flat) {
                o.addProperty("flat", true);
            }
            if (compact) {
                o.addProperty("compact", true);
            }
            boolean summaryOnly = sections.size() == 1 && sections.contains("summary");
            if (summaryOnly || sections.contains("summary")) {
                JsonObject summary = new JsonObject();
                summary.addProperty("attributeCount", d.attributes.size());
                summary.addProperty("commandCount", d.commands.size());
                summary.addProperty("parameterCount", d.parameters.size());
                summary.addProperty("handlerCount", d.handlers.size());
                summary.addProperty("itemCount", countNodes(d.items));
                o.add("summary", summary);
            }
            if (!summaryOnly) {
                if (wantSection(sections, "attributes")) {
                    o.add("attributes", attributesJson(d));
                }
                if (wantSection(sections, "commands")) {
                    o.add("commands", commandsJson(d));
                }
                if (!compact && wantSection(sections, "standardcommands") && !d.standardCommands.isEmpty()) {
                    o.add("standardCommands", standardCommandsJson(d));
                }
                if (!compact && wantSection(sections, "autocommandbar") && d.autoCommandBar != null) {
                    o.add("autoCommandBar", nodeTreeJson(d.autoCommandBar, false));
                }
                if (wantSection(sections, "parameters")) {
                    o.add("parameters", parametersJson(d));
                }
                if (wantSection(sections, "handlers")) {
                    o.add("handlers", handlersJson(d));
                }
                if (wantSection(sections, "conditionalappearance") && !d.conditionalAppearance.isEmpty()) {
                    o.add("conditionalAppearance", condAppearanceJson(d));
                }
                if (wantSection(sections, "items")) {
                    java.util.List<FormGateway.FormNode> filtered = kindFilter.isEmpty()
                            ? d.items : filterNodesByKind(d.items, kindFilter, flat);
                    o.add("items", flat ? flatNodesJson(filtered, compact) : nodesJson(filtered, compact));
                }
            }
            return McpServer.textResult(pretty(o));
        } catch (Exception e) {
            return McpServer.toolError("edt_form_structure failed: " + e.getMessage());
        }
    }

    public static JsonArray attributesJson(FormGateway.FormDetails d) {
        JsonArray arr = new JsonArray();
        for (FormGateway.FormAttr a : d.attributes) {
            JsonObject o = new JsonObject();
            o.addProperty("name", a.name);
            if (a.valueType != null) {
                o.addProperty("valueType", a.valueType);
            }
            if (!a.columns.isEmpty()) {
                o.add("columns", columnsJson(a.columns));
            }
            if (!a.additionalColumns.isEmpty()) {
                JsonArray tables = new JsonArray();
                for (FormGateway.FormAttrAdditionalColumns added : a.additionalColumns) {
                    JsonObject table = new JsonObject();
                    if (added.tablePath != null) {
                        table.addProperty("tablePath", added.tablePath);
                    }
                    table.add("columns", columnsJson(added.columns));
                    tables.add(table);
                }
                o.add("additionalColumns", tables);
            }
            if (a.dynamicList != null) {
                o.add("dynamicList", new com.google.gson.Gson().toJsonTree(a.dynamicList));
            }
            if (a.main) {
                o.addProperty("main", true);
            }
            if (a.fillChecking != null) {
                o.addProperty("fillChecking", a.fillChecking);
            }
            if (a.settingsSavedData != null) {
                JsonArray saved = new JsonArray();
                a.settingsSavedData.forEach(saved::add);
                o.add("settingsSavedData", saved);
            }
            arr.add(o);
        }
        return arr;
    }

    private static JsonArray columnsJson(java.util.List<FormGateway.FormAttrColumn> columns) {
        JsonArray arr = new JsonArray();
        for (FormGateway.FormAttrColumn column : columns) {
            JsonObject o = new JsonObject();
            o.addProperty("name", column.name);
            if (column.valueType != null) {
                o.addProperty("valueType", column.valueType);
            }
            if (column.fillChecking != null) {
                o.addProperty("fillChecking", column.fillChecking);
            }
            arr.add(o);
        }
        return arr;
    }

    private JsonArray commandsJson(FormGateway.FormDetails d) {
        JsonArray arr = new JsonArray();
        for (FormGateway.FormCmd c : d.commands) {
            JsonObject o = new JsonObject();
            o.addProperty("name", c.name);
            if (c.title != null) {
                o.addProperty("title", c.title);
            }
            if (c.toolTip != null && !c.toolTip.equals(c.title)) {
                o.addProperty("toolTip", c.toolTip);
            }
            if (c.handler != null) {
                o.addProperty("handler", c.handler);
            }
            if (c.callType != null) {
                o.addProperty("callType", c.callType);
            }
            if (c.handlers != null && c.handlers.size() > 1) {
                JsonArray handlers = new JsonArray();
                for (FormGateway.FormCmdHandler ch : c.handlers) {
                    JsonObject ho = new JsonObject();
                    ho.addProperty("name", ch.name);
                    if (ch.callType != null) {
                        ho.addProperty("callType", ch.callType);
                    }
                    handlers.add(ho);
                }
                o.add("handlers", handlers);
            }
            arr.add(o);
        }
        return arr;
    }

    private JsonArray standardCommandsJson(FormGateway.FormDetails d) {
        JsonArray arr = new JsonArray();
        for (FormGateway.FormStandardCmd c : d.standardCommands) {
            JsonObject o = new JsonObject();
            o.addProperty("name", c.name);
            if (c.title != null && !c.title.isEmpty()) {
                o.addProperty("title", c.title);
            }
            if (c.buttonName != null && !c.buttonName.isEmpty()) {
                o.addProperty("buttonName", c.buttonName);
            }
            if (c.defaultCommand) {
                o.addProperty("defaultCommand", true);
            }
            arr.add(o);
        }
        return arr;
    }

    static JsonArray parametersJson(FormGateway.FormDetails d) {
        JsonArray arr = new JsonArray();
        for (FormGateway.FormParam pm : d.parameters) {
            JsonObject o = new JsonObject();
            o.addProperty("name", pm.name);
            if (pm.valueType != null) {
                o.addProperty("valueType", pm.valueType);
            }
            if (pm.keyParameter) {
                o.addProperty("keyParameter", true);
            }
            if (pm.comment != null && !pm.comment.isBlank()) {
                o.addProperty("comment", pm.comment);
            }
            arr.add(o);
        }
        return arr;
    }

    private JsonArray handlersJson(FormGateway.FormDetails d) {
        return evtArray(d.handlers);
    }

    private static JsonArray evtArray(java.util.List<FormGateway.FormEvt> handlers) {
        JsonArray arr = new JsonArray();
        if (handlers == null) {
            return arr;
        }
        for (FormGateway.FormEvt h : handlers) {
            JsonObject o = new JsonObject();
            o.addProperty("name", h.name);
            if (h.event != null) {
                o.addProperty("event", h.event);
            }
            if (h.callType != null) {
                o.addProperty("callType", h.callType);
            }
            arr.add(o);
        }
        return arr;
    }

    private JsonArray condAppearanceJson(FormGateway.FormDetails d) {
        JsonArray arr = new JsonArray();
        for (FormGateway.CondAppearance c : d.conditionalAppearance) {
            JsonObject o = new JsonObject();
            if (!c.use) {
                o.addProperty("use", false);
            }
            JsonArray fields = new JsonArray();
            for (String f : c.fields) {
                fields.add(f);
            }
            o.add("fields", fields);
            if (!c.filter.isEmpty()) {
                JsonArray filter = new JsonArray();
                for (String f : c.filter) {
                    filter.add(f);
                }
                o.add("filter", filter);
            }
            JsonObject appearance = new JsonObject();
            for (String[] pv : c.appearance) {
                appearance.addProperty(pv[0], pv[1]);
            }
            o.add("appearance", appearance);
            arr.add(o);
        }
        return arr;
    }

    private static JsonObject nodeFieldsJson(FormGateway.FormNode n, boolean compact) {
        JsonObject o = new JsonObject();
        if (!compact) {
            o.addProperty("id", n.id);
        }
        o.addProperty("name", n.name);
        o.addProperty("kind", n.kind);
        if (n.itemType != null) {
            o.addProperty("itemType", n.itemType);
        }
        if (n.dataPath != null) {
            o.addProperty("dataPath", n.dataPath);
        }
        if (n.title != null) {
            o.addProperty("title", n.title);
        }
        if (n.visible != null && (!compact || !n.visible.booleanValue())) {
            o.addProperty("visible", n.visible.booleanValue());
        }
        if (n.enabled != null && (!compact || !n.enabled.booleanValue())) {
            o.addProperty("enabled", n.enabled.booleanValue());
        }
        if (n.readOnly != null && (!compact || n.readOnly.booleanValue())) {
            o.addProperty("readOnly", n.readOnly.booleanValue());
        }
        if (!compact && n.cellHyperlink != null) {
            o.addProperty("cellHyperlink", n.cellHyperlink.booleanValue());
        }
        if (!compact && n.passwordMode != null) {
            o.addProperty("passwordMode", n.passwordMode.booleanValue());
        }
        if (!compact && n.choiceButton != null) {
            o.addProperty("choiceButton", n.choiceButton.booleanValue());
        }
        if (!compact && n.choiceButtonPicture != null) {
            o.addProperty("choiceButtonPicture", n.choiceButtonPicture.booleanValue());
        }
        if (!compact && n.choiceButtonRepresentation != null) {
            o.addProperty("choiceButtonRepresentation", n.choiceButtonRepresentation);
        }
        if (n.command != null) {
            o.addProperty("command", n.command);
        }
        if (!compact && n.representation != null) {
            o.addProperty("representation", n.representation);
        }
        if (!compact && n.placement != null) {
            o.addProperty("placement", n.placement);
        }
        if (!compact && n.properties != null && !n.properties.isEmpty()) {
            o.add("properties", new com.google.gson.Gson().toJsonTree(n.properties));
        }
        if (n.handlers != null && !n.handlers.isEmpty()) {
            o.add("handlers", evtArray(n.handlers));
        }
        if (Boolean.TRUE.equals(n.hasChildren)) {
            o.addProperty("hasChildren", true);
        }
        return o;
    }

    static JsonObject nodeTreeJson(FormGateway.FormNode n) {
        return nodeTreeJson(n, false);
    }

    static JsonObject nodeTreeJson(FormGateway.FormNode n, boolean compact) {
        JsonObject o = nodeFieldsJson(n, compact);
        if (n.children != null && !n.children.isEmpty()) {
            o.add("items", nodesJson(n.children, compact));
        }
        return o;
    }

    static JsonArray nodesJson(java.util.List<FormGateway.FormNode> nodes) {
        return nodesJson(nodes, false);
    }

    static JsonArray nodesJson(java.util.List<FormGateway.FormNode> nodes, boolean compact) {
        JsonArray arr = new JsonArray();
        if (nodes == null) {
            return arr;
        }
        for (FormGateway.FormNode n : nodes) {
            arr.add(nodeTreeJson(n, compact));
        }
        return arr;
    }

    static JsonArray flatNodesJson(java.util.List<FormGateway.FormNode> nodes) {
        return flatNodesJson(nodes, false);
    }

    static JsonArray flatNodesJson(java.util.List<FormGateway.FormNode> nodes, boolean compact) {
        JsonArray arr = new JsonArray();
        appendFlatNodes(arr, nodes, null, 0, compact);
        return arr;
    }

    private static void appendFlatNodes(JsonArray out, java.util.List<FormGateway.FormNode> nodes,
            String parent, int depth, boolean compact) {
        if (nodes == null) {
            return;
        }
        for (FormGateway.FormNode n : nodes) {
            JsonObject o = nodeFieldsJson(n, compact);
            o.addProperty("depth", depth);
            if (parent != null) {
                o.addProperty("parent", parent);
            }
            out.add(o);
            if (n.children != null && !n.children.isEmpty()) {
                appendFlatNodes(out, n.children, n.name, depth + 1, compact);
            }
        }
    }

    private static boolean wantSection(java.util.Set<String> sections, String key) {
        return sections.isEmpty() || sections.contains(key);
    }

    private static int countNodes(java.util.List<FormGateway.FormNode> nodes) {
        if (nodes == null) return 0;
        int total = 0;
        for (FormGateway.FormNode n : nodes) {
            total += 1 + countNodes(n.children);
        }
        return total;
    }

    private static boolean matchesKind(FormGateway.FormNode n, java.util.Set<String> kinds) {
        if (n.kind != null && kinds.contains(n.kind.toLowerCase(java.util.Locale.ROOT))) {
            return true;
        }
        if (n.itemType != null && kinds.contains(n.itemType.toLowerCase(java.util.Locale.ROOT))) {
            return true;
        }
        return false;
    }

    private static java.util.List<FormGateway.FormNode> filterNodesByKind(
            java.util.List<FormGateway.FormNode> nodes, java.util.Set<String> kinds, boolean flat) {
        java.util.List<FormGateway.FormNode> out = new java.util.ArrayList<>();
        if (nodes == null) return out;
        for (FormGateway.FormNode n : nodes) {
            boolean self = matchesKind(n, kinds);
            java.util.List<FormGateway.FormNode> childMatches = filterNodesByKind(n.children, kinds, flat);
            if (flat) {
                if (self) {
                    FormGateway.FormNode copy = shallowCopy(n);
                    copy.children = java.util.List.of();
                    out.add(copy);
                }
                out.addAll(childMatches);
            } else if (self || !childMatches.isEmpty()) {
                FormGateway.FormNode copy = shallowCopy(n);
                copy.children = childMatches;
                out.add(copy);
            }
        }
        return out;
    }

    private static FormGateway.FormNode shallowCopy(FormGateway.FormNode n) {
        FormGateway.FormNode c = new FormGateway.FormNode();
        c.id = n.id;
        c.name = n.name;
        c.kind = n.kind;
        c.itemType = n.itemType;
        c.dataPath = n.dataPath;
        c.title = n.title;
        c.visible = n.visible;
        c.enabled = n.enabled;
        c.readOnly = n.readOnly;
        c.cellHyperlink = n.cellHyperlink;
        c.passwordMode = n.passwordMode;
        c.choiceButton = n.choiceButton;
        c.choiceButtonPicture = n.choiceButtonPicture;
        c.choiceButtonRepresentation = n.choiceButtonRepresentation;
        c.command = n.command;
        c.representation = n.representation;
        c.placement = n.placement;
        c.properties = n.properties;
        c.handlers = n.handlers;
        c.hasChildren = n.hasChildren;
        return c;
    }

    private static java.util.Set<String> parseCsvSet(JsonObject args, String key) {
        java.util.Set<String> out = new java.util.LinkedHashSet<>();
        if (!args.has(key) || args.get(key).isJsonNull()) {
            return out;
        }
        var el = args.get(key);
        if (el.isJsonArray()) {
            for (var item : el.getAsJsonArray()) {
                if (item != null && item.isJsonPrimitive()) {
                    for (String part : item.getAsString().split(",")) {
                        String trimmed = part.trim().toLowerCase(java.util.Locale.ROOT);
                        if (!trimmed.isEmpty()) out.add(trimmed);
                    }
                }
            }
        } else if (el.isJsonPrimitive()) {
            for (String part : el.getAsString().split(",")) {
                String trimmed = part.trim().toLowerCase(java.util.Locale.ROOT);
                if (!trimmed.isEmpty()) out.add(trimmed);
            }
        }
        return out;
    }

    private static String pretty(JsonObject o) {
        return new GsonBuilder().setPrettyPrinting().create().toJson(o);
    }

    private static JsonObject strProp(String desc) {
        JsonObject o = new JsonObject();
        o.addProperty("type", "string");
        o.addProperty("description", desc);
        return o;
    }

    private static JsonObject intProp(String desc) {
        JsonObject o = new JsonObject();
        o.addProperty("type", "integer");
        o.addProperty("description", desc);
        return o;
    }

    private static JsonObject boolProp(String desc) {
        JsonObject o = new JsonObject();
        o.addProperty("type", "boolean");
        o.addProperty("description", desc);
        return o;
    }

    private static boolean getBool(JsonObject a, String k, boolean def) {
        if (a.has(k) && !a.get(k).isJsonNull()) {
            try {
                return a.get(k).getAsBoolean();
            } catch (RuntimeException ignored) {
                // keep default
            }
        }
        return def;
    }

    private static String getStr(JsonObject a, String k) {
        return (a.has(k) && !a.get(k).isJsonNull()) ? a.get(k).getAsString() : null;
    }

    private static int getInt(JsonObject a, String k, int def) {
        if (a.has(k) && !a.get(k).isJsonNull()) {
            try {
                return a.get(k).getAsInt();
            } catch (RuntimeException ignored) {
                // keep default
            }
        }
        return def;
    }
}
