package io.github.keyfire.edtbridge.edt;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.emf.ecore.EObject;
import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.bm.integration.AbstractBmTask;
import com._1c.g5.v8.bm.integration.IBmModel;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import com._1c.g5.v8.dt.core.platform.IExtensionProject;
import com._1c.g5.v8.dt.core.platform.IV8ProjectManager;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.metadata.mdclass.CommonForm;
import com._1c.g5.v8.dt.metadata.mdclass.CommonModule;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.v8.dt.metadata.mdclass.Subsystem;
import com._1c.g5.v8.dt.metadata.mdclass.XDTOPackage;
import com._1c.g5.v8.dt.platform.version.Version;
import com._1c.g5.wiring.ServiceAccess;

/** Typed metadata settings and subsystem membership through live BM transactions. */
public final class MetadataSettingsGateway {
    public record Change(Object before, Object after) { }

    public static final class Result {
        public boolean ok;
        public boolean applied;
        public boolean serialized;
        public String project;
        public String fqn;
        public String plan;
        public String message;
        public String warning;
        public Map<String, Change> changes = new LinkedHashMap<>();
        public List<String> contentBefore = new ArrayList<>();
        public List<String> contentAfter = new ArrayList<>();
        public List<String> added = new ArrayList<>();
        public List<String> removed = new ArrayList<>();
    }

