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
import java.util.Locale;
import com._1c.g5.v8.dt.form.model.Addition;
import com._1c.g5.v8.dt.form.model.CommandHandler;
import com._1c.g5.v8.dt.form.model.CommandHandlerExtension;
import com._1c.g5.v8.dt.form.model.Decoration;
import com._1c.g5.v8.dt.form.model.EventHandler;
import com._1c.g5.v8.dt.form.model.EventHandlerContainer;
import com._1c.g5.v8.dt.form.model.EventHandlerExtension;
import com._1c.g5.v8.dt.form.model.ExtInfo;
import com._1c.g5.v8.dt.form.model.ExtendedMethodCallType;
import com._1c.g5.v8.dt.form.model.ExtensionAdoptedProperty;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.FormGroup;
import com._1c.g5.v8.dt.form.model.FormItem;
import com._1c.g5.v8.dt.form.model.FormVisualEntity;
import com._1c.g5.v8.dt.form.model.Table;
import com._1c.g5.v8.dt.mcore.Event;
import io.github.keyfire.edtbridge.core.BslPlacement;
import java.util.ArrayDeque;
import java.util.function.Predicate;

/**
 * Shared rules for form event handlers, including extension {@link EventHandlerExtension} entries
 * and their {@link ExtendedMethodCallType}.
 */
public final class FormHandlerEdits {

    /** A registered handler entry reported when disambiguation or inspection is needed. */
    public record Candidate(String name, String callType) {
        public String describe() {
            return callType == null ? name : name + " [" + callType + "]";
        }
    }

    /** Result of checking whether a handler can be added to a form or form item. */
    public record AddCheck(boolean ok, String existingHandler, String baseHandler, String message,
            boolean callTypeIgnored, String warning) {
        public AddCheck(boolean ok, String existingHandler, String baseHandler, String message) {
            this(ok, existingHandler, baseHandler, message, false, null);
        }
    }

    /** Result of matching registered handlers for removal on a single event. */
    public record RemovalMatch(List<EventHandler> matches, List<EventHandler> eventHandlers) { }

    private FormHandlerEdits() { }

    /**
     * Parse an optional extension handler call type from English or Russian input. Returns
     * {@code null} when {@code raw} is null or blank.
     */
    public static ExtendedMethodCallType parseCallType(String raw) {
        if (raw == null || raw.isBlank()) {
            return null;
        }
        String key = raw.trim().toLowerCase(Locale.ROOT);
        return switch (key) {
            case "before", "перед" -> ExtendedMethodCallType.BEFORE;
            case "after", "после" -> ExtendedMethodCallType.AFTER;
            case "override", "instead", "around", "вместо" -> ExtendedMethodCallType.OVERRIDE;
            case "changeandvalidate", "change_and_validate", "изменениеиконтроль" ->
                    ExtendedMethodCallType.CHANGE_AND_VALIDATE;
            default -> throw new IllegalArgumentException(
                    "unknown callType \"" + raw + "\"; expected Before, After, Instead (Override) "
                    + "or ChangeAndValidate (Russian: Перед, После, Вместо, ИзменениеИКонтроль)");
        };
    }

    /** Canonical EMF literal of a call type, or {@code null}. */
    public static String callTypeName(ExtendedMethodCallType callType) {
        return callType == null ? null : callType.getLiteral();
    }

    /** Call type literal of an event handler when it is an {@link EventHandlerExtension}, else null. */
    public static String callTypeOf(EventHandler handler) {
        if (handler instanceof EventHandlerExtension ext) {
            return callTypeName(ext.getCallType());
        }
        return null;
    }

    /** Call type literal of a command handler when it is a {@link CommandHandlerExtension}, else null. */
    public static String callTypeOf(CommandHandler handler) {
        if (handler instanceof CommandHandlerExtension ext) {
            return callTypeName(ext.getCallType());
        }
        return null;
    }

    /** Default procedure name for a handler; matches EDT's naming convention for extension call types. */
    public static String defaultHandlerName(String itemName, String eventName,
            ExtendedMethodCallType callType, String namePrefix, boolean russian) {
        String event = eventName == null ? "" : eventName;
        String base = (itemName == null || itemName.isBlank()) ? event : itemName + event;
        if (callType == null) {
            return base;
        }
        String prefix = (namePrefix == null || namePrefix.isBlank()) ? "" : namePrefix;
        String suffix = switch (callType) {
            case BEFORE -> russian ? "Перед" : "Before";
            case AFTER -> russian ? "После" : "After";
            case OVERRIDE -> russian ? "Вместо" : "Around";
            case CHANGE_AND_VALIDATE -> russian ? "ИзменениеИКонтроль" : "ChangeAndValidate";
        };
        return prefix + base + suffix;
    }

