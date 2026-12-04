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
import java.util.UUID;

import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.core.runtime.Platform;
import org.eclipse.emf.common.util.EList;
import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.osgi.framework.Bundle;

import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.bm.integration.AbstractBmTask;
import com._1c.g5.v8.bm.integration.IBmModel;
import com._1c.g5.v8.dt.core.model.IModelObjectFactory;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import com._1c.g5.v8.dt.core.platform.IDtProject;
import com._1c.g5.v8.dt.core.platform.IV8Project;
import com._1c.g5.v8.dt.core.platform.IV8ProjectManager;
import com._1c.g5.v8.dt.md.PredefinedItemUtil;
import com._1c.g5.v8.dt.mcore.NumberQualifiers;
import com._1c.g5.v8.dt.mcore.NumberValue;
import com._1c.g5.v8.dt.mcore.StringQualifiers;
import com._1c.g5.v8.dt.mcore.StringValue;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.mcore.TypeItem;
import com._1c.g5.v8.dt.mcore.util.McoreUtil;
import com._1c.g5.v8.dt.metadata.mdclass.BasicDbObject;
import com._1c.g5.v8.dt.metadata.mdclass.ChartOfCharacteristicTypes;
import com._1c.g5.v8.dt.metadata.mdclass.ChartOfCharacteristicTypesPredefinedItem;
import com._1c.g5.v8.dt.metadata.mdclass.Predefined;
import com._1c.g5.v8.dt.metadata.mdclass.PredefinedItem;
import com._1c.g5.v8.dt.platform.version.Version;
import com._1c.g5.wiring.ServiceAccess;
import com.google.inject.Injector;

/**
 * Predefined items of a metadata object (Catalog, ChartOfCharacteristicTypes, ChartOfAccounts,
 * ChartOfCalculationTypes). EDT unifies the four owner types behind {@link PredefinedItemUtil};
 * this gateway reads their item tree and adds items through the house plan/apply pattern.
 * All EDT/EMF access stays inside this package.
 */
public final class PredefinedGateway {

    /** One rendered item or folder; {@code path} is the slash-joined names from the owner root. */
    public static final class ItemNode {
        public String path, name, id, code, description, type;
        public boolean isFolder;
        public List<ItemNode> children = new ArrayList<>();
    }

    /** Result of {@link #getPredefined}; {@code total} counts ALL nodes, {@code items} is capped. */
    public static final class PredefinedResult {
        public boolean ok, truncated;
        public int total;
        public String ownerFqn, ownerType, characteristicType, message;
        public List<ItemNode> items = new ArrayList<>();
    }

    /**
     * Read the predefined item tree of an owner. {@code limit} caps the returned nodes
     * (house {@code getReferences} convention: {@code <= 0} means no cap); {@code total} and
     * {@code truncated} report what was left out. A missing container reads as an empty tree.
     */
    public PredefinedResult getPredefined(String projectName, String ownerFqn, int limit) {
        try {
            IBmModel model = model(projectName);
            return model.executeReadonlyTask(new AbstractBmTask<PredefinedResult>("edt-bridge.predefined.read") {
                @Override
                public PredefinedResult execute(IBmTransaction tx, IProgressMonitor monitor) {
                    return readTree(tx, ownerFqn, limit);
                }
            });
        } catch (RuntimeException failure) {
            PredefinedResult r = new PredefinedResult();
            r.ownerFqn = GatewaySupport.normalizeOwnerFqn(ownerFqn);
            r.message = GatewaySupport.describeCause(failure);
            return r;
        }
    }

    /**
     * The read task body, split out so the offline regression can drive it with a Proxy
     * transaction (the house fixture style). Resolves the owner through the shared FQN
     * normalizer, then renders the container.
     */
    static PredefinedResult readTree(IBmTransaction tx, String ownerFqn, int limit) {
        PredefinedResult r = new PredefinedResult();
        r.ownerFqn = GatewaySupport.normalizeOwnerFqn(ownerFqn);
        EObject owner = tx.getTopObjectByFqn(r.ownerFqn);
        if (owner == null) {
            r.message = "owner not found: " + r.ownerFqn;
            return r;
        }
        r.ownerType = owner.eClass().getName();
        if (!PredefinedItemUtil.isPredefinedSupports(owner)) {
            r.message = r.ownerType + " does not support predefined items";
            return r;
        }
        if (owner instanceof ChartOfCharacteristicTypes c) {
            r.characteristicType = GatewaySupport.renderType(c.getType());
        }
        Predefined container = PredefinedItemUtil.getPredefined(owner);
        if (container == null) {
            r.ok = true;
            r.message = "no predefined items";
            return r;
        }
        r.items = treeOf(container, limit);
        r.total = countNodes(container);
        r.truncated = limit > 0 && r.total > r.items.size();
        r.ok = true;
        r.message = r.total + " predefined item(s)" + (r.truncated ? ", output truncated to " + r.items.size() : "");
        return r;
    }

    /**
     * Depth-first render of a container: parents before their children, every node's
     * {@code path} slash-joined from the root. The returned list is flat (capped at {@code cap}
     * nodes when {@code cap > 0}); each node's {@code children} links the nodes directly under it.
     */
    static List<ItemNode> treeOf(Predefined container, int cap) {
        List<ItemNode> out = new ArrayList<>();
        for (PredefinedItem item : PredefinedItemUtil.getPredefinedChildItems(container)) {
            appendNode(item, "", cap, out);
        }
        return out;
    }

