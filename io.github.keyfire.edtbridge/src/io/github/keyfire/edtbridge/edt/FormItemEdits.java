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
import java.util.function.Consumer;
import org.eclipse.emf.common.util.EMap;
import org.eclipse.emf.common.util.Enumerator;
import org.eclipse.emf.ecore.EEnum;
import org.eclipse.emf.ecore.EEnumLiteral;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EStructuralFeature;
import com._1c.g5.v8.dt.form.model.*;
import io.github.keyfire.edtbridge.core.AllowedValues;
import io.github.keyfire.edtbridge.core.ColorNames;
import io.github.keyfire.edtbridge.core.FormPropertyValues;
import com._1c.g5.v8.dt.form.service.item.IFormItemMovementService;
import com._1c.g5.v8.dt.mcore.*;

/** Validated edits over the EDT form model, shared by preflight and apply. */
public final class FormItemEdits {
    private FormItemEdits() { }
    private static final Set<String> SETTINGS = Set.of("groupDirection", "scrollOnCompress", "representation", "showTitle",
            "united", "titleLocation", "maxHeight", "verticalStretch", "fieldType", "choiceList", "width", "height", "horizontalStretch",
            "choiceButton", "clearButton", "textEdit", "listChoiceMode", "choiceFoldersAndItems", "readOnly",
            "format", "editFormat", "autoMaxWidth", "hyperlink", "checkBoxType", "tableAutoWidth",
            "changeRowSet", "autoInsertNewRow", "changeRowOrder", "selectionMode", "initialTreeView",
            "initialRowActivation", "cellHyperlinksRepresentation", "header", "showCommandBar",
            "defaultButton", "buttonImportance", "showAsCard",
            "multiLine", "wrap", "picture", "pictureColor", "backgroundDisplay");

    /** A zero-based destination index in the sibling list after excluding the moved item. */
    public static final class Position {
        public final FormItem item;
        public final FormItemContainer parent;
        public final int index;
        Position(FormItem item, FormItemContainer parent, int index) {
            this.item = item; this.parent = parent; this.index = index;
        }
        public String describe() {
            return "index " + index + " in " + (parent instanceof FormItem
                    ? ((FormItem) parent).getName() : "form root");
        }
        public void apply(IFormItemMovementService movement) {
            if (item.eContainer() == parent && parent.getItems().indexOf(item) == index) { return; }
            if (!movement.move(item, parent, index)) {
                throw new IllegalArgumentException("EDT refused the destination container");
            }
        }
        public void placeAdded(FormItem created) {
            parent.getItems().move(index, created);
        }
    }

    /** No model object is changed while resolving the destination. Omitted parent keeps a moved item's parent. */
    public static Position position(Form form, FormItem item, String parentName, Integer index,
            String beforeItem, String afterItem) {
        if (item != null && !isListMember(item)) {
            throw new IllegalArgumentException("a structural command bar cannot be moved");
        }
        int selectors = (index == null ? 0 : 1) + (beforeItem == null ? 0 : 1) + (afterItem == null ? 0 : 1);
        if (selectors > 1) { throw new IllegalArgumentException("index, beforeItem and afterItem are mutually exclusive"); }
        FormItemContainer parent;
        if (parentName == null && item != null) {
            if (!(item.eContainer() instanceof FormItemContainer)) {
                throw new IllegalArgumentException("the item is not a movable member of a container");
            }
            parent = (FormItemContainer) item.eContainer();
        } else if (parentName == null || parentName.isBlank()) {
            parent = form;
        } else {
            FormItem target = findUnique(form, parentName);
            if (!(target instanceof FormItemContainer)) {
                throw new IllegalArgumentException("parent container not found: " + parentName);
            }
            parent = (FormItemContainer) target;
        }
        if (item != null) {
            for (EObject owner = parent; owner != null; owner = owner.eContainer()) {
                if (owner == item) { throw new IllegalArgumentException("an item cannot be moved into itself or its descendants"); }
            }
            compatible(item, parent);
        }
        List<FormItem> siblings = new ArrayList<>(parent.getItems());
        siblings.remove(item);
        int destination = siblings.size();
        if (index != null) {
            destination = index.intValue();
        } else if (beforeItem != null || afterItem != null) {
            String anchor = beforeItem != null ? beforeItem : afterItem;
            if (anchor.isBlank()) { throw new IllegalArgumentException("the anchor item name cannot be blank"); }
            FormItem sibling = findUnique(siblings, anchor);
            if (sibling == null || !siblings.contains(sibling)) {
                throw new IllegalArgumentException("anchor is not a direct sibling in the destination: " + anchor);
            }
            destination = siblings.indexOf(sibling) + (afterItem == null ? 0 : 1);
        }
        if (destination < 0 || destination > siblings.size()) {
            throw new IllegalArgumentException("index must be between 0 and " + siblings.size());
        }
        return new Position(item, parent, destination);
    }