    /** True when the form is an adopted form inside a configuration extension. */
    public static boolean isAdoptedForm(Form form) {
        if (form == null) {
            return false;
        }
        Form base = form.getBaseForm();
        if (base != null && !base.eIsProxy()) {
            return true;
        }
        var mdForm = form.getMdForm();
        return mdForm != null && RoleRightsGateway.adopted(mdForm);
    }

    /**
     * The counterpart of {@code entity} in the base form when {@code form} is an adopted extension
     * form, or {@code null} for regular forms and items added by the extension itself.
     */
    public static FormVisualEntity baseCounterpart(Form form, FormVisualEntity entity) {
        if (!isAdoptedForm(form) || entity == null) {
            return null;
        }
        Form baseForm = form.getBaseForm();
        if (entity == form) {
            return baseForm;
        }
        if (entity instanceof FormItem item && item.getName() != null && !item.getName().isBlank()) {
            return FormItemEdits.findUnique(baseForm, item.getName());
        }
        return null;
    }

    /**
     * True when {@code entity} is an adopted form or an adopted item belonging to the base form
     * (so extending handlers with {@code callType} apply to it).
     */
    public static boolean isAdoptedTarget(Form form, FormVisualEntity entity) {
        if (!isAdoptedForm(form) || entity == null) {
            return false;
        }
        if (entity == form) {
            return true;
        }
        if (baseCounterpart(form, entity) != null) {
            return true;
        }
        return entity instanceof ExtensionAdoptedProperty adopted && adopted.getAdopted() != null;
    }

    /**
     * Return the {@link ExtInfo} attached to {@code entity} (matching EDT's
     * {@code FormItemInformationService.getExtensionInfo}), or {@code null} when absent.
     */
    public static ExtInfo extInfoOf(FormVisualEntity entity) {
        if (entity instanceof Form f) {
            return f.getExtInfo();
        }
        if (entity instanceof FormField ff) {
            return ff.getExtInfo();
        }
        if (entity instanceof Table t) {
            return t.getExtInfo();
        }
        if (entity instanceof Decoration d) {
            return d.getExtInfo();
        }
        if (entity instanceof FormGroup g) {
            return g.getExtInfo();
        }
        if (entity instanceof Addition a) {
            return a.getExtInfo();
        }
        return null;
    }

    /**
     * All {@link EventHandlerContainer}s holding event handlers for {@code entity}: the entity
     * itself followed by its {@code extInfo} container when that {@code extInfo} also stores
     * handlers (for example {@code DocumentFormExtInfo}, {@code CatalogFormExtInfo},
     * {@code InputFieldExtInfo}, {@code DynamicListTableExtInfo}).
     */
    public static List<EventHandlerContainer> handlerContainers(FormVisualEntity entity) {
        List<EventHandlerContainer> out = new ArrayList<>(2);
        if (entity instanceof EventHandlerContainer primary) {
            out.add(primary);
        }
        if (extInfoOf(entity) instanceof EventHandlerContainer ext && !out.contains(ext)) {
            out.add(ext);
        }
        return out;
    }

    /** All registered {@link EventHandler}s on {@code entity} and its {@code extInfo} container. */
    public static List<EventHandler> allHandlers(FormVisualEntity entity) {
        List<EventHandler> out = new ArrayList<>();
        for (EventHandlerContainer container : handlerContainers(entity)) {
            out.addAll(container.getHandlers());
        }
        return out;
    }

