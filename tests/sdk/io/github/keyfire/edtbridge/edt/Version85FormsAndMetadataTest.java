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
import org.junit.jupiter.api.Test;
import com._1c.g5.v8.dt.form.model.*;
import com._1c.g5.v8.dt.form.model.Table;
import com._1c.g5.v8.dt.form.service.datasourceinfo.IDataSourceInfoAssociationService;
import com._1c.g5.v8.dt.mcore.*;
import com._1c.g5.v8.dt.metadata.common.PictureBackgroundShowMode;
import com._1c.g5.v8.dt.metadata.mdclass.*;
import com.google.gson.JsonObject;
import io.github.keyfire.edtbridge.tools.AddFormAttributeTool;
import io.github.keyfire.edtbridge.tools.AddFormItemTool;
import io.github.keyfire.edtbridge.tools.ModifyFormAttributeTool;
import io.github.keyfire.edtbridge.tools.ModifyFormItemTool;

class Version85FormsAndMetadataTest {

    @Test
    void labelFieldAndMasterDetailTableSettingsApplyAndReadBack() {
        FormField field = FormFactory.eINSTANCE.createFormField();
        field.setName("DetailDescription");
        field.setType(ManagedFormFieldType.INPUT_FIELD);
        field.setExtInfo(FormFactory.eINSTANCE.createInputFieldExtInfo());

        FormItemEdits.applySettings(field, Map.of(
                "fieldType", "LabelField",
                "hyperlink", true,
                "autoMaxWidth", false,
                "format", "ЧДЦ=2"
        ), requested -> {
            field.setType(requested);
            field.setExtInfo(FormFactory.eINSTANCE.createLabelFieldExtInfo());
        });

        assertEquals(ManagedFormFieldType.LABEL_FIELD, field.getType());
        LabelFieldExtInfo labelInfo = assertInstanceOf(LabelFieldExtInfo.class, field.getExtInfo());
        assertTrue(labelInfo.isHyperlink());
        assertFalse(labelInfo.isAutoMaxWidth());
        assertEquals("ЧДЦ=2", labelInfo.getFormat().get("ru"));

        Map<String, Object> read = FormItemEdits.readSettings(field);
        assertEquals("LabelField", read.get("fieldType"));
        assertEquals(Boolean.TRUE, read.get("hyperlink"));
        assertEquals(Boolean.FALSE, read.get("autoMaxWidth"));
        assertEquals("ЧДЦ=2", read.get("format"));

        Table table = FormFactory.eINSTANCE.createTable();
        table.setName("Список");
        FormItemEdits.applySettings(table, Map.of(
                "initialRowActivation", "Activate",
                "cellHyperlinksRepresentation", "DontShow",
                "header", false,
                "showCommandBar", false
        ), type -> { });
        assertEquals(TableInitialRowActivation.ACTIVATE, table.getInitialRowActivation());
        assertEquals(CellHyperlinksRepresentation.DONT_SHOW, table.getCellHyperlinksRepresentation());
        assertFalse(table.isHeader());
        assertEquals(Boolean.FALSE, table.getShowCommandBar());

        FormItemEdits.applySettings(table, Map.of("showCommandBar", "Auto"), type -> { });
        assertNull(table.getShowCommandBar());
        assertEquals("Auto", FormItemEdits.readSettings(table).get("showCommandBar"));

        assertThrows(IllegalArgumentException.class, () -> FormItemEdits.validateSettings(field,
                Map.of("initialRowActivation", "Activate")));
        assertThrows(IllegalArgumentException.class, () -> FormItemEdits.validateSettings(field,
                Map.of("cellHyperlinksRepresentation", "ForAll")));
    }

