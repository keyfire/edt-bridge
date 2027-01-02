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
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import org.eclipse.emf.common.util.EMap;
import org.eclipse.emf.common.util.Enumerator;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.EStructuralFeature;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.form.model.AbstractDataPath;
import com._1c.g5.v8.dt.form.model.Addition;
import com._1c.g5.v8.dt.form.model.AutoCommandBar;
import com._1c.g5.v8.dt.form.model.Button;
import com._1c.g5.v8.dt.form.model.CheckBoxFieldExtInfo;
import com._1c.g5.v8.dt.form.model.ColumnGroupExtInfo;
import com._1c.g5.v8.dt.form.model.DataItem;
import com._1c.g5.v8.dt.form.model.Decoration;
import com._1c.g5.v8.dt.form.model.ExtendedTooltip;
import com._1c.g5.v8.dt.form.model.ExtendedTooltipHolder;
import com._1c.g5.v8.dt.form.model.FieldExtInfo;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormAttribute;
import com._1c.g5.v8.dt.form.model.FormChoiceListDesTimeValue;
import com._1c.g5.v8.dt.form.model.FormCommand;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.FormGroup;
import com._1c.g5.v8.dt.form.model.FormItem;
import com._1c.g5.v8.dt.form.model.FormStandardCommand;
import com._1c.g5.v8.dt.form.model.FormStandardCommandSource;
import com._1c.g5.v8.dt.form.model.GroupExtInfo;
import com._1c.g5.v8.dt.form.model.ImageFieldExtInfo;
import com._1c.g5.v8.dt.form.model.InputFieldExtInfo;
import com._1c.g5.v8.dt.form.model.LabelDecorationExtInfo;
import com._1c.g5.v8.dt.form.model.LabelFieldExtInfo;
import com._1c.g5.v8.dt.form.model.ManagedFormGroupType;
import com._1c.g5.v8.dt.form.model.PageGroupExtInfo;
import com._1c.g5.v8.dt.form.model.PagesGroupExtInfo;
import com._1c.g5.v8.dt.form.model.PictureDecorationExtInfo;
import com._1c.g5.v8.dt.form.model.PopupGroupExtInfo;
import com._1c.g5.v8.dt.form.model.RadioButtonsFieldExtInfo;
import com._1c.g5.v8.dt.form.model.SearchStringLocation;
import com._1c.g5.v8.dt.form.model.Table;
import com._1c.g5.v8.dt.form.model.Titled;
import com._1c.g5.v8.dt.form.model.TooltipContainer;
import com._1c.g5.v8.dt.form.model.TooltipRepresentation;
import com._1c.g5.v8.dt.form.model.UsualGroupExtInfo;
import com._1c.g5.v8.dt.form.model.Visible;
import com._1c.g5.v8.dt.mcore.Command;
import com._1c.g5.v8.dt.mcore.DateFractions;
import com._1c.g5.v8.dt.mcore.DateQualifiers;
import com._1c.g5.v8.dt.mcore.Font;
import com._1c.g5.v8.dt.mcore.NumberQualifiers;
import com._1c.g5.v8.dt.mcore.Picture;
import com._1c.g5.v8.dt.mcore.StringQualifiers;
import com._1c.g5.v8.dt.mcore.TypeDescription;
import com._1c.g5.v8.dt.mcore.TypeItem;
import com._1c.g5.v8.dt.mcore.util.McoreUtil;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.Language;
import com.google.gson.Gson;
import com.google.gson.JsonElement;
import io.github.keyfire.edtbridge.core.FormClientLayout;

/**
 * Extracts a {@link FormClientLayout.FormSpec} directly from the live EMF {@link Form} model inside
 * a read-only BM transaction and builds the {@code layModel.lay} JSON tree without SWT, native
 * visualizers, or {@code HippoLayoutService}.
 */
final class DirectFormClientModel {
    private static final Gson GSON = new Gson();

    private final String language;
    private final EdtTexts texts;
    private final Map<String, PathMeta> pathMeta;
    private final Map<String, String> standardTitles;

    private static final class PathMeta {
        String title;
        String valueKind;
        boolean ref;
        boolean objectRef;
        Integer defaultWidth;
    }

    static final class Built {
        final String languageCode;
        final JsonElement lay;
        final boolean truncated;

        Built(String languageCode, JsonElement lay, boolean truncated) {
            this.languageCode = languageCode;
            this.lay = lay;
            this.truncated = truncated;
        }
    }

    private DirectFormClientModel(String language, Map<String, PathMeta> pathMeta, Map<String, String> standardTitles) {
        this.language = language;
        this.texts = EdtTexts.forLanguage(language);
        this.pathMeta = pathMeta;
        this.standardTitles = standardTitles;
    }

