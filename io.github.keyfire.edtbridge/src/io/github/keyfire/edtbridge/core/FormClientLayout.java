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
package io.github.keyfire.edtbridge.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Pure managed-form to client layout model ({@code layModel.lay}) builder.
 *
 * <p>Builds the {@code HippoLay*} tree expected by {@code edt_bridge_mcp.form_view} directly from a
 * plain description of a 1C managed form without SWT, native visualizers, or {@code HippoLayoutService}.
 * Kept free of EDT and Eclipse dependencies so the layout rules are unit-tested under plain JDK.
 */
public final class FormClientLayout {
    public static final int DEFAULT_MAX_NODES = 40000;

    private static final Set<String> BOTTOM_STANDARD_COMMANDS = Set.of(
            "WriteAndClose", "Write", "PostAndClose", "Post", "OK", "Close", "Cancel",
            "Yes", "No", "Retry", "Abort", "Ignore", "SaveValues", "RestoreValues");

    /**
     * Form-level dialog return commands that EDT lists in {@code Form.getCommands()} so authors can
     * drag them onto a form manually, but never auto-fills into {@code AutoCommandBar}.
     */
    private static final Set<String> DIALOG_ONLY_FORM_COMMANDS = Set.of(
            "Close", "Yes", "No", "OK", "Cancel", "Abort", "Ignore", "Retry");

    private static final Map<String, String> STANDARD_COMMAND_PICTURES = Map.ofEntries(
            Map.entry("Add", "PlatformPicture:AddListItem"),
            Map.entry("Create", "PlatformPicture:CreateListItem"),
            Map.entry("Copy", "PlatformPicture:CloneListItem"),
            Map.entry("Change", "PlatformPicture:Change"),
            Map.entry("Delete", "PlatformPicture:DeleteListItem"),
            Map.entry("SetDeletionMark", "PlatformPicture:SetDeletionMark"),
            Map.entry("MoveUp", "PlatformPicture:MoveUp"),
            Map.entry("MoveDown", "PlatformPicture:MoveDown"),
            Map.entry("Find", "PlatformPicture:Find"),
            Map.entry("FindInList", "PlatformPicture:FindInList"),
            Map.entry("CancelSearch", "PlatformPicture:CancelSearch"),
            Map.entry("Refresh", "PlatformPicture:Refresh"),
            Map.entry("Reread", "PlatformPicture:Reread"),
            Map.entry("Print", "PlatformPicture:Print"),
            Map.entry("OutputList", "PlatformPicture:OutputList"),
            Map.entry("CopyToClipboard", "PlatformPicture:CopyToClipboard"),
            Map.entry("SortListAsc", "PlatformPicture:SortListAsc"),
            Map.entry("SortListDesc", "PlatformPicture:SortListDesc"),
            Map.entry("ListSettings", "PlatformPicture:ListSettings"),
            Map.entry("CustomizeForm", "PlatformPicture:CustomizeForm"));

    private static final Map<String, String> STANDARD_COMMAND_TITLES_RU = Map.ofEntries(
            Map.entry("WriteAndClose", "Записать и закрыть"),
            Map.entry("Write", "Записать"),
            Map.entry("PostAndClose", "Провести и закрыть"),
            Map.entry("Post", "Провести"),
            Map.entry("OK", "ОК"),
            Map.entry("Close", "Закрыть"),
            Map.entry("Cancel", "Отмена"),
            Map.entry("Yes", "Да"),
            Map.entry("No", "Нет"),
            Map.entry("Add", "Добавить"),
            Map.entry("Create", "Создать"),
            Map.entry("Copy", "Скопировать"),
            Map.entry("Change", "Изменить"),
            Map.entry("Delete", "Удалить"),
            Map.entry("SetDeletionMark", "Пометить на удаление / Снять пометку"),
            Map.entry("MoveUp", "Переместить вверх"),
            Map.entry("MoveDown", "Переместить вниз"),
            Map.entry("Find", "Найти..."),
            Map.entry("FindInList", "Найти..."),
            Map.entry("CancelSearch", "Отменить поиск"),
            Map.entry("Refresh", "Обновить"),
            Map.entry("Reread", "Перечитать"),
            Map.entry("Help", "Справка"),
            Map.entry("CustomizeForm", "Изменить форму..."),
            Map.entry("OutputList", "Вывести список..."),
            Map.entry("CopyToClipboard", "Копировать в буфер обмена"),
            Map.entry("ListSettings", "Настроить список..."),
            Map.entry("SortListAsc", "Сортировать по возрастанию"),
            Map.entry("SortListDesc", "Сортировать по убыванию"),
            Map.entry("SaveValues", "Сохранить значения..."),
            Map.entry("RestoreValues", "Восстановить значения..."),
            Map.entry("Print", "Печать"));

    private static final Map<String, String> STANDARD_COMMAND_TITLES_EN = Map.ofEntries(
            Map.entry("WriteAndClose", "Save and close"),
            Map.entry("Write", "Save"),
            Map.entry("PostAndClose", "Post and close"),
            Map.entry("Post", "Post"),
            Map.entry("OK", "OK"),
            Map.entry("Close", "Close"),
            Map.entry("Cancel", "Cancel"),
            Map.entry("Yes", "Yes"),
            Map.entry("No", "No"),
            Map.entry("Add", "Add"),
            Map.entry("Create", "Create"),
            Map.entry("Copy", "Copy"),
            Map.entry("Change", "Change"),
            Map.entry("Delete", "Delete"),
            Map.entry("SetDeletionMark", "Mark for deletion / Unmark"),
            Map.entry("MoveUp", "Move up"),
            Map.entry("MoveDown", "Move down"),
            Map.entry("Find", "Find..."),
            Map.entry("FindInList", "Find..."),
            Map.entry("CancelSearch", "Cancel search"),
            Map.entry("Refresh", "Refresh"),
            Map.entry("Reread", "Reread"),
            Map.entry("Help", "Help"),
            Map.entry("CustomizeForm", "Customize form..."),
            Map.entry("OutputList", "Output list..."),
            Map.entry("CopyToClipboard", "Copy to clipboard"),
            Map.entry("ListSettings", "List settings..."),
            Map.entry("SortListAsc", "Sort ascending"),
            Map.entry("SortListDesc", "Sort descending"),
            Map.entry("SaveValues", "Save values..."),
            Map.entry("RestoreValues", "Restore values..."),
            Map.entry("Print", "Print"));

    private static final Map<String, String> STANDARD_ATTRIBUTE_TITLES_RU = Map.ofEntries(
            Map.entry("LineNumber", "N"),
            Map.entry("Code", "Код"),
            Map.entry("Description", "Наименование"),
            Map.entry("Number", "Номер"),
            Map.entry("Date", "Дата"),
            Map.entry("Parent", "Родитель"),
            Map.entry("Owner", "Владелец"),
            Map.entry("Ref", "Ссылка"),
            Map.entry("DeletionMark", "Пометка удаления"),
            Map.entry("Posted", "Проведен"),
            Map.entry("Predefined", "Предопределенный"),
            Map.entry("PredefinedDataName", "Имя предопределенных данных"),
            Map.entry("IsFolder", "Это группа"));

    private static final Map<String, String> STANDARD_ATTRIBUTE_TITLES_EN = Map.ofEntries(
            Map.entry("LineNumber", "N"),
            Map.entry("Code", "Code"),
            Map.entry("Description", "Description"),
            Map.entry("Number", "Number"),
            Map.entry("Date", "Date"),
            Map.entry("Parent", "Parent"),
            Map.entry("Owner", "Owner"),
            Map.entry("Ref", "Ref"),
            Map.entry("DeletionMark", "Deletion mark"),
            Map.entry("Posted", "Posted"),
            Map.entry("Predefined", "Predefined"),
            Map.entry("PredefinedDataName", "Predefined data name"),
            Map.entry("IsFolder", "Is folder"));

    private static final Pattern BOOL_FALSE_FORMAT = Pattern.compile("(?:БЛ|BF)\\s*=\\s*([^;]+)");
    private static final Pattern BOOL_TRUE_FORMAT = Pattern.compile("(?:БИ|BT)\\s*=\\s*([^;]+)");

    private FormClientLayout() { }

    /** Output of {@link #build}: the root {@code HippoLayForm} tree and whether node cap was hit. */
    public static final class BuildResult {
        public final Map<String, Object> lay;
        public final boolean truncated;

        public BuildResult(Map<String, Object> lay, boolean truncated) {
            this.lay = lay;
            this.truncated = truncated;
        }
    }

