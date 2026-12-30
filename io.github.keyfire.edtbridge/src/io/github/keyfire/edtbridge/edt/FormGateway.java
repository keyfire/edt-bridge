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

import java.lang.reflect.Constructor;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.Supplier;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.eclipse.core.resources.IFile;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.core.runtime.Platform;
import org.eclipse.emf.common.util.EMap;
import org.eclipse.emf.common.util.Enumerator;
import org.eclipse.emf.ecore.EAttribute;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.eclipse.emf.ecore.resource.Resource;
import org.eclipse.swt.SWT;
import org.eclipse.swt.custom.ScrolledComposite;
import org.eclipse.swt.events.MouseAdapter;
import org.eclipse.swt.events.MouseListener;
import org.eclipse.swt.graphics.Color;
import org.eclipse.swt.graphics.GC;
import org.eclipse.swt.graphics.Image;
import org.eclipse.swt.graphics.ImageData;
import org.eclipse.swt.graphics.ImageLoader;
import org.eclipse.swt.widgets.Composite;
import org.eclipse.swt.widgets.Display;
import org.eclipse.swt.widgets.Shell;
import org.eclipse.ui.PlatformUI;
import org.osgi.framework.Bundle;
import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.bm.integration.AbstractBmTask;
import com._1c.g5.v8.bm.integration.IBmModel;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import com._1c.g5.v8.dt.form.model.AbstractDataPath;
import com._1c.g5.v8.dt.form.model.Button;
import com._1c.g5.v8.dt.form.model.CommandHandler;
import com._1c.g5.v8.dt.form.model.CommandHandlerContainer;
import com._1c.g5.v8.dt.form.model.DataItem;
import com._1c.g5.v8.dt.form.model.DynamicListExtInfo;
import com._1c.g5.v8.dt.form.model.Decoration;
import com._1c.g5.v8.dt.form.model.EventHandler;
import com._1c.g5.v8.dt.form.model.FieldExtInfo;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormAttribute;
import com._1c.g5.v8.dt.form.model.FormAttributeAdditionalColumns;
import com._1c.g5.v8.dt.form.model.FormAttributeColumn;
import com._1c.g5.v8.dt.form.model.FormCommand;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.FormGroup;
import com._1c.g5.v8.dt.form.model.FormItem;
import com._1c.g5.v8.dt.form.model.FormItemContainer;
import com._1c.g5.v8.dt.form.model.FormParameter;
import com._1c.g5.v8.dt.form.model.FormStandardCommand;
import com._1c.g5.v8.dt.form.model.FormStandardCommandSource;
import com._1c.g5.v8.dt.form.model.InputFieldExtInfo;
import io.github.keyfire.edtbridge.core.FormClientLayout;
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
import com._1c.g5.v8.dt.form.layout.model.calculation.context.LFTargetPlatform;
import com._1c.g5.v8.dt.form.layout.model.description.ClientInterfaceScale;
import com._1c.g5.v8.dt.form.layout.model.description.ClientInterfaceTheme;
import com._1c.g5.v8.dt.form.layout.model.description.ClientInterfaceVariant;
import com._1c.g5.v8.dt.form.layout.model.platform.IPlatformVisualComputer;
import com._1c.g5.v8.dt.form.layout.service.HippoLayoutService;
import com._1c.g5.v8.dt.form.layout.service.IHippoLayModelSession;
import com._1c.g5.v8.dt.form.layout.service.ILayoutRenderService;
import com._1c.g5.v8.dt.form.layout.service.NativeRenderService;
import com._1c.g5.v8.dt.form.layout.service.LayoutTransformationService;
import com._1c.g5.v8.dt.form.layout.service.RenderServiceProvider;
import com._1c.g5.v8.dt.form.layout.service.TransformatorServiceProvider;
import com._1c.g5.v8.dt.form.mapping.cmi.FormCommandInterfaceMapping;
import com._1c.g5.v8.dt.form.mapping.core.MappingController;
import com._1c.g5.v8.dt.form.mapping.model.CommandInterfaceMapping;
import com._1c.g5.v8.dt.form.presentation.theme.IThemeProjection;
import com._1c.g5.v8.dt.mcore.Event;
import com._1c.g5.v8.dt.metadata.common.FillChecking;
import com._1c.g5.v8.dt.metadata.mdclass.AbstractForm;
import com._1c.g5.v8.dt.metadata.mdclass.BasicForm;
import com._1c.g5.v8.dt.metadata.mdclass.CompatibilityMode;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.platform.version.Version;
import com._1c.g5.v8.dt.mcore.Type;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.wiring.ServiceAccess;

/**
 * Managed-form reads and rendering: the form's visual items tree + attributes/commands/parameters/
 * events (getFormStructure), object picture export (exportPicture) and off-screen form rendering to
 * PNG via EDT's Hippo layout services (renderForm). Split out of the original model gateway to keep that
 * file focused; behaviour is unchanged.
 */
public final class FormGateway {
    public static final int DEFAULT_QUERY_LIMIT = 20000;
    /**
     * Dedicated single thread that owns the SWT Display used for form rendering – isolated from both
     * the MCP HTTP thread and a GUI workbench's main UI thread, so {@code edt_form_render} works in
     * either a headless CLI or a running GUI EDT without freezing the editor.
     */
    private static final ExecutorService RENDER_EXECUTOR = Executors.newSingleThreadExecutor(runnable -> {
        Thread t = new Thread(runnable, "edt-bridge-render");
        t.setDaemon(true);
        return t;
    });

    // ---- Managed form structure ------------------------------------------------------------

    /** A node in a form's visual items tree (a field, group, table, button, decoration, ...). */
    public static final class FormNode {
        public int id;
        public String name;
        public String kind;       // eClass simple name (FormField, FormGroup, Table, Button, Decoration, ...)
        public String itemType;   // the Managed*Type literal (InputField, UsualGroup, ...) when applicable
        public String dataPath;   // bound data path for data items (e.g. "Объект.Наименование"); null otherwise
        public String title;      // ru title, when present
        // Static (.form) properties – note these are the DESIGN values; BSL (e.g. ПриСозданииНаСервере)
        // may change them at runtime. null = not applicable to this item kind.
        public Boolean visible;
        public Boolean enabled;
        public Boolean readOnly;
        // command -> button: the command this button is wired to + how it is drawn. null otherwise.
        public String command;        // name of the referenced command (matches a form command, best-effort)
        public String representation; // ButtonRepresentation (Text / Picture / ...), when set
        public String placement;      // placement area in a command bar / menu, when set
        // per-item event handlers (columns/fields carry their own – e.g. a cell-click "Выбор"/Selection
        // handler – separate from the form-level handlers). Empty when the item has none.
        public List<FormEvt> handlers = new ArrayList<>();
        public Boolean cellHyperlink; // the cell is rendered as a clickable hyperlink (FormField only)
        // Input-field design props (InputField only) – password masking + the reveal ("eye") choice
        // button, the design-time signal for the "show a stored secret on the client" pattern. null = n/a.
        public Boolean passwordMode;              // the field masks input as ***
        public Boolean choiceButton;              // an in-field choice button is shown
        public Boolean choiceButtonPicture;       // a choice-button picture is set – the button carries a glyph (the eye)
        public String choiceButtonRepresentation; // where the choice button is drawn (non-Auto only)
        public Map<String, Object> properties = new LinkedHashMap<>();
        public Boolean hasChildren;
        public List<FormNode> children = new ArrayList<>();
    }

    /** One declarative conditional-appearance rule (УсловноеОформление) from the .form (DCS settings). */
    public static final class CondAppearance {
        public boolean use = true;
        public List<String> fields = new ArrayList<>();   // formatted fields (which cells get the styling)
        public List<String> filter = new ArrayList<>();   // selection conditions (left op right), best-effort
        public List<String[]> appearance = new ArrayList<>(); // [param, value] set styling, e.g. {ЦветТекста, ...}
    }

    /** A form data attribute. */
    public static final class FormAttr {
        public String name;
        public String valueType;  // rendered TypeDescription
        public boolean main;      // the form's main attribute (Объект / Список / ...)
        public String fillChecking;            // ShowError when the form checks the attribute, else absent
        public List<String> settingsSavedData; // paths kept in the form's saved settings, absent when none
        public DynamicListInfo dynamicList;
        public List<FormAttrColumn> columns = new ArrayList<>();  // own columns: a value table or tree
        public List<FormAttrAdditionalColumns> additionalColumns = new ArrayList<>();  // added to its tables
    }

    /** A column of a form attribute: its own, or one the form adds to a table of the attribute. */
    public static final class FormAttrColumn {
        public String name;
        public String valueType;  // rendered TypeDescription
        public String fillChecking;  // ShowError when the form checks the column, else absent
    }

    /** The columns a form adds to one table of an attribute, such as a tabular section of Объект. */
    public static final class FormAttrAdditionalColumns {
        public String tablePath;  // the table they belong to, e.g. Объект.Товары
        public List<FormAttrColumn> columns = new ArrayList<>();
    }

    /** Dynamic-list settings belong to the exact form attribute carrying the ext-info. */
    public static final class DynamicListInfo {
        public boolean customQuery;
        public String mainTable;
        public String queryText;
        public int queryTextLength;
        public boolean queryTextTruncated;
        public Boolean autoSaveUserSettings;
        public List<String> useAlways = new ArrayList<>();
        public Map<String, Object> listSettings;
    }

    /** One action handler entry on a form command (multiple appear on extension commands). */
    public static final class FormCmdHandler {
        public String name;
        public String callType;   // extension callType (Before / After / Override / ChangeAndValidate)
    }

    /** A form command. */
    public static final class FormCmd {
        public String name;
        public String title;      // ru, the caption of the command
        public String toolTip;    // ru, the tooltip, apart from the title
        public String handler;    // BSL action procedure, best-effort
        public String callType;   // extension callType on the command handler, when present
        public List<FormCmdHandler> handlers = new ArrayList<>(); // all extension handlers when >1
        public String actionPurpose;
        public String associatedTable;
        public String currentRowUse;
        public String selectedRowsUse;
    }

