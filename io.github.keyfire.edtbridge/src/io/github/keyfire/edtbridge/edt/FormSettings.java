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
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import org.eclipse.emf.common.util.Enumerator;
import org.eclipse.emf.ecore.EEnum;
import org.eclipse.emf.ecore.EEnumLiteral;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EStructuralFeature;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.mcore.Color;
import com._1c.g5.v8.dt.mcore.Picture;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.metadata.mdclass.BasicForm;
import io.github.keyfire.edtbridge.core.AllowedValues;
import io.github.keyfire.edtbridge.core.FormPropertyValues;
import io.github.keyfire.edtbridge.core.PictureNames;
import io.github.keyfire.edtbridge.edt.MetadataSettingsGateway.Change;

/** Typed root settings of a managed {@link Form}, validated as one patch before any change. */
final class FormSettings {
    @FunctionalInterface
    interface Pictures {
        Picture resolve(String raw);
    }

    @FunctionalInterface
    interface Types {
        TypeDescription resolve(String raw);
    }

    @FunctionalInterface
    interface Colors {
        Color resolve(String raw);
    }

    private static final Set<String> BOOLS = Set.of("autoTitle", "showTitle", "showCloseButton",
            "allowFormCustomize");
    private static final Set<String> ENUMS = Set.of("windowOpeningMode", "scaleVariant", "interfaceType",
            "autoSaveDataInSettings", "saveDataInSettings");
    private static final Set<String> INTS = Set.of("width", "height");
    private static final Set<String> LOCALIZED = Set.of("titleRu", "createButtonsGroupTitleRu");
    private static final String SHOW_COMMAND_BAR = "showCommandBar";
    private static final String AUTO_COMMAND_BAR_AUTO_FILL = "autoCommandBarAutoFill";
    private static final String CREATE_BUTTONS_PICTURE = "createButtonsGroupPicture";
    private static final String USE_IN_INTERFACE_COMPAT = "useInInterfaceCompatibilityMode";
    private static final String CONDITIONAL_APPEARANCE = "conditionalAppearance";
    private static final String PARAMETERS = "parameters";
    private static final List<String> NAMES = List.of(
            "allowFormCustomize", "autoCommandBarAutoFill", "autoSaveDataInSettings", "autoTitle",
            "conditionalAppearance", "createButtonsGroupPicture", "createButtonsGroupTitleRu", "height", "interfaceType",
            "parameters", "saveDataInSettings", "scaleVariant", "showCloseButton", "showCommandBar", "showTitle",
            "titleRu", "useInInterfaceCompatibilityMode", "width", "windowOpeningMode");

    private record Assignment(String name, EObject target, EStructuralFeature feature, Object value, Object display) { }

    private FormSettings() { }

    static boolean touchesMdForm(Map<String, Object> properties) {
        return properties != null && properties.containsKey(USE_IN_INTERFACE_COMPAT);
    }

    static Map<String, Change> describe(Form form, Map<String, Object> properties, boolean use851Title) {
        return describe(form, properties, use851Title, null, null);
    }

    static Map<String, Change> describe(Form form, Map<String, Object> properties, boolean use851Title,
            Pictures pictures) {
        return describe(form, properties, use851Title, pictures, null);
    }

    static Map<String, Change> describe(Form form, Map<String, Object> properties, boolean use851Title,
            Pictures pictures, Types types) {
        return describe(form, properties, use851Title, pictures, types, null);
    }

    static Map<String, Change> describe(Form form, Map<String, Object> properties, boolean use851Title,
            Pictures pictures, Types types, Colors colors) {
        Map<String, Change> changes = new LinkedHashMap<>();
        for (Assignment assignment : prepare(form, properties, pictures, types, colors)) {
            Object before = readValue(form, assignment.name);
            Object after = assignment.display;
            if (!Objects.equals(before, after)) {
                changes.put(assignment.name, new Change(before, after));
            }
        }
        return changes;
    }

    static void apply(Form form, Map<String, Object> properties, boolean use851Title) {
        apply(form, properties, use851Title, null, null, null);
    }

    static void apply(Form form, Map<String, Object> properties, boolean use851Title, Pictures pictures) {
        apply(form, properties, use851Title, pictures, null, null);
    }

    static void apply(Form form, Map<String, Object> properties, boolean use851Title, Pictures pictures, Types types) {
        apply(form, properties, use851Title, pictures, types, null);
    }

