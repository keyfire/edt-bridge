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
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Function;

import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EReference;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.eclipse.emf.ecore.InternalEObject;
import org.eclipse.emf.ecore.util.EcoreUtil;
import org.eclipse.xtext.naming.QualifiedName;
import org.eclipse.xtext.resource.IEObjectDescription;

import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.mcore.CommandGroup;
import com._1c.g5.v8.dt.mcore.Field;
import com._1c.g5.v8.dt.mcore.McorePackage;
import com._1c.g5.v8.dt.mcore.StandardCommandGroup;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.metadata.common.ApplicationUsePurpose;
import com._1c.g5.v8.dt.metadata.common.ChoiceParameter;
import com._1c.g5.v8.dt.metadata.common.ChoiceParameterLink;
import com._1c.g5.v8.dt.metadata.mdclass.BasicCommand;
import com._1c.g5.v8.dt.metadata.mdclass.BasicDbObject;
import com._1c.g5.v8.dt.metadata.mdclass.BasicForm;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.Constant;
import com._1c.g5.v8.dt.metadata.mdclass.EventSubscription;
import com._1c.g5.v8.dt.metadata.mdclass.ExchangePlan;
import com._1c.g5.v8.dt.metadata.mdclass.FunctionalOption;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassPackage;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.v8.dt.metadata.mdclass.XDTOPackage;
import com._1c.g5.v8.dt.platform.IEObjectProvider;
import com._1c.g5.v8.dt.platform.version.Version;

import io.github.keyfire.edtbridge.core.AllowedValues;
import io.github.keyfire.edtbridge.edt.MetadataSettingsGateway.Change;

/** The supported metadata object properties and their values in the live EDT model. */
final class MetadataObjectProperties {
    private static final String TYPE = "type";
    private static final String SOURCE = "source";
    private static final String DATA_LOCK_FIELDS = "dataLockFields";
    private static final String GROUP = "group";
    static final List<String> STANDARD_COMMAND_GROUPS = List.of(
            "NavigationPanelImportant",
            "NavigationPanelOrdinary",
            "NavigationPanelSeeAlso",
            "FormNavigationPanelImportant",
            "FormNavigationPanelGoTo",
            "FormNavigationPanelSeeAlso",
            "ActionsPanelCreate",
            "ActionsPanelReports",
            "ActionsPanelTools",
            "FormCommandBarImportant",
            "FormCommandBarCreateBasedOn");
    private static final MetadataProperties SCALARS = new MetadataProperties(
            "synonymRu", "comment",
            "version",
            "rootURL", "includeInCommandInterface",
            "methodName", "predefined", "use", "description",
            "event", "handler",
            "privilegedGetMode",
            "namespace",
            "useStandardCommands", "includeHelpInContents", "explanationRu", "useInInterfaceCompatibilityMode",
            "fillChecking",
            "codeType", "codeLength", "descriptionLength", "orderLength",
            "numberType", "numberLength", "posting",
            "dataLockControlMode", "createOnInput",
            "interfaceCompatibilityMode", "compatibilityMode", "briefInformationRu",
            "objectPresentationRu", "extendedObjectPresentationRu", "listPresentationRu",
            "extendedListPresentationRu", "recordPresentationRu", "extendedRecordPresentationRu",
            "extendedPresentationRu");

    private record FormSlot(EReference feature, List<BasicForm> candidates) { }

    private MetadataObjectProperties() {}

    static boolean supports(EObject object) {
        return object != null
                && (!SCALARS.available(object.eClass()).isEmpty()
                        || !formSlots(object).isEmpty()
                        || object instanceof BasicCommand);
    }

    static List<String> supportedNames(EObject object) {
        if (object == null) return List.of();
        return allSupportedNames(object, formSlots(object));
    }

    static List<Map<String, Object>> reference(EObject object) {
        return reference(null, object);
    }

