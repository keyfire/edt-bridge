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
import org.junit.jupiter.api.Test;
import com._1c.g5.v8.dt.form.model.CommandHandler;
import com._1c.g5.v8.dt.form.model.CommandHandlerExtension;
import com._1c.g5.v8.dt.form.model.DocumentFormExtInfo;
import com._1c.g5.v8.dt.form.model.EventHandler;
import com._1c.g5.v8.dt.form.model.EventHandlerContainer;
import com._1c.g5.v8.dt.form.model.EventHandlerExtension;
import com._1c.g5.v8.dt.form.model.ExtendedMethodCallType;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormCommand;
import com._1c.g5.v8.dt.form.model.FormCommandHandlerContainer;
import com._1c.g5.v8.dt.form.model.FormExtensionCommandHandlerContainer;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.InputFieldExtInfo;
import com._1c.g5.v8.dt.mcore.Event;
import com._1c.g5.v8.dt.mcore.McoreFactory;

class FormHandlerExtensionTest {

    @Test
    void parsesEnglishAndRussianCallTypesAndRefusesUnknown() {
        assertNull(FormHandlerEdits.parseCallType(null));
        assertNull(FormHandlerEdits.parseCallType("   "));
        assertEquals(ExtendedMethodCallType.BEFORE, FormHandlerEdits.parseCallType("Before"));
        assertEquals(ExtendedMethodCallType.BEFORE, FormHandlerEdits.parseCallType("before"));
        assertEquals(ExtendedMethodCallType.BEFORE, FormHandlerEdits.parseCallType("Перед"));
        assertEquals(ExtendedMethodCallType.AFTER, FormHandlerEdits.parseCallType("After"));
        assertEquals(ExtendedMethodCallType.AFTER, FormHandlerEdits.parseCallType("После"));
        assertEquals(ExtendedMethodCallType.OVERRIDE, FormHandlerEdits.parseCallType("Instead"));
        assertEquals(ExtendedMethodCallType.OVERRIDE, FormHandlerEdits.parseCallType("Override"));
        assertEquals(ExtendedMethodCallType.OVERRIDE, FormHandlerEdits.parseCallType("Around"));
        assertEquals(ExtendedMethodCallType.OVERRIDE, FormHandlerEdits.parseCallType("Вместо"));
        assertEquals(ExtendedMethodCallType.CHANGE_AND_VALIDATE, FormHandlerEdits.parseCallType("ChangeAndValidate"));
        assertEquals(ExtendedMethodCallType.CHANGE_AND_VALIDATE, FormHandlerEdits.parseCallType("ИзменениеИКонтроль"));

        var ex = assertThrows(IllegalArgumentException.class, () -> FormHandlerEdits.parseCallType("During"));
        assertTrue(ex.getMessage().contains("Before"), ex.getMessage());
        assertTrue(ex.getMessage().contains("Instead"), ex.getMessage());
    }

    @Test
    void buildsDefaultHandlerNameWithExtensionPrefixAndCallTypeSuffix() {
        assertEquals("ПриСозданииНаСервере",
                FormHandlerEdits.defaultHandlerName(null, "ПриСозданииНаСервере", null, "Расш1_", true));
        assertEquals("Расш1_ПриСозданииНаСервереПосле",
                FormHandlerEdits.defaultHandlerName(null, "ПриСозданииНаСервере",
                        ExtendedMethodCallType.AFTER, "Расш1_", true));
        assertEquals("Расш1_ПолеКодаПриИзмененииПеред",
                FormHandlerEdits.defaultHandlerName("ПолеКода", "ПриИзменении",
                        ExtendedMethodCallType.BEFORE, "Расш1_", true));
        assertEquals("Ext_OnCreateAtServerAround",
                FormHandlerEdits.defaultHandlerName(null, "OnCreateAtServer",
                        ExtendedMethodCallType.OVERRIDE, "Ext_", false));
        assertEquals("OnCreateAtServerChangeAndValidate",
                FormHandlerEdits.defaultHandlerName(null, "OnCreateAtServer",
                        ExtendedMethodCallType.CHANGE_AND_VALIDATE, null, false));
    }

