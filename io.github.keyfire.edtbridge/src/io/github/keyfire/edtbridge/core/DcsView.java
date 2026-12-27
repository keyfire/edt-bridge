/*
 * edt-bridge - a 1C:EDT bridge that exposes the live EDT model over MCP.
 * Copyright 2026 edt-bridge contributors.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 */
package io.github.keyfire.edtbridge.core;

import java.io.StringReader;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.xml.parsers.DocumentBuilderFactory;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.Node;
import org.xml.sax.InputSource;

/**
 * Structured, token-efficient projection of a 1C DataCompositionSchema (or DynamicList Settings) XML.
 * Uses only standard JDK types so core stays zero-dependency and Gson serializes the result directly.
 */
public final class DcsView {
    private static final String XSI_NS = "http://www.w3.org/2001/XMLSchema-instance";

    public static final Set<String> VALID_SECTIONS = Set.of(
            "xml", "summary", "datasets", "query", "fields",
            "resources", "calculatedFields", "parameters", "settings");

    private DcsView() { }

    public static String normalizeSection(String raw) {
        if (raw == null || raw.isBlank()) return "xml";
        String trimmed = raw.trim();
        for (String s : VALID_SECTIONS) {
            if (s.equalsIgnoreCase(trimmed)) return s;
        }
        throw new IllegalArgumentException(
                "Unsupported section '" + raw + "'. Valid values: "
                        + "xml, summary, datasets, query, fields, resources, calculatedFields, parameters, settings.");
    }

    public static Map<String, Object> extract(String xmlText, String section, String dataSetFilter) throws Exception {
        String norm = normalizeSection(section);
        Document doc = parse(xmlText);
        Element root = doc.getDocumentElement();
        String rootName = localName(root);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("section", norm);
        out.put("root", rootName);

        if ("Settings".equals(rootName)) {
            out.put("settings", parseSettingsBlock(root));
            return out;
        }

        if ("summary".equals(norm)) {
            out.put("dataSources", parseDataSources(root));
            out.put("dataSets", parseDataSets(root, dataSetFilter, false));
            out.put("resources", parseResources(root));
            out.put("calculatedFields", parseCalculatedFields(root));
            out.put("parameters", parseParameters(root));
            out.put("settingsVariants", parseVariants(root));
        } else if ("datasets".equals(norm) || "query".equals(norm)) {
            out.put("dataSets", parseDataSets(root, dataSetFilter, true));
        } else if ("fields".equals(norm)) {
            out.put("fields", parseFields(root, dataSetFilter));
        } else if ("resources".equals(norm)) {
            out.put("resources", parseResources(root));
        } else if ("calculatedFields".equals(norm)) {
            out.put("calculatedFields", parseCalculatedFields(root));
        } else if ("parameters".equals(norm)) {
            out.put("parameters", parseParameters(root));
        } else if ("settings".equals(norm)) {
            out.put("settingsVariants", parseVariants(root));
        }
        return out;
    }

    private static Document parse(String xmlText) throws Exception {
        if (xmlText == null || xmlText.isBlank()) {
            throw new IllegalArgumentException("Schema text is empty");
        }
        String clean = xmlText.startsWith("\uFEFF") ? xmlText.substring(1) : xmlText;
        DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
        factory.setNamespaceAware(true);
        factory.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
        factory.setExpandEntityReferences(false);
        var builder = factory.newDocumentBuilder();
        builder.setErrorHandler(null);
        return builder.parse(new InputSource(new StringReader(clean)));
    }

    private static List<Map<String, Object>> parseDataSources(Element root) {
        List<Map<String, Object>> arr = new ArrayList<>();
        for (Element ds : childrenByLocal(root, "dataSource")) {
            Map<String, Object> o = new LinkedHashMap<>();
            o.put("name", childText(ds, "name"));
            String kind = childText(ds, "dataSourceType");
            if (!kind.isEmpty()) o.put("type", kind);
            arr.add(o);
        }
        return arr;
    }

