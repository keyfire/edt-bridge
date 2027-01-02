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
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.xml.parsers.DocumentBuilderFactory;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.Node;

/**
 * Changes of the designer XML of a data composition schema, made as text edits: a field of a data
 * set added, retitled, formatted or removed, a schema parameter added, the query of a data set set,
 * an exact fragment replaced. The rest of the file keeps its bytes, so the change reads as the
 * changed lines only. The schema has to be in the designer layout - one tab per level, as EDT and the
 * designer write it - and every change is checked against what the schema already holds.
 */
public final class DcsEdit {
    /** The kinds of change, in the order the descriptor lists them. */
    public static final List<String> ACTIONS = List.of("addField", "addParameter", "addCalculatedField",
            "addTotalField", "setQuery", "replaceFragment", "setField", "removeField", "removeTotalField",
            "addGrouping", "setSelection", "setOrder", "setOutputParameter",
            "addQuickFilter", "setDataParameter");

    /**
     * Minimal valid starter DataCompositionSchema XML in designer 1-tab layout:
     * Local dataSource, DataSetQuery bound to it, and a default settingsVariant with detailed records.
     */
    public static final String STARTER_SCHEMA =
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\r\n"
            + "<DataCompositionSchema xmlns=\"http://v8.1c.ru/8.1/data-composition-system/schema\""
            + " xmlns:dcscom=\"http://v8.1c.ru/8.1/data-composition-system/common\""
            + " xmlns:dcscor=\"http://v8.1c.ru/8.1/data-composition-system/core\""
            + " xmlns:dcsset=\"http://v8.1c.ru/8.1/data-composition-system/settings\""
            + " xmlns:v8=\"http://v8.1c.ru/8.1/data/core\""
            + " xmlns:v8ui=\"http://v8.1c.ru/8.1/data/ui\""
            + " xmlns:xs=\"http://www.w3.org/2001/XMLSchema\""
            + " xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\">\r\n"
            + "\t<dataSource>\r\n"
            + "\t\t<name>ИсточникДанных1</name>\r\n"
            + "\t\t<dataSourceType>Local</dataSourceType>\r\n"
            + "\t</dataSource>\r\n"
            + "\t<dataSet xsi:type=\"DataSetQuery\">\r\n"
            + "\t\t<name>НаборДанных1</name>\r\n"
            + "\t\t<dataSource>ИсточникДанных1</dataSource>\r\n"
            + "\t\t<query>ВЫБРАТЬ\r\n"
            + "\t1 КАК Поле1</query>\r\n"
            + "\t</dataSet>\r\n"
            + "\t<settingsVariant>\r\n"
            + "\t\t<dcsset:name>Основной</dcsset:name>\r\n"
            + "\t\t<dcsset:presentation xsi:type=\"v8:LocalStringType\">\r\n"
            + "\t\t\t<v8:item>\r\n"
            + "\t\t\t\t<v8:lang>ru</v8:lang>\r\n"
            + "\t\t\t\t<v8:content>Основной</v8:content>\r\n"
            + "\t\t\t</v8:item>\r\n"
            + "\t\t</dcsset:presentation>\r\n"
            + "\t\t<dcsset:settings xmlns:style=\"http://v8.1c.ru/8.1/data/ui/style\""
            + " xmlns:sys=\"http://v8.1c.ru/8.1/data/ui/fonts/system\""
            + " xmlns:web=\"http://v8.1c.ru/8.1/data/ui/colors/web\""
            + " xmlns:win=\"http://v8.1c.ru/8.1/data/ui/colors/windows\">\r\n"
            + "\t\t\t<dcsset:selection>\r\n"
            + "\t\t\t\t<dcsset:item xsi:type=\"dcsset:SelectedItemAuto\"/>\r\n"
            + "\t\t\t</dcsset:selection>\r\n"
            + "\t\t\t<dcsset:order>\r\n"
            + "\t\t\t\t<dcsset:item xsi:type=\"dcsset:OrderItemAuto\"/>\r\n"
            + "\t\t\t</dcsset:order>\r\n"
            + "\t\t\t<dcsset:item xsi:type=\"dcsset:StructureItemGroup\">\r\n"
            + "\t\t\t\t<dcsset:order>\r\n"
            + "\t\t\t\t\t<dcsset:item xsi:type=\"dcsset:OrderItemAuto\"/>\r\n"
            + "\t\t\t\t</dcsset:order>\r\n"
            + "\t\t\t\t<dcsset:selection>\r\n"
            + "\t\t\t\t\t<dcsset:item xsi:type=\"dcsset:SelectedItemAuto\"/>\r\n"
            + "\t\t\t\t</dcsset:selection>\r\n"
            + "\t\t\t</dcsset:item>\r\n"
            + "\t\t</dcsset:settings>\r\n"
            + "\t</settingsVariant>\r\n"
            + "</DataCompositionSchema>";

    /** One change. {@code action} is one of {@link #ACTIONS}; the other fields depend on it. */
    public record Operation(String action, String dataSet, String dataPath, String field, String name,
            String titleRu, String type, String query, String fragment, String replacement, String format,
            boolean replaceAll, String expression, String variant, List<String> fields, String parentGroup,
            boolean includeDetails, boolean replaceStructure, String value, String valueType,
            String comparison, Boolean use, String viewMode, String userSettingID,
            Boolean availableAsField, String parameterUse, Integer minWidth, String userSettingAppearance,
            Boolean useRestriction) {
        public Operation(String action, String dataSet, String dataPath, String field, String name,
                String titleRu, String type, String query, String fragment, String replacement, String format,
                boolean replaceAll, String expression, String variant, List<String> fields, String parentGroup,
                boolean includeDetails, boolean replaceStructure, String value, String valueType,
                String comparison, Boolean use, String viewMode, String userSettingID,
                Boolean availableAsField, String parameterUse, Integer minWidth, String userSettingAppearance) {
            this(action, dataSet, dataPath, field, name, titleRu, type, query, fragment, replacement, format,
                    replaceAll, expression, variant, fields, parentGroup, includeDetails, replaceStructure, value,
                    valueType, comparison, use, viewMode, userSettingID, availableAsField, parameterUse, minWidth,
                    userSettingAppearance, null);
        }

        public Operation(String action, String dataSet, String dataPath, String field, String name,
                String titleRu, String type, String query, String fragment, String replacement, String format,
                boolean replaceAll, String expression, String variant, List<String> fields, String parentGroup,
                boolean includeDetails, boolean replaceStructure, String value, String valueType,
                String comparison, Boolean use, String viewMode, String userSettingID) {
            this(action, dataSet, dataPath, field, name, titleRu, type, query, fragment, replacement, format,
                    replaceAll, expression, variant, fields, parentGroup, includeDetails, replaceStructure, value,
                    valueType, comparison, use, viewMode, userSettingID, null, null, null, null, null);
        }

        public Operation(String action, String dataSet, String dataPath, String field, String name,
                String titleRu, String type, String query, String fragment, String replacement, String format,
                boolean replaceAll, String expression, String variant, List<String> fields, String parentGroup,
                boolean includeDetails, boolean replaceStructure, String value, String valueType) {
            this(action, dataSet, dataPath, field, name, titleRu, type, query, fragment, replacement, format,
                    replaceAll, expression, variant, fields, parentGroup, includeDetails, replaceStructure, value,
                    valueType, null, null, null, null, null, null, null, null, null);
        }

        public Operation(String action, String dataSet, String dataPath, String field, String name,
                String titleRu, String type, String query, String fragment, String replacement, String format,
                boolean replaceAll, String expression) {
            this(action, dataSet, dataPath, field, name, titleRu, type, query, fragment, replacement, format,
                    replaceAll, expression, null, null, null, false, false, null, null, null, null, null, null,
                    null, null, null, null, null);
        }

        public Operation(String action, String dataSet, String dataPath, String field, String name,
                String titleRu, String type, String query, String fragment, String replacement, String format,
                boolean replaceAll) {
            this(action, dataSet, dataPath, field, name, titleRu, type, query, fragment, replacement, format,
                    replaceAll, null, null, null, null, false, false, null, null, null, null, null, null,
                    null, null, null, null, null);
        }

        public Operation(String action, String dataSet, String dataPath, String field, String name,
                String titleRu, String type, String query, String fragment, String replacement, String format) {
            this(action, dataSet, dataPath, field, name, titleRu, type, query, fragment, replacement, format,
                    false, null, null, null, null, false, false, null, null, null, null, null, null,
                    null, null, null, null, null);
        }

        public Operation(String action, String dataSet, String dataPath, String field, String name,
                String titleRu, String type) {
            this(action, dataSet, dataPath, field, name, titleRu, type, null, null, null, null,
                    false, null, null, null, null, false, false, null, null, null, null, null, null,
                    null, null, null, null, null);
        }
    }

    public record Result(String text, List<String> plan) { }

    private static final String ROOT = "DataCompositionSchema";
    private static final String SCHEMA_NS = "http://v8.1c.ru/8.1/data-composition-system/schema";
    /** Children of a data set field that follow its appearance, in the order the platform writes them. */
    private static final List<String> AFTER_APPEARANCE = List.of("inputParameters", "orderExpression");
    /** Root children that follow calculatedField in the platform's schema of the format. */
    private static final List<String> AFTER_CALCULATED_FIELD = List.of("totalField", "parameter", "template",
            "groupTemplate", "settingsVariant");
    /** Root children that follow totalField in the platform's schema of the format. */
    private static final List<String> AFTER_TOTAL_FIELD = List.of("parameter", "template", "groupTemplate", "settingsVariant");
    /** Root children that follow parameter in the platform's schema of the format. */
    private static final List<String> AFTER_PARAMETER = List.of("template", "groupTemplate", "settingsVariant");
    private static final Pattern IDENT = Pattern.compile("[\\p{L}_][\\p{L}\\p{Nd}_]*");
    private static final Pattern DATA_PATH = Pattern.compile("[\\p{L}_][\\p{L}\\p{Nd}_]*(\\.[\\p{L}_][\\p{L}\\p{Nd}_]*)*");
    private static final Pattern QUERY_ELEMENT = Pattern.compile(
            "(?s)(<((?:[A-Za-z_][A-Za-z0-9_.-]*:)?query)(?:\\s[^>]*)?>)(.*?)(</\\2>)");
    private static final Pattern CDATA_SECTION = Pattern.compile("(?s)<!\\[CDATA\\[.*?\\]\\]>");
    private static final Pattern RAW_AMPERSAND = Pattern.compile(
            "&(?!amp;|lt;|gt;|quot;|apos;|#[0-9]+;|#x[0-9a-fA-F]+;)");

    private DcsEdit() { }

    /**
     * Escape raw {@code &} characters inside {@code <query>...</query>} elements (for example query
     * parameters such as {@code &Period} or {@code &StartDate}) into {@code &amp;}, while preserving
     * valid XML entity/character references ({@code &amp;}, {@code &lt;}, {@code &gt;}, {@code &quot;},
     * {@code &apos;}, {@code &#...;}) and {@code <![CDATA[...]]>} sections.
     */
    public static String escapeRawAmpersandsInQueries(String xml) {
        if (xml == null || xml.isEmpty() || !xml.contains("&")) {
            return xml;
        }
        Matcher queryMatcher = QUERY_ELEMENT.matcher(xml);
        StringBuilder out = null;
        int cursor = 0;
        while (queryMatcher.find()) {
            String body = queryMatcher.group(3);
            String fixed = escapeRawAmpersandsPreservingCdata(body);
            if (!fixed.equals(body)) {
                if (out == null) {
                    out = new StringBuilder(xml.length() + 32);
                }
                out.append(xml, cursor, queryMatcher.start(3)).append(fixed);
                cursor = queryMatcher.end(3);
            }
        }
        if (out == null) {
            return xml;
        }
        out.append(xml, cursor, xml.length());
        return out.toString();
    }

