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
import java.util.Collection;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.emf.common.util.EMap;
import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EClassifier;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;

import com._1c.g5.v8.bm.core.IBmCrossReference;
import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.bm.integration.AbstractBmTask;
import com._1c.g5.v8.bm.integration.IBmModel;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import com._1c.g5.v8.dt.metadata.mdclass.AccumulationRegister;
import com._1c.g5.v8.dt.metadata.mdclass.AccumulationRegisterType;
import com._1c.g5.v8.dt.metadata.mdclass.AttributeUse;
import com._1c.g5.v8.dt.metadata.mdclass.BasicFeature;
import com._1c.g5.v8.dt.metadata.mdclass.Catalog;
import com._1c.g5.v8.dt.metadata.mdclass.ChartOfCharacteristicTypes;
import com._1c.g5.v8.dt.metadata.mdclass.CommonModule;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.Constant;
import com._1c.g5.v8.dt.metadata.mdclass.CommonAttribute;
import com._1c.g5.v8.dt.metadata.mdclass.CommonAttributeContentItem;
import com._1c.g5.v8.dt.metadata.mdclass.EventSubscription;
import com._1c.g5.v8.dt.metadata.mdclass.HierarchicalDbObjectAttribute;
import com._1c.g5.v8.dt.metadata.mdclass.HierarchicalDbObjectTabularSection;
import com._1c.g5.v8.dt.metadata.mdclass.HierarchyType;
import com._1c.g5.v8.dt.metadata.mdclass.ScheduledJob;
import com._1c.g5.v8.dt.mcore.TypeItem;
import com._1c.g5.v8.dt.mcore.util.McoreUtil;
import com._1c.g5.v8.dt.metadata.mdclass.ExchangePlan;
import com._1c.g5.v8.dt.metadata.mdclass.ExchangePlanContentItem;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassPackage;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.wiring.ServiceAccess;

import io.github.keyfire.edtbridge.core.FunctionalOptionInfo;

/**
 * Read-only metadata navigation over the live BM model: object details + child structure, inbound
 * references, and object listing (per project or across all). Split out of the original model gateway to
 * keep that file focused; behaviour is unchanged.
 */
public final class MetadataReadGateway {

    /** Core properties of a top-level metadata object. */
    public static final class MdDetails {
        public boolean found;
        public String fqn;
        public String type;
        public String name;
        public String uuid;
        public String comment;
        public String synonymRu;
        /** Child members grouped by feature (attributes, tabularSections, forms, ...). */
        public List<MdGroup> structure = new ArrayList<>();
        /** Structural (MdObject-typed) containment features that EXIST for this type but are empty –
         *  so a caller can tell "this object has no attributes" from "attributes not reported". */
        public List<String> emptyStructuralFeatures = new ArrayList<>();
        /** Type-specific scalar properties that are not child members – e.g. a common module's
         *  compilation flags, which decide where its methods may run at all. */
        public Map<String, String> properties = new LinkedHashMap<>();
        /** Metadata objects included in an exchange plan or common attribute. */
        public List<ContentItem> content = new ArrayList<>();
        /** Event-subscription source types, using the English platform type names. */
        public List<String> sourceTypes = new ArrayList<>();
        /** FunctionalOptions whose content includes this top-level object directly. */
        public List<FunctionalOptionInfo> functionalOptions = new ArrayList<>();
    }

    /** One entry of an exchange plan or common attribute content. */
    public static final class ContentItem {
        public String fqn;
        public String type;
        public String autoRecord;
        public String use;
        public String conditionalSeparation;
    }

    /** A group of child members sharing one containment feature (e.g. "attributes"). */
    public static final class MdGroup {
        public String feature;
        public List<MdChild> items = new ArrayList<>();
    }

    /** A single child metadata member (attribute / tabular section / form / ...). */
    public static final class MdChild {
        public String name;
        public String type;
        public String synonymRu;
        /** For attribute-like members: rendered value type (e.g. "Строка(150)"); null otherwise. */
        public String valueType;
        /** For hierarchical catalog/chart attributes and tabular sections: ForItem, ForFolder or ForFolderAndItem. */
        public String use;
        /** FunctionalOptions whose content includes this child member. */
        public List<FunctionalOptionInfo> functionalOptions = new ArrayList<>();
        /** Nested groups (e.g. a tabular section's own "attributes" group); empty when none. */
        public List<MdGroup> children = new ArrayList<>();
    }

