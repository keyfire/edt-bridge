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
import java.util.Objects;

import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;
import org.eclipse.emf.ecore.EStructuralFeature;

import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.mcore.BooleanValue;
import com._1c.g5.v8.dt.mcore.Field;
import com._1c.g5.v8.dt.mcore.FieldSource;
import com._1c.g5.v8.dt.mcore.FixedArrayValue;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.NullValue;
import com._1c.g5.v8.dt.mcore.NumberValue;
import com._1c.g5.v8.dt.mcore.ReferenceValue;
import com._1c.g5.v8.dt.mcore.StringValue;
import com._1c.g5.v8.dt.mcore.SysEnumValue;
import com._1c.g5.v8.dt.mcore.UndefinedValue;
import com._1c.g5.v8.dt.mcore.Value;
import com._1c.g5.v8.dt.md.PredefinedItemUtil;
import com._1c.g5.v8.dt.metadata.common.ChoiceParameter;
import com._1c.g5.v8.dt.metadata.common.ChoiceParameterLink;
import com._1c.g5.v8.dt.metadata.common.CommonFactory;
import com._1c.g5.v8.dt.metadata.common.LinkedValueChangeMode;
import com._1c.g5.v8.dt.metadata.mdclass.BasicTabularSection;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.Constant;
import com._1c.g5.v8.dt.metadata.mdclass.Enum;
import com._1c.g5.v8.dt.metadata.mdclass.EnumValue;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.v8.dt.metadata.mdclass.Predefined;
import com._1c.g5.v8.dt.metadata.mdclass.PredefinedItem;
import com._1c.g5.v8.dt.metadata.mdtype.EmptyRef;
import com._1c.g5.v8.dt.metadata.mdtype.MdRefType;
import com._1c.g5.v8.dt.metadata.mdtype.MdTypePackage;

import io.github.keyfire.edtbridge.core.MetadataObjectTypes;

/** Choice parameters and choice parameter links shared by fields and constants. */
final class ChoiceProperties {
    static final String CHOICE_PARAMETERS = "choiceParameters";
    static final String CHOICE_PARAMETER_LINKS = "choiceParameterLinks";

    interface Context {
        EObject resolveReference(String spec);
        List<Field> candidateFields();
    }

    static final Context EMPTY_CONTEXT = new Context() {
        @Override public EObject resolveReference(String spec) { return null; }
        @Override public List<Field> candidateFields() { return List.of(); }
    };

    private ChoiceProperties() { }

    static boolean supportsParameters(EClass type) {
        if (type == null) return false;
        EStructuralFeature feature = type.getEStructuralFeature(CHOICE_PARAMETERS);
        return feature instanceof EReference ref && ref.isMany() && ref.isChangeable();
    }

    static boolean supportsLinks(EClass type) {
        if (type == null) return false;
        EStructuralFeature feature = type.getEStructuralFeature(CHOICE_PARAMETER_LINKS);
        return feature instanceof EReference ref && ref.isMany() && ref.isChangeable();
    }

    static Context context(IBmTransaction tx, EObject owner, EObject target) {
        return new Context() {
            @Override public EObject resolveReference(String spec) {
                return tx == null ? null : ChoiceProperties.resolveReference(tx, spec);
            }

            @Override public List<Field> candidateFields() {
                return collectCandidateFields(tx, owner, target);
            }
        };
    }

    static List<Field> collectCandidateFields(IBmTransaction tx, EObject owner, EObject target) {
        List<Field> fields = new ArrayList<>();
        if (target instanceof Constant || owner instanceof Constant) {
            if (tx != null && tx.getTopObjectByFqn("Configuration") instanceof Configuration cfg) {
                for (Constant constant : cfg.getConstants()) {
                    addNonProxyFields(constant, fields);
                }
            }
            if (target instanceof FieldSource fs) addNonProxyFields(fs, fields);
            if (owner instanceof FieldSource fs) addNonProxyFields(fs, fields);
            return fields;
        }
        EObject container = owner != null ? owner : (target != null ? target.eContainer() : null);
        if (container instanceof FieldSource fs) addNonProxyFields(fs, fields);
        if (container instanceof BasicTabularSection ts && ts.eContainer() instanceof FieldSource parentFs) {
            addNonProxyFields(parentFs, fields);
        }
        return fields;
    }

