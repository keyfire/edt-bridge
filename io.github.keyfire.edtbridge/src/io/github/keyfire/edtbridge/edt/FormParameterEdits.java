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
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

import org.eclipse.emf.ecore.util.EcoreUtil;

import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormParameter;
import com._1c.g5.v8.dt.mcore.TypeDescription;

import io.github.keyfire.edtbridge.core.AllowedValues;
import io.github.keyfire.edtbridge.core.FormCopyPaths;

/** Validated declarative {@code parameters} edits for managed forms. */
final class FormParameterEdits {
    private static final List<String> ALLOWED_KEYS = List.of("name", "type", "keyParameter", "comment");

    record ParamSpec(String name, TypeDescription valueType, boolean keyParameter, String comment) { }

    private FormParameterEdits() { }

    static List<ParamSpec> parse(Object raw, FormSettings.Types types) {
        if (!(raw instanceof List<?> list)) {
            throw new IllegalArgumentException("parameters must be an array of {name, type, keyParameter?} objects");
        }
        List<ParamSpec> specs = new ArrayList<>(list.size());
        Set<String> seenNames = new HashSet<>();
        for (int i = 0; i < list.size(); i++) {
            Object elem = list.get(i);
            if (!(elem instanceof Map<?, ?> map)) {
                throw new IllegalArgumentException("parameters[" + i + "] must be an object");
            }
            for (Object keyObj : map.keySet()) {
                if (!(keyObj instanceof String key) || !ALLOWED_KEYS.contains(key)) {
                    throw new IllegalArgumentException(AllowedValues.unsupportedName(
                            "Form parameter property", String.valueOf(keyObj), ALLOWED_KEYS));
                }
            }
            Object rawName = map.get("name");
            if (!(rawName instanceof String nameText) || nameText.isBlank()) {
                throw new IllegalArgumentException("parameters[" + i + "].name is required");
            }
            String name = nameText.trim();
            if (!FormCopyPaths.isIdentifier(name)) {
                throw new IllegalArgumentException("parameters[" + i + "].name must be a valid 1C identifier: " + name);
            }
            if (!seenNames.add(name.toLowerCase(Locale.ROOT))) {
                throw new IllegalArgumentException("Duplicate form parameter name: " + name);
            }

            Object rawType = map.get("type");
            if (!(rawType instanceof String typeText) || typeText.isBlank()) {
                throw new IllegalArgumentException("parameters[" + i + "].type is required");
            }
            String typeSpec = typeText.trim();
            if (types == null) {
                throw new IllegalStateException("a value type is looked up in the project model");
            }
            TypeDescription resolved = types.resolve(typeSpec);
            if (resolved == null) {
                throw new IllegalArgumentException("parameters[" + i + "].type does not parse: \"" + typeSpec + "\"");
            }

            boolean keyParameter = false;
            if (map.containsKey("keyParameter") && map.get("keyParameter") != null) {
                if (!(map.get("keyParameter") instanceof Boolean b)) {
                    throw new IllegalArgumentException("parameters[" + i + "].keyParameter must be boolean");
                }
                keyParameter = b.booleanValue();
            }

            String comment = null;
            if (map.containsKey("comment") && map.get("comment") != null) {
                if (!(map.get("comment") instanceof String text)) {
                    throw new IllegalArgumentException("parameters[" + i + "].comment must be a string");
                }
                comment = text.isBlank() ? null : text;
            }
            specs.add(new ParamSpec(name, resolved, keyParameter, comment));
        }
        return specs;
    }

    static FormParameter addParameter(Form form, String name, TypeDescription valueType,
            boolean keyParameter, String comment) {
        if (name == null || name.isBlank() || !FormCopyPaths.isIdentifier(name.trim())) {
            throw new IllegalArgumentException("parameter name must be a valid 1C identifier: " + name);
        }
        String trimmed = name.trim();
        for (FormParameter existing : form.getParameters()) {
            if (existing.getName() != null && existing.getName().equalsIgnoreCase(trimmed)) {
                throw new IllegalArgumentException("the form already has a parameter named \"" + trimmed + "\"");
            }
        }
        if (valueType == null) {
            throw new IllegalArgumentException("valueType is required");
        }
        FormParameter param = FormFactory.eINSTANCE.createFormParameter();
        param.setName(trimmed);
        param.setValueType(EcoreUtil.copy(valueType));
        param.setKeyParameter(keyParameter);
        if (comment != null && !comment.isBlank()) {
            param.setComment(comment);
        }
        form.getParameters().add(param);
        return param;
    }

    static void apply(Form form, List<ParamSpec> specs) {
        form.getParameters().clear();
        for (ParamSpec spec : specs) {
            FormParameter param = FormFactory.eINSTANCE.createFormParameter();
            param.setName(spec.name());
            param.setValueType(EcoreUtil.copy(spec.valueType()));
            param.setKeyParameter(spec.keyParameter());
            if (spec.comment() != null && !spec.comment().isBlank()) {
                param.setComment(spec.comment());
            }
            form.getParameters().add(param);
        }
    }

    static List<Map<String, Object>> summarize(Form form) {
        List<Map<String, Object>> out = new ArrayList<>();
        if (form == null) return out;
        for (FormParameter param : form.getParameters()) {
            out.add(entry(param.getName(), param.getValueType(), param.isKeyParameter(), param.getComment()));
        }
        return out;
    }

    static List<Map<String, Object>> display(List<ParamSpec> specs) {
        List<Map<String, Object>> out = new ArrayList<>(specs.size());
        for (ParamSpec spec : specs) {
            out.add(entry(spec.name(), spec.valueType(), spec.keyParameter(), spec.comment()));
        }
        return out;
    }

    private static Map<String, Object> entry(String name, TypeDescription valueType,
            boolean keyParameter, String comment) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("name", name);
        m.put("type", GatewaySupport.renderType(valueType));
        if (keyParameter) {
            m.put("keyParameter", true);
        }
        if (comment != null && !comment.isBlank()) {
            m.put("comment", comment);
        }
        return m;
    }
}
