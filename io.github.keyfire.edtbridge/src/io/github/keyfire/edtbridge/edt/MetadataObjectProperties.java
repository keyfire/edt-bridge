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

import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Function;

import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.eclipse.emf.ecore.util.EcoreUtil;

import com._1c.g5.v8.dt.metadata.mdclass.BasicDbObject;
import com._1c.g5.v8.dt.metadata.mdclass.BasicForm;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.Constant;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassPackage;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.v8.dt.mcore.Field;
import com._1c.g5.v8.dt.mcore.TypeDescription;

import io.github.keyfire.edtbridge.core.AllowedValues;
import io.github.keyfire.edtbridge.edt.MetadataSettingsGateway.Change;

/** The supported metadata object properties and their values in the live EDT model. */
final class MetadataObjectProperties {
    private static final String TYPE = "type";
    private static final String DATA_LOCK_FIELDS = "dataLockFields";
    private static final MetadataProperties SCALARS = new MetadataProperties(
            "rootURL", "includeInCommandInterface", "methodName",
            "codeType", "codeLength", "descriptionLength", "orderLength",
            "numberType", "numberLength", "posting",
            "dataLockControlMode", "createOnInput",
            "interfaceCompatibilityMode", "compatibilityMode", "briefInformationRu",
            "objectPresentationRu", "extendedObjectPresentationRu", "listPresentationRu",
            "extendedListPresentationRu", "recordPresentationRu", "extendedRecordPresentationRu",
            "extendedPresentationRu");

    private record FormSlot(EReference feature, List<BasicForm> candidates) { }

    private MetadataObjectProperties() {}

    static boolean supports(EObject object) {
        return object != null && (!SCALARS.available(object.eClass()).isEmpty() || !formSlots(object).isEmpty());
    }

    static List<Map<String, Object>> reference(EObject object) {
        var properties = new ArrayList<>(SCALARS.reference(object));
        if (object instanceof Constant constant) {
            var entry = new LinkedHashMap<String, Object>();
            entry.put("name", TYPE);
            entry.put("type", "type");
            entry.put("note", "Value type in the grammar of edt_add_attribute.");
            entry.put("current", GatewaySupport.renderType(constant.getType()));
            properties.add(entry);
        }
        if (object instanceof BasicDbObject databaseObject) {
            var entry = new LinkedHashMap<String, Object>();
            entry.put("name", DATA_LOCK_FIELDS);
            entry.put("type", "array");
            entry.put("items", "string");
            entry.put("note", "Field names in this object. Replaces the whole list. An empty array clears it.");
            entry.put("values", databaseObject.getFields().stream().filter(field -> !field.eIsProxy())
                    .map(Field::getName).filter(Objects::nonNull).toList());
            entry.put("current", lockNames(databaseObject.getDataLockFields()));
            properties.add(entry);
        }
        for (var slotEntry : formSlots(object).entrySet()) {
            String slotName = slotEntry.getKey();
            FormSlot slot = slotEntry.getValue();
            var entry = new LinkedHashMap<String, Object>();
            entry.put("name", slotName);
            entry.put("type", "string");
            entry.put("note", "Name or FQN of an existing form of this object; an empty string clears it.");
            entry.put("values", slot.candidates().stream()
                    .map(BasicForm::getName).filter(Objects::nonNull).toList());
            Object current = object.eGet(slot.feature());
            if (current instanceof BasicForm form && form.getName() != null) {
                entry.put("current", form.getName());
            }
            properties.add(entry);
        }
        return properties;
    }

    static Map<String, Object> current(EObject object) {
        var result = new LinkedHashMap<>(SCALARS.current(object));
        for (var slotEntry : formSlots(object).entrySet()) {
            Object current = object.eGet(slotEntry.getValue().feature());
            if (current instanceof BasicForm form && form.getName() != null) {
                result.put(slotEntry.getKey(), form.getName());
            }
        }
        return result;
    }