    private static void addNonProxyFields(FieldSource source, List<Field> out) {
        for (Field field : source.getFields()) {
            if (field != null && !field.eIsProxy() && !out.contains(field)) {
                out.add(field);
            }
        }
    }

    static EObject resolveReference(IBmTransaction tx, String raw) {
        if (tx == null || raw == null || raw.isBlank()) return null;
        String trimmed = raw.trim();
        String[] parts = trimmed.split("\\.", -1);
        if (parts.length < 3) return null;
        for (String part : parts) {
            if (part.isBlank()) return null;
        }
        String mdClass = MetadataObjectTypes.resolve(parts[0]);
        if (mdClass == null) return null;
        EObject top = tx.getTopObjectByFqn(mdClass + "." + parts[1]);
        if (!(top instanceof MdObject md)) return null;

        if (parts.length == 3 && ("EmptyRef".equalsIgnoreCase(parts[2]) || "ПустаяСсылка".equalsIgnoreCase(parts[2]))) {
            return emptyRefOf(md);
        }
        if ("Enum".equals(mdClass) && top instanceof Enum enumeration) {
            String valueName = null;
            if (parts.length == 3) {
                valueName = parts[2];
            } else if (parts.length == 4 && ("EnumValue".equalsIgnoreCase(parts[2])
                    || "ЗначениеПеречисления".equalsIgnoreCase(parts[2]))) {
                valueName = parts[3];
            }
            if (valueName != null) {
                for (EnumValue ev : enumeration.getEnumValues()) {
                    if (ev != null && valueName.equalsIgnoreCase(ev.getName())) return ev;
                }
            }
            return null;
        }
        if (parts.length >= 4 && ("Predefined".equalsIgnoreCase(parts[2])
                || "Предопределенные".equalsIgnoreCase(parts[2]))) {
            return findPredefinedItem(top, parts, 3);
        }
        return MetadataWriteGateway.resolveMetadataTarget(tx, mdClass + trimmed.substring(parts[0].length()));
    }

    private static EmptyRef emptyRefOf(MdObject md) {
        if (md == null) return null;
        for (EReference ref : md.eClass().getEAllReferences()) {
            EClass type = ref.getEReferenceType();
            if (type != null && MdTypePackage.Literals.MD_TYPES.isSuperTypeOf(type)) {
                Object produced = md.eGet(ref);
                if (produced instanceof EObject producedObj) {
                    for (EReference typeRef : producedObj.eClass().getEAllReferences()) {
                        EClass targetType = typeRef.getEReferenceType();
                        if (targetType != null && MdTypePackage.Literals.MD_REF_TYPE.isSuperTypeOf(targetType)) {
                            Object refType = producedObj.eGet(typeRef);
                            if (refType instanceof MdRefType mdRefType) {
                                return mdRefType.getEmptyRef();
                            }
                        }
                    }
                }
            }
        }
        return null;
    }

    private static PredefinedItem findPredefinedItem(EObject owner, String[] parts, int startIndex) {
        if (!PredefinedItemUtil.isPredefinedSupports(owner)) return null;
        Predefined container = PredefinedItemUtil.getPredefined(owner);
        if (container == null) return null;
        List<? extends PredefinedItem> level = PredefinedItemUtil.getPredefinedChildItems(container);
        PredefinedItem current = null;
        for (int i = startIndex; i < parts.length; i++) {
            String segment = parts[i];
            current = null;
            for (PredefinedItem item : level) {
                if (item != null && segment.equalsIgnoreCase(item.getName())) {
                    current = item;
                    break;
                }
            }
            if (current == null) return null;
            level = PredefinedItemUtil.getPredefinedChildItems(current);
        }
        return current;
    }