    private static List<Map<String, Object>> parseDataSets(Element root, String filter, boolean includeQuery) {
        List<Map<String, Object>> arr = new ArrayList<>();
        for (Element set : childrenByLocal(root, "dataSet")) {
            String name = childText(set, "name");
            if (filter != null && !filter.isBlank() && !filter.equalsIgnoreCase(name)) {
                continue;
            }
            Map<String, Object> o = new LinkedHashMap<>();
            o.put("name", name);
            String xsiType = set.getAttributeNS(XSI_NS, "type");
            if (!xsiType.isEmpty()) o.put("type", stripPrefix(xsiType));
            String source = childText(set, "dataSource");
            if (!source.isEmpty()) o.put("dataSource", source);
            List<Element> fieldEls = childrenByLocal(set, "field");
            o.put("fieldCount", fieldEls.size());
            String query = childText(set, "query");
            if (!query.isEmpty()) {
                o.put("queryLines", query.split("\\R", -1).length);
                if (includeQuery) {
                    o.put("query", query);
                } else {
                    String preview = query.trim().replaceAll("\\s+", " ");
                    o.put("queryPreview", preview.length() > 160 ? preview.substring(0, 160) + "..." : preview);
                }
            }
            List<Element> nested = childrenByLocal(set, "item");
            if (!nested.isEmpty()) {
                List<String> sub = new ArrayList<>();
                for (Element item : nested) {
                    String subName = childText(item, "name");
                    if (!subName.isEmpty()) sub.add(subName);
                }
                if (!sub.isEmpty()) o.put("items", sub);
            }
            arr.add(o);
        }
        return arr;
    }

    private static List<Map<String, Object>> parseFields(Element root, String filter) {
        List<Map<String, Object>> arr = new ArrayList<>();
        for (Element set : childrenByLocal(root, "dataSet")) {
            String name = childText(set, "name");
            if (filter != null && !filter.isBlank() && !filter.equalsIgnoreCase(name)) {
                continue;
            }
            for (Element f : childrenByLocal(set, "field")) {
                arr.add(parseFieldElement(f, name));
            }
        }
        return arr;
    }

    private static Map<String, Object> parseFieldElement(Element f, String dataSetName) {
        Map<String, Object> o = new LinkedHashMap<>();
        if (dataSetName != null && !dataSetName.isEmpty()) o.put("dataSet", dataSetName);
        o.put("dataPath", childText(f, "dataPath"));
        String field = childText(f, "field");
        if (!field.isEmpty()) o.put("field", field);
        String title = localizedContent(firstChild(f, "title"));
        if (!title.isEmpty()) o.put("title", title);
        String format = extractAppearanceParam(f, "Формат");
        if (!format.isEmpty()) o.put("format", format);
        String width = extractAppearanceParam(f, "МаксимальнаяШирина");
        if (!width.isEmpty()) o.put("maxWidth", width);
        Element role = firstChild(f, "role");
        if (role != null) {
            List<String> roles = new ArrayList<>();
            for (Element rc : childElements(role)) {
                if ("true".equalsIgnoreCase(rc.getTextContent().trim())) roles.add(localName(rc));
            }
            if (!roles.isEmpty()) o.put("role", String.join(",", roles));
        }
        Element restr = firstChild(f, "useRestriction");
        if (restr != null) {
            List<String> rlist = new ArrayList<>();
            for (Element rc : childElements(restr)) {
                if ("true".equalsIgnoreCase(rc.getTextContent().trim())) rlist.add(localName(rc));
            }
            if (!rlist.isEmpty()) o.put("useRestriction", String.join(",", rlist));
        }
        return o;
    }

    private static List<Map<String, Object>> parseResources(Element root) {
        List<Map<String, Object>> arr = new ArrayList<>();
        for (Element tf : childrenByLocal(root, "totalField")) {
            Map<String, Object> o = new LinkedHashMap<>();
            o.put("dataPath", childText(tf, "dataPath"));
            o.put("expression", childText(tf, "expression"));
            arr.add(o);
        }
        return arr;
    }

    private static List<Map<String, Object>> parseCalculatedFields(Element root) {
        List<Map<String, Object>> arr = new ArrayList<>();
        for (Element cf : childrenByLocal(root, "calculatedField")) {
            Map<String, Object> o = new LinkedHashMap<>();
            o.put("dataPath", childText(cf, "dataPath"));
            o.put("expression", childText(cf, "expression"));
            String title = localizedContent(firstChild(cf, "title"));
            if (!title.isEmpty()) o.put("title", title);
            String format = extractAppearanceParam(cf, "Формат");
            if (!format.isEmpty()) o.put("format", format);
            arr.add(o);
        }
        return arr;
    }

    private static List<Map<String, Object>> parseParameters(Element root) {
        List<Map<String, Object>> arr = new ArrayList<>();
        for (Element p : childrenByLocal(root, "parameter")) {
            Map<String, Object> o = new LinkedHashMap<>();
            o.put("name", childText(p, "name"));
            String title = localizedContent(firstChild(p, "title"));
            if (!title.isEmpty()) o.put("title", title);
            Element vt = firstChild(p, "valueType");
            if (vt != null) {
                List<String> types = new ArrayList<>();
                for (Element t : childrenByLocal(vt, "Type")) {
                    String txt = t.getTextContent().trim();
                    if (!txt.isEmpty()) types.add(stripPrefix(txt));
                }
                if (!types.isEmpty()) o.put("type", String.join("|", types));
            }
            Element val = firstChild(p, "value");
            if (val != null) {
                String valSummary = summarizeParamValue(val);
                if (!valSummary.isEmpty()) o.put("value", valSummary);
            }
            String restr = childText(p, "useRestriction");
            if (!restr.isEmpty()) o.put("useRestriction", Boolean.parseBoolean(restr));
            String avail = childText(p, "availableAsField");
            if (!avail.isEmpty()) o.put("availableAsField", Boolean.parseBoolean(avail));
            arr.add(o);
        }
        return arr;
    }