    static Map<String, Change> update(EObject object, Map<String, Object> properties,
            Function<String, TypeDescription> resolveType, boolean apply) {
        var scalars = new LinkedHashMap<>(properties);
        Object requestedType = scalars.remove(TYPE);
        Object requestedLocks = scalars.remove(DATA_LOCK_FIELDS);
        Map<String, FormSlot> slots = formSlots(object);
        Map<String, BasicForm> formUpdates = new LinkedHashMap<>();
        for (String slotName : List.copyOf(scalars.keySet())) {
            FormSlot slot = slots.get(slotName);
            if (slot == null) continue;
            Object raw = scalars.remove(slotName);
            formUpdates.put(slotName, resolveFormSlot(object, slotName, slot, raw));
        }

        Map<EStructuralFeature, Object> scalarValues;
        try {
            scalarValues = SCALARS.validate(object.eClass(), scalars, "object property");
        } catch (IllegalArgumentException invalid) {
            if (!slots.isEmpty()) {
                for (String key : scalars.keySet()) {
                    if (!SCALARS.available(object.eClass()).contains(key)) {
                        throw new IllegalArgumentException(AllowedValues.unsupportedName(
                                "object property", key, allSupportedNames(object, slots)));
                    }
                }
            }
            throw invalid;
        }
        Constant constant = object instanceof Constant value ? value : null;
        TypeDescription newType = null;
        if (properties.containsKey(TYPE)) {
            if (constant == null) throw new IllegalArgumentException("type is only supported on Constant");
            if (!(requestedType instanceof String spec) || spec.isBlank()) {
                throw new IllegalArgumentException("type must be a value type string, as in edt_add_attribute");
            }
            newType = resolveType.apply(spec);
            if (newType == null) throw new IllegalArgumentException("invalid constant type: " + spec);
        }
        BasicDbObject databaseObject = object instanceof BasicDbObject value ? value : null;
        List<Field> newLocks = null;
        if (properties.containsKey(DATA_LOCK_FIELDS)) {
            if (databaseObject == null) {
                throw new IllegalArgumentException("dataLockFields is unavailable for " + object.eClass().getName());
            }
            newLocks = lockFields(databaseObject, requestedLocks);
        }

        var changes = new LinkedHashMap<String, Change>();
        var scalarNames = scalars.keySet().iterator();
        for (var entry : scalarValues.entrySet()) {
            EStructuralFeature feature = entry.getKey();
            String name = scalarNames.next();
            Object before = MetadataProperties.current(object, feature);
            Object after = feature.isMany() && "".equals(entry.getValue()) ? null
                    : MetadataProperties.display(entry.getValue());
            if (!Objects.equals(before, after)) {
                changes.put(name, new Change(before, after));
                if (apply) MetadataProperties.apply(object, feature, entry.getValue());
            }
        }
        if (newType != null && !EcoreUtil.equals(constant.getType(), newType)) {
            changes.put(TYPE, new Change(GatewaySupport.renderType(constant.getType()),
                    GatewaySupport.renderType(newType)));
            if (apply) constant.setType(newType);
        }
        if (newLocks != null && !databaseObject.getDataLockFields().equals(newLocks)) {
            changes.put(DATA_LOCK_FIELDS, new Change(lockNames(databaseObject.getDataLockFields()), lockNames(newLocks)));
            if (apply) {
                databaseObject.getDataLockFields().clear();
                databaseObject.getDataLockFields().addAll(newLocks);
            }
        }
        for (var entry : formUpdates.entrySet()) {
            String slotName = entry.getKey();
            FormSlot slot = slots.get(slotName);
            BasicForm target = entry.getValue();
            Object currentValue = object.eGet(slot.feature());
            BasicForm currentForm = currentValue instanceof BasicForm form ? form : null;
            String before = currentForm == null ? null : currentForm.getName();
            String after = target == null ? null : target.getName();
            if (!Objects.equals(before, after)) {
                changes.put(slotName, new Change(before, after));
                if (apply) {
                    if (target == null) object.eUnset(slot.feature());
                    else object.eSet(slot.feature(), target);
                }
            }
        }
        return changes;
    }

    private static List<String> allSupportedNames(EObject object, Map<String, FormSlot> slots) {
        var names = new ArrayList<>(SCALARS.available(object.eClass()));
        if (object instanceof Constant) names.add(TYPE);
        if (object instanceof BasicDbObject) names.add(DATA_LOCK_FIELDS);
        names.addAll(slots.keySet());
        return names;
    }