    /** A form parameter. */
    public static final class FormParam {
        public String name;
        public String valueType;  // rendered TypeDescription
        public boolean keyParameter;
        public String comment;
    }

    /** A standard auto-generated form command available on the form's command bar. */
    public static final class FormStandardCmd {
        public String name;           // platform standard command name (e.g. Write, PostAndClose, Generate)
        public String title;          // Russian caption (e.g. Записать, Провести и закрыть, Сформировать)
        public String buttonName;     // conventional 1C button item name (e.g. ФормаЗаписать, СформироватьОтчет)
        public boolean defaultCommand;
    }

    /** A form-level event handler (form event -> BSL procedure). */
    public static final class FormEvt {
        public String name;       // BSL handler procedure
        public String event;      // platform event name (e.g. ПриОткрытии / OnOpen)
        public String callType;   // extension callType (Before / After / Override / ChangeAndValidate)
    }

    /** Result of {@link #getFormStructure}. */
    public static final class FormDetails {
        public boolean found;
        public String fqn;
        public String type;       // eClass of the resolved object
        public String message;    // set when not found / not a form
        public String titleRu;
        public Boolean autoTitle;
        public int width;
        public int height;
        public boolean truncated; // item-tree node cap reached
        public List<FormAttr> attributes = new ArrayList<>();
        public List<FormCmd> commands = new ArrayList<>();
        public List<FormStandardCmd> standardCommands = new ArrayList<>();
        public FormNode autoCommandBar;
        public List<FormParam> parameters = new ArrayList<>();
        public List<FormEvt> handlers = new ArrayList<>();
        public List<CondAppearance> conditionalAppearance = new ArrayList<>(); // declarative .form rules
        public List<FormNode> items = new ArrayList<>();
    }

    /**
     * Read a managed form by FQN (e.g. "Catalog.Контрагенты.Form.ФормаЭлемента", "CommonForm.МояФорма")
     * from the live BM model: the visual items tree (fields/groups/tables/buttons/decorations with
     * data bindings) plus the form's attributes, commands, parameters and event handlers. The
     * forms's content/metadata are one unified {@link Form} top object in EDT. The items tree is
     * capped at {@code itemLimit} nodes (<= 0 means no cap); {@code truncated} flags an overflow.
     */
    public FormDetails getFormStructure(String projectName, String fqn, int itemLimit) {
        return getFormStructure(projectName, fqn, itemLimit, DEFAULT_QUERY_LIMIT);
    }

    public FormDetails getFormStructure(String projectName, String fqn, int itemLimit, int queryLimit) {
        return getFormStructure(projectName, fqn, itemLimit, queryLimit, null, 0);
    }

    public FormDetails getFormStructure(String projectName, String fqn, int itemLimit, int queryLimit,
            String rootItem, int maxDepth) {
        if (queryLimit < 1 || queryLimit > 100000) {
            throw new IllegalArgumentException("queryLimit must be between 1 and 100000 characters per dynamic list");
        }
        FormDetails d = new FormDetails();
        d.fqn = fqn;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            d.message = "project not found or closed: " + projectName;
            return d;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        if (mm == null) {
            d.message = "BM model manager unavailable";
            return d;
        }
        IBmModel model = mm.getModel(p);
        if (model == null) {
            d.message = "no BM model for project: " + projectName;
            return d;
        }
        final int cap = itemLimit > 0 ? itemLimit : Integer.MAX_VALUE;
        return model.executeReadonlyTask(new AbstractBmTask<FormDetails>("edt-bridge.formStructure") {
            @Override
            public FormDetails execute(IBmTransaction transaction, IProgressMonitor monitor) {
                FormDetails r = new FormDetails();
                r.fqn = fqn;
                // A common form is a top object (CommonForm); the editable content (items,
                // attributes) is the form.model.Form reached via BasicForm.getForm(). A catalog/
                // document form is NOT a top object – only its owner is – so resolve "Owner.Form.Name"
                // through the owner's "forms" feature.
                EObject mdForm = transaction.getTopObjectByFqn(fqn);
                Form form = asFormContent(mdForm);
                if (form == null) {
                    int idx = fqn.lastIndexOf(".Form.");
                    if (idx > 0) {
                        IBmObject owner = transaction.getTopObjectByFqn(fqn.substring(0, idx));
                        if (owner != null) {
                            BasicForm bf = findForm(owner, fqn.substring(idx + ".Form.".length()));
                            if (bf != null) {
                                mdForm = bf;
                                form = asFormContent(bf);
                            }
                        }
                    }
                }
                if (form == null) {
                    if (mdForm != null) {
                        r.type = mdForm.eClass().getName();
                        r.message = "not a form (resolved " + r.type + "): " + fqn;
                    } else {
                        r.message = "form not found: " + fqn;
                    }
                    return r;
                }
                r.type = mdForm.eClass().getName();
                r.found = true;
                r.titleRu = ruOf(form.getTitle());
                r.autoTitle = Boolean.valueOf(form.isAutoTitle());
                try {
                    r.width = form.getWidth();
                    r.height = form.getHeight();
                } catch (RuntimeException ignored) {
                    // dimensions are optional
                }
                for (FormAttribute a : form.getAttributes()) {
                    r.attributes.add(attributeOf(a, queryLimit));
                }
                for (FormCommand c : form.getFormCommands()) {
                    r.commands.add(commandOf(form, c));
                }
                collectStandardCommands(form, r);
                for (FormParameter pm : form.getParameters()) {
                    FormParam fp = new FormParam();
                    fp.name = pm.getName();
                    fp.valueType = GatewaySupport.renderType(pm.getValueType());
                    fp.keyParameter = pm.isKeyParameter();
                    String comment = pm.getComment();
                    if (comment != null && !comment.isBlank()) {
                        fp.comment = comment;
                    }
                    r.parameters.add(fp);
                }
                for (EventHandler h : FormHandlerEdits.allHandlers(form)) {
                    r.handlers.add(eventOf(h));
                }
                collectConditionalAppearance(form, r);
                int[] counter = {0};
                if (rootItem == null || rootItem.isEmpty()) {
                    try {
                        FormItem bar = form.getAutoCommandBar();
                        if (bar != null) {
                            r.autoCommandBar = nodeOf(bar, cap, counter, r, 1, maxDepth);
                        }
                    } catch (RuntimeException ignored) {
                        // autoCommandBar is optional
                    }
                }
                if (rootItem != null && !rootItem.isEmpty()) {
                    FormItem root = findItemByName(form, rootItem);
                    if (root == null) {
                        r.found = false;
                        r.message = "rootItem not found in form: " + rootItem;
                        return r;
                    }
                    FormNode n = nodeOf(root, cap, counter, r, 1, maxDepth);
                    if (n != null) {
                        r.items.add(n);
                    }
                } else {
                    for (FormItem it : FormItemEdits.children(form)) {
                        FormNode n = nodeOf(it, cap, counter, r, 1, maxDepth);
                        if (n != null) {
                            r.items.add(n);
                        }
                    }
                }
                return r;
            }
        });
    }

    static FormAttr attributeOf(FormAttribute attribute, int queryLimit) {
        FormAttr result = new FormAttr();
        result.name = attribute.getName();
        result.valueType = GatewaySupport.renderType(attribute.getValueType());
        result.main = attribute.isMain();
        if (attribute.getFillChecking() == FillChecking.SHOW_ERROR) {
            result.fillChecking = FillChecking.SHOW_ERROR.getLiteral();
        }
        for (AbstractDataPath path : attribute.getSettingsSavedData()) {
            if (path != null && path.getSegments() != null && !path.getSegments().isEmpty()) {
                if (result.settingsSavedData == null) {
                    result.settingsSavedData = new ArrayList<>();
                }
                result.settingsSavedData.add(String.join(".", path.getSegments()));
            }
        }
        if (attribute.getExtInfo() instanceof DynamicListExtInfo) {
            DynamicListExtInfo info = (DynamicListExtInfo) attribute.getExtInfo();
            DynamicListInfo dynamic = new DynamicListInfo();
            dynamic.customQuery = info.isCustomQuery();
            dynamic.mainTable = info.getMainTable() == null ? null : info.getMainTable().getName();
            String text = info.getQueryText();
            dynamic.queryTextLength = text == null ? 0 : text.length();
            dynamic.queryTextTruncated = text != null && text.length() > queryLimit;
            int end = text == null ? 0 : Math.min(text.length(), queryLimit);
            if (text != null && end > 0 && end < text.length() && Character.isHighSurrogate(text.charAt(end - 1))) { end--; }
            dynamic.queryText = text == null ? null : text.substring(0, end);
            dynamic.autoSaveUserSettings = Boolean.valueOf(info.isAutoSaveUserSettings());
            for (AbstractDataPath path : attribute.getNotDefaultUseAlwaysAttributes()) {
                if (path != null && path.getSegments() != null && !path.getSegments().isEmpty()) {
                    dynamic.useAlways.add(String.join(".", path.getSegments()));
                }
            }
            if (info.getListSettings() != null && !info.getListSettings().eIsProxy()) {
                dynamic.listSettings = DynamicListSettingsEdits.summarize(attribute.getName(), info.getListSettings());
            }
            result.dynamicList = dynamic;
        }
        for (FormAttributeColumn column : attribute.getColumns()) {
            result.columns.add(columnOf(column));
        }
        for (FormAttributeAdditionalColumns added : attribute.getAdditionalColumns()) {
            FormAttrAdditionalColumns table = new FormAttrAdditionalColumns();
            AbstractDataPath path = added.getTablePath();
            table.tablePath = path == null || path.getSegments() == null ? null : String.join(".", path.getSegments());
            for (FormAttributeColumn column : added.getColumns()) {
                table.columns.add(columnOf(column));
            }
            result.additionalColumns.add(table);
        }
        return result;
    }