    private static ItemNode appendNode(PredefinedItem item, String parentPath, int cap, List<ItemNode> out) {
        if (cap > 0 && out.size() >= cap) {
            return null;
        }
        ItemNode n = new ItemNode();
        n.name = item.getName();
        n.path = parentPath.isEmpty() ? n.name : parentPath + "/" + n.name;
        n.id = item.getId() == null ? null : item.getId().toString();
        n.code = codeOf(item);
        n.description = item.getDescription();
        n.isFolder = PredefinedItemUtil.isPredefinedItemFolder(item);
        n.type = item instanceof ChartOfCharacteristicTypesPredefinedItem c
                ? GatewaySupport.renderType(c.getType()) : null;
        out.add(n);
        for (PredefinedItem child : PredefinedItemUtil.getPredefinedChildItems(item)) {
            ItemNode rendered = appendNode(child, n.path, cap, out);
            if (rendered == null) {
                break;
            }
            n.children.add(rendered);
        }
        return n;
    }

    private static int countNodes(Predefined container) {
        int count = 0;
        for (PredefinedItem item : PredefinedItemUtil.getPredefinedChildItems(container)) {
            count += 1 + countChildren(item);
        }
        return count;
    }

    private static int countChildren(PredefinedItem item) {
        int count = 0;
        for (PredefinedItem child : PredefinedItemUtil.getPredefinedChildItems(item)) {
            count += 1 + countChildren(child);
        }
        return count;
    }

    /**
     * Render an item's code as a string. EDT stores Catalog/CoCalcT codes as mcore {@code Value}
     * (string or number) and CoCT/CoA codes as plain strings; {@code getPredefinedItemCode}
     * returns whichever the owner uses.
     */
    static String codeOf(PredefinedItem item) {
        Object code = PredefinedItemUtil.getPredefinedItemCode(item);
        if (code == null) {
            return null;
        }
        if (code instanceof String s) {
            return s;
        }
        if (code instanceof StringValue sv) {
            return sv.getValue();
        }
        if (code instanceof NumberValue nv) {
            return nv.getValue() == null ? null : nv.getValue().toPlainString();
        }
        return String.valueOf(code);
    }

    /**
     * The CoCT value-type containment contract: every item type must be one of the owner's
     * characteristic types, and string/number qualifiers on the item must fit any finite bounds
     * on the owner (including composite owner/item types; length 0 / precision 0 on the item side
     * means unlimited and exceeds any finite owner bound). An empty owner type means "any" and
     * passes. Returns null when contained, else the refusal message. Offline-driveable with
     * hand-built EMF types (house seam style).
     */
    static String typeContainmentError(TypeDescription itemType, TypeDescription ownerType) {
        List<TypeItem> ownerTypes = ownerType == null ? List.of() : McoreUtil.flatTypes(ownerType);
        if (ownerTypes.isEmpty()) {
            return null;
        }
        List<TypeItem> itemTypes = itemType == null ? List.of() : McoreUtil.flatTypes(itemType);
        if (itemTypes.isEmpty()) {
            return "item type is empty";
        }
        boolean hasString = false;
        boolean hasNumber = false;
        for (TypeItem item : itemTypes) {
            String name = McoreUtil.getTypeName(item);
            boolean member = false;
            for (TypeItem owner : ownerTypes) {
                // Same model object = same type (offline fixtures carry unnamed Types the shared
                // parser resolves by identity); otherwise match the canonical type name.
                if (item == owner || (name != null && name.equals(McoreUtil.getTypeName(owner)))) {
                    member = true;
                    break;
                }
            }
            if (!member) {
                return notContained(itemType, ownerType);
            }
            if ("String".equals(name) || "Строка".equals(name)) {
                hasString = true;
            } else if ("Number".equals(name) || "Число".equals(name)) {
                hasNumber = true;
            }
        }
        if (hasString) {
            StringQualifiers ownerQ = ownerType.getStringQualifiers();
            int ownerLength = ownerQ == null ? 0 : ownerQ.getLength();
            if (ownerLength > 0) {
                StringQualifiers itemQ = itemType.getStringQualifiers();
                int itemLength = itemQ == null ? 0 : itemQ.getLength();
                if (itemLength == 0 || itemLength > ownerLength) {
                    return notContained(itemType, ownerType);
                }
            }
        }
        if (hasNumber) {
            NumberQualifiers ownerQ = ownerType.getNumberQualifiers();
            if (ownerQ != null) {
                NumberQualifiers itemQ = itemType.getNumberQualifiers();
                int ownerPrecision = ownerQ.getPrecision();
                int itemPrecision = itemQ == null ? 0 : itemQ.getPrecision();
                int ownerScale = ownerQ.getScale();
                int itemScale = itemQ == null ? 0 : itemQ.getScale();
                if (ownerPrecision > 0 && (itemPrecision == 0 || itemPrecision > ownerPrecision)) {
                    return notContained(itemType, ownerType);
                }
                if (ownerPrecision > 0 && itemScale > ownerScale) {
                    return notContained(itemType, ownerType);
                }
            }
        }
        return null;
    }

