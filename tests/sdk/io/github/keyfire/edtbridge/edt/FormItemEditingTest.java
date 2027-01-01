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
import java.math.BigDecimal;
import java.util.*;
import java.util.function.Consumer;
import org.junit.jupiter.api.Test;
import com._1c.g5.v8.dt.form.model.*;
import com._1c.g5.v8.dt.form.service.item.IFormItemMovementService;

class FormItemEditingTest {
    @Test void placementUsesFinalIndexAndPreservesTheMovedObject() {
        assertDoesNotThrow(() -> {
            Form form=FormFactory.eINSTANCE.createForm();
            FormGroup left=group("Left"), right=group("Right"), nested=group("Nested");
            nested.setId(77); nested.getTitle().put("ru","Nested title");
            FormField child=FormFactory.eINSTANCE.createFormField(); child.setName("Child"); child.setId(88);
            EventHandler handler=FormFactory.eINSTANCE.createEventHandler(); handler.setName("OnChange");
            child.getHandlers().add(handler); nested.getItems().add(child);
            left.getItems().add(nested); form.getItems().add(left); form.getItems().add(right);
            FormItemEdits.Position plan=position(form,nested,"Right",0,null,null);
            assertSame(left,nested.eContainer());
            plan.apply(movement());
            assertSame(nested,right.getItems().get(0)); assertEquals(77,nested.getId());
            assertSame(child,nested.getItems().get(0)); assertEquals(88,child.getId());
            assertSame(handler,child.getHandlers().get(0)); assertEquals("Nested title",nested.getTitle().get("ru"));
        });
    }
    @Test void placementRejectsCyclesConflictsAndOutOfRangeWithoutChangingTree() {
        assertDoesNotThrow(() -> {
            Form form=FormFactory.eINSTANCE.createForm(); FormGroup outer=group("Outer"), inner=group("Inner");
            outer.getItems().add(inner); form.getItems().add(outer);
            assertThrows(IllegalArgumentException.class,()->position(form,outer,"Inner",null,null,null));
            assertThrows(IllegalArgumentException.class,()->position(form,inner,"",3,null,null));
            assertThrows(IllegalArgumentException.class,()->position(form,inner,"",0,"Outer",null));
            assertThrows(IllegalArgumentException.class,()->position(form,inner,"",null,"Missing",null));
            assertSame(outer,inner.eContainer()); assertSame(form,outer.eContainer());
        });
    }
    @Test void sameParentAfterAnchorUsesListWithoutTheMovedItem() {
        assertDoesNotThrow(() -> {
            Form form=FormFactory.eINSTANCE.createForm(); FormGroup a=group("A"),b=group("B"),c=group("C");
            form.getItems().addAll(List.of(a,b,c));
            FormItemEdits.Position plan=position(form,a,null,null,null,"B");
            assertEquals(List.of(a,b,c),form.getItems());
            plan.apply(movement());
            assertEquals(List.of(b,a,c),form.getItems());
        });
    }
    @Test void groupOptionsUseTypedEnumsAndInvalidOptionsDoNotPartiallyApply() {
        assertDoesNotThrow(() -> {
            FormGroup group=group("Row");
            settings(group,Map.of("groupDirection","AlwaysHorizontal","representation","WeakSeparation",
                    "showTitle",true,"united",true,"verticalStretch",false));
            UsualGroupExtInfo info=(UsualGroupExtInfo)group.getExtInfo();
            assertEquals(FormChildrenGroup.ALWAYS_HORIZONTAL,info.getGroup());
            assertEquals(true, FormItemEdits.readSettings(group).get("showTitle")); assertEquals("true", info.getShowTitle851().toString()); assertTrue(info.isUnited()); assertEquals(false,group.getVerticalStretch());
            assertThrows(IllegalArgumentException.class,()->settings(group,Map.of("groupDirection","Vertical","representation","Unknown")));
            assertEquals(FormChildrenGroup.ALWAYS_HORIZONTAL,info.getGroup());
            assertThrows(IllegalArgumentException.class,()->settings(group,Map.of("maxHeight",10)));
        });
    }
    @Test void fieldOptionsPreserveTypedChoiceValuesAndReplaceTheList() {
        assertDoesNotThrow(() -> {
            FormField field=FormFactory.eINSTANCE.createFormField(); field.setType(ManagedFormFieldType.INPUT_FIELD);
            field.setExtInfo(FormFactory.eINSTANCE.createInputFieldExtInfo());
            settings(field,Map.of("maxHeight",5,"titleLocation","Left","choiceList",List.of(
                    Map.of("value","one","titleRu","First"),Map.of("value",new BigDecimal("2.5")),Map.of("value",true))));
            InputFieldExtInfo info=(InputFieldExtInfo)field.getExtInfo();
            assertEquals(5,info.getMaxHeight()); assertEquals(FormElementTitleLocation.LEFT,field.getTitleLocation());
            assertEquals("First",info.getChoiceList().get(0).getPresentation().get("ru"));
            assertInstanceOf(com._1c.g5.v8.dt.mcore.StringValue.class,info.getChoiceList().get(0).getValue());
            assertInstanceOf(com._1c.g5.v8.dt.mcore.NumberValue.class,info.getChoiceList().get(1).getValue());
            assertInstanceOf(com._1c.g5.v8.dt.mcore.BooleanValue.class,info.getChoiceList().get(2).getValue());
            assertThrows(IllegalArgumentException.class,()->settings(field,Map.of("maxHeight",-1,"choiceList",List.of())));
            assertEquals(3,info.getChoiceList().size());
            settings(field,Map.of("choiceList",List.of())); assertTrue(info.getChoiceList().isEmpty());
        });
    }
    @Test void changingFieldTypeValidatesTheFutureChoiceListBeforeCallingEdt() {
        FormField field=FormFactory.eINSTANCE.createFormField(); field.setType(ManagedFormFieldType.INPUT_FIELD);
        field.setExtInfo(FormFactory.eINSTANCE.createInputFieldExtInfo());
        assertThrows(IllegalArgumentException.class,()->FormItemEdits.applySettings(field,
                Map.of("fieldType","CheckBoxField","choiceList",List.of(Map.of("value",true))),
                type->{throw new AssertionError("invalid options reached EDT");}));
        assertEquals(ManagedFormFieldType.INPUT_FIELD,field.getType());
        FormItemEdits.applySettings(field,Map.of("fieldType","RadioButtonField","choiceList",
                List.of(Map.of("value","first"),Map.of("value","second"))),type->{
            field.setType(type); field.setExtInfo(FormFactory.eINSTANCE.createRadioButtonsFieldExtInfo());
        });
        assertEquals(ManagedFormFieldType.RADIO_BUTTON_FIELD,field.getType());
        assertEquals(2,((RadioButtonsFieldExtInfo)field.getExtInfo()).getChoiceList().size());
        assertEquals(List.of(Map.of("value","first"),Map.of("value","second")),FormItemEdits.readSettings(field).get("choiceList"));
    }
    @Test void duplicateItemNamesAreRefusedInsteadOfGuessing() {
        Form form=FormFactory.eINSTANCE.createForm(); FormGroup first=group("Same"),second=group("same");
        form.getItems().addAll(List.of(first,second));
        assertThrows(IllegalArgumentException.class,()->FormItemEdits.findUnique(form.getItems(),"Same"));
        assertThrows(IllegalArgumentException.class,()->position(form,null,"Same",null,null,null));
    }
    @Test void currentTitleUsesOnePersistedRepresentation() {
        FormGroup group=group("Title");
        settings(group,Map.of("showTitle",true));
        UsualGroupExtInfo info=(UsualGroupExtInfo)group.getExtInfo();
        int persistedRepresentations=(info.isShowTitle()?1:0)+("true".equals(info.getShowTitle851().toString())?1:0);
        assertEquals(1,persistedRepresentations,"the legacy and 8.5.1 features both serialize as showTitle");
        assertEquals("true",info.getShowTitle851().toString());
    }
    @Test void titleRepresentationMatchesOldAndCurrentRuntimeWithoutDuplicates() {
        FormGroup group=group("Title"); UsualGroupExtInfo info=(UsualGroupExtInfo)group.getExtInfo();
        FormItemEdits.applySettings(group,Map.of("showTitle",true),type->{},false);
        assertTrue(info.isShowTitle()); assertEquals("false",info.getShowTitle851().toString());
        FormItemEdits.applySettings(group,Map.of("showTitle",true),type->{},true);
        assertFalse(info.isShowTitle()); assertEquals("true",info.getShowTitle851().toString());
        FormItemEdits.applySettings(group,Map.of("showTitle",false),type->{},true);
        assertFalse(info.isShowTitle()); assertEquals("false",info.getShowTitle851().toString());
    }
    @Test void pageAndUsualGroupAcceptLayoutAndScrolling() {
        FormGroup page = FormWriteGateway.groupPrototype(ManagedFormGroupType.PAGE);
        PageGroupExtInfo pageInfo = (PageGroupExtInfo) page.getExtInfo();
        Map<String, Object> layout = Map.of("groupDirection", "HorizontalIfPossible", "scrollOnCompress", true);
        FormItemEdits.applySettings(page, layout, type -> {}, false);
        assertTrue(pageInfo.isScrollOnCompress());
        FormItemEdits.applySettings(page, layout, type -> {}, true);
        assertFalse(pageInfo.isScrollOnCompress());
        assertEquals(Boolean.TRUE, pageInfo.getScrollOnCompress851());
        layout.forEach((key, value) -> assertEquals(value, FormItemEdits.readSettings(page).get(key), key));
        FormGroup usual = group("Usual");
        settings(usual, layout);
        layout.forEach((key, value) -> assertEquals(value, FormItemEdits.readSettings(usual).get(key), key));
    }

