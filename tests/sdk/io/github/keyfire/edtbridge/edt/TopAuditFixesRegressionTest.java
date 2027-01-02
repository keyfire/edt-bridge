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

import static org.junit.jupiter.api.Assertions.*;

import java.lang.reflect.Proxy;
import java.util.List;
import java.util.Map;

import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.InternalEObject;
import org.eclipse.xtext.naming.QualifiedName;
import org.eclipse.xtext.resource.EObjectDescription;
import org.eclipse.xtext.resource.IEObjectDescription;
import org.junit.jupiter.api.Test;

import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.cmi.model.CmiFactory;
import com._1c.g5.v8.dt.cmi.model.CommandInterface;
import com._1c.g5.v8.dt.dcs.model.schema.DataCompositionSchemaDataSetField;
import com._1c.g5.v8.dt.form.model.AutoCommandBar;
import com._1c.g5.v8.dt.form.model.Button;
import com._1c.g5.v8.dt.form.model.DynamicListExtInfo;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormAttribute;
import com._1c.g5.v8.dt.form.model.FormAttributeColumn;
import com._1c.g5.v8.dt.form.model.FormCommand;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.FormGroup;
import com._1c.g5.v8.dt.form.model.ManagedFormFieldType;
import com._1c.g5.v8.dt.form.model.ManagedFormGroupType;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.StandardCommandGroup;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.form.model.DataPath;
import com._1c.g5.v8.dt.form.model.Table;
import io.github.keyfire.edtbridge.mcp.McpServer;
import com._1c.g5.v8.dt.metadata.mdclass.AdjustableBoolean;
import com._1c.g5.v8.dt.metadata.mdclass.Catalog;
import com._1c.g5.v8.dt.metadata.mdclass.CommandGroup;
import com._1c.g5.v8.dt.metadata.mdclass.CommonCommand;
import com._1c.g5.v8.dt.metadata.mdclass.CommonForm;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;
import com._1c.g5.v8.dt.metadata.mdclass.StandardCommand;
import com._1c.g5.v8.dt.metadata.mdclass.Subsystem;
import com._1c.g5.v8.dt.metadata.mdclass.extension.ConfigurationExtension;
import com._1c.g5.v8.dt.metadata.mdclass.extension.MdClassExtensionFactory;
import com._1c.g5.v8.dt.metadata.mdclass.extension.SubsystemExtension;
import com._1c.g5.v8.dt.metadata.mdclass.extension.type.MdPropertyState;
import com._1c.g5.v8.dt.platform.IEObjectProvider;
import com._1c.g5.v8.dt.platform.version.Version;

class TopAuditFixesRegressionTest {

    @Test
    void extensionAdoptedAttributeAndCommandPromoteFromAutoAdoptedSoExportKeepsThem() {
        Form adopted = FormFactory.eINSTANCE.createForm();
        adopted.setBaseForm(FormFactory.eINSTANCE.createForm());

        FormAttribute attr = FormFactory.eINSTANCE.createFormAttribute();
        attr.setName("List");
        attr.setAdopted(Boolean.FALSE);
        attr.setUnchanged(Boolean.TRUE);
        adopted.getAttributes().add(attr);

        FormCommand cmd = FormFactory.eINSTANCE.createFormCommand();
        cmd.setName("Refresh");
        cmd.setAdopted(Boolean.FALSE);
        adopted.getFormCommands().add(cmd);

        FormWriteGateway.markAdoptedForExtension(adopted, attr);
        FormWriteGateway.markAdoptedForExtension(adopted, cmd);

        assertEquals(Boolean.TRUE, attr.getAdopted());
        assertNull(attr.getUnchanged());
        assertEquals(Boolean.TRUE, cmd.getAdopted());
    }

