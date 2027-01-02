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

import java.util.List;
import java.util.Map;

import com._1c.g5.v8.dt.form.model.AutoCommandBar;
import com._1c.g5.v8.dt.form.model.Button;
import com._1c.g5.v8.dt.form.model.CheckBoxFieldExtInfo;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.FormGroup;
import com._1c.g5.v8.dt.form.model.InputFieldExtInfo;
import com._1c.g5.v8.dt.form.model.ManagedFormFieldType;
import com._1c.g5.v8.dt.form.model.ManagedFormGroupType;
import com._1c.g5.v8.dt.form.model.Table;
import com._1c.g5.v8.dt.form.model.UsualGroupExtInfo;
import com._1c.g5.v8.dt.metadata.mdclass.AccumulationRegister;
import com._1c.g5.v8.dt.metadata.mdclass.AccumulationRegisterType;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;
import com._1c.g5.v8.dt.platform.IEObjectProvider;
import com._1c.g5.v8.dt.platform.version.Version;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import io.github.keyfire.edtbridge.core.DcsEdit;
import io.github.keyfire.edtbridge.core.ExactTextReplacement;
import io.github.keyfire.edtbridge.tools.AddFormItemTool;
import io.github.keyfire.edtbridge.tools.AdoptObjectTool;
import io.github.keyfire.edtbridge.tools.ModifyDcsTool;
import io.github.keyfire.edtbridge.tools.ModifyFormItemTool;
import io.github.keyfire.edtbridge.tools.SearchModulesTool;
import io.github.keyfire.edtbridge.tools.ValidateQueryTool;
import org.junit.jupiter.api.Test;

class AuditWaveFixesSdkTest {

    @Test
    void modifyDcsReturnsTopLevelResultHashAndHashConflictIncludesActualHashAndBatchHint() {
        var access = new HtmlTemplateRegressionTest.MemoryAccess();
        access.text = DcsEdit.STARTER_SCHEMA;
        var gateway = new HtmlTemplateGateway(access);
        String actualHash = ExactTextReplacement.hash(DcsEdit.STARTER_SCHEMA);

        var op = new DcsEdit.Operation("addParameter", null, null, null, "Period", null, "StandardPeriod");

        // Hash conflict on apply surfaces actualHash, errorCode="hash_conflict", and batchHint with edits example.
        var conflict = gateway.editSchema("Demo", "ExternalReport.Demo.Template.Main", List.of(op), "deadbeef", true);
        assertFalse(conflict.ok);
        assertEquals("hash_conflict", conflict.errorCode);
        assertEquals(actualHash, conflict.actualHash);
        assertNotNull(conflict.batchHint);
        assertTrue(conflict.batchHint.contains("edits:"), conflict.batchHint);
        assertTrue(conflict.message.contains(actualHash), conflict.message);
        assertTrue(conflict.message.contains("edits:"), conflict.message);

        // Apply with actualHash duplicates resultHash at top level alongside replacement.resultHash.
        var applied = gateway.editSchema("Demo", "ExternalReport.Demo.Template.Main", List.of(op), actualHash, true);
        assertTrue(applied.ok, applied.message);
        assertNotNull(applied.resultHash);
        assertEquals(applied.replacement.resultHash, applied.resultHash);
    }

    @Test
    void adoptedFormRejectsDeclarativeConditionalAppearanceOnDryRun() {
        Form baseForm = FormFactory.eINSTANCE.createForm();
        Form adoptedForm = FormFactory.eINSTANCE.createForm();
        adoptedForm.setBaseForm(baseForm);

        List<Map<String, Object>> rules = List.of(Map.of(
                "fields", List.of("Description"),
                "appearance", Map.of("BackColor", "#FFECEC")));

        IllegalArgumentException ex = assertThrows(IllegalArgumentException.class,
                () -> FormSettings.describe(adoptedForm, Map.of("conditionalAppearance", rules), true));
        assertTrue(ex.getMessage().contains("adopted extension forms"), ex.getMessage());
        assertTrue(ex.getMessage().contains("УсловноеОформление"), ex.getMessage());
    }