    /** Plain description of a managed form for layout construction. */
    public static final class FormSpec {
        public String languageCode = "ru";
        public int width;
        public int height;
        public String commandBarLocation = "Auto";
        public Boolean showCommandBar;
        public String childrenGrouping = "Vertical";
        public CommandBarSpec autoCommandBar;
        public CommandBarSpec topCommandBar;
        public CommandBarSpec bottomCommandBar;
        public List<StandardCommandSpec> standardCommands = new ArrayList<>();
        public List<ItemSpec> items = new ArrayList<>();
    }

    /** Plain description of a form or table command bar. */
    public static final class CommandBarSpec {
        public String name;
        public boolean visible = true;
        public boolean autoFill = true;
        public List<ItemSpec> items = new ArrayList<>();
    }

    /** Standard command available on a form or table command bar. */
    public static final class StandardCommandSpec {
        public String name;
        public String title;
        public String picture;
        public String representation;
        public boolean important = true;
        public boolean defaultCommand;
        public boolean topFormCommandBar;
        public boolean createButton = true;
        public boolean userVisible = true;
    }

    /** Command bound to a button. */
    public static final class CommandBindingSpec {
        public String source;
        public String name;
        public String title;
        public String representation;
        public String picture;
        public String actionPurpose;
    }

    /** One option of a radio button group or tumbler. */
    public static final class ChoiceItemSpec {
        public final String title;

        public ChoiceItemSpec(String title) {
            this.title = title;
        }
    }

    /** Plain font flags read from a form item. */
    public static final class FontSpec {
        public boolean bold;
        public boolean italic;
        public boolean underline;
        public int height;
        public int scale;
        public String face;
    }

    /** Plain description of a form item (field, group, table, button, decoration, or addition). */
    public static final class ItemSpec {
        public String kind;
        public String itemType;
        public String name;
        public String title;
        public String writtenTitle;
        public String dataPath;
        public String valueKind;
        public boolean visible = true;
        public boolean enabled = true;
        public boolean readOnly;
        public String titleLocation = "Auto";
        public String tooltip;
        public String extendedTooltip;
        public boolean showExtendedTooltipButton;

        // Field / image / decoration sizing and controls
        public Integer width;
        public Integer minWidth;
        public Integer maxWidth;
        public Boolean autoMaxWidth;
        public Integer height;
        public Boolean horizontalStretch;
        public Boolean verticalStretch;
        public boolean multiLine;
        public boolean passwordMode;
        public boolean markRequiredComplete;
        public String inputHint;
        public boolean dropListButton;
        public boolean choiceButton;
        public boolean openButton;
        public boolean spinButton;
        public String picture;
        public String pictureSizeMode;
        public String nonselectedPictureText;
        public String checkBoxKind;
        public String radioButtonsType;
        public String editFormat;
        public String orientation;
        public Integer columnsCount;
        public List<ChoiceItemSpec> choiceItems = new ArrayList<>();
        public boolean hyperlink;
        public FontSpec font;

        // Table column properties
        public boolean showInHeader = true;
        public String headerPicture;
        public boolean cellHyperlink;
        public String autoWidthInTable;
        public String columnGrouping;

        // Button / popup properties
        public CommandBindingSpec command;
        public String buttonImportance;
        public boolean defaultButton;
        public String representation;
        public String locationInCommandBar;
        public boolean onlyInAllActions;

        // Group properties
        public String childrenGrouping;
        public String verticalSpacing;
        public boolean showTitle;
        public boolean showAsCard;
        public String groupRepresentation;

        // Table properties
        public String tableRepresentation;
        public String selectionMode;
        public boolean showHeader = true;
        public boolean showHorLines = true;
        public String commandBarLocation = "Auto";
        public Boolean showCommandBar;
        public boolean hasSearchStringInBar;
        public CommandBarSpec autoCommandBar;
        public List<StandardCommandSpec> standardCommands = new ArrayList<>();

        public List<ItemSpec> children = new ArrayList<>();
    }

    public static String standardCommandTitle(String name, String language) {
        if (name == null || name.isBlank()) {
            return "";
        }
        Map<String, String> map = isEnglish(language) ? STANDARD_COMMAND_TITLES_EN : STANDARD_COMMAND_TITLES_RU;
        String found = map.get(name);
        return found != null ? found : splitCamelCase(name);
    }

    public static String standardAttributeTitle(String name, String language) {
        if (name == null || name.isBlank()) {
            return "";
        }
        Map<String, String> map = isEnglish(language) ? STANDARD_ATTRIBUTE_TITLES_EN : STANDARD_ATTRIBUTE_TITLES_RU;
        return map.get(name);
    }

    public static String standardCommandPicture(String name) {
        return name == null ? null : STANDARD_COMMAND_PICTURES.get(name);
    }