    private static List<Map<String, Object>> parseVariants(Element root) {
        List<Map<String, Object>> arr = new ArrayList<>();
        for (Element v : childrenByLocal(root, "settingsVariant")) {
            Map<String, Object> o = new LinkedHashMap<>();
            o.put("name", childText(v, "name"));
            String pres = localizedContent(firstChild(v, "presentation"));
            if (!pres.isEmpty()) o.put("presentation", pres);
            Element settings = firstChild(v, "settings");
            if (settings != null) o.put("settings", parseSettingsBlock(settings));
            arr.add(o);
        }
        return arr;
    }

    private static Map<String, Object> parseSettingsBlock(Element settings) {
        Map<String, Object> o = new LinkedHashMap<>();
        Element sel = firstChild(settings, "selection");
        if (sel != null) {
            List<String> items = parseSelectionItems(sel);
            if (!items.isEmpty()) o.put("selection", items);
        }
        Element filt = firstChild(settings, "filter");
        if (filt != null) {
            List<Map<String, Object>> items = parseFilterItems(filt);
            if (!items.isEmpty()) o.put("filter", items);
        }
        Element dp = firstChild(settings, "dataParameters");
        if (dp != null) {
            List<Map<String, Object>> items = parseDataParamItems(dp);
            if (!items.isEmpty()) o.put("dataParameters", items);
        }
        Element ord = firstChild(settings, "order");
        if (ord != null) {
            List<String> items = parseOrderItems(ord);
            if (!items.isEmpty()) o.put("order", items);
        }
        Element op = firstChild(settings, "outputParameters");
        if (op != null) {
            List<Map<String, Object>> items = parseDataParamItems(op);
            if (!items.isEmpty()) o.put("outputParameters", items);
        }
        Element ca = firstChild(settings, "conditionalAppearance");
        if (ca != null) o.put("conditionalAppearanceCount", childrenByLocal(ca, "item").size());
        List<Element> structItems = childrenByLocal(settings, "item");
        if (!structItems.isEmpty()) {
            List<Map<String, Object>> struct = new ArrayList<>();
            for (Element it : structItems) struct.add(parseStructureItem(it, 0));
            o.put("structure", struct);
        }
        return o;
    }

    private static Map<String, Object> parseStructureItem(Element item, int depth) {
        Map<String, Object> o = new LinkedHashMap<>();
        String xsiType = stripPrefix(item.getAttributeNS(XSI_NS, "type"));
        if (!xsiType.isEmpty()) o.put("type", xsiType);
        String name = childText(item, "name");
        if (!name.isEmpty()) o.put("name", name);
        Element groupItems = firstChild(item, "groupItems");
        if (groupItems != null) {
            List<String> gf = new ArrayList<>();
            for (Element gi : childrenByLocal(groupItems, "item")) {
                String f = childText(gi, "field");
                if (!f.isEmpty()) gf.add(f);
            }
            if (!gf.isEmpty()) o.put("groupFields", gf);
            else if ("StructureItemGroup".equals(xsiType)) o.put("detailedRecords", true);
        } else if ("StructureItemGroup".equals(xsiType)) {
            o.put("detailedRecords", true);
        }
        Element sel = firstChild(item, "selection");
        if (sel != null) {
            List<String> si = parseSelectionItems(sel);
            if (!si.isEmpty()) o.put("selection", si);
        }
        Element ord = firstChild(item, "order");
        if (ord != null) {
            List<String> oi = parseOrderItems(ord);
            if (!oi.isEmpty()) o.put("order", oi);
        }
        if (depth < 6) {
            for (String branch : new String[] { "item", "row", "column" }) {
                List<Element> kids = childrenByLocal(item, branch);
                if (!kids.isEmpty()) {
                    List<Map<String, Object>> arr = new ArrayList<>();
                    for (Element kid : kids) arr.add(parseStructureItem(kid, depth + 1));
                    o.put(branch + "s", arr);
                }
            }
        }
        return o;
    }

    private static List<String> parseSelectionItems(Element sel) {
        List<String> arr = new ArrayList<>();
        for (Element it : childrenByLocal(sel, "item")) {
            String xsiType = stripPrefix(it.getAttributeNS(XSI_NS, "type"));
            String f = childText(it, "field");
            if (!f.isEmpty()) arr.add(f);
            else if (!xsiType.isEmpty()) arr.add(xsiType);
        }
        return arr;
    }

