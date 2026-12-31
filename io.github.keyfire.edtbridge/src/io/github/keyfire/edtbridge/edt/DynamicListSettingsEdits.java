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
import java.util.Map;
import java.util.Set;

import com._1c.g5.v8.dt.dcs.model.core.DataCompositionField;
import com._1c.g5.v8.dt.dcs.model.core.DataCompositionSortDirection;
import com._1c.g5.v8.dt.dcs.model.core.LocalString;
import com._1c.g5.v8.dt.dcs.model.core.Presentation;
import com._1c.g5.v8.dt.dcs.model.schema.DataCompositionSchemaDataSetField;
import com._1c.g5.v8.dt.dcs.model.schema.DataSetField;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionComparisonType;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionFilter;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionFilterItem;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionOrder;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionOrderItem;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionSettings;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionSettingsItemViewMode;
import com._1c.g5.v8.dt.dcs.model.settings.DcsFactory;
import com._1c.g5.v8.dt.dcs.model.settings.FilterItem;
import com._1c.g5.v8.dt.dcs.model.settings.OrderItem;
import com._1c.g5.v8.dt.form.model.DynamicListExtInfo;
import com._1c.g5.v8.dt.form.model.FormAttribute;
import com._1c.g5.v8.dt.form.model.FormAttributeColumn;
import com._1c.g5.v8.dt.mcore.BooleanValue;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.NullValue;
import com._1c.g5.v8.dt.mcore.NumberValue;
import com._1c.g5.v8.dt.mcore.StringValue;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.mcore.Value;
import com._1c.g5.v8.dt.metadata.dbview.DbViewDef;
import io.github.keyfire.edtbridge.core.AllowedValues;

/** Validated edits and concise readback for {@code DynamicListExtInfo} and {@code ListSettings.dcss}. */
public final class DynamicListSettingsEdits {
    private static final String FILTER_SETTING_ID = "dfcece9d-5077-440b-b6b3-45a5cb4538eb";
    private static final String ORDER_SETTING_ID = "88619765-ccb3-46c6-ac52-38e9c992ebd4";
    private static final Set<String> VALUELESS_COMPARISONS = Set.of("Filled", "NotFilled");
    private static final Set<String> LIST_COMPARISONS = Set.of(
            "InList", "NotInList", "InListByHierarchy", "NotInListByHierarchy");

    private DynamicListSettingsEdits() { }

    public record OrderEntry(String field, DataCompositionSortDirection direction, boolean use) { }

    public record FilterEntry(String field, DataCompositionComparisonType comparison,
            Object value, boolean hasValue, boolean use) { }

    public record Patch(List<OrderEntry> order, List<FilterEntry> filter) {
        public static final Patch EMPTY = new Patch(null, null);
        public boolean isEmpty() { return order == null && filter == null; }
    }

    /** Parse and validate a structured {@code listSettings} object ({@code order}, {@code filter}). */
    public static Patch parse(Map<String, Object> raw) {
        if (raw == null) return Patch.EMPTY;
        if (raw.isEmpty()) {
            throw new IllegalArgumentException("listSettings must specify at least one of order or filter");
        }
        for (String key : raw.keySet()) {
            if (!"order".equals(key) && !"filter".equals(key)) {
                throw new IllegalArgumentException(
                        AllowedValues.unsupportedName("listSettings section", key, List.of("order", "filter")));
            }
        }
        List<OrderEntry> order = raw.containsKey("order") ? parseOrder(raw.get("order")) : null;
        List<FilterEntry> filter = raw.containsKey("filter") ? parseFilter(raw.get("filter")) : null;
        return new Patch(order, filter);
    }

    /** Apply validated {@code DynamicListExtInfo} property changes on modify. */
    public static void applyDynamicListModify(DynamicListExtInfo extInfo, DbViewDef resolvedMainTable,
            boolean clearMainTable, Boolean customQuery, String queryText, Boolean autoSaveUserSettings) {
        if (clearMainTable) {
            extInfo.setMainTable(null);
        } else if (resolvedMainTable != null) {
            extInfo.setMainTable(resolvedMainTable);
        }
        if (autoSaveUserSettings != null) {
            extInfo.setAutoSaveUserSettings(autoSaveUserSettings.booleanValue());
        }
        if (queryText != null) {
            if (queryText.isBlank()) {
                extInfo.setQueryText(null);
                if (customQuery != null) {
                    extInfo.setCustomQuery(customQuery.booleanValue());
                }
            } else {
                extInfo.setQueryText(queryText);
                extInfo.setCustomQuery(true);
            }
        } else if (customQuery != null) {
            extInfo.setCustomQuery(customQuery.booleanValue());
            if (!customQuery.booleanValue()) {
                extInfo.setQueryText(null);
            }
        }
    }