    /**
     * Read a top object by FQN (e.g. "Catalog.Контрагенты") from the live BM model, inside a
     * read-only transaction. Returns found=false if the project or object is absent.
     */
    public MdDetails getMetadataDetails(String projectName, String fqn) {
        MdDetails d = new MdDetails();
        d.fqn = fqn;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            return d;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        if (mm == null) {
            return d;
        }
        IBmModel model = mm.getModel(p);
        if (model == null) {
            return d;
        }
        return model.executeReadonlyTask(new AbstractBmTask<MdDetails>("edt-bridge.metadataDetails") {
            @Override
            public MdDetails execute(IBmTransaction transaction, IProgressMonitor monitor) {
                MdDetails r = new MdDetails();
                r.fqn = fqn;
                IBmObject o = transaction.getTopObjectByFqn(fqn);
                if (o == null) {
                    return r;
                }
                r.found = true;
                r.type = o.eClass().getName();
                if (o instanceof MdObject) {
                    populateDetails(transaction, (MdObject) o, r);
                }
                return r;
            }
        });
    }

    static void populateDetails(IBmTransaction transaction, MdObject md, MdDetails r) {
        r.found = true;
        r.type = md.eClass().getName();
        r.name = md.getName();
        r.uuid = String.valueOf(md.getUuid());
        r.comment = md.getComment();
        EMap<String, String> syn = md.getSynonym();
        if (syn != null) {
            r.synonymRu = syn.get("ru");
        }
        MetadataFunctionalOptions.Lookup foLookup = MetadataFunctionalOptions.forTransaction(transaction, md);
        r.functionalOptions = foLookup.optionsFor(md);
        r.structure = childrenOf(md, 2, foLookup, supportsFolders(md));
        r.emptyStructuralFeatures = emptyStructuralFeatures(md, r.structure);
        fillTypeSpecifics(md, r);
    }

    private static boolean supportsFolders(EObject object) {
        if (object instanceof Catalog catalog) {
            return catalog.isHierarchical() && catalog.getHierarchyType() != HierarchyType.HIERARCHY_OF_ITEMS;
        }
        if (object instanceof ChartOfCharacteristicTypes chart) {
            return chart.isHierarchical();
        }
        return false;
    }