    @Test
    void validatesElementCurrentDataPathsAndDynamicListUseAlways() {
        Form form = FormFactory.eINSTANCE.createForm();
        FormAttribute listAttr = FormFactory.eINSTANCE.createFormAttribute();
        listAttr.setName("Список");
        listAttr.setExtInfo(FormFactory.eINSTANCE.createDynamicListExtInfo());
        form.getAttributes().add(listAttr);

        Table table = FormFactory.eINSTANCE.createTable();
        table.setName("Список");
        DataPath tablePath = FormFactory.eINSTANCE.createDataPath();
        tablePath.getSegments().add("Список");
        table.setDataPath(tablePath);
        form.getItems().add(table);

        IDataSourceInfoAssociationService acceptsDescription = (IDataSourceInfoAssociationService) Proxy.newProxyInstance(
                getClass().getClassLoader(),
                new Class<?>[] { IDataSourceInfoAssociationService.class },
                (proxy, method, args) -> {
                    if ("isPathResolved".equals(method.getName()) && args[1] instanceof AbstractDataPath dp) {
                        List<String> segs = dp.getSegments();
                        return segs.size() == 4 && "Description".equals(segs.get(3));
                    }
                    return null;
                });

        assertNull(FormWriteGateway.validateItemDataPath(form, "field",
                "Items.Список.CurrentData.Description", acceptsDescription));
        assertNull(FormWriteGateway.validateItemDataPath(form, "field",
                "Элементы.Список.ТекущиеДанные.Description", acceptsDescription));

        String missingField = FormWriteGateway.validateItemDataPath(form, "field",
                "Items.Список.CurrentData.Missing", acceptsDescription);
        assertNotNull(missingField);
        assertTrue(missingField.contains("Missing"), missingField);

        String missingTable = FormWriteGateway.validateItemDataPath(form, "field",
                "Items.НетТаблицы.CurrentData.Description", acceptsDescription);
        assertNotNull(missingTable);
        assertTrue(missingTable.contains("НетТаблицы"), missingTable);

        String wrongKind = FormWriteGateway.validateItemDataPath(form, "table",
                "Items.Список.CurrentData.Description", acceptsDescription);
        assertNotNull(wrongKind);
        assertTrue(wrongKind.contains("kind=field"), wrongKind);

        FormWriteGateway.replaceUseAlways(listAttr, List.of("Список.Ref", "Список.Description"));
        FormGateway.FormAttr readAttr = FormGateway.attributeOf(listAttr, FormGateway.DEFAULT_QUERY_LIMIT);
        assertNotNull(readAttr.dynamicList);
        assertEquals(List.of("Список.Ref", "Список.Description"), readAttr.dynamicList.useAlways);

        FormWriteGateway.replaceUseAlways(listAttr, List.of());
        assertTrue(FormGateway.attributeOf(listAttr, FormGateway.DEFAULT_QUERY_LIMIT).dynamicList.useAlways.isEmpty());
    }

