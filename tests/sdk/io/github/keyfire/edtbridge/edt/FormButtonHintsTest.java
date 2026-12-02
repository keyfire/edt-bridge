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

import java.util.Map;
import org.junit.jupiter.api.Test;
import com._1c.g5.v8.dt.form.model.AutoCommandBar;
import com._1c.g5.v8.dt.form.model.CurrentRowUse;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormCommand;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormGroup;
import com._1c.g5.v8.dt.form.model.ManagedFormGroupType;
import com._1c.g5.v8.dt.form.model.Table;

class FormButtonHintsTest {

    @Test
    void tableAutoCommandBarWithDefaultOrAutoRowUseEmitsBothHints() {
        Form form = FormFactory.eINSTANCE.createForm();
        Table table = FormFactory.eINSTANCE.createTable();
        table.setName("Items");
        AutoCommandBar bar = FormFactory.eINSTANCE.createAutoCommandBar();
        bar.setName("ItemsCommandBar");
        table.setAutoCommandBar(bar);
        form.getItems().add(table);

        FormCommand cmd = FormFactory.eINSTANCE.createFormCommand();
        cmd.setName("Refresh");
        cmd.setCurrentRowUse(CurrentRowUse.AUTO);

        String warning = FormItemEdits.buttonWarning(bar, cmd, Map.of());
        assertNotNull(warning);
        assertTrue(warning.contains("currentRowUse=Auto"), warning);
        assertTrue(warning.contains("DontUse"), warning);
        assertTrue(warning.contains("edt_add_form_command"), warning);
        assertTrue(warning.contains("edt_modify_form_command"), warning);
        assertTrue(warning.contains("Version 8.5"), warning);
        assertTrue(warning.contains("buttonImportance=\"Normal\""), warning);
    }

    @Test
    void nestedGroupsInsideTableCommandBarRespectHierarchy() {
        Form form = FormFactory.eINSTANCE.createForm();
        Table table = FormFactory.eINSTANCE.createTable();
        table.setName("Items");
        AutoCommandBar bar = FormFactory.eINSTANCE.createAutoCommandBar();
        bar.setName("ItemsCommandBar");
        table.setAutoCommandBar(bar);

        FormGroup buttonGroup = FormFactory.eINSTANCE.createFormGroup();
        buttonGroup.setName("ActionsGroup");
        buttonGroup.setType(ManagedFormGroupType.BUTTON_GROUP);
        bar.getItems().add(buttonGroup);

        FormGroup popup = FormFactory.eINSTANCE.createFormGroup();
        popup.setName("MoreMenu");
        popup.setType(ManagedFormGroupType.POPUP);
        bar.getItems().add(popup);
        form.getItems().add(table);

        FormCommand cmd = FormFactory.eINSTANCE.createFormCommand();
        cmd.setName("Refresh");
        cmd.setCurrentRowUse(CurrentRowUse.AUTO);

        String groupWarning = FormItemEdits.buttonWarning(buttonGroup, cmd, Map.of());
        assertNotNull(groupWarning);
        assertTrue(groupWarning.contains("currentRowUse=Auto"), groupWarning);
        assertTrue(groupWarning.contains("buttonImportance=\"Normal\""), groupWarning);

        String popupWarning = FormItemEdits.buttonWarning(popup, cmd, Map.of());
        assertNotNull(popupWarning);
        assertTrue(popupWarning.contains("currentRowUse=Auto"), popupWarning);
        assertFalse(popupWarning.contains("buttonImportance"), popupWarning);
    }

    @Test
    void dontUseAndUseSuppressRowHintAndExplicitImportanceOrDefaultSuppressImportanceHint() {
        Table table = FormFactory.eINSTANCE.createTable();
        AutoCommandBar bar = FormFactory.eINSTANCE.createAutoCommandBar();
        table.setAutoCommandBar(bar);

        FormCommand dontUse = FormFactory.eINSTANCE.createFormCommand();
        dontUse.setName("Refresh");
        dontUse.setCurrentRowUse(CurrentRowUse.DONT_USE);

        FormCommand use = FormFactory.eINSTANCE.createFormCommand();
        use.setName("OpenRow");
        use.setCurrentRowUse(CurrentRowUse.USE);

        String dontUseOnlyImportance = FormItemEdits.buttonWarning(bar, dontUse, Map.of());
        assertNotNull(dontUseOnlyImportance);
        assertFalse(dontUseOnlyImportance.contains("currentRowUse"), dontUseOnlyImportance);
        assertTrue(dontUseOnlyImportance.contains("buttonImportance=\"Normal\""), dontUseOnlyImportance);

        String useOnlyImportance = FormItemEdits.buttonWarning(bar, use, Map.of());
        assertNotNull(useOnlyImportance);
        assertFalse(useOnlyImportance.contains("currentRowUse"), useOnlyImportance);
        assertTrue(useOnlyImportance.contains("buttonImportance=\"Normal\""), useOnlyImportance);

        String falseDefault = FormItemEdits.buttonWarning(bar, dontUse, Map.of("defaultButton", false));
        assertNotNull(falseDefault);
        assertTrue(falseDefault.contains("buttonImportance=\"Normal\""), falseDefault);

        assertNull(FormItemEdits.buttonWarning(bar, dontUse, Map.of("buttonImportance", "Normal")));
        assertNull(FormItemEdits.buttonWarning(bar, use, Map.of("defaultButton", true)));
    }

    @Test
    void formCommandBarAndStandaloneCommandBarEmitOnlyImportanceHint() {
        Form form = FormFactory.eINSTANCE.createForm();
        AutoCommandBar formBar = FormFactory.eINSTANCE.createAutoCommandBar();
        formBar.setName("FormCommandBar");
        form.setAutoCommandBar(formBar);

        FormGroup commandBar = FormFactory.eINSTANCE.createFormGroup();
        commandBar.setName("Toolbar");
        commandBar.setType(ManagedFormGroupType.COMMAND_BAR);
        form.getItems().add(commandBar);

        FormCommand cmd = FormFactory.eINSTANCE.createFormCommand();
        cmd.setName("Run");

        for (var container : java.util.List.of(formBar, commandBar)) {
            String warning = FormItemEdits.buttonWarning(container, cmd, Map.of());
            assertNotNull(warning);
            assertFalse(warning.contains("currentRowUse"), warning);
            assertTrue(warning.contains("Version 8.5"), warning);
            assertTrue(warning.contains("buttonImportance=\"Normal\""), warning);

            assertNull(FormItemEdits.buttonWarning(container, cmd, Map.of("buttonImportance", "Normal")));
            assertNull(FormItemEdits.buttonWarning(container, cmd, Map.of("defaultButton", true)));
        }
    }

    @Test
    void buttonOutsideCommandBarEmitsNoHint() {
        Form form = FormFactory.eINSTANCE.createForm();
        FormGroup usual = FormWriteGateway.groupPrototype(ManagedFormGroupType.USUAL_GROUP);
        usual.setName("Header");
        form.getItems().add(usual);

        FormCommand cmd = FormFactory.eINSTANCE.createFormCommand();
        cmd.setName("Run");

        assertNull(FormItemEdits.buttonWarning(form, cmd, Map.of()));
        assertNull(FormItemEdits.buttonWarning(usual, cmd, Map.of()));
    }
}