    /**
     * Choose the {@link EventHandlerContainer} that owns a newly added handler on {@code entity}:
     * when {@code entity} carries an {@link ExtInfo} that implements {@link EventHandlerContainer}
     * and {@code extInfoOwnsEvent} confirms the event belongs to that {@code ExtInfo} type (for
     * example {@code AfterWrite} on {@code DocumentFormExtInfo} or {@code StartChoice} on
     * {@code InputFieldExtInfo}), returns the {@code ExtInfo} container; otherwise returns
     * {@code entity} itself.
     */
    public static EventHandlerContainer targetContainer(FormVisualEntity entity,
            Predicate<ExtInfo> extInfoOwnsEvent) {
        ExtInfo ext = extInfoOf(entity);
        if (ext instanceof EventHandlerContainer extContainer
                && extInfoOwnsEvent != null
                && extInfoOwnsEvent.test(ext)) {
            return extContainer;
        }
        return (EventHandlerContainer) entity;
    }

    /** Remove {@code handler} from {@code entity} or its {@code extInfo} handler container. */
    public static boolean removeHandler(FormVisualEntity entity, EventHandler handler) {
        if (entity == null || handler == null) {
            return false;
        }
        for (EventHandlerContainer container : handlerContainers(entity)) {
            if (container.getHandlers().remove(handler)) {
                return true;
            }
        }
        return false;
    }

    /** Name of the handler registered for {@code eventName} (English or Russian) on an entity or its extInfo, or null. */
    public static String findBaseHandler(FormVisualEntity baseCounterpart, String eventName) {
        if (baseCounterpart == null || eventName == null) {
            return null;
        }
        for (EventHandlerContainer container : handlerContainers(baseCounterpart)) {
            for (EventHandler handler : container.getHandlers()) {
                Event ev = handler == null ? null : handler.getEvent();
                if (ev != null && !ev.eIsProxy()
                        && (eventName.equalsIgnoreCase(ev.getName())
                                || (ev.getNameRu() != null && eventName.equalsIgnoreCase(ev.getNameRu())))) {
                    return handler.getName();
                }
            }
        }
        return null;
    }

    /**
     * Check whether registering {@code eventName} with optional {@code callType} on {@code entity}
     * is valid and conflict-free.
     */
    public static AddCheck checkAdd(Form form, FormVisualEntity entity, String eventName,
            String eventLabel, ExtendedMethodCallType callType) {
        return checkAdd(form, entity, eventName, eventLabel, callType, null);
    }

    /**
     * Check whether registering {@code eventName} with optional {@code callType} on {@code entity}
     * is valid and conflict-free. {@code externalBaseHandler} supplies the handler from the parent
     * base configuration project (in EDT, {@code BaseForm.form} omits event handlers).
     */
    public static AddCheck checkAdd(Form form, FormVisualEntity entity, String eventName,
            String eventLabel, ExtendedMethodCallType callType, String externalBaseHandler) {
        boolean adoptedForm = isAdoptedForm(form);
        boolean adoptedTarget = isAdoptedTarget(form, entity);
        String baseHandler = (externalBaseHandler != null && !externalBaseHandler.isBlank())
                ? externalBaseHandler
                : findBaseHandler(baseCounterpart(form, entity), eventName);

        boolean callTypeIgnored = false;
        String warning = null;
        ExtendedMethodCallType effectiveCallType = callType;
        if (callType != null && !adoptedTarget) {
            if (!adoptedForm) {
                return new AddCheck(false, null, baseHandler,
                        "callType is only valid for adopted forms or adopted items in a configuration extension");
            }
            // Extension-owned item on an adopted form: softly ignore callType and register a regular handler.
            String itemLabel = (entity instanceof FormItem item && item.getName() != null)
                    ? item.getName() : "";
            callTypeIgnored = true;
            effectiveCallType = null;
            warning = "callType \"" + callTypeName(callType) + "\" was ignored because item \"" + itemLabel
                    + "\" belongs to the extension itself (not adopted from the base form); registering a regular event handler";
        }

        List<EventHandler> existing = handlersForEvent((EventHandlerContainer) entity, eventName);

        if (effectiveCallType == null) {
            if (adoptedTarget && baseHandler != null) {
                return new AddCheck(false, null, baseHandler,
                        "event " + eventLabel + " is already handled in the base form by " + baseHandler
                        + "(); pass callType (Before, After, Instead/Override or ChangeAndValidate) to extend it");
            }
            if (!existing.isEmpty()) {
                EventHandler first = existing.get(0);
                String ct = callTypeOf(first);
                String suffix = ct == null ? "" : " (" + ct + ")";
                return new AddCheck(false, first.getName(), baseHandler,
                        "the event is already handled by " + first.getName() + "()" + suffix,
                        callTypeIgnored, warning);
            }
            return new AddCheck(true, null, baseHandler, null, callTypeIgnored, warning);
        }

        // effectiveCallType != null on an adopted target: EDT allows at most one Before and one After,
        // or a single Override / ChangeAndValidate (not combined with any other handler).
        String requested = callTypeName(effectiveCallType);
        boolean requestedExclusive = isExclusive(effectiveCallType);
        for (EventHandler h : existing) {
            if (!(h instanceof EventHandlerExtension ext) || ext.getCallType() == null) {
                return new AddCheck(false, h.getName(), baseHandler,
                        "the event is already handled by " + h.getName()
                        + "() without a callType; remove it before adding a " + requested + " handler");
            }
            ExtendedMethodCallType existingType = ext.getCallType();
            if (existingType == effectiveCallType) {
                return new AddCheck(false, h.getName(), baseHandler,
                        "the event already has a " + requested + " handler: " + h.getName() + "()");
            }
            if (isExclusive(existingType)) {
                return new AddCheck(false, h.getName(), baseHandler,
                        "the event already has a " + callTypeName(existingType) + " handler ("
                        + h.getName() + "()), which cannot be combined with " + requested);
            }
            if (requestedExclusive) {
                return new AddCheck(false, h.getName(), baseHandler,
                        "cannot add a " + requested + " handler while " + h.getName() + "() ("
                        + callTypeName(existingType) + ") is already registered on this event");
            }
        }
        return new AddCheck(true, null, baseHandler, null);
    }

