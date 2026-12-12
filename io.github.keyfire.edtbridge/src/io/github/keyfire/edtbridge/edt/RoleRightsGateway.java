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
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;
import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.bm.integration.AbstractBmTask;
import com._1c.g5.v8.bm.integration.IBmModel;
import com._1c.g5.v8.dt.core.model.IModelObjectCollectionRuntimeOrderSorter;
import com._1c.g5.v8.dt.core.naming.ITopObjectFqnGenerator;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import com._1c.g5.v8.dt.core.platform.IExtensionProject;
import com._1c.g5.v8.dt.core.platform.IV8Project;
import com._1c.g5.v8.dt.core.platform.IV8ProjectManager;
import com._1c.g5.v8.dt.mcore.DerivedField;
import com._1c.g5.v8.dt.mcore.Field;
import com._1c.g5.v8.dt.mcore.FieldSource;
import com._1c.g5.v8.dt.metadata.dbview.DbViewFieldDef;
import com._1c.g5.v8.dt.metadata.dbview.DbViewFieldTableDef;
import com._1c.g5.v8.dt.metadata.dbview.util.DbViewUtil;
import com._1c.g5.v8.dt.metadata.mdclass.BasicCommand;
import com._1c.g5.v8.dt.metadata.mdclass.BasicTabularSection;
import com._1c.g5.v8.dt.metadata.mdclass.HTTPService;
import com._1c.g5.v8.dt.metadata.mdclass.IntegrationServiceChannel;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassPackage;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.v8.dt.metadata.mdclass.Method;
import com._1c.g5.v8.dt.metadata.mdclass.Operation;
import com._1c.g5.v8.dt.metadata.mdclass.Recalculation;
import com._1c.g5.v8.dt.metadata.mdclass.Role;
import com._1c.g5.v8.dt.metadata.mdclass.TabularSectionAttribute;
import com._1c.g5.v8.dt.metadata.mdclass.URLTemplate;
import com._1c.g5.v8.dt.metadata.mdclass.WebService;
import com._1c.g5.v8.dt.rights.IRightInfosService;
import com._1c.g5.v8.dt.rights.RightsPlugin;
import com._1c.g5.v8.dt.rights.model.ObjectRight;
import com._1c.g5.v8.dt.rights.model.ObjectRights;
import com._1c.g5.v8.dt.rights.model.RestrictionTemplate;
import com._1c.g5.v8.dt.rights.model.Right;
import com._1c.g5.v8.dt.rights.model.RightValue;
import com._1c.g5.v8.dt.rights.model.RightsFactory;
import com._1c.g5.v8.dt.rights.model.Rls;
import com._1c.g5.v8.dt.rights.model.RoleDescription;
import com._1c.g5.v8.dt.rights.model.util.RightsModelUtil;
import com._1c.g5.wiring.ServiceAccess;
import io.github.keyfire.edtbridge.core.NewObjects;
import io.github.keyfire.edtbridge.core.RoleRightsEdit;

/**
 * The rights of one role through the live EDT model: read object rights, role-level flags,
 * data access restrictions (RLS) and restriction templates, and change them with a dry-run first.
 *
 * <p>In an extension the role and the object have to belong to the extension, its own or
 * adopted; a right there is either set by the extension or not set, and then the base role
 * decides. EDT keeps that third state as {@link RightValue#PROVIDED}, reported as {@code null}.
 */
public final class RoleRightsGateway {
    private static final Set<String> CHILD_KIND_SEGMENTS = Set.of(
            "attribute", "standardattribute", "tabularsection", "dimension", "resource",
            "command", "column", "accountingflag", "extdimensionaccountingflag",
            "addressingattribute", "recalculation", "urltemplate", "method", "operation",
            "integrationservicechannel", "table", "cube", "dimensiontable", "field", "function");

    /** One data access restriction entry with condition text and optional field list. */
    public static final class RlsEntry {
        public String condition;
        public List<String> fields;

        static RlsEntry of(RoleRightsEdit.RlsRule rule) {
            RlsEntry entry = new RlsEntry();
            entry.condition = rule.condition();
            if (!rule.fields().isEmpty()) entry.fields = new ArrayList<>(rule.fields());
            return entry;
        }
    }

    /** One role-level RLS restriction template. */
    public static final class TemplateEntry {
        public String name;
        public String condition;
    }

    /** One right of the object in the role. */
    public static final class RightState {
        public String name;
        public String nameRu;
        /** true or false; null when the role leaves the right to the base configuration. */
        public Boolean value;
        /** Whether the role states the value itself rather than taking the default. */
        public boolean explicit;
        public boolean restricted;
        public List<String> conditions;
        public List<RlsEntry> restrictions;
    }

    /** A top object the role has rights on, with the number of its own and its child entries. */
    public static final class ObjectEntry {
        public String object;
        public int rights;
        public int childObjects;
    }

    public static final class Result {
        public boolean ok;
        public boolean applied;
        public boolean serialized;
        public String project;
        public String role;
        public String object;
        public Boolean adoptedRole;
        public String plan;
        public String message;
        public String warning;
        public Map<String, Boolean> flags;
        public List<TemplateEntry> restrictionTemplates;
        public List<RightState> rights;
        public List<ObjectEntry> objects;
        public List<Change> changes;
        public List<FlagChange> flagChanges;
        public List<RlsChange> restrictionChanges;
        public List<TemplateChange> templateChanges;
    }

    /** One planned right change; before is null when the base configuration decides. */
    public static final class Change {
        public String right;
        public Boolean before;
        public boolean after;

        static List<Change> of(List<RoleRightsEdit.Change> plan) {
            List<Change> changes = new ArrayList<>();
            for (RoleRightsEdit.Change planned : plan) {
                Change change = new Change();
                change.right = planned.right();
                change.before = planned.before();
                change.after = planned.after();
                changes.add(change);
            }
            return changes;
        }
    }

    /** One planned role-level flag change. */
    public static final class FlagChange {
        public String flag;
        public Boolean before;
        public boolean after;