    private static String escapeRawAmpersandsPreservingCdata(String text) {
        if (text == null || text.isEmpty() || !text.contains("&")) {
            return text;
        }
        Matcher cdata = CDATA_SECTION.matcher(text);
        if (!cdata.find()) {
            return RAW_AMPERSAND.matcher(text).replaceAll("&amp;");
        }
        StringBuilder out = new StringBuilder(text.length() + 16);
        int cursor = 0;
        do {
            String before = text.substring(cursor, cdata.start());
            out.append(RAW_AMPERSAND.matcher(before).replaceAll("&amp;"));
            out.append(text, cdata.start(), cdata.end());
            cursor = cdata.end();
        } while (cdata.find());
        String tail = text.substring(cursor);
        out.append(RAW_AMPERSAND.matcher(tail).replaceAll("&amp;"));
        return out.toString();
    }

    public static Result apply(String text, List<Operation> operations) {
        if (text == null) throw new IllegalArgumentException("the schema text is missing");
        if (operations == null || operations.isEmpty()) throw new IllegalArgumentException("edits must name at least one addition");
        String nl = text.contains("\r\n") ? "\r\n" : "\n";
        List<String> plan = new ArrayList<>();
        String current = escapeRawAmpersandsInQueries(text);
        for (Operation operation : operations) {
            Document document = parse(current);
            String action = operation.action() == null ? "" : operation.action().trim();
            switch (action) {
                case "addField" -> current = addField(current, document, operation, nl, plan);
                case "addParameter" -> current = addParameter(current, document, operation, nl, plan);
                case "addCalculatedField" -> current = addCalculatedField(current, document, operation, nl, plan);
                case "addTotalField" -> current = addTotalField(current, document, operation, nl, plan);
                case "setQuery" -> current = setQuery(current, document, operation, nl, plan);
                case "replaceFragment" -> current = replaceFragment(current, operation, nl, plan);
                case "setField" -> current = setField(current, document, operation, nl, plan);
                case "removeField" -> current = removeField(current, document, operation, plan);
                case "removeTotalField" -> current = removeTotalField(current, document, operation, plan);
                case "addGrouping" -> current = addGrouping(current, document, operation, nl, plan);
                case "setSelection" -> current = setSelection(current, document, operation, nl, plan);
                case "setOrder" -> current = setOrder(current, document, operation, nl, plan);
                case "setOutputParameter" -> current = setOutputParameter(current, document, operation, nl, plan);
                case "addQuickFilter" -> current = addQuickFilter(current, document, operation, nl, plan);
                case "setDataParameter" -> current = setDataParameter(current, document, operation, nl, plan);
                default -> throw new IllegalArgumentException(AllowedValues.unknownValue("action", action, ACTIONS));
            }
            // Each change has to leave a schema the next one and the platform can read.
            parse(current);
        }
        return new Result(current, List.copyOf(plan));
    }

    /** The data set of this name among the top-level data sets, or a refusal that lists them. */
    private static Element dataSet(Document document, String name) {
        List<String> sets = new ArrayList<>();
        for (Element candidate : children(document.getDocumentElement(), "dataSet")) {
            String setName = childText(candidate, "name");
            sets.add(setName);
            if (name.equalsIgnoreCase(setName)) return candidate;
        }
        throw new IllegalArgumentException("data set not found: " + name + "; the schema has: "
                + (sets.isEmpty() ? "no data sets" : String.join(", ", sets)));
    }

    /** Where the text of a top-level data set lies: from its opening line to its closing tag. */
    private static int[] dataSetBlock(String text, Element set) {
        Matcher block = Pattern.compile("(?s)(?<=\\n)\\t<dataSet\\b[^>]*>\\r?\\n\\t\\t<name>"
                + Pattern.quote(escape(childText(set, "name"))) + "</name>.*?\\n\\t</dataSet>").matcher(text);
        if (!block.find()) throw layout();
        return new int[] {block.start(), block.end()};
    }

    /** The field of a data set with this data path, by its stored spelling, or a refusal that lists them. */
    private static Element setField(Element set, String dataPath) {
        List<String> paths = new ArrayList<>();
        for (Element existing : children(set, "field")) {
            String path = childText(existing, "dataPath");
            paths.add(path);
            if (dataPath.equalsIgnoreCase(path)) return existing;
        }
        throw new IllegalArgumentException("data set " + childText(set, "name") + " has no field " + dataPath
                + "; its fields: " + (paths.isEmpty() ? "none" : String.join(", ", paths)));
    }

    /** Where the text of one field of a data set lies, from the line break before it to its closing tag. */
    private static int[] fieldBlock(String text, int[] setBlock, String storedPath) {
        Matcher field = Pattern.compile("(?s)\\r?\\n\\t\\t<field xsi:type=\"[^\"]*\">\\r?\\n\\t\\t\\t<dataPath>"
                + Pattern.quote(escape(storedPath)) + "</dataPath>.*?\\n\\t\\t</field>").matcher(text);
        field.region(setBlock[0], setBlock[1]);
        if (!field.find()) throw layout();
        return new int[] {field.start(), field.end()};
    }

    private static String setQuery(String text, Document document, Operation op, String nl, List<String> plan) {
        Element set = dataSet(document, required(op.dataSet(), "dataSet"));
        String query = op.query();
        if (query == null || query.isBlank()) throw new IllegalArgumentException("query is required: the whole query text");
        if (children(set, "query").isEmpty()) {
            throw new IllegalArgumentException("data set " + childText(set, "name") + " has no query: only a query data "
                    + "set takes setQuery");
        }
        int[] block = dataSetBlock(text, set);
        Matcher element = Pattern.compile("(?s)\\n\\t\\t<query>.*?</query>|\\n\\t\\t<query/>").matcher(text);
        element.region(block[0], block[1]);
        if (!element.find()) throw layout();
        String lines = query.replace("\r\n", "\n").replace("\r", "\n");
        String stored = escape(lines).replace("\n", nl);
        plan.add("set the query of data set " + childText(set, "name") + " (" + lines.split("\n", -1).length + " lines)");
        return text.substring(0, element.start()) + "\n\t\t<query>" + stored + "</query>" + text.substring(element.end());
    }

    private static String replaceFragment(String text, Operation op, String nl, List<String> plan) {
        String fragment = op.fragment();
        if (fragment == null || fragment.isEmpty()) throw new IllegalArgumentException("fragment is required: exact text of the schema");
        if (op.replacement() == null) throw new IllegalArgumentException("replacement is required; an empty string removes the fragment");
        String wanted = lineEndings(fragment, nl);
        String replacement = lineEndings(op.replacement(), nl);
        List<int[]> spans = occurrenceSpans(text, wanted);
        boolean escaped = false;
        boolean eolNormalized = false;
        if (spans.isEmpty() && !escape(wanted).equals(wanted)) {
            // The file keeps & < > escaped; a fragment copied from a query reads them plain.
            List<int[]> asStored = occurrenceSpans(text, escape(wanted));
            if (!asStored.isEmpty()) {
                spans = asStored;
                replacement = escape(replacement);
                escaped = true;
            }
        }
        if (spans.isEmpty()) {
            // Fall back to LF-normalized matching when the file has mixed CRLF/LF or stray CRs (e.g. \r\r\n).
            String normalizedFragment = normalizeToLf(fragment);
            List<int[]> normalizedSpans = normalizedOccurrenceSpans(text, normalizedFragment);
            if (!normalizedSpans.isEmpty()) {
                spans = normalizedSpans;
                eolNormalized = true;
            } else if (!escape(normalizedFragment).equals(normalizedFragment)) {
                List<int[]> escapedNormalized = normalizedOccurrenceSpans(text, escape(normalizedFragment));
                if (!escapedNormalized.isEmpty()) {
                    spans = escapedNormalized;
                    replacement = escape(replacement);
                    escaped = true;
                    eolNormalized = true;
                }
            }
        }
        if (spans.isEmpty()) {
            throw new IllegalArgumentException("fragment not found in the schema text; it must match the text "
                    + "edt_read_dcs returns, tabs and line breaks included");
        }
        String note = (escaped ? " (matched with & < > escaped as the file stores them)" : "")
                + (eolNormalized ? " (matched with normalized line endings)" : "");
        if (spans.size() > 1) {
            List<String> lines = new ArrayList<>();
            for (int[] span : spans.subList(0, Math.min(spans.size(), 10))) lines.add(String.valueOf(lineOf(text, span[0])));
            if (!op.replaceAll()) {
                throw new IllegalArgumentException("fragment occurs " + spans.size() + " times (lines "
                        + String.join(", ", lines) + "); extend it until it matches one place or pass replaceAll=true");
            }
            plan.add("replace " + spans.size() + " occurrences of a fragment (lines " + String.join(", ", lines)
                    + (spans.size() > 10 ? ", ..." : "") + ")" + note);
            return escapeRawAmpersandsInQueries(applySpans(text, spans, replacement));
        }
        int[] span = spans.get(0);
        plan.add("replace a fragment at line " + lineOf(text, span[0]) + note);
        return escapeRawAmpersandsInQueries(text.substring(0, span[0]) + replacement + text.substring(span[1]));
    }

    private static String setField(String text, Document document, Operation op, String nl, List<String> plan) {
        String dataPath = required(op.dataPath(), "dataPath");
        boolean title = op.titleRu() != null && !op.titleRu().isBlank();
        boolean format = op.format() != null && !op.format().isBlank();
        boolean minWidth = op.minWidth() != null;
        if (minWidth && op.minWidth().intValue() < 0) {
            throw new IllegalArgumentException("minWidth must be >= 0");
        }
        if (!title && !format && !minWidth) {
            throw new IllegalArgumentException("setField needs titleRu, format, minWidth or a combination");
        }
        if (format || minWidth) {
            for (String prefix : List.of("dcscor", "dcsset")) {
                if (document.getDocumentElement().lookupNamespaceURI(prefix) == null) {
                    throw new IllegalArgumentException("the schema root does not declare the " + prefix
                            + " prefix that field appearance needs; change it with replaceFragment");
                }
            }
        }
        if (op.dataSet() == null || op.dataSet().isBlank()) {
            Element calc = calculatedFieldElement(document, dataPath);
            if (calc == null) {
                throw new IllegalArgumentException("setField requires dataSet (or an existing calculatedField with dataPath "
                        + dataPath + ")");
            }
            String storedPath = childText(calc, "dataPath");
            String current = text;
            if (title) {
                int[] block = calculatedFieldBlock(current, storedPath);
                current = blockTitle(current, block, op.titleRu().trim(), "\t\t", nl);
            }
            if (format) {
                int[] block = calculatedFieldBlock(current, storedPath);
                current = blockAppearanceParam(current, block, "\t\t", "\t</calculatedField>",
                        formatParameter(document), "(Формат|Format)",
                        formatItem(formatParameter(document), op.format().trim(), "\t\t\t", nl), nl);
            }
            if (minWidth) {
                int[] block = calculatedFieldBlock(current, storedPath);
                String mwParam = minWidthParameter(document);
                current = blockAppearanceParam(current, block, "\t\t", "\t</calculatedField>",
                        mwParam, "(МинимальнаяШирина|MinWidth)",
                        decimalAppearanceItem(mwParam, op.minWidth().intValue(), "\t\t\t", nl), nl);
            }
            List<String> parts = new ArrayList<>();
            if (title) parts.add("title \"" + op.titleRu().trim() + "\"");
            if (format) parts.add("format \"" + op.format().trim() + "\"");
            if (minWidth) parts.add("minWidth " + op.minWidth());
            plan.add("set " + String.join(" and ", parts) + " of calculatedField " + storedPath);
            return current;
        }
        Element set = dataSet(document, required(op.dataSet(), "dataSet"));
        Element field = setField(set, dataPath);
        String path = childText(field, "dataPath");
        String current = text;
        if (title) {
            int[] block = fieldBlock(current, dataSetBlock(current, set), path);
            current = fieldTitle(current, block, op.titleRu().trim(), nl);
        }
        if (format) {
            int[] block = fieldBlock(current, dataSetBlock(current, set), path);
            current = fieldFormat(current, block, op.format().trim(), formatParameter(document), nl);
        }
        if (minWidth) {
            int[] block = fieldBlock(current, dataSetBlock(current, set), path);
            String mwParam = minWidthParameter(document);
            current = blockAppearanceParam(current, block, "\t\t\t", "\t\t</field>",
                    mwParam, "(МинимальнаяШирина|MinWidth)",
                    decimalAppearanceItem(mwParam, op.minWidth().intValue(), "\t\t\t\t", nl), nl);
        }
        List<String> parts = new ArrayList<>();
        if (title) parts.add("title \"" + op.titleRu().trim() + "\"");
        if (format) parts.add("format \"" + op.format().trim() + "\"");
        if (minWidth) parts.add("minWidth " + op.minWidth());
        plan.add("set " + String.join(" and ", parts) + " of field " + path + " in data set " + childText(set, "name"));
        return current;
    }