    @Test
    void version85ItemAndFormRootPropertiesValidateApplyAndReadBack() {
        FormGroup group = FormWriteGateway.groupPrototype(ManagedFormGroupType.USUAL_GROUP);
        group.setName("CardGroup");
        FormItemEdits.applySettings(group, Map.of(
                "showAsCard", true,
                "groupDirection", "AutoScreenTypeSensitive"
        ), type -> { });
        UsualGroupExtInfo groupInfo = (UsualGroupExtInfo) group.getExtInfo();
        assertTrue(groupInfo.isShowAsCard());
        assertEquals(FormChildrenGroup.AUTO_SCREEN_TYPE_SENSITIVE, groupInfo.getGroup());

        Button button = FormFactory.eINSTANCE.createButton();
        button.setName("CardButton");
        FormItemEdits.applySettings(button, Map.of("showAsCard", true), type -> { });
        assertTrue(button.isShowAsCard());

        FormField check = FormFactory.eINSTANCE.createFormField();
        check.setName("EnabledSwitch");
        check.setType(ManagedFormFieldType.CHECK_BOX_FIELD);
        check.setExtInfo(FormFactory.eINSTANCE.createCheckBoxFieldExtInfo());
        FormItemEdits.applySettings(check, Map.of(
                "checkBoxType", "Switcher",
                "tableAutoWidth", "ByDataAndTitle"
        ), type -> { });
        assertEquals(CheckBoxKind.SWITCHER, ((CheckBoxFieldExtInfo) check.getExtInfo()).getCheckBoxType());
        assertEquals(AutoWidthInTable.BY_DATA_AND_TITLE, check.getAutoWidthInTable());
        assertEquals("Switcher", FormItemEdits.readSettings(check).get("checkBoxType"));
        assertEquals("ByDataAndTitle", FormItemEdits.readSettings(check).get("tableAutoWidth"));

        Decoration pic = FormFactory.eINSTANCE.createDecoration();
        pic.setName("Icon");
        pic.setType(ManagedFormDecorationType.PICTURE);
        pic.setExtInfo(FormFactory.eINSTANCE.createPictureDecorationExtInfo());
        FormItemEdits.applySettings(pic, Map.of(
                "pictureColor", "#278BF9",
                "backgroundDisplay", "ShowAndIncreaseSize"
        ), type -> { });
        PictureDecorationExtInfo picInfo = (PictureDecorationExtInfo) pic.getExtInfo();
        assertEquals(PictureBackgroundShowMode.SHOW_AND_INCREASE_SIZE, picInfo.getBackgroundShowMode());
        assertEquals("#278BF9", FormItemEdits.readSettings(pic).get("pictureColor"));
        assertEquals("ShowAndIncreaseSize", FormItemEdits.readSettings(pic).get("backgroundDisplay"));

        FormItemEdits.applySettings(pic, Map.of("pictureColor", "Auto"), type -> { });
        assertInstanceOf(AutoColor.class, picInfo.getPictureColor());
        assertEquals("Auto", FormItemEdits.readSettings(pic).get("pictureColor"));

        FormItemEdits.applySettings(pic, Map.of("pictureColor", ""), type -> { });
        assertNull(picInfo.getPictureColor());

        FormField input = FormFactory.eINSTANCE.createFormField();
        input.setName("SearchBox");
        input.setType(ManagedFormFieldType.INPUT_FIELD);
        input.setExtInfo(FormFactory.eINSTANCE.createInputFieldExtInfo());
        CommonPicture commonPic = MdClassFactory.eINSTANCE.createCommonPicture();
        commonPic.setName("FilterIcon");
        PictureRef picRef = McoreFactory.eINSTANCE.createPictureRef();
        picRef.setPicture(commonPic);
        FormItemEdits.applySettings(input, Map.of("picture", picRef), type -> { });
        assertEquals("CommonPicture.FilterIcon", FormItemEdits.readSettings(input).get("picture"));

        Form form = FormFactory.eINSTANCE.createForm();
        CatalogForm mdForm = MdClassFactory.eINSTANCE.createCatalogForm();
        mdForm.setName("ListForm");
        form.setMdForm(mdForm);
        FormSettings.Pictures resolver = raw -> {
            PictureRef ref = McoreFactory.eINSTANCE.createPictureRef();
            ref.setPicture(commonPic);
            return ref;
        };
        Map<String, Object> rootPatch = Map.of(
                "showCommandBar", "Auto",
                "createButtonsGroupTitleRu", "Создать элемент",
                "createButtonsGroupPicture", "CommonPicture.FilterIcon",
                "useInInterfaceCompatibilityMode", "Version85",
                "interfaceType", "Version8_5"
        );
        FormSettings.apply(form, rootPatch, true, resolver);
        assertNull(form.getShowCommandBar());
        assertEquals("Создать элемент", form.getCreateButtonsGroupTitle().get("ru"));
        assertSame(commonPic, ((PictureRef) form.getCreateButtonsGroupPicture()).getPicture());
        assertEquals(FormPreferableInterface.VERSION85, mdForm.getUseInInterfaceCompatibilityMode());
        assertEquals(InterfaceType.VERSION8_5, form.getInterfaceType());

        FormSettings.apply(form, Map.of("showCommandBar", false, "useInInterfaceCompatibilityMode", "Version8_5"),
                true, resolver);
        assertEquals(Boolean.FALSE, form.getShowCommandBar());
        assertEquals(FormPreferableInterface.VERSION85, mdForm.getUseInInterfaceCompatibilityMode());

        List<Map<String, Object>> refEntries = FormSettings.reference(form);
        for (String expected : List.of("showCommandBar", "createButtonsGroupTitleRu",
                "createButtonsGroupPicture", "useInInterfaceCompatibilityMode", "interfaceType")) {
            assertTrue(refEntries.stream().anyMatch(e -> expected.equals(e.get("name"))), expected);
        }
    }