    /**
     * Whether {@code DynamicListExtInfo.fields} should be synchronized with explicit columns of the
     * owning {@code DynamicList} attribute. Adopted list forms and custom-query lists often carry an
     * explicit {@code <fields>} list in {@code Form.form}; omitting a new column there makes
     * {@code ibcmd config import} reject {@code DataPath="<List>.<Column>"}.
     */
    public static boolean shouldSyncFields(DynamicListExtInfo extInfo, boolean adoptedForm) {
        return extInfo != null && (!extInfo.getFields().isEmpty() || extInfo.isCustomQuery() || adoptedForm);
    }

    /** Whether {@code attribute} is a {@code DynamicList} form attribute. */
    public static boolean isDynamicList(FormAttribute attribute) {
        return attribute != null && attribute.getExtInfo() instanceof DynamicListExtInfo;
    }

    /** Find an existing {@code DataCompositionSchemaDataSetField} entry matching {@code columnName}. */
    public static DataCompositionSchemaDataSetField findField(DynamicListExtInfo extInfo, String columnName) {
        if (extInfo == null || columnName == null || columnName.isBlank()) return null;
        String trimmed = columnName.trim();
        for (DataSetField existing : extInfo.getFields()) {
            if (existing instanceof DataCompositionSchemaDataSetField field && matchesField(field, trimmed)) {
                return field;
            }
        }
        return null;
    }

    /** Field names currently declared in {@code extInfo.getFields()}. */
    public static List<String> fieldNames(DynamicListExtInfo extInfo) {
        if (extInfo == null) return List.of();
        List<String> names = new ArrayList<>();
        for (DataSetField existing : extInfo.getFields()) {
            if (existing instanceof DataCompositionSchemaDataSetField field) {
                String candidate = field.getDataPath() != null && !field.getDataPath().isBlank()
                        ? field.getDataPath() : field.getField();
                if (candidate != null && !candidate.isBlank()) {
                    names.add(candidate);
                }
            }
        }
        return names;
    }

    /** Ensure {@code extInfo.getFields()} contains a {@code DataCompositionSchemaDataSetField} for {@code columnName}. */
    public static boolean ensureField(DynamicListExtInfo extInfo, String columnName, String titleRu) {
        return ensureField(extInfo, columnName, titleRu, null);
    }

    /**
     * Ensure {@code extInfo.getFields()} contains a {@code DataCompositionSchemaDataSetField} for
     * {@code columnName} with an optional Russian title and {@link TypeDescription}.
     */
    public static boolean ensureField(DynamicListExtInfo extInfo, String columnName, String titleRu,
            TypeDescription valueType) {
        if (extInfo == null || columnName == null || columnName.isBlank()) return false;
        String trimmed = columnName.trim();
        if (findField(extInfo, trimmed) != null) {
            return false;
        }
        DataCompositionSchemaDataSetField created =
                com._1c.g5.v8.dt.dcs.model.schema.DcsFactory.eINSTANCE.createDataCompositionSchemaDataSetField();
        created.setDataPath(trimmed);
        created.setField(trimmed);
        if (titleRu != null && !titleRu.isBlank()) {
            created.setTitle(presentationRu(titleRu));
        }
        if (valueType != null) {
            created.setValueType(valueType);
        }
        extInfo.getFields().add(created);
        return true;
    }

    /** Update title and/or value type on an existing {@code DynamicListExtInfo} field entry. */
    public static boolean updateField(DynamicListExtInfo extInfo, String columnName,
            String titleRu, boolean updateTitle, TypeDescription valueType) {
        DataCompositionSchemaDataSetField field = findField(extInfo, columnName);
        if (field == null) return false;
        if (updateTitle) {
            field.setTitle(titleRu == null || titleRu.isBlank() ? null : presentationRu(titleRu));
        }
        if (valueType != null) {
            field.setValueType(valueType);
        }
        return true;
    }

    /** Update or clear the Russian title on an existing {@code DynamicListExtInfo} field entry. */
    public static boolean updateFieldTitle(DynamicListExtInfo extInfo, String columnName, String titleRu) {
        return updateField(extInfo, columnName, titleRu, true, null);
    }