    private static String notContained(TypeDescription itemType, TypeDescription ownerType) {
        return "type \"" + GatewaySupport.renderType(itemType) + "\" is not contained in the owner type \""
                + GatewaySupport.renderType(ownerType) + "\"";
    }

    /** Result of {@link #addPredefined}; {@code itemPath} round-trips into {@code edt_modify_predefined}. */
    public static final class AddResult {
        public boolean ok, applied;
        public String ownerFqn, ownerType, name, parent, itemPath, plan, message;
        public Boolean nameAvailable, codeAvailable;
        public List<String> conflictingPaths = new ArrayList<>();
        public Map<String, Object> properties = new LinkedHashMap<>();
    }

    /**
     * Add a predefined item or folder. Dry-run by default: the readonly stage validates and
     * builds the plan; {@code apply=true} re-validates inside a write transaction, creates the
     * item (EDT's own wizard pattern: factory + UUID + BM attachment) and forces the owner's
     * export so EDT writes {@code Predefined.xml}.
     */
    public AddResult addPredefined(String projectName, String ownerFqn, String name, String parent,
            String code, String description, Boolean isFolder, String typeSpec, boolean apply) {
        AddResult r = new AddResult();
        r.name = name;
        r.parent = parent;
        try {
            IProject project = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
            IBmModel model = model(projectName);
            IBmModelManager manager = ServiceAccess.get(IBmModelManager.class);
            final Version version = GatewaySupport.projectVersion(project);
            // Stage 1 - readonly validation and plan.
            AddResult plan = model.executeReadonlyTask(new AbstractBmTask<AddResult>("edt-bridge.predefined.add.plan") {
                @Override
                public AddResult execute(IBmTransaction tx, IProgressMonitor monitor) {
                    return planAdd(tx, ownerFqn, name, parent, code, description, isFolder, typeSpec, version);
                }
            });
            copyPlan(r, plan);
            if (apply && !r.ok) {
                r.message = (r.message == null ? "validation failed" : r.message) + " – apply refused (nothing written).";
                return r;
            }
            if (!apply) {
                r.message = dryRunMessage(r.ok, r.plan, r.message);
                return r;
            }
            // Stage 2 - apply: re-validate inside the write transaction, then create and attach.
            r.applied = model.execute(new AbstractBmTask<Boolean>("edt-bridge.predefined.add.apply") {
                @Override
                public Boolean execute(IBmTransaction tx, IProgressMonitor monitor) {
                    AddResult recheck = planAdd(tx, ownerFqn, name, parent, code, description, isFolder, typeSpec, version);
                    copyPlan(r, recheck);
                    if (!recheck.ok) {
                        throw new IllegalArgumentException(recheck.message);
                    }
                    EObject owner = tx.getTopObjectByFqn(r.ownerFqn);
                    PredefinedItem parentItem = parent == null || parent.isBlank() ? null : resolvePath(owner, parent);
                    TypeDescription type = typeSpec == null || typeSpec.isBlank() ? null
                            : new MetadataWriteGateway().typeDescriptionFor(tx, typeSpec, version, false);
                    createAndAttach(owner, parentItem, name, code, description, Boolean.TRUE.equals(isFolder), type);
                    return true;
                }
            });
            r.ok = true;
            IDtProject dtProject = manager == null ? null : manager.getDtProject(model);
            boolean exported = dtProject != null && manager.forceExport(dtProject, r.ownerFqn);
            r.message = "Added " + r.itemPath + (exported ? " and serialized the owner (Predefined.xml)"
                    : " in the model - WARNING: Predefined.xml serialization was not confirmed; inspect the working tree");
        } catch (RuntimeException failure) {
            r.ok = false;
            r.message = (r.applied ? "The model changed, but export failed: " : "Nothing written: ")
                    + GatewaySupport.describeCause(failure);
        }
        return r;
    }

    private static void copyPlan(AddResult target, AddResult source) {
        target.ok = source.ok;
        target.ownerFqn = source.ownerFqn;
        target.ownerType = source.ownerType;
        target.itemPath = source.itemPath;
        target.plan = source.plan;
        target.message = source.message;
        target.nameAvailable = source.nameAvailable;
        target.codeAvailable = source.codeAvailable;
        target.conflictingPaths = source.conflictingPaths;
        target.properties = source.properties;
    }

