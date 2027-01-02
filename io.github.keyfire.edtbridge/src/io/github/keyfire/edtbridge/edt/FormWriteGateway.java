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

import java.io.InputStream;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import java.util.function.Supplier;
import java.util.function.Function;
import java.util.regex.Pattern;

import org.eclipse.core.resources.IContainer;
import org.eclipse.core.resources.IFile;
import org.eclipse.core.resources.IFolder;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.core.runtime.NullProgressMonitor;
import org.eclipse.core.runtime.Platform;
import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.osgi.framework.Bundle;

import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.bm.integration.AbstractBmTask;
import com._1c.g5.v8.bm.integration.IBmModel;
import com._1c.g5.v8.dt.core.filesystem.IProjectFileSystemSupport;
import com._1c.g5.v8.dt.core.filesystem.IProjectFileSystemSupportProvider;
import com._1c.g5.v8.dt.core.model.IModelObjectFactory;
import com._1c.g5.v8.dt.core.naming.ITopObjectFqnGenerator;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import com._1c.g5.v8.dt.core.platform.IDtProject;
import com._1c.g5.v8.dt.core.platform.IExternalObjectProject;
import com._1c.g5.v8.dt.core.platform.IExtensionProject;
import com._1c.g5.v8.dt.core.platform.IConfigurationProject;
import com._1c.g5.v8.dt.core.platform.IEditingLanguageManager;
import com._1c.g5.v8.dt.core.platform.IV8Project;
import com._1c.g5.v8.dt.core.platform.IV8ProjectManager;
import com._1c.g5.v8.dt.form.generator.FormFieldInfo;
import com._1c.g5.v8.dt.form.generator.FormType;
import com._1c.g5.v8.dt.form.generator.IFormFieldGenerator;
import com._1c.g5.v8.dt.form.generator.IFormGenerator;
import org.eclipse.emf.common.util.EMap;

import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionSettings;
import com._1c.g5.v8.dt.dcs.util.DcsUtil;
import com._1c.g5.v8.dt.form.model.AbstractDataPath;
import com._1c.g5.v8.dt.form.model.AbstractFormAttribute;
import com._1c.g5.v8.dt.form.model.AutoSaveFormDataInSettings;
import com._1c.g5.v8.dt.form.model.CommandHandler;
import com._1c.g5.v8.dt.form.model.Button;
import com._1c.g5.v8.dt.form.model.DataItem;
import com._1c.g5.v8.dt.form.model.EventHandler;
import com._1c.g5.v8.dt.form.model.EventHandlerContainer;
import com._1c.g5.v8.dt.form.model.ExtInfo;
import com._1c.g5.v8.dt.form.model.ExtendedMethodCallType;
import com._1c.g5.v8.dt.form.model.DataPath;
import com._1c.g5.v8.dt.form.model.Decoration;
import com._1c.g5.v8.dt.form.model.DynamicListExtInfo;
import com._1c.g5.v8.dt.form.model.ElementDataSourceInfo;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormAttribute;
import com._1c.g5.v8.dt.form.model.FormAttributeColumn;
import com._1c.g5.v8.dt.form.model.FormCommand;
import com._1c.g5.v8.dt.form.model.FormCommandHandlerContainer;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.ManagedFormDecorationType;
import com._1c.g5.v8.dt.form.model.FormItem;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.FormGroup;
import com._1c.g5.v8.dt.form.model.FormItemContainer;
import com._1c.g5.v8.dt.form.model.FormPackage;
import com._1c.g5.v8.dt.form.model.FormParameter;
import com._1c.g5.v8.dt.form.model.FormVisualEntity;
import com._1c.g5.v8.dt.form.model.ManagedFormGroupType;
import com._1c.g5.v8.dt.form.model.PropertyInfo;
import com._1c.g5.v8.dt.form.model.SaveFormDataInSettings;
import com._1c.g5.v8.dt.form.model.Table;
import com._1c.g5.v8.dt.form.model.Titled;
import com._1c.g5.v8.dt.form.model.Visible;
import com._1c.g5.v8.dt.form.service.FormIdentifierService;
import com._1c.g5.v8.dt.form.service.FormItemInformationService;
import com._1c.g5.v8.dt.form.service.datapath.IDataPathConverter;
import com._1c.g5.v8.dt.form.service.datasourceinfo.IDataSourceInfoAssociationService;
import com._1c.g5.v8.dt.form.service.item.FormNewItemDescriptor;
import com._1c.g5.v8.dt.form.service.item.IFormItemManagementService;
import com._1c.g5.v8.dt.form.service.item.IFormItemMovementService;
import com._1c.g5.v8.dt.form.service.item.IFormItemTypeInformationService;
import com._1c.g5.v8.dt.form.service.item.IFormItemTypeManagementService;
import com._1c.g5.v8.dt.form.service.naming.IFormItemNamingService;
import com._1c.g5.v8.dt.mcore.Event;
import com._1c.g5.v8.dt.mcore.ParamSet;
import com._1c.g5.v8.dt.mcore.Parameter;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.mcore.util.Environments;
import com._1c.g5.v8.dt.metadata.common.FillChecking;
import com._1c.g5.v8.dt.metadata.dbview.DbViewDef;
import com._1c.g5.v8.dt.metadata.dbview.util.DbViewUtil;
import com._1c.g5.v8.dt.metadata.mdclass.AbstractForm;
import com._1c.g5.v8.dt.metadata.mdclass.AdjustableBoolean;
import com._1c.g5.v8.dt.metadata.mdclass.BasicForm;
import com._1c.g5.v8.dt.metadata.mdclass.Catalog;
import com._1c.g5.v8.dt.metadata.mdclass.Document;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.InterfaceCompatibilityMode;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassPackage;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.v8.dt.metadata.mdclass.ScriptVariant;
import com._1c.g5.v8.dt.platform.version.Version;
import com._1c.g5.wiring.ServiceAccess;
import com.google.inject.Injector;
import io.github.keyfire.edtbridge.core.AllowedValues;
import io.github.keyfire.edtbridge.core.FormPropertyValues;

/**
 * Form-writing side of the EDT model: creating a managed form on an existing metadata object through
 * EDT's own form generator ({@link IFormGenerator}) - the very engine behind the "New form" wizard - so
 * the produced form is born valid instead of being hand-assembled as XML.
 *
 * <p>The flow mirrors EDT's own "New form" wizard: create the {@code BasicForm}
 * metadata entry, link it into the owner's {@code forms} feature, generate the {@link Form} content,
 * bind the two with {@code setMdForm}, attach the form as a BM top object under the FQN produced by
 * {@link ITopObjectFqnGenerator}, then materialise the form module from
 * {@link IFormGenerator#generateModuleContent}.
 */
public final class FormWriteGateway {

    /** A 1C identifier: letters (Latin or Cyrillic), digits and underscore, not starting with a digit. */
    private static final Pattern IDENT = Pattern.compile("[A-Za-zА-Яа-яЁё_][A-Za-zА-Яа-яЁё0-9_]*");

    /** Russian form-kind aliases accepted in addition to the {@link FormType} enum names. */
    private static final Map<String, FormType> RU_FORM_TYPES = new LinkedHashMap<>();

    /** The form kind EDT offers first for a given owner eClass; anything else falls back to GENERIC. */
    private static final Map<String, FormType> DEFAULT_BY_OWNER = new LinkedHashMap<>();

    static {
        RU_FORM_TYPES.put("произвольная", FormType.GENERIC);
        RU_FORM_TYPES.put("произвольнаяформа", FormType.GENERIC);
        RU_FORM_TYPES.put("форма", FormType.GENERIC);
        RU_FORM_TYPES.put("формаобъекта", FormType.OBJECT);
        RU_FORM_TYPES.put("формаэлемента", FormType.OBJECT);
        RU_FORM_TYPES.put("формадокумента", FormType.OBJECT);
        RU_FORM_TYPES.put("формаобработки", FormType.OBJECT);
        RU_FORM_TYPES.put("формагруппы", FormType.FOLDER);
        RU_FORM_TYPES.put("формасписка", FormType.LIST);
        RU_FORM_TYPES.put("формавыбора", FormType.CHOICE);
        RU_FORM_TYPES.put("формавыборагруппы", FormType.FOLDER_CHOICE);
        RU_FORM_TYPES.put("формазаписи", FormType.RECORD);
        RU_FORM_TYPES.put("форманаборазаписей", FormType.RECORD_SET);
        RU_FORM_TYPES.put("формаотчета", FormType.REPORT);
        RU_FORM_TYPES.put("форманастроек", FormType.REPORT_SETTINGS);
        RU_FORM_TYPES.put("формаварианта", FormType.REPORT_VARIANT);
        RU_FORM_TYPES.put("формаконстант", FormType.CONSTANTS);
        RU_FORM_TYPES.put("формапоиска", FormType.SEARCH);
        RU_FORM_TYPES.put("формасохранения", FormType.SAVE);
        RU_FORM_TYPES.put("формазагрузки", FormType.LOAD);
        RU_FORM_TYPES.put("формадинамическогосписка", FormType.DYNAMIC_LIST);

        DEFAULT_BY_OWNER.put("Catalog", FormType.OBJECT);
        DEFAULT_BY_OWNER.put("Document", FormType.OBJECT);
        DEFAULT_BY_OWNER.put("ChartOfCharacteristicTypes", FormType.OBJECT);
        DEFAULT_BY_OWNER.put("ChartOfAccounts", FormType.OBJECT);
        DEFAULT_BY_OWNER.put("ChartOfCalculationTypes", FormType.OBJECT);
        DEFAULT_BY_OWNER.put("BusinessProcess", FormType.OBJECT);
        DEFAULT_BY_OWNER.put("Task", FormType.OBJECT);
        DEFAULT_BY_OWNER.put("ExchangePlan", FormType.OBJECT);
        DEFAULT_BY_OWNER.put("InformationRegister", FormType.RECORD);
        DEFAULT_BY_OWNER.put("AccumulationRegister", FormType.LIST);
        DEFAULT_BY_OWNER.put("AccountingRegister", FormType.LIST);
        DEFAULT_BY_OWNER.put("CalculationRegister", FormType.LIST);
        DEFAULT_BY_OWNER.put("Enum", FormType.LIST);
        DEFAULT_BY_OWNER.put("Report", FormType.REPORT);
        DEFAULT_BY_OWNER.put("ExternalReport", FormType.REPORT);
        // A processor's main form is an object form: OBJECT gives it the main "Объект" attribute that
        // reaches the object module, which GENERIC (a blank form) does not.
        DEFAULT_BY_OWNER.put("DataProcessor", FormType.OBJECT);
        DEFAULT_BY_OWNER.put("ExternalDataProcessor", FormType.OBJECT);
    }

    /** Outcome of {@link #addForm}. */
    public static final class AddFormResult {
        public boolean ok;
        public boolean applied;
        public String projectName;
        public String ownerFqn;
        public String ownerType;
        public String name;
        public String formType;
        public String formFqn;
        public String modulePath;
        public boolean nameValid;
        public boolean ownerFound;
        public Boolean nameAvailable;
        public boolean defaultForm;
        public String defaultFormProperty;
        public String plan;
        public String warning;
        public String message;
        public final List<String> existingForms = new ArrayList<>();
    }

    /**
     * Create a managed form on an existing metadata object.
     *
     * @param projectName EDT project name
     * @param ownerFqn    owner FQN with an English type prefix, e.g. {@code Catalog.Контрагенты} or
     *                    {@code ExternalDataProcessor.ЗагрузкаКурсовВалют}
     * @param name        new form name (a valid 1C identifier)
     * @param formTypeArg {@link FormType} name or a Russian alias; {@code null} picks the owner default
     * @param synonymRu   Russian synonym, optional
     * @param setDefault  also make it the owner's default form
     * @param columnCount generator column count (EDT's wizard default is 1)
     * @param apply       {@code false} validates and returns the plan; {@code true} performs the write
     */
    public AddFormResult addForm(String projectName, String ownerFqn, String name, String formTypeArg,
            String synonymRu, boolean setDefault, Integer columnCount, boolean apply) {
        return addForm(projectName, ownerFqn, name, formTypeArg, synonymRu,
                Boolean.valueOf(setDefault), columnCount, apply);
    }

    public AddFormResult addForm(String projectName, String ownerFqn, String name, String formTypeArg,
            String synonymRu, Boolean setDefaultArg, Integer columnCount, boolean apply) {
        AddFormResult r = new AddFormResult();
        r.projectName = projectName;
        r.ownerFqn = ownerFqn;
        r.name = name;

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
        if (ownerFqn == null || ownerFqn.isBlank()) {
            r.message = "ownerFqn is required, e.g. Catalog.Контрагенты";
            return r;
        }

        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }

        // Stage 1 - validate against the live model: the owner exists, carries a "forms" feature and
        // has no namesake form yet.
        final String[] ownerEClass = {null};
        final String[] formsFeature = {null};
        final boolean[] defaultFormEmpty = {false};
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.addForm.validate") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                EObject owner = tx.getTopObjectByFqn(ownerFqn);
                if (!(owner instanceof MdObject)) {
                    return null;
                }
                r.ownerFound = true;
                ownerEClass[0] = owner.eClass().getName();
                r.ownerType = ownerEClass[0];
                EReference feat = findFormsFeature(owner.eClass());
                if (feat == null) {
                    return null;
                }
                formsFeature[0] = feat.getName();
                boolean free = true;
                for (BasicForm bf : formsOf(owner, feat)) {
                    String existing = bf.getName();
                    if (existing != null) {
                        r.existingForms.add(existing);
                        if (existing.equalsIgnoreCase(name)) {
                            free = false;
                        }
                    }
                }
                r.nameAvailable = free;
                EStructuralFeature defFeat = owner.eClass().getEStructuralFeature("defaultForm");
                if (defFeat != null && owner.eGet(defFeat) == null) {
                    defaultFormEmpty[0] = true;
                }
                return null;
            }
        });

        if (!r.ownerFound) {
            r.message = "owner not found (or not a metadata object): " + ownerFqn;
            return r;
        }
        if (formsFeature[0] == null) {
            r.message = "owner " + r.ownerType + " has no forms feature - it cannot carry forms";
            return r;
        }

        FormType formType = resolveFormType(formTypeArg, ownerEClass[0]);
        if (formType == null) {
            r.message = "unknown formType: \"" + formTypeArg + "\" (use a FormType name such as GENERIC, "
                    + "OBJECT, LIST, CHOICE, RECORD, RECORD_SET, REPORT, or a Russian alias such as "
                    + "ФормаЭлемента / ФормаСписка / ФормаЗаписи)";
            return r;
        }
        r.formType = formType.name();
        boolean isExternalOwner = "ExternalDataProcessor".equals(ownerEClass[0])
                || "ExternalReport".equals(ownerEClass[0]);
        boolean autoDefault = setDefaultArg == null && isExternalOwner
                && r.existingForms.isEmpty() && defaultFormEmpty[0];
        final boolean setDefault = Boolean.TRUE.equals(setDefaultArg) || autoDefault;
        if (setDefault) {
            try {
                r.defaultFormProperty = model.executeReadonlyTask(new AbstractBmTask<String>("edt-bridge.addForm.default") {
                    @Override public String execute(IBmTransaction tx, IProgressMonitor monitor) {
                        return defaultFormFeature(tx.getTopObjectByFqn(ownerFqn).eClass(), formType).getName();
                    }
                });
            } catch (RuntimeException invalid) {
                r.message = GatewaySupport.describeCause(invalid);
                return r;
            }
        }

        r.ok = r.ownerFound && Boolean.TRUE.equals(r.nameAvailable);
        r.formFqn = ownerFqn + ".Form." + name;
        r.defaultForm = setDefault;
        r.plan = "Create form \"" + name + "\" [" + formType.name() + "] on " + ownerFqn
                + (setDefault ? (autoDefault ? " and automatically set it as the default form" : " and make it the default form") : "")
                + (synonymRu != null && !synonymRu.isBlank() ? " (synonym: " + synonymRu + ")" : "");
        r.warning = "a form is part of the configuration's user interface - the generated content follows "
                + "EDT's own wizard, review it before shipping.";
        if (Boolean.FALSE.equals(r.nameAvailable)) {
            r.message = "a form named \"" + name + "\" already exists on " + ownerFqn;
        }

        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = (r.message == null ? "validation failed" : r.message)
                    + " - apply refused (nothing created).";
            return r;
        }

        IFormGenerator generator = formGenerator();
        if (generator == null) {
            r.message = "form generator unavailable (EDT form plugin not active)";
            return r;
        }
        IModelObjectFactory factory = modelObjectFactory();
        if (factory == null) {
            r.message = "model object factory unavailable (EDT md plugin not active)";
            return r;
        }
        ITopObjectFqnGenerator fqnGenerator = topObjectFqnGenerator();
        if (fqnGenerator == null) {
            r.message = "top object FQN generator unavailable (EDT core plugin not active)";
            return r;
        }

        final Version version = GatewaySupport.projectVersion(p);
        final ScriptVariant scriptVariant = scriptVariantOf(p);
        final String languageCode = editingLanguageCode(p);
        final int columns = (columnCount == null || columnCount < 1) ? 1 : columnCount.intValue();
        final FormType type = formType;
        final String featureName = formsFeature[0];
        final String[] createdFqn = {null};
        final List<String> createdSettingsFqns = new ArrayList<>();

        try {
            model.getGlobalContext().executeImportTask(new AbstractBmTask<Object>("edt-bridge.addForm.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    EObject owner = tx.getTopObjectByFqn(ownerFqn);
                    EReference feat = findFormsFeature(owner.eClass());
                    EClass formClass = feat.getEReferenceType();

                    EObject created = factory.create(formClass, version);
                    if (!(created instanceof BasicForm)) {
                        throw new IllegalStateException("factory.create returned "
                                + (created == null ? "null" : created.eClass().getName()) + " (not a BasicForm)");
                    }
                    BasicForm basicForm = (BasicForm) created;
                    basicForm.setName(name);
                    basicForm.setUuid(UUID.randomUUID());
                    if (synonymRu != null && !synonymRu.isBlank()) {
                        basicForm.getSynonym().put("ru", synonymRu);
                    }

                    // Link it into the owner first: the FQN generator derives the form's path from the
                    // containment, so an orphan BasicForm would produce a wrong (or empty) FQN.
                    @SuppressWarnings("unchecked")
                    List<EObject> forms = (List<EObject>) owner.eGet(feat);
                    forms.add(basicForm);

                    FormFieldInfo fields = generatorFields((MdObject) owner, type, scriptVariant, version);
                    Form form = generator.generateForm((MdObject) owner, basicForm, type, scriptVariant,
                            languageCode, version, fields, Integer.valueOf(columns),
                            interfaceCompatibilityMode(tx));
                    if (form == null) {
                        throw new IllegalStateException("form generator produced no content for type " + type);
                    }
                    form.setMdForm(basicForm);

                    String formFqn = fqnGenerator.generateExternalPropertyFqn(basicForm,
                            MdClassPackage.Literals.BASIC_FORM__FORM);
                    tx.attachTopObject((IBmObject) form, formFqn);
                    attachDynamicListSettings(tx, form, fqnGenerator, createdSettingsFqns);
                    if (type == FormType.LIST && (owner instanceof Document || owner instanceof Catalog)) {
                        IFormItemManagementService items = formItemService();
                        if (items == null) {
                            throw new IllegalStateException("form item management service unavailable");
                        }
                        ensureListReference(form, (table, path) -> items.addField(table, path, form,
                                new FormNewItemDescriptor(null, Map.of(), false)));
                    }
                    createdFqn[0] = formFqn;

                    if (setDefault) {
                        setDefaultForm(owner, basicForm, type);
                        r.defaultForm = true;
                    }
                    factory.fillDefaultReferences(basicForm);
                    return null;
                }
            }, false);
        } catch (RuntimeException ex) {
            r.message = "form creation failed (verify the working tree - a partial form may remain): "
                    + GatewaySupport.describeCause(ex);
            return r;
        }

        r.formFqn = ownerFqn + ".Form." + name;

        // The module lives in its own .bsl next to Form.form; EDT computes that path from the model, so
        // ask it rather than guessing the layout.
        try {
            r.modulePath = writeFormModule(p, model, ownerFqn, name, featureName, generator, type,
                    scriptVariant, languageCode, version);
        } catch (Exception ex) {
            r.modulePath = null;
            r.warning = "form created, but its module could not be written: " + GatewaySupport.describeCause(ex);
        }

        IDtProject dtProject = mm.getDtProject(model);
        boolean exportedOwner = dtProject != null && mm.forceExport(dtProject, ownerFqn);
        boolean exportedForm = dtProject != null && createdFqn[0] != null
                && mm.forceExport(dtProject, createdFqn[0]);
        boolean exportedSettings = true;
        for (String settingsFqn : createdSettingsFqns) {
            exportedSettings &= dtProject != null && mm.forceExport(dtProject, settingsFqn);
        }
        FormValidationSupport.afterFormWrite(p, model, ownerFqn + ".Form." + name);
        r.applied = true;
        r.message = "created form " + ownerFqn + ".Form." + name + " [" + type.name() + "]"
                + ((exportedOwner && exportedForm && exportedSettings)
                        ? " (serialized: owner .mdo + Form.form"
                                + (r.modulePath != null ? " + Module.bsl" : "")
                                + (!createdSettingsFqns.isEmpty() ? " + ListSettings.dcss" : "") + ")"
                        : " - WARNING: created in-memory but forceExport incomplete (owner=" + exportedOwner
                                + ", form=" + exportedForm
                                + (!createdSettingsFqns.isEmpty() ? ", listSettings=" + exportedSettings : "") + ")");
        return r;
    }

    /**
     * Materialise the form module from the generator. Returns the workspace-relative path, or
     * {@code null} when the generator supplies no module for this form type.
     */
    private String writeFormModule(IProject project, IBmModel model, String ownerFqn, String formName,
            String featureName, IFormGenerator generator, FormType type, ScriptVariant scriptVariant,
            String languageCode, Version version) throws Exception {
        Supplier<InputStream> content =
                generator.generateModuleContent(type, scriptVariant, languageCode, version);
        Supplier<InputStream> effectiveContent = content != null
                ? content
                : () -> new java.io.ByteArrayInputStream(new byte[0]);
        IProjectFileSystemSupportProvider provider = fileSystemSupportProvider();
        if (provider == null) {
            throw new IllegalStateException("project file-system support unavailable");
        }
        IProjectFileSystemSupport support = provider.getProjectFileSystemSupport(project);
        final IFile[] target = {null};
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.addForm.modulePath") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                EObject owner = tx.getTopObjectByFqn(ownerFqn);
                EReference feat = findFormsFeature(owner.eClass());
                for (BasicForm bf : formsOf(owner, feat)) {
                    if (formName.equals(bf.getName())) {
                        target[0] = support.getFile(bf, MdClassPackage.Literals.ABSTRACT_FORM__MODULE);
                        break;
                    }
                }
                return null;
            }
        });
        IFile file = target[0];
        if (file == null) {
            throw new IllegalStateException("could not resolve the module file for form " + formName);
        }
        IProgressMonitor monitor = new NullProgressMonitor();
        createParentFolders(file);
        try (InputStream in = effectiveContent.get()) {
            if (file.exists()) {
                file.setContents(in, true, true, monitor);
            } else {
                file.create(in, true, monitor);
            }
        }
        return file.getProjectRelativePath().toString();
    }

    /** Generate and attach the Form content of a newly created CommonForm inside an import transaction. */
    static String attachNewCommonForm(IBmTransaction tx, MdObject config, BasicForm commonForm,
            IProject project, Version version) {
        IFormGenerator generator = formGenerator();
        if (generator == null) {
            throw new IllegalStateException("form generator unavailable (EDT form plugin not active)");
        }
        ITopObjectFqnGenerator fqnGenerator = topObjectFqnGenerator();
        if (fqnGenerator == null) {
            throw new IllegalStateException("top object FQN generator unavailable (EDT core plugin not active)");
        }
        FormWriteGateway helper = new FormWriteGateway();
        ScriptVariant scriptVariant = helper.scriptVariantOf(project);
        String languageCode = helper.editingLanguageCode(project);
        Form form = generator.generateForm(config, commonForm, FormType.GENERIC, scriptVariant,
                languageCode, version, null, Integer.valueOf(1), interfaceCompatibilityMode(tx));
        if (form == null) {
            throw new IllegalStateException("form generator produced no content for CommonForm");
        }
        form.setMdForm(commonForm);
        String formFqn = fqnGenerator.generateExternalPropertyFqn(commonForm,
                MdClassPackage.Literals.BASIC_FORM__FORM);
        tx.attachTopObject((IBmObject) form, formFqn);
        return formFqn;
    }

    /** Materialise the Module.bsl of a newly created CommonForm from the form generator, if any. */
    static String writeCommonFormModule(IProject project, IBmModel model, String commonFormFqn,
            Version version) throws Exception {
        IFormGenerator generator = formGenerator();
        if (generator == null) return null;
        FormWriteGateway helper = new FormWriteGateway();
        Supplier<InputStream> content = generator.generateModuleContent(
                FormType.GENERIC, helper.scriptVariantOf(project), helper.editingLanguageCode(project), version);
        if (content == null) return null;
        IProjectFileSystemSupportProvider provider = helper.fileSystemSupportProvider();
        if (provider == null) {
            throw new IllegalStateException("project file-system support unavailable");
        }
        IProjectFileSystemSupport support = provider.getProjectFileSystemSupport(project);
        final IFile[] target = {null};
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.createCommonForm.modulePath") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                EObject obj = tx.getTopObjectByFqn(commonFormFqn);
                if (obj instanceof BasicForm bf) {
                    target[0] = support.getFile(bf, MdClassPackage.Literals.ABSTRACT_FORM__MODULE);
                }
                return null;
            }
        });
        IFile file = target[0];
        if (file == null) return null;
        IProgressMonitor monitor = new NullProgressMonitor();
        createParentFolders(file);
        try (InputStream in = content.get()) {
            if (file.exists()) file.setContents(in, true, true, monitor);
            else file.create(in, true, monitor);
        }
        return file.getProjectRelativePath().toString();
    }

    /** Create every missing folder above {@code file} (EDT's FileUtil equivalent, kept dependency-free). */
    static void createParentFolders(IFile file) throws Exception {
        IContainer parent = file.getParent();
        List<IFolder> missing = new ArrayList<>();
        while (parent instanceof IFolder && !parent.exists()) {
            missing.add(0, (IFolder) parent);
            parent = parent.getParent();
        }
        for (IFolder folder : missing) {
            folder.create(true, true, new NullProgressMonitor());
        }
    }

    /**
     * The default field set EDT's wizard pre-selects for this owner and form kind. Best-effort: a null
     * result is legal and simply means "generator decides".
     */
    private FormFieldInfo generatorFields(MdObject owner, FormType type, ScriptVariant scriptVariant,
            Version version) {
        try {
            IFormFieldGenerator fieldGenerator = formFieldGenerator();
            return (fieldGenerator == null) ? null
                    : fieldGenerator.getFormGeneratorFields(owner, type, scriptVariant, version);
        } catch (RuntimeException ignored) {
            return null;
        }
    }

    /**
     * Keep the reference available to handlers even when its technical column is hidden.
     * EDT stores this override on the dynamic-list attribute, using a full data path.
     */
    static void ensureListReference(Form form, java.util.function.BiFunction<Table, DataPath, FormField> addColumn) {
        FormAttribute list = form.getAttributes().stream()
                .filter(attribute -> attribute.isMain() && attribute.getExtInfo() instanceof DynamicListExtInfo)
                .findFirst().orElseThrow(() -> new IllegalStateException("generated form has no main dynamic list"));
        List<String> listPath = List.of(list.getName());
        List<String> refPath = List.of(list.getName(), "Ref");
        List<String> refPathRu = List.of(list.getName(), "Ссылка");
        var contents = form.eAllContents();
        while (contents.hasNext()) {
            EObject object = contents.next();
            if (!(object instanceof Table table) || table.getDataPath() == null
                    || !table.getDataPath().getSegments().equals(listPath)) {
                continue;
            }
            FormField column = table.getItems().stream()
                    .filter(FormField.class::isInstance).map(FormField.class::cast)
                    .filter(field -> matchesListReference(field.getDataPath(), refPath, refPathRu))
                    .findFirst().orElse(null);
            if (column == null) {
                column = addColumn.apply(table, dataPathOf(String.join(".", refPath)));
                if (column == null) {
                    throw new IllegalStateException("EDT did not add the list reference column");
                }
            }
            Visible visibility = (Visible) column;
            visibility.setVisible(false);
            visibility.setUserVisible(adjustable(false));
            if (list.getNotDefaultUseAlwaysAttributes().stream()
                    .noneMatch(path -> matchesListReference(path, refPath, refPathRu))) {
                list.getNotDefaultUseAlwaysAttributes().add(dataPathOf(String.join(".", refPath)));
            }
            return;
        }
        throw new IllegalStateException("generated form has no table bound to its main dynamic list");
    }

    private static boolean matchesListReference(AbstractDataPath path, List<String> refPath, List<String> refPathRu) {
        return path != null && (path.getSegments().equals(refPath) || path.getSegments().equals(refPathRu));
    }

    /** The configuration's interface compatibility mode, defaulting to Taxi for standalone projects. */
    private static InterfaceCompatibilityMode interfaceCompatibilityMode(IBmTransaction tx) {
        try {
            EObject config = tx.getTopObjectByFqn("Configuration");
            if (config instanceof Configuration) {
                InterfaceCompatibilityMode mode = ((Configuration) config).getInterfaceCompatibilityMode();
                if (mode != null) {
                    return mode;
                }
            }
        } catch (RuntimeException ignored) {
            // external object projects have no Configuration - fall through to the default
        }
        return InterfaceCompatibilityMode.TAXI;
    }

    /** Resolve the explicit default slot before creating a form. */
    private static EReference defaultFormFeature(EClass owner, FormType type) {
        String slot;
        switch (type) {
            case OBJECT: slot = "defaultObjectForm"; break;
            case FOLDER: slot = "defaultFolderForm"; break;
            case LIST: slot = "defaultListForm"; break;
            case CHOICE: slot = "defaultChoiceForm"; break;
            case FOLDER_CHOICE: slot = "defaultFolderChoiceForm"; break;
            case RECORD: slot = "defaultRecordForm"; break;
            case RECORD_SET: slot = "defaultRecordSetForm"; break;
            case REPORT_SETTINGS: slot = "defaultSettingsForm"; break;
            case REPORT_VARIANT: slot = "defaultVariantForm"; break;
            case REPORT: case GENERIC: case CONSTANTS: slot = "defaultForm"; break;
            default: throw new IllegalArgumentException("no default form slot for " + type);
        }
        EStructuralFeature feature = owner.getEStructuralFeature(slot);
        if (feature == null && type == FormType.OBJECT) {
            feature = owner.getEStructuralFeature("defaultForm");
        }
        if (!(feature instanceof EReference) || feature.isMany()
                || ((EReference) feature).isContainment() || !feature.isChangeable()) {
            throw new IllegalArgumentException(owner.getName() + " has no default slot for " + type);
        }
        return (EReference) feature;
    }

    private static void setDefaultForm(EObject owner, BasicForm form, FormType type) {
        EReference feature = defaultFormFeature(owner.eClass(), type);
        if (!feature.getEReferenceType().isSuperTypeOf(form.eClass())) {
            throw new IllegalArgumentException("the form does not fit " + feature.getName());
        }
        owner.eSet(feature, form);
        if (owner.eGet(feature) != form) {
            throw new IllegalStateException("default form assignment was not retained: " + feature.getName());
        }
    }

    /**
     * The owner's containment list of forms. In EDT's mdclass model a form is owned by its metadata
     * object, so this is a containment reference whose type derives from {@code BasicForm}.
     */
    static EReference findFormsFeature(EClass ownerClass) {
        EClass basicForm = MdClassPackage.Literals.BASIC_FORM;
        EReference exact = null;
        for (EReference ref : ownerClass.getEAllReferences()) {
            if (!ref.isMany() || !ref.isContainment()) {
                continue;
            }
            EClass type = ref.getEReferenceType();
            if (type == null || !basicForm.isSuperTypeOf(type)) {
                continue;
            }
            if ("forms".equals(ref.getName())) {
                return ref;
            }
            if (exact == null) {
                exact = ref;
            }
        }
        return exact;
    }

    @SuppressWarnings("unchecked")
    static List<BasicForm> formsOf(EObject owner, EReference feature) {
        Object value = owner.eGet(feature);
        return (value instanceof List) ? (List<BasicForm>) value : new ArrayList<>();
    }

    /** Map the caller's form-kind argument onto {@link FormType}, or the owner default when absent. */
    private static FormType resolveFormType(String arg, String ownerEClass) {
        if (arg == null || arg.isBlank()) {
            FormType byOwner = DEFAULT_BY_OWNER.get(ownerEClass);
            return (byOwner != null) ? byOwner : FormType.GENERIC;
        }
        String key = arg.trim();
        for (FormType t : FormType.values()) {
            if (t.name().equalsIgnoreCase(key) || t.name().replace("_", "").equalsIgnoreCase(key)) {
                return t;
            }
        }
        return RU_FORM_TYPES.get(key.toLowerCase(Locale.ROOT).replace(" ", ""));
    }

    private static ScriptVariant scriptVariantOf(IProject project) {
        try {
            IV8ProjectManager pm = ServiceAccess.get(IV8ProjectManager.class);
            IV8Project v8 = (pm == null) ? null : pm.getProject(project);
            ScriptVariant variant = (v8 == null) ? null : v8.getScriptVariant();
            if (variant != null) {
                return variant;
            }
        } catch (RuntimeException ignored) {
            // fall through to the Russian default used across 1C projects
        }
        return ScriptVariant.RUSSIAN;
    }

    static String editingLanguageCode(IProject project) {
        try {
            IEditingLanguageManager mgr = coreService(IEditingLanguageManager.class);
            String code = (mgr == null) ? null : mgr.getEditingLanguageCode(project);
            if (code != null && !code.isBlank()) {
                return code;
            }
        } catch (RuntimeException ignored) {
            // fall through
        }
        return "ru";
    }

    static IProjectFileSystemSupportProvider fileSystemSupportProvider() {
        return coreService(IProjectFileSystemSupportProvider.class);
    }

    static ITopObjectFqnGenerator topObjectFqnGenerator() {
        return coreService(ITopObjectFqnGenerator.class);
    }

    /**
     * A service of EDT's core plugin: registered ones come from {@code ServiceAccess}, plain Guice
     * bindings only from the plugin's own injector - try both, in that order.
     */
    static <T> T coreService(Class<T> type) {
        try {
            T viaService = ServiceAccess.get(type);
            if (viaService != null) {
                return viaService;
            }
        } catch (RuntimeException ignored) {
            // not a registered service - fall back to the injector
        }
        Injector injector = pluginInjector("com._1c.g5.v8.dt.core", "com._1c.g5.v8.dt.internal.core.V8CorePlugin");
        try {
            return (injector == null) ? null : injector.getInstance(type);
        } catch (RuntimeException e) {
            return null;
        }
    }

    private static IFormGenerator formGenerator() {
        Injector injector = formInjector();
        try {
            return (injector == null) ? null : injector.getInstance(IFormGenerator.class);
        } catch (RuntimeException e) {
            return null;
        }
    }

    private static IFormFieldGenerator formFieldGenerator() {
        Injector injector = formInjector();
        try {
            return (injector == null) ? null : injector.getInstance(IFormFieldGenerator.class);
        } catch (RuntimeException e) {
            return null;
        }
    }

    static Injector formInjector() {
        return pluginInjector("com._1c.g5.v8.dt.form", "com._1c.g5.v8.dt.internal.form.FormPlugin");
    }

    static IModelObjectFactory modelObjectFactory() {
        Injector injector = pluginInjector("com._1c.g5.v8.dt.md", "com._1c.g5.v8.dt.md.MdPlugin");
        try {
            return (injector == null) ? null : injector.getInstance(IModelObjectFactory.class);
        } catch (RuntimeException e) {
            return null;
        }
    }

    /**
     * A bundle's Guice injector, reached through its plugin class by reflection. The plugin classes sit
     * in internal packages, so we never compile against them - the same containment rule the BSL/QL
     * language injectors follow.
     */
    private static Injector pluginInjector(String bundleId, String pluginClass) {
        try {
            Bundle bundle = Platform.getBundle(bundleId);
            if (bundle == null) {
                return null;
            }
            Class<?> cls = bundle.loadClass(pluginClass);
            Object plugin = cls.getMethod("getDefault").invoke(null);
            if (plugin == null) {
                return null;
            }
            return (Injector) cls.getMethod("getInjector").invoke(plugin);
        } catch (Exception e) {
            return null;
        }
    }

    // ---- Form members: attributes and commands (add / modify / remove) ---------------------------

    /** Outcome shared by the six form-member operations. */
    /** What registering a form event handler decided and did. */
    public static final class FormHandlerResult {
        public boolean ok;
        public boolean applied;
        public String projectName;
        public String formFqn;
        public String owner;            // the item the handler sits on; null = the form itself
        public String event;            // the event as the platform names it in English
        public String eventRu;
        public String handler;          // the procedure that will be called
        public String callType;         // extension callType (Before / After / Override / ChangeAndValidate)
        public String baseHandler;      // handler registered on the base form (adopted forms)
        public String signature;        // handler(parameters), as written into the module
        public String directive;        // &НаКлиенте / &НаСервере, decided by the event
        public boolean formFound;
        public boolean ownerFound;
        public Boolean eventKnown;      // the event is one this owner allows
        public Boolean eventFree;       // add: no conflicting handler is registered for it yet
        public Boolean present;         // remove: a matching handler is registered
        public String existingHandler;  // the procedure already handling it
        public String modulePath;       // where the stub landed
        public Boolean methodRemoved;   // remove: whether the orphan procedure was deleted from the form module
        public String plan;
        public String warning;
        public String message;
        public final List<String> events = new ArrayList<>();      // what this owner allows
        public final List<String> parameters = new ArrayList<>();  // the complete handler signature
        public final List<String> items = new ArrayList<>();       // the form items, when one was missed
        public final List<FormHandlerEdits.Candidate> candidates = new ArrayList<>(); // remove: ambiguous/registered handlers
    }

    public static final class FormMemberResult {
        public boolean ok;
        public boolean applied;
        public String projectName;
        public String formFqn;
        public String member;          // attribute | command | parameter
        public String name;
        public String columnOf;        // set when the attribute is a column of a value-table attribute
        public String type;            // attributes: the resolved value type
        public Integer id;             // id the form assigned
        public boolean formFound;
        public boolean ownerMissing;   // columnOf named an attribute the form does not have
        public boolean nameValid;
        public Boolean nameAvailable;  // add: the name is free
        public Boolean present;        // modify / remove: the member exists
        public String handler;         // commands
        public String modulePath;      // commands: where the handler stub landed
        public String plan;
        public String warning;
        public String hint;
        public String message;
        public Map<String, Object> properties = new LinkedHashMap<>();
        public final List<String> members = new ArrayList<>();     // what the form carries now
        public final List<String> boundItems = new ArrayList<>();  // remove: items still bound to it
    }

    /** Optional settings for creating a {@code DynamicList} form attribute. */
    public record DynamicListOptions(
            String mainTable,
            Boolean customQuery,
            String queryText,
            Boolean autoSaveUserSettings,
            List<String> useAlways) {

        public static final DynamicListOptions EMPTY = new DynamicListOptions(null, null, null, null, null);

        public DynamicListOptions(String mainTable, Boolean customQuery, String queryText,
                Boolean autoSaveUserSettings) {
            this(mainTable, customQuery, queryText, autoSaveUserSettings, null);
        }

        public boolean hasAny() {
            return mainTable != null || customQuery != null || queryText != null
                    || autoSaveUserSettings != null || useAlways != null;
        }
    }

    /**
     * Fill checking and saved-in-settings paths of a form attribute. A {@code null} member leaves the
     * property as it is; an empty {@code settingsSavedData} clears the paths.
     */
    public record AttributeOptions(String fillChecking, List<String> settingsSavedData) {

        public static final AttributeOptions EMPTY = new AttributeOptions(null, null);

        public boolean hasAny() {
            return fillChecking != null || settingsSavedData != null;
        }
    }

    /** The fill checking value named by its literal or name ({@code ShowError}, {@code DontCheck}). */
    static FillChecking fillCheckingOf(String raw) {
        String text = raw == null ? "" : raw.trim();
        List<String> literals = new ArrayList<>();
        for (FillChecking value : FillChecking.VALUES) {
            if (value.getLiteral().equalsIgnoreCase(text) || value.getName().equalsIgnoreCase(text)
                    || value.name().equalsIgnoreCase(text)) {
                return value;
            }
            literals.add(value.getLiteral());
        }
        throw new IllegalArgumentException(AllowedValues.unknownValue("fillChecking", raw, literals));
    }

    /**
     * Why paths saved in settings stay unused on this form, or {@code null}: the platform keeps them only
     * while the form saves its data in settings, automatically or through the list of settings.
     */
    static String settingsSavingProblem(Form form) {
        if (form == null || form.getAutoSaveDataInSettings() == AutoSaveFormDataInSettings.USE
                || form.getSaveDataInSettings() == SaveFormDataInSettings.USE_LIST) {
            return null;
        }
        return "the form saves no data in settings (autoSaveDataInSettings and saveDataInSettings are "
                + "DontUse), so the platform keeps nothing for these paths until edt_modify_object sets "
                + "autoSaveDataInSettings=Use or saveDataInSettings=UseList on the form";
    }

    /**
     * Add an attribute to a managed form.
     *
     * @param formFqn  form FQN, e.g. {@code Catalog.Контрагенты.Form.ФормаЭлемента}
     * @param typeSpec value type, e.g. {@code Строка(150)}, {@code Число(15, 2)},
     *                 {@code СправочникСсылка.Контрагенты}, or a comma-separated composite
     */
    public FormMemberResult addFormAttribute(String projectName, String formFqn, String name,
            String typeSpec, String titleRu, String columnOf, boolean apply) {
        return addFormAttribute(projectName, formFqn, name, typeSpec, titleRu, false, columnOf,
                DynamicListOptions.EMPTY, apply);
    }

    public FormMemberResult addFormAttribute(String projectName, String formFqn, String name,
            String typeSpec, String titleRu, boolean main, String columnOf, boolean apply) {
        return addFormAttribute(projectName, formFqn, name, typeSpec, titleRu, main, columnOf,
                DynamicListOptions.EMPTY, apply);
    }

    public FormMemberResult addFormAttribute(String projectName, String formFqn, String name,
            String typeSpec, String titleRu, boolean main, String columnOf,
            DynamicListOptions dynamicList, boolean apply) {
        return addFormAttribute(projectName, formFqn, name, typeSpec, titleRu, main, columnOf, dynamicList,
                AttributeOptions.EMPTY, apply);
    }

    public FormMemberResult addFormAttribute(String projectName, String formFqn, String name,
            String typeSpec, String titleRu, boolean main, String columnOf,
            DynamicListOptions dynamicList, AttributeOptions attributeOptions, boolean apply) {
        FormMemberResult r = newResult(projectName, formFqn, name, "attribute");
        r.columnOf = columnOf;
        DynamicListOptions dl = dynamicList == null ? DynamicListOptions.EMPTY : dynamicList;
        AttributeOptions options = attributeOptions == null ? AttributeOptions.EMPTY : attributeOptions;
        IProject p = validateBasics(r, projectName, name);
        if (p == null) {
            return r;
        }
        if (typeSpec == null || typeSpec.isBlank()) {
            r.message = "type is required, e.g. Строка(150) or СправочникСсылка.Контрагенты";
            return r;
        }
        final FillChecking fillChecking;
        final List<String> settingsSavedData;
        try {
            fillChecking = options.fillChecking() == null ? null : fillCheckingOf(options.fillChecking());
            settingsSavedData = settingsSavedPaths(name, columnOf, options.settingsSavedData());
        } catch (IllegalArgumentException invalid) {
            r.message = invalid.getMessage();
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }
        inspectForm(model, r, formFqn, name, true, columnOf);
        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        if (r.ownerMissing) {
            r.message = "the form has no attribute \"" + columnOf + "\" to hold columns";
            return r;
        }
        final boolean asColumn = columnOf != null && !columnOf.isBlank();
        if (main && asColumn) {
            r.message = "main applies to a form attribute, not to a column";
            return r;
        }
        final boolean isDynamicList = isDynamicListType(typeSpec);
        String dlIssue = dynamicListOptionsProblem(dl, isDynamicList, asColumn);
        if (dlIssue != null) {
            r.message = dlIssue;
            return r;
        }
        final Function<String, EObject> baseReference = baseTypeResolver(p, mm);
        String typeIssue = typeProblem(model, typeSpec, GatewaySupport.projectVersion(p), baseReference);
        final String[] resolvedMainTableName = {null};
        if (typeIssue == null && isDynamicList && !asColumn && dl.mainTable() != null) {
            typeIssue = model.executeReadonlyTask(new AbstractBmTask<String>("edt-bridge.addFormAttribute.mainTable") {
                @Override
                public String execute(IBmTransaction tx, IProgressMonitor monitor) {
                    try {
                        DbViewDef table = resolveMainTable(tx, dl.mainTable(), baseReference);
                        resolvedMainTableName[0] = table.getName();
                        return null;
                    } catch (RuntimeException ex) {
                        return ex instanceof IllegalArgumentException ? ex.getMessage()
                                : GatewaySupport.describeCause(ex);
                    }
                }
            });
        }
        r.ok = Boolean.TRUE.equals(r.nameAvailable) && typeIssue == null;
        r.type = typeSpec;
        if (main) {
            r.properties.put("main", Boolean.TRUE);
        }
        final boolean hasQueryText = dl.queryText() != null && !dl.queryText().isBlank();
        final boolean effectiveCustomQuery = Boolean.TRUE.equals(dl.customQuery()) || hasQueryText;
        final boolean effectiveAutoSave = dl.autoSaveUserSettings() == null
                || dl.autoSaveUserSettings().booleanValue();
        final List<String> normalizedUseAlways = (isDynamicList && !asColumn && dl.useAlways() != null)
                ? FormPropertyValues.normalizeUseAlwaysPaths(name, dl.useAlways()) : null;
        if (isDynamicList && !asColumn) {
            if (dl.mainTable() != null) {
                r.properties.put("mainTable", resolvedMainTableName[0] != null
                        ? resolvedMainTableName[0]
                        : GatewaySupport.normalizeOwnerFqn(dl.mainTable().trim()));
            }
            r.properties.put("customQuery", Boolean.valueOf(effectiveCustomQuery));
            r.properties.put("autoSaveUserSettings", Boolean.valueOf(effectiveAutoSave));
            if (hasQueryText) {
                r.properties.put("queryTextLength", Integer.valueOf(dl.queryText().length()));
            }
            if (normalizedUseAlways != null) {
                r.properties.put("useAlways", normalizedUseAlways);
            }
            r.properties.put("listSettings", "Attributes/" + name + "/ExtInfo/ListSettings.dcss");
        }
        r.plan = "Add " + (asColumn ? "column \"" + name + "\" of " + columnOf
                : (main ? "main attribute \"" : "attribute \"") + name + "\"")
                + " : " + typeSpec + " to " + formFqn
                + (isDynamicList && !asColumn
                        ? (dl.mainTable() != null ? " (mainTable=" + r.properties.get("mainTable")
                                + (effectiveCustomQuery ? ", customQuery=true" : "") + ", with ListSettings.dcss)"
                                : (effectiveCustomQuery ? " (customQuery=true, with ListSettings.dcss)"
                                        : " (with ListSettings.dcss)"))
                        : "")
                + (fillChecking != null ? ", fillChecking=" + fillChecking.getLiteral() : "")
                + (settingsSavedData != null ? ", settingsSavedData=" + settingsSavedData : "");
        if (r.ok) {
            noteAttributeOptions(r, model, formFqn, fillChecking, settingsSavedData);
        }
        if (!Boolean.TRUE.equals(r.nameAvailable)) {
            r.message = (asColumn ? "the attribute \"" + columnOf + "\" already has a column named \""
                    : "the form already has an attribute named \"") + name + "\"";
        } else if (typeIssue != null) {
            r.message = typeIssue;
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = r.message + " - apply refused (nothing written).";
            return r;
        }
        String editorProblem = FormIdentifiersGateway.editorProblem(model, formFqn);
        if (editorProblem != null) {
            r.ok = false;
            r.message = editorProblem;
            return r;
        }
        final ITopObjectFqnGenerator fqnGenerator = (isDynamicList && !asColumn) ? topObjectFqnGenerator() : null;
        if (isDynamicList && !asColumn && fqnGenerator == null) {
            r.ok = false;
            r.message = "top object FQN generator unavailable (EDT core plugin not active)";
            return r;
        }
        final Version version = GatewaySupport.projectVersion(p);
        final MetadataWriteGateway types = new MetadataWriteGateway();
        final String[] failure = {null};
        final String[] createdSettingsFqn = {null};
        final String beforeFormHash = FormFileSync.hashDiskFile(FormFileSync.resolveFormFile(model, formFqn));
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.addFormAttribute.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    if (form == null) {
                        failure[0] = "the form disappeared between validation and apply";
                        return null;
                    }
                    TypeDescription td = types.typeDescriptionFor(tx, typeSpec, version, true, baseReference);
                    if (td == null) {
                        failure[0] = "type does not parse: \"" + typeSpec + "\"";
                        return null;
                    }
                    DbViewDef resolvedMainTable = (isDynamicList && !asColumn && dl.mainTable() != null)
                            ? resolveMainTable(tx, dl.mainTable(), baseReference) : null;
                    AbstractFormAttribute attribute = null;
                    if (asColumn) {
                        FormAttribute owner = findAttribute(form, columnOf);
                        if (owner == null) {
                            failure[0] = "the owning attribute disappeared: " + columnOf;
                            return null;
                        }
                        markAdoptedForExtension(form, owner);
                        if (owner.getExtInfo() instanceof DynamicListExtInfo extInfo) {
                            // DynamicList attributes cannot carry FormAttributeColumn (<columns>):
                            // EDT flags SU121 and ibcmd config import rejects DynamicList data paths.
                            // Store the field in DynamicListExtInfo.fields with its valueType instead.
                            DynamicListSettingsEdits.ensureField(extInfo, name, titleRu, td);
                            return null;
                        }
                        FormAttributeColumn column = FormFactory.eINSTANCE.createFormAttributeColumn();
                        owner.getColumns().add(column);
                        attribute = column;
                    } else {
                        FormAttribute plain = FormFactory.eINSTANCE.createFormAttribute();
                        form.getAttributes().add(plain);
                        attribute = plain;
                    }
                    attribute.setName(name);
                    FormIdentifierService.INSTANCE.clearCaches(form);
                    attribute.setId(FormIdentifierService.INSTANCE.getNextAttributeId(form));
                    attribute.setValueType(td);
                    attribute.setView(adjustable(true));
                    attribute.setEdit(adjustable(true));
                    if (main && attribute instanceof FormAttribute formAttribute) {
                        formAttribute.setMain(true);
                    }
                    if (titleRu != null && !titleRu.isBlank()) {
                        attribute.getTitle().put("ru", titleRu);
                    }
                    applyAttributeOptions(attribute, fillChecking, settingsSavedData);
                    if (isDynamicList && !asColumn && attribute instanceof FormAttribute formAttribute) {
                        DynamicListExtInfo extInfo = FormFactory.eINSTANCE.createDynamicListExtInfo();
                        populateDynamicListExtInfo(extInfo, resolvedMainTable, effectiveCustomQuery,
                                dl.queryText(), effectiveAutoSave);
                        formAttribute.setExtInfo(extInfo);
                        if (normalizedUseAlways != null) {
                            replaceUseAlways(formAttribute, normalizedUseAlways);
                        }
                        createdSettingsFqn[0] = attachListSettings(tx, extInfo, fqnGenerator);
                    }
                    r.id = Integer.valueOf(attribute.getId());
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        List<String> expectedTokens = new ArrayList<>();
        expectedTokens.add(name);
        if (isDynamicList && !asColumn && dl.queryText() != null && !dl.queryText().isBlank()) {
            String anchor = queryAnchorToken(dl.queryText());
            if (anchor != null) expectedTokens.add(anchor);
        }
        finish(r, p, mm, model, formFqn, "added attribute \"" + name + "\" to ", beforeFormHash, expectedTokens,
                createdSettingsFqn[0]);
        return r;
    }

    /**
     * Add a parameter ({@link FormParameter}) to a managed form.
     *
     * @param formFqn      form FQN, e.g. {@code Catalog.Контрагенты.Form.ФормаЭлемента}
     * @param name         new parameter name (a valid 1C identifier)
     * @param typeSpec     value type, same grammar as {@link #addFormAttribute}
     * @param keyParameter mark as a key parameter ({@code ПараметрКлюч})
     * @param comment      optional parameter comment
     * @param apply        {@code false} validates and returns the plan; {@code true} writes and serializes
     */
    public FormMemberResult addFormParameter(String projectName, String formFqn, String name,
            String typeSpec, boolean keyParameter, String comment, boolean apply) {
        FormMemberResult r = newResult(projectName, formFqn, name, "parameter");
        IProject p = validateBasics(r, projectName, name);
        if (p == null) {
            return r;
        }
        if (typeSpec == null || typeSpec.isBlank()) {
            r.message = "type is required, e.g. Строка(150) or СправочникСсылка.Контрагенты";
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }
        inspectFormParameters(model, r, formFqn, name);
        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        final Function<String, EObject> baseReference = baseTypeResolver(p, mm);
        String typeIssue = typeProblem(model, typeSpec, GatewaySupport.projectVersion(p), baseReference);
        r.ok = Boolean.TRUE.equals(r.nameAvailable) && typeIssue == null;
        r.type = typeSpec;
        if (keyParameter) {
            r.properties.put("keyParameter", Boolean.TRUE);
        }
        String cleanComment = (comment != null && !comment.isBlank()) ? comment : null;
        if (cleanComment != null) {
            r.properties.put("comment", cleanComment);
        }
        r.plan = "Add parameter \"" + name + "\" : " + typeSpec + " to " + formFqn
                + (keyParameter ? " (keyParameter=true)" : "");
        if (!Boolean.TRUE.equals(r.nameAvailable)) {
            r.message = "the form already has a parameter named \"" + name + "\"";
        } else if (typeIssue != null) {
            r.message = typeIssue;
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = r.message + " - apply refused (nothing written).";
            return r;
        }
        String editorProblem = FormIdentifiersGateway.editorProblem(model, formFqn);
        if (editorProblem != null) {
            r.ok = false;
            r.message = editorProblem;
            return r;
        }
        final Version version = GatewaySupport.projectVersion(p);
        final MetadataWriteGateway types = new MetadataWriteGateway();
        final String[] failure = {null};
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.addFormParameter.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    if (form == null) {
                        failure[0] = "the form disappeared between validation and apply";
                        return null;
                    }
                    TypeDescription td = types.typeDescriptionFor(tx, typeSpec, version, true, baseReference);
                    if (td == null) {
                        failure[0] = "type does not parse: \"" + typeSpec + "\"";
                        return null;
                    }
                    FormParameterEdits.addParameter(form, name, td, keyParameter, cleanComment);
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        finish(r, p, mm, model, formFqn, "added parameter \"" + name + "\" to ");
        return r;
    }

    /**
     * Change an existing form attribute's value type, title, main flag or DynamicList settings.
     * Renaming is deliberately not offered: item bindings address an attribute by name, so a rename
     * belongs to the refactoring engine rather than a property edit.
     */
    public FormMemberResult modifyFormAttribute(String projectName, String formFqn, String name,
            String typeSpec, String titleRu, Boolean main, String columnOf, boolean apply) {
        return modifyFormAttribute(projectName, formFqn, name, typeSpec, titleRu, main, columnOf,
                DynamicListOptions.EMPTY, null, apply);
    }

    public FormMemberResult modifyFormAttribute(String projectName, String formFqn, String name,
            String typeSpec, String titleRu, Boolean main, String columnOf, List<String> useAlways, boolean apply) {
        return modifyFormAttribute(projectName, formFqn, name, typeSpec, titleRu, main, columnOf,
                new DynamicListOptions(null, null, null, null, useAlways), null, AttributeOptions.EMPTY, apply);
    }

    public FormMemberResult modifyFormAttribute(String projectName, String formFqn, String name,
            String typeSpec, String titleRu, Boolean main, String columnOf, List<String> useAlways,
            AttributeOptions attributeOptions, boolean apply) {
        return modifyFormAttribute(projectName, formFqn, name, typeSpec, titleRu, main, columnOf,
                new DynamicListOptions(null, null, null, null, useAlways), null, attributeOptions, apply);
    }

    public FormMemberResult modifyFormAttribute(String projectName, String formFqn, String name,
            String typeSpec, String titleRu, Boolean main, String columnOf,
            DynamicListOptions dynamicList, Map<String, Object> listSettings, boolean apply) {
        return modifyFormAttribute(projectName, formFqn, name, typeSpec, titleRu, main, columnOf,
                dynamicList, listSettings, AttributeOptions.EMPTY, apply);
    }

    public FormMemberResult modifyFormAttribute(String projectName, String formFqn, String name,
            String typeSpec, String titleRu, Boolean main, String columnOf,
            DynamicListOptions dynamicList, Map<String, Object> listSettings,
            AttributeOptions attributeOptions, boolean apply) {
        FormMemberResult r = newResult(projectName, formFqn, name, "attribute");
        r.columnOf = columnOf;
        DynamicListOptions dl = dynamicList == null ? DynamicListOptions.EMPTY : dynamicList;
        AttributeOptions options = attributeOptions == null ? AttributeOptions.EMPTY : attributeOptions;
        IProject p = validateBasics(r, projectName, name);
        if (p == null) {
            return r;
        }
        boolean wantsType = typeSpec != null && !typeSpec.isBlank();
        boolean wantsTitle = titleRu != null;
        boolean wantsUseAlways = dl.useAlways() != null;
        boolean wantsListSettings = listSettings != null;
        boolean wantsDynamicList = dl.hasAny() || wantsListSettings;
        if (!wantsType && !wantsTitle && main == null && !wantsDynamicList && !options.hasAny()) {
            r.message = "nothing to change - pass at least one of type, titleRu, main, mainTable, "
                    + "customQuery, queryText, autoSaveUserSettings, useAlways, listSettings, fillChecking, "
                    + "settingsSavedData";
            return r;
        }
        final FillChecking fillChecking;
        final List<String> settingsSavedData;
        try {
            fillChecking = options.fillChecking() == null ? null : fillCheckingOf(options.fillChecking());
            settingsSavedData = settingsSavedPaths(name, columnOf, options.settingsSavedData());
        } catch (IllegalArgumentException invalid) {
            r.message = invalid.getMessage();
            return r;
        }
        boolean asColumn = columnOf != null && !columnOf.isBlank();
        if (wantsDynamicList && asColumn) {
            r.message = "mainTable, customQuery, queryText, autoSaveUserSettings, useAlways and listSettings "
                    + "apply to a DynamicList form attribute, not to a column";
            return r;
        }
        String dlIssue = dynamicListModifyProblem(dl);
        if (dlIssue != null) {
            r.message = dlIssue;
            return r;
        }
        final DynamicListSettingsEdits.Patch listSettingsPatch;
        if (wantsListSettings) {
            try {
                listSettingsPatch = DynamicListSettingsEdits.parse(listSettings);
            } catch (IllegalArgumentException invalid) {
                r.message = invalid.getMessage();
                return r;
            }
        } else {
            listSettingsPatch = DynamicListSettingsEdits.Patch.EMPTY;
        }
        final List<String> normalizedUseAlways;
        if (wantsUseAlways) {
            try {
                normalizedUseAlways = FormPropertyValues.normalizeUseAlwaysPaths(name, dl.useAlways());
            } catch (IllegalArgumentException invalid) {
                r.message = invalid.getMessage();
                return r;
            }
        } else {
            normalizedUseAlways = null;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }
        inspectForm(model, r, formFqn, name, true, columnOf);
        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        if (r.ownerMissing) {
            r.message = "the form has no attribute \"" + columnOf + "\" to hold columns";
            return r;
        }
        if (main != null && asColumn) {
            r.message = "main applies to a form attribute, not to a column";
            return r;
        }
        r.present = Boolean.valueOf(!Boolean.TRUE.equals(r.nameAvailable));
        final Function<String, EObject> baseReference = baseTypeResolver(p, mm);
        String typeIssue = wantsType
                ? typeProblem(model, typeSpec, GatewaySupport.projectVersion(p), baseReference) : null;
        final String[] resolvedMainTableName = {null};
        String dynamicListIssue = null;
        if (wantsDynamicList && typeIssue == null && Boolean.TRUE.equals(r.present)) {
            if (wantsType && !isDynamicListType(typeSpec)) {
                dynamicListIssue = "mainTable, customQuery, queryText, autoSaveUserSettings, useAlways and "
                        + "listSettings require a DynamicList attribute";
            } else {
                dynamicListIssue = model.executeReadonlyTask(new AbstractBmTask<String>("edt-bridge.modifyFormAttribute.dynamicList") {
                    @Override
                    public String execute(IBmTransaction tx, IProgressMonitor monitor) {
                        Form form = resolveForm(tx, formFqn);
                        FormAttribute attr = form == null ? null : findAttribute(form, name);
                        if (attr == null) {
                            return "the form has no attribute named \"" + name + "\"";
                        }
                        if (!(attr.getExtInfo() instanceof DynamicListExtInfo)
                                && !(wantsType && isDynamicListType(typeSpec))) {
                            return "DynamicList options require a DynamicList attribute (attribute \""
                                    + name + "\" is not a DynamicList)";
                        }
                        if (wantsListSettings && attr.getExtInfo() instanceof DynamicListExtInfo extInfo
                                && extInfo.getListSettings() != null && extInfo.getListSettings().eIsProxy()) {
                            return "ListSettings.dcss for attribute \"" + name
                                    + "\" is an unresolved proxy in EDT; refresh the project first";
                        }
                        if (dl.mainTable() != null && !dl.mainTable().isBlank()) {
                            try {
                                DbViewDef table = resolveMainTable(tx, dl.mainTable(), baseReference);
                                resolvedMainTableName[0] = table.getName();
                            } catch (RuntimeException ex) {
                                return ex instanceof IllegalArgumentException ? ex.getMessage()
                                        : GatewaySupport.describeCause(ex);
                            }
                        }
                        return null;
                    }
                });
            }
        }
        r.ok = Boolean.TRUE.equals(r.present) && typeIssue == null && dynamicListIssue == null;
        r.type = wantsType ? typeSpec : null;
        if (dl.mainTable() != null) {
            r.properties.put("mainTable", dl.mainTable().isEmpty() ? ""
                    : (resolvedMainTableName[0] != null ? resolvedMainTableName[0]
                            : GatewaySupport.normalizeOwnerFqn(dl.mainTable().trim())));
        }
        if (dl.customQuery() != null) {
            r.properties.put("customQuery", dl.customQuery());
        } else if (dl.queryText() != null && !dl.queryText().isBlank()) {
            r.properties.put("customQuery", Boolean.TRUE);
        }
        if (dl.queryText() != null) {
            r.properties.put("queryTextLength", Integer.valueOf(dl.queryText().length()));
        }
        if (dl.autoSaveUserSettings() != null) {
            r.properties.put("autoSaveUserSettings", dl.autoSaveUserSettings());
        }
        if (wantsUseAlways) {
            r.properties.put("useAlways", normalizedUseAlways);
        }
        if (wantsListSettings) {
            r.properties.put("listSettings", "Attributes/" + name + "/ExtInfo/ListSettings.dcss");
        }
        StringBuilder what = new StringBuilder();
        if (wantsType) {
            what.append(" type -> ").append(typeSpec);
        }
        if (wantsTitle) {
            what.append(" title -> \"").append(titleRu).append('"');
        }
        if (main != null) {
            what.append(" main -> ").append(main);
        }
        if (dl.mainTable() != null) {
            what.append(" mainTable -> ").append(dl.mainTable().isEmpty() ? "(cleared)" : r.properties.get("mainTable"));
        }
        if (dl.customQuery() != null || (dl.queryText() != null && !dl.queryText().isBlank())) {
            what.append(" customQuery -> ").append(r.properties.get("customQuery"));
        }
        if (dl.queryText() != null) {
            what.append(dl.queryText().isBlank() ? " queryText -> (cleared)"
                    : " queryText (" + dl.queryText().length() + " chars)");
        }
        if (dl.autoSaveUserSettings() != null) {
            what.append(" autoSaveUserSettings -> ").append(dl.autoSaveUserSettings());
        }
        if (wantsUseAlways) {
            what.append(" useAlways -> ").append(normalizedUseAlways);
        }
        if (wantsListSettings) {
            List<String> sections = new ArrayList<>();
            if (listSettingsPatch.order() != null) sections.add("order(" + listSettingsPatch.order().size() + ")");
            if (listSettingsPatch.filter() != null) sections.add("filter(" + listSettingsPatch.filter().size() + ")");
            what.append(" listSettings -> ").append(String.join(", ", sections));
        }
        if (fillChecking != null) {
            what.append(" fillChecking -> ").append(fillChecking.getLiteral());
        }
        if (settingsSavedData != null) {
            what.append(" settingsSavedData -> ").append(settingsSavedData);
        }
        r.plan = "Change attribute \"" + name + "\" of " + formFqn + ":" + what;
        if (r.ok) {
            noteAttributeOptions(r, model, formFqn, fillChecking, settingsSavedData);
        }
        if (!Boolean.TRUE.equals(r.present)) {
            r.message = "the form has no attribute named \"" + name + "\"";
        } else if (typeIssue != null) {
            r.message = typeIssue;
        } else if (dynamicListIssue != null) {
            r.message = dynamicListIssue;
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = r.message + " - apply refused (nothing written).";
            return r;
        }
        final Version version = GatewaySupport.projectVersion(p);
        final MetadataWriteGateway types = new MetadataWriteGateway();
        final ITopObjectFqnGenerator fqnGenerator = (wantsDynamicList || (wantsType && isDynamicListType(typeSpec)))
                ? topObjectFqnGenerator() : null;
        final String[] failure = {null};
        final String[] exportSettingsFqn = {null};
        final String beforeFormHash = FormFileSync.hashDiskFile(FormFileSync.resolveFormFile(model, formFqn));
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.modifyFormAttribute.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    if (form == null) {
                        failure[0] = "the form disappeared between validation and apply";
                        return null;
                    }
                    FormAttribute columnOwner = asColumn ? findAttribute(form, columnOf) : null;
                    AbstractFormAttribute attribute = findMember(form, columnOf, name);
                    if (asColumn && columnOwner != null
                            && columnOwner.getExtInfo() instanceof DynamicListExtInfo extInfo) {
                        markAdoptedForExtension(form, columnOwner);
                        TypeDescription td = null;
                        if (wantsType) {
                            td = types.typeDescriptionFor(tx, typeSpec, version, true, baseReference);
                            if (td == null) {
                                failure[0] = "type does not parse: \"" + typeSpec + "\"";
                                return null;
                            }
                        }
                        boolean updated = DynamicListSettingsEdits.updateField(
                                extInfo, name, titleRu, wantsTitle, td);
                        if (!updated && attribute == null) {
                            failure[0] = "the attribute disappeared between validation and apply";
                            return null;
                        }
                        if (!updated) {
                            String effectiveTitle = wantsTitle ? titleRu
                                    : (attribute.getTitle() == null ? null : attribute.getTitle().get("ru"));
                            DynamicListSettingsEdits.ensureField(extInfo, attribute.getName(), effectiveTitle, td);
                        }
                        if (attribute instanceof FormAttributeColumn) {
                            // Clean up legacy <columns> entries on DynamicList attributes so ibcmd accepts them.
                            columnOwner.getColumns().remove(attribute);
                        }
                        return null;
                    }
                    if (attribute == null) {
                        failure[0] = "the attribute disappeared between validation and apply";
                        return null;
                    }
                    if (attribute instanceof FormAttributeColumn) {
                        markAdoptedForExtension(form, columnOwner);
                    } else {
                        markAdoptedForExtension(form, attribute);
                    }
                    if (wantsType) {
                        TypeDescription td = types.typeDescriptionFor(tx, typeSpec, version, true, baseReference);
                        if (td == null) {
                            failure[0] = "type does not parse: \"" + typeSpec + "\"";
                            return null;
                        }
                        attribute.setValueType(td);
                    }
                    if (wantsTitle) {
                        if (titleRu.isBlank()) {
                            attribute.getTitle().removeKey("ru");
                        } else {
                            attribute.getTitle().put("ru", titleRu);
                        }
                    }
                    if (main != null && attribute instanceof FormAttribute) {
                        ((FormAttribute) attribute).setMain(main.booleanValue());
                    }
                    if (attribute instanceof FormAttribute formAttribute) {
                        if (wantsType && isDynamicListType(typeSpec)
                                && !(formAttribute.getExtInfo() instanceof DynamicListExtInfo)) {
                            DynamicListExtInfo created = FormFactory.eINSTANCE.createDynamicListExtInfo();
                            populateDynamicListExtInfo(created, null, false, null, true);
                            formAttribute.setExtInfo(created);
                        }
                        if (wantsDynamicList || (wantsType && isDynamicListType(typeSpec))) {
                            if (!(formAttribute.getExtInfo() instanceof DynamicListExtInfo extInfo)) {
                                failure[0] = "DynamicList options require a DynamicList attribute";
                                return null;
                            }
                            DbViewDef resolvedMainTable = (dl.mainTable() != null && !dl.mainTable().isBlank())
                                    ? resolveMainTable(tx, dl.mainTable(), baseReference) : null;
                            boolean clearMainTable = dl.mainTable() != null && dl.mainTable().isEmpty();
                            DynamicListSettingsEdits.applyDynamicListModify(extInfo, resolvedMainTable,
                                    clearMainTable, dl.customQuery(), dl.queryText(), dl.autoSaveUserSettings());
                            DynamicListSettingsEdits.syncColumnsToFields(
                                    formAttribute, extInfo, form.getBaseForm() != null);
                            if (wantsUseAlways) {
                                replaceUseAlways(formAttribute, normalizedUseAlways);
                            }
                            if (extInfo.getListSettings() == null && fqnGenerator != null) {
                                exportSettingsFqn[0] = attachListSettings(tx, extInfo, fqnGenerator);
                            }
                            if (!listSettingsPatch.isEmpty()) {
                                if (extInfo.getListSettings() == null || extInfo.getListSettings().eIsProxy()) {
                                    failure[0] = extInfo.getListSettings() == null
                                            ? "top object FQN generator unavailable (cannot initialize ListSettings.dcss)"
                                            : "ListSettings.dcss for attribute \"" + formAttribute.getName()
                                                    + "\" is an unresolved proxy in EDT";
                                    return null;
                                }
                                DynamicListSettingsEdits.apply(extInfo.getListSettings(), listSettingsPatch);
                                if (exportSettingsFqn[0] == null
                                        && extInfo.getListSettings() instanceof IBmObject settingsObj) {
                                    exportSettingsFqn[0] = settingsObj.bmGetFqn();
                                }
                            }
                            if (extInfo.getListSettings() != null && !extInfo.getListSettings().eIsProxy()) {
                                r.properties.put("listSettings",
                                        DynamicListSettingsEdits.summarize(formAttribute.getName(), extInfo.getListSettings()));
                            }
                        }
                    }
                    applyAttributeOptions(attribute, fillChecking, settingsSavedData);
                    r.id = Integer.valueOf(attribute.getId());
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        List<String> expectedTokens = new ArrayList<>();
        expectedTokens.add(name);
        if (dl != null && dl.queryText() != null && !dl.queryText().isBlank()) {
            String anchor = queryAnchorToken(dl.queryText());
            if (anchor != null) expectedTokens.add(anchor);
        }
        finish(r, p, mm, model, formFqn, "changed attribute \"" + name + "\" of ", beforeFormHash, expectedTokens,
                exportSettingsFqn[0]);
        return r;
    }

    /**
     * Remove a form attribute. Items bound to it are reported first: dropping an attribute that a field
     * still addresses leaves the form broken, so that needs {@code force}.
     */
    public FormMemberResult removeFormAttribute(String projectName, String formFqn, String name,
            String columnOf, boolean force, boolean apply) {
        FormMemberResult r = newResult(projectName, formFqn, name, "attribute");
        r.columnOf = columnOf;
        IProject p = validateBasics(r, projectName, name);
        if (p == null) {
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }
        inspectForm(model, r, formFqn, name, true, columnOf);
        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        if (r.ownerMissing) {
            r.message = "the form has no attribute \"" + columnOf + "\" to hold columns";
            return r;
        }
        r.present = Boolean.valueOf(!Boolean.TRUE.equals(r.nameAvailable));
        r.ok = Boolean.TRUE.equals(r.present);
        r.plan = "Remove " + (columnOf == null || columnOf.isBlank() ? "attribute \"" + name + "\""
                : "column \"" + name + "\" of " + columnOf) + " from " + formFqn
                + (r.boundItems.isEmpty() ? "" : " (" + r.boundItems.size() + " item(s) bound to it)");
        if (!r.ok) {
            r.message = "the form has no attribute named \"" + name + "\"";
        } else if (!r.boundItems.isEmpty()) {
            r.warning = "items still address this attribute: " + String.join(", ", r.boundItems)
                    + " - removing it leaves them dangling; force is required.";
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = r.message + " - apply refused (nothing removed).";
            return r;
        }
        if (!force) {
            r.ok = false;
            r.message = "removing a form attribute is destructive"
                    + (r.boundItems.isEmpty() ? "" : " and " + r.boundItems.size() + " item(s) address it")
                    + " - apply refused; pass force=true to perform it.";
            return r;
        }
        final String[] failure = {null};
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.removeFormAttribute.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    if (form == null) {
                        failure[0] = "the form disappeared between validation and apply";
                        return null;
                    }
                    boolean asColumn = columnOf != null && !columnOf.isBlank();
                    if (asColumn) {
                        FormAttribute owner = findAttribute(form, columnOf);
                        if (owner != null && owner.getExtInfo() instanceof DynamicListExtInfo extInfo) {
                            markAdoptedForExtension(form, owner);
                            boolean removedField = DynamicListSettingsEdits.removeField(extInfo, name);
                            AbstractFormAttribute legacyColumn = findMember(form, columnOf, name);
                            if (legacyColumn instanceof FormAttributeColumn) {
                                owner.getColumns().remove(legacyColumn);
                            }
                            if (!removedField && legacyColumn == null) {
                                failure[0] = "the attribute disappeared between validation and apply";
                            }
                            return null;
                        }
                    }
                    AbstractFormAttribute attribute = findMember(form, columnOf, name);
                    if (attribute == null) {
                        failure[0] = "the attribute disappeared between validation and apply";
                        return null;
                    }
                    if (attribute instanceof FormAttributeColumn) {
                        FormAttribute owner = findAttribute(form, columnOf);
                        markAdoptedForExtension(form, owner);
                        owner.getColumns().remove(attribute);
                    } else {
                        form.getAttributes().remove(attribute);
                    }
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        finish(r, p, mm, model, formFqn, "removed attribute \"" + name + "\" from ");
        return r;
    }

    /**
     * Add a command to a managed form. The command's action points at a handler procedure in the form
     * module; {@code createHandler} also writes that procedure's stub, creating the module when the
     * form has none yet.
     */
    public FormMemberResult addFormCommand(String projectName, String formFqn, String name,
            String titleRu, String toolTipRu, String handlerName, boolean createHandler, boolean apply) {
        return addFormCommand(projectName, formFqn, name, titleRu, toolTipRu, handlerName, createHandler,
                FormCommandEdits.Options.EMPTY, apply);
    }

    public FormMemberResult addFormCommand(String projectName, String formFqn, String name,
            String titleRu, String toolTipRu, String handlerName, boolean createHandler,
            FormCommandEdits.Options options, boolean apply) {
        FormCommandEdits.Options opts = options == null ? FormCommandEdits.Options.EMPTY : options;
        FormMemberResult r = newResult(projectName, formFqn, name, "command");
        IProject p = validateBasics(r, projectName, name);
        if (p == null) {
            return r;
        }
        final String handler = (handlerName == null || handlerName.isBlank()) ? name : handlerName;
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
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }
        inspectForm(model, r, formFqn, name, false, null);
        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        String optionIssue = validateCommandOptions(model, GatewaySupport.projectVersion(p), formFqn, opts);
        r.ok = Boolean.TRUE.equals(r.nameAvailable) && optionIssue == null;
        StringBuilder plan = new StringBuilder("Add command \"").append(name).append("\" to ")
                .append(formFqn).append(" with handler ").append(handler).append("()");
        if (optionIssue == null) {
            FormCommandEdits.appendPlan(plan, opts);
        }
        if (createHandler) {
            plan.append(" and write its stub into the form module");
        }
        r.plan = plan.toString();
        if (!Boolean.TRUE.equals(r.nameAvailable)) {
            r.message = "the form already has a command named \"" + name + "\"";
        } else if (optionIssue != null) {
            r.message = optionIssue;
            r.hint = validationHint(optionIssue);
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = r.message + " - apply refused (nothing written).";
            return r;
        }
        String editorProblem = FormIdentifiersGateway.editorProblem(model, formFqn);
        if (editorProblem != null) {
            r.ok = false;
            r.message = editorProblem;
            return r;
        }
        final Version version = GatewaySupport.projectVersion(p);
        final String[] failure = {null};
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.addFormCommand.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    if (form == null) {
                        failure[0] = "the form disappeared between validation and apply";
                        return null;
                    }
                    FormCommandEdits.validate(form, opts, raw -> FormPictures.reference(tx, raw, version));
                    FormCommand command = FormFactory.eINSTANCE.createFormCommand();
                    command.setName(name);
                    FormIdentifierService.INSTANCE.clearCaches(form);
                    command.setId(FormIdentifierService.INSTANCE.getNextCommandId(form));
                    if (titleRu != null && !titleRu.isBlank()) {
                        command.getTitle().put("ru", titleRu);
                    }
                    if (toolTipRu != null && !toolTipRu.isBlank()) {
                        command.getToolTip().put("ru", toolTipRu);
                    }
                    command.setUse(adjustable(true));
                    FormCommandHandlerContainer action =
                            FormFactory.eINSTANCE.createFormCommandHandlerContainer();
                    CommandHandler commandHandler = FormFactory.eINSTANCE.createCommandHandler();
                    commandHandler.setName(handler);
                    action.setHandler(commandHandler);
                    command.setAction(action);
                    FormCommandEdits.apply(form, command, opts, version,
                            raw -> FormPictures.reference(tx, raw, version));
                    form.getFormCommands().add(command);
                    r.id = Integer.valueOf(command.getId());
                    r.properties = FormCommandEdits.readProperties(form, command);
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        if (createHandler) {
            try {
                r.modulePath = writeHandlerStub(p, model, formFqn, handler);
            } catch (Exception ex) {
                r.warning = "command created, but its handler stub could not be written: "
                        + GatewaySupport.describeCause(ex);
            }
        }
        finish(r, p, mm, model, formFqn, "added command \"" + name + "\" to ");
        return r;
    }

    /**
     * Register an event handler on a managed form or on one of its items.
     *
     * <p>The procedure alone is not a handler: without a {@code handlers} entry in {@code Form.form}
     * naming the event, the platform never calls it, and validation says nothing about it - the
     * procedure just sits there. This is the entry the form editor writes when a person double-clicks
     * an event in the property sheet.
     *
     * <p>The events a form or an item allows are asked of EDT itself, so an unknown event is refused
     * with the list of the ones that ARE allowed. {@code createHandler} additionally writes the
     * procedure stub with the signature the event declares and the directive its environments imply.
     */
    public FormHandlerResult addFormHandler(String projectName, String formFqn, String itemName,
            String event, String handlerName, boolean createHandler, boolean apply) {
        return addFormHandler(projectName, formFqn, itemName, event, handlerName, null, createHandler, apply);
    }

    public FormHandlerResult addFormHandler(String projectName, String formFqn, String itemName,
            String event, String handlerName, String callTypeRaw, boolean createHandler, boolean apply) {
        FormHandlerResult r = new FormHandlerResult();
        r.projectName = projectName;
        r.formFqn = formFqn;
        r.owner = (itemName == null || itemName.isBlank()) ? null : itemName;
        r.event = event;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        if (formFqn == null || formFqn.isBlank()) {
            r.message = "formFqn is required, e.g. Catalog.Контрагенты.Form.ФормаЭлемента";
            return r;
        }
        if (event == null || event.isBlank()) {
            r.message = "event is required, e.g. OnCreateAtServer or ПриСозданииНаСервере";
            return r;
        }
        final ExtendedMethodCallType callType;
        try {
            callType = FormHandlerEdits.parseCallType(callTypeRaw);
        } catch (IllegalArgumentException invalid) {
            r.message = invalid.getMessage();
            return r;
        }
        r.callType = FormHandlerEdits.callTypeName(callType);
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }
        boolean russian = scriptVariantOf(p) == ScriptVariant.RUSSIAN;
        final String parentBase = parentBaseHandler(p, formFqn, r.owner, event);
        String[] namePrefix = {null};
        ExtendedMethodCallType[] effectiveCallTypeHolder = {callType};
        inspectHandlerTarget(model, r, formFqn, r.owner, event, callType, parentBase, russian,
                namePrefix, effectiveCallTypeHolder);
        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        if (!r.ownerFound) {
            r.message = "the form has no item named \"" + r.owner + "\"";
            return r;
        }
        if (r.eventKnown == null) {
            // The events could not be read at all; the inspection has said why.
            return r;
        }
        if (!r.eventKnown) {
            r.message = "the " + (r.owner == null ? "form" : "item \"" + r.owner + "\"")
                    + " has no event \"" + event + "\"; allowedEvents lists the " + r.events.size()
                    + " it allows";
            return r;
        }
        final ExtendedMethodCallType effectiveCallType = effectiveCallTypeHolder[0];
        r.callType = FormHandlerEdits.callTypeName(effectiveCallType);
        String handler = (handlerName == null || handlerName.isBlank())
                ? FormHandlerEdits.defaultHandlerName(r.owner, russian ? r.eventRu : r.event,
                        effectiveCallType, namePrefix[0], russian)
                : handlerName;
        if (!IDENT.matcher(handler).matches()) {
            r.message = "handler is not a valid 1C identifier: \"" + handler + "\"";
            return r;
        }
        r.handler = handler;
        r.signature = handler + "(" + String.join(", ", r.parameters) + ")";
        r.ok = Boolean.TRUE.equals(r.eventFree);
        String callTypeTag = r.callType == null ? "" : " (" + r.callType + ")";
        r.plan = "Register " + r.eventRu + callTypeTag + " on "
                + (r.owner == null ? formFqn : formFqn + " item \"" + r.owner + "\"")
                + " as " + r.signature
                + (createHandler ? " and write its stub into the form module" : "");
        if (!r.ok && (r.message == null || r.message.isBlank())) {
            r.message = "the event is already handled by " + r.existingHandler + "()";
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = r.message + " - apply refused (nothing written).";
            return r;
        }
        final String[] failure = {null};
        final String eventName = r.event;
        final String eventLabel = russian ? r.eventRu : r.event;
        final String owner = r.owner;
        String beforeFormHash = FormFileSync.hashDiskFile(FormFileSync.resolveFormFile(model, formFqn));
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.addFormHandler.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    if (form == null) {
                        failure[0] = "the form disappeared between validation and apply";
                        return null;
                    }
                    FormVisualEntity entity = handlerOwner(form, owner);
                    if (!(entity instanceof EventHandlerContainer)) {
                        failure[0] = "the item disappeared between validation and apply";
                        return null;
                    }
                    Event allowed = allowedEvent(entity, eventName);
                    if (allowed == null) {
                        failure[0] = "the event disappeared between validation and apply";
                        return null;
                    }
                    FormHandlerEdits.AddCheck check = FormHandlerEdits.checkAdd(form, entity,
                            eventName, eventLabel, callType, parentBase);
                    if (!check.ok()) {
                        failure[0] = check.message();
                        return null;
                    }
                    ExtendedMethodCallType appliedCallType = check.callTypeIgnored() ? null : callType;
                    EventHandler eventHandler = FormHandlerEdits.createHandler(allowed, handler, appliedCallType);
                    EventHandlerContainer targetContainer = FormHandlerEdits.targetContainer(
                            entity, ext -> extInfoAllowsEvent(ext, entity, eventName));
                    targetContainer.getHandlers().add(eventHandler);
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        if (createHandler) {
            try {
                String regionName = FormHandlerEdits.handlerRegionName(r.owner != null, false, russian);
                r.modulePath = writeHandlerStub(p, model, formFqn, handler, r.directive, r.parameters, regionName);
            } catch (Exception ex) {
                r.warning = appendWarning(r.warning, "the handler is registered, but its stub could not be written: "
                        + GatewaySupport.describeCause(ex));
            }
        }
        String topFqn = formTopFqn(model, formFqn);
        IDtProject dtProject = mm.getDtProject(model);
        boolean exported = dtProject != null && topFqn != null && mm.forceExport(dtProject, topFqn);
        List<String> requestedFqns = (topFqn != null && !topFqn.isBlank()) ? List.of(topFqn) : List.of();
        String verifyError = awaitAndVerifyFormExport(
                p, model, formFqn, requestedFqns, beforeFormHash, List.of());
        FormValidationSupport.afterFormWrite(p, model, formFqn);
        r.applied = true;
        if (verifyError != null) {
            r.ok = false;
            r.message = "registered " + r.eventRu + callTypeTag + " as " + r.signature + " on " + formFqn
                    + " - ERROR: in-memory edit did not persist to Form.form on disk (" + verifyError + ")";
            return r;
        }
        r.message = "registered " + r.eventRu + callTypeTag + " as " + r.signature + " on " + formFqn
                + (exported ? " (serialized to Form.form)"
                        : " - WARNING: committed in-memory but forceExport did not persist (Form.form "
                                + "unchanged)");
        return r;
    }

    /**
     * Remove a registered event handler entry from {@code Form.form} without modifying the form
     * module BSL. When several extending handlers share the same event (e.g. Before and After),
     * refuses with the list of candidates unless {@code handlerName} or {@code callTypeRaw} selects
     * a single one.
     */
    public FormHandlerResult removeFormHandler(String projectName, String formFqn, String itemName,
            String event, String handlerName, String callTypeRaw, boolean force, boolean apply) {
        return removeFormHandler(projectName, formFqn, itemName, event, handlerName, callTypeRaw, force, apply, false);
    }

    public FormHandlerResult removeFormHandler(String projectName, String formFqn, String itemName,
            String event, String handlerName, String callTypeRaw, boolean force, boolean apply,
            boolean removeMethod) {
        FormHandlerResult r = new FormHandlerResult();
        r.projectName = projectName;
        r.formFqn = formFqn;
        r.owner = (itemName == null || itemName.isBlank()) ? null : itemName;
        r.event = event;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        if (formFqn == null || formFqn.isBlank()) {
            r.message = "formFqn is required, e.g. Catalog.Контрагенты.Form.ФормаЭлемента";
            return r;
        }
        if (event == null || event.isBlank()) {
            r.message = "event is required, e.g. OnCreateAtServer or ПриСозданииНаСервере";
            return r;
        }
        final ExtendedMethodCallType callTypeFilter;
        try {
            callTypeFilter = FormHandlerEdits.parseCallType(callTypeRaw);
        } catch (IllegalArgumentException invalid) {
            r.message = invalid.getMessage();
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }
        boolean russian = scriptVariantOf(p) == ScriptVariant.RUSSIAN;
        final String parentBase = parentBaseHandler(p, formFqn, r.owner, event);
        final ExtendedMethodCallType[] matchedCallType = {null};
        inspectHandlerRemoval(model, r, formFqn, r.owner, event, handlerName, callTypeFilter,
                parentBase, russian, matchedCallType);
        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        if (!r.ownerFound) {
            r.message = "the form has no item named \"" + r.owner + "\"";
            return r;
        }
        if (r.eventKnown == null) {
            return r;
        }
        if (!r.eventKnown) {
            r.message = "the " + (r.owner == null ? "form" : "item \"" + r.owner + "\"")
                    + " has no event \"" + event + "\"; allowedEvents lists the " + r.events.size()
                    + " it allows";
            return r;
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = r.message + " - apply refused (nothing removed).";
            return r;
        }
        if (!force) {
            r.ok = false;
            r.message = "removing a form event handler is destructive - apply refused; pass force=true to perform it.";
            return r;
        }
        final String[] failure = {null};
        final String eventName = r.event;
        final String owner = r.owner;
        final String targetHandler = r.handler;
        final ExtendedMethodCallType targetCallType = matchedCallType[0];
        String beforeFormHash = FormFileSync.hashDiskFile(FormFileSync.resolveFormFile(model, formFqn));
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.removeFormHandler.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    if (form == null) {
                        failure[0] = "the form disappeared between validation and apply";
                        return null;
                    }
                    FormVisualEntity entity = handlerOwner(form, owner);
                    if (!(entity instanceof EventHandlerContainer container)) {
                        failure[0] = "the item disappeared between validation and apply";
                        return null;
                    }
                    FormHandlerEdits.RemovalMatch match = FormHandlerEdits.selectForRemoval(
                            container, eventName, targetHandler, targetCallType);
                    List<EventHandler> exact = new ArrayList<>();
                    for (EventHandler h : match.matches()) {
                        String ct = FormHandlerEdits.callTypeOf(h);
                        String expectedCt = FormHandlerEdits.callTypeName(targetCallType);
                        if (java.util.Objects.equals(ct, expectedCt)) {
                            exact.add(h);
                        }
                    }
                    if (exact.size() != 1) {
                        failure[0] = "the handler binding changed between validation and apply";
                        return null;
                    }
                    if (!FormHandlerEdits.removeHandler(entity, exact.get(0))) {
                        failure[0] = "the handler binding disappeared before removal";
                    }
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        String topFqn = formTopFqn(model, formFqn);
        IDtProject dtProject = mm.getDtProject(model);
        boolean exported = dtProject != null && topFqn != null && mm.forceExport(dtProject, topFqn);
        List<String> requestedFqns = (topFqn != null && !topFqn.isBlank()) ? List.of(topFqn) : List.of();
        String verifyError = awaitAndVerifyFormExport(
                p, model, formFqn, requestedFqns, beforeFormHash, List.of());
        FormValidationSupport.afterFormWrite(p, model, formFqn);
        r.applied = true;
        String callTypeTag = r.callType == null ? "" : " (" + r.callType + ")";
        String methodNote = "";
        if (removeMethod && r.handler != null && !r.handler.isBlank()) {
            boolean stillReferenced = isHandlerProcedureReferenced(model, formFqn, r.handler);
            if (stillReferenced) {
                r.methodRemoved = Boolean.FALSE;
                methodNote = "; procedure " + r.handler + "() kept (still referenced in form)";
            } else {
                BslGateway.DeleteMethodResult del = new BslGateway().deleteMethod(
                        projectName, formFqn, null, null, r.handler, true, true);
                r.methodRemoved = Boolean.valueOf(del.applied);
                methodNote = del.applied
                        ? "; deleted orphan procedure " + r.handler + "() from module"
                        : "; procedure " + r.handler + "() not deleted: " + del.message;
            }
        }
        if (verifyError != null) {
            r.ok = false;
            r.message = "removed handler " + r.handler + "()" + callTypeTag + " from " + r.eventRu
                    + " on " + (r.owner == null ? formFqn : formFqn + " item \"" + r.owner + "\"")
                    + " - ERROR: in-memory edit did not persist to Form.form on disk (" + verifyError + ")"
                    + methodNote;
            return r;
        }
        r.message = "removed handler " + r.handler + "()" + callTypeTag + " from " + r.eventRu
                + " on " + (r.owner == null ? formFqn : formFqn + " item \"" + r.owner + "\"")
                + (exported ? " (serialized to Form.form)"
                        : " - WARNING: committed in-memory but forceExport did not persist (Form.form "
                                + "unchanged)")
                + methodNote;
        return r;
    }

    /** Whether any remaining event handler or form command in {@code formFqn} still invokes {@code procName}. */
    private boolean isHandlerProcedureReferenced(IBmModel model, String formFqn, String procName) {
        final boolean[] found = {false};
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.removeFormHandler.checkRefs") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                Form form = resolveForm(tx, formFqn);
                if (form == null) {
                    return null;
                }
                var it = form.eAllContents();
                while (it.hasNext()) {
                    EObject obj = it.next();
                    if (obj instanceof EventHandler eh && procName.equalsIgnoreCase(eh.getName())) {
                        found[0] = true;
                        return null;
                    }
                    if (obj instanceof CommandHandler ch && procName.equalsIgnoreCase(ch.getName())) {
                        found[0] = true;
                        return null;
                    }
                }
                return null;
            }
        });
        return found[0];
    }

    /**
     * Read everything the decision needs while the model is open: whether the form and the item are
     * there, which events the target allows, whether the asked one is among them and still free, and
     * what signature and directive its stub would carry. Model objects do not leave the transaction -
     * only strings do.
     */
    private void inspectHandlerTarget(IBmModel model, FormHandlerResult r, String formFqn,
            String itemName, String event, ExtendedMethodCallType callType, String parentBaseHandler,
            boolean russian, String[] namePrefixOut, ExtendedMethodCallType[] effectiveCallTypeOut) {
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.addFormHandler.inspect") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                Form form = resolveForm(tx, formFqn);
                if (form == null) {
                    return null;
                }
                r.formFound = true;
                FormVisualEntity entity = handlerOwner(form, itemName);
                if (!(entity instanceof EventHandlerContainer)) {
                    if (itemName == null) {
                        r.message = "the form does not accept event handlers";
                    }
                    collectItemNames(FormItemEdits.children(form), r.items);
                    return null;
                }
                r.ownerFound = true;
                FormItemInformationService service = formItemInformationService();
                if (service == null) {
                    r.message = "the form item information service is unavailable in this EDT";
                    return null;
                }
                Event matched = null;
                for (Event candidate : service.getAllowedEvents(entity)) {
                    String name = candidate.getName();
                    String nameRu = candidate.getNameRu();
                    r.events.add(russian && nameRu != null && !nameRu.isBlank() ? nameRu : name);
                    if (event.equalsIgnoreCase(name) || event.equalsIgnoreCase(nameRu)) {
                        matched = candidate;
                    }
                }
                r.eventKnown = Boolean.valueOf(matched != null);
                if (matched == null) {
                    return null;
                }
                r.event = matched.getName();
                r.eventRu = (matched.getNameRu() == null || matched.getNameRu().isBlank())
                        ? matched.getName() : matched.getNameRu();
                r.parameters.addAll(parameterNames(matched, russian, entity instanceof FormItem));
                r.directive = directiveOf(matched, russian);
                if (callType != null
                        && tx.getTopObjectByFqn("Configuration") instanceof Configuration configuration) {
                    String prefix = configuration.getNamePrefix();
                    if (prefix != null && !prefix.isBlank()) {
                        namePrefixOut[0] = prefix;
                    }
                }
                FormHandlerEdits.AddCheck check = FormHandlerEdits.checkAdd(
                        form, entity, r.event, russian ? r.eventRu : r.event, callType,
                        FormHandlerEdits.isAdoptedTarget(form, entity) ? parentBaseHandler : null);
                r.baseHandler = check.baseHandler();
                r.existingHandler = check.existingHandler();
                r.eventFree = Boolean.valueOf(check.ok());
                if (check.callTypeIgnored()) {
                    effectiveCallTypeOut[0] = null;
                }
                if (check.warning() != null && !check.warning().isBlank()) {
                    r.warning = appendWarning(r.warning, check.warning());
                }
                if (!check.ok()) {
                    r.message = check.message();
                }
                return null;
            }
        });
    }

    /** Inspect registered handlers on {@code formFqn} / {@code itemName} for removal planning. */
    private void inspectHandlerRemoval(IBmModel model, FormHandlerResult r, String formFqn,
            String itemName, String event, String handlerFilter, ExtendedMethodCallType callTypeFilter,
            String parentBaseHandler, boolean russian, ExtendedMethodCallType[] matchedCallTypeOut) {
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.removeFormHandler.inspect") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                Form form = resolveForm(tx, formFqn);
                if (form == null) {
                    return null;
                }
                r.formFound = true;
                FormVisualEntity entity = handlerOwner(form, itemName);
                if (!(entity instanceof EventHandlerContainer container)) {
                    if (itemName == null) {
                        r.message = "the form does not accept event handlers";
                    }
                    collectItemNames(FormItemEdits.children(form), r.items);
                    return null;
                }
                r.ownerFound = true;
                FormItemInformationService service = formItemInformationService();
                if (service == null) {
                    r.message = "the form item information service is unavailable in this EDT";
                    return null;
                }
                Event matched = null;
                for (Event candidate : service.getAllowedEvents(entity)) {
                    String name = candidate.getName();
                    String nameRu = candidate.getNameRu();
                    r.events.add(russian && nameRu != null && !nameRu.isBlank() ? nameRu : name);
                    if (event.equalsIgnoreCase(name) || event.equalsIgnoreCase(nameRu)) {
                        matched = candidate;
                    }
                }
                r.eventKnown = Boolean.valueOf(matched != null);
                if (matched == null) {
                    return null;
                }
                r.event = matched.getName();
                r.eventRu = (matched.getNameRu() == null || matched.getNameRu().isBlank())
                        ? matched.getName() : matched.getNameRu();
                String baseInModel = FormHandlerEdits.findBaseHandler(
                        FormHandlerEdits.baseCounterpart(form, entity), r.event);
                r.baseHandler = (FormHandlerEdits.isAdoptedTarget(form, entity)
                        && parentBaseHandler != null && !parentBaseHandler.isBlank())
                        ? parentBaseHandler : baseInModel;
                String eventLabel = russian ? r.eventRu : r.event;
                String target = itemName == null ? "form" : "item \"" + itemName + "\"";
                FormHandlerEdits.RemovalMatch selection = FormHandlerEdits.selectForRemoval(
                        container, r.event, handlerFilter, callTypeFilter);
                if (selection.eventHandlers().isEmpty()) {
                    r.present = Boolean.FALSE;
                    r.message = "the " + target + " has no handler registered for event " + eventLabel
                            + (r.baseHandler == null ? ""
                                    : "; the base form handles it with " + r.baseHandler
                                            + "(), which cannot be removed from an extension");
                    return null;
                }
                if (selection.matches().isEmpty()) {
                    r.present = Boolean.FALSE;
                    r.candidates.addAll(FormHandlerEdits.toCandidates(selection.eventHandlers()));
                    r.message = "no handler for event " + eventLabel
                            + " matches the given filter; registered handlers: "
                            + describeCandidates(r.candidates);
                    return null;
                }
                if (selection.matches().size() > 1) {
                    r.present = Boolean.TRUE;
                    r.candidates.addAll(FormHandlerEdits.toCandidates(selection.matches()));
                    r.message = "multiple handlers are registered for event " + eventLabel + " ("
                            + describeCandidates(r.candidates)
                            + "); pass handler or callType to select one";
                    return null;
                }
                EventHandler single = selection.matches().get(0);
                r.present = Boolean.TRUE;
                r.handler = single.getName();
                r.callType = FormHandlerEdits.callTypeOf(single);
                if (single instanceof com._1c.g5.v8.dt.form.model.EventHandlerExtension ext) {
                    matchedCallTypeOut[0] = ext.getCallType();
                }
                r.ok = true;
                String callTypeTag = r.callType == null ? "" : " (" + r.callType + ")";
                r.plan = "Remove handler " + r.handler + "()" + callTypeTag + " from " + eventLabel
                        + " on " + (itemName == null ? formFqn : formFqn + " item \"" + itemName + "\"")
                        + " (form module procedure left untouched)";
                return null;
            }
        });
    }

    /**
     * For an extension project whose base configuration project is open in the workspace, read the
     * handler bound to {@code eventName} on the base configuration's form/item (in EDT, an adopted
     * form's {@code BaseForm.form} omits event handlers).
     */
    private static String parentBaseHandler(IProject project, String formFqn, String itemName,
            String eventName) {
        if (project == null || formFqn == null || eventName == null || eventName.isBlank()) {
            return null;
        }
        try {
            IV8ProjectManager projects = ServiceAccess.get(IV8ProjectManager.class);
            IV8Project v8 = (projects == null) ? null : projects.getProject(project);
            if (!(v8 instanceof IExtensionProject extension) || extension.getParentProject() == null) {
                return null;
            }
            IProject baseProject = extension.getParentProject();
            IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
            IBmModel baseModel = (mm == null) ? null : mm.getModel(baseProject);
            if (baseModel == null) {
                return null;
            }
            return baseModel.executeReadonlyTask(new AbstractBmTask<String>("edt-bridge.formHandler.base") {
                @Override
                public String execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form baseForm = resolveForm(tx, formFqn);
                    if (baseForm == null) {
                        return null;
                    }
                    FormVisualEntity owner = handlerOwner(baseForm, itemName);
                    return FormHandlerEdits.findBaseHandler(owner, eventName);
                }
            });
        } catch (RuntimeException ignored) {
            return null;
        }
    }

    private static String describeCandidates(List<FormHandlerEdits.Candidate> candidates) {
        List<String> labels = new ArrayList<>(candidates.size());
        for (FormHandlerEdits.Candidate c : candidates) {
            labels.add(c.describe());
        }
        return String.join(", ", labels);
    }

    /** The form itself, or the named item inside it. */
    private static FormVisualEntity handlerOwner(Form form, String itemName) {
        if (itemName == null || itemName.isBlank()) {
            return form;
        }
        return FormItemEdits.findUnique(form, itemName);
    }

    /**
     * The service that knows which events an entity allows.
     *
     * <p>Built by the form bundle's injector, not by {@code new}: the service holds an injected
     * version support, and a hand-built one dies on the first question with a null field.
     */
    private static FormItemInformationService formItemInformationService() {
        Injector injector = formInjector();
        try {
            return (injector == null) ? null : injector.getInstance(FormItemInformationService.class);
        } catch (RuntimeException e) {
            return null;
        }
    }

    /** The allowed event of that entity whose English name matches; {@code null} when there is none. */
    private static Event allowedEvent(FormVisualEntity entity, String englishName) {
        FormItemInformationService service = formItemInformationService();
        if (service == null) {
            return null;
        }
        for (Event candidate : service.getAllowedEvents(entity)) {
            if (englishName.equals(candidate.getName())) {
                return candidate;
            }
        }
        return null;
    }

    /** True when {@code englishName} belongs to {@code extInfo}'s own event list rather than the root entity. */
    private static boolean extInfoAllowsEvent(ExtInfo extInfo, FormVisualEntity owner, String englishName) {
        if (extInfo == null || englishName == null) {
            return false;
        }
        FormItemInformationService service = formItemInformationService();
        if (service == null) {
            return false;
        }
        for (Event candidate : service.getAllowedEvents(extInfo, owner.eResource())) {
            if (englishName.equals(candidate.getName())) {
                return true;
            }
        }
        return false;
    }

    /**
     * Handler parameters include the implicit item before the event's declared parameters. An event
     * whose handler runs on the server without the form context, such as OnGetDataAtServer of a
     * dynamic list, gets no item: the handler cannot receive form objects.
     */
    private static List<String> parameterNames(Event event, boolean russian, boolean item) {
        List<String> names = new ArrayList<>();
        if (item && !withoutContext(event)) names.add(russian ? "Элемент" : "Item");
        List<ParamSet> sets = event.getParamSet();
        if (sets.isEmpty()) {
            return names;
        }
        for (Parameter parameter : sets.get(0).getParams()) {
            String ru = parameter.getNameRu();
            String en = parameter.getName();
            String name = (russian && ru != null && !ru.isBlank()) ? ru : en;
            if (name != null && !name.isBlank()) {
                names.add(name);
            }
        }
        return names;
    }

    /**
     * The compilation directive an event's handler needs. An event that runs on the server
     * (OnCreateAtServer and its kin) must carry the server directive - given the client one, the
     * platform refuses the module.
     *
     * <p>The name decides, not the environments: measured on a live model, OnCreateAtServer declares
     * the client environments as well (they describe where the event is AVAILABLE, which is the form
     * itself), so an environment test called every event a client one. The platform names a server
     * event by its suffix, and that suffix is the same rule a person applies.
     *
     * <p>An event the platform calls without the form context needs a server handler without
     * context; see {@link #withoutContext(Event)}.
     */
    private static String directiveOf(Event event, boolean russian) {
        if (withoutContext(event)) {
            return russian ? "&НаСервереБезКонтекста" : "&AtServerNoContext";
        }
        String name = event.getName() == null ? "" : event.getName();
        String nameRu = event.getNameRu() == null ? "" : event.getNameRu();
        boolean server = name.endsWith("AtServer") || nameRu.endsWith("НаСервере");
        if (!server && !name.isEmpty()) {
            // A name that says nothing either way: fall back to the environments, where an event
            // with no client environment at all can only be a server one.
            Environments environments = event.environments();
            server = !name.endsWith("AtClient") && !nameRu.endsWith("НаКлиенте")
                    && environments != null && !environments.isEmpty()
                    && !environments.containsAny(Environments.ALL_CLIENTS);
        }
        if (server) {
            return russian ? "&НаСервере" : "&AtServer";
        }
        return russian ? "&НаКлиенте" : "&AtClient";
    }

    /**
     * Whether the platform calls the handler on the server without the form context. The platform
     * help asks that of OnGetDataAtServer of a dynamic list: {@code &AtServerNoContext} and the
     * parameters ItemName, Settings and Rows, with no item. The model has a flag for such events, but
     * on EDT 2026.2.2 it is not set for this one, so the event is also known by its name.
     */
    static boolean withoutContext(Event event) {
        return event.isServerCallWithContextNotAllowed() || "OnGetDataAtServer".equals(event.getName());
    }

    /** Change an existing form command's title, tooltip, handler name or typed command options. */
    public FormMemberResult modifyFormCommand(String projectName, String formFqn, String name,
            String titleRu, String toolTipRu, String handlerName, boolean apply) {
        return modifyFormCommand(projectName, formFqn, name, titleRu, toolTipRu, handlerName,
                FormCommandEdits.Options.EMPTY, apply);
    }

    public FormMemberResult modifyFormCommand(String projectName, String formFqn, String name,
            String titleRu, String toolTipRu, String handlerName, FormCommandEdits.Options options,
            boolean apply) {
        FormCommandEdits.Options opts = options == null ? FormCommandEdits.Options.EMPTY : options;
        FormMemberResult r = newResult(projectName, formFqn, name, "command");
        IProject p = validateBasics(r, projectName, name);
        if (p == null) {
            return r;
        }
        boolean wantsTitle = titleRu != null;
        boolean wantsToolTip = toolTipRu != null;
        boolean wantsHandler = handlerName != null && !handlerName.isBlank();
        if (!wantsTitle && !wantsToolTip && !wantsHandler && opts.isEmpty()) {
            r.message = "nothing to change - pass at least one of titleRu, toolTipRu, handler, "
                    + "actionPurpose, associatedTable, currentRowUse, selectedRowsUse, picture";
            return r;
        }
        if (wantsHandler && !IDENT.matcher(handlerName).matches()) {
            r.message = "handler is not a valid 1C identifier: \"" + handlerName + "\"";
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }
        inspectForm(model, r, formFqn, name, false, null);
        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        r.present = Boolean.valueOf(!Boolean.TRUE.equals(r.nameAvailable));
        String optionIssue = validateCommandOptions(model, GatewaySupport.projectVersion(p), formFqn, opts);
        r.ok = Boolean.TRUE.equals(r.present) && optionIssue == null;
        if (wantsHandler) {
            r.handler = handlerName;
        }
        StringBuilder what = new StringBuilder();
        if (wantsTitle) {
            what.append(" title -> \"").append(titleRu).append('"');
        }
        if (wantsToolTip) {
            what.append(" tooltip -> \"").append(toolTipRu).append('"');
        }
        if (wantsHandler) {
            what.append(" handler -> ").append(handlerName).append("()");
        }
        if (optionIssue == null) {
            FormCommandEdits.appendPlan(what, opts);
        }
        r.plan = "Change command \"" + name + "\" of " + formFqn + ":" + what;
        if (!Boolean.TRUE.equals(r.present)) {
            r.message = "the form has no command named \"" + name + "\"";
        } else if (optionIssue != null) {
            r.message = optionIssue;
            r.hint = validationHint(optionIssue);
        } else if (wantsHandler) {
            r.warning = "the handler procedure itself is not renamed - point the command at a procedure "
                    + "that exists in the form module, or add it with edt_add_method.";
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = r.message + " - apply refused (nothing written).";
            return r;
        }
        final Version version = GatewaySupport.projectVersion(p);
        final String[] failure = {null};
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.modifyFormCommand.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    FormCommand command = (form == null) ? null : findCommand(form, name);
                    if (command == null) {
                        failure[0] = "the command disappeared between validation and apply";
                        return null;
                    }
                    markAdoptedForExtension(form, command);
                    FormCommandEdits.validate(form, opts, raw -> FormPictures.reference(tx, raw, version));
                    if (wantsTitle) {
                        if (titleRu.isBlank()) {
                            command.getTitle().removeKey("ru");
                        } else {
                            command.getTitle().put("ru", titleRu);
                        }
                    }
                    if (wantsToolTip) {
                        if (toolTipRu.isBlank()) {
                            command.getToolTip().removeKey("ru");
                        } else {
                            command.getToolTip().put("ru", toolTipRu);
                        }
                    }
                    if (wantsHandler) {
                        FormCommandHandlerContainer action =
                                (command.getAction() instanceof FormCommandHandlerContainer)
                                        ? (FormCommandHandlerContainer) command.getAction()
                                        : FormFactory.eINSTANCE.createFormCommandHandlerContainer();
                        CommandHandler commandHandler = action.getHandler();
                        if (commandHandler == null) {
                            commandHandler = FormFactory.eINSTANCE.createCommandHandler();
                            action.setHandler(commandHandler);
                        }
                        commandHandler.setName(handlerName);
                        command.setAction(action);
                    }
                    FormCommandEdits.apply(form, command, opts, version,
                            raw -> FormPictures.reference(tx, raw, version));
                    r.id = Integer.valueOf(command.getId());
                    r.properties = FormCommandEdits.readProperties(form, command);
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        finish(r, p, mm, model, formFqn, "changed command \"" + name + "\" of ");
        return r;
    }

    private String validateCommandOptions(IBmModel model, Version version, String formFqn,
            FormCommandEdits.Options opts) {
        if (opts == null || opts.isEmpty()) return null;
        return model.executeReadonlyTask(new AbstractBmTask<String>("edt-bridge.formCommand.validateOptions") {
            @Override
            public String execute(IBmTransaction tx, IProgressMonitor monitor) {
                Form form = resolveForm(tx, formFqn);
                if (form == null) return "form not found: " + formFqn;
                try {
                    FormCommandEdits.validate(form, opts, raw -> FormPictures.reference(tx, raw, version));
                    return null;
                } catch (RuntimeException invalid) {
                    return GatewaySupport.describeCause(invalid);
                }
            }
        });
    }

    /** Remove a form command. Buttons wired to it are reported first; dropping it needs {@code force}. */
    public FormMemberResult removeFormCommand(String projectName, String formFqn, String name,
            boolean force, boolean apply) {
        FormMemberResult r = newResult(projectName, formFqn, name, "command");
        IProject p = validateBasics(r, projectName, name);
        if (p == null) {
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }
        inspectForm(model, r, formFqn, name, false, null);
        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        r.present = Boolean.valueOf(!Boolean.TRUE.equals(r.nameAvailable));
        r.ok = Boolean.TRUE.equals(r.present);
        r.plan = "Remove command \"" + name + "\" from " + formFqn
                + (r.boundItems.isEmpty() ? "" : " (" + r.boundItems.size() + " button(s) wired to it)");
        if (!r.ok) {
            r.message = "the form has no command named \"" + name + "\"";
        } else if (!r.boundItems.isEmpty()) {
            r.warning = "buttons still reference this command: " + String.join(", ", r.boundItems)
                    + " - removing it leaves them dangling; force is required.";
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = r.message + " - apply refused (nothing removed).";
            return r;
        }
        if (!force) {
            r.ok = false;
            r.message = "removing a form command is destructive"
                    + (r.boundItems.isEmpty() ? "" : " and " + r.boundItems.size() + " button(s) use it")
                    + " - apply refused; pass force=true to perform it.";
            return r;
        }
        final String[] failure = {null};
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.removeFormCommand.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    FormCommand command = (form == null) ? null : findCommand(form, name);
                    if (command == null) {
                        failure[0] = "the command disappeared between validation and apply";
                        return null;
                    }
                    markAdoptedForExtension(form, command);
                    form.getFormCommands().remove(command);
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        finish(r, p, mm, model, formFqn, "removed command \"" + name + "\" from ");
        return r;
    }

    // ---- shared plumbing for the form-member operations ------------------------------------------

    private static FormMemberResult newResult(String projectName, String formFqn, String name,
            String member) {
        FormMemberResult r = new FormMemberResult();
        r.projectName = projectName;
        r.formFqn = formFqn;
        r.name = name;
        r.member = member;
        return r;
    }

    /** Common argument checks; returns the project when they pass, {@code null} (with a message) when not. */
    private static IProject validateBasics(FormMemberResult r, String projectName, String name) {
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return null;
        }
        if (name == null || name.isBlank() || !IDENT.matcher(name).matches()) {
            r.message = "name is not a valid 1C identifier: \"" + name
                    + "\" (letters/digits/underscore; must not start with a digit, no spaces)";
            return null;
        }
        r.nameValid = true;
        if (r.formFqn == null || r.formFqn.isBlank()) {
            r.message = "formFqn is required, e.g. Catalog.Контрагенты.Form.ФормаЭлемента";
            return null;
        }
        return p;
    }

    /**
     * Read the form once: whether it resolves, what members it carries, whether the name is free, and
     * which items are bound to that name.
     */
    private void inspectForm(IBmModel model, FormMemberResult r, String formFqn, String name,
            boolean attributes, String columnOf) {
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.formMember.inspect") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                Form form = resolveForm(tx, formFqn);
                if (form == null) {
                    return null;
                }
                r.formFound = true;
                boolean free = true;
                if (attributes) {
                    boolean asColumn = columnOf != null && !columnOf.isBlank();
                    FormAttribute owner = asColumn ? findAttribute(form, columnOf) : null;
                    if (asColumn && owner == null) {
                        r.ownerMissing = true;
                        return null;
                    }
                    for (AbstractFormAttribute a : asColumn ? owner.getColumns() : form.getAttributes()) {
                        if (a.getName() != null) {
                            r.members.add(a.getName());
                            if (a.getName().equalsIgnoreCase(name)) {
                                free = false;
                            }
                        }
                    }
                    if (asColumn && owner.getExtInfo() instanceof DynamicListExtInfo extInfo) {
                        for (String fieldName : DynamicListSettingsEdits.fieldNames(extInfo)) {
                            if (r.members.stream().noneMatch(existing -> existing.equalsIgnoreCase(fieldName))) {
                                r.members.add(fieldName);
                            }
                            if (fieldName.equalsIgnoreCase(name)) {
                                free = false;
                            }
                        }
                    }
                    collectItemsBoundToAttribute(FormItemEdits.children(form),
                            asColumn ? new String[] {columnOf, name} : new String[] {name}, r.boundItems);
                } else {
                    for (FormCommand c : form.getFormCommands()) {
                        if (c.getName() != null) {
                            r.members.add(c.getName());
                            if (c.getName().equalsIgnoreCase(name)) {
                                free = false;
                            }
                        }
                    }
                    collectButtonsUsingCommand(FormItemEdits.children(form), name, r.boundItems);
                    // fall through to the shared availability assignment below
                }
                r.nameAvailable = Boolean.valueOf(free);
                return null;
            }
        });
    }

    private void inspectFormParameters(IBmModel model, FormMemberResult r, String formFqn, String name) {
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.formParameter.inspect") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                Form form = resolveForm(tx, formFqn);
                if (form == null) {
                    return null;
                }
                r.formFound = true;
                boolean free = true;
                for (FormParameter param : form.getParameters()) {
                    if (param.getName() != null) {
                        r.members.add(param.getName());
                        if (param.getName().equalsIgnoreCase(name)) {
                            free = false;
                        }
                    }
                }
                r.nameAvailable = Boolean.valueOf(free);
                return null;
            }
        });
    }

    /**
     * Build the type in a read transaction so an unusable spec fails the dry-run rather than the apply.
     * Returns {@code null} when the type resolves, otherwise the reason.
     */
    private String typeProblem(IBmModel model, String typeSpec, Version version,
            Function<String, EObject> baseReference) {
        if (typeSpec == null || typeSpec.isBlank()) {
            return null;
        }
        final MetadataWriteGateway types = new MetadataWriteGateway();
        return model.executeReadonlyTask(new AbstractBmTask<String>("edt-bridge.formMember.checkType") {
            @Override
            public String execute(IBmTransaction tx, IProgressMonitor monitor) {
                try {
                    return (types.typeDescriptionFor(tx, typeSpec, version, true, baseReference) == null)
                            ? "type does not parse: \"" + typeSpec + "\"" : null;
                } catch (RuntimeException e) {
                    return "type cannot be resolved: " + GatewaySupport.describeCause(e);
                }
            }
        });
    }

    /** Only the external object's declared parent supplies configuration reference types. */
    static Function<String, EObject> baseTypeResolver(IProject project, IBmModelManager models) {
        IV8ProjectManager projects = ServiceAccess.get(IV8ProjectManager.class);
        IV8Project owner = projects == null ? null : projects.getProject(project);
        if (!(owner instanceof IExternalObjectProject)) {
            return null;
        }
        IConfigurationProject parent = ((IExternalObjectProject) owner).getParent();
        IBmModel baseModel = parent == null ? null : models.getModel(parent.getDtProject());
        if (baseModel == null) {
            return null;
        }
        return fqn -> baseModel.executeReadonlyTask(new AbstractBmTask<EObject>(
                "edt-bridge.formMember.baseType") {
            @Override
            public EObject execute(IBmTransaction tx, IProgressMonitor monitor) {
                return tx.getTopObjectByFqn(fqn);
            }
        });
    }

    /**
     * In an extension form ({@code form.getBaseForm() != null}), auto-adopted attributes, commands
     * and parameters carry {@code adopted == Boolean.FALSE}, which causes EDT's
     * {@code FormExtensionService.filterExtensionBelongingObject} to strip them on export. Marking
     * a modified member {@code adopted = Boolean.TRUE} preserves it in {@code Form.form}.
     */
    static void markAdoptedForExtension(Form form, Object member) {
        if (form != null && form.getBaseForm() != null
                && member instanceof com._1c.g5.v8.dt.form.model.ExtensionAdoptedProperty prop) {
            if (Boolean.FALSE.equals(prop.getAdopted())) {
                prop.setAdopted(Boolean.TRUE);
            }
            if (Boolean.TRUE.equals(prop.getUnchanged())) {
                prop.setUnchanged(null);
            }
        }
    }

    static void markUserChanged(Form form, FormVisualEntity entity, String featureName) {
        if (form != null && form.getBaseForm() != null && entity != null
                && featureName != null && !featureName.isBlank()) {
            entity.getUserChangedProperties().put(featureName, Boolean.TRUE);
        }
    }

    static String queryAnchorToken(String queryText) {
        if (queryText == null) return null;
        for (String line : queryText.split("\\R")) {
            String trimmed = line.trim();
            if (!trimmed.isEmpty() && !trimmed.startsWith("//")) {
                return trimmed.length() > 48 ? trimmed.substring(0, 48) : trimmed;
            }
        }
        return null;
    }

    /**
     * Wait for EDT's native EXP_O/EXP_B export tasks and verify {@code Form.form} on disk.
     * Returns {@code null} when verified (or when running without a workspace file in unit tests),
     * otherwise a diagnostic reason why the disk file does not reflect the edit.
     */
    static String awaitAndVerifyFormExport(IProject project, IBmModel model, String formFqn,
            List<String> exportFqns, String beforeHash, List<String> expectedTokens) {
        boolean timedOut = false;
        if (project != null && exportFqns != null && !exportFqns.isEmpty()) {
            try {
                DeleteExportSynchronization.Result sync = DeleteExportSynchronization.await(project, exportFqns);
                timedOut = sync.timedOut;
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                timedOut = true;
            }
        }
        IFile formFile = FormFileSync.resolveFormFile(model, formFqn);
        if (formFile == null || formFile.getLocation() == null) {
            return null;
        }
        FormFileSync.recordExported(formFile);
        String diskText = FormFileSync.readDiskContent(formFile);
        if (diskText == null) {
            return "Form.form is missing or unreadable on disk after export";
        }
        String afterHash = FormFileSync.hashDiskFile(formFile);
        List<String> missing = new ArrayList<>();
        if (expectedTokens != null) {
            for (String token : expectedTokens) {
                if (token == null || token.isBlank()) continue;
                if (!diskText.contains(token) && !diskText.contains(xmlEscapeText(token))) {
                    missing.add(token);
                }
            }
        }
        if (!missing.isEmpty()) {
            return "expected content not found in Form.form on disk after export"
                    + (timedOut ? " (EXP_O/EXP_B timed out)" : "")
                    + ": missing " + String.join(", ", missing);
        }
        if ((expectedTokens == null || expectedTokens.isEmpty())
                && beforeHash != null && afterHash != null && beforeHash.equals(afterHash)) {
            return "Form.form on disk did not change after export"
                    + (timedOut ? " (EXP_O/EXP_B timed out)" : "");
        }
        if (timedOut && beforeHash != null && afterHash != null && beforeHash.equals(afterHash)) {
            return "native EXP_O/EXP_B export timed out and Form.form on disk remained unchanged";
        }
        if (timedOut && (expectedTokens == null || expectedTokens.isEmpty()) && beforeHash == null) {
            return "native EXP_O/EXP_B export timed out before disk persistence could be verified";
        }
        return null;
    }

    private static String xmlEscapeText(String raw) {
        return raw.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
                .replace("\"", "&quot;");
    }

    /** Serialize the changed form and fill in the success message. */
    private static void finish(FormMemberResult r, IProject p, IBmModelManager mm, IBmModel model,
            String formFqn, String what, String... extraExportFqns) {
        finish(r, p, mm, model, formFqn, what, null, List.of(), extraExportFqns);
    }

    private static void finish(FormMemberResult r, IProject p, IBmModelManager mm, IBmModel model,
            String formFqn, String what, String beforeFormHash, List<String> expectedTokens,
            String... extraExportFqns) {
        String topFqn = formTopFqn(model, formFqn);
        IDtProject dtProject = mm.getDtProject(model);
        boolean exported = dtProject != null && topFqn != null && mm.forceExport(dtProject, topFqn);
        boolean exportedExtra = true;
        boolean hasExtra = false;
        List<String> requestedFqns = new ArrayList<>();
        if (topFqn != null && !topFqn.isBlank()) {
            requestedFqns.add(topFqn);
        }
        if (extraExportFqns != null) {
            for (String extra : extraExportFqns) {
                if (extra != null && !extra.isBlank()) {
                    hasExtra = true;
                    exportedExtra &= dtProject != null && mm.forceExport(dtProject, extra);
                    requestedFqns.add(extra);
                }
            }
        }
        String verifyError = awaitAndVerifyFormExport(p, model, formFqn, requestedFqns, beforeFormHash, expectedTokens);
        FormValidationSupport.afterFormWrite(p, model, formFqn);
        r.applied = true;
        if (verifyError != null) {
            r.ok = false;
            r.message = what + formFqn + " - ERROR: in-memory edit did not persist to Form.form on disk ("
                    + verifyError + ")";
            return;
        }
        r.message = what + formFqn
                + ((exported && exportedExtra)
                        ? " (serialized to Form.form" + (hasExtra ? " + ListSettings.dcss" : "") + ")"
                        : " - WARNING: committed in-memory but forceExport did not persist (form=" + exported
                                + (hasExtra ? ", listSettings=" + exportedExtra : "") + ")");
    }

    static boolean isDynamicListType(String typeSpec) {
        if (typeSpec == null) {
            return false;
        }
        String key = typeSpec.trim();
        return "DynamicList".equalsIgnoreCase(key) || "ДинамическийСписок".equalsIgnoreCase(key);
    }

    static String dynamicListOptionsProblem(DynamicListOptions dl, boolean isDynamicList, boolean asColumn) {
        if (dl == null || !dl.hasAny()) {
            return null;
        }
        if (asColumn) {
            return "mainTable, customQuery, queryText, autoSaveUserSettings and useAlways apply to a form attribute, "
                    + "not to a column";
        }
        if (!isDynamicList) {
            return "mainTable, customQuery, queryText, autoSaveUserSettings and useAlways require type=DynamicList "
                    + "(or ДинамическийСписок)";
        }
        if (dl.mainTable() != null && dl.mainTable().isBlank()) {
            return "mainTable cannot be blank";
        }
        if (Boolean.FALSE.equals(dl.customQuery()) && dl.queryText() != null && !dl.queryText().isBlank()) {
            return "queryText cannot be combined with customQuery=false";
        }
        if (dl.useAlways() != null) {
            try {
                FormPropertyValues.normalizeUseAlwaysPaths("List", dl.useAlways());
            } catch (IllegalArgumentException invalid) {
                return invalid.getMessage();
            }
        }
        return null;
    }

    static String dynamicListModifyProblem(DynamicListOptions dl) {
        if (dl == null || !dl.hasAny()) {
            return null;
        }
        if (dl.mainTable() != null && !dl.mainTable().isEmpty() && dl.mainTable().isBlank()) {
            return "mainTable cannot be whitespace-only; pass an empty string to clear it";
        }
        if (Boolean.FALSE.equals(dl.customQuery()) && dl.queryText() != null && !dl.queryText().isBlank()) {
            return "queryText cannot be combined with customQuery=false";
        }
        return null;
    }

    static void replaceUseAlways(FormAttribute attribute, List<String> canonicalPaths) {
        attribute.getNotDefaultUseAlwaysAttributes().clear();
        for (String path : canonicalPaths) {
            attribute.getNotDefaultUseAlwaysAttributes().add(dataPathOf(path));
        }
    }

    /** Canonical saved-in-settings paths of a form attribute, or {@code null} when the request names none. */
    static List<String> settingsSavedPaths(String name, String columnOf, List<String> entries) {
        if (entries == null) {
            return null;
        }
        if (columnOf != null && !columnOf.isBlank()) {
            throw new IllegalArgumentException("settingsSavedData applies to a form attribute, not to a column");
        }
        return FormPropertyValues.normalizeSettingsSavedPaths(name, entries);
    }

    /** Sets the requested fill checking and replaces the saved-in-settings paths; null leaves each as is. */
    static void applyAttributeOptions(AbstractFormAttribute attribute, FillChecking fillChecking,
            List<String> settingsSavedData) {
        if (fillChecking != null) {
            attribute.setFillChecking(fillChecking);
        }
        if (settingsSavedData != null && attribute instanceof FormAttribute formAttribute) {
            formAttribute.getSettingsSavedData().clear();
            for (String path : settingsSavedData) {
                formAttribute.getSettingsSavedData().add(dataPathOf(path));
            }
        }
    }

    /**
     * Reports the requested fill checking and saved paths in the result, and warns when the form saves no
     * data in settings, so the paths would stay unused.
     */
    private void noteAttributeOptions(FormMemberResult r, IBmModel model, String formFqn,
            FillChecking fillChecking, List<String> settingsSavedData) {
        if (fillChecking != null) {
            r.properties.put("fillChecking", fillChecking.getLiteral());
        }
        if (settingsSavedData == null) {
            return;
        }
        r.properties.put("settingsSavedData", settingsSavedData);
        if (settingsSavedData.isEmpty() || !r.formFound) {
            return;
        }
        String problem = model.executeReadonlyTask(new AbstractBmTask<String>("edt-bridge.formAttribute.savedSettings") {
            @Override
            public String execute(IBmTransaction tx, IProgressMonitor monitor) {
                return settingsSavingProblem(resolveForm(tx, formFqn));
            }
        });
        if (problem != null) {
            r.warning = problem;
        }
    }

    static DynamicListExtInfo populateDynamicListExtInfo(DynamicListExtInfo extInfo,
            DbViewDef mainTable, boolean customQuery, String queryText, boolean autoSaveUserSettings) {
        extInfo.setDynamicDataRead(true);
        extInfo.setAutoFillAvailableFields(true);
        extInfo.setAutoSaveUserSettings(autoSaveUserSettings);
        extInfo.setGetInvisibleFieldPresentations(true);
        if (mainTable != null) {
            extInfo.setMainTable(mainTable);
        }
        extInfo.setCustomQuery(customQuery);
        if (queryText != null && !queryText.isBlank()) {
            extInfo.setQueryText(queryText);
        }
        return extInfo;
    }

    private static DbViewDef resolveMainTable(IBmTransaction tx, String mainTable,
            Function<String, EObject> baseReference) {
        String normalized = GatewaySupport.normalizeOwnerFqn(mainTable.trim());
        EObject target = tx.getTopObjectByFqn(normalized);
        if (target == null && baseReference != null) {
            target = baseReference.apply(normalized);
        }
        if (!(target instanceof MdObject md)) {
            throw new IllegalArgumentException("mainTable object not found: " + mainTable);
        }
        DbViewDef table = DbViewUtil.getMainTable(md);
        if (table == null) {
            throw new IllegalArgumentException("mainTable object has no database view table: " + mainTable);
        }
        return table;
    }

    private static void attachDynamicListSettings(IBmTransaction tx, Form form,
            ITopObjectFqnGenerator fqnGenerator, List<String> createdSettingsFqns) {
        for (FormAttribute attr : form.getAttributes()) {
            if (attr.getExtInfo() instanceof DynamicListExtInfo extInfo && extInfo.getListSettings() == null) {
                String settingsFqn = attachListSettings(tx, extInfo, fqnGenerator);
                if (settingsFqn != null) {
                    createdSettingsFqns.add(settingsFqn);
                }
            }
        }
    }

    private static String attachListSettings(IBmTransaction tx, DynamicListExtInfo extInfo,
            ITopObjectFqnGenerator fqnGenerator) {
        if (extInfo == null || extInfo.getListSettings() != null) {
            return null;
        }
        DataCompositionSettings settings = DcsUtil.createDefaultDataCompositionSettings();
        String settingsFqn = fqnGenerator.generateExternalPropertyFqn(extInfo,
                FormPackage.Literals.DYNAMIC_LIST_EXT_INFO__LIST_SETTINGS);
        tx.attachTopObject((IBmObject) settings, settingsFqn);
        extInfo.setListSettings(settings);
        return settingsFqn;
    }

    /** The BM FQN of the form content object, which is what {@code forceExport} serializes. */
    static String formTopFqn(IBmModel model, String formFqn) {
        return model.executeReadonlyTask(new AbstractBmTask<String>("edt-bridge.formMember.topFqn") {
            @Override
            public String execute(IBmTransaction tx, IProgressMonitor monitor) {
                Form form = resolveForm(tx, formFqn);
                return (form instanceof IBmObject) ? ((IBmObject) form).bmGetFqn() : null;
            }
        });
    }

    /** Resolve a form by FQN, accepting both the content object and the {@code Owner.Form.Name} form. */
    static Form resolveForm(IBmTransaction tx, String formFqn) {
        Form form = asFormContent(tx.getTopObjectByFqn(formFqn));
        if (form != null) {
            return form;
        }
        int idx = formFqn.lastIndexOf(".Form.");
        if (idx <= 0) {
            return null;
        }
        EObject owner = tx.getTopObjectByFqn(formFqn.substring(0, idx));
        if (owner == null) {
            return null;
        }
        EReference feature = findFormsFeature(owner.eClass());
        if (feature == null) {
            return null;
        }
        String formName = formFqn.substring(idx + ".Form.".length());
        for (BasicForm bf : formsOf(owner, feature)) {
            if (formName.equals(bf.getName())) {
                return asFormContent(bf);
            }
        }
        return null;
    }

    /** The editable content object: a {@code BasicForm} only carries it via {@code AbstractForm}. */
    static Form asFormContent(EObject candidate) {
        if (candidate instanceof Form) {
            return (Form) candidate;
        }
        if (candidate instanceof BasicForm) {
            AbstractForm content = ((BasicForm) candidate).getForm();
            if (content instanceof Form) {
                return (Form) content;
            }
        }
        return null;
    }

    private static FormAttribute findAttribute(Form form, String name) {
        for (FormAttribute a : form.getAttributes()) {
            if (name.equalsIgnoreCase(a.getName())) {
                return a;
            }
        }
        return null;
    }

    private static FormCommand findCommand(Form form, String name) {
        for (FormCommand c : form.getFormCommands()) {
            if (name.equalsIgnoreCase(c.getName())) {
                return c;
            }
        }
        return null;
    }

    /**
     * Item names whose data path starts with the given segments, walked through nested containers.
     * One segment matches an attribute and everything under it; two match a single column.
     */
    private static void collectItemsBoundToAttribute(List<FormItem> items, String[] path,
            List<String> out) {
        for (FormItem item : items) {
            if (item instanceof DataItem) {
                AbstractDataPath dp = ((DataItem) item).getDataPath();
                List<String> segments = (dp == null) ? null : dp.getSegments();
                if (segments != null && segments.size() >= path.length && item.getName() != null) {
                    boolean match = true;
                    for (int i = 0; i < path.length; i++) {
                        if (!path[i].equalsIgnoreCase(segments.get(i))) {
                            match = false;
                            break;
                        }
                    }
                    if (match) {
                        out.add(item.getName());
                    }
                }
            }
            if (item instanceof FormItemContainer) {
                collectItemsBoundToAttribute(FormItemEdits.children((FormItemContainer) item), path, out);
            }
        }
    }

    /**
     * The attribute list an operation works on: the form's own attributes, or the columns of the
     * value-table attribute named by {@code columnOf}. Returns {@code null} when that owner is missing.
     */
    private static List<? extends AbstractFormAttribute> attributeScope(Form form, String columnOf) {
        if (columnOf == null || columnOf.isBlank()) {
            return form.getAttributes();
        }
        FormAttribute owner = findAttribute(form, columnOf);
        return (owner == null) ? null : owner.getColumns();
    }

    /** Find an attribute or a column by name within the requested scope. */
    private static AbstractFormAttribute findMember(Form form, String columnOf, String name) {
        List<? extends AbstractFormAttribute> scope = attributeScope(form, columnOf);
        if (scope == null) {
            return null;
        }
        for (AbstractFormAttribute a : scope) {
            if (name.equalsIgnoreCase(a.getName())) {
                return a;
            }
        }
        return null;
    }

    /** Item names referencing the given form command, walked through nested containers. */
    private static void collectButtonsUsingCommand(List<FormItem> items, String commandName,
            List<String> out) {
        for (FormItem item : items) {
            for (EReference ref : item.eClass().getEAllReferences()) {
                if (ref.isMany() || ref.isContainment()) {
                    continue;
                }
                Object value = item.eGet(ref, false);
                if (value instanceof FormCommand && commandName.equalsIgnoreCase(
                        ((FormCommand) value).getName()) && item.getName() != null) {
                    out.add(item.getName());
                    break;
                }
            }
            if (item instanceof FormItemContainer) {
                collectButtonsUsingCommand(FormItemEdits.children((FormItemContainer) item), commandName, out);
            }
        }
    }

    private static AdjustableBoolean adjustable(boolean value) {
        AdjustableBoolean flag = MdClassFactory.eINSTANCE.createAdjustableBoolean();
        flag.setCommon(value);
        return flag;
    }

    /**
     * Append a client-side handler stub to the form module, creating the module file when the form has
     * none. Returns the workspace-relative path, or {@code null} when the handler is already there.
     */
    private String writeHandlerStub(IProject project, IBmModel model, String formFqn, String handler)
            throws Exception {
        boolean commandVariant = scriptVariantOf(project) == ScriptVariant.RUSSIAN;
        String regionName = FormHandlerEdits.handlerRegionName(false, true, commandVariant);
        return writeHandlerStub(project, model, formFqn, handler,
                commandVariant ? "&НаКлиенте" : "&AtClient",
                List.of(commandVariant ? "Команда" : "Command"),
                regionName);
    }

    /**
     * The same stub, with the directive and the parameters the caller decided on - a form event
     * declares its own signature, and an event that runs on the server refuses the client directive.
     */
    private String writeHandlerStub(IProject project, IBmModel model, String formFqn, String handler,
            String directive, List<String> parameters, String regionName) throws Exception {
        IProjectFileSystemSupportProvider provider = fileSystemSupportProvider();
        if (provider == null) {
            throw new IllegalStateException("project file-system support unavailable");
        }
        IProjectFileSystemSupport support = provider.getProjectFileSystemSupport(project);
        final IFile[] target = {null};
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.formMember.modulePath") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                Form form = resolveForm(tx, formFqn);
                BasicForm mdForm = (form == null) ? null : form.getMdForm();
                if (mdForm != null) {
                    target[0] = support.getFile(mdForm, MdClassPackage.Literals.ABSTRACT_FORM__MODULE);
                }
                return null;
            }
        });
        IFile file = target[0];
        if (file == null) {
            throw new IllegalStateException("could not resolve the form module file");
        }
        boolean russian = scriptVariantOf(project) == ScriptVariant.RUSSIAN;
        String existing = file.exists() ? readFile(file) : "";
        if (existing.contains(russian ? "Процедура " + handler : "Procedure " + handler)) {
                return file.getProjectRelativePath().toString();
        }
        String signature = handler + "(" + String.join(", ", parameters) + ")";
        String stub = russian
                ? directive + "\nПроцедура " + signature + "\n\nКонецПроцедуры"
                : directive + "\nProcedure " + signature + "\n\nEndProcedure";
        String body = FormHandlerEdits.insertHandlerStub(existing, stub, regionName, russian);
        IProgressMonitor monitor = new NullProgressMonitor();
        createParentFolders(file);
        java.io.InputStream in =
                new java.io.ByteArrayInputStream(body.getBytes(java.nio.charset.StandardCharsets.UTF_8));
        if (file.exists()) {
            file.setContents(in, true, true, monitor);
        } else {
            file.create(in, true, monitor);
        }
        return file.getProjectRelativePath().toString();
    }

    private static String readFile(IFile file) throws Exception {
        try (java.io.InputStream in = file.getContents()) {
            return new String(in.readAllBytes(), java.nio.charset.StandardCharsets.UTF_8);
        }
    }


    // ---- Form items: fields, tables, buttons, groups ---------------------------------------------

    /** Group kinds accepted by {@code edt_add_form_item}, plus the Russian names for them. */
    private static final Map<String, ManagedFormGroupType> GROUP_TYPES = new LinkedHashMap<>();

    static {
        GROUP_TYPES.put("usual", ManagedFormGroupType.USUAL_GROUP);
        GROUP_TYPES.put("usualgroup", ManagedFormGroupType.USUAL_GROUP);
        GROUP_TYPES.put("обычная", ManagedFormGroupType.USUAL_GROUP);
        GROUP_TYPES.put("обычнаягруппа", ManagedFormGroupType.USUAL_GROUP);
        GROUP_TYPES.put("группа", ManagedFormGroupType.USUAL_GROUP);
        GROUP_TYPES.put("page", ManagedFormGroupType.PAGE);
        GROUP_TYPES.put("страница", ManagedFormGroupType.PAGE);
        GROUP_TYPES.put("pages", ManagedFormGroupType.PAGES);
        GROUP_TYPES.put("страницы", ManagedFormGroupType.PAGES);
        GROUP_TYPES.put("commandbar", ManagedFormGroupType.COMMAND_BAR);
        GROUP_TYPES.put("команднаяпанель", ManagedFormGroupType.COMMAND_BAR);
        GROUP_TYPES.put("buttongroup", ManagedFormGroupType.BUTTON_GROUP);
        GROUP_TYPES.put("группакнопок", ManagedFormGroupType.BUTTON_GROUP);
        GROUP_TYPES.put("columngroup", ManagedFormGroupType.COLUMN_GROUP);
        GROUP_TYPES.put("группаколонок", ManagedFormGroupType.COLUMN_GROUP);
        GROUP_TYPES.put("popup", ManagedFormGroupType.POPUP);
        GROUP_TYPES.put("подменю", ManagedFormGroupType.POPUP);
    }

    /** Outcome of the form-item operations. */
    public static final class FormItemResult {
        public boolean ok;
        public boolean applied;
        public String projectName;
        public String formFqn;
        public String kind;
        public String name;
        public String parent;
        public String dataPath;
        public String command;
        public Integer id;
        public boolean formFound;
        public Boolean parentFound;
        public Boolean nameAvailable;
        public Boolean present;
        public String plan;
        public String warning;
        public String hint;
        public String message;
        public final List<String> items = new ArrayList<>();
        public boolean structural;
        public Map<String, Object> properties = new LinkedHashMap<>();
        public final List<String> createdColumns = new ArrayList<>();
        public final List<String> renamedChildren = new ArrayList<>();  // moved with a rename
        public final List<String> takenNames = new ArrayList<>();       // every item name on the form
    }

    /**
     * Add a visual item to a managed form through EDT's own {@link IFormItemManagementService} - the
     * service the form editor itself calls - so naming, ids, the field's actual type and a table's
     * columns are all decided by EDT rather than guessed here.
     *
     * @param kind      field, table, button, group or decoration
     * @param name      item name; {@code null} lets EDT pick a unique one
     * @param parentName container item to place it in; {@code null} means the form root
     * @param dataPath  what a field or table is bound to, e.g. {@code ДатаКурсов} or {@code Курсы.Курс}
     * @param command   form command a button runs
     * @param groupType group kind, defaulting to a usual group
     */
    public FormItemResult addFormItem(String projectName, String formFqn, String kind, String name,
            String parentName, String dataPath, String command, String groupType, String titleRu,
            boolean apply) {
        return addFormItem(projectName, formFqn, kind, name, parentName, dataPath, command, groupType,
                titleRu, null, null, null, Map.of(), apply);
    }

    /** Add an item at an explicit sibling position with validated design properties. */
    public FormItemResult addFormItem(String projectName, String formFqn, String kind, String name,
            String parentName, String dataPath, String command, String groupType, String titleRu,
            Integer index, String beforeItem, String afterItem, Map<String, Object> settings, boolean apply) {
        return addFormItem(projectName, formFqn, kind, name, parentName, dataPath, command, groupType,
                titleRu, index, beforeItem, afterItem, settings, null, apply);
    }

    /** Add an item with an optional explicit decoration type. */
    public FormItemResult addFormItem(String projectName, String formFqn, String kind, String name,
            String parentName, String dataPath, String command, String groupType, String titleRu,
            Integer index, String beforeItem, String afterItem, Map<String, Object> settings,
            String decorationType, boolean apply) {
        Map<String, Object> options = settings == null ? Map.of() : new LinkedHashMap<>(settings);
        FormItemResult r = new FormItemResult();
        r.projectName = projectName;
        r.formFqn = formFqn;
        r.name = name;
        r.parent = parentName;
        r.dataPath = dataPath;
        r.command = command;
        String itemKind = (kind == null) ? "" : kind.trim().toLowerCase(Locale.ROOT);
        r.kind = itemKind;
        boolean isDecoration = "decoration".equals(itemKind);
        if (decorationType != null && !isDecoration) {
            throw new IllegalArgumentException("decorationType requires kind=decoration");
        }
        final ManagedFormDecorationType requestedDecoration = parseDecorationType(decorationType);

        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        if (formFqn == null || formFqn.isBlank()) {
            r.message = "formFqn is required";
            return r;
        }
        if (name != null && !name.isBlank() && !IDENT.matcher(name).matches()) {
            r.message = "name is not a valid 1C identifier: \"" + name + "\"";
            return r;
        }
        if (!List.of("field", "table", "button", "group", "decoration").contains(itemKind)) {
            r.message = "unknown kind: \"" + kind + "\" (use field, table, button, group or decoration)";
            return r;
        }
        if (("field".equals(itemKind) || "table".equals(itemKind))
                && (dataPath == null || dataPath.isBlank())) {
            r.message = itemKind + " needs a dataPath, e.g. ДатаКурсов or Курсы.Курс";
            return r;
        }
        if ("button".equals(itemKind) && (command == null || command.isBlank())) {
            r.message = "button needs a command - the name of a form command";
            return r;
        }
        String kindOptionProblem = validateKindSpecificOptions(itemKind, options);
        if (kindOptionProblem != null) {
            r.message = kindOptionProblem;
            return r;
        }
        final ManagedFormGroupType group = "group".equals(itemKind)
                ? resolveGroupType(groupType) : null;
        if ("group".equals(itemKind) && group == null) {
            r.message = unknownGroupTypeMessage(groupType);
            return r;
        }

        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }

        final String[] problem = {null};
        final String[] placement = {null};
        final String[] itemWarning = {null};
        final String[] boundPath = {null};  // a field bound past EDT's path converter, by canonical name
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.addFormItem.validate") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                Form form = resolveForm(tx, formFqn);
                if (form == null) {
                    return null;
                }
                r.formFound = true;
                collectItemNames(FormItemEdits.children(form), r.items);
                if (name != null && !name.isBlank()) {
                    List<String> taken = new ArrayList<>();
                    collectEveryItemName(form, taken);
                    r.nameAvailable = Boolean.valueOf(taken.stream().noneMatch(name::equalsIgnoreCase));
                }
                r.parentFound = Boolean.valueOf(parentName == null || parentName.isBlank()
                        || findContainer(form, parentName) != null);
                if (dataPath != null && !dataPath.isBlank()) {
                    String pathIssue = validateItemDataPath(form, itemKind, dataPath, dataSourceInfoService());
                    if (pathIssue != null) {
                        problem[0] = pathIssue;
                    }
                }
                FormCommand resolvedCommand = null;
                if (command != null && !command.isBlank()) {
                    resolvedCommand = findCommand(form, command);
                    if (resolvedCommand == null) {
                        problem[0] = "the form has no command \"" + command + "\"";
                    }
                }
                try {
                    FormItemEdits.Position destination = FormItemEdits.position(form, null, parentName,
                            index, beforeItem, afterItem);
                    placement[0] = destination.describe();
                    if ("group".equals(itemKind) && problem[0] == null) {
                        problem[0] = validateGroupPlacement(group, destination.parent);
                    }
                    FormFieldPaths.Route fieldRoute = null;
                    if ("field".equals(itemKind) && problem[0] == null) {
                        fieldRoute = fieldRoute(form, destination.parent, dataPath);
                        if (fieldRoute.problem != null) {
                            problem[0] = fieldRoute.problem;
                        } else if (fieldRoute.direct) {
                            boundPath[0] = String.join(".", fieldRoute.path.getSegments());
                        }
                    }
                    ManagedFormDecorationType decorationKind = null;
                    if (isDecoration) {
                        decorationKind = resolveDecorationType(requestedDecoration, destination.parent);
                        r.properties.put("decorationType", decorationKind.getLiteral());
                    }
                    if (!options.isEmpty() && problem[0] == null) {
                        Version version = GatewaySupport.projectVersion(p);
                        FormItem prototype = itemPrototype(itemKind, group, decorationKind, dataPath,
                                fieldRoute != null ? fieldRoute.path : null, destination.parent, form, version);
                        Map<String, Object> resolvedOptions = FormColors.resolveSettings(
                                FormPictures.resolve(options, tx, version), tx, version);
                        FormItemEdits.validateSettings(prototype, resolvedOptions);
                        itemWarning[0] = appendWarning(itemWarning[0],
                                FormItemEdits.settingsWarning(prototype, resolvedOptions));
                    }
                    if ("button".equals(itemKind) && problem[0] == null) {
                        itemWarning[0] = appendWarning(itemWarning[0],
                                FormItemEdits.buttonWarning(destination.parent, resolvedCommand, options));
                    }
                } catch (RuntimeException invalid) {
                    problem[0] = GatewaySupport.describeCause(invalid);
                }
                return null;
            }
        });

        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        r.ok = !Boolean.FALSE.equals(r.nameAvailable) && Boolean.TRUE.equals(r.parentFound)
                && problem[0] == null;
        r.plan = "Add " + itemKind + (name == null || name.isBlank() ? "" : " \"" + name + "\"")
                + (dataPath != null && !dataPath.isBlank() ? " bound to " + dataPath : "")
                + (boundPath[0] != null && !boundPath[0].equals(dataPath) ? " (as " + boundPath[0] + ")" : "")
                + (command != null && !command.isBlank() ? " running " + command : "")
                + (group != null ? " [" + group.getName() + "]" : "")
                + " to " + formFqn
                + (parentName == null || parentName.isBlank() ? " (form root)" : " inside " + parentName);
        if (placement[0] != null) { r.plan += " at " + placement[0]; }
        if (r.properties.containsKey("decorationType")) {
            r.plan += " as " + r.properties.get("decorationType");
        }
        if (!options.isEmpty()) { r.plan += " with " + options; }
        if (Boolean.FALSE.equals(r.nameAvailable)) {
            r.message = "the form already has an item named \"" + name + "\"";
        } else if (Boolean.FALSE.equals(r.parentFound)) {
            r.message = "parent container not found on the form: \"" + parentName + "\"";
        } else if (problem[0] != null) {
            r.message = problem[0];
            r.hint = validationHint(problem[0]);
        }

        if (!apply) {
            if (r.ok && itemWarning[0] != null) {
                r.warning = appendWarning(r.warning, itemWarning[0]);
            }
            return r;
        }
        if (!r.ok) {
            r.message = (r.message == null ? "validation failed" : r.message)
                    + " - apply refused (nothing added).";
            return r;
        }
        r.ok = false;
        String editorProblem = FormIdentifiersGateway.editorProblem(model, formFqn);
        if (editorProblem != null) {
            r.message = editorProblem;
            return r;
        }
        IFormItemManagementService items = formItemService();
        if (items == null) {
            r.message = "form item management service unavailable (EDT form plugin not active)";
            return r;
        }
        final String[] failure = {null};
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.addFormItem.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    if (form == null) {
                        failure[0] = "the form disappeared between validation and apply";
                        return null;
                    }
                    FormItemContainer parent = form;
                    if (parentName != null && !parentName.isBlank()) {
                        parent = findContainer(form, parentName);
                        if (parent == null) {
                            failure[0] = "parent container disappeared: " + parentName;
                            return null;
                        }
                    }
                    FormItemEdits.Position destination = FormItemEdits.position(form, null, parentName,
                            index, beforeItem, afterItem);
                    Version version = GatewaySupport.projectVersion(p);
                    Map<String, Object> settings = FormColors.resolveSettings(
                            FormPictures.resolve(options, tx, version), tx, version);
                    FormFieldPaths.Route fieldRoute = null;
                    if ("field".equals(itemKind)) {
                        fieldRoute = fieldRoute(form, parent, dataPath);
                        if (fieldRoute.problem != null) {
                            failure[0] = fieldRoute.problem;
                            return null;
                        }
                    }
                    if (!settings.isEmpty()) {
                        FormItemEdits.validateSettings(itemPrototype(itemKind, group,
                                isDecoration ? resolveDecorationType(requestedDecoration, parent) : null, dataPath,
                                fieldRoute != null ? fieldRoute.path : null, parent, form, version), settings);
                    }
                    Map<String, String> title = new LinkedHashMap<>();
                    // A table generates its columns from the bound attribute, and EDT hands the
                    // SAME descriptor (both name and title) to every one of them: a table titled
                    // "Exchange rates" repeated that caption on every column, and a table named
                    // "ResultTable" generated columns named "ResultTableResultTable",
                    // "ResultTableResultTable1", ... So a table is created with an empty descriptor
                    // (null name, empty title) and gets its requested name (plus child prefix
                    // rename) and title afterwards - the columns then keep "<TableName><Column>".
                    boolean isTable = "table".equals(itemKind);
                    if (titleRu != null && !titleRu.isBlank() && !isTable) {
                        title.put("ru", titleRu);
                    }
                    String requestedName = (name == null || name.isBlank()) ? null : name;
                    FormNewItemDescriptor descriptor = new FormNewItemDescriptor(
                            isTable ? null : requestedName, title, false);
                    if (!"button".equals(itemKind)) FormIdentifierService.INSTANCE.clearCaches(form);
                    FormItem created;
                    switch (itemKind) {
                        case "field": {
                            IDataSourceInfoAssociationService dsService = dataSourceInfoService();
                            if (fieldRoute.direct) {
                                IFormItemTypeManagementService types = formTypeService();
                                if (types == null) {
                                    failure[0] = "form item type service unavailable";
                                    return null;
                                }
                                created = FormFieldPaths.addBoundDirectly(items, types, formItemNamingService(),
                                        dsService, parent, fieldRoute.path, form, descriptor, version);
                                break;
                            }
                            created = items.addField(parent, fieldRoute.path, form, descriptor);
                            alignElementCurrentDataPath(created, form, dataPath, dsService);
                            break;
                        }
                        case "table": {
                            Table table = addTableWithName(items, parent, dataPath, form, requestedName, descriptor);
                            created = table;
                            if (table != null) {
                                collectItemNames(table.getItems(), r.createdColumns);
                            }
                            break;
                        }
                        case "button":
                            created = addButtonWithName(items, parent, findCommand(form, command), form,
                                    descriptor);
                            break;
                        case "group":
                            created = items.addGroup(parent, group, form, descriptor);
                            break;
                        default:
                            ManagedFormDecorationType type = resolveDecorationType(requestedDecoration, parent);
                            created = items.addDecoration(parent, type, form, descriptor);
                            r.properties.put("decorationType", type.getLiteral());
                            break;
                    }
                    if (created == null) {
                        failure[0] = "EDT's form item service returned nothing for kind " + itemKind;
                        return null;
                    }
                    if (isTable && titleRu != null && !titleRu.isBlank()
                            && created instanceof Titled) {
                        ((Titled) created).getTitle().put("ru", titleRu);
                    }
                    applyItemSettings(created, settings, parent, form, GatewaySupport.projectVersion(p));
                    destination.placeAdded(created);
                    r.name = created.getName();
                    r.id = Integer.valueOf(created.getId());
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        r.ok = true;
        finishItem(r, mm, model, formFqn, "added " + itemKind + " \"" + r.name + "\" to ");
        if (r.ok && itemWarning[0] != null) {
            r.warning = appendWarning(r.warning, itemWarning[0]);
        }
        return r;
    }

    private static final java.util.regex.Pattern INDEX_RANGE_PATTERN =
            java.util.regex.Pattern.compile("index must be between 0 and (\\d+)");

    /** Actionable hint for known validation failures (unknown StdPicture.*, out-of-range index). */
    public static String validationHint(String errorMessage) {
        if (errorMessage == null || errorMessage.isBlank()) {
            return null;
        }
        String picHint = FormPictures.missingPictureHint(errorMessage);
        if (picHint != null) {
            return picHint;
        }
        java.util.regex.Matcher m = INDEX_RANGE_PATTERN.matcher(errorMessage);
        if (m.find()) {
            String maxIndex = m.group(1);
            if ("0".equals(maxIndex)) {
                return "The target container currently has 0 items; valid index is 0 (0..0), "
                        + "or omit index to append at the end.";
            }
            return "Valid index range for this container is 0.." + maxIndex
                    + ", or omit index to append at the end.";
        }
        return null;
    }

    /** Early kind-specific option guards before opening a BM transaction. */
    static String validateKindSpecificOptions(String itemKind, Map<String, Object> options) {
        if (options == null || options.isEmpty()) {
            return null;
        }
        if ("button".equals(itemKind) && options.containsKey("picture")) {
            return "picture is not supported on kind=\"button\": a button's picture is controlled by its "
                    + "FormCommand; set picture via edt_add_form_command or edt_modify_form_command";
        }
        if (!"field".equals(itemKind) && options.containsKey("tableAutoWidth")) {
            return "tableAutoWidth is only supported on kind=\"field\" (a table column), not kind=\""
                    + itemKind + "\"";
        }
        if (!"field".equals(itemKind) && options.containsKey("autoMaxWidth")) {
            return "autoMaxWidth is only supported on InputField and LabelField (kind=\"field\"), not kind=\""
                    + itemKind + "\" (FormGroup and CheckBox/CheckBoxField do not support autoMaxWidth)";
        }
        return null;
    }

    /** Input descriptor for one item inside a batch {@link #addFormItems} call. */
    public record BatchItemSpec(String kind, String name, String parent, String dataPath, String command,
            String groupType, String titleRu, Integer index, String beforeItem, String afterItem,
            Map<String, Object> settings, String decorationType) { }

    /** Outcome of a batch {@link #addFormItems} call (one transaction, one Form.form serialization). */
    public static final class BatchFormItemsResult {
        public boolean ok;
        public boolean applied;
        public Boolean batchRolledBack;
        public String projectName;
        public String formFqn;
        public boolean formFound;
        public int count;
        public final List<FormItemResult> items = new ArrayList<>();
        public String warning;
        public String hint;
        public String message;
    }

    private static final class BatchAbortException extends RuntimeException {
        BatchAbortException(String message) {
            super(message);
        }
    }

    static BatchFormItemsResult markBatchRolledBack(BatchFormItemsResult batch, boolean apply, String message) {
        batch.ok = false;
        batch.applied = false;
        batch.message = message;
        for (FormItemResult item : batch.items) {
            item.applied = false;
        }
        if (apply) {
            batch.batchRolledBack = Boolean.TRUE;
            String specific = validationHint(message);
            batch.hint = (specific != null ? specific + " " : "")
                    + "The entire batch was rolled back (nothing was added to the form). "
                    + "Fix the reported error and resubmit the full items batch.";
        } else if (batch.hint == null) {
            batch.hint = validationHint(message);
        }
        return batch;
    }

    /** Add several items to one managed form in a single BM transaction and one Form.form export. */
    public BatchFormItemsResult addFormItems(String projectName, String formFqn, List<BatchItemSpec> specs,
            boolean apply) {
        BatchFormItemsResult batch = new BatchFormItemsResult();
        batch.projectName = projectName;
        batch.formFqn = formFqn;
        if (specs == null || specs.isEmpty()) {
            batch.message = "items must contain at least one item specification";
            return batch;
        }
        if (specs.size() > 50) {
            batch.message = "items supports at most 50 items per call (got " + specs.size() + ")";
            return batch;
        }
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            batch.message = "project not found or closed: " + projectName;
            return batch;
        }
        if (formFqn == null || formFqn.isBlank()) {
            batch.message = "formFqn is required";
            return batch;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            batch.message = "no BM model for project: " + projectName;
            return batch;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            batch.message = diskProblem;
            return batch;
        }

        // Pre-validate shapes before touching BM.
        List<String> kinds = new ArrayList<>();
        List<ManagedFormGroupType> groups = new ArrayList<>();
        List<ManagedFormDecorationType> decorations = new ArrayList<>();
        List<Map<String, Object>> optionMaps = new ArrayList<>();
        for (int i = 0; i < specs.size(); i++) {
            BatchItemSpec spec = specs.get(i);
            String prefix = "items[" + i + "]: ";
            String itemKind = spec.kind() == null ? "" : spec.kind().trim().toLowerCase(Locale.ROOT);
            if (!List.of("field", "table", "button", "group", "decoration").contains(itemKind)) {
                return markBatchRolledBack(batch, apply,
                        prefix + "unknown kind: \"" + spec.kind() + "\" (use field, table, button, group or decoration)");
            }
            if (spec.decorationType() != null && !"decoration".equals(itemKind)) {
                return markBatchRolledBack(batch, apply, prefix + "decorationType requires kind=decoration");
            }
            if (spec.name() != null && !spec.name().isBlank() && !IDENT.matcher(spec.name()).matches()) {
                return markBatchRolledBack(batch, apply,
                        prefix + "name is not a valid 1C identifier: \"" + spec.name() + "\"");
            }
            if (("field".equals(itemKind) || "table".equals(itemKind))
                    && (spec.dataPath() == null || spec.dataPath().isBlank())) {
                return markBatchRolledBack(batch, apply, prefix + itemKind + " needs a dataPath");
            }
            if ("button".equals(itemKind) && (spec.command() == null || spec.command().isBlank())) {
                return markBatchRolledBack(batch, apply,
                        prefix + "button needs a command - the name of a form command");
            }
            ManagedFormGroupType group = "group".equals(itemKind) ? resolveGroupType(spec.groupType()) : null;
            if ("group".equals(itemKind) && group == null) {
                return markBatchRolledBack(batch, apply, prefix + unknownGroupTypeMessage(spec.groupType()));
            }
            Map<String, Object> opts = spec.settings() == null ? Map.of() : new LinkedHashMap<>(spec.settings());
            String optProblem = validateKindSpecificOptions(itemKind, opts);
            if (optProblem != null) {
                return markBatchRolledBack(batch, apply, prefix + optProblem);
            }
            kinds.add(itemKind);
            groups.add(group);
            decorations.add(parseDecorationType(spec.decorationType()));
            optionMaps.add(opts);
        }

        final String[] firstError = {null};
        final List<String> warnings = new ArrayList<>();
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.addFormItems.validate") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                Form form = resolveForm(tx, formFqn);
                if (form == null) {
                    return null;
                }
                batch.formFound = true;
                java.util.Set<String> takenLower = new java.util.HashSet<>();
                List<String> existingNames = new ArrayList<>();
                collectEveryItemName(form, existingNames);
                for (String n : existingNames) takenLower.add(n.toLowerCase(Locale.ROOT));
                java.util.Set<String> pendingContainers = new java.util.HashSet<>();
                Version version = GatewaySupport.projectVersion(p);

                for (int i = 0; i < specs.size(); i++) {
                    BatchItemSpec spec = specs.get(i);
                    String itemKind = kinds.get(i);
                    ManagedFormGroupType group = groups.get(i);
                    ManagedFormDecorationType reqDeco = decorations.get(i);
                    Map<String, Object> opts = optionMaps.get(i);
                    String prefix = "items[" + i + "]: ";

                    FormItemResult itemRes = new FormItemResult();
                    itemRes.projectName = projectName;
                    itemRes.formFqn = formFqn;
                    itemRes.formFound = true;
                    itemRes.kind = itemKind;
                    itemRes.name = spec.name();
                    itemRes.parent = spec.parent();
                    itemRes.dataPath = spec.dataPath();
                    itemRes.command = spec.command();

                    if (spec.name() != null && !spec.name().isBlank()) {
                        boolean free = !takenLower.contains(spec.name().toLowerCase(Locale.ROOT));
                        itemRes.nameAvailable = Boolean.valueOf(free);
                        if (!free) {
                            itemRes.message = "duplicate item name \"" + spec.name() + "\"";
                            if (firstError[0] == null) firstError[0] = prefix + itemRes.message;
                            batch.items.add(itemRes);
                            continue;
                        }
                        takenLower.add(spec.name().toLowerCase(Locale.ROOT));
                    }

                    boolean parentIsPending = spec.parent() != null && !spec.parent().isBlank()
                            && pendingContainers.contains(spec.parent().toLowerCase(Locale.ROOT));
                    FormItemContainer existingParent = (spec.parent() == null || spec.parent().isBlank())
                            ? form : findContainer(form, spec.parent());
                    boolean parentOk = existingParent != null || parentIsPending;
                    itemRes.parentFound = Boolean.valueOf(parentOk);
                    if (!parentOk) {
                        itemRes.message = "parent container not found on the form: \"" + spec.parent() + "\"";
                        if (firstError[0] == null) firstError[0] = prefix + itemRes.message;
                        batch.items.add(itemRes);
                        continue;
                    }

                    String itemProblem = null;
                    if (spec.dataPath() != null && !spec.dataPath().isBlank()) {
                        itemProblem = validateItemDataPath(form, itemKind, spec.dataPath(), dataSourceInfoService());
                    }
                    FormCommand resolvedCommand = null;
                    if (itemProblem == null && spec.command() != null && !spec.command().isBlank()) {
                        resolvedCommand = findCommand(form, spec.command());
                        if (resolvedCommand == null) {
                            itemProblem = "the form has no command \"" + spec.command() + "\"";
                        }
                    }
                    if (itemProblem == null && "group".equals(itemKind) && existingParent != null) {
                        itemProblem = validateGroupPlacement(group, existingParent);
                    }
                    try {
                        FormItemContainer protoParent = existingParent != null ? existingParent : form;
                        String placement = null;
                        if (existingParent != null && !parentIsPending) {
                            if (spec.beforeItem() != null || spec.afterItem() != null || spec.index() != null) {
                                // Skip sibling lookup when beforeItem/afterItem refers to an earlier batch item.
                                boolean refPending = (spec.beforeItem() != null && takenLower.contains(spec.beforeItem().toLowerCase(Locale.ROOT))
                                        && findItem(FormItemEdits.children(existingParent), spec.beforeItem()) == null)
                                        || (spec.afterItem() != null && takenLower.contains(spec.afterItem().toLowerCase(Locale.ROOT))
                                        && findItem(FormItemEdits.children(existingParent), spec.afterItem()) == null);
                                if (!refPending) {
                                    placement = FormItemEdits.position(form, null, spec.parent(),
                                            spec.index(), spec.beforeItem(), spec.afterItem()).describe();
                                }
                            }
                        }
                        FormFieldPaths.Route fieldRoute = null;
                        if ("field".equals(itemKind) && itemProblem == null) {
                            fieldRoute = fieldRoute(form, protoParent, spec.dataPath());
                            if (fieldRoute.problem != null) {
                                itemProblem = fieldRoute.problem;
                            }
                        }
                        ManagedFormDecorationType decoKind = null;
                        if ("decoration".equals(itemKind)) {
                            decoKind = resolveDecorationType(reqDeco, protoParent);
                            itemRes.properties.put("decorationType", decoKind.getLiteral());
                        }
                        if (!opts.isEmpty() && itemProblem == null) {
                            FormItem prototype = itemPrototype(itemKind, group, decoKind, spec.dataPath(),
                                    fieldRoute != null ? fieldRoute.path : null, protoParent, form, version);
                            Map<String, Object> resolvedOpts = FormColors.resolveSettings(
                                    FormPictures.resolve(opts, tx, version), tx, version);
                            FormItemEdits.validateSettings(prototype, resolvedOpts);
                            String w = FormItemEdits.settingsWarning(prototype, resolvedOpts);
                            if (w != null) {
                                itemRes.warning = appendWarning(itemRes.warning, w);
                                warnings.add(prefix + w);
                            }
                        }
                        if ("button".equals(itemKind) && itemProblem == null && existingParent != null) {
                            String bw = FormItemEdits.buttonWarning(existingParent, resolvedCommand, opts);
                            if (bw != null) {
                                itemRes.warning = appendWarning(itemRes.warning, bw);
                                warnings.add(prefix + bw);
                            }
                        }
                        if (itemProblem == null) {
                            itemRes.ok = true;
                            itemRes.plan = "Add " + itemKind
                                    + (spec.name() == null || spec.name().isBlank() ? "" : " \"" + spec.name() + "\"")
                                    + (spec.parent() == null || spec.parent().isBlank() ? " (form root)" : " inside " + spec.parent())
                                    + (placement != null ? " at " + placement : "");
                            if (("group".equals(itemKind) || "table".equals(itemKind))
                                    && spec.name() != null && !spec.name().isBlank()) {
                                pendingContainers.add(spec.name().toLowerCase(Locale.ROOT));
                            }
                        } else {
                            itemRes.message = itemProblem;
                            itemRes.hint = validationHint(itemProblem);
                            if (firstError[0] == null) firstError[0] = prefix + itemProblem;
                        }
                    } catch (RuntimeException invalid) {
                        itemRes.message = GatewaySupport.describeCause(invalid);
                        itemRes.hint = validationHint(itemRes.message);
                        if (firstError[0] == null) firstError[0] = prefix + itemRes.message;
                    }
                    batch.items.add(itemRes);
                }
                return null;
            }
        });

        batch.count = batch.items.size();
        if (!batch.formFound) {
            batch.message = "form not found: " + formFqn;
            return batch;
        }
        batch.ok = firstError[0] == null;
        if (!warnings.isEmpty()) {
            batch.warning = String.join(" ", warnings);
        }
        if (!apply) {
            batch.message = batch.ok
                    ? "dry-run: " + batch.count + " item(s) validated for " + formFqn
                    : "validation failed: " + firstError[0];
            if (!batch.ok) {
                batch.hint = validationHint(firstError[0]);
            }
            return batch;
        }
        if (!batch.ok) {
            return markBatchRolledBack(batch, apply,
                    "validation failed: " + firstError[0] + " - apply refused (nothing added).");
        }
        batch.ok = false;
        String editorProblem = FormIdentifiersGateway.editorProblem(model, formFqn);
        if (editorProblem != null) {
            return markBatchRolledBack(batch, apply, editorProblem);
        }
        IFormItemManagementService itemService = formItemService();
        if (itemService == null) {
            return markBatchRolledBack(batch, apply,
                    "form item management service unavailable (EDT form plugin not active)");
        }
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.addFormItems.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    if (form == null) {
                        throw new BatchAbortException("the form disappeared between validation and apply");
                    }
                    Version version = GatewaySupport.projectVersion(p);
                    for (int i = 0; i < specs.size(); i++) {
                        BatchItemSpec spec = specs.get(i);
                        FormItemResult itemRes = batch.items.get(i);
                        String itemKind = kinds.get(i);
                        ManagedFormGroupType group = groups.get(i);
                        ManagedFormDecorationType reqDeco = decorations.get(i);
                        Map<String, Object> opts = optionMaps.get(i);

                        FormItemContainer parent = (spec.parent() == null || spec.parent().isBlank())
                                ? form : findContainer(form, spec.parent());
                        if (parent == null) {
                            throw new BatchAbortException("items[" + i + "]: parent container not found: " + spec.parent());
                        }
                        FormItemEdits.Position destination = FormItemEdits.position(form, null, spec.parent(),
                                spec.index(), spec.beforeItem(), spec.afterItem());
                        Map<String, Object> settings = FormColors.resolveSettings(
                                FormPictures.resolve(opts, tx, version), tx, version);
                        FormFieldPaths.Route fieldRoute = null;
                        if ("field".equals(itemKind)) {
                            fieldRoute = fieldRoute(form, parent, spec.dataPath());
                            if (fieldRoute.problem != null) {
                                throw new BatchAbortException("items[" + i + "]: " + fieldRoute.problem);
                            }
                        }
                        if (!settings.isEmpty()) {
                            FormItemEdits.validateSettings(itemPrototype(itemKind, group,
                                    "decoration".equals(itemKind) ? resolveDecorationType(reqDeco, parent) : null,
                                    spec.dataPath(), fieldRoute != null ? fieldRoute.path : null, parent, form, version),
                                    settings);
                        }
                        Map<String, String> title = new LinkedHashMap<>();
                        boolean isTable = "table".equals(itemKind);
                        if (spec.titleRu() != null && !spec.titleRu().isBlank() && !isTable) {
                            title.put("ru", spec.titleRu());
                        }
                        String requestedName = (spec.name() == null || spec.name().isBlank()) ? null : spec.name();
                        FormNewItemDescriptor descriptor = new FormNewItemDescriptor(
                                isTable ? null : requestedName, title, false);
                        if (!"button".equals(itemKind)) FormIdentifierService.INSTANCE.clearCaches(form);
                        FormItem created;
                        switch (itemKind) {
                            case "field": {
                                IDataSourceInfoAssociationService dsService = dataSourceInfoService();
                                if (fieldRoute.direct) {
                                    IFormItemTypeManagementService types = formTypeService();
                                    if (types == null) {
                                        throw new BatchAbortException("form item type service unavailable");
                                    }
                                    created = FormFieldPaths.addBoundDirectly(itemService, types, formItemNamingService(),
                                            dsService, parent, fieldRoute.path, form, descriptor, version);
                                    break;
                                }
                                created = itemService.addField(parent, fieldRoute.path, form, descriptor);
                                alignElementCurrentDataPath(created, form, spec.dataPath(), dsService);
                                break;
                            }
                            case "table": {
                                Table table = addTableWithName(itemService, parent, spec.dataPath(), form, requestedName, descriptor);
                                created = table;
                                if (table != null) {
                                    collectItemNames(table.getItems(), itemRes.createdColumns);
                                }
                                break;
                            }
                            case "button":
                                created = addButtonWithName(itemService, parent, findCommand(form, spec.command()), form, descriptor);
                                break;
                            case "group":
                                created = itemService.addGroup(parent, group, form, descriptor);
                                break;
                            default:
                                ManagedFormDecorationType deco = resolveDecorationType(reqDeco, parent);
                                created = itemService.addDecoration(parent, deco, form, descriptor);
                                itemRes.properties.put("decorationType", deco.getLiteral());
                                break;
                        }
                        if (created == null) {
                            throw new BatchAbortException("items[" + i + "]: EDT's form item service returned nothing for kind " + itemKind);
                        }
                        if (isTable && spec.titleRu() != null && !spec.titleRu().isBlank() && created instanceof Titled) {
                            ((Titled) created).getTitle().put("ru", spec.titleRu());
                        }
                        applyItemSettings(created, settings, parent, form, version);
                        destination.placeAdded(created);
                        itemRes.name = created.getName();
                        itemRes.id = Integer.valueOf(created.getId());
                        itemRes.applied = true;
                        itemRes.ok = true;
                    }
                    return null;
                }
            });
        } catch (BatchAbortException aborted) {
            return markBatchRolledBack(batch, apply, "batch apply failed (nothing committed): " + aborted.getMessage());
        } catch (RuntimeException ex) {
            return markBatchRolledBack(batch, apply,
                    "batch apply failed (nothing committed): " + GatewaySupport.describeCause(ex));
        }
        batch.applied = true;
        try {
            String topFqn = formTopFqn(model, formFqn);
            IDtProject dtProject = mm.getDtProject(model);
            boolean exported = dtProject != null && topFqn != null && mm.forceExport(dtProject, topFqn);
            IProject wsProject = dtProject == null ? null : dtProject.getWorkspaceProject();
            List<String> requestedFqns = (topFqn != null && !topFqn.isBlank()) ? List.of(topFqn) : List.of();
            String verifyError = awaitAndVerifyFormExport(wsProject, model, formFqn, requestedFqns, null, List.of());
            if (wsProject != null) {
                FormValidationSupport.afterFormWrite(wsProject, model, formFqn);
            }
            if (verifyError != null) {
                batch.ok = false;
                batch.message = "added " + batch.count + " item(s) to " + formFqn
                        + " - ERROR: in-memory edit did not persist to Form.form on disk (" + verifyError + ")";
                return batch;
            }
            batch.ok = true;
            batch.message = "added " + batch.count + " item(s) to " + formFqn
                    + (exported ? " (serialized to Form.form once)"
                            : " - WARNING: committed in-memory but forceExport did not persist");
        } catch (RuntimeException failed) {
            batch.ok = false;
            batch.message = "batch items committed, but export/verification failed: " + GatewaySupport.describeCause(failed);
        }
        return batch;
    }

    private static String appendWarning(String existing, String extra) {
        if (extra == null || extra.isBlank()) return existing;
        if (existing == null || existing.isBlank()) return extra;
        return existing + " " + extra;
    }

    private static ManagedFormDecorationType parseDecorationType(String value) {
        if (value == null) {
            return null;
        }
        String type = value.trim();
        if ("Label".equalsIgnoreCase(type)) {
            return ManagedFormDecorationType.LABEL;
        }
        if ("Picture".equalsIgnoreCase(type)) {
            return ManagedFormDecorationType.PICTURE;
        }
        throw new IllegalArgumentException("decorationType must be Label or Picture");
    }

    private static ManagedFormDecorationType resolveDecorationType(ManagedFormDecorationType requested,
            FormItemContainer parent) {
        Injector injector = formInjector();
        if (injector == null) {
            throw new IllegalStateException("form item type information service unavailable");
        }
        IFormItemTypeInformationService types = injector.getInstance(IFormItemTypeInformationService.class);
        var available = types.getAvailableDecorationTypes(parent);
        ManagedFormDecorationType type = requested;
        if (type == null) {
            // Preserve the model's implicit type where EDT allows it. Pass it explicitly so EDT
            // initializes extInfo even when the new object already has the requested type.
            type = available.contains(ManagedFormDecorationType.PICTURE) ? ManagedFormDecorationType.PICTURE
                    : types.getDefaultDecorationType(parent);
        }
        if (type == null || !available.contains(type)) {
            throw new IllegalArgumentException(requested == null ? "this container does not support decorations"
                    : "this container does not support " + requested.getLiteral() + " decorations");
        }
        return type;
    }

    private static FormItem itemPrototype(String kind, ManagedFormGroupType groupType,
            ManagedFormDecorationType decorationType, String path, AbstractDataPath resolvedFieldPath,
            FormItemContainer parent, Form form, Version version) {
        switch (kind) {
            case "field":
                FormField field = FormFactory.eINSTANCE.createFormField();
                field.setDataPath(resolvedFieldPath != null
                        ? org.eclipse.emf.ecore.util.EcoreUtil.copy(resolvedFieldPath)
                        : fieldDataPathForAdd(form, path, dataSourceInfoService()));
                IFormItemTypeManagementService types = formTypeService();
                if (types == null) { throw new IllegalStateException("form item type service unavailable"); }
                types.setActualType(field, field.getDataPath(), parent, form, version);
                return field;
            case "group":
                return groupPrototype(groupType);
            case "button": {
                Button button = FormFactory.eINSTANCE.createButton();
                button.setExtendedTooltip(FormFactory.eINSTANCE.createExtendedTooltip());
                return button;
            }
            case "table": {
                Table table = FormFactory.eINSTANCE.createTable();
                table.setAutoCommandBar(FormFactory.eINSTANCE.createAutoCommandBar());
                if (path != null && !path.isBlank()) {
                    String head = path.split("\\.")[0];
                    FormAttribute attr = findAttribute(form, head);
                    if (attr != null && attr.getExtInfo() instanceof DynamicListExtInfo) {
                        table.setExtInfo(FormFactory.eINSTANCE.createDynamicListTableExtInfo());
                    }
                }
                return table;
            }
            default:
                Decoration decoration = FormFactory.eINSTANCE.createDecoration();
                if (decorationType != null) {
                    decoration.setType(decorationType);
                    decoration.setExtInfo(decorationType == ManagedFormDecorationType.PICTURE
                            ? FormFactory.eINSTANCE.createPictureDecorationExtInfo()
                            : FormFactory.eINSTANCE.createLabelDecorationExtInfo());
                }
                return decoration;
        }
    }

    static FormGroup groupPrototype(ManagedFormGroupType type) {
        FormGroup group = FormFactory.eINSTANCE.createFormGroup();
        group.setType(type);
        group.setExtendedTooltip(FormFactory.eINSTANCE.createExtendedTooltip());
        if (type == ManagedFormGroupType.USUAL_GROUP) {
            group.setExtInfo(FormFactory.eINSTANCE.createUsualGroupExtInfo());
        } else if (type == ManagedFormGroupType.PAGE) {
            group.setExtInfo(FormFactory.eINSTANCE.createPageGroupExtInfo());
        } else if (type == ManagedFormGroupType.COLUMN_GROUP) {
            group.setExtInfo(FormFactory.eINSTANCE.createColumnGroupExtInfo());
        }
        return group;
    }

    private static IFormItemTypeManagementService formTypeService() {
        Injector injector = formInjector();
        return injector == null ? null : injector.getInstance(IFormItemTypeManagementService.class);
    }

    private static IDataSourceInfoAssociationService dataSourceInfoService() {
        Injector injector = formInjector();
        try {
            return injector == null ? null : injector.getInstance(IDataSourceInfoAssociationService.class);
        } catch (RuntimeException ignored) {
            return null;
        }
    }

    static String validateItemDataPath(Form form, String itemKind, String dataPath,
            IDataSourceInfoAssociationService dsService) {
        FormPropertyValues.ElementCurrentDataPath elementPath;
        try {
            elementPath = FormPropertyValues.parseElementCurrentDataPath(dataPath);
        } catch (IllegalArgumentException invalid) {
            return invalid.getMessage();
        }
        if (elementPath == null) {
            String head = dataPath.split("\\.")[0];
            if (findAttribute(form, head) == null) {
                return "the form has no attribute \"" + head + "\" for dataPath \"" + dataPath + "\"";
            }
            return null;
        }
        if (!"field".equals(itemKind)) {
            return "element CurrentData path \"" + dataPath + "\" is only supported for kind=field";
        }
        FormItem found;
        try {
            found = FormItemEdits.findUnique(form, elementPath.tableName());
        } catch (IllegalArgumentException ambiguous) {
            return ambiguous.getMessage();
        }
        if (!(found instanceof Table table)) {
            return "the form has no table \"" + elementPath.tableName() + "\" for dataPath \"" + dataPath + "\"";
        }
        if (table.getDataPath() == null || table.getDataPath().getSegments().isEmpty()) {
            return "table \"" + table.getName() + "\" has no dataPath to resolve \"" + dataPath + "\"";
        }
        if (dsService != null) {
            DataPath primary = dataPathOf(dataPath);
            String fieldTail = String.join(".", elementPath.fieldSegments());
            String altText = (elementPath.russian() ? "Items." : "Элементы.")
                    + table.getName()
                    + (elementPath.russian() ? ".CurrentData." : ".ТекущиеДанные.")
                    + fieldTail;
            DataPath alternate = dataPathOf(altText);
            boolean resolved = dsService.isPathResolved(form, primary)
                    || dsService.isPathResolved(form, alternate)
                    || dsService.findPropertyInfo(form, primary) != null
                    || dsService.findPropertyInfo(form, alternate) != null;
            if (!resolved) {
                return "field \"" + fieldTail + "\" not found in table \"" + table.getName()
                        + "\" data source for dataPath \"" + dataPath + "\"";
            }
            return null;
        }
        String tableAttrName = table.getDataPath().getSegments().get(0);
        FormAttribute tableAttr = findAttribute(form, tableAttrName);
        if (tableAttr == null) {
            return "table \"" + table.getName() + "\" references missing attribute \"" + tableAttrName + "\"";
        }
        if (!tableAttr.getColumns().isEmpty()) {
            String firstField = elementPath.fieldSegments().get(0);
            boolean hasColumn = tableAttr.getColumns().stream()
                    .anyMatch(col -> col.getName() != null && col.getName().equalsIgnoreCase(firstField));
            if (!hasColumn) {
                return "field \"" + firstField + "\" not found in table \"" + table.getName()
                        + "\" data source for dataPath \"" + dataPath + "\"";
            }
        } else if (tableAttr.getExtInfo() instanceof DynamicListExtInfo extInfo
                && !extInfo.getFields().isEmpty()) {
            String firstField = elementPath.fieldSegments().get(0);
            if (DynamicListSettingsEdits.findField(extInfo, firstField) == null) {
                return "field \"" + firstField + "\" not found in table \"" + table.getName()
                        + "\" data source for dataPath \"" + dataPath + "\"";
            }
        }
        return null;
    }

    /** How a field placed in {@code parent} binds to {@code dataPath}; see {@link FormFieldPaths}. */
    private static FormFieldPaths.Route fieldRoute(Form form, FormItemContainer parent, String dataPath) {
        IDataSourceInfoAssociationService sources = dataSourceInfoService();
        AbstractDataPath path = fieldDataPathForAdd(form, dataPath, sources);
        if (FormPropertyValues.parseElementCurrentDataPath(dataPath) != null) {
            return FormFieldPaths.route(form, parent, path, null, null);  // the element route aligns it later
        }
        return FormFieldPaths.route(form, parent, path, sources, dataPathConverter());
    }

    private static IDataPathConverter dataPathConverter() {
        Injector injector = formInjector();
        try {
            return injector == null ? null : injector.getInstance(IDataPathConverter.class);
        } catch (RuntimeException ignored) {
            return null;
        }
    }

    private static IFormItemNamingService formItemNamingService() {
        Injector injector = formInjector();
        try {
            return injector == null ? null : injector.getInstance(IFormItemNamingService.class);
        } catch (RuntimeException ignored) {
            return null;
        }
    }

    static AbstractDataPath fieldDataPathForAdd(Form form, String dataPath,
            IDataSourceInfoAssociationService dsService) {
        if (dataPath == null || dataPath.isBlank()) {
            return null;
        }
        FormPropertyValues.ElementCurrentDataPath elementPath =
                FormPropertyValues.parseElementCurrentDataPath(dataPath);
        if (elementPath == null || dsService == null) {
            return dataPathOf(dataPath);
        }
        Table table = resolveElementTable(form, elementPath);
        if (table == null) {
            return dataPathOf(dataPath);
        }
        String fieldTail = String.join(".", elementPath.fieldSegments());
        PropertyInfo info = findElementPropertyInfo(form, table, fieldTail, dsService);
        if (info != null) {
            AbstractDataPath resolved = info.getDataPath(ScriptVariant.ENGLISH);
            if (resolved != null && !resolved.getSegments().isEmpty()) {
                return resolved;
            }
        }
        return dataPathOf(dataPath);
    }

    private static void alignElementCurrentDataPath(FormItem created, Form form, String dataPath,
            IDataSourceInfoAssociationService dsService) {
        if (!(created instanceof FormField field) || dataPath == null || dataPath.isBlank() || dsService == null) {
            return;
        }
        FormPropertyValues.ElementCurrentDataPath elementPath =
                FormPropertyValues.parseElementCurrentDataPath(dataPath);
        if (elementPath == null) {
            return;
        }
        Table table = resolveElementTable(form, elementPath);
        if (table == null) {
            return;
        }
        String fieldTail = String.join(".", elementPath.fieldSegments());
        String expectedEn = "Items." + table.getName() + ".CurrentData." + fieldTail;
        String expectedRu = "Элементы." + table.getName() + ".ТекущиеДанные." + fieldTail;
        AbstractDataPath current = field.getDataPath();
        if (current != null && !current.getSegments().isEmpty()) {
            String joined = String.join(".", current.getSegments());
            if (joined.equalsIgnoreCase(expectedEn) || joined.equalsIgnoreCase(expectedRu)) {
                return;
            }
        }
        ElementDataSourceInfo elem = dsService.findElementDataSourceInfo(form, dataPathOf(expectedEn));
        if (elem == null) {
            elem = dsService.findElementDataSourceInfo(form, dataPathOf(expectedRu));
        }
        if (elem != null) {
            AbstractDataPath elemPath = elem.getDataPath(ScriptVariant.ENGLISH);
            if (elemPath != null && !elemPath.getSegments().isEmpty()) {
                field.setDataPath(elemPath);
            }
        }
    }

    private static Table resolveElementTable(Form form, FormPropertyValues.ElementCurrentDataPath elementPath) {
        try {
            FormItem found = FormItemEdits.findUnique(form, elementPath.tableName());
            return found instanceof Table table ? table : null;
        } catch (IllegalArgumentException ambiguous) {
            return null;
        }
    }

    private static PropertyInfo findElementPropertyInfo(Form form, Table table, String fieldTail,
            IDataSourceInfoAssociationService dsService) {
        PropertyInfo info = dsService.findPropertyInfo(form,
                dataPathOf("Items." + table.getName() + ".CurrentData." + fieldTail));
        if (info == null) {
            info = dsService.findPropertyInfo(form,
                    dataPathOf("Элементы." + table.getName() + ".ТекущиеДанные." + fieldTail));
        }
        if (info == null && table.getDataPath() != null && !table.getDataPath().getSegments().isEmpty()) {
            String tablePath = String.join(".", table.getDataPath().getSegments());
            info = dsService.findPropertyInfo(form, dataPathOf(tablePath + "." + fieldTail));
        }
        return info;
    }

    private static void applyItemSettings(FormItem item, Map<String, Object> settings,
            FormItemContainer parent, Form form, Version version) {
        if (settings.isEmpty()) { return; }
        FormItemEdits.applySettings(item, settings, requested -> {
            IFormItemTypeManagementService types = formTypeService();
            if (types == null) { throw new IllegalStateException("form item type service unavailable"); }
            FormField field = (FormField) item;
            types.setType(requested, field, field.getDataPath(), parent, form, version);
        }, version.isGreaterThanOrEquals(new Version(8, 5, 1)));
    }

    /** Move the existing BM object; EDT maintains references to it and its descendants. */
    public FormItemResult moveFormItem(String projectName, String formFqn, String name, String parentName,
            Integer index, String beforeItem, String afterItem, boolean apply) {
        FormItemResult result = new FormItemResult();
        result.projectName = projectName; result.formFqn = formFqn; result.name = name; result.kind = "move";
        if (name == null || name.isBlank()) { result.message = "name is required"; return result; }
        if (parentName == null && index == null && beforeItem == null && afterItem == null) {
            result.message = "pass parent, index, beforeItem or afterItem to select the destination";
            return result;
        }
        IProject project = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!project.exists() || !project.isOpen()) { result.message = "project not found or closed: " + projectName; return result; }
        IBmModelManager manager = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = manager == null ? null : manager.getModel(project);
        if (model == null) { result.message = "no BM model for project: " + projectName; return result; }
        String diskProblem = FormFileSync.settle(project, model, formFqn);
        if (diskProblem != null) { result.message = diskProblem; return result; }
        try {
            model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.moveFormItem.validate") {
                @Override public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    if (form == null) { throw new IllegalArgumentException("form not found: " + formFqn); }
                    result.formFound = true;
                    FormItem item = FormItemEdits.findUnique(form, name);
                    if (item == null) { throw new IllegalArgumentException("form item not found: " + name); }
                    result.present = true; result.id = item.getId();
                    FormItemEdits.Position destination = FormItemEdits.position(form, item, parentName, index, beforeItem, afterItem);
                    result.parent = destination.parent instanceof FormItem ? ((FormItem) destination.parent).getName() : "";
                    result.plan = "Move item " + name + " to " + destination.describe();
                    return null;
                }
            });
            result.ok = true;
        } catch (RuntimeException invalid) {
            result.message = GatewaySupport.describeCause(invalid);
            result.hint = validationHint(result.message);
            return result;
        }
        if (!apply) { return result; }
        try {
            Injector injector = formInjector();
            IFormItemMovementService movement = injector == null ? null : injector.getInstance(IFormItemMovementService.class);
            if (movement == null) { throw new IllegalStateException("form item movement service unavailable"); }
            model.execute(new AbstractBmTask<Object>("edt-bridge.moveFormItem.apply") {
                @Override public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    if (form == null) { throw new IllegalArgumentException("the form disappeared"); }
                    FormItem item = FormItemEdits.findUnique(form, name);
                    if (item == null) { throw new IllegalArgumentException("the item disappeared"); }
                    FormItemEdits.Position destination = FormItemEdits.position(form, item, parentName, index, beforeItem, afterItem);
                    destination.apply(movement);
                    result.id = item.getId();
                    collectItemNames(destination.parent.getItems(), result.items);
                    return null;
                }
            });
        } catch (RuntimeException failure) {
            result.ok = false; result.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(failure); return result;
        }
        finishItem(result, manager, model, formFqn, "moved item \"" + name + "\" in ");
        return result;
    }

    /**
     * EDT passes the same FormNewItemDescriptor to every column it auto-generates for a table, so
     * a non-null descriptor name turns columns into {@code <Name><Name>}, {@code <Name><Name>1}, ...
     * Create the table with a null descriptor name, then rename the table and its own children while
     * keeping every renamed identifier unique within the form.
     */
    static Table addTableWithName(IFormItemManagementService items, FormItemContainer parent,
            String dataPath, Form form, String requestedName, FormNewItemDescriptor descriptor) {
        java.util.Set<String> existingLower = collectLowercaseItemNames(form);
        Table table = items.addTable(parent, dataPathOf(dataPath), true, form, descriptor);
        if (table != null && requestedName != null && !requestedName.isBlank()
                && !requestedName.equals(table.getName())) {
            String previousName = table.getName();
            table.setName(requestedName);
            existingLower.add(requestedName.toLowerCase(java.util.Locale.ROOT));
            if (previousName != null && !previousName.isBlank()) {
                renameOwnChildren(table, previousName, requestedName, existingLower, null);
            }
        }
        return table;
    }

    /** EDT derives button names from the command, ignoring the descriptor's explicit name. */
    static Button addButtonWithName(IFormItemManagementService items, FormItemContainer parent,
            FormCommand command, Form form, FormNewItemDescriptor descriptor) {
        java.util.Set<String> existingLower = collectLowercaseItemNames(form);
        FormIdentifierService.INSTANCE.clearCaches(form);
        Button button = items.addButton(parent, command, null, form, descriptor);
        String requestedName = descriptor.getItemName();
        if (button != null && requestedName != null && !requestedName.isBlank()
                && !requestedName.equals(button.getName())) {
            String previousName = button.getName();
            button.setName(requestedName);
            existingLower.add(requestedName.toLowerCase(java.util.Locale.ROOT));
            if (previousName != null && !previousName.isBlank()) {
                renameOwnChildren(button, previousName, requestedName, existingLower, null);
            }
        }
        return button;
    }

    /** Change a form item's title, visibility or enabled state. */
    public FormItemResult modifyFormItem(String projectName, String formFqn, String name,
            String titleRu, Boolean visible, Boolean enabled, boolean apply) {
        return modifyFormItem(projectName, formFqn, name, null, titleRu, visible, enabled, apply);
    }

    /**
     * The same change, plus renaming the item.
     *
     * <p>An item's name is what the form module and the item tree address it by, and until now
     * nothing here could change it: {@code edt_rename} works on metadata, not on the pieces of a
     * form. The name lives in the form model alone - the handler procedures keep their own names -
     * so the rename is the assignment plus the checks a person would make: a valid identifier, and
     * no other item already holding it.
     */
    public FormItemResult modifyFormItem(String projectName, String formFqn, String name,
            String newName, String titleRu, Boolean visible, Boolean enabled, boolean apply) {
        return modifyFormItem(projectName, formFqn, name, newName, titleRu, visible, enabled, Map.of(), apply);
    }

    public FormItemResult modifyFormItem(String projectName, String formFqn, String name,
            String newName, String titleRu, Boolean visible, Boolean enabled, Map<String, Object> settings,
            boolean apply) {
        Map<String, Object> options = settings == null ? Map.of() : new LinkedHashMap<>(settings);
        FormItemResult r = new FormItemResult();
        r.projectName = projectName;
        r.formFqn = formFqn;
        r.name = name;
        if (name == null || name.isBlank()) {
            r.message = "name is required - the form item to change";
            return r;
        }
        if (titleRu == null && visible == null && enabled == null && options.isEmpty()
                && (newName == null || newName.isBlank())) {
            r.message = "nothing to change - pass at least one of newName, titleRu, visible, enabled";
            return r;
        }
        if (newName != null && !newName.isBlank() && !IDENT.matcher(newName).matches()) {
            r.message = "newName is not a valid 1C identifier: \"" + newName
                    + "\" (letters/digits/underscore; must not start with a digit, no spaces)";
            return r;
        }
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }
        inspectItem(model, r, formFqn, name);
        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        r.ok = Boolean.TRUE.equals(r.present);
        final String[] settingsWarning = {null};
        if (r.ok) {
            String issue = model.executeReadonlyTask(new AbstractBmTask<String>("edt-bridge.modifyFormItem.settings") {
                @Override public String execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    FormItem item = form == null ? null : FormItemEdits.findUnique(form, name);
                    try {
                        if (item == null) { return "form item disappeared"; }
                        if (titleRu != null && !(item instanceof Titled)) { return "the item has no title"; }
                        if ((visible != null || enabled != null) && !(item instanceof Visible)) { return "the item has no visibility properties"; }
                        Version version = GatewaySupport.projectVersion(p);
                        Map<String, Object> resolvedOptions = FormColors.resolveSettings(
                                FormPictures.resolve(options, tx, version), tx, version);
                        FormItemEdits.validateSettings(item, resolvedOptions);
                        settingsWarning[0] = FormItemEdits.settingsWarning(item, resolvedOptions);
                        return null;
                    } catch (RuntimeException invalid) { return GatewaySupport.describeCause(invalid); }
                }
            });
            if (issue != null) { r.ok = false; r.message = issue; r.hint = validationHint(issue); }
        }
        boolean renaming = newName != null && !newName.isBlank() && !newName.equals(name);
        if (renaming) {
            for (String taken : r.takenNames) {
                if (newName.equalsIgnoreCase(taken)) {
                    r.ok = false;
                    r.nameAvailable = Boolean.FALSE;
                    r.message = "the form already has an item named \"" + taken + "\"";
                }
            }
            if (r.nameAvailable == null) {
                r.nameAvailable = Boolean.TRUE;
            }
        }
        StringBuilder what = new StringBuilder();
        if (renaming) {
            what.append(" name -> \"").append(newName).append('"');
        }
        if (titleRu != null) {
            what.append(" title -> \"").append(titleRu).append('"');
        }
        if (visible != null) {
            what.append(" visible -> ").append(visible);
        }
        if (enabled != null) {
            what.append(" enabled -> ").append(enabled);
        }
        r.plan = "Change item \"" + name + "\" of " + formFqn + ":" + what;
        if (!options.isEmpty()) { r.plan += " properties -> " + options; }
        if (!r.ok && r.message == null) {
            r.message = "the form has no item named \"" + name + "\"";
        }
        if (!apply) {
            if (r.ok && settingsWarning[0] != null) {
                r.warning = appendWarning(r.warning, settingsWarning[0]);
            }
            return r;
        }
        if (!r.ok) {
            r.message = r.message + " - apply refused (nothing written).";
            return r;
        }
        final String[] failure = {null};
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.modifyFormItem.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    FormItem item = (form == null) ? null : FormItemEdits.findUnique(form, name);
                    if (item == null) {
                        failure[0] = "the item disappeared between validation and apply";
                        return null;
                    }
                    Version version = GatewaySupport.projectVersion(p);
                    Map<String, Object> settings = FormColors.resolveSettings(
                            FormPictures.resolve(options, tx, version), tx, version);
                    FormItemEdits.validateSettings(item, settings);
                    applyItemSettings(item, settings, (FormItemContainer) item.eContainer(), form, version);
                    if (titleRu != null && item instanceof Titled) {
                        EMap<String, String> title = ((Titled) item).getTitle();
                        if (titleRu.isBlank()) {
                            title.removeKey("ru");
                        } else {
                            title.put("ru", titleRu);
                        }
                        markUserChanged(form, item, "title");
                    }
                    if (item instanceof Visible) {
                        if (visible != null) {
                            ((Visible) item).setVisible(visible.booleanValue());
                            markUserChanged(form, item, "visible");
                        }
                        if (enabled != null) {
                            ((Visible) item).setEnabled(enabled.booleanValue());
                            markUserChanged(form, item, "enabled");
                        }
                    } else if (visible != null || enabled != null) {
                        failure[0] = "item " + name + " has no visibility properties";
                        return null;
                    }
                    if (renaming) {
                        java.util.Set<String> existingLower = collectLowercaseItemNames(form);
                        item.setName(newName);
                        existingLower.add(newName.toLowerCase(java.util.Locale.ROOT));
                        markUserChanged(form, item, "name");
                        renameOwnChildren(item, name, newName, existingLower, r.renamedChildren);
                    }
                    r.id = Integer.valueOf(item.getId());
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        if (renaming) {
            r.name = newName;
        }
        finishItem(r, mm, model, formFqn, "changed item \"" + name + "\" of ");
        if (r.ok && settingsWarning[0] != null) {
            r.warning = appendWarning(r.warning, settingsWarning[0]);
        }
        return r;
    }

    /** Remove a form item, and with it everything nested inside. Destructive, hence {@code force}. */
    public FormItemResult removeFormItem(String projectName, String formFqn, String name, boolean force,
            boolean apply) {
        FormItemResult r = new FormItemResult();
        r.projectName = projectName;
        r.formFqn = formFqn;
        r.name = name;
        if (name == null || name.isBlank()) {
            r.message = "name is required - the form item to remove";
            return r;
        }
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        String diskProblem = FormFileSync.settle(p, model, formFqn);
        if (diskProblem != null) {
            r.message = diskProblem;
            return r;
        }
        inspectItem(model, r, formFqn, name);
        if (!r.formFound) {
            r.message = "form not found: " + formFqn;
            return r;
        }
        r.ok = Boolean.TRUE.equals(r.present) && !r.structural;
        if (r.structural) {
            r.message = "a structural command bar cannot be removed; remove its child items instead";
            return r;
        }
        r.plan = "Remove item \"" + name + "\" from " + formFqn
                + (r.createdColumns.isEmpty() ? ""
                        : " together with " + r.createdColumns.size() + " nested item(s)");
        if (!r.ok) {
            r.message = "the form has no item named \"" + name + "\"";
        } else if (!r.createdColumns.isEmpty()) {
            r.warning = "nested items go with it: " + String.join(", ", r.createdColumns);
        }
        if (!apply) {
            return r;
        }
        if (!r.ok) {
            r.message = r.message + " - apply refused (nothing removed).";
            return r;
        }
        if (!force) {
            r.ok = false;
            r.message = "removing a form item is destructive"
                    + (r.createdColumns.isEmpty() ? ""
                            : " and takes " + r.createdColumns.size() + " nested item(s) with it")
                    + " - apply refused; pass force=true to perform it.";
            return r;
        }
        final String[] failure = {null};
        try {
            model.execute(new AbstractBmTask<Object>("edt-bridge.removeFormItem.apply") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    FormItem item = (form == null) ? null : FormItemEdits.findUnique(form, name);
                    if (item == null) {
                        failure[0] = "the item disappeared between validation and apply";
                        return null;
                    }
                    if (!FormItemEdits.isListMember(item)) {
                        throw new IllegalArgumentException("a structural command bar cannot be removed");
                    }
                    EObject container = item.eContainer();
                    if (container instanceof FormItemContainer) {
                        ((FormItemContainer) container).getItems().remove(item);
                    } else {
                        form.getItems().remove(item);
                    }
                    return null;
                }
            });
        } catch (RuntimeException ex) {
            r.message = "apply failed (nothing committed): " + GatewaySupport.describeCause(ex);
            return r;
        }
        if (failure[0] != null) {
            r.message = "apply failed (nothing committed): " + failure[0];
            return r;
        }
        finishItem(r, mm, model, formFqn, "removed item \"" + name + "\" from ");
        return r;
    }

    // ---- shared plumbing for the form-item operations --------------------------------------------

    private void inspectItem(IBmModel model, FormItemResult r, String formFqn, String name) {
        model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.formItem.inspect") {
            @Override
            public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                Form form = resolveForm(tx, formFqn);
                if (form == null) {
                    return null;
                }
                r.formFound = true;
                collectItemNames(FormItemEdits.children(form), r.items);
                collectEveryItemName(form, r.takenNames);
                FormItem item = FormItemEdits.findUnique(form, name);
                r.present = Boolean.valueOf(item != null);
                if (item != null) {
                    r.structural = !FormItemEdits.isListMember(item);
                    r.id = item.getId();
                    r.properties = FormItemEdits.readSettings(item);
                }
                if (item instanceof FormItemContainer) {
                    collectItemNames(FormItemEdits.children((FormItemContainer) item), r.createdColumns);
                }
                return null;
            }
        });
    }

    private static void finishItem(FormItemResult r, IBmModelManager mm, IBmModel model, String formFqn,
            String what) {
        r.applied = true;
        try {
            String topFqn = formTopFqn(model, formFqn);
            IDtProject dtProject = mm.getDtProject(model);
            boolean exported = dtProject != null && topFqn != null && mm.forceExport(dtProject, topFqn);
            IProject wsProject = dtProject == null ? null : dtProject.getWorkspaceProject();
            List<String> requestedFqns = (topFqn != null && !topFqn.isBlank()) ? List.of(topFqn) : List.of();
            String verifyError = awaitAndVerifyFormExport(wsProject, model, formFqn, requestedFqns, null, List.of());
            if (wsProject != null) {
                FormValidationSupport.afterFormWrite(wsProject, model, formFqn);
            }
            model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.formItem.readback") {
                @Override public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    Form form = resolveForm(tx, formFqn);
                    FormItem item = form == null ? null : FormItemEdits.findUnique(form, r.name);
                    r.properties = item == null ? Map.of() : FormItemEdits.readSettings(item);
                    r.structural = item != null && !FormItemEdits.isListMember(item);
                    return null;
                }
            });
            if (verifyError != null) {
                r.ok = false;
                r.message = what + formFqn + " - ERROR: in-memory edit did not persist to Form.form on disk ("
                        + verifyError + ")";
                return;
            }
            r.message = what + formFqn
                    + (exported ? " (serialized to Form.form)"
                            : " - WARNING: committed in-memory but forceExport did not persist (Form.form "
                                    + "unchanged)");
        } catch (RuntimeException failed) {
            r.ok = false;
            r.message = "the form item was committed, but export/readback failed: " + GatewaySupport.describeCause(failed);
        }
    }

    private static DataPath dataPathOf(String path) {
        DataPath dp = FormFactory.eINSTANCE.createDataPath();
        for (String segment : path.split("\\.")) {
            if (!segment.isBlank()) {
                dp.getSegments().add(segment.trim());
            }
        }
        return dp;
    }

    static ManagedFormGroupType resolveGroupType(String spec) {
        if (spec == null || spec.isBlank()) {
            return ManagedFormGroupType.USUAL_GROUP;
        }
        String key = spec.trim().toLowerCase(Locale.ROOT).replace(" ", "").replace("_", "").replace("-", "");
        return GROUP_TYPES.get(key);
    }

    static final String ALLOWED_GROUP_TYPES = "UsualGroup, Page, Pages, CommandBar, ButtonGroup, ColumnGroup, Popup";

    static String unknownGroupTypeMessage(String raw) {
        String low = raw == null ? "" : raw.trim().toLowerCase(Locale.ROOT);
        String hint = (low.contains("button") || low.contains("bar") || low.contains("кноп"))
                ? " (for a bar of buttons on a form or inside a UsualGroup, use CommandBar)" : "";
        return "unknown groupType: \"" + raw + "\"" + hint
                + "; allowed groupTypes: " + ALLOWED_GROUP_TYPES
                + " (Russian names accepted)";
    }

    static String validateGroupPlacement(ManagedFormGroupType group, FormItemContainer parent) {
        if (group == null || parent == null) {
            return null;
        }
        boolean inCommandContainer = FormItemEdits.commandContainer(parent);
        if ((group == ManagedFormGroupType.BUTTON_GROUP || group == ManagedFormGroupType.POPUP)
                && !inCommandContainer) {
            String literal = group == ManagedFormGroupType.BUTTON_GROUP ? "ButtonGroup" : "Popup";
            return "groupType \"" + literal + "\" is only allowed inside a CommandBar (AutoCommandBar, CommandBar or Popup); "
                    + "to place a group of buttons on a form or inside a UsualGroup, use groupType=\"CommandBar\" "
                    + "(allowed groupTypes: " + ALLOWED_GROUP_TYPES + ")";
        }
        if (group == ManagedFormGroupType.COMMAND_BAR && inCommandContainer) {
            return "groupType \"CommandBar\" cannot be nested inside another CommandBar; "
                    + "use groupType=\"ButtonGroup\" or \"Popup\" inside a CommandBar "
                    + "(allowed groupTypes: " + ALLOWED_GROUP_TYPES + ")";
        }
        if (group == ManagedFormGroupType.COLUMN_GROUP && FormItemEdits.tableOf(parent) == null) {
            return "groupType \"ColumnGroup\" is only allowed inside a Table "
                    + "(allowed groupTypes: " + ALLOWED_GROUP_TYPES + ")";
        }
        if (group == ManagedFormGroupType.PAGE
                && (!(parent instanceof FormGroup g) || g.getType() != ManagedFormGroupType.PAGES)) {
            return "groupType \"Page\" is only allowed inside a Pages group "
                    + "(allowed groupTypes: " + ALLOWED_GROUP_TYPES + ")";
        }
        return null;
    }

    /** Depth-first search for an item by name. */
    private static FormItem findItem(List<FormItem> items, String name) {
        for (FormItem item : items) {
            if (name.equalsIgnoreCase(item.getName())) {
                return item;
            }
            if (item instanceof FormItemContainer) {
                FormItem nested = findItem(((FormItemContainer) item).getItems(), name);
                if (nested != null) {
                    return nested;
                }
            }
        }
        return null;
    }

    /**
     * Every item name the form carries, wherever it sits.
     *
     * <p>Not the same list as the item tree: the command bar, the extended tooltips and the context
     * menus are FEATURES of their owner, not entries in {@code getItems()}, and they hold names all
     * the same - measured on a live form, a rename to the command bar's name went through because
     * the tree did not mention it.
     */
    private static void collectEveryItemName(Form form, List<String> out) {
        java.util.Iterator<EObject> all = form.eAllContents();
        while (all.hasNext()) {
            EObject each = all.next();
            if (each instanceof FormItem && ((FormItem) each).getName() != null) {
                out.add(((FormItem) each).getName());
            }
        }
    }

    private static java.util.Set<String> collectLowercaseItemNames(Form form) {
        List<String> existingList = new ArrayList<>();
        collectEveryItemName(form, existingList);
        java.util.Set<String> existingLower = new java.util.HashSet<>(existingList.size() * 2);
        for (String n : existingList) {
            existingLower.add(n.toLowerCase(java.util.Locale.ROOT));
        }
        return existingLower;
    }

    /**
     * Rename the pieces EDT names after their owner - the extended tooltip, the context menu, a
     * table's command bar. They are not in {@code getItems()} (they are features of the item), so a
     * plain rename leaves them carrying the old name, which is exactly what the form editor does not
     * do. Renamed pieces are reported when {@code renamed} is non-null, and when {@code takenLower}
     * is provided every derived name is kept unique within the form.
     */
    static void renameOwnChildren(EObject item, String oldName, String newName, List<String> renamed) {
        renameOwnChildren(item, oldName, newName, null, renamed);
    }

    static void renameOwnChildren(EObject item, String oldName, String newName,
            java.util.Set<String> takenLower, List<String> renamed) {
        for (EObject child : item.eContents()) {
            if (child instanceof FormItem) {
                FormItem nested = (FormItem) child;
                String name = nested.getName();
                if (name != null && name.startsWith(oldName)) {
                    String candidate = newName + name.substring(oldName.length());
                    String chosen = candidate;
                    if (takenLower != null) {
                        int suffix = 1;
                        while (takenLower.contains(chosen.toLowerCase(java.util.Locale.ROOT))) {
                            chosen = candidate + suffix++;
                        }
                        takenLower.add(chosen.toLowerCase(java.util.Locale.ROOT));
                    }
                    nested.setName(chosen);
                    if (renamed != null) {
                        renamed.add(chosen);
                    }
                }
                renameOwnChildren(nested, oldName, newName, takenLower, renamed);
            }
        }
    }

    /** Depth-first search for a container item by name. */
    private static FormItemContainer findContainer(Form form, String name) {
        FormItem item = FormItemEdits.findUnique(form, name);
        return (item instanceof FormItemContainer) ? (FormItemContainer) item : null;
    }

    private static void collectItemNames(List<FormItem> items, List<String> out) {
        for (FormItem item : items) {
            if (item.getName() != null) {
                out.add(item.getName());
            }
            if (item instanceof FormItemContainer) {
                collectItemNames(FormItemEdits.children((FormItemContainer) item), out);
            }
        }
    }

    private static IFormItemManagementService formItemService() {
        Injector injector = formInjector();
        try {
            return (injector == null) ? null : injector.getInstance(IFormItemManagementService.class);
        } catch (RuntimeException e) {
            return null;
        }
    }
}