    static List<Map<String, Object>> reference(IBmTransaction tx, EObject object) {
        var properties = new ArrayList<>(SCALARS.reference(object));
        if (object instanceof Constant constant) {
            var entry = new LinkedHashMap<String, Object>();
            entry.put("name", TYPE);
            entry.put("type", "type");
            entry.put("note", "Value type in the grammar of edt_add_attribute.");
            entry.put("current", GatewaySupport.renderType(constant.getType()));
            properties.add(entry);
            properties.addAll(ChoiceProperties.reference(constant, ChoiceProperties.context(tx, constant, constant)));
        }
        if (object instanceof EventSubscription subscription) {
            var entry = new LinkedHashMap<String, Object>();
            entry.put("name", SOURCE);
            entry.put("type", "type");
            entry.put("note", "Source object types as a comma-separated string or array of strings (e.g. CatalogObject.Products, DocumentObject.Order, InformationRegisterRecordSet.Prices). Empty string or array clears it.");
            entry.put("current", GatewaySupport.renderType(subscription.getSource()));
            properties.add(entry);
        }
        if (object instanceof FunctionalOption option) {
            var loc = new LinkedHashMap<String, Object>();
            loc.put("name", MetadataObjectContent.LOCATION);
            loc.put("type", "string");
            loc.put("note", "FQN of a Constant, attribute or register resource storing the option value; empty string clears it.");
            if (option.getLocation() != null) loc.put("current", MetadataObjectContent.fqnOf(option.getLocation()));
            properties.add(loc);

            var content = new LinkedHashMap<String, Object>();
            content.put("name", MetadataObjectContent.CONTENT);
            content.put("type", "array");
            content.put("items", "string");
            content.put("note", "Metadata object or member FQNs. Replaces the whole list; empty array clears it. Use addContent/removeContent for incremental edits.");
            content.put("current", MetadataObjectContent.renderFunctionalOptionContent(option.getContent()));
            properties.add(content);
        }
        if (object instanceof BasicForm form) {
            var purposes = new LinkedHashMap<String, Object>();
            purposes.put("name", MetadataObjectContent.USE_PURPOSES);
            purposes.put("type", "array");
            purposes.put("items", "enum");
            purposes.put("values", ApplicationUsePurpose.VALUES.stream().map(ApplicationUsePurpose::getLiteral).toList());
            purposes.put("current", MetadataObjectContent.renderUsePurposes(form));
            properties.add(purposes);
        }
        if (object instanceof ExchangePlan plan) {
            var content = new LinkedHashMap<String, Object>();
            content.put("name", MetadataObjectContent.CONTENT);
            content.put("type", "array");
            content.put("items", "{object, autoRecord?} or string FQN");
            content.put("note", "Exchange plan content (autoRecord: Allow or Deny, default Deny). Replaces the whole list; empty array clears it. Use addContent/removeContent for incremental edits.");
            content.put("current", MetadataObjectContent.renderExchangePlanContent(plan));
            properties.add(content);
        }
        if (object instanceof BasicDbObject databaseObject) {
            var entry = new LinkedHashMap<String, Object>();
            entry.put("name", DATA_LOCK_FIELDS);
            entry.put("type", "array");
            entry.put("items", "string");
            entry.put("note", "Field names in this object. Replaces the whole list. An empty array clears it.");
            entry.put("values", databaseObject.getFields().stream().filter(field -> !field.eIsProxy())
                    .map(Field::getName).filter(Objects::nonNull).toList());
            entry.put("current", lockNames(databaseObject.getDataLockFields()));
            properties.add(entry);
        }
        if (object instanceof BasicCommand command) {
            var entry = new LinkedHashMap<String, Object>();
            entry.put("name", GROUP);
            entry.put("type", "string");
            entry.put("note", "Standard command group (e.g. ActionsPanelTools, NavigationPanelOrdinary) or CommandGroup.<Name>.");
            entry.put("values", availableCommandGroupNames(tx));
            String currentGroup = renderCommandGroup(command.getGroup());
            if (currentGroup != null) {
                entry.put("current", currentGroup);
            }
            properties.add(entry);
        }
        for (var slotEntry : formSlots(object).entrySet()) {
            String slotName = slotEntry.getKey();
            FormSlot slot = slotEntry.getValue();
            var entry = new LinkedHashMap<String, Object>();
            entry.put("name", slotName);
            entry.put("type", "string");
            entry.put("note", "Name or FQN of an existing form of this object; an empty string clears it.");
            entry.put("values", slot.candidates().stream()
                    .map(BasicForm::getName).filter(Objects::nonNull).toList());
            Object current = object.eGet(slot.feature());
            if (current instanceof BasicForm form && form.getName() != null) {
                entry.put("current", form.getName());
            }
            properties.add(entry);
        }
        return properties;
    }

    static Map<String, Object> current(EObject object) {
        var result = new LinkedHashMap<>(SCALARS.current(object));
        result.remove("synonymRu");
        result.remove("comment");
        if (object instanceof FunctionalOption option && option.getLocation() != null) {
            result.put(MetadataObjectContent.LOCATION, MetadataObjectContent.fqnOf(option.getLocation()));
        }
        if (object instanceof BasicForm form && !form.getUsePurposes().isEmpty()) {
            result.put(MetadataObjectContent.USE_PURPOSES, MetadataObjectContent.renderUsePurposes(form));
        }
        if (object instanceof BasicCommand command) {
            String group = renderCommandGroup(command.getGroup());
            if (group != null) result.put(GROUP, group);
        }
        for (var slotEntry : formSlots(object).entrySet()) {
            Object current = object.eGet(slotEntry.getValue().feature());
            if (current instanceof BasicForm form && form.getName() != null) {
                result.put(slotEntry.getKey(), form.getName());
            }
        }
        return result;
    }

