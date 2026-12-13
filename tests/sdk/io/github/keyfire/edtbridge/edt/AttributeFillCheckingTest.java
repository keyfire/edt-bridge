package io.github.keyfire.edtbridge.edt;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import com._1c.g5.v8.dt.form.model.AutoSaveFormDataInSettings;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormAttribute;
import com._1c.g5.v8.dt.form.model.FormAttributeColumn;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.SaveFormDataInSettings;
import com._1c.g5.v8.dt.metadata.common.FillChecking;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;
import com._1c.g5.v8.dt.mcore.McoreFactory;

class AttributeFillCheckingTest {

    @Test void fillCheckingIsNamedByItsLiteralOrName() {
        assertEquals(FillChecking.SHOW_ERROR, FormWriteGateway.fillCheckingOf("ShowError"));
        assertEquals(FillChecking.SHOW_ERROR, FormWriteGateway.fillCheckingOf(" showerror "));
        assertEquals(FillChecking.SHOW_ERROR, FormWriteGateway.fillCheckingOf("SHOW_ERROR"));
        assertEquals(FillChecking.DONT_CHECK, FormWriteGateway.fillCheckingOf("DontCheck"));
        var unknown = assertThrows(IllegalArgumentException.class, () -> FormWriteGateway.fillCheckingOf("Required"));
        assertTrue(unknown.getMessage().contains("ShowError"), unknown.getMessage());
        assertTrue(unknown.getMessage().contains("DontCheck"), unknown.getMessage());
    }

    @Test void formAttributeTakesFillCheckingAndSavedPathsAndReadsThemBack() {
        FormAttribute attribute = FormFactory.eINSTANCE.createFormAttribute();
        attribute.setName("Период");
        attribute.setValueType(McoreFactory.eINSTANCE.createTypeDescription());
        List<String> paths = FormWriteGateway.settingsSavedPaths("Период", null, List.of("Период", "ДатаНачала"));
        assertEquals(List.of("Период", "Период.ДатаНачала"), paths);

        FormWriteGateway.applyAttributeOptions(attribute, FillChecking.SHOW_ERROR, paths);
        assertEquals(FillChecking.SHOW_ERROR, attribute.getFillChecking());
        assertEquals(2, attribute.getSettingsSavedData().size());
        assertEquals(List.of("Период"), attribute.getSettingsSavedData().get(0).getSegments());
        assertEquals(List.of("Период", "ДатаНачала"), attribute.getSettingsSavedData().get(1).getSegments());

        FormGateway.FormAttr read = FormGateway.attributeOf(attribute, FormGateway.DEFAULT_QUERY_LIMIT);
        assertEquals("ShowError", read.fillChecking);
        assertEquals(List.of("Период", "Период.ДатаНачала"), read.settingsSavedData);

        FormWriteGateway.applyAttributeOptions(attribute, null, null);
        assertEquals(FillChecking.SHOW_ERROR, attribute.getFillChecking());
        assertEquals(2, attribute.getSettingsSavedData().size());

        FormWriteGateway.applyAttributeOptions(attribute, FillChecking.DONT_CHECK, List.of());
        assertEquals(FillChecking.DONT_CHECK, attribute.getFillChecking());
        assertTrue(attribute.getSettingsSavedData().isEmpty());
        read = FormGateway.attributeOf(attribute, FormGateway.DEFAULT_QUERY_LIMIT);
        assertNull(read.fillChecking);
        assertNull(read.settingsSavedData);
    }

    @Test void aColumnTakesFillCheckingButNoSavedPaths() {
        FormAttributeColumn column = FormFactory.eINSTANCE.createFormAttributeColumn();
        column.setName("Сумма");
        FormWriteGateway.applyAttributeOptions(column, FillChecking.SHOW_ERROR, null);
        assertEquals(FillChecking.SHOW_ERROR, column.getFillChecking());
        FormAttribute table = FormFactory.eINSTANCE.createFormAttribute();
        table.setName("Строки");
        table.getColumns().add(column);
        assertEquals("ShowError", FormGateway.attributeOf(table, FormGateway.DEFAULT_QUERY_LIMIT).columns.get(0).fillChecking);
        var refused = assertThrows(IllegalArgumentException.class,
                () -> FormWriteGateway.settingsSavedPaths("Сумма", "Строки", List.of("Сумма")));
        assertTrue(refused.getMessage().contains("not to a column"), refused.getMessage());
        assertNull(FormWriteGateway.settingsSavedPaths("Сумма", "Строки", null));
    }