    @Test
    void directFormClientModelRendersAutoCommandBarEvenWhenEmfVisibleIsDefaultFalse() {
        Form form = FormFactory.eINSTANCE.createForm();
        AutoCommandBar bar = FormFactory.eINSTANCE.createAutoCommandBar();
        bar.setName("ФормаКоманднаяПанель");
        bar.setId(-1);
        bar.setAutoFill(true);
        // Deliberately do NOT call bar.setVisible(true) - mirrors Form.form where <visible> is omitted.
        Button btn = FormFactory.eINSTANCE.createButton();
        btn.setName("Сформировать");
        btn.setVisible(true);
        btn.getTitle().put("ru", "Сформировать");
        bar.getItems().add(btn);
        form.setAutoCommandBar(bar);

        DirectFormClientModel.Built built = DirectFormClientModel.build(null, form, null, false);
        JsonObject lay = built.lay.getAsJsonObject();
        JsonArray kids = lay.getAsJsonArray("children");
        boolean foundBar = false;
        for (JsonElement el : kids) {
            if (el.isJsonObject() && "HippoLayCommandBar".equals(el.getAsJsonObject().get("_c").getAsString())) {
                foundBar = true;
            }
        }
        assertTrue(foundBar, "AutoCommandBar must be rendered even when EMF visible is left at default false");
    }

    @Test
    void validateKindSpecificOptionsRejectsPictureOnButtonAndTableAutoWidthOnTable() {
        String picErr = FormWriteGateway.validateKindSpecificOptions("button", Map.of("picture", "StdPicture.Print"));
        assertNotNull(picErr);
        assertTrue(picErr.contains("edt_add_form_command"), picErr);
        assertTrue(picErr.contains("edt_modify_form_command"), picErr);

        String widthErr = FormWriteGateway.validateKindSpecificOptions("table", Map.of("tableAutoWidth", "ByData"));
        assertNotNull(widthErr);
        assertTrue(widthErr.contains("kind=\"field\""), widthErr);

        assertNull(FormWriteGateway.validateKindSpecificOptions("field", Map.of("tableAutoWidth", "ByData")));
        assertNull(FormWriteGateway.validateKindSpecificOptions("decoration", Map.of("picture", "StdPicture.Print")));
    }

    @Test
    void validateGroupPlacementHintsCommandBarForButtonGroupOutsideCommandBar() {
        Form form = FormFactory.eINSTANCE.createForm();
        FormGroup usual = FormFactory.eINSTANCE.createFormGroup();
        usual.setType(com._1c.g5.v8.dt.form.model.ManagedFormGroupType.USUAL_GROUP);
        FormGroup cmdBar = FormFactory.eINSTANCE.createFormGroup();
        cmdBar.setType(com._1c.g5.v8.dt.form.model.ManagedFormGroupType.COMMAND_BAR);

        String errRoot = FormWriteGateway.validateGroupPlacement(
                com._1c.g5.v8.dt.form.model.ManagedFormGroupType.BUTTON_GROUP, form);
        assertNotNull(errRoot);
        assertTrue(errRoot.contains("CommandBar"), errRoot);
        assertTrue(errRoot.contains("UsualGroup"), errRoot);

        String errUsual = FormWriteGateway.validateGroupPlacement(
                com._1c.g5.v8.dt.form.model.ManagedFormGroupType.BUTTON_GROUP, usual);
        assertNotNull(errUsual);
        assertTrue(errUsual.contains("CommandBar"), errUsual);

        assertNull(FormWriteGateway.validateGroupPlacement(
                com._1c.g5.v8.dt.form.model.ManagedFormGroupType.BUTTON_GROUP, cmdBar));
        assertNull(FormWriteGateway.validateGroupPlacement(
                com._1c.g5.v8.dt.form.model.ManagedFormGroupType.COMMAND_BAR, usual));

        String unknown = FormWriteGateway.unknownGroupTypeMessage("ButtonsBar");
        assertTrue(unknown.contains("CommandBar") && unknown.contains("UsualGroup"), unknown);
    }

    @Test
    void extensionNotFoundHintNamesBaseProject() {
        String hint = PropertyReferenceGateway.extensionNotFoundHint("MyExt", "BaseConf", "Catalog.Items");
        assertTrue(hint.contains("MyExt") && hint.contains("BaseConf") && hint.contains("Catalog.Items"), hint);
    }