    /**
     * Properties that are neither core nor child members, but are the first thing asked about a type.
     *
     * <p>A common module's compilation flags decide where its methods may run and whether an extension
     * can intercept them at all; an exchange plan's content answers "is this object replicated between
     * nodes?". Both used to be invisible here, which sent callers to grep the {@code .mdo} on disk.
     */
    private static void fillTypeSpecifics(MdObject md, MdDetails r) {
        MetadataObjectProperties.current(md).forEach((key, value) -> r.properties.put(key, String.valueOf(value)));
        if (md instanceof Configuration conf
                && (conf.getExtension() != null || conf.getConfigurationExtensionPurpose() != null)) {
            r.properties.putAll(ExtensionProjectSettings.details(conf));
        }
        if (md instanceof Constant constant) {
            r.properties.put("valueType", GatewaySupport.renderType(constant.getType()));
        }
        if (md instanceof Catalog catalog) {
            r.properties.put("hierarchical", String.valueOf(catalog.isHierarchical()));
            if (catalog.isHierarchical() && catalog.getHierarchyType() != null) {
                r.properties.put("hierarchyType", catalog.getHierarchyType().getLiteral());
            }
        }
        if (md instanceof ChartOfCharacteristicTypes chart) {
            r.properties.put("hierarchical", String.valueOf(chart.isHierarchical()));
        }
        if (md instanceof AccumulationRegister register) {
            AccumulationRegisterType regType = register.getRegisterType();
            r.properties.put("registerType",
                    regType == AccumulationRegisterType.TURNOVERS ? "Turnovers" : "Balance");
        }
        if (md instanceof BasicFeature) {
            MetadataFields.readOptions(md).forEach((key, value) -> r.properties.put(key, String.valueOf(value)));
        }
        if (md instanceof CommonModule) {
            CommonModule cm = (CommonModule) md;
            r.properties.put("global", String.valueOf(cm.isGlobal()));
            r.properties.put("server", String.valueOf(cm.isServer()));
            r.properties.put("serverCall", String.valueOf(cm.isServerCall()));
            r.properties.put("clientManagedApplication", String.valueOf(cm.isClientManagedApplication()));
            r.properties.put("clientOrdinaryApplication", String.valueOf(cm.isClientOrdinaryApplication()));
            r.properties.put("externalConnection", String.valueOf(cm.isExternalConnection()));
            r.properties.put("privileged", String.valueOf(cm.isPrivileged()));
            r.properties.put("returnValuesReuse", String.valueOf(cm.getReturnValuesReuse()));
        }
        if (md instanceof CommonAttribute) {
            CommonAttribute attribute = (CommonAttribute) md;
            r.properties.put("valueType", GatewaySupport.renderType(attribute.getType()));
            r.properties.put("autoUse", String.valueOf(attribute.getAutoUse()));
            r.properties.put("dataSeparation", String.valueOf(attribute.getDataSeparation()));
            r.properties.put("separatedDataUse", String.valueOf(attribute.getSeparatedDataUse()));
            r.properties.put("dataSeparationValue", metadataFqn(attribute.getDataSeparationValue()));
            r.properties.put("dataSeparationUse", metadataFqn(attribute.getDataSeparationUse()));
            r.properties.put("conditionalSeparation", metadataFqn(attribute.getConditionalSeparation()));
            r.properties.put("usersSeparation", String.valueOf(attribute.getUsersSeparation()));
            r.properties.put("authenticationSeparation", String.valueOf(attribute.getAuthenticationSeparation()));
            r.properties.put("configurationExtensionsSeparation",
                    String.valueOf(attribute.getConfigurationExtensionsSeparation()));
            for (CommonAttributeContentItem item : attribute.getContent()) {
                ContentItem entry = new ContentItem();
                entry.use = String.valueOf(item.getUse());
                entry.conditionalSeparation = metadataFqn(item.getConditionalSeparation());
                MdObject target = item.getMetadata();
                if (target != null) {
                    entry.fqn = metadataFqn(target);
                    entry.type = target.eClass().getName();
                }
                r.content.add(entry);
            }
        }
        if (md instanceof ScheduledJob job) {
            r.properties.put("use", String.valueOf(job.isUse()));
            r.properties.put("methodName", job.getMethodName() == null ? "" : job.getMethodName());
            r.properties.put("predefined", String.valueOf(job.isPredefined()));
            r.properties.put("key", job.getKey() == null ? "" : job.getKey());
            r.properties.put("restartCountOnFailure", String.valueOf(job.getRestartCountOnFailure()));
            r.properties.put("restartIntervalOnFailure", String.valueOf(job.getRestartIntervalOnFailure()));
        }
        if (md instanceof EventSubscription) {
            EventSubscription subscription = (EventSubscription) md;
            r.properties.put("event", subscription.getEvent());
            r.properties.put("handler", subscription.getHandler());
            if (subscription.getSource() != null) {
                for (TypeItem source : subscription.getSource().getTypes()) {
                    r.sourceTypes.add(McoreUtil.getTypeName(source));
                }
            }
        }
        if (md instanceof ExchangePlan) {
            for (ExchangePlanContentItem item : ((ExchangePlan) md).getContent()) {
                ContentItem ci = new ContentItem();
                try {
                    MdObject target = item.getMdObject();
                    if (target != null) {
                        ci.type = target.eClass().getName();
                        ci.fqn = (target instanceof IBmObject) ? ((IBmObject) target).bmGetFqn()
                                : target.getName();
                    }
                    ci.autoRecord = String.valueOf(item.getAutoRecord());
                } catch (RuntimeException ignored) {
                    // an unresolved content reference is worth listing as such, not worth failing over
                }
                r.content.add(ci);
            }
        }
    }

    private static String metadataFqn(MdObject object) {
        if (object == null) {
            return null;
        }
        if (object instanceof IBmObject && ((IBmObject) object).bmGetEngine() != null) {
            String fqn = ((IBmObject) object).bmGetFqn();
            if (fqn != null && !fqn.isBlank()) {
                return fqn;
            }
        }
        return object.eClass().getName() + "." + object.getName();
    }

    /**
     * Names of MdObject-typed containment features that EXIST on {@code obj}'s type but contributed no
     * group in {@code present} (i.e. are empty) – lets the caller distinguish "none" from "not reported".
     */
    private static List<String> emptyStructuralFeatures(EObject obj, List<MdGroup> present) {
        List<String> empty = new ArrayList<>();
        java.util.Set<String> has = new java.util.HashSet<>();
        for (MdGroup g : present) {
            has.add(g.feature);
        }
        EClass mdObjectClass = MdClassPackage.Literals.MD_OBJECT;
        for (EReference ref : obj.eClass().getEAllContainments()) {
            if (ref.isDerived() || ref.isTransient()) {
                continue;
            }
            EClass rt = ref.getEReferenceType();
            if (rt == null || !mdObjectClass.isSuperTypeOf(rt)) {
                continue;   // only structural (metadata-member) features
            }
            if (!has.contains(ref.getName())) {
                empty.add(ref.getName());
            }
        }
        return empty;
    }