    static Map<String, Change> update(EObject object, Map<String, Object> properties,
            Function<String, TypeDescription> resolveType, boolean apply) {
        return update(null, object, properties, resolveType, Version.LATEST, null, apply);
    }

    static Map<String, Change> update(IBmTransaction tx, EObject object, Map<String, Object> properties,
            Function<String, TypeDescription> resolveType, boolean apply) {
        return update(tx, object, properties, resolveType, Version.LATEST, null, apply);
    }

    static Map<String, Change> update(IBmTransaction tx, EObject object, Map<String, Object> properties,
            Function<String, TypeDescription> resolveType, Version version, boolean apply) {
        return update(tx, object, properties, resolveType, version, null, apply);
    }

    static Map<String, Change> update(IBmTransaction tx, EObject object, Map<String, Object> properties,
            Function<String, TypeDescription> resolveType, Version version,
            IEObjectProvider commandGroupProvider, boolean apply) {
        var scalars = new LinkedHashMap<>(properties);
        boolean hasType = scalars.containsKey(TYPE);
        Object requestedType = scalars.remove(TYPE);
        boolean hasSource = scalars.containsKey(SOURCE);
        Object requestedSource = scalars.remove(SOURCE);
        boolean hasLocks = scalars.containsKey(DATA_LOCK_FIELDS);
        Object requestedLocks = scalars.remove(DATA_LOCK_FIELDS);
        boolean hasGroup = scalars.containsKey(GROUP);
        Object requestedGroup = scalars.remove(GROUP);
        boolean hasChoiceParams = scalars.containsKey(ChoiceProperties.CHOICE_PARAMETERS);
        Object requestedChoiceParams = scalars.remove(ChoiceProperties.CHOICE_PARAMETERS);
        boolean hasChoiceLinks = scalars.containsKey(ChoiceProperties.CHOICE_PARAMETER_LINKS);
        Object requestedChoiceLinks = scalars.remove(ChoiceProperties.CHOICE_PARAMETER_LINKS);
        boolean hasLocation = scalars.containsKey(MetadataObjectContent.LOCATION);
        Object requestedLocation = scalars.remove(MetadataObjectContent.LOCATION);
        boolean hasContent = scalars.containsKey(MetadataObjectContent.CONTENT);
        Object requestedContent = scalars.remove(MetadataObjectContent.CONTENT);
        boolean hasAddContent = scalars.containsKey(MetadataObjectContent.ADD_CONTENT);
        Object requestedAddContent = scalars.remove(MetadataObjectContent.ADD_CONTENT);
        boolean hasRemoveContent = scalars.containsKey(MetadataObjectContent.REMOVE_CONTENT);
        Object requestedRemoveContent = scalars.remove(MetadataObjectContent.REMOVE_CONTENT);
        boolean hasUsePurposes = scalars.containsKey(MetadataObjectContent.USE_PURPOSES);
        Object requestedUsePurposes = scalars.remove(MetadataObjectContent.USE_PURPOSES);

        Map<String, FormSlot> slots = formSlots(object);
        Map<String, BasicForm> formUpdates = new LinkedHashMap<>();
        for (String slotName : List.copyOf(scalars.keySet())) {
            FormSlot slot = slots.get(slotName);
            if (slot == null) continue;
            Object raw = scalars.remove(slotName);
            formUpdates.put(slotName, resolveFormSlot(object, slotName, slot, raw));
        }

        if (scalars.get("useInInterfaceCompatibilityMode") instanceof String mode
                && "Version8_5".equalsIgnoreCase(mode.trim())) {
            scalars.put("useInInterfaceCompatibilityMode", "Version85");
        }

        Map<EStructuralFeature, Object> scalarValues;
        try {
            scalarValues = SCALARS.validate(object.eClass(), scalars, "object property");
        } catch (IllegalArgumentException invalid) {
            for (String key : scalars.keySet()) {
                if (!SCALARS.available(object.eClass()).contains(key)) {
                    throw new IllegalArgumentException(AllowedValues.unsupportedName(
                            "object property", key, allSupportedNames(object, slots)));
                }
            }
            throw invalid;
        }

        Constant constant = object instanceof Constant value ? value : null;
        TypeDescription newType = null;
        if (hasType) {
            if (constant == null) throw new IllegalArgumentException("type is only supported on Constant");
            if (!(requestedType instanceof String spec) || spec.isBlank()) {
                throw new IllegalArgumentException("type must be a value type string, as in edt_add_attribute");
            }
            newType = resolveType.apply(spec);
            if (newType == null) throw new IllegalArgumentException("invalid constant type: " + spec);
        }

        ChoiceProperties.Context choiceCtx = (hasChoiceParams || hasChoiceLinks)
                ? ChoiceProperties.context(tx, object, object) : null;
        List<ChoiceParameter> newChoiceParams = null;
        if (hasChoiceParams) {
            if (!ChoiceProperties.supportsParameters(object.eClass())) {
                throw new IllegalArgumentException(ChoiceProperties.CHOICE_PARAMETERS + " is unavailable for " + object.eClass().getName());
            }
            newChoiceParams = ChoiceProperties.parseParameters(requestedChoiceParams, choiceCtx);
        }
        List<ChoiceParameterLink> newChoiceLinks = null;
        if (hasChoiceLinks) {
            if (!ChoiceProperties.supportsLinks(object.eClass())) {
                throw new IllegalArgumentException(ChoiceProperties.CHOICE_PARAMETER_LINKS + " is unavailable for " + object.eClass().getName());
            }
            newChoiceLinks = ChoiceProperties.parseLinks(requestedChoiceLinks, choiceCtx);
        }

        EventSubscription subscription = object instanceof EventSubscription value ? value : null;
        TypeDescription newSource = null;
        boolean clearSource = false;
        if (hasSource) {
            if (subscription == null) {
                throw new IllegalArgumentException("source is only supported on EventSubscription");
            }
            String spec = parseSourceSpec(requestedSource);
            if (spec.isEmpty()) {
                clearSource = true;
            } else {
                newSource = resolveType.apply(spec);
                if (newSource == null) {
                    throw new IllegalArgumentException("invalid EventSubscription source type: " + spec);
                }
            }
        }

        FunctionalOption option = object instanceof FunctionalOption value ? value : null;
        MdObject newLocation = null;
        if (hasLocation) {
            if (option == null) {
                throw new IllegalArgumentException("location is only supported on FunctionalOption");
            }
            newLocation = MetadataObjectContent.parseLocation(tx, requestedLocation);
        }

        ExchangePlan exchangePlan = object instanceof ExchangePlan value ? value : null;
        List<MdObject> newOptionContent = null;
        List<MetadataObjectContent.ExchangeEntry> newExchangeContent = null;
        if (hasContent || hasAddContent || hasRemoveContent) {
            if (option != null) {
                newOptionContent = MetadataObjectContent.computeFunctionalOptionContent(tx, option,
                        hasContent, requestedContent, hasAddContent, requestedAddContent,
                        hasRemoveContent, requestedRemoveContent);
            } else if (exchangePlan != null) {
                newExchangeContent = MetadataObjectContent.computeExchangePlanContent(tx, exchangePlan,
                        hasContent, requestedContent, hasAddContent, requestedAddContent,
                        hasRemoveContent, requestedRemoveContent);
            } else {
                String bad = hasContent ? MetadataObjectContent.CONTENT
                        : hasAddContent ? MetadataObjectContent.ADD_CONTENT : MetadataObjectContent.REMOVE_CONTENT;
                throw new IllegalArgumentException(bad + " is only supported on FunctionalOption and ExchangePlan");
            }
        }

        BasicForm basicForm = object instanceof BasicForm value ? value : null;
        List<ApplicationUsePurpose> newUsePurposes = null;
        if (hasUsePurposes) {
            if (basicForm == null) {
                throw new IllegalArgumentException("usePurposes is only supported on forms (e.g. CommonForm)");
            }
            newUsePurposes = MetadataObjectContent.parseUsePurposes(requestedUsePurposes);
        }

        BasicDbObject databaseObject = object instanceof BasicDbObject value ? value : null;
        List<Field> newLocks = null;
        if (hasLocks) {
            if (databaseObject == null) {
                throw new IllegalArgumentException("dataLockFields is unavailable for " + object.eClass().getName());
            }
            newLocks = lockFields(databaseObject, requestedLocks);
        }

        BasicCommand basicCommand = object instanceof BasicCommand value ? value : null;
        CommandGroup newGroup = null;
        if (hasGroup) {
            if (basicCommand == null) {
                throw new IllegalArgumentException("group is only supported on commands (e.g. CommonCommand)");
            }
            newGroup = resolveCommandGroup(tx, requestedGroup, version, commandGroupProvider);
        }

        var changes = new LinkedHashMap<String, Change>();
        var scalarNames = scalars.keySet().iterator();
        for (var entry : scalarValues.entrySet()) {
            EStructuralFeature feature = entry.getKey();
            String name = scalarNames.next();
            Object before = MetadataProperties.current(object, feature);
            Object after = feature.isMany() && "".equals(entry.getValue()) ? null
                    : MetadataProperties.display(entry.getValue());
            if (!Objects.equals(before, after)) {
                changes.put(name, new Change(before, after));
                if (apply) MetadataProperties.apply(object, feature, entry.getValue());
            }
        }
        if (apply && object instanceof XDTOPackage xdto && changes.containsKey("namespace")
                && xdto.getPackage() != null) {
            xdto.getPackage().setNsUri(xdto.getNamespace());
        }
        if (newType != null && !EcoreUtil.equals(constant.getType(), newType)) {
            changes.put(TYPE, new Change(GatewaySupport.renderType(constant.getType()),
                    GatewaySupport.renderType(newType)));
            if (apply) constant.setType(newType);
        }
        if (newChoiceParams != null) {
            var before = ChoiceProperties.renderParameters(object);
            var after = ChoiceProperties.renderParametersList(newChoiceParams);
            if (!Objects.equals(before, after)) {
                changes.put(ChoiceProperties.CHOICE_PARAMETERS, new Change(before, after));
                if (apply) ChoiceProperties.applyParameters(object, newChoiceParams);
            }
        }
        if (newChoiceLinks != null) {
            var before = ChoiceProperties.renderLinks(object);
            var after = ChoiceProperties.renderLinksList(newChoiceLinks);
            if (!Objects.equals(before, after)) {
                changes.put(ChoiceProperties.CHOICE_PARAMETER_LINKS, new Change(before, after));
                if (apply) ChoiceProperties.applyLinks(object, newChoiceLinks);
            }
        }
        if (hasSource) {
            String before = GatewaySupport.renderType(subscription.getSource());
            String after = clearSource ? null : GatewaySupport.renderType(newSource);
            boolean differs = clearSource ? (subscription.getSource() != null && !subscription.getSource().getTypes().isEmpty())
                    : !EcoreUtil.equals(subscription.getSource(), newSource);
            if (differs || !Objects.equals(before, after)) {
                changes.put(SOURCE, new Change(before, after));
                if (apply) subscription.setSource(clearSource ? null : newSource);
            }
        }
        if (hasLocation) {
            String before = MetadataObjectContent.fqnOf(option.getLocation());
            String after = MetadataObjectContent.fqnOf(newLocation);
            if (!MetadataObjectContent.sameMd(option.getLocation(), newLocation)) {
                changes.put(MetadataObjectContent.LOCATION, new Change(before, after));
                if (apply) option.setLocation(newLocation);
            }
        }
        if (newOptionContent != null) {
            var before = MetadataObjectContent.renderFunctionalOptionContent(option.getContent());
            var after = MetadataObjectContent.renderFunctionalOptionContent(newOptionContent);
            if (!Objects.equals(before, after)) {
                changes.put(MetadataObjectContent.CONTENT, new Change(before, after));
                if (apply) {
                    option.getContent().clear();
                    option.getContent().addAll(newOptionContent);
                }
            }
        }
        if (newExchangeContent != null) {
            var before = MetadataObjectContent.renderExchangePlanContent(exchangePlan);
            var after = MetadataObjectContent.renderExchangeEntries(newExchangeContent);
            if (!Objects.equals(before, after)) {
                changes.put(MetadataObjectContent.CONTENT, new Change(before, after));
                if (apply) MetadataObjectContent.applyExchangePlanContent(exchangePlan, newExchangeContent);
            }
        }
        if (newUsePurposes != null) {
            var before = MetadataObjectContent.renderUsePurposes(basicForm);
            var after = MetadataObjectContent.renderUsePurposesList(newUsePurposes);
            if (!Objects.equals(before, after)) {
                changes.put(MetadataObjectContent.USE_PURPOSES, new Change(before, after));
                if (apply) {
                    basicForm.getUsePurposes().clear();
                    basicForm.getUsePurposes().addAll(newUsePurposes);
                }
            }
        }
        if (newLocks != null && !databaseObject.getDataLockFields().equals(newLocks)) {
            changes.put(DATA_LOCK_FIELDS, new Change(lockNames(databaseObject.getDataLockFields()), lockNames(newLocks)));
            if (apply) {
                databaseObject.getDataLockFields().clear();
                databaseObject.getDataLockFields().addAll(newLocks);
            }
        }
        if (hasGroup) {
            String before = renderCommandGroup(basicCommand.getGroup());
            String after = renderCommandGroup(newGroup);
            if (!sameCommandGroup(basicCommand.getGroup(), newGroup, before, after)) {
                changes.put(GROUP, new Change(before, after));
                if (apply) {
                    basicCommand.setGroup(newGroup);
                }
            }
        }
        for (var entry : formUpdates.entrySet()) {
            String slotName = entry.getKey();
            FormSlot slot = slots.get(slotName);
            BasicForm target = entry.getValue();
            Object currentValue = object.eGet(slot.feature());
            BasicForm currentForm = currentValue instanceof BasicForm form ? form : null;
            String before = currentForm == null ? null : currentForm.getName();
            String after = target == null ? null : target.getName();
            if (!Objects.equals(before, after)) {
                changes.put(slotName, new Change(before, after));
                if (apply) {
                    if (target == null) object.eUnset(slot.feature());
                    else object.eSet(slot.feature(), target);
                }
            }
        }
        return changes;
    }