    @Test
    void formHandlerStubsAreWrappedInStandardRegionsAndReuseExistingRegions() {
        assertEquals("ОбработчикиСобытийФормы", FormHandlerEdits.handlerRegionName(false, false, true));
        assertEquals("ОбработчикиСобытийЭлементовФормы", FormHandlerEdits.handlerRegionName(true, false, true));
        assertEquals("ОбработчикиКомандФормы", FormHandlerEdits.handlerRegionName(false, true, true));
        assertEquals("FormEventHandlers", FormHandlerEdits.handlerRegionName(false, false, false));

        String stub1 = "&НаСервере\nПроцедура ПриСозданииНаСервере(Отказ, СтандартнаяОбработка)\n\nКонецПроцедуры";
        String mod1 = FormHandlerEdits.insertHandlerStub("", stub1, "ОбработчикиСобытийФормы", true);
        assertEquals(
                "#Область ОбработчикиСобытийФормы\n\n" + stub1 + "\n\n#КонецОбласти\n",
                mod1);

        // Second form event goes inside the existing ОбработчикиСобытийФормы region.
        String stub2 = "&НаКлиенте\nПроцедура ПриОткрытии(Отказ)\n\nКонецПроцедуры";
        String mod2 = FormHandlerEdits.insertHandlerStub(mod1, stub2, "ОбработчикиСобытийФормы", true);
        assertEquals(
                "#Область ОбработчикиСобытийФормы\n\n" + stub1 + "\n\n" + stub2 + "\n\n#КонецОбласти\n",
                mod2);

        // Item event goes into a separate top-level region after #КонецОбласти.
        String stub3 = "&НаКлиенте\nПроцедура ПолеПриИзменении(Элемент)\n\nКонецПроцедуры";
        String mod3 = FormHandlerEdits.insertHandlerStub(mod2, stub3, "ОбработчикиСобытийЭлементовФормы", true);
        assertTrue(mod3.indexOf("#КонецОбласти") < mod3.indexOf("#Область ОбработчикиСобытийЭлементовФормы"), mod3);
        assertTrue(mod3.endsWith("#КонецОбласти\n"), mod3);
    }

    @Test
    void metadataDetailsExposesAccumulationRegisterTypeDefaultAndExplicit() {
        AccumulationRegister defaultReg = MdClassFactory.eINSTANCE.createAccumulationRegister();
        defaultReg.setName("StockBalances");
        MetadataReadGateway.MdDetails d1 = new MetadataReadGateway.MdDetails();
        MetadataReadGateway.populateDetails(null, defaultReg, d1);
        assertEquals("Balance", d1.properties.get("registerType"));

        AccumulationRegister turnoversReg = MdClassFactory.eINSTANCE.createAccumulationRegister();
        turnoversReg.setName("SalesTurnovers");
        turnoversReg.setRegisterType(AccumulationRegisterType.TURNOVERS);
        MetadataReadGateway.MdDetails d2 = new MetadataReadGateway.MdDetails();
        MetadataReadGateway.populateDetails(null, turnoversReg, d2);
        assertEquals("Turnovers", d2.properties.get("registerType"));
    }

    @Test
    void batchRollbackFlagAndAutoMaxWidthValidationAreExplicit() {
        FormWriteGateway.BatchFormItemsResult rolled = new FormWriteGateway.BatchFormItemsResult();
        FormWriteGateway.FormItemResult prev = new FormWriteGateway.FormItemResult();
        prev.applied = true;
        rolled.items.add(prev);
        FormWriteGateway.markBatchRolledBack(rolled, true, "items[1]: bad setting");
        assertFalse(rolled.ok);
        assertFalse(rolled.applied);
        assertFalse(prev.applied);
        assertEquals(Boolean.TRUE, rolled.batchRolledBack);
        assertNotNull(rolled.hint);
        assertTrue(rolled.hint.contains("rolled back") && rolled.hint.contains("resubmit"), rolled.hint);

        FormWriteGateway.BatchFormItemsResult dryRun = new FormWriteGateway.BatchFormItemsResult();
        FormWriteGateway.markBatchRolledBack(dryRun, false, "validation failed");
        assertNull(dryRun.batchRolledBack);

        String groupErr = FormWriteGateway.validateKindSpecificOptions("group", Map.of("autoMaxWidth", false));
        assertNotNull(groupErr);
        assertTrue(groupErr.contains("InputField") && groupErr.contains("LabelField"), groupErr);
        assertTrue(groupErr.contains("FormGroup") && groupErr.contains("CheckBox"), groupErr);

        FormField checkBox = FormFactory.eINSTANCE.createFormField();
        CheckBoxFieldExtInfo cbInfo = FormFactory.eINSTANCE.createCheckBoxFieldExtInfo();
        checkBox.setExtInfo(cbInfo);
        IllegalArgumentException ex = assertThrows(IllegalArgumentException.class,
                () -> FormItemEdits.validateSettings(checkBox, Map.of("autoMaxWidth", false)));
        assertTrue(ex.getMessage().contains("InputField") && ex.getMessage().contains("LabelField"), ex.getMessage());
        assertTrue(ex.getMessage().contains("CheckBox"), ex.getMessage());
    }