    @Test
    void configurationAndMetadataDefaultAndAuxiliaryFormsUpdateAndClear() {
        Configuration cfg = MdClassFactory.eINSTANCE.createConfiguration();
        assertTrue(MetadataObjectProperties.supports(cfg));
        List<Map<String, Object>> cfgRef = MetadataObjectProperties.reference(cfg);
        for (String expected : List.of("interfaceCompatibilityMode", "compatibilityMode", "briefInformationRu")) {
            assertTrue(cfgRef.stream().anyMatch(e -> expected.equals(e.get("name"))), expected);
        }

        var cfgChanges = MetadataObjectProperties.update(cfg, Map.of(
                "interfaceCompatibilityMode", "TaxiEnableVersion8_5",
                "compatibilityMode", "8.5.1",
                "briefInformationRu", "Учебная конфигурация"
        ), spec -> null, true);
        assertEquals("TaxiEnableVersion8_5", cfgChanges.get("interfaceCompatibilityMode").after());
        assertEquals(InterfaceCompatibilityMode.TAXI_ENABLE_VERSION8_5, cfg.getInterfaceCompatibilityMode());
        assertEquals(CompatibilityMode.VERSION8_51, cfg.getCompatibilityMode());
        assertEquals("Учебная конфигурация", cfg.getBriefInformation().get("ru"));

        MetadataObjectProperties.update(cfg, Map.of("briefInformationRu", ""), spec -> null, true);
        assertNull(cfg.getBriefInformation().get("ru"));

        Catalog catalog = MdClassFactory.eINSTANCE.createCatalog();
        catalog.setName("Products");
        CatalogForm listTaxi = MdClassFactory.eINSTANCE.createCatalogForm();
        listTaxi.setName("ListFormTaxi");
        CatalogForm list85 = MdClassFactory.eINSTANCE.createCatalogForm();
        list85.setName("ListForm85");
        catalog.getForms().addAll(List.of(listTaxi, list85));

        List<Map<String, Object>> catRef = MetadataObjectProperties.reference(catalog);
        assertTrue(catRef.stream().anyMatch(e -> "defaultListForm".equals(e.get("name"))
                && List.of("ListFormTaxi", "ListForm85").equals(e.get("values"))));
        assertTrue(catRef.stream().anyMatch(e -> "auxiliaryListForm".equals(e.get("name"))));

        var formChanges = MetadataObjectProperties.update(catalog, Map.of(
                "defaultListForm", "ListFormTaxi",
                "auxiliaryListForm", "Catalog.Products.Form.ListForm85"
        ), spec -> null, true);
        assertEquals("ListFormTaxi", formChanges.get("defaultListForm").after());
        assertEquals("ListForm85", formChanges.get("auxiliaryListForm").after());
        assertSame(listTaxi, catalog.getDefaultListForm());
        assertSame(list85, catalog.getAuxiliaryListForm());

        MetadataObjectProperties.update(catalog, Map.of("auxiliaryListForm", ""), spec -> null, true);
        assertNull(catalog.getAuxiliaryListForm());

        assertThrows(IllegalArgumentException.class, () -> MetadataObjectProperties.update(catalog,
                Map.of("defaultListForm", "MissingForm"), spec -> null, false));
    }

    @Test
    void toolSchemasExposeAllNewFormParameters() {
        for (JsonObject descriptor : List.of(
                new AddFormItemTool().descriptor(),
                new ModifyFormItemTool().descriptor())) {
            JsonObject props = descriptor.getAsJsonObject("inputSchema").getAsJsonObject("properties");
            assertTrue(props.getAsJsonObject("groupDirection").get("description").getAsString()
                    .contains("AutoScreenTypeSensitive"));
            assertTrue(props.getAsJsonObject("fieldType").getAsJsonArray("enum").toString().contains("LabelField"));
            for (String key : List.of("hyperlink", "checkBoxType", "tableAutoWidth", "initialRowActivation",
                    "cellHyperlinksRepresentation", "header", "showCommandBar", "showAsCard",
                    "pictureColor", "backgroundDisplay")) {
                assertNotNull(props.get(key), key);
            }
        }
        assertNotNull(new AddFormAttributeTool().descriptor()
                .getAsJsonObject("inputSchema").getAsJsonObject("properties").get("useAlways"));
        assertNotNull(new ModifyFormAttributeTool().descriptor()
                .getAsJsonObject("inputSchema").getAsJsonObject("properties").get("useAlways"));
    }
}