    private static String parseSourceSpec(Object raw) {
        if (raw instanceof String text) {
            return text.trim();
        }
        if (raw instanceof List<?> items) {
            List<String> parts = new ArrayList<>(items.size());
            for (Object item : items) {
                if (!(item instanceof String s) || s.isBlank()) {
                    throw new IllegalArgumentException("source array must contain nonempty type strings");
                }
                parts.add(s.trim());
            }
            return String.join(", ", parts);
        }
        throw new IllegalArgumentException("source must be a type string or an array of type strings");
    }

    private static List<String> allSupportedNames(EObject object, Map<String, FormSlot> slots) {
        var names = new ArrayList<>(SCALARS.available(object.eClass()));
        if (object instanceof Constant) {
            names.add(TYPE);
            names.add(ChoiceProperties.CHOICE_PARAMETERS);
            names.add(ChoiceProperties.CHOICE_PARAMETER_LINKS);
        }
        if (object instanceof EventSubscription) names.add(SOURCE);
        if (object instanceof FunctionalOption) {
            names.add(MetadataObjectContent.LOCATION);
            names.add(MetadataObjectContent.CONTENT);
            names.add(MetadataObjectContent.ADD_CONTENT);
            names.add(MetadataObjectContent.REMOVE_CONTENT);
        }
        if (object instanceof BasicForm) names.add(MetadataObjectContent.USE_PURPOSES);
        if (object instanceof ExchangePlan) {
            names.add(MetadataObjectContent.CONTENT);
            names.add(MetadataObjectContent.ADD_CONTENT);
            names.add(MetadataObjectContent.REMOVE_CONTENT);
        }
        if (object instanceof BasicDbObject) names.add(DATA_LOCK_FIELDS);
        if (object instanceof BasicCommand) names.add(GROUP);
        names.addAll(slots.keySet());
        return names;
    }