    static List<ChoiceParameter> parseParameters(Object raw, Context context) {
        if (!(raw instanceof List<?> items)) {
            throw new IllegalArgumentException(CHOICE_PARAMETERS + " must be an array of {name, value} objects");
        }
        Context ctx = context == null ? EMPTY_CONTEXT : context;
        List<ChoiceParameter> result = new ArrayList<>(items.size());
        for (int i = 0; i < items.size(); i++) {
            Object elem = items.get(i);
            if (!(elem instanceof Map<?, ?> map)) {
                throw new IllegalArgumentException(CHOICE_PARAMETERS + "[" + i + "] must be an object with name and value");
            }
            for (Object key : map.keySet()) {
                if (!"name".equals(key) && !"value".equals(key) && !"valueType".equals(key)) {
                    throw new IllegalArgumentException(CHOICE_PARAMETERS + "[" + i + "] has unsupported key: " + key
                            + " (allowed: name, value, valueType)");
                }
            }
            Object nameObj = map.get("name");
            if (!(nameObj instanceof String name) || name.isBlank()) {
                throw new IllegalArgumentException(CHOICE_PARAMETERS + "[" + i + "].name must be a nonempty string");
            }
            if (!map.containsKey("value")) {
                throw new IllegalArgumentException(CHOICE_PARAMETERS + "[" + i + "].value is required");
            }
            String valueType = null;
            if (map.containsKey("valueType") && map.get("valueType") != null) {
                if (!(map.get("valueType") instanceof String vt) || vt.isBlank()) {
                    throw new IllegalArgumentException(CHOICE_PARAMETERS + "[" + i + "].valueType must be a nonempty string");
                }
                valueType = vt.trim();
            }
            ChoiceParameter param = CommonFactory.eINSTANCE.createChoiceParameter();
            param.setName(name.trim());
            param.setValue(parseValue(map.get("value"), valueType, ctx, CHOICE_PARAMETERS + "[" + i + "].value"));
            result.add(param);
        }
        return result;
    }

    static Value parseValue(Object raw, String valueType, Context ctx, String path) {
        if (raw instanceof Map<?, ?> map && valueType == null) {
            if (map.size() == 1 && map.containsKey("ref")) {
                return parseReferenceValue(map.get("ref"), ctx, path);
            }
            if (map.size() == 1 && map.containsKey("sysEnum")) {
                return parseSysEnumValue(map.get("sysEnum"), path);
            }
            if (map.containsKey("type")) {
                Object typeObj = map.get("type");
                if (!(typeObj instanceof String t) || t.isBlank()) {
                    throw new IllegalArgumentException(path + ".type must be a nonempty string");
                }
                return parseValue(map.get("value"), t.trim(), ctx, path);
            }
            throw new IllegalArgumentException(path + " object must have {ref}, {sysEnum}, or {type, value}");
        }
        if (valueType != null) {
            return switch (valueType.toLowerCase(Locale.ROOT)) {
                case "boolean", "bool" -> {
                    if (!(raw instanceof Boolean b)) throw new IllegalArgumentException(path + " must be a boolean");
                    BooleanValue v = McoreFactory.eINSTANCE.createBooleanValue();
                    v.setValue(b);
                    yield v;
                }
                case "number", "num" -> createNumberValue(raw, path);
                case "string", "str" -> {
                    if (!(raw instanceof String s)) throw new IllegalArgumentException(path + " must be a string");
                    StringValue v = McoreFactory.eINSTANCE.createStringValue();
                    v.setValue(s);
                    yield v;
                }
                case "reference", "ref", "enum" -> parseReferenceValue(raw, ctx, path);
                case "sysenum" -> parseSysEnumValue(raw, path);
                case "null" -> McoreFactory.eINSTANCE.createNullValue();
                case "undefined" -> McoreFactory.eINSTANCE.createUndefinedValue();
                case "array" -> parseArrayValue(raw, ctx, path);
                default -> throw new IllegalArgumentException(path + " has unsupported valueType: \"" + valueType
                        + "\" (allowed: boolean, number, string, reference, sysEnum, null, undefined, array)");
            };
        }
        if (raw == null) {
            return McoreFactory.eINSTANCE.createNullValue();
        }
        if (raw instanceof Boolean b) {
            BooleanValue v = McoreFactory.eINSTANCE.createBooleanValue();
            v.setValue(b);
            return v;
        }
        if (raw instanceof Number) {
            return createNumberValue(raw, path);
        }
        if (raw instanceof List<?>) {
            return parseArrayValue(raw, ctx, path);
        }
        if (raw instanceof String text) {
            if (looksLikeReference(text)) {
                return parseReferenceValue(text, ctx, path);
            }
            StringValue v = McoreFactory.eINSTANCE.createStringValue();
            v.setValue(text);
            return v;
        }
        throw new IllegalArgumentException(path + " must be a boolean, number, string, array, null or typed object");
    }