    static void apply(Form form, Map<String, Object> properties, boolean use851Title, Pictures pictures, Types types,
            Colors colors) {
        boolean adoptedForm = form != null && form.getBaseForm() != null;
        for (Assignment assignment : prepare(form, properties, pictures, types, colors)) {
            if ("titleRu".equals(assignment.name)) {
                String text = (String) assignment.value;
                if (text.isBlank()) form.getTitle().removeKey("ru");
                else form.getTitle().put("ru", text);
                if (adoptedForm) form.getUserChangedProperties().put("title", Boolean.TRUE);
                continue;
            }
            if ("createButtonsGroupTitleRu".equals(assignment.name)) {
                String text = (String) assignment.value;
                if (text.isBlank()) form.getCreateButtonsGroupTitle().removeKey("ru");
                else form.getCreateButtonsGroupTitle().put("ru", text);
                if (adoptedForm) form.getUserChangedProperties().put("createButtonsGroupTitle", Boolean.TRUE);
                continue;
            }
            if (SHOW_COMMAND_BAR.equals(assignment.name)) {
                FormPropertyValues.TriStateBoolean tri = (FormPropertyValues.TriStateBoolean) assignment.value;
                if (tri.isAuto()) form.eUnset(assignment.feature);
                else form.eSet(assignment.feature, tri.value());
                if (adoptedForm && assignment.feature != null) {
                    form.getUserChangedProperties().put(assignment.feature.getName(), Boolean.TRUE);
                }
                continue;
            }
            if (CONDITIONAL_APPEARANCE.equals(assignment.name)) {
                @SuppressWarnings("unchecked")
                List<FormConditionalAppearanceEdits.RuleSpec> rules =
                        (List<FormConditionalAppearanceEdits.RuleSpec>) assignment.value;
                FormConditionalAppearanceEdits.apply(form, rules, colors);
                if (adoptedForm) form.getUserChangedProperties().put("conditionalAppearance", Boolean.TRUE);
                continue;
            }
            if (PARAMETERS.equals(assignment.name)) {
                @SuppressWarnings("unchecked")
                List<FormParameterEdits.ParamSpec> specs =
                        (List<FormParameterEdits.ParamSpec>) assignment.value;
                FormParameterEdits.apply(form, specs);
                continue;
            }
            if ("showTitle".equals(assignment.name)) {
                EStructuralFeature current = form.eClass().getEStructuralFeature("showTitle851");
                if (use851Title && current != null && current.getEType() instanceof EEnum enumType) {
                    EEnumLiteral literal = matchLiteral(enumType, assignment.value.toString());
                    if (literal != null) {
                        form.eUnset(assignment.feature);
                        form.eSet(current, literal.getInstance());
                        if (adoptedForm) form.getUserChangedProperties().put(current.getName(), Boolean.TRUE);
                        continue;
                    }
                }
                if (current != null) form.eUnset(current);
                form.eSet(assignment.feature, assignment.value);
                if (adoptedForm && assignment.feature != null) {
                    form.getUserChangedProperties().put(assignment.feature.getName(), Boolean.TRUE);
                }
                continue;
            }
            if (assignment.value == null) {
                assignment.target.eUnset(assignment.feature);
            } else {
                assignment.target.eSet(assignment.feature, assignment.value);
            }
            if (adoptedForm && assignment.feature != null) {
                if (assignment.target instanceof com._1c.g5.v8.dt.form.model.FormVisualEntity entity) {
                    entity.getUserChangedProperties().put(assignment.feature.getName(), Boolean.TRUE);
                } else if (assignment.target == form) {
                    form.getUserChangedProperties().put(assignment.feature.getName(), Boolean.TRUE);
                }
            }
        }
    }

