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
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.function.BiFunction;
import org.junit.jupiter.api.Test;
import com._1c.g5.v8.dt.form.model.AbstractDataPath;
import com._1c.g5.v8.dt.form.model.ContextMenu;
import com._1c.g5.v8.dt.form.model.DataPath;
import com._1c.g5.v8.dt.form.model.ExtendedTooltip;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.FormItemContainer;
import com._1c.g5.v8.dt.form.model.ManagedFormFieldType;
import com._1c.g5.v8.dt.form.model.PropertyInfo;
import com._1c.g5.v8.dt.form.model.Table;
import com._1c.g5.v8.dt.form.service.datapath.IDataPathConverter;
import com._1c.g5.v8.dt.form.service.datasourceinfo.IDataSourceInfoAssociationService;
import com._1c.g5.v8.dt.form.service.item.FormNewItemDescriptor;
import com._1c.g5.v8.dt.form.service.item.IFormItemManagementService;
import com._1c.g5.v8.dt.form.service.item.IFormItemTypeManagementService;
import com._1c.g5.v8.dt.form.service.naming.IFormItemNamingService;
import com._1c.g5.v8.dt.metadata.mdclass.ScriptVariant;
import com._1c.g5.v8.dt.platform.version.Version;

/**
 * A field bound to a property EDT's path converter cannot take: {@code Период.ДатаНачала} of a
 * {@code СтандартныйПериод} attribute made {@code edt_add_form_item} fail with a bare
 * IllegalStateException, while the dry-run called the path fine.
 */
class FormFieldPathsTest {

    @Test
    void aPeriodPropertyIsBoundDirectlyByItsEnglishName() {
        Form form = FormFactory.eINSTANCE.createForm();

        FormFieldPaths.Route route = FormFieldPaths.route(form, form, path("Период.ДатаНачала"), sources(),
                converter(false));

        assertNull(route.problem);
        assertTrue(route.direct);
        assertEquals(List.of("Период", "StartDate"), route.path.getSegments());
    }

    @Test
    void aPathTheConverterTakesStaysWithEdtsService() {
        Form form = FormFactory.eINSTANCE.createForm();
        DataPath column = path("Таблица.Номенклатура");

        FormFieldPaths.Route route = FormFieldPaths.route(form, form, column, sources(), converter(true));

        assertNull(route.problem);
        assertFalse(route.direct);
        assertSame(column, route.path);
    }

    @Test
    void anUnknownPathIsRefusedWithAReason() {
        Form form = FormFactory.eINSTANCE.createForm();

        FormFieldPaths.Route route = FormFieldPaths.route(form, form, path("Период.НетТакого"), sources(),
                converter(false));

        assertNotNull(route.problem);
        assertTrue(route.problem.contains("cannot resolve") && route.problem.contains("Период.НетТакого"),
                route.problem);
    }

    @Test
    void aCollectionColumnOutsideItsTableIsRefused() {
        Form form = FormFactory.eINSTANCE.createForm();

        FormFieldPaths.Route route = FormFieldPaths.route(form, form, path("Таблица.Номенклатура"), sources(),
                converter(false));

        assertNotNull(route.problem);
        assertTrue(route.problem.contains("collection \"Таблица\""), route.problem);
        assertTrue(route.problem.contains("Items.<Table>.CurrentData.Номенклатура"), route.problem);
    }

    @Test
    void aValueTableColumnIsRefusedThoughEdtCallsTheTableNoTable() {
        Form form = FormFactory.eINSTANCE.createForm();

        FormFieldPaths.Route column = FormFieldPaths.route(form, form, path("Таблица2.Колонка1"), sources(),
                converter(false));
        FormFieldPaths.Route deeper = FormFieldPaths.route(form, form, path("Таблица2.Период.ДатаНачала"),
                sources(), converter(false));

        assertFalse(column.direct);
        assertTrue(column.problem.contains("collection \"Таблица2\""), column.problem);
        assertTrue(column.problem.contains("Items.<Table>.CurrentData.Колонка1"), column.problem);
        assertFalse(deeper.direct);
        assertTrue(deeper.problem.contains("collection \"Таблица2\""), deeper.problem);
        assertTrue(deeper.problem.contains("Items.<Table>.CurrentData.Период.ДатаНачала"), deeper.problem);
    }