    @Test
    void formSettingsAndItemSettingsRecordUserChangedPropertiesOnAdoptedForms() {
        Form adopted = FormFactory.eINSTANCE.createForm();
        adopted.setBaseForm(FormFactory.eINSTANCE.createForm());

        Map<String, Object> rule = Map.of(
                "fields", List.of("Status"),
                "filter", List.of(Map.of("field", "List.Posted", "comparison", "Equal", "value", true)),
                "appearance", Map.of("BackColor", "#FFE0E0"));
        FormSettings.apply(adopted, Map.of("titleRu", "Extended List"), false);
        assertEquals(Boolean.TRUE, adopted.getUserChangedProperties().get("title"));

        // Declarative conditionalAppearance on adopted extension forms is rejected (EDT does not serialize it).
        IllegalArgumentException caErr = assertThrows(IllegalArgumentException.class,
                () -> FormSettings.apply(adopted, Map.of("conditionalAppearance", List.of(rule)), false));
        assertTrue(caErr.getMessage().contains("УсловноеОформление"), caErr.getMessage());

        // Own (non-adopted) forms still accept declarative conditionalAppearance.
        Form own = FormFactory.eINSTANCE.createForm();
        FormSettings.apply(own, Map.of("conditionalAppearance", List.of(rule)), false);
        assertNotNull(own.getConditionalAppearance());
        assertEquals(1, own.getConditionalAppearance().getItems().size());

        FormField field = FormFactory.eINSTANCE.createFormField();
        field.setName("Status");
        field.setType(ManagedFormFieldType.INPUT_FIELD);
        field.setExtInfo(FormFactory.eINSTANCE.createInputFieldExtInfo());
        adopted.getItems().add(field);

        FormItemEdits.applySettings(field, Map.of("readOnly", true, "width", 20), ignored -> { }, false);
        assertEquals(Boolean.TRUE, field.getUserChangedProperties().get("readOnly"));
        assertEquals(Boolean.TRUE, field.getUserChangedProperties().get("width"));
    }

    @Test
    void groupTypeAcceptsUsualAliases() {
        assertEquals(ManagedFormGroupType.USUAL_GROUP, FormWriteGateway.resolveGroupType("usual"));
        assertEquals(ManagedFormGroupType.USUAL_GROUP, FormWriteGateway.resolveGroupType("usual-group"));
        assertEquals(ManagedFormGroupType.USUAL_GROUP, FormWriteGateway.resolveGroupType("usual_group"));
        assertEquals(ManagedFormGroupType.USUAL_GROUP, FormWriteGateway.resolveGroupType("обычная"));
    }

    @Test
    void commandInterfaceRecognizesMainSectionAndHintsNestedSubsystems() {
        assertTrue(CommandInterfaceGateway.isMainSection("MainSection"));
        assertTrue(CommandInterfaceGateway.isMainSection("MainSectionCommandInterface"));
        assertTrue(CommandInterfaceGateway.isMainSection("Configuration"));
        assertTrue(CommandInterfaceGateway.isMainSection("Главное"));
        assertFalse(CommandInterfaceGateway.isMainSection("Subsystem.Sales"));

        IllegalArgumentException err = assertThrows(IllegalArgumentException.class,
                () -> MetadataSettingsGateway.subsystem(null, "Subsystem.Sales.Orders"));
        assertTrue(err.getMessage().contains("Subsystem.Sales.Subsystem.Orders"), err.getMessage());
    }

    @Test
    void buttonPictureErrorPointsToFormCommandTools() {
        Button button = FormFactory.eINSTANCE.createButton();
        button.setName("SaveBtn");
        IllegalArgumentException err = assertThrows(IllegalArgumentException.class,
                () -> FormItemEdits.validateSettings(button, Map.of("picture", "StdPicture.Write")));
        assertTrue(err.getMessage().contains("edt_add_form_command"), err.getMessage());
        assertTrue(err.getMessage().contains("edt_modify_form_command"), err.getMessage());
    }

