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
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import java.util.function.Function;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.runtime.IStatus;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.CoreException;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.core.runtime.NullProgressMonitor;
import org.eclipse.core.runtime.Platform;
import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EClassifier;
import org.eclipse.emf.ecore.EEnum;
import org.eclipse.emf.ecore.EEnumLiteral;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.eclipse.xtext.naming.QualifiedName;
import org.eclipse.xtext.resource.IEObjectDescription;
import org.osgi.framework.Bundle;
import com._1c.g5.v8.bm.core.IBmCrossReference;
import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.bm.integration.AbstractBmTask;
import com._1c.g5.v8.bm.integration.IBmModel;
import com._1c.g5.v8.dt.core.model.IModelObjectFactory;
import com._1c.g5.v8.dt.core.naming.ITopObjectFqnGenerator;
import com._1c.g5.v8.dt.core.operations.IProjectOperationApi;
import com._1c.g5.v8.dt.core.operations.ProjectPipelineJob;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import com._1c.g5.v8.dt.core.platform.IConfigurationProvider;
import com._1c.g5.v8.dt.core.platform.IDtProject;
import com._1c.g5.v8.dt.core.platform.IExtensionProject;
import com._1c.g5.v8.dt.core.platform.IExtensionProjectManager;
import com._1c.g5.v8.dt.core.platform.IExternalObjectProject;
import com._1c.g5.v8.dt.core.platform.IExternalObjectProjectManager;
import com._1c.g5.v8.dt.core.platform.IV8Project;
import com._1c.g5.v8.dt.core.platform.IV8ProjectManager;
import com._1c.g5.v8.dt.metadata.mdclass.Language;
import com._1c.g5.v8.dt.metadata.mdclass.ScriptVariant;
import com._1c.g5.v8.dt.platform.services.core.dump.IExternalObjectDumpSupport;
import com._1c.g5.v8.dt.platform.services.core.dump.IExternalObjectDumper;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.md.extension.adopt.IModelObjectAdopter;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.ConfigurationExtensionPurpose;
import com._1c.g5.v8.dt.platform.version.Version;
import com._1c.g5.v8.dt.mcore.DateFractions;
import com._1c.g5.v8.dt.mcore.DateQualifiers;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.McorePackage;
import com._1c.g5.v8.dt.mcore.NumberQualifiers;
import com._1c.g5.v8.dt.mcore.Type;
import com._1c.g5.v8.dt.mcore.StringQualifiers;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.mcore.TypeItem;
import com._1c.g5.v8.dt.metadata.mdclass.BasicFeature;
import com._1c.g5.v8.dt.metadata.mdclass.BasicForm;
import com._1c.g5.v8.dt.metadata.mdclass.BasicTabularSection;
import com._1c.g5.v8.dt.metadata.mdclass.Catalog;
import com._1c.g5.v8.dt.metadata.mdclass.ChartOfCharacteristicTypes;
import com._1c.g5.v8.dt.metadata.mdclass.CommonForm;
import com._1c.g5.v8.dt.metadata.mdclass.Document;
import com._1c.g5.v8.dt.metadata.mdclass.HierarchyType;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassPackage;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.v8.dt.metadata.mdclass.extension.CatalogExtension;
import com._1c.g5.v8.dt.metadata.mdclass.extension.ChartOfCharacteristicTypesExtension;
import com._1c.g5.v8.dt.metadata.mdclass.extension.type.MdPropertyState;
import com._1c.g5.v8.dt.metadata.mdclass.Role;
import com._1c.g5.v8.dt.metadata.mdclass.TabularSectionAttribute;
import com._1c.g5.v8.dt.metadata.mdclass.XDTOPackage;
import com._1c.g5.v8.dt.xdto.model.XdtoFactory;
import com._1c.g5.v8.dt.rights.IRightInfosService;
import com._1c.g5.v8.dt.rights.model.Right;
import io.github.keyfire.edtbridge.core.Versions;
import com._1c.g5.v8.dt.metadata.mdclass.util.MdProducedTypesUtil;
import com._1c.g5.v8.dt.metadata.mdtype.MdTypePackage;
import com._1c.g5.v8.dt.platform.IEObjectProvider;
import com._1c.g5.v8.dt.md.refactoring.core.IMdRefactoringService;
import com._1c.g5.v8.dt.refactoring.core.IRefactoring;
import com._1c.g5.v8.dt.refactoring.core.IRefactoringItem;
import com._1c.g5.v8.dt.refactoring.core.IRefactoringProblem;
import com._1c.g5.wiring.ServiceAccess;
import com.google.inject.Injector;

/**
 * Metadata write / refactoring operations: add / remove / modify attributes, rename and delete
 * objects, create objects, create configuration-extension and external-object projects, and dump an
 * external object. Includes the type-spec parser used by the attribute tools. Split out of
 * the original model gateway to keep that file focused; behaviour is unchanged.
 */
public final class MetadataWriteGateway {
    // ---- Metadata write, Phase 2: add attribute – DRY-RUN stage --------------------------

    /** Result of {@link #addAttribute}. */
    public static final class AddAttrResult {
        public String fqn;
        public boolean ok;            // all validations pass → an apply would be valid
        public boolean applied;       // a real write happened (false in the dry-run stage)
        public boolean applyPending;  // apply requested but real write not implemented yet
        public String ownerFqn;
        public String ownerType;      // EClass of the resolved owner
        public boolean ownerFound;
        public boolean ownerSupportsAttributes;
        public String name;
        public String kind;
        public Map<String, Object> properties = new java.util.LinkedHashMap<>();
        public List<String> conflictingFqns = new ArrayList<>();
        public Boolean nameAvailable; // null if not checked (owner missing)
        public String typeInput;
        public String typeParsed;     // human-readable normalized type, null if unparseable
        public boolean typeValid;
        public String refFqn;         // for reference types: the resolved owner FQN, e.g. Catalog.X
        public Boolean refResolved;   // null if not a reference type
        public String synonymRu;
        public String plan;           // human-readable "add X of type Y to Z"
        public String message;        // error / note
    }

    /**
     * Phase-2 write tool: add an attribute to a metadata object. Two stages, by {@code apply}:
     * <ul>
     *   <li>{@code apply=false} (default) – DRY-RUN: validate (owner resolvable, attribute name free,
     *       type string parses, reference target exists) and return the planned change WITHOUT writing.
     *   <li>{@code apply=true} – perform the write: build the {@link TypeDescription} from the type
     *       string (platform-primitive proxy via {@link IEObjectProvider}, or the target object's
     *       produced {@code Ref} type via {@link MdProducedTypesUtil}), create the attribute, set its
     *       name/synonym/comment/type/uuid, attach it to the selected field list, and commit in
     *       a BM read-write transaction. The write is skipped when validation fails (nothing written).
     * </ul>
     * The {@code edt_support_status = EDITABLE} gate before an apply is the caller's
     * responsibility; query edt_support_status for the owner before applying.
     */
    public AddAttrResult addAttribute(String projectName, String ownerFqnRaw, String name, String typeSpec,
            String synonymRu, String comment, boolean apply) {
        return addAttribute(projectName, ownerFqnRaw, name, typeSpec, synonymRu, comment, null, apply);
    }

    public AddAttrResult addAttribute(String projectName, String ownerFqnRaw, String name, String typeSpec,
            String synonymRu, String comment, String kind, boolean apply) {
        return addAttribute(projectName, ownerFqnRaw, name, typeSpec, synonymRu, comment, kind, Map.of(), apply);
    }