    @Test void inputFormatsPreserveOtherLanguagesAndCanBeCleared() {
        FormField field = FormFactory.eINSTANCE.createFormField();
        field.setType(ManagedFormFieldType.INPUT_FIELD);
        InputFieldExtInfo info = FormFactory.eINSTANCE.createInputFieldExtInfo();
        field.setExtInfo(info);
        info.getFormat().put("en", "NFD=2");
        Map<String, Object> values = Map.of("format", "ЧДЦ=2", "editFormat", "ЧДЦ=3", "autoMaxWidth", false,
                "horizontalStretch", true);
        settings(field, values);
        values.forEach((key, value) -> assertEquals(value, FormItemEdits.readSettings(field).get(key), key));
        assertEquals("NFD=2", info.getFormat().get("en"));
        settings(field, Map.of("format", ""));
        assertNull(info.getFormat().get("ru"));
        assertEquals("NFD=2", info.getFormat().get("en"));
    }

    @Test void generatedListReferenceIsHiddenAndAlwaysAvailableWithoutDuplicates() {
        Form form = FormFactory.eINSTANCE.createForm();
        FormAttribute attribute = FormFactory.eINSTANCE.createFormAttribute();
        attribute.setName("Список");
        attribute.setMain(true);
        attribute.setExtInfo(FormFactory.eINSTANCE.createDynamicListExtInfo());
        form.getAttributes().add(attribute);
        Table table = FormFactory.eINSTANCE.createTable();
        DataPath tablePath = FormFactory.eINSTANCE.createDataPath();
        tablePath.getSegments().add(attribute.getName());
        table.setDataPath(tablePath);
        form.getItems().add(table);

        FormWriteGateway.ensureListReference(form, (parent, path) -> {
            assertSame(table, parent);
            assertEquals(List.of("Список", "Ref"), path.getSegments());
            FormField column = FormFactory.eINSTANCE.createFormField();
            column.setDataPath(path);
            parent.getItems().add(column);
            return column;
        });
        FormWriteGateway.ensureListReference(form, (parent, path) -> {
            throw new AssertionError("the reference column already exists");
        });
        assertEquals(1, table.getItems().size());
        Visible visibility = (Visible) table.getItems().get(0);
        assertFalse(visibility.isVisible());
        assertNotNull(visibility.getUserVisible());
        assertFalse(visibility.getUserVisible().isCommon());
        assertEquals(1, attribute.getNotDefaultUseAlwaysAttributes().size());
        assertEquals(List.of("Список", "Ref"),
                attribute.getNotDefaultUseAlwaysAttributes().get(0).getSegments());
    }