    @Test
    void commonCommandSupportsStandardAndCustomCommandGroups() {
        Configuration cfg = MdClassFactory.eINSTANCE.createConfiguration();
        cfg.setName("DemoExt");
        cfg.setExtension(MdClassExtensionFactory.eINSTANCE.createConfigurationExtension());
        CommandGroup custom = MdClassFactory.eINSTANCE.createCommandGroup();
        custom.setName("ToolsCustom");
        cfg.getCommandGroups().add(custom);

        IBmTransaction tx = stubTransaction(Map.of(
                "Configuration", cfg,
                "CommandGroup.ToolsCustom", custom));
        IEObjectProvider groupProvider = stubCommandGroupProvider();

        CommonCommand cmd = MdClassFactory.eINSTANCE.createCommonCommand();
        cmd.setName("OpenQuickNotes");

        assertTrue(MetadataObjectProperties.supports(cmd));
        assertTrue(MetadataObjectProperties.supportedNames(cmd).contains("group"));

        var changes = MetadataObjectProperties.update(tx, cmd, Map.of("group", "ActionsPanelTools"),
                ignored -> null, Version.LATEST, groupProvider, true);
        assertTrue(changes.containsKey("group"));
        assertNull(changes.get("group").before());
        assertEquals("ActionsPanelTools", changes.get("group").after());
        assertEquals("ActionsPanelTools", MetadataObjectProperties.current(cmd).get("group"));
        assertEquals("ActionsPanelTools", CommandInterfaceGateway.groupName(cmd.getGroup()));

        // Repeat with Russian alias is idempotent.
        var repeat = MetadataObjectProperties.update(tx, cmd, Map.of("group", "ПанельДействийСервис"),
                ignored -> null, Version.LATEST, groupProvider, true);
        assertTrue(repeat.isEmpty(), "expected idempotent update, got: " + repeat);

        // Reference exposes standard groups, custom group and current value.
        List<Map<String, Object>> ref = MetadataObjectProperties.reference(tx, cmd);
        Map<String, Object> groupRef = ref.stream()
                .filter(entry -> "group".equals(entry.get("name")))
                .findFirst()
                .orElseThrow();
        assertEquals("ActionsPanelTools", groupRef.get("current"));
        @SuppressWarnings("unchecked")
        List<String> values = (List<String>) groupRef.get("values");
        assertTrue(values.contains("ActionsPanelTools"));
        assertTrue(values.contains("CommandGroup.ToolsCustom"));

        // Switch to custom CommandGroup.<Name>.
        var customChange = MetadataObjectProperties.update(tx, cmd, Map.of("group", "CommandGroup.ToolsCustom"),
                ignored -> null, Version.LATEST, groupProvider, true);
        assertEquals("ActionsPanelTools", customChange.get("group").before());
        assertEquals("CommandGroup.ToolsCustom", customChange.get("group").after());
        assertSame(custom, cmd.getGroup());

        // Missing custom group in an extension suggests edt_adopt_object.
        IllegalArgumentException missing = assertThrows(IllegalArgumentException.class,
                () -> MetadataObjectProperties.update(tx, cmd, Map.of("group", "CommandGroup.BaseOnly"),
                        ignored -> null, Version.LATEST, groupProvider, false));
        assertTrue(missing.getMessage().contains("edt_adopt_object"), missing.getMessage());
        assertTrue(missing.getMessage().contains("CommandGroup.BaseOnly"), missing.getMessage());

        // Non-command metadata object rejects group.
        Catalog catalog = MdClassFactory.eINSTANCE.createCatalog();
        IllegalArgumentException wrongObj = assertThrows(IllegalArgumentException.class,
                () -> MetadataObjectProperties.update(tx, catalog, Map.of("group", "ActionsPanelTools"),
                        ignored -> null, Version.LATEST, groupProvider, false));
        assertTrue(wrongObj.getMessage().contains("CommonCommand"), wrongObj.getMessage());
    }