    private static FormAttrColumn columnOf(FormAttributeColumn column) {
        FormAttrColumn result = new FormAttrColumn();
        result.name = column.getName();
        result.valueType = GatewaySupport.renderType(column.getValueType());
        if (column.getFillChecking() == FillChecking.SHOW_ERROR) {
            result.fillChecking = FillChecking.SHOW_ERROR.getLiteral();
        }
        return result;
    }

    /** The editable {@link Form} content of a resolved object: itself, or via its metadata form. */
    private Form asFormContent(EObject o) {
        if (o instanceof Form) {
            return (Form) o;
        }
        if (o instanceof BasicForm) {
            AbstractForm content = ((BasicForm) o).getForm();
            if (content instanceof Form) {
                return (Form) content;
            }
        }
        return null;
    }

    /** Find a named form among an owner object's "forms" (catalog/document/... subordinate forms). */
    private BasicForm findForm(EObject owner, String formName) {
        EStructuralFeature f = owner.eClass().getEStructuralFeature("forms");
        if (f == null || formName == null) {
            return null;
        }
        Object val;
        try {
            val = owner.eGet(f);
        } catch (RuntimeException e) {
            return null;
        }
        if (val instanceof List) {
            for (Object x : (List<?>) val) {
                if (x instanceof BasicForm && formName.equals(((MdObject) x).getName())) {
                    return (BasicForm) x;
                }
            }
        }
        return null;
    }

    private static FormItem findItemByName(Form form, String targetName) {
        FormItem autoBar = form.getAutoCommandBar();
        if (autoBar != null && targetName.equals(autoBar.getName())) {
            return autoBar;
        }
        for (FormItem top : FormItemEdits.children(form)) {
            FormItem match = findItemInSubtree(top, targetName);
            if (match != null) {
                return match;
            }
        }
        return null;
    }

    private static FormItem findItemInSubtree(FormItem item, String targetName) {
        if (item == null) {
            return null;
        }
        if (targetName.equals(item.getName())) {
            return item;
        }
        if (item instanceof FormItemContainer) {
            for (FormItem child : FormItemEdits.children((FormItemContainer) item)) {
                FormItem match = findItemInSubtree(child, targetName);
                if (match != null) {
                    return match;
                }
            }
        }
        return null;
    }

    /** Recursively build a form node, honouring the {@code cap} on total tree nodes and optional {@code maxDepth}. */
    private FormNode nodeOf(FormItem item, int cap, int[] counter, FormDetails r, int depth, int maxDepth) {
        if (item == null) {
            return null;
        }
        if (counter[0] >= cap) {
            r.truncated = true;
            return null;
        }
        counter[0]++;
        FormNode n = new FormNode();
        n.id = item.getId();
        n.name = item.getName();
        n.kind = item.eClass().getName();
        n.itemType = itemTypeOf(item);
        try {
            n.properties = FormItemEdits.readSettings(item);
        } catch (RuntimeException ignored) {
            // An unresolved optional property must not hide the rest of the form structure.
        }
        if (item instanceof DataItem) {
            n.dataPath = pathOf(((DataItem) item).getDataPath());
        }
        if (item instanceof Titled) {
            n.title = ruOf(((Titled) item).getTitle());
        }
        // Static .form properties (design-time values; runtime BSL may override).
        try {
            if (item instanceof Visible) {
                n.visible = ((Visible) item).isVisible();
                n.enabled = ((Visible) item).isEnabled();
            }
            if (item instanceof FormField) {
                FormField ff = (FormField) item;
                n.readOnly = ff.isReadOnly();
                n.cellHyperlink = ff.isCellHyperlink() ? Boolean.TRUE : null;
                readInputFieldProps(ff, n); // password / choice-button ("eye") design props
            } else if (item instanceof Table) {
                n.readOnly = ((Table) item).isReadOnly();
            }
            if (item instanceof Button) { // command -> button
                Button b = (Button) item;
                n.command = commandRefName(b.getCommandName());
                n.representation = enumName(b.getRepresentation());
                n.placement = enumName(b.getPlacementArea());
            }
            if (item instanceof EventHandlerContainer) { // per-item and item-extInfo event handlers
                for (EventHandler h : FormHandlerEdits.allHandlers(item)) {
                    n.handlers.add(eventOf(h));
                }
            }
        } catch (RuntimeException ignored) {
            // properties are best-effort
        }
        if (item instanceof FormItemContainer) {
            List<FormItem> kids = FormItemEdits.children((FormItemContainer) item);
            if (maxDepth > 0 && depth >= maxDepth) {
                if (!kids.isEmpty()) {
                    n.hasChildren = Boolean.TRUE;
                    r.truncated = true;
                }
            } else {
                for (FormItem child : kids) {
                    FormNode cn = nodeOf(child, cap, counter, r, depth + 1, maxDepth);
                    if (cn != null) {
                        n.children.add(cn);
                    }
                }
            }
        }
        return n;
    }

    /**
     * Input-field design props from the .form: РежимПароля (the field masks input) and the choice
     * ("eye") button – КнопкаВыбора / КартинкаКнопкиВыбора – the design-time signal for the reveal-password
     * idiom. Only an InputField carries these (its ext-info is InputFieldExtInfo); other field kinds have
     * none. Emits only the meaningful (true / present / non-Auto) value to keep the tree lean. The picture
     * is reported as presence, not a name (the .form ref is an EMF proxy, not a plain CommonPicture name).
     * Best-effort; never throws.
     */
    private void readInputFieldProps(FormField ff, FormNode n) {
        try {
            FieldExtInfo ext = ff.getExtInfo();
            if (!(ext instanceof InputFieldExtInfo)) {
                return;
            }
            InputFieldExtInfo in = (InputFieldExtInfo) ext;
            if (Boolean.TRUE.equals(in.getPasswordMode())) {
                n.passwordMode = Boolean.TRUE;
            }
            if (Boolean.TRUE.equals(in.getChoiceButton())) {
                n.choiceButton = Boolean.TRUE;
            }
            if (in.getChoiceButtonPicture() != null) {
                n.choiceButtonPicture = Boolean.TRUE;
            }
            String rep = enumName(in.getChoiceButtonRepresentation());
            if (rep != null && !"auto".equalsIgnoreCase(rep)) {
                n.choiceButtonRepresentation = rep;
            }
        } catch (RuntimeException ignored) {
            // design props are best-effort
        }
    }

    /** The Managed*Type literal of an item (field/group/button/decoration kind); null otherwise. */
    private String itemTypeOf(FormItem item) {
        Object t = null;
        try {
            if (item instanceof FormField) {
                t = ((FormField) item).getType();
            } else if (item instanceof FormGroup) {
                t = ((FormGroup) item).getType();
            } else if (item instanceof Button) {
                t = ((Button) item).getType();
            } else if (item instanceof Decoration) {
                t = ((Decoration) item).getType();
            }
        } catch (RuntimeException ignored) {
            // type is best-effort
        }
        return (t instanceof Enumerator) ? ((Enumerator) t).getName() : null;
    }

    /** Render a data path as a dotted string (e.g. "Объект.Наименование"); best-effort. */
    private String pathOf(AbstractDataPath dp) {
        if (dp == null) {
            return null;
        }
        try {
            List<String> segs = dp.getSegments();
            if (segs != null && !segs.isEmpty()) {
                return String.join(".", segs);
            }
            String s = dp.toString();
            return (s == null || s.isBlank()) ? null : s;
        } catch (RuntimeException e) {
            return null;
        }
    }

    /**
     * One form command as edt_form_structure lists it. The title is the caption of the command and the tooltip
     * is apart from it: the tooltip used to be shown as the title, so a title written by
     * edt_modify_form_command read back as unchanged.
     */
    FormCmd commandOf(FormCommand c) {
        return commandOf(null, c);
    }

    FormCmd commandOf(Form form, FormCommand c) {
        FormCmd fc = new FormCmd();
        fc.name = c.getName();
        fc.title = ruOf(c.getTitle());
        fc.toolTip = ruOf(c.getToolTip());
        populateCommandHandlers(c, fc);
        try {
            if (c.getActionPurpose() != null && !"Usual".equals(c.getActionPurpose().getLiteral())) {
                fc.actionPurpose = c.getActionPurpose().getLiteral();
            }
            fc.associatedTable = FormCommandEdits.associatedTableName(form, c);
            if (c.getCurrentRowUse() != null && !"Auto".equals(c.getCurrentRowUse().getLiteral())) {
                fc.currentRowUse = c.getCurrentRowUse().getLiteral();
            }
            if (c.getSelectedRowsUse() != null && !"Auto".equals(c.getSelectedRowsUse().getLiteral())) {
                fc.selectedRowsUse = c.getSelectedRowsUse().getLiteral();
            }
        } catch (RuntimeException ignored) {
            // command properties are best-effort
        }
        return fc;
    }

    /** BSL action procedure(s) backing a form command, including extension callType; best-effort. */
    private void populateCommandHandlers(FormCommand cmd, FormCmd out) {
        try {
            CommandHandlerContainer action = cmd.getAction();
            if (action == null) {
                return;
            }
            for (EObject ch : action.eContents()) {
                if (ch instanceof CommandHandler commandHandler) {
                    String h = commandHandler.getName();
                    if (h != null && !h.isBlank()) {
                        String callType = FormHandlerEdits.callTypeOf(commandHandler);
                        if (out.handler == null) {
                            out.handler = h;
                            out.callType = callType;
                        }
                        if (callType != null) {
                            FormCmdHandler entry = new FormCmdHandler();
                            entry.name = h;
                            entry.callType = callType;
                            out.handlers.add(entry);
                        }
                    }
                }
            }
        } catch (RuntimeException ignored) {
            // handler wiring is best-effort
        }
    }