    @Test
    void refusesCallTypeOnRegularFormAndOnExtensionOwnedItem() {
        Event onCreate = event("OnCreateAtServer");
        Form regularForm = FormFactory.eINSTANCE.createForm();
        var onRegular = FormHandlerEdits.checkAdd(regularForm, regularForm, "OnCreateAtServer",
                "ПриСозданииНаСервере", ExtendedMethodCallType.AFTER);
        assertFalse(onRegular.ok());
        assertTrue(onRegular.message().contains("adopted"), onRegular.message());

        Form baseForm = FormFactory.eINSTANCE.createForm();
        Form adoptedForm = FormFactory.eINSTANCE.createForm();
        adoptedForm.setBaseForm(baseForm);
        FormField adoptedField = FormFactory.eINSTANCE.createFormField();
        adoptedField.setName("CodeField");
        baseForm.getItems().add(adoptedField);

        FormField adoptedCopy = FormFactory.eINSTANCE.createFormField();
        adoptedCopy.setName("CodeField");
        adoptedForm.getItems().add(adoptedCopy);

        FormField extensionField = FormFactory.eINSTANCE.createFormField();
        extensionField.setName("Ext_CustomField");
        adoptedForm.getItems().add(extensionField);

        assertTrue(FormHandlerEdits.isAdoptedTarget(adoptedForm, adoptedForm));
        assertTrue(FormHandlerEdits.isAdoptedTarget(adoptedForm, adoptedCopy));
        assertFalse(FormHandlerEdits.isAdoptedTarget(adoptedForm, extensionField));

        var onExtItem = FormHandlerEdits.checkAdd(adoptedForm, extensionField, "OnChange",
                "ПриИзменении", ExtendedMethodCallType.AFTER);
        assertTrue(onExtItem.ok(), "extension-owned item should softly ignore callType instead of failing");
        assertTrue(onExtItem.callTypeIgnored());
        assertNotNull(onExtItem.warning());
        assertTrue(onExtItem.warning().contains("Ext_CustomField"), onExtItem.warning());

        var onAdoptedItem = FormHandlerEdits.checkAdd(adoptedForm, adoptedCopy, "OnChange",
                "ПриИзменении", ExtendedMethodCallType.AFTER);
        assertTrue(onAdoptedItem.ok());
        assertFalse(onAdoptedItem.callTypeIgnored());
        assertNotNull(onCreate);
    }