    @Test
    void commandInterfaceMaterializesMissingMainSectionCmiAndStaysIdempotent() {
        CommonForm form = MdClassFactory.eINSTANCE.createCommonForm();
        form.setName("QuickNotes");
        StandardCommand open = MdClassFactory.eINSTANCE.createStandardCommand();
        open.setName("Open");
        form.getStandardCommands().add(open);
        String cmdFqn = CommandInterfaceGateway.commandName(open);
        assertEquals("CommonForm.QuickNotes.StandardCommand.Open", cmdFqn);

        StandardCommandGroup tools = McoreFactory.eINSTANCE.createStandardCommandGroup();
        tools.setName("ActionsPanelTools");

        Map<String, Object> visibleTrue = Map.of("common", true, "roles", Map.of());

        // Before MainSectionCommandInterface.cmi exists, both visibility and MainSection default group materialize.
        assertTrue(CommandInterfaceGateway.needsVisibilityWrite(null, cmdFqn, visibleTrue, visibleTrue));
        assertTrue(CommandInterfaceGateway.needsGroupWrite(null, true, cmdFqn, "ActionsPanelTools", "ActionsPanelTools"));
        assertTrue(CommandInterfaceGateway.shouldWritePlacement(true, "ActionsPanelTools", "ActionsPanelTools"));
        assertFalse(CommandInterfaceGateway.shouldWritePlacement(false, "ActionsPanelTools", "ActionsPanelTools"));

        // Write visibility and placement fragments into a newly created CommandInterface.
        CommandInterface cmi = CmiFactory.eINSTANCE.createCommandInterface();
        AdjustableBoolean vis = MdClassFactory.eINSTANCE.createAdjustableBoolean();
        vis.setCommon(true);
        CommandInterfaceGateway.setVisibility(cmi, open, cmdFqn, vis);
        CommandInterfaceGateway.place(cmi, open, cmdFqn, tools);

        assertTrue(CommandInterfaceGateway.hasVisibilityFragment(cmi, cmdFqn));
        assertTrue(CommandInterfaceGateway.hasPlacementFragment(cmi, cmdFqn, "ActionsPanelTools"));
        assertTrue(CommandInterfaceGateway.hasAnyPlacementFragment(cmi, cmdFqn));

        // Repeat call is idempotent once fragments are materialized.
        assertFalse(CommandInterfaceGateway.needsVisibilityWrite(cmi, cmdFqn, visibleTrue, visibleTrue));
        assertFalse(CommandInterfaceGateway.needsGroupWrite(cmi, true, cmdFqn, "ActionsPanelTools", "ActionsPanelTools"));

        // Reset removes placement fragment cleanly.
        CommandInterfaceGateway.place(cmi, open, cmdFqn, null);
        assertFalse(CommandInterfaceGateway.hasAnyPlacementFragment(cmi, cmdFqn));

        // Extension control blocks are promoted to Extended so EDT / ibcmd keep the .cmi file.
        Configuration extCfg = MdClassFactory.eINSTANCE.createConfiguration();
        ConfigurationExtension cfgExt = MdClassExtensionFactory.eINSTANCE.createConfigurationExtension();
        extCfg.setExtension(cfgExt);
        assertTrue(CommandInterfaceGateway.ensureCommandInterfaceExtended(extCfg));
        assertEquals(MdPropertyState.EXTENDED, cfgExt.getMainSectionCommandInterface());
        assertFalse(CommandInterfaceGateway.ensureCommandInterfaceExtended(extCfg));

        Subsystem extSub = MdClassFactory.eINSTANCE.createSubsystem();
        SubsystemExtension subExt = MdClassExtensionFactory.eINSTANCE.createSubsystemExtension();
        extSub.setExtension(subExt);
        assertTrue(CommandInterfaceGateway.ensureCommandInterfaceExtended(extSub));
        assertEquals(MdPropertyState.EXTENDED, subExt.getCommandInterface());
        assertFalse(CommandInterfaceGateway.ensureCommandInterfaceExtended(extSub));
    }

    @Test
    void dynamicListExtInfoFieldsStayInSyncWithColumns() {
        FormAttribute list = FormFactory.eINSTANCE.createFormAttribute();
        list.setName("List");
        DynamicListExtInfo extInfo = FormFactory.eINSTANCE.createDynamicListExtInfo();
        list.setExtInfo(extInfo);

        // Plain table-backed list with no explicit fields does not force sync.
        assertFalse(DynamicListSettingsEdits.shouldSyncFields(extInfo, false));
        // Adopted form or customQuery or non-empty fields activates sync.
        assertTrue(DynamicListSettingsEdits.shouldSyncFields(extInfo, true));

        // Simulate adopted list form with existing field.
        assertTrue(DynamicListSettingsEdits.ensureField(extInfo, "Ref", null));
        assertTrue(DynamicListSettingsEdits.shouldSyncFields(extInfo, false));

        // Adding a new column appends a DataCompositionSchemaDataSetField with dataPath, field and title.
        assertTrue(DynamicListSettingsEdits.ensureField(extInfo, "CoveragePercent", "Процент обеспечения"));
        assertFalse(DynamicListSettingsEdits.ensureField(extInfo, "coveragepercent", "Duplicate"));
        assertEquals(2, extInfo.getFields().size());
        DataCompositionSchemaDataSetField added = (DataCompositionSchemaDataSetField) extInfo.getFields().get(1);
        assertEquals("CoveragePercent", added.getDataPath());
        assertEquals("CoveragePercent", added.getField());
        assertNotNull(added.getTitle());
        assertEquals("Процент обеспечения", added.getTitle().getLocalValue().getContent().get("ru"));

        // Updating and clearing title propagates to the DataSetField.
        assertTrue(DynamicListSettingsEdits.updateFieldTitle(extInfo, "CoveragePercent", "Обеспечение, %"));
        assertEquals("Обеспечение, %", added.getTitle().getLocalValue().getContent().get("ru"));
        assertTrue(DynamicListSettingsEdits.updateFieldTitle(extInfo, "CoveragePercent", ""));
        assertNull(added.getTitle());

        // syncColumnsToFields catches columns added before queryText / customQuery.
        FormAttributeColumn extraCol = FormFactory.eINSTANCE.createFormAttributeColumn();
        extraCol.setName("ExtraMetric");
        extraCol.getTitle().put("ru", "Метрика");
        list.getColumns().add(extraCol);
        assertEquals(1, DynamicListSettingsEdits.syncColumnsToFields(list, extInfo, true));
        assertEquals(3, extInfo.getFields().size());

        // Removing a column removes its matching DataSetField without touching other fields.
        assertTrue(DynamicListSettingsEdits.removeField(extInfo, "CoveragePercent"));
        assertEquals(2, extInfo.getFields().size());
        assertFalse(DynamicListSettingsEdits.removeField(extInfo, "CoveragePercent"));
    }