    private static IProject project(String projectName) {
        if (projectName == null || projectName.isBlank()) throw new IllegalArgumentException("projectName is required");
        IProject project = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!project.exists() || !project.isOpen()) throw new IllegalArgumentException("Project not found or closed: " + projectName);
        return project;
    }

    private static IBmModel model(IProject project) {
        IBmModelManager manager = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = manager == null ? null : manager.getModel(project);
        if (model == null) throw new IllegalArgumentException("No BM model for project: " + project.getName());
        return model;
    }

    static boolean isExtensionProject(IProject project) {
        var manager = ServiceAccess.get(IV8ProjectManager.class);
        return manager != null && manager.getProject(project) instanceof IExtensionProject;
    }

    /** Name of the base configuration project when {@code project} is an extension with a parent, else null. */
    static String baseProjectName(IProject project) {
        if (project == null) return null;
        var manager = ServiceAccess.get(IV8ProjectManager.class);
        if (manager != null && manager.getProject(project) instanceof IExtensionProject ext
                && ext.getParentProject() != null) {
            return ext.getParentProject().getName();
        }
        return null;
    }

    public Result modifyObject(String projectName, String fqn, Map<String, Object> properties,
            boolean extendModule, boolean apply) {
        return modifyObject(projectName, fqn, properties, extendModule, null, apply);
    }

    public Result modifyObject(String projectName, String fqn, Map<String, Object> properties,
            boolean extendModule, String moduleType, boolean apply) {
        Result result = new Result(); result.project = projectName; result.fqn = fqn;
        try {
            if (fqn == null || fqn.isBlank()) throw new IllegalArgumentException("fqn is required");
            if (!extendModule && moduleType != null && !moduleType.isBlank()) {
                throw new IllegalArgumentException("moduleType requires extendModule=true");
            }
            IProject project = project(projectName);
            IBmModelManager manager = ServiceAccess.get(IBmModelManager.class);
            IBmModel model = manager == null ? null : manager.getModel(project);
            if (model == null) throw new IllegalArgumentException("No BM model for project: " + project.getName());
            String diskProblem = FormFileSync.settle(project, model, fqn);
            if (diskProblem != null) {
                result.ok = false;
                result.message = diskProblem;
                return result;
            }
            Version version = GatewaySupport.projectVersion(project);
            boolean use851Title = version.isGreaterThanOrEquals(new Version(8, 5, 1));
            boolean extension = isExtensionProject(project);
            var baseReference = FormWriteGateway.baseTypeResolver(project, manager);
            var typeGateway = new MetadataWriteGateway();
            final boolean[] isForm = {false};
            final boolean[] isCommonForm = {false};
            final boolean[] touchesMd = {false};
            final boolean[] touchesFormContent = {false};
            final String[] exportFqn = {fqn};
            final String[] mdOwnerExportFqn = {null};
            final String[] extraExportFqn = {null};
            final String[] targetClass = {null};
            final List<AdoptedModuleExtension.Slot> appliedModuleSlots = new ArrayList<>();
            model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.metadataSettings.inspect") {
                @Override public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    EObject object = tx.getTopObjectByFqn(fqn);
                    if (object instanceof CommonModule module) {
                        targetClass[0] = "CommonModule";
                        result.changes = CommonModuleSettings.describe(module, properties, false);
                        if (extendModule) {
                            result.changes.putAll(AdoptedModuleExtension.describe(module, moduleType));
                        }
                        result.warning = CommonModuleSettings.styleWarning(module, module.getName(), properties);
                        return null;
                    }
                    if (object instanceof Configuration && extension) {
                        throw new IllegalArgumentException("Use edt_modify_extension for an extension project's Configuration");
                    }
                    if (object instanceof CommonForm commonForm) {
                        if (extendModule) {
                            throw new IllegalArgumentException("extendModule applies to adopted metadata objects, not a CommonForm");
                        }
                        isCommonForm[0] = true;
                        targetClass[0] = "CommonForm";
                        Form form = FormWriteGateway.asFormContent(commonForm);
                        Map<String, Object> mdProps = new LinkedHashMap<>();
                        Map<String, Object> formProps = new LinkedHashMap<>();
                        partitionCommonFormProperties(commonForm, form, properties, mdProps, formProps);
                        Map<String, Change> combined = new LinkedHashMap<>();
                        if (!mdProps.isEmpty()) {
                            Map<String, Change> mdChanges = updateMetadata(tx, commonForm, mdProps, version, false);
                            touchesMd[0] = !mdChanges.isEmpty();
                            combined.putAll(mdChanges);
                        }
                        if (!formProps.isEmpty()) {
                            Map<String, Change> formChanges = FormSettings.describe(form, formProps, use851Title,
                                    raw -> FormPictures.reference(tx, raw, version),
                                    spec -> typeGateway.typeDescriptionFor(tx, spec, version, true, baseReference),
                                    raw -> FormColors.resolve(tx, raw, version, baseReference));
                            touchesFormContent[0] = !formChanges.isEmpty();
                            if (form.bmGetFqn() != null) extraExportFqn[0] = form.bmGetFqn();
                            if (FormSettings.touchesMdForm(formProps)) touchesMd[0] = true;
                            combined.putAll(formChanges);
                        }
                        result.changes = combined;
                        return null;
                    }
                    if (MetadataObjectProperties.supports(object) || (extendModule && object instanceof MdObject)) {
                        targetClass[0] = object.eClass().getName();
                        Map<String, Change> changes = new LinkedHashMap<>();
                        if (properties != null && !properties.isEmpty()) {
                            if (!MetadataObjectProperties.supports(object)) {
                                throw new IllegalArgumentException("No editable scalar properties are supported on "
                                        + object.eClass().getName());
                            }
                            changes.putAll(updateMetadata(tx, object, properties, version, false));
                        }
                        if (extendModule) {
                            if (!(object instanceof MdObject md)) {
                                throw new IllegalArgumentException("extendModule applies to adopted metadata objects, not "
                                        + object.eClass().getName());
                            }
                            changes.putAll(AdoptedModuleExtension.describe(md, moduleType));
                        }
                        if (object instanceof XDTOPackage xdto && changes.containsKey("namespace")
                                && xdto.getPackage() instanceof IBmObject pkgObj && pkgObj.bmGetFqn() != null) {
                            extraExportFqn[0] = pkgObj.bmGetFqn();
                        }
                        result.changes = changes;
                        return null;
                    }
                    Form form = FormWriteGateway.resolveForm(tx, fqn);
                    if (form != null) {
                        if (extendModule) {
                            throw new IllegalArgumentException("extendModule applies to adopted metadata objects, not a Form");
                        }
                        isForm[0] = true;
                        targetClass[0] = "Form";
                        if (form.bmGetFqn() != null) {
                            exportFqn[0] = form.bmGetFqn();
                        }
                        if (form.getMdForm() instanceof IBmObject mdObj && mdObj.bmGetTopObject() != null) {
                            mdOwnerExportFqn[0] = mdObj.bmGetTopObject().bmGetFqn();
                        }
                        result.changes = FormSettings.describe(form, properties, use851Title,
                                raw -> FormPictures.reference(tx, raw, version),
                                spec -> typeGateway.typeDescriptionFor(tx, spec, version, true, baseReference),
                                raw -> FormColors.resolve(tx, raw, version, baseReference));
                        return null;
                    }
                    throw new IllegalArgumentException("No supported metadata object or form was found: " + fqn);
                }
            });
            String kind = targetClass[0];
            result.ok = true;
            result.plan = "Set " + result.changes.size() + " " + kind + " properties on " + fqn;
            if (!apply || result.changes.isEmpty()) {
                result.message = result.changes.isEmpty() ? "The requested settings already match" : "dry-run: nothing written";
                return result;
            }
            String beforeFormHash = null;
            if (isForm[0] || (isCommonForm[0] && touchesFormContent[0])) {
                String editorProblem = FormIdentifiersGateway.editorProblem(model, fqn);
                if (editorProblem != null) {
                    result.ok = false;
                    result.message = editorProblem;
                    return result;
                }
                beforeFormHash = FormFileSync.hashDiskFile(FormFileSync.resolveFormFile(model, fqn));
            }
            model.execute(new AbstractBmTask<Object>("edt-bridge.metadataSettings.apply") {
                @Override public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    if (isForm[0]) {
                        Form form = FormWriteGateway.resolveForm(tx, fqn);
                        if (form == null) throw new IllegalArgumentException("The form disappeared");
                        FormSettings.apply(form, properties, use851Title,
                                raw -> FormPictures.reference(tx, raw, version),
                                spec -> typeGateway.typeDescriptionFor(tx, spec, version, true, baseReference),
                                raw -> FormColors.resolve(tx, raw, version, baseReference));
                        return null;
                    }
                    EObject object = tx.getTopObjectByFqn(fqn);
                    if (object == null || !targetClass[0].equals(object.eClass().getName())) {
                        throw new IllegalArgumentException("The metadata object changed while the write was being prepared");
                    }
                    if (object instanceof CommonModule module) {
                        CommonModuleSettings.apply(module, properties, false);
                        if (extendModule) {
                            appliedModuleSlots.addAll(AdoptedModuleExtension.apply(module, moduleType));
                        }
                    } else if (object instanceof CommonForm commonForm) {
                        Form form = FormWriteGateway.asFormContent(commonForm);
                        Map<String, Object> mdProps = new LinkedHashMap<>();
                        Map<String, Object> formProps = new LinkedHashMap<>();
                        partitionCommonFormProperties(commonForm, form, properties, mdProps, formProps);
                        Map<String, Change> applied = new LinkedHashMap<>();
                        if (!mdProps.isEmpty()) {
                            applied.putAll(updateMetadata(tx, commonForm, mdProps, version, true));
                        }
                        if (!formProps.isEmpty()) {
                            FormSettings.Types formTypes = spec -> typeGateway.typeDescriptionFor(tx, spec, version, true, baseReference);
                            FormSettings.Colors formColors = raw -> FormColors.resolve(tx, raw, version, baseReference);
                            Map<String, Change> formChanges = FormSettings.describe(form, formProps, use851Title,
                                    raw -> FormPictures.reference(tx, raw, version), formTypes, formColors);
                            FormSettings.apply(form, formProps, use851Title,
                                    raw -> FormPictures.reference(tx, raw, version), formTypes, formColors);
                            applied.putAll(formChanges);
                        }
                        result.changes = applied;
                    } else {
                        Map<String, Change> applied = new LinkedHashMap<>();
                        if (properties != null && !properties.isEmpty()) {
                            applied.putAll(updateMetadata(tx, object, properties, version, true));
                        }
                        if (extendModule && object instanceof MdObject md) {
                            applied.putAll(AdoptedModuleExtension.describe(md, moduleType));
                            appliedModuleSlots.addAll(AdoptedModuleExtension.apply(md, moduleType));
                        }
                        result.changes = applied;
                    }
                    return null;
                }
            });
            result.applied = !result.changes.isEmpty();
            if (!result.applied) {
                result.message = "The requested settings already match";
                return result;
            }
            List<String> formExpectedTokens = new ArrayList<>();
            if (properties != null && properties.get("conditionalAppearance") instanceof List<?> caRules && !caRules.isEmpty()) {
                formExpectedTokens.add("conditionalAppearance");
            }
            if (isCommonForm[0]) {
                boolean serialized = true;
                List<String> exportedFqns = new ArrayList<>();
                if (touchesMd[0]) {
                    export(model, exportFqn[0], result);
                    serialized &= result.serialized;
                    exportedFqns.add(exportFqn[0]);
                }
                if (touchesFormContent[0] && extraExportFqn[0] != null) {
                    export(model, extraExportFqn[0], result);
                    serialized &= result.serialized;
                    exportedFqns.add(extraExportFqn[0]);
                }
                result.serialized = serialized;
                if (touchesFormContent[0]) {
                    String verifyError = FormWriteGateway.awaitAndVerifyFormExport(
                            project, model, fqn, exportedFqns, beforeFormHash, formExpectedTokens);
                    if (verifyError != null) {
                        result.ok = false;
                        result.serialized = false;
                        result.message = "The model changed, but Form.form on disk was not verified: " + verifyError;
                        return result;
                    }
                    FormValidationSupport.afterFormWrite(project, model, fqn);
                }
            } else {
                List<String> exportedFqns = new ArrayList<>();
                export(model, exportFqn[0], result);
                if (exportFqn[0] != null) exportedFqns.add(exportFqn[0]);
                if (!appliedModuleSlots.isEmpty()) {
                    AdoptedModuleExtension.ensureModuleFiles(project, fqn, appliedModuleSlots);
                }
                if (extraExportFqn[0] != null && !extraExportFqn[0].equals(exportFqn[0])) {
                    boolean mainSerialized = result.serialized;
                    export(model, extraExportFqn[0], result);
                    result.serialized = mainSerialized && result.serialized;
                    exportedFqns.add(extraExportFqn[0]);
                }
                if (isForm[0] && FormSettings.touchesMdForm(properties)
                        && mdOwnerExportFqn[0] != null && !mdOwnerExportFqn[0].equals(exportFqn[0])) {
                    boolean formSerialized = result.serialized;
                    export(model, mdOwnerExportFqn[0], result);
                    result.serialized = formSerialized && result.serialized;
                    exportedFqns.add(mdOwnerExportFqn[0]);
                }
                if (isForm[0]) {
                    boolean expectFormFileChange = properties == null
                            || !FormSettings.touchesMdForm(properties)
                            || properties.size() > 1;
                    String verifyError = expectFormFileChange
                            ? FormWriteGateway.awaitAndVerifyFormExport(
                                    project, model, fqn, exportedFqns, beforeFormHash, formExpectedTokens)
                            : null;
                    if (verifyError != null) {
                        result.ok = false;
                        result.serialized = false;
                        result.message = "The model changed, but Form.form on disk was not verified: " + verifyError;
                        return result;
                    }
                    FormValidationSupport.afterFormWrite(project, model, fqn);
                } else if ("CommonModule".equals(kind)) {
                    FormValidationSupport.afterCommonModuleWrite(project, model, fqn);
                }
            }
            result.message = "Updated " + kind + " properties on " + fqn;
        } catch (RuntimeException failure) {
            result.ok = false;
            result.message = (result.applied ? "The model changed, but export failed: " : "Nothing written: ")
                    + GatewaySupport.describeCause(failure);
        }
        return result;
    }

    static void partitionCommonFormProperties(CommonForm commonForm, Form form, Map<String, Object> properties,
            Map<String, Object> mdProps, Map<String, Object> formProps) {
        if (properties == null || properties.isEmpty()) return;
        List<String> mdSupported = MetadataObjectProperties.supportedNames(commonForm);
        for (Map.Entry<String, Object> entry : properties.entrySet()) {
            if (mdSupported.contains(entry.getKey()) || form == null) {
                mdProps.put(entry.getKey(), entry.getValue());
            } else {
                formProps.put(entry.getKey(), entry.getValue());
            }
        }
    }

    private static Map<String, Change> updateMetadata(IBmTransaction tx, EObject object,
            Map<String, Object> properties, Version version, boolean apply) {
        return MetadataObjectProperties.update(tx, object, properties,
                spec -> new MetadataWriteGateway().typeDescriptionFor(tx, spec, version, false), version, apply);
    }

    public Result modifyExternalObject(String projectName, String fqn, Map<String, String> values, boolean apply) {
        return modifyProjectRoot(projectName, fqn, values, apply, false);
    }

    public Result modifyExtension(String projectName, Map<String, String> values, boolean apply) {
        return modifyProjectRoot(projectName, "Configuration", values, apply, true);
    }

    private Result modifyProjectRoot(String projectName, String fqn, Map<String, String> values, boolean apply,
            boolean extension) {
        Result result = new Result();
        result.project = projectName;
        result.fqn = fqn;
        try {
            if (fqn == null || fqn.isBlank()) throw new IllegalArgumentException("fqn is required");
            IProject project = project(projectName);
            if (extension && !isExtensionProject(project)) {
                throw new IllegalArgumentException("An EDT configuration extension project is required");
            }
            IBmModel model = model(project);
            var task = new AbstractBmTask<Map<String, Change>>("edt-bridge.projectRootSettings") {
                @Override public Map<String, Change> execute(IBmTransaction tx, IProgressMonitor monitor) {
                    EObject object = tx.getTopObjectByFqn(fqn);
                    if (extension) {
                        if (!(object instanceof Configuration configuration)) {
                            throw new IllegalArgumentException("Extension Configuration is not available");
                        }
                        return ExtensionProjectSettings.update(configuration, values, apply);
                    }
                    return ExternalObjectSettings.update(object instanceof MdObject md ? md : null,
                            fqn, values, apply);
                }
            };
            result.changes = apply ? model.execute(task) : model.executeReadonlyTask(task);
            result.applied = apply && !result.changes.isEmpty();
            if (result.applied) export(model, fqn, result);
            result.ok = true;
            result.plan = "Set " + result.changes.size() + " properties on " + fqn;
            result.message = result.changes.isEmpty() ? "The requested settings already match"
                    : apply ? "Updated properties on " + fqn : "dry-run: nothing written";
        } catch (RuntimeException failure) {
            result.ok = false;
            result.message = (result.applied ? "The model changed, but export failed: " : "Nothing written: ")
                    + GatewaySupport.describeCause(failure);
        }
        return result;
    }

    public Result updateSubsystem(String projectName, String fqn, List<String> add, List<String> remove,
            boolean force, boolean apply) {
        Result result = new Result(); result.project = projectName; result.fqn = fqn;
        try {
            IBmModel model = model(project(projectName));
            List<String> additions = add == null ? List.of() : List.copyOf(add);
            List<String> removals = remove == null ? List.of() : List.copyOf(remove);
            for (String name : additions) if (removals.contains(name)) {
                throw new IllegalArgumentException("An object cannot be both added and removed: " + name);
            }
            model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.subsystemContent.inspect") {
                @Override public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Subsystem subsystem = subsystem(tx, fqn);
                    List<MdObject> added = resolveMembers(tx, additions);
                    List<MdObject> removed = resolveMembers(tx, removals);
                    validateDisjoint(added, removed);
                    result.contentBefore = names(subsystem.getContent());
                    List<MdObject> after = new ArrayList<>(subsystem.getContent());
                    for (int i = 0; i < added.size(); i++) if (!contains(after, added.get(i))) {
                        after.add(added.get(i)); result.added.add(additions.get(i));
                    }
                    for (int i = 0; i < removed.size(); i++) if (remove(after, removed.get(i))) {
                        result.removed.add(removals.get(i));
                    }
                    result.contentAfter = names(after);
                    return null;
                }
            });
            result.ok = true;
            result.plan = "Subsystem " + fqn + ": add " + result.added.size() + ", remove " + result.removed.size();
            if (!apply || result.added.isEmpty() && result.removed.isEmpty()) {
                result.message = "dry-run or unchanged membership: nothing written";
                return result;
            }
            if (!result.removed.isEmpty() && !force) throw new IllegalArgumentException("force=true is required to remove subsystem members");
            model.execute(new AbstractBmTask<Object>("edt-bridge.subsystemContent.apply") {
                @Override public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Subsystem subsystem = subsystem(tx, fqn);
                    List<MdObject> added = resolveMembers(tx, additions);
                    List<MdObject> removed = resolveMembers(tx, removals);
                    validateDisjoint(added, removed);
                    List<MdObject> content = subsystem.getContent();
                    if (!force && removed.stream().anyMatch(object -> contains(content, object))) {
                        throw new IllegalArgumentException("force=true is required to remove subsystem members");
                    }
                    for (MdObject object : added) if (!contains(content, object)) content.add(object);
                    for (MdObject object : removed) remove(content, object);
                    return null;
                }
            });
            result.applied = true;
            String topFqn = topSubsystem(fqn);
            export(model, topFqn, result);
            result.message = "Updated subsystem membership: " + fqn;
        } catch (RuntimeException failure) {
            result.ok = false;
            result.message = (result.applied ? "The model changed, but export failed: " : "Nothing written: ")
                    + GatewaySupport.describeCause(failure);
        }
        return result;
    }

    private static void export(IBmModel model, String fqn, Result result) {
        IBmModelManager manager = ServiceAccess.get(IBmModelManager.class);
        var project = manager == null ? null : manager.getDtProject(model);
        result.serialized = project != null && manager.forceExport(project, fqn);
        if (!result.serialized) result.warning = "The model changed but serialization was not confirmed; inspect the working tree";
    }
    private static String topSubsystem(String fqn) {
        String[] parts = fqn == null ? new String[0] : fqn.split("\\.");
        return parts.length >= 2 ? parts[0] + "." + parts[1] : fqn;
    }
    static Subsystem subsystem(IBmTransaction tx, String fqn) {
        String[] segments = fqn == null ? new String[0] : fqn.split("\\.", -1);
        if (segments.length >= 3 && "Subsystem".equals(segments[0])) {
            boolean looksShorthand = segments.length % 2 != 0;
            if (!looksShorthand) {
                for (int i = 2; i < segments.length; i += 2) {
                    if (!"Subsystem".equals(segments[i])) {
                        looksShorthand = true;
                        break;
                    }
                }
            }
            if (looksShorthand) {
                List<String> names = new ArrayList<>();
                for (int i = 1; i < segments.length; i++) {
                    if (!"Subsystem".equals(segments[i]) && !segments[i].isBlank()) {
                        names.add(segments[i]);
                    }
                }
                if (names.size() >= 2) {
                    String suggested = "Subsystem." + String.join(".Subsystem.", names);
                    throw new IllegalArgumentException("Invalid Subsystem FQN: " + fqn
                            + " (nested subsystems repeat the prefix: use " + suggested + ")");
                }
            }
        }
        if (segments.length < 2 || segments.length % 2 != 0) throw new IllegalArgumentException("A complete Subsystem FQN is required");
        for (int i = 0; i < segments.length; i += 2) {
            if (!"Subsystem".equals(segments[i]) || segments[i + 1].isBlank()) {
                throw new IllegalArgumentException("Invalid Subsystem FQN: " + fqn);
            }
        }
        EObject object = tx.getTopObjectByFqn(fqn);
        if (object instanceof Subsystem subsystem) return subsystem;
        String[] parts = fqn.split("\\.");
        object = tx.getTopObjectByFqn(topSubsystem(fqn));
        for (int i = 2; object instanceof Subsystem && i + 1 < parts.length; i += 2) {
            if (!"Subsystem".equals(parts[i])) throw new IllegalArgumentException("Invalid nested subsystem FQN");
            String name = parts[i + 1];
            object = ((Subsystem) object).getSubsystems().stream().filter(s -> name.equals(s.getName())).findFirst().orElse(null);
        }
        if (!(object instanceof Subsystem subsystem)) throw new IllegalArgumentException("Subsystem not found: " + fqn);
        return subsystem;
    }
    private static List<MdObject> resolveMembers(IBmTransaction tx, List<String> fqns) {
        List<MdObject> objects = new ArrayList<>();
        for (String fqn : fqns) {
            EObject object = fqn == null ? null : tx.getTopObjectByFqn(fqn);
            if (!(object instanceof MdObject md) || object instanceof Subsystem || "Configuration".equals(object.eClass().getName())) {
                throw new IllegalArgumentException("Subsystem member must be an existing top metadata object: " + fqn);
            }
            objects.add(md);
        }
        return objects;
    }
    static void validateDisjoint(List<MdObject> added, List<MdObject> removed) {
        for (MdObject object : added) if (contains(removed, object)) {
            throw new IllegalArgumentException("An object cannot be both added and removed: " + object.getName());
        }
    }
    private static boolean same(MdObject left, MdObject right) {
        return left.getUuid() != null && right.getUuid() != null ? left.getUuid().equals(right.getUuid())
                : left.eClass() == right.eClass() && java.util.Objects.equals(left.getName(), right.getName());
    }
    private static boolean contains(List<MdObject> list, MdObject object) {
        return list.stream().anyMatch(item -> same(item, object));
    }
    private static boolean remove(List<MdObject> list, MdObject object) {
        return list.removeIf(item -> same(item, object));
    }
    private static List<String> names(List<MdObject> objects) {
        return objects.stream().map(o -> o.eClass().getName() + "." + o.getName()).toList();
    }
}