    /** Remove any {@code DataCompositionSchemaDataSetField} entry matching {@code columnName}. */
    public static boolean removeField(DynamicListExtInfo extInfo, String columnName) {
        if (extInfo == null || columnName == null || columnName.isBlank()) return false;
        String trimmed = columnName.trim();
        return extInfo.getFields().removeIf(existing ->
                existing instanceof DataCompositionSchemaDataSetField field && matchesField(field, trimmed));
    }

    /** Ensure every {@link FormAttributeColumn} on {@code owner} has a matching entry in {@code extInfo.getFields()}. */
    public static int syncColumnsToFields(FormAttribute owner, DynamicListExtInfo extInfo, boolean adoptedForm) {
        if (owner == null || !shouldSyncFields(extInfo, adoptedForm)) return 0;
        int added = 0;
        for (FormAttributeColumn column : owner.getColumns()) {
            if (column == null || column.getName() == null || column.getName().isBlank()) continue;
            String titleRu = column.getTitle() == null ? null : column.getTitle().get("ru");
            if (ensureField(extInfo, column.getName(), titleRu)) {
                added++;
            }
        }
        return added;
    }

    private static boolean matchesField(DataCompositionSchemaDataSetField field, String name) {
        return name.equalsIgnoreCase(field.getDataPath()) || name.equalsIgnoreCase(field.getField());
    }

    private static Presentation presentationRu(String titleRu) {
        Presentation title = com._1c.g5.v8.dt.dcs.model.core.DcsFactory.eINSTANCE.createPresentation();
        LocalString local = com._1c.g5.v8.dt.dcs.model.core.DcsFactory.eINSTANCE.createLocalString();
        local.getContent().put("ru", titleRu);
        title.setLocalValue(local);
        return title;
    }

    /** Apply validated order/filter replacements to a live {@link DataCompositionSettings}. */
    public static void apply(DataCompositionSettings settings, Patch patch) {
        if (settings == null || patch == null || patch.isEmpty()) return;
        if (patch.order() != null) {
            DataCompositionOrder order = settings.getOrder();
            if (order == null) {
                order = DcsFactory.eINSTANCE.createDataCompositionOrder();
                order.setUserSettingID(ORDER_SETTING_ID);
                order.setViewMode(DataCompositionSettingsItemViewMode.NORMAL);
                settings.setOrder(order);
            }
            order.getItems().clear();
            for (OrderEntry entry : patch.order()) {
                DataCompositionOrderItem item = DcsFactory.eINSTANCE.createDataCompositionOrderItem();
                item.setUse(entry.use());
                item.setField(dcsField(entry.field()));
                item.setOrderType(entry.direction());
                order.getItems().add(item);
            }
        }
        if (patch.filter() != null) {
            DataCompositionFilter filter = settings.getFilter();
            if (filter == null) {
                filter = DcsFactory.eINSTANCE.createDataCompositionFilter();
                filter.setUserSettingID(FILTER_SETTING_ID);
                filter.setViewMode(DataCompositionSettingsItemViewMode.NORMAL);
                settings.setFilter(filter);
            }
            filter.getItems().clear();
            for (FilterEntry entry : patch.filter()) {
                DataCompositionFilterItem item = DcsFactory.eINSTANCE.createDataCompositionFilterItem();
                item.setUse(entry.use());
                item.setLeft(dcsField(entry.field()));
                item.setComparisonType(entry.comparison());
                if (entry.hasValue()) {
                    if (entry.value() instanceof List<?> list) {
                        for (Object elem : list) {
                            item.getRight().add(toMcoreValue(elem));
                        }
                    } else {
                        item.getRight().add(toMcoreValue(entry.value()));
                    }
                }
                filter.getItems().add(item);
            }
        }
    }