    private static NumberValue createNumberValue(Object raw, String path) {
        BigDecimal number;
        if (raw instanceof BigDecimal bd) {
            number = bd;
        } else if (raw instanceof Number n) {
            number = new BigDecimal(n.toString());
        } else if (raw instanceof String s && !s.isBlank()) {
            try {
                number = new BigDecimal(s.trim());
            } catch (NumberFormatException invalid) {
                throw new IllegalArgumentException(path + " must be a number");
            }
        } else {
            throw new IllegalArgumentException(path + " must be a number");
        }
        NumberValue v = McoreFactory.eINSTANCE.createNumberValue();
        v.setValue(number);
        return v;
    }

    private static ReferenceValue parseReferenceValue(Object raw, Context ctx, String path) {
        if (!(raw instanceof String spec) || spec.isBlank()) {
            throw new IllegalArgumentException(path + " reference must be a nonempty FQN string, e.g. Enum.Status.EnumValue.Open");
        }
        EObject target = ctx.resolveReference(spec.trim());
        if (target == null) {
            throw new IllegalArgumentException(path + " reference target not found: \"" + spec.trim() + "\"");
        }
        ReferenceValue v = McoreFactory.eINSTANCE.createReferenceValue();
        v.setValue(target);
        return v;
    }

    private static SysEnumValue parseSysEnumValue(Object raw, String path) {
        if (!(raw instanceof String text) || text.isBlank()) {
            throw new IllegalArgumentException(path + " sysEnum must be a nonempty string");
        }
        SysEnumValue v = McoreFactory.eINSTANCE.createSysEnumValue();
        v.setValue(text.trim());
        return v;
    }

    private static FixedArrayValue parseArrayValue(Object raw, Context ctx, String path) {
        if (!(raw instanceof List<?> elements)) {
            throw new IllegalArgumentException(path + " must be an array");
        }
        FixedArrayValue array = McoreFactory.eINSTANCE.createFixedArrayValue();
        for (int i = 0; i < elements.size(); i++) {
            array.getValues().add(parseValue(elements.get(i), null, ctx, path + "[" + i + "]"));
        }
        return array;
    }

    private static boolean looksLikeReference(String text) {
        if (text == null || text.isBlank()) return false;
        String[] parts = text.trim().split("\\.", -1);
        if (parts.length < 3) return false;
        String mdClass = MetadataObjectTypes.resolve(parts[0]);
        if (mdClass == null) return false;
        if ("Enum".equals(mdClass)) {
            return parts.length == 3 || (parts.length == 4
                    && ("EnumValue".equalsIgnoreCase(parts[2]) || "ЗначениеПеречисления".equalsIgnoreCase(parts[2])));
        }
        if (parts.length == 3 && ("EmptyRef".equalsIgnoreCase(parts[2]) || "ПустаяСсылка".equalsIgnoreCase(parts[2]))) {
            return true;
        }
        return parts.length >= 4 && ("Predefined".equalsIgnoreCase(parts[2]) || "Предопределенные".equalsIgnoreCase(parts[2]));
    }