    /** The Russian title of a field: its ru item changed, a ru item added to the title, or a title added. */
    private static String fieldTitle(String text, int[] block, String value, String nl) {
        String inside = text.substring(block[0], block[1]);
        Matcher titleElement = Pattern.compile("(?s)\\r?\\n\\t\\t\\t<title(?=[\\s/>])[^>]*?"
                + "(?:/>|>.*?\\r?\\n\\t\\t\\t</title>)").matcher(inside);
        if (titleElement.find()) {
            String titleText = titleElement.group();
            if (titleText.endsWith("/>")) {
                return splice(text, block[0] + titleElement.end() - 2, 2,
                        ">" + nl + item("\t\t\t\t", value, nl) + nl + "\t\t\t</title>");
            }
            Matcher ru = Pattern.compile("(?s)<v8:lang>\\s*ru\\s*</v8:lang>\\s*<v8:content>(.*?)</v8:content>")
                    .matcher(titleText);
            String changed = ru.find()
                    ? titleText.substring(0, ru.start(1)) + escape(value) + titleText.substring(ru.end(1))
                    : insertBeforeLine(titleText, "\t\t\t</title>", nl + item("\t\t\t\t", value, nl));
            return splice(text, block[0] + titleElement.start(), titleText.length(), changed);
        }
        // A new title goes after the field name, where the platform writes it.
        Matcher anchor = Pattern.compile("\\n\\t\\t\\t<field>[^<]*</field>").matcher(inside);
        if (!anchor.find()) {
            anchor = Pattern.compile("\\n\\t\\t\\t<dataPath>[^<]*</dataPath>").matcher(inside);
            if (!anchor.find()) throw layout();
        }
        return splice(text, block[0] + anchor.end(), 0, nl + title("\t\t\t", value, nl));
    }

    /** The format of a field: the value of its format parameter changed, or the parameter added to its appearance. */
    private static String fieldFormat(String text, int[] block, String value, String parameter, String nl) {
        String inside = text.substring(block[0], block[1]);
        Matcher appearance = Pattern.compile("(?s)\\r?\\n\\t\\t\\t<appearance>.*?\\r?\\n\\t\\t\\t</appearance>").matcher(inside);
        if (appearance.find()) {
            String appearanceText = appearance.group();
            Matcher item = Pattern.compile("(?s)\\r?\\n\\t\\t\\t\\t<dcscor:item\\b[^>]*>\\r?\\n\\t\\t\\t\\t\\t<dcscor:parameter>"
                    + "(Формат|Format)</dcscor:parameter>.*?\\r?\\n\\t\\t\\t\\t</dcscor:item>").matcher(appearanceText);
            String changed = item.find()
                    ? appearanceText.substring(0, item.start()) + nl + formatItem(item.group(1), value, nl)
                            + appearanceText.substring(item.end())
                    : insertBeforeLine(appearanceText, "\t\t\t</appearance>", nl + formatItem(parameter, value, nl));
            return splice(text, block[0] + appearance.start(), appearanceText.length(), changed);
        }
        // A new appearance goes before the children the platform writes after it, or last in the field.
        String added = nl + "\t\t\t<appearance>" + nl + formatItem(parameter, value, nl) + nl + "\t\t\t</appearance>";
        Matcher later = Pattern.compile("\\r?\\n\\t\\t\\t<(" + String.join("|", AFTER_APPEARANCE) + ")\\b").matcher(inside);
        if (later.find()) return splice(text, block[0] + later.start(), 0, added);
        return splice(text, block[0], inside.length(), insertBeforeLine(inside, "\t\t</field>", added));
    }

    /** Text with `added` put before the last line that is `line`, that line's break included. */
    private static String insertBeforeLine(String text, String line, String added) {
        int close = text.lastIndexOf("\n" + line);
        if (close < 0) throw layout();
        int lineStart = close > 0 && text.charAt(close - 1) == '\r' ? close - 1 : close;
        return text.substring(0, lineStart) + added + text.substring(lineStart);
    }

    private static String splice(String text, int start, int length, String replacement) {
        return text.substring(0, start) + replacement + text.substring(start + length);
    }

    /** The name the schema gives its format parameters: Format where all of them are English, else Формат. */
    private static String formatParameter(Document document) {
        var parameters = document.getElementsByTagNameNS("http://v8.1c.ru/8.1/data-composition-system/core", "parameter");
        boolean english = false;
        for (int index = 0; index < parameters.getLength(); index++) {
            String name = parameters.item(index).getTextContent().trim();
            if ("Формат".equals(name)) return "Формат";
            if ("Format".equals(name)) english = true;
        }
        return english ? "Format" : "Формат";
    }

    private static String formatItem(String parameter, String value, String nl) {
        return formatItem(parameter, value, "\t\t\t\t", nl);
    }

    private static String formatItem(String parameter, String value, String indent, String nl) {
        return indent + "<dcscor:item xsi:type=\"dcsset:SettingsParameterValue\">" + nl
                + indent + "\t<dcscor:parameter>" + parameter + "</dcscor:parameter>" + nl
                + indent + "\t<dcscor:value xsi:type=\"v8:LocalStringType\">" + nl
                + item(indent + "\t\t", value, nl) + nl
                + indent + "\t</dcscor:value>" + nl
                + indent + "</dcscor:item>";
    }

    private static String decimalAppearanceItem(String parameter, int value, String indent, String nl) {
        return indent + "<dcscor:item xsi:type=\"dcsset:SettingsParameterValue\">" + nl
                + indent + "\t<dcscor:parameter>" + parameter + "</dcscor:parameter>" + nl
                + indent + "\t<dcscor:value xsi:type=\"xs:decimal\">" + value + "</dcscor:value>" + nl
                + indent + "</dcscor:item>";
    }

    private static String minWidthParameter(Document document) {
        var parameters = document.getElementsByTagNameNS("http://v8.1c.ru/8.1/data-composition-system/core", "parameter");
        boolean english = false;
        for (int index = 0; index < parameters.getLength(); index++) {
            String name = parameters.item(index).getTextContent().trim();
            if ("МинимальнаяШирина".equals(name) || "Формат".equals(name)) return "МинимальнаяШирина";
            if ("MinWidth".equals(name) || "Format".equals(name)) english = true;
        }
        return english ? "MinWidth" : "МинимальнаяШирина";
    }

    private static Element calculatedFieldElement(Document document, String dataPath) {
        for (Element existing : children(document.getDocumentElement(), "calculatedField")) {
            if (dataPath.equalsIgnoreCase(childText(existing, "dataPath"))) return existing;
        }
        return null;
    }

    private static int[] calculatedFieldBlock(String text, String storedPath) {
        Matcher block = Pattern.compile("(?s)(?<=\\n)\\t<calculatedField\\b[^>]*>\\r?\\n\\t\\t<dataPath>"
                + Pattern.quote(escape(storedPath)) + "</dataPath>.*?\\n\\t</calculatedField>").matcher(text);
        if (!block.find()) throw layout();
        return new int[] {block.start(), block.end()};
    }

    private static String blockTitle(String text, int[] block, String value, String indent, String nl) {
        String inside = text.substring(block[0], block[1]);
        Matcher titleElement = Pattern.compile("(?s)\\r?\\n" + Pattern.quote(indent) + "<title(?=[\\s/>])[^>]*?"
                + "(?:/>|>.*?\\r?\\n" + Pattern.quote(indent) + "</title>)").matcher(inside);
        if (titleElement.find()) {
            String titleText = titleElement.group();
            if (titleText.endsWith("/>")) {
                return splice(text, block[0] + titleElement.end() - 2, 2,
                        ">" + nl + item(indent + "\t", value, nl) + nl + indent + "</title>");
            }
            Matcher ru = Pattern.compile("(?s)<v8:lang>\\s*ru\\s*</v8:lang>\\s*<v8:content>(.*?)</v8:content>")
                    .matcher(titleText);
            String changed = ru.find()
                    ? titleText.substring(0, ru.start(1)) + escape(value) + titleText.substring(ru.end(1))
                    : insertBeforeLine(titleText, indent + "</title>", nl + item(indent + "\t", value, nl));
            return splice(text, block[0] + titleElement.start(), titleText.length(), changed);
        }
        Matcher anchor = Pattern.compile("\\n" + Pattern.quote(indent) + "<expression>.*?</expression>", Pattern.DOTALL)
                .matcher(inside);
        if (!anchor.find()) {
            anchor = Pattern.compile("\\n" + Pattern.quote(indent) + "<dataPath>[^<]*</dataPath>").matcher(inside);
            if (!anchor.find()) throw layout();
        }
        return splice(text, block[0] + anchor.end(), 0, nl + title(indent, value, nl));
    }

    private static String blockAppearanceParam(String text, int[] block, String indent, String closingTagLine,
            String parameterName, String paramRegex, String itemXml, String nl) {
        String inside = text.substring(block[0], block[1]);
        Matcher appearance = Pattern.compile("(?s)\\r?\\n" + Pattern.quote(indent) + "<appearance>.*?\\r?\\n"
                + Pattern.quote(indent) + "</appearance>").matcher(inside);
        if (appearance.find()) {
            String appearanceText = appearance.group();
            Matcher existing = Pattern.compile("(?s)\\r?\\n" + Pattern.quote(indent) + "\\t<dcscor:item\\b[^>]*>"
                    + "\\r?\\n" + Pattern.quote(indent) + "\\t\\t<dcscor:parameter>" + paramRegex
                    + "</dcscor:parameter>.*?\\r?\\n" + Pattern.quote(indent) + "\\t</dcscor:item>")
                    .matcher(appearanceText);
            String changed = existing.find()
                    ? appearanceText.substring(0, existing.start()) + nl + itemXml + appearanceText.substring(existing.end())
                    : insertBeforeLine(appearanceText, indent + "</appearance>", nl + itemXml);
            return splice(text, block[0] + appearance.start(), appearanceText.length(), changed);
        }
        String added = nl + indent + "<appearance>" + nl + itemXml + nl + indent + "</appearance>";
        Matcher later = Pattern.compile("\\r?\\n" + Pattern.quote(indent) + "<("
                + String.join("|", AFTER_APPEARANCE) + ")\\b").matcher(inside);
        if (later.find()) return splice(text, block[0] + later.start(), 0, added);
        return splice(text, block[0], inside.length(), insertBeforeLine(inside, closingTagLine, added));
    }

    private static String item(String indent, String value, String nl) {
        return indent + "<v8:item>" + nl
                + indent + "\t<v8:lang>ru</v8:lang>" + nl
                + indent + "\t<v8:content>" + escape(value) + "</v8:content>" + nl
                + indent + "</v8:item>";
    }

    private static String removeField(String text, Document document, Operation op, List<String> plan) {
        Element set = dataSet(document, required(op.dataSet(), "dataSet"));
        Element field = setField(set, required(op.dataPath(), "dataPath"));
        String path = childText(field, "dataPath");
        int[] block = fieldBlock(text, dataSetBlock(text, set), path);
        String result = text.substring(0, block[0]) + text.substring(block[1]);
        // A path the settings or an expression still name makes a variant the platform reports later.
        Matcher named = Pattern.compile(">" + Pattern.quote(escape(path)) + "<|>" + Pattern.quote(escape(path)) + "\\.")
                .matcher(result);
        int uses = 0;
        while (named.find()) uses++;
        plan.add("remove field " + path + " from data set " + childText(set, "name")
                + (uses == 0 ? "" : "; note: " + path + " is still named " + uses + " time(s) elsewhere in the schema, "
                        + "e.g. in the settings"));
        return result;
    }

    private static String normalizeToLf(String value) {
        return value.replaceAll("\\r+\\n|\\r", "\n");
    }