    @Test
    void distinguishesBaseFormHandlerFromExtensionHandlersAndEnforcesCallTypeCombinations() {
        Event onCreate = event("OnCreateAtServer");
        Form baseForm = FormFactory.eINSTANCE.createForm();
        baseForm.getHandlers().add(FormHandlerEdits.createHandler(onCreate, "ПриСозданииНаСервере", null));

        Form adoptedForm = FormFactory.eINSTANCE.createForm();
        adoptedForm.setBaseForm(baseForm);

        // Omitting callType when base form already handles the event must refuse clearly.
        var withoutCallType = FormHandlerEdits.checkAdd(adoptedForm, adoptedForm, "OnCreateAtServer",
                "ПриСозданииНаСервере", null);
        assertFalse(withoutCallType.ok());
        assertEquals("ПриСозданииНаСервере", withoutCallType.baseHandler());
        assertTrue(withoutCallType.message().contains("callType"), withoutCallType.message());

        // When BaseForm.form omits handlers (as EDT does), an external base handler from the parent
        // configuration project still flags base-form occupancy and refuses omitting callType.
        Form adoptedEmptyBase = FormFactory.eINSTANCE.createForm();
        adoptedEmptyBase.setBaseForm(FormFactory.eINSTANCE.createForm());
        var externalBase = FormHandlerEdits.checkAdd(adoptedEmptyBase, adoptedEmptyBase, "OnCreateAtServer",
                "ПриСозданииНаСервере", null, "ПриСозданииНаСервере");
        assertFalse(externalBase.ok());
        assertEquals("ПриСозданииНаСервере", externalBase.baseHandler());
        assertTrue(externalBase.message().contains("callType"), externalBase.message());
        var externalBaseWithCallType = FormHandlerEdits.checkAdd(adoptedEmptyBase, adoptedEmptyBase,
                "OnCreateAtServer", "ПриСозданииНаСервере", ExtendedMethodCallType.AFTER, "ПриСозданииНаСервере");
        assertTrue(externalBaseWithCallType.ok());
        assertEquals("ПриСозданииНаСервере", externalBaseWithCallType.baseHandler());

        // Adding After is allowed even though BaseForm handles OnCreateAtServer.
        var addAfter = FormHandlerEdits.checkAdd(adoptedForm, adoptedForm, "OnCreateAtServer",
                "ПриСозданииНаСервере", ExtendedMethodCallType.AFTER);
        assertTrue(addAfter.ok());
        assertEquals("ПриСозданииНаСервере", addAfter.baseHandler());

        EventHandler afterHandler = FormHandlerEdits.createHandler(onCreate,
                "Расш_ПриСозданииНаСервереПосле", ExtendedMethodCallType.AFTER);
        assertInstanceOf(EventHandlerExtension.class, afterHandler);
        assertEquals(ExtendedMethodCallType.AFTER, ((EventHandlerExtension) afterHandler).getCallType());
        adoptedForm.getHandlers().add(afterHandler);

        // Duplicate After is refused.
        var dupAfter = FormHandlerEdits.checkAdd(adoptedForm, adoptedForm, "OnCreateAtServer",
                "ПриСозданииНаСервере", ExtendedMethodCallType.AFTER);
        assertFalse(dupAfter.ok());
        assertEquals("Расш_ПриСозданииНаСервереПосле", dupAfter.existingHandler());

        // Override cannot be combined with existing After.
        var overrideConflict = FormHandlerEdits.checkAdd(adoptedForm, adoptedForm, "OnCreateAtServer",
                "ПриСозданииНаСервере", ExtendedMethodCallType.OVERRIDE);
        assertFalse(overrideConflict.ok());

        // Before alongside After is allowed.
        var addBefore = FormHandlerEdits.checkAdd(adoptedForm, adoptedForm, "OnCreateAtServer",
                "ПриСозданииНаСервере", ExtendedMethodCallType.BEFORE);
        assertTrue(addBefore.ok());
        adoptedForm.getHandlers().add(FormHandlerEdits.createHandler(onCreate,
                "Расш_ПриСозданииНаСервереПеред", ExtendedMethodCallType.BEFORE));

        // Removal without filter is ambiguous (2 candidates); filtering by callType or handler disambiguates.
        var ambiguous = FormHandlerEdits.selectForRemoval(adoptedForm, "OnCreateAtServer", null, null);
        assertEquals(2, ambiguous.matches().size());
        assertEquals(2, FormHandlerEdits.toCandidates(ambiguous.matches()).size());

        var byCallType = FormHandlerEdits.selectForRemoval(adoptedForm, "OnCreateAtServer", null,
                ExtendedMethodCallType.BEFORE);
        assertEquals(1, byCallType.matches().size());
        assertEquals("Расш_ПриСозданииНаСервереПеред", byCallType.matches().get(0).getName());

        var byHandler = FormHandlerEdits.selectForRemoval(adoptedForm, "OnCreateAtServer",
                "расш_присозданиинасерверепосле", null);
        assertEquals(1, byHandler.matches().size());
        assertEquals("Расш_ПриСозданииНаСервереПосле", byHandler.matches().get(0).getName());

        var mismatch = FormHandlerEdits.selectForRemoval(adoptedForm, "OnCreateAtServer", null,
                ExtendedMethodCallType.OVERRIDE);
        assertTrue(mismatch.matches().isEmpty());
        assertEquals(2, mismatch.eventHandlers().size());
    }