    static List<ChoiceParameterLink> parseLinks(Object raw, Context context) {
        if (!(raw instanceof List<?> items)) {
            throw new IllegalArgumentException(CHOICE_PARAMETER_LINKS + " must be an array of {name, dataPath, valueChange?} objects");
        }
        Context ctx = context == null ? EMPTY_CONTEXT : context;
        List<Field> candidates = ctx.candidateFields();
        List<ChoiceParameterLink> result = new ArrayList<>(items.size());
        for (int i = 0; i < items.size(); i++) {
            Object elem = items.get(i);
            if (!(elem instanceof Map<?, ?> map)) {
                throw new IllegalArgumentException(CHOICE_PARAMETER_LINKS + "[" + i + "] must be an object with name and dataPath");
            }
            for (Object key : map.keySet()) {
                if (!"name".equals(key) && !"dataPath".equals(key) && !"field".equals(key)
                        && !"valueChange".equals(key) && !"changeMode".equals(key)) {
                    throw new IllegalArgumentException(CHOICE_PARAMETER_LINKS + "[" + i + "] has unsupported key: " + key
                            + " (allowed: name, dataPath, valueChange)");
                }
            }
            if (map.containsKey("dataPath") && map.containsKey("field")) {
                throw new IllegalArgumentException(CHOICE_PARAMETER_LINKS + "[" + i + "]: pass either dataPath or field, not both");
            }
            if (map.containsKey("valueChange") && map.containsKey("changeMode")) {
                throw new IllegalArgumentException(CHOICE_PARAMETER_LINKS + "[" + i + "]: pass either valueChange or changeMode, not both");
            }
            Object nameObj = map.get("name");
            if (!(nameObj instanceof String name) || name.isBlank()) {
                throw new IllegalArgumentException(CHOICE_PARAMETER_LINKS + "[" + i + "].name must be a nonempty string");
            }
            Object pathObj = map.containsKey("dataPath") ? map.get("dataPath") : map.get("field");
            if (!(pathObj instanceof String dataPath) || dataPath.isBlank()) {
                throw new IllegalArgumentException(CHOICE_PARAMETER_LINKS + "[" + i + "].dataPath must be a nonempty string");
            }
            LinkedValueChangeMode mode = LinkedValueChangeMode.CLEAR;
            Object modeObj = map.containsKey("valueChange") ? map.get("valueChange") : map.get("changeMode");
            if (modeObj != null) {
                if (!(modeObj instanceof String modeStr) || modeStr.isBlank()) {
                    throw new IllegalArgumentException(CHOICE_PARAMETER_LINKS + "[" + i + "].valueChange must be Clear or DontChange");
                }
                mode = parseChangeMode(modeStr.trim(), CHOICE_PARAMETER_LINKS + "[" + i + "].valueChange");
            }
            Field resolved = resolveField(dataPath.trim(), candidates);
            ChoiceParameterLink link = CommonFactory.eINSTANCE.createChoiceParameterLink();
            link.setName(name.trim());
            link.setField(resolved);
            link.setChangeMode(mode);
            result.add(link);
        }
        return result;
    }

    private static LinkedValueChangeMode parseChangeMode(String raw, String path) {
        for (LinkedValueChangeMode mode : LinkedValueChangeMode.VALUES) {
            if (mode.getLiteral().equalsIgnoreCase(raw) || mode.getName().equalsIgnoreCase(raw)) {
                return mode;
            }
        }
        throw new IllegalArgumentException(path + " must be one of Clear, DontChange");
    }

    private static Field resolveField(String dataPath, List<Field> candidates) {
        boolean explicitObject = hasObjectPrefix(dataPath);
        String stripped = stripObjectPrefix(dataPath);
        if (explicitObject) {
            Field headerMatch = findUniqueField(candidates, candidate ->
                    !(candidate.eContainer() instanceof BasicTabularSection)
                            && matchesField(candidate, dataPath, stripped), dataPath);
            if (headerMatch != null) return headerMatch;
        }
        Field matched = findUniqueField(candidates, candidate -> matchesField(candidate, dataPath, stripped), dataPath);
        if (matched == null) {
            List<String> available = candidates.stream().map(ChoiceProperties::displayField).filter(Objects::nonNull).toList();
            String suffix = available.isEmpty() ? " (no candidate fields available)"
                    : "; available fields: " + String.join(", ", available);
            throw new IllegalArgumentException("choiceParameterLinks dataPath not found: \"" + dataPath + "\"" + suffix);
        }
        return matched;
    }

    private static Field findUniqueField(List<Field> candidates, java.util.function.Predicate<Field> predicate,
            String dataPath) {
        Field matched = null;
        for (Field candidate : candidates) {
            if (!predicate.test(candidate)) continue;
            if (matched != null && matched != candidate) {
                throw new IllegalArgumentException("ambiguous choiceParameterLinks dataPath: \"" + dataPath + "\"");
            }
            matched = candidate;
        }
        return matched;
    }