    static List<Map<String, Object>> reference(Form form) {
        List<Map<String, Object>> result = new ArrayList<>();
        for (String name : NAMES) {
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("name", name);
            if ("titleRu".equals(name)) {
                entry.put("type", "string");
                entry.put("note", "Russian form title; an empty string clears it");
            } else if ("createButtonsGroupTitleRu".equals(name)) {
                if (form.eClass().getEStructuralFeature("createButtonsGroupTitle") == null) continue;
                entry.put("type", "string");
                entry.put("note", "Russian title of the creation buttons group (Version 8.5); an empty string clears it");
            } else if (CREATE_BUTTONS_PICTURE.equals(name)) {
                if (form.eClass().getEStructuralFeature(CREATE_BUTTONS_PICTURE) == null) continue;
                entry.put("type", "string");
                entry.put("note", "StdPicture.<Name>, CommonPicture.<Name> or БиблиотекаКартинок.<Name>; an empty string removes it");
            } else if (AUTO_COMMAND_BAR_AUTO_FILL.equals(name)) {
                if (form.getAutoCommandBar() == null) continue;
                entry.put("type", "boolean");
                entry.put("note", "Autofill of the form's autoCommandBar");
            } else if (SHOW_COMMAND_BAR.equals(name)) {
                if (form.eClass().getEStructuralFeature(SHOW_COMMAND_BAR) == null) continue;
                entry.put("type", "enum");
                entry.put("values", List.of("Auto", "true", "false"));
                entry.put("note", "boolean or \"Auto\"");
            } else if (CONDITIONAL_APPEARANCE.equals(name)) {
                entry.put("type", "array");
                entry.put("note", "Declarative form conditional appearance rules "
                        + "[{use?, fields, filter?: [{field, comparison, value?, use?}], "
                        + "appearance: {BackColor?: \"#RRGGBB\" | \"StyleItem.<Name>\" | \"StyleColor.<Name>\" | "
                        + "\"StyleColors.<Name>\" | \"Auto\" | \"style:<compositeId>\", "
                        + "TextColor?, Visible?, Enabled?, ReadOnly?, Show?, MarkIncomplete?, Text?, Format?, Title?}}]; "
                        + "[] clears all rules");
            } else if (PARAMETERS.equals(name)) {
                entry.put("type", "array");
                entry.put("note", "Managed form parameters [{name, type, keyParameter?, comment?}]; [] clears all parameters");
            } else if (USE_IN_INTERFACE_COMPAT.equals(name)) {
                BasicForm mdForm = form.getMdForm();
                if (mdForm == null) continue;
                EStructuralFeature feature = mdForm.eClass().getEStructuralFeature(USE_IN_INTERFACE_COMPAT);
                if (feature == null || !(feature.getEType() instanceof EEnum enumType)) continue;
                entry.put("type", "enum");
                entry.put("values", literals(enumType));
                entry.put("note", "Form interface compatibility mode stored on the form metadata (Any, Taxi, Version85)");
            } else {
                EStructuralFeature feature = form.eClass().getEStructuralFeature(name);
                if (feature == null || !feature.isChangeable() || feature.isMany()) continue;
                if (BOOLS.contains(name)) {
                    entry.put("type", "boolean");
                } else if (ENUMS.contains(name) && feature.getEType() instanceof EEnum enumType) {
                    entry.put("type", "enum");
                    entry.put("values", literals(enumType));
                } else if (INTS.contains(name)) {
                    entry.put("type", "integer");
                    entry.put("note", "nonnegative");
                } else {
                    continue;
                }
            }
            Object current = readValue(form, name);
            if (current != null) entry.put("current", current);
            result.add(entry);
        }
        return result;
    }

