---
title: "Write: projects and builds"
description: "Write tools for projects: extension and external object projects, import, cleaning and deletion, builds of .cfe, .epf and .erf files, and EDT applications."
sidebar:
  label: "Write: projects and builds"
  order: 8
---

These tools create, import, clean and delete projects, build `.cfe`, `.epf` and `.erf`
files, edit project metadata, and manage EDT applications.

Changes need a token and are returned as a plan until `apply=true` is passed; see
[Plan and apply](/tools#plan-and-apply).

| Write tool | What it does |
|------------|--------------|
| `edt_import_project` | Registers an existing EDT project directory or creates a project from a 1C:Enterprise configuration. Registering a directory leaves its files in place. Reopening an already registered project preserves its settings and infobase associations. |
| `edt_applications` | List native EDT applications for an open project (`action=list`). `associate` links an existing registered infobase by exact name or UUID and reuses an existing application. It does not update the database. `start` launches a thin client for an infobase application; `stop` uses its id from the list; mutations are dry-run by default and require a token. Stop is limited to the process returned to this bridge. If it is still exiting, re-read `bridgeSession` with `list` to confirm completion. |
| `edt_create_extension` · `edt_create_external_object` | Create a configuration extension or an external object project. The extension uses `IExtensionProjectManager`; its root Configuration is adopted from the base configuration as in EDT's wizard, and a name prefix, purpose, synonym, and optional `keepMappingToExtendedConfigurationObjectsByIDs` (`keepMappingByIds`, default `true`; `false` for detachable extensions) are set. `edt_create_external_object` accepts `kind=processor` (default) or `kind=report`, optionally with `baseProjectName`. Dry-run returns the object type and FQN; apply creates the project through `IExternalObjectProjectManager`. With `projectName` it adds the object to that existing external objects project instead; see [Several objects in one project](#several-objects-in-one-project). `synonymRu` sets the object's Russian synonym. Add its managed form and build an `.epf` or `.erf` with `edt_dump_external_object`. |
| `edt_modify_external_object` | Edits the Russian synonym, comment or main form of an existing external data processor or report. Reports also have settings and variant forms and a main data composition schema. |
| `edt_modify_extension` | Edits `Configuration.mdo` metadata and extension control settings of an existing EDT extension project: synonym in the default language, comment, vendor, version, name prefix, purpose (`configurationExtensionPurpose`), `keepMappingToExtendedConfigurationObjectsByIDs` (`keepMappingByIds`), `compatibilityMode`, `configurationExtensionCompatibilityMode`, `interfaceCompatibilityMode`, `defaultRunMode`, `compatibilityModeExtension`, `interfaceCompatibilityModeExtension`, `mainSectionCommandInterfaceExtension` (`mainSectionCommandInterface`) and `defaultRunModeExtension`. |
| `edt_clean_project` · `edt_delete_project` | Clear build results or remove a project. The clean operation invokes EDT's "Clean" function, reports problem counts before and after, and waits for the count to stabilize so validation can run again. For one module changed on disk, use `edt_project_errors` with `refresh=true`. Project removal uses the Eclipse workspace to update its resource tree and requires `force` because it cannot be undone. |
| `edt_build_extension` · `edt_dump_external_object` | Builds the binaries: a `.cfe` from an extension project, an `.epf` or `.erf` from an external data processor or report. Both can go around EDT's platform resolver when it serves no thick client. They export designer XML in-process, then assemble the file with a full on-disk 1C install in a temporary infobase that is deleted afterwards, or in a copy of a file infobase that carries the base configuration: the one `infobase` names, otherwise the one `EDT_BRIDGE_DUMP_INFOBASE` names. Types of the base configuration, and a borrowed form that excludes Post or Write, resolve only there; see [Build with the base configuration](#build-with-the-base-configuration). `logPath` keeps the platform's build log next to the artefact. An empty spreadsheet template is exported as the empty document DESIGNER writes for it; `method` names such templates. The dump falls back to the on-disk route when EDT's own dumper refuses, `route` pins it to `edt` or `disk`, `infobase` takes it to the disk, and the auto-dump generation is put back if the refusal switched it off. A build that succeeded names its route in `method` and leaves out what EDT's own dumper said; a failed build keeps it in `nativeError`. |
| `edt_import_external_object` | Imports an existing `.epf` or `.erf` into a new EDT project, optionally with `baseProjectName`. Uses EDT or a full platform installation to unpack XML, then the native EDT importer. The source is preserved and the tool removes its own partial project after a failed import. |

## Import a configuration

Set `mode=configuration`, give the new project a `name`, and pass the path
to a directory containing `Configuration.xml` or a `.cf` file. EDT creates the
project in its current workspace. Importing a `.cf` requires a compatible local
1C:Enterprise thick client to extract the configuration into temporary XML files.
Use `apply=true` to create the project. For a large configuration, add `async=true`
and follow the import with `edt_job_status`.

## Several objects in one project

An external objects project can hold several processors and reports. To add one to an
existing project, call `edt_create_external_object` with `projectName`. The object gets the
project's base configuration, platform version and script variant, so the main attribute of
its forms is named `Объект` in a Russian project. `baseProjectName` and `scriptVariant` may only
repeat the project's own values, and the name must be free among the project's processors and
reports. The dry-run names the project, its base project and script variant; apply writes the
object's `.mdo`, and `edt_dump_external_object` then builds it by `objectName`.

## Edit project metadata

Call `edt_property_reference` with the project name and the root FQN, such as
`ExternalReport.Summary` for an external report or `Configuration` for an extension.
It returns current values and, for reference properties, the available forms or templates.

For an external object, pass `projectName`, `fqn` and the properties to change.
Reference values take a member name, such as `SummaryForm`, or its full FQN.
The forms must be managed forms of that object. The main data composition schema must
be a template of that type in the same report.

For an extension, pass `projectName` and the properties to change. `purpose` (alias
`configurationExtensionPurpose`) accepts `Customization`, `AddOn` or `Patch`. `compatibilityMode`
and `configurationExtensionCompatibilityMode` accept a version literal such as `8.3.24` or `8.5.1`,
or `DontUse` to unset. `interfaceCompatibilityMode` and `defaultRunMode` accept the platform enum
literals. Control flags in `<extension>` (`compatibilityModeExtension`,
`interfaceCompatibilityModeExtension`, `mainSectionCommandInterfaceExtension` with alias
`mainSectionCommandInterface`, and `defaultRunModeExtension`) accept `None` (alias `DontUse`),
`Checked`, `Extended` or `Notify`. The version is the extension's own metadata version.
Read the current values through `edt_property_reference` or `edt_metadata_details` on `Configuration`.
Infobase registration settings are available through `edt_extension_properties`, which also includes
`projectMetadata` when `projectName` is supplied.

Both tools validate the whole request and return `changes` with `before` and `after`.
Repeat with `apply=true` to save. `serialized` confirms the model was exported to project files.

## Application association

Application association uses the active EDT context, including the Git branch.
`associationVerified` confirms the saved relation; `verified` confirms its native application.
Repeated calls reuse the application and do not update the database.

## Full clean

For full clean, inspect `stage`, `completedStages`, elapsed time and cancellation/status details.
`ok=false` with `applied=true` reports a later failure after clean changed build state. Job state
alone does not establish the cause of cancellation.

## Build with the base configuration

The platform resolves every type an external object or an extension names against the
configuration of the infobase the build runs in. An empty temporary infobase knows only platform
types. A form attribute of a catalog or enumeration type of the base configuration then fails the
build of an `.epf` or `.erf` with an XDTO exception, and ibcmd refuses an extension whose borrowed
form excludes Post or Write.

Pass `infobase` to build in a copy of a file infobase that carries the base configuration: its
name or uuid in `edt_infobases`, or its absolute path (the directory, its `1Cv8.1CD`, or
`File="...";`). The build copies the data file to a temporary directory; the infobase itself is
neither opened nor changed. A server infobase cannot be copied this way and is refused. Without
`infobase` the build takes the infobase `EDT_BRIDGE_DUMP_INFOBASE` names, otherwise an empty one.
`infobase` and `infobaseSource` in the answer name the infobase used and where it came from.

For `edt_dump_external_object`, `infobase` takes the build to the platform found on disk: EDT's own
dumper builds only in an application of the base project and takes no infobase from the call. With
`route=auto` the build goes straight to the disk; `route=edt` with `infobase` is refused.

An infobase with the base configuration can be made from its `.cf`: `edt_create_infobase` loads the
file given in `cf` as the initial configuration.
