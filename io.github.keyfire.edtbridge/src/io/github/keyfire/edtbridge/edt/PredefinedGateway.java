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

import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.emf.ecore.EObject;

import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.bm.integration.AbstractBmTask;
import com._1c.g5.v8.bm.integration.IBmModel;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import com._1c.g5.v8.dt.md.PredefinedItemUtil;
import com._1c.g5.v8.dt.mcore.NumberValue;
import com._1c.g5.v8.dt.mcore.StringValue;
import com._1c.g5.v8.dt.metadata.mdclass.Predefined;
import com._1c.g5.v8.dt.metadata.mdclass.PredefinedItem;
import com._1c.g5.wiring.ServiceAccess;

/**
 * Predefined items of a metadata object (Catalog, ChartOfCharacteristicTypes, ChartOfAccounts,
 * ChartOfCalculationTypes). EDT unifies the four owner types behind {@link PredefinedItemUtil};
 * this gateway reads their item tree and, in later steps, adds and modifies items through the
 * house plan/apply pattern. All EDT/EMF access stays inside this package.
 */
public final class PredefinedGateway {

    /** One rendered item or folder; {@code path} is the slash-joined names from the owner root. */
    public static final class ItemNode {
        public String path, name, id, code, description;
        public boolean isFolder;
        public List<ItemNode> children = new ArrayList<>();
    }

    /** Result of {@link #getPredefined}; {@code total} counts ALL nodes, {@code items} is capped. */
    public static final class PredefinedResult {
        public boolean ok, truncated;
        public int total;
        public String ownerFqn, ownerType, message;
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
