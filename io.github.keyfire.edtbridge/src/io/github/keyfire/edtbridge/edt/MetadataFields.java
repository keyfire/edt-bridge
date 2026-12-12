package io.github.keyfire.edtbridge.edt;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EClass;
import org.eclipse.emf.ecore.EStructuralFeature;
import org.eclipse.emf.ecore.EReference;
import com._1c.g5.v8.dt.metadata.common.ChoiceParameter;
import com._1c.g5.v8.dt.metadata.common.ChoiceParameterLink;
import com._1c.g5.v8.dt.metadata.mdclass.BasicFeature;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import io.github.keyfire.edtbridge.core.AllowedValues;

/** Typed field lists and the shared attribute/resource/dimension namespace. */
final class MetadataFields {
    private MetadataFields() {}

    record Field(String kind, MdObject value) {
        String fqn(String ownerFqn) {
            String segment = switch (kind) {
                case "attribute" -> "Attribute";
                case "resource" -> "Resource";
                case "dimension" -> "Dimension";
                default -> throw new IllegalArgumentException("unsupported field kind: " + kind);
            };
            return ownerFqn + "." + segment + "." + value.getName();
        }
    }

    static String kind(String raw) {
        String kind = raw == null ? "attribute" : raw.trim().toLowerCase(Locale.ROOT);
        if (!List.of("attribute", "resource", "dimension").contains(kind)) {
            throw new IllegalArgumentException("kind must be attribute, resource or dimension");
        }
        return kind;
    }

    private static String featureName(String raw) {
        return switch (kind(raw)) {
            case "attribute" -> "attributes";
            case "resource" -> "resources";
            default -> "dimensions";
        };
    }

    static EReference reference(EObject owner, String kind) {
        if (owner == null) throw new IllegalArgumentException("owner object disappeared");
        var feature = owner.eClass().getEStructuralFeature(featureName(kind));
        if (!(feature instanceof EReference ref) || !ref.isMany() || !ref.isContainment()) {
            throw new IllegalArgumentException("owner does not support field kind " + kind(kind)
                    + ": " + owner.eClass().getName());
        }
        return ref;
    }

    @SuppressWarnings("unchecked")
    private static List<MdObject> fields(EObject owner, String kind) {
        Object raw = owner.eGet(reference(owner, kind));
        if (!(raw instanceof List<?> values)) throw new IllegalArgumentException("field list cannot be read: " + kind);
        for (Object value : values) {
            if (!(value instanceof MdObject md) || !(value instanceof BasicFeature) || md.eIsProxy()) {
                throw new IllegalArgumentException("field list contains an unresolved or unsupported member: " + kind);
            }
        }
        return (List<MdObject>) values;
    }

    static List<Field> matches(EObject owner, String name) {
        if (owner == null) throw new IllegalArgumentException("owner object disappeared");
        var found = new ArrayList<Field>();
        for (String kind : List.of("attribute", "resource", "dimension")) {
            if (owner.eClass().getEStructuralFeature(featureName(kind)) == null) continue;
            for (MdObject member : fields(owner, kind)) {
                if (name.equalsIgnoreCase(member.getName())) found.add(new Field(kind, member));
            }
        }
        return List.copyOf(found);
    }

    static MdObject find(EObject owner, String kind, String name) {
        MdObject found = null;
        for (MdObject member : fields(owner, kind)) {
            if (!name.equalsIgnoreCase(member.getName())) continue;
            if (found != null) throw new IllegalArgumentException("ambiguous " + kind(kind) + " name: " + name);
            found = member;
        }
        return found;
    }

    static MdObject add(EObject owner, String kind, String name, TypeDescription type, String synonym, String comment) {
        EReference reference = reference(owner, kind);
        if (!matches(owner, name).isEmpty()) throw new IllegalArgumentException("field already exists: " + name);
        EObject value = reference.getEReferenceType().getEPackage().getEFactoryInstance().create(reference.getEReferenceType());
        if (!(value instanceof MdObject member) || !(value instanceof BasicFeature field)) {
            throw new IllegalArgumentException("unsupported field type: " + reference.getEReferenceType().getName());
        }
        member.setName(name);
        member.setUuid(UUID.randomUUID());
        field.setType(type);
        if (synonym != null && !synonym.isBlank()) member.getSynonym().put("ru", synonym);
        if (comment != null && !comment.isBlank()) member.setComment(comment);
        fields(owner, kind).add(member);
        return member;
    }

    static MdObject modify(EObject owner, String kind, String name, TypeDescription type, String synonym, String comment) {
        MdObject member = find(owner, kind, name);
        if (member == null) throw new IllegalArgumentException(kind(kind) + " disappeared: " + name);
        if (type != null) ((BasicFeature) member).setType(type);
        if (synonym != null) {
            if (synonym.isBlank()) member.getSynonym().removeKey("ru");
            else member.getSynonym().put("ru", synonym);
        }
        if (comment != null) member.setComment(comment);
        return member;
    }

    private static final MetadataProperties OPTIONS = new MetadataProperties(
            "use", "multiLine", "indexing", "fullTextSearch", "fillChecking", "denyIncompleteValues",
            "format", "editFormat", "createOnInput");