    static CommandGroup resolveCommandGroup(IBmTransaction tx, Object raw, Version version,
            IEObjectProvider explicitProvider) {
        if (!(raw instanceof String text) || text.isBlank()) {
            throw new IllegalArgumentException(
                    "group must be a non-empty standard command group (e.g. ActionsPanelTools) or CommandGroup.<Name>");
        }
        String trimmed = text.trim();
        boolean isExtension = isExtensionTransaction(tx);
        String customName = stripPrefixIgnoreCase(trimmed, "CommandGroup.");
        if (customName == null) {
            customName = stripPrefixIgnoreCase(trimmed, "ГруппаКоманд.");
        }
        if (customName != null) {
            if (customName.isBlank()) {
                throw new IllegalArgumentException("group must specify a command group name after CommandGroup.");
            }
            String fqn = "CommandGroup." + customName.trim();
            EObject found = tx == null ? null : tx.getTopObjectByFqn(fqn);
            if (found instanceof CommandGroup custom) {
                return custom;
            }
            String adoptHint = isExtension
                    ? "; in an extension, adopt the base command group first with edt_adopt_object(fqn=\"" + fqn + "\")"
                    : "";
            throw new IllegalArgumentException("command group not found: " + fqn + adoptHint);
        }

        boolean explicitStandard = false;
        String key = stripPrefixIgnoreCase(trimmed, "StandardCommandGroup.");
        if (key != null) {
            explicitStandard = true;
        } else {
            key = stripPrefixIgnoreCase(trimmed, "СтандартнаяГруппаКоманд.");
            if (key != null) {
                explicitStandard = true;
            } else {
                key = trimmed;
            }
        }
        if (key.isBlank()) {
            throw new IllegalArgumentException("group must specify a standard command group name");
        }

        Version effectiveVersion = version == null ? Version.LATEST : version;
        IEObjectProvider provider = explicitProvider != null
                ? explicitProvider
                : IEObjectProvider.Registry.INSTANCE.get(McorePackage.Literals.COMMAND_GROUP, effectiveVersion);
        if (provider != null) {
            CommandGroup standard = standardCommandGroup(key, provider);
            if (standard != null) {
                return standard;
            }
        }
        if (!explicitStandard && tx != null) {
            EObject found = tx.getTopObjectByFqn("CommandGroup." + key);
            if (found instanceof CommandGroup custom) {
                return custom;
            }
        }
        if (provider == null && isKnownStandardCommandGroup(key)) {
            throw new IllegalStateException("EDT gives no standard command groups for version " + effectiveVersion);
        }
        String adoptHint = isExtension
                ? " (in an extension, adopt a base CommandGroup first with edt_adopt_object)"
                : "";
        throw new IllegalArgumentException("command group not found: " + trimmed
                + "; use a standard command group (" + String.join(", ", STANDARD_COMMAND_GROUPS)
                + ") or CommandGroup.<Name>" + adoptHint);
    }