    /** Create an {@link EventHandler} or {@link EventHandlerExtension} for the given call type. */
    public static EventHandler createHandler(Event event, String handlerName, ExtendedMethodCallType callType) {
        if (callType != null) {
            EventHandlerExtension ext = FormFactory.eINSTANCE.createEventHandlerExtension();
            ext.setEvent(event);
            ext.setName(handlerName);
            ext.setCallType(callType);
            return ext;
        }
        EventHandler handler = FormFactory.eINSTANCE.createEventHandler();
        handler.setEvent(event);
        handler.setName(handlerName);
        return handler;
    }

    /** Find all handlers for {@code eventName}, filtered by optional procedure name and call type. */
    public static RemovalMatch selectForRemoval(EventHandlerContainer container, String eventName,
            String handlerFilter, ExtendedMethodCallType callTypeFilter) {
        List<EventHandler> onEvent = handlersForEvent(container, eventName);
        List<EventHandler> matched = new ArrayList<>();
        for (EventHandler h : onEvent) {
            if (handlerFilter != null && !handlerFilter.isBlank()
                    && (h.getName() == null || !handlerFilter.equalsIgnoreCase(h.getName()))) {
                continue;
            }
            if (callTypeFilter != null) {
                if (!(h instanceof EventHandlerExtension ext) || ext.getCallType() != callTypeFilter) {
                    continue;
                }
            }
            matched.add(h);
        }
        return new RemovalMatch(matched, onEvent);
    }

    /** Convert EMF handlers to serializable {@link Candidate} records. */
    public static List<Candidate> toCandidates(List<EventHandler> handlers) {
        List<Candidate> out = new ArrayList<>(handlers.size());
        for (EventHandler h : handlers) {
            out.add(new Candidate(h.getName(), callTypeOf(h)));
        }
        return out;
    }

    private static List<EventHandler> handlersForEvent(EventHandlerContainer container, String eventName) {
        List<EventHandler> out = new ArrayList<>();
        if (container == null || eventName == null) {
            return out;
        }
        if (container instanceof FormVisualEntity entity) {
            for (EventHandlerContainer hc : handlerContainers(entity)) {
                for (EventHandler h : hc.getHandlers()) {
                    if (matchesEvent(h, eventName)) {
                        out.add(h);
                    }
                }
            }
            return out;
        }
        for (EventHandler h : container.getHandlers()) {
            if (matchesEvent(h, eventName)) {
                out.add(h);
            }
        }
        return out;
    }

    private static boolean matchesEvent(EventHandler handler, String eventName) {
        if (handler == null) {
            return false;
        }
        Event ev = handler.getEvent();
        return ev != null && !ev.eIsProxy() && eventName.equals(ev.getName());
    }

