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
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.eclipse.emf.ecore.InternalEObject;
import org.eclipse.xtext.naming.QualifiedName;
import org.eclipse.xtext.resource.IEObjectDescription;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.McorePackage;
import com._1c.g5.v8.dt.mcore.Picture;
import com._1c.g5.v8.dt.mcore.PictureRef;
import com._1c.g5.v8.dt.metadata.mdclass.CommonPicture;
import com._1c.g5.v8.dt.platform.IEObjectProvider;
import com._1c.g5.v8.dt.platform.version.Version;
import io.github.keyfire.edtbridge.core.PictureNames;

/**
 * The picture a name stands for, as {@code Form.form} keeps it: a {@code PictureRef} to a standard
 * picture of the platform or to a common picture of the configuration. Standard pictures come from
 * the platform's own provider for the project's version and are restricted to {@code StdPicture.*}
 * entries (excluding EDT-only {@code StdExtPicture.*} icons that Designer XML / {@code ibcmd}
 * reject).
 */
final class FormPictures {
    private static final String STD_PICTURE_PREFIX = "StdPicture";

    private FormPictures() { }

    /** The reference to store for the named picture; null for an empty name, which clears it. */
    static PictureRef reference(IBmTransaction tx, String raw, Version version) {
        return reference(tx, raw, version, null);
    }

    /** Testable seam that accepts an explicit platform picture provider. */
    static PictureRef reference(IBmTransaction tx, String raw, Version version, IEObjectProvider pictureProvider) {
        PictureNames.Name name = PictureNames.parse(raw);
        if (name == null) return null;
        IEObjectProvider resolvedProvider = pictureProvider;
        Picture target = null;
        if (name.kind() != PictureNames.Kind.COMMON) {
            if (resolvedProvider == null) resolvedProvider = provider(version);
            target = standard(name.name(), resolvedProvider);
        }
        if (target == null && name.kind() != PictureNames.Kind.STANDARD) target = common(tx, name.name());
        if (target == null) {
            throw new IllegalArgumentException(missing(name, resolvedProvider, version));
        }
        PictureRef reference = McoreFactory.eINSTANCE.createPictureRef();
        reference.setPicture(target);
        return reference;
    }

    /**
     * The settings of a form item with its {@code picture} looked up in the project: the name becomes
     * the reference to store. Other settings, and an empty name, stay as they are.
     */
    static java.util.Map<String, Object> resolve(java.util.Map<String, Object> settings, IBmTransaction tx,
            Version version) {
        if (settings == null || !(settings.get("picture") instanceof String raw) || raw.isBlank()) return settings;
        java.util.Map<String, Object> resolved = new java.util.LinkedHashMap<>(settings);
        resolved.put("picture", reference(tx, raw, version));
        return resolved;
    }

    /** How a stored picture is named back, the way {@link #reference} takes it. */
    static String name(Picture stored) {
        Picture target = stored instanceof PictureRef reference ? reference.getPicture() : stored;
        if (target == null) return null;
        if (target instanceof CommonPicture common) return "CommonPicture." + common.getName();
        if (target.eIsProxy()) {
            URI uri = ((InternalEObject) target).eProxyURI();
            String last = uri == null ? null : uri.fragment() != null ? uri.fragment() : uri.lastSegment();
            if (last != null) {
                if (last.startsWith("StdExtPicture.")) return last;
                return "StdPicture." + last.substring(last.lastIndexOf('.') + 1);
            }
        }
        String own = stringFeature(target, "name");
        return own == null ? null : "StdPicture." + own;
    }

    static boolean isStandardPicture(IEObjectDescription description) {
        QualifiedName qualified = description == null ? null : description.getName();
        return qualified != null
                && qualified.getSegmentCount() == 2
                && STD_PICTURE_PREFIX.equals(qualified.getFirstSegment());
    }

    private static Picture standard(String name, IEObjectProvider provider) {
        IEObjectDescription matched = null;
        for (IEObjectDescription description : provider.getEObjectDescriptions(any -> true)) {
            if (!isStandardPicture(description)) continue;
            QualifiedName qualified = description.getName();
            if (name.equalsIgnoreCase(qualified.getLastSegment())) {
                matched = description;
                if ("intnl".equalsIgnoreCase(description.getUserData("script"))) {
                    break;
                }
            }
        }
        if (matched == null) return null;
        if (!"intnl".equalsIgnoreCase(matched.getUserData("script")) && matched.getEObjectURI() != null) {
            URI targetUri = matched.getEObjectURI();
            for (IEObjectDescription description : provider.getEObjectDescriptions(any -> true)) {
                if (isStandardPicture(description)
                        && "intnl".equalsIgnoreCase(description.getUserData("script"))
                        && targetUri.equals(description.getEObjectURI())) {
                    matched = description;
                    break;
                }
            }
        }
        EObject proxy = provider.createProxy(matched.getName().toString());
        return proxy instanceof Picture picture ? picture : null;
    }

