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
import java.util.Locale;
import java.util.Map;
import java.util.function.Function;
import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.eclipse.emf.ecore.InternalEObject;
import org.eclipse.xtext.naming.QualifiedName;
import org.eclipse.xtext.resource.IEObjectDescription;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.core.platform.IExtensionProject;
import com._1c.g5.v8.dt.core.platform.IV8ProjectManager;
import com._1c.g5.v8.dt.mcore.AutoColor;
import com._1c.g5.v8.dt.mcore.Color;
import com._1c.g5.v8.dt.mcore.ColorDef;
import com._1c.g5.v8.dt.mcore.ColorRef;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.McorePackage;
import com._1c.g5.v8.dt.mcore.StyleColor;
import com._1c.g5.v8.dt.metadata.mdclass.StyleItem;
import com._1c.g5.v8.dt.platform.IEObjectProvider;
import com._1c.g5.v8.dt.platform.version.Version;
import com._1c.g5.wiring.ServiceAccess;
import io.github.keyfire.edtbridge.core.ColorNames;

/**
 * Resolves color strings into {@code mcore.Color} objects stored in {@code Form.form}
 * ({@link AutoColor}, {@link ColorDef}, {@link ColorRef}) and formats them back.
 */
final class FormColors {
    private FormColors() { }

    /** Resolve a color string to an EMF {@link Color}; empty string returns {@code null} (clear). */
    static Color resolve(IBmTransaction tx, String raw, Version version) {
        return resolve(tx, raw, version, null);
    }

    /**
     * Resolve a color string to an EMF {@link Color}, checking both the active project and an optional
     * base-configuration resolver (for extensions); empty string returns {@code null} (clear).
     */
    static Color resolve(IBmTransaction tx, String raw, Version version, Function<String, EObject> baseReference) {
        ColorNames.Spec spec = ColorNames.parse(raw);
        if (spec == null) return null;
        return switch (spec.kind()) {
            case AUTO -> McoreFactory.eINSTANCE.createAutoColor();
            case RGB -> {
                ColorDef color = McoreFactory.eINSTANCE.createColorDef();
                color.setRed(spec.red());
                color.setGreen(spec.green());
                color.setBlue(spec.blue());
                yield color;
            }
            case STYLE -> {
                Color target = styleItemColor(tx, spec.name(), baseReference);
                if (target == null) target = platformColor(spec.name(), "StyleColor", version);
                if (target == null) {
                    throw new IllegalArgumentException(missing(spec, version, isExtensionTransaction(tx)));
                }
                ColorRef ref = McoreFactory.eINSTANCE.createColorRef();
                ref.setColor(target);
                yield ref;
            }
            case WEB -> {
                Color target = platformColor(spec.name(), "WebColor", version);
                if (target == null) {
                    throw new IllegalArgumentException(missing(spec, version, false));
                }
                ColorRef ref = McoreFactory.eINSTANCE.createColorRef();
                ref.setColor(target);
                yield ref;
            }
            case WINDOWS -> {
                Color target = platformColor(spec.name(), "WindowsColor", version);
                if (target == null) {
                    throw new IllegalArgumentException(missing(spec, version, false));
                }
                ColorRef ref = McoreFactory.eINSTANCE.createColorRef();
                ref.setColor(target);
                yield ref;
            }
        };
    }

    /** Replace {@code pictureColor} string in item settings with a resolved {@link Color}. */
    static Map<String, Object> resolveSettings(Map<String, Object> settings, IBmTransaction tx, Version version) {
        if (settings == null || !(settings.get("pictureColor") instanceof String raw) || raw.isBlank()) {
            return settings;
        }
        Map<String, Object> resolved = new LinkedHashMap<>(settings);
        resolved.put("pictureColor", resolve(tx, raw, version));
        return resolved;
    }

    /** Format a stored {@link Color} back to the string accepted by {@link #resolve}. */
    static String name(Color stored) {
        if (stored == null) return null;
        if (stored instanceof AutoColor) return "Auto";
        if (stored instanceof ColorDef def) {
            return ColorNames.formatHex(def.getRed(), def.getGreen(), def.getBlue());
        }
        if (stored instanceof StyleColor sc && sc.getColor() == null && sc.getCompositeId() != null) {
            return "style:" + sc.getCompositeId();
        }
        if (stored.eContainer() instanceof StyleItem style && style.getName() != null) {
            return "StyleItem." + style.getName();
        }
        Color target = stored instanceof ColorRef ref ? ref.getColor() : stored;
        if (target == null) return null;
        if (target.eContainer() instanceof StyleItem style && style.getName() != null) {
            return "StyleItem." + style.getName();
        }
        if (target.eIsProxy()) {
            URI uri = ((InternalEObject) target).eProxyURI();
            String token = uri == null ? null : (uri.fragment() != null ? uri.fragment() : uri.lastSegment());
            if (token != null && !token.isBlank()) {
                return formatProxyToken(token);
            }
        }
        String own = stringFeature(target, "name");
        if (own != null) return own;
        if (target.red() >= 0 && target.green() >= 0 && target.blue() >= 0) {
            return ColorNames.formatHex(target.red(), target.green(), target.blue());
        }
        return null;
    }