    private static boolean hasObjectPrefix(String path) {
        return path.regionMatches(true, 0, "Object.", 0, 7)
                || path.regionMatches(true, 0, "Объект.", 0, 7);
    }

    private static String stripObjectPrefix(String path) {
        return hasObjectPrefix(path) ? path.substring(7) : path;
    }

    private static boolean matchesField(Field candidate, String raw, String stripped) {
        if (candidate == null || candidate.eIsProxy()) return false;
        if (equalsIgnoreCase(candidate.getName(), raw) || equalsIgnoreCase(candidate.getNameRu(), raw)
                || equalsIgnoreCase(candidate.getFieldId(), raw)) {
            return true;
        }
        if (!stripped.equals(raw) && (equalsIgnoreCase(candidate.getName(), stripped)
                || equalsIgnoreCase(candidate.getNameRu(), stripped))) {
            return true;
        }
        EObject container = candidate.eContainer();
        if (container instanceof Constant c && c.getName() != null) {
            if (equalsIgnoreCase("Constant." + c.getName(), raw)
                    || equalsIgnoreCase("Константа." + c.getName(), raw)
                    || equalsIgnoreCase(c.getName(), raw)) {
                return true;
            }
        }
        if (container instanceof BasicTabularSection ts && ts.getName() != null && candidate.getName() != null) {
            if (equalsIgnoreCase(ts.getName() + "." + candidate.getName(), raw)
                    || equalsIgnoreCase(ts.getName() + "." + candidate.getName(), stripped)) {
                return true;
            }
        }
        return false;
    }

    private static boolean equalsIgnoreCase(String a, String b) {
        return a != null && b != null && a.equalsIgnoreCase(b);
    }

    @SuppressWarnings("unchecked")
    static List<Map<String, Object>> renderParameters(EObject object) {
        if (object == null || !supportsParameters(object.eClass())) return List.of();
        EStructuralFeature feature = object.eClass().getEStructuralFeature(CHOICE_PARAMETERS);
        List<ChoiceParameter> items = (List<ChoiceParameter>) object.eGet(feature);
        return renderParametersList(items);
    }

    static List<Map<String, Object>> renderParametersList(List<ChoiceParameter> items) {
        List<Map<String, Object>> out = new ArrayList<>();
        if (items == null) return out;
        for (ChoiceParameter item : items) {
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("name", item.getName());
            Value value = item.getValue();
            if (value instanceof SysEnumValue sys) {
                entry.put("value", sys.getValue());
                entry.put("valueType", "sysEnum");
            } else if (value instanceof UndefinedValue) {
                entry.put("value", null);
                entry.put("valueType", "undefined");
            } else {
                entry.put("value", renderValue(value));
            }
            out.add(entry);
        }
        return out;
    }

    static Object renderValue(Value value) {
        if (value == null || value instanceof NullValue) return null;
        if (value instanceof BooleanValue b) return b.isValue();
        if (value instanceof NumberValue n) return n.getValue();
        if (value instanceof StringValue s) return s.getValue();
        if (value instanceof SysEnumValue sys) return Map.of("sysEnum", sys.getValue() == null ? "" : sys.getValue());
        if (value instanceof UndefinedValue) return Map.of("type", "undefined");
        if (value instanceof ReferenceValue ref) return renderReferenceTarget(ref.getValue());
        if (value instanceof FixedArrayValue arr) {
            List<Object> list = new ArrayList<>(arr.getValues().size());
            for (Value elem : arr.getValues()) list.add(renderValue(elem));
            return list;
        }
        return value.toString();
    }