    static String renderCommandGroup(CommandGroup group) {
        if (group == null) return null;
        if (group.eIsProxy()) {
            URI uri = ((InternalEObject) group).eProxyURI();
            String raw = uri == null ? null : (uri.fragment() != null ? uri.fragment() : uri.lastSegment());
            if (raw != null) {
                while (raw.startsWith("/")) {
                    raw = raw.substring(1);
                }
                if (group instanceof StandardCommandGroup) {
                    int dot = raw.lastIndexOf('.');
                    return dot >= 0 ? raw.substring(dot + 1) : raw;
                }
                return raw;
            }
        }
        if (group instanceof StandardCommandGroup standard) {
            return standard.getName();
        }
        if (group instanceof com._1c.g5.v8.dt.metadata.mdclass.CommandGroup custom) {
            return custom.getName() == null ? null : "CommandGroup." + custom.getName();
        }
        return null;
    }

    private static boolean sameCommandGroup(CommandGroup current, CommandGroup target, String before, String after) {
        if (current == target) return true;
        if (current == null || target == null) return false;
        if (before != null && after != null) return before.equals(after);
        return EcoreUtil.equals(current, target);
    }

    private static CommandGroup standardCommandGroup(String key, IEObjectProvider provider) {
        IEObjectDescription matched = null;
        for (IEObjectDescription description : provider.getEObjectDescriptions(any -> true)) {
            QualifiedName qualified = description == null ? null : description.getName();
            if (qualified == null || qualified.isEmpty()) continue;
            String last = qualified.getLastSegment();
            if (last != null && last.equalsIgnoreCase(key)) {
                matched = description;
                if ("intnl".equalsIgnoreCase(description.getUserData("script"))) {
                    break;
                }
            }
        }
        if (matched == null) return null;
        if (!"intnl".equalsIgnoreCase(matched.getUserData("script")) && matched.getEObjectURI() != null) {
            URI targetUri = matched.getEObjectURI();
            for (IEObjectDescription description : provider.getEObjectDescriptions(any -> true)) {
                if (description != null
                        && "intnl".equalsIgnoreCase(description.getUserData("script"))
                        && targetUri.equals(description.getEObjectURI())) {
                    matched = description;
                    break;
                }
            }
        }
        EObject proxy = provider.createProxy(matched.getName().toString());
        return proxy instanceof CommandGroup group ? group : null;
    }