        static List<FlagChange> of(List<RoleRightsEdit.FlagChange> plan) {
            List<FlagChange> changes = new ArrayList<>();
            for (RoleRightsEdit.FlagChange planned : plan) {
                FlagChange change = new FlagChange();
                change.flag = planned.flag();
                change.before = planned.before();
                change.after = planned.after();
                changes.add(change);
            }
            return changes;
        }
    }

    /** One planned RLS change on a right. */
    public static final class RlsChange {
        public String right;
        public List<RlsEntry> before;
        public List<RlsEntry> after;

        static List<RlsChange> of(List<RoleRightsEdit.RlsChange> plan) {
            List<RlsChange> changes = new ArrayList<>();
            for (RoleRightsEdit.RlsChange planned : plan) {
                RlsChange change = new RlsChange();
                change.right = planned.right();
                change.before = planned.before().stream().map(RlsEntry::of).toList();
                change.after = planned.after().stream().map(RlsEntry::of).toList();
                changes.add(change);
            }
            return changes;
        }
    }

    /** One planned restriction template change. */
    public static final class TemplateChange {
        public String name;
        public String before;
        public String after;

        static List<TemplateChange> of(List<RoleRightsEdit.TemplateChange> plan) {
            List<TemplateChange> changes = new ArrayList<>();
            for (RoleRightsEdit.TemplateChange planned : plan) {
                TemplateChange change = new TemplateChange();
                change.name = planned.name();
                change.before = planned.before();
                change.after = planned.after();
                changes.add(change);
            }
            return changes;
        }
    }

    /** A resolved RLS rule ready to attach to the EMF model. */
    static final class ResolvedRls {
        final String condition;
        final List<DbViewFieldDef> fields;

        ResolvedRls(String condition, List<DbViewFieldDef> fields) {
            this.condition = condition;
            this.fields = fields == null ? List.of() : List.copyOf(fields);
        }
    }

    /** A role or an object that is not in the project; the caller adds where it may be instead. */
    static final class Missing extends IllegalArgumentException {
        private static final long serialVersionUID = 1L;
        final String fqn;

        Missing(String message, String fqn) {
            super(message);
            this.fqn = fqn;
        }
    }