    static Built build(IBmTransaction tx, Form form, EObject mdForm, boolean v85) {
        String lang = detectLanguage(tx, form);
        EObject owner = mdForm == null ? null : mdForm.eContainer();
        Map<String, String> stdTitles = readStandardTitles(owner, lang);
        Map<String, PathMeta> meta = indexDataPaths(form, owner, lang);
        DirectFormClientModel extractor = new DirectFormClientModel(lang, meta, stdTitles);
        FormClientLayout.FormSpec spec = extractor.extractForm(form, v85);
        FormClientLayout.BuildResult result = FormClientLayout.build(spec, v85, FormClientLayout.DEFAULT_MAX_NODES);
        return new Built(lang, GSON.toJsonTree(result.lay), result.truncated);
    }

    static String detectLanguage(IBmTransaction tx, Form form) {
        if (tx != null) {
            try {
                EObject cfg = tx.getTopObjectByFqn("Configuration");
                if (cfg instanceof Configuration configuration) {
                    Language def = configuration.getDefaultLanguage();
                    if (def != null && def.getLanguageCode() != null && !def.getLanguageCode().isBlank()) {
                        return def.getLanguageCode();
                    }
                }
            } catch (RuntimeException ignored) {
                // External data processors have no Configuration top object.
            }
        }
        if (form != null && form.getTitle() != null && !form.getTitle().isEmpty()) {
            if (form.getTitle().containsKey("ru")) {
                return "ru";
            }
            String first = form.getTitle().keySet().iterator().next();
            if (first != null && !first.isBlank()) {
                return first;
            }
        }
        return "ru";
    }

    private FormClientLayout.FormSpec extractForm(Form form, boolean v85) {
        FormClientLayout.FormSpec spec = new FormClientLayout.FormSpec();
        spec.languageCode = language;
        try {
            spec.width = form.getWidth();
            spec.height = form.getHeight();
        } catch (RuntimeException ignored) {
            // dimensions are optional
        }
        spec.commandBarLocation = enumLiteral(form.getCommandBarLocation(), "Auto");
        spec.showCommandBar = form.getShowCommandBar();
        spec.childrenGrouping = enumLiteral(form.getGroup(), "Vertical");
        spec.autoCommandBar = extractCommandBar(form.getAutoCommandBar(), v85);
        spec.topCommandBar = extractCommandBar(form.getTopCommandBar(), v85);
        spec.bottomCommandBar = extractCommandBar(form.getBottomCommandBar(), v85);
        spec.standardCommands = extractStandardCommands(form);
        for (FormItem item : form.getItems()) {
            FormClientLayout.ItemSpec extracted = extractItem(item, v85, false);
            if (extracted != null) {
                spec.items.add(extracted);
            }
        }
        return spec;
    }

    private FormClientLayout.CommandBarSpec extractCommandBar(AutoCommandBar bar, boolean v85) {
        if (bar == null) {
            return null;
        }
        FormClientLayout.CommandBarSpec spec = new FormClientLayout.CommandBarSpec();
        spec.name = bar.getName();
        // In 1C Designer, AutoCommandBar has no standalone Visible property (bar visibility is
        // controlled by Form/Table showCommandBar and commandBarLocation). EMF inherits Group.visible
        // with default false when <visible> is omitted in Form.form, so treat AutoCommandBar as
        // visible here rather than hiding the whole command bar.
        spec.visible = true;
        spec.autoFill = boolOrDefault(bar, "autoFill", true);
        for (FormItem item : bar.getItems()) {
            FormClientLayout.ItemSpec extracted = extractItem(item, v85, false);
            if (extracted != null) {
                spec.items.add(extracted);
            }
        }
        return spec;
    }