    @Test
    void validateQueryPeriodTypeHintExplainsUnquotedKeywords() {
        BslGateway.QueryIssue enIssue = new BslGateway.QueryIssue();
        enIssue.severity = "ERROR";
        enIssue.message = "Wrong type period";
        String hintEn = ValidateQueryTool.periodTypeHint(List.of(enIssue));
        assertNotNull(hintEn);
        assertTrue(hintEn.contains("unquoted keyword"), hintEn);
        assertTrue(hintEn.contains("ДЕНЬ/DAY") && hintEn.contains("МЕСЯЦ/MONTH") && hintEn.contains("ГОД/YEAR"), hintEn);

        BslGateway.QueryIssue ruIssue = new BslGateway.QueryIssue();
        ruIssue.severity = "ERROR";
        ruIssue.message = "Неверный вид периода в функции ДОБАВИТЬКДАТЕ";
        assertNotNull(ValidateQueryTool.periodTypeHint(List.of(ruIssue)));

        BslGateway.QueryIssue unrelated = new BslGateway.QueryIssue();
        unrelated.severity = "ERROR";
        unrelated.message = "Unknown field Foo";
        assertNull(ValidateQueryTool.periodTypeHint(List.of(unrelated)));
    }

    @Test
    void searchModulesWarnsOnLargeUnfilteredProjectAndOmitsWarningWhenFiltered() {
        String warn = BslGateway.unfilteredSearchWarning(null, 500, 500);
        assertNotNull(warn);
        assertTrue(warn.contains("pathFilter") && warn.contains("edt_semantic_search"), warn);

        assertNotNull(BslGateway.unfilteredSearchWarning("   ", 250, 20));
        assertNull(BslGateway.unfilteredSearchWarning("CommonModules", 500, 50));
        assertNull(BslGateway.unfilteredSearchWarning(null, 50, 50));

        BslGateway.SearchResult res = new BslGateway.SearchResult();
        res.ok = true;
        res.pattern = "FindMe";
        res.modulesScanned = 300;
        res.warning = warn;
        JsonObject json = SearchModulesTool.toJson(res);
        assertTrue(json.has("warning"));
        assertTrue(json.get("warning").getAsString().contains("pathFilter"));
    }

    @Test
    void replaceSchemaAutoEscapesRawAmpersandsInQueryAndModifyDcsReturnsExplicitErrorPayload() {
        var access = new HtmlTemplateRegressionTest.MemoryAccess();
        access.text = DcsEdit.STARTER_SCHEMA;
        var gateway = new HtmlTemplateGateway(access);
        String actualHash = ExactTextReplacement.hash(DcsEdit.STARTER_SCHEMA);

        String withRawParam = DcsEdit.STARTER_SCHEMA.replace(
                "1 КАК Поле1", "&НачалоПериода КАК Начало, &amp;Период КАК Период");
        var replaced = gateway.replaceSchema("Demo", "ExternalReport.Demo.Template.Main",
                withRawParam, actualHash, true, true);
        assertTrue(replaced.ok, replaced.message);
        assertTrue(access.text.contains("&amp;НачалоПериода КАК Начало, &amp;Период КАК Период"), access.text);
        assertFalse(access.text.contains("&amp;amp;"), access.text);

        // Failed editSchema populates explicit error + hint, and ModifyDcsTool.renderResult sets isError=true.
        var badOp = new DcsEdit.Operation("replaceFragment", null, null, null, null, null, null, null,
                "</query>", "</broken>", null);
        var failed = gateway.editSchema("Demo", "ExternalReport.Demo.Template.Main",
                List.of(badOp), replaced.resultHash, true);
        assertFalse(failed.ok);
        assertNotNull(failed.error);
        assertNotNull(failed.hint);

        JsonObject mcpReply = ModifyDcsTool.renderResult(failed);
        assertTrue(mcpReply.get("isError").getAsBoolean());
        JsonObject structured = mcpReply.getAsJsonObject("structuredContent");
        assertNotNull(structured);
        assertFalse(structured.get("ok").getAsBoolean());
        assertFalse(structured.get("error").getAsString().isBlank());
        assertFalse(structured.get("hint").getAsString().isBlank());
    }

