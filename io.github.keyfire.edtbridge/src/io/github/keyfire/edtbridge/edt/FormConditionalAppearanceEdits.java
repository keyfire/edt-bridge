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
package io.github.keyfire.edtbridge.edt;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import com._1c.g5.v8.dt.dcs.model.core.DataCompositionAppearance;
import com._1c.g5.v8.dt.dcs.model.core.DataCompositionField;
import com._1c.g5.v8.dt.dcs.model.core.DataCompositionParameter;
import com._1c.g5.v8.dt.dcs.model.core.DataCompositionParameterValue;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionAppearanceField;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionAppearanceFields;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionComparisonType;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionConditionalAppearance;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionConditionalAppearanceItem;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionFilter;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionFilterItem;
import com._1c.g5.v8.dt.dcs.model.settings.DcsFactory;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.mcore.BooleanValue;
import com._1c.g5.v8.dt.mcore.ColorDef;
import com._1c.g5.v8.dt.mcore.ColorValue;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.NumberValue;
import com._1c.g5.v8.dt.mcore.StringValue;
import com._1c.g5.v8.dt.mcore.StyleColor;
import com._1c.g5.v8.dt.mcore.Value;
import com._1c.g5.v8.dt.mcore.util.CompositeId;
import io.github.keyfire.edtbridge.core.AllowedValues;

/** Validated declarative {@code conditionalAppearance} edits for managed forms. */
final class FormConditionalAppearanceEdits {
    private static final Pattern HEX_RGB = Pattern.compile("^#?([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})$");
    private static final Set<String> COLOR_PARAMS = Set.of("TextColor", "BackColor", "ЦветТекста", "ЦветФона");
    private static final Set<String> VALUELESS_COMPARISONS = Set.of("Filled", "NotFilled");

    record FilterSpec(String field, DataCompositionComparisonType comparison, Object value, boolean hasValue, boolean use) { }
    record ParamSpec(String parameter, Object value) { }
    record RuleSpec(boolean use, List<String> fields, List<FilterSpec> filter, List<ParamSpec> appearance) { }

    private FormConditionalAppearanceEdits() { }

    static List<RuleSpec> parse(Object raw) {
        if (!(raw instanceof List<?> list)) {
            throw new IllegalArgumentException("conditionalAppearance must be an array of rule objects");
        }
        List<RuleSpec> rules = new ArrayList<>();
        for (int i = 0; i < list.size(); i++) {
            Object elem = list.get(i);
            if (!(elem instanceof Map<?, ?> map)) {
                throw new IllegalArgumentException("conditionalAppearance[" + i + "] must be an object");
            }
            boolean use = true;
            if (map.containsKey("use")) {
                if (!(map.get("use") instanceof Boolean b)) {
                    throw new IllegalArgumentException("conditionalAppearance[" + i + "].use must be boolean");
                }
                use = b.booleanValue();
            }
            List<String> fields = parseFields(map.get("fields"), i);
            List<FilterSpec> filter = parseFilter(map.get("filter"), i);
            List<ParamSpec> appearance = parseAppearance(map.get("appearance"), i);
            rules.add(new RuleSpec(use, fields, filter, appearance));
        }
        return rules;
    }

    static void apply(Form form, List<RuleSpec> rules) {
        DataCompositionConditionalAppearance ca = form.getConditionalAppearance();
        if (rules.isEmpty()) {
            if (ca != null) {
                ca.getItems().clear();
            }
            return;
        }
        if (ca == null) {
            ca = DcsFactory.eINSTANCE.createDataCompositionConditionalAppearance();
            form.setConditionalAppearance(ca);
        }
        ca.getItems().clear();
        for (RuleSpec rule : rules) {
            DataCompositionConditionalAppearanceItem item = DcsFactory.eINSTANCE.createDataCompositionConditionalAppearanceItem();
            item.setUse(rule.use());
            DataCompositionAppearanceFields sel = DcsFactory.eINSTANCE.createDataCompositionAppearanceFields();
            for (String fieldName : rule.fields()) {
                DataCompositionAppearanceField af = DcsFactory.eINSTANCE.createDataCompositionAppearanceField();
                af.setUse(true);
                af.setField(dcsField(fieldName));
                sel.getItems().add(af);
            }
            item.setSelection(sel);

            if (!rule.filter().isEmpty()) {
                DataCompositionFilter filter = DcsFactory.eINSTANCE.createDataCompositionFilter();
                for (FilterSpec fs : rule.filter()) {
                    DataCompositionFilterItem fi = DcsFactory.eINSTANCE.createDataCompositionFilterItem();
                    fi.setUse(fs.use());
                    fi.setLeft(dcsField(fs.field()));
                    fi.setComparisonType(fs.comparison());
                    if (fs.hasValue()) {
                        fi.getRight().add(toScalarValue(fs.value()));
                    }
                    filter.getItems().add(fi);
                }
                item.setFilter(filter);
            }

            DataCompositionAppearance app = com._1c.g5.v8.dt.dcs.model.core.DcsFactory.eINSTANCE.createDataCompositionAppearance();
            for (ParamSpec ps : rule.appearance()) {
                DataCompositionParameterValue pv = com._1c.g5.v8.dt.dcs.model.core.DcsFactory.eINSTANCE.createDataCompositionParameterValue();
                pv.setUse(true);
                DataCompositionParameter param = com._1c.g5.v8.dt.dcs.model.core.DcsFactory.eINSTANCE.createDataCompositionParameter();
                param.setValue(ps.parameter());
                pv.setParameter(param);
                pv.getValues().add(toAppearanceValue(ps.parameter(), ps.value()));
                app.getItems().add(pv);
            }
            item.setAppearance(app);
            ca.getItems().add(item);
        }
    }