    private List<FormClientLayout.StandardCommandSpec> extractStandardCommands(FormStandardCommandSource source) {
        List<FormClientLayout.StandardCommandSpec> list = new ArrayList<>();
        if (source == null) {
            return list;
        }
        Set<String> excluded = new HashSet<>();
        try {
            for (FormStandardCommand cmd : source.getExcludedCommands()) {
                if (cmd != null && cmd.getName() != null) {
                    excluded.add(cmd.getName());
                }
            }
        } catch (RuntimeException ignored) {
            // optional
        }
        try {
            for (FormStandardCommand cmd : source.getCommands()) {
                if (cmd == null || cmd.getName() == null || excluded.contains(cmd.getName()) || cmd.isUsesExtraParameter()) {
                    continue;
                }
                FormClientLayout.StandardCommandSpec s = new FormClientLayout.StandardCommandSpec();
                s.name = cmd.getName();
                String rawText = cmd.getText();
                String translated = (texts != null && rawText != null)
                        ? texts.translate(rawText, cmd.getName(), "FormStandardCommandFactory_")
                        : null;
                s.title = nonBlank(translated, FormClientLayout.standardCommandTitle(cmd.getName(), language));
                s.picture = pictureSpec(cmd.getPicture());
                s.representation = enumLiteral(cmd.getRepresentation(), null);
                s.important = cmd.isImportant();
                s.defaultCommand = cmd.isDefaultCommand();
                s.topFormCommandBar = cmd.isTopFormCommandBar();
                s.createButton = cmd.isCreateButton();
                s.userVisible = boolOrDefault(cmd, "userVisible", true);
                list.add(s);
            }
        } catch (RuntimeException ignored) {
            // standard commands are best-effort
        }
        return list;
    }

    private FormClientLayout.ItemSpec extractItem(FormItem item, boolean v85, boolean inTable) {
        if (item == null) {
            return null;
        }
        FormClientLayout.ItemSpec spec = new FormClientLayout.ItemSpec();
        spec.kind = item.eClass().getName();
        spec.name = item.getName();
        if (item instanceof Visible) {
            spec.visible = boolOrDefault(item, "visible", true);
            spec.enabled = boolOrDefault(item, "enabled", true);
        }
        if (item instanceof Titled titled) {
            spec.writtenTitle = localized(titled.getTitle());
            spec.title = spec.writtenTitle;
        }
        if (item instanceof DataItem dataItem) {
            spec.dataPath = pathOf(dataItem.getDataPath());
            spec.titleLocation = enumLiteral(dataItem.getTitleLocation(), "Auto");
            if (spec.dataPath != null) {
                PathMeta pm = pathMeta.get(spec.dataPath);
                if (pm != null) {
                    spec.valueKind = pm.valueKind;
                }
            }
        }
        if (item instanceof TooltipContainer tc) {
            spec.tooltip = localized(tc.getToolTip());
            TooltipRepresentation rep = tc.getToolTipRepresentation();
            spec.showExtendedTooltipButton = (rep == TooltipRepresentation.BUTTON);
        }
        if (item instanceof ExtendedTooltipHolder eth) {
            ExtendedTooltip ext = eth.getExtendedTooltip();
            if (ext != null) {
                spec.extendedTooltip = localized(ext.getTitle());
            }
        }

        if (item instanceof FormField field) {
            populateField(field, spec, inTable);
        } else if (item instanceof FormGroup group) {
            populateGroup(group, spec, v85, inTable);
        } else if (item instanceof Table table) {
            populateTable(table, spec, v85);
        } else if (item instanceof Button button) {
            populateButton(button, spec);
        } else if (item instanceof Decoration decoration) {
            populateDecoration(decoration, spec);
        } else if (item instanceof Addition addition) {
            spec.itemType = enumLiteral(addition.getType(), null);
        }
        return spec;
    }