    public static boolean isListMember(FormItem item) {
        return item.eContainer() instanceof FormItemContainer
                && ((FormItemContainer) item.eContainer()).getItems().contains(item);
    }

    /** Include the native command bar without turning it into a regular group. */
    public static List<FormItem> children(FormItemContainer parent) {
        List<FormItem> result = new ArrayList<>();
        if (parent instanceof CommandBarHolder) {
            AutoCommandBar bar = ((CommandBarHolder) parent).getAutoCommandBar();
            if (bar != null) { result.add(bar); }
        }
        result.addAll(parent.getItems());
        return result;
    }

    public static FormItem findUnique(Form form, String name) {
        return findUnique(children(form), name);
    }

    public static FormItem findUnique(List<FormItem> roots, String name) {
        List<FormItem> matches = new ArrayList<>();
        collectMatches(roots, name, matches);
        if (matches.size() > 1) { throw new IllegalArgumentException("ambiguous form item name: " + name); }
        return matches.isEmpty() ? null : matches.get(0);
    }
    private static void collectMatches(List<FormItem> roots, String name, List<FormItem> matches) {
        for (FormItem item : roots) {
            if (name != null && name.equalsIgnoreCase(item.getName())) { matches.add(item); }
            if (item instanceof FormItemContainer) { collectMatches(children((FormItemContainer) item), name, matches); }
        }
    }
    private static Table tableOf(EObject item) {
        for (EObject o = item; o != null; o = o.eContainer()) { if (o instanceof Table) { return (Table) o; } }
        return null;
    }
    private static boolean commandContainer(EObject item) {
        if (item instanceof AutoCommandBar) { return true; }
        if (!(item instanceof FormGroup)) { return false; }
        ManagedFormGroupType type = ((FormGroup) item).getType();
        return type == ManagedFormGroupType.COMMAND_BAR || type == ManagedFormGroupType.BUTTON_GROUP
                || type == ManagedFormGroupType.POPUP;
    }

    static boolean isTableCommandBar(FormItemContainer parent) {
        boolean inCommandBar = false;
        for (EObject o = parent; o != null; o = o.eContainer()) {
            if (o instanceof AutoCommandBar
                    || (o instanceof FormGroup group && group.getType() == ManagedFormGroupType.COMMAND_BAR)) {
                inCommandBar = true;
            } else if (o instanceof Table) {
                return inCommandBar;
            }
        }
        return false;
    }