    /** Map a form event handler to {procedure, event, callType}; the event name is best-effort. */
    FormEvt eventOf(EventHandler h) {
        FormEvt e = new FormEvt();
        e.name = h.getName();
        e.callType = FormHandlerEdits.callTypeOf(h);
        try {
            Event ev = h.getEvent();
            if (ev != null && !ev.eIsProxy()) {
                e.event = ev.getName();
            }
        } catch (RuntimeException ignored) {
            // event may be an unresolved proxy
        }
        return e;
    }

    /** Collect non-excluded standard auto-generated commands of the form (e.g. Write, PostAndClose, Generate). */
    private void collectStandardCommands(FormStandardCommandSource source, FormDetails r) {
        if (source == null) {
            return;
        }
        Set<String> excluded = new HashSet<>();
        try {
            for (FormStandardCommand cmd : source.getExcludedCommands()) {
                if (cmd != null && cmd.getName() != null) {
                    excluded.add(cmd.getName());
                }
            }
        } catch (RuntimeException ignored) {
            // optional
        }
        try {
            for (FormStandardCommand cmd : source.getCommands()) {
                if (cmd == null || cmd.getName() == null || excluded.contains(cmd.getName())
                        || cmd.isUsesExtraParameter() || !cmd.isCreateButton()) {
                    continue;
                }
                FormStandardCmd sc = new FormStandardCmd();
                sc.name = cmd.getName();
                sc.title = FormClientLayout.standardCommandTitle(sc.name, "ru");
                sc.buttonName = standardCommandButtonName(sc.name, sc.title);
                sc.defaultCommand = cmd.isDefaultCommand();
                r.standardCommands.add(sc);
            }
        } catch (RuntimeException ignored) {
            // standard commands are best-effort
        }
    }

    private static String standardCommandButtonName(String cmdName, String titleRu) {
        if ("Generate".equals(cmdName)) {
            return "СформироватьОтчет";
        }
        if ("Write".equals(cmdName)) {
            return "ФормаЗаписать";
        }
        if ("WriteAndClose".equals(cmdName)) {
            return "ФормаЗаписатьИЗакрыть";
        }
        if ("Post".equals(cmdName)) {
            return "ФормаПровести";
        }
        if ("PostAndClose".equals(cmdName)) {
            return "ФормаПровестиИЗакрыть";
        }
        if ("Close".equals(cmdName)) {
            return "ФормаЗакрыть";
        }
        if (titleRu != null && !titleRu.isBlank()) {
            StringBuilder camel = new StringBuilder("Форма");
            boolean upper = true;
            for (int i = 0; i < titleRu.length(); i++) {
                char ch = titleRu.charAt(i);
                if (Character.isLetterOrDigit(ch)) {
                    camel.append(upper ? Character.toUpperCase(ch) : ch);
                    upper = false;
                } else {
                    upper = true;
                }
            }
            if (camel.length() > "Форма".length()) {
                return camel.toString();
            }
        }
        return "Форма" + cmdName;
    }

    /** A command reference's name, best-effort (matches a form command in "commands"); never throws. */
    private String commandRefName(EObject cmd) {
        if (cmd == null) {
            return null;
        }
        try {
            EStructuralFeature nf = cmd.eClass().getEStructuralFeature("name");
            if (nf != null) {
                Object v = cmd.eGet(nf);
                if (v != null && !v.toString().isBlank()) {
                    return v.toString();
                }
            }
        } catch (RuntimeException ignored) {
            // name resolution is best-effort
        }
        return cmd.eClass().getName(); // last resort: the command kind
    }

    /** The literal name of an EMF enum value (Enumerator), or null. */
    private String enumName(Object e) {
        return (e instanceof Enumerator) ? ((Enumerator) e).getName() : null;
    }

    /**
     * Collect the form's declarative conditional appearance (УсловноеОформление) from the .form
     * (DCS settings): for each rule the formatted fields, the selection conditions and the set
     * appearance parameters. Rules built at runtime in BSL (УстановитьУсловноеОформление) are NOT
     * here – only what is stored declaratively in the .form. Best-effort; never throws.
     */
    private void collectConditionalAppearance(Form form, FormDetails r) {
        try {
            DataCompositionConditionalAppearance ca = form.getConditionalAppearance();
            if (ca == null) {
                return;
            }
            for (DataCompositionConditionalAppearanceItem it : ca.getItems()) {
                CondAppearance c = new CondAppearance();
                c.use = it.isUse();
                if (it.getSelection() != null) {
                    for (DataCompositionAppearanceField f : it.getSelection().getItems()) {
                        String fn = dcValueText(f.getField());
                        if (fn != null) {
                            c.fields.add(fn);
                        }
                    }
                }
                DataCompositionFilter filter = it.getFilter();
                if (filter != null) {
                    for (FilterItem fi : filter.getItems()) {
                        String cond = renderFilterItem(fi);
                        if (cond != null) {
                            c.filter.add(cond);
                        }
                    }
                }
                if (it.getAppearance() != null) {
                    for (DataCompositionParameterValue pv : it.getAppearance().getItems()) {
                        if (!pv.isUse()) {
                            continue;
                        }
                        String pname = (pv.getParameter() instanceof DataCompositionParameter)
                                ? ((DataCompositionParameter) pv.getParameter()).getValue()
                                : dcValueText(pv.getParameter());
                        if (pname == null) {
                            continue;
                        }
                        String val = (pv.getValues() != null && !pv.getValues().isEmpty())
                                ? dcValueText(pv.getValues().get(0)) : null;
                        c.appearance.add(new String[] { pname, val });
                    }
                }
                r.conditionalAppearance.add(c);
            }
        } catch (RuntimeException ignored) {
            // declarative conditional appearance is best-effort
        }
    }

    /** Render a DCS filter item (field comparison value) as a readable condition; best-effort. */
    private String renderFilterItem(FilterItem fi) {
        try {
            if (!(fi instanceof DataCompositionFilterItem)) {
                return fi.eClass().getName(); // a filter group (AND/OR) – note the kind, no deep render
            }
            DataCompositionFilterItem f = (DataCompositionFilterItem) fi;
            String left = dcValueText(f.getLeft());
            String op = enumName(f.getComparisonType());
            StringBuilder right = new StringBuilder();
            if (f.getRight() != null) {
                for (EObject rv : f.getRight()) {
                    String s = dcValueText(rv);
                    if (s != null) {
                        right.append(right.length() > 0 ? ", " : "").append(s);
                    }
                }
            }
            StringBuilder out = new StringBuilder(left != null ? left : "?");
            if (op != null) {
                out.append(' ').append(op);
            }
            if (right.length() > 0) {
                out.append(' ').append(right);
            }
            return out.toString();
        } catch (RuntimeException e) {
            return null;
        }
    }

    /**
     * Render a DCS / mcore value (a field reference or a literal) as readable text; best-effort.
     * DataCompositionField/Parameter expose getValue() (the dotted field / param name); other value
     * kinds fall back to a "value"/"name"/"content" attribute, else the eClass kind.
     */
    private String dcValueText(EObject v) {
        if (v == null) {
            return null;
        }
        try {
            if (v instanceof DataCompositionField) {
                return ((DataCompositionField) v).getValue();
            }
            if (v instanceof DataCompositionParameter) {
                return ((DataCompositionParameter) v).getValue();
            }
            for (String fname : new String[] { "value", "name", "content" }) {
                EStructuralFeature f = v.eClass().getEStructuralFeature(fname);
                if (f instanceof EAttribute) {
                    Object x = v.eGet(f);
                    if (x != null && !x.toString().isBlank()) {
                        return x.toString();
                    }
                }
            }
        } catch (RuntimeException ignored) {
            // value rendering is best-effort
        }
        return v.eClass().getName();
    }

    // ---- CommonPicture / binary resource export -------------------------------------------

    /** One variant of a CommonPicture (a row of the Picture.zip manifest). */
    public static final class PictureVariant {
        public String name;             // zip entry: "l", "400.png", "<hash>.svg", "Picture.png"
        public String screenDensity;    // ldpi / mdpi / hdpi / ... (DPI bucket)
        public String interfaceVariant; // version8_5 / version8_2 / version8_2_OrdinaryApp
        public String theme;            // theme name ("" = default)
        public boolean isTemplate;      // recolorable template picture
        public int glyphWidth;
        public int glyphHeight;
        public long sizeBytes;          // size of the entry in the zip
        public String contentType;      // image/svg+xml | image/png
    }

    /** Result of {@link #exportPicture}. */
    public static final class PictureResult {
        public boolean found;
        public String fqn;
        public String message;
        public String zipPath;          // project-relative Picture.zip path
        public List<PictureVariant> variants = new ArrayList<>();
        public String recommended;      // suggested variant name (8.5 vector/template first)
        // set only when a specific variant is requested:
        public String selectedName;
        public String selectedContentType;
        public long selectedSize;
        public String base64;
    }