    private static List<Assignment> prepare(Form form, Map<String, Object> properties, Pictures pictures, Types types,
            Colors colors) {
        if (form == null) throw new IllegalArgumentException("Form is required");
        Map<String, Object> values = properties == null ? Map.of() : properties;
        List<Assignment> patch = new ArrayList<>();
        for (Map.Entry<String, Object> entry : values.entrySet()) {
            String name = entry.getKey();
            Object raw = entry.getValue();
            if (LOCALIZED.contains(name)) {
                if (!(raw instanceof String text)) throw new IllegalArgumentException(name + " must be a string");
                if ("createButtonsGroupTitleRu".equals(name)
                        && form.eClass().getEStructuralFeature("createButtonsGroupTitle") == null) {
                    throw new IllegalArgumentException("Property is not writable in this EDT: " + name);
                }
                patch.add(new Assignment(name, form, null, text, text.isBlank() ? null : text));
                continue;
            }
            if (CREATE_BUTTONS_PICTURE.equals(name)) {
                EStructuralFeature feature = form.eClass().getEStructuralFeature(CREATE_BUTTONS_PICTURE);
                if (feature == null || !feature.isChangeable()) {
                    throw new IllegalArgumentException("Property is not writable in this EDT: " + name);
                }
                if (!(raw instanceof String text)) {
                    throw new IllegalArgumentException(name + " must be a string such as StdPicture.CreateListItem");
                }
                PictureNames.Name parsed = PictureNames.parse(text);
                if (parsed == null) {
                    patch.add(new Assignment(name, form, feature, null, null));
                } else {
                    if (pictures == null) {
                        throw new IllegalStateException("a picture is looked up in the project model");
                    }
                    Picture resolved = pictures.resolve(text);
                    patch.add(new Assignment(name, form, feature, resolved, FormPictures.name(resolved)));
                }
                continue;
            }
            if (AUTO_COMMAND_BAR_AUTO_FILL.equals(name)) {
                if (form.getAutoCommandBar() == null) {
                    throw new IllegalArgumentException("Form has no autoCommandBar");
                }
                if (!(raw instanceof Boolean)) {
                    throw new IllegalArgumentException(name + " must be a boolean");
                }
                EStructuralFeature feature = form.getAutoCommandBar().eClass().getEStructuralFeature("autoFill");
                if (feature == null || !feature.isChangeable()) {
                    throw new IllegalArgumentException("Property is not writable in this EDT: " + name);
                }
                patch.add(new Assignment(name, form.getAutoCommandBar(), feature, raw, raw));
                continue;
            }
            if (SHOW_COMMAND_BAR.equals(name)) {
                EStructuralFeature feature = form.eClass().getEStructuralFeature(SHOW_COMMAND_BAR);
                if (feature == null || !feature.isChangeable()) {
                    throw new IllegalArgumentException("Property is not writable in this EDT: " + name);
                }
                FormPropertyValues.TriStateBoolean tri = FormPropertyValues.parseShowCommandBar(raw);
                patch.add(new Assignment(name, form, feature, tri, FormPropertyValues.formatShowCommandBar(tri.value())));
                continue;
            }
            if (CONDITIONAL_APPEARANCE.equals(name)) {
                if (FormHandlerEdits.isAdoptedForm(form)) {
                    throw new IllegalArgumentException(
                            "Declarative conditionalAppearance is not supported on adopted extension forms "
                            + "(EDT does not serialize conditionalAppearance into the extension's Form.form). "
                            + "Set conditional appearance programmatically via УсловноеОформление "
                            + "(ConditionalAppearance) in the form module's OnCreateAtServer "
                            + "(ПриСозданииНаСервере) handler instead.");
                }
                List<FormConditionalAppearanceEdits.RuleSpec> rules = FormConditionalAppearanceEdits.parse(raw, colors);
                patch.add(new Assignment(name, form, null, rules, FormConditionalAppearanceEdits.display(rules)));
                continue;
            }
            if (PARAMETERS.equals(name)) {
                List<FormParameterEdits.ParamSpec> specs = FormParameterEdits.parse(raw, types);
                patch.add(new Assignment(name, form, null, specs, FormParameterEdits.display(specs)));
                continue;
            }
            if (USE_IN_INTERFACE_COMPAT.equals(name)) {
                BasicForm mdForm = form.getMdForm();
                if (mdForm == null) {
                    throw new IllegalArgumentException(
                            "useInInterfaceCompatibilityMode requires the form's metadata entry (BasicForm)");
                }
                EStructuralFeature feature = mdForm.eClass().getEStructuralFeature(USE_IN_INTERFACE_COMPAT);
                if (feature == null || !feature.isChangeable() || !(feature.getEType() instanceof EEnum enumType)) {
                    throw new IllegalArgumentException("Property is not writable in this EDT: " + name);
                }
                if (!(raw instanceof String text)) {
                    throw new IllegalArgumentException(name + " must be an enum string");
                }
                String normalized = "Version8_5".equalsIgnoreCase(text.trim()) ? "Version85" : text.trim();
                EEnumLiteral literal = matchLiteral(enumType, normalized);
                if (literal == null) {
                    throw new IllegalArgumentException(AllowedValues.unknownValue(name, raw, literals(enumType)));
                }
                patch.add(new Assignment(name, mdForm, feature, literal.getInstance(), literal.getLiteral()));
                continue;
            }
            if (!BOOLS.contains(name) && !ENUMS.contains(name) && !INTS.contains(name)) {
                throw new IllegalArgumentException(AllowedValues.unsupportedName("Form property", name, NAMES));
            }
            EStructuralFeature feature = form.eClass().getEStructuralFeature(name);
            if (feature == null || !feature.isChangeable() || feature.isMany()) {
                throw new IllegalArgumentException("Property is not writable in this EDT: " + name);
            }
            Object converted;
            if (BOOLS.contains(name)) {
                if (!(raw instanceof Boolean)) throw new IllegalArgumentException(name + " must be a boolean");
                converted = raw;
            } else if (INTS.contains(name)) {
                converted = FormPropertyValues.parseNonNegativeInt(name, raw);
            } else {
                if (!(raw instanceof String text) || !(feature.getEType() instanceof EEnum enumType)) {
                    throw new IllegalArgumentException(name + " must be an enum string");
                }
                String normalized = ("interfaceType".equals(name) && "Version85".equalsIgnoreCase(text.trim()))
                        ? "Version8_5" : text.trim();
                EEnumLiteral literal = matchLiteral(enumType, normalized);
                if (literal == null) {
                    throw new IllegalArgumentException(AllowedValues.unknownValue(name, raw, literals(enumType)));
                }
                converted = literal.getInstance();
            }
            patch.add(new Assignment(name, form, feature, converted, printable(converted)));
        }
        return patch;
    }