    static List<MdGroup> childrenOf(EObject obj, int maxDepth) {
        return childrenOf(obj, maxDepth, MetadataFunctionalOptions.Lookup.EMPTY, supportsFolders(obj));
    }

    static List<MdGroup> childrenOf(EObject obj, int maxDepth, MetadataFunctionalOptions.Lookup foLookup) {
        return childrenOf(obj, maxDepth, foLookup, supportsFolders(obj));
    }

    static List<MdGroup> childrenOf(EObject obj, int maxDepth, MetadataFunctionalOptions.Lookup foLookup,
            boolean ownerHasFolders) {
        List<MdGroup> groups = new ArrayList<>();
        if (obj == null || maxDepth <= 0) {
            return groups;
        }
        for (EReference ref : obj.eClass().getEAllContainments()) {
            if (ref.isDerived() || ref.isTransient()) {
                continue;
            }
            Object val;
            try {
                val = obj.eGet(ref);
            } catch (RuntimeException e) {
                continue;
            }
            MdGroup group = new MdGroup();
            group.feature = ref.getName();
            if (val instanceof List) {
                for (Object x : (List<?>) val) {
                    addChild(group, x, maxDepth, foLookup, ownerHasFolders);
                }
            } else {
                addChild(group, val, maxDepth, foLookup, ownerHasFolders);
            }
            if (!group.items.isEmpty()) {
                groups.add(group);
            }
        }
        return groups;
    }

    private static void addChild(MdGroup group, Object value, int maxDepth,
            MetadataFunctionalOptions.Lookup foLookup, boolean ownerHasFolders) {
        if (!(value instanceof MdObject)) {
            return;
        }
        MdObject md = (MdObject) value;
        MdChild c = new MdChild();
        c.name = md.getName();
        c.type = md.eClass().getName();
        EMap<String, String> syn = md.getSynonym();
        if (syn != null) {
            c.synonymRu = syn.get("ru");
        }
        if (md instanceof BasicFeature) {
            c.valueType = GatewaySupport.renderType(((BasicFeature) md).getType());
        }
        AttributeUse attrUse = null;
        if (md instanceof HierarchicalDbObjectAttribute attr) {
            attrUse = attr.getUse();
        } else if (md instanceof HierarchicalDbObjectTabularSection ts) {
            attrUse = ts.getUse();
        }
        if (attrUse != null && (ownerHasFolders || attrUse != AttributeUse.FOR_ITEM)) {
            c.use = attrUse.getLiteral();
        }
        c.functionalOptions = foLookup.optionsFor(md);
        c.children = childrenOf(md, maxDepth - 1, foLookup, false);
        group.items.add(c);
    }

    /** One inbound reference to a target object. */
    public static final class Ref {
        public String sourceFqn;
        public String sourceType;
        public String feature;
        public String sourceUri;
    }

    /** Result of {@link #getReferences}. */
    public static final class RefResult {
        public boolean found;
        public String fqn;
        public int total;
        public boolean truncated;
        public List<Ref> refs = new ArrayList<>();
    }

    /**
     * Inbound references to a top object by FQN (who references it: metadata + BSL) via the
     * BM cross-reference index. Capped at {@code limit} (<= 0 means no cap).
     */
    public RefResult getReferences(String projectName, String fqn, int limit) {
        RefResult res = new RefResult();
        res.fqn = fqn;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            return res;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        if (mm == null) {
            return res;
        }
        IBmModel model = mm.getModel(p);
        if (model == null) {
            return res;
        }
        final int cap = limit > 0 ? limit : Integer.MAX_VALUE;
        return model.executeReadonlyTask(new AbstractBmTask<RefResult>("edt-bridge.findReferences") {
            @Override
            public RefResult execute(IBmTransaction transaction, IProgressMonitor monitor) {
                RefResult r = new RefResult();
                r.fqn = fqn;
                IBmObject target = transaction.getTopObjectByFqn(fqn);
                if (target == null) {
                    return r;
                }
                r.found = true;
                Collection<IBmCrossReference> refs = transaction.getReferences(target.bmGetUri());
                r.total = refs.size();
                int n = 0;
                for (IBmCrossReference xr : refs) {
                    if (n >= cap) {
                        r.truncated = true;
                        break;
                    }
                    IBmObject src = xr.getObject();
                    if (src == null) {
                        continue;
                    }
                    IBmObject top = src.bmGetTopObject();
                    Ref e = new Ref();
                    e.sourceFqn = (top != null) ? top.bmGetFqn() : src.bmGetFqn();
                    e.sourceType = (top != null) ? top.eClass().getName() : src.eClass().getName();
                    e.feature = (xr.getFeature() != null) ? xr.getFeature().getName() : null;
                    e.sourceUri = src.bmGetUriAsString();
                    r.refs.add(e);
                    n++;
                }
                return r;
            }
        });
    }