    private static Map<String, FormSlot> formSlots(EObject object) {
        if (object == null) return Map.of();
        EReference formsFeature = FormWriteGateway.findFormsFeature(object.eClass());
        if (formsFeature == null) return Map.of();
        List<BasicForm> ownedForms = FormWriteGateway.formsOf(object, formsFeature);
        EClass basicForm = MdClassPackage.Literals.BASIC_FORM;
        List<EReference> refs = new ArrayList<>();
        for (EReference ref : object.eClass().getEAllReferences()) {
            if (ref.isMany() || ref.isContainment() || !ref.isChangeable()) continue;
            EClass refType = ref.getEReferenceType();
            if (refType == null || !basicForm.isSuperTypeOf(refType)) continue;
            String name = ref.getName();
            if ((name.startsWith("default") || name.startsWith("auxiliary")) && name.endsWith("Form")) {
                refs.add(ref);
            }
        }
        refs.sort(Comparator.comparing((EReference r) -> r.getName().startsWith("auxiliary"))
                .thenComparing(EReference::getName));
        Map<String, FormSlot> slots = new LinkedHashMap<>();
        for (EReference ref : refs) {
            List<BasicForm> candidates = ownedForms.stream()
                    .filter(form -> form != null && !form.eIsProxy()
                            && ref.getEReferenceType().isSuperTypeOf(form.eClass()))
                    .toList();
            slots.put(ref.getName(), new FormSlot(ref, candidates));
        }
        return slots;
    }

    private static BasicForm resolveFormSlot(EObject owner, String slotName, FormSlot slot, Object raw) {
        if (!(raw instanceof String text)) {
            throw new IllegalArgumentException(slotName + " must be a form name string (empty string clears it)");
        }
        String trimmed = text.trim();
        if (trimmed.isEmpty()) return null;
        String ownerPrefix = owner instanceof Configuration
                ? "CommonForm."
                : (owner instanceof MdObject md && md.getName() != null
                        ? owner.eClass().getName() + "." + md.getName() + ".Form."
                        : null);
        BasicForm matched = null;
        for (BasicForm candidate : slot.candidates()) {
            String name = candidate.getName();
            if (name == null) continue;
            boolean matches = trimmed.equalsIgnoreCase(name)
                    || (ownerPrefix != null && trimmed.equalsIgnoreCase(ownerPrefix + name));
            if (!matches) continue;
            if (matched != null) {
                throw new IllegalArgumentException("ambiguous form \"" + trimmed + "\" for " + slotName);
            }
            matched = candidate;
        }
        if (matched == null) {
            List<String> available = slot.candidates().stream()
                    .map(BasicForm::getName).filter(Objects::nonNull).toList();
            String suffix = available.isEmpty()
                    ? " (this object has no forms)"
                    : "; available forms: " + String.join(", ", available);
            throw new IllegalArgumentException("form \"" + trimmed + "\" not found for " + slotName + suffix);
        }
        return matched;
    }

    private static List<String> lockNames(List<Field> fields) {
        return fields.stream().map(Field::getName).toList();
    }

    private static List<Field> lockFields(BasicDbObject owner, Object value) {
        if (!(value instanceof List<?> requested)) {
            throw new IllegalArgumentException("dataLockFields must be an array of field names");
        }
        var fields = new ArrayList<Field>();
        for (Object element : requested) {
            if (!(element instanceof String name) || name.isBlank()) {
                throw new IllegalArgumentException("dataLockFields must contain nonempty field names");
            }
            Field matched = null;
            for (Field candidate : owner.getFields()) {
                if (candidate.eIsProxy() || !(name.equalsIgnoreCase(candidate.getName())
                        || name.equalsIgnoreCase(candidate.getNameRu()))) continue;
                if (matched != null) throw new IllegalArgumentException("ambiguous data lock field: " + name);
                matched = candidate;
            }
            if (matched == null) throw new IllegalArgumentException("data lock field not found on this object: " + name);
            if (fields.contains(matched)) throw new IllegalArgumentException("duplicate data lock field: " + name);
            fields.add(matched);
        }
        return fields;
    }
}