    private static String lineEndings(String value, String nl) {
        String plain = normalizeToLf(value);
        return "\r\n".equals(nl) ? plain.replace("\n", "\r\n") : plain;
    }

    private static List<int[]> occurrenceSpans(String text, String fragment) {
        List<int[]> found = new ArrayList<>();
        int step = Math.max(1, fragment.length());
        for (int at = text.indexOf(fragment); at >= 0; at = text.indexOf(fragment, at + step)) {
            found.add(new int[] {at, at + fragment.length()});
        }
        return found;
    }

    /**
     * Match {@code normalizedFragment} (LF-only) against {@code text} normalized to LF, returning
     * [start, end) character spans in the original {@code text}.
     */
    private static List<int[]> normalizedOccurrenceSpans(String text, String normalizedFragment) {
        if (normalizedFragment.isEmpty()) return List.of();
        StringBuilder norm = new StringBuilder(text.length());
        int[] startMap = new int[text.length() + 1];
        int[] endMap = new int[text.length() + 1];
        int outIdx = 0;
        for (int i = 0; i < text.length(); ) {
            char c = text.charAt(i);
            if (c == '\r') {
                int runStart = i;
                while (i < text.length() && text.charAt(i) == '\r') i++;
                if (i < text.length() && text.charAt(i) == '\n') i++;
                norm.append('\n');
                startMap[outIdx] = runStart;
                endMap[outIdx] = i;
                outIdx++;
            } else {
                norm.append(c);
                startMap[outIdx] = i;
                endMap[outIdx] = i + 1;
                outIdx++;
                i++;
            }
        }
        String normText = norm.toString();
        List<int[]> spans = new ArrayList<>();
        int step = Math.max(1, normalizedFragment.length());
        for (int at = normText.indexOf(normalizedFragment); at >= 0; at = normText.indexOf(normalizedFragment, at + step)) {
            int origStart = startMap[at];
            int origEnd = endMap[at + normalizedFragment.length() - 1];
            spans.add(new int[] {origStart, origEnd});
        }
        return spans;
    }

    private static String applySpans(String text, List<int[]> spans, String replacement) {
        StringBuilder out = new StringBuilder(text.length());
        int cursor = 0;
        for (int[] span : spans) {
            out.append(text, cursor, span[0]).append(replacement);
            cursor = span[1];
        }
        out.append(text, cursor, text.length());
        return out.toString();
    }

    private static int lineOf(String text, int index) {
        int line = 1;
        for (int i = 0; i < index; i++) if (text.charAt(i) == '\n') line++;
        return line;
    }

    private static String addField(String text, Document document, Operation op, String nl, List<String> plan) {
        String dataSet = required(op.dataSet(), "dataSet");
        String dataPath = required(op.dataPath(), "dataPath");
        if (!DATA_PATH.matcher(dataPath).matches()) throw new IllegalArgumentException("dataPath is not a valid path: " + dataPath);
        String field = op.field() == null || op.field().isBlank() ? dataPath : op.field().trim();
        Element set = null;
        List<String> sets = new ArrayList<>();
        for (Element candidate : children(document.getDocumentElement(), "dataSet")) {
            String name = childText(candidate, "name");
            sets.add(name);
            if (dataSet.equalsIgnoreCase(name)) set = candidate;
        }
        if (set == null) throw new IllegalArgumentException("data set not found: " + dataSet + "; the schema has: "
                + (sets.isEmpty() ? "no data sets" : String.join(", ", sets)));
        for (Element existing : children(set, "field")) {
            if (dataPath.equalsIgnoreCase(childText(existing, "dataPath"))) {
                throw new IllegalArgumentException("data set " + dataSet + " already has a field with dataPath " + dataPath);
            }
        }
        Matcher block = Pattern.compile("(?s)(?<=\\n)\\t<dataSet\\b[^>]*>\\r?\\n\\t\\t<name>"
                + Pattern.quote(escape(childText(set, "name"))) + "</name>.*?\\n\\t</dataSet>").matcher(text);
        if (!block.find()) throw layout();
        String inside = text.substring(block.start(), block.end());
        int anchor = inside.lastIndexOf("\n\t\t</field>");
        int insertAt = anchor >= 0 ? block.start() + anchor + "\n\t\t</field>".length()
                : block.start() + inside.indexOf("</name>") + "</name>".length();
        StringBuilder add = new StringBuilder();
        add.append(nl).append("\t\t<field xsi:type=\"DataSetFieldField\">");
        add.append(nl).append("\t\t\t<dataPath>").append(escape(dataPath)).append("</dataPath>");
        add.append(nl).append("\t\t\t<field>").append(escape(field)).append("</field>");
        if (op.titleRu() != null && !op.titleRu().isBlank()) add.append(nl).append(title("\t\t\t", op.titleRu(), nl));
        add.append(nl).append("\t\t</field>");
        plan.add("add field " + dataPath + " to data set " + childText(set, "name"));
        return text.substring(0, insertAt) + add + text.substring(insertAt);
    }

    private static String addParameter(String text, Document document, Operation op, String nl, List<String> plan) {
        String name = required(op.name(), "name");
        if (!IDENT.matcher(name).matches()) throw new IllegalArgumentException("parameter name is not an identifier: " + name);
        for (Element existing : children(document.getDocumentElement(), "parameter")) {
            if (name.equalsIgnoreCase(childText(existing, "name"))) {
                throw new IllegalArgumentException("the schema already has a parameter " + name);
            }
        }
        ValueType type = ValueType.parse(op.type());
        String paramUse = normalizeParameterUse(op.parameterUse(), op.use());
        boolean useRestriction = Boolean.TRUE.equals(op.useRestriction());
        List<String> valueLines = type.valueLines(op.value());
        int insertAt = -1;
        Matcher last = Pattern.compile("\\n\\t</parameter>").matcher(text);
        while (last.find()) insertAt = last.end();
        if (insertAt < 0) {
            Matcher next = Pattern.compile("\\r?\\n\\t<(" + String.join("|", AFTER_PARAMETER) + ")\\b").matcher(text);
            Matcher end = Pattern.compile("\\r?\\n</" + ROOT + ">").matcher(text);
            if (next.find()) insertAt = next.start();
            else if (end.find()) insertAt = end.start();
        }
        if (insertAt < 0) throw layout();
        StringBuilder add = new StringBuilder();
        add.append(nl).append("\t<parameter>");
        add.append(nl).append("\t\t<name>").append(escape(name)).append("</name>");
        if (op.titleRu() != null && !op.titleRu().isBlank()) add.append(nl).append(title("\t\t", op.titleRu(), nl));
        for (String line : type.valueType()) add.append(nl).append("\t\t").append(line);
        for (String line : valueLines) add.append(nl).append("\t\t").append(line);
        add.append(nl).append("\t\t<useRestriction>").append(useRestriction).append("</useRestriction>");
        if (op.expression() != null && !op.expression().isBlank()) {
            add.append(nl).append("\t\t<expression>").append(escape(op.expression().trim())).append("</expression>");
        }
        if (op.availableAsField() != null) {
            add.append(nl).append("\t\t<availableAsField>").append(op.availableAsField().booleanValue())
                    .append("</availableAsField>");
        }
        if (paramUse != null) {
            add.append(nl).append("\t\t<use>").append(paramUse).append("</use>");
        }
        add.append(nl).append("\t</parameter>");
        plan.add("add parameter " + name + " of type " + type.display());
        return text.substring(0, insertAt) + add + text.substring(insertAt);
    }

    private static String normalizeParameterUse(String raw, Boolean boolFlag) {
        if (raw != null && !raw.isBlank()) {
            return switch (raw.trim().toLowerCase(Locale.ROOT)) {
                case "auto", "авто" -> "Auto";
                case "always", "всегда" -> "Always";
                default -> throw new IllegalArgumentException(
                        AllowedValues.unknownValue("use", raw, List.of("Auto", "Always")));
            };
        }
        if (boolFlag != null) {
            return boolFlag.booleanValue() ? "Always" : "Auto";
        }
        return null;
    }

    private static String addCalculatedField(String text, Document document, Operation op, String nl, List<String> plan) {
        String dataPath = required(op.dataPath(), "dataPath");
        if (!DATA_PATH.matcher(dataPath).matches()) {
            throw new IllegalArgumentException("dataPath is not a valid path: " + dataPath);
        }
        String expression = required(op.expression(), "expression");
        boolean hasFormat = op.format() != null && !op.format().isBlank();
        boolean hasMinWidth = op.minWidth() != null;
        if (hasMinWidth && op.minWidth().intValue() < 0) {
            throw new IllegalArgumentException("minWidth must be >= 0");
        }
        if (hasFormat || hasMinWidth) {
            ensureSettingsNamespace(document, "dcscor");
            ensureSettingsNamespace(document, "dcsset");
        }
        if (calculatedFieldElement(document, dataPath) != null) {
            throw new IllegalArgumentException("the schema already has a calculatedField " + dataPath);
        }
        int insertAt = -1;
        Matcher last = Pattern.compile("\\n\\t</calculatedField>").matcher(text);
        while (last.find()) insertAt = last.end();
        if (insertAt < 0) {
            Matcher next = Pattern.compile("\\r?\\n\\t<(" + String.join("|", AFTER_CALCULATED_FIELD) + ")\\b").matcher(text);
            Matcher end = Pattern.compile("\\r?\\n</" + ROOT + ">").matcher(text);
            if (next.find()) insertAt = next.start();
            else if (end.find()) insertAt = end.start();
        }
        if (insertAt < 0) throw layout();
        StringBuilder add = new StringBuilder();
        add.append(nl).append("\t<calculatedField>");
        add.append(nl).append("\t\t<dataPath>").append(escape(dataPath)).append("</dataPath>");
        add.append(nl).append("\t\t<expression>").append(escape(expression)).append("</expression>");
        if (op.titleRu() != null && !op.titleRu().isBlank()) {
            add.append(nl).append(title("\t\t", op.titleRu().trim(), nl));
        }
        if (hasFormat || hasMinWidth) {
            add.append(nl).append("\t\t<appearance>");
            if (hasFormat) {
                add.append(nl).append(formatItem(formatParameter(document), op.format().trim(), "\t\t\t", nl));
            }
            if (hasMinWidth) {
                add.append(nl).append(decimalAppearanceItem(minWidthParameter(document), op.minWidth().intValue(), "\t\t\t", nl));
            }
            add.append(nl).append("\t\t</appearance>");
        }
        add.append(nl).append("\t</calculatedField>");
        plan.add("add calculatedField " + dataPath + " (" + expression + ")");
        return text.substring(0, insertAt) + add + text.substring(insertAt);
    }

    private static String addTotalField(String text, Document document, Operation op, String nl, List<String> plan) {
        String dataPath = required(op.dataPath(), "dataPath");
        if (!DATA_PATH.matcher(dataPath).matches()) {
            throw new IllegalArgumentException("dataPath is not a valid path: " + dataPath);
        }
        String expression = required(op.expression(), "expression");
        for (Element existing : children(document.getDocumentElement(), "totalField")) {
            if (dataPath.equalsIgnoreCase(childText(existing, "dataPath"))
                    && children(existing, "group").isEmpty()) {
                throw new IllegalArgumentException("the schema already has a totalField for " + dataPath);
            }
        }
        int insertAt = -1;
        Matcher last = Pattern.compile("\\n\\t</totalField>|\\n\\t<totalField\\b[^>]*>[^\\n]*</totalField>").matcher(text);
        while (last.find()) insertAt = last.end();
        if (insertAt < 0) {
            Matcher next = Pattern.compile("\\r?\\n\\t<(" + String.join("|", AFTER_TOTAL_FIELD) + ")\\b").matcher(text);
            Matcher end = Pattern.compile("\\r?\\n</" + ROOT + ">").matcher(text);
            if (next.find()) insertAt = next.start();
            else if (end.find()) insertAt = end.start();
        }
        if (insertAt < 0) throw layout();
        StringBuilder add = new StringBuilder();
        add.append(nl).append("\t<totalField>");
        add.append(nl).append("\t\t<dataPath>").append(escape(dataPath)).append("</dataPath>");
        add.append(nl).append("\t\t<expression>").append(escape(expression)).append("</expression>");
        add.append(nl).append("\t</totalField>");
        plan.add("add totalField " + dataPath + " (" + expression + ")");
        return text.substring(0, insertAt) + add + text.substring(insertAt);
    }