    private void populateField(FormField field, FormClientLayout.ItemSpec spec, boolean inTable) {
        spec.itemType = enumLiteral(field.getType(), "InputField");
        spec.readOnly = field.isReadOnly();
        spec.markRequiredComplete = Boolean.TRUE.equals(field.getMarkRequiredComplete());
        spec.showInHeader = boolOrDefault(field, "showInHeader", true);
        spec.headerPicture = pictureSpec(field.getHeaderPicture());
        spec.cellHyperlink = field.isCellHyperlink();
        spec.autoWidthInTable = enumLiteral(field.getAutoWidthInTable(), null);

        PathMeta pm = spec.dataPath == null ? null : pathMeta.get(spec.dataPath);
        if (spec.title == null || spec.title.isBlank()) {
            spec.title = deriveDataTitle(spec.dataPath, spec.name, pm);
        }

        FieldExtInfo ext = field.getExtInfo();
        if (ext instanceof InputFieldExtInfo in) {
            if (in.getWidth() > 0) {
                spec.width = in.getWidth();
            } else if (pm != null && pm.defaultWidth != null) {
                spec.width = pm.defaultWidth;
            }
            if (in.getMinWidth() > 0) {
                spec.minWidth = in.getMinWidth();
            }
            if (in.getMaxWidth() > 0) {
                spec.maxWidth = in.getMaxWidth();
            }
            spec.autoMaxWidth = boxedBoolIfSet(in, "autoMaxWidth");
            if (in.getHeight() > 0) {
                spec.height = in.getHeight();
            }
            spec.horizontalStretch = in.getHorizontalStretch();
            spec.verticalStretch = in.getVerticalStretch();
            spec.multiLine = Boolean.TRUE.equals(in.getMultiLine());
            spec.passwordMode = Boolean.TRUE.equals(in.getPasswordMode());
            if (Boolean.TRUE.equals(in.getAutoMarkIncomplete())) {
                spec.markRequiredComplete = true;
            }
            spec.inputHint = localized(in.getInputHint());
            boolean hasChoiceList = in.getChoiceList() != null && !in.getChoiceList().isEmpty();
            spec.dropListButton = Boolean.TRUE.equals(in.getDropListButton())
                    || Boolean.TRUE.equals(in.getChoiceListButton())
                    || in.isListChoiceMode()
                    || hasChoiceList;
            if (in.getChoiceButton() != null) {
                spec.choiceButton = in.getChoiceButton();
            } else {
                spec.choiceButton = (pm != null && pm.ref) || in.isListChoiceMode() || hasChoiceList;
            }
            if (in.getOpenButton() != null) {
                spec.openButton = in.getOpenButton();
            } else {
                spec.openButton = (pm != null && pm.objectRef);
            }
            spec.spinButton = Boolean.TRUE.equals(in.getSpinButton());
            spec.picture = pictureSpec(in.getPicture());
        } else if (ext instanceof CheckBoxFieldExtInfo chk) {
            spec.checkBoxKind = enumLiteral(chk.getCheckBoxType(), "CheckBox");
            spec.editFormat = localized(chk.getEditFormat());
            spec.horizontalStretch = chk.getHorizontalStretch();
        } else if (ext instanceof RadioButtonsFieldExtInfo rad) {
            spec.radioButtonsType = enumLiteral(rad.getRadioButtonsType(), "RadioButtons");
            spec.orientation = enumLiteral(rad.getOrientation(), "Auto");
            if (rad.getColumnsCount() > 0) {
                spec.columnsCount = rad.getColumnsCount();
            }
            spec.horizontalStretch = rad.getHorizontalStretch();
            for (FormChoiceListDesTimeValue entry : rad.getChoiceList()) {
                String label = localized(entry.getPresentation());
                if (label == null || label.isBlank()) {
                    label = valueText(entry.getValue());
                }
                spec.choiceItems.add(new FormClientLayout.ChoiceItemSpec(label == null ? "" : label));
            }
        } else if (ext instanceof LabelFieldExtInfo lbl) {
            spec.hyperlink = lbl.isHyperlink();
            if (lbl.getMinWidth() > 0) {
                spec.minWidth = lbl.getMinWidth();
            }
            if (lbl.getMaxWidth() > 0) {
                spec.maxWidth = lbl.getMaxWidth();
            }
            spec.autoMaxWidth = boxedBoolIfSet(lbl, "autoMaxWidth");
            spec.horizontalStretch = lbl.getHorizontalStretch();
            spec.verticalStretch = lbl.getVerticalStretch();
            spec.font = extractFont(lbl.getFont());
        } else if (ext instanceof ImageFieldExtInfo img) {
            if (img.getWidth() > 0) {
                spec.width = img.getWidth();
            }
            if (img.getHeight() > 0) {
                spec.height = img.getHeight();
            }
            spec.horizontalStretch = boxedBoolIfSet(img, "horizontalStretch");
            spec.verticalStretch = boxedBoolIfSet(img, "verticalStretch");
            spec.pictureSizeMode = enumLiteral(img.getPictureSize(), null);
            spec.nonselectedPictureText = localized(img.getNonselectedPictureText());
        }
    }