    record ValidatedOptions(Map<EStructuralFeature, Object> scalars,
            List<ChoiceParameter> choiceParameters,
            List<ChoiceParameterLink> choiceParameterLinks) { }

    static Map<EStructuralFeature, Object> validateOptions(EClass type, Map<String, Object> options) {
        return validateAllOptions(type, options, ChoiceProperties.EMPTY_CONTEXT).scalars();
    }

    static ValidatedOptions validateAllOptions(EClass type, Map<String, Object> options, ChoiceProperties.Context context) {
        Map<String, Object> scalars = new LinkedHashMap<>(options);
        boolean hasChoiceParams = scalars.containsKey(ChoiceProperties.CHOICE_PARAMETERS);
        Object rawChoiceParams = scalars.remove(ChoiceProperties.CHOICE_PARAMETERS);
        boolean hasChoiceLinks = scalars.containsKey(ChoiceProperties.CHOICE_PARAMETER_LINKS);
        Object rawChoiceLinks = scalars.remove(ChoiceProperties.CHOICE_PARAMETER_LINKS);

        Map<EStructuralFeature, Object> validatedScalars;
        try {
            validatedScalars = OPTIONS.validate(type, scalars, "field option");
        } catch (IllegalArgumentException invalid) {
            for (String key : scalars.keySet()) {
                if (!OPTIONS.available(type).contains(key)) {
                    throw new IllegalArgumentException(AllowedValues.unsupportedName(
                            "field option", key, allOptionNames(type)));
                }
            }
            throw invalid;
        }
        List<ChoiceParameter> choiceParams = null;
        if (hasChoiceParams) {
            if (!ChoiceProperties.supportsParameters(type)) {
                throw new IllegalArgumentException(AllowedValues.unavailable(
                        ChoiceProperties.CHOICE_PARAMETERS, type.getName(), allOptionNames(type)));
            }
            choiceParams = ChoiceProperties.parseParameters(rawChoiceParams, context);
        }
        List<ChoiceParameterLink> choiceLinks = null;
        if (hasChoiceLinks) {
            if (!ChoiceProperties.supportsLinks(type)) {
                throw new IllegalArgumentException(AllowedValues.unavailable(
                        ChoiceProperties.CHOICE_PARAMETER_LINKS, type.getName(), allOptionNames(type)));
            }
            choiceLinks = ChoiceProperties.parseLinks(rawChoiceLinks, context);
        }
        return new ValidatedOptions(validatedScalars, choiceParams, choiceLinks);
    }

    private static List<String> allOptionNames(EClass type) {
        List<String> names = new ArrayList<>(OPTIONS.available(type));
        if (ChoiceProperties.supportsParameters(type)) names.add(ChoiceProperties.CHOICE_PARAMETERS);
        if (ChoiceProperties.supportsLinks(type)) names.add(ChoiceProperties.CHOICE_PARAMETER_LINKS);
        return names;
    }

    /** The optional settings this field takes, with their types, accepted values and current values. */
    static List<Map<String, Object>> optionReference(EObject field) {
        return optionReference(field, ChoiceProperties.EMPTY_CONTEXT);
    }

    static List<Map<String, Object>> optionReference(EObject field, ChoiceProperties.Context context) {
        List<Map<String, Object>> out = new ArrayList<>(OPTIONS.reference(field));
        out.addAll(ChoiceProperties.reference(field, context));
        return out;
    }

    static void applyOptions(EObject field, Map<String, Object> options) {
        applyOptions(field, options, ChoiceProperties.context(null, field.eContainer(), field));
    }

    static void applyOptions(EObject field, Map<String, Object> options, ChoiceProperties.Context context) {
        ValidatedOptions validated = validateAllOptions(field.eClass(), options, context);
        validated.scalars().forEach((feature, value) -> MetadataProperties.apply(field, feature, value));
        if (validated.choiceParameters() != null) {
            ChoiceProperties.applyParameters(field, validated.choiceParameters());
        }
        if (validated.choiceParameterLinks() != null) {
            ChoiceProperties.applyLinks(field, validated.choiceParameterLinks());
        }
    }

    static Map<String, Object> readOptions(EObject field) {
        Map<String, Object> out = new LinkedHashMap<>(OPTIONS.current(field));
        List<Map<String, Object>> params = ChoiceProperties.renderParameters(field);
        if (!params.isEmpty()) out.put(ChoiceProperties.CHOICE_PARAMETERS, params);
        List<Map<String, Object>> links = ChoiceProperties.renderLinks(field);
        if (!links.isEmpty()) out.put(ChoiceProperties.CHOICE_PARAMETER_LINKS, links);
        return out;
    }

    static String missingMessage(EObject owner, String ownerFqn, String kind, String name) {
        var message = new StringBuilder(kind(kind) + " not found: " + name);
        for (Field field : matches(owner, name)) {
            String fqn = field.fqn(ownerFqn);
            message.append("; found ").append(field.kind()).append(" at ").append(fqn)
                    .append("; use edt_modify_attribute kind=").append(field.kind())
                    .append(" to modify, or edt_delete_object / edt_rename with targetFqn=").append(fqn);
        }
        return message.toString();
    }
}