    private static String removeTotalField(String text, Document document, Operation op, List<String> plan) {
        String dataPath = required(op.dataPath(), "dataPath");
        Element target = null;
        List<String> paths = new ArrayList<>();
        for (Element existing : children(document.getDocumentElement(), "totalField")) {
            String existingPath = childText(existing, "dataPath");
            paths.add(existingPath);
            if (target == null && dataPath.equalsIgnoreCase(existingPath)) target = existing;
        }
        if (target == null) {
            throw new IllegalArgumentException("the schema has no totalField " + dataPath
                    + "; its total fields: " + (paths.isEmpty() ? "none" : String.join(", ", paths)));
        }
        String storedPath = childText(target, "dataPath");
        String quotedPath = Pattern.quote(escape(storedPath));
        Matcher block = Pattern.compile("(?s)\\r?\\n\\t<totalField>(?:\\r?\\n\\t\\t<dataPath>" + quotedPath
                + "</dataPath>.*?\\r?\\n\\t</totalField>|<dataPath>" + quotedPath + "</dataPath>[^\\n]*?</totalField>)")
                .matcher(text);
        if (!block.find()) throw layout();
        plan.add("remove totalField " + storedPath);
        return text.substring(0, block.start()) + text.substring(block.end());
    }

    // ---- settingsVariant operations (grouping, selection, order, outputParameters) ----

    private static int[] variantSettingsBlock(String text, Document document, String variantName) {
        List<Element> variants = children(document.getDocumentElement(), "settingsVariant");
        if (variants.isEmpty()) {
            throw new IllegalArgumentException("the schema has no <settingsVariant>");
        }
        String targetName = null;
        List<String> available = new ArrayList<>();
        for (Element v : variants) {
            String n = childText(v, "name");
            available.add(n);
            if (variantName == null || variantName.isBlank()) {
                if (targetName == null) targetName = n;
            } else if (variantName.trim().equalsIgnoreCase(n)) {
                targetName = n;
            }
        }
        if (targetName == null) {
            throw new IllegalArgumentException("settingsVariant not found: " + variantName
                    + "; available: " + String.join(", ", available));
        }
        Matcher vMatch = Pattern.compile("(?s)(?<=\\n)\\t<settingsVariant>\\r?\\n\\t\\t<dcsset:name>"
                + Pattern.quote(escape(targetName)) + "</dcsset:name>.*?\\n\\t</settingsVariant>").matcher(text);
        if (!vMatch.find()) throw layout();
        Matcher sMatch = Pattern.compile("(?s)<dcsset:settings\\b[^>]*>.*?\\n\\t\\t</dcsset:settings>").matcher(text);
        sMatch.region(vMatch.start(), vMatch.end());
        if (!sMatch.find()) throw layout();
        return new int[] {sMatch.start(), sMatch.end()};
    }

    private static String ensureSettingsNamespace(Document document, String prefix) {
        if (document.getDocumentElement().lookupNamespaceURI(prefix) == null) {
            throw new IllegalArgumentException("the schema root does not declare the " + prefix
                    + " namespace prefix; update the root with edt_replace_dcs");
        }
        return prefix;
    }

    private static String setSelection(String text, Document document, Operation op, String nl, List<String> plan) {
        ensureSettingsNamespace(document, "dcsset");
        List<String> fields = resolveFieldList(op);
        if (fields.isEmpty()) {
            throw new IllegalArgumentException("setSelection requires non-empty fields (e.g. [\"Auto\"] or field names)");
        }
        int[] block = variantSettingsBlock(text, document, op.variant());
        String settingsXml = text.substring(block[0], block[1]);

        StringBuilder sb = new StringBuilder();
        sb.append("\t\t\t<dcsset:selection>").append(nl);
        for (String f : fields) {
            if ("auto".equalsIgnoreCase(f) || "авто".equalsIgnoreCase(f)) {
                sb.append("\t\t\t\t<dcsset:item xsi:type=\"dcsset:SelectedItemAuto\"/>").append(nl);
            } else {
                sb.append("\t\t\t\t<dcsset:item xsi:type=\"dcsset:SelectedItemField\">").append(nl);
                sb.append("\t\t\t\t\t<dcsset:field>").append(escape(f)).append("</dcsset:field>").append(nl);
                sb.append("\t\t\t\t</dcsset:item>").append(nl);
            }
        }
        sb.append("\t\t\t</dcsset:selection>");
        String replacement = sb.toString();

        Matcher existing = Pattern.compile("(?s)\\t\\t\\t<dcsset:selection(?:/>|>.*?\\t\\t\\t</dcsset:selection>)").matcher(settingsXml);
        String updated;
        if (existing.find()) {
            updated = settingsXml.substring(0, existing.start()) + replacement + settingsXml.substring(existing.end());
        } else {
            int openEnd = settingsXml.indexOf('>') + 1;
            updated = settingsXml.substring(0, openEnd) + nl + replacement + settingsXml.substring(openEnd);
        }
        plan.add("set selection (" + String.join(", ", fields) + ")");
        return text.substring(0, block[0]) + updated + text.substring(block[1]);
    }

    private static String setOrder(String text, Document document, Operation op, String nl, List<String> plan) {
        ensureSettingsNamespace(document, "dcsset");
        List<String> items = resolveFieldList(op);
        if (items.isEmpty()) {
            throw new IllegalArgumentException("setOrder requires non-empty fields (e.g. [\"Amount Desc\"] or [\"Auto\"])");
        }
        int[] block = variantSettingsBlock(text, document, op.variant());
        String settingsXml = text.substring(block[0], block[1]);

        StringBuilder sb = new StringBuilder();
        sb.append("\t\t\t<dcsset:order>").append(nl);
        for (String raw : items) {
            String trimmed = raw.trim();
            if ("auto".equalsIgnoreCase(trimmed) || "авто".equalsIgnoreCase(trimmed)) {
                sb.append("\t\t\t\t<dcsset:item xsi:type=\"dcsset:OrderItemAuto\"/>").append(nl);
                continue;
            }
            String[] parts = trimmed.split("\\s+", 2);
            String fieldName = parts[0];
            String dir = "Asc";
            if (parts.length > 1) {
                String d = parts[1].trim().toLowerCase(Locale.ROOT);
                if (d.equals("desc") || d.equals("убыв") || d.equals("поубыванию")) {
                    dir = "Desc";
                } else if (!d.equals("asc") && !d.equals("возр") && !d.equals("повозрастанию")) {
                    throw new IllegalArgumentException("invalid order direction in '" + trimmed + "'; use Asc/Desc or Возр/Убыв");
                }
            }
            sb.append("\t\t\t\t<dcsset:item xsi:type=\"dcsset:OrderItemField\">").append(nl);
            sb.append("\t\t\t\t\t<dcsset:field>").append(escape(fieldName)).append("</dcsset:field>").append(nl);
            sb.append("\t\t\t\t\t<dcsset:orderType>").append(dir).append("</dcsset:orderType>").append(nl);
            sb.append("\t\t\t\t</dcsset:item>").append(nl);
        }
        sb.append("\t\t\t</dcsset:order>");
        String replacement = sb.toString();

        Matcher existing = Pattern.compile("(?s)\\t\\t\\t<dcsset:order(?:/>|>.*?\\t\\t\\t</dcsset:order>)").matcher(settingsXml);
        String updated;
        if (existing.find()) {
            updated = settingsXml.substring(0, existing.start()) + replacement + settingsXml.substring(existing.end());
        } else {
            Matcher anchor = Pattern.compile("\\r?\\n\\t\\t\\t<dcsset:(?:conditionalAppearance|outputParameters|item\\b)").matcher(settingsXml);
            if (anchor.find()) {
                updated = settingsXml.substring(0, anchor.start()) + nl + replacement + settingsXml.substring(anchor.start());
            } else {
                int closeAt = settingsXml.lastIndexOf("\t\t</dcsset:settings>");
                updated = settingsXml.substring(0, closeAt) + replacement + nl + settingsXml.substring(closeAt);
            }
        }
        plan.add("set order (" + String.join(", ", items) + ")");
        return text.substring(0, block[0]) + updated + text.substring(block[1]);
    }

    private static String setOutputParameter(String text, Document document, Operation op, String nl, List<String> plan) {
        ensureSettingsNamespace(document, "dcsset");
        ensureSettingsNamespace(document, "dcscor");
        String param = op.name() != null && !op.name().isBlank() ? op.name().trim()
                : (op.field() != null && !op.field().isBlank() ? op.field().trim() : null);
        if (param == null) {
            throw new IllegalArgumentException("setOutputParameter requires name (e.g. Заголовок, ВыводитьЗаголовок, ВыводитьПараметрыДанных)");
        }
        String val = op.value();
        if (val == null) {
            throw new IllegalArgumentException("setOutputParameter requires value");
        }
        int[] block = variantSettingsBlock(text, document, op.variant());
        String settingsXml = text.substring(block[0], block[1]);

        String itemXml = formatOutputParamItem(param, val, op.valueType(), nl);
        Matcher opBlock = Pattern.compile("(?s)\\t\\t\\t<dcsset:outputParameters>(.*?)</dcsset:outputParameters>").matcher(settingsXml);
        String updated;
        if (opBlock.find()) {
            String inside = opBlock.group(1);
            Matcher existingItem = Pattern.compile("(?s)\\t\\t\\t\\t<dcscor:item xsi:type=\"dcsset:SettingsParameterValue\">"
                    + "\\s*<dcscor:parameter>" + Pattern.quote(escape(param)) + "</dcscor:parameter>.*?</dcscor:item>").matcher(inside);
            String newInside;
            if (existingItem.find()) {
                newInside = inside.substring(0, existingItem.start()) + itemXml + inside.substring(existingItem.end());
            } else {
                int tailTabs = inside.lastIndexOf("\t\t\t");
                if (tailTabs >= 0 && inside.substring(tailTabs).isBlank()) {
                    newInside = inside.substring(0, tailTabs) + itemXml + nl + "\t\t\t";
                } else {
                    newInside = inside + nl + itemXml + nl + "\t\t\t";
                }
            }
            updated = settingsXml.substring(0, opBlock.start(1)) + newInside + settingsXml.substring(opBlock.end(1));
        } else {
            String wrapped = "\t\t\t<dcsset:outputParameters>" + nl + itemXml + nl + "\t\t\t</dcsset:outputParameters>";
            Matcher itemAnchor = Pattern.compile("\\r?\\n\\t\\t\\t<dcsset:item\\b").matcher(settingsXml);
            if (itemAnchor.find()) {
                updated = settingsXml.substring(0, itemAnchor.start()) + nl + wrapped + settingsXml.substring(itemAnchor.start());
            } else {
                int closeAt = settingsXml.lastIndexOf("\t\t</dcsset:settings>");
                updated = settingsXml.substring(0, closeAt) + wrapped + nl + settingsXml.substring(closeAt);
            }
        }
        plan.add("set outputParameter " + param + " = " + val);
        return text.substring(0, block[0]) + updated + text.substring(block[1]);
    }