    private void populateGroup(FormGroup group, FormClientLayout.ItemSpec spec, boolean v85, boolean inTable) {
        ManagedFormGroupType type = group.getType();
        spec.itemType = enumLiteral(type, "UsualGroup");
        spec.readOnly = group.isReadOnly();
        spec.horizontalStretch = group.getHorizontalStretch();
        spec.verticalStretch = group.getVerticalStretch();
        GroupExtInfo ext = group.getExtInfo();
        if (ext instanceof UsualGroupExtInfo usual) {
            spec.childrenGrouping = enumLiteral(usual.getGroup(), "Vertical");
            spec.verticalSpacing = enumLiteral(usual.getVerticalSpacing(), "Auto");
            spec.showAsCard = usual.isShowAsCard();
            spec.groupRepresentation = enumLiteral(usual.getRepresentation(), "Auto");
            spec.showTitle = resolveShowTitle(usual, v85);
        } else if (ext instanceof PagesGroupExtInfo pages) {
            spec.groupRepresentation = enumLiteral(pages.getPagesRepresentation(), "TabsOnTop");
        } else if (ext instanceof PageGroupExtInfo page) {
            spec.childrenGrouping = enumLiteral(page.getGroup(), "Vertical");
            spec.verticalSpacing = enumLiteral(page.getVerticalSpacing(), "Auto");
            spec.showTitle = boolOrDefault(page, "showTitle", false);
        } else if (ext instanceof ColumnGroupExtInfo col) {
            spec.columnGrouping = enumLiteral(col.getGroup(), "Horizontal");
            spec.showInHeader = boolOrDefault(col, "showInHeader", true);
        } else if (ext instanceof PopupGroupExtInfo popup) {
            spec.picture = pictureSpec(popup.getPicture());
            spec.representation = enumLiteral(popup.getRepresentation(), null);
        }
        boolean childInTable = inTable || type == ManagedFormGroupType.COLUMN_GROUP;
        for (FormItem child : group.getItems()) {
            FormClientLayout.ItemSpec extracted = extractItem(child, v85, childInTable);
            if (extracted != null) {
                spec.children.add(extracted);
            }
        }
    }

    private void populateTable(Table table, FormClientLayout.ItemSpec spec, boolean v85) {
        spec.readOnly = table.isReadOnly();
        if (table.getWidth() > 0) {
            spec.width = table.getWidth();
        }
        if (table.getHeightInTableRows() > 0) {
            spec.height = table.getHeightInTableRows();
        } else if (table.getHeight() > 0) {
            spec.height = table.getHeight();
        }
        spec.horizontalStretch = boxedBoolIfSet(table, "horizontalStretch");
        spec.verticalStretch = boxedBoolIfSet(table, "verticalStretch");
        spec.tableRepresentation = enumLiteral(table.getRepresentation(), "List");
        spec.selectionMode = enumLiteral(table.getSelectionMode(), "MultiRow");
        spec.showHeader = boolOrDefault(table, "header", true);
        spec.showHorLines = boolOrDefault(table, "horizontalLines", true);
        spec.commandBarLocation = enumLiteral(table.getCommandBarLocation(), "Auto");
        spec.showCommandBar = table.getShowCommandBar();
        spec.autoCommandBar = extractCommandBar(table.getAutoCommandBar(), v85);
        spec.standardCommands = extractStandardCommands(table);
        SearchStringLocation searchLoc = table.getSearchStringLocation();
        Addition searchAdd = table.getSearchStringAddition();
        spec.hasSearchStringInBar = searchLoc != SearchStringLocation.NONE
                && (searchLoc == SearchStringLocation.COMMAND_BAR || searchLoc == SearchStringLocation.TOP
                        || (searchAdd != null && boolOrDefault(searchAdd, "visible", true)));
        if (spec.title == null || spec.title.isBlank()) {
            PathMeta pm = spec.dataPath == null ? null : pathMeta.get(spec.dataPath);
            spec.title = deriveDataTitle(spec.dataPath, spec.name, pm);
        }
        for (FormItem child : table.getItems()) {
            FormClientLayout.ItemSpec extracted = extractItem(child, v85, true);
            if (extracted != null) {
                spec.children.add(extracted);
            }
        }
    }

    private void populateButton(Button button, FormClientLayout.ItemSpec spec) {
        spec.itemType = enumLiteral(button.getType(), "UsualButton");
        spec.defaultButton = button.isDefaultButton();
        spec.onlyInAllActions = Boolean.TRUE.equals(button.getOnlyInAllActions());
        spec.buttonImportance = enumLiteral(button.getButtonImportance(), null);
        spec.representation = enumLiteral(button.getRepresentation(), null);
        spec.locationInCommandBar = enumLiteral(button.getLocationInCommandBar(), "Auto");
        spec.picture = pictureSpec(button.getPicture());

        Command command = null;
        try {
            command = button.getCommandName();
        } catch (RuntimeException ignored) {
            // unresolved proxy
        }
        if (command != null) {
            FormClientLayout.CommandBindingSpec binding = new FormClientLayout.CommandBindingSpec();
            if (command instanceof FormStandardCommand std) {
                binding.source = "standard";
                binding.name = std.getName();
                String rawText = std.getText();
                String translated = (texts != null && rawText != null)
                        ? texts.translate(rawText, std.getName(), "FormStandardCommandFactory_")
                        : null;
                binding.title = nonBlank(translated, FormClientLayout.standardCommandTitle(std.getName(), language));
                binding.picture = pictureSpec(std.getPicture());
                binding.representation = enumLiteral(std.getRepresentation(), null);
            } else if (command instanceof FormCommand fc) {
                binding.source = "FormCommand";
                binding.name = fc.getName();
                binding.title = localized(fc.getTitle());
                binding.picture = pictureSpec(fc.getPicture());
                binding.representation = enumLiteral(fc.getRepresentation(), null);
                binding.actionPurpose = enumLiteral(fc.getActionPurpose(), null);
            } else {
                binding.source = command.eClass().getName();
                binding.name = stringFeature(command, "name");
                binding.title = nonBlank(mapFeature(command, "title", language),
                        mapFeature(command, "synonym", language));
                binding.representation = stringFeature(command, "representation");
            }
            spec.command = binding;
        }
    }

