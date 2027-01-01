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
import java.util.List;
import java.util.regex.Pattern;

import org.eclipse.core.resources.IProject;
import com._1c.g5.v8.dt.mcore.NumberQualifiers;
import com._1c.g5.v8.dt.mcore.StringQualifiers;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.mcore.TypeItem;
import com._1c.g5.v8.dt.mcore.util.McoreUtil;
import com._1c.g5.v8.dt.platform.version.IRuntimeVersionSupport;
import com._1c.g5.v8.dt.platform.version.Version;
import com._1c.g5.wiring.ServiceAccess;

/**
 * Small helpers shared by more than one gateway. Kept stateless (pure statics) so any gateway in
 * this package can call them without wiring. Split out of the original model gateway during the break-up
 * of that class; behaviour is unchanged.
 */
final class GatewaySupport {

    private GatewaySupport() {
    }

    /** Legal 1C identifier: a Unicode letter or underscore, then letters/digits/underscores (no spaces). */
    static final Pattern IDENT = Pattern.compile("^[\\p{L}_][\\p{L}\\p{N}_]*$");

    /**
     * Normalize the class prefix of a top-object FQN from a Russian metadata kind
     * (Справочник, Документ, ...) to the English MdClass name (Catalog, Document, ...)
     * expected by {@code getTopObjectByFqn}. The object NAME (which may be Cyrillic)
     * is left untouched. FQNs that already use an English prefix, or whose head is
     * unknown, are returned unchanged.
     */
    static String normalizeOwnerFqn(String fqn) {
        if (fqn == null) {
            return null;
        }
        int dot = fqn.indexOf('.');
        if (dot <= 0) {
            return fqn;
        }
        String en = io.github.keyfire.edtbridge.core.MetadataObjectTypes.resolve(fqn.substring(0, dot));
        return en == null ? fqn : en + fqn.substring(dot);
    }

    /**
     * A throwable's cause chain as {@code Type: message <- Type: message} (up to 6 links).
     * Every message is condensed first: a licensing refusal alone carries the platform's full
     * hardware inventory repeated per lookup stage - tens of kilobytes around one useful line.
     * A refusal whose usual cause is not what its text suggests gets a hint appended once
     * (see {@link io.github.keyfire.edtbridge.core.PlatformMessages#hint}).
     */
    static String describeCause(Throwable ex) {
        StringBuilder sb = new StringBuilder();
        Throwable t = ex;
        int depth = 0;
        while (t != null && depth < 6) {
            if (depth > 0) {
                sb.append(" <- ");
            }
            sb.append(t.getClass().getSimpleName());
            if (t.getMessage() != null) {
                sb.append(": ").append(
                        io.github.keyfire.edtbridge.core.PlatformMessages.condense(t.getMessage()));
            }
            if (t.getCause() == t) {
                break;
            }
            t = t.getCause();
            depth++;
        }
        String out = sb.toString();
        String hint = io.github.keyfire.edtbridge.core.PlatformMessages.hint(out);
        return hint == null ? out : out + " " + hint;
    }

    /** The runtime (platform) version EDT associates with a project, or {@link Version#LATEST}. */
    static Version projectVersion(IProject p) {
        try {
            IRuntimeVersionSupport vs = ServiceAccess.get(IRuntimeVersionSupport.class);
            if (vs != null) {
                Version v = vs.getRuntimeVersionOrDefault(p, Version.LATEST);
                if (v != null) {
                    return v;
                }
            }
        } catch (RuntimeException ignored) {
            // fall through to LATEST
        }
        return Version.LATEST;
    }

    /**
     * Render a {@link TypeDescription} to a compact string: e.g. "Строка(150)", "Число(15, 2)",
     * "СправочникСсылка.Контрагенты", or "A, B" for a composite type. Best-effort; never throws.
     */
    static String renderType(TypeDescription td) {
        if (td == null) {
            return null;
        }
        List<TypeItem> items = td.getTypes();
        if (items == null || items.isEmpty()) {
            return null;
        }
        List<String> names = new ArrayList<>();
        for (TypeItem ti : items) {
            String n = null;
            try {
                n = McoreUtil.getTypeNameRu(ti);
                if (n == null || n.isBlank()) {
                    n = McoreUtil.getTypeName(ti);
                }
            } catch (RuntimeException ignored) {
                // unresolved / proxy type item
            }
            names.add((n == null || n.isBlank()) ? "?" : n);
        }
        String base = String.join(", ", names);
        if (items.size() == 1) {
            try {
                StringQualifiers sq = td.getStringQualifiers();
                NumberQualifiers nq = td.getNumberQualifiers();
                if (sq != null && sq.getLength() > 0) {
                    base += "(" + sq.getLength() + ")";
                } else if (nq != null && nq.getPrecision() > 0) {
                    base += "(" + nq.getPrecision()
                            + (nq.getScale() > 0 ? ", " + nq.getScale() : "") + ")";
                }
            } catch (RuntimeException ignored) {
                // qualifiers are optional
            }
        }
        return base;
    }


    /**
     * The export bundle's Guice injector, via its plugin's own class loader. Its export services are
     * bound in a plain (non-service-aware) Guice module, so {@code ServiceAccess} cannot reach them;
     * the injector on {@code ExportPlugin.getDefault()} can. The plugin sits in an internal package,
     * so this stays reflection-only (no compile-time dependency on it).
     */
    static com.google.inject.Injector exportInjector() throws Exception {
        org.osgi.framework.Bundle bundle = org.eclipse.core.runtime.Platform.getBundle("com._1c.g5.v8.dt.export");
        if (bundle == null) {
            return null;
        }
        Class<?> pluginClass = bundle.loadClass("com._1c.g5.v8.dt.internal.export.ExportPlugin");
        Object plugin = pluginClass.getMethod("getDefault").invoke(null);
        if (plugin == null) {
            return null;
        }
        return (com.google.inject.Injector) pluginClass.getMethod("getInjector").invoke(plugin);
    }

    static com.google.inject.Injector importInjector() throws Exception {
        String bundleName = "com._1c.g5.v8.dt.import";
        var bundle = org.eclipse.core.runtime.Platform.getBundle(bundleName);
        if (bundle == null) throw new java.io.IOException(bundleName + " is not installed");
        Class<?> pluginClass = bundle.loadClass("com._1c.g5.v8.dt.internal.import_.ImportPlugin");
        Object plugin = pluginClass.getMethod("getDefault").invoke(null);
        if (plugin == null) throw new java.io.IOException(bundleName + " is not active");
        return (com.google.inject.Injector) pluginClass.getMethod("getInjector").invoke(plugin);
    }

    /**
     * An Xtext language's Guice injector via its UI activator bundle class loader. The activator
     * sits in an internal package, so callers stay reflection-only without a compile dependency on
     * the UI bundle. Returns {@code null} when the bundle or its activator is inactive.
     */
    static com.google.inject.Injector languageInjector(String bundleId, String activatorClass, String language)
            throws Exception {
        org.osgi.framework.Bundle bundle = org.eclipse.core.runtime.Platform.getBundle(bundleId);
        if (bundle == null) {
            return null;
        }
        Class<?> activator = bundle.loadClass(activatorClass);
        Object instance = activator.getMethod("getInstance").invoke(null);
        if (instance == null) {
            return null;
        }
        return (com.google.inject.Injector) activator.getMethod("getInjector", String.class)
                .invoke(instance, language);
    }
}
