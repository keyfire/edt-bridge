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

import java.util.ArrayList;
import java.util.List;

import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.util.EcoreUtil;

import com._1c.g5.v8.dt.form.model.AbstractDataPath;
import com._1c.g5.v8.dt.form.model.DataPath;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.FormItemContainer;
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
 * How a new form field takes its data path.
 *
 * <p>EDT's {@link IFormItemManagementService#addField} hands every path to
 * {@link IDataPathConverter}, which rewrites a collection column placed outside its table into
 * that table's current-row path. EDT's data source info reports the properties of a value that is
 * not a collection as column properties too - {@code StartDate} of a {@code СтандартныйПериод}
 * attribute is one - and for those the converter finds no table and stops with a bare
 * {@code IllegalStateException}. Such a path needs no rewrite: the platform binds the field to it
 * as it is ({@code Период1.StartDate} in a БСП report form). So the field is created unbound and
 * bound afterwards, the type and the name still coming from EDT's own services. A collection column
 * with no table to show it stops the converter the same way; that path is refused with a reason.
 */
final class FormFieldPaths {

    private FormFieldPaths() {
    }

    /** The way a field gets its path, or the reason it cannot get it. */
    static final class Route {
        /** The path to bind the field to. */
        final AbstractDataPath path;
        /** true: create the field unbound and bind it afterwards, past EDT's converter. */
        final boolean direct;
        /** Why the field cannot be bound to the path; null when it can. */
        final String problem;

        private Route(AbstractDataPath path, boolean direct, String problem) {
            this.path = path;
            this.direct = direct;
            this.problem = problem;
        }
    }

    /**
     * Decide how a field placed in {@code parent} binds to {@code path}. EDT's converter is asked
     * first: a path it can take goes through {@code addField} as before. A path it cannot take is
     * checked against the data source: an unknown path, a path inside a table and the row data of a
     * collection with no table to show it are refused with a reason, a property of a value that is not
     * a collection is bound directly by its canonical (English) name, the way EDT writes
     * {@code Объект.Description}.
     */
    static Route route(Form form, FormItemContainer parent, AbstractDataPath path,
            IDataSourceInfoAssociationService sources, IDataPathConverter converter) {
        Route service = new Route(path, false, null);
        if (sources == null || converter == null || path == null || path.getSegments().size() < 2) {
            return service;
        }
        try {
            if (converter.canConvert(path, parent, form)) {
                return service;
            }
        } catch (RuntimeException unknown) {
            return service;  // let EDT's own service give its answer
        }
        String text = String.join(".", path.getSegments());
        PropertyInfo info = sources.findPropertyInfo(form, path);
        if (info == null) {
            return new Route(path, false, "EDT cannot resolve dataPath \"" + text + "\" on this form");
        }
        Table table = enclosingTable(parent);
        if (table != null) {
            return new Route(path, false, "\"" + text + "\" is not a column of the data of table \""
                    + table.getName() + "\": a field inside a table binds only to that table's columns");
        }
        List<String> segments = path.getSegments();
        for (int end = 1; end < segments.size(); end++) {
            List<String> head = segments.subList(0, end);
            if (isCollection(sources.findPropertyInfo(form, pathOf(head)))) {
                String collection = String.join(".", head);
                return new Route(path, false, "\"" + text + "\" is row data of collection \"" + collection
                        + "\": put the field inside a table bound to " + collection
                        + ", or bind it to Items.<Table>.CurrentData."
                        + String.join(".", segments.subList(end, segments.size())) + " of that table");
            }
        }
        AbstractDataPath canonical = info.getDataPath(ScriptVariant.ENGLISH);
        return new Route(canonical == null || canonical.getSegments().isEmpty() ? path : EcoreUtil.copy(canonical),
                true, null);
    }

    /**
     * A value with rows: a value table, tree or list, a tabular section, a dynamic list. EDT reports
     * them as table or dual type properties - a value table attribute is a dual one with
     * {@code isTable()} false - while a {@code СтандартныйПериод} attribute is a common property.
     */
    static boolean isCollection(PropertyInfo info) {
        if (info == null) {
            return false;
        }
        if (info.isTable()) {
            return true;
        }
        PropertyInfo.PropertyInfoType type = info.getType();
        return type == PropertyInfo.PropertyInfoType.COMMON_TABLE_TYPE_PROPERTY
                || type == PropertyInfo.PropertyInfoType.COMMON_DUAL_TYPE_PROPERTY
                || type == PropertyInfo.PropertyInfoType.COLUMN_TABLE_TYPE_PROPERTY
                || type == PropertyInfo.PropertyInfoType.COLUMN_DUAL_TYPE_PROPERTY;
    }

    /**
     * Add a field to {@code parent} and bind it to a path EDT's converter cannot take: an unbound
     * field from EDT's service first, then the path, the field kind EDT picks for the path's type, and,
     * when the caller named nothing, the name EDT derives from the path - {@code ПериодДатаНачала} for
     * {@code Период.StartDate}, renaming the field's own context menu and extended tooltip with it.
     */
    static FormField addBoundDirectly(IFormItemManagementService items, IFormItemTypeManagementService types,
            IFormItemNamingService naming, IDataSourceInfoAssociationService sources, FormItemContainer parent,
            AbstractDataPath path, Form form, FormNewItemDescriptor descriptor, Version version) {
        FormField field = items.addField(parent, form, descriptor);
        if (field == null) {
            return null;
        }
        field.setDataPath(path);
        types.setActualType(field, field.getDataPath(), parent, form, version);
        String requested = descriptor.getItemName();
        if ((requested == null || requested.isBlank()) && naming != null) {
            String unbound = field.getName();
            naming.setUniqueName(field.getDataPath(), field, parent, form, sources, null);
            String bound = field.getName();
            if (unbound != null && !unbound.isBlank() && bound != null && !bound.equals(unbound)) {
                FormWriteGateway.renameOwnChildren(field, unbound, bound, new ArrayList<>());
            }
        }
        return field;
    }

    /** The table {@code container} is, or sits in; null outside any table. */
    static Table enclosingTable(FormItemContainer container) {
        for (EObject owner = container; owner != null; owner = owner.eContainer()) {
            if (owner instanceof Table) {
                return (Table) owner;
            }
            if (owner instanceof Form) {
                return null;
            }
        }
        return null;
    }

    private static DataPath pathOf(List<String> segments) {
        DataPath path = FormFactory.eINSTANCE.createDataPath();
        path.getSegments().addAll(new ArrayList<>(segments));
        return path;
    }
}