    /** One listed metadata object. */
    public static final class MdItem {
        public String fqn;
        public String name;
        public String type;
        public String synonymRu;
        public String project;   // which project it was found in (set by the all-projects search)
    }

    /** Result of {@link #listMetadata}. */
    public static final class MdListResult {
        public boolean found;
        public String type;
        public boolean truncated;
        public String error;
        public List<MdItem> items = new ArrayList<>();
    }

    /**
     * List top objects, optionally by type (EClass name, e.g. "Catalog") and a case-insensitive
     * name substring, capped at {@code limit} (<= 0 means no cap). type null/blank/"all" = every
     * top object.
     */
    public MdListResult listMetadata(String projectName, String type, String nameFilter, int limit) {
        MdListResult res = new MdListResult();
        res.type = type;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            return res;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        if (mm == null) {
            return res;
        }
        IBmModel model = mm.getModel(p);
        if (model == null) {
            return res;
        }
        final EClass eclass;
        if (type == null || type.isBlank() || "all".equalsIgnoreCase(type)) {
            eclass = null;
        } else {
            EClassifier c = MdClassPackage.eINSTANCE.getEClassifier(type);
            if (!(c instanceof EClass)) {
                res.error = "unknown type: " + type;
                return res;
            }
            eclass = (EClass) c;
        }
        final String nf = (nameFilter == null || nameFilter.isBlank()) ? null : nameFilter.toLowerCase();
        final int cap = limit > 0 ? limit : Integer.MAX_VALUE;
        return model.executeReadonlyTask(new AbstractBmTask<MdListResult>("edt-bridge.listMetadata") {
            @Override
            public MdListResult execute(IBmTransaction transaction, IProgressMonitor monitor) {
                MdListResult r = new MdListResult();
                r.type = type;
                r.found = true;
                Iterator<IBmObject> it = (eclass == null)
                        ? transaction.getTopObjectIterator()
                        : transaction.getTopObjectIterator(eclass);
                int n = 0;
                while (it.hasNext()) {
                    IBmObject o = it.next();
                    String name = (o instanceof MdObject) ? ((MdObject) o).getName() : null;
                    if (nf != null && (name == null || !name.toLowerCase().contains(nf))) {
                        continue;
                    }
                    if (n >= cap) {
                        r.truncated = true;
                        break;
                    }
                    MdItem e = new MdItem();
                    e.fqn = o.bmGetFqn();
                    e.type = o.eClass().getName();
                    if (o instanceof MdObject) {
                        MdObject md = (MdObject) o;
                        e.name = md.getName();
                        EMap<String, String> syn = md.getSynonym();
                        if (syn != null) {
                            e.synonymRu = syn.get("ru");
                        }
                    }
                    r.items.add(e);
                    n++;
                }
                return r;
            }
        });
    }

    /**
     * Like {@link #listMetadata} but across ALL open projects: when the caller does not know which
     * project holds the object. Each item is tagged with its {@code project}.
     */
    public MdListResult listMetadataAll(String type, String nameFilter, int limit) {
        MdListResult agg = new MdListResult();
        agg.type = type;
        agg.found = true;
        int cap = limit > 0 ? limit : Integer.MAX_VALUE;
        for (IProject p : ResourcesPlugin.getWorkspace().getRoot().getProjects()) {
            if (!p.isOpen()) {
                continue;
            }
            int remaining = cap - agg.items.size();
            if (remaining <= 0) {
                agg.truncated = true;
                break;
            }
            MdListResult r = listMetadata(p.getName(), type, nameFilter, remaining);
            if (r.error != null) {
                agg.error = r.error;   // e.g. unknown type – same for every project
                break;
            }
            for (MdItem it : r.items) {
                it.project = p.getName();
                agg.items.add(it);
            }
            if (r.truncated) {
                agg.truncated = true;
                break;
            }
        }
        return agg;
    }
}