    private static List<Map<String, Object>> parseFilterItems(Element filt) {
        List<Map<String, Object>> arr = new ArrayList<>();
        for (Element it : childrenByLocal(filt, "item")) {
            Map<String, Object> o = new LinkedHashMap<>();
            String left = childText(it, "left");
            String cmp = childText(it, "comparisonType");
            String right = childText(it, "right");
            String use = childText(it, "use");
            if (!left.isEmpty()) o.put("left", left);
            if (!cmp.isEmpty()) o.put("comparison", cmp);
            if (!right.isEmpty()) o.put("right", right);
            if (!use.isEmpty()) o.put("use", Boolean.parseBoolean(use));
            if (!childText(it, "userSettingID").isEmpty()) o.put("userSetting", true);
            arr.add(o);
        }
        return arr;
    }

    private static List<String> parseOrderItems(Element ord) {
        List<String> arr = new ArrayList<>();
        for (Element it : childrenByLocal(ord, "item")) {
            String f = childText(it, "field");
            String dir = childText(it, "orderType");
            String xsiType = stripPrefix(it.getAttributeNS(XSI_NS, "type"));
            if (!f.isEmpty()) arr.add(dir.isEmpty() ? f : (f + " " + dir));
            else if (!xsiType.isEmpty()) arr.add(xsiType);
        }
        return arr;
    }

    private static List<Map<String, Object>> parseDataParamItems(Element dp) {
        List<Map<String, Object>> arr = new ArrayList<>();
        for (Element it : childrenByLocal(dp, "item")) {
            Map<String, Object> o = new LinkedHashMap<>();
            String param = childText(it, "parameter");
            if (!param.isEmpty()) o.put("parameter", param);
            Element val = firstChild(it, "value");
            if (val != null) {
                String v = summarizeParamValue(val);
                if (!v.isEmpty()) o.put("value", v);
            }
            String use = childText(it, "use");
            if (!use.isEmpty()) o.put("use", Boolean.parseBoolean(use));
            if (!childText(it, "userSettingID").isEmpty()) o.put("userSetting", true);
            arr.add(o);
        }
        return arr;
    }

    private static String summarizeParamValue(Element val) {
        String variant = childText(val, "variant");
        if (!variant.isEmpty()) {
            String start = childText(val, "startDate");
            String end = childText(val, "endDate");
            if (!start.isEmpty() || !end.isEmpty()) return variant + "(" + start + ".." + end + ")";
            return variant;
        }
        String loc = localizedContent(val);
        if (!loc.isEmpty()) return loc;
        return val.getTextContent().trim().replaceAll("\\s+", " ");
    }

    private static String extractAppearanceParam(Element fieldEl, String paramName) {
        Element app = firstChild(fieldEl, "appearance");
        if (app == null) return "";
        for (Element it : childrenByLocal(app, "item")) {
            if (paramName.equals(childText(it, "parameter"))) {
                Element v = firstChild(it, "value");
                return v != null ? summarizeParamValue(v) : "";
            }
        }
        return "";
    }

    private static String localizedContent(Element parent) {
        if (parent == null) return "";
        String fallback = "";
        for (Element it : childrenByLocal(parent, "item")) {
            String lang = childText(it, "lang");
            String content = childText(it, "content");
            if (content.isEmpty()) continue;
            if ("ru".equalsIgnoreCase(lang)) return content;
            if (fallback.isEmpty()) fallback = content;
        }
        return fallback;
    }

    private static String stripPrefix(String qname) {
        if (qname == null) return "";
        int idx = qname.indexOf(':');
        return idx >= 0 ? qname.substring(idx + 1) : qname;
    }

    private static String localName(Element el) {
        return el.getLocalName() != null ? el.getLocalName() : el.getNodeName();
    }

    private static List<Element> childElements(Element parent) {
        List<Element> list = new ArrayList<>();
        for (Node n = parent.getFirstChild(); n != null; n = n.getNextSibling()) {
            if (n instanceof Element e) list.add(e);
        }
        return list;
    }

    private static List<Element> childrenByLocal(Element parent, String local) {
        List<Element> list = new ArrayList<>();
        for (Node n = parent.getFirstChild(); n != null; n = n.getNextSibling()) {
            if (n instanceof Element e && local.equals(localName(e))) list.add(e);
        }
        return list;
    }

    private static Element firstChild(Element parent, String local) {
        for (Node n = parent.getFirstChild(); n != null; n = n.getNextSibling()) {
            if (n instanceof Element e && local.equals(localName(e))) return e;
        }
        return null;
    }

    private static String childText(Element parent, String local) {
        Element el = firstChild(parent, local);
        return el == null ? "" : el.getTextContent().trim();
    }
}