    static boolean isCommandBarPlacement(FormItemContainer parent) {
        if (parent instanceof AutoCommandBar) {
            return true;
        }
        if (parent instanceof FormGroup group) {
            ManagedFormGroupType type = group.getType();
            if (type == ManagedFormGroupType.COMMAND_BAR) {
                return true;
            }
            if (type == ManagedFormGroupType.BUTTON_GROUP) {
                for (EObject o = parent.eContainer(); o != null; o = o.eContainer()) {
                    if (o instanceof AutoCommandBar
                            || (o instanceof FormGroup ancestor && ancestor.getType() == ManagedFormGroupType.COMMAND_BAR)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    /**
     * Advisory warning for a button added to a command bar: table commands left at
     * {@code currentRowUse=Auto} stay disabled without a current row, and command-bar buttons
     * without an explicit {@code buttonImportance} (and not {@code defaultButton=true}) may be
     * highlighted as the main button in the Version 8.5 interface.
     */
    public static String buttonWarning(FormItemContainer parent, FormCommand command, Map<String, Object> settings) {
        if (parent == null) {
            return null;
        }
        List<String> hints = new ArrayList<>();
        if (isTableCommandBar(parent) && command != null) {
            CurrentRowUse rowUse = command.getCurrentRowUse();
            if (rowUse == null || rowUse == CurrentRowUse.AUTO) {
                hints.add("Button on a table command bar uses command \"" + command.getName()
                        + "\" with currentRowUse=Auto, so it will be disabled without a current row; "
                        + "for table-wide commands (e.g. Refresh), set currentRowUse=\"DontUse\" via "
                        + "edt_add_form_command / edt_modify_form_command.");
            }
        }
        boolean hasImportance = settings != null && settings.get("buttonImportance") != null;
        boolean isDefault = settings != null && Boolean.TRUE.equals(settings.get("defaultButton"));
        if (isCommandBarPlacement(parent) && !hasImportance && !isDefault) {
            hints.add("In the Version 8.5 interface, the first visible button of a command bar without "
                    + "buttonImportance=\"Normal\" may be highlighted as the main (yellow) button; set "
                    + "buttonImportance=\"Normal\" explicitly for ordinary buttons.");
        }
        return hints.isEmpty() ? null : String.join(" ", hints);
    }
    private static void compatible(FormItem item, FormItemContainer parent) {
        if (item.eContainer() == parent) { return; }
        Table sourceTable = tableOf(item.eContainer()), targetTable = tableOf(parent);
        if (sourceTable != targetTable && (sourceTable != null || targetTable != null)) {
            throw new IllegalArgumentException("moving across table boundaries would change data bindings; move within the same table");
        }
        if (commandContainer(item.eContainer()) != commandContainer(parent) && !(item instanceof Button)) {
            throw new IllegalArgumentException("moving across command-bar boundaries would change the item kind");
        }
        if (item instanceof FormGroup) {
            ManagedFormGroupType itemType = ((FormGroup) item).getType();
            if (commandContainer(parent) && itemType == ManagedFormGroupType.COMMAND_BAR
                    || !commandContainer(parent) && (itemType == ManagedFormGroupType.BUTTON_GROUP
                            || itemType == ManagedFormGroupType.POPUP)
                    || targetTable == null && itemType == ManagedFormGroupType.COLUMN_GROUP) {
                throw new IllegalArgumentException("the destination would require changing the group kind");
            }
        }
        if (commandContainer(parent) && !(item instanceof Button)
                && (!(item instanceof FormGroup) || !commandContainer(item))) {
            throw new IllegalArgumentException("a command container accepts buttons and command groups");
        }
        if (parent instanceof FormGroup) {
            ManagedFormGroupType type = ((FormGroup) parent).getType();
            if (type == ManagedFormGroupType.PAGES
                    && (!(item instanceof FormGroup) || ((FormGroup) item).getType() != ManagedFormGroupType.PAGE)) {
                throw new IllegalArgumentException("a Pages container accepts Page groups");
            }
            if (commandContainer(parent) && !(item instanceof Button)
                    && (!(item instanceof FormGroup) || !commandContainer(item))) {
                throw new IllegalArgumentException("a command container accepts buttons and command groups");
            }
        }
        if (item instanceof FormGroup && ((FormGroup) item).getType() == ManagedFormGroupType.PAGE
                && (!(parent instanceof FormGroup) || ((FormGroup) parent).getType() != ManagedFormGroupType.PAGES)) {
            throw new IllegalArgumentException("a Page group requires a Pages container");
        }
    }

    public static ManagedFormFieldType fieldType(Object name) {
        if (!(name instanceof String)) { throw new IllegalArgumentException("fieldType must be a string"); }
        for (ManagedFormFieldType type : ManagedFormFieldType.values()) {
            if (!Set.of("InputField", "LabelField", "RadioButtonField", "CheckBoxField", "HTMLDocumentField").contains(type.getLiteral())) { continue; }
            if (type.getLiteral().equalsIgnoreCase((String) name) || type.name().equalsIgnoreCase((String) name)) { return type; }
        }
        throw new IllegalArgumentException("fieldType must be InputField, LabelField, RadioButtonField, CheckBoxField or HTMLDocumentField");
    }
    private static FieldExtInfo fieldInfo(ManagedFormFieldType type) {
        if ("HTMLDocumentField".equals(type.getLiteral())) { return FormFactory.eINSTANCE.createHtmlFieldExtInfo(); }
        switch (type) {
            case INPUT_FIELD: return FormFactory.eINSTANCE.createInputFieldExtInfo();
            case LABEL_FIELD: return FormFactory.eINSTANCE.createLabelFieldExtInfo();
            case RADIO_BUTTON_FIELD: return FormFactory.eINSTANCE.createRadioButtonsFieldExtInfo();
            case CHECK_BOX_FIELD: return FormFactory.eINSTANCE.createCheckBoxFieldExtInfo();
            default: throw new IllegalArgumentException("unsupported field type: " + type);
        }
    }
    private static EObject effectiveInfo(FormItem item, Map<String, Object> settings) {
        if (item instanceof FormField) {
            if (settings.containsKey("fieldType")) { return fieldInfo(fieldType(settings.get("fieldType"))); }
            return ((FormField) item).getExtInfo();
        }
        if (item instanceof Decoration decoration) { return decoration.getExtInfo(); }
        return item instanceof FormGroup ? ((FormGroup) item).getExtInfo() : null;
    }
    private static final class Assignment {
        final String key; final Object value;
        Assignment(String key, Object value) { this.key = key; this.value = value; }
    }
    public static void validateSettings(FormItem item, Map<String, Object> settings) {
        assignments(item, settings);
    }
    private static List<Assignment> assignments(FormItem item, Map<String, Object> settings) {
        List<Assignment> result = new ArrayList<>();
        EObject info = effectiveInfo(item, settings);
        for (Map.Entry<String, Object> entry : settings.entrySet()) {
            String key = entry.getKey(); Object value = entry.getValue();
            if (!SETTINGS.contains(key)) {
                throw new IllegalArgumentException(AllowedValues.unsupportedName("form item property", key, settingNames(item)));
            }
            if ("fieldType".equals(key)) {
                if (!(item instanceof FormField)) { throw new IllegalArgumentException("fieldType requires a field"); }
                fieldType(value); continue;
            }
            if ("choiceList".equals(key)) {
                if (!(info instanceof InputFieldExtInfo) && !(info instanceof RadioButtonsFieldExtInfo)) {
                    throw new IllegalArgumentException("choiceList requires InputField or RadioButtonField");
                }
                choices(value); result.add(new Assignment(key, value)); continue;
            }
            if ("picture".equals(key)) {
                propertyTarget(item, info, key);
                result.add(new Assignment(key, picture(value))); continue;
            }
            if ("pictureColor".equals(key)) {
                propertyTarget(item, info, key);
                result.add(new Assignment(key, pictureColor(value))); continue;
            }
            if ("showCommandBar".equals(key)) {
                propertyTarget(item, info, key);
                result.add(new Assignment(key, FormPropertyValues.parseShowCommandBar(value))); continue;
            }
            EObject target = propertyTarget(item, info, key);
            if (isInputFormat(key)) {
                if (!(value instanceof String)) { throw new IllegalArgumentException(key + " must be a string"); }
                result.add(new Assignment(key, value));
                continue;
            }
            String featureName = featureName(item, key);
            EStructuralFeature feature = target.eClass().getEStructuralFeature(featureName);
            if (feature == null || !feature.isChangeable() || feature.isMany()) {
                throw new IllegalArgumentException(AllowedValues.unavailable(key, item.eClass().getName(), settingNames(item)));
            }
            Object converted = convert(feature, value, key);
            result.add(new Assignment(key, converted));
        }
        return result;
    }
    private static String featureName(FormItem item, String key) {
        if ("groupDirection".equals(key)) { return "group"; }
        if ("titleLocation".equals(key) && item instanceof FormGroup) { return "childItemsTitleLocation"; }
        if ("tableAutoWidth".equals(key)) { return "autoWidthInTable"; }
        if ("backgroundDisplay".equals(key)) { return "backgroundShowMode"; }
        return key;
    }
    /**
     * The picture to store: one the form tools have looked up in the project, or none for an empty
     * string. A name that was not looked up cannot be stored, since only the model knows it.
     */
    private static Picture picture(Object value) {
        if (value instanceof Picture picture) { return picture; }
        if (value instanceof String text && text.isBlank()) { return null; }
        if (value instanceof String) { throw new IllegalStateException("a picture is looked up in the project model"); }
        throw new IllegalArgumentException("picture must be a string such as StdPicture.Post");
    }
    private static Color pictureColor(Object value) {
        if (value instanceof Color color) { return color; }
        if (value instanceof String text) {
            ColorNames.Spec spec = ColorNames.parse(text);
            if (spec == null) { return null; }
            if (spec.kind() == ColorNames.Kind.AUTO) { return McoreFactory.eINSTANCE.createAutoColor(); }
            if (spec.kind() == ColorNames.Kind.RGB) {
                ColorDef color = McoreFactory.eINSTANCE.createColorDef();
                color.setRed(spec.red());
                color.setGreen(spec.green());
                color.setBlue(spec.blue());
                return color;
            }
            throw new IllegalStateException("a named color is looked up in the project model");
        }
        throw new IllegalArgumentException("pictureColor must be a color string such as #RRGGBB, Auto or StyleColor.<Name>");
    }
    private static EObject propertyTarget(FormItem item, EObject info, String key) {
        if ("picture".equals(key)) {
            if (!(info instanceof PictureDecorationExtInfo) && !(info instanceof InputFieldExtInfo)) {
                throw new IllegalArgumentException("picture requires a picture decoration or an input field");
            }
            return info;
        }
        if ("pictureColor".equals(key) || "backgroundDisplay".equals(key)) {
            if (!(info instanceof PictureDecorationExtInfo) && !(info instanceof ImageFieldExtInfo)) {
                throw new IllegalArgumentException(key + " requires a picture decoration or picture field");
            }
            return info;
        }
        if ("hyperlink".equals(key)) {
            if (!(info instanceof LabelFieldExtInfo) && !(info instanceof LabelDecorationExtInfo)
                    && !(info instanceof PictureDecorationExtInfo) && !(info instanceof ImageFieldExtInfo)) {
                throw new IllegalArgumentException("hyperlink requires a label field, picture field or decoration");
            }
            return info;
        }
        if ("checkBoxType".equals(key)) {
            if (!(info instanceof CheckBoxFieldExtInfo)) {
                throw new IllegalArgumentException("checkBoxType requires a check box field");
            }
            return info;
        }
        if ("tableAutoWidth".equals(key)) {
            if (!(item instanceof FormField)) {
                throw new IllegalArgumentException("tableAutoWidth requires a form field");
            }
            return item;
        }
        if ("showAsCard".equals(key)) {
            if (item instanceof Button) { return item; }
            if (info instanceof UsualGroupExtInfo) { return info; }
            throw new IllegalArgumentException("showAsCard requires a usual group or a button");
        }
        if ("groupDirection".equals(key)) {
            if (!(info instanceof UsualGroupExtInfo) && !(info instanceof PageGroupExtInfo)
                    && !(info instanceof ColumnGroupExtInfo)) {
                throw new IllegalArgumentException(key + " requires a usual group, a page or a column group");
            }
            return info;
        }
        if ("showTitle".equals(key)) {
            if (!(info instanceof UsualGroupExtInfo) && !(info instanceof ColumnGroupExtInfo)) {
                throw new IllegalArgumentException(key + " requires a usual group or a column group");
            }
            return info;
        }
        if ("scrollOnCompress".equals(key)) {
            if (!(info instanceof UsualGroupExtInfo) && !(info instanceof PageGroupExtInfo)) {
                throw new IllegalArgumentException(key + " requires a usual group or a page");
            }
            return info;
        }
        if ("united".equals(key)
                || "representation".equals(key) && item instanceof FormGroup
                || "titleLocation".equals(key) && item instanceof FormGroup) {
            if (!(info instanceof UsualGroupExtInfo)) { throw new IllegalArgumentException(key + " requires a usual group"); }
            return info;
        }
        if ("autoMaxWidth".equals(key) || "format".equals(key)) {
            if (!(info instanceof InputFieldExtInfo) && !(info instanceof LabelFieldExtInfo)) {
                throw new IllegalArgumentException(key + " requires an input field or label field");
            }
            return info;
        }
        if (Set.of("choiceButton", "clearButton", "textEdit", "listChoiceMode", "choiceFoldersAndItems",
                "editFormat", "multiLine", "wrap").contains(key)) {
            if (!(info instanceof InputFieldExtInfo)) { throw new IllegalArgumentException(key + " requires an input field"); }
            return info;
        }
        if (Set.of("changeRowSet", "autoInsertNewRow", "changeRowOrder", "selectionMode", "initialTreeView",
                "initialRowActivation", "cellHyperlinksRepresentation", "header", "showCommandBar")
                .contains(key) && !(item instanceof Table)) {
            throw new IllegalArgumentException(key + " requires a table");
        }
        if (Set.of("defaultButton", "buttonImportance").contains(key) && !(item instanceof Button)) {
            throw new IllegalArgumentException(key + " requires a button");
        }
        if ("maxHeight".equals(key) || item instanceof FormField
                && Set.of("width", "height", "horizontalStretch", "verticalStretch").contains(key)) {
            if (info == null) { throw new IllegalArgumentException(key + " requires field ext-info"); }
            return info;
        }
        return item;
    }
    private static boolean isInputFormat(String key) {
        return "format".equals(key) || "editFormat".equals(key);
    }
    @SuppressWarnings("unchecked")
    private static EMap<String, String> formats(EObject info, String key) {
        EStructuralFeature feature = info.eClass().getEStructuralFeature(key);
        return (EMap<String, String>) info.eGet(feature);
    }
    private static Object convert(EStructuralFeature feature, Object value, String key) {
        if (feature.getEType() instanceof EEnum) {
            if (!(value instanceof String)) { throw new IllegalArgumentException(key + " must be an enum string"); }
            for (EEnumLiteral literal : ((EEnum) feature.getEType()).getELiterals()) {
                if (literal.getLiteral().equalsIgnoreCase((String) value) || literal.getName().equalsIgnoreCase((String) value)) {
                    return literal.getInstance();
                }
            }
            throw new IllegalArgumentException(AllowedValues.unknownValue(key, value, literals((EEnum) feature.getEType())));
        }
        Class<?> type = feature.getEType().getInstanceClass();
        if (type == boolean.class || type == Boolean.class) {
            if (!(value instanceof Boolean)) { throw new IllegalArgumentException(key + " must be boolean"); }
            return value;
        }
        if (type == int.class || type == Integer.class) {
            if (!(value instanceof Number)) { throw new IllegalArgumentException(key + " must be a nonnegative integer"); }
            BigDecimal number = new BigDecimal(value.toString());
            try { int n = number.intValueExact(); if (n >= 0) { return n; } } catch (ArithmeticException ignored) { }
            throw new IllegalArgumentException(key + " must be a nonnegative integer");
        }
        throw new IllegalArgumentException("unsupported property type: " + key);
    }
    private static List<String> literals(EEnum enumeration) {
        List<String> result = new ArrayList<>();
        for (EEnumLiteral literal : enumeration.getELiterals()) { result.add(literal.getLiteral()); }
        return result;
    }
    private static List<String> settingNames(FormItem item) {
        List<String> result = new ArrayList<>();
        for (Map<String, Object> setting : describeSettings(item)) { result.add((String) setting.get("name")); }
        return result;
    }

    /**
     * The settings this item takes, as the write path would accept them: name, type, the literals of
     * an enumeration and the current value. A setting that the item's class or ext-info lacks is left out.
     */
    public static List<Map<String, Object>> describeSettings(FormItem item) {
        List<Map<String, Object>> result = new ArrayList<>();
        EObject info = effectiveInfo(item, Map.of());
        Map<String, Object> current = readSettings(item);
        for (String key : SETTINGS.stream().sorted().toList()) {
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("name", key);
            if ("fieldType".equals(key)) {
                if (!(item instanceof FormField)) { continue; }
                entry.put("type", "enum");
                entry.put("values", List.of("InputField", "LabelField", "RadioButtonField", "CheckBoxField", "HTMLDocumentField"));
            } else if ("choiceList".equals(key)) {
                if (!(info instanceof InputFieldExtInfo) && !(info instanceof RadioButtonsFieldExtInfo)) { continue; }
                entry.put("type", "array");
                entry.put("note", "entries {value, titleRu}; value is a string, number or boolean; an empty array clears the list");
            } else if ("showCommandBar".equals(key)) {
                try {
                    propertyTarget(item, info, key);
                } catch (IllegalArgumentException unavailable) { continue; }
                entry.put("type", "enum");
                entry.put("values", List.of("Auto", "true", "false"));
                entry.put("note", "boolean or \"Auto\"");
            } else {
                EStructuralFeature feature;
                try {
                    feature = propertyTarget(item, info, key).eClass().getEStructuralFeature(featureName(item, key));
                } catch (IllegalArgumentException unavailable) { continue; }
                if (feature == null || !feature.isChangeable() || (feature.isMany() && !isInputFormat(key))) { continue; }
                Class<?> type = feature.getEType().getInstanceClass();
                if (isInputFormat(key)) {
                    entry.put("type", "string");
                    entry.put("note", "Russian format string; empty clears the Russian value");
                } else if (feature.getEType() instanceof EEnum) {
                    entry.put("type", "enum");
                    entry.put("values", literals((EEnum) feature.getEType()));
                } else if (type == boolean.class || type == Boolean.class) {
                    entry.put("type", "boolean");
                } else if (type == int.class || type == Integer.class) {
                    entry.put("type", "integer");
                    entry.put("note", "nonnegative");
                } else if ("picture".equals(key)) {
                    entry.put("type", "string");
                    entry.put("note", "StdPicture.<Name>, CommonPicture.<Name> or БиблиотекаКартинок.<Name>; an empty string removes it");
                } else if ("pictureColor".equals(key)) {
                    entry.put("type", "string");
                    entry.put("note", "#RRGGBB, rgb(r, g, b), Auto, StyleColor.<Name>, StyleItem.<Name>, WebColor.<Name> or WindowsColor.<Name>; an empty string clears it");
                } else { continue; }
            }
            if (current.containsKey(key)) { entry.put("current", current.get(key)); }
            result.add(entry);
        }
        return result;
    }
    private static List<FormChoiceListDesTimeValue> choices(Object value) {
        if (!(value instanceof List<?>)) { throw new IllegalArgumentException("choiceList must be an array"); }
        List<FormChoiceListDesTimeValue> result = new ArrayList<>();
        for (Object raw : (List<?>) value) {
            if (!(raw instanceof Map<?, ?>)) { throw new IllegalArgumentException("each choiceList entry must be an object"); }
            Map<?, ?> choice = (Map<?, ?>) raw;
            if (!choice.containsKey("value") || !Set.of("value", "titleRu").containsAll(choice.keySet())) {
                throw new IllegalArgumentException("a choice needs value and optional titleRu");
            }
            FormChoiceListDesTimeValue target = FormFactory.eINSTANCE.createFormChoiceListDesTimeValue();
            Object scalar = choice.get("value");
            if (scalar instanceof String) {
                StringValue v = McoreFactory.eINSTANCE.createStringValue(); v.setValue((String) scalar); target.setValue(v);
            } else if (scalar instanceof Boolean) {
                BooleanValue v = McoreFactory.eINSTANCE.createBooleanValue(); v.setValue((Boolean) scalar); target.setValue(v);
            } else if (scalar instanceof Number) {
                NumberValue v = McoreFactory.eINSTANCE.createNumberValue(); v.setValue(new BigDecimal(scalar.toString())); target.setValue(v);
            } else { throw new IllegalArgumentException("choice values must be strings, numbers or booleans"); }
            if (choice.containsKey("titleRu")) {
                if (!(choice.get("titleRu") instanceof String)) { throw new IllegalArgumentException("choice titleRu must be a string"); }
                target.getPresentation().put("ru", (String) choice.get("titleRu"));
            }
            result.add(target);
        }
        return result;
    }
    public static void applySettings(FormItem item, Map<String, Object> settings,
            Consumer<ManagedFormFieldType> changeType) {
        applySettings(item, settings, changeType, true);
    }

    /** Write only the representation supported by the project's platform version. */
    @SuppressWarnings("unchecked")
    public static void applySettings(FormItem item, Map<String, Object> settings,
            Consumer<ManagedFormFieldType> changeType, boolean use851Title) {
        List<Assignment> changes = assignments(item, settings);
        if (settings.containsKey("fieldType")) {
            ManagedFormFieldType requested = fieldType(settings.get("fieldType"));
            if (((FormField) item).getType() != requested) { changeType.accept(requested); }
        }
        EObject info = effectiveInfo(item, Map.of());
        for (Assignment change : changes) {
            if ("choiceList".equals(change.key)) {
                List<FormChoiceListDesTimeValue> target = (List<FormChoiceListDesTimeValue>) info.eGet(info.eClass().getEStructuralFeature("choiceList"));
                target.clear(); target.addAll(choices(change.value));
            } else if (isInputFormat(change.key)) {
                EMap<String, String> values = formats(info, change.key);
                String value = (String) change.value;
                if (value.isEmpty()) { values.removeKey("ru"); }
                else { values.put("ru", value); }
            } else {
                EObject target = propertyTarget(item, info, change.key);
                EStructuralFeature feature = target.eClass().getEStructuralFeature(featureName(item, change.key));
                if ("showCommandBar".equals(change.key)) {
                    FormPropertyValues.TriStateBoolean tri = (FormPropertyValues.TriStateBoolean) change.value;
                    if (tri.isAuto()) { target.eUnset(feature); }
                    else { target.eSet(feature, tri.value()); }
                } else if ("showTitle".equals(change.key)) {
                    EStructuralFeature current = info.eClass().getEStructuralFeature("showTitle851");
                    if (use851Title && current != null && current.getEType() instanceof EEnum) {
                        info.eUnset(feature);
                        info.eSet(current, ((EEnum) current.getEType()).getEEnumLiteralByLiteral(change.value.toString()).getInstance());
                    } else {
                        if (current != null) { info.eUnset(current); }
                        info.eSet(feature, change.value);
                    }
                } else if ("scrollOnCompress".equals(change.key) && info instanceof PageGroupExtInfo) {
                    EStructuralFeature current = info.eClass().getEStructuralFeature("scrollOnCompress851");
                    if (use851Title && current != null) {
                        info.eUnset(feature);
                        info.eSet(current, change.value);
                    } else {
                        if (current != null) { info.eUnset(current); }
                        info.eSet(feature, change.value);
                    }
                } else if (change.value == null) {
                    target.eUnset(feature);
                } else {
                    target.eSet(feature, change.value);
                }
                if ("maxHeight".equals(change.key) && info instanceof InputFieldExtInfo) { ((InputFieldExtInfo) info).setAutoMaxHeight(false); }
            }
        }
    }
    public static Map<String, Object> readSettings(FormItem item) {
        Map<String, Object> result = new LinkedHashMap<>();
        EObject info = effectiveInfo(item, Map.of());
        for (String key : SETTINGS.stream().sorted().toList()) {
            if ("fieldType".equals(key) || "choiceList".equals(key)) { continue; }
            try {
                EObject target = propertyTarget(item, info, key);
                EStructuralFeature feature = target.eClass().getEStructuralFeature(featureName(item, key));
                if (feature != null) {
                    Object value = isInputFormat(key)
                            ? formats(target, key).get("ru") : target.eGet(feature);
                    if ("picture".equals(key)) {
                        String name = value instanceof Picture picture ? FormPictures.name(picture) : null;
                        if (name != null) { result.put(key, name); }
                        continue;
                    }
                    if ("pictureColor".equals(key)) {
                        String name = value instanceof Color color ? FormColors.name(color) : null;
                        if (name != null) { result.put(key, name); }
                        continue;
                    }
                    if ("showCommandBar".equals(key)) {
                        result.put(key, FormPropertyValues.formatShowCommandBar((Boolean) value));
                        continue;
                    }
                    if ("showTitle".equals(key)) {
                        EStructuralFeature current = target.eClass().getEStructuralFeature("showTitle851");
                        if (current != null && target.eIsSet(current)) {
                            String literal = target.eGet(current).toString();
                            value = "true".equals(literal) ? Boolean.TRUE : "false".equals(literal) ? Boolean.FALSE : literal;
                        }
                    } else if ("scrollOnCompress".equals(key) && target instanceof PageGroupExtInfo) {
                        EStructuralFeature current = target.eClass().getEStructuralFeature("scrollOnCompress851");
                        if (current != null && target.eIsSet(current)) { value = target.eGet(current); }
                    }
                    result.put(key, value instanceof Enumerator ? ((Enumerator) value).getLiteral() : value);
                }
            } catch (IllegalArgumentException ignored) { }
        }
        if (item instanceof FormField) { result.put("fieldType", ((FormField) item).getType().getLiteral()); }
        if (item instanceof Decoration decoration && decoration.getType() != null) {
            result.put("decorationType", decoration.getType().getLiteral());
        }
        if (info instanceof InputFieldExtInfo || info instanceof RadioButtonsFieldExtInfo) {
            List<Map<String, Object>> entries = new ArrayList<>();
            for (Object raw : (List<?>) info.eGet(info.eClass().getEStructuralFeature("choiceList"))) {
                FormChoiceListDesTimeValue choice = (FormChoiceListDesTimeValue) raw;
                Map<String, Object> entry = new LinkedHashMap<>(); Value value = choice.getValue();
                if (value instanceof StringValue) { entry.put("value", ((StringValue) value).getValue()); }
                else if (value instanceof NumberValue) { entry.put("value", ((NumberValue) value).getValue()); }
                else if (value instanceof BooleanValue) { entry.put("value", ((BooleanValue) value).isValue()); }
                else { entry.put("valueType", value == null ? null : value.eClass().getName()); }
                if (choice.getPresentation().get("ru") != null) { entry.put("titleRu", choice.getPresentation().get("ru")); }
                entries.add(entry);
            }
            result.put("choiceList", entries);
        }
        return result;
    }
}