    private static boolean isExclusive(ExtendedMethodCallType callType) {
        return callType == ExtendedMethodCallType.OVERRIDE
                || callType == ExtendedMethodCallType.CHANGE_AND_VALIDATE;
    }

    /**
     * Standard 1C form-module region name for an event or command handler (v8std #455).
     * Ensures generated form-module handlers are always placed inside a standard {@code #Область}/{@code #Region}.
     */
    public static String handlerRegionName(boolean itemEvent, boolean commandHandler, boolean russian) {
        if (commandHandler) {
            return russian ? "ОбработчикиКомандФормы" : "FormCommandHandlers";
        }
        if (itemEvent) {
            return russian ? "ОбработчикиСобытийЭлементовФормы" : "FormItemsEventHandlers";
        }
        return russian ? "ОбработчикиСобытийФормы" : "FormEventHandlers";
    }

    /**
     * Insert a form-module handler stub into {@code regionName}: appends inside the existing region
     * when present, or wraps the stub in a new top-level {@code #Область ... #КонецОбласти}
     * ({@code #Region ... #EndRegion}) at the end of the module.
     */
    public static String insertHandlerStub(String existing, String stub, String regionName, boolean russian) {
        String source = existing == null ? "" : existing;
        String eol = source.contains("\r\n") ? "\r\n" : "\n";
        String normalizedStub = stub.replace("\r\n", "\n").replace("\r", "\n").strip().replace("\n", eol);
        if (regionName == null || regionName.isBlank()) {
            return source.isBlank()
                    ? normalizedStub + eol
                    : source + BslPlacement.block(source, source.length(), normalizedStub, eol);
        }

        int closeOffset = findTopLevelRegionCloseOffset(source, regionName);
        if (closeOffset >= 0) {
            return source.substring(0, closeOffset)
                    + BslPlacement.block(source, closeOffset, normalizedStub, eol)
                    + source.substring(closeOffset);
        }

        boolean useRussianSyntax = useRussianRegionSyntax(source, russian);
        String openKw = useRussianSyntax ? "#Область " : "#Region ";
        String closeKw = useRussianSyntax ? "#КонецОбласти" : "#EndRegion";
        String wrapped = openKw + regionName + eol + eol + normalizedStub + eol + eol + closeKw;
        if (source.isBlank()) {
            return wrapped + eol;
        }
        return source + BslPlacement.block(source, source.length(), wrapped, eol);
    }

    private static boolean useRussianRegionSyntax(String source, boolean defaultRussian) {
        if (source != null) {
            if (source.contains("#Область") || source.contains("#область")) {
                return true;
            }
            if (source.contains("#Region") || source.contains("#region")) {
                return false;
            }
        }
        return defaultRussian;
    }

    private static int findTopLevelRegionCloseOffset(String source, String regionName) {
        if (source == null || source.isEmpty()) {
            return -1;
        }
        ArrayDeque<String> stack = new ArrayDeque<>();
        int n = source.length();
        int i = 0;
        while (i < n) {
            int lineStart = i;
            int nl = source.indexOf('\n', i);
            int lineEnd = nl < 0 ? n : nl;
            String line = source.substring(lineStart, lineEnd);
            if (line.endsWith("\r")) {
                line = line.substring(0, line.length() - 1);
            }
            String trimmed = line.strip();
            int commentIdx = trimmed.indexOf("//");
            String code = (commentIdx >= 0 ? trimmed.substring(0, commentIdx) : trimmed).strip();
            if (code.startsWith("#")) {
                String afterHash = code.substring(1).stripLeading();
                String lower = afterHash.toLowerCase(Locale.ROOT);
                if (lower.startsWith("область") && (afterHash.length() == 7 || Character.isWhitespace(afterHash.charAt(7)))) {
                    String name = afterHash.substring(7).strip();
                    stack.push(name);
                } else if (lower.startsWith("region") && (afterHash.length() == 6 || Character.isWhitespace(afterHash.charAt(6)))) {
                    String name = afterHash.substring(6).strip();
                    stack.push(name);
                } else if (lower.equals("конецобласти") || lower.equals("endregion")) {
                    if (!stack.isEmpty()) {
                        String popped = stack.pop();
                        if (stack.isEmpty() && popped.equalsIgnoreCase(regionName)) {
                            return lineStart;
                        }
                    }
                }
            }
            i = nl < 0 ? n : nl + 1;
        }
        return -1;
    }
}