    @Test
    void onlyTableAndDualTypePropertiesAreCollections() {
        for (PropertyInfo.PropertyInfoType type : PropertyInfo.PropertyInfoType.values()) {
            boolean expected = type.name().contains("TABLE_TYPE") || type.name().contains("DUAL_TYPE");
            assertEquals(expected, FormFieldPaths.isCollection(info(false, type, "Значение")), type.name());
        }
        assertTrue(FormFieldPaths.isCollection(info(true, "Значение")));
        assertFalse(FormFieldPaths.isCollection(null));
    }

    @Test
    void aPeriodPropertyInsideATableIsRefused() {
        Form form = FormFactory.eINSTANCE.createForm();
        Table table = FormFactory.eINSTANCE.createTable();
        table.setName("Таблица");
        form.getItems().add(table);

        FormFieldPaths.Route route = FormFieldPaths.route(form, table, path("Период.ДатаНачала"), sources(),
                converter(false));

        assertNotNull(route.problem);
        assertTrue(route.problem.contains("table \"Таблица\""), route.problem);
    }

    @Test
    void edtsServiceKeepsWhatTheRouteCannotJudge() {
        Form form = FormFactory.eINSTANCE.createForm();
        DataPath attribute = path("Период");
        DataPath property = path("Период.ДатаНачала");
        IDataPathConverter failing = proxy(IDataPathConverter.class, (method, args) -> {
            throw new IllegalStateException();
        });

        assertFalse(FormFieldPaths.route(form, form, attribute, sources(), converter(false)).direct);
        assertFalse(FormFieldPaths.route(form, form, property, null, converter(false)).direct);
        assertFalse(FormFieldPaths.route(form, form, property, sources(), null).direct);
        FormFieldPaths.Route unknown = FormFieldPaths.route(form, form, property, sources(), failing);
        assertFalse(unknown.direct);
        assertNull(unknown.problem);
    }

    @Test
    void aDirectlyBoundFieldGetsItsPathTypeAndEdtsName() {
        Form form = FormFactory.eINSTANCE.createForm();
        DataPath bound = path("Период.StartDate");
        List<String> typedWith = new ArrayList<>();

        FormField field = FormFieldPaths.addBoundDirectly(items(), types(typedWith),
                naming("ПериодДатаНачала"), sources(), form, bound, form,
                new FormNewItemDescriptor(null, Map.of(), false), new Version(8, 5, 1));

        assertSame(field, form.getItems().get(0));
        assertEquals(List.of("Период", "StartDate"), field.getDataPath().getSegments());
        assertEquals(List.of("Период.StartDate"), typedWith);
        assertEquals(ManagedFormFieldType.INPUT_FIELD, field.getType());
        assertEquals("ПериодДатаНачала", field.getName());
        assertEquals("ПериодДатаНачалаКонтекстноеМеню", field.getContextMenu().getName());
        assertEquals("ПериодДатаНачалаРасширеннаяПодсказка", field.getExtendedTooltip().getName());
    }

    @Test
    void aDirectlyBoundFieldKeepsTheCallersName() {
        Form form = FormFactory.eINSTANCE.createForm();
        IFormItemNamingService untouchable = proxy(IFormItemNamingService.class, (method, args) -> {
            throw new AssertionError("an explicit name must not be replaced: " + method);
        });

        FormField field = FormFieldPaths.addBoundDirectly(items(), types(new ArrayList<>()), untouchable,
                sources(), form, path("Период.EndDate"), form,
                new FormNewItemDescriptor("КонецПериода", Map.of(), false), new Version(8, 5, 1));

        assertEquals("КонецПериода", field.getName());
        assertEquals("КонецПериодаКонтекстноеМеню", field.getContextMenu().getName());
        assertEquals(List.of("Период", "EndDate"), field.getDataPath().getSegments());
    }