    /**
     * Export a CommonPicture's content: list the variants from the Picture.zip manifest (DPI /
     * interface variant / theme / isTemplate) and, when {@code variant} is given, return that entry's
     * bytes as base64. {@code variant} accepts an exact entry name, or "svg" (the vector master) /
     * "best" (svg else the largest PNG). Resolves CommonPicture.&lt;name&gt; to
     * &lt;project&gt;/src/CommonPictures/&lt;name&gt;. A standalone Picture.svg has one variant.
     * Read-only; never throws.
     */
    public PictureResult exportPicture(String projectName, String fqn, String variant) {
        PictureResult r = new PictureResult();
        r.fqn = fqn;
        try {
            IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
            if (!p.exists() || !p.isOpen()) {
                r.message = "project not found or closed: " + projectName;
                return r;
            }
            String name = null;
            if (fqn != null) {
                int dot = fqn.indexOf('.');
                if (dot > 0 && fqn.substring(0, dot).equalsIgnoreCase("CommonPicture")) {
                    name = fqn.substring(dot + 1);
                }
            }
            if (name == null || name.isBlank()) {
                r.message = "expected CommonPicture.<name>, got: " + fqn;
                return r;
            }
            String src = p.getFolder("src").exists() ? "src/" : "";
            String picturePath = src + "CommonPictures/" + name + "/";
            IFile zip = p.getFile(picturePath + "Picture.zip");
            Map<String, byte[]> entries = new java.util.LinkedHashMap<>();
            String manifestXml = null;
            if (zip.exists() && zip.getLocation() != null) {
                r.zipPath = zip.getProjectRelativePath().toString();
                try (java.util.zip.ZipFile zf = new java.util.zip.ZipFile(zip.getLocation().toFile())) {
                    java.util.Enumeration<? extends java.util.zip.ZipEntry> en = zf.entries();
                    while (en.hasMoreElements()) {
                        java.util.zip.ZipEntry ze = en.nextElement();
                        if (ze.isDirectory()) {
                            continue;
                        }
                        byte[] bytes = zf.getInputStream(ze).readAllBytes();
                        entries.put(ze.getName(), bytes);
                        if (ze.getName().equalsIgnoreCase("manifest.xml")) {
                            manifestXml = new String(bytes, StandardCharsets.UTF_8);
                        }
                    }
                }
            } else {
                IFile svg = p.getFile(picturePath + "Picture.svg");
                if (!svg.exists() || svg.getLocation() == null) {
                    r.message = "Picture.zip or Picture.svg not found for CommonPicture." + name;
                    return r;
                }
                try (java.io.InputStream input = svg.getContents()) {
                    entries.put(svg.getName(), input.readAllBytes());
                }
            }
            parsePictureManifest(manifestXml, entries, r);
            r.recommended = recommendVariant(r.variants);
            r.found = true;
            if (variant != null && !variant.isBlank()) {
                String pick = resolveVariantName(variant, r);
                byte[] bytes = pick != null ? entries.get(pick) : null;
                if (bytes == null) {
                    r.message = "variant not found: " + variant;
                } else {
                    r.selectedName = pick;
                    r.selectedSize = bytes.length;
                    r.selectedContentType = contentTypeOf(pick);
                    r.base64 = java.util.Base64.getEncoder().encodeToString(bytes);
                }
            }
            return r;
        } catch (Exception e) {
            r.message = e.getClass().getSimpleName() + (e.getMessage() != null ? ": " + e.getMessage() : "");
            return r;
        }
    }

    /** Build variants from the manifest's {@code <PictureVariant/>} rows; defensive fallback to raw entries. */
    private void parsePictureManifest(String xml, Map<String, byte[]> entries, PictureResult r) {
        java.util.Set<String> seen = new java.util.HashSet<>();
        if (xml != null) {
            java.util.regex.Matcher m =
                    java.util.regex.Pattern.compile("<PictureVariant\\b([^>]*)/>").matcher(xml);
            while (m.find()) {
                String attrs = m.group(1);
                PictureVariant v = new PictureVariant();
                v.name = attr(attrs, "name");
                v.screenDensity = attr(attrs, "screenDensity");
                v.interfaceVariant = attr(attrs, "interfaceVariant");
                v.theme = attr(attrs, "theme");
                v.isTemplate = "true".equalsIgnoreCase(attr(attrs, "isTemplate"));
                v.glyphWidth = intAttr(attrs, "glyphWidth");
                v.glyphHeight = intAttr(attrs, "glyphHeight");
                if (v.name != null) {
                    byte[] b = entries.get(v.name);
                    v.sizeBytes = b != null ? b.length : 0;
                    v.contentType = contentTypeOf(v.name);
                    seen.add(v.name);
                }
                r.variants.add(v);
            }
        }
        for (Map.Entry<String, byte[]> e : entries.entrySet()) {
            if (e.getKey().equalsIgnoreCase("manifest.xml") || seen.contains(e.getKey())) {
                continue;
            }
            PictureVariant v = new PictureVariant();
            v.name = e.getKey();
            v.sizeBytes = e.getValue().length;
            v.contentType = contentTypeOf(e.getKey());
            r.variants.add(v);
        }
    }

    private static String attr(String attrs, String key) {
        java.util.regex.Matcher m =
                java.util.regex.Pattern.compile(key + "=\"([^\"]*)\"").matcher(attrs);
        return m.find() ? m.group(1) : null;
    }

