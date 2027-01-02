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
import java.io.InputStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.function.Function;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import io.github.keyfire.edtbridge.core.ModuleFragment;
import io.github.keyfire.edtbridge.core.ExactTextReplacement;
import io.github.keyfire.edtbridge.core.SourceLines;
import io.github.keyfire.edtbridge.core.ModuleLineEnding;
import io.github.keyfire.edtbridge.core.ModuleOwnerFiles;
import io.github.keyfire.edtbridge.core.MetadataPaths;
import io.github.keyfire.edtbridge.core.BslPlacement;
import io.github.keyfire.edtbridge.core.UnreadableFiles;
import org.eclipse.core.resources.IFile;
import org.eclipse.core.resources.IFolder;
import org.eclipse.core.resources.IMarker;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.runtime.IStatus;
import org.eclipse.core.resources.IResource;
import org.eclipse.core.resources.IWorkspaceRoot;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.CoreException;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.core.runtime.NullProgressMonitor;
import org.eclipse.core.runtime.Platform;
import org.eclipse.emf.common.util.EMap;
import org.eclipse.emf.common.util.Enumerator;
import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EClassifier;
import org.eclipse.emf.ecore.EAttribute;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.eclipse.emf.ecore.resource.Resource;
import org.eclipse.emf.ecore.util.EcoreUtil;
import com._1c.g5.v8.dt.validation.marker.IMarkerManager;
import com._1c.g5.v8.dt.validation.marker.Marker;
import com._1c.g5.v8.dt.validation.marker.MarkerFilter;
import com._1c.g5.v8.dt.validation.marker.MarkerSeverity;
import org.eclipse.xtext.diagnostics.Severity;
import org.eclipse.xtext.nodemodel.ICompositeNode;
import org.eclipse.xtext.nodemodel.util.NodeModelUtils;
import org.eclipse.xtext.resource.EObjectAtOffsetHelper;
import org.eclipse.xtext.naming.QualifiedName;
import org.eclipse.xtext.resource.IEObjectDescription;
import org.eclipse.xtext.resource.IResourceFactory;
import org.eclipse.xtext.resource.XtextResource;
import org.eclipse.xtext.resource.XtextResourceSet;
import org.eclipse.xtext.util.CancelIndicator;
import org.eclipse.xtext.validation.CheckMode;
import org.eclipse.xtext.validation.IResourceValidator;
import org.eclipse.xtext.validation.Issue;
import org.osgi.framework.BundleContext;
import org.osgi.framework.FrameworkUtil;

import com._1c.g5.v8.bm.core.IBmCrossReference;
import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.bm.integration.AbstractBmTask;
import com._1c.g5.v8.bm.integration.IBmModel;
import com._1c.g5.v8.dt.bsl.common.IBslPreferences;
import com._1c.g5.v8.dt.bsl.model.FeatureAccess;
import com._1c.g5.v8.dt.bsl.model.Invocation;
import com._1c.g5.v8.dt.bsl.model.Module;
import com._1c.g5.v8.dt.bsl.resource.TypesComputer;
import com._1c.g5.v8.dt.core.model.IModelObjectFactory;
import com._1c.g5.v8.dt.core.operations.IProjectOperationApi;
import com._1c.g5.v8.dt.core.operations.ProjectPipelineJob;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import com._1c.g5.v8.dt.core.platform.IConfigurationProvider;
import com._1c.g5.v8.dt.core.platform.IDtProject;
import com._1c.g5.v8.dt.core.platform.IExtensionProject;
import com._1c.g5.v8.dt.core.platform.IExtensionProjectManager;
import com._1c.g5.v8.dt.core.platform.IExternalObjectProjectManager;
import com._1c.g5.v8.dt.core.platform.IV8Project;
import com._1c.g5.v8.dt.core.platform.IV8ProjectManager;
import com._1c.g5.v8.dt.platform.services.core.dump.IExternalObjectDumpSupport;
import com._1c.g5.v8.dt.platform.services.core.dump.IExternalObjectDumper;
import com._1c.g5.v8.dt.platform.services.core.infobases.IInfobaseAssociationManager;
import com._1c.g5.v8.dt.platform.services.core.infobases.IInfobaseManager;
import com._1c.g5.v8.dt.platform.services.core.infobases.InfobaseReferences;
import com._1c.g5.v8.dt.platform.services.core.infobases.sync.IInfobaseConfigurationChange;
import com._1c.g5.v8.dt.platform.services.core.infobases.sync.IInfobaseSynchronizationManager;
import com._1c.g5.v8.dt.platform.services.core.infobases.sync.IInfobaseUpdateCallback;
import com._1c.g5.v8.dt.platform.services.core.infobases.sync.IInfobaseUpdateConflictResolver;
import com._1c.g5.v8.dt.platform.services.core.infobases.sync.InfobaseConflictResolution;
import com._1c.g5.v8.dt.platform.services.model.InfobaseReference;
import com._1c.g5.v8.dt.platform.services.model.Section;
import com._1c.g5.v8.dt.platform.services.core.operations.CompoundOperationException;
import com._1c.g5.v8.dt.platform.services.core.operations.IInfobaseCreationOperation;
import com._1c.g5.v8.dt.platform.services.core.runtimes.IRuntimeInstallationManager;
import com._1c.g5.v8.dt.export.IExportOperation;
import com._1c.g5.v8.dt.export.IExportOperationFactory;
import com._1c.g5.wiring.ServiceProperties;
import com._1c.g5.v8.dt.platform.services.core.runtimes.environments.IResolvableRuntimeInstallation;
import com._1c.g5.v8.dt.platform.services.core.runtimes.environments.IResolvableRuntimeInstallationManager;
import com._1c.g5.v8.dt.platform.services.core.runtimes.environments.MatchingRuntimeNotFound;
import com._1c.g5.v8.dt.platform.services.model.AppArch;
import com._1c.g5.v8.dt.platform.services.model.CreateInfobaseArguments;
import com._1c.g5.v8.dt.platform.services.model.ModelFactory;
import com._1c.g5.v8.dt.platform.services.model.RuntimeInstallation;
import com._1c.g5.v8.dt.form.model.AbstractDataPath;
import com._1c.g5.v8.dt.form.model.Button;
import com._1c.g5.v8.dt.form.model.CommandHandler;
import com._1c.g5.v8.dt.form.model.CommandHandlerContainer;
import com._1c.g5.v8.dt.form.model.DataItem;
import com._1c.g5.v8.dt.form.model.Decoration;
import com._1c.g5.v8.dt.form.model.EventHandler;
import com._1c.g5.v8.dt.form.model.FieldExtInfo;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormAttribute;
import com._1c.g5.v8.dt.form.model.FormCommand;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.FormGroup;
import com._1c.g5.v8.dt.form.model.FormItem;
import com._1c.g5.v8.dt.form.model.FormItemContainer;
import com._1c.g5.v8.dt.form.model.FormParameter;
import com._1c.g5.v8.dt.form.model.InputFieldExtInfo;
import com._1c.g5.v8.dt.form.model.Titled;
import com._1c.g5.v8.dt.form.model.Table;
import com._1c.g5.v8.dt.form.model.Visible;
import com._1c.g5.v8.dt.form.model.EventHandlerContainer;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionConditionalAppearance;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionConditionalAppearanceItem;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionAppearanceField;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionFilter;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionFilterItem;
import com._1c.g5.v8.dt.dcs.model.settings.FilterItem;
import com._1c.g5.v8.dt.dcs.model.core.DataCompositionParameterValue;
import com._1c.g5.v8.dt.dcs.model.core.DataCompositionField;
import com._1c.g5.v8.dt.dcs.model.core.DataCompositionParameter;
import com._1c.g5.v8.dt.mcore.Event;
import com._1c.g5.v8.dt.mcore.NamedElement;
import com._1c.g5.v8.dt.metadata.mdclass.AbstractForm;
import com._1c.g5.v8.dt.metadata.mdclass.BasicForm;
import com._1c.g5.v8.dt.metadata.mdclass.CompatibilityMode;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.ConfigurationExtensionPurpose;
import com._1c.g5.v8.dt.platform.version.Version;
import com._1c.g5.v8.dt.mcore.DateFractions;
import com._1c.g5.v8.dt.mcore.DateQualifiers;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.McorePackage;
import com._1c.g5.v8.dt.mcore.NumberQualifiers;
import com._1c.g5.v8.dt.mcore.Type;
import com._1c.g5.v8.dt.mcore.util.Environments;
import com._1c.g5.v8.dt.mcore.StringQualifiers;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.mcore.TypeItem;
import com._1c.g5.v8.dt.mcore.util.McoreUtil;
import com._1c.g5.v8.dt.metadata.mdclass.BasicFeature;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassPackage;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.v8.dt.metadata.mdclass.util.MdProducedTypesUtil;
import com._1c.g5.v8.dt.metadata.mdtype.MdTypePackage;
import com._1c.g5.v8.dt.platform.IEObjectProvider;
import com._1c.g5.v8.dt.platform.version.IRuntimeVersionSupport;
import com._1c.g5.v8.dt.md.refactoring.core.IMdRefactoringService;
import com._1c.g5.v8.dt.refactoring.core.IRefactoring;
import com._1c.g5.v8.dt.refactoring.core.IRefactoringItem;
import com._1c.g5.v8.dt.refactoring.core.IRefactoringProblem;
import com._1c.g5.wiring.ServiceAccess;
import com.google.inject.Injector;

/**
 * BSL (1C:Enterprise script) operations over the live EDT model: query validation, go-to-definition,
 * module text, add/delete method, outgoing calls and structures, method references and symbol info.
 * The residual of the original model gateway after it was split into focused per-area gateways;
 * behaviour is unchanged.
 */
public final class BslGateway {




    /** One QL validation issue. */
    public static final class QueryIssue {
        public String severity; // ERROR | WARNING | INFO
        public String message;
        public String code;
        public Integer line;
        public Integer column;
        public Integer offset;
        public Integer length;
    }

    /** Result of {@link #validateQuery}. */
    public static final class QueryValidation {
        public boolean projectFound;
        public boolean valid;
        public int errorCount;
        public int warningCount;
        public List<QueryIssue> issues = new ArrayList<>();
        /** Name of the base configuration project when {@code projectName} is an extension project. */
        public String baseProject;
        /** Infrastructure-level failure (injector/parse); null when validation actually ran. */
        public String error;
    }

