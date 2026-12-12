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

import java.io.ByteArrayInputStream;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Queue;
import java.util.Set;
import org.eclipse.core.resources.IContainer;
import org.eclipse.core.resources.IFile;
import org.eclipse.core.resources.IFolder;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.runtime.CoreException;
import org.eclipse.core.runtime.NullProgressMonitor;
import org.eclipse.core.runtime.Path;
import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EClassifier;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EStructuralFeature;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.v8.dt.metadata.mdclass.extension.MdClassExtensionPackage;
import com._1c.g5.v8.dt.metadata.mdclass.extension.MdObjectExtension;
import com._1c.g5.v8.dt.metadata.mdclass.extension.type.MdPropertyState;
import io.github.keyfire.edtbridge.core.AllowedValues;
import io.github.keyfire.edtbridge.core.MetadataPaths;
import io.github.keyfire.edtbridge.edt.MetadataSettingsGateway.Change;

/**
 * Resolves and enables module extension controls ({@link MdPropertyState#EXTENDED}) for any
 * adopted metadata object that carries BSL modules (common modules, HTTP/web services, catalogs,
 * documents, registers, data processors, reports, constants, exchange plans, business processes,
 * tasks, charts, enums, journals and commands).
 */
final class AdoptedModuleExtension {
    record Slot(String featureName, String moduleType, String fileName) { }

    /** Ordered by priority: the first supported slot is the default when moduleType is omitted. */
    private static final List<Slot> ALL_SLOTS = List.of(
            new Slot("module", "Module", "Module.bsl"),
            new Slot("objectModule", "ObjectModule", "ObjectModule.bsl"),
            new Slot("recordSetModule", "RecordSetModule", "RecordSetModule.bsl"),
            new Slot("valueManagerModule", "ValueManagerModule", "ValueManagerModule.bsl"),
            new Slot("managerModule", "ManagerModule", "ManagerModule.bsl"),
            new Slot("commandModule", "CommandModule", "CommandModule.bsl"));

    private AdoptedModuleExtension() { }

    /** Slots whose extension control block has an MdPropertyState feature for this metadata type. */
    static List<Slot> availableSlots(EClass objectClass) {
        if (objectClass == null) {
            return List.of();
        }
        EClass extensionClass = extensionClassFor(objectClass);
        if (extensionClass == null) {
            return List.of();
        }
        return slotsOfExtensionClass(extensionClass);
    }

    static List<Slot> availableSlots(MdObject object) {
        if (object == null) {
            return List.of();
        }
        if (object.getExtension() instanceof MdObjectExtension extension) {
            return slotsOfExtensionClass(extension.eClass());
        }
        return availableSlots(object.eClass());
    }

    static List<String> moduleTypeNames(List<Slot> slots) {
        return slots.stream().map(Slot::moduleType).toList();
    }

    /**
     * Resolve which module slot(s) {@code extendModule=true} targets. When {@code moduleType} is
     * blank, picks the primary slot (the first in {@link #ALL_SLOTS}). {@code "all"} selects every
     * extendable module slot of the object.
     */
    static List<Slot> resolveSlots(EClass objectClass, String moduleType) {
        List<Slot> available = availableSlots(objectClass);
        return selectSlots(objectClass == null ? "object" : objectClass.getName(), available, moduleType);
    }

    static List<Slot> resolveSlots(MdObject object, String moduleType) {
        if (object == null) {
            throw new IllegalArgumentException("metadata object is required");
        }
        List<Slot> available = availableSlots(object);
        return selectSlots(object.eClass().getName(), available, moduleType);
    }

    private static List<Slot> selectSlots(String typeName, List<Slot> available, String moduleType) {
        if (available.isEmpty()) {
            throw new IllegalArgumentException(typeName + " has no extendable module");
        }
        if (moduleType == null || moduleType.isBlank()) {
            return List.of(available.get(0));
        }
        String key = moduleType.trim();
        if ("all".equalsIgnoreCase(key)) {
            return List.copyOf(available);
        }
        String normalized = key.toLowerCase(Locale.ROOT);
        if (normalized.endsWith(".bsl")) {
            normalized = normalized.substring(0, normalized.length() - 4);
        }
        for (Slot slot : available) {
            if (slot.moduleType().equalsIgnoreCase(normalized)
                    || slot.featureName().equalsIgnoreCase(normalized)) {
                return List.of(slot);
            }
        }
        List<String> allowed = new ArrayList<>(moduleTypeNames(available));
        if (available.size() > 1) {
            allowed.add("all");
        }
        throw new IllegalArgumentException(AllowedValues.unknownValue("moduleType", moduleType, allowed));
    }