    static List<Map<String, Object>> summarize(Form form) {
        List<Map<String, Object>> out = new ArrayList<>();
        DataCompositionConditionalAppearance ca = form == null ? null : form.getConditionalAppearance();
        if (ca == null) return out;
        for (DataCompositionConditionalAppearanceItem it : ca.getItems()) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("use", it.isUse());
            List<String> fields = new ArrayList<>();
            if (it.getSelection() != null) {
                for (DataCompositionAppearanceField af : it.getSelection().getItems()) {
                    if (af.getField() != null && af.getField().getValue() != null) {
                        fields.add(af.getField().getValue());
                    }
                }
            }
            m.put("fields", fields);
            Map<String, Object> app = new LinkedHashMap<>();
            if (it.getAppearance() != null) {
                for (DataCompositionParameterValue pv : it.getAppearance().getItems()) {
                    if (pv.isUse() && pv.getParameter() != null && pv.getParameter().getValue() != null) {
                        app.put(pv.getParameter().getValue(), pv.getValues().isEmpty() ? null : describeValue(pv.getValues().get(0)));
                    }
                }
            }
            m.put("appearance", app);
            out.add(m);
        }
        return out;
    }

    static List<Map<String, Object>> display(List<RuleSpec> rules) {
        List<Map<String, Object>> out = new ArrayList<>();
        for (RuleSpec r : rules) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("use", r.use());
            m.put("fields", r.fields());
            Map<String, Object> app = new LinkedHashMap<>();
            for (ParamSpec ps : r.appearance()) {
                app.put(ps.parameter(), ps.value());
            }
            m.put("appearance", app);
            out.add(m);
        }
        return out;
    }

    private static List<String> parseFields(Object raw, int idx) {
        if (raw == null) return List.of();
        if (!(raw instanceof List<?> list)) {
            throw new IllegalArgumentException("conditionalAppearance[" + idx + "].fields must be an array of field names");
        }
        List<String> out = new ArrayList<>();
        for (Object elem : list) {
            if (!(elem instanceof String s) || s.isBlank()) {
                throw new IllegalArgumentException("conditionalAppearance[" + idx + "].fields entries must be non-empty strings");
            }
            out.add(s.trim());
        }
        return out;
    }

    private static List<FilterSpec> parseFilter(Object raw, int idx) {
        if (raw == null) return List.of();
        if (!(raw instanceof List<?> list)) {
            throw new IllegalArgumentException("conditionalAppearance[" + idx + "].filter must be an array");
        }
        List<FilterSpec> out = new ArrayList<>();
        for (int j = 0; j < list.size(); j++) {
            Object elem = list.get(j);
            if (!(elem instanceof Map<?, ?> m)) {
                throw new IllegalArgumentException("conditionalAppearance[" + idx + "].filter[" + j + "] must be an object");
            }
            if (!(m.get("field") instanceof String field) || field.isBlank()) {
                throw new IllegalArgumentException("conditionalAppearance[" + idx + "].filter[" + j + "].field is required");
            }
            DataCompositionComparisonType cmp = parseComparison(m.get("comparison"), idx, j);
            boolean use = true;
            if (m.containsKey("use")) {
                if (!(m.get("use") instanceof Boolean b)) {
                    throw new IllegalArgumentException("conditionalAppearance[" + idx + "].filter[" + j + "].use must be boolean");
                }
                use = b.booleanValue();
            }
            boolean hasValue = m.containsKey("value");
            if (VALUELESS_COMPARISONS.contains(cmp.getLiteral())) {
                hasValue = false;
            }
            Object val = hasValue ? m.get("value") : null;
            if (hasValue && val != null && !(val instanceof String) && !(val instanceof Boolean) && !(val instanceof Number)) {
                throw new IllegalArgumentException("conditionalAppearance[" + idx + "].filter[" + j + "].value must be scalar or null");
            }
            out.add(new FilterSpec(field.trim(), cmp, val, hasValue, use));
        }
        return out;
    }

    private static List<ParamSpec> parseAppearance(Object raw, int idx) {
        if (!(raw instanceof Map<?, ?> map) || map.isEmpty()) {
            throw new IllegalArgumentException("conditionalAppearance[" + idx + "].appearance must be a non-empty object");
        }
        List<ParamSpec> out = new ArrayList<>();
        for (Map.Entry<?, ?> entry : map.entrySet()) {
            if (!(entry.getKey() instanceof String key) || key.isBlank()) {
                throw new IllegalArgumentException("conditionalAppearance[" + idx + "].appearance keys must be non-empty strings");
            }
            String param = normalizeParamName(key.trim());
            Object val = entry.getValue();
            // Validate early before any model write.
            toAppearanceValue(param, val);
            out.add(new ParamSpec(param, val));
        }
        return out;
    }

    private static String normalizeParamName(String key) {
        return switch (key.toLowerCase(Locale.ROOT)) {
            case "textcolor", "цветтекста" -> "TextColor";
            case "backcolor", "цветфона" -> "BackColor";
            case "visible", "видимость" -> "Visible";
            case "enabled", "доступность" -> "Enabled";
            case "readonly", "толькопросмотр" -> "ReadOnly";
            case "show", "отображать" -> "Show";
            case "markincomplete", "отметканезаполненного" -> "MarkIncomplete";
            case "text", "текст" -> "Text";
            case "format", "формат" -> "Format";
            case "title", "заголовок" -> "Title";
            default -> key;
        };
    }

    private static Value toAppearanceValue(String param, Object raw) {
        if (COLOR_PARAMS.contains(param)) {
            if (!(raw instanceof String text) || text.isBlank()) {
                throw new IllegalArgumentException(param + " must be a #RRGGBB hex color, \"Auto\", or \"style:<compositeId>\"");
            }
            String trimmed = text.trim();
            ColorValue cv = McoreFactory.eINSTANCE.createColorValue();
            if ("auto".equalsIgnoreCase(trimmed) || "авто".equalsIgnoreCase(trimmed)) {
                cv.setValue(McoreFactory.eINSTANCE.createAutoColor());
                return cv;
            }
            if (trimmed.regionMatches(true, 0, "style:", 0, 6)) {
                String idText = trimmed.substring(6).trim();
                if (!CompositeId.isCompositeId(idText)) {
                    throw new IllegalArgumentException(param + " style: reference must be a valid CompositeId (e.g. style:-10)");
                }
                StyleColor sc = McoreFactory.eINSTANCE.createStyleColor();
                sc.setCompositeId(CompositeId.fromString(idText));
                cv.setValue(sc);
                return cv;
            }
            Matcher m = HEX_RGB.matcher(trimmed);
            if (!m.matches()) {
                throw new IllegalArgumentException(param + " must be a #RRGGBB hex color, \"Auto\", or \"style:<compositeId>\"");
            }
            ColorDef def = McoreFactory.eINSTANCE.createColorDef();
            def.setRed(Integer.parseInt(m.group(1), 16));
            def.setGreen(Integer.parseInt(m.group(2), 16));
            def.setBlue(Integer.parseInt(m.group(3), 16));
            cv.setValue(def);
            return cv;
        }
        return toScalarValue(raw);
    }

    private static Value toScalarValue(Object raw) {
        if (raw == null) return McoreFactory.eINSTANCE.createNullValue();
        if (raw instanceof String s) {
            StringValue v = McoreFactory.eINSTANCE.createStringValue();
            v.setValue(s);
            return v;
        }
        if (raw instanceof Boolean b) {
            BooleanValue v = McoreFactory.eINSTANCE.createBooleanValue();
            v.setValue(b.booleanValue());
            return v;
        }
        if (raw instanceof Number n) {
            NumberValue v = McoreFactory.eINSTANCE.createNumberValue();
            v.setValue(new BigDecimal(n.toString()));
            return v;
        }
        throw new IllegalArgumentException("appearance/filter value must be string, number, boolean or null");
    }

    private static DataCompositionField dcsField(String name) {
        DataCompositionField f = com._1c.g5.v8.dt.dcs.model.core.DcsFactory.eINSTANCE.createDataCompositionField();
        f.setValue(name);
        return f;
    }

    private static DataCompositionComparisonType parseComparison(Object raw, int idx, int j) {
        if (!(raw instanceof String text) || text.isBlank()) {
            throw new IllegalArgumentException("conditionalAppearance[" + idx + "].filter[" + j + "].comparison is required");
        }
        String key = text.trim();
        List<String> allowed = new ArrayList<>();
        for (DataCompositionComparisonType v : DataCompositionComparisonType.VALUES) {
            allowed.add(v.getLiteral());
            if (v.getLiteral().equalsIgnoreCase(key) || v.getName().equalsIgnoreCase(key)) {
                return v;
            }
        }
        throw new IllegalArgumentException(AllowedValues.unknownValue("comparison", raw, allowed));
    }

    private static Object describeValue(Value value) {
        if (value instanceof ColorValue cv && cv.getValue() instanceof ColorDef cd) {
            return String.format("#%02X%02X%02X", cd.getRed(), cd.getGreen(), cd.getBlue());
        }
        if (value instanceof ColorValue cv && cv.getValue() instanceof StyleColor sc && sc.getCompositeId() != null) {
            return "style:" + sc.getCompositeId();
        }
        if (value instanceof StringValue s) return s.getValue();
        if (value instanceof BooleanValue b) return b.isValue();
        if (value instanceof NumberValue n) return n.getValue();
        return value == null ? null : value.eClass().getName();
    }
}