    @Test void anInputFieldBecomesMultiLineAndWrapsItsText() {
        FormField field=FormFactory.eINSTANCE.createFormField(); field.setName("Comment");
        field.setType(ManagedFormFieldType.INPUT_FIELD); field.setExtInfo(FormFactory.eINSTANCE.createInputFieldExtInfo());
        FormItemEdits.applySettings(field,Map.of("multiLine",true,"wrap",true,"height",3),type->{},false);
        InputFieldExtInfo info=(InputFieldExtInfo)field.getExtInfo();
        assertEquals(Boolean.TRUE,info.getMultiLine()); assertTrue(info.isWrap()); assertEquals(3,info.getHeight());
        Map<String,Object> read=FormItemEdits.readSettings(field);
        assertEquals(Boolean.TRUE,read.get("multiLine")); assertEquals(Boolean.TRUE,read.get("wrap"));
        FormField check=FormFactory.eINSTANCE.createFormField(); check.setName("Flag");
        check.setType(ManagedFormFieldType.CHECK_BOX_FIELD); check.setExtInfo(FormFactory.eINSTANCE.createCheckBoxFieldExtInfo());
        var error=assertThrows(IllegalArgumentException.class,
                ()->FormItemEdits.applySettings(check,Map.of("multiLine",true),type->{},false));
        assertTrue(error.getMessage().contains("requires an input field"),error.getMessage());
    }
    @Test void aPictureDecorationTakesALookedUpPictureAndLosesItForAnEmptyName() {
        Decoration decoration=FormFactory.eINSTANCE.createDecoration(); decoration.setName("Logo");
        decoration.setType(ManagedFormDecorationType.PICTURE);
        decoration.setExtInfo(FormFactory.eINSTANCE.createPictureDecorationExtInfo());
        com._1c.g5.v8.dt.metadata.mdclass.CommonPicture logo=com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory.eINSTANCE.createCommonPicture();
        logo.setName("Logo");
        com._1c.g5.v8.dt.mcore.PictureRef reference=com._1c.g5.v8.dt.mcore.McoreFactory.eINSTANCE.createPictureRef();
        reference.setPicture(logo);
        FormItemEdits.applySettings(decoration,Map.of("picture",reference),type->{},false);
        PictureDecorationExtInfo info=(PictureDecorationExtInfo)decoration.getExtInfo();
        assertSame(reference,info.getPicture());
        assertEquals("CommonPicture.Logo",FormItemEdits.readSettings(decoration).get("picture"));
        assertTrue(FormItemEdits.describeSettings(decoration).stream().anyMatch(s->"picture".equals(s.get("name"))));
        FormItemEdits.applySettings(decoration,Map.of("picture",""),type->{},false);
        assertNull(info.getPicture()); assertNull(FormItemEdits.readSettings(decoration).get("picture"));
        assertThrows(IllegalStateException.class,
                ()->FormItemEdits.validateSettings(decoration,Map.of("picture","StdPicture.Post")));
        Decoration label=FormFactory.eINSTANCE.createDecoration(); label.setName("Note");
        label.setType(ManagedFormDecorationType.LABEL); label.setExtInfo(FormFactory.eINSTANCE.createLabelDecorationExtInfo());
        var error=assertThrows(IllegalArgumentException.class,()->FormItemEdits.validateSettings(label,Map.of("picture","")));
        assertTrue(error.getMessage().contains("requires a picture decoration"),error.getMessage());
    }