    private void populateDecoration(Decoration decoration, FormClientLayout.ItemSpec spec) {
        spec.itemType = enumLiteral(decoration.getType(), "Label");
        if (decoration.getWidth() > 0) {
            spec.width = decoration.getWidth();
        }
        if (decoration.getMinWidth() > 0) {
            spec.minWidth = decoration.getMinWidth();
        }
        if (decoration.getMaxWidth() > 0) {
            spec.maxWidth = decoration.getMaxWidth();
        }
        if (decoration.getHeight() > 0) {
            spec.height = decoration.getHeight();
        }
        spec.horizontalStretch = decoration.getHorizontalStretch();
        spec.verticalStretch = decoration.getVerticalStretch();
        spec.font = extractFont(decoration.getFont());
        if (decoration.getExtInfo() instanceof LabelDecorationExtInfo lbl) {
            spec.hyperlink = lbl.isHyperlink();
        } else if (decoration.getExtInfo() instanceof PictureDecorationExtInfo pic) {
            spec.hyperlink = pic.isHyperlink();
            spec.picture = pictureSpec(pic.getPicture());
            spec.pictureSizeMode = enumLiteral(pic.getPictureSize(), null);
            spec.nonselectedPictureText = localized(pic.getNonselectedPictureText());
        }
    }

    private boolean resolveShowTitle(UsualGroupExtInfo usual, boolean v85) {
        if (v85) {
            EStructuralFeature f = usual.eClass().getEStructuralFeature("showTitle851");
            if (f != null && usual.eIsSet(f)) {
                String lit = enumLiteral(usual.eGet(f), null);
                if ("true".equalsIgnoreCase(lit) || "Show".equalsIgnoreCase(lit)) {
                    return true;
                }
                if ("false".equalsIgnoreCase(lit) || "DontShow".equalsIgnoreCase(lit)) {
                    return false;
                }
                if ("auto".equalsIgnoreCase(lit)) {
                    String rep = enumLiteral(usual.getRepresentation(), null);
                    return usual.isShowAsCard()
                            || "StrongSeparation".equalsIgnoreCase(rep)
                            || "NormalSeparation".equalsIgnoreCase(rep)
                            || "NoneBigTitle".equalsIgnoreCase(rep)
                            || boolOrDefault(usual, "showTitle", false);
                }
            }
        }
        return boolOrDefault(usual, "showTitle", false);
    }

    private String deriveDataTitle(String dataPath, String itemName, PathMeta pm) {
        if (pm != null && pm.title != null && !pm.title.isBlank()) {
            return pm.title;
        }
        if (dataPath != null && !dataPath.isBlank()) {
            String last = dataPath.substring(dataPath.lastIndexOf('.') + 1);
            if (dataPath.indexOf('.') == dataPath.lastIndexOf('.') && standardTitles.containsKey(last)) {
                return standardTitles.get(last);
            }
            String std = FormClientLayout.standardAttributeTitle(last, language);
            if (std != null && !std.isBlank()) {
                return std;
            }
            return FormClientLayout.splitCamelCase(last);
        }
        return FormClientLayout.splitCamelCase(itemName);
    }

    private static Map<String, String> readStandardTitles(EObject owner, String lang) {
        Map<String, String> found = new HashMap<>();
        if (owner == null) {
            return found;
        }
        for (EObject a : eObjects(owner, "standardAttributes")) {
            String name = stringFeature(a, "name");
            String synonym = mapFeature(a, "synonym", lang);
            if (name != null && synonym != null) {
                found.put(name, synonym);
            }
        }
        return found;
    }