    /** Concise readback of {@code ListSettings.dcss} for {@code edt_form_structure} and modify results. */
    public static Map<String, Object> summarize(String attributeName, DataCompositionSettings settings) {
        if (settings == null) return null;
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("path", "Attributes/" + attributeName + "/ExtInfo/ListSettings.dcss");
        List<Map<String, Object>> orderOut = new ArrayList<>();
        if (settings.getOrder() != null) {
            for (OrderItem raw : settings.getOrder().getItems()) {
                if (raw instanceof DataCompositionOrderItem item) {
                    Map<String, Object> entry = new LinkedHashMap<>();
                    entry.put("field", item.getField() == null ? null : item.getField().getValue());
                    entry.put("direction", item.getOrderType() == null ? null : item.getOrderType().getLiteral());
                    entry.put("use", item.isUse());
                    orderOut.add(entry);
                } else if (raw != null) {
                    orderOut.add(Map.of("kind", raw.eClass().getName()));
                }
            }
        }
        if (!orderOut.isEmpty()) {
            out.put("order", orderOut);
        }
        List<Map<String, Object>> filterOut = new ArrayList<>();
        if (settings.getFilter() != null) {
            for (FilterItem raw : settings.getFilter().getItems()) {
                if (raw instanceof DataCompositionFilterItem item) {
                    Map<String, Object> entry = new LinkedHashMap<>();
                    entry.put("field", item.getLeft() instanceof DataCompositionField f
                            ? f.getValue() : (item.getLeft() == null ? null : item.getLeft().eClass().getName()));
                    entry.put("comparison", item.getComparisonType() == null ? null : item.getComparisonType().getLiteral());
                    if (item.getRight() != null && !item.getRight().isEmpty()) {
                        boolean listComparison = item.getComparisonType() != null
                                && LIST_COMPARISONS.contains(item.getComparisonType().getLiteral());
                        if (!listComparison && item.getRight().size() == 1) {
                            putReadValue(entry, "value", item.getRight().get(0));
                        } else {
                            List<Object> vals = new ArrayList<>();
                            for (Value v : item.getRight()) {
                                vals.add(fromMcoreValue(v));
                            }
                            entry.put("value", vals);
                        }
                    }
                    entry.put("use", item.isUse());
                    filterOut.add(entry);
                } else if (raw != null) {
                    filterOut.add(Map.of("kind", raw.eClass().getName()));
                }
            }
        }
        if (!filterOut.isEmpty()) {
            out.put("filter", filterOut);
        }
        if (settings.getConditionalAppearance() != null
                && !settings.getConditionalAppearance().getItems().isEmpty()) {
            out.put("conditionalAppearanceCount", settings.getConditionalAppearance().getItems().size());
        }
        return out;
    }

    private static List<OrderEntry> parseOrder(Object raw) {
        if (!(raw instanceof List<?> list)) {
            throw new IllegalArgumentException("listSettings.order must be an array");
        }
        List<OrderEntry> result = new ArrayList<>();
        for (Object item : list) {
            if (!(item instanceof Map<?, ?> map)) {
                throw new IllegalArgumentException("each listSettings.order entry must be an object");
            }
            if (!Set.of("field", "direction", "use").containsAll(map.keySet())) {
                throw new IllegalArgumentException(
                        "listSettings.order entry supports only field, direction and use");
            }
            String field = requireField(map.get("field"), "listSettings.order.field");
            DataCompositionSortDirection dir = DataCompositionSortDirection.ASC;
            if (map.containsKey("direction") && map.get("direction") != null) {
                dir = parseDirection(map.get("direction"));
            }
            boolean use = parseUse(map.get("use"), "listSettings.order.use");
            result.add(new OrderEntry(field, dir, use));
        }
        return List.copyOf(result);
    }

    private static List<FilterEntry> parseFilter(Object raw) {
        if (!(raw instanceof List<?> list)) {
            throw new IllegalArgumentException("listSettings.filter must be an array");
        }
        List<FilterEntry> result = new ArrayList<>();
        for (Object item : list) {
            if (!(item instanceof Map<?, ?> map)) {
                throw new IllegalArgumentException("each listSettings.filter entry must be an object");
            }
            if (!Set.of("field", "comparison", "value", "use").containsAll(map.keySet())) {
                throw new IllegalArgumentException(
                        "listSettings.filter entry supports only field, comparison, value and use");
            }
            String field = requireField(map.get("field"), "listSettings.filter.field");
            DataCompositionComparisonType cmp = parseComparison(map.get("comparison"));
            boolean use = parseUse(map.get("use"), "listSettings.filter.use");
            boolean valueless = VALUELESS_COMPARISONS.contains(cmp.getLiteral());
            boolean hasValue = map.containsKey("value");
            Object val = map.get("value");
            if (valueless) {
                if (hasValue && val != null) {
                    throw new IllegalArgumentException(
                            "listSettings.filter comparison " + cmp.getLiteral() + " does not take a value");
                }
                result.add(new FilterEntry(field, cmp, null, false, use));
            } else {
                if (!hasValue) {
                    throw new IllegalArgumentException(
                            "listSettings.filter comparison " + cmp.getLiteral() + " requires value");
                }
                if (val instanceof List<?> elems) {
                    if (!LIST_COMPARISONS.contains(cmp.getLiteral())) {
                        throw new IllegalArgumentException(
                                "listSettings.filter array value requires InList/NotInList comparison");
                    }
                    for (Object elem : elems) {
                        validateScalarOrNull(elem, "listSettings.filter.value");
                    }
                } else {
                    validateScalarOrNull(val, "listSettings.filter.value");
                }
                result.add(new FilterEntry(field, cmp, val, true, use));
            }
        }
        return List.copyOf(result);
    }