    public static String splitCamelCase(String name) {
        if (name == null || name.isBlank()) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < name.length(); i++) {
            char ch = name.charAt(i);
            if (ch == '_') {
                sb.append(' ');
                continue;
            }
            if (i > 0 && Character.isUpperCase(ch)) {
                char prev = name.charAt(i - 1);
                boolean nextLower = (i + 1 < name.length()) && Character.isLowerCase(name.charAt(i + 1));
                if (Character.isLowerCase(prev) || Character.isDigit(prev) || (Character.isUpperCase(prev) && nextLower)) {
                    sb.append(' ');
                    sb.append(Character.toLowerCase(ch));
                    continue;
                }
            }
            sb.append(ch);
        }
        return sb.toString().trim();
    }

    private static boolean isEnglish(String lang) {
        return lang != null && lang.toLowerCase(Locale.ROOT).startsWith("en");
    }

    public static BuildResult build(FormSpec spec, boolean v85) {
        return build(spec, v85, DEFAULT_MAX_NODES);
    }

    public static BuildResult build(FormSpec spec, boolean v85, int maxNodes) {
        Builder builder = new Builder(spec, v85, maxNodes > 0 ? maxNodes : DEFAULT_MAX_NODES);
        return builder.build();
    }

    private static final class Builder {
        private final FormSpec spec;
        private final boolean v85;
        private final String language;
        private final int maxNodes;
        private int nodeCount;
        private boolean truncated;

        Builder(FormSpec spec, boolean v85, int maxNodes) {
            this.spec = spec == null ? new FormSpec() : spec;
            this.v85 = v85;
            this.language = (this.spec.languageCode == null || this.spec.languageCode.isBlank())
                    ? "ru" : this.spec.languageCode;
            this.maxNodes = maxNodes;
        }

        BuildResult build() {
            Map<String, Object> root = node("HippoLayForm");
            root.put("languageCode", language);
            if (spec.width > 0) {
                root.put("width", spec.width);
            }
            if (spec.height > 0) {
                root.put("height", spec.height);
            }
            List<Object> rootChildren = new ArrayList<>();
            Map<String, Object> topBar = null;
            Map<String, Object> bottomBar = null;

            boolean allowBar = !"None".equalsIgnoreCase(spec.commandBarLocation)
                    && !Boolean.FALSE.equals(spec.showCommandBar);
            if (allowBar) {
                if (v85) {
                    List<Object> topItems = new ArrayList<>();
                    List<Object> bottomItems = new ArrayList<>();
                    if (spec.topCommandBar != null && spec.topCommandBar.visible) {
                        appendCommandBarItems(spec.topCommandBar.items, topItems, new HashSet<>(), false);
                    }
                    if (spec.bottomCommandBar != null && spec.bottomCommandBar.visible) {
                        appendCommandBarItems(spec.bottomCommandBar.items, bottomItems, new HashSet<>(), false);
                    }
                    if (spec.autoCommandBar == null || spec.autoCommandBar.visible) {
                        List<Object> allAuto = buildCommandBarEntries(spec.autoCommandBar, spec.standardCommands, false, true);
                        if ("Bottom".equalsIgnoreCase(spec.commandBarLocation)) {
                            bottomItems.addAll(allAuto);
                        } else if ("Top".equalsIgnoreCase(spec.commandBarLocation)) {
                            topItems.addAll(allAuto);
                        } else {
                            partitionV85FormCommands(allAuto, topItems, bottomItems);
                        }
                    }
                    if (!topItems.isEmpty()) {
                        topBar = commandBarNode(barName(spec.autoCommandBar, "ФормаВерхняяКоманднаяПанель"),
                                "FormTop", topItems);
                    }
                    if (!bottomItems.isEmpty()) {
                        bottomBar = commandBarNode(barName(spec.bottomCommandBar, "ФормаНижняяКоманднаяПанель"),
                                "FormBottom", bottomItems);
                    }
                } else if (spec.autoCommandBar == null || spec.autoCommandBar.visible) {
                    List<Object> topItems = buildCommandBarEntries(spec.autoCommandBar, spec.standardCommands, false, true);
                    if (!topItems.isEmpty()) {
                        topBar = commandBarNode(barName(spec.autoCommandBar, "ФормаКоманднаяПанель"),
                                "FormTop", topItems);
                    }
                }
            }

            if (topBar != null) {
                rootChildren.add(topBar);
            }

            Map<String, Object> scrl = node("HippoLayPanel");
            scrl.put("name", "$scrl");
            List<Object> bodyChildren = buildItems(spec.items, false, false);
            if (isHorizontalGrouping(spec.childrenGrouping) && !bodyChildren.isEmpty()) {
                Map<String, Object> wrap = node("HippoLayLogicGroup");
                wrap.put("name", "$formHorizontal");
                wrap.put("childrenGrouping", normalizeGrouping(spec.childrenGrouping));
                wrap.put("children", bodyChildren);
                scrl.put("children", List.of(wrap));
            } else {
                scrl.put("children", bodyChildren);
            }
            rootChildren.add(scrl);

            if (bottomBar != null) {
                rootChildren.add(bottomBar);
            }
            root.put("children", rootChildren);
            return new BuildResult(root, truncated);
        }

        private void partitionV85FormCommands(List<Object> entries, List<Object> top, List<Object> bottom) {
            for (Object entry : entries) {
                if (!(entry instanceof Map<?, ?> map)) {
                    continue;
                }
                if (isV85BottomCommand(map)) {
                    bottom.add(entry);
                } else {
                    top.add(entry);
                }
            }
        }

        @SuppressWarnings("unchecked")
        private boolean isV85BottomCommand(Map<?, ?> entry) {
            if (!"HippoLayCommand".equals(entry.get("_c"))) {
                return false;
            }
            if ("InAdditionalSubmenu".equals(entry.get("locationInCommandBar"))) {
                return false;
            }
            if (Boolean.TRUE.equals(entry.get("defaultButton"))) {
                return true;
            }
            if ("Main".equals(entry.get("importance"))) {
                return true;
            }
            Object fme = entry.get("formModelElement");
            if (fme instanceof Map<?, ?> model) {
                Object cmdObj = model.get("command");
                if (cmdObj instanceof Map<?, ?> cmd) {
                    if ("Finish".equalsIgnoreCase(str(cmd.get("actionPurpose")))) {
                        return true;
                    }
                    if ("standard".equals(cmd.get("source"))) {
                        String name = str(cmd.get("name"));
                        if (name != null && BOTTOM_STANDARD_COMMANDS.contains(name)) {
                            return true;
                        }
                    }
                }
            }
            return false;
        }

        private List<Object> buildCommandBarEntries(CommandBarSpec bar, List<StandardCommandSpec> standardCommands,
                boolean ancestorDisabled, boolean isFormBar) {
            List<Object> out = new ArrayList<>();
            Set<String> boundStandard = new HashSet<>();
            if (bar != null && bar.items != null) {
                appendCommandBarItems(bar.items, out, boundStandard, ancestorDisabled);
            }
            boolean autoFill = bar == null || bar.autoFill;
            if (autoFill && standardCommands != null) {
                String prefix = (bar != null && bar.name != null && !bar.name.isBlank()) ? bar.name : "AutoBar";
                for (StandardCommandSpec std : standardCommands) {
                    if (std == null || std.name == null || std.name.isBlank() || !std.userVisible) {
                        continue;
                    }
                    if (isFormBar && DIALOG_ONLY_FORM_COMMANDS.contains(std.name)) {
                        continue;
                    }
                    if (boundStandard.contains(std.name)) {
                        continue;
                    }
                    Map<String, Object> cmdNode = standardCommandNode(prefix, std, ancestorDisabled);
                    if (cmdNode != null) {
                        out.add(cmdNode);
                    }
                }
            }
            return out;
        }

        private void appendCommandBarItems(List<ItemSpec> items, List<Object> out, Set<String> boundStandard,
                boolean ancestorDisabled) {
            if (items == null) {
                return;
            }
            for (ItemSpec item : items) {
                if (item == null || truncated) {
                    continue;
                }
                boolean disabled = ancestorDisabled || !item.enabled;
                if ("Button".equals(item.kind)) {
                    if (item.command != null && "standard".equals(item.command.source) && item.command.name != null) {
                        boundStandard.add(item.command.name);
                    }
                    Map<String, Object> cmd = commandButtonNode(item, disabled);
                    if (cmd != null) {
                        out.add(cmd);
                    }
                } else if ("FormGroup".equals(item.kind)) {
                    if ("Popup".equalsIgnoreCase(item.itemType)) {
                        Map<String, Object> sub = submenuNode(item, boundStandard, disabled);
                        if (sub != null) {
                            out.add(sub);
                        }
                    } else if ("ButtonGroup".equalsIgnoreCase(item.itemType) || "CommandBar".equalsIgnoreCase(item.itemType)) {
                        if (!item.visible) {
                            continue;
                        }
                        int before = out.size();
                        if (before > 0 && !isSeparator(out.get(before - 1))) {
                            Map<String, Object> sep = node("HippoLayMenuSeparator");
                            if (sep != null) {
                                out.add(sep);
                            }
                        }
                        appendCommandBarItems(item.children, out, boundStandard, disabled);
                        if (out.size() == before + 1 && isSeparator(out.get(before))) {
                            out.remove(before);
                        }
                    }
                } else if ("Addition".equals(item.kind) && "SearchStringAddition".equalsIgnoreCase(item.itemType)) {
                    Map<String, Object> search = node("HippoLayEdit");
                    if (search != null) {
                        search.put("name", nonEmpty(item.name, "СтрокаПоиска"));
                        search.put("logFormElementName", nonEmpty(item.name, "СтрокаПоиска"));
                        if (!item.visible) {
                            search.put("visible", false);
                        }
                        out.add(search);
                    }
                }
            }
        }

        private Map<String, Object> commandBarNode(String name, String location, List<Object> entries) {
            Map<String, Object> bar = node("HippoLayCommandBar");
            if (bar == null) {
                return null;
            }
            bar.put("name", name);
            bar.put("logFormElementName", name);
            if (location != null) {
                bar.put("location", location);
            }
            bar.put("children", entries);
            return bar;
        }

        private Map<String, Object> standardCommandNode(String prefix, StandardCommandSpec std, boolean disabled) {
            Map<String, Object> cmd = node("HippoLayCommand");
            if (cmd == null) {
                return null;
            }
            String nodeName = prefix + std.name;
            cmd.put("name", nodeName);
            cmd.put("logFormElementName", nodeName);
            String title = nonEmpty(std.title, standardCommandTitle(std.name, language));
            cmd.put("title", title);
            String pic = nonEmpty(std.picture, standardCommandPicture(std.name));
            if (pic != null) {
                cmd.put("picture", pic);
            }
            String rep = normalizeRepresentation(std.representation);
            if (rep != null) {
                cmd.put("representation", rep);
            }
            cmd.put("important", std.important);
            cmd.put("locationInCommandBar", std.important ? "InCommandBar" : "InAdditionalSubmenu");
            if (std.defaultCommand) {
                cmd.put("defaultButton", true);
                cmd.put("importance", "Main");
            }
            if (disabled) {
                cmd.put("enabled", false);
            }
            Map<String, Object> binding = new LinkedHashMap<>();
            binding.put("source", "standard");
            binding.put("name", std.name);
            Map<String, Object> fme = new LinkedHashMap<>();
            fme.put("_ref", "Button");
            fme.put("name", nodeName);
            fme.put("generated", true);
            fme.put("command", binding);
            cmd.put("formModelElement", fme);
            return cmd;
        }

        private Map<String, Object> commandButtonNode(ItemSpec item, boolean disabled) {
            Map<String, Object> cmd = node("HippoLayCommand");
            if (cmd == null) {
                return null;
            }
            cmd.put("name", item.name);
            cmd.put("logFormElementName", item.name);
            if (!item.visible) {
                cmd.put("visible", false);
            }
            if (disabled) {
                cmd.put("enabled", false);
            }
            String title = resolveButtonTitle(item);
            cmd.put("title", title);
            String pic = item.picture;
            if (pic == null && item.command != null) {
                pic = item.command.picture;
                if (pic == null && "standard".equals(item.command.source)) {
                    pic = standardCommandPicture(item.command.name);
                }
            }
            if (pic != null) {
                cmd.put("picture", pic);
            }
            String rep = normalizeRepresentation(item.representation);
            if (rep == null && item.command != null) {
                rep = normalizeRepresentation(item.command.representation);
            }
            if (rep != null) {
                cmd.put("representation", rep);
            }
            String loc = item.onlyInAllActions ? "InAdditionalSubmenu" : item.locationInCommandBar;
            if (loc == null || loc.isBlank() || "Auto".equalsIgnoreCase(loc)) {
                loc = "InCommandBar";
            }
            cmd.put("locationInCommandBar", loc);
            if (item.defaultButton) {
                cmd.put("defaultButton", true);
            }
            String importance = normalizeButtonImportance(item.buttonImportance);
            if (importance != null) {
                cmd.put("importance", importance);
            } else if (item.defaultButton) {
                cmd.put("importance", "Main");
            }
            cmd.put("formModelElement", buttonModelElement(item, disabled));
            return cmd;
        }

        private Map<String, Object> submenuNode(ItemSpec item, Set<String> boundStandard, boolean disabled) {
            Map<String, Object> sub = node("HippoLaySubMenu");
            if (sub == null) {
                return null;
            }
            sub.put("name", item.name);
            sub.put("logFormElementName", item.name);
            if (!item.visible) {
                sub.put("visible", false);
            }
            if (disabled) {
                sub.put("enabled", false);
            }
            sub.put("title", nonEmpty(item.title, splitCamelCase(item.name)));
            if (item.picture != null) {
                sub.put("picture", item.picture);
            }
            String rep = normalizeRepresentation(item.representation);
            if (rep != null) {
                sub.put("representation", rep);
            }
            sub.put("locationInCommandBar", "InCommandBar");
            Map<String, Object> fme = new LinkedHashMap<>();
            fme.put("_ref", "FormGroup");
            fme.put("name", item.name);
            if (item.writtenTitle != null) {
                fme.put("title", item.writtenTitle);
            }
            if (disabled) {
                fme.put("enabled", false);
            }
            sub.put("formModelElement", fme);
            List<Object> kids = new ArrayList<>();
            appendCommandBarItems(item.children, kids, boundStandard, disabled);
            sub.put("children", kids);
            return sub;
        }

        private List<Object> buildItems(List<ItemSpec> items, boolean ancestorReadOnly, boolean ancestorDisabled) {
            List<Object> out = new ArrayList<>();
            if (items == null) {
                return out;
            }
            for (ItemSpec item : items) {
                if (item == null || truncated) {
                    continue;
                }
                Map<String, Object> built = buildItem(item, ancestorReadOnly, ancestorDisabled);
                if (built != null) {
                    out.add(built);
                }
            }
            return out;
        }

        private Map<String, Object> buildItem(ItemSpec item, boolean ancestorReadOnly, boolean ancestorDisabled) {
            if ("FormField".equals(item.kind)) {
                return buildField(item, ancestorReadOnly, ancestorDisabled);
            }
            if ("FormGroup".equals(item.kind)) {
                return buildGroup(item, ancestorReadOnly, ancestorDisabled);
            }
            if ("Table".equals(item.kind)) {
                return buildTable(item, ancestorReadOnly, ancestorDisabled);
            }
            if ("Button".equals(item.kind)) {
                return buildFormButton(item, ancestorDisabled);
            }
            if ("Decoration".equals(item.kind)) {
                return buildDecoration(item, ancestorDisabled);
            }
            if ("Addition".equals(item.kind)) {
                return buildAddition(item);
            }
            return null;
        }

        private Map<String, Object> buildGroup(ItemSpec item, boolean ancestorReadOnly, boolean ancestorDisabled) {
            String type = item.itemType == null ? "UsualGroup" : item.itemType;
            boolean readOnly = ancestorReadOnly || item.readOnly;
            boolean disabled = ancestorDisabled || !item.enabled;
            if ("Pages".equalsIgnoreCase(type)) {
                return buildPages(item, readOnly, disabled);
            }
            if ("Page".equalsIgnoreCase(type)) {
                return buildPage(item, readOnly, disabled);
            }
            if ("CommandBar".equalsIgnoreCase(type)) {
                if (!item.visible) {
                    Map<String, Object> hidden = commandBarNode(item.name, null, Collections.emptyList());
                    if (hidden != null) {
                        hidden.put("visible", false);
                    }
                    return hidden;
                }
                List<Object> entries = new ArrayList<>();
                appendCommandBarItems(item.children, entries, new HashSet<>(), disabled);
                return commandBarNode(item.name, null, entries);
            }
            if ("Popup".equalsIgnoreCase(type)) {
                return submenuNode(item, new HashSet<>(), disabled);
            }
            if ("ContextMenu".equalsIgnoreCase(type)
                    || "SelectedItemsActionsPanel".equalsIgnoreCase(type)
                    || "RowActionsPanel".equalsIgnoreCase(type)
                    || "AutoCommandBar".equalsIgnoreCase(type)) {
                return null;
            }
            // UsualGroup or ButtonGroup outside a command bar
            Map<String, Object> grp = node("HippoLayLogicGroup");
            if (grp == null) {
                return null;
            }
            grp.put("name", item.name);
            grp.put("logFormElementName", item.name);
            if (!item.visible) {
                grp.put("visible", false);
            }
            if (disabled) {
                grp.put("enabled", false);
            }
            String grouping = "ButtonGroup".equalsIgnoreCase(type)
                    ? "Horizontal"
                    : normalizeGrouping(item.childrenGrouping);
            grp.put("childrenGrouping", grouping);
            String spacing = normalizeSpacing(item.verticalSpacing);
            if (spacing != null) {
                grp.put("verticalSpacing", spacing);
            }
            boolean card = item.showAsCard || (v85 && isCardRepresentation(item.groupRepresentation));
            if (card) {
                grp.put("showAsCard", true);
            }
            if (item.groupRepresentation != null && !item.groupRepresentation.isBlank()
                    && !"Auto".equalsIgnoreCase(item.groupRepresentation)) {
                grp.put("representation", item.groupRepresentation);
            }
            boolean hasTitle = item.title != null && !item.title.isBlank();
            boolean showTitle = item.showTitle && (hasTitle || "NoneBigTitle".equalsIgnoreCase(item.groupRepresentation));
            if (showTitle) {
                grp.put("showTitle", true);
            }
            grp.put("formModelElement", groupModelElement(item, disabled));
            List<Object> kids = new ArrayList<>();
            if (showTitle) {
                Map<String, Object> titleNode = node("HippoLayStaticText");
                if (titleNode != null) {
                    titleNode.put("name", item.name + "#title");
                    titleNode.put("logFormElementName", item.name);
                    if (hasTitle) {
                        titleNode.put("title", item.title);
                    }
                    kids.add(titleNode);
                }
            }
            List<Object> builtChildren = buildItems(item.children, readOnly, disabled);
            applyGroupStretch(grp, item, builtChildren);
            kids.addAll(builtChildren);
            grp.put("children", kids);
            return grp;
        }

        private Map<String, Object> buildPages(ItemSpec item, boolean readOnly, boolean disabled) {
            Map<String, Object> pages = node("HippoLayPages");
            if (pages == null) {
                return null;
            }
            pages.put("name", item.name);
            pages.put("logFormElementName", item.name);
            if (!item.visible) {
                pages.put("visible", false);
            }
            if (disabled) {
                pages.put("enabled", false);
            }
            if (item.groupRepresentation != null && !item.groupRepresentation.isBlank()
                    && !"Auto".equalsIgnoreCase(item.groupRepresentation)) {
                pages.put("representation", item.groupRepresentation);
            }
            pages.put("formModelElement", groupModelElement(item, disabled));
            List<Object> kids = new ArrayList<>();
            for (ItemSpec child : item.children) {
                if (child != null && "FormGroup".equals(child.kind) && "Page".equalsIgnoreCase(child.itemType)) {
                    Map<String, Object> pageNode = buildPage(child, readOnly, disabled);
                    if (pageNode != null) {
                        kids.add(pageNode);
                    }
                }
            }
            pages.put("children", kids);
            Map<String, Object> rich = node("HippoLayFormRichElement");
            if (rich == null) {
                return pages;
            }
            rich.put("name", item.name + "#richGroup");
            rich.put("logFormElementName", item.name);
            rich.put("titlePlacement", "None");
            rich.put("stretchableMode", "Any");
            if (!item.visible) {
                rich.put("visible", false);
            }
            rich.put("children", List.of(pages));
            return rich;
        }

        private Map<String, Object> buildPage(ItemSpec item, boolean ancestorReadOnly, boolean ancestorDisabled) {
            Map<String, Object> page = node("HippoLayPage");
            if (page == null) {
                return null;
            }
            boolean readOnly = ancestorReadOnly || item.readOnly;
            boolean disabled = ancestorDisabled || !item.enabled;
            page.put("name", item.name);
            page.put("logFormElementName", item.name);
            page.put("title", nonEmpty(item.title, splitCamelCase(item.name)));
            if (!item.visible) {
                page.put("visible", false);
            }
            if (disabled) {
                page.put("enabled", false);
            }
            page.put("formModelElement", groupModelElement(item, disabled));

            Map<String, Object> content = node("HippoLayLogicGroup");
            if (content == null) {
                page.put("children", Collections.emptyList());
                return page;
            }
            content.put("name", item.name + "#content");
            content.put("logFormElementName", item.name);
            content.put("role", "PageContentRole");
            content.put("childrenGrouping", normalizeGrouping(item.childrenGrouping));
            String spacing = normalizeSpacing(item.verticalSpacing);
            if (spacing != null) {
                content.put("verticalSpacing", spacing);
            }
            List<Object> builtChildren = buildItems(item.children, readOnly, disabled);
            applyGroupStretch(content, item, builtChildren);
            content.put("children", builtChildren);

            if (item.extendedTooltip != null && !item.extendedTooltip.isBlank()) {
                Map<String, Object> rich = node("HippoLayFormRichElement");
                if (rich != null) {
                    rich.put("name", item.name + "#richGroup");
                    rich.put("logFormElementName", item.name);
                    rich.put("titlePlacement", "None");
                    List<Object> richKids = new ArrayList<>();
                    richKids.add(content);
                    Map<String, Object> tip = extTooltipNode(item.name, item.extendedTooltip);
                    if (tip != null) {
                        richKids.add(tip);
                    }
                    rich.put("children", richKids);
                    page.put("children", List.of(rich));
                    return page;
                }
            }
            page.put("children", List.of(content));
            return page;
        }

        private Map<String, Object> buildField(ItemSpec item, boolean ancestorReadOnly, boolean ancestorDisabled) {
            String type = item.itemType == null ? "InputField" : item.itemType;
            boolean disabled = ancestorDisabled || !item.enabled;
            Map<String, Object> fme = fieldModelElement(item, disabled);
            Map<String, Object> control;
            String defaultStretch = "Hor";
            if ("CheckBoxField".equalsIgnoreCase(type)) {
                control = buildCheckBoxControl(item, fme, ancestorDisabled);
                defaultStretch = "None";
            } else if ("RadioButtonField".equalsIgnoreCase(type)) {
                control = buildRadioControl(item, fme, disabled);
                defaultStretch = "None";
            } else if ("LabelField".equalsIgnoreCase(type)) {
                control = buildLabelFieldControl(item, fme, disabled);
                defaultStretch = "None";
            } else if ("PictureField".equalsIgnoreCase(type)) {
                control = buildImageControl(item, fme, disabled);
                defaultStretch = "Any";
            } else {
                control = buildEditControl(item, type, fme, ancestorReadOnly, ancestorDisabled);
                defaultStretch = str(control == null ? null : control.get("stretchableMode"));
            }
            if (control == null) {
                return null;
            }
            String titleLoc = normalizeTitleLocation(item.titleLocation, "CheckBoxField".equalsIgnoreCase(type));
            Map<String, Object> rich = node("HippoLayFormRichElement");
            if (rich == null) {
                return control;
            }
            rich.put("name", item.name + "#richGroup");
            rich.put("logFormElementName", item.name);
            rich.put("titlePlacement", titleLoc);
            if (!item.visible) {
                rich.put("visible", false);
            }
            if (defaultStretch != null && !"None".equals(defaultStretch)) {
                rich.put("stretchableMode", defaultStretch);
            }
            List<Object> richKids = new ArrayList<>();
            if (!"None".equals(titleLoc) && item.title != null && !item.title.isBlank()) {
                Map<String, Object> caption = node("HippoLayStaticText");
                if (caption != null) {
                    caption.put("name", item.name + "#title");
                    caption.put("logFormElementName", item.name);
                    caption.put("title", item.title);
                    caption.put("formModelElement", fme);
                    richKids.add(caption);
                }
            }
            richKids.add(control);
            if (item.showExtendedTooltipButton && item.extendedTooltip != null && !item.extendedTooltip.isBlank()) {
                Map<String, Object> tip = extTooltipNode(item.name, item.extendedTooltip);
                if (tip != null) {
                    richKids.add(tip);
                }
            }
            rich.put("children", richKids);
            return rich;
        }

        private Map<String, Object> buildEditControl(ItemSpec item, String fieldType, Map<String, Object> fme,
                boolean ancestorReadOnly, boolean ancestorDisabled) {
            Map<String, Object> edit = node("HippoLayEdit");
            if (edit == null) {
                return null;
            }
            edit.put("name", item.name);
            edit.put("logFormElementName", item.name);
            if (!item.visible) {
                edit.put("visible", false);
            }
            if (!item.enabled) {
                edit.put("enabled", false);
            }
            if (ancestorDisabled) {
                edit.put("groupEnabled", false);
            }
            if (item.readOnly) {
                edit.put("readOnly", true);
            }
            if (ancestorReadOnly) {
                edit.put("groupReadOnly", true);
            }
            boolean docField = "TextDocumentField".equalsIgnoreCase(fieldType)
                    || "FormattedDocumentField".equalsIgnoreCase(fieldType)
                    || "HTMLDocumentField".equalsIgnoreCase(fieldType)
                    || "SpreadsheetDocumentField".equalsIgnoreCase(fieldType);
            int height = item.height != null && item.height > 0 ? item.height
                    : docField ? 5 : (item.multiLine ? 3 : 1);
            edit.put("height", height);
            if (item.width != null && item.width > 0) {
                edit.put("width", item.width);
            }
            if (item.minWidth != null && item.minWidth > 0) {
                edit.put("minWidth", item.minWidth);
            }
            if (item.maxWidth != null && item.maxWidth > 0) {
                edit.put("maxWidth", item.maxWidth);
            }
            if (item.autoMaxWidth != null) {
                edit.put("autoMaxWidth", item.autoMaxWidth);
            }
            boolean defaultHor = true;
            boolean defaultVer = item.multiLine || docField || height > 1;
            String stretch = stretchMode(item.horizontalStretch, item.verticalStretch, defaultHor, defaultVer);
            if (stretch != null) {
                edit.put("stretchableMode", stretch);
            }
            if (item.passwordMode) {
                edit.put("passwordMode", true);
            }
            if (item.markRequiredComplete) {
                edit.put("markRequiredComplete", true);
            }
            if (item.inputHint != null && !item.inputHint.isBlank()) {
                edit.put("inputHint", item.inputHint);
            }
            if (item.dropListButton) {
                edit.put("dropListButton", true);
            }
            if (item.choiceButton) {
                edit.put("choiceButton", true);
            }
            if (item.openButton) {
                edit.put("openButton", true);
            }
            if (item.spinButton) {
                edit.put("spinButton", true);
            }
            if (item.picture != null && !item.picture.isBlank()) {
                edit.put("picture", item.picture);
            }
            edit.put("formModelElement", fme);
            return edit;
        }

        private Map<String, Object> buildCheckBoxControl(ItemSpec item, Map<String, Object> fme,
                boolean ancestorDisabled) {
            if ("Tumbler".equalsIgnoreCase(item.checkBoxKind)) {
                Map<String, Object> tumbler = node("HippoLayTumbler");
                if (tumbler == null) {
                    return null;
                }
                tumbler.put("name", item.name);
                tumbler.put("logFormElementName", item.name);
                if (!item.visible) {
                    tumbler.put("visible", false);
                }
                if (!item.enabled || ancestorDisabled) {
                    tumbler.put("enabled", false);
                }
                tumbler.put("items", booleanTumblerItems(item.editFormat));
                tumbler.put("formModelElement", fme);
                return tumbler;
            }
            String cls = "Switcher".equalsIgnoreCase(item.checkBoxKind) ? "HippoLaySwitcher" : "HippoLayCheckBox";
            Map<String, Object> chk = node(cls);
            if (chk == null) {
                return null;
            }
            chk.put("name", item.name);
            chk.put("logFormElementName", item.name);
            if (!item.visible) {
                chk.put("visible", false);
            }
            if (!item.enabled) {
                chk.put("enabled", false);
            }
            if (ancestorDisabled) {
                chk.put("groupEnabled", false);
            }
            chk.put("formModelElement", fme);
            return chk;
        }

        private List<Object> booleanTumblerItems(String editFormat) {
            String trueLabel = isEnglish(language) ? "Yes" : "Да";
            String falseLabel = isEnglish(language) ? "No" : "Нет";
            if (editFormat != null && !editFormat.isBlank()) {
                Matcher bt = BOOL_TRUE_FORMAT.matcher(editFormat);
                if (bt.find()) {
                    trueLabel = stripQuotes(bt.group(1));
                }
                Matcher bf = BOOL_FALSE_FORMAT.matcher(editFormat);
                if (bf.find()) {
                    falseLabel = stripQuotes(bf.group(1));
                }
            }
            Map<String, Object> first = new LinkedHashMap<>();
            first.put("title", trueLabel);
            Map<String, Object> second = new LinkedHashMap<>();
            second.put("title", falseLabel);
            return List.of(first, second);
        }

        private Map<String, Object> buildRadioControl(ItemSpec item, Map<String, Object> fme, boolean disabled) {
            boolean isTumbler = "Tumbler".equalsIgnoreCase(item.radioButtonsType);
            Map<String, Object> ctrl = node(isTumbler ? "HippoLayTumbler" : "HippoLayRadioGroup");
            if (ctrl == null) {
                return null;
            }
            ctrl.put("name", item.name);
            ctrl.put("logFormElementName", item.name);
            if (!item.visible) {
                ctrl.put("visible", false);
            }
            if (disabled) {
                ctrl.put("enabled", false);
            }
            if (item.columnsCount != null && item.columnsCount > 0) {
                ctrl.put("columnsCount", item.columnsCount);
            }
            if (!isTumbler) {
                boolean horizontal = "Horizontal".equalsIgnoreCase(item.orientation)
                        || (item.columnsCount != null && item.columnsCount > 1
                                && !"Vertical".equalsIgnoreCase(item.orientation));
                ctrl.put("orientation", horizontal ? "Horizontal" : "Vertical");
            }
            List<Object> entries = new ArrayList<>();
            if (item.choiceItems != null) {
                for (ChoiceItemSpec choice : item.choiceItems) {
                    if (choice != null) {
                        Map<String, Object> c = new LinkedHashMap<>();
                        c.put("title", choice.title == null ? "" : choice.title);
                        entries.add(c);
                    }
                }
            }
            ctrl.put("items", entries);
            ctrl.put("formModelElement", fme);
            return ctrl;
        }

        private Map<String, Object> buildLabelFieldControl(ItemSpec item, Map<String, Object> fme, boolean disabled) {
            Map<String, Object> lbl = node("HippoLayStaticText");
            if (lbl == null) {
                return null;
            }
            lbl.put("name", item.name);
            lbl.put("logFormElementName", item.name);
            lbl.put("title", "");
            if (!item.visible) {
                lbl.put("visible", false);
            }
            if (disabled) {
                lbl.put("enabled", false);
            }
            if (item.hyperlink) {
                lbl.put("hyperlink", true);
            }
            if (item.minWidth != null && item.minWidth > 0) {
                lbl.put("minWidth", item.minWidth);
            }
            if (item.maxWidth != null && item.maxWidth > 0) {
                lbl.put("maxWidth", item.maxWidth);
            }
            if (item.autoMaxWidth != null) {
                lbl.put("autoMaxWidth", item.autoMaxWidth);
            }
            Map<String, Object> fontMap = fontMap(item.font);
            if (fontMap != null) {
                lbl.put("font", fontMap);
            }
            lbl.put("formModelElement", fme);
            return lbl;
        }

        private Map<String, Object> buildImageControl(ItemSpec item, Map<String, Object> fme, boolean disabled) {
            Map<String, Object> img = node("HippoLayImage");
            if (img == null) {
                return null;
            }
            img.put("name", item.name);
            img.put("logFormElementName", item.name);
            if (!item.visible) {
                img.put("visible", false);
            }
            if (disabled) {
                img.put("enabled", false);
            }
            if (item.width != null && item.width > 0) {
                img.put("width", item.width);
            }
            if (item.height != null && item.height > 0) {
                img.put("height", item.height);
            }
            if (item.pictureSizeMode != null && !item.pictureSizeMode.isBlank()) {
                img.put("pictureSizeMode", item.pictureSizeMode);
            }
            if (item.nonselectedPictureText != null && !item.nonselectedPictureText.isBlank()) {
                img.put("nonselectedPictureText", item.nonselectedPictureText);
            }
            String stretch = stretchMode(item.horizontalStretch, item.verticalStretch, false, false);
            if (stretch != null) {
                img.put("stretchableMode", stretch);
            }
            img.put("formModelElement", fme);
            return img;
        }

        private Map<String, Object> buildTable(ItemSpec item, boolean ancestorReadOnly, boolean ancestorDisabled) {
            boolean disabled = ancestorDisabled || !item.enabled;
            boolean readOnly = ancestorReadOnly || item.readOnly;
            Map<String, Object> fme = new LinkedHashMap<>();
            fme.put("_ref", "Table");
            fme.put("name", item.name);
            if (item.dataPath != null && !item.dataPath.isBlank()) {
                fme.put("dataPath", item.dataPath);
            }
            if (item.writtenTitle != null && !item.writtenTitle.isBlank()) {
                fme.put("title", item.writtenTitle);
            }
            if (disabled) {
                fme.put("enabled", false);
            }

            Map<String, Object> grid = node("HippoLayTable");
            if (grid == null) {
                return null;
            }
            grid.put("name", item.name);
            grid.put("logFormElementName", item.name);
            if (!item.visible) {
                grid.put("visible", false);
            }
            if (disabled) {
                grid.put("enabled", false);
            }
            if (readOnly) {
                grid.put("readOnly", true);
            }
            if (item.width != null && item.width > 0) {
                grid.put("width", item.width);
            }
            grid.put("height", item.height != null && item.height > 0 ? item.height : 3);
            String stretch = stretchMode(item.horizontalStretch, item.verticalStretch, true, true);
            grid.put("stretchableMode", stretch == null ? "Any" : stretch);
            if (item.tableRepresentation != null && !item.tableRepresentation.isBlank()) {
                grid.put("representation", item.tableRepresentation);
            }
            if (item.selectionMode != null && !item.selectionMode.isBlank()) {
                grid.put("rowsSelectionMode", item.selectionMode);
            }
            if (!item.showHeader) {
                grid.put("showHeader", false);
            }
            if (!item.showHorLines) {
                grid.put("showHorLines", false);
            }
            grid.put("formModelElement", fme);
            grid.put("children", buildTableChildren(item.children, disabled));

            List<Object> groupKids = new ArrayList<>();
            boolean allowBar = !"None".equalsIgnoreCase(item.commandBarLocation)
                    && !Boolean.FALSE.equals(item.showCommandBar)
                    && (item.autoCommandBar == null || item.autoCommandBar.visible);
            if (allowBar) {
                List<Object> barItems = buildCommandBarEntries(item.autoCommandBar, item.standardCommands, disabled, false);
                if (item.hasSearchStringInBar && !hasSearchEdit(barItems)) {
                    Map<String, Object> search = node("HippoLayEdit");
                    if (search != null) {
                        String sName = item.name + "СтрокаПоиска";
                        search.put("name", sName);
                        search.put("logFormElementName", sName);
                        barItems.add(search);
                    }
                }
                if (!barItems.isEmpty()) {
                    String barName = barName(item.autoCommandBar, item.name + "КоманднаяПанель");
                    Map<String, Object> barNode = commandBarNode(barName, null, barItems);
                    if (barNode != null) {
                        groupKids.add(barNode);
                    }
                }
            }
            groupKids.add(grid);

            Map<String, Object> tableGroup = node("HippoLayLogicGroup");
            if (tableGroup == null) {
                return grid;
            }
            tableGroup.put("name", item.name + "#group");
            tableGroup.put("logFormElementName", item.name);
            tableGroup.put("role", "TableGroupRole");
            tableGroup.put("horStretchable", true);
            if (!item.visible) {
                tableGroup.put("visible", false);
            }
            tableGroup.put("children", groupKids);

            Map<String, Object> rich = node("HippoLayFormRichElement");
            if (rich == null) {
                return tableGroup;
            }
            String titleLoc = item.titleLocation == null || item.titleLocation.isBlank()
                    ? "None" : item.titleLocation;
            rich.put("name", item.name + "#richGroup");
            rich.put("logFormElementName", item.name);
            rich.put("titlePlacement", titleLoc);
            rich.put("stretchableMode", stretch == null ? "Any" : stretch);
            if (!item.visible) {
                rich.put("visible", false);
            }
            List<Object> richKids = new ArrayList<>();
            if (!"None".equalsIgnoreCase(titleLoc) && item.title != null && !item.title.isBlank()) {
                Map<String, Object> caption = node("HippoLayStaticText");
                if (caption != null) {
                    caption.put("name", item.name + "#title");
                    caption.put("logFormElementName", item.name);
                    caption.put("title", item.title);
                    caption.put("formModelElement", fme);
                    richKids.add(caption);
                }
            }
            richKids.add(tableGroup);
            if (item.showExtendedTooltipButton && item.extendedTooltip != null && !item.extendedTooltip.isBlank()) {
                Map<String, Object> tip = extTooltipNode(item.name, item.extendedTooltip);
                if (tip != null) {
                    richKids.add(tip);
                }
            }
            rich.put("children", richKids);
            return rich;
        }

        private List<Object> buildTableChildren(List<ItemSpec> items, boolean ancestorDisabled) {
            List<Object> out = new ArrayList<>();
            if (items == null) {
                return out;
            }
            for (ItemSpec child : items) {
                if (child == null || truncated) {
                    continue;
                }
                if ("FormGroup".equals(child.kind) && "ColumnGroup".equalsIgnoreCase(child.itemType)) {
                    Map<String, Object> colGrp = buildTableColumnGroup(child, ancestorDisabled);
                    if (colGrp != null) {
                        out.add(colGrp);
                    }
                } else if ("FormField".equals(child.kind)) {
                    Map<String, Object> col = buildTableColumn(child, ancestorDisabled);
                    if (col != null) {
                        out.add(col);
                    }
                }
            }
            return out;
        }

        private Map<String, Object> buildTableColumnGroup(ItemSpec item, boolean ancestorDisabled) {
            Map<String, Object> grp = node("HippoLayTableColumnsGroup");
            if (grp == null) {
                return null;
            }
            boolean disabled = ancestorDisabled || !item.enabled;
            grp.put("name", item.name);
            grp.put("logFormElementName", item.name);
            if (!item.visible) {
                grp.put("visible", false);
            }
            if (item.title != null && !item.title.isBlank()) {
                grp.put("title", item.title);
            }
            grp.put("grouping", nonEmpty(item.columnGrouping, "Horizontal"));
            grp.put("showInHeader", item.showInHeader);
            grp.put("children", buildTableChildren(item.children, disabled));
            return grp;
        }

        private Map<String, Object> buildTableColumn(ItemSpec item, boolean ancestorDisabled) {
            Map<String, Object> col = node("HippoLayTableColumn");
            if (col == null) {
                return null;
            }
            boolean disabled = ancestorDisabled || !item.enabled;
            col.put("name", item.name);
            col.put("logFormElementName", item.name);
            if (!item.visible) {
                col.put("visible", false);
                col.put("invisible", true);
            }
            if (disabled) {
                col.put("enabled", false);
            }
            if (item.title != null && !item.title.isBlank()) {
                col.put("title", item.title);
            }
            if (item.tooltip != null && !item.tooltip.isBlank()) {
                col.put("tooltip", item.tooltip);
            }
            if (!item.showInHeader) {
                col.put("showInHeader", false);
            }
            if (item.headerPicture != null && !item.headerPicture.isBlank()) {
                col.put("headerPicture", item.headerPicture);
                if (item.title != null && !item.title.isBlank()) {
                    col.put("invisibleTitle", item.title);
                }
            }
            String mode = tableColumnMode(item.itemType);
            if (mode != null) {
                col.put("columnMode", mode);
            }
            if (item.cellHyperlink) {
                col.put("cellHyperlink", true);
            }
            if (item.width != null && item.width > 0) {
                col.put("width", item.width);
            }
            if (item.maxWidth != null && item.maxWidth > 0) {
                col.put("maxWidth", item.maxWidth);
            }
            if (item.autoMaxWidth != null) {
                col.put("autoMaxWidth", item.autoMaxWidth);
            }
            if (item.autoWidthInTable != null && !item.autoWidthInTable.isBlank()
                    && !"Auto".equalsIgnoreCase(item.autoWidthInTable)) {
                col.put("autoWidthInTable", item.autoWidthInTable);
            }
            boolean defaultHor = !"Check".equals(mode) && !"Image".equals(mode);
            String stretch = stretchMode(item.horizontalStretch, null, defaultHor, false);
            if (stretch != null) {
                col.put("stretchableMode", stretch);
            }
            if (item.spinButton) {
                col.put("spinButton", true);
            }
            col.put("formModelElement", fieldModelElement(item, disabled));
            return col;
        }

        private Map<String, Object> buildFormButton(ItemSpec item, boolean ancestorDisabled) {
            Map<String, Object> btn = node("HippoLayButton");
            if (btn == null) {
                return null;
            }
            boolean disabled = ancestorDisabled || !item.enabled;
            btn.put("name", item.name);
            btn.put("logFormElementName", item.name);
            if (!item.visible) {
                btn.put("visible", false);
            }
            if (!item.enabled) {
                btn.put("enabled", false);
            }
            if (ancestorDisabled) {
                btn.put("groupEnabled", false);
            }
            btn.put("title", resolveButtonTitle(item));
            if (item.defaultButton) {
                btn.put("defaultButton", true);
            }
            boolean isHyperlink = "Hyperlink".equalsIgnoreCase(item.itemType)
                    || "CommandBarHyperlink".equalsIgnoreCase(item.itemType);
            if (isHyperlink) {
                btn.put("hyperlink", true);
            }
            String importance = normalizeButtonImportance(item.buttonImportance);
            if (importance != null) {
                btn.put("buttonImportance", importance);
            } else if (item.defaultButton) {
                btn.put("buttonImportance", "Main");
            } else if (!isHyperlink) {
                btn.put("buttonImportance", "Normal");
            }
            btn.put("formModelElement", buttonModelElement(item, disabled));
            return btn;
        }

        private Map<String, Object> buildDecoration(ItemSpec item, boolean ancestorDisabled) {
            boolean disabled = ancestorDisabled || !item.enabled;
            Map<String, Object> fme = new LinkedHashMap<>();
            fme.put("_ref", "Decoration");
            fme.put("name", item.name);
            if (item.writtenTitle != null && !item.writtenTitle.isBlank()) {
                fme.put("title", item.writtenTitle);
            }
            if ("Picture".equalsIgnoreCase(item.itemType)) {
                return buildImageControl(item, fme, disabled);
            }
            Map<String, Object> txt = node("HippoLayStaticText");
            if (txt == null) {
                return null;
            }
            txt.put("name", item.name);
            txt.put("logFormElementName", item.name);
            if (!item.visible) {
                txt.put("visible", false);
            }
            if (disabled) {
                txt.put("enabled", false);
            }
            if (item.title != null && !item.title.isBlank()) {
                txt.put("title", item.title);
            }
            if (item.hyperlink) {
                txt.put("hyperlink", true);
            }
            if (item.minWidth != null && item.minWidth > 0) {
                txt.put("minWidth", item.minWidth);
            }
            if (item.maxWidth != null && item.maxWidth > 0) {
                txt.put("maxWidth", item.maxWidth);
            }
            Map<String, Object> fontMap = fontMap(item.font);
            if (fontMap != null) {
                txt.put("font", fontMap);
            }
            txt.put("formModelElement", fme);
            return txt;
        }

        private Map<String, Object> buildAddition(ItemSpec item) {
            if ("SearchStringAddition".equalsIgnoreCase(item.itemType)) {
                Map<String, Object> edit = node("HippoLayEdit");
                if (edit != null) {
                    edit.put("name", nonEmpty(item.name, "СтрокаПоиска"));
                    edit.put("logFormElementName", nonEmpty(item.name, "СтрокаПоиска"));
                    if (!item.visible) {
                        edit.put("visible", false);
                    }
                    edit.put("inputHint", isEnglish(language) ? "Search (Ctrl+F)" : "Поиск (Ctrl+F)");
                }
                return edit;
            }
            if ("ViewStatusAddition".equalsIgnoreCase(item.itemType)) {
                Map<String, Object> vs = node("HippoLayViewStatus");
                if (vs != null) {
                    vs.put("name", item.name);
                }
                return vs;
            }
            return null;
        }

        private Map<String, Object> extTooltipNode(String ownerName, String text) {
            Map<String, Object> tip = node("HippoLayImage");
            if (tip != null) {
                tip.put("name", ownerName + "#extTooltipBtn");
                tip.put("logFormElementName", ownerName);
                tip.put("extTooltip", text);
            }
            return tip;
        }

        private Map<String, Object> fieldModelElement(ItemSpec item, boolean disabled) {
            Map<String, Object> fme = new LinkedHashMap<>();
            fme.put("_ref", "FormField");
            fme.put("name", item.name);
            if (item.writtenTitle != null && !item.writtenTitle.isBlank()) {
                fme.put("title", item.writtenTitle);
            }
            if (item.dataPath != null && !item.dataPath.isBlank()) {
                fme.put("dataPath", item.dataPath);
            }
            if (item.valueKind != null && !item.valueKind.isBlank()) {
                fme.put("valueKind", item.valueKind);
            }
            if (disabled) {
                fme.put("enabled", false);
            }
            return fme;
        }

        private Map<String, Object> groupModelElement(ItemSpec item, boolean disabled) {
            Map<String, Object> fme = new LinkedHashMap<>();
            fme.put("_ref", "FormGroup");
            fme.put("name", item.name);
            if (item.writtenTitle != null && !item.writtenTitle.isBlank()) {
                fme.put("title", item.writtenTitle);
            }
            if (disabled) {
                fme.put("enabled", false);
            }
            return fme;
        }

        private Map<String, Object> buttonModelElement(ItemSpec item, boolean disabled) {
            Map<String, Object> fme = new LinkedHashMap<>();
            fme.put("_ref", "Button");
            fme.put("name", item.name);
            if (item.writtenTitle != null && !item.writtenTitle.isBlank()) {
                fme.put("title", item.writtenTitle);
            }
            if (disabled) {
                fme.put("enabled", false);
            }
            if (item.command != null) {
                Map<String, Object> cmd = new LinkedHashMap<>();
                if (item.command.source != null) {
                    cmd.put("source", item.command.source);
                }
                if (item.command.name != null) {
                    cmd.put("name", item.command.name);
                }
                if (item.command.title != null && !item.command.title.isBlank()) {
                    cmd.put("title", item.command.title);
                }
                if (item.command.representation != null && !item.command.representation.isBlank()) {
                    cmd.put("representation", item.command.representation);
                }
                if (item.command.actionPurpose != null && !item.command.actionPurpose.isBlank()) {
                    cmd.put("actionPurpose", item.command.actionPurpose);
                }
                fme.put("command", cmd);
            }
            return fme;
        }

        private String resolveButtonTitle(ItemSpec item) {
            if (item.writtenTitle != null && !item.writtenTitle.isBlank()) {
                return item.writtenTitle;
            }
            if (item.title != null && !item.title.isBlank()) {
                return item.title;
            }
            if (item.command != null) {
                if (item.command.title != null && !item.command.title.isBlank()) {
                    return item.command.title;
                }
                if ("standard".equals(item.command.source) && item.command.name != null) {
                    return standardCommandTitle(item.command.name, language);
                }
                if (item.command.name != null && !item.command.name.isBlank()) {
                    return splitCamelCase(item.command.name);
                }
            }
            return splitCamelCase(item.name);
        }

        private Map<String, Object> node(String cls) {
            if (nodeCount >= maxNodes) {
                truncated = true;
                return null;
            }
            Map<String, Object> map = new LinkedHashMap<>();
            map.put("_c", cls);
            map.put("_id", ++nodeCount);
            return map;
        }

        private static boolean isSeparator(Object o) {
            return o instanceof Map<?, ?> m && "HippoLayMenuSeparator".equals(m.get("_c"));
        }

        private static boolean hasSearchEdit(List<Object> barItems) {
            for (Object o : barItems) {
                if (o instanceof Map<?, ?> m && "HippoLayEdit".equals(m.get("_c"))) {
                    return true;
                }
            }
            return false;
        }

        private static String barName(CommandBarSpec bar, String fallback) {
            return bar != null && bar.name != null && !bar.name.isBlank() ? bar.name : fallback;
        }

        private static boolean isHorizontalGrouping(String grouping) {
            return grouping != null && (grouping.startsWith("Horizontal")
                    || grouping.startsWith("AlwaysHorizontal")
                    || "AutoScreenTypeSensitive".equalsIgnoreCase(grouping));
        }

        private static String normalizeGrouping(String grouping) {
            if (grouping == null || grouping.isBlank() || "Auto".equalsIgnoreCase(grouping)) {
                return "Vertical";
            }
            if ("AutoScreenTypeSensitive".equalsIgnoreCase(grouping)) {
                return "HorizontalIfPossible";
            }
            return grouping;
        }

        private static void applyGroupStretch(Map<String, Object> grp, ItemSpec item, List<Object> builtChildren) {
            boolean childHor = anyChildStretches(builtChildren, true);
            boolean childVer = anyChildStretches(builtChildren, false);
            if (item.horizontalStretch != null) {
                grp.put("horStretchable", item.horizontalStretch);
            } else if (childHor) {
                grp.put("horStretchable", true);
            }
            String mode = stretchMode(item.horizontalStretch, item.verticalStretch, childHor, childVer);
            if (mode != null) {
                grp.put("stretchableMode", mode);
            }
        }

        private static boolean anyChildStretches(List<Object> nodes, boolean horizontal) {
            for (Object o : nodes) {
                if (!(o instanceof Map<?, ?> m) || Boolean.FALSE.equals(m.get("visible"))) {
                    continue;
                }
                Object cls = m.get("_c");
                if ("HippoLayPages".equals(cls) || "HippoLayTable".equals(cls)) {
                    return true;
                }
                if (horizontal && Boolean.TRUE.equals(m.get("horStretchable"))) {
                    return true;
                }
                Object mode = m.get("stretchableMode");
                if ("Any".equals(mode) || (horizontal && "Hor".equals(mode)) || (!horizontal && "Ver".equals(mode))) {
                    return true;
                }
            }
            return false;
        }

        private static String normalizeSpacing(String spacing) {
            if (spacing == null || spacing.isBlank() || "Auto".equalsIgnoreCase(spacing)
                    || "Single".equalsIgnoreCase(spacing)) {
                return null;
            }
            return spacing;
        }

        private static boolean isCardRepresentation(String rep) {
            return "StrongSeparation".equalsIgnoreCase(rep) || "NormalSeparation".equalsIgnoreCase(rep);
        }

        private static String normalizeTitleLocation(String loc, boolean isCheckBox) {
            if (loc == null || loc.isBlank() || "Auto".equalsIgnoreCase(loc)) {
                return isCheckBox ? "Right" : "Auto";
            }
            return loc;
        }

        private static String normalizeRepresentation(String rep) {
            if (rep == null || rep.isBlank() || "Auto".equalsIgnoreCase(rep)) {
                return null;
            }
            if ("TextPicture".equalsIgnoreCase(rep)) {
                return "PictureAndText";
            }
            return rep;
        }

        private static String normalizeButtonImportance(String imp) {
            if (imp == null || imp.isBlank() || "Auto".equalsIgnoreCase(imp)) {
                return null;
            }
            if ("Main".equalsIgnoreCase(imp)) {
                return "Main";
            }
            if ("Normal".equalsIgnoreCase(imp) || "Usual".equalsIgnoreCase(imp)) {
                return "Normal";
            }
            if ("Supplementary".equalsIgnoreCase(imp) || "Additional".equalsIgnoreCase(imp)) {
                return "Supplementary";
            }
            return imp;
        }

        private static String tableColumnMode(String fieldType) {
            if ("CheckBoxField".equalsIgnoreCase(fieldType)) {
                return "Check";
            }
            if ("PictureField".equalsIgnoreCase(fieldType)) {
                return "Image";
            }
            if ("LabelField".equalsIgnoreCase(fieldType)) {
                return "Label";
            }
            return null;
        }

        private static String stretchMode(Boolean hor, Boolean ver, boolean defaultHor, boolean defaultVer) {
            boolean h = hor != null ? hor : defaultHor;
            boolean v = ver != null ? ver : defaultVer;
            if (h && v) {
                return "Any";
            }
            if (h) {
                return "Hor";
            }
            if (v) {
                return "Ver";
            }
            return "None";
        }

        private static Map<String, Object> fontMap(FontSpec f) {
            if (f == null || (!f.bold && !f.italic && !f.underline && f.height == 0 && f.scale == 0
                    && (f.face == null || f.face.isBlank()))) {
                return null;
            }
            Map<String, Object> map = new LinkedHashMap<>();
            if (f.bold) {
                map.put("bold", true);
            }
            if (f.italic) {
                map.put("italic", true);
            }
            if (f.underline) {
                map.put("underline", true);
            }
            if (f.height != 0) {
                map.put("height", f.height);
            }
            if (f.scale != 0 && f.scale != 100) {
                map.put("scale", f.scale);
            }
            if (f.face != null && !f.face.isBlank()) {
                map.put("face", f.face);
            }
            return map;
        }

        private static String stripQuotes(String raw) {
            String s = raw == null ? "" : raw.trim();
            if (s.length() >= 2 && ((s.startsWith("'") && s.endsWith("'"))
                    || (s.startsWith("\"") && s.endsWith("\"")))) {
                return s.substring(1, s.length() - 1);
            }
            return s;
        }

        private static String nonEmpty(String primary, String fallback) {
            return (primary != null && !primary.isBlank()) ? primary : fallback;
        }

        private static String str(Object o) {
            return o == null ? null : String.valueOf(o);
        }
    }
}