    public AddAttrResult addAttribute(String projectName, String ownerFqnRaw, String name, String typeSpec,
            String synonymRu, String comment, String kind, Map<String, Object> options, boolean apply) {
        String memberKind = switch (kind == null ? "" : kind.trim().toLowerCase(Locale.ROOT)) {
            case "enumvalue" -> "enumValue";
            case "tabularsection" -> "tabularSection";
            default -> null;
        };
        final String fieldKind = memberKind == null ? MetadataFields.kind(kind) : memberKind;
        AddAttrResult r = new AddAttrResult();
        r.kind = fieldKind;
        final String ownerFqn = normalizeOwnerFqn(ownerFqnRaw);
        r.ownerFqn = ownerFqn;
        r.name = name;
        r.typeInput = typeSpec;
        r.synonymRu = synonymRu;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        if (name == null || name.isBlank()) {
            r.message = "attribute name is required";
            return r;
        }
        if (!IDENT.matcher(name).matches()) {
            r.message = "attribute name is not a valid 1C identifier: \"" + name
                    + "\" (letters/digits/underscore; must not start with a digit, no spaces)";
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        if (memberKind != null) {
            if (typeSpec != null || !options.isEmpty()) {
                r.message = "type and attribute options are unavailable for " + memberKind;
                return r;
            }
            return addMember(r, model, mm, p, synonymRu, comment, apply);
        }
        ParsedType pt = parseType(typeSpec);
        r.typeValid = pt.valid;
        r.typeParsed = pt.display;

        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.addAttribute.validate") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                EObject o = resolveFieldOwner(tx, ownerFqn);
                if (o == null) {
                    r.message = "owner object not found: " + ownerFqn;
                    return null;
                }
                r.ownerFound = true;
                r.ownerType = o.eClass().getName();
                try {
                    MetadataFields.validateAllOptions(MetadataFields.reference(o, fieldKind).getEReferenceType(),
                            options, ChoiceProperties.context(tx, o, null));
                } catch (IllegalArgumentException invalid) {
                    r.message = invalid.getMessage(); return null;
                }
                r.ownerSupportsAttributes = true;
                r.conflictingFqns = fieldNameConflicts(o, ownerFqn, name);
                r.nameAvailable = r.conflictingFqns.isEmpty();
                if (pt.valid && !fieldTypeAllowed(o, fieldKind, typeSpec)) {
                    r.typeValid = false;
                    r.message = resourceTypeMessage();
                    return null;
                }
                if (pt.valid) {
                    String firstRef = null;
                    String unresolved = null;
                    boolean allResolved = true;
                    for (ParsedType part : partsOf(pt)) {
                        if (part.refFqn == null) {
                            continue;
                        }
                        if (firstRef == null) {
                            firstRef = part.refFqn;
                        }
                        if (tx.getTopObjectByFqn(part.refFqn) == null) {
                            allResolved = false;
                            if (unresolved == null) {
                                unresolved = part.refFqn;
                            }
                        }
                    }
                    if (firstRef != null) {
                        r.refResolved = allResolved;
                        r.refFqn = allResolved ? firstRef : unresolved;
                    }
                    if (allResolved) {
                        try {
                            buildTypeDescription(tx, pt, GatewaySupport.projectVersion(p));
                        } catch (RuntimeException badType) {
                            r.typeValid = false;
                            r.message = "type could not be built: " + GatewaySupport.describeCause(badType);
                        }
                    }
                }
                return null;
            }
        });

        if (r.message == null) {
            r.ok = r.ownerFound && r.ownerSupportsAttributes && Boolean.TRUE.equals(r.nameAvailable)
                    && r.typeValid && (r.refFqn == null || Boolean.TRUE.equals(r.refResolved));
            r.plan = "Add " + fieldKind + " \"" + name + "\" of type " + (r.typeParsed != null ? r.typeParsed : typeSpec)
                    + " to " + ownerFqn + (synonymRu != null && !synonymRu.isBlank() ? " (synonym: " + synonymRu + ")" : "");
            if (!options.isEmpty()) { r.plan += " properties " + options; }
            if (!r.typeValid) {
                r.message = "type not recognized: \"" + typeSpec + "\" (supported: Строка(N), Число(N,M), "
                        + "Булево, Дата/ДатаВремя/Время, ХранилищеЗначения, ОпределяемыйТип.X, and a reference "
                        + "<kind>Ссылка.X where <kind> = Справочник/Документ/Перечисление/ПланВидовХарактеристик/"
                        + "ПланСчетов/ПланВидовРасчета/БизнесПроцесс/Задача/ПланОбмена)";
            } else if (Boolean.FALSE.equals(r.nameAvailable)) {
                r.message = "field already exists: " + String.join(", ", r.conflictingFqns);
            } else if (r.refFqn != null && Boolean.FALSE.equals(r.refResolved)) {
                r.message = "reference target not found: " + r.refFqn;
            }
        }
        // Stage 2 – apply: only when requested AND validation passed. Refuse to write otherwise.
        if (apply) {
            if (!r.ok) {
                r.message = (r.message == null ? "validation failed" : r.message)
                        + " – apply refused (nothing written).";
                return r;
            }
            final Version version = GatewaySupport.projectVersion(p);
            try {
                model.execute(new AbstractBmTask<Object>("edt-bridge.addAttribute.apply") {
                    @Override
                    public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                        EObject o = resolveFieldOwner(tx, ownerFqn);
                        if (o == null) throw new IllegalArgumentException("owner object disappeared: " + ownerFqn);
                        r.conflictingFqns = fieldNameConflicts(o, ownerFqn, name);
                        if (!r.conflictingFqns.isEmpty()) {
                            r.nameAvailable = false;
                            throw new IllegalArgumentException("field already exists: " + String.join(", ", r.conflictingFqns));
                        }
                        if (!fieldTypeAllowed(o, fieldKind, typeSpec)) throw new IllegalArgumentException(resourceTypeMessage());
                        ChoiceProperties.Context choiceCtx = ChoiceProperties.context(tx, o, null);
                        MetadataFields.validateAllOptions(MetadataFields.reference(o, fieldKind).getEReferenceType(),
                                options, choiceCtx);
                        MdObject added = MetadataFields.add(o, fieldKind, name, buildTypeDescription(tx, pt, version), synonymRu, comment);
                        MetadataFields.applyOptions(added, options, ChoiceProperties.context(tx, o, added));
                        r.properties = MetadataFields.readOptions(added);
                        return null;
                    }
                });
                // BM commit mutates the in-memory model only; force the DT export so the change is
                // serialized to the .mdo on disk (IBmModelManager.forceExport, the model->files step).
                r.applied = true;
                IDtProject dtProject = mm.getDtProject(model);
                boolean exported = dtProject != null && mm.forceExport(dtProject, fieldOwnerTopFqn(ownerFqn));
                r.message = "written: added " + fieldKind + " \"" + name + "\" to " + ownerFqn
                        + (exported ? " (export requested)"
                                : " – WARNING: committed in-memory but export was not accepted");
            } catch (RuntimeException ex) {
                r.ok = false;
                r.message = (r.applied ? "export failed after commit: " : "apply failed (nothing committed): ") + ex.getClass().getSimpleName()
                        + (ex.getMessage() != null ? ": " + ex.getMessage() : "");
            }
        }
        return r;
    }

    private AddAttrResult addMember(AddAttrResult result, IBmModel model, IBmModelManager manager,
            IProject project, String synonym, String comment, boolean apply) {
        boolean section = "tabularSection".equals(result.kind);
        try {
            var task = new AbstractBmTask<Boolean>("edt-bridge.addMetadataMember") {
                @Override public Boolean execute(IBmTransaction tx, IProgressMonitor monitor) {
                    EObject owner = tx.getTopObjectByFqn(result.ownerFqn);
                    result.ownerFound = owner != null;
                    if (owner == null) throw new IllegalArgumentException("owner object not found: " + result.ownerFqn);
                    result.ownerType = owner.eClass().getName();
                    EReference ref = memberReference(owner, result.kind);
                    result.ownerSupportsAttributes = true;
                    String segment = section ? "TabularSection" : "EnumValue";
                    result.fqn = result.ownerFqn + "." + segment + "." + result.name;
                    if (section) {
                        result.conflictingFqns = fieldNameConflicts(owner, result.ownerFqn, result.name);
                    } else {
                        MdObject existing = findMember(owner, ref, result.name);
                        if (existing != null) {
                            result.conflictingFqns = List.of(result.ownerFqn + "." + segment + "." + existing.getName());
                        }
                    }
                    result.nameAvailable = result.conflictingFqns.isEmpty();
                    if (!result.nameAvailable) {
                        throw new IllegalArgumentException("metadata member already exists: "
                                + String.join(", ", result.conflictingFqns));
                    }
                    result.plan = "Add " + result.kind + " " + result.fqn;
                    if (!apply) return false;
                    var type = ref.getEReferenceType();
                    EObject value;
                    if (section) {
                        IModelObjectFactory factory = modelObjectFactory();
                        if (factory == null) throw new IllegalArgumentException("EDT model object factory is unavailable");
                        IV8ProjectManager projects = ServiceAccess.get(IV8ProjectManager.class);
                        IV8Project v8Project = projects == null ? null : projects.getProject(project);
                        value = v8Project != null
                                ? factory.create(type, v8Project)
                                : factory.create(type, GatewaySupport.projectVersion(project));
                    } else {
                        value = type.getEPackage().getEFactoryInstance().create(type);
                    }
                    if (!(value instanceof MdObject member)) {
                        throw new IllegalArgumentException("EDT factory did not create " + type.getName());
                    }
                    attachMember(owner, ref, member, result.name, synonym, comment);
                    return true;
                }
            };
            result.applied = apply ? model.execute(task) : model.executeReadonlyTask(task);
            result.ok = true;
            if (result.applied) {
                IDtProject dtProject = manager.getDtProject(model);
                boolean exported = dtProject != null && manager.forceExport(dtProject, result.ownerFqn);
                result.message = "Added " + result.fqn + (exported ? " and serialized the owner"
                        : " in the model; serialization was not confirmed");
            }
        } catch (RuntimeException failure) {
            result.ok = false;
            result.message = (result.applied ? "The model changed, but export failed: " : "Nothing written: ")
                    + GatewaySupport.describeCause(failure);
        }
        return result;
    }

    static EReference memberReference(EObject owner, String kind) {
        String feature;
        if ("enumValue".equals(kind) && owner instanceof com._1c.g5.v8.dt.metadata.mdclass.Enum) {
            feature = "enumValues";
        } else if ("tabularSection".equals(kind) && (owner instanceof Catalog || owner instanceof Document)) {
            feature = "tabularSections";
        } else {
            throw new IllegalArgumentException(kind + " is unavailable for " + owner.eClass().getName());
        }
        return (EReference) owner.eClass().getEStructuralFeature(feature);
    }

    @SuppressWarnings("unchecked")
    private static List<MdObject> members(EObject owner, EReference reference) {
        return (List<MdObject>) owner.eGet(reference);
    }

    private static MdObject findMember(EObject owner, EReference reference, String name) {
        return members(owner, reference).stream().filter(value -> name.equalsIgnoreCase(value.getName()))
                .findFirst().orElse(null);
    }

    /** Catalog and document attributes and tabular sections share a name namespace. */
    static List<String> fieldNameConflicts(EObject owner, String ownerFqn, String name) {
        var conflicts = new ArrayList<String>();
        for (MetadataFields.Field field : MetadataFields.matches(owner, name)) {
            conflicts.add(field.fqn(ownerFqn));
        }
        if (owner instanceof Catalog || owner instanceof Document) {
            MdObject section = findMember(owner, memberReference(owner, "tabularSection"), name);
            if (section != null) conflicts.add(ownerFqn + ".TabularSection." + section.getName());
        }
        return conflicts;
    }

    static void attachMember(EObject owner, EReference reference, MdObject member, String name,
            String synonym, String comment) {
        if (!reference.getEReferenceType().isInstance(member)) {
            throw new IllegalArgumentException("EDT factory returned an unexpected type for " + reference.getName());
        }
        if (findMember(owner, reference, name) != null) {
            throw new IllegalArgumentException("metadata member already exists: " + name);
        }
        member.setName(name);
        member.setUuid(UUID.randomUUID());
        if (synonym != null && !synonym.isBlank()) member.getSynonym().put("ru", synonym);
        if (comment != null && !comment.isBlank()) member.setComment(comment);
        members(owner, reference).add(member);
    }

    static EObject resolveFieldOwner(IBmTransaction tx, String fqn) {
        if (fqn == null) return null;
        if (!fieldOwnerTopFqn(fqn).equals(fqn)) {
            MdObject value = resolveMetadataTarget(tx, fqn);
            return value instanceof BasicTabularSection ? value : null;
        }
        return tx.getTopObjectByFqn(fqn);
    }

    private static String fieldOwnerTopFqn(String fqn) {
        String[] parts = fqn.split("\\.", -1);
        return parts.length == 4 && "TabularSection".equalsIgnoreCase(parts[2])
                ? parts[0] + "." + parts[1] : fqn;
    }

    boolean fieldTypeAllowed(EObject owner, String kind, String typeSpec) {
        if (!"resource".equals(MetadataFields.kind(kind))) return true;
        String ownerType = owner.eClass().getName();
        if (!List.of("AccumulationRegister", "AccountingRegister", "CalculationRegister").contains(ownerType)) return true;
        ParsedType type = parseType(typeSpec);
        return type.valid && type.composite == null && type.kind == TypeKind.NUMBER;
    }

    private static String resourceTypeMessage() {
        return "This register resource requires one explicit numeric type, e.g. Число(15,2); "
                + "composite, reference and defined types are not supported for this resource.";
    }

    // ---- Metadata write: add an HTTP service route (url template + method) -------------------------

    /** Result of {@link #addRoute}. */
    public static final class AddRouteResult {
        public boolean ok;               // validation passed -> an apply would be valid
        public boolean applied;          // a real write happened
        public String serviceFqn;
        public boolean serviceFound;
        public String serviceType;       // resolved eClass name (HTTPService)
        public String name;              // url-template name
        public String template;          // normalized URL template
        public String httpMethod;        // requested HTTP method (upper-cased)
        public String handler;           // handler procedure name
        public Boolean nameAvailable;    // url-template name not already used on the service
        public boolean templateInUse;    // another url-template already uses this template (warning only)
        public boolean httpMethodValid;  // the method resolves to an enum literal
        public Boolean serviceAdopted;   // the service is an adopted object of an extension project
        public String compatibilityMode; // the extension's compatibility mode (read when adopted)
        public String templateUuid;      // generated on apply
        public String methodUuid;        // generated on apply
        public boolean handlerWritten;   // the stub was spliced into the service module
        public String modulePath;        // service module (when the stub was written)
        public String plan;
        public String warning;
        public String message;
    }

    /**
     * Add a route (a URL template plus one HTTP method) to an {@code HTTPService}. Fills the gap where a
     * new route otherwise meant editing the service {@code .mdo} by hand and generating the uuid of both
     * the {@code urlTemplates} block and its nested {@code methods} block. Dry-run by default: resolves
     * the service, checks the template name is free and the HTTP method is a known literal, and returns
     * the plan without writing. {@code apply=true} creates the url template and its method through the
     * model (uuids from {@link UUID#randomUUID}, the same source the other writers use) and serialises the
     * {@code .mdo}; {@code createHandler} additionally splices a handler stub into the service module via
     * {@link BslGateway#addMethod}, addressing it by the service FQN. The {@code edt_support_status =
     * EDITABLE} gate before an apply is the caller's responsibility, as with the other write tools.
     */
    public AddRouteResult addRoute(String projectName, String serviceFqnRaw, String name, String template,
            String httpMethodArg, String handlerArg, String synonymRu, boolean createHandler, boolean apply) {
        AddRouteResult r = new AddRouteResult();
        final String serviceFqn = (serviceFqnRaw == null) ? null : serviceFqnRaw.trim();
        r.serviceFqn = serviceFqn;
        r.name = name;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        if (serviceFqn == null || serviceFqn.isBlank()) {
            r.message = "serviceFqn is required, e.g. HTTPService.Payments";
            return r;
        }
        if (name == null || name.isBlank() || !IDENT.matcher(name).matches()) {
            r.message = "url template name is required and must be a valid 1C identifier: \"" + name + "\"";
            return r;
        }
        if (template == null || template.isBlank()) {
            r.message = "template is required, e.g. /subscribers/{id}";
            return r;
        }
        final String tmpl = template.trim().startsWith("/") ? template.trim() : "/" + template.trim();
        r.template = tmpl;
        final String httpMethod = (httpMethodArg == null || httpMethodArg.isBlank())
                ? "GET" : httpMethodArg.trim().toUpperCase();
        r.httpMethod = httpMethod;
        final String handler = (handlerArg == null || handlerArg.isBlank()) ? name + httpMethod : handlerArg.trim();
        if (!IDENT.matcher(handler).matches()) {
            r.message = "handler is not a valid 1C identifier: \"" + handler + "\"";
            return r;
        }
        r.handler = handler;
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }

        // Stage 1 – resolve the service, check the name is free and the HTTP method is a known literal.
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.addRoute.validate") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                IBmObject svc = tx.getTopObjectByFqn(serviceFqn);
                if (svc == null) {
                    r.message = "HTTP service not found: " + serviceFqn;
                    return null;
                }
                r.serviceFound = true;
                r.serviceType = svc.eClass().getName();
                // An ADOPTED service means an extension project - read the extension's compatibility
                // mode too, because the platform refuses OWN child objects on adopted ones in 8.5.1
                // and below, and nothing before infobase load says so.
                if (svc instanceof MdObject && ((MdObject) svc).getObjectBelonging() != null
                        && "Adopted".equals(((MdObject) svc).getObjectBelonging().getName())) {
                    r.serviceAdopted = Boolean.TRUE;
                    EObject cfg = (EObject) tx.getTopObjectByFqn("Configuration");
                    if (cfg instanceof Configuration) {
                        var mode = ((Configuration) cfg).getConfigurationExtensionCompatibilityMode();
                        r.compatibilityMode = (mode == null) ? null : mode.getLiteral();
                    }
                }
                EStructuralFeature templatesF = svc.eClass().getEStructuralFeature("urlTemplates");
                if (!(templatesF instanceof EReference)) {
                    r.message = "object is not an HTTP service (no urlTemplates): " + r.serviceType;
                    return null;
                }
                boolean used = false;
                Object val = svc.eGet(templatesF);
                if (val instanceof List) {
                    for (Object x : (List<?>) val) {
                        if (x instanceof MdObject && name.equalsIgnoreCase(((MdObject) x).getName())) {
                            used = true;
                        }
                        if (x instanceof EObject) {
                            EStructuralFeature tf = ((EObject) x).eClass().getEStructuralFeature("template");
                            if (tf != null) {
                                Object tv = ((EObject) x).eGet(tf);
                                if (tv != null && tmpl.equalsIgnoreCase(tv.toString())) {
                                    r.templateInUse = true;
                                }
                            }
                        }
                    }
                }
                r.nameAvailable = !used;
                EEnumLiteral lit = resolveHttpMethod((EReference) templatesF, httpMethod);
                r.httpMethodValid = lit != null;
                return null;
            }
        });

        if (r.message != null) {
            return r;
        }
        if (!r.httpMethodValid) {
            r.message = "unsupported httpMethod: \"" + httpMethod + "\" (expected GET, POST, PUT, DELETE, "
                    + "PATCH, HEAD, OPTIONS, ...)";
            return r;
        }
        r.ok = r.serviceFound && Boolean.TRUE.equals(r.nameAvailable) && r.httpMethodValid;
        r.plan = "Add route " + httpMethod + " " + tmpl + " (url template \"" + name + "\") to " + serviceFqn
                + " -> handler " + handler + "()"
                + (createHandler ? " and write its stub into the service module" : "");
        if (Boolean.FALSE.equals(r.nameAvailable)) {
            r.message = "the service already has a url template named \"" + name + "\"";
        } else if (r.templateInUse) {
            r.warning = "another url template already uses the template \"" + tmpl + "\"";
        }
        final String handlerStubText = createHandler ? routeHandlerStub(handler) : null;
        if (r.ok && createHandler) {
            try {
                BslGateway.AddMethodResult preview = new BslGateway().addMethod(projectName, serviceFqn, null, null,
                        handlerStubText, "ОбработчикиСобытий", Boolean.FALSE, false);
                r.modulePath = preview.modulePath;
                if (!preview.ok) {
                    r.warning = appendWarning(r.warning, "handler stub dry-run failed (route .mdo can still be "
                            + "created, or fix the module first): "
                            + (preview.message == null ? "unknown reason" : preview.message));
                }
            } catch (RuntimeException ex) {
                r.warning = appendWarning(r.warning, "handler stub dry-run failed: "
                        + GatewaySupport.describeCause(ex));
            }
        }
        // The construct EDT accepts but the platform refuses to load: an OWN url template on an
        // ADOPTED service, in extension compatibility mode 8.5.1 and below ("Добавление дочерних
        // объектов этого типа к заимствованным в расширениях недопустимо"). EDT validation stays
        // silent and the refusal only surfaces at infobase load - so the plan is where to say it.
        if (Boolean.TRUE.equals(r.serviceAdopted)
                && (r.compatibilityMode == null || Versions.compare(r.compatibilityMode, "8.5.1") <= 0)) {
            String adopted = "the service is ADOPTED: in extension compatibility mode 8.5.1 and below "
                    + "the platform refuses to LOAD an own url template added to an adopted service - "
                    + "EDT validation stays silent, the refusal only comes when the extension is loaded "
                    + "into an infobase. Extension compatibility mode: "
                    + (r.compatibilityMode == null ? "not read" : r.compatibilityMode) + ".";
            r.warning = (r.warning == null) ? adopted : r.warning + " " + adopted;
        }

        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = (r.message == null ? "validation failed" : r.message)
                    + " - apply refused (nothing written).";
            return r;
        }
        final String[] failure = {null};
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.addRoute.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    IBmObject svc = tx.getTopObjectByFqn(serviceFqn);
                    if (svc == null) {
                        failure[0] = "the service disappeared between validation and apply";
                        return null;
                    }
                    EReference templatesF = (EReference) svc.eClass().getEStructuralFeature("urlTemplates");
                    EClass tmplClass = templatesF.getEReferenceType();
                    EObject urlTemplate = tmplClass.getEPackage().getEFactoryInstance().create(tmplClass);
                    MdObject tmd = (MdObject) urlTemplate;
                    tmd.setName(name);
                    UUID templateUuid = UUID.randomUUID();
                    tmd.setUuid(templateUuid);
                    tmd.getSynonym().put("ru", (synonymRu != null && !synonymRu.isBlank()) ? synonymRu : name);
                    urlTemplate.eSet(tmplClass.getEStructuralFeature("template"), tmpl);

                    EReference methodsF = (EReference) tmplClass.getEStructuralFeature("methods");
                    EClass methodClass = methodsF.getEReferenceType();
                    EObject method = methodClass.getEPackage().getEFactoryInstance().create(methodClass);
                    MdObject mmd = (MdObject) method;
                    mmd.setName(httpMethod);
                    UUID methodUuid = UUID.randomUUID();
                    mmd.setUuid(methodUuid);
                    mmd.getSynonym().put("ru", httpMethod);
                    method.eSet(methodClass.getEStructuralFeature("handler"), handler);
                    EStructuralFeature hmF = methodClass.getEStructuralFeature("httpMethod");
                    EEnumLiteral lit = resolveHttpMethod(templatesF, httpMethod);
                    method.eSet(hmF, (lit.getInstance() != null) ? lit.getInstance() : lit);

                    @SuppressWarnings("unchecked")
                    List<EObject> methods = (List<EObject>) urlTemplate.eGet(methodsF);
                    methods.add(method);
                    @SuppressWarnings("unchecked")
                    List<EObject> templates = (List<EObject>) svc.eGet(templatesF);
                    templates.add(urlTemplate);

                    r.templateUuid = templateUuid.toString();
                    r.methodUuid = methodUuid.toString();
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.applied = false;
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        // BM commit mutates the in-memory model only; force the DT export so the change reaches the .mdo.
        IDtProject dtProject = mm.getDtProject(model);
        boolean exported = dtProject != null && mm.forceExport(dtProject, serviceFqn);
        r.applied = true;
        r.message = "written: added route " + httpMethod + " " + tmpl + " to " + serviceFqn
                + (exported ? " (serialized to .mdo)"
                        : " - WARNING: committed in-memory but forceExport did not persist (.mdo unchanged)");

        if (createHandler) {
            try {
                BslGateway.AddMethodResult am = new BslGateway().addMethod(projectName, serviceFqn, null, null,
                        handlerStubText, "ОбработчикиСобытий", Boolean.FALSE, true);
                if (am.applied) {
                    r.handlerWritten = true;
                    r.modulePath = am.modulePath;
                } else {
                    r.warning = appendWarning(r.warning, "route created, but the handler stub was not written: "
                            + (am.message == null ? "unknown reason" : am.message));
                }
            } catch (RuntimeException ex) {
                r.warning = appendWarning(r.warning, "route created, but the handler stub could not be written: "
                        + GatewaySupport.describeCause(ex));
            }
        }
        return r;
    }

    private static String routeHandlerStub(String handler) {
        return "Функция " + handler + "(Запрос)\n"
                + "\t// TODO: реализовать обработчик; вернуть HTTPСервисОтвет.\n"
                + "\tОтвет = Новый HTTPСервисОтвет(200);\n"
                + "\tВозврат Ответ;\n"
                + "КонецФункции";
    }

    /** Resolve an HTTP method name to the {@code httpMethod} enum literal of a service's method class,
     *  by literal then by name; null when the enum has no such member. */
    private static EEnumLiteral resolveHttpMethod(EReference urlTemplatesRef, String httpMethod) {
        EClass tmplClass = urlTemplatesRef.getEReferenceType();
        EStructuralFeature methodsF = tmplClass.getEStructuralFeature("methods");
        if (!(methodsF instanceof EReference)) {
            return null;
        }
        EClass methodClass = ((EReference) methodsF).getEReferenceType();
        EStructuralFeature hmF = methodClass.getEStructuralFeature("httpMethod");
        if (hmF == null || !(hmF.getEType() instanceof EEnum)) {
            return null;
        }
        EEnum en = (EEnum) hmF.getEType();
        EEnumLiteral lit = en.getEEnumLiteralByLiteral(httpMethod);
        return (lit != null) ? lit : en.getEEnumLiteral(httpMethod);
    }

    /** Join a second warning onto an existing one (null-safe), separated by "; ". */
    private static String appendWarning(String existing, String more) {
        return (existing == null || existing.isBlank()) ? more : existing + "; " + more;
    }

    // ---- Metadata write, Phase 2: remove attribute (DESTRUCTIVE; reference-checked) -----------------

    /** Result of {@link #removeAttribute}. */
    public static final class RemoveAttrResult {
        public boolean ok;            // safe to remove: attr found AND (not referenced OR forced)
        public boolean applied;       // a real removal happened
        public String ownerFqn;
        public String ownerType;
        public boolean ownerFound;
        public String name;
        public boolean attrFound;
        public Integer refCount;      // total inbound references (null if not checked)
        public int externalRefCount;  // references from OTHER top objects (the block driver)
        public boolean referenced;    // = externalRefCount > 0
        public boolean forced;
        public List<MetadataReadGateway.Ref> refs = new ArrayList<>(); // sample of referencing sources
        public String plan;
        public String message;
    }

    /**
     * Phase-2 write tool: remove an attribute from a metadata object. DESTRUCTIVE – removing an
     * attribute is a schema change (drops the column in a real infobase). Checks inbound references
     * first (BM cross-reference index): if referenced, removal is blocked unless {@code force=true}.
     * Dry-run by default ({@code apply=false}) reports references + the plan. The caller must verify
     * {@code edt_support_status = EDITABLE} before any apply.
     */
    public RemoveAttrResult removeAttribute(String projectName, String ownerFqnRaw, String name,
            boolean apply, boolean force) {
        RemoveAttrResult r = new RemoveAttrResult();
        final String ownerFqn = normalizeOwnerFqn(ownerFqnRaw);
        r.ownerFqn = ownerFqn;
        r.name = name;
        r.forced = force;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        if (name == null || name.isBlank()) {
            r.message = "attribute name is required";
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }

        // Stage 1 – locate the attribute and collect its inbound references (read).
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.removeAttribute.inspect") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                IBmObject o = tx.getTopObjectByFqn(ownerFqn);
                if (o == null) {
                    r.message = "owner object not found: " + ownerFqn;
                    return null;
                }
                r.ownerFound = true;
                r.ownerType = o.eClass().getName();
                EStructuralFeature f = o.eClass().getEStructuralFeature("attributes");
                if (f == null) {
                    r.message = "owner has no 'attributes': " + r.ownerType;
                    return null;
                }
                IBmObject attr = null;
                Object val = o.eGet(f);
                if (val instanceof List) {
                    for (Object x : (List<?>) val) {
                        if (x instanceof MdObject && name.equalsIgnoreCase(((MdObject) x).getName())
                                && x instanceof IBmObject) {
                            attr = (IBmObject) x;
                            break;
                        }
                    }
                }
                if (attr == null) {
                    r.message = MetadataFields.missingMessage(o, ownerFqn, "attribute", name);
                    return null;
                }
                r.attrFound = true;
                // The BM xref index also counts the owner's own internal plumbing (producedTypes,
                // own forms, presentation) – those are NOT a breakage signal and EDT updates them on
                // removal. Only references from OTHER top objects matter, so classify and block on those.
                Collection<IBmCrossReference> refs = tx.getReferences(attr.bmGetUri());
                r.refCount = refs.size();
                String ownerPrefix = ownerFqn + ".";
                int ext = 0;
                for (IBmCrossReference xr : refs) {
                    IBmObject src = xr.getObject();
                    if (src == null) {
                        continue;
                    }
                    IBmObject top = src.bmGetTopObject();
                    String topFqn = (top != null) ? top.bmGetFqn() : src.bmGetFqn();
                    boolean internal = topFqn == null || topFqn.equals(ownerFqn) || topFqn.startsWith(ownerPrefix);
                    if (internal) {
                        continue;
                    }
                    ext++;
                    if (r.refs.size() < 20) {
                        MetadataReadGateway.Ref e = new MetadataReadGateway.Ref();
                        e.sourceFqn = topFqn;
                        e.sourceType = (top != null) ? top.eClass().getName() : src.eClass().getName();
                        e.feature = (xr.getFeature() != null) ? xr.getFeature().getName() : null;
                        e.sourceUri = src.bmGetUriAsString();
                        r.refs.add(e);
                    }
                }
                r.externalRefCount = ext;
                r.referenced = ext > 0;
                return null;
            }
        });

        if (!r.attrFound) {
            return r; // owner/attr-not-found message already set
        }
        r.ok = !r.referenced || force;
        r.plan = "Remove attribute \"" + name + "\" from " + ownerFqn + " (inbound references: "
                + r.refCount + " total, " + r.externalRefCount + " external)";
        if (r.referenced && !force) {
            r.message = "attribute is referenced by " + r.externalRefCount + " other object(s) – removal "
                    + "blocked; pass force=true to remove anyway (this will break those references). "
                    + "Note: BSL text references may not be captured by the model index.";
        }

        // Stage 2 – apply: remove from the containment, commit, serialize. Refused when not ok.
        if (apply) {
            if (!r.ok) {
                r.message = (r.message == null ? "cannot remove" : r.message)
                        + " – apply refused (nothing removed).";
                return r;
            }
            try {
                model.execute(new AbstractBmTask<Object>("edt-bridge.removeAttribute.apply") {
                    @Override
                    public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                        IBmObject o = tx.getTopObjectByFqn(ownerFqn);
                        EStructuralFeature f = o.eClass().getEStructuralFeature("attributes");
                        Object val = o.eGet(f);
                        if (val instanceof List) {
                            Iterator<?> it = ((List<?>) val).iterator();
                            while (it.hasNext()) {
                                Object x = it.next();
                                if (x instanceof MdObject && name.equalsIgnoreCase(((MdObject) x).getName())) {
                                    it.remove();
                                    break;
                                }
                            }
                        }
                        return null;
                    }
                });
                IDtProject dtProject = mm.getDtProject(model);
                boolean exported = dtProject != null && mm.forceExport(dtProject, ownerFqn);
                r.applied = true;
                r.message = "removed attribute \"" + name + "\" from " + ownerFqn
                        + (exported ? " (serialized to .mdo)"
                                : " – WARNING: removed in-memory but forceExport did not persist (.mdo unchanged)");
            } catch (RuntimeException ex) {
                r.applied = false;
                r.message = "remove failed (nothing committed): " + ex.getClass().getSimpleName()
                        + (ex.getMessage() != null ? ": " + ex.getMessage() : "");
            }
        }
        return r;
    }

    // ---- Metadata write, Phase 2: modify attribute (type / synonym / comment) ----------------------

    /** Result of {@link #modifyAttribute}. */
    public static final class ModifyAttrResult {
        public boolean ok;
        public boolean applied;
        public String ownerFqn;
        public String ownerType;
        public boolean ownerFound;
        public boolean attrFound;
        public String name;
        public String kind;
        public Map<String, Object> properties = new java.util.LinkedHashMap<>();
        public String currentType;    // rendered current value type
        public boolean typeChange;
        public String newType;        // parsed display of the requested type
        public boolean typeValid;
        public String refFqn;         // for a new reference type
        public Boolean refResolved;
        public boolean synonymChange;
        public boolean commentChange;
        public String plan;
        public String warning;
        public String message;
    }

    /**
     * Phase-2 write tool: modify an existing attribute – its type, ru synonym and/or comment. At least
     * one change must be requested. Changing the TYPE may break backward compatibility (data + code) –
     * a warning is returned. Dry-run by default ({@code apply=false}). Caller verifies
     * {@code edt_support_status = EDITABLE} before apply.
     */
    public ModifyAttrResult modifyAttribute(String projectName, String ownerFqnRaw, String name,
            String newType, String newSynonymRu, String newComment, boolean apply) {
        return modifyAttribute(projectName, ownerFqnRaw, name, newType, newSynonymRu, newComment, null, apply);
    }

    public ModifyAttrResult modifyAttribute(String projectName, String ownerFqnRaw, String name,
            String newType, String newSynonymRu, String newComment, String kind, boolean apply) {
        return modifyAttribute(projectName, ownerFqnRaw, name, newType, newSynonymRu, newComment, kind, Map.of(), apply);
    }

    public ModifyAttrResult modifyAttribute(String projectName, String ownerFqnRaw, String name,
            String newType, String newSynonymRu, String newComment, String kind, Map<String, Object> options, boolean apply) {
        final String fieldKind = MetadataFields.kind(kind);
        ModifyAttrResult r = new ModifyAttrResult();
        r.kind = fieldKind;
        final String ownerFqn = normalizeOwnerFqn(ownerFqnRaw);
        r.ownerFqn = ownerFqn;
        r.name = name;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        if (name == null || name.isBlank()) {
            r.message = "attribute name is required";
            return r;
        }
        boolean wantType = newType != null && !newType.isBlank();
        boolean wantSyn = newSynonymRu != null;
        boolean wantComment = newComment != null;
        if (!wantType && !wantSyn && !wantComment && options.isEmpty()) {
            r.message = "nothing to change – provide at least one of newType, newSynonymRu, newComment";
            return r;
        }
        r.typeChange = wantType;
        r.synonymChange = wantSyn;
        r.commentChange = wantComment;
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        final ParsedType pt = wantType ? parseType(newType) : null;
        if (wantType) {
            r.typeValid = pt.valid;
            r.newType = pt.display;
        }

        // Stage 1 – find the attribute, capture its current type, validate the new type's references.
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.modifyAttribute.inspect") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                EObject o = resolveFieldOwner(tx, ownerFqn);
                if (o == null) {
                    r.message = "owner object not found: " + ownerFqn;
                    return null;
                }
                r.ownerFound = true;
                r.ownerType = o.eClass().getName();
                MdObject attr = MetadataFields.find(o, fieldKind, name);
                if (attr == null) {
                    r.message = MetadataFields.missingMessage(o, ownerFqn, fieldKind, name);
                    return null;
                }
                r.attrFound = true;
                r.properties = MetadataFields.readOptions(attr);
                try { MetadataFields.validateAllOptions(attr.eClass(), options, ChoiceProperties.context(tx, o, attr)); }
                catch (IllegalArgumentException invalid) { r.message = invalid.getMessage(); return null; }
                if (attr instanceof BasicFeature) {
                    r.currentType = GatewaySupport.renderType(((BasicFeature) attr).getType());
                }
                if (wantType && pt.valid && !fieldTypeAllowed(o, fieldKind, newType)) {
                    r.typeValid = false;
                    r.message = resourceTypeMessage();
                    return null;
                }
                if (wantType && pt.valid) {
                    for (ParsedType part : partsOf(pt)) {
                        if (part.refFqn != null) {
                            if (r.refFqn == null) {
                                r.refFqn = part.refFqn;
                            }
                            if (tx.getTopObjectByFqn(part.refFqn) == null) {
                                r.refResolved = Boolean.FALSE;
                                r.refFqn = part.refFqn;
                                break;
                            }
                            r.refResolved = Boolean.TRUE;
                        }
                    }
                    if (r.refFqn == null || Boolean.TRUE.equals(r.refResolved)) {
                        try {
                            buildTypeDescription(tx, pt, GatewaySupport.projectVersion(p));
                        } catch (RuntimeException badType) {
                            r.typeValid = false;
                            r.message = "type could not be built: " + GatewaySupport.describeCause(badType);
                        }
                    }
                }
                return null;
            }
        });

        if (!r.attrFound || r.message != null) {
            return r;
        }
        r.ok = (!wantType || (r.typeValid && (r.refFqn == null || Boolean.TRUE.equals(r.refResolved))));
        StringBuilder plan = new StringBuilder("Modify " + fieldKind + " \"" + name + "\" in " + ownerFqn + ":");
        if (wantType) {
            plan.append(" type ").append(r.currentType != null ? r.currentType : "?").append(" → ").append(r.newType);
        }
        if (wantSyn) {
            plan.append(" synonym(ru) → \"").append(newSynonymRu).append("\"");
        }
        if (wantComment) {
            plan.append(" comment → \"").append(newComment).append("\"");
        }
        if (!options.isEmpty()) { plan.append(" properties ").append(options); }
        r.plan = plan.toString();
        if (wantType) {
            r.warning = "changing a field's type can break backward compatibility (infobase data and code).";
            if (!r.typeValid && r.message == null) {
                r.message = "type not recognized: \"" + newType + "\"";
            } else if (r.refFqn != null && Boolean.FALSE.equals(r.refResolved)) {
                r.message = "reference target not found: " + r.refFqn;
            }
        }

        // Stage 2 – apply.
        if (apply) {
            if (!r.ok) {
                r.message = (r.message == null ? "cannot modify" : r.message) + " – apply refused (nothing changed).";
                return r;
            }
            final Version version = GatewaySupport.projectVersion(p);
            try {
                model.execute(new AbstractBmTask<Object>("edt-bridge.modifyAttribute.apply") {
                    @Override
                    public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                        EObject o = resolveFieldOwner(tx, ownerFqn);
                        if (o == null) throw new IllegalArgumentException("owner object disappeared: " + ownerFqn);
                        if (wantType && !fieldTypeAllowed(o, fieldKind, newType)) {
                            throw new IllegalArgumentException(resourceTypeMessage());
                        }
                        MdObject existingField = MetadataFields.find(o, fieldKind, name);
                        ChoiceProperties.Context choiceCtx = ChoiceProperties.context(tx, o, existingField);
                        MetadataFields.validateAllOptions(existingField.eClass(), options, choiceCtx);
                        MdObject modified = MetadataFields.modify(o, fieldKind, name,
                                wantType ? buildTypeDescription(tx, pt, version) : null,
                                newSynonymRu, newComment);
                        MetadataFields.applyOptions(modified, options, ChoiceProperties.context(tx, o, modified));
                        r.properties = MetadataFields.readOptions(modified);
                        return null;
                    }
                });
                r.applied = true;
                IDtProject dtProject = mm.getDtProject(model);
                boolean exported = dtProject != null && mm.forceExport(dtProject, fieldOwnerTopFqn(ownerFqn));
                r.message = "modified " + fieldKind + " \"" + name + "\" in " + ownerFqn
                        + (exported ? " (export requested)"
                                : " – WARNING: changed in-memory but export was not accepted");
            } catch (RuntimeException ex) {
                r.ok = false;
                r.message = (r.applied ? "export failed after commit: " : "modify failed (nothing committed): ") + ex.getClass().getSimpleName()
                        + (ex.getMessage() != null ? ": " + ex.getMessage() : "");
            }
        }
        return r;
    }

    // ---- Metadata write, Phase 2: rename via EDT's native refactoring engine -----------

    /** One change item in a rename refactoring's plan (the dry-run preview). */
    public static final class RenameItem {
        public String name;       // human-readable description of the change
        public boolean optional;  // the item may be unchecked (engine offers it as optional)
        public boolean checked;   // selected to be applied
    }

    /** One validation problem reported by the refactoring engine (a blocker for apply). */
    public static final class RenameProblem {
        public String kind;       // problem class simple name (EditingForbiddenProblem, ...)
        public String object;     // best-effort FQN / description of the problematic object
    }

    /** Result of {@link #renameObject}. */
    public static final class RenameResult {
        public boolean ok;            // dry-run valid (refactoring built, no problems) → an apply would run
        public boolean applied;       // the cascade was performed
        public String targetFqn;
        public boolean targetFound;
        public boolean preview;
        public String targetType;     // EClass of the resolved target
        public boolean topObject;     // target is a top metadata object (the widest blast radius)
        public String currentName;
        public String newName;
        public boolean nameValid;     // newName is a legal 1C identifier and differs from the current name
        public boolean forced;
        public int refactoringCount;  // number of IRefactoring (base config + adopted extension counterparts)
        public String targetPath;
        public int affectedFileCount;
        public int nativeChangeCount;
        public int nativeTextEditCount;
        public Integer editCount = 0;
        public boolean editCountComplete = true;
        public boolean coverageComplete = true;
        public int selectedItemCount;
        public int unmappedItemCount;
        public int unknownChangeCount;
        public List<String> unmappedItems = new ArrayList<>();
        public List<BslRefactorGateway.AffectedFile> affectedFiles = new ArrayList<>();
        public boolean truncated;     // the item list was capped
        public List<RenameItem> items = new ArrayList<>();
        public List<RenameProblem> problems = new ArrayList<>();
        public String plan;
        public String warning;
        public String message;
    }

    /** Max items returned in the dry-run preview (the cascade can touch very many objects). */
    private static final int RENAME_ITEM_CAP = 300;

    /**
     * Phase-2 flagship write tool: rename a metadata object OR a child member (attribute,
     * dimension, resource, ...) and cascade every reference in metadata AND BSL, using EDT's OWN
     * refactoring engine ({@link IMdRefactoringService#createMdObjectRenameRefactoring}) – not a brittle
     * text replace. Two stages by {@code apply}:
     * <ul>
     *   <li>{@code apply=false} (default) – DRY-RUN: resolve the target, build the refactoring(s) and
     *       return their change items ({@code getItems}) + validation problems ({@code getStatus}),
     *       performing nothing.
     *   <li>{@code apply=true} – perform the cascade via {@code IRefactoring.perform()}, run inside
     *       {@link IProjectOperationApi#performExclusiveOperation} (the build pipeline is suspended and
     *       the project locked – exactly how EDT's own editor applies a name change). The engine manages
     *       its own BM write transactions and serializes the touched objects.
     * </ul>
     * Renaming is the widest backward-compatibility surface: a rename is breaking for peer
     * configurations, so an apply additionally requires {@code force=true} (the owner's explicit
     * override) on top of the configured token. The {@code edt_support_status = EDITABLE} gate before an
     * apply is the caller's responsibility.
     */
    public RenameResult renameObject(String projectName, String targetFqn, String newName,
            boolean apply, boolean force) {
        RenameResult r = new RenameResult();
        r.targetFqn = targetFqn;
        r.newName = newName;
        r.forced = force;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        if (targetFqn == null || targetFqn.isBlank()) {
            r.message = "targetFqn is required";
            return r;
        }
        if (newName == null || newName.isBlank() || !IDENT.matcher(newName).matches()) {
            r.message = "newName is not a valid 1C identifier: \"" + newName
                    + "\" (letters/digits/underscore; must not start with a digit, no spaces)";
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        IMdRefactoringService service = ServiceAccess.get(IMdRefactoringService.class);
        if (service == null) {
            r.message = "md refactoring service unavailable (EDT refactoring bundles not active)";
            return r;
        }

        // Stage 1 – resolve the target and BUILD the refactoring (read-only). Building is pure analysis
        // (it computes the change list + problems), so it is safe inside a read-only BM transaction,
        // which also guarantees the MdObject we hand to the engine is live. perform() happens later,
        // OUTSIDE any transaction (it opens its own write transactions via a batch session).
        final List<IRefactoring> built = new ArrayList<>();
        final List<IRefactoringItem> allItems = new ArrayList<>();
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.rename.build") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                EObject target = tx.getTopObjectByFqn(targetFqn);
                boolean top = target instanceof MdObject;
                if (!top) {
                    // Not a top object – resolve a child member by its full FQN (e.g.
                    // Catalog.Контрагенты.Attribute.ИНН). The FQN is the top object (first two segments)
                    // followed by (kind, name) pairs; walk them by name (a child MdObject does NOT
                    // support bmGetFqn, only top objects do).
                    String[] segs = targetFqn.split("\\.");
                    if (segs.length >= 4 && segs.length % 2 == 0) {
                        EObject topObj = tx.getTopObjectByFqn(segs[0] + "." + segs[1]);
                        if (topObj instanceof MdObject) {
                            target = resolveChild(topObj, segs, 2);
                        }
                    }
                }
                if (!(target instanceof MdObject)) {
                    r.message = "target not found: " + targetFqn;
                    return null;
                }
                MdObject md = (MdObject) target;
                r.targetFound = true;
                r.targetType = md.eClass().getName();
                r.topObject = top;
                r.currentName = md.getName();
                try { r.targetPath = BslRefactorGateway.resourcePath(md); }
                catch (RuntimeException unavailable) {
                    r.coverageComplete = false;
                    r.editCountComplete = false;
                    r.unmappedItems.add("Target file mapping unavailable: " + unavailable.getClass().getSimpleName());
                }
                if (newName.equals(r.currentName)) {
                    r.nameValid = false;
                    r.message = "newName equals the current name: " + newName;
                    return null;
                }
                r.nameValid = true;
                Collection<IRefactoring> refs = service.createMdObjectRenameRefactoring(md, newName);
                if (refs != null) {
                    built.addAll(refs);
                }
                r.refactoringCount = built.size();
                for (IRefactoring rf : built) {
                    try {
                        if (rf.getStatus() != null) {
                            for (IRefactoringProblem pr : rf.getStatus().getProblems()) {
                                RenameProblem rp = new RenameProblem();
                                rp.kind = pr.getClass().getSimpleName();
                                rp.object = describeProblemObject(pr.getObject());
                                r.problems.add(rp);
                            }
                        }
                        for (IRefactoringItem it : rf.getItems()) {
                            allItems.add(it);
                            if (r.items.size() >= RENAME_ITEM_CAP) {
                                r.truncated = true;
                                continue;
                            }
                            RenameItem ri = new RenameItem();
                            ri.name = it.getName();
                            ri.optional = it.isOptional();
                            ri.checked = it.isChecked();
                            r.items.add(ri);
                        }
                    } catch (RuntimeException unavailable) {
                        r.coverageComplete = false;
                        r.editCountComplete = false;
                        r.unmappedItems.add("Refactoring items unavailable: " + unavailable.getClass().getSimpleName());
                    }
                }
                BslRefactorGateway.Result preview = BslRefactorGateway.previewItems(allItems);
                BslRefactorGateway.includeTargetPath(preview, r.targetPath);
                r.affectedFiles = preview.affectedFiles;
                r.affectedFileCount = preview.affectedFileCount;
                r.nativeChangeCount = preview.changeCount;
                r.nativeTextEditCount = preview.nativeTextEditCount;
                r.editCountComplete &= preview.editCountComplete;
                r.editCount = r.editCountComplete ? preview.editCount : null;
                r.coverageComplete &= preview.coverageComplete;
                r.selectedItemCount = preview.selectedItemCount;
                r.unmappedItemCount = preview.unmappedItemCount;
                r.unknownChangeCount = preview.unknownChangeCount;
                r.unmappedItems.addAll(preview.unmappedItems);
                return null;
            }
        });

        if (!r.targetFound || !r.nameValid) {
            return r; // message already set
        }
        r.ok = r.refactoringCount > 0 && r.problems.isEmpty();
        r.plan = "Rename " + (r.topObject ? "object" : "attribute/member") + " \"" + r.currentName
                + "\" → \"" + newName + "\" in " + targetFqn + " (affected changes: "
                + r.items.size() + (r.truncated ? "+" : "") + ", refactorings: " + r.refactoringCount + ")";
        r.warning = "a rename changes the metadata contract and BREAKS backward compatibility for "
                + "dependent configurations and extensions on other deployments. The cascade touches "
                + "metadata AND BSL across all projects. Requires explicit confirmation (force).";
        if (!r.coverageComplete) r.warning += " Preview coverage is incomplete: paths and counts cover exposed native changes only; "
                + r.unmappedItemCount + " selected item(s) have no native file mapping.";
        if (!r.problems.isEmpty()) {
            r.message = "refactoring engine reported " + r.problems.size() + " problem(s) – apply blocked "
                    + "(e.g. name taken, or object not editable / support-locked).";
        }

        // Stage 2 – apply: perform the cascade. Requires force=true (the breaking-change override) AND a
        // clean dry-run. Runs OUTSIDE the read transaction, inside an exclusive project operation.
        if (apply) {
            if (!force) {
                r.message = "rename is a breaking change for peer configurations – apply "
                        + "refused; pass force=true (owner's explicit override) to perform it.";
                return r;
            }
            if (!r.ok) {
                r.message = (r.message == null ? "cannot rename" : r.message) + " – apply refused (nothing changed).";
                return r;
            }
            try {
                IProjectOperationApi ops = ServiceAccess.get(IProjectOperationApi.class);
                IDtProject dtProject = mm.getDtProject(model);
                final List<IRefactoring> toPerform = built;
                Runnable run = () -> {
                    for (IRefactoring rf : toPerform) {
                        rf.perform();
                    }
                };
                if (ops != null && dtProject != null) {
                    ops.performExclusiveOperation(run, ProjectPipelineJob.BUILD, new NullProgressMonitor(), dtProject);
                } else {
                    // Fallback: the engine still manages its own BM transactions; we just lose the
                    // build-pipeline suspension. Surface that we took the fallback path.
                    run.run();
                    r.warning = (r.warning == null ? "" : r.warning + " ")
                            + "(applied WITHOUT exclusive project lock: IProjectOperationApi/IDtProject unavailable.)";
                }
                r.applied = true;
                r.message = "renamed \"" + r.currentName + "\" → \"" + newName + "\" in " + targetFqn
                        + " – cascade performed across metadata + BSL.";
            } catch (Exception ex) {
                r.applied = false;
                r.message = "apply failed (cascade may be partial – verify the working tree): "
                        + ex.getClass().getSimpleName() + (ex.getMessage() != null ? ": " + ex.getMessage() : "");
            }
        }
        return r;
    }

    /**
     * Resolve a child {@link MdObject} from its FQN segments: from {@code container}, consume the
     * remaining (kind, name) pairs starting at {@code idx}, descending one named child per pair. The
     * kind segment (e.g. "Attribute"/"TabularSection"/"Form") disambiguates when names collide – a
     * child's eClass name ends with it (CatalogAttribute → "Attribute"). Child objects do not expose
     * a BM FQN, so this name-walk is how a nested member is located.
     */
    private MdObject resolveChild(EObject container, String[] segs, int idx) {
        EObject cur = container;
        for (int i = idx; i + 1 < segs.length; i += 2) {
            String kind = segs[i];
            String name = segs[i + 1];
            MdObject byNameKind = null;
            MdObject byName = null;
            for (EReference ref : cur.eClass().getEAllContainments()) {
                if (ref.isDerived() || ref.isTransient()) {
                    continue;
                }
                Object val;
                try {
                    val = cur.eGet(ref);
                } catch (RuntimeException e) {
                    continue;
                }
                List<?> list = (val instanceof List) ? (List<?>) val
                        : (val instanceof EObject) ? List.of(val) : List.of();
                for (Object x : list) {
                    if (!(x instanceof MdObject)) {
                        continue;
                    }
                    MdObject md = (MdObject) x;
                    if (!name.equals(md.getName())) {
                        continue;
                    }
                    if (md.eClass().getName().endsWith(kind)) {
                        byNameKind = md;
                    } else if (byName == null) {
                        byName = md;
                    }
                }
            }
            MdObject next = (byNameKind != null) ? byNameKind : byName;
            if (next == null) {
                return null;
            }
            cur = next;
        }
        return (cur instanceof MdObject) ? (MdObject) cur : null;
    }

    /** Best-effort label for a refactoring problem's object: its BM FQN, else its eClass name. */
    private String describeProblemObject(EObject o) {
        if (o == null) {
            return null;
        }
        if (o instanceof IBmObject) {
            String f = ((IBmObject) o).bmGetFqn();
            if (f != null && !f.isBlank()) {
                return f;
            }
        }
        return o.eClass().getName();
    }

    // ---- Metadata write, Phase 2: delete a metadata object (inverse of create) ----------

    /** Native delete plan plus a bounded, explicitly non-semantic reference audit. */
    public static final class DeleteObjectResult {
        public boolean ok;
        public boolean applied;       // native apply started; inspect applyMayBePartial and deletionConfirmed
        public boolean applyStarted;
        public boolean applyMayBePartial;
        public boolean deletionConfirmed;
        public Boolean targetStillPresent;
        public boolean afterAuditComplete;
        public Boolean requestedExportsAccepted;
        public Boolean requestedExportsCompleted;
        public DeleteExportSynchronization.Result exportSynchronization;
        public List<String> requestedExports = new ArrayList<>();
        public String afterAuditCoverage = "Accepted target-project exports use a bounded native EXP_O/EXP_B "
                + "completion barrier. Native deletion can affect other objects/projects asynchronously; afterAuditComplete=false "
                + "means the after-audit is an observation, not a fully settled remaining-reference count.";
        public String verificationCoverage = "deletionConfirmed verifies target absence in the live BM model; "
                + "disk export, runtime behavior and a complete reference cascade are not verified";
        public String targetFqn;
        public boolean targetFound;
        public boolean preview;
        public String targetType;
        public boolean topObject;
        public String name;
        public boolean forced;
        public int refactoringCount;
        public boolean nativeDeleteReady;
        public boolean nativePreviewComplete = true;
        public boolean truncated;
        public Integer indexedRefCount;
        public List<MetadataReadGateway.Ref> indexedRefs = new ArrayList<>();
        public DeleteReferenceAuditGateway.Result referenceAudit;
        public DeleteReferenceAuditGateway.Result remainingPossibleReferences;
        public int retainedFormControlsWithoutDataPath;
        public List<DeleteReferenceAuditGateway.UnboundControl> retainedFormControls = new ArrayList<>();
        public String formControlCoverage = "Before/after stored XML or text-buffer controls matched by unique "
                + "file/name/type; controls can remain after native deletion clears dataPath. This is a bounded "
                + "observation, not proof that every unbound control was found.";
        public List<RenameItem> items = new ArrayList<>();
        public List<RenameProblem> problems = new ArrayList<>();
        public String plan;
        public String warning;
        public String message;
    }

    /**
     * Build and optionally perform EDT's native metadata delete. The native item list does not prove
     * that BSL, query strings or dynamic-list bindings will be rewritten. A separate bounded audit
     * reports possible references before and after apply; force is required for every apply.
     */
    public DeleteObjectResult deleteObject(String projectName, String targetFqn, boolean apply, boolean force) {
        DeleteObjectResult r = new DeleteObjectResult();
        r.targetFqn = targetFqn;
        r.forced = force;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        if (targetFqn == null || targetFqn.isBlank()) {
            r.message = "targetFqn is required";
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = mm == null ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        IMdRefactoringService service = ServiceAccess.get(IMdRefactoringService.class);
        if (service == null) {
            r.message = "md refactoring service unavailable (EDT refactoring bundles not active)";
            return r;
        }
        final List<IRefactoring> built = new ArrayList<>();
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.delete.build") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                MdObject md = resolveMetadataTarget(tx, targetFqn);
                if (md == null) {
                    r.message = "target not found: " + targetFqn;
                    return null;
                }
                r.targetFound = true;
                r.targetType = md.eClass().getName();
                r.topObject = targetFqn.split("\\.").length <= 2;
                r.name = md.getName();
                if (md instanceof IBmObject) {
                    try {
                        Collection<IBmCrossReference> refs = tx.getReferences(((IBmObject) md).bmGetUri());
                        r.indexedRefCount = refs.size();
                        for (IBmCrossReference reference : refs) {
                            if (r.indexedRefs.size() >= 40) break;
                            IBmObject source = reference.getObject();
                            if (source == null) continue;
                            IBmObject top = source.bmGetTopObject();
                            MetadataReadGateway.Ref item = new MetadataReadGateway.Ref();
                            item.sourceFqn = top == null ? source.bmGetFqn() : top.bmGetFqn();
                            item.sourceType = top == null ? source.eClass().getName() : top.eClass().getName();
                            item.feature = reference.getFeature() == null ? null : reference.getFeature().getName();
                            item.sourceUri = source.bmGetUriAsString();
                            r.indexedRefs.add(item);
                        }
                    } catch (RuntimeException unavailable) {
                        r.warning = "BM inbound-reference index could not be read; indexedRefCount is unknown.";
                    }
                }
                IRefactoring deletion = service.createMdObjectDeleteRefactoring(List.of(md));
                if (deletion != null) built.add(deletion);
                r.refactoringCount = built.size();
                for (IRefactoring refactoring : built) {
                    try {
                        if (refactoring.getStatus() != null) {
                            for (IRefactoringProblem problem : refactoring.getStatus().getProblems()) {
                                RenameProblem item = new RenameProblem();
                                item.kind = problem.getClass().getSimpleName();
                                item.object = describeProblemObject(problem.getObject());
                                r.problems.add(item);
                            }
                        }
                        for (IRefactoringItem item : refactoring.getItems()) {
                            if (r.items.size() >= RENAME_ITEM_CAP) {
                                r.truncated = true;
                                r.nativePreviewComplete = false;
                                break;
                            }
                            RenameItem entry = new RenameItem();
                            entry.name = item.getName();
                            entry.optional = item.isOptional();
                            entry.checked = item.isChecked();
                            r.items.add(entry);
                        }
                    } catch (RuntimeException unavailable) {
                        r.nativePreviewComplete = false;
                    }
                }
                return null;
            }
        });
        if (!r.targetFound) return r;
        IProject auditScope = isExternalChildFqn(targetFqn, r.topObject) ? p : null;
        r.referenceAudit = auditDeleteReferences(r.name, auditScope);
        r.nativeDeleteReady = deleteReady(r);
        r.preview = !apply;
        r.ok = apply ? (r.nativeDeleteReady && force) : r.nativeDeleteReady;
        r.plan = "Native delete " + (r.topObject ? "object" : "member") + " \"" + r.name + "\" (" + targetFqn
                + "); native items: " + r.items.size() + (r.truncated ? "+" : "")
                + "; possible reference candidates: " + r.referenceAudit.candidateCount
                + (r.referenceAudit.countIsLowerBound ? "+ (incomplete scan)" : " (within the stated lexical scope)");
        r.warning = appendWarning(r.warning, "Deletion is irreversible. Native changes do not prove a complete "
                + "BSL/query/form cascade; possible references may remain. Form controls can remain with dataPath "
                + "cleared. The reference audit is incomplete semantically, even when scanComplete=true. "
                + "Every apply requires force=true.");
        if (!r.nativeDeleteReady) {
            r.message = r.items.isEmpty() ? "native delete returned no change items; apply refused"
                    : "native delete preview is incomplete, has no checked items, or reports problems; apply refused";
            return r;
        }
        if (!apply) {
            r.message = "dry-run: native delete plan and possible references reported; nothing changed. "
                    + "The native item count is not a reference count. Apply requires force=true.";
            return r;
        }
        if (!force) {
            r.message = "apply refused: force=true is required, including when possible references remain "
                    + "or the audit is incomplete; nothing deleted";
            return r;
        }
        try {
            IProjectOperationApi operations = ServiceAccess.get(IProjectOperationApi.class);
            IDtProject dtProject = mm.getDtProject(model);
            Runnable run = () -> {
                r.applyStarted = true;
                r.applied = true;
                for (IRefactoring refactoring : built) refactoring.perform();
            };
            if (operations != null && dtProject != null) {
                operations.performExclusiveOperation(run, ProjectPipelineJob.BUILD, new NullProgressMonitor(), dtProject);
            } else {
                run.run();
                r.warning = appendWarning(r.warning, "Native apply ran without an exclusive project lock: "
                        + "IProjectOperationApi/IDtProject unavailable.");
            }
            mm.waitAllEnqueuedEventsSent();
            if (dtProject != null) {
                java.util.Set<String> exports = new java.util.LinkedHashSet<>();
                String[] segments = targetFqn.split("\\.");
                exports.add(r.topObject ? "Configuration" : segments[0] + "." + segments[1]);
                for (MetadataReadGateway.Ref reference : r.indexedRefs) {
                    if (reference.sourceFqn != null && !reference.sourceFqn.equals(targetFqn)
                            && !reference.sourceFqn.startsWith(targetFqn + ".")) exports.add(reference.sourceFqn);
                }
                r.requestedExports.addAll(exports);
                r.requestedExportsAccepted = mm.forceExport(dtProject, r.requestedExports);
                mm.waitAllEnqueuedEventsSent();
                r.requestedExportsCompleted = false;
                if (Boolean.TRUE.equals(r.requestedExportsAccepted)) {
                    r.exportSynchronization = DeleteExportSynchronization.await(p, r.requestedExports);
                    r.requestedExportsCompleted = r.exportSynchronization.completed;
                    if (!r.exportSynchronization.completed) {
                        r.warning = appendWarning(r.warning, r.exportSynchronization.message);
                    }
                }
            }
            r.targetStillPresent = model.executeReadonlyTask(new AbstractBmTask<Boolean>("edt-bridge.delete.verify") {
                @Override
                public Boolean execute(IBmTransaction transaction, IProgressMonitor monitor) {
                    return resolveMetadataTarget(transaction, targetFqn) != null;
                }
            });
            r.deletionConfirmed = Boolean.FALSE.equals(r.targetStillPresent);
            r.ok = r.deletionConfirmed;
            r.applyMayBePartial = !r.deletionConfirmed;
            r.message = r.deletionConfirmed ? "native delete completed; target absence confirmed in the live BM model. "
                    + "A complete BSL/query/form cascade has not been established."
                    : "native apply completed, but the target is still present or absence is unconfirmed; inspect the model and working tree";
        } catch (Exception failure) {
            if (failure instanceof InterruptedException) Thread.currentThread().interrupt();
            r.ok = false;
            r.applyMayBePartial = r.applyStarted;
            r.message = (r.applyStarted ? "native apply started; changes or verification may be partial/unknown: "
                    : "native apply failed before execution: ") + GatewaySupport.describeCause(failure);
        }
        if (r.applyStarted) {
            r.remainingPossibleReferences = auditDeleteReferences(r.name, auditScope);
            // The SDK does not expose a complete affected-file list or a global export barrier here.
            r.remainingPossibleReferences.snapshotMayPrecedeNativeExport = true;
            var unbound = DeleteReferenceAuditGateway.retainedUnbound(
                    r.referenceAudit, r.remainingPossibleReferences, r.name);
            r.retainedFormControlsWithoutDataPath = unbound.size();
            r.retainedFormControls = new ArrayList<>(unbound.stream().limit(40).toList());
            r.message += " Remaining possible reference candidates: " + r.remainingPossibleReferences.candidateCount
                    + (r.remainingPossibleReferences.countIsLowerBound ? "+ (incomplete scan)." : " within the stated lexical scope.")
                    + " Retained form controls observed with dataPath cleared: " + unbound.size() + "."
                    + " After-audit coverage is incomplete: asynchronous exports not covered by a confirmed "
                    + "scoped wait may still be pending.";
        }
        return r;
    }

    static boolean deleteReady(DeleteObjectResult result) {
        return result.refactoringCount > 0 && result.problems.isEmpty()
                && result.nativePreviewComplete && !result.truncated
                && result.items.stream().anyMatch(item -> item.checked);
    }

    static MdObject resolveMetadataTarget(IBmTransaction transaction, String targetFqn) {
        String[] segments = targetFqn.split("\\.", -1);
        for (String segment : segments) {
            if (segment.isBlank() || !segment.equals(segment.strip())) return null;
        }
        if (segments.length <= 2) {
            EObject target = transaction.getTopObjectByFqn(targetFqn);
            return target instanceof MdObject ? (MdObject) target : null;
        }
        if (segments.length % 2 != 0) return null;
        EObject root = transaction.getTopObjectByFqn(segments[0] + "." + segments[1]);
        if (!(root instanceof MdObject)) return null;
        MdObject current = (MdObject) root;
        String rootClass = current.eClass().getName();
        for (int index = 2; index < segments.length; index += 2) {
            String kind = segments[index];
            String name = segments[index + 1];
            List<MdObject> matches = new ArrayList<>();
            for (EReference feature : current.eClass().getEAllContainments()) {
                if (feature.isDerived() || feature.isTransient()) continue;
                boolean formMember = "Form".equalsIgnoreCase(kind) && "forms".equals(feature.getName());
                Object value = current.eGet(feature);
                List<?> children = value instanceof List ? (List<?>) value
                        : value instanceof EObject ? List.of(value) : List.of();
                for (Object child : children) {
                    if (!(child instanceof MdObject candidate) || !name.equalsIgnoreCase(candidate.getName())) continue;
                    String type = candidate.eClass().getName();
                    // Generated member types use either the root or immediate-owner class prefix.
                    // Never accept suffix fragments, infrastructure ancestors or a same-name wrong kind.
                    // External objects reuse DataProcessorForm and ReportForm in the forms containment.
                    if ((formMember && candidate instanceof BasicForm)
                            || (current instanceof BasicTabularSection && "Attribute".equalsIgnoreCase(kind)
                                    && candidate instanceof TabularSectionAttribute)
                            || type.equalsIgnoreCase(kind)
                            || type.equalsIgnoreCase(rootClass + kind)
                            || type.equalsIgnoreCase(current.eClass().getName() + kind)) {
                        matches.add(candidate);
                    }
                }
            }
            if (matches.size() > 1) throw new IllegalArgumentException("ambiguous metadata target: " + targetFqn);
            if (matches.isEmpty()) return null;
            current = matches.get(0);
        }
        return current;
    }

    static boolean isExternalChildFqn(String targetFqn, boolean topObject) {
        if (topObject || targetFqn == null) {
            return false;
        }
        return targetFqn.startsWith("ExternalDataProcessor.") || targetFqn.startsWith("ExternalReport.");
    }

    private static DeleteReferenceAuditGateway.Result auditDeleteReferences(String name, IProject onlyProject) {
        try {
            return new DeleteReferenceAuditGateway().scan(name, onlyProject);
        } catch (Exception failure) {
            DeleteReferenceAuditGateway.Result result = new DeleteReferenceAuditGateway.Result();
            result.errorCount = 1;
            result.countIsLowerBound = true;
            DeleteReferenceAuditGateway.Failure detail = new DeleteReferenceAuditGateway.Failure();
            detail.message = GatewaySupport.describeCause(failure);
            result.failures.add(detail);
            return result;
        }
    }

    // ---- Metadata write, Phase 2: create a top metadata object --------------------------

    /**
     * Normalize the class prefix of a top-object FQN - delegates to
     * {@link GatewaySupport#normalizeOwnerFqn}.
     */
    private static String normalizeOwnerFqn(String fqn) {
        return GatewaySupport.normalizeOwnerFqn(fqn);
    }

    /** Result of {@link #createObject}. */
    public static final class CreateObjectResult {
        public boolean ok;            // dry-run valid → an apply would create
        public boolean applied;       // the object was created
        public String objectType;     // requested Russian kind
        public String eClass;         // resolved MdClass EClass name
        public String name;           // the name the object gets, with the extension prefix
        public String requestedName;  // the name as asked, when the prefix was added to it
        public String namePrefix;     // the prefix of the extension the object goes into
        public String fqn;            // Type.name
        public String synonymRu;
        public boolean nameValid;     // name is a legal 1C identifier
        public boolean typeKnown;     // objectType resolved to an eClass
        public Boolean nameAvailable; // null if not checked
        public boolean configFound;
        public String feature;        // Configuration containment feature it goes into (e.g. catalogs)
        public List<String> rights;   // a role: the rights it starts with on the configuration
        public String rightsFqn;      // a role: the FQN of its Rights.rights once created
        public String formFqn;        // a CommonForm: the FQN of its Form.form once created
        public String modulePath;     // a CommonForm: relative path to Module.bsl once created
        public String packageFqn;     // an XDTOPackage: the FQN of its Package.xdto once created
        public String plan;
        public String warning;
        public String message;
    }

    /**
     * Phase-2 write tool: create a new TOP metadata object (Catalog, Document, Enum,
     * InformationRegister, ...) using EDT's own object factory + per-type initializer (so the object is
     * born valid, with standard attributes/presentations), then register it as a BM top object and link
     * it into the {@code Configuration}. Two stages by {@code apply}:
     * <ul>
     *   <li>{@code apply=false} (default) – DRY-RUN: validate (type → eClass; {@code name} a legal 1C
     *       identifier; FQN free; the {@code Configuration} has a containment feature for the eClass) and
     *       return the plan, creating nothing. In an extension the name gets the extension's prefix.
     *   <li>{@code apply=true} – perform the recipe (from EDT's New-object wizard): {@code factory.create}
     *       → set name/synonym/comment → {@code tx.toTransactionObject} → {@code tx.attachTopObject(fqn)}
     *       → add to the config feature → {@code factory.fillDefaultReferences}, then forceExport the new
     *       object AND the Configuration. Creating an object is additive (non-breaking) → no
     *       {@code force}; still token-gated and {@code edt_support_status} EDITABLE is the caller's gate.
     * </ul>
     * A role also gets its {@code Rights.rights} in the same import: a role keeps its rights as a top
     * object of its own, which EDT's New Role wizard adds next to the object.
     */
    public CreateObjectResult createObject(String projectName, String objectType, String name,
            String synonymRu, String comment, boolean apply) {
        return createObject(projectName, objectType, name, synonymRu, comment, java.util.Map.of(), apply);
    }

    public CreateObjectResult createObject(String projectName, String objectType, String name,
            String synonymRu, String comment, java.util.Map<String, Object> properties, boolean apply) {
        return createObject(projectName, objectType, name, synonymRu, comment, properties, false, apply);
    }

    public CreateObjectResult createObject(String projectName, String objectType, String name,
            String synonymRu, String comment, java.util.Map<String, Object> properties,
            boolean skipPrefix, boolean apply) {
        CreateObjectResult r = new CreateObjectResult();
        r.objectType = objectType;
        r.name = name;
        r.synonymRu = synonymRu;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        if (name == null || name.isBlank() || !IDENT.matcher(name).matches()) {
            r.message = "name is not a valid 1C identifier: \"" + name
                    + "\" (letters/digits/underscore; must not start with a digit, no spaces)";
            return r;
        }
        r.nameValid = true;
        String mdClassName = createClassName(objectType);
        if (mdClassName == null) {
            r.message = io.github.keyfire.edtbridge.core.MetadataObjectTypes.unknownMessage(objectType);
            return r;
        }
        EClassifier classifier = MdClassPackage.eINSTANCE.getEClassifier(mdClassName);
        if (!(classifier instanceof EClass)) {
            r.message = "MdClass eClass not found for type: " + mdClassName;
            return r;
        }
        final EClass eClass = (EClass) classifier;
        r.typeKnown = true;
        r.eClass = mdClassName;
        final boolean role = eClass == MdClassPackage.Literals.ROLE;
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        final IRightInfosService infos;
        try {
            infos = role ? RoleRightsGateway.rightInfos() : null;
        } catch (RuntimeException unavailable) {
            r.message = GatewaySupport.describeCause(unavailable);
            return r;
        }

        // Stage 1 – validate against the live model (read): config present, has a feature for this
        // eClass, and the FQN is free. An object an extension owns takes the extension's prefix.
        final Version projectVersion = GatewaySupport.projectVersion(p);
        final String[] featureName = {null};
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.createObject.validate") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                if (properties != null && !properties.isEmpty()) {
                    EObject draft = eClass.getEPackage().getEFactoryInstance().create(eClass);
                    try { createProperties(tx, draft, properties, projectVersion, false); }
                    catch (IllegalArgumentException | IllegalStateException invalid) { r.message = invalid.getMessage(); return null; }
                }
                EObject config = tx.getTopObjectByFqn("Configuration");
                r.configFound = config != null;
                if (config instanceof Configuration configuration && RoleRightsGateway.adopted(configuration)
                        && configuration.getNamePrefix() != null && !configuration.getNamePrefix().isBlank()) {
                    r.namePrefix = configuration.getNamePrefix();
                    r.name = io.github.keyfire.edtbridge.core.NewObjects.extensionName(
                            mdClassName, name, r.namePrefix, skipPrefix);
                    if (!r.name.equals(name)) r.requestedName = name;
                }
                r.fqn = mdClassName + "." + r.name;
                if (config != null) {
                    EReference feat = findConfigFeature(config, eClass);
                    if (feat != null) {
                        featureName[0] = feat.getName();
                        r.feature = feat.getName();
                    }
                    if (role) {
                        r.rights = new ArrayList<>();
                        for (Right right : RoleRightsGateway.startingConfigurationRights(infos, config)) {
                            r.rights.add(right.getName());
                        }
                    }
                }
                r.nameAvailable = tx.getTopObjectByFqn(r.fqn) == null;
                return null;
            }
        });
        if (r.message != null) {
            return r;
        }
        final String finalName = r.name;
        final String fqn = r.fqn;
        if (!IDENT.matcher(finalName).matches()) {
            r.message = "the name with the extension prefix is not a valid 1C identifier: \"" + finalName + "\"";
            return r;
        }

        final boolean prefixSkipped = r.namePrefix != null && r.name.equals(name)
                && !name.toLowerCase(java.util.Locale.ROOT).startsWith(r.namePrefix.toLowerCase(java.util.Locale.ROOT));
        r.ok = r.configFound && featureName[0] != null && Boolean.TRUE.equals(r.nameAvailable);
        r.plan = "Create " + objectType + " \"" + finalName + "\" (" + fqn + ")"
                + (r.feature != null ? " in Configuration." + r.feature : "")
                + (synonymRu != null && !synonymRu.isBlank() ? " (synonym: " + synonymRu + ")" : "")
                + (r.requestedName != null ? "; the extension prefix " + r.namePrefix + " is added to the name"
                        : (prefixSkipped ? "; extension prefix " + r.namePrefix + " skipped" : ""))
                + (role ? "; its Rights.rights " + (r.rights == null || r.rights.isEmpty()
                        ? "sets no rights" : "sets " + String.join(", ", r.rights) + " on the configuration") : "");
        r.warning = "a new object becomes part of the configuration contract – name it per conventions; "
                + "the addition is additive and does not break backward compatibility.";
        if ("CommonModule".equals(mdClassName)) {
            r.warning = appendWarning(r.warning, CommonModuleSettings.styleWarning(null, finalName, properties));
        }
        if (!r.configFound) {
            r.message = "Configuration top object not found";
        } else if (featureName[0] == null) {
            r.message = "Configuration has no containment feature for eClass " + mdClassName;
        } else if (Boolean.FALSE.equals(r.nameAvailable)) {
            r.message = "object already exists: " + fqn;
        }

        // Stage 2 – apply: factory-create (initialized) outside the tx, then attach + link inside it.
        if (apply) {
            if (!r.ok) {
                r.message = (r.message == null ? "validation failed" : r.message)
                        + " – apply refused (nothing created).";
                return r;
            }
            IModelObjectFactory factory = modelObjectFactory();
            if (factory == null) {
                r.message = "model object factory unavailable (EDT md model plugin not active)";
                return r;
            }
            final Version version = GatewaySupport.projectVersion(p);
            try {
                final EObject created = factory.create(eClass, version);
                if (!(created instanceof MdObject)) {
                    r.message = "factory.create returned " + (created == null ? "null"
                            : created.eClass().getName()) + " (not an MdObject)";
                    return r;
                }
                MdObject md = (MdObject) created;
                md.setName(finalName);
                md.setUuid(UUID.randomUUID());
                if (synonymRu != null && !synonymRu.isBlank()) {
                    md.getSynonym().put("ru", synonymRu);
                }
                if (comment != null && !comment.isBlank()) {
                    md.setComment(comment);
                }
                // A brand-new object is fully detached; toTransactionObject rejects it ("does not belong
                // to any namespace") in every transaction kind. The correct path for bringing a NEW object
                // tree into the model is the GLOBAL context's IMPORT task: attachTopObject adopts the
                // detached draft directly (no toTransactionObject), then link it into the Configuration.
                model.getGlobalContext().executeImportTask(new AbstractBmTask<Object>("edt-bridge.createObject.apply") {
                    @Override
                    public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                        if (tx.getTopObjectByFqn(fqn) != null) {
                            throw new IllegalArgumentException("object already exists: " + fqn);
                        }
                        EObject config = tx.getTopObjectByFqn("Configuration");
                        EReference feat = findConfigFeature(config, eClass);
                        if (feat == null) throw new IllegalArgumentException("Configuration no longer accepts " + mdClassName);
                        tx.attachTopObject((IBmObject) created, fqn);
                        @SuppressWarnings("unchecked")
                        List<EObject> list = (List<EObject>) config.eGet(feat);
                        int position = io.github.keyfire.edtbridge.core.MetadataOrder.insertionIndex(
                                list.stream().map(object -> object instanceof MdObject md ? md.getName() : null).toList(), finalName);
                        list.add(position, created);
                        factory.fillDefaultReferences(created);
                        if (properties != null && !properties.isEmpty()) {
                            createProperties(tx, created, properties, version, true);
                        }
                        if (created instanceof Role newRole) {
                            r.rightsFqn = RoleRightsGateway.attachNewRights(tx, newRole, fqn, config,
                                    RoleRightsGateway.startingConfigurationRights(infos, config));
                        } else if (created instanceof CommonForm newCommonForm) {
                            r.formFqn = FormWriteGateway.attachNewCommonForm(tx, (MdObject) config, newCommonForm, p, version);
                        } else if (created instanceof XDTOPackage newPackage) {
                            r.packageFqn = attachNewXdtoPackage(tx, newPackage, FormWriteGateway.topObjectFqnGenerator());
                        }
                        return null;
                    }
                }, false);
                r.applied = true;
                if (r.formFqn != null) {
                    try {
                        r.modulePath = FormWriteGateway.writeCommonFormModule(p, model, fqn, version);
                    } catch (Exception ex) {
                        r.warning = appendWarning(r.warning,
                                "common form created, but its module could not be written: "
                                        + GatewaySupport.describeCause(ex));
                    }
                }
                // Serialize the new object, any external property top objects, AND the Configuration.
                IDtProject dtProject = mm.getDtProject(model);
                boolean exportedObj = dtProject != null && mm.forceExport(dtProject, fqn);
                boolean exportedRights = r.rightsFqn == null
                        || (dtProject != null && mm.forceExport(dtProject, r.rightsFqn));
                boolean exportedForm = r.formFqn == null
                        || (dtProject != null && mm.forceExport(dtProject, r.formFqn));
                boolean exportedPkg = r.packageFqn == null
                        || (dtProject != null && mm.forceExport(dtProject, r.packageFqn));
                boolean exportedCfg = dtProject != null && mm.forceExport(dtProject, "Configuration");
                r.message = "created " + objectType + " " + fqn
                        + ((exportedObj && exportedRights && exportedForm && exportedPkg && exportedCfg)
                                ? " (serialized: object .mdo"
                                        + (r.rightsFqn != null ? " + Rights.rights" : "")
                                        + (r.formFqn != null ? " + Form.form" : "")
                                        + (r.modulePath != null ? " + Module.bsl" : "")
                                        + (r.packageFqn != null ? " + Package.xdto" : "")
                                        + " + Configuration.mdo)"
                                : " – WARNING: created in-memory but forceExport incomplete (object=" + exportedObj
                                        + (r.rightsFqn != null ? ", rights=" + exportedRights : "")
                                        + (r.formFqn != null ? ", form=" + exportedForm : "")
                                        + (r.packageFqn != null ? ", package=" + exportedPkg : "")
                                        + ", configuration=" + exportedCfg + ")");
            } catch (RuntimeException ex) {
                r.ok = false;
                r.message = (r.applied ? "The object was created, but export failed: "
                        : "Creation failed; inspect the working tree for partial changes: ")
                        + ex.getClass().getSimpleName() + (ex.getMessage() != null ? ": " + ex.getMessage() : "");
            }
        }
        return r;
    }

    static String attachNewXdtoPackage(IBmTransaction tx, XDTOPackage newPackage, ITopObjectFqnGenerator fqnGen) {
        if (fqnGen == null) {
            throw new IllegalStateException("top object FQN generator unavailable (EDT core plugin not active)");
        }
        String pkgFqn = fqnGen.generateExternalPropertyFqn(newPackage,
                MdClassPackage.Literals.XDTO_PACKAGE__PACKAGE);
        com._1c.g5.v8.dt.xdto.model.Package xdtoPkg = XdtoFactory.eINSTANCE.createPackage();
        tx.attachTopObject((IBmObject) xdtoPkg, pkgFqn);
        if (newPackage.getNamespace() != null) {
            xdtoPkg.setNsUri(newPackage.getNamespace());
        }
        newPackage.setPackage(xdtoPkg);
        return pkgFqn;
    }

    static String createClassName(String objectType) {
        return io.github.keyfire.edtbridge.core.MetadataObjectTypes.resolve(objectType);
    }

    private static final List<String> CREATE_PROPERTY_TYPES = List.of(
            "HTTPService", "ScheduledJob", "Subsystem",
            "EventSubscription", "FunctionalOption", "CommonForm", "CommonCommand", "XDTOPackage",
            "Constant", "ExchangePlan");

    static void createProperties(EObject object, Map<String, Object> properties, boolean apply) {
        createProperties(null, object, properties, Version.LATEST, apply);
    }

    static void createProperties(IBmTransaction tx, EObject object, Map<String, Object> properties,
            Version version, boolean apply) {
        if (object instanceof com._1c.g5.v8.dt.metadata.mdclass.CommonModule module) {
            if (apply) CommonModuleSettings.apply(module, properties, false);
            else CommonModuleSettings.describe(module, properties, false);
            return;
        }
        if (!CREATE_PROPERTY_TYPES.contains(object.eClass().getName())) {
            throw new IllegalArgumentException("Creation properties are available for CommonModule, "
                    + String.join(", ", CREATE_PROPERTY_TYPES));
        }
        Function<String, TypeDescription> resolveType = tx == null
                ? ignored -> null
                : spec -> new MetadataWriteGateway().typeDescriptionFor(tx, spec, version, false);
        MetadataObjectProperties.update(tx, object, properties, resolveType, version, apply);
    }

    /** Resolve the metadata-object factory from the MD plugin's Guice injector. */
    private IModelObjectFactory modelObjectFactory() {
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
            return (inj == null) ? null : inj.getInstance(IModelObjectFactory.class);
        } catch (Exception e) {
            return null;
        }
    }

    /**
     * The {@code Configuration} list {@link EReference} that holds objects of {@code eClass} (e.g.
     * {@code catalogs}). In EDT's mdclass model these are NON-containment references – top objects are
     * owned by the BM, and the Configuration just lists them – so scan all many-valued references, not
     * only containments. Prefer an exact type match over a supertype one.
     *
     * <p>Roles are listed three times: {@code roles} holds them, while {@code defaultRoles} and
     * {@code standaloneConfigurationRestrictionRoles} name some of them, so the first match would put
     * a new role among the default roles. Every other class has one list.
     */
    static EReference findConfigFeature(EObject config, EClass eClass) {
        if (config == null) {
            return null;
        }
        if (eClass == MdClassPackage.Literals.ROLE
                && config.eClass().getEAllReferences().contains(MdClassPackage.Literals.CONFIGURATION__ROLES)) {
            return MdClassPackage.Literals.CONFIGURATION__ROLES;
        }
        EReference exact = null;
        EReference superType = null;
        for (EReference ref : config.eClass().getEAllReferences()) {
            if (!ref.isMany()) {
                continue;
            }
            EClass type = ref.getEReferenceType();
            if (type == null) {
                continue;
            }
            if (type == eClass && exact == null) {
                exact = ref;
            } else if (type.isSuperTypeOf(eClass) && superType == null) {
                superType = ref;
            }
        }
        return (exact != null) ? exact : superType;
    }


    /** Result of {@link #createExtension}. */
    public static final class CreateExtensionResult {
        public boolean ok;            // dry-run valid → an apply would create
        public boolean applied;       // the extension project was created
        public String name;           // extension project (and extension configuration) name
        public String baseProject;    // base configuration project it extends
        public String namePrefix;     // extension name prefix (stamped on its Configuration)
        public String purpose;        // Customization / AddOn / Patch (enum name)
        public boolean nameValid;
        public Boolean nameAvailable; // no workspace project with this name yet; null if not checked
        public boolean baseFound;     // base project exists, is open and has a Configuration
        public String version;        // runtime version inherited from the base project
        public String location;       // created project's disk location
        public boolean stamped;       // prefix/purpose confirmed on the created Configuration
        // Read back from the created project - the traits that make it a valid extension.
        public boolean modelReady;    // the model loaded in time to be read back at all
        public String objectBelonging;// Adopted - the platform rejects the project otherwise
        public String extensionBlock; // ConfigurationExtension control block
        public boolean keepMappingByIds; // adopted objects link to the base ones by uuid, not by name
        public String adoptedLanguage;   // language adopted from the base configuration
        public boolean languageLinked;   // that language carries the base language's uuid
        public String plan;
        public String message;
    }

    /**
     * Phase-2 write tool: create a NEW configuration-extension PROJECT next to a base configuration
     * project, via EDT's own {@link IExtensionProjectManager} – the engine behind the
     * File &gt; New &gt; Configuration Extension wizard. Two stages by {@code apply}:
     * <ul>
     *   <li>{@code apply=false} (default) – DRY-RUN: validate (extension name a legal identifier and
     *       free in the workspace; base project open and carrying a Configuration; purpose known) and
     *       return the plan, creating nothing.
     *   <li>{@code apply=true} – create the project in the default workspace location with the base
     *       project's runtime version. Its root Configuration is the BASE configuration ADOPTED (see
     *       the body): that is what carries {@code objectBelonging=Adopted}, the extension control
     *       block, the adopted default language and the inherited compatibility modes, without which
     *       an infobase refuses to load the extension. The new project's model loads in background
     *       jobs; the result is read back from it and reports what actually landed, or
     *       {@code modelReady=false} if the model was still loading (the create itself is done).
     * </ul>
     */
    public CreateExtensionResult createExtension(String name, String baseProjectName, String namePrefix,
            String purposeName, String synonym, boolean apply) {
        return createExtension(name, baseProjectName, namePrefix, purposeName, synonym, Boolean.TRUE, apply);
    }

    public CreateExtensionResult createExtension(String name, String baseProjectName, String namePrefix,
            String purposeName, String synonym, Boolean keepMappingByIds, boolean apply) {
        CreateExtensionResult r = new CreateExtensionResult();
        r.name = name;
        r.baseProject = baseProjectName;
        r.namePrefix = namePrefix;
        final boolean keepMapping = keepMappingByIds == null || keepMappingByIds.booleanValue();
        r.keepMappingByIds = keepMapping;

        if (name == null || name.isBlank() || !IDENT.matcher(name).matches()) {
            r.message = "name is not a valid identifier: \"" + name
                    + "\" (letters/digits/underscore; must not start with a digit, no spaces)";
            return r;
        }
        r.nameValid = true;
        if (namePrefix == null || namePrefix.isBlank() || !isIdentifier(namePrefix)) {
            r.message = "namePrefix is required and must be a valid identifier (e.g. \"Расш_\")";
            return r;
        }
        final ConfigurationExtensionPurpose purpose = resolvePurpose(purposeName);
        if (purpose == null) {
            r.message = "unknown purpose: \"" + purposeName
                    + "\" (supported: Customization/Адаптация, AddOn/Дополнение, Patch/Исправление; "
                    + "default Customization)";
            return r;
        }
        r.purpose = purpose.getName();

        IProject base = (baseProjectName == null || baseProjectName.isBlank()) ? null
                : ResourcesPlugin.getWorkspace().getRoot().getProject(baseProjectName);
        if (base == null || !base.exists() || !base.isOpen()) {
            r.message = "base project not found or closed: " + baseProjectName;
            return r;
        }
        IConfigurationProvider cp = ServiceAccess.get(IConfigurationProvider.class);
        Configuration baseConfig = (cp == null) ? null : cp.getConfiguration(base);
        r.baseFound = baseConfig != null;
        if (baseConfig == null) {
            r.message = "base project has no Configuration (not a 1C:EDT configuration project?): "
                    + baseProjectName;
            return r;
        }
        r.nameAvailable = !ResourcesPlugin.getWorkspace().getRoot().getProject(name).exists();
        Version version = GatewaySupport.projectVersion(base);
        r.version = String.valueOf(version);
        r.ok = Boolean.TRUE.equals(r.nameAvailable);
        r.plan = "Create extension project \"" + name + "\" (prefix " + namePrefix + ", purpose "
                + r.purpose + ", keepMappingByIds=" + keepMapping + ") extending "
                + baseProjectName + " [" + r.version + "]";
        if (Boolean.FALSE.equals(r.nameAvailable)) {
            r.message = "a project with this name already exists in the workspace: " + name;
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = (r.message == null ? "validation failed" : r.message)
                    + " – apply refused (nothing created).";
            return r;
        }
        IExtensionProjectManager epm = ServiceAccess.get(IExtensionProjectManager.class);
        IModelObjectAdopter adopter = modelObjectAdopter();
        if (epm == null || adopter == null) {
            r.message = "extension project services unavailable (IExtensionProjectManager / adopter)";
            return r;
        }
        try {
            // The root Configuration of an extension is the BASE configuration ADOPTED - not a fresh
            // Configuration from the md factory. That is what makes the project an extension at all:
            // the adopter sets objectBelonging=Adopted, builds the <extension> control block, inherits
            // scriptVariant / compatibility modes / defaultRunMode / usePurposes from the base, adopts
            // the base's default language (languages are not top objects, so this is the only way they
            // get in) and fills contained-object ids. A factory-made Configuration carries none of that
            // and instead carries full-configuration properties an extension has no business with; an
            // infobase refuses to load such a project ("the load must not change the ownership of the
            // main configuration object"). This mirrors the New Configuration Extension wizard's own
            // adopt step. create() then attaches the object DIRECTLY to the new project's model
            // (attachTopObject, no copy), so what is handed over must be detached - which an adopted
            // copy is.
            Configuration adopted = adopter.adopt(baseConfig, version, new NullProgressMonitor());
            if (adopted == null) {
                r.message = "the adopter returned nothing for the base configuration of "
                        + baseProjectName;
                return r;
            }
            // The adopted copy inherits the base configuration's name; the extension gets its own.
            adopted.setName(name);
            adopted.setNamePrefix(namePrefix);
            adopted.setConfigurationExtensionPurpose(purpose);
            if (synonym != null && !synonym.isBlank()) {
                // Keyed by the language adopted from the base - the one the extension actually has.
                for (Language lang : adopted.getLanguages()) {
                    if (lang.getLanguageCode() != null && !lang.getLanguageCode().isBlank()) {
                        adopted.getSynonym().put(lang.getLanguageCode(), synonym);
                    }
                    break;
                }
            }
            // With keepMapping=true every object adopted later binds to its base object by UUID
            // (matching EDT's wizard); with false it binds by name (required for detachable extensions).
            adopted.setKeepMappingToExtendedConfigurationObjectsByIDs(keepMapping);

            IProject created = epm.create(name, version, adopted, base, new NullProgressMonitor());
            r.location = (created != null && created.getLocation() != null)
                    ? created.getLocation().toOSString() : null;
            r.applied = true;
            ExtensionCheck check = checkExtensionConfiguration(created, namePrefix, purpose, keepMapping);
            r.modelReady = check.modelReady;
            r.objectBelonging = check.objectBelonging;
            r.extensionBlock = check.extensionBlock;
            r.keepMappingByIds = check.keepMappingByIds;
            r.adoptedLanguage = check.adoptedLanguage;
            r.languageLinked = check.languageLinked;
            r.stamped = check.modelReady && namePrefix.equals(check.namePrefix)
                    && purpose.getName().equals(check.purpose)
                    && check.keepMappingByIds == keepMapping;
            r.message = "created extension project " + name + " extending " + baseProjectName
                    + (check.modelReady
                            ? " (root Configuration adopted from the base: belonging="
                              + check.objectBelonging + ", keepMappingByIds=" + check.keepMappingByIds
                              + (check.adoptedLanguage == null ? ", no adopted language"
                                      : ", language " + check.adoptedLanguage)
                              + (check.repaired ? "; prefix/purpose written after creation" : "") + ")"
                            : " – WARNING: created, but its model was still loading, so nothing could be"
                              + " read back. Re-check the Configuration before building the extension.");
        } catch (CoreException | RuntimeException ex) {
            r.applied = false;
            r.message = "create failed: " + GatewaySupport.describeCause(ex);
        }
        return r;
    }

    /** What a freshly created extension project's Configuration actually carries, read back. */
    private static final class ExtensionCheck {
        boolean modelReady;      // the project's model loaded and its Configuration could be read
        String objectBelonging;  // must be Adopted for the platform to accept the project
        String extensionBlock;   // class of the <extension> control block (ConfigurationExtension)
        boolean keepMappingByIds;
        String adoptedLanguage;  // name of the language adopted from the base, null if none
        boolean languageLinked;  // that language carries the base language's uuid
        String namePrefix;
        String purpose;
        boolean repaired;        // prefix/purpose had to be written after creation
    }

    /**
     * Read back a freshly created extension project's Configuration and report the traits that make
     * it a valid extension - the ones whose absence an infobase only reveals on load. Repairs
     * {@code namePrefix} / {@code purpose} if they did not survive creation, and serializes only
     * then. The project's BM model loads asynchronously after {@link IExtensionProjectManager#create},
     * so poll briefly (up to ~30 s) for the model and its Configuration before giving up.
     */
    private ExtensionCheck checkExtensionConfiguration(IProject created, String namePrefix,
            ConfigurationExtensionPurpose purpose, boolean keepMappingByIds) {
        ExtensionCheck c = new ExtensionCheck();
        if (created == null) {
            return c;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        if (mm == null) {
            return c;
        }
        for (int attempt = 0; attempt < 15; attempt++) {
            IBmModel model = mm.getModel(created);
            if (model != null) {
                try {
                    Boolean done = model.execute(
                            new AbstractBmTask<Boolean>("edt-bridge.createExtension.check") {
                                @Override
                                public Boolean execute(IBmTransaction tx, IProgressMonitor monitor) {
                                    EObject cfg = tx.getTopObjectByFqn("Configuration");
                                    if (!(cfg instanceof Configuration)) {
                                        return Boolean.FALSE;
                                    }
                                    Configuration conf = (Configuration) cfg;
                                    c.objectBelonging = (conf.getObjectBelonging() == null) ? null
                                            : conf.getObjectBelonging().getName();
                                    c.extensionBlock = (conf.getExtension() == null) ? null
                                            : conf.getExtension().eClass().getName();
                                    c.keepMappingByIds =
                                            conf.isKeepMappingToExtendedConfigurationObjectsByIDs();
                                    for (Language lang : conf.getLanguages()) {
                                        c.adoptedLanguage = lang.getName();
                                        c.languageLinked = lang.getExtendedConfigurationObject() != null;
                                        break;
                                    }
                                    if (!namePrefix.equals(conf.getNamePrefix())) {
                                        conf.setNamePrefix(namePrefix);
                                        c.repaired = true;
                                    }
                                    if (conf.getConfigurationExtensionPurpose() != purpose) {
                                        conf.setConfigurationExtensionPurpose(purpose);
                                        c.repaired = true;
                                    }
                                    if (conf.isKeepMappingToExtendedConfigurationObjectsByIDs() != keepMappingByIds) {
                                        conf.setKeepMappingToExtendedConfigurationObjectsByIDs(keepMappingByIds);
                                        c.repaired = true;
                                    }
                                    c.keepMappingByIds =
                                            conf.isKeepMappingToExtendedConfigurationObjectsByIDs();
                                    c.namePrefix = conf.getNamePrefix();
                                    c.purpose = (conf.getConfigurationExtensionPurpose() == null) ? null
                                            : conf.getConfigurationExtensionPurpose().getName();
                                    return Boolean.TRUE;
                                }
                            });
                    if (Boolean.TRUE.equals(done)) {
                        c.modelReady = true;
                        if (c.repaired) {
                            IDtProject dt = mm.getDtProject(model);
                            if (dt != null) {
                                mm.forceExport(dt, "Configuration");
                            }
                        }
                        return c;
                    }
                } catch (RuntimeException ignored) {
                    // model not ready for writes yet – keep polling
                }
            }
            try {
                Thread.sleep(2000L);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
                return c;
            }
        }
        return c;
    }

    /** Result of {@link #createExternalObject}. */
    public static final class CreateExternalObjectResult {
        public boolean ok;
        public boolean applied;
        public String name;
        public String kind;           // processor | report
        public String objectType;     // ExternalDataProcessor | ExternalReport
        public String fqn;
        public String project;        // the external objects project that holds the object
        public boolean newProject;    // true: the call creates the project; false: adds to an existing one
        public String synonymRu;
        public String baseProject;    // optional base configuration project
        public boolean nameValid;
        public Boolean nameAvailable;
        public String version;
        public String location;
        public String scriptVariant;  // resolved built-in language variant (Russian / English)
        public String plan;
        public String warning;
        public String message;
    }

    /**
     * Create an external data processor project, preserving the original default.
     */
    public CreateExternalObjectResult createExternalObject(String name, String baseProjectName,
            String scriptVariantName, boolean apply) {
        return createExternalObject(name, baseProjectName, scriptVariantName, null, apply);
    }

    /**
     * Phase-2 write tool: create an external data processor or report project through EDT's
     * {@link IExternalObjectProjectManager}. {@code kind} is {@code processor} by default or
     * {@code report}. An optional base configuration supplies the runtime version and types context;
     * otherwise the project is standalone with the default runtime version. Dry-run by default.
     *
     * <p>{@code scriptVariantName} picks the built-in language ("Russian" / "English"). EDT defaults a
     * standalone project to English, which names generated members {@code Object} instead of
     * {@code Объект} – pass the variant explicitly for a Russian project.
     */
    public CreateExternalObjectResult createExternalObject(String name, String baseProjectName,
            String scriptVariantName, String kind, boolean apply) {
        return createExternalObject(name, baseProjectName, scriptVariantName, kind, null, null, apply);
    }

    /**
     * The same creation, with two more choices. {@code projectName} names an existing external objects
     * project to add the object to instead of creating a project for it (see
     * {@link #addToExternalObjectProject}); {@code synonymRu} gives the object its Russian synonym.
     */
    public CreateExternalObjectResult createExternalObject(String name, String baseProjectName,
            String scriptVariantName, String kind, String projectName, String synonymRu, boolean apply) {
        CreateExternalObjectResult r = new CreateExternalObjectResult();
        r.name = name;
        r.baseProject = (baseProjectName == null || baseProjectName.isBlank()) ? null : baseProjectName;
        r.kind = (kind == null || kind.isBlank()) ? "processor" : kind.trim().toLowerCase(Locale.ROOT);
        if (!r.kind.equals("processor") && !r.kind.equals("report")) {
            r.message = "unknown kind: \"" + kind + "\" (use processor or report)";
            return r;
        }
        r.objectType = r.kind.equals("report") ? "ExternalReport" : "ExternalDataProcessor";
        String objectLabel = r.kind.equals("report") ? "external report" : "external data processor";
        ScriptVariant variant = parseScriptVariant(scriptVariantName);
        if (scriptVariantName != null && !scriptVariantName.isBlank() && variant == null) {
            r.message = "unknown scriptVariant: \"" + scriptVariantName + "\" (use Russian or English)";
            return r;
        }
        r.scriptVariant = (variant == null) ? null : variant.getName();
        r.synonymRu = (synonymRu == null || synonymRu.isBlank()) ? null : synonymRu;

        if (name == null || name.isBlank() || !IDENT.matcher(name).matches()) {
            r.message = "name is not a valid identifier: \"" + name
                    + "\" (letters/digits/underscore; must not start with a digit, no spaces)";
            return r;
        }
        r.nameValid = true;
        r.fqn = r.objectType + "." + name;
        if (projectName != null && !projectName.isBlank()) {
            return addToExternalObjectProject(r, projectName.trim(), baseProjectName, variant, objectLabel,
                    apply);
        }
        r.newProject = true;
        r.project = name;
        IProject base = null;
        if (r.baseProject != null) {
            base = ResourcesPlugin.getWorkspace().getRoot().getProject(r.baseProject);
            if (!base.exists() || !base.isOpen()) {
                r.message = "base project not found or closed: " + r.baseProject;
                return r;
            }
        }
        r.nameAvailable = !ResourcesPlugin.getWorkspace().getRoot().getProject(name).exists();
        Version version = (base != null) ? GatewaySupport.projectVersion(base) : Version.LATEST;
        r.version = String.valueOf(version);
        r.ok = Boolean.TRUE.equals(r.nameAvailable);
        r.plan = "Create " + objectLabel + " project \"" + name + "\""
                + (r.baseProject != null ? " for configuration project " + r.baseProject : " (standalone)")
                + " [" + r.version + "]"
                + (r.scriptVariant != null ? " script variant " + r.scriptVariant : "")
                + (r.synonymRu != null ? ", synonym \"" + r.synonymRu + "\"" : "");
        if (variant == null && r.baseProject == null) {
            r.warning = "no scriptVariant given – EDT defaults a standalone project to English, so "
                    + "generated members are named Object rather than Объект. Pass scriptVariant=Russian "
                    + "for a Russian project.";
        }
        if (Boolean.FALSE.equals(r.nameAvailable)) {
            r.message = "a project with this name already exists in the workspace: " + name;
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = (r.message == null ? "validation failed" : r.message)
                    + " – apply refused (nothing created).";
            return r;
        }
        IExternalObjectProjectManager eom = ServiceAccess.get(IExternalObjectProjectManager.class);
        IModelObjectFactory factory = modelObjectFactory();
        if (eom == null || factory == null) {
            r.message = "external object project services unavailable "
                    + "(IExternalObjectProjectManager / md factory)";
            return r;
        }
        try {
            MdObject freshRoot = newExternalObjectRoot(factory, r.objectType, version, name);
            if (r.synonymRu != null) {
                freshRoot.getSynonym().put("ru", r.synonymRu);
            }
            IProject created = eom.create(name, version, freshRoot, base,
                    new NullProgressMonitor());
            r.applied = true;
            r.location = (created != null && created.getLocation() != null)
                    ? created.getLocation().toOSString() : null;
            String variantProblem = (variant == null) ? null
                    : applyScriptVariant(created, factory, eom, version, variant);
            if (variantProblem != null) {
                r.warning = "project created, but the script variant stayed at EDT's default: "
                        + variantProblem;
            }
            r.message = "created " + objectLabel + " project " + name
                    + (variant != null && variantProblem == null ? " [" + variant.getName() + "]" : "")
                    + " (the project model loads in background – poll edt_projects)";
        } catch (CoreException | RuntimeException ex) {
            r.applied = false;
            r.message = "create failed: " + GatewaySupport.describeCause(ex);
        }
        return r;
    }

    /**
     * Add an external data processor or report to an existing external objects project, the way
     * {@link #createObject} adds a top object to a configuration: EDT's object factory initializes the
     * object for that project, the global context's import task attaches it as a top object, and the
     * object is serialized. The project fixes the base configuration and the built-in language variant
     * of its objects, so the call may repeat {@code baseProjectName} and {@code scriptVariant} but not
     * ask for others. Dry-run unless {@code apply}.
     */
    private CreateExternalObjectResult addToExternalObjectProject(CreateExternalObjectResult r,
            String projectName, String baseProjectName, ScriptVariant variant, String objectLabel,
            boolean apply) {
        r.project = projectName;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        IV8ProjectManager pm = ServiceAccess.get(IV8ProjectManager.class);
        IV8Project v8 = (pm == null) ? null : pm.getProject(p);
        if (v8 == null) {
            r.message = "the model of " + projectName + " is not loaded yet – poll edt_projects";
            return r;
        }
        if (!(v8 instanceof IExternalObjectProject)) {
            r.message = projectName + " is not an external objects project; omit projectName to create "
                    + "a new project for the object";
            return r;
        }
        IExternalObjectProject target = (IExternalObjectProject) v8;
        IProject parent = target.getParentProject();
        r.baseProject = (parent == null) ? null : parent.getName();
        ScriptVariant actualVariant = target.getScriptVariant();
        r.scriptVariant = (actualVariant == null) ? null : actualVariant.getName();
        Version version = (target.getVersion() != null) ? target.getVersion() : GatewaySupport.projectVersion(p);
        r.version = String.valueOf(version);
        r.location = (p.getLocation() == null) ? null : p.getLocation().toOSString();
        List<String> existing = new ArrayList<>();
        for (MdObject object : target.getExternalObjects()) {
            existing.add(object.eClass().getName() + "." + object.getName());
        }
        String holder = io.github.keyfire.edtbridge.core.ExternalObjectPlacement.holderOf(r.name, existing);
        r.nameAvailable = holder == null;
        String conflict = io.github.keyfire.edtbridge.core.ExternalObjectPlacement.baseProjectConflict(
                projectName, baseProjectName, r.baseProject);
        if (conflict == null) {
            conflict = io.github.keyfire.edtbridge.core.ExternalObjectPlacement.scriptVariantConflict(
                    projectName, variant == null ? null : variant.getName(), r.scriptVariant);
        }
        r.ok = holder == null && conflict == null;
        r.plan = "Add " + objectLabel + " \"" + r.name + "\" to the external objects project " + projectName
                + (r.baseProject != null ? " for configuration project " + r.baseProject : " (standalone)")
                + " [" + r.version + "]"
                + (r.scriptVariant != null ? " script variant " + r.scriptVariant : "")
                + (r.synonymRu != null ? ", synonym \"" + r.synonymRu + "\"" : "");
        if (holder != null) {
            r.message = "the project already holds " + holder;
        } else if (conflict != null) {
            r.message = conflict;
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = (r.message == null ? "validation failed" : r.message)
                    + " – apply refused (nothing created).";
            return r;
        }
        IModelObjectFactory factory = modelObjectFactory();
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (factory == null) {
            r.message = "model object factory unavailable (EDT md model plugin not active)";
            return r;
        }
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        final String fqn = r.fqn;
        try {
            EObject created = factory.create((EClass) MdClassPackage.eINSTANCE.getEClassifier(r.objectType), target);
            if (!(created instanceof MdObject) || !r.objectType.equals(created.eClass().getName())) {
                r.message = "md factory did not produce an " + r.objectType + " (got "
                        + (created == null ? "null" : created.eClass().getName()) + ")";
                return r;
            }
            final MdObject object = (MdObject) created;
            object.setName(r.name);
            object.setUuid(UUID.randomUUID());
            if (r.synonymRu != null) {
                object.getSynonym().put("ru", r.synonymRu);
            }
            // A new object is detached, so it enters the model through the global context's import task,
            // as in createObject; an external objects project has no root object to link it into.
            model.getGlobalContext().executeImportTask(new AbstractBmTask<Object>("edt-bridge.addExternalObject.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    if (tx.getTopObjectByFqn(fqn) != null) {
                        throw new IllegalArgumentException("object already exists: " + fqn);
                    }
                    tx.attachTopObject((IBmObject) object, fqn);
                    factory.fillDefaultReferences(object);
                    return null;
                }
            }, false);
            r.applied = true;
            IDtProject dtProject = mm.getDtProject(model);
            boolean exported = dtProject != null && mm.forceExport(dtProject, fqn);
            r.message = "added " + objectLabel + " " + fqn + " to the external objects project " + projectName
                    + (exported ? " (serialized: object .mdo)"
                            : " – WARNING: added in-memory but forceExport did not write the object .mdo");
        } catch (RuntimeException ex) {
            r.ok = false;
            r.message = (r.applied ? "The object was added, but export failed: "
                    : "Adding failed; inspect the project for partial changes: ")
                    + ex.getClass().getSimpleName() + (ex.getMessage() != null ? ": " + ex.getMessage() : "");
        }
        return r;
    }

    private static MdObject newExternalObjectRoot(IModelObjectFactory factory, String objectType,
            Version version, String name) {
        // The project manager attaches this root directly, so always create a fresh detached object.
        EObject root = factory.create((EClass) MdClassPackage.eINSTANCE.getEClassifier(objectType), version);
        if (!(root instanceof MdObject) || !objectType.equals(root.eClass().getName())) {
            throw new IllegalStateException("md factory did not produce an " + objectType + " (got "
                    + (root == null ? "null" : root.eClass().getName()) + ")");
        }
        ((MdObject) root).setName(name);
        return (MdObject) root;
    }

    /** {@code Russian} / {@code English} (case-insensitive), or {@code null} when unset or unknown. */
    private static ScriptVariant parseScriptVariant(String name) {
        if (name == null || name.isBlank()) {
            return null;
        }
        String key = name.trim();
        if (key.equalsIgnoreCase("Russian") || key.equalsIgnoreCase("Русский")
                || key.equalsIgnoreCase("ru")) {
            return ScriptVariant.RUSSIAN;
        }
        if (key.equalsIgnoreCase("English") || key.equalsIgnoreCase("Английский")
                || key.equalsIgnoreCase("en")) {
            return ScriptVariant.ENGLISH;
        }
        return null;
    }

    /**
     * Switch a freshly created external-object project to the given built-in language variant and give
     * it the matching interface language, through EDT's own project manager. Returns {@code null} on
     * success, otherwise a short reason.
     *
     * <p>{@code create()} returns before the project model is loaded, so the {@link IV8Project} is
     * polled for a bounded while rather than read once.
     */
    private String applyScriptVariant(IProject created, IModelObjectFactory factory,
            IExternalObjectProjectManager eom, Version version, ScriptVariant variant) {
        if (created == null) {
            return "the created project handle is null";
        }
        IV8ProjectManager pm = ServiceAccess.get(IV8ProjectManager.class);
        if (pm == null) {
            return "IV8ProjectManager unavailable";
        }
        IExternalObjectProject target = null;
        for (int attempt = 0; attempt < 60 && target == null; attempt++) {
            IV8Project v8 = pm.getProject(created);
            if (v8 instanceof IExternalObjectProject) {
                target = (IExternalObjectProject) v8;
                break;
            }
            try {
                Thread.sleep(500L);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                return "interrupted while waiting for the project model";
            }
        }
        if (target == null) {
            return "the project model did not load within 30 s";
        }
        IProgressMonitor monitor = new NullProgressMonitor();
        eom.setScriptVariant(target, variant, monitor);
        EObject langObject = factory.create(
                (EClass) MdClassPackage.eINSTANCE.getEClassifier("Language"), version);
        if (langObject instanceof Language) {
            boolean russian = variant == ScriptVariant.RUSSIAN;
            Language language = (Language) langObject;
            language.setName(russian ? "Русский" : "English");
            language.setLanguageCode(russian ? "ru" : "en");
            language.setUuid(UUID.randomUUID());
            eom.setLanguages(target, List.of(language), monitor);
        }
        return null;
    }

    /** Result of {@link #adoptObject}. */
    public static final class AdoptResult {
        public boolean ok;
        public boolean applied;
        public String project;        // the extension project
        public String baseProject;    // the configuration it extends
        public String fqn;            // object being adopted
        public String type;
        public boolean extensionFound;
        public boolean objectFound;
        public Boolean adoptable;
        public Boolean alreadyAdopted;
        public boolean nested;        // a member of a top object: a form, an attribute, a tabular section
        public String ownerFqn;       // the top object that holds a nested member
        public List<String> extendedModules = new ArrayList<>();
        public List<String> availableModules = new ArrayList<>();
        public List<String> modulePaths = new ArrayList<>();
        public String plan;
        public String warning;
        public String hint;
        public String message;
    }

    public static final String STANDARD_ATTRIBUTE_ADOPT_HINT =
            "Standard attributes are inherited automatically when the parent object is adopted - "
            + "do not call edt_adopt_object on them.";

    private static final java.util.Set<String> STANDARD_ATTRIBUTE_NAMES = java.util.Set.of(
            "дата", "date",
            "номер", "number",
            "наименование", "description",
            "код", "code",
            "проведен", "posted",
            "пометкаудаления", "deletionmark",
            "этогруппа", "isfolder",
            "родитель", "parent",
            "владелец", "owner",
            "ссылка", "ref");

    /**
     * Return the standard attribute name when {@code fqn} targets a standard attribute (either as
     * {@code Attribute.<Name>} / {@code StandardAttribute.<Name>} or as
     * {@code <Kind>.<Object>.Attribute.<Name>} / {@code <Kind>.<Object>.StandardAttribute.<Name>}),
     * or {@code null} otherwise. Tabular-section attributes ({@code ...TabularSection.<TS>.Attribute.<Name>})
     * are not treated as standard attributes.
     */
    public static String standardAttributeName(String fqn) {
        if (fqn == null || fqn.isBlank()) {
            return null;
        }
        String[] parts = fqn.trim().split("\\.");
        String kindSegment;
        String attrName;
        if (parts.length == 2) {
            kindSegment = parts[0];
            attrName = parts[1];
        } else if (parts.length == 4) {
            kindSegment = parts[2];
            attrName = parts[3];
        } else {
            return null;
        }
        String kindLower = kindSegment.toLowerCase(java.util.Locale.ROOT);
        boolean isAttrSegment = kindLower.equals("attribute")
                || kindLower.equals("standardattribute")
                || kindLower.equals("реквизит")
                || kindLower.equals("стандартныйреквизит");
        if (!isAttrSegment) {
            return null;
        }
        return STANDARD_ATTRIBUTE_NAMES.contains(attrName.toLowerCase(java.util.Locale.ROOT)) ? attrName : null;
    }

    /**
     * The base object an adoption names: a top object ({@code Document.Order}) or a member of one in
     * the {@code Kind.Name} pairs the other tools use - {@code Document.Order.Form.DocumentForm},
     * {@code Document.Order.Attribute.ShipDate}, {@code Document.Order.TabularSection.Goods}.
     */
    static EObject resolveAdoptTarget(IBmTransaction tx, String fqn) {
        EObject top = tx.getTopObjectByFqn(fqn);
        if (top != null) {
            return top;
        }
        try {
            return resolveMetadataTarget(tx, fqn);
        } catch (IllegalArgumentException ambiguous) {
            return null;
        }
    }

    /**
     * Adopt ("заимствовать") an object of the base configuration into an extension project - the step
     * that has to happen before an extension can intercept anything on that object.
     *
     * <p>Goes through EDT's own {@link IModelObjectAdopter}: it produces the adopted copy with the
     * right {@code objectBelonging}, the link back to the base object's uuid and the per-property
     * control block, and attaches it to the extension. Hand-writing that {@code .mdo} is the thing
     * this replaces - the control block alone is easy to get subtly wrong.
     *
     * @param projectName the EXTENSION project
     * @param fqn         object of the base configuration, e.g. {@code Catalog.Контрагенты}
     * @param apply       {@code false} validates and returns the plan; {@code true} performs the adopt
     */
    public AdoptResult adoptObject(String projectName, String fqn, boolean apply) {
        return adoptObject(projectName, fqn, false, null, apply);
    }

    public AdoptResult adoptObject(String projectName, String fqn, boolean extendModule, boolean apply) {
        return adoptObject(projectName, fqn, extendModule, null, apply);
    }

    public AdoptResult adoptObject(String projectName, String fqn, boolean extendModule,
            String moduleType, boolean apply) {
        AdoptResult r = new AdoptResult();
        boolean adoptionStarted = false;
        r.project = projectName;
        r.fqn = fqn;
        if (projectName == null || projectName.isBlank() || fqn == null || fqn.isBlank()) {
            r.message = "projectName (the extension) and fqn (the base object) are required";
            return r;
        }
        if (!extendModule && moduleType != null && !moduleType.isBlank()) {
            r.message = "moduleType requires extendModule=true";
            return r;
        }
        String stdAttr = standardAttributeName(fqn);
        if (stdAttr != null) {
            r.ok = false;
            r.adoptable = Boolean.FALSE;
            r.message = "cannot adopt standard attribute \"" + stdAttr + "\" (" + fqn + ")";
            r.hint = STANDARD_ATTRIBUTE_ADOPT_HINT;
            return r;
        }
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        IV8ProjectManager pm = ServiceAccess.get(IV8ProjectManager.class);
        IV8Project v8 = (pm == null) ? null : pm.getProject(p);
        if (!(v8 instanceof IExtensionProject)) {
            r.message = "not an extension project: " + projectName
                    + " - adopting only makes sense into a configuration extension";
            return r;
        }
        IExtensionProject extension = (IExtensionProject) v8;
        r.extensionFound = true;
        IProject base = extension.getParentProject();
        if (base == null) {
            r.message = "the extension has no base configuration project attached";
            return r;
        }
        r.baseProject = base.getName();

        IModelObjectAdopter adopter = modelObjectAdopter();
        if (adopter == null) {
            r.message = "adopt service unavailable (EDT md.extension plugin not active)";
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel baseModel = (mm == null) ? null : mm.getModel(base);
        if (baseModel == null) {
            r.message = "no BM model for the base project: " + r.baseProject;
            return r;
        }

        final EClass[] targetEClass = {null};
        // Inspect in the BASE model - that is where the object to adopt lives.
        baseModel.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.adopt.inspect") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                EObject o = resolveAdoptTarget(tx, fqn);
                if (o == null) {
                    return null;
                }
                r.objectFound = true;
                targetEClass[0] = o.eClass();
                r.type = o.eClass().getName();
                if (!(o instanceof IBmObject top && top.bmIsTop())) {
                    String[] segments = fqn.split("\\.");
                    r.nested = true;
                    r.ownerFqn = segments[0] + "." + segments[1];
                }
                try {
                    r.adoptable = Boolean.valueOf(adopter.isAdoptable(o));
                    r.alreadyAdopted = Boolean.valueOf(adopter.isAdopted(o, extension));
                } catch (RuntimeException ignored) {
                    // leave the flags unset - the plan below reports what is known
                }
                return null;
            }
        });

        if (!r.objectFound) {
            r.message = "object not found in the base configuration " + r.baseProject + ": " + fqn
                    + ". Name a top object (Document.Order) or a member of one by kind and name:"
                    + " Document.Order.Form.DocumentForm, Document.Order.Attribute.ShipDate,"
                    + " Document.Order.TabularSection.Goods";
            return r;
        }
        List<AdoptedModuleExtension.Slot> plannedModuleSlots = List.of();
        if (extendModule) {
            if (r.nested) {
                boolean isFormMember = "Form".equalsIgnoreCase(r.type)
                        || (fqn != null && fqn.contains(".Form."));
                r.message = isFormMember
                        ? "extendModule=true is not allowed for nested forms (" + fqn
                                + "): adopting a form already creates its extension form module ready for "
                                + "&Перед/&После/&Вместо handlers. Call edt_adopt_object without extendModule."
                        : "extendModule=true applies only to top-level metadata objects, not nested members ("
                                + r.type + "). Call edt_adopt_object without extendModule.";
                return r;
            }
            try {
                List<AdoptedModuleExtension.Slot> available = AdoptedModuleExtension.availableSlots(targetEClass[0]);
                r.availableModules = AdoptedModuleExtension.moduleTypeNames(available);
                plannedModuleSlots = AdoptedModuleExtension.resolveSlots(targetEClass[0], moduleType);
                r.extendedModules = AdoptedModuleExtension.moduleTypeNames(plannedModuleSlots);
            } catch (IllegalArgumentException invalid) {
                r.message = invalid.getMessage();
                return r;
            }
        }
        r.ok = !Boolean.FALSE.equals(r.adoptable) && !Boolean.TRUE.equals(r.alreadyAdopted);
        r.plan = "Adopt " + fqn + " (" + r.type + ") from " + r.baseProject + " into " + projectName;
        if (extendModule) {
            r.plan += " and extend module(s): " + String.join(", ", r.extendedModules);
        }
        if (Boolean.TRUE.equals(r.alreadyAdopted)) {
            r.message = fqn + " is already adopted into " + projectName
                    + (extendModule ? "; use edt_modify_object with extendModule=true to extend its module" : "");
        } else if (Boolean.FALSE.equals(r.adoptable)) {
            r.message = r.type + " cannot be adopted into an extension";
        } else {
            r.warning = "adopting brings the object under the extension's control - its own members stay "
                    + "owned by the base configuration until they are adopted too.";
        }

        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = (r.message == null ? "validation failed" : r.message)
                    + " - apply refused (nothing adopted).";
            return r;
        }
        try {
            IBmModel extensionModel = mm.getModel(p);
            if (extensionModel == null) throw new IllegalStateException("The extension BM model is not loaded");
            final boolean[] alphabetic = {false};
            extensionModel.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.adopt.order.inspect") {
                @Override public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    EObject configuration = tx.getTopObjectByFqn("Configuration");
                    EClass targetClass = (EClass) MdClassPackage.eINSTANCE.getEClassifier(r.type);
                    EReference feature = configuration == null ? null : findConfigFeature(configuration, targetClass);
                    if (feature != null) {
                        @SuppressWarnings("unchecked") List<EObject> list = (List<EObject>) configuration.eGet(feature);
                        java.util.List<String> names = list.stream().map(o -> ((MdObject) o).getName()).toList();
                        alphabetic[0] = true;
                        for (int i = 1; i < names.size(); i++) {
                            if (names.get(i - 1) == null || names.get(i) == null
                                    || names.get(i - 1).toLowerCase(java.util.Locale.ROOT)
                                            .compareTo(names.get(i).toLowerCase(java.util.Locale.ROOT)) > 0) alphabetic[0] = false;
                        }
                    }
                    return null;
                }
            });
            final EObject[] adopted = {null};
            final boolean[] baseHierarchical = {false};
            final HierarchyType[] baseHierarchyType = {null};
            final String hierarchyTargetFqn = r.nested ? r.ownerFqn : fqn;
            baseModel.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.adopt.read") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    adopted[0] = resolveAdoptTarget(tx, fqn);
                    EObject topObj = r.nested && r.ownerFqn != null ? tx.getTopObjectByFqn(r.ownerFqn) : adopted[0];
                    if (topObj instanceof Catalog baseCatalog && baseCatalog.isHierarchical()) {
                        baseHierarchical[0] = true;
                        baseHierarchyType[0] = baseCatalog.getHierarchyType();
                    } else if (topObj instanceof ChartOfCharacteristicTypes baseChart && baseChart.isHierarchical()) {
                        baseHierarchical[0] = true;
                    }
                    return null;
                }
            });
            if (adopted[0] == null) {
                r.message = "the object disappeared between validation and apply";
                return r;
            }
            adoptionStarted = true;
            EObject result = adopter.adoptAndAttach(adopted[0], extension, new NullProgressMonitor());
            r.applied = result != null;
            if (r.applied && !r.nested && (alphabetic[0] || extendModule || baseHierarchical[0])) {
                final List<AdoptedModuleExtension.Slot> appliedSlots = new ArrayList<>();
                extensionModel.execute(new AbstractBmTask<Object>("edt-bridge.adopt.settings.apply") {
                    @Override public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                        EObject object = tx.getTopObjectByFqn(fqn);
                        if (baseHierarchical[0]) {
                            copyHierarchyControl(object, baseHierarchyType[0]);
                        }
                        if (extendModule) {
                            if (!(object instanceof MdObject md)) {
                                throw new IllegalStateException("Adopted object is not an MdObject: " + fqn);
                            }
                            appliedSlots.addAll(AdoptedModuleExtension.apply(md, moduleType));
                        }
                        if (alphabetic[0]) {
                            EObject configuration = tx.getTopObjectByFqn("Configuration");
                            EReference feature = findConfigFeature(configuration, object.eClass());
                            @SuppressWarnings("unchecked") org.eclipse.emf.common.util.EList<EObject> list =
                                    (org.eclipse.emf.common.util.EList<EObject>) configuration.eGet(feature);
                            java.util.List<EObject> sorted = new ArrayList<>(list);
                            sorted.sort(java.util.Comparator.comparing(o -> ((MdObject) o).getName().toLowerCase(java.util.Locale.ROOT)));
                            for (int i = 0; i < sorted.size(); i++) list.move(i, list.indexOf(sorted.get(i)));
                        }
                        return null;
                    }
                });
                IDtProject targetProject = mm.getDtProject(extensionModel);
                boolean exportedObject = targetProject != null && mm.forceExport(targetProject, fqn);
                boolean exportedConfiguration = targetProject != null && mm.forceExport(targetProject, "Configuration");
                if (!exportedObject || !exportedConfiguration) {
                    r.warning = (r.warning == null ? "" : r.warning + " ")
                            + "The model changed, but serialization was not confirmed (object=" + exportedObject
                            + ", configuration=" + exportedConfiguration + "); inspect the working tree";
                }
                if (extendModule && !appliedSlots.isEmpty()) {
                    r.extendedModules = AdoptedModuleExtension.moduleTypeNames(appliedSlots);
                    r.modulePaths = AdoptedModuleExtension.ensureModuleFiles(p, fqn, appliedSlots);
                }
            }
            if (r.applied && r.nested) {
                if (baseHierarchical[0] && hierarchyTargetFqn != null) {
                    extensionModel.execute(new AbstractBmTask<Object>("edt-bridge.adopt.hierarchy.apply") {
                        @Override public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                            copyHierarchyControl(tx.getTopObjectByFqn(hierarchyTargetFqn), baseHierarchyType[0]);
                            return null;
                        }
                    });
                }
                // A member lives in its owner's .mdo; a form also has its own Form.form with the model.
                IDtProject targetProject = mm.getDtProject(extensionModel);
                boolean exportedOwner = targetProject != null && mm.forceExport(targetProject, r.ownerFqn);
                boolean exportedForm = !"BasicForm".equals(r.type)
                        || (targetProject != null && mm.forceExport(targetProject, fqn + ".Form"));
                if (!exportedOwner || !exportedForm) {
                    r.warning = (r.warning == null ? "" : r.warning + " ")
                            + "The model changed, but serialization was not confirmed (owner=" + exportedOwner
                            + ", form=" + exportedForm + "); inspect the working tree";
                }
            }
            r.message = r.applied
                    ? "adopted " + fqn + " into " + projectName
                            + (r.nested ? " (with its owner " + r.ownerFqn + ")"
                                    : " (attached to the extension's configuration)")
                    : "the adopter returned nothing for " + fqn;
        } catch (CoreException | RuntimeException ex) {
            r.ok = false;
            r.message = (r.applied ? "The object was adopted, but finalization failed: "
                    : adoptionStarted ? "Adoption failed after execution began; inspect the project for partial changes: "
                    : "Nothing adopted: ") + GatewaySupport.describeCause(ex);
        }
        return r;
    }

    /**
     * Copy hierarchy settings and mark them Checked on an adopted hierarchical catalog or chart of
     * characteristic types, so EDT's QL and BSL validators see standard fields like ЭтоГруппа /
     * IsFolder and Родитель / Parent in the extension project.
     */
    private static void copyHierarchyControl(EObject adoptedObject, HierarchyType baseHierarchyType) {
        if (adoptedObject instanceof Catalog catalog) {
            if (!catalog.isHierarchical()) {
                catalog.setHierarchical(true);
            }
            if (baseHierarchyType != null && catalog.getHierarchyType() != baseHierarchyType) {
                catalog.setHierarchyType(baseHierarchyType);
            }
            if (catalog.getExtension() instanceof CatalogExtension ext) {
                if (ext.getHierarchical() != MdPropertyState.CHECKED) {
                    ext.setHierarchical(MdPropertyState.CHECKED);
                }
                if (baseHierarchyType != null && ext.getHierarchyType() != MdPropertyState.CHECKED) {
                    ext.setHierarchyType(MdPropertyState.CHECKED);
                }
            }
        } else if (adoptedObject instanceof ChartOfCharacteristicTypes chart) {
            if (!chart.isHierarchical()) {
                chart.setHierarchical(true);
            }
            if (chart.getExtension() instanceof ChartOfCharacteristicTypesExtension ext
                    && ext.getHierarchical() != MdPropertyState.CHECKED) {
                ext.setHierarchical(MdPropertyState.CHECKED);
            }
        }
    }

    /** EDT's adopt engine, from the md.extension plugin's Guice injector. */
    private IModelObjectAdopter modelObjectAdopter() {
        try {
            Bundle b = Platform.getBundle("com._1c.g5.v8.dt.md.extension");
            if (b == null) {
                return null;
            }
            Class<?> cls = b.loadClass("com._1c.g5.v8.dt.internal.md.extension.MdExtensionPlugin");
            Object plugin = cls.getMethod("getDefault").invoke(null);
            if (plugin == null) {
                return null;
            }
            Injector inj = (Injector) cls.getMethod("getInjector").invoke(plugin);
            return (inj == null) ? null : inj.getInstance(IModelObjectAdopter.class);
        } catch (Exception e) {
            return null;
        }
    }

    /** Result of {@link #dumpExternalObject}. */
    public static final class DumpExternalObjectResult {
        public boolean ok;
        public boolean applied;
        public String project;
        public String fqn;            // resolved top-object FQN (ExternalDataProcessor.X / ExternalReport.X)
        public String targetPath;
        public String validation;     // validateDumpGeneration status message (empty = OK)
        public String method;         // edt | disk:<version> - which route built the file
        public String route;          // what the caller asked for: auto | edt | disk
        public String nativeError;    // what EDT's own dumper said before the disk route took over
        public boolean autoDumpRestored;  // EDT switched auto-dump off on the failure; we switched it back
        public String logPath;        // where the platform build log was written (disk route only)
        public String infobase;       // the file infobase the disk route builds in a copy of, if any
        public String infobaseSource; // where that infobase came from: the infobase argument or the environment
        public String plan;
        public String message;
    }

    /**
     * Phase-2 write tool: dump (compile) an external data processor / external report of a project
     * into a binary {@code .epf}/{@code .erf} file via EDT's own {@link IExternalObjectDumper} –
     * the engine behind the wizard's "auto-dump" support. Requires a locally installed 1C platform
     * matching the project version ({@code validateDumpGeneration} reports that). Dry-run by default.
     */
    public DumpExternalObjectResult dumpExternalObject(String projectName, String objectName,
            String kind, String targetPath, String logPath, boolean apply) {
        return dumpExternalObject(projectName, objectName, kind, targetPath, logPath, null, null, apply);
    }

    /**
     * The same dump, with the route pinned: {@code auto} (default), {@code edt} or {@code disk}; and built
     * in a copy of {@code infobase} - a file infobase registered in EDT, by name or uuid, or given by path
     * - so that the types the object takes from its base configuration resolve. Only the disk route
     * builds in an infobase of the caller's choosing, so {@code infobase} takes the build there:
     * {@code auto} goes straight to the disk, {@code edt} is refused.
     */
    public DumpExternalObjectResult dumpExternalObject(String projectName, String objectName,
            String kind, String targetPath, String logPath, String route, String infobase, boolean apply) {
        DumpExternalObjectResult r = new DumpExternalObjectResult();
        r.project = projectName;
        r.targetPath = targetPath;
        r.route = (route == null || route.isBlank()) ? "auto" : route.trim().toLowerCase(java.util.Locale.ROOT);
        if (!r.route.equals("auto") && !r.route.equals("edt") && !r.route.equals("disk")) {
            r.message = "route must be auto, edt or disk: \"" + route + "\"";
            return r;
        }
        boolean infobaseGiven = infobase != null && !infobase.isBlank();
        if (infobaseGiven && r.route.equals("edt")) {
            r.message = "infobase names the infobase of the on-disk build, and route=edt forbids that route:"
                    + " EDT's dumper builds in an infobase of its own choosing. Omit route (or pass disk)"
                    + " to build in a copy of the infobase, or omit infobase to keep EDT's dumper";
            return r;
        }
        // Default the build log to a sibling of the artefact, so it is always somewhere findable.
        r.logPath = (logPath == null || logPath.isBlank()) ? targetPath + ".log" : logPath;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName == null ? "" : projectName);
        if (projectName == null || !p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        String top = (kind != null && kind.trim().equalsIgnoreCase("report"))
                ? "ExternalReport" : "ExternalDataProcessor";
        final String fqn = top + "." + objectName;
        r.fqn = fqn;
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        final EObject[] found = {null};
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.dumpExternalObject.find") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                found[0] = tx.getTopObjectByFqn(fqn);
                return null;
            }
        });
        if (found[0] == null) {
            r.message = "top object not found in the project: " + fqn;
            return r;
        }
        IExternalObjectDumpSupport support = ServiceAccess.get(IExternalObjectDumpSupport.class);
        if (support != null) {
            IStatus st = support.validateDumpGeneration(p);
            r.validation = (st == null || st.isOK()) ? "" : st.getMessage();
        }
        // validateDumpGeneration reports OK even when EDT resolves no thick client, and the native
        // dumper then dies on apply - so check the platform ourselves and say which route will be
        // taken, instead of promising a dump that cannot happen.
        final Version version = GatewaySupport.projectVersion(p);
        PlatformGateway platforms = new PlatformGateway();
        // The infobase the disk route builds in: the call's own, or the environment's, or none.
        PlatformGateway.BuildInfobase base = r.route.equals("edt") ? PlatformGateway.BuildInfobase.NONE
                : platforms.buildInfobase(infobase);
        String diskPlatform = r.route.equals("edt") ? null : platforms.diskPlatformFor(String.valueOf(version));
        boolean hasAssociatedInfobase = platforms.hasAssociatedInfobase(p);
        // On standalone external-object projects without an associated developing infobase (or when
        // an explicit/env dump infobase is configured), EDT's own dumper refuses after 20-45 s;
        // go straight to the on-disk platform when one is available and route is auto.
        boolean skipNativeForDisk = r.route.equals("auto") && diskPlatform != null
                && (base.directory() != null || !hasAssociatedInfobase);
        boolean nativeAvailable = !r.route.equals("disk") && !base.fromCall() && !skipNativeForDisk
                && platforms.edtResolvesThickClient();
        if (base.problem() != null && !nativeAvailable) {
            // The disk route is the one that builds, and it cannot build in that infobase.
            r.message = base.problem();
            return r;
        }
        boolean inBase = base.directory() != null && base.problem() == null;
        r.infobase = inBase ? base.directory().toString() : null;
        r.infobaseSource = inBase ? base.source() : null;
        String inCopy = inBase ? " in a copy of the infobase " + base.directory() : "";
        r.method = nativeAvailable ? "edt" : (diskPlatform != null ? "disk:" + diskPlatform : null);
        r.ok = nativeAvailable || diskPlatform != null;
        // Where the infobase came from and why the disk route builds, in one parenthesis.
        List<String> notes = new ArrayList<>();
        if (inBase) {
            notes.add(base.source());
        }
        notes.add(r.route.equals("disk") ? "route pinned"
                : base.fromCall() ? "infobase takes the build to the disk route"
                : skipNativeForDisk && !hasAssociatedInfobase ? "project has no associated developing infobase"
                : skipNativeForDisk ? "configured dump infobase takes the build to the disk route"
                : "EDT resolves no thick client for " + version);
        r.plan = "Dump " + fqn + " to " + targetPath
                + (nativeAvailable
                        ? " via EDT's dumper"
                            + (diskPlatform != null
                                    ? ", falling back to the on-disk platform " + diskPlatform + inCopy
                                            + (inBase ? " (" + base.source() + ")" : "") + " if it refuses" : "")
                        : diskPlatform != null ? " via the on-disk platform " + diskPlatform + inCopy
                                + " (" + String.join("; ", notes) + ")" : "")
                + (nativeAvailable && diskPlatform != null && base.problem() != null
                        ? "; that fallback would fail: " + base.problem() : "");
        if (!r.ok && base.fromCall()) {
            r.message = "infobase takes the build to the on-disk platform, and no full (thick-client)"
                    + " 1C:Enterprise install for " + version + " was found on disk";
        } else if (!r.ok) {
            r.message = r.route.equals("edt")
                    ? "EDT resolves no thick client for " + version + " and route=edt forbids the disk"
                            + " route" + (r.validation == null || r.validation.isEmpty() ? ""
                                    : "; EDT reports: " + r.validation)
                    : "no full (thick-client) 1C:Enterprise install is available for " + version
                            + " - neither EDT's resolver nor a scan of the disk found one"
                            + (r.validation == null || r.validation.isEmpty() ? ""
                                    : "; EDT reports: " + r.validation);
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = (r.message == null ? "validation failed" : r.message)
                    + " – apply refused (nothing dumped).";
            return r;
        }
        java.nio.file.Path target = java.nio.file.Path.of(targetPath);
        if (!nativeAvailable) {
            // EDT cannot resolve a thick client for this line, so go straight to the disk platform
            // rather than provoking the MatchingRuntimeNotFound we already know is coming.
            return viaDisk(r, platforms, found[0], target, version, fqn, null, base);
        }
        boolean autoDumpWasOn = support != null && support.isEnabled(p);
        IExternalObjectDumper dumper = ServiceAccess.get(IExternalObjectDumper.class);
        if (dumper == null) {
            r.message = "IExternalObjectDumper service unavailable";
            return r;
        }
        try {
            if (target.getParent() != null) {
                java.nio.file.Files.createDirectories(target.getParent());
            }
            dumper.dump(p, found[0], target, JobProgressMonitor.create());
            r.applied = java.nio.file.Files.exists(target);
            r.message = r.applied ? ("dumped " + fqn + " to " + target)
                    : "dumper finished but the target file is missing: " + target;
            if (r.applied) {
                // EDT's dumper built it: the infobase of the disk route took no part.
                r.infobase = null;
                r.infobaseSource = null;
            }
        } catch (CoreException | java.io.IOException | RuntimeException ex) {
            r.applied = false;
            r.message = "dump failed: " + GatewaySupport.describeCause(ex);
            if (ex instanceof CoreException) {
                // CoreException hides the real cause inside its IStatus, not always in getCause().
                IStatus st = ((CoreException) ex).getStatus();
                if (st != null && st.getException() != null) {
                    r.message += " (cause: " + GatewaySupport.describeCause(st.getException()) + ")";
                } else if (st != null && st.getMessage() != null && !st.getMessage().isBlank()) {
                    r.message += " (status: " + st.getMessage() + ")";
                }
            }
            if (r.message.toLowerCase(java.util.Locale.ROOT).contains("thick client")) {
                r.message += " – no full (thick-client) 1C:Enterprise install is registered in EDT for "
                        + "this version; register one (Preferences > 1C:Enterprise, see "
                        + "edt_platform_installations).";
            }
        }
        if (!r.applied) {
            r.ok = false;
            // A refused dump also switches EDT's auto-dump generation off for the whole project, and
            // the project then builds no .epf at all until somebody notices. Put it back.
            restoreAutoDump(r, support, p, autoDumpWasOn);
            if (diskPlatform != null) {
                return viaDisk(r, platforms, found[0], target, version, fqn, r.message, base);
            }
            if (r.route.equals("edt")) {
                r.message += " - route=edt keeps the build in EDT's dumper; route=disk builds the file"
                        + " with the platform found on disk instead, and infobase gives that build a file"
                        + " infobase that carries the base configuration when the object uses its types";
            }
        }
        return r;
    }

    /** Build the artefact with the platform found on disk; {@code nativeError} names why EDT refused. */
    private DumpExternalObjectResult viaDisk(DumpExternalObjectResult r, PlatformGateway platforms,
            EObject root, java.nio.file.Path target, Version version, String fqn, String nativeError,
            PlatformGateway.BuildInfobase base) {
        StringBuilder method = new StringBuilder();
        java.nio.file.Path log = java.nio.file.Path.of(r.logPath);
        String problem = platforms.dumpExternalObjectViaDisk(root, target, version, log, method, base);
        r.applied = problem == null && java.nio.file.Files.exists(target);
        r.ok = r.applied;
        r.nativeError = nativeError;
        r.method = r.applied ? method.toString() : r.method;
        String because = nativeError != null ? "; EDT's own dumper refused first"
                : "disk".equals(r.route) ? "; the route was pinned to the disk"
                        : base.fromCall() ? "; infobase took the build to the disk route"
                        : "; EDT resolves no thick client for " + version;
        r.message = r.applied
                ? "dumped " + fqn + " to " + target + " using the on-disk platform (" + method
                        + because + "); build log: " + r.logPath
                : "dump failed via the on-disk platform: " + problem
                        + (nativeError == null ? "" : " (EDT's own dumper refused first: " + nativeError + ")")
                        + " - build log: " + r.logPath;
        return r;
    }

    /**
     * Put EDT's auto-dump generation back when the failed attempt switched it off.
     *
     * <p>EDT answers a refused dump by writing {@code false} into the project's dump preference, and
     * from then on the project builds no {@code .epf} at all - one unlucky call costs the artefact
     * until somebody restarts the environment (the preference is held in memory, so editing the file
     * does not help). The service that owns the preference puts it back.
     */
    private static void restoreAutoDump(DumpExternalObjectResult r, IExternalObjectDumpSupport support,
            IProject project, boolean wasOn) {
        if (support == null || !wasOn || support.isEnabled(project)) {
            return;
        }
        try {
            support.setEnabled(project, true);
            r.autoDumpRestored = support.isEnabled(project);
        } catch (RuntimeException ignored) {
            // the answer already carries the failure that matters; this is a repair, not the point
        }
    }



    /** Purpose name (EN or RU, case-insensitive) → enum; blank → CUSTOMIZATION; unknown → null. */
    static boolean isIdentifier(String name) {
        return name != null && IDENT.matcher(name).matches();
    }

    static ConfigurationExtensionPurpose resolvePurpose(String s) {
        if (s == null || s.isBlank()) {
            return ConfigurationExtensionPurpose.CUSTOMIZATION;
        }
        switch (s.trim().toLowerCase()) {
            case "customization":
            case "адаптация":
                return ConfigurationExtensionPurpose.CUSTOMIZATION;
            case "addon":
            case "add_on":
            case "add-on":
            case "дополнение":
                return ConfigurationExtensionPurpose.ADD_ON;
            case "patch":
            case "исправление":
                return ConfigurationExtensionPurpose.PATCH;
            default:
                return null;
        }
    }

    /** The one-or-more parts of a parsed type: a composite's parts, or the single type itself. */
    private static List<ParsedType> partsOf(ParsedType pt) {
        return (pt.composite != null) ? pt.composite : List.of(pt);
    }

    /**
     * Build a {@link TypeDescription} for a parsed type (single or composite). Each part is added as a
     * {@link TypeItem}: a platform-type proxy from {@link IEObjectProvider} (+ qualifiers), or the
     * target object's produced type via {@link MdProducedTypesUtil} (serializes as CatalogRef.X /
     * DefinedType.X / ...). Runs inside a BM transaction (it resolves reference targets by FQN).
     */
    /**
     * Parse a type spec ("Строка(150)", "Число(15, 2)", "СправочникСсылка.X", or a comma-separated
     * composite) into a {@link TypeDescription}, or {@code null} when the spec does not parse. The
     * single entry point other gateways in this package use, so the type grammar stays in one place.
     */
    TypeDescription typeDescriptionFor(IBmTransaction tx, String spec, Version version,
            boolean allowPlatformTypes) {
        return typeDescriptionFor(tx, spec, version, allowPlatformTypes, null);
    }

    /** Resolve form reference types in the owning project's base configuration when needed. */
    TypeDescription typeDescriptionFor(IBmTransaction tx, String spec, Version version,
            boolean allowPlatformTypes, Function<String, EObject> baseReference) {
        ParsedType pt = parseType(spec);
        if (!pt.valid && allowPlatformTypes && spec != null && IDENT.matcher(spec.trim()).matches()) {
            // Form attributes accept platform types the metadata grammar has no business allowing -
            // ТаблицаЗначений, СписокЗначений, ДеревоЗначений and friends. Hand the bare name to the
            // platform type provider, which resolves it (or fails with a readable message).
            pt = new ParsedType();
            pt.valid = true;
            pt.platformCode = spec.trim();
            pt.display = spec.trim();
        }
        return pt.valid ? buildTypeDescription(tx, pt, version, baseReference) : null;
    }

    private TypeDescription buildTypeDescription(IBmTransaction tx, ParsedType pt, Version version) {
        return buildTypeDescription(tx, pt, version, null);
    }

    private TypeDescription buildTypeDescription(IBmTransaction tx, ParsedType pt, Version version,
            Function<String, EObject> baseReference) {
        TypeDescription td = McoreFactory.eINSTANCE.createTypeDescription();
        for (ParsedType part : partsOf(pt)) {
            addTypeItem(tx, part, version, td, baseReference);
        }
        return td;
    }

    /** Add one type (ref/defined or platform primitive + its qualifier) to {@code td}. */
    private void addTypeItem(IBmTransaction tx, ParsedType part, Version version, TypeDescription td,
            Function<String, EObject> baseReference) {
        if (part.refFqn != null) {
            EObject target = tx.getTopObjectByFqn(part.refFqn);
            if (!(target instanceof MdObject) && baseReference != null) {
                target = baseReference.apply(part.refFqn);
            }
            if (!(target instanceof MdObject)) {
                String hint = FormColors.isExtensionTransaction(tx)
                        ? "; in an extension, adopt it from the base configuration first with edt_adopt_object(fqn=\""
                                + part.refFqn + "\")"
                        : "";
                throw new IllegalStateException("reference target not resolvable: " + part.refFqn + hint);
            }
            TypeItem ref = MdProducedTypesUtil.getProducedType((MdObject) target, part.producedTypeEClass);
            if (ref == null) {
                throw new IllegalStateException("no produced type for: " + part.refFqn);
            }
            td.getTypes().add(ref);
            return;
        }
        // Platform types are served by the version-specific provider registered for eClass
        // TYPE_ITEM (NOT TYPE – that registry slot is empty).
        IEObjectProvider provider = IEObjectProvider.Registry.INSTANCE.get(McorePackage.Literals.TYPE_ITEM, version);
        if (provider == null) {
            throw new IllegalStateException("no platform type provider (TYPE_ITEM) for version " + version);
        }
        // The provider's index keys are NOT the bare serialized token (createProxy("String") throws
        // "unknown name"), so discover the description whose qualified name ends with the wanted token
        // and proxy THAT exact name.
        String want = part.platformCode;
        String matched = null;
        List<String> sample = new ArrayList<>();
        for (IEObjectDescription d : provider.getEObjectDescriptions(input -> true)) {
            QualifiedName qn = d.getName();
            if (qn == null) {
                continue;
            }
            String last = qn.getLastSegment();
            if (last != null && last.equalsIgnoreCase(want)) {
                matched = qn.toString();
                break;
            }
            if (sample.size() < 40) {
                sample.add(qn.toString());
            }
        }
        if (matched == null) {
            throw new IllegalStateException("platform type '" + want + "' not found among "
                    + provider.getClass().getSimpleName() + " names; sample=" + sample);
        }
        Type primitive = provider.createProxy(matched);
        if (primitive == null) {
            throw new IllegalStateException("createProxy returned null for '" + matched + "'");
        }
        td.getTypes().add(primitive);
        if (part.kind == null) {
            // A bare platform type resolved by name (ТаблицаЗначений, СписокЗначений, ...) - it has no
            // qualifiers to apply, and switching on a null kind would blow up.
            return;
        }
        applyTypeQualifiers(td, part);
    }

    private static void applyTypeQualifiers(TypeDescription td, ParsedType part) {
        switch (part.kind) {
            case STRING:
                StringQualifiers sq = McoreFactory.eINSTANCE.createStringQualifiers();
                sq.setLength(part.length);
                td.setStringQualifiers(sq);
                break;
            case NUMBER:
                if (part.precision > 0) {
                    NumberQualifiers nq = McoreFactory.eINSTANCE.createNumberQualifiers();
                    nq.setPrecision(part.precision);
                    nq.setScale(part.scale);
                    td.setNumberQualifiers(nq);
                }
                break;
            case DATE:
                DateQualifiers dq = McoreFactory.eINSTANCE.createDateQualifiers();
                dq.setDateFractions(part.dateFractions);
                td.setDateQualifiers(dq);
                break;
            default:
                break;
        }
    }

    /** Attribute type kind (drives qualifier construction in {@link #buildTypeDescription}). */
    private enum TypeKind { STRING, NUMBER, BOOLEAN, DATE, VALUESTORAGE, REF }

    /**
     * Parsed attribute type: validity, normalized display, the structured data needed to build a
     * {@link TypeDescription}, and (for reference types) the target owner FQN.
     */
    private static final class ParsedType {
        boolean valid;
        String display;
        TypeKind kind;
        String platformCode;          // platform type name for the provider: String/Number/Boolean/Date/ValueStorage
        int length;                   // string length (0 = unbounded)
        int precision;                // number precision
        int scale;                    // number scale
        DateFractions dateFractions;  // for DATE: Date/DateTime/Time
        String refFqn;                // non-null for ref/defined types (Catalog.X / ... / DefinedType.X)
        EClass producedTypeEClass;    // which produced type to fetch: MD_REF_TYPE (refs) or MD_USER_DEFINED_TYPE
        List<ParsedType> composite;   // non-null for a composite type: its individual parts (other fields unused)
    }

    /** Legal 1C identifier - the shared pattern, see {@link GatewaySupport#IDENT}. */
    private static final Pattern IDENT = GatewaySupport.IDENT;
    private static final Pattern STRING_Q = Pattern.compile("(?i)^Строка\\s*\\(\\s*(\\d+)\\s*\\)$");
    private static final Pattern NUMBER_Q = Pattern.compile("(?i)^Число\\s*\\(\\s*(\\d+)\\s*(?:,\\s*(\\d+)\\s*)?\\)$");
    /** Reference type prefix (Russian or English, lower-cased) -> EDT metadata-class FQN prefix. All produce MD_REF_TYPE. */
    private static final Map<String, String> REF_KIND_TO_MDCLASS = Map.ofEntries(
            Map.entry("справочник", "Catalog"), Map.entry("catalog", "Catalog"),
            Map.entry("документ", "Document"), Map.entry("document", "Document"),
            Map.entry("перечисление", "Enum"), Map.entry("enum", "Enum"),
            Map.entry("планвидовхарактеристик", "ChartOfCharacteristicTypes"),
            Map.entry("chartofcharacteristictypes", "ChartOfCharacteristicTypes"),
            Map.entry("плансчетов", "ChartOfAccounts"), Map.entry("chartofaccounts", "ChartOfAccounts"),
            Map.entry("планвидоврасчета", "ChartOfCalculationTypes"),
            Map.entry("chartofcalculationtypes", "ChartOfCalculationTypes"),
            Map.entry("бизнеспроцесс", "BusinessProcess"), Map.entry("businessprocess", "BusinessProcess"),
            Map.entry("задача", "Task"), Map.entry("task", "Task"),
            Map.entry("планобмена", "ExchangePlan"), Map.entry("exchangeplan", "ExchangePlan"));
    private static final Pattern REF_T = Pattern.compile("(?i)^(Справочник|Документ|Перечисление|"
            + "ПланВидовХарактеристик|ПланСчетов|ПланВидовРасчета|БизнесПроцесс|Задача|ПланОбмена)Ссылка\\.(.+)$");
    private static final Pattern REF_T_EN = Pattern.compile("(?i)^(Catalog|Document|Enum|"
            + "ChartOfCharacteristicTypes|ChartOfAccounts|ChartOfCalculationTypes|BusinessProcess|Task|ExchangePlan)Ref\\.(.+)$");
    private static final Pattern DEFINED_T = Pattern.compile("(?i)^(?:ОпределяемыйТип|DefinedType)\\.(.+)$");
    /**
     * Object-type prefix (Russian or English, lower-cased) -> EDT metadata-class FQN prefix. All produce
     * MD_OBJECT_TYPE - the type a MAIN form attribute or EventSubscription source carries.
     */
    private static final Map<String, String> OBJECT_KIND_TO_MDCLASS = Map.ofEntries(
            Map.entry("справочник", "Catalog"), Map.entry("catalog", "Catalog"),
            Map.entry("документ", "Document"), Map.entry("document", "Document"),
            Map.entry("планвидовхарактеристик", "ChartOfCharacteristicTypes"),
            Map.entry("chartofcharacteristictypes", "ChartOfCharacteristicTypes"),
            Map.entry("плансчетов", "ChartOfAccounts"), Map.entry("chartofaccounts", "ChartOfAccounts"),
            Map.entry("планвидоврасчета", "ChartOfCalculationTypes"),
            Map.entry("chartofcalculationtypes", "ChartOfCalculationTypes"),
            Map.entry("бизнеспроцесс", "BusinessProcess"), Map.entry("businessprocess", "BusinessProcess"),
            Map.entry("задача", "Task"), Map.entry("task", "Task"),
            Map.entry("планобмена", "ExchangePlan"), Map.entry("exchangeplan", "ExchangePlan"),
            Map.entry("обработка", "DataProcessor"), Map.entry("dataprocessor", "DataProcessor"),
            Map.entry("отчет", "Report"), Map.entry("report", "Report"),
            Map.entry("внешняяобработка", "ExternalDataProcessor"),
            Map.entry("externaldataprocessor", "ExternalDataProcessor"),
            Map.entry("внешнийотчет", "ExternalReport"), Map.entry("externalreport", "ExternalReport"));
    private static final Pattern OBJECT_T = Pattern.compile("(?i)^(Справочник|Документ|"
            + "ПланВидовХарактеристик|ПланСчетов|ПланВидовРасчета|БизнесПроцесс|Задача|ПланОбмена|"
            + "ВнешняяОбработка|ВнешнийОтчет|Обработка|Отчет)Объект\\.(.+)$");
    private static final Pattern OBJECT_T_EN = Pattern.compile("(?i)^(Catalog|Document|"
            + "ChartOfCharacteristicTypes|ChartOfAccounts|ChartOfCalculationTypes|BusinessProcess|Task|ExchangePlan|"
            + "ExternalDataProcessor|ExternalReport|DataProcessor|Report)Object\\.(.+)$");
    private static final Map<String, String> REGISTER_KIND_TO_MDCLASS = Map.ofEntries(
            Map.entry("регистрсведений", "InformationRegister"), Map.entry("informationregister", "InformationRegister"),
            Map.entry("регистрнакопления", "AccumulationRegister"), Map.entry("accumulationregister", "AccumulationRegister"),
            Map.entry("регистрбухгалтерии", "AccountingRegister"), Map.entry("accountingregister", "AccountingRegister"),
            Map.entry("регистррасчета", "CalculationRegister"), Map.entry("calculationregister", "CalculationRegister"));
    private static final Pattern RECORD_SET_T = Pattern.compile("(?i)^(РегистрСведений|РегистрНакопления|"
            + "РегистрБухгалтерии|РегистрРасчета)НаборЗаписей\\.(.+)$");
    private static final Pattern RECORD_SET_T_EN = Pattern.compile("(?i)^(InformationRegister|AccumulationRegister|"
            + "AccountingRegister|CalculationRegister)RecordSet\\.(.+)$");
    private static final Pattern RECORD_MANAGER_T = Pattern.compile("(?i)^(?:РегистрСведенийМенеджерЗаписи|"
            + "InformationRegisterRecordManager)\\.(.+)$");
    private static final Pattern CONSTANT_VALUE_MANAGER_T = Pattern.compile("(?i)^(?:КонстантаМенеджерЗначения|"
            + "ConstantValueManager)\\.(.+)$");

    /**
     * Parse a type string (single or composite). A composite is comma-separated at the top level
     * (commas inside parentheses, e.g. Число(10,2), are not separators); every part must be valid.
     */
    private ParsedType parseType(String spec) {
        if (spec == null || spec.isBlank()) {
            return new ParsedType();
        }
        String s = spec.trim();
        List<String> tops = splitTopLevel(s);
        if (tops.size() <= 1) {
            return parseSingleType(s);
        }
        ParsedType t = new ParsedType();
        List<ParsedType> parts = new ArrayList<>();
        List<String> displays = new ArrayList<>();
        for (String p : tops) {
            ParsedType part = parseSingleType(p.trim());
            if (!part.valid) {
                return t; // any invalid part → the whole composite is invalid
            }
            parts.add(part);
            displays.add(part.display);
        }
        t.valid = true;
        t.composite = parts;
        t.display = String.join(", ", displays);
        return t;
    }

    /** Split on top-level commas; commas inside parentheses (Число(10,2)) stay within their part. */
    private static List<String> splitTopLevel(String s) {
        List<String> out = new ArrayList<>();
        int depth = 0;
        int start = 0;
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c == '(') {
                depth++;
            } else if (c == ')') {
                if (depth > 0) {
                    depth--;
                }
            } else if (c == ',' && depth == 0) {
                out.add(s.substring(start, i));
                start = i + 1;
            }
        }
        out.add(s.substring(start));
        return out;
    }

    /** Parse ONE type string into a validated plan + the data to build a TypeDescription. */
    private ParsedType parseSingleType(String spec) {
        ParsedType t = new ParsedType();
        if (spec == null || spec.isBlank()) {
            return t;
        }
        String s = spec.trim();
        Matcher m;
        if ((m = STRING_Q.matcher(s)).matches()) {
            t.valid = true;
            t.kind = TypeKind.STRING;
            t.platformCode = "String";
            t.length = Integer.parseInt(m.group(1));
            t.display = "Строка(" + t.length + ")";
            return t;
        }
        if (s.equalsIgnoreCase("Строка")) {
            t.valid = true;
            t.kind = TypeKind.STRING;
            t.platformCode = "String";
            t.length = 0; // unbounded
            t.display = "Строка (неограниченная)";
            return t;
        }
        if ((m = NUMBER_Q.matcher(s)).matches()) {
            t.valid = true;
            t.kind = TypeKind.NUMBER;
            t.platformCode = "Number";
            t.precision = Integer.parseInt(m.group(1));
            t.scale = (m.group(2) != null) ? Integer.parseInt(m.group(2)) : 0;
            t.display = "Число(" + t.precision + (t.scale > 0 ? ", " + t.scale : "") + ")";
            return t;
        }
        if (s.equalsIgnoreCase("Число")) {
            t.valid = true;
            t.kind = TypeKind.NUMBER;
            t.platformCode = "Number";
            t.display = "Число";
            return t;
        }
        if (s.equalsIgnoreCase("Булево")) {
            t.valid = true;
            t.kind = TypeKind.BOOLEAN;
            t.platformCode = "Boolean";
            t.display = "Булево";
            return t;
        }
        if (s.equalsIgnoreCase("Дата") || s.equalsIgnoreCase("ДатаВремя") || s.equalsIgnoreCase("Время")) {
            t.valid = true;
            t.kind = TypeKind.DATE;
            t.platformCode = "Date";
            t.dateFractions = s.equalsIgnoreCase("Дата") ? DateFractions.DATE
                    : s.equalsIgnoreCase("Время") ? DateFractions.TIME : DateFractions.DATE_TIME;
            t.display = t.dateFractions == DateFractions.DATE ? "Дата"
                    : t.dateFractions == DateFractions.TIME ? "Время" : "ДатаВремя";
            return t;
        }
        if (s.equalsIgnoreCase("ХранилищеЗначения")) {
            t.valid = true;
            t.kind = TypeKind.VALUESTORAGE;
            t.platformCode = "ValueStorage";
            t.display = "ХранилищеЗначения";
            return t;
        }
        if ((m = REF_T.matcher(s)).matches() || (m = REF_T_EN.matcher(s)).matches()) {
            String kind = m.group(1).toLowerCase(Locale.ROOT);
            String objName = m.group(2).trim();
            String typePrefix = REF_KIND_TO_MDCLASS.get(kind);
            if (typePrefix != null) {
                t.valid = true;
                t.kind = TypeKind.REF;
                t.display = s;
                t.refFqn = typePrefix + "." + objName;
                t.producedTypeEClass = MdTypePackage.Literals.MD_REF_TYPE;
            }
            return t;
        }
        if ((m = OBJECT_T.matcher(s)).matches() || (m = OBJECT_T_EN.matcher(s)).matches()) {
            String kind = m.group(1).toLowerCase(Locale.ROOT);
            String objName = m.group(2).trim();
            String typePrefix = OBJECT_KIND_TO_MDCLASS.get(kind);
            if (typePrefix != null) {
                t.valid = true;
                t.kind = TypeKind.REF;
                t.display = s;
                t.refFqn = typePrefix + "." + objName;
                t.producedTypeEClass = MdTypePackage.Literals.MD_OBJECT_TYPE;
            }
            return t;
        }
        if ((m = RECORD_SET_T.matcher(s)).matches() || (m = RECORD_SET_T_EN.matcher(s)).matches()) {
            String kind = m.group(1).toLowerCase(Locale.ROOT);
            String objName = m.group(2).trim();
            String typePrefix = REGISTER_KIND_TO_MDCLASS.get(kind);
            if (typePrefix != null) {
                t.valid = true;
                t.kind = TypeKind.REF;
                t.display = s;
                t.refFqn = typePrefix + "." + objName;
                t.producedTypeEClass = MdTypePackage.Literals.MD_RECORD_SET_TYPE;
            }
            return t;
        }
        if ((m = RECORD_MANAGER_T.matcher(s)).matches()) {
            String objName = m.group(1).trim();
            t.valid = true;
            t.kind = TypeKind.REF;
            t.display = s;
            t.refFqn = "InformationRegister." + objName;
            t.producedTypeEClass = MdTypePackage.Literals.MD_RECORD_MANAGER_TYPE;
            return t;
        }
        if ((m = CONSTANT_VALUE_MANAGER_T.matcher(s)).matches()) {
            String objName = m.group(1).trim();
            t.valid = true;
            t.kind = TypeKind.REF;
            t.display = s;
            t.refFqn = "Constant." + objName;
            t.producedTypeEClass = MdTypePackage.Literals.MD_VALUE_MANAGER_TYPE;
            return t;
        }
        if ((m = DEFINED_T.matcher(s)).matches()) {
            String objName = m.group(1).trim();
            t.valid = true;
            t.kind = TypeKind.REF;
            t.display = "ОпределяемыйТип." + objName;
            t.refFqn = "DefinedType." + objName;
            t.producedTypeEClass = MdTypePackage.Literals.MD_USER_DEFINED_TYPE;
            return t;
        }
        return t; // invalid
    }
}