    private static String renderReferenceTarget(EObject target) {
        if (target == null) return null;
        if (target instanceof EmptyRef) {
            EObject cur = target.eContainer();
            while (cur != null && !(cur instanceof MdObject)) {
                cur = cur.eContainer();
            }
            if (cur instanceof MdObject owner) {
                return MetadataObjectContent.fqnOf(owner) + ".EmptyRef";
            }
            return "EmptyRef";
        }
        if (target instanceof EnumValue ev && ev.eContainer() instanceof Enum en && en.getName() != null) {
            return "Enum." + en.getName() + ".EnumValue." + ev.getName();
        }
        if (target instanceof PredefinedItem item) {
            List<String> segments = new ArrayList<>();
            EObject cur = item;
            while (cur instanceof PredefinedItem pi) {
                segments.add(0, pi.getName());
                cur = cur.eContainer();
            }
            if (cur instanceof Predefined && cur.eContainer() instanceof MdObject owner && owner.getName() != null) {
                return owner.eClass().getName() + "." + owner.getName() + ".Predefined." + String.join(".", segments);
            }
            return String.join(".", segments);
        }
        if (target instanceof MdObject md && md.getName() != null) {
            return md.eClass().getName() + "." + md.getName();
        }
        return target.eClass().getName();
    }

    @SuppressWarnings("unchecked")
    static List<Map<String, Object>> renderLinks(EObject object) {
        if (object == null || !supportsLinks(object.eClass())) return List.of();
        EStructuralFeature feature = object.eClass().getEStructuralFeature(CHOICE_PARAMETER_LINKS);
        List<ChoiceParameterLink> items = (List<ChoiceParameterLink>) object.eGet(feature);
        return renderLinksList(items);
    }

    static List<Map<String, Object>> renderLinksList(List<ChoiceParameterLink> items) {
        List<Map<String, Object>> out = new ArrayList<>();
        if (items == null) return out;
        for (ChoiceParameterLink link : items) {
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("name", link.getName());
            entry.put("dataPath", displayField(link.getField()));
            entry.put("valueChange", link.getChangeMode() == null ? "Clear" : link.getChangeMode().getLiteral());
            out.add(entry);
        }
        return out;
    }

    static String displayField(Field field) {
        if (field == null) return null;
        if (field.eContainer() instanceof Constant c && c.getName() != null && !c.getName().isBlank()) {
            if (field.getName() == null || "Value".equalsIgnoreCase(field.getName())) {
                return "Constant." + c.getName();
            }
        }
        if (field.eContainer() instanceof BasicTabularSection ts && ts.getName() != null && !ts.getName().isBlank()
                && field.getName() != null && !field.getName().isBlank()) {
            return ts.getName() + "." + field.getName();
        }
        return field.getName() != null ? field.getName() : field.getFieldId();
    }

    @SuppressWarnings("unchecked")
    static void applyParameters(EObject object, List<ChoiceParameter> items) {
        EStructuralFeature feature = object.eClass().getEStructuralFeature(CHOICE_PARAMETERS);
        List<ChoiceParameter> list = (List<ChoiceParameter>) object.eGet(feature);
        list.clear();
        list.addAll(items);
    }

    @SuppressWarnings("unchecked")
    static void applyLinks(EObject object, List<ChoiceParameterLink> items) {
        EStructuralFeature feature = object.eClass().getEStructuralFeature(CHOICE_PARAMETER_LINKS);
        List<ChoiceParameterLink> list = (List<ChoiceParameterLink>) object.eGet(feature);
        list.clear();
        list.addAll(items);
    }

    static List<Map<String, Object>> reference(EObject object, Context context) {
        List<Map<String, Object>> out = new ArrayList<>();
        if (object == null) return out;
        if (supportsParameters(object.eClass())) {
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("name", CHOICE_PARAMETERS);
            entry.put("type", "array");
            entry.put("items", "{name, value, valueType?}");
            entry.put("note", "Choice filter parameters (boolean, number, string, enum/predefined reference or array). Replaces the list; empty array clears it.");
            entry.put("current", renderParameters(object));
            out.add(entry);
        }
        if (supportsLinks(object.eClass())) {
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("name", CHOICE_PARAMETER_LINKS);
            entry.put("type", "array");
            entry.put("items", "{name, dataPath, valueChange?}");
            entry.put("note", "Choice parameter links to fields (valueChange: Clear or DontChange). Replaces the list; empty array clears it.");
            if (context != null) {
                List<String> fields = context.candidateFields().stream()
                        .map(ChoiceProperties::displayField).filter(Objects::nonNull).toList();
                if (!fields.isEmpty()) entry.put("values", fields);
            }
            entry.put("current", renderLinks(object));
            out.add(entry);
        }
        return out;
    }
}