    /**
     * The add validation body, split out so the offline regression can drive it with a Proxy
     * transaction. Deterministic placement checks are primary (the EDT UI-selection helper
     * {@code isAddEnabledForSelectedPredefinedItem} is a live cross-check only); name conflicts
     * are sibling-scoped, code conflicts tree-wide when the owner checks uniqueness.
     */
    static AddResult planAdd(IBmTransaction tx, String ownerFqn, String name, String parent, String code,
            String description, Boolean isFolder, String typeSpec, Version version) {
        AddResult r = new AddResult();
        r.ownerFqn = GatewaySupport.normalizeOwnerFqn(ownerFqn);
        r.name = name;
        r.parent = parent;
        EObject owner = tx.getTopObjectByFqn(r.ownerFqn);
        if (owner == null) {
            r.message = "owner not found: " + r.ownerFqn;
            return r;
        }
        r.ownerType = owner.eClass().getName();
        if (!PredefinedItemUtil.isPredefinedSupports(owner)) {
            r.message = r.ownerType + " does not support predefined items";
            return r;
        }
        if (name == null || name.isBlank() || !GatewaySupport.IDENT.matcher(name).matches()) {
            r.message = "name is not a valid 1C identifier: \"" + name + "\"";
            return r;
        }
        BasicDbObject dbOwner = (BasicDbObject) owner;
        boolean folder = Boolean.TRUE.equals(isFolder);
        boolean hierarchical = PredefinedItemUtil.isHierarchical(owner);
        boolean foldersAndItems = PredefinedItemUtil.isHierarchyFoldersAndItems(dbOwner);
        PredefinedItem parentItem = null;
        String parentPath = "";
        if (parent != null && !parent.isBlank()) {
            if (!hierarchical) {
                r.message = "parent path rejected: " + r.ownerType + " is not hierarchical";
                return r;
            }
            parentItem = resolvePath(owner, parent);
            if (parentItem == null) {
                r.message = "parent not found: " + parent;
                return r;
            }
            if (PredefinedItemUtil.isPredefinedItemFolder(parentItem) && !foldersAndItems) {
                r.message = "parent is a folder but the " + r.ownerType + " hierarchy does not allow folders";
                return r;
            }
            if (foldersAndItems && !PredefinedItemUtil.isPredefinedItemFolder(parentItem)) {
                r.message = "parent is not a folder: the " + r.ownerType
                        + " hierarchy attaches items to folders only";
                return r;
            }
            parentPath = pathOf(owner, parentItem);
        }
        if (folder && (!hierarchical || !foldersAndItems)) {
            r.message = "isFolder=true rejected: the " + r.ownerType + " hierarchy does not allow folders";
            return r;
        }
        // Sibling name check (names are sibling-scoped, matched case-insensitively). EDT's
        // findPredefinedItemByName is top-level-only AND case-sensitive (probed offline), so the
        // house convention is enforced with a direct scan of the attach point's children.
        r.nameAvailable = true;
        EObject attachPoint = parentItem != null ? parentItem : PredefinedItemUtil.getPredefined(owner);
        if (attachPoint != null) {
            for (PredefinedItem sibling : PredefinedItemUtil.getPredefinedChildItems(attachPoint)) {
                if (name.equalsIgnoreCase(sibling.getName())) {
                    r.nameAvailable = false;
                    r.conflictingPaths.add(parentPath.isEmpty() ? sibling.getName() : parentPath + "/" + sibling.getName());
                    break;
                }
            }
        }
        // Tree-wide code check, on the EDT-normalized code.
        r.codeAvailable = true;
        String normalizedCode = null;
        if (code != null && !code.isBlank()) {
            normalizedCode = PredefinedItemUtil.normalizeCode(PredefinedItemUtil.isFixedStringCode(dbOwner),
                    PredefinedItemUtil.isNumberCode(dbOwner), PredefinedItemUtil.getCodeLength(dbOwner), code);
            int codeLength = PredefinedItemUtil.getCodeLength(dbOwner);
            if (codeLength > 0 && normalizedCode.length() > codeLength) {
                r.message = "code exceeds the owner's code length " + codeLength + ": \"" + code + "\"";
                return r;
            }
            if (PredefinedItemUtil.isCheckUnique(dbOwner)) {
                String conflict = codeConflict(PredefinedItemUtil.getPredefined(owner), "", normalizedCode, null);
                if (conflict != null) {
                    r.codeAvailable = false;
                    r.conflictingPaths.add(conflict);
                }
            }
        }
        int descriptionLength = PredefinedItemUtil.getDescriptionLength(dbOwner);
        if (description != null && descriptionLength > 0 && description.length() > descriptionLength) {
            r.message = "description exceeds the owner's description length " + descriptionLength;
            return r;
        }
        // CoCT items take a type through the EXISTING shared entry point (no grammar of our own).
        // Required for items, refused on folders, and contained in the owner's characteristic type
        // (an empty owner type means "any").
        TypeDescription type = null;
        boolean hasTypeSpec = typeSpec != null && !typeSpec.isBlank();
        if (hasTypeSpec && folder) {
            r.message = "type is not applicable to folders";
            return r;
        }
        if (hasTypeSpec && !(owner instanceof ChartOfCharacteristicTypes)) {
            r.message = "type is only supported for ChartOfCharacteristicTypes items";
            return r;
        }
        if (owner instanceof ChartOfCharacteristicTypes && !folder && !hasTypeSpec) {
            r.message = "type is required for ChartOfCharacteristicTypes items";
            return r;
        }
        if (hasTypeSpec) {
            try {
                type = new MetadataWriteGateway().typeDescriptionFor(tx, typeSpec, version, false);
            } catch (RuntimeException unresolvable) {
                r.message = "type does not resolve: " + GatewaySupport.describeCause(unresolvable);
                return r;
            }
            if (type == null) {
                r.message = "type is not parseable: \"" + typeSpec + "\"";
                return r;
            }
            String containment = typeContainmentError(type, ((ChartOfCharacteristicTypes) owner).getType());
            if (containment != null) {
                r.message = containment;
                return r;
            }
        }
        if (!r.nameAvailable) {
            r.message = "name already exists among siblings: " + String.join(", ", r.conflictingPaths);
            return r;
        }
        if (!r.codeAvailable) {
            r.message = "code already exists in the tree: " + String.join(", ", r.conflictingPaths);
            return r;
        }
        r.itemPath = (parentPath.isEmpty() ? "" : parentPath + "/") + name;
        r.ok = true;
        r.plan = "Add predefined " + (folder ? "folder " : "item ") + r.itemPath + " to " + r.ownerFqn;
        r.properties.put("name", name);
        r.properties.put("parent", parentPath.isEmpty() ? null : parentPath);
        r.properties.put("code", normalizedCode != null ? normalizedCode : "auto-generated");
        r.properties.put("description", description);
        r.properties.put("isFolder", folder);
        r.properties.put("type", GatewaySupport.renderType(type));
        return r;
    }