    private static String requireField(Object raw, String label) {
        if (!(raw instanceof String text) || text.isBlank()) {
            throw new IllegalArgumentException(label + " must be a non-empty field name");
        }
        return text.trim();
    }

    private static boolean parseUse(Object raw, String label) {
        if (raw == null) return true;
        if (raw instanceof Boolean bool) return bool.booleanValue();
        throw new IllegalArgumentException(label + " must be a boolean");
    }

    private static DataCompositionSortDirection parseDirection(Object raw) {
        if (!(raw instanceof String text) || text.isBlank()) {
            throw new IllegalArgumentException("listSettings.order.direction must be Asc or Desc");
        }
        String key = text.trim();
        for (DataCompositionSortDirection value : DataCompositionSortDirection.VALUES) {
            if (value.getLiteral().equalsIgnoreCase(key) || value.getName().equalsIgnoreCase(key)) {
                return value;
            }
        }
        throw new IllegalArgumentException(
                AllowedValues.unknownValue("listSettings.order.direction", raw, List.of("Asc", "Desc")));
    }

    private static DataCompositionComparisonType parseComparison(Object raw) {
        if (!(raw instanceof String text) || text.isBlank()) {
            throw new IllegalArgumentException("listSettings.filter.comparison is required");
        }
        String key = text.trim();
        List<String> allowed = new ArrayList<>();
        for (DataCompositionComparisonType value : DataCompositionComparisonType.VALUES) {
            allowed.add(value.getLiteral());
            if (value.getLiteral().equalsIgnoreCase(key) || value.getName().equalsIgnoreCase(key)) {
                return value;
            }
        }
        throw new IllegalArgumentException(
                AllowedValues.unknownValue("listSettings.filter.comparison", raw, allowed));
    }

    private static void validateScalarOrNull(Object raw, String label) {
        if (raw == null || raw instanceof String || raw instanceof Boolean || raw instanceof Number) {
            return;
        }
        throw new IllegalArgumentException(label + " must be a string, number, boolean or null");
    }

    private static DataCompositionField dcsField(String name) {
        DataCompositionField field = com._1c.g5.v8.dt.dcs.model.core.DcsFactory.eINSTANCE.createDataCompositionField();
        field.setValue(name);
        return field;
    }

    private static Value toMcoreValue(Object scalar) {
        if (scalar == null) {
            return McoreFactory.eINSTANCE.createNullValue();
        }
        if (scalar instanceof String text) {
            StringValue v = McoreFactory.eINSTANCE.createStringValue();
            v.setValue(text);
            return v;
        }
        if (scalar instanceof Boolean bool) {
            BooleanValue v = McoreFactory.eINSTANCE.createBooleanValue();
            v.setValue(bool.booleanValue());
            return v;
        }
        if (scalar instanceof Number number) {
            NumberValue v = McoreFactory.eINSTANCE.createNumberValue();
            v.setValue(new BigDecimal(number.toString()));
            return v;
        }
        throw new IllegalArgumentException("filter values must be strings, numbers, booleans or null");
    }

    private static void putReadValue(Map<String, Object> target, String key, Value value) {
        if (value instanceof StringValue s) {
            target.put(key, s.getValue());
        } else if (value instanceof BooleanValue b) {
            target.put(key, b.isValue());
        } else if (value instanceof NumberValue n) {
            target.put(key, n.getValue());
        } else if (value instanceof NullValue) {
            target.put(key, null);
        } else if (value instanceof DataCompositionField f) {
            target.put(key, f.getValue());
        } else if (value != null) {
            target.put("valueType", value.eClass().getName());
        }
    }

    private static Object fromMcoreValue(Value value) {
        if (value instanceof StringValue s) return s.getValue();
        if (value instanceof BooleanValue b) return b.isValue();
        if (value instanceof NumberValue n) return n.getValue();
        if (value instanceof NullValue) return null;
        if (value instanceof DataCompositionField f) return f.getValue();
        return value == null ? null : value.eClass().getName();
    }
}