    public Result read(String projectName, String roleFqn, String objectFqn) {
        Result result = new Result();
        result.project = projectName;
        result.role = roleFqn;
        result.object = blank(objectFqn) ? null : objectFqn;
        try {
            IBmModel model = model(projectName);
            IRightInfosService infos = rightInfos();
            model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.roleRights.read") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Role role = role(tx, roleFqn);
                    RoleDescription rights = description(role);
                    result.adoptedRole = adopted(role);
                    result.flags = flags(rights);
                    List<TemplateEntry> templates = templates(rights);
                    if (result.object == null) {
                        result.objects = objects(rights);
                        result.restrictionTemplates = templates;
                        return null;
                    }
                    if (!templates.isEmpty()) result.restrictionTemplates = templates;
                    EObject object = object(tx, objectFqn);
                    result.object = fqn(object);
                    result.rights = states(role, rights, object, allowed(infos, object));
                    return null;
                }
            });
            result.ok = true;
            result.message = result.object == null
                    ? result.objects.size() + " object(s) with rights in " + roleFqn
                    : result.rights.size() + " right(s) of " + result.object + " in " + roleFqn;
        } catch (RuntimeException failure) {
            result.ok = false;
            result.message = describe(projectName, failure);
        }
        return result;
    }

    public Result modify(String projectName, String roleFqn, String objectFqn, Map<String, ?> rights,
            boolean apply) {
        return modify(projectName, roleFqn, objectFqn, rights, null, null, null, null, apply);
    }

    public Result modify(String projectName, String roleFqn, String objectFqn,
            Map<String, ?> rights,
            Map<String, ?> flags,
            Map<String, List<RoleRightsEdit.RlsRule>> restrictions,
            Collection<String> clearRestrictions,
            Map<String, ?> restrictionTemplates,
            boolean apply) {
        Result result = new Result();
        result.project = projectName;
        result.role = roleFqn;
        result.object = blank(objectFqn) ? null : objectFqn;
        try {
            boolean hasObjectEdits = rights != null || restrictions != null || clearRestrictions != null;
            boolean hasRoleEdits = flags != null || restrictionTemplates != null;
            if (!hasObjectEdits && !hasRoleEdits) {
                throw new IllegalArgumentException(
                        "at least one of rights, restrictions, clearRestrictions, flags, or restrictionTemplates is required");
            }
            if (hasObjectEdits && blank(objectFqn)) {
                throw new IllegalArgumentException(
                        "object is required when changing rights or restrictions, such as Catalog.Products or Configuration");
            }
            if (!hasObjectEdits && !blank(objectFqn)) {
                throw new IllegalArgumentException(
                        "object requires at least one of rights, restrictions, or clearRestrictions");
            }

            Map<String, Boolean> requestedRights = RoleRightsEdit.requestedOptional(rights);
            Map<String, Boolean> requestedFlags = RoleRightsEdit.requestedFlags(flags);
            Map<String, String> requestedTemplates = RoleRightsEdit.requestedTemplates(restrictionTemplates);

            IBmModel model = model(projectName);
            IRightInfosService infos = hasObjectEdits ? rightInfos() : null;
            model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.roleRights.inspect") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Role role = role(tx, roleFqn);
                    RoleDescription desc = description(role);
                    result.adoptedRole = adopted(role);
                    if (flags != null) {
                        result.flagChanges = FlagChange.of(RoleRightsEdit.planFlags(requestedFlags, flags(desc)));
                    }
                    if (restrictionTemplates != null) {
                        result.templateChanges = TemplateChange.of(
                                RoleRightsEdit.planTemplates(requestedTemplates, templateMap(desc)));
                    }
                    if (hasObjectEdits) {
                        EObject object = object(tx, objectFqn);
                        result.object = fqn(object);
                        List<Right> allowed = allowed(infos, object);
                        ObjectPlan plan = planObjectEdits(role, object, allowed, requestedRights,
                                restrictions, clearRestrictions, result.object, roleFqn);
                        if (rights != null) result.changes = plan.changes;
                        if (restrictions != null || clearRestrictions != null) {
                            result.restrictionChanges = plan.restrictionChanges;
                        }
                    }
                    return null;
                }
            });
            result.ok = true;
            result.plan = describePlan(result);
            if (!apply || !hasAnyChange(result)) {
                result.message = !hasAnyChange(result)
                        ? "The role already has the requested values"
                        : "dry-run: nothing written";
                return result;
            }
            String target = result.object;
            List<String> exported = new ArrayList<>(List.of(roleFqn));
            model.execute(new AbstractBmTask<Object>("edt-bridge.roleRights.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Role role = role(tx, roleFqn);
                    RoleDescription currentDesc = description(role);
                    List<RoleRightsEdit.FlagChange> flagPlan = flags == null ? List.of()
                            : RoleRightsEdit.planFlags(requestedFlags, flags(currentDesc));
                    List<RoleRightsEdit.TemplateChange> templatePlan = restrictionTemplates == null ? List.of()
                            : RoleRightsEdit.planTemplates(requestedTemplates, templateMap(currentDesc));
                    EObject object = null;
                    List<Right> allowed = List.of();
                    ObjectPlan objectPlan = null;
                    if (hasObjectEdits) {
                        object = object(tx, target);
                        allowed = allowed(infos, object);
                        objectPlan = planObjectEdits(role, object, allowed, requestedRights,
                                restrictions, clearRestrictions, target, roleFqn);
                    }
                    if (flags != null) result.flagChanges = FlagChange.of(flagPlan);
                    if (restrictionTemplates != null) result.templateChanges = TemplateChange.of(templatePlan);
                    if (objectPlan != null) {
                        if (rights != null) result.changes = objectPlan.changes;
                        if (restrictions != null || clearRestrictions != null) {
                            result.restrictionChanges = objectPlan.restrictionChanges;
                        }
                    }
                    if (!hasAnyChange(result)) return null;

                    RoleDescription description = writableDescription(tx, role);
                    if (!flagPlan.isEmpty()) applyFlags(description, flagPlan);
                    if (!templatePlan.isEmpty()) applyTemplates(description, templatePlan);
                    if (objectPlan != null && (!objectPlan.changes.isEmpty() || !objectPlan.restrictionChanges.isEmpty()
                            || (!flagPlan.isEmpty() && !objectPlan.resolvedRights.isEmpty()))) {
                        Map<String, Right> byName = new LinkedHashMap<>();
                        for (Right right : allowed) byName.put(right.getName(), right);
                        Map<Right, Boolean> values = new LinkedHashMap<>();
                        if (!flagPlan.isEmpty()) {
                            for (Map.Entry<String, Boolean> entry : objectPlan.resolvedRights.entrySet()) {
                                values.put(byName.get(entry.getKey()), entry.getValue());
                            }
                        } else {
                            for (Change change : objectPlan.changes) values.put(byName.get(change.right), change.after);
                        }
                        Map<Right, List<ResolvedRls>> rlsValues = new LinkedHashMap<>();
                        for (Map.Entry<String, List<ResolvedRls>> entry : objectPlan.resolvedRls.entrySet()) {
                            rlsValues.put(byName.get(entry.getKey()), entry.getValue());
                        }
                        Set<Right> addressedRls = new LinkedHashSet<>();
                        for (String name : objectPlan.addressedRlsRights) addressedRls.add(byName.get(name));
                        applyObjectEdits(role, description, object, target, values, rlsValues, addressedRls, roleFqn, sorter());
                    }
                    // The rights are a top object of their own (Rights.rights): exporting the role
                    // rewrites the role file and leaves the rights file as it was.
                    if (description instanceof IBmObject bm && bm.bmIsTop() && bm.bmGetFqn() != null) {
                        exported.add(bm.bmGetFqn());
                    }
                    return null;
                }
            });
            result.plan = describePlan(result);
            if (!hasAnyChange(result)) {
                result.message = "The role already has the requested values";
                return result;
            }
            result.applied = true;
            export(model, exported, result);
            result.message = "Updated " + describeChangesSummary(result) + " in " + roleFqn;
        } catch (RuntimeException failure) {
            result.ok = false;
            if (!result.applied) {
                result.changes = null;
                result.flagChanges = null;
                result.restrictionChanges = null;
                result.templateChanges = null;
            }
            result.message = (result.applied ? "The model changed, but export failed: " : "Nothing written: ")
                    + describe(projectName, failure);
        }
        return result;
    }

    static final class ObjectPlan {
        final List<Change> changes;
        final List<RlsChange> restrictionChanges;
        final Map<String, Boolean> resolvedRights;
        final Map<String, List<ResolvedRls>> resolvedRls;
        final Set<String> addressedRlsRights;

        ObjectPlan(List<Change> changes, List<RlsChange> restrictionChanges,
                Map<String, Boolean> resolvedRights,
                Map<String, List<ResolvedRls>> resolvedRls,
                Set<String> addressedRlsRights) {
            this.changes = changes;
            this.restrictionChanges = restrictionChanges;
            this.resolvedRights = resolvedRights;
            this.resolvedRls = resolvedRls;
            this.addressedRlsRights = addressedRlsRights;
        }
    }

    static ObjectPlan planObjectEdits(Role role, EObject object, List<Right> allowed,
            Map<String, Boolean> requestedRights,
            Map<String, List<RoleRightsEdit.RlsRule>> requestedRestrictions,
            Collection<String> clearRestrictions,
            String objectFqn, String roleFqn) {
        List<RoleRightsEdit.RightName> allowedNames = names(allowed);
        Map<String, Boolean> resolvedRights = requestedRights == null || requestedRights.isEmpty()
                ? Map.of() : RoleRightsEdit.resolve(requestedRights, allowedNames, objectFqn);

        List<DbViewFieldDef> availableFieldDefs = (requestedRestrictions != null) ? rlsFields(object) : List.of();
        Map<String, DbViewFieldDef> fieldsByCanonical = new LinkedHashMap<>();
        List<RoleRightsEdit.FieldName> fieldNames = new ArrayList<>();
        for (DbViewFieldDef field : availableFieldDefs) {
            String canonical = rlsFieldName(field);
            if (canonical != null && !fieldsByCanonical.containsKey(canonical)) {
                fieldsByCanonical.put(canonical, field);
                fieldNames.add(new RoleRightsEdit.FieldName(canonical, rlsFieldNameRu(field)));
            }
        }
        Map<String, List<RoleRightsEdit.RlsRule>> resolvedRestrictions = (requestedRestrictions != null || clearRestrictions != null)
                ? RoleRightsEdit.resolveRestrictions(requestedRestrictions, clearRestrictions, allowedNames, fieldNames, objectFqn)
                : Map.of();

        Map<String, Boolean> currentValues = new LinkedHashMap<>();
        Map<String, List<RoleRightsEdit.RlsRule>> currentRestrictions = new LinkedHashMap<>();
        Set<String> restricted = new LinkedHashSet<>();
        for (RightState state : states(role, description(role), object, allowed)) {
            currentValues.put(state.name, state.value);
            if (state.restricted) {
                restricted.add(state.name);
                List<RoleRightsEdit.RlsRule> rules = new ArrayList<>();
                if (state.restrictions != null) {
                    for (RlsEntry r : state.restrictions) {
                        rules.add(new RoleRightsEdit.RlsRule(r.condition, r.fields == null ? List.of() : r.fields));
                    }
                }
                currentRestrictions.put(state.name, rules);
            }
        }

        List<RoleRightsEdit.Change> rightPlan = RoleRightsEdit.plan(resolvedRights, currentValues);
        for (RoleRightsEdit.Change change : rightPlan) {
            if (restricted.contains(change.right()) && !resolvedRestrictions.containsKey(change.right())) {
                throw new IllegalArgumentException(RoleRightsEdit.restrictedRefusal(change.right(), objectFqn, roleFqn));
            }
        }
        List<RoleRightsEdit.RlsChange> rlsPlan = RoleRightsEdit.planRestrictions(resolvedRestrictions, currentRestrictions);

        Map<String, List<ResolvedRls>> toApplyRls = new LinkedHashMap<>();
        for (RoleRightsEdit.RlsChange change : rlsPlan) {
            List<ResolvedRls> resolvedRules = new ArrayList<>();
            for (RoleRightsEdit.RlsRule rule : change.after()) {
                List<DbViewFieldDef> defs = new ArrayList<>();
                for (String fieldName : rule.fields()) {
                    defs.add(fieldsByCanonical.get(fieldName));
                }
                resolvedRules.add(new ResolvedRls(rule.condition(), defs));
            }
            toApplyRls.put(change.right(), resolvedRules);
        }
        return new ObjectPlan(Change.of(rightPlan), RlsChange.of(rlsPlan), resolvedRights, toApplyRls,
                resolvedRestrictions.keySet());
    }

    static List<Change> changes(Role role, EObject object, List<Right> allowed, Map<String, Boolean> requested,
            String objectFqn, String roleFqn) {
        return planObjectEdits(role, object, allowed, requested, null, null, objectFqn, roleFqn).changes;
    }

    static void applyFlags(RoleDescription description, List<RoleRightsEdit.FlagChange> changes) {
        for (RoleRightsEdit.FlagChange change : changes) {
            switch (change.flag()) {
                case "setForNewObjects" -> description.setSetForNewObjects(change.after());
                case "setForAttributesByDefault" -> description.setSetForAttributesByDefault(change.after());
                case "independentRightsOfChildObjects" -> description.setIndependentRightsOfChildObjects(change.after());
                default -> throw new IllegalArgumentException("unknown role flag: " + change.flag());
            }
        }
    }

    static void applyTemplates(RoleDescription description, List<RoleRightsEdit.TemplateChange> changes) {
        for (RoleRightsEdit.TemplateChange change : changes) {
            String targetLower = change.name().toLowerCase(Locale.ROOT);
            if (change.after() == null) {
                Iterator<RestrictionTemplate> it = description.getTemplates().iterator();
                while (it.hasNext()) {
                    RestrictionTemplate template = it.next();
                    if (template.getName() != null && template.getName().trim().toLowerCase(Locale.ROOT).equals(targetLower)) {
                        it.remove();
                    }
                }
                continue;
            }
            RestrictionTemplate found = null;
            for (RestrictionTemplate template : description.getTemplates()) {
                if (template.getName() != null && template.getName().trim().toLowerCase(Locale.ROOT).equals(targetLower)) {
                    found = template;
                    break;
                }
            }
            if (found != null) {
                found.setName(change.name());
                found.setCondition(change.after());
            } else {
                RestrictionTemplate created = RightsFactory.eINSTANCE.createRestrictionTemplate();
                created.setName(change.name());
                created.setCondition(change.after());
                description.getTemplates().add(created);
            }
        }
    }

    /**
     * Writes the values the way the rights editor of EDT does: a value equal to the role's
     * default for the object removes the explicit entry, any other value creates or changes it.
     * A right with a data access restriction is refused before anything changes.
     */
    static void applyValues(Role role, RoleDescription description, EObject object, String objectFqn,
            Map<Right, Boolean> values, String roleFqn, IModelObjectCollectionRuntimeOrderSorter sorter) {
        applyObjectEdits(role, description, object, objectFqn, values, Map.of(), Set.of(), roleFqn, sorter);
    }

    static void applyObjectEdits(Role role, RoleDescription description, EObject object, String objectFqn,
            Map<Right, Boolean> values, Map<Right, List<ResolvedRls>> rlsValues,
            String roleFqn, IModelObjectCollectionRuntimeOrderSorter sorter) {
        Set<Right> addressed = rlsValues == null ? Set.of() : rlsValues.keySet();
        applyObjectEdits(role, description, object, objectFqn, values, rlsValues, addressed, roleFqn, sorter);
    }

    /**
     * Writes object right boolean values and data access restrictions (RLS) atomically.
     * Refuses changing the boolean value of a right that carries RLS unless that right is also
     * present in {@code addressedRls}.
     */
    static void applyObjectEdits(Role role, RoleDescription description, EObject object, String objectFqn,
            Map<Right, Boolean> values, Map<Right, List<ResolvedRls>> rlsValues,
            Set<Right> addressedRls,
            String roleFqn, IModelObjectCollectionRuntimeOrderSorter sorter) {
        ObjectRights entry = RightsModelUtil.getOrCreateObjectRights(object, description);
        Map<Right, Boolean> safeValues = values == null ? Map.of() : values;
        Map<Right, List<ResolvedRls>> safeRls = rlsValues == null ? Map.of() : rlsValues;
        Set<Right> safeAddressed = addressedRls == null ? Set.of() : addressedRls;
        for (Map.Entry<Right, Boolean> valueEntry : safeValues.entrySet()) {
            Right right = valueEntry.getKey();
            ObjectRight existing = RightsModelUtil.filterObjectRightByRight(right, entry.getRights());
            if (existing != null && !existing.getRestrictionsByCondition().isEmpty()
                    && !safeRls.containsKey(right) && !safeAddressed.contains(right)) {
                RightValue requestedVal = RightsModelUtil.getRightValue(valueEntry.getValue());
                if (existing.getValue() != requestedVal) {
                    throw new IllegalArgumentException(
                            RoleRightsEdit.restrictedRefusal(right.getName(), objectFqn, roleFqn));
                }
            }
        }
        RightValue defaultValue = defaultValue(object, role);
        // Apply RLS changes first so clearing RLS lets changeObjectRight remove a default-valued entry,
        // and adding RLS creates/preserves the ObjectRight before value updates.
        for (Map.Entry<Right, List<ResolvedRls>> rlsEntry : safeRls.entrySet()) {
            Right right = rlsEntry.getKey();
            List<ResolvedRls> rules = rlsEntry.getValue();
            ObjectRight existing = RightsModelUtil.filterObjectRightByRight(right, entry.getRights());
            if (rules.isEmpty()) {
                if (existing != null) {
                    existing.getRestrictionsByCondition().clear();
                    if (!safeValues.containsKey(right) && existing.getValue() == defaultValue) {
                        entry.getRights().remove(existing);
                    }
                }
            } else {
                if (existing == null) {
                    existing = RightsFactory.eINSTANCE.createObjectRight();
                    existing.setRight(right);
                    RightValue initial = safeValues.containsKey(right)
                            ? RightsModelUtil.getRightValue(safeValues.get(right))
                            : defaultValue;
                    existing.setValue(initial);
                    entry.getRights().add(existing);
                }
                existing.getRestrictionsByCondition().clear();
                for (ResolvedRls resolved : rules) {
                    Rls rls = RightsFactory.eINSTANCE.createRls();
                    rls.setCondition(resolved.condition);
                    if (!resolved.fields.isEmpty()) {
                        rls.getFields().addAll(resolved.fields);
                    }
                    existing.getRestrictionsByCondition().add(rls);
                }
            }
        }
        for (Map.Entry<Right, Boolean> value : safeValues.entrySet()) {
            RightsModelUtil.changeObjectRight(RightsModelUtil.getRightValue(value.getValue()), defaultValue, entry,
                    value.getKey());
        }
        RightsModelUtil.removeEmptyObjectRights(description, entry);
        if (sorter != null) {
            sorter.sort(description.getRights());
            sorter.sort(entry.getRights());
        }
    }

    /** The state of every allowed right, in the order EDT shows them. */
    static List<RightState> states(Role role, RoleDescription description, EObject object, List<Right> allowed) {
        ObjectRights entry = description == null ? null
                : RightsModelUtil.filterObjectRightsByEObjectFastly(object, description);
        Boolean byDefault = value(defaultValue(object, role));
        List<RightState> states = new ArrayList<>();
        for (Right right : allowed) {
            RightState state = new RightState();
            state.name = right.getName();
            state.nameRu = right.getNameRu();
            ObjectRight explicit = entry == null ? null : RightsModelUtil.filterObjectRightByRight(right, entry.getRights());
            state.explicit = explicit != null;
            state.value = explicit != null ? value(explicit.getValue()) : byDefault;
            if (explicit != null && !explicit.getRestrictionsByCondition().isEmpty()) {
                state.restricted = true;
                state.conditions = new ArrayList<>();
                state.restrictions = new ArrayList<>();
                for (Rls rls : explicit.getRestrictionsByCondition()) {
                    state.conditions.add(rls.getCondition());
                    RlsEntry rlsEntry = new RlsEntry();
                    rlsEntry.condition = rls.getCondition();
                    if (!rls.getFields().isEmpty()) {
                        rlsEntry.fields = new ArrayList<>();
                        for (DbViewFieldDef field : rls.getFields()) {
                            String fieldName = rlsFieldName(field);
                            if (fieldName != null) rlsEntry.fields.add(fieldName);
                        }
                    }
                    state.restrictions.add(rlsEntry);
                }
            }
            states.add(state);
        }
        return states;
    }

    /** The top objects of the role's entries, with their own and its child objects' entries counted. */
    static List<ObjectEntry> objects(RoleDescription description) {
        Map<String, ObjectEntry> entries = new LinkedHashMap<>();
        if (description == null) return new ArrayList<>();
        for (ObjectRights rights : description.getRights()) {
            EObject object = rights.getObject();
            EObject top = top(object);
            String name = top == null ? String.valueOf(object) : fqn(top);
            ObjectEntry entry = entries.computeIfAbsent(name, key -> {
                ObjectEntry created = new ObjectEntry();
                created.object = key;
                return created;
            });
            if (top == object) entry.rights += rights.getRights().size();
            else entry.childObjects++;
        }
        return new ArrayList<>(entries.values());
    }

    static List<TemplateEntry> templates(RoleDescription description) {
        List<TemplateEntry> list = new ArrayList<>();
        if (description == null) return list;
        for (RestrictionTemplate template : description.getTemplates()) {
            TemplateEntry entry = new TemplateEntry();
            entry.name = template.getName();
            entry.condition = template.getCondition();
            list.add(entry);
        }
        return list;
    }

    static Map<String, String> templateMap(RoleDescription description) {
        Map<String, String> map = new LinkedHashMap<>();
        if (description == null) return map;
        for (RestrictionTemplate template : description.getTemplates()) {
            if (template.getName() != null) map.put(template.getName(), template.getCondition());
        }
        return map;
    }

    /** Available RLS fields for an object (including tabular section fields), following EDT's rules. */
    static List<DbViewFieldDef> rlsFields(EObject object) {
        if (!(object instanceof MdObject md)) return List.of();
        List<DbViewFieldDef> top = DbViewUtil.getRlsFields(md);
        if (top == null || top.isEmpty()) return List.of();
        List<DbViewFieldDef> result = new ArrayList<>();
        for (DbViewFieldDef field : top) {
            result.add(field);
            if (field instanceof DbViewFieldTableDef table) {
                List<DbViewFieldDef> nested = DbViewUtil.getRlsFields(table);
                if (nested != null) result.addAll(nested);
            }
        }
        return result;
    }

    static String rlsFieldName(DbViewFieldDef field) {
        if (field == null || field.getName() == null) return null;
        if (field.eContainer() instanceof DbViewFieldTableDef table && table.getName() != null) {
            return table.getName() + "." + field.getName();
        }
        return field.getName();
    }

    static String rlsFieldNameRu(DbViewFieldDef field) {
        if (field == null || field.getNameRu() == null || field.getNameRu().isBlank()) return null;
        if (field.eContainer() instanceof DbViewFieldTableDef table
                && table.getNameRu() != null && !table.getNameRu().isBlank()) {
            return table.getNameRu() + "." + field.getNameRu();
        }
        return field.getNameRu();
    }

    /**
     * The value a right of the object takes when the role does not state it. A role without its own
     * {@code Rights.rights} answers a placeholder that EDT's helper cannot read: such a role sets
     * nothing, so a right is not set, and in an adopted role the base configuration decides.
     */
    static RightValue defaultValue(EObject object, Role role) {
        if (role.getRights() instanceof RoleDescription) return RightsModelUtil.getDefaultRightValue(object, role);
        return adopted(role) ? RightValue.PROVIDED : RightValue.UNSET;
    }

    static Boolean value(RightValue value) {
        if (value == RightValue.SET) return Boolean.TRUE;
        if (value == RightValue.UNSET) return Boolean.FALSE;
        return null;
    }

    static List<RoleRightsEdit.RightName> names(List<Right> rights) {
        List<RoleRightsEdit.RightName> names = new ArrayList<>();
        for (Right right : rights) names.add(new RoleRightsEdit.RightName(right.getName(), right.getNameRu()));
        return names;
    }

    static Map<String, Boolean> flags(RoleDescription description) {
        Map<String, Boolean> flags = new LinkedHashMap<>();
        if (description == null) return flags;
        flags.put("setForNewObjects", description.isSetForNewObjects());
        flags.put("setForAttributesByDefault", description.isSetForAttributesByDefault());
        flags.put("independentRightsOfChildObjects", description.isIndependentRightsOfChildObjects());
        return flags;
    }

    /** The rights the object has, in the order EDT lists them. */
    static List<Right> allowed(IRightInfosService infos, EObject object) {
        // getRights answers every right of the platform; the rights of one kind of object come by its class.
        EClass eClass = RightsModelUtil.getEClass(object);
        Set<Right> rights = infos.getEClassRights(object, eClass);
        Map<Integer, Right> order = infos.getEClassRightsOrder(object, eClass);
        return ordered(rights, order, fqn(object));
    }

    /** The rights in the order EDT gives, then any the order leaves out. */
    static List<Right> ordered(Set<Right> rights, Map<Integer, Right> order, String object) {
        LinkedHashSet<Right> ordered = new LinkedHashSet<>();
        if (rights == null || rights.isEmpty()) throw new IllegalArgumentException(object + " has no rights a role can set");
        if (order != null) {
            for (Right right : new TreeMap<>(order).values()) if (rights.contains(right)) ordered.add(right);
        }
        ordered.addAll(rights);
        ordered.remove(null);
        return new ArrayList<>(ordered);
    }

    static Role role(IBmTransaction tx, String fqn) {
        String[] parts = fqn == null ? new String[0] : fqn.split("\\.", -1);
        if (parts.length != 2 || !"Role".equals(parts[0]) || parts[1].isBlank()) {
            throw new IllegalArgumentException("role must be a role FQN such as Role.Manager, got: " + fqn);
        }
        EObject object = tx.getTopObjectByFqn(fqn);
        if (object instanceof Role role) return role;
        throw new Missing("Role not found: " + fqn, fqn);
    }

    static EObject object(IBmTransaction tx, String fqn) {
        if (blank(fqn)) throw new IllegalArgumentException("object is required, such as Catalog.Products or Configuration");
        String[] parts = fqn.split("\\.", -1);
        for (String part : parts) {
            if (part.isBlank() || !part.equals(part.strip())) {
                throw invalidObjectFqn(fqn);
            }
        }
        if ("Configuration".equals(parts[0]) && parts.length <= 2) {
            EObject configuration = tx.getTopObjectByFqn("Configuration");
            if (configuration instanceof MdObject md && (parts.length == 1 || parts[1].equals(md.getName()))) {
                return configuration;
            }
            throw new Missing("Configuration not found: " + fqn, fqn);
        }
        if (parts.length == 2) {
            EObject object = tx.getTopObjectByFqn(fqn);
            if (object != null) return object;
            throw new Missing("Object not found: " + fqn, fqn);
        }
        if (parts.length >= 4 && parts.length % 2 == 0) {
            for (int i = 2; i < parts.length; i += 2) {
                if (!CHILD_KIND_SEGMENTS.contains(parts[i].toLowerCase(Locale.ROOT))) {
                    throw invalidObjectFqn(fqn);
                }
            }
            if ("StandardAttribute".equalsIgnoreCase(parts[parts.length - 2])) {
                String parentFqn = String.join(".", java.util.Arrays.copyOf(parts, parts.length - 2));
                EObject parent = object(tx, parentFqn);
                if (parent instanceof FieldSource source) {
                    String fieldName = parts[parts.length - 1];
                    for (Field field : source.getFields()) {
                        if (!(field instanceof DerivedField) && fieldName.equalsIgnoreCase(field.getName())) {
                            return field;
                        }
                    }
                }
                throw new Missing("Object not found: " + fqn, fqn);
            }
            EObject object = MetadataWriteGateway.resolveMetadataTarget(tx, fqn);
            if (object != null && RightsModelUtil.isSubobject(object)) return object;
            throw new Missing("Object not found: " + fqn, fqn);
        }
        throw invalidObjectFqn(fqn);
    }

    private static IllegalArgumentException invalidObjectFqn(String fqn) {
        return new IllegalArgumentException("object must be Configuration, a top object FQN such as "
                + "Catalog.Products, or a supported child FQN such as Catalog.Products.Attribute.Price, "
                + "Catalog.Products.TabularSection.Goods.Attribute.Qty, "
                + "Catalog.Products.StandardAttribute.Description, "
                + "HTTPService.Payments.URLTemplate.Status.Method.GET, or "
                + "WebService.Exchange.Operation.ReadOrder, got: " + fqn);
    }

    static RoleDescription description(Role role) {
        return role.getRights() instanceof RoleDescription description ? description : null;
    }

    private static RoleDescription writableDescription(IBmTransaction tx, Role role) {
        RoleDescription description = description(role);
        if (description != null && attached(description)) return description;
        description = newDescription();
        attach(tx, role, description);
        return description;
    }

    /**
     * Empty rights with the flags the designer gives a role it creates: rights are not set for new
     * objects and are set for attributes and tabular sections by default.
     */
    static RoleDescription newDescription() {
        RoleDescription description = RightsFactory.eINSTANCE.createRoleDescription();
        description.setSetForNewObjects(false);
        description.setSetForAttributesByDefault(true);
        description.setIndependentRightsOfChildObjects(false);
        return description;
    }

    /**
     * The rights of a new role, attached as the role's own top object, {@code Rights.rights}. A
     * role of a configuration also gets the starting rights on the configuration that it has, a
     * role of an extension gets none. Returns the FQN of the rights.
     */
    static String attachNewRights(IBmTransaction tx, Role role, String roleFqn, EObject configuration,
            List<Right> configurationRights) {
        RoleDescription description = newDescription();
        String fqn = attach(tx, role, description);
        grant(role, description, configuration, configurationRights, roleFqn, sorter());
        return fqn;
    }

    /** Sets the given rights of the object; an empty list leaves the rights as they are. */
    static void grant(Role role, RoleDescription description, EObject object, List<Right> rights, String roleFqn,
            IModelObjectCollectionRuntimeOrderSorter sorter) {
        if (rights == null || rights.isEmpty()) return;
        Map<Right, Boolean> values = new LinkedHashMap<>();
        for (Right right : rights) values.put(right, Boolean.TRUE);
        applyValues(role, description, object, fqn(object), values, roleFqn, sorter);
    }

    /**
     * The rights of the configuration that a new role starts with: none in an extension, which
     * cannot set rights on the configuration, and otherwise those of
     * {@link NewObjects#ROLE_CONFIGURATION_RIGHTS} the configuration has.
     */
    static List<Right> startingConfigurationRights(IRightInfosService infos, EObject configuration) {
        List<Right> rights = new ArrayList<>();
        boolean extension = configuration instanceof MdObject md && adopted(md);
        if (configuration == null || (extension
                ? !RightsModelUtil.EXTENSION_SUPPORTED_RIGHT_ECLASSES.contains(configuration.eClass())
                : !RightsModelUtil.SUPPORTED_RIGHT_ECLASSES.contains(configuration.eClass()))) {
            return rights;
        }
        List<Right> allowed = allowed(infos, configuration);
        Map<String, Right> byName = new LinkedHashMap<>();
        for (Right right : allowed) byName.put(right.getName(), right);
        for (String name : NewObjects.roleConfigurationRights(byName.keySet())) rights.add(byName.get(name));
        return rights;
    }

    private static String attach(IBmTransaction tx, Role role, RoleDescription description) {
        ITopObjectFqnGenerator names = FormWriteGateway.topObjectFqnGenerator();
        if (names == null) throw new IllegalStateException("EDT top object FQN generator is unavailable");
        String fqn = names.generateExternalPropertyFqn(role, MdClassPackage.Literals.ROLE__RIGHTS);
        tx.attachTopObject((IBmObject) description, fqn);
        role.setRights(description);
        return fqn;
    }

    private static boolean attached(RoleDescription description) {
        return description instanceof IBmObject bm && !bm.bmIsTransient() && bm.bmGetEngine() != null;
    }

    static boolean adopted(MdObject object) {
        return "Adopted".equalsIgnoreCase(String.valueOf(object.getObjectBelonging()));
    }

    static EObject top(EObject object) {
        EObject current = object;
        while (current != null) {
            if (current instanceof IBmObject bm && bm.bmIsTop()) return current;
            current = current.eContainer();
        }
        return null;
    }

    static String fqn(EObject object) {
        if (object instanceof Field field && !(field instanceof DerivedField)) {
            EObject container = field.eContainer();
            while (container != null && !(container instanceof MdObject)) {
                container = container.eContainer();
            }
            if (container instanceof MdObject owner) {
                return fqn(owner) + ".StandardAttribute." + field.getName();
            }
        }
        if (object instanceof Method method && method.eContainer() instanceof URLTemplate template
                && template.eContainer() instanceof HTTPService service) {
            return fqn(service) + ".URLTemplate." + template.getName() + ".Method." + method.getName();
        }
        if (object instanceof Operation operation && operation.eContainer() instanceof WebService service) {
            return fqn(service) + ".Operation." + operation.getName();
        }
        if (object instanceof IBmObject bm) {
            try {
                String fqn = bm.bmIsTop() ? bm.bmGetFqn() : null;
                if (fqn != null) return fqn;
            } catch (RuntimeException detached) {
                // An object outside a BM engine has no FQN of its own; its class and name do.
            }
        }
        if (object instanceof MdObject md && object.eContainer() instanceof MdObject parent) {
            return fqn(parent) + "." + childKindSegment(object, parent) + "." + md.getName();
        }
        if (object instanceof MdObject md) return object.eClass().getName() + "." + md.getName();
        return String.valueOf(object);
    }

    private static String childKindSegment(EObject child, MdObject parent) {
        if (child instanceof Method) return "Method";
        if (child instanceof URLTemplate) return "URLTemplate";
        if (child instanceof Operation) return "Operation";
        if (child instanceof IntegrationServiceChannel) return "IntegrationServiceChannel";
        if (child instanceof Recalculation) return "Recalculation";
        if (child instanceof BasicTabularSection) return "TabularSection";
        if (child instanceof BasicCommand) return "Command";
        if (child instanceof TabularSectionAttribute) return "Attribute";
        EReference ref = child.eContainmentFeature();
        if (ref != null) {
            switch (ref.getName()) {
                case "attributes" -> { return "Attribute"; }
                case "dimensions" -> { return "Dimension"; }
                case "resources" -> { return "Resource"; }
                case "columns" -> { return "Column"; }
                case "accountingFlags" -> { return "AccountingFlag"; }
                case "extDimensionAccountingFlags" -> { return "ExtDimensionAccountingFlag"; }
                case "addressingAttributes" -> { return "AddressingAttribute"; }
                case "tables" -> { return "Table"; }
                case "cubes" -> { return "Cube"; }
                case "dimensionTables" -> { return "DimensionTable"; }
                case "fields" -> { return "Field"; }
                case "functions" -> { return "Function"; }
                default -> { }
            }
        }
        String className = child.eClass().getName();
        String parentClass = parent.eClass().getName();
        if (className.startsWith(parentClass) && className.length() > parentClass.length()) {
            return className.substring(parentClass.length());
        }
        return className;
    }

    private static boolean hasAnyChange(Result result) {
        return (result.changes != null && !result.changes.isEmpty())
                || (result.flagChanges != null && !result.flagChanges.isEmpty())
                || (result.restrictionChanges != null && !result.restrictionChanges.isEmpty())
                || (result.templateChanges != null && !result.templateChanges.isEmpty());
    }

    private static String describePlan(Result result) {
        return "Update " + describeChangesSummary(result) + " in " + result.role;
    }

    private static String describeChangesSummary(Result result) {
        List<String> parts = new ArrayList<>();
        if (result.flagChanges != null) {
            parts.add(result.flagChanges.size() + " flag(s)");
        }
        if (result.templateChanges != null) {
            parts.add(result.templateChanges.size() + " restriction template(s)");
        }
        if (result.changes != null) {
            parts.add(result.changes.size() + " right(s) of " + result.object);
        }
        if (result.restrictionChanges != null) {
            parts.add(result.restrictionChanges.size() + " RLS entry set(s) of " + result.object);
        }
        return parts.isEmpty() ? "0 change(s)" : String.join(", ", parts);
    }

    static IRightInfosService rightInfos() {
        IRightInfosService service = null;
        try {
            service = ServiceAccess.get(IRightInfosService.class);
        } catch (RuntimeException absent) {
            // Not exported as an OSGi service in every EDT; the plugin's own injector has it.
        }
        if (service == null && RightsPlugin.getDefault() != null) {
            service = RightsPlugin.getDefault().getInjector().getInstance(IRightInfosService.class);
        }
        if (service == null) throw new IllegalStateException("EDT rights service is unavailable");
        return service;
    }

    private static IModelObjectCollectionRuntimeOrderSorter sorter() {
        try {
            return ServiceAccess.get(IModelObjectCollectionRuntimeOrderSorter.class);
        } catch (RuntimeException absent) {
            return null;
        }
    }

    private static IBmModel model(String projectName) {
        if (blank(projectName)) throw new IllegalArgumentException("projectName is required");
        IProject project = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!project.exists() || !project.isOpen()) throw new IllegalArgumentException("Project not found or closed: " + projectName);
        IBmModelManager manager = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = manager == null ? null : manager.getModel(project);
        if (model == null) throw new IllegalArgumentException("No BM model for project: " + projectName);
        return model;
    }

    private static void export(IBmModel model, List<String> fqns, Result result) {
        IBmModelManager manager = ServiceAccess.get(IBmModelManager.class);
        var project = manager == null ? null : manager.getDtProject(model);
        boolean serialized = project != null;
        for (String fqn : fqns) serialized &= project != null && manager.forceExport(project, fqn);
        result.serialized = serialized;
        if (!result.serialized) result.warning = "The model changed but serialization of " + fqns
                + " was not confirmed; inspect the working tree";
    }

    /** The failure, and for an object missing from an extension, whether the base configuration has it. */
    private static String describe(String projectName, RuntimeException failure) {
        if (!(failure instanceof Missing missing)) return GatewaySupport.describeCause(failure);
        String message = missing.getMessage();
        String base = baseProjectWith(projectName, missing.fqn);
        return base == null ? message : message + " in " + projectName + "; it belongs to the base configuration "
                + base + " - adopt it into " + projectName + " with edt_adopt_object first";
    }

    private static String baseProjectWith(String projectName, String fqn) {
        try {
            IProject project = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
            IV8ProjectManager projects = ServiceAccess.get(IV8ProjectManager.class);
            IV8Project v8 = projects == null ? null : projects.getProject(project);
            if (!(v8 instanceof IExtensionProject extension) || extension.getParentProject() == null) return null;
            IProject base = extension.getParentProject();
            IBmModel baseModel = ServiceAccess.get(IBmModelManager.class).getModel(base);
            if (baseModel == null) return null;
            Boolean found = baseModel.executeReadonlyTask(new AbstractBmTask<Boolean>("edt-bridge.roleRights.base") {
                @Override
                public Boolean execute(IBmTransaction tx, IProgressMonitor monitor) {
                    return object(tx, fqn) != null;
                }
            });
            return Boolean.TRUE.equals(found) ? base.getName() : null;
        } catch (RuntimeException unknown) {
            return null;
        }
    }

    private static boolean blank(String value) {
        return value == null || value.isBlank();
    }
}