    @Test void aColumnGroupTakesItsOwnLayoutAndTitle() {
        FormGroup group=FormFactory.eINSTANCE.createFormGroup(); group.setName("Columns");
        group.setType(ManagedFormGroupType.COLUMN_GROUP); group.setExtInfo(FormFactory.eINSTANCE.createColumnGroupExtInfo());
        ColumnGroupExtInfo info=(ColumnGroupExtInfo)group.getExtInfo();
        FormItemEdits.applySettings(group,Map.of("groupDirection","Horizontal","showTitle",true),type->{},false);
        assertEquals(ColumnGrouping.HORIZONTAL,info.getGroup()); assertTrue(info.isShowTitle());
        FormItemEdits.applySettings(group,Map.of("groupDirection","InCell"),type->{},false);
        assertEquals(ColumnGrouping.IN_CELL,info.getGroup());
        FormItemEdits.applySettings(group,Map.of("showTitle",true),type->{},true);
        assertEquals("true",info.getShowTitle851().toString()); assertFalse(info.isShowTitle());
        var usualOnly=assertThrows(IllegalArgumentException.class,
                ()->FormItemEdits.applySettings(group,Map.of("groupDirection","AlwaysHorizontal"),type->{},false));
        assertTrue(usualOnly.getMessage().contains("InCell"),usualOnly.getMessage());
        var united=assertThrows(IllegalArgumentException.class,
                ()->FormItemEdits.applySettings(group,Map.of("united",true),type->{},false));
        assertTrue(united.getMessage().contains("requires a usual group"),united.getMessage());
        assertTrue(FormItemEdits.describeSettings(group).stream().anyMatch(s->"groupDirection".equals(s.get("name"))));
    }
    @Test void aGroupWithoutExtInfoIsRefusedWithBothKindsNamed() {
        FormGroup group=FormFactory.eINSTANCE.createFormGroup(); group.setName("Popup");
        group.setType(ManagedFormGroupType.POPUP);
        var error=assertThrows(IllegalArgumentException.class,
                ()->FormItemEdits.applySettings(group,Map.of("groupDirection","Horizontal"),type->{},false));
        assertTrue(error.getMessage().contains("a usual group, a page or a column group"),error.getMessage());
    }

