---
title: "Write: forms"
description: "Write tools for managed forms: attributes, commands, event handlers and items, item placement and properties, and repair of duplicate IDs."
sidebar:
  label: "Write: forms"
  order: 6
---

These tools add and copy managed forms and change their attributes, commands, event handlers
and items. `edt_form_identifiers` audits the visual IDs of a form and renumbers duplicates.

Changes need a token and are returned as a plan until `apply=true` is passed; see
[Plan and apply](/tools#plan-and-apply).

| Write tool | What it does |
|------------|--------------|
| `edt_add_form` | Adds a managed form to a metadata object through EDT's own form generator, the engine behind the "New form" wizard. The generator creates the form, its items and its module, and creates and serializes `ListSettings.dcss` for any generated `DynamicList` attribute. For `DataProcessor` and `ExternalDataProcessor`, omitted `formType` selects `OBJECT` (alias `ФормаОбработки`) with the main `Объект` attribute; pass `GENERIC` for a blank form. With `defaultForm=true`, the form kind selects its own default slot, for example `defaultObjectForm` or `defaultFolderForm` for a catalog. Unsupported slots fail during preflight. `defaultForm` confirms an applied assignment; `defaultFormProperty` names its slot. |
| `edt_copy_form` | Copies a managed form – items, attributes, commands, handlers and module – to another object of the same project, or to the same object under another name. See [Copying a form](#copying-a-form). |
| `edt_add_form_attribute` · `edt_modify_form_attribute` · `edt_remove_form_attribute` | Adds, changes and removes a form attribute, or a column of a value-table attribute when you pass `columnOf`. Ids come from EDT's form identifier service. Pass `main=true` on `edt_add_form_attribute` to mark the form's main attribute (not combined with `columnOf`). Besides the metadata type grammar these take the platform types a form may hold (`ТаблицаЗначений`, `СписокЗначений`, `DynamicList`/`ДинамическийСписок` and so on) and the object types `ВнешняяОбработкаОбъект.X` and `СправочникОбъект.X`, which can be used for the main attribute. For `DynamicList`, `edt_add_form_attribute` accepts optional `mainTable`, `customQuery`, `queryText`, `autoSaveUserSettings` and `useAlways` (`notDefaultUseAlwaysAttributes`) and creates and serializes `ListSettings.dcss`; `edt_modify_form_attribute` updates `mainTable` (empty string clears it), `customQuery`, `queryText`, `autoSaveUserSettings`, `useAlways` (empty array clears it) and structured `listSettings` (`order` and `filter` in `ListSettings.dcss`, synchronizing `ListSettings.dcss` automatically). For full `ListSettings.dcss` XML, use `edt_read_dcs` and `edt_replace_dcs` with `<formFqn>.Attribute.<name>`. Both take `fillChecking` and `settingsSavedData`; see [Fill checking and saved settings](#fill-checking-and-saved-settings). Removal lists the items bound to the attribute and needs `force`. |
| `edt_add_form_parameter` | Adds a parameter (`FormParameter`) to a managed form using the same value-type grammar as `edt_add_form_attribute` (pass either `type` or `types` for a composite type), with optional `keyParameter` (default `false`) and `comment`. Refuses duplicate parameter names. `edt_form_structure` reads form parameters together with `keyParameter` and `comment`. |
| `edt_add_form_command` · `edt_modify_form_command` · `edt_remove_form_command` | Adds, changes and removes a form command, including `actionPurpose` (`Usual`, alias `Normal`, `Create` or `Finish`), `associatedTable`, `currentRowUse`, `selectedRowsUse` (`Use`, `DontUse` or `Auto`) and `picture`: `StdPicture.<Name>` of the platform, `CommonPicture.<Name>` of the configuration or `БиблиотекаКартинок.<Name>`, an empty string removes it. Adding can write the handler procedure's stub into the form module as well, creating that module when the form has none. Removal lists the buttons wired to the command and needs `force`. |
| `edt_add_form_handler` · `edt_remove_form_handler` | Registers and removes event handlers on a form or on one of its items in `Form.form`. Without a `handlers` entry, the platform does not call the procedure and validation does not report an error. The allowed events come from EDT itself, so a misspelled one is refused with the list attached. For adopted forms and adopted items in a configuration extension, `edt_add_form_handler` accepts `callType` (`Before`, `After`, `Instead`, alias `Override` / `Around`, or `ChangeAndValidate`; Russian aliases `Перед`, `После`, `Вместо`, `ИзменениеИКонтроль`) and rejects `callType` on regular forms or extension-owned items. It can also write the stub with the signature the event declares and the directive the event needs; for `OnGetDataAtServer` of a dynamic list (`ПриПолученииДанныхНаСервере`) the stub is `&НаСервереБезКонтекста` with `ИмяЭлемента, Настройки, Строки`, without the item parameter. `edt_remove_form_handler` removes the `handlers` entry without modifying `Module.bsl`, requires `force=true` to apply, and refuses with the candidate list when several extending handlers share the same event unless `handler` or `callType` selects one. |
| `edt_add_form_item` · `edt_modify_form_item` · `edt_remove_form_item` | Adds, changes and removes a form's visual items: field, table, button, group, decoration. It goes through EDT's own `IFormItemManagementService`, the service the form editor calls. A table bound to a value-table attribute gets its columns filled in automatically. A `titleRu` given to the table stays on the table, and the generated columns keep EDT's own default. The `newName` parameter renames the item in the form model while preserving handler procedure names. Removal takes everything nested inside and needs `force`. |
| `edt_form_identifiers` | Full-containment audit of visual IDs, including tooltips, menus and command bars. Returns duplicate occurrence paths and a snapshot hash without allocating IDs. Attributes and commands have separate namespaces. With explicit `itemPaths`, previews selected duplicate occurrences to renumber. Apply needs the current `expectedHash` and token. Unselected IDs, object data and order are preserved. Reserved IDs, ambiguous numeric references and any open matching form editor prevent repair. |
| `edt_move_form_item` | Moves an existing form item by sibling index or anchor while preserving identity, id, children, properties and events. Refuses cycles and moves that require converting the item kind or data binding. |

## Fill checking and saved settings

`edt_add_form_attribute` and `edt_modify_form_attribute` take two more properties of a form
attribute:

- `fillChecking`: with `ShowError` the form's fill check reports the attribute while it is empty,
  with `DontCheck` the attribute is not checked. A column of a value-table attribute takes it too.
  The platform checks attributes of primitive and reference types, `StandardPeriod`, `ValueList`,
  `ValueTree` and `ValueTable`.
- `settingsSavedData`: the paths of the attribute that the form keeps in its saved settings. An
  entry names the attribute itself (`Период`), a field of it (`Объект.Организация`) or a short
  field name (`Организация`), which is read as a field of the attribute. On
  `edt_modify_form_attribute` the list replaces the current one, and an empty array clears it.
  A column has no such paths.

The platform keeps these paths only while the form saves its data in settings. Set
`autoSaveDataInSettings=Use` or `saveDataInSettings=UseList` on the form with `edt_modify_object`;
until one of them is set, the attribute tool returns a `warning`. `edt_form_structure` shows
`fillChecking` of an attribute the form checks and its `settingsSavedData`.

## Item placement and choice lists

`edt_add_form_item` and `edt_move_form_item` accept exactly one placement selector: `index`
(zero-based), `beforeItem` or `afterItem`. A move calculates the index after excluding the moved
item. An omitted `parent` keeps its parent; `parent=""` selects the form root. Add and modify
support `groupDirection` (alias `group`), `representation`, `showTitle`, `united`, `titleLocation`,
`maxHeight` and `verticalStretch` where the item type supports them. A column group of a table
takes `groupDirection` (`Horizontal`, `Vertical` or `InCell`) and `showTitle`; EDT creates it
vertical. An input field becomes multi-line with `multiLine` together with a `height` of two lines
or more, and `wrap` wraps its text. Unknown enums and settings for the wrong item type are
refused. `fieldType` selects `InputField`, `LabelField`, `RadioButtonField`, `CheckBoxField` or `HTMLDocumentField`. `choiceList` replaces the choices of an input or radio field:

```json
{
  "choiceList": [
    {
      "value": "all",
      "titleRu": "Все"
    },
    {
      "value": "selected",
      "titleRu": "Выбранные"
    }
  ]
}
```

A field bound to a table column can stand outside the table, for example in a panel that shows
the current row: pass `edt_add_form_item` either the column's `dataPath` (`Orders.Customer`) or a
table current-row path (`Items.<Table>.CurrentData.<Field>` /
`Элементы.<Таблица>.ТекущиеДанные.<Поле>`, validated against the table and its data source in
EDT), and a usual group outside the table as `parent`. `edt_move_form_item` does not move a
column across the border of its table, because that would change its data binding: remove the
column and add the field again.

A field can also show a property of an attribute's value, such as `Период.ДатаНачала` of a
`СтандартныйПериод` attribute. EDT's item service takes such a property for a table column and
fails, so `edt_add_form_item` creates the field unbound and then binds it to the property under
the name `Form.form` stores, `Период.StartDate`. EDT still picks the field kind and the name
(`ПериодДатаНачала`). The dry run resolves the whole path in EDT: it names an unknown property, a
column of a collection that no table of the form is bound to, and a field inside a table that is
not bound to that table's columns.

Choice values can be strings, numbers or booleans; references and enum values are not supported.
An empty list clears the choices. `edt_form_structure` returns item IDs and properties for checking
the result; on deeply nested forms pass `flat=true` for a flat preorder list with `parent` and
`depth`, `maxDepth` to cap nesting, or `rootItem` to inspect a single subtree. A dynamic-list
attribute also returns `customQuery`, `mainTable`, `queryText`, `autoSaveUserSettings`, `useAlways`
and a `listSettings` summary (`path`, `order`, `filter`, `conditionalAppearanceCount`) under `dynamicList`.
`queryLimit` bounds each returned query (default 20000, maximum 100000 characters);
`queryTextTruncated` reports omitted text.

## Command and decoration pictures

`picture` of `edt_add_form_command` and `edt_modify_form_command` takes the names `Form.form`
stores: `StdPicture.Post` for a standard picture of the platform and `CommonPicture.Logo` for a
common picture of the configuration. Standard pictures are validated against the `StdPicture.*`
registry of the project's platform version (EDT-only `StdExtPicture.*` icons are rejected before
writing so Designer XML export and `ibcmd` stay valid). Russian names are also accepted:
`БиблиотекаКартинок.Провести`, the BSL spelling, looks the name up among the standard pictures first
and then among the common ones, and stores the canonical `StdPicture.Post`. An unknown standard
picture is refused with similar names, and a missing common picture with its FQN. An empty string
unsets and removes the picture cleanly without leaving an empty `Picture` element. The answer and
`edt_property_reference` report the current picture under `picture`.

A decoration of type `Picture` or an `InputField` (embedded picture) takes its picture by the same
names, in `picture` of `edt_add_form_item` and `edt_modify_form_item`; other items refuse it.
Picture decorations and picture fields also accept `pictureColor` (`#RRGGBB`, `rgb(r, g, b)`,
`Auto`, `StyleColor.<Name>`, `StyleItem.<Name>`, `WebColor.<Name>` or `WindowsColor.<Name>`,
empty clears) and `backgroundDisplay` (`Auto`, `DontShow`, `ShowAndIncreaseSize` or
`ShowAndDontIncreaseSize`). The answer reports the current values among the item's properties.

## Managed-form properties

For `kind=decoration`, `edt_add_form_item` accepts `decorationType=Label` or
`decorationType=Picture`. When omitted, the tool selects `Picture` if the parent container
allows it, otherwise it uses EDT's default for that container. A dry run checks the container and
returns `properties.decorationType`. Apply creates the decoration through EDT with matching `extInfo`.

`edt_add_form_item` and `edt_modify_form_item` accept `fieldType=HTMLDocumentField`.
EDT initializes its `HtmlFieldExtInfo` and preserves the data path when changing the field kind.
`edt_add_form_handler` resolves its `OnClick` event (`ПриНажатии`) and the native handler signature.

- Fields support `width`, `height`, `horizontalStretch`, `verticalStretch`, `tableAutoWidth` (`Auto`, `ByData`, `None`, `ByDataAndTitle`), `editMode` (`Directly`, `Enter`, `EnterOnInput`, `Auto`), `showInHeader`, `showInFooter` and `toolTipRu` where supported. On `CheckBoxField` and `RadioButtonField`, `width` and `height` map to `itemWidth` and `itemHeight`. `LabelField`, `PictureField` and decorations accept `hyperlink`. `CheckBoxField` accepts `checkBoxType` (`Auto`, `CheckBox`, `Tumbler`, `Switcher`).
- Pages and usual groups accept `groupDirection` (including `AutoScreenTypeSensitive` for Version 8.5 two-column layout) and `scrollOnCompress`. Column groups accept `showInHeader`. Usual groups and buttons accept `showAsCard`.
- Input fields and label fields accept `passwordMode` and `format` (and input fields also accept `editFormat`) as Russian format strings. An empty string clears the Russian entry and preserves other languages. Set `autoMaxWidth=false` with `horizontalStretch=true` to stretch a field beyond its automatic maximum width.
- Input fields also accept `choiceButton`, `clearButton`, `textEdit`, `listChoiceMode`, `choiceParameters` (`{name, value}`), `choiceParameterLinks` (`{name, dataPath, changeMode?: "Clear"|"DontChange"}`) and an embedded `picture`. A `choiceList` alone does not restrict typed values; use `listChoiceMode=true` for a list-only field.
- `choiceFoldersAndItems` sets what an input field bound to a hierarchical reference lets the user choose: `Auto`, `Items`, `Folders` or `FoldersAndItems`. Other field kinds refuse it; `edt_form_structure` reports the current value.
- Tables accept `changeRowSet`, `autoInsertNewRow`, `changeRowOrder`, `readOnly`, `selectionMode` (`SingleRow` or `MultiRow`), `initialTreeView` (`NoExpand`, `ExpandTopLevel` or `ExpandAllLevels`), `initialRowActivation` (`Auto`, `Activate` or `NoActivate`), `cellHyperlinksRepresentation` (`Auto`, `AutoForSingle`, `ForAll` or `DontShow`), `header` (boolean), `showCommandBar` (`true`, `false` or `"Auto"`), `autoCommandBarAutoFill` (boolean) and `showRoot` (boolean, DynamicList tables only). Table columns support their field properties, including `width` (also on `CheckBoxField`), `editMode`, `showInHeader`, `showInFooter`, `tableAutoWidth` and `readOnly`.
- Buttons accept `defaultButton`, `buttonImportance` (`Main`, `Normal` or `Supplementary`), `showAsCard` and `toolTipRu` (writes the button's `extendedTooltip` title), including buttons inside `AutoCommandBar`. When adding a button to a command bar without `buttonImportance` (and without `defaultButton=true`), `edt_add_form_item` warns that the Version 8.5 interface may highlight the first visible button as the main one; on a table command bar it also warns when the command's `currentRowUse` is still `Auto` (set `DontUse` for table-wide commands).
- Root properties of a managed form (`autoTitle`, `autoCommandBarAutoFill`, `showTitle`, `showCloseButton`, `allowFormCustomize`, `titleRu`, `windowOpeningMode`, `scaleVariant`, `width`, `height`, `showCommandBar`, `createButtonsGroupTitleRu`, `createButtonsGroupPicture`, `useInInterfaceCompatibilityMode`, `interfaceType`, `autoSaveDataInSettings` and `saveDataInSettings`) are changed through `edt_modify_object` with the form FQN. Call `edt_property_reference` to list supported names and current values.
- `edt_form_structure` includes the native `AutoCommandBar` and its buttons. Use its returned name as `parent` when adding or moving a button, or pass it to `edt_modify_form_item` with `autoFill` to toggle standard-command autofill. The structural bar itself cannot be moved or deleted.

The `properties` map contains the observed design-time values after apply. Runtime code may override them.
Invalid options are validated as a set before any setting is assigned. Unlimited `Строка` types include an explicit empty string qualifier.

When `edt_add_form` creates a `LIST` form for a catalog or document, it includes a hidden reference column and makes the reference available to handlers through the dynamic list's use-always setting.

## A form changed on disk

A form edited outside EDT, for example `Form.form` changed by hand, reaches the model only after
EDT has noticed the change and loaded the file. A form write that came in between started from
the old model, and its export put the old form back over the edit. Now every tool on this page
that changes an existing form, and `edt_modify_object` with a form FQN, first refreshes
`Form.form` and waits until EDT has synchronized the project model with its files. The preview
reads the form the same way. When EDT does not get there in 30 s, nothing is written and the
message asks to repeat the call.

## Copying a form

`edt_copy_form` takes the form as `sourceFormFqn`, `<Type>.<Owner>.Form.<Name>` or
`CommonForm.<Name>` with English type names, and the object that gets the copy as
`targetOwnerFqn`. Both belong to one project, a configuration or an extension. Without `name` the
copy keeps the source name, so a copy into the same object needs one.
You can pass the `formFqn` returned by `edt_add_form` directly.

The copy carries the form content and the module as they are. In an object of the same kind –
catalog to catalog, data processor to data processor – references to the source object move to
the target: to the types it produces, so the main `Объект` attribute becomes the target's object,
and to its attributes, tabular sections, table fields and forms with the same names. A reference
without a pair stays with the source object, and the plan lists it in `leftovers`. So does the main
table of a dynamic list copied to another object. The text of data paths, handler names and the module are
not rewritten, so run `edt_project_errors` on the copy.

In an extension, a form copied into an adopted object belongs to the extension and gets its name
prefix; a form in an own object does not. An adopted form is not copied: its content is the
extension's version of a base form. To bring a base configuration form into an extension, adopt it
with `edt_adopt_object`.

## Duplicate form IDs

For duplicate form IDs, audit first and select paths from `audit.items`. Leave one
occurrence of each duplicate ID unselected. Preview those `itemPaths`, close the matching
form editor, then apply with its current `expectedHash`. The tool resets native allocator
caches, as does adding items, attributes and commands. `exportAccepted` confirms acceptance
of the export request; check saved `Form.form` and validation for the persistent result.
Audit and preview do not require a write token.
