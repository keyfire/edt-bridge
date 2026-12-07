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
import com._1c.g5.v8.dt.form.model.EventHandler;
import com._1c.g5.v8.dt.form.model.EventHandlerExtension;
import com._1c.g5.v8.dt.form.model.ExtendedMethodCallType;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormCommand;
import com._1c.g5.v8.dt.form.model.FormCommandHandlerContainer;
import com._1c.g5.v8.dt.form.model.FormExtensionCommandHandlerContainer;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormField;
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
        assertFalse(onExtItem.ok());
        assertTrue(onExtItem.message().contains("Ext_CustomField"), onExtItem.message());

        var onAdoptedItem = FormHandlerEdits.checkAdd(adoptedForm, adoptedCopy, "OnChange",
                "ПриИзменении", ExtendedMethodCallType.AFTER);
        assertTrue(onAdoptedItem.ok());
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

    private static Event event(String name) {
        Event ev = McoreFactory.eINSTANCE.createEvent();
        ev.setName(name);
        return ev;
    }
}
