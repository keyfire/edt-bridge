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

import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.eclipse.emf.common.util.Enumerator;
import org.eclipse.emf.ecore.EAttribute;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;
import org.eclipse.emf.ecore.EStructuralFeature;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;

/**
 * Plain EMF-to-JSON serializer used to export a form's {@code CommandInterfaceMapping} tree for
 * the wrapper's client renderer. Caps the node count and breaks object reference cycles via
 * {@code _seen} / {@code _ref} placeholders.
 */
final class FormClientView {

    /** Internal back-link features that carry no useful structure for the wrapper. */
    private static final Set<String> SKIP = Set.of("pParent", "categoriesHolder");

    private final int maxNodes;
    private int nodes;
    private final Map<EObject, Integer> seen = new IdentityHashMap<>();

    FormClientView(int maxNodes) {
        this.maxNodes = maxNodes;
    }

    /** Plain JSON dump of an EMF mapping model (the form's command interface). */
    JsonElement plain(EObject o) {
        if (o == null) {
            return JsonNull.INSTANCE;
        }
        Integer id = seen.get(o);
        if (id != null) {
            JsonObject ref = new JsonObject();
            ref.addProperty("_seen", id);
            return ref;
        }
        if (nodes >= maxNodes) {
            JsonObject cut = new JsonObject();
            cut.addProperty("_cut", o.eClass().getName());
            return cut;
        }
        int my = ++nodes;
        seen.put(o, my);
        JsonObject j = new JsonObject();
        j.addProperty("_c", o.eClass().getName());
        j.addProperty("_id", my);
        for (EStructuralFeature f : o.eClass().getEAllStructuralFeatures()) {
            if (SKIP.contains(f.getName())) {
                continue;
            }
            Object v;
            try {
                if (f.isDerived() && !(f instanceof EAttribute)) {
                    continue;
                }
                if (!o.eIsSet(f)) {
                    continue;
                }
                v = o.eGet(f);
            } catch (RuntimeException e) {
                continue;
            }
            if (f instanceof EAttribute) {
                JsonElement a = value(v);
                if (a != null) {
                    j.add(f.getName(), a);
                }
            } else if (f instanceof EReference r) {
                if (r.isContainment()) {
                    if (v instanceof List<?> list) {
                        JsonArray arr = new JsonArray();
                        for (Object x : list) {
                            if (x instanceof EObject child) {
                                arr.add(plain(child));
                            }
                        }
                        j.add(f.getName(), arr);
                    } else if (v instanceof EObject child) {
                        j.add(f.getName(), plain(child));
                    }
                } else if (v instanceof EObject target) {
                    j.add(f.getName(), refOf(target));
                }
            }
        }
        return j;
    }

    private JsonObject refOf(EObject x) {
        Integer id = seen.get(x);
        JsonObject r = new JsonObject();
        r.addProperty("_ref", x.eClass().getName());
        if (id != null) {
            r.addProperty("_id", id);
        }
        String name = stringFeature(x, "name");
        if (name != null) {
            r.addProperty("name", name);
        }
        return r;
    }

    private static String stringFeature(EObject x, String feature) {
        EStructuralFeature f = x.eClass().getEStructuralFeature(feature);
        if (f == null) {
            return null;
        }
        try {
            Object n = x.eGet(f);
            return n == null ? null : String.valueOf(n);
        } catch (RuntimeException e) {
            return null;
        }
    }

    private JsonElement value(Object v) {
        if (v == null) {
            return null;
        }
        if (v instanceof Boolean b) {
            return new JsonPrimitive(b);
        }
        if (v instanceof Number n) {
            return new JsonPrimitive(n);
        }
        if (v instanceof String s) {
            return new JsonPrimitive(s);
        }
        if (v instanceof Enumerator en) {
            return new JsonPrimitive(en.getLiteral());
        }
        if (v instanceof org.eclipse.emf.common.util.EMap<?, ?> emap) {
            v = emap.map();
        }
        if (v instanceof Map<?, ?> map) {
            JsonObject m = new JsonObject();
            for (Map.Entry<?, ?> e : map.entrySet()) {
                m.addProperty(String.valueOf(e.getKey()), String.valueOf(e.getValue()));
            }
            return m;
        }
        if (v instanceof List<?> list) {
            JsonArray arr = new JsonArray();
            for (Object x : list) {
                JsonElement e = value(x);
                arr.add(e == null ? JsonNull.INSTANCE : e);
            }
            return arr;
        }
        if (v instanceof EObject eo) {
            return plain(eo);
        }
        return null;
    }
}