    private static String formatOutputParamItem(String param, String value, String explicitType, String nl) {
        String lowerParam = param.toLowerCase(Locale.ROOT);
        String rawExplicit = explicitType == null ? "" : explicitType.trim();
        String vt = rawExplicit.toLowerCase(Locale.ROOT);
        if (vt.isEmpty()) {
            if (lowerParam.equals("заголовок") || lowerParam.equals("title")) {
                vt = "localstring";
            } else if (lowerParam.startsWith("выводить") || lowerParam.startsWith("output")) {
                vt = "outputtype";
            } else if (lowerParam.equals("автопозицияресурсов") || lowerParam.equals("resourcesautoposition")) {
                vt = "dcsset:datacompositionresourcesautoposition";
            } else if (lowerParam.equals("расположениеполейгруппировок") || lowerParam.equals("groupfieldsplacement")) {
                vt = "dcsset:datacompositiongroupfieldsplacement";
            } else if (lowerParam.equals("расположениереквизитов") || lowerParam.equals("attributesplacement")) {
                vt = "dcsset:datacompositionattributesplacement";
            } else if (lowerParam.equals("расположениеитогов") || lowerParam.equals("totalsplacement")
                    || lowerParam.equals("горизонтальноерасположениеобщихитогов")
                    || lowerParam.equals("вертикальноерасположениеобщихитогов")
                    || lowerParam.equals("горизонтальноерасположениеитогов")
                    || lowerParam.equals("вертикальноерасположениеитогов")
                    || lowerParam.equals("расположениеобщихитоговпогоризонтали")
                    || lowerParam.equals("расположениеобщихитоговповертикали")
                    || lowerParam.equals("horizontaltotalsplacement")
                    || lowerParam.equals("verticaltotalsplacement")) {
                vt = "dcscor:datacompositiontotalplacement";
            } else if (lowerParam.equals("расположениересурсов") || lowerParam.equals("resourcesplacement")) {
                vt = "dcsset:datacompositionresourcesplacement";
            } else if (lowerParam.equals("расположениезаголовковполей") || lowerParam.equals("fieldtitlesplacement")) {
                vt = "dcsset:datacompositionfieldtitlesplacement";
            } else if (lowerParam.equals("фиксацияслева") || lowerParam.equals("fixationleft")
                    || lowerParam.equals("фиксациясверху") || lowerParam.equals("fixationtop")) {
                vt = "dcsset:datacompositionfixation";
            } else if ("true".equalsIgnoreCase(value) || "false".equalsIgnoreCase(value)) {
                vt = "boolean";
            } else {
                vt = "string";
            }
        }
        StringBuilder sb = new StringBuilder();
        sb.append("\t\t\t\t<dcscor:item xsi:type=\"dcsset:SettingsParameterValue\">").append(nl);
        sb.append("\t\t\t\t\t<dcscor:parameter>").append(escape(param)).append("</dcscor:parameter>").append(nl);
        switch (vt) {
            case "localstring", "v8:localstringtype" -> {
                sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"v8:LocalStringType\">").append(nl);
                sb.append("\t\t\t\t\t\t<v8:item>").append(nl);
                sb.append("\t\t\t\t\t\t\t<v8:lang>ru</v8:lang>").append(nl);
                sb.append("\t\t\t\t\t\t\t<v8:content>").append(escape(value)).append("</v8:content>").append(nl);
                sb.append("\t\t\t\t\t\t</v8:item>").append(nl);
                sb.append("\t\t\t\t\t</dcscor:value>").append(nl);
            }
            case "outputtype", "dataoutputtype", "dcsset:datacompositiontextoutputtype" -> {
                String norm = switch (value.trim().toLowerCase(Locale.ROOT)) {
                    case "output", "выводить" -> "Output";
                    case "dontoutput", "невыводить" -> "DontOutput";
                    case "auto", "авто" -> "Auto";
                    default -> value.trim();
                };
                sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"dcsset:DataCompositionTextOutputType\">")
                        .append(escape(norm)).append("</dcscor:value>").append(nl);
            }
            case "resourcesautoposition", "dcsset:datacompositionresourcesautoposition" -> {
                String norm = switch (value.trim().toLowerCase(Locale.ROOT)) {
                    case "dontuse", "неиспользовать" -> "DontUse";
                    case "afterallfields", "послевсехполей" -> "AfterAllFields";
                    default -> value.trim();
                };
                sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"dcsset:DataCompositionResourcesAutoPosition\">")
                        .append(escape(norm)).append("</dcscor:value>").append(nl);
            }
            case "groupfieldsplacement", "dcsset:datacompositiongroupfieldsplacement" -> {
                String norm = switch (value.trim().toLowerCase(Locale.ROOT)) {
                    case "together", "вместе" -> "Together";
                    case "separately", "отдельно" -> "Separately";
                    case "separatelyandintotalsonly", "отдельноитольковитогах" -> "SeparatelyAndInTotalsOnly";
                    default -> value.trim();
                };
                sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"dcsset:DataCompositionGroupFieldsPlacement\">")
                        .append(escape(norm)).append("</dcscor:value>").append(nl);
            }
            case "attributesplacement", "dcsset:datacompositionattributesplacement" -> {
                String norm = switch (value.trim().toLowerCase(Locale.ROOT)) {
                    case "together", "вместе" -> "Together";
                    case "separately", "отдельно" -> "Separately";
                    case "specially", "специально" -> "Specially";
                    default -> value.trim();
                };
                sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"dcsset:DataCompositionAttributesPlacement\">")
                        .append(escape(norm)).append("</dcscor:value>").append(nl);
            }
            case "totalplacement", "dcscor:datacompositiontotalplacement" -> {
                String norm = switch (value.trim().toLowerCase(Locale.ROOT)) {
                    case "begin", "начало" -> "Begin";
                    case "end", "конец" -> "End";
                    case "beginandend", "началоиконец" -> "BeginAndEnd";
                    case "none", "нет" -> "None";
                    case "auto", "авто" -> "Auto";
                    default -> value.trim();
                };
                sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"dcscor:DataCompositionTotalPlacement\">")
                        .append(escape(norm)).append("</dcscor:value>").append(nl);
            }
            case "resourcesplacement", "dcsset:datacompositionresourcesplacement" -> {
                String norm = switch (value.trim().toLowerCase(Locale.ROOT)) {
                    case "horizontally", "горизонтально" -> "Horizontally";
                    case "vertically", "вертикально" -> "Vertically";
                    default -> value.trim();
                };
                sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"dcsset:DataCompositionResourcesPlacement\">")
                        .append(escape(norm)).append("</dcscor:value>").append(nl);
            }
            case "fieldtitlesplacement", "dcsset:datacompositionfieldtitlesplacement" -> {
                String norm = switch (value.trim().toLowerCase(Locale.ROOT)) {
                    case "auto", "авто" -> "Auto";
                    case "together", "вместе" -> "Together";
                    case "separately", "отдельно" -> "Separately";
                    case "specially", "специально" -> "Specially";
                    default -> value.trim();
                };
                sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"dcsset:DataCompositionFieldTitlesPlacement\">")
                        .append(escape(norm)).append("</dcscor:value>").append(nl);
            }
            case "fixation", "dcsset:datacompositionfixation" -> {
                String norm = switch (value.trim().toLowerCase(Locale.ROOT)) {
                    case "auto", "авто" -> "Auto";
                    case "dontuse", "неиспользовать" -> "DontUse";
                    case "use", "использовать" -> "Use";
                    default -> value.trim();
                };
                sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"dcsset:DataCompositionFixation\">")
                        .append(escape(norm)).append("</dcscor:value>").append(nl);
            }
            case "boolean", "xs:boolean" -> sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"xs:boolean\">")
                    .append(Boolean.parseBoolean(value)).append("</dcscor:value>").append(nl);
            case "number", "decimal", "xs:decimal" -> sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"xs:decimal\">")
                    .append(escape(value.trim())).append("</dcscor:value>").append(nl);
            default -> {
                String xsiType = rawExplicit.contains(":") ? rawExplicit : "xs:string";
                sb.append("\t\t\t\t\t<dcscor:value xsi:type=\"").append(escape(xsiType)).append("\">")
                        .append(escape(value)).append("</dcscor:value>").append(nl);
            }
        }
        sb.append("\t\t\t\t</dcscor:item>");
        return sb.toString();
    }

    private static String addQuickFilter(String text, Document document, Operation op, String nl, List<String> plan) {
        ensureSettingsNamespace(document, "dcsset");
        ensureSettingsNamespace(document, "dcscor");
        String field = op.field() != null && !op.field().isBlank() ? op.field().trim()
                : (op.dataPath() != null && !op.dataPath().isBlank() ? op.dataPath().trim() : null);
        if (field == null) {
            throw new IllegalArgumentException("addQuickFilter requires field (or dataPath)");
        }
        String comparison = normalizeComparisonType(op.comparison());
        boolean hasValue = op.value() != null && !op.value().isEmpty();
        boolean use = op.use() != null ? op.use().booleanValue() : hasValue;
        String viewMode = normalizeViewMode(op.viewMode(), "QuickAccess");
        String settingId = op.userSettingID() != null && !op.userSettingID().isBlank()
                ? op.userSettingID().trim()
                : java.util.UUID.randomUUID().toString();
        int[] block = variantSettingsBlock(text, document, op.variant());
        String settingsXml = text.substring(block[0], block[1]);

        StringBuilder item = new StringBuilder();
        item.append("\t\t\t\t<dcsset:item xsi:type=\"dcsset:FilterItemComparison\">").append(nl);
        item.append("\t\t\t\t\t<dcsset:use>").append(use).append("</dcsset:use>").append(nl);
        item.append("\t\t\t\t\t<dcsset:left xsi:type=\"dcscor:Field\">").append(escape(field)).append("</dcsset:left>").append(nl);
        item.append("\t\t\t\t\t<dcsset:comparisonType>").append(comparison).append("</dcsset:comparisonType>").append(nl);
        if (hasValue && !"Filled".equals(comparison) && !"NotFilled".equals(comparison)) {
            item.append(formatTypedElement("\t\t\t\t\t", "dcsset:right", op.value(), op.valueType(), nl)).append(nl);
        }
        if (op.titleRu() != null && !op.titleRu().isBlank()) {
            item.append("\t\t\t\t\t<dcsset:presentation xsi:type=\"v8:LocalStringType\">").append(nl);
            item.append(item("\t\t\t\t\t\t", op.titleRu().trim(), nl)).append(nl);
            item.append("\t\t\t\t\t</dcsset:presentation>").append(nl);
        }
        if (viewMode != null) {
            item.append("\t\t\t\t\t<dcsset:viewMode>").append(viewMode).append("</dcsset:viewMode>").append(nl);
        }
        item.append("\t\t\t\t\t<dcsset:userSettingID>").append(escape(settingId)).append("</dcsset:userSettingID>").append(nl);
        item.append("\t\t\t\t</dcsset:item>");
        String itemXml = item.toString();

        Matcher filterBlock = Pattern.compile("(?s)\\t\\t\\t<dcsset:filter(?:/>|>(.*?)</dcsset:filter>)").matcher(settingsXml);
        String updated;
        if (filterBlock.find()) {
            String full = filterBlock.group(0);
            if (full.endsWith("/>")) {
                String wrapped = "\t\t\t<dcsset:filter>" + nl + itemXml + nl + "\t\t\t</dcsset:filter>";
                updated = settingsXml.substring(0, filterBlock.start()) + wrapped + settingsXml.substring(filterBlock.end());
            } else {
                String inside = filterBlock.group(1);
                int tailTabs = inside.lastIndexOf("\t\t\t");
                String newInside = (tailTabs >= 0 && inside.substring(tailTabs).isBlank())
                        ? inside.substring(0, tailTabs) + itemXml + nl + "\t\t\t"
                        : inside + nl + itemXml + nl + "\t\t\t";
                updated = settingsXml.substring(0, filterBlock.start(1)) + newInside + settingsXml.substring(filterBlock.end(1));
            }
        } else {
            String wrapped = "\t\t\t<dcsset:filter>" + nl + itemXml + nl + "\t\t\t</dcsset:filter>";
            Matcher anchor = Pattern.compile("\\r?\\n\\t\\t\\t<dcsset:(?:dataParameters|order|conditionalAppearance|outputParameters|item\\b)")
                    .matcher(settingsXml);
            if (anchor.find()) {
                updated = settingsXml.substring(0, anchor.start()) + nl + wrapped + settingsXml.substring(anchor.start());
            } else {
                int closeAt = settingsXml.lastIndexOf("\t\t</dcsset:settings>");
                updated = settingsXml.substring(0, closeAt) + wrapped + nl + settingsXml.substring(closeAt);
            }
        }
        plan.add("add quick filter on " + field + " (" + comparison + ", viewMode=" + (viewMode == null ? "Normal" : viewMode) + ")");
        return text.substring(0, block[0]) + updated + text.substring(block[1]);
    }

    private static String setDataParameter(String text, Document document, Operation op, String nl, List<String> plan) {
        ensureSettingsNamespace(document, "dcsset");
        ensureSettingsNamespace(document, "dcscor");
        String param = op.name() != null && !op.name().isBlank() ? op.name().trim()
                : (op.field() != null && !op.field().isBlank() ? op.field().trim() : null);
        if (param == null) {
            throw new IllegalArgumentException("setDataParameter requires name (e.g. Период)");
        }
        boolean use = op.use() != null ? op.use().booleanValue() : true;
        String rawViewMode = (op.viewMode() != null && !op.viewMode().isBlank())
                ? op.viewMode() : op.userSettingAppearance();
        String viewMode = normalizeViewMode(rawViewMode, null);
        boolean needsUserSettingId = "QuickAccess".equals(viewMode) || "Normal".equals(viewMode);
        String settingId = op.userSettingID() != null && !op.userSettingID().isBlank()
                ? op.userSettingID().trim()
                : (needsUserSettingId ? java.util.UUID.randomUUID().toString() : null);
        int[] block = variantSettingsBlock(text, document, op.variant());
        String settingsXml = text.substring(block[0], block[1]);

        StringBuilder item = new StringBuilder();
        item.append("\t\t\t\t<dcscor:item xsi:type=\"dcsset:SettingsParameterValue\">").append(nl);
        item.append("\t\t\t\t\t<dcscor:use>").append(use).append("</dcscor:use>").append(nl);
        item.append("\t\t\t\t\t<dcscor:parameter>").append(escape(param)).append("</dcscor:parameter>").append(nl);
        if (op.value() != null) {
            item.append(formatTypedElement("\t\t\t\t\t", "dcscor:value", op.value(), op.valueType(), nl)).append(nl);
        }
        if (viewMode != null) {
            item.append("\t\t\t\t\t<dcsset:viewMode>").append(viewMode).append("</dcsset:viewMode>").append(nl);
        }
        if (settingId != null) {
            item.append("\t\t\t\t\t<dcsset:userSettingID>").append(escape(settingId)).append("</dcsset:userSettingID>").append(nl);
        }
        item.append("\t\t\t\t</dcscor:item>");
        String itemXml = item.toString();

        Matcher dpBlock = Pattern.compile("(?s)\\t\\t\\t<dcsset:dataParameters(?:/>|>(.*?)</dcsset:dataParameters>)").matcher(settingsXml);
        String updated;
        if (dpBlock.find()) {
            String full = dpBlock.group(0);
            if (full.endsWith("/>")) {
                String wrapped = "\t\t\t<dcsset:dataParameters>" + nl + itemXml + nl + "\t\t\t</dcsset:dataParameters>";
                updated = settingsXml.substring(0, dpBlock.start()) + wrapped + settingsXml.substring(dpBlock.end());
            } else {
                String inside = dpBlock.group(1);
                Matcher existingItem = Pattern.compile("(?s)\\t\\t\\t\\t<dcscor:item xsi:type=\"dcsset:SettingsParameterValue\">"
                        + ".*?<dcscor:parameter>" + Pattern.quote(escape(param)) + "</dcscor:parameter>.*?</dcscor:item>").matcher(inside);
                String newInside;
                if (existingItem.find()) {
                    newInside = inside.substring(0, existingItem.start()) + itemXml + inside.substring(existingItem.end());
                } else {
                    int tailTabs = inside.lastIndexOf("\t\t\t");
                    newInside = (tailTabs >= 0 && inside.substring(tailTabs).isBlank())
                            ? inside.substring(0, tailTabs) + itemXml + nl + "\t\t\t"
                            : inside + nl + itemXml + nl + "\t\t\t";
                }
                updated = settingsXml.substring(0, dpBlock.start(1)) + newInside + settingsXml.substring(dpBlock.end(1));
            }
        } else {
            String wrapped = "\t\t\t<dcsset:dataParameters>" + nl + itemXml + nl + "\t\t\t</dcsset:dataParameters>";
            Matcher anchor = Pattern.compile("\\r?\\n\\t\\t\\t<dcsset:(?:order|conditionalAppearance|outputParameters|item\\b)")
                    .matcher(settingsXml);
            if (anchor.find()) {
                updated = settingsXml.substring(0, anchor.start()) + nl + wrapped + settingsXml.substring(anchor.start());
            } else {
                int closeAt = settingsXml.lastIndexOf("\t\t</dcsset:settings>");
                updated = settingsXml.substring(0, closeAt) + wrapped + nl + settingsXml.substring(closeAt);
            }
        }
        plan.add("set dataParameter " + param + (op.value() != null ? " = " + op.value() : "")
                + (viewMode != null ? " (viewMode=" + viewMode + ")" : ""));
        return text.substring(0, block[0]) + updated + text.substring(block[1]);
    }

    private static String normalizeComparisonType(String raw) {
        if (raw == null || raw.isBlank()) return "Equal";
        return switch (raw.trim().replaceAll("\\s+", "").toLowerCase(Locale.ROOT)) {
            case "equal", "равно", "=" -> "Equal";
            case "notequal", "неравно", "<>" -> "NotEqual";
            case "less", "меньше", "<" -> "Less";
            case "lessorequal", "меньшеилиравно", "<=" -> "LessOrEqual";
            case "greater", "больше", ">" -> "Greater";
            case "greaterorequal", "большеилиравно", ">=" -> "GreaterOrEqual";
            case "inlist", "всписке" -> "InList";
            case "notinlist", "невсписке" -> "NotInList";
            case "inhierarchy", "виерархии" -> "InHierarchy";
            case "notinhierarchy", "невиерархии" -> "NotInHierarchy";
            case "inlistbyhierarchy", "вспискепоиерархии" -> "InListByHierarchy";
            case "notinlistbyhierarchy", "невспискепоиерархии" -> "NotInListByHierarchy";
            case "contains", "содержит" -> "Contains";
            case "notcontains", "несодержит" -> "NotContains";
            case "beginswith", "начинаетсяс" -> "BeginsWith";
            case "notbeginswith", "неначинаетсяс" -> "NotBeginsWith";
            case "filled", "заполнено" -> "Filled";
            case "notfilled", "незаполнено" -> "NotFilled";
            default -> throw new IllegalArgumentException(AllowedValues.unknownValue("comparison", raw,
                    List.of("Equal", "NotEqual", "Less", "LessOrEqual", "Greater", "GreaterOrEqual",
                            "InList", "NotInList", "InHierarchy", "NotInHierarchy",
                            "Contains", "NotContains", "BeginsWith", "NotBeginsWith", "Filled", "NotFilled")));
        };
    }

    private static String normalizeViewMode(String raw, String defaultMode) {
        if (raw == null || raw.isBlank()) return defaultMode;
        return switch (raw.trim().replaceAll("\\s+", "").toLowerCase(Locale.ROOT)) {
            case "quickaccess", "быстрыйдоступ" -> "QuickAccess";
            case "normal", "обычный" -> "Normal";
            case "inaccessible", "недоступный" -> "Inaccessible";
            default -> throw new IllegalArgumentException(AllowedValues.unknownValue("viewMode", raw,
                    List.of("QuickAccess", "Normal", "Inaccessible")));
        };
    }

    private static String formatTypedElement(String indent, String tag, String value, String explicitType, String nl) {
        String vt = explicitType == null ? "" : explicitType.trim().toLowerCase(Locale.ROOT);
        if (vt.isEmpty()) {
            if ("true".equalsIgnoreCase(value) || "false".equalsIgnoreCase(value)) {
                vt = "boolean";
            } else if (value.matches("-?\\d+(\\.\\d+)?")) {
                vt = "number";
            } else if (value.matches("\\d{4}-\\d{2}-\\d{2}(T\\d{2}:\\d{2}:\\d{2})?")) {
                vt = "datetime";
            } else {
                vt = "string";
            }
        }
        return switch (vt) {
            case "boolean", "xs:boolean", "булево" -> indent + "<" + tag + " xsi:type=\"xs:boolean\">"
                    + Boolean.parseBoolean(value) + "</" + tag + ">";
            case "number", "decimal", "xs:decimal", "число" -> indent + "<" + tag + " xsi:type=\"xs:decimal\">"
                    + escape(value.trim()) + "</" + tag + ">";
            case "date", "datetime", "xs:datetime", "дата", "датавремя" -> {
                String iso = value.trim().contains("T") ? value.trim() : value.trim() + "T00:00:00";
                yield indent + "<" + tag + " xsi:type=\"xs:dateTime\">" + escape(iso) + "</" + tag + ">";
            }
            case "standardperiod", "v8:standardperiod", "стандартныйпериод" -> {
                String variant = value.isBlank() ? "Custom" : value.trim();
                yield indent + "<" + tag + " xsi:type=\"v8:StandardPeriod\">" + nl
                        + indent + "\t<v8:variant xsi:type=\"v8:StandardPeriodVariant\">" + escape(variant) + "</v8:variant>" + nl
                        + indent + "</" + tag + ">";
            }
            default -> indent + "<" + tag + " xsi:type=\"xs:string\">" + escape(value) + "</" + tag + ">";
        };
    }

    private static String addGrouping(String text, Document document, Operation op, String nl, List<String> plan) {
        ensureSettingsNamespace(document, "dcsset");
        List<String> groupFields = resolveFieldList(op);
        int[] block = variantSettingsBlock(text, document, op.variant());
        String settingsXml = text.substring(block[0], block[1]);

        if (op.parentGroup() != null && !op.parentGroup().isBlank()) {
            String parentField = op.parentGroup().trim();
            String marker = "<dcsset:field>" + escape(parentField) + "</dcsset:field>";
            int fieldPos = settingsXml.indexOf(marker);
            if (fieldPos < 0) {
                throw new IllegalArgumentException("parentGroup not found in settingsVariant: " + parentField);
            }
            // Locate the closing </dcsset:item> of the enclosing StructureItemGroup
            int openGroup = settingsXml.lastIndexOf("<dcsset:item xsi:type=\"dcsset:StructureItemGroup\">", fieldPos);
            if (openGroup < 0) {
                throw new IllegalArgumentException("enclosing StructureItemGroup not found for parentGroup: " + parentField);
            }
            int lineStart = settingsXml.lastIndexOf('\n', openGroup) + 1;
            String parentIndent = leadingTabs(settingsXml, lineStart);
            int closeGroup = findMatchingItemClose(settingsXml, openGroup);
            if (closeGroup < 0) throw layout();
            int insertPos = settingsXml.lastIndexOf('\n', closeGroup);
            if (insertPos < 0) insertPos = closeGroup;
            String childIndent = parentIndent + "\t";
            String childXml = nl + buildGroupXml(groupFields, op.includeDetails(), childIndent, nl);
            String updated = settingsXml.substring(0, insertPos) + childXml + settingsXml.substring(insertPos);
            plan.add("add nested grouping " + (groupFields.isEmpty() ? "(detailed records)" : String.join(", ", groupFields))
                    + " under " + parentField);
            return text.substring(0, block[0]) + updated + text.substring(block[1]);
        }

        String updated = settingsXml;
        if (op.replaceStructure()) {
            // Strip top-level <dcsset:item ...> blocks directly under <dcsset:settings>
            updated = stripTopLevelStructureItems(updated);
        }
        String newGroup = buildGroupXml(groupFields, op.includeDetails(), "\t\t\t", nl);
        int closeAt = updated.lastIndexOf("\t\t</dcsset:settings>");
        if (closeAt < 0) throw layout();
        updated = updated.substring(0, closeAt) + newGroup + nl + updated.substring(closeAt);
        plan.add((op.replaceStructure() ? "replace structure with grouping " : "add grouping ")
                + (groupFields.isEmpty() ? "(detailed records)" : String.join(", ", groupFields))
                + (op.includeDetails() ? " + detailed records" : ""));
        return text.substring(0, block[0]) + updated + text.substring(block[1]);
    }

    private static String buildGroupXml(List<String> groupFields, boolean includeDetails, String indent, String nl) {
        StringBuilder sb = new StringBuilder();
        sb.append(indent).append("<dcsset:item xsi:type=\"dcsset:StructureItemGroup\">").append(nl);
        if (!groupFields.isEmpty()) {
            sb.append(indent).append("\t<dcsset:groupItems>").append(nl);
            for (String f : groupFields) {
                sb.append(indent).append("\t\t<dcsset:item xsi:type=\"dcsset:GroupItemField\">").append(nl);
                sb.append(indent).append("\t\t\t<dcsset:field>").append(escape(f)).append("</dcsset:field>").append(nl);
                sb.append(indent).append("\t\t\t<dcsset:groupType>Items</dcsset:groupType>").append(nl);
                sb.append(indent).append("\t\t\t<dcsset:periodAdditionType>None</dcsset:periodAdditionType>").append(nl);
                sb.append(indent).append("\t\t\t<dcsset:periodAdditionBegin xsi:type=\"xs:dateTime\">0001-01-01T00:00:00</dcsset:periodAdditionBegin>").append(nl);
                sb.append(indent).append("\t\t\t<dcsset:periodAdditionEnd xsi:type=\"xs:dateTime\">0001-01-01T00:00:00</dcsset:periodAdditionEnd>").append(nl);
                sb.append(indent).append("\t\t</dcsset:item>").append(nl);
            }
            sb.append(indent).append("\t</dcsset:groupItems>").append(nl);
        }
        sb.append(indent).append("\t<dcsset:order>").append(nl);
        sb.append(indent).append("\t\t<dcsset:item xsi:type=\"dcsset:OrderItemAuto\"/>").append(nl);
        sb.append(indent).append("\t</dcsset:order>").append(nl);
        sb.append(indent).append("\t<dcsset:selection>").append(nl);
        sb.append(indent).append("\t\t<dcsset:item xsi:type=\"dcsset:SelectedItemAuto\"/>").append(nl);
        sb.append(indent).append("\t</dcsset:selection>").append(nl);
        if (includeDetails && !groupFields.isEmpty()) {
            sb.append(buildGroupXml(List.of(), false, indent + "\t", nl)).append(nl);
        }
        sb.append(indent).append("</dcsset:item>");
        return sb.toString();
    }

    private static String stripTopLevelStructureItems(String settingsXml) {
        StringBuilder out = new StringBuilder();
        int cursor = 0;
        Pattern open = Pattern.compile("\\r?\\n\\t\\t\\t<dcsset:item\\b[^>]*>");
        Matcher m = open.matcher(settingsXml);
        while (m.find(cursor)) {
            int tagStart = m.start();
            int tagOpen = settingsXml.indexOf("<dcsset:item", tagStart);
            int close = findMatchingItemClose(settingsXml, tagOpen);
            if (close < 0) break;
            out.append(settingsXml, cursor, tagStart);
            cursor = close;
        }
        out.append(settingsXml, cursor, settingsXml.length());
        return out.toString();
    }

    private static int findMatchingItemClose(String xml, int openTagStart) {
        Pattern tag = Pattern.compile("<(/?)dcsset:item\\b[^>]*?(/?)>");
        Matcher m = tag.matcher(xml);
        int depth = 0;
        int pos = openTagStart;
        while (m.find(pos)) {
            boolean closing = "/".equals(m.group(1));
            boolean selfClosing = "/".equals(m.group(2));
            if (closing) {
                depth--;
                if (depth == 0) return m.end();
            } else if (!selfClosing) {
                depth++;
            } else if (depth == 0) {
                return m.end();
            }
            pos = m.end();
        }
        return -1;
    }

    private static String leadingTabs(String text, int lineStart) {
        int i = lineStart;
        while (i < text.length() && text.charAt(i) == '\t') i++;
        return text.substring(lineStart, i);
    }

    private static List<String> resolveFieldList(Operation op) {
        List<String> out = new ArrayList<>();
        if (op.fields() != null) {
            for (String f : op.fields()) {
                if (f != null && !f.isBlank()) out.add(f.trim());
            }
        }
        if (out.isEmpty()) {
            String single = op.field() != null && !op.field().isBlank() ? op.field()
                    : (op.dataPath() != null && !op.dataPath().isBlank() ? op.dataPath() : null);
            if (single != null) {
                for (String part : single.split(",")) {
                    if (!part.isBlank()) out.add(part.trim());
                }
            }
        }
        return out;
    }

    /** A parameter type in the grammar the bridge uses elsewhere, as the schema writes it. */
    record ValueType(String kind, String display, List<String> valueType, List<String> value) {
        private static final Pattern STRING = Pattern.compile("(?iu)(string|строка)(\\((\\d+)\\))?");
        private static final Pattern NUMBER = Pattern.compile("(?iu)(number|число)(\\((\\d+)\\s*(,\\s*(\\d+))?\\))?");

        List<String> valueLines(String rawValue) {
            if (rawValue == null) {
                return value;
            }
            return switch (kind) {
                case "string" -> rawValue.isEmpty()
                        ? List.of("<value xsi:type=\"xs:string\"/>")
                        : List.of("<value xsi:type=\"xs:string\">" + escape(rawValue) + "</value>");
                case "number" -> {
                    String trimmed = rawValue.trim();
                    if (trimmed.isEmpty()) yield value;
                    if (!trimmed.matches("-?\\d+(\\.\\d+)?")) {
                        throw new IllegalArgumentException("defaultValue for " + display + " must be a number: " + rawValue);
                    }
                    yield List.of("<value xsi:type=\"xs:decimal\">" + escape(trimmed) + "</value>");
                }
                case "date" -> {
                    String trimmed = rawValue.trim();
                    if (trimmed.isEmpty()) yield value;
                    String iso = trimmed.contains("T") ? trimmed : trimmed + "T00:00:00";
                    yield List.of("<value xsi:type=\"xs:dateTime\">" + escape(iso) + "</value>");
                }
                case "boolean" -> {
                    String trimmed = rawValue.trim().toLowerCase(Locale.ROOT);
                    if (trimmed.isEmpty()) yield value;
                    String normalized = switch (trimmed) {
                        case "true", "истина" -> "true";
                        case "false", "ложь" -> "false";
                        default -> throw new IllegalArgumentException(
                                "defaultValue for Boolean must be true/false: " + rawValue);
                    };
                    yield List.of("<value xsi:type=\"xs:boolean\">" + normalized + "</value>");
                }
                case "standardPeriod" -> {
                    String trimmed = rawValue.trim();
                    if (trimmed.isEmpty() || "Custom".equalsIgnoreCase(trimmed)) yield value;
                    yield List.of("<value xsi:type=\"v8:StandardPeriod\">",
                            "\t<v8:variant xsi:type=\"v8:StandardPeriodVariant\">" + escape(trimmed) + "</v8:variant>",
                            "</value>");
                }
                default -> value;
            };
        }

        static ValueType parse(String raw) {
            String type = raw == null || raw.isBlank() ? "String" : raw.trim();
            Matcher string = STRING.matcher(type);
            if (string.matches()) {
                String length = string.group(3) == null ? "0" : string.group(3);
                return new ValueType("string", "String(" + length + ")", List.of("<valueType>", "\t<v8:Type>xs:string</v8:Type>",
                        "\t<v8:StringQualifiers>", "\t\t<v8:Length>" + length + "</v8:Length>",
                        "\t\t<v8:AllowedLength>Variable</v8:AllowedLength>", "\t</v8:StringQualifiers>", "</valueType>"),
                        List.of("<value xsi:type=\"xs:string\"/>"));
            }
            Matcher number = NUMBER.matcher(type);
            if (number.matches()) {
                String digits = number.group(3) == null ? "10" : number.group(3);
                String fraction = number.group(5) == null ? "0" : number.group(5);
                if (Integer.parseInt(fraction) > Integer.parseInt(digits)) {
                    throw new IllegalArgumentException("fraction digits exceed digits: " + type);
                }
                return new ValueType("number", "Number(" + digits + "," + fraction + ")", List.of("<valueType>",
                        "\t<v8:Type>xs:decimal</v8:Type>", "\t<v8:NumberQualifiers>", "\t\t<v8:Digits>" + digits + "</v8:Digits>",
                        "\t\t<v8:FractionDigits>" + fraction + "</v8:FractionDigits>", "\t\t<v8:AllowedSign>Any</v8:AllowedSign>",
                        "\t</v8:NumberQualifiers>", "</valueType>"), List.of("<value xsi:type=\"xs:decimal\">0</value>"));
            }
            switch (type.toLowerCase(Locale.ROOT)) {
                case "date", "дата", "datetime", "датавремя" -> {
                    boolean time = type.toLowerCase(Locale.ROOT).endsWith("time") || type.toLowerCase(Locale.ROOT).endsWith("время");
                    String fractions = time ? "DateTime" : "Date";
                    return new ValueType("date", fractions, List.of("<valueType>", "\t<v8:Type>xs:dateTime</v8:Type>",
                            "\t<v8:DateQualifiers>", "\t\t<v8:DateFractions>" + fractions + "</v8:DateFractions>",
                            "\t</v8:DateQualifiers>", "</valueType>"),
                            List.of("<value xsi:type=\"xs:dateTime\">0001-01-01T00:00:00</value>"));
                }
                case "boolean", "булево" -> {
                    return new ValueType("boolean", "Boolean", List.of("<valueType>", "\t<v8:Type>xs:boolean</v8:Type>", "</valueType>"),
                            List.of("<value xsi:type=\"xs:boolean\">false</value>"));
                }
                case "standardperiod", "стандартныйпериод" -> {
                    return new ValueType("standardPeriod", "StandardPeriod", List.of("<valueType>", "\t<v8:Type>v8:StandardPeriod</v8:Type>",
                            "</valueType>"), List.of("<value xsi:type=\"v8:StandardPeriod\">",
                            "\t<v8:variant xsi:type=\"v8:StandardPeriodVariant\">Custom</v8:variant>",
                            "\t<v8:startDate>0001-01-01T00:00:00</v8:startDate>",
                            "\t<v8:endDate>0001-01-01T00:00:00</v8:endDate>", "</value>"));
                }
                default -> throw new IllegalArgumentException(AllowedValues.unknownValue("type", type,
                        List.of("String(N)", "Number(D,F)", "Date", "DateTime", "Boolean", "StandardPeriod")));
            }
        }
    }

    private static String title(String indent, String text, String nl) {
        return indent + "<title xsi:type=\"v8:LocalStringType\">" + nl
                + indent + "\t<v8:item>" + nl
                + indent + "\t\t<v8:lang>ru</v8:lang>" + nl
                + indent + "\t\t<v8:content>" + escape(text) + "</v8:content>" + nl
                + indent + "\t</v8:item>" + nl
                + indent + "</title>";
    }

    private static Document parse(String text) {
        try {
            DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
            factory.setNamespaceAware(true);
            factory.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
            factory.setExpandEntityReferences(false);
            Document document = factory.newDocumentBuilder().parse(DcsCheck.xmlInput(text));
            Element root = document.getDocumentElement();
            if (!ROOT.equals(root.getLocalName()) || !SCHEMA_NS.equals(root.getNamespaceURI())) {
                throw new IllegalArgumentException("the template is not a data composition schema: root " + root.getNodeName());
            }
            for (String prefix : List.of("v8", "xs", "xsi")) {
                if (root.lookupNamespaceURI(prefix) == null) {
                    throw new IllegalArgumentException("the schema root does not declare the " + prefix + " prefix");
                }
            }
            return document;
        } catch (IllegalArgumentException refusal) {
            throw refusal;
        } catch (Exception malformed) {
            throw new IllegalArgumentException("the schema is not well-formed XML: " + malformed.getMessage());
        }
    }

    private static List<Element> children(Element parent, String localName) {
        List<Element> result = new ArrayList<>();
        for (Node node = parent.getFirstChild(); node != null; node = node.getNextSibling()) {
            if (node instanceof Element element && localName.equals(element.getLocalName())) result.add(element);
        }
        return result;
    }

    private static String childText(Element parent, String localName) {
        List<Element> found = children(parent, localName);
        return found.isEmpty() ? "" : found.get(0).getTextContent().trim();
    }

    private static String required(String value, String name) {
        if (value == null || value.isBlank()) throw new IllegalArgumentException(name + " is required");
        return value.trim();
    }

    private static IllegalArgumentException layout() {
        return new IllegalArgumentException("the schema is not in the designer layout (one tab per level), "
                + "so the addition has no place to go; change it with edt_replace_dcs");
    }

    static String escape(String text) {
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;");
    }
}
