---
title: "Write: metadata objects"
description: "Write tools for metadata objects: create, delete, rename, attributes and register fields, common modules, subsystems, roles and their rights, and the command interface."
sidebar:
  label: "Write: metadata objects"
  order: 4
---

These tools create, change, rename and delete metadata objects and their attributes, set
common-module properties, subsystem contents, role rights and the command interface, and
adopt objects into an extension.

Changes need a token and are returned as a plan until `apply=true` is passed; see
[Plan and apply](/tools#plan-and-apply).

| Write tool | What it does |
|------------|--------------|
| `edt_create_object` · `edt_delete_object` | Creates a new top-level object – Catalog, Document, Enum, InformationRegister, Role and the rest – through EDT's factory and the per-type initializer, and registers it in the Configuration. A role comes with its `Rights.rights`. In an extension the object is the extension's own, and its name gets the extension's prefix. Deletion uses EDT refactoring and requires `force`. The preview reports indexed references and possible uses in BSL, query text and form bindings. These uses can remain after deletion; the response does not promise a complete cascade. |
| `edt_add_attribute` · `edt_modify_attribute` · `edt_remove_attribute` | Adds or changes an attribute, register resource or dimension (`kind`, default `attribute`). Addition checks the name across all three field lists. Changes support the type, Russian synonym, comment and field options (`use`, `multiLine`, `indexing`, `fullTextSearch`, `fillChecking`, `denyIncompleteValues`, `format`, `editFormat`, `createOnInput`, `choiceParameters`, `choiceParameterLinks`). `edt_remove_attribute` removes attributes; use `edt_delete_object` with the member FQN for resources and dimensions. Invalid or inapplicable options are rejected before writing. Modification preserves the field UUID; `properties` reports the actual values. |
| `edt_add_predefined` · `edt_modify_predefined` | Adds a predefined item or folder to a `Catalog`, `ChartOfCharacteristicTypes`, `ChartOfAccounts` or `ChartOfCalculationTypes`, or changes one in place by its slash `itemPath`. `parent` addresses folders; EDT normalizes the code and checks tree-wide uniqueness, and an omitted code is auto-generated. `type` sets the value type of a `ChartOfCharacteristicTypes` item: required on add, editable on modify, and it must be contained in the owner's characteristic type (an empty owner type accepts any); folders take no type, and modify cannot clear it. Names are checked among siblings only; modify keeps the item id and refuses fields EDT marks non-editable on adopted or support-protected objects. Dry-run returns the plan; `apply=true` writes and serializes the owner's `Predefined.xml`, with a WARNING when serialization is not confirmed. Read the tree with `edt_predefined`. |
| `edt_rename` | Renames a method, metadata object or member and updates references through EDT's refactoring engine. The preview reports known affected files and the completeness of file and edit counts. Requires `force` because external uses of the old name may break. |
| `edt_adopt_object` | Adopts an object of the base configuration (including `Language` and nested members) into an extension project through EDT's own `IModelObjectAdopter`. With `extendModule=true` (and optional `moduleType`), enables the adopted object's module extension control (`Extended`) and creates an empty extension `.bsl` file when absent for `CommonModule`, `HTTPService`, `WebService`, `Catalog`, `Document`, registers, `DataProcessor`, `Report`, `Constant`, `ExchangePlan`, `BusinessProcess`, `Task`, charts, `Enum`, `DocumentJournal` and `CommonCommand`. |
| `edt_modify_object` · `edt_update_subsystem` | Sets typed settings of metadata objects (including `Configuration` settings `version`, `interfaceCompatibilityMode`, `compatibilityMode` and `briefInformationRu`; `ScheduledJob` settings `methodName`, `predefined`, `use` and `description`; `Constant` settings `type`, `fillChecking`, `choiceParameters` and `choiceParameterLinks`; `EventSubscription` settings `source`, `event` and `handler`; `FunctionalOption` settings `location`, `privilegedGetMode` and `content`/`addContent`/`removeContent`; `ExchangePlan` content with `autoRecord`; `CommonForm` settings `usePurposes` and `synonymRu`; `XDTOPackage` `namespace`; default and auxiliary forms `default*Form` / `auxiliary*Form` on objects with forms; `codeType`, `codeLength`, `descriptionLength`, `numberLength`, `posting`, `dataLockControlMode`, `dataLockFields`, Russian presentations, common-module execution flags and result reuse), sets typed root properties of a managed form (`autoTitle`, `titleRu`, `windowOpeningMode`, `scaleVariant`, `width`, `height`, `showCommandBar`, `createButtonsGroupTitleRu`, `createButtonsGroupPicture`, `useInInterfaceCompatibilityMode`, `interfaceType` and others), or adds/removes existing objects from a subsystem. Both validate the whole request before writing and show a plan. Removing subsystem members additionally requires `force=true`. `extendModule=true` (with optional `moduleType`) enables module extension on an adopted metadata object that carries BSL modules. |
| `edt_modify_role_rights` | Sets role rights on one top-level or child metadata object, role-level flags (`setForNewObjects`, `setForAttributesByDefault`, `independentRightsOfChildObjects`), data access restrictions (`restrictions` and `clearRestrictions`), and role restriction templates (`restrictionTemplates`). A right without RLS set to its default value removes the explicit entry. Changing the boolean value of a right that carries RLS is refused unless the right is also addressed in `restrictions` or `clearRestrictions`. Exports the role and its `Rights.rights`; a role without its own `Rights.rights` gets one. Unknown rights, flags, or RLS fields are refused with the allowed names. In an extension the role and the object must be the extension's own or adopted. Dry-run by default; apply needs a token. |
| `edt_modify_command_interface` | Changes `CommandInterface.cmi` of a subsystem section: the visibility of a command in common and by role, its group within its panel, the order of a group, or a return to the default. Takes the names `edt_command_interface` prints. An adopted subsystem without its own `CommandInterface.cmi` gets one. Dry-run by default; apply needs a token. |
| `edt_enable_configuration_editing` | Enables edits in a project on full support. Objects of suppliers converted from full support start locked. |
| `edt_modify_configuration_support` | Changes support rules for selected objects of a connected supplier. |

## Configuration support

Use `edt_configuration_support` with `projectName` to find the connected suppliers
and their IDs. Add `fqns` to see the supplier's rule and the project's support mode
for each object under that supplier. `edt_support_status` checks whether EDT allows direct editing.

For example, to prepare a configuration based on a library, pass these arguments
to `edt_modify_configuration_support`. Replace the supplier ID and module name
with values from your project.

```json
{
  "projectName": "DemoConfiguration",
  "supplierId": "9140cba5-822d-4bed-89ba-f631781a0773",
  "fqns": ["Configuration", "CommonModule.PrintingOverrides"],
  "mode": "CHANGES_ALLOWED"
}
```

The preview lists the old and new rule for each affected object and flags a
supplier warning when present. Add `"apply": true` to the JSON object to apply the
changes. `applied` confirms the model update. `exportScheduled` confirms EDT
accepted the request to write the settings to disk. Select `CANCELLED` to remove
selected objects from support when their supplier allows it.

For a project on full support, preview and apply `edt_enable_configuration_editing`
with `projectName`. Add `"apply": true` to perform the transition. By default the tool starts
objects of the converted suppliers in `CHANGES_NOT_ALLOWED` mode; pass `changesAllowedMode`
(for example `CHANGES_ALLOWED`, matching the EDT 2027.1 dialog default) and
`changesNotRecommendedMode` (`CHANGES_NOT_ALLOWED`, `CHANGES_ALLOWED` or `CANCELLED`) to
choose another initial mode. Use the example above to change individual objects afterward.

To restore `CHANGES_NOT_ALLOWED`, use the same tool with that mode. The bridge
compares each selected top-level object with the recorded supplier release in
EDT's library repository. It checks metadata and module contents. The check
allows the presence of a supply or support rule on only one side when the object
contents match. If EDT reports a change in any object or the supplier release is
unavailable, the entire request is rejected. Apply runs a fresh comparison and
writes only the support rules.

Save the object's editors first. If EDT requires changing child objects
together with the selected object, the tool rejects the request.

## Deleting an object

`edt_delete_object` separates EDT's indexed references from lexical candidates in `referenceAudit`.
`scanComplete` describes the stated file scan; `complete=false` keeps semantic coverage explicit.
Check `countIsLowerBound`, errors and samples before deciding to force deletion. After apply,
`deletionConfirmed` confirms target absence in the live BM model. `remainingPossibleReferences`
and `retainedFormControls` report the observed remaining uses and controls with cleared data paths;
the response states the limits of the export wait and after-audit.

## Metadata objects and members

`edt_create_object` accepts `HTTPService`, `Subsystem`, `ScheduledJob`,
`EventSubscription`, `FunctionalOption`, `CommonForm` and `XDTOPackage` in
addition to the standard data types. Pass initial settings in `properties`, for
example `rootURL` for an HTTP service, `includeInCommandInterface` for a
subsystem, `methodName`/`predefined`/`use`/`description` for a scheduled job,
`source`/`event`/`handler` for an event subscription,
`location`/`privilegedGetMode`/`content` for a functional option, `usePurposes`
for a common form, or `namespace` for an XDTO package. Creating a `CommonForm`
also generates its `Form.form` and module; creating an `XDTOPackage` also
creates its `Package.xdto`. Add routes with `edt_add_route` and subsystem
members with `edt_update_subsystem`.

Use `edt_add_attribute` with `kind=enumValue` and `ownerFqn=Enum.OrderState`
to add an enumeration value. Use `kind=tabularSection` with a catalog or
document as the owner to add a tabular section. Both take `name` and optionally
`synonymRu`. To add a column, pass the section as the owner, for example
`Document.Order.TabularSection.Lines`, and specify the column type.
`edt_metadata_details` on the enumeration or document shows the new members.
Attributes and tabular sections of the same catalog or document must have distinct names.

Use `edt_property_reference` to check the current and accepted properties before
calling `edt_modify_object` or `edt_modify_attribute`. The available properties
depend on the object's kind. On `Configuration` they include `version`,
`interfaceCompatibilityMode`, `compatibilityMode` and `briefInformationRu`. On
objects with forms they include `default*Form` and `auxiliary*Form` slots, which
accept the name or FQN of an existing form of that object or an empty string to
clear the assignment. On `FunctionalOption` and `ExchangePlan`, `content`
replaces the member list (an empty array clears it), while `addContent` and
`removeContent` update it incrementally; every target FQN is verified in the
live model before writing. For `ExchangePlan`, each entry in `content` or
`addContent` is either an FQN string (defaulting `autoRecord` to `Deny`) or an
object `{"object": "<FQN>", "autoRecord": "Allow" | "Deny"}`.

On attributes, register dimensions, register resources, tabular-section
attributes and constants (for features present on the EMF class),
`edt_add_attribute`, `edt_modify_attribute` and `edt_modify_object` support
`fullTextSearch` (`Use` / `DontUse`), `fillChecking` (`DontCheck` / `ShowError`),
`denyIncompleteValues` (register dimensions only), `choiceParameters` (array of
`{"name": "...", "value": ...}` with boolean, number, string, enum or predefined
reference, or array values) and `choiceParameterLinks` (array of
`{"name": "...", "dataPath": "...", "valueChange": "Clear" | "DontChange"}`).
Other properties include constant value types, code and number lengths and
types, document posting, data locking, presentations, field indexing, input
formats and create-on-input behavior.

## Register fields

`edt_add_attribute` and `edt_modify_attribute` accept `kind`: `attribute` (default),
`resource` or `dimension`. Resources and dimensions require an owner that supports
that field list. The operations support information, accumulation, accounting and
calculation registers. Existing calls without `kind` continue to address attributes.

Addition checks names case-insensitively across the owner's `attributes`, `resources`
and `dimensions`, including a second check in the write transaction. A collision returns
`nameAvailable=false` and the exact `conflictingFqns`. The dry-run writes nothing.

For accumulation, accounting and calculation register resources, use one explicit
`Число` type, for example `Число(15,2)`. Non-numeric, composite, reference and defined
types are refused for these resources before writing. Information-register resources
retain the general type syntax. An explicit `kind` selects that list even if an old
configuration already contains the same name in another list; duplicate names inside
the selected list are refused.

For example, preview a resource addition:

```json
{
  "projectName": "Demo",
  "ownerFqn": "InformationRegister.Versions",
  "kind": "resource",
  "name": "Version",
  "type": "Строка(20)"
}
```

To change that field, call `edt_modify_attribute` with the same owner, name and kind,
and at least one of `newType`, `newSynonymRu` or `newComment`. An empty synonym or
comment clears it; omitting a property keeps it. Changing the type returns a warning
about data and code compatibility. Both operations require `apply=true` to write.
The response distinguishes an in-memory commit from an accepted export request;
acceptance does not confirm that serialization has finished.

`edt_remove_attribute` continues to remove attributes only. If a modify/remove call
addresses a resource or dimension as an attribute, the response names the actual
member FQN and suggests `kind`, `edt_delete_object` and `edt_rename`. Delete or rename
those members through the latter tools, using `targetFqn`, for example
`InformationRegister.Versions.Resource.Version`.

## Renaming

`edt_rename` accepts `method="CommonModule.Api.Run"`, or `methodName="Run"` with an owner FQN
or `modulePath`. It uses EDT's method refactoring. The preview lists `affectedFiles` with change
and edit counts before `apply=true, force=true`. Save affected editors before applying a rename.
`nativeTextEditCount` counts the text edits exposed by EDT. Model changes can have
`editCount=null` and `editCountComplete=false`; `changeCount` still reports the operations.
Metadata mode also returns `targetPath`. Some metadata refactoring items expose no file mapping:
`coverageComplete=false`, `unmappedItemCount` and `unmappedItems` identify that partial preview.
The known file list is then a subset; inspect the native `items` before applying.

## Roles

`edt_create_object` with `objectType="Роль"` creates a role together with its `Rights.rights`.
The rights file is a model object of its own, which EDT's New Role wizard adds next to the role.
The bridge creates it in the same step and fills it the way the platform designer fills a new role:

- In a configuration, the role sets the main window modes and the analytics system client on the
  configuration. A configuration in an older compatibility mode lacks some of these rights, and
  they are left out.
- In an extension, the role is the extension's own and sets no rights, because an extension cannot
  set rights on the configuration.

In both cases rights are not set for new objects and are set for attributes and tabular sections
by default. The preview lists the starting rights in `rights`. After `apply=true`, `rightsFqn`
names the rights file.

In an extension, the name of a new object gets the extension's prefix unless it already starts
with it; the check ignores case. This applies to every object type, not only to roles. `name` is
the name the object gets, `namePrefix` is the prefix, and `requestedName` is the name as passed
when the prefix was added.

Set rights on objects with `edt_modify_role_rights`, one object per call, after the role exists.
Supported child metadata targets include attributes (`Catalog.<Name>.Attribute.<Attr>`), tabular
sections and their attributes (`Catalog.<Name>.TabularSection.<TS>.Attribute.<Attr>`), standard
attributes (`Catalog.<Name>.StandardAttribute.<Attr>`), commands, register dimensions and
resources, HTTP methods (`HTTPService.<Service>.URLTemplate.<Template>.Method.<Name>`), and web
service operations (`WebService.<Service>.Operation.<Name>`). Read the same target with
`edt_role_rights`.

`edt_modify_role_rights` also updates role-level boolean flags (`flags`: `setForNewObjects`,
`setForAttributesByDefault`, `independentRightsOfChildObjects`), data access restrictions
(`restrictions` mapping a right name to `[{"condition": "...", "fields": ["..."]}]`, or
`clearRestrictions` to remove RLS), and role restriction templates (`restrictionTemplates` mapping
a template name to a condition string, or `null` to remove). Omit `object` when changing only
role-level `flags` or `restrictionTemplates`. Changing the boolean value of a right that carries
RLS is refused unless the same call also addresses that right in `restrictions` or
`clearRestrictions`. The write response lists only changed items in `changes`, `flagChanges`,
`restrictionChanges`, and `templateChanges`.

An own role of an extension sets rights on the extension's own and adopted objects, so adopt a
base object with `edt_adopt_object` first. `edt_role_rights` and `edt_modify_role_rights` also
accept a role without its own `Rights.rights`, such as a main role created by the New
Configuration Extension wizard. The first write of rights creates the file.

For example, preview a role in an extension with the prefix `Расш_`:

```json
{
  "projectName": "DemoExt",
  "objectType": "Роль",
  "name": "Менеджер"
}
```

The plan names `Role.Расш_Менеджер`. After `apply=true`, adopt `Catalog.Товары` and give the role
the rights to read it:

```json
{
  "projectName": "DemoExt",
  "role": "Role.Расш_Менеджер",
  "object": "Catalog.Товары",
  "rights": {"Read": true, "View": true}
}
```

## Common modules and subsystems

For a new common module, `edt_create_object` accepts a `properties` object. The same object goes
to `edt_modify_object` for an existing module: `global`, `server`, `externalConnection`,
`clientManagedApplication`, `clientOrdinaryApplication`, `serverCall` and `privileged` are booleans;
`returnValuesReuse` is `DontUse`, `DuringRequest` or `DuringSession`. Adopted modules retain the
base configuration's execution flags. Pass `extendModule=true` to `edt_adopt_object` or `edt_modify_object` to enable extending the
module of an adopted metadata object without replacing its body. Omitting `moduleType` extends the
primary module (`Module`, `ObjectModule`, `RecordSetModule`, `ValueManagerModule`, `ManagerModule`
or `CommandModule`); pass `moduleType` explicitly (or `all`) to select another module slot on
multi-module objects such as catalogs, documents, registers or constants.
`edt_update_subsystem` takes `fqn` and arrays of object FQNs in `add` and `remove`.
Creating and adopting objects preserve an already alphabetic Configuration list, ignoring case.
A list in a custom order keeps that order and receives a new object at the end.

`edt_modify_object` also accepts a managed form FQN with `properties`: `autoTitle`, `showTitle`,
`showCloseButton` and `allowFormCustomize` (booleans), `titleRu` and `createButtonsGroupTitleRu`
(strings, empty clears), `createButtonsGroupPicture` (picture reference, empty clears),
`showCommandBar` (`true`, `false` or `"Auto"`), `useInInterfaceCompatibilityMode` (`Any`, `Taxi`,
`Version85`), `interfaceType` (`Any`, `Taxi`, `Version8_5`), `windowOpeningMode` (`Independent`,
`LockOwnerWindow`, `LockWholeInterface`), `scaleVariant` (`Auto`, `Compact`, `Normal`,
`NormalIfPossible`), `width` and `height` (nonnegative integers), `autoSaveDataInSettings`
(`DontUse`, `Use`) and `saveDataInSettings` (`DontUse`, `UseList`), which decide whether the form
saves the `settingsSavedData` of its attributes.
Call `edt_property_reference` on the form FQN to inspect available properties and current values.
`extendModule` applies to adopted metadata objects with BSL modules, not to forms.