    private static String formatProxyToken(String token) {
        String clean = token.startsWith("/") ? token.substring(1) : token;
        if (clean.contains(".")) {
            int dot = clean.lastIndexOf('.');
            String head = clean.substring(0, dot);
            String tail = clean.substring(dot + 1);
            String lower = head.toLowerCase(Locale.ROOT);
            if (lower.endsWith("webcolor") || lower.endsWith("webcolors")) return "WebColor." + tail;
            if (lower.endsWith("windowscolor") || lower.endsWith("windowscolors")) return "WindowsColor." + tail;
            if (lower.endsWith("stylecolor") || lower.endsWith("stylecolors")) return "StyleColor." + tail;
            return tail;
        }
        return clean;
    }

    private static Color styleItemColor(IBmTransaction tx, String name, Function<String, EObject> baseReference) {
        EObject object = tx == null ? null : tx.getTopObjectByFqn("StyleItem." + name);
        if (object == null && baseReference != null) {
            object = baseReference.apply("StyleItem." + name);
        }
        if (object instanceof StyleItem style && style.getAppearanceItem() instanceof Color color) {
            return color;
        }
        return null;
    }

    private static Color platformColor(String name, String expectedPrefix, Version version) {
        IEObjectProvider provider = provider(version);
        if (provider == null) return null;
        Color fallback = null;
        for (IEObjectDescription description : provider.getEObjectDescriptions(any -> true)) {
            QualifiedName qualified = description.getName();
            if (qualified == null) continue;
            if (!name.equalsIgnoreCase(qualified.getLastSegment())) continue;
            String full = qualified.toString();
            if (full.toLowerCase(Locale.ROOT).contains(expectedPrefix.toLowerCase(Locale.ROOT))) {
                EObject proxy = provider.createProxy(full);
                if (proxy instanceof Color color) return color;
            }
            if (fallback == null) {
                EObject proxy = provider.createProxy(full);
                if (proxy instanceof Color color) fallback = color;
            }
        }
        return fallback;
    }

    private static IEObjectProvider provider(Version version) {
        return version == null ? null : IEObjectProvider.Registry.INSTANCE.get(McorePackage.Literals.COLOR, version);
    }

    static boolean isExtensionTransaction(IBmTransaction tx) {
        if (tx == null) return false;
        try {
            IV8ProjectManager pm = ServiceAccess.get(IV8ProjectManager.class);
            if (pm == null) return false;
            EObject cfg = tx.getTopObjectByFqn("Configuration");
            return cfg != null && pm.getProject(cfg) instanceof IExtensionProject;
        } catch (RuntimeException ignored) {
            return false;
        }
    }

    private static String missing(ColorNames.Spec spec, Version version, boolean isExtension) {
        List<String> similar = new ArrayList<>();
        IEObjectProvider provider = provider(version);
        if (provider != null) {
            String head = spec.name().substring(0, Math.min(3, spec.name().length())).toLowerCase(Locale.ROOT);
            for (IEObjectDescription description : provider.getEObjectDescriptions(any -> true)) {
                QualifiedName qualified = description.getName();
                if (qualified == null) continue;
                String last = qualified.getLastSegment();
                if (last != null && last.toLowerCase(Locale.ROOT).startsWith(head) && similar.size() < 10) {
                    similar.add(qualified.toString());
                }
            }
        }
        String adoptHint = (isExtension && spec.kind() == ColorNames.Kind.STYLE)
                ? "; in an extension, adopt StyleItem." + spec.name()
                        + " from the base configuration first with edt_adopt_object(fqn=\"StyleItem." + spec.name() + "\")"
                : "";
        return "color not found: " + spec.kind() + "." + spec.name() + adoptHint
                + (similar.isEmpty() ? "" : "; similar platform colors: " + String.join(", ", similar));
    }

    private static String stringFeature(EObject object, String feature) {
        EStructuralFeature structural = object.eClass().getEStructuralFeature(feature);
        Object value = structural == null ? null : object.eGet(structural);
        return value instanceof String text && !text.isBlank() ? text : null;
    }
}