    private static int intAttr(String attrs, String key) {
        String s = attr(attrs, key);
        try {
            return s != null ? Integer.parseInt(s.trim()) : 0;
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    private static String contentTypeOf(String name) {
        if (name == null) {
            return null;
        }
        String n = name.toLowerCase();
        if (n.endsWith(".png")) {
            return "image/png";
        }
        if (n.endsWith(".svg") || n.equals("l")) {
            return "image/svg+xml";
        }
        return "application/octet-stream";
    }

    /** Suggested variant: the vector/template master (8.5 SVG) if present, else the largest PNG. */
    private String recommendVariant(List<PictureVariant> vs) {
        PictureVariant svg = null;
        PictureVariant largestPng = null;
        for (PictureVariant v : vs) {
            if ("image/svg+xml".equals(v.contentType)
                    && (svg == null || "version8_5".equals(v.interfaceVariant))) {
                svg = v;
            } else if ("image/png".equals(v.contentType)
                    && (largestPng == null || v.sizeBytes > largestPng.sizeBytes)) {
                largestPng = v;
            }
        }
        PictureVariant pick = svg != null ? svg : largestPng;
        return pick != null ? pick.name : null;
    }

    /** Map a {@code variant} argument ("svg" / "best" / an exact entry name) to a zip entry name. */
    private String resolveVariantName(String variant, PictureResult r) {
        if ("svg".equalsIgnoreCase(variant)) {
            for (PictureVariant v : r.variants) {
                if ("image/svg+xml".equals(v.contentType)) {
                    return v.name;
                }
            }
            return null;
        }
        if ("best".equalsIgnoreCase(variant)) {
            return r.recommended;
        }
        return variant; // exact entry name
    }

    /** Russian entry of a localized string map (falls back to the first value); null-safe. */
    private String ruOf(EMap<String, String> m) {
        if (m == null || m.isEmpty()) {
            return null;
        }
        String ru = m.get("ru");
        if (ru != null && !ru.isBlank()) {
            return ru;
        }
        for (String v : m.values()) {
            if (v != null && !v.isBlank()) {
                return v;
            }
        }
        return null;
    }

    // ---- Managed form rendering (EDT native offscreen render → PNG) ------------------------------

    /** Result of {@link #renderForm}. */
    public static final class RenderResult {
        public boolean ok;
        public String fqn;
        public String message;
        public String pngPath;
        public Integer width;
        public Integer height;
        public String variant;
        public String theme;
        public RenderDiagnostics diagnostics;
        /** The laid-out form model (HippoLayForm) as JSON, when asked for; null otherwise. */
        public com.google.gson.JsonElement layModel;
    }

    /** Observed state of the visual subsystem for the render attempt. */
    public static final class RenderDiagnostics {
        public final String runtime;
        public final String swtPlatform = SWT.getPlatform();
        public final boolean x11DisplayConfigured = hasDisplayVariable("DISPLAY");
        public final boolean waylandDisplayConfigured = hasDisplayVariable("WAYLAND_DISPLAY");
        public boolean displayInitialized;
        public Boolean nativeRendererEnabled;
        public Boolean bufferedRendererEnabled;
        public String stage = "swt-display";

        RenderDiagnostics(boolean gui) {
            runtime = gui ? "gui" : "headless";
        }

        RenderDiagnostics(String mode) {
            runtime = mode;
        }

        private static boolean hasDisplayVariable(String name) {
            String value = System.getenv(name);
            return value != null && !value.isBlank();
        }
    }

    /**
     * Render a managed form to a PNG via EDT's native offscreen renderer (the engine behind the form
     * editor's WYSIWYG preview): build an offscreen SWT scaffold, a desktop theme projection for the
     * chosen interface variant (TAXI / VERSION8_5) + theme, then drive {@code HippoLayoutService
     * .createHippoSession(...)} inside a read transaction and save {@code session.getFormImageData()}.
     * Runs on the workbench Display thread in GUI EDT or a dedicated Display thread in headless EDT.
     */
    public RenderResult renderForm(String projectName, String fqn, String variantName, String themeName,
            String densityName, int commonRatio, int width, int height, int scale, String outPath) {
        return renderForm(projectName, fqn, variantName, themeName, densityName, commonRatio, width, height, scale,
                outPath, false);
    }

    /**
     * As above; when {@code layModel} is true (engine "model" / "client"), builds the client view
     * model directly from the BM {@link Form} inside a read-only transaction without SWT, native
     * visualizers, or {@code HippoLayoutService}.
     */
    public RenderResult renderForm(String projectName, String fqn, String variantName, String themeName,
            String densityName, int commonRatio, int width, int height, int scale, String outPath,
            boolean layModel) {
        if (layModel) {
            return buildClientModel(projectName, fqn, variantName, themeName);
        }
        RenderResult r = new RenderResult();
        r.fqn = fqn;
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        if (mm == null) {
            r.message = "BM model manager unavailable";
            return r;
        }
        IBmModel model = mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        final ClientInterfaceVariant variant = parseVariant(variantName);
        final ClientInterfaceTheme theme = parseTheme(themeName);
        final ClientInterfaceScale density = parseScale(densityName);
        final int ratio = commonRatio > 0 ? commonRatio : 100;
        final int w = width > 0 ? width : 1280;
        final int h = height > 0 ? height : 800;

        final int zoom = scale;
        // Where to run the render depends on the runtime. The native renderer's setWindows() disposes
        // widgets it owns, and in a GUI EDT those belong to the workbench's main-thread Display – so
        // the render MUST run on that thread (a private Display throws "Invalid thread access" inside
        // setWindows). Headless CLI has no workbench Display, so there we own a private one on a
        // dedicated single thread (created once, reused). Pick per runtime:
        try {
            Display workbenchDisplay = workbenchDisplayOrNull();
            boolean gui = workbenchDisplay != null && !workbenchDisplay.isDisposed();
            r.diagnostics = new RenderDiagnostics(gui);
            if (gui) {
                // GUI EDT: marshal onto the workbench UI thread. syncExec briefly blocks the editor
                // for the render (~1-2 s) – the same thread EDT's own form preview uses.
                final Display wd = workbenchDisplay;
                wd.syncExec(() -> renderOnUi(r, wd, model, mm, fqn, variant, theme, density, ratio, w, h, zoom, outPath));
            } else {
                // Headless CLI: private Display on the dedicated render thread.
                RENDER_EXECUTOR.submit(() -> {
                    Display d = Display.findDisplay(Thread.currentThread());
                    if (d == null) {
                        d = new Display();
                    }
                    renderOnUi(r, d, model, mm, fqn, variant, theme, density, ratio, w, h, zoom, outPath);
                    return null;
                }).get();
            }
        } catch (Exception e) {
            if (r.message == null) {
                r.message = describeThrowable(e);
                if (r.diagnostics != null && !r.diagnostics.displayInitialized
                        && "headless".equals(r.diagnostics.runtime) && "gtk".equals(r.diagnostics.swtPlatform)) {
                    r.message = "EDT could not initialize a graphical session. Start headless EDT with a working "
                            + "X server such as Xvfb, or use the form preview in GUI EDT. " + r.message;
                }
            }
        }
        return r;
    }

    /**
     * Build the client view model ({@code layModel}) directly from the BM {@link Form} in a
     * read-only transaction. Does not initialize SWT or invoke {@code HippoLayoutService} /
     * {@code NativeRenderService}, so {@code engine: "client"} works in headless environments
     * without a display server or EDT's native form visualizer libraries.
     */
    public RenderResult buildClientModel(String projectName, String fqn, String variantName, String themeName) {
        RenderResult r = new RenderResult();
        r.fqn = fqn;
        RenderDiagnostics diagnostics = new RenderDiagnostics("direct");
        diagnostics.stage = "direct-model";
        r.diagnostics = diagnostics;

        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        if (!p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        IBmModelManager mm = ServiceAccess.get(IBmModelManager.class);
        if (mm == null) {
            r.message = "BM model manager unavailable";
            return r;
        }
        IBmModel model = mm.getModel(p);
        if (model == null) {
            r.message = "no BM model for project: " + projectName;
            return r;
        }
        final ClientInterfaceVariant variant = parseVariant(variantName);
        final ClientInterfaceTheme theme = parseTheme(themeName);
        final boolean v85 = variant == ClientInterfaceVariant.VERSION8_5;
        try {
            model.executeReadonlyTask(new AbstractBmTask<Object>("edt-bridge.clientFormModel") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    EObject mdForm = tx.getTopObjectByFqn(fqn);
                    Form form = asFormContent(mdForm);
                    if (form == null) {
                        int idx = fqn.lastIndexOf(".Form.");
                        if (idx > 0) {
                            EObject owner = tx.getTopObjectByFqn(fqn.substring(0, idx));
                            if (owner != null) {
                                mdForm = findForm(owner, fqn.substring(idx + ".Form.".length()));
                                form = asFormContent(mdForm);
                            }
                        }
                    }
                    if (form == null) {
                        r.message = "form not found / not a form: " + fqn;
                        return null;
                    }
                    DirectFormClientModel.Built built = DirectFormClientModel.build(tx, form, mdForm, v85);
                    com.google.gson.JsonObject o = new com.google.gson.JsonObject();
                    o.addProperty("languageCode", built.languageCode);
                    o.addProperty("interface", v85 ? "v85" : "taxi");
                    o.add("form", formFacts(form, mdForm, built.languageCode));
                    o.add("lay", built.lay);
                    o.add("emptyGroups", emptyGroups(form));
                    try {
                        CommandInterfaceMapping cmi = buildCmi(form, model, mm);
                        if (cmi != null) {
                            o.add("commandInterface", new FormClientView(built.languageCode, v85, 4000).plain(cmi));
                            o.add("navigation", navigationItems(tx, cmi, built.languageCode));
                        }
                    } catch (Throwable cmiError) {
                        o.addProperty("commandInterfaceError", cmiError.toString());
                    }
                    o.addProperty("truncated", built.truncated);
                    r.layModel = o;
                    r.ok = true;
                    r.variant = variant.getName();
                    r.theme = theme.getName();
                    diagnostics.stage = "complete";
                    return null;
                }
            });
        } catch (Throwable t) {
            if (r.message == null) {
                r.message = describeThrowable(t);
            }
        }
        return r;
    }

    /** The workbench's main-thread Display in a GUI EDT, or null when running headless (CLI). */
    private static Display workbenchDisplayOrNull() {
        try {
            if (PlatformUI.isWorkbenchRunning()) {
                return PlatformUI.getWorkbench().getDisplay();
            }
        } catch (Throwable ignore) {
            // No workbench (headless) – fall through to null.
        }
        return null;
    }

    /** The whole render, on the SWT UI thread. Fills {@code r}; never throws. */
    private void renderOnUi(RenderResult r, Display d, IBmModel model, IBmModelManager mm, String fqn,
            ClientInterfaceVariant variant, ClientInterfaceTheme theme, ClientInterfaceScale scale,
            int commonRatio, int w, int h, int zoom, String outPath) {
        final boolean isDark = theme == ClientInterfaceTheme.ECIT_DARK;
        final LFTargetPlatform targetPlatform = LFTargetPlatform.ELFT_THIN_THICK_CLIENT;
        final Version version = Version.LATEST;

        Shell shell = null;
        ScrolledComposite scrolled = null;
        Image scratch = null;
        Image winImg = null;
        GC gc = null;
        IThemeProjection projection = null;
        ILayoutRenderService renderService = null;
        LayoutTransformationService transformator = null;
        RenderDiagnostics diagnostics = r.diagnostics;
        diagnostics.displayInitialized = true;
        try {
            diagnostics.stage = "renderer-settings";
            diagnostics.nativeRendererEnabled = NativeRenderService.isNativeRender();
            BufferedEdtRenderer bufferedApi = BufferedEdtRenderer.probe();
            if (bufferedApi == null) {
                diagnostics.bufferedRendererEnabled = false;
                r.message = "EDT's buffered offscreen form renderer is not available in this EDT version "
                        + "(removed in EDT 2027.1). Use engine=\"client\" (the default in edt-bridge-mcp) "
                        + "or edt_test_form for live client screenshots.";
                return;
            }
            diagnostics.bufferedRendererEnabled = bufferedApi.isBufferedRender();
            if (!diagnostics.nativeRendererEnabled) {
                r.message = "EDT's native form renderer is disabled. Start EDT with -DnativeFormLayoutRender=true.";
                return;
            }
            if (!diagnostics.bufferedRendererEnabled) {
                r.message = "EDT's buffered form renderer is disabled. "
                        + "Start EDT with -DnativeFormBufferedLayoutRender=true to capture PNG files.";
                return;
            }
            diagnostics.stage = "swt-window";
            // 1) offscreen SWT scaffold (the native renderer casts only to Composite / ScrolledComposite)
            shell = new Shell(d, SWT.NO_TRIM);
            shell.setSize(w, h);
            scrolled = new ScrolledComposite(shell, SWT.H_SCROLL | SWT.V_SCROLL);
            scrolled.setBounds(0, 0, w, h);
            Composite formComposite = new Composite(scrolled, SWT.NONE);
            formComposite.setBounds(0, 0, w, h);
            scrolled.setContent(formComposite);
            // Realize the native window off-screen so the native renderer has a valid device context
            // (it draws into the composite's OS handle; an unrealized/zero-state window has none).
            shell.setLocation(-32000, -32000);
            shell.open();
            shell.setVisible(false);
            formComposite.layout();
            Color bg = d.getSystemColor(SWT.COLOR_WHITE);

            // 2) theme projection for the chosen variant (HippoThemeTaxi lives in a non-exported
            //    package → reflection). Compatibility mode comes from the configuration.
            diagnostics.stage = "theme";
            CompatibilityMode compat = readCompatibilityMode(model);
            scratch = new Image(d, 1, 1);
            gc = new GC(scratch);
            projection = IThemeProjection.createDesktopProjection(gc);
            setHippoTheme(projection, createHippoTheme(isDark, targetPlatform, variant, compat));
            IPlatformVisualComputer pvc = projection.getPlatformVisualComputer();
            pvc.setCommonRatio(commonRatio);

            // 3) services + wire the offscreen windows. EDT's own composite doubles as the image
            //    supplier + mouse listener, so a null supplier/listener trips SWT's null check –
            //    pass a real backing image and a no-op listener.
            diagnostics.stage = "renderer-services";
            renderService = new RenderServiceProvider().get(version);
            transformator = new TransformatorServiceProvider().get();
            winImg = new Image(d, w, h);
            final Image suppliedImg = winImg;
            bufferedApi.setWindows(renderService, formComposite, bg, () -> suppliedImg, scrolled, new MouseAdapter() {
            });

            final ILayoutRenderService rs = renderService;
            final LayoutTransformationService ts = transformator;
            final IPlatformVisualComputer fpvc = pvc;
            final BufferedEdtRenderer api = bufferedApi;
            final ImageData[] out = {null};
            final String[] err = {null};
            // 4) drive the render in a read-WRITE transaction that is ROLLED BACK: the layout/render
            //    pipeline mutates the form model (e.g. setVerticalScroll), so a read-only transaction
            //    fails; executeAndRollback is what EDT's own WYSIWYG uses – changes never persist.
            diagnostics.stage = "hippo-session";
            model.executeAndRollback(new AbstractBmTask<Object>("edt-bridge.renderForm") {
                @Override
                public Object execute(IBmTransaction tx, IProgressMonitor monitor) {
                    EObject mdForm = tx.getTopObjectByFqn(fqn);
                    Form form = asFormContent(mdForm);
                    if (form == null) {
                        int idx = fqn.lastIndexOf(".Form.");
                        if (idx > 0) {
                            EObject owner = tx.getTopObjectByFqn(fqn.substring(0, idx));
                            if (owner != null) {
                                mdForm = findForm(owner, fqn.substring(idx + ".Form.".length()));
                                form = asFormContent(mdForm);
                            }
                        }
                    }
                    if (form == null) {
                        err[0] = "form not found / not a form: " + fqn;
                        return null;
                    }
                    CommandInterfaceMapping cmi = buildCmi(form, model, mm);
                    try {
                        IHippoLayModelSession session = api.createHippoSession(
                                tx, form, ts, rs, fpvc, cmi, variant, theme, targetPlatform, scale,
                                w, h, version);
                        try {
                            out[0] = api.getFormImageData(session);
                        } finally {
                            session.dispose();
                        }
                    } catch (Throwable t) {
                        err[0] = describeThrowable(t);
                    }
                    return null;
                }
            });
            if (err[0] != null) {
                r.message = err[0];
                return;
            }
            if (out[0] == null) {
                r.message = "EDT's native form renderer returned no image. See .metadata/.log in the EDT workspace "
                        + "for form layout or visualizer startup errors and verify the graphical session. "
                        + "Look for native worker crash reports (hs_err_pid*.log) in the EDT working directory. "
                        + "Use the form preview in a working GUI EDT session. For an external data "
                        + "processor, build its EPF and run edt-bridge-mcp test-form against an explicitly "
                        + "selected test infobase to verify a form command.";
                return;
            }
            diagnostics.stage = "png-output";
            // The native render is fixed at 100% (device zoom crashes the native renderer headless),
            // so scale > 100 raster-upscales the finished PNG to match a Hi-DPI screen.
            ImageData img = out[0];
            if (zoom > 100) {
                img = img.scaledTo(Math.round(img.width * zoom / 100f), Math.round(img.height * zoom / 100f));
            }
            ImageLoader loader = new ImageLoader();
            loader.data = new ImageData[] {img};
            loader.save(outPath, SWT.IMAGE_PNG);
            r.ok = true;
            r.pngPath = outPath;
            r.width = img.width;
            r.height = img.height;
            r.variant = variant.getName();
            r.theme = theme.getName();
            diagnostics.stage = "complete";
        } catch (Throwable t) {
            r.message = describeThrowable(t);
        } finally {
            disposeQuietly(gc);
            disposeQuietly(scratch);
            disposeQuietly(winImg);
            try {
                if (projection != null) {
                    projection.dispose();
                }
            } catch (RuntimeException ignored) {
                // best-effort
            }
            try {
                if (transformator != null) {
                    transformator.dispose();
                }
            } catch (RuntimeException ignored) {
                // best-effort
            }
            try {
                if (renderService != null) {
                    renderService.dispose();
                }
            } catch (RuntimeException ignored) {
                // best-effort
            }
            if (shell != null) {
                shell.dispose();
            }
        }
    }

    /** Russian type names of command interface items and the English ones a top object FQN takes. */
    private static final Map<String, String> MD_TYPES = Map.ofEntries(
            Map.entry("Справочник", "Catalog"), Map.entry("Документ", "Document"),
            Map.entry("РегистрСведений", "InformationRegister"), Map.entry("РегистрНакопления", "AccumulationRegister"),
            Map.entry("РегистрБухгалтерии", "AccountingRegister"), Map.entry("РегистрРасчета", "CalculationRegister"),
            Map.entry("ЖурналДокументов", "DocumentJournal"), Map.entry("ПланВидовХарактеристик", "ChartOfCharacteristicTypes"),
            Map.entry("ПланСчетов", "ChartOfAccounts"), Map.entry("ПланВидовРасчета", "ChartOfCalculationTypes"),
            Map.entry("ПланОбмена", "ExchangePlan"), Map.entry("БизнесПроцесс", "BusinessProcess"),
            Map.entry("Задача", "Task"), Map.entry("Обработка", "DataProcessor"), Map.entry("Отчет", "Report"),
            Map.entry("ОбщаяКоманда", "CommonCommand"), Map.entry("Перечисление", "Enum"));

    /**
     * Commands of the form's navigation panel ("Go to" and the like) with the titles the client shows:
     * the presentation of the object each one opens. The 8.5 client lists them under "Основное", Taxi
     * shows them as links above the command bar.
     */
    private static com.google.gson.JsonArray navigationItems(IBmTransaction tx, CommandInterfaceMapping cmi, String lang) {
        com.google.gson.JsonArray items = new com.google.gson.JsonArray();
        for (java.util.Iterator<EObject> it = cmi.eAllContents(); it.hasNext();) {
            EObject x = it.next();
            if (!"AutoGroupItem".equals(x.eClass().getName())) {
                continue;
            }
            EObject panel = x.eContainer();
            while (panel != null && !"Panel".equals(panel.eClass().getName())) {
                panel = panel.eContainer();
            }
            String panelName = panel == null ? "" : String.valueOf(panel.eGet(panel.eClass().getEStructuralFeature("name")));
            if (!panelName.toLowerCase(java.util.Locale.ROOT).contains("navigation")) {
                continue;
            }
            EStructuralFeature nf = x.eClass().getEStructuralFeature("name");
            String name = nf == null ? null : String.valueOf(x.eGet(nf));
            if (name == null) {
                continue;
            }
            com.google.gson.JsonObject item = new com.google.gson.JsonObject();
            item.addProperty("name", name);
            EObject group = x.eContainer();
            EStructuralFeature gt = group == null ? null : group.eClass().getEStructuralFeature("type");
            if (gt != null && group.eGet(gt) != null) {
                item.addProperty("group", String.valueOf(group.eGet(gt)));
            }
            String[] parts = name.split("[.]");
            String type = parts.length > 1 ? MD_TYPES.get(parts[0]) : null;
            if (type != null) {
                try {
                    EObject target = tx.getTopObjectByFqn(type + "." + parts[1]);
                    if (target != null) {
                        for (String feature : new String[] {"listPresentation", "synonym"}) {
                            EStructuralFeature sf = target.eClass().getEStructuralFeature(feature);
                            Object texts = sf == null ? null : target.eGet(sf);
                            if (texts instanceof org.eclipse.emf.common.util.EMap) {
                                Object v = ((org.eclipse.emf.common.util.EMap<?, ?>) texts).map().get(lang);
                                if (v != null && !String.valueOf(v).isBlank()) {
                                    item.addProperty("title", String.valueOf(v));
                                    break;
                                }
                            }
                        }
                    }
                } catch (RuntimeException ignored) {
                    // an item that cannot be resolved keeps its name only
                }
            }
            items.add(item);
        }
        return items;
    }

    /**
     * Groups of the form with no items, which the layout leaves out, and where each stands: its parent
     * and the item after it. The form code puts what it adds at runtime into such groups (messages).
     */
    private static com.google.gson.JsonObject emptyGroups(Form form) {
        com.google.gson.JsonObject groups = new com.google.gson.JsonObject();
        for (java.util.Iterator<EObject> it = form.eAllContents(); it.hasNext();) {
            EObject x = it.next();
            if (!(x instanceof FormGroup) || !((FormGroup) x).getItems().isEmpty()) {
                continue;
            }
            com.google.gson.JsonObject place = new com.google.gson.JsonObject();
            EObject parent = x.eContainer();
            if (parent instanceof FormItem) {
                place.addProperty("parent", ((FormItem) parent).getName());
            }
            if (parent instanceof FormItemContainer) {
                List<FormItem> siblings = ((FormItemContainer) parent).getItems();
                int at = siblings.indexOf(x);
                if (at >= 0 && at + 1 < siblings.size()) {
                    place.addProperty("before", siblings.get(at + 1).getName());
                }
            }
            groups.add(((FormGroup) x).getName(), place);
        }
        return groups;
    }

    /** Title, owner presentations and main attribute: what the client builds a window title from. */
    private com.google.gson.JsonObject formFacts(Form form, EObject mdForm, String lang) {
        com.google.gson.JsonObject f = new com.google.gson.JsonObject();
        String title = form.getTitle() == null ? null : form.getTitle().get(lang);
        if (title != null && !title.isBlank()) {
            f.addProperty("title", title);
        }
        try {
            f.addProperty("autoTitle", form.isAutoTitle());
            f.addProperty("windowOpeningMode", enumName(form.getWindowOpeningMode()));
            f.addProperty("scaleVariant", enumName(form.getScaleVariant()));
            f.addProperty("scalingMode", enumName(form.getScalingMode()));
            if (form.getScale() > 0 && form.getScale() != 100) {
                f.addProperty("scale", form.getScale());
            }
        } catch (RuntimeException ignored) {
            // optional facts
        }
        if (mdForm instanceof MdObject) {
            f.addProperty("name", ((MdObject) mdForm).getName());
            EObject owner = mdForm.eContainer();
            if (owner instanceof MdObject && !(owner instanceof Configuration)) {
                com.google.gson.JsonObject ow = new com.google.gson.JsonObject();
                ow.addProperty("kind", owner.eClass().getName());
                ow.addProperty("name", ((MdObject) owner).getName());
                for (String feature : new String[] {"synonym", "objectPresentation", "extendedObjectPresentation",
                        "listPresentation", "extendedListPresentation"}) {
                    EStructuralFeature sf = owner.eClass().getEStructuralFeature(feature);
                    Object texts = sf == null ? null : owner.eGet(sf);
                    if (texts instanceof org.eclipse.emf.common.util.EMap) {
                        texts = ((org.eclipse.emf.common.util.EMap<?, ?>) texts).map();
                    }
                    if (texts instanceof Map) {
                        Object v = ((Map<?, ?>) texts).get(lang);
                        if (v != null && !String.valueOf(v).isBlank()) {
                            ow.addProperty(feature, String.valueOf(v));
                        }
                    }
                }
                f.add("owner", ow);
            }
        }
        for (FormAttribute a : form.getAttributes()) {
            if (a.isMain()) {
                f.addProperty("mainAttribute", a.getName());
                f.addProperty("mainAttributeType", GatewaySupport.renderType(a.getValueType()));
            }
        }
        return f;
    }

    /**
     * The form's command-interface mapping model (needed by the layout session). Built the way EDT's
     * form editor does it: register the mapping in a {@link MappingController} and get the completed
     * root synchronously – {@code buildRootModel()} alone leaves the CMI incomplete for forms with a
     * rich command interface (object forms).
     */
    private CommandInterfaceMapping buildCmi(Form form, IBmModel model, IBmModelManager mm) {
        MappingController controller = new MappingController();
        FormCommandInterfaceMapping mapping = new FormCommandInterfaceMapping(form, model, mm);
        var injector = FormWriteGateway.formInjector();
        if (injector == null) {
            throw new IllegalStateException("EDT form mapping injector unavailable");
        }
        injector.injectMembers(mapping);
        controller.register(mapping);
        return controller.getMappingRoot(CommandInterfaceMapping.class);
    }

    /** The configuration's compatibility mode (affects the rendered look); null if unavailable. */
    private CompatibilityMode readCompatibilityMode(IBmModel model) {
        try {
            return model.executeReadonlyTask(new AbstractBmTask<CompatibilityMode>("edt-bridge.compatMode") {
                @Override
                public CompatibilityMode execute(IBmTransaction tx, IProgressMonitor monitor) {
                    EObject o = tx.getTopObjectByFqn("Configuration");
                    return (o instanceof Configuration) ? ((Configuration) o).getCompatibilityMode() : null;
                }
            });
        } catch (RuntimeException e) {
            return null;
        }
    }

    /** Build a HippoThemeTaxi via reflection (its package theme.hippo is not exported). */
    private Object createHippoTheme(boolean isDark, LFTargetPlatform target, ClientInterfaceVariant variant,
            CompatibilityMode compat) throws Exception {
        Bundle b = Platform.getBundle("com._1c.g5.v8.dt.form.presentation");
        Class<?> cls = b.loadClass("com._1c.g5.v8.dt.form.presentation.theme.hippo.HippoThemeTaxi");
        Constructor<?> ctor = cls.getConstructor(boolean.class, LFTargetPlatform.class,
                ClientInterfaceVariant.class, CompatibilityMode.class);
        return ctor.newInstance(isDark, target, variant, compat);
    }

    /** Reflectively call {@code IThemeProjection.setHippoTheme(AbstractHippoTheme)} (param non-exported). */
    private void setHippoTheme(IThemeProjection projection, Object hippoTheme) throws Exception {
        Bundle b = Platform.getBundle("com._1c.g5.v8.dt.form.presentation");
        Class<?> abstractTheme = b.loadClass("com._1c.g5.v8.dt.form.presentation.theme.hippo.AbstractHippoTheme");
        Method setter = IThemeProjection.class.getMethod("setHippoTheme", abstractTheme);
        setter.invoke(projection, hippoTheme);
    }

    /**
     * Reflective adapter for EDT 2026.2 and earlier offscreen buffered form rendering.
     * EDT 2027.1 removed {@code NativeRenderEvent}, {@code NativeRenderService.isBufferedRender()},
     * {@code ILayoutRenderService.setWindows(...)}, and {@code IHippoLayModelSession.getFormImageData()}.
     * Probing these members lets one bundle compile and run cleanly on both EDT 2026.2 and 2027.1+.
     */
    private static final class BufferedEdtRenderer {
        private final Method isBufferedRender;
        private final Method setWindows;
        private final Method buildUpdateEvent;
        private final Method createHippoSession;
        private final Method getFormImageData;

        private BufferedEdtRenderer(Method isBufferedRender, Method setWindows, Method buildUpdateEvent,
                Method createHippoSession, Method getFormImageData) {
            this.isBufferedRender = isBufferedRender;
            this.setWindows = setWindows;
            this.buildUpdateEvent = buildUpdateEvent;
            this.createHippoSession = createHippoSession;
            this.getFormImageData = getFormImageData;
        }

        static BufferedEdtRenderer probe() {
            try {
                Method isBuffered = NativeRenderService.class.getMethod("isBufferedRender");
                Method setWin = ILayoutRenderService.class.getMethod("setWindows",
                        Composite.class, Color.class, Supplier.class, Composite.class, MouseListener.class);
                Class<?> eventClass = Form.class.getClassLoader()
                        .loadClass("com._1c.g5.v8.dt.form.model.NativeRenderEvent");
                Method buildEvent = eventClass.getMethod("buildUpdateEvent");
                Method createSession = HippoLayoutService.class.getMethod("createHippoSession",
                        IBmTransaction.class, Form.class, LayoutTransformationService.class,
                        ILayoutRenderService.class, IPlatformVisualComputer.class,
                        CommandInterfaceMapping.class, ClientInterfaceVariant.class,
                        ClientInterfaceTheme.class, LFTargetPlatform.class, ClientInterfaceScale.class,
                        int.class, int.class, boolean.class, int.class, int.class, int.class, int.class,
                        boolean.class, Version.class, eventClass, boolean.class);
                Method getImage = IHippoLayModelSession.class.getMethod("getFormImageData");
                return new BufferedEdtRenderer(isBuffered, setWin, buildEvent, createSession, getImage);
            } catch (ReflectiveOperationException | LinkageError unavailable) {
                return null;
            }
        }

        boolean isBufferedRender() throws Throwable {
            return Boolean.TRUE.equals(invoke(isBufferedRender, null));
        }

        void setWindows(ILayoutRenderService service, Composite formComposite, Color bg,
                Supplier<Image> imageSupplier, Composite parentWindow, MouseListener listener) throws Throwable {
            invoke(setWindows, service, formComposite, bg, imageSupplier, parentWindow, listener);
        }

        IHippoLayModelSession createHippoSession(IBmTransaction tx, Form form, LayoutTransformationService ts,
                ILayoutRenderService rs, IPlatformVisualComputer pvc, CommandInterfaceMapping cmi,
                ClientInterfaceVariant variant, ClientInterfaceTheme theme, LFTargetPlatform targetPlatform,
                ClientInterfaceScale scale, int width, int height, Version version) throws Throwable {
            Object event = invoke(buildUpdateEvent, null);
            return (IHippoLayModelSession) invoke(createHippoSession, HippoLayoutService.INSTANCE,
                    tx, form, ts, rs, pvc, cmi, variant, theme, targetPlatform, scale,
                    width, height, false, 0, 0, 0, 0, false, version, event, false);
        }

        ImageData getFormImageData(IHippoLayModelSession session) throws Throwable {
            return (ImageData) invoke(getFormImageData, session);
        }

        private static Object invoke(Method method, Object target, Object... args) throws Throwable {
            try {
                return method.invoke(target, args);
            } catch (InvocationTargetException wrapped) {
                throw wrapped.getCause() != null ? wrapped.getCause() : wrapped;
            }
        }
    }

    private ClientInterfaceVariant parseVariant(String name) {
        if (name != null) {
            String n = name.trim().toUpperCase().replace("-", "_").replace(".", "_").replace(" ", "_");
            if (n.equals("TAXI") || n.equals("TAXI8_3") || n.equals("V8_3")) {
                return ClientInterfaceVariant.TAXI;
            }
            if (n.contains("8_5") || n.equals("VERSION8_5") || n.equals("V8_5")) {
                return ClientInterfaceVariant.VERSION8_5;
            }
            if (n.equals("TAXI_COMPACT")) {
                return ClientInterfaceVariant.TAXI_COMPACT;
            }
        }
        return ClientInterfaceVariant.VERSION8_5;
    }

    private ClientInterfaceTheme parseTheme(String name) {
        if (name != null && name.trim().toUpperCase().contains("DARK")) {
            return ClientInterfaceTheme.ECIT_DARK;
        }
        return ClientInterfaceTheme.ECIT_LIGHT;
    }

    /** Interface density (field spacing): COMPACT matches EDT's compact editor mode; default NORMAL. */
    private ClientInterfaceScale parseScale(String name) {
        if (name != null && name.trim().toUpperCase().contains("COMPACT")) {
            return ClientInterfaceScale.ECIS_COMPACT;
        }
        return ClientInterfaceScale.ECIS_NORMAL;
    }

    /** Class + message + top stack frames (and cause) – enough to locate a render-pipeline failure. */
    private String describeThrowable(Throwable t) {
        StringBuilder sb = new StringBuilder(t.getClass().getName());
        if (t.getMessage() != null) {
            sb.append(": ").append(t.getMessage());
        }
        StackTraceElement[] st = t.getStackTrace();
        for (int i = 0; i < Math.min(10, st.length); i++) {
            sb.append("\n  at ").append(st[i]);
        }
        Throwable c = t.getCause();
        if (c != null && c != t) {
            sb.append("\nCaused by: ").append(c.getClass().getName());
            if (c.getMessage() != null) {
                sb.append(": ").append(c.getMessage());
            }
            StackTraceElement[] cs = c.getStackTrace();
            for (int i = 0; i < Math.min(8, cs.length); i++) {
                sb.append("\n  at ").append(cs[i]);
            }
        }
        return sb.toString();
    }

    private void disposeQuietly(org.eclipse.swt.graphics.Resource res) {
        try {
            if (res != null && !res.isDisposed()) {
                res.dispose();
            }
        } catch (RuntimeException ignored) {
            // best-effort
        }
    }
}