    private static Object readValue(Form form, String name) {
        if ("titleRu".equals(name)) {
            String ru = form.getTitle().get("ru");
            return ru == null || ru.isBlank() ? null : ru;
        }
        if ("createButtonsGroupTitleRu".equals(name)) {
            if (form.eClass().getEStructuralFeature("createButtonsGroupTitle") == null) return null;
            String ru = form.getCreateButtonsGroupTitle().get("ru");
            return ru == null || ru.isBlank() ? null : ru;
        }
        if (CREATE_BUTTONS_PICTURE.equals(name)) {
            EStructuralFeature feature = form.eClass().getEStructuralFeature(CREATE_BUTTONS_PICTURE);
            if (feature == null) return null;
            Object raw = form.eGet(feature);
            return raw instanceof Picture picture ? FormPictures.name(picture) : null;
        }
        if (AUTO_COMMAND_BAR_AUTO_FILL.equals(name)) {
            return form.getAutoCommandBar() == null ? null : Boolean.valueOf(form.getAutoCommandBar().isAutoFill());
        }
        if (SHOW_COMMAND_BAR.equals(name)) {
            EStructuralFeature feature = form.eClass().getEStructuralFeature(SHOW_COMMAND_BAR);
            if (feature == null) return null;
            return FormPropertyValues.formatShowCommandBar((Boolean) form.eGet(feature));
        }
        if (CONDITIONAL_APPEARANCE.equals(name)) {
            return FormConditionalAppearanceEdits.summarize(form);
        }
        if (PARAMETERS.equals(name)) {
            return FormParameterEdits.summarize(form);
        }
        if (USE_IN_INTERFACE_COMPAT.equals(name)) {
            BasicForm mdForm = form.getMdForm();
            if (mdForm == null) return null;
            EStructuralFeature feature = mdForm.eClass().getEStructuralFeature(USE_IN_INTERFACE_COMPAT);
            return feature == null ? null : printable(mdForm.eGet(feature));
        }
        EStructuralFeature feature = form.eClass().getEStructuralFeature(name);
        if (feature == null) return null;
        if ("showTitle".equals(name)) {
            EStructuralFeature current = form.eClass().getEStructuralFeature("showTitle851");
            if (current != null && form.eIsSet(current)) {
                Object value = form.eGet(current);
                String literal = value instanceof Enumerator enumerator ? enumerator.getLiteral() : String.valueOf(value);
                if ("true".equalsIgnoreCase(literal)) return Boolean.TRUE;
                if ("false".equalsIgnoreCase(literal)) return Boolean.FALSE;
                return literal;
            }
        }
        return printable(form.eGet(feature));
    }

    private static EEnumLiteral matchLiteral(EEnum enumType, String raw) {
        String key = raw.trim();
        for (EEnumLiteral literal : enumType.getELiterals()) {
            if (literal.getLiteral().equalsIgnoreCase(key) || literal.getName().equalsIgnoreCase(key)) {
                return literal;
            }
        }
        return null;
    }

    private static List<String> literals(EEnum enumType) {
        List<String> out = new ArrayList<>();
        for (EEnumLiteral literal : enumType.getELiterals()) out.add(literal.getLiteral());
        return out;
    }

    private static Object printable(Object value) {
        return value instanceof Enumerator enumerator ? enumerator.getLiteral() : value;
    }
}