    @Test
    void adoptObjectRejectsStandardAttributesWithExplicitHintAndDocumentedWarning() {
        var gateway = new MetadataWriteGateway();
        for (String stdFqn : List.of(
                "Attribute.Дата", "Attribute.Date",
                "Document.Order.Attribute.Дата", "Document.Order.Attribute.Номер",
                "Document.Order.Attribute.Проведен", "Document.Order.Attribute.Ссылка",
                "Catalog.Items.Attribute.Наименование", "Catalog.Items.Attribute.Код",
                "Catalog.Items.Attribute.ПометкаУдаления", "Catalog.Items.Attribute.ЭтоГруппа",
                "Catalog.Items.Attribute.Родитель", "Catalog.Items.Attribute.Владелец",
                "Catalog.Items.StandardAttribute.Code")) {
            assertNotNull(MetadataWriteGateway.standardAttributeName(stdFqn), stdFqn);
            var res = gateway.adoptObject("Ext", stdFqn, false);
            assertFalse(res.ok, stdFqn);
            assertEquals(Boolean.FALSE, res.adoptable, stdFqn);
            assertEquals(MetadataWriteGateway.STANDARD_ATTRIBUTE_ADOPT_HINT, res.hint, stdFqn);
            assertTrue(res.message.contains("standard attribute"), res.message);
        }

        // Own attributes and tabular-section attributes are NOT blocked as standard attributes.
        assertNull(MetadataWriteGateway.standardAttributeName("Document.Order.Attribute.ShipDate"));
        assertNull(MetadataWriteGateway.standardAttributeName("Document.Order.TabularSection.Goods.Attribute.Date"));
        assertNull(MetadataWriteGateway.standardAttributeName("Catalog.Items"));

        // Descriptor warns about standard attributes.
        JsonObject desc = new AdoptObjectTool().descriptor();
        assertTrue(desc.get("description").getAsString().contains("Standard attributes"));
        assertTrue(desc.getAsJsonObject("inputSchema").getAsJsonObject("properties")
                .getAsJsonObject("fqn").get("description").getAsString().contains("standard attributes"));
    }

    @Test
    void modifyFormItemUnwrapsWrappedPropertiesWithTopLevelPrecedence() {
        JsonObject args = new JsonObject();
        args.addProperty("projectName", "Demo");
        args.addProperty("formFqn", "DataProcessor.Demo.Form.Form");
        args.addProperty("name", "Field1");
        args.addProperty("titleRu", "TopTitle");
        args.addProperty("width", 20);
        JsonObject wrapped = new JsonObject();
        wrapped.addProperty("titleRu", "WrappedTitle");
        wrapped.addProperty("readOnly", true);
        wrapped.addProperty("titleLocation", "Top");
        wrapped.addProperty("visible", false);
        args.add("properties", wrapped);

        JsonObject merged = ModifyFormItemTool.unwrapProperties(args);
        assertFalse(merged.has("properties"));
        assertEquals("TopTitle", merged.get("titleRu").getAsString());
        assertEquals(20, merged.get("width").getAsInt());
        assertTrue(merged.get("readOnly").getAsBoolean());
        assertEquals("Top", merged.get("titleLocation").getAsString());
        assertFalse(merged.get("visible").getAsBoolean());

        // Unknown key inside properties is refused rather than silently dropped.
        JsonObject bad = new JsonObject();
        JsonObject badWrapped = new JsonObject();
        badWrapped.addProperty("notARealProperty", 1);
        bad.add("properties", badWrapped);
        assertThrows(IllegalArgumentException.class, () -> ModifyFormItemTool.unwrapProperties(bad));

        // Descriptor exposes properties wrapper.
        JsonObject props = new ModifyFormItemTool().descriptor()
                .getAsJsonObject("inputSchema").getAsJsonObject("properties");
        assertTrue(props.has("properties"));
    }