    @Test
    void formGatewayReportsCallTypeForExtensionEventAndCommandHandlersOnly() {
        Event onCreate = event("OnCreateAtServer");
        FormGateway gateway = new FormGateway();

        EventHandler regular = FormHandlerEdits.createHandler(onCreate, "OnCreateAtServer", null);
        FormGateway.FormEvt regularEvt = gateway.eventOf(regular);
        assertEquals("OnCreateAtServer", regularEvt.name);
        assertEquals("OnCreateAtServer", regularEvt.event);
        assertNull(regularEvt.callType);

        EventHandler extending = FormHandlerEdits.createHandler(onCreate, "Ext_OnCreateAfter",
                ExtendedMethodCallType.AFTER);
        FormGateway.FormEvt extEvt = gateway.eventOf(extending);
        assertEquals("Ext_OnCreateAfter", extEvt.name);
        assertEquals("OnCreateAtServer", extEvt.event);
        assertEquals("After", extEvt.callType);

        // Regular form command -> no callType, empty handlers list.
        FormCommand regularCmd = FormFactory.eINSTANCE.createFormCommand();
        regularCmd.setName("Run");
        FormCommandHandlerContainer regularAction = FormFactory.eINSTANCE.createFormCommandHandlerContainer();
        CommandHandler regularCmdHandler = FormFactory.eINSTANCE.createCommandHandler();
        regularCmdHandler.setName("RunHandler");
        regularAction.setHandler(regularCmdHandler);
        regularCmd.setAction(regularAction);
        FormGateway.FormCmd regularDescribed = gateway.commandOf(regularCmd);
        assertEquals("RunHandler", regularDescribed.handler);
        assertNull(regularDescribed.callType);
        assertTrue(regularDescribed.handlers.isEmpty());

        // Extension form command with two extending handlers -> handler+callType plus full handlers list.
        FormCommand extCmd = FormFactory.eINSTANCE.createFormCommand();
        extCmd.setName("Post");
        FormExtensionCommandHandlerContainer extAction =
                FormFactory.eINSTANCE.createFormExtensionCommandHandlerContainer();
        CommandHandlerExtension h1 = FormFactory.eINSTANCE.createCommandHandlerExtension();
        h1.setName("Ext_PostBefore");
        h1.setCallType(ExtendedMethodCallType.BEFORE);
        CommandHandlerExtension h2 = FormFactory.eINSTANCE.createCommandHandlerExtension();
        h2.setName("Ext_PostAfter");
        h2.setCallType(ExtendedMethodCallType.AFTER);
        extAction.getHandlers().addAll(List.of(h1, h2));
        extCmd.setAction(extAction);

        FormGateway.FormCmd extDescribed = gateway.commandOf(extCmd);
        assertEquals("Ext_PostBefore", extDescribed.handler);
        assertEquals("Before", extDescribed.callType);
        assertEquals(2, extDescribed.handlers.size());
        assertEquals("Ext_PostAfter", extDescribed.handlers.get(1).name);
        assertEquals("After", extDescribed.handlers.get(1).callType);
    }