    /** Walk a slash path from the owner's container; segments match case-insensitively. */
    static PredefinedItem resolvePath(EObject owner, String path) {
        if (path == null || path.isBlank()) {
            return null;
        }
        Predefined container = PredefinedItemUtil.getPredefined(owner);
        if (container == null) {
            return null;
        }
        EObject current = container;
        PredefinedItem found = null;
        for (String segment : path.split("/")) {
            if (segment.isBlank()) {
                return null;
            }
            found = null;
            for (PredefinedItem child : PredefinedItemUtil.getPredefinedChildItems(current)) {
                if (segment.equalsIgnoreCase(child.getName())) {
                    found = child;
                    break;
                }
            }
            if (found == null) {
                return null;
            }
            current = found;
        }
        return found;
    }

    /** The slash path of an item already in the tree, built from the stored names. */
    private static String pathOf(EObject owner, PredefinedItem target) {
        Predefined container = PredefinedItemUtil.getPredefined(owner);
        return container == null ? null : pathOf(container, "", target);
    }

    private static String pathOf(EObject current, String prefix, PredefinedItem target) {
        for (PredefinedItem child : PredefinedItemUtil.getPredefinedChildItems(current)) {
            String path = prefix.isEmpty() ? child.getName() : prefix + "/" + child.getName();
            if (child == target) {
                return path;
            }
            String deeper = pathOf(child, path, target);
            if (deeper != null) {
                return deeper;
            }
        }
        return null;
    }

    /** First item in the tree whose rendered code equals the given one, as its slash path. */
    private static String codeConflict(EObject current, String prefix, String normalizedCode, PredefinedItem exclude) {
        if (current == null) {
            return null;
        }
        for (PredefinedItem child : PredefinedItemUtil.getPredefinedChildItems(current)) {
            String path = prefix.isEmpty() ? child.getName() : prefix + "/" + child.getName();
            if (child != exclude && normalizedCode.equals(codeOf(child))) {
                return path;
            }
            String deeper = codeConflict(child, path, normalizedCode, exclude);
            if (deeper != null) {
                return deeper;
            }
        }
        return null;
    }

    /**
     * Create an item and attach it under {@code parent} (or the owner's container root when
     * {@code parent} is null), EDT's own wizard pattern: factory + {@code UUID.randomUUID()} +
     * BM attachment. The container is auto-created when the owner has none. Codes ALWAYS go
     * through {@code normalizeCode} + {@code mapStringToValue} - including the auto-generated
     * one - so a Value-typed owner never stores a raw String.
     */
    static PredefinedItem createAndAttach(EObject owner, PredefinedItem parent, String name, String code,
            String description, boolean isFolder, TypeDescription type) {
        Predefined container = PredefinedItemUtil.getPredefined(owner);
        if (container == null) {
            EReference feature = PredefinedItemUtil.getPredefinedFeature(owner);
            container = (Predefined) createObject(feature.getEReferenceType(), owner);
            owner.eSet(feature, container);
        }
        EObject attachPoint = parent != null ? parent : container;
        EReference itemsFeature = PredefinedItemUtil.getItemsFeature(attachPoint);
        PredefinedItem item = (PredefinedItem) createObject(itemsFeature.getEReferenceType(), owner);
        item.setId(UUID.randomUUID());
        item.setName(name);
        if (description != null) {
            item.setDescription(description);
        }
        EStructuralFeature folderFeature = item.eClass().getEStructuralFeature("isFolder");
        if (folderFeature != null) {
            item.eSet(folderFeature, isFolder);
        }
        BasicDbObject dbOwner = (BasicDbObject) owner;
        // Blank means omitted, exactly as the plan stage treats it: auto-generate, never store "".
        String codeString = code != null && !code.isBlank() ? code
                : PredefinedItemUtil.generatePredefinedItemUniqueCode(dbOwner);
        if (codeString != null) {
            String normalized = PredefinedItemUtil.normalizeCode(PredefinedItemUtil.isFixedStringCode(dbOwner),
                    PredefinedItemUtil.isNumberCode(dbOwner), PredefinedItemUtil.getCodeLength(dbOwner), codeString);
            Object mapped = PredefinedItemUtil.mapStringToValue(normalized, dbOwner);
            item.eSet(PredefinedItemUtil.getPredefinedItemCodeFeature(item), mapped);
        }
        if (type != null) {
            EStructuralFeature typeFeature = item.eClass().getEStructuralFeature("type");
            if (typeFeature != null) {
                item.eSet(typeFeature, type);
            }
        }
        @SuppressWarnings("unchecked")
        EList<EObject> items = (EList<EObject>) attachPoint.eGet(itemsFeature);
        items.add(item);
        return item;
    }

