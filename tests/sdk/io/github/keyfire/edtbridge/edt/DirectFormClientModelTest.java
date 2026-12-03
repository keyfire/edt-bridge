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

import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormChildrenGroup;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormGroup;
import com._1c.g5.v8.dt.form.model.ManagedFormGroupType;
import com._1c.g5.v8.dt.form.model.PageGroupExtInfo;
import com._1c.g5.v8.dt.form.model.PagesGroupExtInfo;
import com._1c.g5.v8.dt.form.model.ShowTitle851;
import com._1c.g5.v8.dt.form.model.UsualGroupExtInfo;
import com._1c.g5.v8.dt.form.model.UsualGroupRepresentation;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import org.junit.jupiter.api.Test;

class DirectFormClientModelTest {

    private static JsonObject find(JsonElement el, String name) {
        if (el == null || !el.isJsonObject()) {
            return null;
        }
        JsonObject obj = el.getAsJsonObject();
        if (obj.has("name") && name.equals(obj.get("name").getAsString())) {
            return obj;
        }
        if (obj.has("children") && obj.get("children").isJsonArray()) {
            JsonArray arr = obj.getAsJsonArray("children");
            for (JsonElement child : arr) {
                JsonObject found = find(child, name);
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    @Test
    void respectsFalseBooleansForGroupTitlesVisibilityAndAutoScreenTypeSensitive() {
        Form form = FormFactory.eINSTANCE.createForm();

        // Technical wrapper group with a designer title, showTitle left at Ecore default (false)
        FormGroup outer = FormFactory.eINSTANCE.createFormGroup();
        outer.setName("MainRow");
        outer.setType(ManagedFormGroupType.USUAL_GROUP);
        outer.setVisible(true);
        outer.getTitle().put("ru", "Main row");
        UsualGroupExtInfo outerExt = FormFactory.eINSTANCE.createUsualGroupExtInfo();
        outerExt.setGroup(FormChildrenGroup.ALWAYS_HORIZONTAL);
        outer.setExtInfo(outerExt);

        // Hidden group (visible left at Ecore default false)
        FormGroup hiddenGroup = FormFactory.eINSTANCE.createFormGroup();
        hiddenGroup.setName("HiddenHelper");
        hiddenGroup.setType(ManagedFormGroupType.USUAL_GROUP);
        hiddenGroup.getTitle().put("ru", "Hidden helper");
        hiddenGroup.setExtInfo(FormFactory.eINSTANCE.createUsualGroupExtInfo());

        // Visible group with explicit showTitle = true and AutoScreenTypeSensitive
        FormGroup columns = FormFactory.eINSTANCE.createFormGroup();
        columns.setName("FormColumns");
        columns.setType(ManagedFormGroupType.USUAL_GROUP);
        columns.setVisible(true);
        columns.getTitle().put("ru", "Form columns");
        UsualGroupExtInfo colsExt = FormFactory.eINSTANCE.createUsualGroupExtInfo();
        colsExt.setGroup(FormChildrenGroup.AUTO_SCREEN_TYPE_SENSITIVE);
        colsExt.setShowTitle(false);
        columns.setExtInfo(colsExt);

        // Card group with showTitle851 = SHOW
        FormGroup card = FormFactory.eINSTANCE.createFormGroup();
        card.setName("DetailsCard");
        card.setType(ManagedFormGroupType.USUAL_GROUP);
        card.setVisible(true);
        card.getTitle().put("ru", "Details");
        UsualGroupExtInfo cardExt = FormFactory.eINSTANCE.createUsualGroupExtInfo();
        cardExt.setRepresentation(UsualGroupRepresentation.NORMAL_SEPARATION);
        cardExt.setShowTitle851(ShowTitle851.SHOW);
        card.setExtInfo(cardExt);
        columns.getItems().add(card);

        // Pages group with one visible page and one hidden page
        FormGroup pages = FormFactory.eINSTANCE.createFormGroup();
        pages.setName("FormPages");
        pages.setType(ManagedFormGroupType.PAGES);
        pages.setVisible(true);
        pages.setExtInfo(FormFactory.eINSTANCE.createPagesGroupExtInfo());

        FormGroup visiblePage = FormFactory.eINSTANCE.createFormGroup();
        visiblePage.setName("PageGeneral");
        visiblePage.setType(ManagedFormGroupType.PAGE);
        visiblePage.setVisible(true);
        visiblePage.getTitle().put("ru", "General");
        PageGroupExtInfo visExt = FormFactory.eINSTANCE.createPageGroupExtInfo();
        visExt.setGroup(FormChildrenGroup.VERTICAL);
        visiblePage.setExtInfo(visExt);
        visiblePage.getItems().add(columns);

        FormGroup hiddenPage = FormFactory.eINSTANCE.createFormGroup();
        hiddenPage.setName("PageSecret");
        hiddenPage.setType(ManagedFormGroupType.PAGE);
        hiddenPage.setVisible(false);
        hiddenPage.getTitle().put("ru", "Secret");
        hiddenPage.setExtInfo(FormFactory.eINSTANCE.createPageGroupExtInfo());

        pages.getItems().add(visiblePage);
        pages.getItems().add(hiddenPage);

        outer.getItems().add(pages);
        outer.getItems().add(hiddenGroup);
        form.getItems().add(outer);

        DirectFormClientModel.Built built = DirectFormClientModel.build(null, form, null, true);
        assertFalse(built.truncated);

        JsonObject outerNode = find(built.lay, "MainRow");
        assertNotNull(outerNode);
        assertFalse(outerNode.has("showTitle"), "Unticked showTitle must stay false");
        assertNull(find(outerNode, "MainRow#title"));
        assertTrue(outerNode.get("horStretchable").getAsBoolean(), "Wrapper around Pages should stretch horizontally");

        JsonObject hiddenNode = find(built.lay, "HiddenHelper");
        assertNotNull(hiddenNode);
        assertFalse(hiddenNode.get("visible").getAsBoolean(), "Hidden group must preserve visible=false");

        JsonObject colsNode = find(built.lay, "FormColumns");
        assertNotNull(colsNode);
        assertEquals("HorizontalIfPossible", colsNode.get("childrenGrouping").getAsString());
        assertFalse(colsNode.has("showTitle"));

        JsonObject cardNode = find(built.lay, "DetailsCard");
        assertNotNull(cardNode);
        assertTrue(cardNode.get("showTitle").getAsBoolean());
        assertTrue(cardNode.get("showAsCard").getAsBoolean());

        JsonObject hiddenPageNode = find(built.lay, "PageSecret");
        assertNotNull(hiddenPageNode);
        assertFalse(hiddenPageNode.get("visible").getAsBoolean(), "Hidden page must preserve visible=false");
    }
}