    @Test
    void routesExtInfoEventsSeparatelyFromRootFormAndFieldEvents() {
        Event onCreate = event("OnCreateAtServer");
        Event afterWrite = event("AfterWrite");
        Event onChange = event("OnChange");
        Event startChoice = event("StartChoice");

        Form baseForm = FormFactory.eINSTANCE.createForm();
        DocumentFormExtInfo baseDocExt = FormFactory.eINSTANCE.createDocumentFormExtInfo();
        baseForm.setExtInfo(baseDocExt);
        baseForm.getHandlers().add(FormHandlerEdits.createHandler(onCreate, "ПриСозданииНаСервере", null));
        baseDocExt.getHandlers().add(FormHandlerEdits.createHandler(afterWrite, "ПослеЗаписи", null));

        FormField baseField = FormFactory.eINSTANCE.createFormField();
        baseField.setName("ShipmentDate");
        InputFieldExtInfo baseFieldExt = FormFactory.eINSTANCE.createInputFieldExtInfo();
        baseField.setExtInfo(baseFieldExt);
        baseFieldExt.getHandlers().add(FormHandlerEdits.createHandler(startChoice, "ДатаОтгрузкиНачалоВыбора", null));
        baseForm.getItems().add(baseField);

        // Base handlers inside DocumentFormExtInfo and InputFieldExtInfo must be discovered.
        assertEquals("ПриСозданииНаСервере", FormHandlerEdits.findBaseHandler(baseForm, "OnCreateAtServer"));
        assertEquals("ПослеЗаписи", FormHandlerEdits.findBaseHandler(baseForm, "AfterWrite"));
        assertEquals("ДатаОтгрузкиНачалоВыбора", FormHandlerEdits.findBaseHandler(baseField, "StartChoice"));

        Form adoptedForm = FormFactory.eINSTANCE.createForm();
        adoptedForm.setBaseForm(baseForm);
        DocumentFormExtInfo adoptedDocExt = FormFactory.eINSTANCE.createDocumentFormExtInfo();
        adoptedForm.setExtInfo(adoptedDocExt);

        FormField adoptedField = FormFactory.eINSTANCE.createFormField();
        adoptedField.setName("ShipmentDate");
        InputFieldExtInfo adoptedFieldExt = FormFactory.eINSTANCE.createInputFieldExtInfo();
        adoptedField.setExtInfo(adoptedFieldExt);
        adoptedForm.getItems().add(adoptedField);

        // Omitting callType when base form handles AfterWrite inside DocumentFormExtInfo is refused.
        var noCallTypeOnExtEvent = FormHandlerEdits.checkAdd(adoptedForm, adoptedForm, "AfterWrite",
                "ПослеЗаписи", null);
        assertFalse(noCallTypeOnExtEvent.ok());
        assertEquals("ПослеЗаписи", noCallTypeOnExtEvent.baseHandler());

        // Target container routing: root events stay on Form/FormField, extInfo events go to ExtInfo.
        EventHandlerContainer rootTarget = FormHandlerEdits.targetContainer(adoptedForm, ext -> false);
        EventHandlerContainer extTarget = FormHandlerEdits.targetContainer(adoptedForm, ext -> ext == adoptedDocExt);
        assertSame(adoptedForm, rootTarget);
        assertSame(adoptedDocExt, extTarget);

        EventHandler onCreateExt = FormHandlerEdits.createHandler(onCreate,
                "Расш1_ПриСозданииНаСервереПосле", ExtendedMethodCallType.AFTER);
        EventHandler afterWriteExt = FormHandlerEdits.createHandler(afterWrite,
                "Расш1_ПослеЗаписиПосле", ExtendedMethodCallType.AFTER);
        rootTarget.getHandlers().add(onCreateExt);
        extTarget.getHandlers().add(afterWriteExt);

        assertEquals(1, adoptedForm.getHandlers().size());
        assertEquals(1, adoptedDocExt.getHandlers().size());
        assertEquals(List.of(onCreateExt, afterWriteExt), FormHandlerEdits.allHandlers(adoptedForm));

        // Duplicate detection and removal must span extInfo handlers as well.
        var dupAfterWrite = FormHandlerEdits.checkAdd(adoptedForm, adoptedForm, "AfterWrite",
                "ПослеЗаписи", ExtendedMethodCallType.AFTER);
        assertFalse(dupAfterWrite.ok());
        assertEquals("Расш1_ПослеЗаписиПосле", dupAfterWrite.existingHandler());

        var matchAfterWrite = FormHandlerEdits.selectForRemoval(adoptedForm, "AfterWrite", null,
                ExtendedMethodCallType.AFTER);
        assertEquals(1, matchAfterWrite.matches().size());
        assertTrue(FormHandlerEdits.removeHandler(adoptedForm, matchAfterWrite.matches().get(0)));
        assertTrue(adoptedDocExt.getHandlers().isEmpty());
        assertEquals(1, adoptedForm.getHandlers().size());

        // Field-level routing between FormField (OnChange) and InputFieldExtInfo (StartChoice).
        EventHandlerContainer fieldRoot = FormHandlerEdits.targetContainer(adoptedField, ext -> false);
        EventHandlerContainer fieldExt = FormHandlerEdits.targetContainer(adoptedField, ext -> ext == adoptedFieldExt);
        assertSame(adoptedField, fieldRoot);
        assertSame(adoptedFieldExt, fieldExt);
        fieldRoot.getHandlers().add(FormHandlerEdits.createHandler(onChange,
                "Расш1_ДатаПриИзмененииПосле", ExtendedMethodCallType.AFTER));
        fieldExt.getHandlers().add(FormHandlerEdits.createHandler(startChoice,
                "Расш1_ДатаНачалоВыбораПосле", ExtendedMethodCallType.AFTER));
        assertEquals(2, FormHandlerEdits.allHandlers(adoptedField).size());
    }

    private static Event event(String name) {
        Event ev = McoreFactory.eINSTANCE.createEvent();
        ev.setName(name);
        return ev;
    }
}