    @Test
    void dynamicListFieldsPreserveValueTypeWithoutFormAttributeColumns() {
        Form form = FormFactory.eINSTANCE.createForm();
        FormAttribute list = FormFactory.eINSTANCE.createFormAttribute();
        list.setName("List");
        DynamicListExtInfo extInfo = FormFactory.eINSTANCE.createDynamicListExtInfo();
        list.setExtInfo(extInfo);
        form.getAttributes().add(list);

        assertTrue(DynamicListSettingsEdits.isDynamicList(list));
        TypeDescription numType = McoreFactory.eINSTANCE.createTypeDescription();
        assertTrue(DynamicListSettingsEdits.ensureField(extInfo, "Coverage", "Обеспечение, %", numType));
        assertTrue(list.getColumns().isEmpty(), "DynamicList must not gain <columns> entries");

        DataCompositionSchemaDataSetField field = DynamicListSettingsEdits.findField(extInfo, "coverage");
        assertNotNull(field);
        assertSame(numType, field.getValueType());
        assertEquals(List.of("Coverage"), DynamicListSettingsEdits.fieldNames(extInfo));

        TypeDescription strType = McoreFactory.eINSTANCE.createTypeDescription();
        assertTrue(DynamicListSettingsEdits.updateField(extInfo, "Coverage", "Статус", true, strType));
        assertSame(strType, field.getValueType());
        assertEquals("Статус", field.getTitle().getLocalValue().getContent().get("ru"));

        // Table backed by DynamicList validates Items.<Table>.CurrentData.<Field> against extInfo.fields.
        Table table = FormFactory.eINSTANCE.createTable();
        table.setName("ListTable");
        DataPath listPath = FormFactory.eINSTANCE.createDataPath();
        listPath.getSegments().add("List");
        table.setDataPath(listPath);
        form.getItems().add(table);

        assertNull(FormWriteGateway.validateItemDataPath(form, "field", "Items.ListTable.CurrentData.Coverage", null));
        String missing = FormWriteGateway.validateItemDataPath(form, "field", "Items.ListTable.CurrentData.Missing", null);
        assertNotNull(missing);
        assertTrue(missing.contains("Missing"), missing);
    }

    @Test
    void linkageErrorDescriptionSuggestsRestartingEdt() {
        String msg = McpServer.describeLinkageError(
                new NoClassDefFoundError("io/github/keyfire/edtbridge/edt/PlatformGateway$InfobasesResult"));
        assertTrue(msg.contains("NoClassDefFoundError"), msg);
        assertTrue(msg.contains("restart EDT"), msg);
        assertTrue(msg.contains("edt-bridge-mcp doctor"), msg);

        String awt = McpServer.describeLinkageError(new java.awt.AWTError("headless"));
        assertTrue(awt.contains("AWTError"), awt);
        assertFalse(awt.contains("restart EDT"), awt);
    }