    private static Map<String, PathMeta> indexDataPaths(Form form, EObject owner, String lang) {
        Map<String, PathMeta> map = new HashMap<>();
        String ownerName = owner == null ? "" : nonBlank(stringFeature(owner, "name"), "");
        for (FormAttribute attr : form.getAttributes()) {
            String name = attr.getName();
            if (name == null || name.isBlank()) {
                continue;
            }
            PathMeta pm = metaFrom(mapFeature(attr, "title", lang), attr.getValueType());
            map.put(name, pm);
            for (EObject col : eObjects(attr, "columns")) {
                String cn = stringFeature(col, "name");
                if (cn != null && !cn.isBlank()) {
                    map.put(name + "." + cn, metaFrom(mapFeature(col, "title", lang), typeOf(col, "valueType")));
                }
            }
            String rendered = owner == null ? null : GatewaySupport.renderType(attr.getValueType());
            boolean isObjectAttr = owner != null && (attr.isMain() || (rendered != null && !ownerName.isEmpty()
                    && (rendered.endsWith("Объект." + ownerName) || rendered.endsWith("Object." + ownerName))));
            if (!isObjectAttr) {
                continue;
            }
            for (String feature : List.of("attributes", "dimensions", "resources")) {
                for (EObject a : eObjects(owner, feature)) {
                    String an = stringFeature(a, "name");
                    if (an != null && !an.isBlank()) {
                        map.put(name + "." + an, metaFrom(mapFeature(a, "synonym", lang), typeOf(a, "type")));
                    }
                }
            }
            for (EObject section : eObjects(owner, "tabularSections")) {
                String sn = stringFeature(section, "name");
                if (sn == null || sn.isBlank()) {
                    continue;
                }
                PathMeta sm = new PathMeta();
                sm.title = mapFeature(section, "synonym", lang);
                map.put(name + "." + sn, sm);
                for (EObject a : eObjects(section, "attributes")) {
                    String an = stringFeature(a, "name");
                    if (an != null && !an.isBlank()) {
                        map.put(name + "." + sn + "." + an,
                                metaFrom(mapFeature(a, "synonym", lang), typeOf(a, "type")));
                    }
                }
            }
            String kind = owner.eClass().getName();
            if ("Document".equals(kind) || "BusinessProcess".equals(kind) || "Task".equals(kind)) {
                PathMeta dm = map.computeIfAbsent(name + ".Date", k -> new PathMeta());
                dm.valueKind = "dateTime";
                if (dm.defaultWidth == null) {
                    dm.defaultWidth = 14;
                }
            }
        }
        return map;
    }

    private static PathMeta metaFrom(String title, TypeDescription type) {
        PathMeta pm = new PathMeta();
        pm.title = title;
        if (type == null || type.getTypes() == null || type.getTypes().isEmpty()) {
            return pm;
        }
        List<TypeItem> types = type.getTypes();
        if (types.size() > 1) {
            pm.ref = true;
            return pm;
        }
        String typeName;
        try {
            typeName = McoreUtil.getTypeName(types.get(0));
        } catch (RuntimeException e) {
            return pm;
        }
        if ("Date".equals(typeName)) {
            DateQualifiers q = type.getDateQualifiers();
            DateFractions fractions = q == null ? null : q.getDateFractions();
            pm.valueKind = fractions == DateFractions.DATE_TIME ? "dateTime"
                    : fractions == DateFractions.TIME ? "time" : "date";
            pm.defaultWidth = fractions == DateFractions.DATE_TIME ? 14 : 10;
        } else if ("Number".equals(typeName)) {
            NumberQualifiers q = type.getNumberQualifiers();
            if (q != null && q.getPrecision() > 0) {
                pm.defaultWidth = Math.min(20, Math.max(6, q.getPrecision() + (q.getScale() > 0 ? 2 : 0)));
            }
        } else if ("String".equals(typeName)) {
            StringQualifiers q = type.getStringQualifiers();
            if (q != null && q.getLength() > 0 && q.getLength() <= 40) {
                pm.defaultWidth = q.getLength();
            }
        } else if (typeName != null && (typeName.contains("Ref.") || typeName.startsWith("EnumRef.")
                || typeName.startsWith("CatalogRef.") || typeName.startsWith("DocumentRef.")
                || typeName.startsWith("ChartOf") || typeName.startsWith("ExchangePlanRef.")
                || typeName.startsWith("BusinessProcessRef.") || typeName.startsWith("TaskRef."))) {
            pm.ref = true;
            pm.objectRef = !typeName.startsWith("EnumRef.");
        }
        return pm;
    }

    private static String pictureSpec(Picture picture) {
        if (picture == null) {
            return null;
        }
        String named = FormPictures.name(picture);
        if (named == null || named.isBlank()) {
            return "PictureRef";
        }
        if (named.startsWith("CommonPicture.")) {
            return "CommonPicture:" + named.substring("CommonPicture.".length());
        }
        if (named.startsWith("StdPicture.")) {
            return "PlatformPicture:" + named.substring("StdPicture.".length());
        }
        return named;
    }