    static Map<String, Change> describe(MdObject object, String moduleType) {
        MdObjectExtension extension = requireExtension(object);
        List<Slot> slots = resolveSlots(object, moduleType);
        Map<String, Change> changes = new LinkedHashMap<>();
        for (Slot slot : slots) {
            EStructuralFeature feature = requireExtensionFeature(extension, slot);
            Object before = printable(extension.eGet(feature));
            Object after = printable(MdPropertyState.EXTENDED);
            if (!Objects.equals(before, after)) {
                changes.put("extension." + slot.featureName(), new Change(before, after));
            }
        }
        return changes;
    }

    static List<Slot> apply(MdObject object, String moduleType) {
        MdObjectExtension extension = requireExtension(object);
        List<Slot> slots = resolveSlots(object, moduleType);
        for (Slot slot : slots) {
            EStructuralFeature feature = requireExtensionFeature(extension, slot);
            extension.eSet(feature, MdPropertyState.EXTENDED);
        }
        return slots;
    }

    /**
     * Create empty BSL files in the extension project for newly extended module slots when they do
     * not exist yet, without overwriting existing files. Returns project-relative paths of all
     * targeted module files.
     */
    static List<String> ensureModuleFiles(IProject project, String fqn, List<Slot> slots) {
        if (project == null || fqn == null || slots == null || slots.isEmpty()) {
            return List.of();
        }
        String folder = MetadataPaths.objectFolder(fqn);
        if (folder == null) {
            return List.of();
        }
        String prefix = project.getFolder("src").exists() ? "src/" : "";
        List<String> paths = new ArrayList<>();
        for (Slot slot : slots) {
            String rel = prefix + folder + "/" + slot.fileName();
            paths.add(rel);
            IFile file = project.getFile(new Path(rel));
            if (file.exists()) {
                continue;
            }
            try {
                ensureFolders(file.getParent());
                file.create(new ByteArrayInputStream(new byte[0]), true, new NullProgressMonitor());
            } catch (CoreException ignored) {
                // Best-effort materialization; the .mdo extension state is already committed.
            }
        }
        return paths;
    }

    private static void ensureFolders(IContainer container) throws CoreException {
        if (container instanceof IFolder folder && !folder.exists()) {
            ensureFolders(folder.getParent());
            folder.create(true, true, new NullProgressMonitor());
        }
    }

    private static MdObjectExtension requireExtension(MdObject object) {
        if (object == null || !(object.getExtension() instanceof MdObjectExtension extension)) {
            throw new IllegalArgumentException(
                    "extendModule requires an adopted metadata object with an extension control block");
        }
        return extension;
    }

    private static EStructuralFeature requireExtensionFeature(MdObjectExtension extension, Slot slot) {
        EStructuralFeature feature = extension.eClass().getEStructuralFeature(slot.featureName());
        if (feature == null || !feature.isChangeable()) {
            throw new IllegalArgumentException("Module extension control is unavailable for "
                    + extension.eClass().getName() + "." + slot.featureName());
        }
        return feature;
    }

    private static EClass extensionClassFor(EClass objectClass) {
        // Walk supertypes from most specific to most general via BFS: EMF's getEAllSuperTypes()
        // orders ancestors root-first (MdObject before BasicCommand), which would shadow
        // BasicCommandExtension for CommonCommand.
        Queue<EClass> queue = new ArrayDeque<>();
        Set<EClass> visited = new LinkedHashSet<>();
        queue.add(objectClass);
        visited.add(objectClass);
        EClass fallback = null;
        while (!queue.isEmpty()) {
            EClass current = queue.poll();
            EClassifier candidate = MdClassExtensionPackage.eINSTANCE.getEClassifier(current.getName() + "Extension");
            if (candidate instanceof EClass cls) {
                if (!slotsOfExtensionClass(cls).isEmpty()) {
                    return cls;
                }
                if (fallback == null) {
                    fallback = cls;
                }
            }
            for (EClass parent : current.getESuperTypes()) {
                if (visited.add(parent)) {
                    queue.add(parent);
                }
            }
        }
        return fallback;
    }

    private static List<Slot> slotsOfExtensionClass(EClass extensionClass) {
        List<Slot> found = new ArrayList<>();
        for (Slot slot : ALL_SLOTS) {
            EStructuralFeature feature = extensionClass.getEStructuralFeature(slot.featureName());
            if (feature != null && feature.isChangeable()
                    && feature.getEType().getInstanceClass() == MdPropertyState.class) {
                found.add(slot);
            }
        }
        return found;
    }

    private static Object printable(Object value) {
        return value instanceof Enum<?> ? value.toString() : value;
    }
}