    /** Result of {@link #modifyPredefined}; omitted params keep current values, {@code id} never changes. */
    public static final class ModifyResult {
        public boolean ok, applied;
        public String ownerFqn, ownerType, itemPath, plan, message;
        public Boolean nameAvailable, codeAvailable;
        public Map<String, Object> properties = new LinkedHashMap<>();
    }

    /**
     * Modify a predefined item in place, addressed by its slash path. Dry-run by default;
     * {@code apply=true} re-resolves and re-checks inside a write transaction, sets the requested
     * fields (omitted ones keep their values) and forces the owner's export. The item's {@code id}
     * UUID is never touched, and fields EDT marks non-editable (adopted/support-protected state)
     * are refused with a message naming the field.
     */
    public ModifyResult modifyPredefined(String projectName, String ownerFqn, String itemPath, String newName,
            String code, String description, Boolean isFolder, String typeSpec, boolean apply) {
        ModifyResult r = new ModifyResult();
        r.itemPath = itemPath;
        try {
            IProject project = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
            IBmModel model = model(projectName);
            IBmModelManager manager = ServiceAccess.get(IBmModelManager.class);
            final Version version = GatewaySupport.projectVersion(project);
            // Stage 1 - readonly validation and plan.
            ModifyResult plan = model.executeReadonlyTask(new AbstractBmTask<ModifyResult>("edt-bridge.predefined.modify.plan") {
                @Override
                public ModifyResult execute(IBmTransaction tx, IProgressMonitor monitor) {
                    return planModify(tx, ownerFqn, itemPath, newName, code, description, isFolder, typeSpec, version);
                }
            });
            copyModify(r, plan);
            if (apply && !r.ok) {
                r.message = (r.message == null ? "validation failed" : r.message) + " – apply refused (nothing written).";
                return r;
            }
            if (!apply) {
                r.message = dryRunMessage(r.ok, r.plan, r.message);
                return r;
            }
            // Stage 2 - apply: re-resolve by path, re-check, set in place.
            r.applied = model.execute(new AbstractBmTask<Boolean>("edt-bridge.predefined.modify.apply") {
                @Override
                public Boolean execute(IBmTransaction tx, IProgressMonitor monitor) {
                    ModifyResult recheck = planModify(tx, ownerFqn, itemPath, newName, code, description, isFolder, typeSpec, version);
                    copyModify(r, recheck);
                    if (!recheck.ok) {
                        throw new IllegalArgumentException(recheck.message);
                    }
                    EObject owner = tx.getTopObjectByFqn(r.ownerFqn);
                    PredefinedItem item = resolvePath(owner, itemPath);
                    TypeDescription type = typeSpec == null || typeSpec.isBlank() ? null
                            : new MetadataWriteGateway().typeDescriptionFor(tx, typeSpec, version, false);
                    modifyInPlace(owner, item, newName, code, description, isFolder, type);
                    return true;
                }
            });
            r.ok = true;
            IDtProject dtProject = manager == null ? null : manager.getDtProject(model);
            boolean exported = dtProject != null && manager.forceExport(dtProject, r.ownerFqn);
            r.message = "Modified " + r.itemPath + (exported ? " and serialized the owner (Predefined.xml)"
                    : " in the model - WARNING: Predefined.xml serialization was not confirmed; inspect the working tree");
        } catch (RuntimeException failure) {
            r.ok = false;
            r.message = (r.applied ? "The model changed, but export failed: " : "Nothing written: ")
                    + GatewaySupport.describeCause(failure);
        }
        return r;
    }

    private static void copyModify(ModifyResult target, ModifyResult source) {
        target.ok = source.ok;
        target.ownerFqn = source.ownerFqn;
        target.ownerType = source.ownerType;
        target.itemPath = source.itemPath;
        target.plan = source.plan;
        target.message = source.message;
        target.nameAvailable = source.nameAvailable;
        target.codeAvailable = source.codeAvailable;
        target.properties = source.properties;
    }