    @Test void renameOwnChildrenAvoidsExistingNameCollisions() {
        FormField field = FormFactory.eINSTANCE.createFormField();
        field.setName("NewField");
        ExtendedTooltip tooltip = FormFactory.eINSTANCE.createExtendedTooltip();
        tooltip.setName("OldFieldExtendedTooltip");
        field.setExtendedTooltip(tooltip);
        ContextMenu menu = FormFactory.eINSTANCE.createContextMenu();
        menu.setName("OldFieldContextMenu");
        field.setContextMenu(menu);

        Set<String> taken = new HashSet<>(Set.of("newfield", "newfieldextendedtooltip"));
        List<String> renamed = new ArrayList<>();
        FormWriteGateway.renameOwnChildren(field, "OldField", "NewField", taken, renamed);

        assertEquals("NewFieldExtendedTooltip1", tooltip.getName());
        assertEquals("NewFieldContextMenu", menu.getName());
        assertEquals(Set.of("NewFieldExtendedTooltip1", "NewFieldContextMenu"), new HashSet<>(renamed));
        assertTrue(taken.contains("newfieldextendedtooltip1"));
    }
    private static FormGroup group(String name) {
        FormGroup group=FormFactory.eINSTANCE.createFormGroup(); group.setName(name);
        group.setType(ManagedFormGroupType.USUAL_GROUP); group.setExtInfo(FormFactory.eINSTANCE.createUsualGroupExtInfo()); return group;
    }
    private static FormItemEdits.Position position(Form f,FormItem item,String parent,Integer index,String before,String after) {
        return FormItemEdits.position(f,item,parent,index,before,after);
    }
    private static void settings(FormItem item,Map<String,Object> values) {
        FormItemEdits.applySettings(item,values,type->{throw new AssertionError("unexpected type change");});
    }
    private static IFormItemMovementService movement() {
        return new IFormItemMovementService() {
            public boolean moveToEnd(FormItem item,FormItemContainer parent){return move(item,parent,parent.getItems().size());}
            public boolean move(FormItem item,FormItemContainer parent,int index){
                if(item.eContainer()==parent) parent.getItems().move(index,item); else parent.getItems().add(index,item); return true;
            }
        };
    }
}