    private static FormClientLayout.FontSpec extractFont(Font font) {
        if (font == null) {
            return null;
        }
        try {
            FormClientLayout.FontSpec f = new FormClientLayout.FontSpec();
            f.bold = font.bold();
            f.italic = font.italic();
            f.underline = font.underline();
            f.height = font.height();
            f.scale = font.scale();
            f.face = font.faceName();
            return f;
        } catch (RuntimeException e) {
            return null;
        }
    }

    private String localized(EMap<String, String> map) {
        if (map == null || map.isEmpty()) {
            return null;
        }
        String val = map.get(language);
        if (val != null && !val.isBlank()) {
            return val;
        }
        for (String v : map.values()) {
            if (v != null && !v.isBlank()) {
                return v;
            }
        }
        return null;
    }

    private static String mapFeature(EObject x, String feature, String lang) {
        EStructuralFeature f = x.eClass().getEStructuralFeature(feature);
        if (f == null) {
            return null;
        }
        try {
            Object v = x.eGet(f);
            if (v instanceof EMap<?, ?> emap) {
                v = emap.map();
            }
            if (v instanceof Map<?, ?> m) {
                Object exact = m.get(lang);
                if (exact != null && !String.valueOf(exact).isBlank()) {
                    return String.valueOf(exact);
                }
                for (Object any : m.values()) {
                    if (any != null && !String.valueOf(any).isBlank()) {
                        return String.valueOf(any);
                    }
                }
            }
        } catch (RuntimeException ignored) {
            // optional
        }
        return null;
    }

    private static String pathOf(AbstractDataPath dp) {
        if (dp == null) {
            return null;
        }
        try {
            List<String> segs = dp.getSegments();
            return segs == null || segs.isEmpty() ? null : String.join(".", segs);
        } catch (RuntimeException e) {
            return null;
        }
    }

    private static String valueText(EObject v) {
        if (v == null) {
            return null;
        }
        for (String feature : List.of("content", "value", "name")) {
            String s = stringFeature(v, feature);
            if (s != null && !s.isBlank()) {
                return s;
            }
        }
        return null;
    }

    private static List<EObject> eObjects(EObject owner, String feature) {
        EStructuralFeature f = owner.eClass().getEStructuralFeature(feature);
        Object v = f == null ? null : owner.eGet(f);
        List<EObject> found = new ArrayList<>();
        if (v instanceof List<?> list) {
            for (Object x : list) {
                if (x instanceof EObject eo) {
                    found.add(eo);
                }
            }
        }
        return found;
    }

    private static String stringFeature(EObject o, String feature) {
        EStructuralFeature f = o.eClass().getEStructuralFeature(feature);
        if (f == null) {
            return null;
        }
        try {
            Object v = o.eGet(f);
            return v == null ? null : String.valueOf(v);
        } catch (RuntimeException e) {
            return null;
        }
    }

    private static TypeDescription typeOf(EObject o, String feature) {
        EStructuralFeature f = o.eClass().getEStructuralFeature(feature);
        Object v = f == null ? null : o.eGet(f);
        return v instanceof TypeDescription td ? td : null;
    }

    private static String enumLiteral(Object e, String fallback) {
        if (e instanceof Enumerator enumerator) {
            String lit = enumerator.getLiteral();
            return (lit != null && !lit.isBlank()) ? lit : enumerator.getName();
        }
        return fallback;
    }

    private static boolean boolOrDefault(EObject obj, String featureName, boolean defaultValue) {
        if (obj == null) {
            return defaultValue;
        }
        EStructuralFeature f = obj.eClass().getEStructuralFeature(featureName);
        if (f == null) {
            return defaultValue;
        }
        if (f.isUnsettable() && !obj.eIsSet(f)) {
            return defaultValue;
        }
        Object v = obj.eGet(f);
        return v instanceof Boolean b ? b : defaultValue;
    }

    private static Boolean boxedBoolIfSet(EObject obj, String featureName) {
        if (obj == null) {
            return null;
        }
        EStructuralFeature f = obj.eClass().getEStructuralFeature(featureName);
        if (f == null) {
            return null;
        }
        if (f.isUnsettable() && !obj.eIsSet(f)) {
            return null;
        }
        Object v = obj.eGet(f);
        return v instanceof Boolean b ? b : null;
    }

    private static String nonBlank(String primary, String fallback) {
        return (primary != null && !primary.isBlank()) ? primary : fallback;
    }
}