    /**
     * The modify validation body, split out for the offline Proxy-transaction fixtures.
     * Availability checks run before the editability gate so a conflict is reported as such;
     * the gate then refuses code/description changes EDT marks non-editable.
     */
    static ModifyResult planModify(IBmTransaction tx, String ownerFqn, String itemPath, String newName,
            String code, String description, Boolean isFolder, String typeSpec, Version version) {
        ModifyResult r = new ModifyResult();
        r.ownerFqn = GatewaySupport.normalizeOwnerFqn(ownerFqn);
        EObject owner = tx.getTopObjectByFqn(r.ownerFqn);
        if (owner == null) {
            r.message = "owner not found: " + r.ownerFqn;
            return r;
        }
        r.ownerType = owner.eClass().getName();
        if (!PredefinedItemUtil.isPredefinedSupports(owner)) {
            r.message = r.ownerType + " does not support predefined items";
            return r;
        }
        PredefinedItem item = resolvePath(owner, itemPath);
        if (item == null) {
            r.message = "item not found: " + itemPath;
            return r;
        }
        r.itemPath = pathOf(owner, item);
        BasicDbObject dbOwner = (BasicDbObject) owner;
        // Rename check: sibling-scoped, case-insensitive, excluding the item itself.
        r.nameAvailable = true;
        if (newName != null) {
            if (newName.isBlank() || !GatewaySupport.IDENT.matcher(newName).matches()) {
                r.message = "newName is not a valid 1C identifier: \"" + newName + "\"";
                return r;
            }
            String parentPath = r.itemPath.contains("/") ? r.itemPath.substring(0, r.itemPath.lastIndexOf('/')) : "";
            EObject attachPoint = parentPath.isEmpty() ? PredefinedItemUtil.getPredefined(owner)
                    : resolvePath(owner, parentPath);
            if (attachPoint != null) {
                for (PredefinedItem sibling : PredefinedItemUtil.getPredefinedChildItems(attachPoint)) {
                    if (sibling != item && newName.equalsIgnoreCase(sibling.getName())) {
                        r.nameAvailable = false;
                        r.message = "name already exists among siblings: "
                                + (parentPath.isEmpty() ? sibling.getName() : parentPath + "/" + sibling.getName());
                        break;
                    }
                }
            }
        }
        // Tree-wide code check on the EDT-normalized code, excluding the item itself.
        r.codeAvailable = true;
        String normalizedCode = null;
        if (code != null && !code.isBlank()) {
            normalizedCode = PredefinedItemUtil.normalizeCode(PredefinedItemUtil.isFixedStringCode(dbOwner),
                    PredefinedItemUtil.isNumberCode(dbOwner), PredefinedItemUtil.getCodeLength(dbOwner), code);
            int codeLength = PredefinedItemUtil.getCodeLength(dbOwner);
            if (codeLength > 0 && normalizedCode.length() > codeLength) {
                r.message = "code exceeds the owner's code length " + codeLength + ": \"" + code + "\"";
                return r;
            }
            if (PredefinedItemUtil.isCheckUnique(dbOwner)) {
                String conflict = codeConflict(PredefinedItemUtil.getPredefined(owner), "", normalizedCode, item);
                if (conflict != null) {
                    r.codeAvailable = false;
                    r.message = "code already exists in the tree: " + conflict;
                }
            }
        }
        if (!r.nameAvailable || !r.codeAvailable) {
            return r;
        }
        // Editability gate: adopted/support-protected fields refuse with the field named.
        // Blank code is treated as omitted, matching modifyInPlace.
        boolean hasCode = code != null && !code.isBlank();
        if (hasCode && !PredefinedItemUtil.canCodeEdit(item)) {
            r.message = "code is not editable on this item (adopted or support-protected)";
            return r;
        }
        if (description != null && !PredefinedItemUtil.canDescriptionEdit(item)) {
            r.message = "description is not editable on this item (adopted or support-protected)";
            return r;
        }
        if (Boolean.TRUE.equals(isFolder)
                && (!PredefinedItemUtil.isHierarchical(owner) || !PredefinedItemUtil.isHierarchyFoldersAndItems(dbOwner))) {
            r.message = "isFolder=true rejected: the " + r.ownerType + " hierarchy does not allow folders";
            return r;
        }
        if (Boolean.FALSE.equals(isFolder) && PredefinedItemUtil.isPredefinedItemFolder(item)
                && !PredefinedItemUtil.getPredefinedChildItems(item).isEmpty()) {
            r.message = "isFolder=false rejected: the folder still has children";
            return r;
        }
        int descriptionLength = PredefinedItemUtil.getDescriptionLength(dbOwner);
        if (description != null && descriptionLength > 0 && description.length() > descriptionLength) {
            r.message = "description exceeds the owner's description length " + descriptionLength;
            return r;
        }
        // CoCT value type: non-empty, contained in the owner type, editability-gated. Containment
        // runs before the gate so a bad type is reported as such (house availability-first pattern).
        TypeDescription type = null;
        if (typeSpec != null) {
            if (typeSpec.isBlank()) {
                r.message = "type cannot be cleared: pass a non-empty type";
                return r;
            }
            if (!(owner instanceof ChartOfCharacteristicTypes)) {
                r.message = "type is only supported for ChartOfCharacteristicTypes items";
                return r;
            }
            boolean targetFolder = isFolder != null ? isFolder : PredefinedItemUtil.isPredefinedItemFolder(item);
            if (targetFolder) {
                r.message = "type is not applicable to folders";
                return r;
            }
            try {
                type = new MetadataWriteGateway().typeDescriptionFor(tx, typeSpec, version, false);
            } catch (RuntimeException unresolvable) {
                r.message = "type does not resolve: " + GatewaySupport.describeCause(unresolvable);
                return r;
            }
            if (type == null) {
                r.message = "type is not parseable: \"" + typeSpec + "\"";
                return r;
            }
            String containment = typeContainmentError(type, ((ChartOfCharacteristicTypes) owner).getType());
            if (containment != null) {
                r.message = containment;
                return r;
            }
            if (!PredefinedItemUtil.canTypeDescriptionEdit(item)) {
                r.message = "type is not editable on this item (adopted or support-protected)";
                return r;
            }
        }
        if (Boolean.FALSE.equals(isFolder) && PredefinedItemUtil.isPredefinedItemFolder(item)
                && owner instanceof ChartOfCharacteristicTypes) {
            TypeDescription finalType = type != null ? type
                    : ((ChartOfCharacteristicTypesPredefinedItem) item).getType();
            if (finalType == null || McoreUtil.flatTypes(finalType).isEmpty()) {
                r.message = "converting a folder to an item requires a non-empty type";
                return r;
            }
        }
        r.ok = true;
        List<String> changes = new ArrayList<>();
        if (newName != null) {
            changes.add("name -> " + newName);
        }
        if (hasCode) {
            changes.add("code -> " + normalizedCode);
        }
        if (description != null) {
            changes.add("description");
        }
        if (isFolder != null) {
            changes.add("isFolder -> " + isFolder);
        }
        if (typeSpec != null) {
            changes.add("type -> " + GatewaySupport.renderType(type));
        }
        r.plan = "Modify predefined item " + r.itemPath + " of " + r.ownerFqn
                + (changes.isEmpty() ? " (nothing requested)" : ": " + String.join(", ", changes));
        r.properties.put("id", item.getId() == null ? null : item.getId().toString());
        r.properties.put("currentName", item.getName());
        r.properties.put("currentCode", codeOf(item));
        r.properties.put("newName", newName);
        r.properties.put("code", normalizedCode);
        r.properties.put("description", description);
        r.properties.put("isFolder", isFolder);
        r.properties.put("currentType", item instanceof ChartOfCharacteristicTypesPredefinedItem c
                ? GatewaySupport.renderType(c.getType()) : null);
        r.properties.put("type", GatewaySupport.renderType(type));
        return r;
    }