    private static List<String> availableCommandGroupNames(IBmTransaction tx) {
        List<String> values = new ArrayList<>(STANDARD_COMMAND_GROUPS);
        if (tx != null && tx.getTopObjectByFqn("Configuration") instanceof Configuration configuration) {
            for (com._1c.g5.v8.dt.metadata.mdclass.CommandGroup group : configuration.getCommandGroups()) {
                if (group != null && !group.eIsProxy() && group.getName() != null && !group.getName().isBlank()) {
                    values.add("CommandGroup." + group.getName());
                }
            }
        }
        return values;
    }

    private static boolean isExtensionTransaction(IBmTransaction tx) {
        if (tx == null) return false;
        EObject cfgObj = tx.getTopObjectByFqn("Configuration");
        return cfgObj instanceof Configuration cfg
                && (RoleRightsGateway.adopted(cfg) || cfg.getExtension() != null);
    }

    private static boolean isKnownStandardCommandGroup(String key) {
        for (String standard : STANDARD_COMMAND_GROUPS) {
            if (standard.equalsIgnoreCase(key)) return true;
        }
        return false;
    }

    private static String stripPrefixIgnoreCase(String text, String prefix) {
        if (text.length() >= prefix.length()
                && text.regionMatches(true, 0, prefix, 0, prefix.length())) {
            return text.substring(prefix.length());
        }
        return null;
    }