    private static Picture common(IBmTransaction tx, String name) {
        if (tx == null) return null;
        EObject object = tx.getTopObjectByFqn("CommonPicture." + name);
        return object instanceof CommonPicture picture ? picture : null;
    }

    private static IEObjectProvider provider(Version version) {
        IEObjectProvider provider = IEObjectProvider.Registry.INSTANCE.get(McorePackage.Literals.PICTURE, version);
        if (provider == null) throw new IllegalStateException("EDT gives no standard pictures for version " + version);
        return provider;
    }

    private static final Map<String, List<String>> STANDARD_PICTURE_SYNONYMS = Map.ofEntries(
            Map.entry("save", List.of("Write", "SaveFile")),
            Map.entry("сохранить", List.of("Write", "SaveFile")),
            Map.entry("update", List.of("Refresh")),
            Map.entry("обновить", List.of("Refresh")),
            Map.entry("reload", List.of("Refresh")),
            Map.entry("delete", List.of("Delete", "DeleteDirectly")),
            Map.entry("remove", List.of("Delete", "DeleteListItem")),
            Map.entry("add", List.of("CreateListItem", "AddListItem")),
            Map.entry("new", List.of("CreateListItem")),
            Map.entry("edit", List.of("Change")),
            Map.entry("search", List.of("Find")),
            Map.entry("copy", List.of("CloneListItem")),
            Map.entry("filter", List.of("FilterByCurrentValue", "SetListSettings")),
            Map.entry("settings", List.of("Settings", "CustomizeForm")));

    static final List<String> POPULAR_STANDARD_PICTURES = List.of(
            "StdPicture.Change", "StdPicture.Print", "StdPicture.Refresh", "StdPicture.SaveFile",
            "StdPicture.GenerateReport", "StdPicture.Find", "StdPicture.CheckSyntax",
            "StdPicture.SettingsComposerUserSettings", "StdPicture.Post", "StdPicture.Write",
            "StdPicture.Delete", "StdPicture.CreateListItem");

    static final String POPULAR_STD_PICTURES_HINT =
            "Use a valid platform StdPicture.<Name> (popular names: "
            + String.join(", ", POPULAR_STANDARD_PICTURES)
            + ") or CommonPicture.<Name>.";

    static String missingPictureHint(String errorMessage) {
        if (errorMessage == null) {
            return null;
        }
        if (errorMessage.contains("no standard picture ") || errorMessage.contains("picture could not be resolved")) {
            return POPULAR_STD_PICTURES_HINT;
        }
        return null;
    }

    private static String missing(PictureNames.Name name, IEObjectProvider provider, Version version) {
        if (name.kind() == PictureNames.Kind.COMMON) {
            return "the configuration has no common picture " + name.name() + " (CommonPicture." + name.name() + ")";
        }
        Set<String> similar = new LinkedHashSet<>();
        List<String> synonyms = STANDARD_PICTURE_SYNONYMS.get(name.name().toLowerCase(Locale.ROOT));
        if (synonyms != null) {
            similar.addAll(synonyms);
        }
        String head = name.name().substring(0, Math.min(3, name.name().length())).toLowerCase(Locale.ROOT);
        IEObjectProvider source = provider == null ? provider(version) : provider;
        for (IEObjectDescription description : source.getEObjectDescriptions(any -> true)) {
            if (!isStandardPicture(description)) continue;
            String last = description.getName().getLastSegment();
            if (last != null && last.toLowerCase(Locale.ROOT).startsWith(head) && similar.size() < 10) {
                similar.add(last);
            }
        }
        return "no standard picture " + name.name() + (name.kind() == PictureNames.Kind.EITHER
                ? " and no common picture of that name" : "") + " in platform " + version
                + (similar.isEmpty() ? "" : "; similar standard pictures: " + String.join(", ", new ArrayList<>(similar)))
                + "; common valid StdPicture names: " + String.join(", ", POPULAR_STANDARD_PICTURES.subList(0, 8));
    }

    private static String stringFeature(EObject object, String feature) {
        EStructuralFeature structural = object.eClass().getEStructuralFeature(feature);
        Object value = structural == null ? null : object.eGet(structural);
        return value instanceof String text && !text.isBlank() ? text : null;
    }
}