    @Test
    void addFormItemSupportsTitleLocationAndReadOnlyAndGivesHintsForPictureAndIndex() {
        JsonObject addSchema = new AddFormItemTool().descriptor()
                .getAsJsonObject("inputSchema").getAsJsonObject("properties");
        assertTrue(addSchema.has("titleLocation"));
        assertTrue(addSchema.has("readOnly"));
        JsonObject batchItemProps = addSchema.getAsJsonObject("items")
                .getAsJsonObject("items").getAsJsonObject("properties");
        assertTrue(batchItemProps.has("titleLocation"));
        assertTrue(batchItemProps.has("readOnly"));

        // titleLocation + readOnly validate and apply on InputField, UsualGroup, and Table.
        FormField field = FormFactory.eINSTANCE.createFormField();
        field.setType(ManagedFormFieldType.INPUT_FIELD);
        InputFieldExtInfo fieldInfo = FormFactory.eINSTANCE.createInputFieldExtInfo();
        field.setExtInfo(fieldInfo);
        FormItemEdits.validateSettings(field, Map.of("titleLocation", "Top", "readOnly", true));
        FormItemEdits.applySettings(field, Map.of("titleLocation", "Top", "readOnly", true), t -> { }, false);
        Map<String, Object> fieldRead = FormItemEdits.readSettings(field);
        assertEquals("Top", fieldRead.get("titleLocation"));
        assertEquals(Boolean.TRUE, fieldRead.get("readOnly"));

        FormGroup group = FormFactory.eINSTANCE.createFormGroup();
        group.setType(ManagedFormGroupType.USUAL_GROUP);
        UsualGroupExtInfo groupInfo = FormFactory.eINSTANCE.createUsualGroupExtInfo();
        group.setExtInfo(groupInfo);
        FormItemEdits.validateSettings(group, Map.of("titleLocation", "Left"));
        FormItemEdits.applySettings(group, Map.of("titleLocation", "Left"), t -> { }, false);
        assertEquals("Left", FormItemEdits.readSettings(group).get("titleLocation"));

        Table table = FormFactory.eINSTANCE.createTable();
        FormItemEdits.validateSettings(table, Map.of("readOnly", true));
        FormItemEdits.applySettings(table, Map.of("readOnly", true), t -> { }, false);
        assertEquals(Boolean.TRUE, FormItemEdits.readSettings(table).get("readOnly"));

        // Invalid StdPicture.* produces popular StdPicture names in error + validationHint.
        IEObjectProvider emptyProvider = (IEObjectProvider) java.lang.reflect.Proxy.newProxyInstance(
                AuditWaveFixesSdkTest.class.getClassLoader(),
                new Class<?>[] { IEObjectProvider.class },
                (p, method, args) -> switch (method.getName()) {
                    case "getEObjectDescriptions" -> List.of();
                    case "createProxy" -> null;
                    default -> throw new UnsupportedOperationException(method.getName());
                });
        IllegalArgumentException picEx = assertThrows(IllegalArgumentException.class,
                () -> FormPictures.reference(null, "StdPicture.NonExistentIcon", new Version(8, 5, 1), emptyProvider));
        assertTrue(picEx.getMessage().contains("StdPicture.Change"), picEx.getMessage());
        assertTrue(picEx.getMessage().contains("StdPicture.Refresh"), picEx.getMessage());
        String picHint = FormWriteGateway.validationHint(picEx.getMessage());
        assertNotNull(picHint);
        assertTrue(picHint.contains("StdPicture.Change") && picHint.contains("StdPicture.Print")
                && picHint.contains("StdPicture.GenerateReport")
                && picHint.contains("StdPicture.SettingsComposerUserSettings"), picHint);

        // Out-of-range index on an empty container produces valid range 0..0 and omit-index hint.
        Form form = FormFactory.eINSTANCE.createForm();
        IllegalArgumentException idxEx = assertThrows(IllegalArgumentException.class,
                () -> FormItemEdits.position(form, null, null, 1, null, null));
        assertTrue(idxEx.getMessage().contains("0..0"), idxEx.getMessage());
        assertTrue(idxEx.getMessage().contains("omit index"), idxEx.getMessage());
        String idxHint = FormWriteGateway.validationHint(idxEx.getMessage());
        assertNotNull(idxHint);
        assertTrue(idxHint.contains("0..0") && idxHint.contains("omit index"), idxHint);
    }
}