    private static Map<String, FormSlot> formSlots(EObject object) {
        if (object == null) return Map.of();
        EReference formsFeature = FormWriteGateway.findFormsFeature(object.eClass());
        if (formsFeature == null) return Map.of();
        List<BasicForm> ownedForms = FormWriteGateway.formsOf(object, formsFeature);
        EClass basicForm = MdClassPackage.Literals.BASIC_FORM;
        List<EReference> refs = new ArrayList<>();
        for (EReference ref : object.eClass().getEAllReferences()) {
            if (ref.isMany() || ref.isContainment() || !ref.isChangeable()) continue;
            EClass refType = ref.getEReferenceType();
            if (refType == null || !basicForm.isSuperTypeOf(refType)) continue;
            String name = ref.getName();
            if ((name.startsWith("default") || name.startsWith("auxiliary")) && name.endsWith("Form")) {
                refs.add(ref);
            }
        }
        refs.sort(Comparator.comparing((EReference r) -> r.getName().startsWith("auxiliary"))
                .thenComparing(EReference::getName));
        Map<String, FormSlot> slots = new LinkedHashMap<>();
        for (EReference ref : refs) {
            List<BasicForm> candidates = ownedForms.stream()
                    .filter(form -> form != null && !form.eIsProxy()
                            && ref.getEReferenceType().isSuperTypeOf(form.eClass()))
                    .toList();
            slots.put(ref.getName(), new FormSlot(ref, candidates));
        }
        return slots;
    }

    private static BasicForm resolveFormSlot(EObject owner, String slotName, FormSlot slot, Object raw) {
        if (!(raw instanceof String text)) {
            throw new IllegalArgumentException(slotName + " must be a form name string (empty string clears it)");
        }
        String trimmed = text.trim();
        if (trimmed.isEmpty()) return null;
        String ownerPrefix = owner instanceof Configuration
                ? "CommonForm."
                : (owner instanceof MdObject md && md.getName() != null
                        ? owner.eClass().getName() + "." + md.getName() + ".Form."
                        : null);
        BasicForm matched = null;
        for (BasicForm candidate : slot.candidates()) {
            String name = candidate.getName();
            if (name == null) continue;
            boolean matches = trimmed.equalsIgnoreCase(name)
                    || (ownerPrefix != null && trimmed.equalsIgnoreCase(ownerPrefix + name));
            if (!matches) continue;
            if (matched != null) {
                throw new IllegalArgumentException("ambiguous form \"" + trimmed + "\" for " + slotName);
            }
            matched = candidate;
        }
        if (matched == null) {
            List<String> available = slot.candidates().stream()
                    .map(BasicForm::getName).filter(Objects::nonNull).toList();
            String suffix = available.isEmpty()
                    ? " (this object has no forms)"
                    : "; available forms: " + String.join(", ", available);
            throw new IllegalArgumentException("form \"" + trimmed + "\" not found for " + slotName + suffix);
        }
        return matched;
    }

    private static List<String> lockNames(List<Field> fields) {
        return fields.stream().map(Field::getName).toList();
    }

    private static List<Field> lockFields(BasicDbObject owner, Object value) {
        if (!(value instanceof List<?> requested)) {
            throw new IllegalArgumentException("dataLockFields must be an array of field names");
        }
        var fields = new ArrayList<Field>();
        for (Object element : requested) {
            if (!(element instanceof String name) || name.isBlank()) {
                throw new IllegalArgumentException("dataLockFields must contain nonempty field names");
            }
            Field matched = null;
            for (Field candidate : owner.getFields()) {
                if (candidate.eIsProxy() || !(name.equalsIgnoreCase(candidate.getName())
                        || name.equalsIgnoreCase(candidate.getNameRu()))) continue;
                if (matched != null) throw new IllegalArgumentException("ambiguous data lock field: " + name);
                matched = candidate;
            }
            if (matched == null) throw new IllegalArgumentException("data lock field not found on this object: " + name);
            if (fields.contains(matched)) throw new IllegalArgumentException("duplicate data lock field: " + name);
            fields.add(matched);
        }
        return fields;
    }
}