    /**
     * The form's data as EDT reports it: a СтандартныйПериод attribute is a common property and its
     * parts column properties; a value table is a dual type property with {@code isTable()} false.
     */
    private static IDataSourceInfoAssociationService sources() {
        PropertyInfo.PropertyInfoType common = PropertyInfo.PropertyInfoType.COMMON_PROPERTY;
        PropertyInfo.PropertyInfoType column = PropertyInfo.PropertyInfoType.COLUMN_PROPERTY;
        PropertyInfo.PropertyInfoType dual = PropertyInfo.PropertyInfoType.COMMON_DUAL_TYPE_PROPERTY;
        return proxy(IDataSourceInfoAssociationService.class, (method, args) -> {
            if (!"findPropertyInfo".equals(method) || !(args[1] instanceof AbstractDataPath requested)) {
                return null;
            }
            switch (String.join(".", requested.getSegments())) {
                case "Период":
                    return info(false, common, "Период");
                case "Период.ДатаНачала":
                case "Период.StartDate":
                    return info(false, column, "Период.StartDate");
                case "Таблица":
                    return info(false, dual, "Таблица");
                case "Таблица.Номенклатура":
                    return info(false, column, "Таблица.Номенклатура");
                case "Таблица2":
                    return info(false, dual, "Таблица2");
                case "Таблица2.Колонка1":
                    return info(false, column, "Таблица2.Колонка1");
                case "Таблица2.Период":
                    return info(false, column, "Таблица2.Период");
                case "Таблица2.Период.ДатаНачала":
                    return info(false, column, "Таблица2.Период.StartDate");
                default:
                    return null;
            }
        });
    }

    private static PropertyInfo info(boolean table, String english) {
        return info(table, null, english);
    }

    private static PropertyInfo info(boolean table, PropertyInfo.PropertyInfoType type, String english) {
        PropertyInfo info = new PropertyInfo() {
            @Override
            public AbstractDataPath getDataPath(ScriptVariant variant) {
                return path(english);
            }
        };
        info.setTable(table);
        if (type != null) {
            info.setType(type);
        }
        return info;
    }

    private static IDataPathConverter converter(boolean converts) {
        return proxy(IDataPathConverter.class, (method, args) -> {
            if ("canConvert".equals(method)) {
                return Boolean.valueOf(converts);
            }
            throw new IllegalStateException(method + " is not expected here");
        });
    }

    /** EDT's item service: an unbound field named the way EDT names it, with its own menu and tooltip. */
    private static IFormItemManagementService items() {
        return proxy(IFormItemManagementService.class, (method, args) -> {
            if (!"addField".equals(method) || args.length != 3) {
                throw new IllegalStateException(method + " is not expected here");
            }
            FormNewItemDescriptor descriptor = (FormNewItemDescriptor) args[2];
            String name = descriptor.getItemName() == null ? "Поле1" : descriptor.getItemName();
            FormField field = FormFactory.eINSTANCE.createFormField();
            field.setName(name);
            ContextMenu menu = FormFactory.eINSTANCE.createContextMenu();
            menu.setName(name + "КонтекстноеМеню");
            field.setContextMenu(menu);
            ExtendedTooltip tooltip = FormFactory.eINSTANCE.createExtendedTooltip();
            tooltip.setName(name + "РасширеннаяПодсказка");
            field.setExtendedTooltip(tooltip);
            ((FormItemContainer) args[0]).getItems().add(field);
            return field;
        });
    }

    private static IFormItemTypeManagementService types(List<String> typedWith) {
        return proxy(IFormItemTypeManagementService.class, (method, args) -> {
            if ("setActualType".equals(method) && args[0] instanceof FormField field) {
                typedWith.add(String.join(".", ((AbstractDataPath) args[1]).getSegments()));
                field.setType(ManagedFormFieldType.INPUT_FIELD);
                return null;
            }
            throw new IllegalStateException(method + " is not expected here");
        });
    }

    private static IFormItemNamingService naming(String name) {
        return proxy(IFormItemNamingService.class, (method, args) -> {
            if ("setUniqueName".equals(method) && args.length == 6 && args[1] instanceof FormField field) {
                field.setName(name);
                return null;
            }
            throw new IllegalStateException(method + " is not expected here");
        });
    }

    private static DataPath path(String text) {
        DataPath path = FormFactory.eINSTANCE.createDataPath();
        path.getSegments().addAll(List.of(text.split("\\.")));
        return path;
    }

    @SuppressWarnings("unchecked")
    private static <T> T proxy(Class<T> type, BiFunction<String, Object[], Object> answer) {
        return (T) Proxy.newProxyInstance(FormFieldPathsTest.class.getClassLoader(), new Class<?>[] { type },
                (self, method, args) -> answer.apply(method.getName(), args == null ? new Object[0] : args));
    }
}