    /**
     * The apply-stage setter: requested fields only, in place. The {@code id} UUID is deliberately
     * untouched; codes go through {@code normalizeCode} + {@code mapStringToValue} exactly as on add.
     */
    static void modifyInPlace(EObject owner, PredefinedItem item, String newName, String code,
            String description, Boolean isFolder, TypeDescription type) {
        if (newName != null) {
            item.setName(newName);
        }
        if (description != null) {
            item.setDescription(description);
        }
        if (isFolder != null) {
            EStructuralFeature folderFeature = item.eClass().getEStructuralFeature("isFolder");
            if (folderFeature != null) {
                item.eSet(folderFeature, isFolder);
            }
        }
        if (code != null && !code.isBlank()) {
            BasicDbObject dbOwner = (BasicDbObject) owner;
            String normalized = PredefinedItemUtil.normalizeCode(PredefinedItemUtil.isFixedStringCode(dbOwner),
                    PredefinedItemUtil.isNumberCode(dbOwner), PredefinedItemUtil.getCodeLength(dbOwner), code);
            Object mapped = PredefinedItemUtil.mapStringToValue(normalized, dbOwner);
            item.eSet(PredefinedItemUtil.getPredefinedItemCodeFeature(item), mapped);
        }
        if (type != null) {
            EStructuralFeature typeFeature = item.eClass().getEStructuralFeature("type");
            if (typeFeature != null) {
                item.eSet(typeFeature, type);
            }
        }
    }

    /**
     * Prefer EDT's version-aware {@link IModelObjectFactory} (the {@code addMember} pattern);
     * fall back to the EMF package factory when the factory or the project context is absent -
     * which is always the case in the offline fixtures.
     */
    private static EObject createObject(EClass eClass, EObject owner) {
        IModelObjectFactory factory = modelObjectFactory();
        if (factory != null) {
            IV8ProjectManager projects = ServiceAccess.get(IV8ProjectManager.class);
            IV8Project v8Project = projects == null ? null : projects.getProject(owner);
            if (v8Project != null) {
                return factory.create(eClass, v8Project);
            }
        }
        return eClass.getEPackage().getEFactoryInstance().create(eClass);
    }

    /** The md bundle's Guice injector holds the model object factory; reflection-only, null offline. */
    private static IModelObjectFactory modelObjectFactory() {
        try {
            Bundle b = Platform.getBundle("com._1c.g5.v8.dt.md");
            if (b == null) {
                return null;
            }
            Class<?> pluginCls = b.loadClass("com._1c.g5.v8.dt.md.MdPlugin");
            Object plugin = pluginCls.getMethod("getDefault").invoke(null);
            if (plugin == null) {
                return null;
            }
            Injector inj = (Injector) pluginCls.getMethod("getInjector").invoke(plugin);
            return inj == null ? null : inj.getInstance(IModelObjectFactory.class);
        } catch (Exception e) {
            return null;
        }
    }

    /**
     * The dry-run message: the plan on success, the validation failure untouched otherwise.
     * Overwriting a failed plan's message would destroy the explanation the caller needs.
     */
    static String dryRunMessage(boolean ok, String plan, String message) {
        return ok ? plan + " – dry-run: nothing written" : message;
    }

    private static IBmModel model(String projectName) {
        if (projectName == null || projectName.isBlank()) {
            throw new IllegalArgumentException("projectName is required");
        }
        IProject project = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!project.exists() || !project.isOpen()) {
            throw new IllegalArgumentException("Project not found or closed: " + projectName);
        }
        IBmModelManager manager = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = manager == null ? null : manager.getModel(project);
        if (model == null) {
            throw new IllegalArgumentException("No BM model for project: " + projectName);
        }
        return model;
    }
}