    @Test void savedPathsWarnUntilTheFormSavesItsDataInSettings() {
        Form form = FormFactory.eINSTANCE.createForm();
        assertEquals(AutoSaveFormDataInSettings.DONT_USE, form.getAutoSaveDataInSettings());
        assertEquals(SaveFormDataInSettings.DONT_USE, form.getSaveDataInSettings());
        String problem = FormWriteGateway.settingsSavingProblem(form);
        assertNotNull(problem);
        assertTrue(problem.contains("autoSaveDataInSettings=Use"), problem);

        FormSettings.apply(form, Map.of("autoSaveDataInSettings", "Use"), true);
        assertEquals(AutoSaveFormDataInSettings.USE, form.getAutoSaveDataInSettings());
        assertNull(FormWriteGateway.settingsSavingProblem(form));

        FormSettings.apply(form, Map.of("autoSaveDataInSettings", "DontUse", "saveDataInSettings", "UseList"), true);
        assertEquals(AutoSaveFormDataInSettings.DONT_USE, form.getAutoSaveDataInSettings());
        assertEquals(SaveFormDataInSettings.USE_LIST, form.getSaveDataInSettings());
        assertNull(FormWriteGateway.settingsSavingProblem(form));

        var reference = FormSettings.reference(form);
        for (String name : List.of("autoSaveDataInSettings", "saveDataInSettings")) {
            assertTrue(reference.stream().anyMatch(entry -> name.equals(entry.get("name"))
                    && "enum".equals(entry.get("type"))), name);
        }
        assertThrows(IllegalArgumentException.class,
                () -> FormSettings.apply(form, Map.of("saveDataInSettings", "Use"), true));
    }

    @Test void objectFieldsTakeFillChecking() {
        var catalogAttribute = MdClassFactory.eINSTANCE.createCatalogAttribute();
        MetadataFields.applyOptions(catalogAttribute, Map.of("fillChecking", "ShowError"));
        assertEquals(FillChecking.SHOW_ERROR, catalogAttribute.getFillChecking());
        assertEquals("ShowError", MetadataFields.readOptions(catalogAttribute).get("fillChecking"));
        assertTrue(MetadataFields.optionReference(catalogAttribute).stream()
                .anyMatch(entry -> "fillChecking".equals(entry.get("name"))
                        && List.of("DontCheck", "ShowError").equals(entry.get("values"))));

        var columnAttribute = MdClassFactory.eINSTANCE.createTabularSectionAttribute();
        MetadataFields.applyOptions(columnAttribute, Map.of("fillChecking", "ShowError"));
        assertEquals(FillChecking.SHOW_ERROR, columnAttribute.getFillChecking());

        var resource = MdClassFactory.eINSTANCE.createInformationRegisterResource();
        MetadataFields.applyOptions(resource, Map.of("fillChecking", "ShowError"));
        assertEquals(FillChecking.SHOW_ERROR, resource.getFillChecking());

        var dimension = MdClassFactory.eINSTANCE.createAccumulationRegisterDimension();
        MetadataFields.applyOptions(dimension, Map.of("fillChecking", "ShowError"));
        assertEquals(FillChecking.SHOW_ERROR, dimension.getFillChecking());
        MetadataFields.applyOptions(dimension, Map.of("fillChecking", "DontCheck"));
        assertEquals(FillChecking.DONT_CHECK, dimension.getFillChecking());

        assertThrows(IllegalArgumentException.class,
                () -> MetadataFields.applyOptions(catalogAttribute, Map.of("fillChecking", "Required")));
        assertEquals(FillChecking.SHOW_ERROR, catalogAttribute.getFillChecking());
    }
}