    /**
     * Validate a 1C query (QL) against the live metadata of {@code projectName}: syntax + semantics
     * (unknown tables/fields, type mismatches) via EDT's own QL validator. The transient query
     * resource is given a {@code platform:/resource/<project>/...ql} URI so the QL scope provider
     * resolves metadata for that project – it derives the project from the resource URI
     * (IResourceLookup), not from a file on disk (none is created; text is loaded from memory).
     */
    public QueryValidation validateQuery(String projectName, String queryText) {
        QueryValidation r = new QueryValidation();
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.error = "project not found or closed: " + projectName;
            return r;
        }
        r.projectFound = true;
        IV8ProjectManager pm = ServiceAccess.get(IV8ProjectManager.class);
        IV8Project v8 = (pm == null) ? null : pm.getProject(p);
        if (v8 instanceof IExtensionProject ext && ext.getParentProject() != null) {
            r.baseProject = ext.getParentProject().getName();
        }
        try {
            Injector injector = qlInjector();
            if (injector == null) {
                r.error = "QL services unavailable (EDT QL bundle not active)";
                return r;
            }
            IResourceFactory factory = injector.getInstance(IResourceFactory.class);
            XtextResourceSet resourceSet = injector.getInstance(XtextResourceSet.class);
            URI uri = URI.createURI("platform:/resource/" + projectName + "/__edt_bridge_query__.ql");
            XtextResource resource = (XtextResource) factory.createResource(uri);
            resourceSet.getResources().add(resource);
            byte[] bytes = (queryText == null ? "" : queryText).getBytes(StandardCharsets.UTF_8);
            resource.load(new ByteArrayInputStream(bytes), resourceSet.getLoadOptions());
            EcoreUtil.resolveAll(resource);
            IResourceValidator validator = injector.getInstance(IResourceValidator.class);
            List<Issue> issues = validator.validate(resource, CheckMode.ALL, CancelIndicator.NullImpl);
            for (Issue is : issues) {
                Severity sev = is.getSeverity();
                QueryIssue qi = new QueryIssue();
                qi.severity = (sev == null) ? "INFO" : sev.name();
                qi.message = is.getMessage();
                qi.code = is.getCode();
                qi.line = is.getLineNumber();
                qi.column = is.getColumn();
                qi.offset = is.getOffset();
                qi.length = is.getLength();
                if (sev == Severity.ERROR) {
                    r.errorCount++;
                } else if (sev == Severity.WARNING) {
                    r.warningCount++;
                }
                r.issues.add(qi);
            }
            r.valid = r.errorCount == 0;
        } catch (Throwable t) {
            // Reflective EDT-internal access: degrade to a clean error instead of breaking the handler.
            r.error = t.getClass().getSimpleName() + (t.getMessage() != null ? ": " + t.getMessage() : "");
        }
        return r;
    }

    /**
     * EDT's fully-wired Xtext language injector, taken from the language's UI activator via the
     * bundle's own class loader. The activator sits in an internal package, so we never compile
     * against it (no Require-Bundle on the UI plugin); reflection stays contained in this adapter.
     */
    private Injector languageInjector(String bundleId, String activatorClass, String language) throws Exception {
        return GatewaySupport.languageInjector(bundleId, activatorClass, language);
    }

    private Injector qlInjector() throws Exception {
        return languageInjector("com._1c.g5.v8.dt.ql.ui",
                "com._1c.g5.v8.dt.ql.ui.internal.QlActivator", "com._1c.g5.v8.dt.ql.Ql");
    }

    Injector bslInjector() throws Exception {
        return languageInjector("com._1c.g5.v8.dt.bsl.ui",
                "com._1c.g5.v8.dt.bsl.ui.internal.BslActivator", "com._1c.g5.v8.dt.bsl.Bsl");
    }

    /** A resolved go-to-definition target. */
    public static final class DefinitionResult {
        public boolean found;
        public String message;       // set when nothing was resolved
        public String targetType;    // EClass of the target (Method, ExplicitVariable, FormalParam, ...)
        public String targetName;    // symbol name, when the target is a named element
        public String ownerFqn;      // owning module's owner FQN (e.g. CommonModule.X), when resolvable
        public String uri;           // target resource URI
        public int line = -1;        // 1-based line of the target in its resource, -1 if unknown
        public boolean sameModule;   // target is in the same module as the position
    }

    /**
     * Resolve the definition of the symbol at a position in a BSL module: parse the module into a
     * transient Xtext resource under its real platform URI (so BSL scoping resolves the project's
     * symbols), then resolve the cross-referenced element at the offset and report the target.
     * {@code offsetArg} < 0 means derive the offset from 1-based {@code line}/{@code column}.
     */
    public DefinitionResult goToDefinition(String projectName, String modulePath, int line, int column, int offsetArg) {
        DefinitionResult r = new DefinitionResult();
        try {
            BslContext ctx = loadBsl(projectName, modulePath, line, column, offsetArg);
            if (ctx.error != null) {
                r.message = ctx.error;
                return r;
            }
            EObjectAtOffsetHelper helper = ctx.injector.getInstance(EObjectAtOffsetHelper.class);
            EObject target = helper.resolveCrossReferencedElementAt(ctx.resource, ctx.offset);
            if (target == null) {
                r.message = "no reference at this position";
                return r;
            }
            if (target.eIsProxy()) {
                r.message = "reference is unresolved at this position";
                return r;
            }
            r.found = true;
            r.targetType = target.eClass().getName();
            if (target instanceof NamedElement) {
                r.targetName = ((NamedElement) target).getName();
            }
            EObject c = target;
            while (c != null && !(c instanceof Module)) {
                c = c.eContainer();
            }
            if (c instanceof Module) {
                EObject owner = ((Module) c).getOwner();
                if (owner instanceof MdObject) {
                    r.ownerFqn = fqnOf((MdObject) owner);
                }
            }
            Resource targetResource = target.eResource();
            r.uri = (targetResource != null) ? String.valueOf(targetResource.getURI()) : null;
            r.sameModule = (targetResource == ctx.resource);
            ICompositeNode node = NodeModelUtils.getNode(target);
            if (node != null) {
                r.line = node.getStartLine();
            }
        } catch (Throwable t) {
            r.message = t.getClass().getSimpleName() + (t.getMessage() != null ? ": " + t.getMessage() : "");
        }
        return r;
    }

    // ---- BSL module text + methods ---------------------------------------------------

    /** A procedure/function in a module: signature parts. */
    public static final class BslMethod {
        public String name;
        public String kind;          // "Procedure" | "Function"
        public boolean export;
        public int line;
        public List<String> params = new ArrayList<>();   // "Знач Имя" / "Имя = Значение"
    }

    /** Result of {@link #moduleText}. */
    public static final class ModuleTextResult {
        public boolean found;
        public String fqn;
        public String modulePath;                 // resolved workspace-relative .bsl path
        public List<String> availableModules = new ArrayList<>(); // when ambiguous: candidate .bsl in the folder
        public List<BslMethod> methods = new ArrayList<>();
        public String text;                       // whole module, or one method's text when 'method' is given
        public String sourceHash;
        public int totalLines;
        public boolean textTruncated;
        public boolean includeMethods = true;     // echo: false = the procedure/function catalogue was skipped
        public boolean permissionDenied;
        public String message;
    }

    public static final int MODULE_TEXT_CAP = 200_000;

    /**
     * BSL source of a module/method from the live workspace. Resolve the module either by
     * {@code modulePath} (workspace-relative .bsl) directly, or by {@code fqn} (+ optional
     * {@code moduleType} like ObjectModule/ManagerModule; forms and common modules resolve to Module.bsl).
     * Returns the procedure/function list with signatures and the source text – of the whole module, or of
     * a single {@code method} when given. When a top object has several module files and none is selected,
     * returns the candidates in {@code availableModules}.
     */
    public ModuleTextResult moduleText(String projectName, String fqn, String moduleType,
            String method, String modulePath, boolean includeMethods) {
        return moduleText(projectName, fqn, moduleType, method, modulePath, includeMethods,
                1, Integer.MAX_VALUE, MODULE_TEXT_CAP);
    }

    public ModuleTextResult moduleText(String projectName, String fqn, String moduleType,
            String method, String modulePath, boolean includeMethods, int startLine, int endLine, int maxChars) {
        ModuleTextResult r = new ModuleTextResult();
        r.fqn = fqn;
        r.includeMethods = includeMethods;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        String relPath = modulePath;
        if (relPath == null || relPath.isBlank()) {
            relPath = resolveModulePath(p, fqn, moduleType, r);
            if (relPath == null && r.availableModules.isEmpty()) {
                // Newly created/overwritten module files on disk may not yet be visible in Eclipse's resource tree.
                try {
                    p.refreshLocal(IResource.DEPTH_INFINITE, null);
                } catch (CoreException ignored) {
                }
                r.message = null;
                relPath = resolveModulePath(p, fqn, moduleType, r);
            }
            if (relPath == null) {
                return r; // message / availableModules already set
            }
        }
        IFile file = p.getFile(relPath);
        if (!file.exists()) {
            try {
                p.refreshLocal(IResource.DEPTH_INFINITE, null);
            } catch (CoreException ignored) {
            }
            file = p.getFile(relPath);
        }
        java.nio.file.Path diskPath = file.getLocation() != null
                ? file.getLocation().toFile().toPath()
                : (p.getLocation() != null ? p.getLocation().toFile().toPath().resolve(relPath) : null);
        UnreadableFiles.Entry unreadable = UnreadableFiles.inspectFile(diskPath, relPath);
        if (unreadable != null) {
            r.modulePath = relPath;
            r.permissionDenied = true;
            r.message = UnreadableFiles.describe(unreadable);
            return r;
        }
        if (!file.exists()) {
            r.message = "module file not found: " + relPath;
            return r;
        }
        r.modulePath = relPath;
        try {
            String fullText = readText(file);
            r.sourceHash = ExactTextReplacement.hash(fullText);
            var source = SourceLines.read(fullText, startLine, endLine, maxChars);
            r.totalLines = source.totalLines();
            r.found = true;
            if (method == null) {
                r.text = source.text();
                r.textTruncated = source.truncated();
                if (!includeMethods) {
                    return r;
                }
            }
            BslContext ctx = loadBsl(projectName, relPath, -1, -1, 0);
            if (ctx.error != null || ctx.resource == null) {
                // Still return the raw text even if parsing failed.
                r.found = true;
                r.text = source.text();
                r.textTruncated = source.truncated();
                r.message = "parsed methods unavailable (" + ctx.error + "); returning raw text";
                return r;
            }
            Module module = null;
            for (EObject e : ctx.resource.getContents()) {
                if (e instanceof Module) {
                    module = (Module) e;
                    break;
                }
            }
            r.found = true;
            EObject methodEObj = null;
            List<String> names = new ArrayList<>();
            if (module != null) {
                for (com._1c.g5.v8.dt.bsl.model.Method m : module.allMethods()) {
                    names.add(m.getName());
                    if (includeMethods) {
                        BslMethod bm = new BslMethod();
                        bm.name = m.getName();
                        bm.kind = (m instanceof com._1c.g5.v8.dt.bsl.model.Function) ? "Function" : "Procedure";
                        bm.export = m.isExport();
                        for (com._1c.g5.v8.dt.bsl.model.FormalParam fp : m.getFormalParams()) {
                            String ps = (fp.isByValue() ? "Знач " : "") + fp.getName()
                                    + (fp.getDefaultValue() != null ? " = ..." : "");
                            bm.params.add(ps);
                        }
                        ICompositeNode mn = NodeModelUtils.getNode(m);
                        if (mn != null) {
                            bm.line = mn.getStartLine();
                        }
                        r.methods.add(bm);
                    }
                    if (method != null && method.equalsIgnoreCase(m.getName())) {
                        methodEObj = m;
                    }
                }
            }
            if (method != null) {
                if (methodEObj == null) {
                    // Without the catalogue the caller has no list to pick the right name from.
                    r.message = "method not found in module: " + method + similarNames(names, method);
                    return r;
                }
                ICompositeNode node = NodeModelUtils.getNode(methodEObj);
                var methodSource = SourceLines.read(node != null ? node.getText().strip() : fullText,
                        1, Integer.MAX_VALUE, maxChars);
                r.text = methodSource.text();
                r.textTruncated = methodSource.truncated();
            }
        } catch (Exception ex) {
            UnreadableFiles.Entry after = UnreadableFiles.inspectAfterFailure(diskPath, relPath, ex);
            if (after != null) {
                r.permissionDenied = true;
                r.message = UnreadableFiles.describe(after);
            } else {
                r.message = "module text failed: " + ex.getClass().getSimpleName()
                        + (ex.getMessage() != null ? ": " + ex.getMessage() : "");
            }
        }
        return r;
    }

    /** Up to ten method names that contain the requested one or are contained in it, for a refusal. */
    static String similarNames(List<String> names, String method) {
        String wanted = method.toLowerCase(java.util.Locale.ROOT);
        List<String> similar = new ArrayList<>();
        for (String name : names) {
            String candidate = name.toLowerCase(java.util.Locale.ROOT);
            if ((candidate.contains(wanted) || wanted.contains(candidate)) && similar.size() < 10) {
                similar.add(name);
            }
        }
        return similar.isEmpty() ? "; the module has " + names.size() + " methods, pass includeMethods=true for the list"
                : "; similar names: " + String.join(", ", similar);
    }

    public static final class AddMethodResult {
        public boolean ok;
        public boolean applied;
        public boolean applyPending;
        public String modulePath;
        public boolean moduleFound;
        public boolean moduleFileMissing;
        public boolean moduleFileCreated;
        public String methodName;        // parsed from the spliced model
        public String methodKind;        // Procedure | Function
        public Boolean export;
        public Boolean nameAvailable;    // false when the name already exists in the module
        public boolean valid;            // methodText is exactly one method AND the spliced module parses clean
        public String region;            // requested region (echo)
        public Boolean regionFound;
        public boolean regionCreated;
        public boolean serverBlock;      // requested
        public Boolean serverBlockFound;
        public String previousMethod;
        public String nextMethod;
        public String insertAfter;       // anchor description (method name / region header / <end of module>)
        public int insertLine = -1;      // 1-based line of the inserted method in the spliced text
        public String preview;           // text snippet around the insertion (dry-run)
        public String plan;
        public String hint;
        public String message;
    }

    /**
     * Add a new procedure/function to a module's BSL. Model-guided text splice:
     * parse the module, resolve the insertion offset from the node model (a named {@code region}, the server
     * {@code #Если Сервер} block, or after the last method), splice the caller's {@code methodText} and
     * validate by RE-PARSING the result – the tool refuses to write anything that does not parse cleanly,
     * adds not exactly one method, or duplicates an existing name. Dry-run unless {@code apply} is true.
     * Additive (a new method is non-breaking) – no force. Token + EDITABLE are enforced by the server/caller.
     */
    public AddMethodResult addMethod(String projectName, String fqn, String moduleType, String modulePath,
            String methodText, String region, Boolean serverBlockArg, boolean apply) {
        return addMethod(projectName, fqn, moduleType, modulePath, methodText, region,
                serverBlockArg, null, null, apply);
    }

    public AddMethodResult addMethod(String projectName, String fqn, String moduleType, String modulePath,
            String methodText, String region, Boolean serverBlockArg, String beforeMethod,
            String afterMethod, boolean apply) {
        return addMethod(projectName, fqn, moduleType, modulePath, methodText, region, false,
                serverBlockArg, beforeMethod, afterMethod, apply);
    }

    public AddMethodResult addMethod(String projectName, String fqn, String moduleType, String modulePath,
            String methodText, String region, boolean createRegion, Boolean serverBlockArg, String beforeMethod,
            String afterMethod, boolean apply) {
        AddMethodResult r = new AddMethodResult();
        if (beforeMethod != null && afterMethod != null) {
            r.message = "beforeMethod and afterMethod are mutually exclusive";
            return r;
        }
        r.region = (region != null && !region.isBlank()) ? region : null;
        boolean serverBlock = Boolean.TRUE.equals(serverBlockArg);
        r.serverBlock = serverBlock;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        String relPath = modulePath;
        if (relPath == null || relPath.isBlank()) {
            ModuleTextResult shim = new ModuleTextResult();
            relPath = resolveModulePath(p, fqn, moduleType, shim);
            if (relPath == null) {
                r.message = shim.message;
                return r;
            }
        }
        IFile file = p.getFile(relPath);
        boolean missingModule = !file.exists();
        r.moduleFileMissing = missingModule;
        r.modulePath = relPath;
        if (methodText == null || methodText.isBlank()) {
            r.message = "methodText is required";
            return r;
        }
        String detached = ModuleOwnerFiles.problem(relPath, sibling -> p.getFile(sibling).exists());
        if (detached != null) {
            r.message = "refused: " + detached;
            return r;
        }
        String dirty = dirtyEditorMessage(file);
        if (dirty != null) {
            r.message = dirty;
            return r;
        }
        try {
            if (missingModule) requireEmptyModuleOwner(p, fqn, moduleType, r.modulePath);
            String fullText = missingModule ? "" : readText(file);
            // A module without lines yet takes the line break of its owner's metadata files.
            String eol = ModuleLineEnding.choose(fullText, relPath, path -> fileHead(p, path),
                    () -> preferredLineSeparator(p));

            // 1) parse the original module; refuse to edit a module that does not already parse cleanly.
            BslContext ctx0 = loadBslText(projectName, relPath, fullText);
            if (ctx0.error != null || ctx0.resource == null) {
                r.message = "cannot parse target module: " + ctx0.error;
                return r;
            }
            if (!ctx0.resource.getErrors().isEmpty()) {
                r.message = "target module has parse errors; refusing to edit a non-parsing module ("
                        + firstError(ctx0.resource) + ")";
                return r;
            }
            Module module0 = firstModule(ctx0.resource);
            if (module0 == null) {
                r.message = "no BSL module parsed from " + relPath;
                return r;
            }
            r.moduleFound = true;
            java.util.Set<String> baseline = new java.util.HashSet<>();
            int baselineCount = 0;
            for (com._1c.g5.v8.dt.bsl.model.Method m : module0.allMethods()) {
                baseline.add(m.getName().toLowerCase());
                baselineCount++;
            }

            String normalized = normalizeEol(methodText.strip(), eol);
            Insertion insertion;
            String textToInsert = normalized;
            try {
                insertion = insertion(module0, fullText, r.region, serverBlock, beforeMethod, afterMethod);
                r.regionFound = r.region == null ? null : Boolean.TRUE;
            } catch (IllegalArgumentException missingRegion) {
                if (createRegion && r.region != null
                        && missingRegion.getMessage() != null
                        && missingRegion.getMessage().startsWith("region not found:")
                        && !r.region.contains("/")) {
                    insertion = insertionForNewRegion(module0, fullText, serverBlock, beforeMethod, afterMethod);
                    boolean russian = usesRussianRegionSyntax(fullText, normalized);
                    String openKw = russian ? "#Область " : "#Region ";
                    String closeKw = russian ? "#КонецОбласти" : "#EndRegion";
                    textToInsert = openKw + r.region + eol + eol + normalized + eol + eol + closeKw;
                    r.regionFound = Boolean.FALSE;
                    r.regionCreated = true;
                } else {
                    throw missingRegion;
                }
            }
            r.serverBlockFound = serverBlock ? Boolean.TRUE : null;
            r.previousMethod = insertion.point.previousMethod();
            r.nextMethod = insertion.point.nextMethod();
            r.insertAfter = r.previousMethod == null ? "<scope start>" : r.previousMethod;
            int insertPos = insertion.point.offset();
            String block = insertionBlock(fullText, insertPos, textToInsert, eol);
            String spliced = fullText.substring(0, insertPos) + block + fullText.substring(insertPos);

            // 3) safety invariant: the spliced module must re-parse cleanly and add exactly one method.
            BslContext ctx1 = loadBslText(projectName, relPath, spliced);
            if (ctx1.error != null || ctx1.resource == null) {
                r.message = "spliced module failed to parse: " + ctx1.error;
                return r;
            }
            Module module1 = firstModule(ctx1.resource);
            if (module1 == null || !ctx1.resource.getErrors().isEmpty()) {
                r.valid = false;
                r.message = "refused: the result would not parse cleanly (bad methodText or insertion point). "
                        + firstError(ctx1.resource);
                return r;
            }
            // Identify the inserted method by node position inside the spliced block.
            int blockStart = insertPos;
            int blockEnd = insertPos + block.length();
            com._1c.g5.v8.dt.bsl.model.Method added = null;
            int newCount = 0;
            for (com._1c.g5.v8.dt.bsl.model.Method m : module1.allMethods()) {
                newCount++;
                ICompositeNode mn = NodeModelUtils.getNode(m);
                if (added == null && mn != null && mn.getOffset() >= blockStart && mn.getOffset() < blockEnd) {
                    added = m;
                }
            }
            if (newCount != baselineCount + 1 || added == null) {
                r.valid = false;
                r.message = "refused: methodText must be exactly one BSL procedure/function (parsed "
                        + (newCount - baselineCount) + " new methods)";
                return r;
            }
            r.methodName = added.getName();
            r.methodKind = (added instanceof com._1c.g5.v8.dt.bsl.model.Function) ? "Function" : "Procedure";
            r.export = Boolean.valueOf(added.isExport());
            boolean dup = baseline.contains(added.getName().toLowerCase());
            r.nameAvailable = Boolean.valueOf(!dup);
            if (dup) {
                r.valid = false;
                r.message = "refused: method '" + added.getName()
                        + "' already exists in the module (add is not replace)";
                return r;
            }
            r.valid = true;
            ICompositeNode addedNode = NodeModelUtils.getNode(added);
            r.insertLine = (addedNode != null) ? addedNode.getStartLine() : -1;
            r.preview = previewAround(spliced, blockStart, blockEnd);
            r.plan = "Insert " + r.methodKind + " " + r.methodName + (Boolean.TRUE.equals(r.export) ? " (Export)" : "")
                    + " after " + r.insertAfter + " in " + relPath
                    + (r.region != null ? (r.regionCreated ? " [create region " + r.region + "]" : " [region " + r.region + "]") : "")
                    + (serverBlock ? " [server block]" : "")
                    + (missingModule ? " [create the empty owner's module file]" : "");
            if (isFormModulePath(relPath, fqn) && isStandardFormEventName(r.methodName)) {
                r.hint = "Method name '" + r.methodName + "' matches a standard form event; adding the BSL procedure "
                        + "alone does not bind it in Form.form. Call edt_add_form_handler to wire the event handler.";
            }

            if (!apply) {
                r.ok = true;
                r.applyPending = true;
                r.message = "dry-run: validated, nothing written. Re-call with apply=true to write.";
                return r;
            }

            // 4) apply – atomic file write; EDT re-reads the .bsl on its next model access.
            if (missingModule) {
                createFirstModuleFile(p, fqn, moduleType, file, spliced, r);
            } else {
                file.setContents(new ByteArrayInputStream(spliced.getBytes(StandardCharsets.UTF_8)),
                        true, true, new NullProgressMonitor());
            }
            r.applied = true;
            r.ok = true;
            r.message = "method added to " + relPath;
            return r;
        } catch (Exception e) {
            if (e instanceof IllegalArgumentException && e.getMessage() != null) {
                if (e.getMessage().contains("region")) r.regionFound = Boolean.FALSE;
                if (e.getMessage().contains("server preprocessor")) r.serverBlockFound = Boolean.FALSE;
            }
            r.message = "add method failed: " + e.getClass().getSimpleName()
                    + (e.getMessage() != null ? ": " + e.getMessage() : "");
            return r;
        }
    }

    private static final java.util.Set<String> STANDARD_FORM_EVENT_NAMES = java.util.Set.of(
            "присозданиинасервере", "oncreateatserver",
            "приоткрытии", "onopen",
            "передзакрытием", "beforeclose",
            "призакрытии", "onclose",
            "причтениинасервере", "onreadatserver",
            "передзаписью", "beforewrite",
            "передзаписьюнасервере", "beforewriteatserver",
            "призаписинасервере", "onwriteatserver",
            "послезаписи", "afterwrite",
            "послезаписинасервере", "afterwriteatserver",
            "обработкаоповещения", "notificationprocessing",
            "обработкавыбора", "choiceprocessing",
            "приповторномоткрытии", "onreopen",
            "обновлениеотображения", "refreshdisplay",
            "обработкапроверкизаполнениянасервере", "fillcheckprocessingatserver");

    private static boolean isFormModulePath(String relPath, String fqn) {
        if (fqn != null && (fqn.contains(".Form.") || fqn.startsWith("CommonForm."))) {
            return true;
        }
        if (relPath == null) {
            return false;
        }
        String norm = relPath.replace('\\', '/');
        return (norm.contains("/Forms/") || norm.contains("/CommonForms/")) && norm.endsWith("/Module.bsl");
    }

    private static boolean isStandardFormEventName(String methodName) {
        return methodName != null
                && STANDARD_FORM_EVENT_NAMES.contains(methodName.toLowerCase(java.util.Locale.ROOT));
    }

    private static boolean usesRussianRegionSyntax(String fullText, String methodText) {
        if (fullText != null) {
            if (fullText.contains("#Область") || fullText.contains("#область")) return true;
            if (fullText.contains("#Region") || fullText.contains("#region")) return false;
        }
        if (methodText != null) {
            for (int i = 0; i < methodText.length(); i++) {
                char ch = methodText.charAt(i);
                if ((ch >= 'А' && ch <= 'я') || ch == 'Ё' || ch == 'ё') {
                    return true;
                }
            }
        }
        return false;
    }

    /** Result of {@link #replaceFragment}. */
    public static final class FragmentResult {
        public boolean ok, applied, applyPending, valid;
        public String modulePath, sourceHash, resultHash, oldText, newText, preview, plan, message;
        public List<FragmentPreview> previews;
        public int line;
        public int methodsBefore = -1, methodsAfter = -1;
    }

    public record FragmentPreview(int line, String preview) {}

    /**
     * Replace one exact fragment of a module's text - directives, module variables, regions, the
     * text no method tool reaches. The fragment must occur once; the result must parse cleanly.
     * Dry-run returns the hashes; apply needs the current sourceHash as {@code expectedHash}.
     */
    public FragmentResult replaceFragment(String projectName, String fqn, String moduleType, String modulePath,
            String oldText, String newText, String expectedHash, boolean apply) {
        return replaceFragments(projectName, fqn, moduleType, modulePath,
                List.of(new ModuleFragment.Change(oldText, newText)), expectedHash, apply, false);
    }

    /** As {@link #replaceFragment}, for several fragments applied together and parsed once. */
    public FragmentResult replaceFragments(String projectName, String fqn, String moduleType, String modulePath,
            List<ModuleFragment.Change> changes, String expectedHash, boolean apply) {
        return replaceFragments(projectName, fqn, moduleType, modulePath, changes, expectedHash, apply, true);
    }

    private FragmentResult replaceFragments(String projectName, String fqn, String moduleType, String modulePath,
            List<ModuleFragment.Change> changes, String expectedHash, boolean apply, boolean batch) {
        FragmentResult r = new FragmentResult();
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        String relPath = modulePath;
        if (relPath == null || relPath.isBlank()) {
            ModuleTextResult shim = new ModuleTextResult();
            relPath = resolveModulePath(p, fqn, moduleType, shim);
            if (relPath == null) {
                r.message = shim.message;
                return r;
            }
        }
        r.modulePath = relPath;
        String detached = ModuleOwnerFiles.problem(relPath, sibling -> p.getFile(sibling).exists());
        if (detached != null) {
            r.message = "refused: " + detached;
            return r;
        }
        IFile file = p.getFile(relPath);
        if (!file.exists()) {
            r.message = "module file not found: " + relPath + "; create the first method with edt_add_method";
            return r;
        }
        return replaceFragmentsInFile(file, r, changes, expectedHash, apply, batch,
                text -> loadBslText(projectName, r.modulePath, text));
    }

    FragmentResult replaceFragmentsInFile(IFile file, FragmentResult r, List<ModuleFragment.Change> changes,
            String expectedHash, boolean apply, boolean batch, Function<String, BslContext> parse) {
        String relPath = r.modulePath;
        try {
            String fullText = readText(file);
            r.sourceHash = ExactTextReplacement.hash(fullText);
            if (expectedHash != null && !expectedHash.isBlank() && !r.sourceHash.equalsIgnoreCase(expectedHash)) {
                r.message = "refused: source hash mismatch. Read the module or repeat the dry-run";
                return r;
            }
            BslContext before = parse.apply(fullText);
            if (before.error != null || before.resource == null || !before.resource.getErrors().isEmpty()) {
                r.message = "refused: the module does not parse cleanly now ("
                        + (before.error != null ? before.error : firstError(before.resource)) + ")";
                return r;
            }
            Module module0 = firstModule(before.resource);
            r.methodsBefore = module0 == null ? 0 : module0.allMethods().size();
            List<FragmentPreview> previews = new ArrayList<>();
            ModuleFragment.Edit edit = ModuleFragment.replaceAll(fullText, changes, step -> {
                int offset = step.offset();
                String preview = previewAround(step.result(), offset, offset + step.newText().length());
                previews.add(new FragmentPreview(step.line(), preview));
            });
            r.line = edit.line();
            r.oldText = edit.oldText();
            r.newText = edit.newText();
            BslContext after = parse.apply(edit.result());
            if (after.error != null || after.resource == null || !after.resource.getErrors().isEmpty()) {
                r.message = "refused: the module would not parse after the replacement ("
                        + (after.error != null ? after.error : firstError(after.resource)) + ")";
                return r;
            }
            Module module1 = firstModule(after.resource);
            r.methodsAfter = module1 == null ? 0 : module1.allMethods().size();
            r.valid = true;
            r.resultHash = ExactTextReplacement.hash(edit.result());
            if (batch) {
                r.previews = List.copyOf(previews);
            } else {
                r.preview = previews.get(0).preview();
            }
            r.plan = (changes.size() == 1 ? "Replace the fragment at line " + r.line
                    : "Apply " + changes.size() + " replacements, the first at line " + r.line) + " of " + relPath
                    + (r.methodsBefore != r.methodsAfter
                            ? " (methods " + r.methodsBefore + " -> " + r.methodsAfter + ")" : "");
            if (!apply) {
                r.ok = true;
                r.applyPending = true;
                r.message = "dry-run: validated, nothing written. Re-call with apply=true and expectedHash="
                        + r.sourceHash;
                return r;
            }
            if (expectedHash == null || expectedHash.isBlank()) {
                r.message = "apply requires expectedHash: sourceHash from edt_module_text or a dry-run";
                return r;
            }
            file.setContents(new ByteArrayInputStream(edit.result().getBytes(StandardCharsets.UTF_8)),
                    true, true, new NullProgressMonitor());
            r.applied = true;
            r.ok = true;
            r.message = "fragment replaced in " + relPath + "; check it with edt_project_errors";
            return r;
        } catch (Exception e) {
            r.message = "replace fragment failed: " + e.getClass().getSimpleName()
                    + (e.getMessage() != null ? ": " + e.getMessage() : "");
            return r;
        }
    }

    /** A missing source file may initialize an empty, typed module slot of an existing owner. */
    static boolean isEmptyModuleSlot(EObject owner, String moduleFile) {
        return emptyModuleSlotProblem(owner, moduleFile) == null;
    }

    static String emptyModuleSlotProblem(EObject owner, String moduleFile) {
        return emptyModuleSlotProblem(owner, moduleFile, null);
    }

    static String emptyModuleSlotProblem(EObject owner, String moduleFile, URI canonicalMissingResource) {
        if (owner == null) return "module owner was not found in the BM model";
        if (!(owner instanceof MdObject) && !(owner instanceof AbstractForm)) return "unsupported owner type: " + owner.eClass().getName();
        if (owner.eIsProxy()) return "module owner is an unresolved proxy: " + ((org.eclipse.emf.ecore.InternalEObject) owner).eProxyURI();
        if (moduleFile == null || !moduleFile.matches("[A-Za-z][A-Za-z0-9]*\\.bsl")) return "unsupported module file name: " + moduleFile;
        String stem = moduleFile.substring(0, moduleFile.length() - 4);
        String property = Character.toLowerCase(stem.charAt(0)) + stem.substring(1);
        EStructuralFeature slot = owner.eClass().getEStructuralFeature(property);
        if (!(slot instanceof EReference reference)) return "module slot is absent or not a reference: " + property;
        if (!com._1c.g5.v8.dt.bsl.model.BslPackage.Literals.MODULE.isSuperTypeOf(reference.getEReferenceType())) {
            return "unsupported module slot type: " + reference.getEReferenceType().getName();
        }
        Object original = owner.eGet(slot, false);
        if (original instanceof Module rawModule) {
            String originalSource = moduleSourceStateProblem(rawModule);
            if (originalSource != null) return originalSource;
            if (canonicalMissingResource != null && rawModule.eIsProxy()) {
                URI address = ((org.eclipse.emf.ecore.InternalEObject) rawModule).eProxyURI();
                if (!isCanonicalMissingModule(owner, moduleFile, address, canonicalMissingResource)) {
                    return "module slot proxy does not match the owner's canonical module source: " + address;
                }
            }
        }
        // Resolve only after preserving and checking the original reference and its source state.
        Object existing = owner.eGet(slot, true);
        if (existing == null) return null;
        if (!(existing instanceof Module module)) return "unexpected module value type: " + existing.getClass().getName();
        String sourceProblem = moduleSourceStateProblem(module);
        if (sourceProblem != null) return sourceProblem;
        if (module.eIsProxy()) {
            URI proxyUri = ((org.eclipse.emf.ecore.InternalEObject) module).eProxyURI();
            if (isCanonicalMissingModule(owner, moduleFile, proxyUri, canonicalMissingResource)) {
                Resource resource = owner.eResource();
                String cached = cachedModuleResourceProblem(resource == null ? null : resource.getResourceSet(),
                        canonicalMissingResource, null);
                return cached;
            }
            return "module slot is an unresolved proxy: " + proxyUri;
        }
        return null;
    }

    /**
     * True when an unresolved module proxy points exactly at the owner's absent canonical file:
     * the same platform resource, the root fragment and the owner's own folder. Typed slots of any
     * metadata object qualify (ObjectModule, ManagerModule, ...); a common module keeps its folder check.
     */
    static boolean isCanonicalMissingModule(EObject owner, String moduleFile, URI proxy, URI expected) {
        if (moduleFile == null || expected == null || !expected.isPlatformResource() || expected.query() != null
                || expected.fragment() != null || proxy == null || !proxy.isPlatformResource()
                || proxy.query() != null || !"/0".equals(proxy.fragment())) return false;
        String path = expected.toPlatformString(true);
        if (!path.equals(proxy.trimFragment().toPlatformString(true)) || !path.endsWith("/" + moduleFile)) return false;
        if (owner instanceof com._1c.g5.v8.dt.metadata.mdclass.CommonModule common) {
            return "Module.bsl".equals(moduleFile) && common.getName() != null && !common.getName().isBlank()
                    && path.endsWith("/CommonModules/" + common.getName() + "/Module.bsl");
        }
        if (owner instanceof MdObject md) {
            return md.getName() != null && !md.getName().isBlank()
                    && path.endsWith("/" + md.getName() + "/" + moduleFile);
        }
        // A form module lives next to its form; the caller already matched the canonical path of its owner.
        return owner instanceof AbstractForm && "Module.bsl".equals(moduleFile);
    }

    private static String moduleSourceStateProblem(Module module) {
        if (!module.eContents().isEmpty()) {
            List<String> contents = new ArrayList<>();
            for (EReference containment : module.eClass().getEAllContainments()) {
                if (!module.eIsSet(containment)) continue;
                Object value = module.eGet(containment, false);
                int count = value instanceof Collection<?> ? ((Collection<?>) value).size() : value == null ? 0 : 1;
                if (count > 0) contents.add(containment.getName() + "=" + count + "(derived="
                        + containment.isDerived() + ",transient=" + containment.isTransient() + ")");
                if (contents.size() >= 12) break;
            }
            return "module contains model state: " + String.join(", ", contents);
        }
        ICompositeNode node = NodeModelUtils.getNode(module);
        return node == null || node.getText().isBlank() ? null : "module contains source text (" + node.getText().length() + " characters)";
    }

    static String moduleBufferProblem(String text, boolean dirty) {
        if (text == null) return "canonical module text buffer is unavailable";
        if (dirty) return "canonical module has a dirty text buffer; save or close the editor first";
        return text.isBlank() ? null : "canonical module has nonempty buffered source";
    }

    static String cachedModuleResourceProblem(org.eclipse.emf.ecore.resource.ResourceSet resources,
            URI canonical, URI physical) {
        if (resources == null) return null;
        for (Resource resource : new ArrayList<>(resources.getResources())) {
            URI address = resource.getURI();
            if (address == null || !(address.trimFragment().equals(canonical)
                    || physical != null && address.trimFragment().equals(physical))) continue;
            String problem = cachedModuleSourceProblem(resource);
            if (problem != null) return problem;
        }
        return null;
    }

    static String cachedModuleSourceProblem(Resource resource) {
        if (resource == null) return "canonical module editor AST is unavailable";
        if (resource instanceof XtextResource xtext && xtext.getParseResult() != null) {
            if (xtext.getParseResult().hasSyntaxErrors()) return "canonical module has cached parse errors";
            ICompositeNode root = xtext.getParseResult().getRootNode();
            if (root != null && !root.getText().isBlank()) return "canonical module has nonempty cached source";
        }
        for (EObject object : new ArrayList<>(resource.getContents())) {
            if (!(object instanceof Module module)) return "canonical module has an unsupported cached AST";
            if (module.eIsProxy()) return "canonical module has an unresolved cached AST";
            String problem = moduleSourceStateProblem(module);
            if (problem != null) return "cached " + problem;
        }
        return null;
    }

    private static void requireNoBufferedModuleSource(IFile file) {
        var manager = org.eclipse.core.filebuffers.FileBuffers.getTextFileBufferManager();
        if (manager == null) throw new IllegalArgumentException("text-buffer services unavailable; cannot initialize a missing module");
        var workspaceBuffer = manager.getTextFileBuffer(file.getFullPath(), org.eclipse.core.filebuffers.LocationKind.IFILE);
        requireEmptyModuleBuffer(workspaceBuffer);
        if (file.getLocation() != null) {
            var locationBuffer = manager.getTextFileBuffer(file.getLocation(), org.eclipse.core.filebuffers.LocationKind.LOCATION);
            if (locationBuffer != workspaceBuffer) requireEmptyModuleBuffer(locationBuffer);
        }
    }

    private static void requireEmptyModuleBuffer(org.eclipse.core.filebuffers.ITextFileBuffer buffer) {
        if (buffer == null) return;
        var document = buffer.getDocument();
        String problem = moduleBufferProblem(document == null ? null : document.get(), buffer.isDirty());
        if (problem == null && document instanceof org.eclipse.xtext.ui.editor.model.IXtextDocument xtext) {
            problem = xtext.readOnly(resource -> cachedModuleSourceProblem(resource));
        }
        if (problem != null) throw new IllegalArgumentException(problem);
    }

    private void requireEmptyModuleOwner(IProject project, String fqn, String moduleType, String path) {
        if (fqn == null || fqn.isBlank()) {
            throw new IllegalArgumentException("module file not found; provide the existing owner's fqn to initialize its empty module");
        }
        ModuleTextResult resolved = new ModuleTextResult();
        String canonical = resolveModulePath(project, fqn, moduleType, resolved);
        if (canonical == null || !canonical.equals(path.replace('\\', '/'))) {
            throw new IllegalArgumentException("a missing modulePath must equal the existing owner's canonical module path");
        }
        IFile file = project.getFile(canonical);
        if (!file.getParent().exists()) {
            throw new IllegalArgumentException("the module owner's source folder is absent: the owner is not"
                    + " part of this project yet. In an extension, adopt it first with edt_adopt_object"
                    + " (a form: Document.Order.Form.DocumentForm); in a configuration, export the existing object");
        }
        if (moduleType != null && !moduleType.isBlank()
                && !file.getName().equals(moduleType + ".bsl")) {
            throw new IllegalArgumentException("moduleType does not match the owner's module file");
        }
        IBmModelManager manager = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = manager == null ? null : manager.getModel(project);
        if (model == null) throw new IllegalArgumentException("no BM model for project: " + project.getName());
        var provider = FormWriteGateway.coreService(com._1c.g5.v8.dt.core.platform.IDerivedDataManagerProvider.class);
        var derived = provider == null ? null : provider.get(project);
        if (model.isDisposed() || manager.isLocked(project) || derived == null || !derived.isAllComputed()) {
            throw new IllegalArgumentException("the project model is not ready; retry after modelReady=true before initializing its module file");
        }
        // Document locks are acquired outside the BM read transaction to avoid inverse lock ordering.
        requireNoBufferedModuleSource(file);
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.firstMethod.owner") {
            @Override public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                EObject owner = moduleOwner(tx, fqn);
                if (file.exists()) throw new IllegalArgumentException("module file appeared while checking its owner; retry");
                URI expected = URI.createPlatformResourceURI(file.getFullPath().toPortableString(), true);
                URI physical = file.getLocationURI() == null ? null : URI.createURI(file.getLocationURI().toASCIIString());
                Resource ownerResource = owner == null ? null : owner.eResource();
                String problem = cachedModuleResourceProblem(ownerResource == null ? null : ownerResource.getResourceSet(), expected, physical);
                if (problem == null) problem = emptyModuleSlotProblem(owner, file.getName(), expected);
                if (problem != null) throw new IllegalArgumentException(problem + ": " + fqn);
                return null;
            }
        });
        requireNoBufferedModuleSource(file);
    }

    static String normalizeModuleOwnerFqn(String fqn) {
        if (fqn == null) return null;
        String[] parts = fqn.split("\\.", -1);
        if (parts.length == 5 && "Form".equals(parts[2]) && "Form".equals(parts[4])
                || parts.length == 3 && "CommonForm".equals(parts[0]) && "Form".equals(parts[2])) {
            return fqn.substring(0, fqn.length() - ".Form".length());
        }
        return fqn;
    }

    private static EObject moduleOwner(IBmTransaction transaction, String fqn) {
        String canonical = normalizeModuleOwnerFqn(fqn);
        String[] segments = canonical.split("\\.", -1);
        if (segments.length != 2 && !(segments.length == 4 && "Form".equals(segments[2]))) return null;
        for (String segment : segments) if (segment.isBlank()) return null;
        EObject owner = transaction.getTopObjectByFqn(fqn);
        if (owner == null && !canonical.equals(fqn)) owner = transaction.getTopObjectByFqn(canonical);
        if (owner != null) return moduleOwnerContent(owner);
        if (segments.length == 2) return null;
        owner = transaction.getTopObjectByFqn(canonical + ".Form");
        if (owner != null) return moduleOwnerContent(owner);
        EObject parent = transaction.getTopObjectByFqn(segments[0] + "." + segments[1]);
        EStructuralFeature forms = parent == null ? null : parent.eClass().getEStructuralFeature("forms");
        Object children = forms == null ? null : parent.eGet(forms);
        if (children instanceof Iterable<?>) {
            for (Object child : (Iterable<?>) children) {
                if (child instanceof NamedElement named && segments[3].equals(named.getName())) return moduleOwnerContent(named);
            }
        }
        return null;
    }

    private static EObject moduleOwnerContent(EObject owner) {
        return owner instanceof BasicForm basic ? basic.getForm() : owner;
    }

    private void createFirstModuleFile(IProject project, String fqn, String moduleType, IFile file,
            String text, AddMethodResult result) {
        IBmModelManager manager = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = manager == null ? null : manager.getModel(project);
        IDtProject dtProject = model == null ? null : manager.getDtProject(model);
        IProjectOperationApi operations = ServiceAccess.get(IProjectOperationApi.class);
        if (operations == null || dtProject == null) {
            throw new IllegalStateException("exclusive EDT project operation unavailable; cannot initialize a module file");
        }
        operations.performExclusiveOperation(() -> {
            requireEmptyModuleOwner(project, fqn, moduleType, result.modulePath);
            if (file.exists()) throw new IllegalStateException("module file appeared after planning; retry without overwriting it");
            try {
                file.create(new ByteArrayInputStream(text.getBytes(StandardCharsets.UTF_8)), false, new NullProgressMonitor());
                result.moduleFileCreated = true;
                result.applied = true;
            } catch (CoreException failure) {
                throw new IllegalStateException(failure);
            }
        }, ProjectPipelineJob.BUILD, new NullProgressMonitor(), dtProject);
    }

    // ---- Phase 2 write – delete a BSL method from a module --------------------------------------------

    /** Cap for {@link DeleteMethodResult#deletedText} (recovery payload, not a transport for huge modules). */
    private static final int DELETED_TEXT_CAP = 40_000;

    /** Result of {@link #deleteMethod}. */
    public static final class DeleteMethodResult {
        public boolean ok;
        public boolean applied;
        public boolean applyPending;
        public String modulePath;
        public boolean moduleFound;
        public boolean methodFound;
        public String methodName;        // actual-case name from the model
        public String methodKind;        // Procedure | Function
        public Boolean export;
        public boolean valid;            // the module without the method re-parses clean, exactly one method gone
        public boolean forced;
        public int lineFrom = -1;        // 1-based method lines in the ORIGINAL text
        public int lineTo = -1;
        public String deletedText;       // the exact removed text (recovery: paste it back to restore)
        public boolean deletedTextTruncated;
        public String preview;           // text around the seam after removal
        public String plan;
        public String message;
    }

    /**
     * Delete a procedure/function from a module's BSL – the inverse of {@link #addMethod}. Model-guided
     * text cut: locate the {@code Method} node by name, cut its exact node range plus the ADJACENT leading
     * doc-comment lines and the blank separation above (comments separated by a blank line are preserved),
     * and validate by RE-PARSING – refuse any result that does not parse cleanly or removes anything but
     * exactly this one method. Dry-run unless {@code apply}; deleting code is destructive and (for an
     * exported method) breaking for consumers, so an apply additionally requires {@code force=true}.
     * Token + EDITABLE are the server/caller's gates.
     */
    public DeleteMethodResult deleteMethod(String projectName, String fqn, String moduleType, String modulePath,
            String methodName, boolean apply, boolean force) {
        DeleteMethodResult r = new DeleteMethodResult();
        r.forced = force;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        String relPath = modulePath;
        if (relPath == null || relPath.isBlank()) {
            ModuleTextResult shim = new ModuleTextResult();
            relPath = resolveModulePath(p, fqn, moduleType, shim);
            if (relPath == null) {
                r.message = shim.message;
                return r;
            }
        }
        IFile file = p.getFile(relPath);
        if (!file.exists()) {
            r.message = "module file not found: " + relPath;
            return r;
        }
        r.modulePath = relPath;
        if (methodName == null || methodName.isBlank()) {
            r.message = "methodName is required";
            return r;
        }
        String dirty = dirtyEditorMessage(file);
        if (dirty != null) {
            r.message = dirty;
            return r;
        }
        try {
            String fullText = readText(file);

            // 1) parse the original module; refuse to edit a module that does not already parse cleanly.
            BslContext ctx0 = loadBslText(projectName, relPath, fullText);
            if (ctx0.error != null || ctx0.resource == null) {
                r.message = "cannot parse target module: " + ctx0.error;
                return r;
            }
            if (!ctx0.resource.getErrors().isEmpty()) {
                r.message = "target module has parse errors; refusing to edit a non-parsing module ("
                        + firstError(ctx0.resource) + ")";
                return r;
            }
            Module module0 = firstModule(ctx0.resource);
            if (module0 == null) {
                r.message = "no BSL module parsed from " + relPath;
                return r;
            }
            r.moduleFound = true;

            // 2) locate the method by name (BSL names are case-insensitive) via the MODEL, never a regex.
            java.util.Set<String> baseline = new java.util.HashSet<>();
            com._1c.g5.v8.dt.bsl.model.Method target = null;
            int matches = 0;
            int baselineCount = 0;
            for (com._1c.g5.v8.dt.bsl.model.Method m : module0.allMethods()) {
                baseline.add(m.getName().toLowerCase());
                baselineCount++;
                if (methodName.equalsIgnoreCase(m.getName())) {
                    matches++;
                    target = m;
                }
            }
            if (target == null) {
                r.methodFound = false;
                r.message = "method not found in module: " + methodName;
                return r;
            }
            if (matches > 1) {
                r.methodFound = true;
                r.message = "refused: " + matches + " methods named '" + methodName
                        + "' in the module (ambiguous); fix the module first";
                return r;
            }
            r.methodFound = true;
            r.methodName = target.getName();
            r.methodKind = (target instanceof com._1c.g5.v8.dt.bsl.model.Function) ? "Function" : "Procedure";
            r.export = Boolean.valueOf(target.isExport());
            ICompositeNode mn = NodeModelUtils.getNode(target);
            if (mn == null) {
                r.message = "no node model for method " + r.methodName;
                return r;
            }
            r.lineFrom = mn.getStartLine();
            r.lineTo = mn.getEndLine();

            // 3) cut range: the method node [totalOffset, endOffset) – i.e. the method PLUS its leading
            //    hidden tokens (the blank separation above and the adjacent doc comments), which makes
            //    the delete the exact byte inverse of addMethod's "eol+eol+text" splice. Two guards keep
            //    content that only LOOKS attached: (a) a trailing same-line comment of the previous
            //    statement stays on its line; (b) comments separated from the method by a blank line
            //    (e.g. the module header) stay – the cut then starts after the LAST blank line.
            int sigStart = mn.getOffset();
            int cutEnd = mn.getEndOffset();
            int cutStart = mn.getTotalOffset();
            int firstNl = fullText.indexOf('\n', cutStart);
            if (firstNl >= 0 && firstNl < sigStart && !fullText.substring(cutStart, firstNl).isBlank()) {
                cutStart = firstNl + 1;   // (a) keep the previous line's trailing comment
            }
            boolean nonWsAbove = false;
            int lastBlankEnd = -1;
            for (int pos = cutStart; pos < sigStart; ) {
                int nl = fullText.indexOf('\n', pos);
                int end = (nl < 0 || nl >= sigStart) ? sigStart : nl + 1;
                if (fullText.substring(pos, end).isBlank()) {
                    if (nonWsAbove) {
                        lastBlankEnd = end;
                    }
                } else {
                    nonWsAbove = true;
                }
                pos = end;
            }
            if (lastBlankEnd > 0) {
                cutStart = lastBlankEnd;  // (b) keep the separated comment block + its blank line
            }
            String removed = fullText.substring(cutStart, cutEnd);
            String spliced = fullText.substring(0, cutStart) + fullText.substring(cutEnd);

            // 4) safety invariant: the module without the method must re-parse cleanly and lose exactly
            //    this one method (every other name still present).
            BslContext ctx1 = loadBslText(projectName, relPath, spliced);
            if (ctx1.error != null || ctx1.resource == null) {
                r.message = "module without the method failed to parse: " + ctx1.error;
                return r;
            }
            Module module1 = firstModule(ctx1.resource);
            if (module1 == null || !ctx1.resource.getErrors().isEmpty()) {
                r.valid = false;
                r.message = "refused: the result would not parse cleanly (the method's node range is not "
                        + "self-contained). " + firstError(ctx1.resource);
                return r;
            }
            java.util.Set<String> after = new java.util.HashSet<>();
            int newCount = 0;
            for (com._1c.g5.v8.dt.bsl.model.Method m : module1.allMethods()) {
                after.add(m.getName().toLowerCase());
                newCount++;
            }
            java.util.Set<String> expected = new java.util.HashSet<>(baseline);
            expected.remove(r.methodName.toLowerCase());
            if (newCount != baselineCount - 1 || !after.equals(expected)) {
                r.valid = false;
                r.message = "refused: the cut would not remove exactly the one method '" + r.methodName
                        + "' (before " + baselineCount + ", after " + newCount + ")";
                return r;
            }
            r.valid = true;
            r.deletedText = removed;
            if (r.deletedText.length() > DELETED_TEXT_CAP) {
                r.deletedText = r.deletedText.substring(0, DELETED_TEXT_CAP);
                r.deletedTextTruncated = true;
            }
            r.preview = previewAround(spliced, cutStart, cutStart);
            String exportWarn = Boolean.TRUE.equals(r.export)
                    ? " WARNING: exported method – deleting it breaks consumers; check callers via "
                            + "edt_find_references (method mode) and prefer deprecation."
                    : "";
            r.plan = "Delete " + r.methodKind + " " + r.methodName
                    + (Boolean.TRUE.equals(r.export) ? " (Export)" : "") + " from " + relPath
                    + " [lines " + r.lineFrom + "-" + r.lineTo + "]";

            if (!apply) {
                r.ok = true;
                r.applyPending = true;
                r.message = "dry-run: validated, nothing deleted. Re-call with apply=true AND force=true "
                        + "to delete." + exportWarn;
                return r;
            }
            if (!force) {
                r.message = "apply refused: deleting a method is destructive; pass force=true (the owner's "
                        + "explicit override) to delete." + exportWarn;
                return r;
            }

            // 5) apply – atomic file write; EDT re-reads the .bsl on its next model access.
            file.setContents(new ByteArrayInputStream(spliced.getBytes(StandardCharsets.UTF_8)),
                    true, true, new NullProgressMonitor());
            r.applied = true;
            r.ok = true;
            r.message = "method " + r.methodName + " deleted from " + relPath + "." + exportWarn;
            return r;
        } catch (Exception e) {
            r.message = "delete method failed: " + e.getClass().getSimpleName()
                    + (e.getMessage() != null ? ": " + e.getMessage() : "");
            return r;
        }
    }

    static Module firstModule(XtextResource res) {
        for (EObject e : res.getContents()) {
            if (e instanceof Module) {
                return (Module) e;
            }
        }
        return null;
    }

    static String firstError(XtextResource res) {
        return (res == null || res.getErrors().isEmpty()) ? "" : String.valueOf(res.getErrors().get(0).getMessage());
    }

    /** Parse {@code text} as the BSL module at {@code modulePath} into a transient resource (real URI for scoping). */
    BslContext loadBslText(String projectName, String modulePath, String text) {
        BslContext ctx = new BslContext();
        try {
            Injector injector = bslInjector();
            if (injector == null) {
                ctx.error = "BSL services unavailable (EDT BSL bundle not active)";
                return ctx;
            }
            IResourceFactory factory = injector.getInstance(IResourceFactory.class);
            XtextResourceSet resourceSet = injector.getInstance(XtextResourceSet.class);
            URI uri = URI.createURI("platform:/resource/" + projectName + "/" + modulePath);
            XtextResource resource = (XtextResource) factory.createResource(uri);
            resourceSet.getResources().add(resource);
            resource.load(new ByteArrayInputStream(text.getBytes(StandardCharsets.UTF_8)), resourceSet.getLoadOptions());
            EcoreUtil.resolveAll(resource);
            ctx.injector = injector;
            ctx.resource = resource;
        } catch (Exception e) {
            ctx.error = e.getClass().getSimpleName() + (e.getMessage() != null ? ": " + e.getMessage() : "");
        }
        return ctx;
    }

    /** Select one server condition from parsed literals, independently of source language. */
    private static EObject findServerIf(Module module) {
        EObject selected = null;
        for (java.util.Iterator<EObject> iterator = module.eAllContents(); iterator.hasNext();) {
            EObject element = iterator.next();
            if (!(element instanceof com._1c.g5.v8.dt.bsl.model.IfPreprocessor)) continue;
            var part = ((com._1c.g5.v8.dt.bsl.model.IfPreprocessor) element).getIfPart();
            EObject predicate = part == null ? null : part.getPredicate();
            if (predicate == null) continue;
            boolean server = isServerLiteral(predicate);
            for (var conditions = predicate.eAllContents(); conditions.hasNext();) {
                server |= isServerLiteral(conditions.next());
            }
            if (server) {
                if (selected != null) throw new IllegalArgumentException("ambiguous server preprocessor block");
                selected = element;
            }
        }
        return selected;
    }

    private static boolean isServerLiteral(EObject expression) {
        return expression instanceof com._1c.g5.v8.dt.bsl.model.PreprocessorLiteralExpression
                && ((com._1c.g5.v8.dt.bsl.model.PreprocessorLiteralExpression) expression).getTypeLiteral()
                == com._1c.g5.v8.dt.bsl.model.PreprocessorLiteralExpressionType.SERVER;
    }

    static final class Insertion {
        final BslPlacement.Point point;
        Insertion(BslPlacement.Point point) { this.point = point; }
    }

    static Insertion insertion(Module module, String text, String region, boolean serverBlock,
            String before, String after) {
        int[] scope = resolveInsertionScope(module, text, serverBlock);
        List<BslPlacement.Member> methods = collectMethodMembers(module, text);
        return new Insertion(BslPlacement.choose(text.length(), regionRanges(module, text), methods,
                scope[0], scope[1], region, before, after));
    }

    static Insertion insertionForNewRegion(Module module, String text, boolean serverBlock,
            String before, String after) {
        int[] scope = resolveInsertionScope(module, text, serverBlock);
        List<BslPlacement.Member> methods = collectMethodMembers(module, text);
        return new Insertion(BslPlacement.chooseForNewRegion(text.length(), regionRanges(module, text), methods,
                scope[0], scope[1], before, after));
    }

    private static int[] resolveInsertionScope(Module module, String text, boolean serverBlock) {
        int scopeStart = 0;
        int scopeEnd = text.length();
        if (serverBlock) {
            EObject serverIf = findServerIf(module);
            if (!(serverIf instanceof com._1c.g5.v8.dt.bsl.model.IfPreprocessor)) {
                throw new IllegalArgumentException("server preprocessor block not found in module");
            }
            var part = ((com._1c.g5.v8.dt.bsl.model.IfPreprocessor) serverIf).getIfPart();
            ICompositeNode node = NodeModelUtils.getNode(part);
            if (node == null) throw new IllegalArgumentException("server block has no node range");
            int nl = text.indexOf('\n', node.getOffset());
            scopeStart = nl < 0 ? node.getOffset() : nl + 1;
            scopeEnd = node.getEndOffset();
        }
        return new int[] {scopeStart, scopeEnd};
    }

    private static List<BslPlacement.Member> collectMethodMembers(Module module, String text) {
        List<BslPlacement.Member> methods = new ArrayList<>();
        for (var method : module.allMethods()) {
            int[] range = methodRange(method, text);
            methods.add(new BslPlacement.Member(method.getName(), range[0], range[1]));
        }
        return methods;
    }

    /** Region bounds come from parser tokens; itemAfter is outside the region despite AST containment. */
    static List<BslPlacement.Region> regionRanges(Module module, String text) {
        List<BslPlacement.Region> result = new ArrayList<>();
        java.util.ArrayDeque<Object[]> stack = new java.util.ArrayDeque<>();
        var root = NodeModelUtils.getNode(module);
        if (root == null) throw new IllegalArgumentException("module has no node range");
        for (var leaf : root.getLeafNodes()) {
            if (leaf.isHidden()) continue;
            String token = leaf.getText().replace(" ", "").replace("\t", "");
            if (token.equalsIgnoreCase("#Region") || token.equalsIgnoreCase("#Область")) {
                int nl = text.indexOf('\n', leaf.getEndOffset());
                stack.push(new Object[] {leaf.getOffset(), nl < 0 ? leaf.getEndOffset() : nl + 1, null});
            } else if (token.equalsIgnoreCase("#EndRegion") || token.equalsIgnoreCase("#КонецОбласти")) {
                if (stack.isEmpty()) throw new IllegalArgumentException("unbalanced region tokens");
                Object[] start = stack.pop();
                if (start[2] == null) throw new IllegalArgumentException("region has no name");
                int offset = (Integer) start[0];
                boolean insideMethod = false;
                for (var method : module.allMethods()) {
                    var mn = NodeModelUtils.getNode(method);
                    if (mn != null && mn.getOffset() <= offset && offset < mn.getEndOffset()) {
                        insideMethod = true;
                        break;
                    }
                }
                if (!insideMethod) {
                    int endLineOffset = lineEndOffset(text, leaf.getEndOffset());
                    result.add(new BslPlacement.Region((String) start[2], offset,
                            (Integer) start[1], leaf.getOffset(), endLineOffset));
                }
            } else if (!stack.isEmpty() && stack.peek()[2] == null) {
                stack.peek()[2] = leaf.getText();
            }
        }
        if (!stack.isEmpty()) throw new IllegalArgumentException("unbalanced region tokens");
        return result;
    }

    private static int lineEndOffset(String text, int from) {
        int i = Math.min(Math.max(0, from), text.length());
        while (i < text.length()) {
            char c = text.charAt(i);
            if (c == '\r' || c == '\n') {
                break;
            }
            i++;
        }
        return i;
    }

    /** Include attached documentation, pragmas and the final line comment without taking other code. */
    static int[] methodRange(com._1c.g5.v8.dt.bsl.model.Method method, String text) {
        ICompositeNode node = NodeModelUtils.getNode(method);
        if (node == null) throw new IllegalArgumentException("method has no node range: " + method.getName());
        int start = node.getOffset();
        for (var pragma : method.getPragmas()) {
            var pn = NodeModelUtils.getNode(pragma);
            if (pn != null) start = Math.min(start, pn.getOffset());
        }
        int lineStart = text.lastIndexOf('\n', Math.max(0, start - 1)) + 1;
        // Earlier code on the same physical line belongs to the module or a neighbor.
        if (text.substring(lineStart, start).isBlank()) {
            start = lineStart;
            while (start > 0) {
                int previous = text.lastIndexOf('\n', Math.max(0, start - 2)) + 1;
                if (!text.substring(previous, start).stripLeading().startsWith("//")) break;
                start = previous;
            }
        }
        int end = node.getEndOffset();
        int nl = text.indexOf('\n', end);
        int lineEnd = nl < 0 ? text.length() : nl;
        String tail = text.substring(end, lineEnd).strip();
        if (tail.isEmpty() || tail.startsWith("//")) end = lineEnd > 0 && text.charAt(lineEnd - 1) == '\r' ? lineEnd - 1 : lineEnd;
        return new int[] {start, end};
    }

    static String insertionBlock(String text, int position, String method, String eol) {
        return io.github.keyfire.edtbridge.core.BslPlacement.block(text, position, method, eol);
    }

    /** The first bytes of a project file, read from disk, or {@code null} when it is absent or unreadable. */
    static byte[] fileHead(IProject project, String relativePath) {
        org.eclipse.core.runtime.IPath location = project.getFile(relativePath).getLocation();
        java.nio.file.Path path = location == null ? null : location.toFile().toPath();
        if (path == null || !java.nio.file.Files.isRegularFile(path)) {
            return null;
        }
        try (InputStream input = java.nio.file.Files.newInputStream(path)) {
            return input.readNBytes(4096);
        } catch (java.io.IOException unreadable) {
            return null;
        }
    }

    /**
     * The line delimiter EDT's preferences give a new file of the project: the project's setting, then the
     * workspace's, then the system's line separator.
     */
    static String preferredLineSeparator(IProject project) {
        var service = Platform.getPreferencesService();
        String value = service == null ? null : service.getString(Platform.PI_RUNTIME, Platform.PREF_LINE_SEPARATOR,
                null, new org.eclipse.core.runtime.preferences.IScopeContext[] {
                    new org.eclipse.core.resources.ProjectScope(project),
                    org.eclipse.core.runtime.preferences.InstanceScope.INSTANCE});
        return value != null ? value : System.lineSeparator();
    }

    private static String normalizeEol(String s, String eol) {
        String lf = s.replace("\r\n", "\n").replace("\r", "\n");
        return "\n".equals(eol) ? lf : lf.replace("\n", eol);
    }

    private static String previewAround(String text, int from, int to) {
        int a = Math.max(0, from - 80);
        int b = Math.min(text.length(), to + 40);
        return b - a > 1200 ? text.substring(a, a + 1200) + " ..." : text.substring(a, b);
    }


    private static final java.util.Set<String> KNOWN_MODULE_SUFFIXES = java.util.Set.of(
            "ObjectModule", "ManagerModule", "RecordSetModule", "ValueManagerModule",
            "CommandModule", "SessionModule", "ManagedApplicationModule", "OrdinaryApplicationModule",
            "ExternalConnectionModule", "Module");

    /** Resolve an FQN (+ optional moduleType) to a workspace-relative .bsl path; lists candidates if ambiguous. */
    String resolveModulePath(IProject p, String fqn, String moduleType, ModuleTextResult r) {
        fqn = normalizeModuleOwnerFqn(fqn);
        if (fqn == null || fqn.isBlank()) {
            r.message = "provide fqn or modulePath";
            return null;
        }
        String effectiveModuleType = moduleType;
        // Accept shorthand Owner.Name.ManagerModule (or ObjectModule/RecordSetModule/...) when moduleType is omitted.
        String[] rawSegments = fqn.trim().split("\\.");
        if (rawSegments.length == 3 && MetadataPaths.objectFolder(fqn) == null
                && MetadataPaths.objectFolder(rawSegments[0] + "." + rawSegments[1]) != null) {
            for (String suffix : KNOWN_MODULE_SUFFIXES) {
                if (suffix.equalsIgnoreCase(rawSegments[2])) {
                    fqn = rawSegments[0] + "." + rawSegments[1];
                    if (effectiveModuleType == null || effectiveModuleType.isBlank()) {
                        effectiveModuleType = suffix;
                    }
                    break;
                }
            }
        }
        // Where the sources sit follows from the FQN alone – that part lives in MetadataPaths and is
        // unit-tested without EDT. Only what needs the workspace stays here.
        String relative = MetadataPaths.objectFolder(fqn);
        if (relative == null) {
            String[] s = fqn.trim().split("\\.");
            if (s.length >= 4 && "Form".equalsIgnoreCase(s[s.length - 2])) {
                r.message = "unsupported owner type for a form: " + s[0];
            } else if (s.length == 3 && MetadataPaths.objectFolder(s[0] + "." + s[1]) != null) {
                r.message = "cannot parse fqn: " + fqn
                        + " (for a form use " + s[0] + "." + s[1] + ".Form." + s[2]
                        + "; for an object/manager module pass fqn=\"" + s[0] + "." + s[1]
                        + "\" with moduleType=\"ManagerModule\" or \"ObjectModule\")";
            } else if (s.length == 2) {
                r.message = "unsupported object type: " + s[0] + " (pass modulePath directly)";
            } else {
                r.message = "cannot parse fqn: " + fqn + " (pass modulePath directly)";
            }
            return null;
        }
        // src root: EDT projects keep sources under "src/"; fall back to project root.
        String folder = (p.getFolder("src").exists() ? "src/" : "") + relative;
        if (MetadataPaths.hasSingleModule(fqn)) {
            return folder + "/" + MetadataPaths.SINGLE_MODULE_FILE;
        }
        // A top object can have several module files. Pick by moduleType, else list candidates.
        if (effectiveModuleType != null && !effectiveModuleType.isBlank()) {
            return folder + "/" + effectiveModuleType + ".bsl";
        }
        IFolder f = p.getFolder(folder);
        if (f.exists()) {
            try {
                for (org.eclipse.core.resources.IResource m : f.members()) {
                    if (m instanceof IFile && m.getName().endsWith(".bsl")) {
                        r.availableModules.add(m.getName().replace(".bsl", ""));
                    }
                }
            } catch (CoreException ignored) {
                // fall through
            }
        }
        if (r.availableModules.size() == 1) {
            return folder + "/" + r.availableModules.get(0) + ".bsl";
        }
        r.message = r.availableModules.isEmpty()
                ? "no .bsl modules in " + folder
                : "several modules – pass moduleType (one of: " + String.join(", ", r.availableModules) + ")";
        return null;
    }

    // ---- Outgoing calls (call-graph one level out) -------------------------------------------------

    /** Default ExtAPI-layer module prefix (the service programmatic interface). */
    private static final String DEFAULT_EXTAPI_PREFIX = "ПрограммныйИнтерфейсСервиса";

    /** A distinct outgoing call from the analysed scope: {@code qualifier.method}, with site count. */
    public static final class OutgoingCall {
        public String qualifier;   // the module/object before the dot (null = local call within the module)
        public String method;
        public int count;          // number of call sites
        public int firstLine;
        public boolean extApi;     // qualifier matches the ExtAPI-layer prefix
    }

    /** Result of {@link #outgoingCalls}. */
    public static final class OutgoingCallsResult {
        public boolean found;
        public String fqn;
        public String modulePath;
        public String scope;       // "module" or the method name
        public boolean truncated;
        public List<OutgoingCall> calls = new ArrayList<>();
        public String message;
    }

    private static final int OUTGOING_CAP = 1000;

    /**
     * The methods CALLED BY a module or a single method – the reverse of
     * {@link #getReferences} (which gives inbound refs). Parses the BSL via the Xtext model and walks
     * invocation expressions, aggregating distinct {@code qualifier.method} call targets with a site
     * count, and flagging calls through the ExtAPI layer ({@code extApiPrefix}, default
     * {@code ПрограммныйИнтерфейсСервиса}). Resolve the module by {@code fqn} (+ {@code moduleType}) or
     * {@code modulePath}; optionally restrict to one {@code method}.
     */
    public OutgoingCallsResult outgoingCalls(String projectName, String fqn, String moduleType,
            String method, String modulePath, String extApiPrefix) {
        OutgoingCallsResult r = new OutgoingCallsResult();
        r.fqn = fqn;
        String prefix = (extApiPrefix == null || extApiPrefix.isBlank()) ? DEFAULT_EXTAPI_PREFIX : extApiPrefix;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        String relPath = modulePath;
        if (relPath == null || relPath.isBlank()) {
            ModuleTextResult mt = new ModuleTextResult();
            relPath = resolveModulePath(p, fqn, moduleType, mt);
            if (relPath == null) {
                r.message = mt.message;
                return r;
            }
        }
        r.modulePath = relPath;
        r.scope = (method == null || method.isBlank()) ? "module" : method;
        try {
            BslContext ctx = loadBsl(projectName, relPath, -1, -1, 0);
            if (ctx.error != null || ctx.resource == null) {
                r.message = "parse failed: " + ctx.error;
                return r;
            }
            Module module = null;
            for (EObject e : ctx.resource.getContents()) {
                if (e instanceof Module) {
                    module = (Module) e;
                    break;
                }
            }
            if (module == null) {
                r.message = "no BSL module parsed";
                return r;
            }
            EObject root = module;
            if (method != null && !method.isBlank()) {
                root = null;
                for (com._1c.g5.v8.dt.bsl.model.Method m : module.allMethods()) {
                    if (method.equalsIgnoreCase(m.getName())) {
                        root = m;
                        break;
                    }
                }
                if (root == null) {
                    r.message = "method not found: " + method;
                    return r;
                }
            }
            r.found = true;
            // Aggregate distinct qualifier.method targets.
            Map<String, OutgoingCall> agg = new java.util.LinkedHashMap<>();
            for (java.util.Iterator<EObject> it = root.eAllContents(); it.hasNext();) {
                EObject e = it.next();
                if (!(e instanceof com._1c.g5.v8.dt.bsl.model.Invocation)) {
                    continue;
                }
                com._1c.g5.v8.dt.bsl.model.FeatureAccess fa =
                        ((com._1c.g5.v8.dt.bsl.model.Invocation) e).getMethodAccess();
                if (fa == null) {
                    continue;
                }
                String name = fa.getName();
                if (name == null || name.isBlank()) {
                    continue;
                }
                String qualifier = null;
                if (fa instanceof com._1c.g5.v8.dt.bsl.model.DynamicFeatureAccess) {
                    EObject src = ((com._1c.g5.v8.dt.bsl.model.DynamicFeatureAccess) fa).getSource();
                    if (src instanceof com._1c.g5.v8.dt.bsl.model.FeatureAccess) {
                        qualifier = ((com._1c.g5.v8.dt.bsl.model.FeatureAccess) src).getName();
                    } else if (src != null) {
                        ICompositeNode sn = NodeModelUtils.getNode(src);
                        qualifier = (sn != null) ? sn.getText().strip() : null;
                    }
                }
                String key = (qualifier == null ? "" : qualifier) + "." + name;
                OutgoingCall oc = agg.get(key);
                if (oc == null) {
                    if (agg.size() >= OUTGOING_CAP) {
                        r.truncated = true;
                        break;
                    }
                    oc = new OutgoingCall();
                    oc.qualifier = qualifier;
                    oc.method = name;
                    oc.extApi = qualifier != null && (qualifier.equals(prefix) || qualifier.startsWith(prefix));
                    ICompositeNode n = NodeModelUtils.getNode(e);
                    oc.firstLine = (n != null) ? n.getStartLine() : 0;
                    agg.put(key, oc);
                }
                oc.count++;
            }
            r.calls.addAll(agg.values());
        } catch (Exception ex) {
            r.message = "outgoing calls failed: " + ex.getClass().getSimpleName()
                    + (ex.getMessage() != null ? ": " + ex.getMessage() : "");
        }
        return r;
    }

    // ---- Method-level find references ------------------------------------------------------------

    /** Max modules PARSED (having passed the cheap text prefilter) before the scan gives up. */
    private static final int METHODREF_PARSE_CAP = 800;

    /** One BSL call site of a target method. */
    public static final class MethodRef {
        public String modulePath;   // project-relative .bsl of the caller
        public String module;       // best-effort readable module label (e.g. CommonModule.X), from the path
        public String method;       // the caller procedure/function containing the call (null = module-level)
        public int line;            // 1-based line of the call
        public String text;         // the call expression text, single-lined and capped
    }

    /** Result of {@link #findMethodReferences}. */
    public static final class MethodRefsResult {
        public boolean found;          // the scan ran (a usable qualifier was derived)
        public String fqn;
        public String method;
        public String qualifier;       // the call qualifier matched (the called module's call-name)
        public int total;              // total matching call sites (before the limit cap)
        public int returned;
        public boolean truncated;      // capped by limit or by the parse budget
        public int scannedModules;     // modules actually parsed (passed the text prefilter)
        public String message;
        public List<MethodRef> refs = new ArrayList<>();
    }

    /**
     * BSL call sites of a specific method – the method-level counterpart of {@link #getReferences}, whose
     * BM cross-reference index tracks metadata membership (subsystem content, the Configuration lists) but
     * NOT BSL call sites. Because no index maps "callers of CommonModule.X.Method", this walks the project's
     * BSL: a cheap raw-text prefilter (skip modules whose text lacks the method name) narrows to candidates,
     * then each candidate is parsed and its invocations are matched by qualifier ({@code X}) + method name –
     * which separates a qualified {@code X.Method(...)} call from same-named LOCAL procedures. Best-effort:
     * literal qualified calls only (not a call through a variable that holds the module, nor dynamic feature
     * names). The target is a common-module method: {@code fqn = CommonModule.X}, {@code method = Method}.
     */
    public MethodRefsResult findMethodReferences(String projectName, String fqn, String moduleType,
            String method, int limit) {
        MethodRefsResult r = new MethodRefsResult();
        r.fqn = fqn;
        r.method = method;
        if (method == null || method.isBlank()) {
            r.message = "method is required";
            return r;
        }
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        // Match the last owner name in X.Method or Managers.X.Method. This is a best-effort
        // literal-call search: the metadata kind and moduleType do not disambiguate the qualifier.
        String qualifier = null;
        if (fqn != null && !fqn.isBlank()) {
            String[] s = fqn.split("\\.");
            qualifier = s[s.length - 1];
        }
        if (qualifier == null || qualifier.isBlank()) {
            r.message = "provide fqn (e.g. CommonModule.X) to identify the called module";
            return r;
        }
        r.qualifier = qualifier;
        final int cap = limit > 0 ? limit : Integer.MAX_VALUE;
        final String methodLc = method.toLowerCase(java.util.Locale.ROOT);
        final String qualifierLc = qualifier.toLowerCase(java.util.Locale.ROOT);
        try {
            Injector injector = bslInjector();
            if (injector == null) {
                r.message = "BSL services unavailable (EDT BSL bundle not active)";
                return r;
            }
            IResourceFactory factory = injector.getInstance(IResourceFactory.class);
            XtextResourceSet resourceSet = injector.getInstance(XtextResourceSet.class);
            List<IFile> bslFiles = new ArrayList<>();
            collectBslFiles(p, bslFiles);
            int parsed = 0;
            for (IFile file : bslFiles) {
                String relPath = file.getProjectRelativePath().toString();
                String text;
                try {
                    text = readText(file);
                } catch (Exception ex) {
                    continue;
                }
                // Cheap prefilter: both qualifier and method name must appear literally (BSL
                // identifiers are case-insensitive) - otherwise this file cannot hold X.Method(...).
                String textLc = text.toLowerCase(java.util.Locale.ROOT);
                if (textLc.indexOf(methodLc) < 0 || textLc.indexOf(qualifierLc) < 0) {
                    continue;
                }
                if (parsed >= METHODREF_PARSE_CAP) {
                    r.truncated = true;
                    break;
                }
                parsed++;
                // Syntactic parse only (no EcoreUtil.resolveAll): this scan matches local AST
                // DynamicFeatureAccess names and never dereferences cross-resource proxies.
                URI uri = URI.createURI("platform:/resource/" + projectName + "/" + relPath);
                XtextResource resource = (XtextResource) factory.createResource(uri);
                resourceSet.getResources().add(resource);
                try {
                    resource.load(new ByteArrayInputStream(text.getBytes(StandardCharsets.UTF_8)),
                            resourceSet.getLoadOptions());
                    Module module = null;
                    for (EObject e : resource.getContents()) {
                        if (e instanceof Module) {
                            module = (Module) e;
                            break;
                        }
                    }
                    if (module == null) {
                        continue;
                    }
                    for (java.util.Iterator<EObject> it = module.eAllContents(); it.hasNext();) {
                        EObject e = it.next();
                        if (!(e instanceof com._1c.g5.v8.dt.bsl.model.Invocation)) {
                            continue;
                        }
                        com._1c.g5.v8.dt.bsl.model.FeatureAccess fa =
                                ((com._1c.g5.v8.dt.bsl.model.Invocation) e).getMethodAccess();
                        // Only qualified calls (X.Method) - skips same-named local procedures.
                        if (!(fa instanceof com._1c.g5.v8.dt.bsl.model.DynamicFeatureAccess)) {
                            continue;
                        }
                        String name = fa.getName();
                        if (name == null || !name.equalsIgnoreCase(method)) {
                            continue;
                        }
                        EObject src = ((com._1c.g5.v8.dt.bsl.model.DynamicFeatureAccess) fa).getSource();
                        String q = (src instanceof com._1c.g5.v8.dt.bsl.model.FeatureAccess)
                                ? ((com._1c.g5.v8.dt.bsl.model.FeatureAccess) src).getName() : null;
                        if (q == null || !q.equalsIgnoreCase(qualifier)) {
                            continue;
                        }
                        r.total++;
                        if (r.refs.size() >= cap) {
                            r.truncated = true;
                            continue; // keep counting total, stop collecting
                        }
                        MethodRef mr = new MethodRef();
                        mr.modulePath = relPath;
                        mr.module = pathToModuleLabel(relPath);
                        mr.method = enclosingMethodName(e);
                        ICompositeNode n = NodeModelUtils.getNode(e);
                        mr.line = (n != null) ? n.getStartLine() : 0;
                        mr.text = (n != null) ? oneLine(n.getText()) : null;
                        r.refs.add(mr);
                    }
                } catch (Exception ignored) {
                    // skip unparseable candidate module
                } finally {
                    resource.unload();
                    resourceSet.getResources().remove(resource);
                }
            }
            r.scannedModules = parsed;
            r.found = true;
            r.returned = r.refs.size();
        } catch (Exception ex) {
            r.message = "find method references failed: " + ex.getClass().getSimpleName()
                    + (ex.getMessage() != null ? ": " + ex.getMessage() : "");
        }
        return r;
    }

    /** Collect every .bsl file under the project's src (or root) – the candidate set. */
    private void collectBslFiles(IProject p, List<IFile> out) throws CoreException {
        final org.eclipse.core.resources.IContainer root =
                p.getFolder("src").exists() ? p.getFolder("src") : p;
        root.accept(res -> {
            if (res instanceof IFile && res.getName().endsWith(".bsl")) {
                out.add((IFile) res);
            }
            return true;
        });
    }

    /** The name of the BSL Method (procedure/function) containing a node; null if module-level. */
    private String enclosingMethodName(EObject e) {
        for (EObject c = e; c != null; c = c.eContainer()) {
            if (c instanceof com._1c.g5.v8.dt.bsl.model.Method) {
                return ((com._1c.g5.v8.dt.bsl.model.Method) c).getName();
            }
        }
        return null;
    }

    /** Best-effort readable module label from a project-relative .bsl path (inverse of the folder map). */
    private String pathToModuleLabel(String relPath) {
        try {
            String pth = relPath.replace('\\', '/');
            int i = pth.indexOf("src/");
            String rest = (i >= 0) ? pth.substring(i + 4) : pth;
            String[] parts = rest.split("/");
            if (parts.length < 2) {
                return null;
            }
            String type = MetadataPaths.TYPE_BY_FOLDER.get(parts[0]);
            if (type == null) {
                return null;
            }
            if ("CommonModule".equals(type) || "CommonForm".equals(type) || "CommonCommand".equals(type)) {
                return type + "." + parts[1];
            }
            StringBuilder sb = new StringBuilder(type).append('.').append(parts[1]);
            if (parts.length >= 5 && "Forms".equals(parts[2])) {
                sb.append(".Form.").append(parts[3]);
            } else {
                String last = parts[parts.length - 1];
                if (last.endsWith(".bsl") && !"Module.bsl".equals(last)) {
                    sb.append(" (").append(last.substring(0, last.length() - 4)).append(')');
                }
            }
            return sb.toString();
        } catch (RuntimeException ex) {
            return null;
        }
    }

    /** Collapse a multi-line snippet to a single trimmed line, capped for readability. */
    private static String oneLine(String s) {
        if (s == null) {
            return null;
        }
        String t = s.replaceAll("\\s+", " ").strip();
        return t.length() > 200 ? t.substring(0, 200) + "..." : t;
    }

    // ---- Structure arguments of outgoing calls – static key analysis (best-effort) ----------

    /** One outgoing call site + the top-level keys of the Структура argument passed to it (best-effort). */
    public static final class OutgoingStructureSite {
        public String qualifier;   // call qualifier (the module/object the method is called on)
        public String method;      // the method called
        public int line;
        public String arg;         // the structure variable (or inline helper) passed to the call
        public List<String> keys = new ArrayList<>();  // collected top-level keys
        public String viaHelper;   // a seed/template helper the structure came from, if any
        public boolean partial;    // best-effort: keys may be incomplete (dynamic / external helper / branches)
    }

    /** Result of {@link #outgoingStructures}. */
    public static final class OutgoingStructuresResult {
        public boolean found;
        public String fqn;
        public String modulePath;
        public String scope;
        public String message;
        public boolean truncated;
        public List<OutgoingStructureSite> structures = new ArrayList<>();
    }

    /**
     * Best-effort static analysis of the Структура arguments passed to outgoing (qualified) calls: for
     * each call site in a method/module, the top-level keys of the structure passed as an argument,
     * collected from {@code <var>.Вставить("key", ...)} inserts on that variable, with one-level expansion
     * of a seed/template helper ({@code <var> = Helper(...)}) resolvable in the same module. An optional
     * {@code qualifierFilter} (prefix) scopes to one layer (e.g. ПрограммныйИнтерфейсСервиса). Heuristic –
     * flow-insensitive, literal keys only, does not follow external helpers, dynamic keys or
     * {@code Новый Структура("a,b")} constructors; {@code partial=true} flags an incomplete result.
     * Read-only; never throws.
     */
    public OutgoingStructuresResult outgoingStructures(String projectName, String fqn, String moduleType,
            String method, String modulePath, String qualifierFilter) {
        OutgoingStructuresResult r = new OutgoingStructuresResult();
        r.fqn = fqn;
        // Optional qualifier filter (a prefix). Null = every qualified outgoing call that passes a
        // structure (e.g. set it to "ПрограммныйИнтерфейсСервиса" to scope to an ExtAPI wrapper layer).
        String filter = (qualifierFilter == null || qualifierFilter.isBlank()) ? null : qualifierFilter;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        String relPath = modulePath;
        if (relPath == null || relPath.isBlank()) {
            ModuleTextResult mt = new ModuleTextResult();
            relPath = resolveModulePath(p, fqn, moduleType, mt);
            if (relPath == null) {
                r.message = mt.message;
                return r;
            }
        }
        r.modulePath = relPath;
        r.scope = (method == null || method.isBlank()) ? "module" : method;
        try {
            BslContext ctx = loadBsl(projectName, relPath, -1, -1, 0);
            if (ctx.error != null || ctx.resource == null) {
                r.message = "parse failed: " + ctx.error;
                return r;
            }
            Module module = null;
            for (EObject e : ctx.resource.getContents()) {
                if (e instanceof Module) {
                    module = (Module) e;
                    break;
                }
            }
            if (module == null) {
                r.message = "no BSL module parsed";
                return r;
            }
            EObject root = module;
            if (method != null && !method.isBlank()) {
                root = null;
                for (com._1c.g5.v8.dt.bsl.model.Method m : module.allMethods()) {
                    if (method.equalsIgnoreCase(m.getName())) {
                        root = m;
                        break;
                    }
                }
                if (root == null) {
                    r.message = "method not found: " + method;
                    return r;
                }
            }
            r.found = true;
            Map<String, java.util.LinkedHashSet<String>> inserts = collectStructInserts(root);
            Map<String, String> assigns = collectAssigns(root);
            for (java.util.Iterator<EObject> it = root.eAllContents(); it.hasNext();) {
                EObject e = it.next();
                if (!(e instanceof com._1c.g5.v8.dt.bsl.model.Invocation)) {
                    continue;
                }
                com._1c.g5.v8.dt.bsl.model.Invocation inv = (com._1c.g5.v8.dt.bsl.model.Invocation) e;
                com._1c.g5.v8.dt.bsl.model.FeatureAccess fa = inv.getMethodAccess();
                if (!(fa instanceof com._1c.g5.v8.dt.bsl.model.DynamicFeatureAccess)) {
                    continue;
                }
                EObject src = ((com._1c.g5.v8.dt.bsl.model.DynamicFeatureAccess) fa).getSource();
                String qualifier = (src instanceof com._1c.g5.v8.dt.bsl.model.FeatureAccess)
                        ? ((com._1c.g5.v8.dt.bsl.model.FeatureAccess) src).getName() : null;
                if (qualifier == null) {
                    continue;   // only qualified (outgoing) calls
                }
                if (filter != null && !(qualifier.equals(filter) || qualifier.startsWith(filter))) {
                    continue;
                }
                ICompositeNode node = NodeModelUtils.getNode(e);
                int line = (node != null) ? node.getStartLine() : 0;
                for (com._1c.g5.v8.dt.bsl.model.Expression param : inv.getParams()) {
                    OutgoingStructureSite site = describeStructureArg(param, module, inserts, assigns);
                    if (site == null) {
                        continue;   // arg is not a structure (string / number / ...) – skip
                    }
                    if (r.structures.size() >= OUTGOING_CAP) {
                        r.truncated = true;
                        break;
                    }
                    site.qualifier = qualifier;
                    site.method = fa.getName();
                    site.line = line;
                    r.structures.add(site);
                }
                if (r.truncated) {
                    break;
                }
            }
        } catch (Exception ex) {
            r.message = "outgoing structures failed: " + ex.getClass().getSimpleName()
                    + (ex.getMessage() != null ? ": " + ex.getMessage() : "");
        }
        return r;
    }

    /** Describe one ExtAPI-call argument as a request body (keys + seed helper), or null if not a structure. */
    private OutgoingStructureSite describeStructureArg(com._1c.g5.v8.dt.bsl.model.Expression param, Module module,
            Map<String, java.util.LinkedHashSet<String>> inserts, Map<String, String> assigns) {
        // inline helper call: Метод(Шаблон())
        if (param instanceof com._1c.g5.v8.dt.bsl.model.Invocation) {
            com._1c.g5.v8.dt.bsl.model.FeatureAccess hfa =
                    ((com._1c.g5.v8.dt.bsl.model.Invocation) param).getMethodAccess();
            if (hfa instanceof com._1c.g5.v8.dt.bsl.model.StaticFeatureAccess) {
                OutgoingStructureSite s = new OutgoingStructureSite();
                s.arg = hfa.getName() + "()";
                s.viaHelper = hfa.getName();
                s.partial = !expandHelper(module, hfa.getName(), s);
                return s.keys.isEmpty() ? null : s;
            }
            return null;
        }
        // a plain local variable: Метод(Запрос)
        if (param instanceof com._1c.g5.v8.dt.bsl.model.StaticFeatureAccess) {
            String var = ((com._1c.g5.v8.dt.bsl.model.StaticFeatureAccess) param).getName();
            java.util.LinkedHashSet<String> direct = inserts.get(var);
            String helper = assigns.get(var);
            if ((direct == null || direct.isEmpty()) && helper == null) {
                return null;   // not a structure we can describe
            }
            OutgoingStructureSite s = new OutgoingStructureSite();
            s.arg = var;
            if (direct != null) {
                s.keys.addAll(direct);
            }
            if (helper != null) {
                s.viaHelper = helper;
                s.partial = !expandHelper(module, helper, s);   // external/unresolved helper => incomplete
            }
            return s;
        }
        return null;
    }

    /** Expand a seed/template helper one level: add the keys of the structure it builds and returns. */
    private boolean expandHelper(Module module, String helperName, OutgoingStructureSite s) {
        com._1c.g5.v8.dt.bsl.model.Method helper = null;
        for (com._1c.g5.v8.dt.bsl.model.Method m : module.allMethods()) {
            if (helperName.equalsIgnoreCase(m.getName())) {
                helper = m;
                break;
            }
        }
        if (helper == null) {
            return false;   // helper not in this module – caller marks partial
        }
        Map<String, java.util.LinkedHashSet<String>> hi = collectStructInserts(helper);
        String retVar = returnVarOf(helper);
        java.util.LinkedHashSet<String> keys = (retVar != null) ? hi.get(retVar) : null;
        if (keys == null) {
            keys = new java.util.LinkedHashSet<>();   // no single return var: merge all (best-effort)
            for (java.util.LinkedHashSet<String> v : hi.values()) {
                keys.addAll(v);
            }
        }
        for (String k : keys) {
            if (!s.keys.contains(k)) {
                s.keys.add(k);
            }
        }
        return true;
    }

    /** Collect {@code <var>.Вставить("key", ...)} literal keys grouped by receiver variable, within a scope. */
    private Map<String, java.util.LinkedHashSet<String>> collectStructInserts(EObject scope) {
        Map<String, java.util.LinkedHashSet<String>> map = new java.util.LinkedHashMap<>();
        for (java.util.Iterator<EObject> it = scope.eAllContents(); it.hasNext();) {
            EObject e = it.next();
            if (!(e instanceof com._1c.g5.v8.dt.bsl.model.Invocation)) {
                continue;
            }
            com._1c.g5.v8.dt.bsl.model.FeatureAccess fa =
                    ((com._1c.g5.v8.dt.bsl.model.Invocation) e).getMethodAccess();
            if (!(fa instanceof com._1c.g5.v8.dt.bsl.model.DynamicFeatureAccess)) {
                continue;
            }
            String name = fa.getName();
            if (!"Вставить".equalsIgnoreCase(name) && !"Insert".equalsIgnoreCase(name)) {
                continue;
            }
            EObject recv = ((com._1c.g5.v8.dt.bsl.model.DynamicFeatureAccess) fa).getSource();
            if (!(recv instanceof com._1c.g5.v8.dt.bsl.model.StaticFeatureAccess)) {
                continue;   // only direct `Var.Вставить(...)`, not nested `Var.Sub.Вставить(...)`
            }
            String var = ((com._1c.g5.v8.dt.bsl.model.StaticFeatureAccess) recv).getName();
            java.util.List<com._1c.g5.v8.dt.bsl.model.Expression> args =
                    ((com._1c.g5.v8.dt.bsl.model.Invocation) e).getParams();
            if (args.isEmpty()) {
                continue;
            }
            String key = literalKey(args.get(0));
            if (key != null) {
                map.computeIfAbsent(var, k -> new java.util.LinkedHashSet<>()).add(key);
            }
        }
        return map;
    }

    /** Collect {@code <var> = SomeFunc(...)} assignments (the seeding helper name) within a scope. */
    private Map<String, String> collectAssigns(EObject scope) {
        Map<String, String> map = new java.util.LinkedHashMap<>();
        for (java.util.Iterator<EObject> it = scope.eAllContents(); it.hasNext();) {
            EObject e = it.next();
            if (!(e instanceof com._1c.g5.v8.dt.bsl.model.SimpleStatement)) {
                continue;
            }
            com._1c.g5.v8.dt.bsl.model.SimpleStatement st = (com._1c.g5.v8.dt.bsl.model.SimpleStatement) e;
            if (!(st.getLeft() instanceof com._1c.g5.v8.dt.bsl.model.StaticFeatureAccess)
                    || !(st.getRight() instanceof com._1c.g5.v8.dt.bsl.model.Invocation)) {
                continue;
            }
            String var = ((com._1c.g5.v8.dt.bsl.model.StaticFeatureAccess) st.getLeft()).getName();
            com._1c.g5.v8.dt.bsl.model.FeatureAccess rfa =
                    ((com._1c.g5.v8.dt.bsl.model.Invocation) st.getRight()).getMethodAccess();
            // only a same-module function call (StaticFeatureAccess) is expandable; first assignment wins
            if (rfa instanceof com._1c.g5.v8.dt.bsl.model.StaticFeatureAccess && !map.containsKey(var)) {
                map.put(var, rfa.getName());
            }
        }
        return map;
    }

    /** The variable name returned by a method's first {@code Возврат <var>}, or null. */
    private String returnVarOf(com._1c.g5.v8.dt.bsl.model.Method m) {
        for (java.util.Iterator<EObject> it = m.eAllContents(); it.hasNext();) {
            EObject e = it.next();
            if (e instanceof com._1c.g5.v8.dt.bsl.model.ReturnStatement) {
                EObject expr = ((com._1c.g5.v8.dt.bsl.model.ReturnStatement) e).getExpression();
                if (expr instanceof com._1c.g5.v8.dt.bsl.model.StaticFeatureAccess) {
                    return ((com._1c.g5.v8.dt.bsl.model.StaticFeatureAccess) expr).getName();
                }
            }
        }
        return null;
    }

    /** The string value of a BSL string-literal expression (node text without quotes), or null. */
    private String literalKey(EObject expr) {
        ICompositeNode n = NodeModelUtils.getNode(expr);
        if (n == null) {
            return null;
        }
        String t = n.getText().strip();
        if (t.length() >= 2 && t.charAt(0) == '"' && t.charAt(t.length() - 1) == '"') {
            return t.substring(1, t.length() - 1);
        }
        return null;   // not a string literal (dynamic key) – skip
    }

    /** A BSL module parsed into a transient Xtext resource, positioned at an offset. */
    static final class BslContext {
        Injector injector;
        XtextResource resource;
        int offset;
        String error;
    }

    /**
     * Parse {@code modulePath} of {@code projectName} into a transient Xtext resource under its real
     * platform URI (so BSL scoping resolves project symbols) and locate the offset. Shared by the
     * BSL navigation tools. {@code offsetArg} < 0 derives the offset from 1-based line/column.
     */
    private BslContext loadBsl(String projectName, String modulePath, int line, int column, int offsetArg) {
        BslContext ctx = new BslContext();
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            ctx.error = "project not found or closed: " + projectName;
            return ctx;
        }
        IFile file = p.getFile(modulePath);
        if (!file.exists()) {
            ctx.error = "module not found: " + modulePath;
            return ctx;
        }
        try {
            String text = readText(file);
            int offset = (offsetArg >= 0) ? offsetArg : computeOffset(text, line, column);
            if (offset < 0 || offset > text.length()) {
                ctx.error = "position out of range";
                return ctx;
            }
            Injector injector = bslInjector();
            if (injector == null) {
                ctx.error = "BSL services unavailable (EDT BSL bundle not active)";
                return ctx;
            }
            IResourceFactory factory = injector.getInstance(IResourceFactory.class);
            XtextResourceSet resourceSet = injector.getInstance(XtextResourceSet.class);
            URI uri = URI.createURI("platform:/resource/" + projectName + "/" + modulePath);
            XtextResource resource = (XtextResource) factory.createResource(uri);
            resourceSet.getResources().add(resource);
            resource.load(new ByteArrayInputStream(text.getBytes(StandardCharsets.UTF_8)), resourceSet.getLoadOptions());
            EcoreUtil.resolveAll(resource);
            ctx.injector = injector;
            ctx.resource = resource;
            ctx.offset = offset;
        } catch (Exception e) {
            ctx.error = e.getClass().getSimpleName() + (e.getMessage() != null ? ": " + e.getMessage() : "");
        }
        return ctx;
    }

    /** Result of {@link #symbolInfo}. */
    public static final class SymbolInfoResult {
        public boolean found;
        public String message;
        public String elementType;                       // EClass of the element under the position
        public String name;                              // symbol name, when the element is named
        public List<String> types = new ArrayList<>();   // computed value type(s) of the expression
        // Computed type(s) of the CONTAINING call when the cursor sits on a method-access
        // name. The access itself yields the DECLARED return type from the doc comment,
        // while the call yields the extension-computed one - callers kept mis-measuring
        // exactly this way, probing commas and closing parens to reach the invocation.
        public List<String> invocationTypes = new ArrayList<>();
    }

    /**
     * Type/symbol info at a position in a BSL module: the element under the cursor (kind, name) plus
     * the computed value type(s) of the expression via EDT's dynamic BSL type system.
     */
    public SymbolInfoResult symbolInfo(String projectName, String modulePath, int line, int column, int offsetArg) {
        SymbolInfoResult r = new SymbolInfoResult();
        try {
            BslContext ctx = loadBsl(projectName, modulePath, line, column, offsetArg);
            if (ctx.error != null) {
                r.message = ctx.error;
                return r;
            }
            EObjectAtOffsetHelper helper = ctx.injector.getInstance(EObjectAtOffsetHelper.class);
            // Use the contained expression under the cursor (not the resolved declaration) so a
            // variable/feature reference yields the expression's computed value type. The symbol
            // name comes from the cross-referenced target when there is one.
            EObject element = helper.resolveContainedElementAt(ctx.resource, ctx.offset);
            if (element == null) {
                element = helper.resolveElementAt(ctx.resource, ctx.offset);
            }
            if (element == null) {
                r.message = "no element at this position";
                return r;
            }
            r.found = true;
            r.elementType = element.eClass().getName();
            EObject resolved = helper.resolveCrossReferencedElementAt(ctx.resource, ctx.offset);
            if (resolved instanceof NamedElement) {
                r.name = ((NamedElement) resolved).getName();
            } else if (element instanceof NamedElement) {
                r.name = ((NamedElement) element).getName();
            }
            try {
                TypesComputer typesComputer = ctx.injector.getInstance(TypesComputer.class);
                // The variable half of the type system is INFERRED, not parsed: the editor
                // builds it in a background job, while a bare resource load carries no type
                // states - a variable reference then answered with no types although the
                // editor hover showed them. Install the type system on demand (idempotent;
                // costs one inference pass over the module on the first ask).
                try {
                    Module module = null;
                    for (EObject e : ctx.resource.getContents()) {
                        if (e instanceof Module) {
                            module = (Module) e;
                            break;
                        }
                    }
                    if (module != null) {
                        com._1c.g5.v8.dt.bsl.typesystem.BslTypeSystemProvider provider =
                                ctx.injector.getInstance(
                                        com._1c.g5.v8.dt.bsl.typesystem.BslTypeSystemProvider.class);
                        com._1c.g5.v8.dt.bsl.typesystem.ITypeSystem ts = provider.getTypeSystem();
                        if (ts == null) {
                            // Outside an editing session the provider has no current system.
                            ts = provider.getTypeSystem(
                                    com._1c.g5.v8.dt.bsl.typesystem.BslTypeSystemProvider.BslTypeSystemKind.TREE);
                        }
                        ts.installTypeSystem(module, org.eclipse.xtext.util.CancelIndicator.NullImpl);
                    }
                } catch (Throwable ignored) {
                    // best effort - the declared types still answer
                }
                // The module's ACTUAL environments, not Environments.ALL: the type system
                // tracks a local variable's type states per environment.
                Environments envs = Environments.ALL;
                try {
                    Environments loaded = ctx.injector.getInstance(IBslPreferences.class).getLoadEnvs(element);
                    if (loaded != null && !loaded.isEmpty()) {
                        envs = loaded;
                    }
                } catch (RuntimeException ignored) {
                    // preferences unavailable - ALL keeps the old behaviour
                }
                addTypeNames(typesComputer.computeTypes(element, envs), r.types);
                // On a method-access name the element answers with the DECLARED return type;
                // the extension-computed one belongs to the containing Invocation. Report both
                // instead of making the caller probe commas and closing parens.
                if (element instanceof FeatureAccess
                        && element.eContainer() instanceof Invocation
                        && ((Invocation) element.eContainer()).getMethodAccess() == element) {
                    addTypeNames(typesComputer.computeTypes(element.eContainer(), envs), r.invocationTypes);
                }
            } catch (RuntimeException ignored) {
                // type computation is best-effort
            }
        } catch (Throwable t) {
            r.message = t.getClass().getSimpleName() + (t.getMessage() != null ? ": " + t.getMessage() : "");
        }
        return r;
    }



    /** Append the readable names of the computed types to a result list. */
    private void addTypeNames(List<TypeItem> types, List<String> into) {
        if (types == null) {
            return;
        }
        for (TypeItem ti : types) {
            String n = typeItemName(ti);
            if (n != null && !n.isBlank()) {
                into.add(n);
            }
        }
    }

    /** Readable (Russian) name of a type item; best-effort, never throws. */
    private String typeItemName(TypeItem ti) {
        try {
            String n = McoreUtil.getTypeNameRu(ti);
            if (n == null || n.isBlank()) {
                n = McoreUtil.getTypeName(ti);
            }
            return n;
        } catch (RuntimeException e) {
            return null;
        }
    }

    String readText(IFile file) throws Exception {
        try (InputStream in = file.getContents()) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    private int computeOffset(String text, int line, int column) {
        if (line < 1 || column < 1) {
            return -1;
        }
        int off = 0;
        int cur = 1;
        while (cur < line) {
            int nl = text.indexOf('\n', off);
            if (nl < 0) {
                return -1;
            }
            off = nl + 1;
            cur++;
        }
        return off + (column - 1);
    }

    private String fqnOf(MdObject md) {
        if (md instanceof IBmObject) {
            String f = ((IBmObject) md).bmGetFqn();
            if (f != null && !f.isBlank()) {
                return f;
            }
        }
        return md.eClass().getName() + "." + md.getName();
    }

    // ---- Method changes an extension makes to the base configuration -----------------------------

    /** Outcome of {@link #methodChanges}. */
    public static final class MethodChangesResult {
        public boolean ok;
        public String project;
        public boolean changesMethods;   // the extension intercepts at least one base method
        public int count;
        public boolean truncated;
        public String message;
        public final List<SearchHit> hits = new ArrayList<>();
    }

    /**
     * Report whether an extension project changes methods of the base configuration - that is,
     * whether any of its modules carries an interception annotation ({@code &Вместо} / {@code &Перед}
     * / {@code &После} / {@code &ИзменениеИКонтроль} and their English spellings).
     *
     * <p>This decides how the extension must be REGISTERED in an infobase, which is what makes it
     * worth answering mechanically. Both {@code ibcmd} and an update from EDT register an extension
     * with safe mode and dangerous-action protection ON by default; under those an intercepted method
     * cannot do what the base method could, so for an extension that changes methods both have to be
     * cleared - see {@code edt_extension_properties}.
     */
    public MethodChangesResult methodChanges(String projectName) {
        MethodChangesResult r = new MethodChangesResult();
        r.project = projectName;
        SearchResult sr = searchModules(projectName, METHOD_CHANGE_ANNOTATIONS, true, false, null, 200);
        r.ok = sr.ok;
        if (!sr.ok) {
            r.message = sr.message;
            return r;
        }
        r.hits.addAll(sr.hits);
        r.count = sr.hits.size();
        r.truncated = sr.truncated;
        r.changesMethods = r.count > 0;
        r.message = r.changesMethods
                ? (r.count + (r.truncated ? "+" : "") + " method change(s) across " + sr.modulesScanned
                   + " module(s) - the extension must be registered with safe mode and dangerous-action"
                   + " protection OFF")
                : ("no method changes across " + sr.modulesScanned + " module(s)");
        return r;
    }

    /** Annotations by which an extension takes over a method of the base configuration. */
    private static final String METHOD_CHANGE_ANNOTATIONS =
            "&\\s*(Вместо|Перед|После|ИзменениеИКонтроль|Instead|Before|After|ChangeAndValidate)\\s*\\(";

    // ---- Full-text search across BSL modules -----------------------------------------------------

    /** One matching line. */
    public static final class SearchHit {
        public String project;
        public String modulePath;   // project-relative .bsl path
        public int line;            // 1-based
        public String text;         // the matching line, trimmed
        public boolean unsaved;     // the text came from an open editor with unsaved changes
    }

    /** Threshold above which an unfiltered {@link #searchModules} emits a performance/scope warning. */
    public static final int UNFILTERED_SEARCH_WARNING_THRESHOLD = 200;

    /** Outcome of {@link #searchModules}. */
    public static final class SearchResult {
        public boolean ok;
        public String pattern;
        public boolean regex;
        public boolean caseSensitive;
        public int totalModules;
        public int modulesScanned;
        public int filesWithUnsavedChanges;
        public boolean truncated;
        public String warning;
        public String message;
        public final List<SearchHit> hits = new ArrayList<>();
    }

    /** Warning when an unfiltered full-text module search spans a large project. */
    public static String unfilteredSearchWarning(String pathFilter, int totalModules, int modulesScanned) {
        if (pathFilter != null && !pathFilter.isBlank()) {
            return null;
        }
        int moduleCount = Math.max(totalModules, modulesScanned);
        if (moduleCount < UNFILTERED_SEARCH_WARNING_THRESHOLD) {
            return null;
        }
        return "Unfiltered search across a large project (" + moduleCount
                + " BSL modules). Specify pathFilter (e.g. \"CommonModules\" or \"Documents/MyDoc\") to narrow "
                + "the scan, or use edt_semantic_search for conceptual lookup.";
    }

    /**
     * Search the text of every BSL module in a project (or in all open projects).
     *
     * <p>The one exploratory step that always fell back to disk tools: {@code edt_find_references}
     * answers "who calls this method", but not "where does this substring appear". Reading goes
     * through Eclipse's file buffers, so a module open in an editor is searched as it currently
     * stands - unsaved edits included - rather than as last written to disk.
     *
     * @param projectName project to search; {@code null} searches every open project
     * @param pattern     substring, or a regular expression when {@code regex} is set
     * @param pathFilter  optional substring the module path must contain (e.g. {@code CommonModules})
     * @param maxResults  hit cap; the result says whether it truncated
     */
    public SearchResult searchModules(String projectName, String pattern, boolean regex,
            boolean caseSensitive, String pathFilter, int maxResults) {
        SearchResult r = new SearchResult();
        r.pattern = pattern;
        r.regex = regex;
        r.caseSensitive = caseSensitive;
        if (pattern == null || pattern.isEmpty()) {
            r.message = "pattern is required";
            return r;
        }
        List<IProject> projects = new ArrayList<>();
        if (projectName != null && !projectName.isBlank()) {
            IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
            if (!p.exists() || !p.isOpen()) {
                r.message = "project not found or closed: " + projectName;
                return r;
            }
            projects.add(p);
        } else {
            for (IProject p : ResourcesPlugin.getWorkspace().getRoot().getProjects()) {
                if (p.isOpen()) {
                    projects.add(p);
                }
            }
        }

        Pattern compiled = null;
        if (regex) {
            try {
                compiled = io.github.keyfire.edtbridge.core.SearchPattern.compile(pattern, caseSensitive);
            } catch (RuntimeException ex) {
                r.message = "pattern does not compile as a regular expression: " + ex.getMessage();
                return r;
            }
        }
        String needle = caseSensitive ? pattern : pattern.toLowerCase(java.util.Locale.ROOT);
        int cap = (maxResults > 0) ? maxResults : 200;

        for (IProject p : projects) {
            List<org.eclipse.core.resources.IFile> modules = new ArrayList<>();
            try {
                collectBslFiles(p, modules);
            } catch (CoreException ex) {
                r.message = "could not enumerate modules of " + p.getName() + ": " + ex.getMessage();
                continue;
            }
            r.totalModules += modules.size();
            for (org.eclipse.core.resources.IFile file : modules) {
                String path = file.getProjectRelativePath().toString();
                if (pathFilter != null && !pathFilter.isBlank() && !path.contains(pathFilter)) {
                    continue;
                }
                String[] text = readModuleText(file);
                if (text == null) {
                    continue;
                }
                r.modulesScanned++;
                if ("unsaved".equals(text[1])) {
                    r.filesWithUnsavedChanges++;
                }
                int lineNo = 0;
                for (String line : text[0].split("\r\n|\r|\n", -1)) {
                    lineNo++;
                    boolean hit = (compiled != null) ? compiled.matcher(line).find()
                            : (caseSensitive ? line.contains(needle)
                                    : line.toLowerCase(java.util.Locale.ROOT).contains(needle));
                    if (!hit) {
                        continue;
                    }
                    if (r.hits.size() >= cap) {
                        r.truncated = true;
                        break;
                    }
                    SearchHit h = new SearchHit();
                    h.project = p.getName();
                    h.modulePath = path;
                    h.line = lineNo;
                    h.text = line.trim();
                    h.unsaved = "unsaved".equals(text[1]);
                    r.hits.add(h);
                }
                if (r.truncated) {
                    break;
                }
            }
            if (r.truncated) {
                break;
            }
        }
        r.ok = true;
        r.warning = unfilteredSearchWarning(pathFilter, r.totalModules, r.modulesScanned);
        if (r.message == null) {
            r.message = "scanned " + r.modulesScanned + " module(s), " + r.hits.size() + " hit(s)"
                    + (r.truncated ? " (capped at " + cap + ")" : "")
                    + (r.filesWithUnsavedChanges > 0
                            ? "; " + r.filesWithUnsavedChanges + " read from unsaved editor buffers" : "");
        }
        return r;
    }

    /** Refuse to overwrite a module file on disk while an open editor holds unsaved modifications. */
    private static String dirtyEditorMessage(org.eclipse.core.resources.IFile file) {
        if (file == null) {
            return null;
        }
        try {
            org.eclipse.core.filebuffers.ITextFileBufferManager mgr =
                    org.eclipse.core.filebuffers.FileBuffers.getTextFileBufferManager();
            if (mgr != null) {
                org.eclipse.core.filebuffers.ITextFileBuffer buf = mgr.getTextFileBuffer(
                        file.getFullPath(), org.eclipse.core.filebuffers.LocationKind.IFILE);
                if (buf == null && file.getLocation() != null) {
                    buf = mgr.getTextFileBuffer(
                            file.getLocation(), org.eclipse.core.filebuffers.LocationKind.LOCATION);
                }
                if (buf != null && buf.isDirty()) {
                    return "refused: module has unsaved editor changes; save the module editor before editing "
                            + file.getProjectRelativePath();
                }
            }
        } catch (RuntimeException ignored) {
            // headless / no text file buffer manager - disk is authoritative
        }
        return null;
    }

    /**
     * A module's current text plus where it came from: {@code "unsaved"} when an editor holds
     * modifications that are not on disk yet, {@code "file"} otherwise. Returns {@code null} when the
     * module cannot be read at all.
     */
    private static String[] readModuleText(org.eclipse.core.resources.IFile file) {
        try {
            org.eclipse.core.filebuffers.ITextFileBufferManager mgr =
                    org.eclipse.core.filebuffers.FileBuffers.getTextFileBufferManager();
            if (mgr != null) {
                org.eclipse.core.filebuffers.ITextFileBuffer buf = mgr.getTextFileBuffer(
                        file.getFullPath(), org.eclipse.core.filebuffers.LocationKind.IFILE);
                if (buf != null && buf.getDocument() != null) {
                    return new String[] {buf.getDocument().get(), buf.isDirty() ? "unsaved" : "file"};
                }
            }
        } catch (RuntimeException ignored) {
            // no buffer for this file - fall through to reading the resource
        }
        try (java.io.InputStream in = file.getContents()) {
            return new String[] {new String(in.readAllBytes(), java.nio.charset.StandardCharsets.UTF_8),
                    "file"};
        } catch (CoreException | java.io.IOException ex) {
            return null;
        }
    }

}