    @Test
    void commandBarAcceptsShowTitleFalseWithWarningAndRejectsShowTitleTrue() {
        FormGroup commandBarProto = FormWriteGateway.groupPrototype(ManagedFormGroupType.COMMAND_BAR);
        commandBarProto.setName("TopBar");

        assertDoesNotThrow(() -> FormItemEdits.validateSettings(commandBarProto, Map.of("showTitle", false)));
        assertDoesNotThrow(() -> FormItemEdits.applySettings(commandBarProto, Map.of("showTitle", false), ignored -> { }, false));
        String warning = FormItemEdits.settingsWarning(commandBarProto, Map.of("showTitle", false));
        assertNotNull(warning);
        assertTrue(warning.contains("CommandBar"), warning);

        IllegalArgumentException trueErr = assertThrows(IllegalArgumentException.class,
                () -> FormItemEdits.validateSettings(commandBarProto, Map.of("showTitle", true)));
        assertTrue(trueErr.getMessage().contains("CommandBar"), trueErr.getMessage());

        FormGroup commandBarLive = FormFactory.eINSTANCE.createFormGroup();
        commandBarLive.setName("ActionBar");
        commandBarLive.setType(ManagedFormGroupType.COMMAND_BAR);
        commandBarLive.setExtInfo(FormFactory.eINSTANCE.createCommandBarExtInfo());
        assertDoesNotThrow(() -> FormItemEdits.validateSettings(commandBarLive, Map.of("showTitle", false)));
        assertNotNull(FormItemEdits.settingsWarning(commandBarLive, Map.of("showTitle", false)));

        AutoCommandBar autoBar = FormFactory.eINSTANCE.createAutoCommandBar();
        autoBar.setName("FormCommandBar");
        assertDoesNotThrow(() -> FormItemEdits.validateSettings(autoBar, Map.of("showTitle", false)));
        assertNotNull(FormItemEdits.settingsWarning(autoBar, Map.of("showTitle", false)));

        // Usual group still applies showTitle=false with no warning.
        FormGroup usual = FormWriteGateway.groupPrototype(ManagedFormGroupType.USUAL_GROUP);
        usual.setName("MainGroup");
        assertNull(FormItemEdits.settingsWarning(usual, Map.of("showTitle", false)));
        FormItemEdits.applySettings(usual, Map.of("showTitle", false), ignored -> { }, false);
        assertEquals(Boolean.FALSE, FormItemEdits.readSettings(usual).get("showTitle"));
    }

    private static IBmTransaction stubTransaction(Map<String, EObject> topObjects) {
        return (IBmTransaction) Proxy.newProxyInstance(
                IBmTransaction.class.getClassLoader(),
                new Class<?>[] {IBmTransaction.class},
                (proxy, method, args) -> {
                    if ("getTopObjectByFqn".equals(method.getName()) && args != null && args.length == 1) {
                        return topObjects.get(args[0]);
                    }
                    return null;
                });
    }

    private static IEObjectProvider stubCommandGroupProvider() {
        URI toolsUri = URI.createURI("v8std://commandGroups#/ActionsPanelTools");
        StandardCommandGroup toolsObj = McoreFactory.eINSTANCE.createStandardCommandGroup();
        toolsObj.setName("ActionsPanelTools");
        ((InternalEObject) toolsObj).eSetProxyURI(toolsUri);

        IEObjectDescription intnl = EObjectDescription.create(
                QualifiedName.create("ActionsPanelTools"), toolsObj, Map.of("script", "intnl"));
        IEObjectDescription ru = EObjectDescription.create(
                QualifiedName.create("ПанельДействийСервис"), toolsObj, Map.of("script", "ru"));
        List<IEObjectDescription> all = List.of(intnl, ru);

        return (IEObjectProvider) Proxy.newProxyInstance(
                IEObjectProvider.class.getClassLoader(),
                new Class<?>[] {IEObjectProvider.class},
                (proxy, method, args) -> {
                    if ("getEObjectDescriptions".equals(method.getName())) {
                        return all;
                    }
                    if ("createProxy".equals(method.getName()) && args != null && args.length == 1) {
                        if ("ActionsPanelTools".equals(args[0])) {
                            StandardCommandGroup proxyGroup = McoreFactory.eINSTANCE.createStandardCommandGroup();
                            ((InternalEObject) proxyGroup).eSetProxyURI(toolsUri);
                            return proxyGroup;
                        }
                    }
                    return null;
                });
    }
}
