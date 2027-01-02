# Changelog

**English** · [Русский](docs/ru/CHANGELOG.ru.md)

Notable changes to EDT-Bridge, newest first. Entries are grouped by day; the heading names the
latest version released that day. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). The plugin jar and the
`edt-bridge-mcp` wrapper share one version number.

Each released entry ends with a link to the pull request it came from –
`([#12](https://github.com/keyfire/edt-bridge/pull/12))`. That is why changes come in through pull
requests: an entry without such a link is unfinished, because the reader has no way from the line
to the code and the reasoning behind it.

## 2027-01-02 – 0.85.0

### Added

- `edt_validate_query` now catches `PRESENTATION()` calls nested inside other query functions and flags unindexed temporary tables with `SU151` warnings across single and batch queries. When date functions fail with a period-kind error, the response also points to unquoted period keywords.
- `edt_modify_dcs` now supports quick filters, data parameters with generated user-setting UUIDs, calculated fields, field minimum-width appearance, and parameter availability, restriction, and default values. It returns `resultHash` at the top level and explains hash conflicts with the current hash and batch `edits` guidance, while `edt_replace_dcs` auto-escapes raw ampersands in query text.
- `edt_add_form_item` now accepts a batch `items` array with rollback reporting, supports `titleLocation` and `readOnly` on fields, and returns placement hints for button groups, pictures, and indexes. `edt_modify_form_item` accepts an optional `properties` wrapper alongside flat fields while keeping top-level fields authoritative.
- `edt_test_form` now supports per-scenario `form` and `highlights` overrides, `screenshotScenario` selection, `select_page` steps, `assert_messages` hints for substring and exact matches, and `artifactSha256` digests for external objects and extensions. Saved screenshot paths are also returned directly in the answer and `structuredContent`.

### Changed

- Refactored the MCP tool registry, Java gateways, semantic index helpers, and the Python `test_runner` package into focused modules, retiring the legacy `CheckButton` path and obsolete SWT form renderer. BSL and web-DOM scenario steps now share an aligned action matrix, and large `read_table` outputs are compacted consistently across web and thin clients.
- `edt_write_spreadsheet` now lets callers omit `expectedHash` when writing to a newly created empty template, and `edt_spreadsheet_render` warns about narrow pixel-like columns and clipped cell text. `edt_metadata_details` exposes `AccumulationRegister` register type, `edt_search_modules` warns on unfiltered scans of large projects, and `edt_form_render` flags unrecognized data keys and long `autoMaxWidth` fields.

### Fixed

- Generated form handler stubs now land inside standard BSL regions without nesting into existing regions, and `edt_form_render` draws `AutoCommandBar` even when its model `visible` flag defaults to false. `edt_adopt_object` rejects standard attributes with a clear explanation, and `edt_modify_object` rejects declarative `conditionalAppearance` on adopted extension forms during dry-run.
- `edt_test_form` web runs now dismiss extension prompts before reading forms and after clicks, ignore Version 8.5 cloud submenus during toast capture, deduplicate notifications, list available fields on selector errors, surface unexpected dialog text directly, and resolve `UsualGroup` containers in highlights. Guarded optional `playwright` imports in `test_runner` so unit tests pass in environments without Playwright installed.

## 2026-12-31 – 0.84.1

### Added

- `edt_create_object` and `edt_modify_object` now create and edit `CommonCommand` objects, including their `group` reference to standard command groups and custom `CommandGroup.<Name>` entries. In extensions, missing base command groups return an adoption hint for `edt_adopt_object`.
- `edt_command_interface` and `edt_modify_command_interface` now support `MainSection` (`MainSectionCommandInterface`) alongside subsystems. Explicitly setting command visibility or placement creates and writes `.cmi` files on disk even when the command already sits in its default group, while repeated calls stay idempotent.
- `edt_validate_query` now validates queries from an extension module against its base configuration project automatically, removing cross-project lookup errors when inspecting extension code.

### Changed

- `edt-bridge-mcp doctor` now reports when a running bridge answers with a different version than the jar installed in `dropins`. On `NoClassDefFoundError` or `LinkageError` from the bridge, both the Java server and Python wrapper now suggest restarting EDT and running `edt-bridge-mcp doctor`.
- `edt_add_form_item` now accepts `groupType: "usual"` as an alias for `USUAL_GROUP` and ignores `showTitle: false` on a `CommandBar` with a warning instead of failing the call. `edt_add_form_command` suggests close standard picture names (`Save`, `Update`, and similar aliases), and `edt_module_text`, `edt_form_structure`, and `edt_test_form` normalize shorthand `ManagerModule` and omitted `.Form.` paths.
- `edt_test_form` now expands `"Подробно"`, `"Техническая информация"`, and `"OpenReport"` inside web-client error modals, keeps the 1C dialog text at the start of `error`, deduplicates repeated browser console lines, and collects panel messages, `1Cv8Log` entries, and `httpd-error.log` tails on errors.

### Fixed

- `edt_add_form_attribute`, `edt_modify_form_attribute`, and `edt_remove_form_attribute` with `columnOf` targeting a `DynamicList` now write directly to `DynamicListExtInfo.fields` (preserving `valueType` and title) instead of adding `<columns>` blocks. This avoids `SU121` warnings and keeps `ibcmd config import` from rejecting `DynamicList` data paths on adopted extension forms.
- `edt-bridge-mcp self-update` now retries transient TLS, network, and HTTP 5xx/429 errors when querying GitHub Releases or downloading assets and wheels instead of aborting on a single dropped connection.
- `edt_add_form_attribute`, `edt_modify_form_attribute`, and `edt_modify_object` no longer lose changes to attributes, `DynamicList` query text, or `conditionalAppearance` on borrowed extension forms. Form writes now record changed extension properties, keep `DynamicListExtInfo` fields in sync with added columns, verify the serialized `Form.form` on disk, and avoid 30-second disk-sync stalls.
- `edt_test_form` in Version 8.5 web clients no longer marks visible items inside `Pages` tabs as `offscreen`, no longer aborts `expect_error_dialog` steps early through the overlay poller, dismisses matched web error dialogs through real pointer and keyboard events, and activates table rows automatically on `action: "input"` into form table columns.
- Multi-scenario `edt_test_form` web runs no longer hang on `reopen` between scenarios or crash the Version 8.5 Go to URL dialog. Intermediate scenario captures now read the form and take screenshots without suspending page JavaScript via CDP, keeping the 1C test client session responsive, and `Shift+F11` navigation types links through keyboard events and submits with `Enter` instead of `fill()` plus `Tab` and button click.
- `edt_test_form` scenarios no longer fail on every `click` step with a read-only object field error on `Key` (`Клавиша`). In `0.83.1`, the `OpenFormKeys` and `ActiveOpenedForm` helpers assigned a local variable named `Key`, which collides with the read-only `Key` system enum in the 1C:Enterprise global context. The helpers now use `FormKey` and `FormKeys`, and a regression test checks embedded BSL modules against reserved platform globals.

## 2026-12-30 – 0.83.1

### Added

- Added `edt_add_form_parameter` to add parameters (`FormParameter`) to managed forms with dry-run preview, duplicate-name checking, `type` or composite `types` parsing, `keyParameter`, and `comment`. `edt_form_structure` now also returns `keyParameter` and `comment` on form parameters.
- `edt-bridge-mcp export` now accepts `--output` as a synonym for `--out` and `--configuration-files`, rejecting conflicting values if more than one output flag is passed.
- `edt_modify_object` now supports declarative `parameters` on managed forms. Pass an array of `{name, type, keyParameter?, comment?}` objects to define or replace form parameters, or an empty array to clear them. Types resolve through the same parser as `edt_add_form_attribute`, and `edt_property_reference` now lists `parameters` alongside other form settings.

### Changed

- `read_form` steps in `edt_test_form` web-client runs now cap form-table cell reads per table (80 cells, at least 2 rows) and skip unused tail-row reads, avoiding minute-long stalls on wide document tables already captured by `webForm`. Explicit `read_table`, `assert_table`, and `assert_table_size` steps remain uncapped.
- `edt_test_form` and `edt_unit_tests` now skip the post-apply `ibcmd extension list` call when extension names match as expected, confirming the exact name and clearing safe mode in one `ibcmd extension update` call (3 `ibcmd` calls per extension instead of 4–5). In `edt_unit_tests`, `extension update` is also skipped for already-unrestricted preinstalled extensions such as `YAXUNIT`, while case differences and name mismatches fall back lazily to a single cached listing.
- `edt_test_form` and `edt_unit_tests` now skip the pre-load `ibcmd extension list` call and batch post-apply verification into a single listing. This avoids extra `ibcmd` startups when loading configuration extensions while still resolving canonical extension names and catching name mismatches.
- Raised the web observation item limit in `edt_test_form` from 64 to 128 so wide enterprise forms do not truncate tables and spreadsheets during web checks.

### Fixed

- `edt_test_form` scenarios now switch the active form target immediately after a `click` opens a new non-system child form while the parent form stays open. Follow-up `read_form` steps and web captures now read the opened child form instead of scanning the background parent form and reporting a title mismatch. In Version 8.5 web clients, closing leftover docked forms also matches `Ctrl+F4` tab close tooltips and falls back to `Control+F4` when no close button selector is present.
- Multi-scenario `edt_test_form` runs in the Version 8.5 web client no longer hang when a scenario leaves a docked child form or work-area dialog open inside the main window. Between scenarios, the driver now closes leftover main-window forms, discards unsaved-changes prompts, bounds client window activation and close timeouts, and falls back to the top-level `navigationLink` before opening the next scenario.
- `edt_test_form` scenarios now re-bind to a live form when a `click` closes the active child or modal form. Previously, follow-up steps such as `read_form` or `click` called `GetChildObjects` on the closed form handle and failed with a context method error; the driver now falls back to the active window form, the original parent form, or another open form.
- `edt_test_form` in web-client mode now collects buttons placed in the Version 8.5 docked-form top command bar (`topCommandBarArea`) outside `formN_mainGroup`. They appear in `webForm` without false `offscreen` flags and resolve cleanly in `highlights` by item name or caption while staying isolated to the active form prefix.
- `edt_modify_object` now includes `filter` rules in `conditionalAppearance` previews and diff checks, resolves `StyleItem.<Name>`, `StyleColors.<Name>`, and `ЦветаСтиля.<Name>` color references alongside `#RRGGBB` and `style:<compositeId>`, and documents the full rule schema in `edt_property_reference`.
- `edt_test_form` scenarios now follow a newly opened child or modal form automatically when a `click` button or field selector does not exist on the original parent form, switching the active target so subsequent steps continue on the child form.
- `edt_modify_object` now accepts array values for `conditionalAppearance` on managed forms instead of rejecting them as non-primitive property values.
- MCP calls that carry the client-injected `toolSummary` field no longer fail strict argument validation on core bridge tools, local wrapper tools, `edt_tool_help`, or plugin tools. Both the Python wrapper and the Java server strip undeclared `toolSummary` before checking arguments, while any tool that explicitly declares `toolSummary` in its schema still receives it. All other unknown parameters continue to fail with closest-match suggestions.

## 2026-12-28 – 0.81.1

### Fixed

- `edt_test_form` no longer fails to compile the embedded launcher (`EdtBridgeReportLoader` / `EdtBridgeFormLauncher`) on external reports and print forms. In `0.81.0`, the `ResolveFormParamValue` helper named its parameter `Val`, which is a reserved BSL keyword and broke module compilation on line 110.

## 2026-12-27 – 0.81.0

### Added

- MCP responses in the Java server and Python wrapper now duplicate any JSON object from `content[0].text` into `result.structuredContent`, staying in sync with `PersonalDataFilter` redaction. Clients read structured objects directly without re-parsing text payloads.
- `edt_semantic_search` now builds a memory-mapped dense `float16` vector matrix next to `index.sqlite` during indexing (or lazily on first search) and keeps it cached in-process. Search no longer scans hundreds of thousands of SQLite rows per call, cutting query latency from tens of seconds to fractions of a second.
- `edt_project_errors` and `edt_module_text` now detect unreadable project files (`Permission denied`) instead of silently skipping them. `edt_project_errors` reports an explicit `ERROR` with the file path, while `edt_module_text` returns `permissionDenied: true` with owner and permission details.
- `edt_modify_dcs` now supports report-variant editing actions: `addGrouping` (`includeDetails`, `parentGroup`, `replaceStructure`), `setSelection`, `setOrder`, and `setOutputParameter`. `edt_read_dcs` reports `detailedRecords: true` in variant structures, and `edt_add_template` seeds a valid starter `<DataCompositionSchema>` with a `Local` data source.
- `edt_test_form` now accepts `formParameters` (resolving `e1cib/data/...` strings to live references), `assignedCommand` for testing commands of additional reports and data processors, and `choose: true` on `input` steps to pick reference values from lists. For `.epf` and `.erf` files, `form` is now optional and defaults to `DefaultForm` or the standard DCS report form.
- `edt_spreadsheet_render` now embeds the rendered PNG directly as an MCP `ImageContent` block (`includeImage: true` by default), and `edt_write_spreadsheet` supports bottom cell borders via `borderBottom`.
- Added non-interactive CLI wrappers for 1C:EDT 2027.1+ commands: `edt-bridge-mcp change-platform-version` (`changePlatformVersion` with `--target-version`, `--use-fast-ibcmd`, `--change-compatibility-mode`, `--strict-conversion`, `--with-extensions` / `--extension`, `--resume` / `--discard`), `edt-bridge-mcp clean-refs` (`experimental:clean-refs`, dry-run by default until `--apply`), and `edt-bridge-mcp fix-form-ids` (`fix-form-element-ids`, with automatic temporary workspace for `--project-path`). All three reject older EDT installs before starting `1cedtcli`.
- `edt_enable_configuration_editing` now accepts optional `changesAllowedMode` and `changesNotRecommendedMode` (`CHANGES_NOT_ALLOWED`, `CHANGES_ALLOWED`, `CANCELLED`). Both default to `CHANGES_NOT_ALLOWED` for safety, while `changesAllowedMode="CHANGES_ALLOWED"` matches the new EDT 2027.1 dialog default.
- Full compatibility with 1C:EDT 2027.1 alongside 1C:EDT 2026.2 in a single plugin jar. The bundle compiles and runs on both EDT pools, and `edt_compare_configurations` exposes the new `NAME_THEN_UUID` matching strategy on EDT 2027.1+ (returning a clear version requirement error when requested on EDT 2026.2).

### Changed

- `edt_project_errors` now places `total`, `bySeverity`, and `problems` first in its response, hides verbose `diagnostics` and `modelStatus` behind `details: true` (still included automatically when degraded), and skips the three-second quiet wait when the project is clean and unchanged.
- `edt_form_structure` (`section`, `kindFilter`, `compact`), `edt_metadata_details` (`sections`), and `edt_projects` (`details`, plus `rootFqns` for external objects) now support filtered and compact views to trim noise on large forms and workspaces.
- `edt_dump_external_object` with `route="auto"` now routes standalone external objects without an associated developing infobase straight to the fast platform dumper, skipping the failing EDT attempt, and omits `logPath` when no log file was created.
- `edt_support_status` now resolves child FQNs such as `*.Form.*` through their owning metadata object (reporting `resolvedFromOwner`), and `edt_add_method` accepts `createRegion` and suggests `edt_add_form_handler` when adding a standard form event name.
- Isolated `TEMP` and `TMP` per `1cedtcli` launch on Windows in `edt-bridge-mcp`. Concurrent launches of different EDT versions (such as 2026.2 and 2027.1) no longer overwrite each other's shared `%TEMP%\1cedt.ini` and `%TEMP%\1cedtcli-startup.txt`.
- `edt_form_render` with `engine="edt"` now probes EDT's buffered offscreen renderer reflectively: it continues to work on EDT 2026.2 and earlier, and returns a clear diagnostic message on EDT 2027.1+ (where EDT removed buffered offscreen rendering), recommending `engine="client"` or `edt_test_form`.

### Fixed

- `edt_add_form` no longer appends a duplicate `.Form` suffix to the returned `formFqn`, creates an empty `Module.bsl` from EDT when the generator omits it, and reports `formFqn` and `defaultForm` in dry-run previews.
- `edt_delete_object` now scopes `referenceAudit` to the owning project for child members of external data processors and reports, and returns `ok: true` with `preview: true` on ready dry-run previews.
- `edt_replace_dcs` now rejects schemas with an empty `<connectionString/>` unless `<dataSourceType>Local</dataSourceType>` is set, preventing broken templates in external reports.
- `edt_test_form` now captures user notification toasts (`ПоказатьОповещениеПользователя`) in the web client and includes them in `notifications`.
- `edt-bridge-mcp call` now disables `argparse` prefix matching, so `--args '{...}'` no longer expands silently into `--args-file` and crashes with a missing-file error. Instead, it is rejected with a localized hint pointing to `--json`, `--json-file` / `--args-file`, and `--stdin`. If a caller passes inline JSON (`{...}`) directly to `--json-file` or `--args-file`, the read error now also suggests switching to `--json`.
- `edt_rename` on form command handlers now preserves the native `FormCommandHandlerNameChange` when EDT already targets `CommandHandler` (EDT 2026.2.2 and 2027.1+), instead of rejecting it as a broken legacy `FormCommand` change.
- `edt_designer_agent` (`list`) safely stringifies `DesignerSessionKey.installationVersionWithBuild`, avoiding a runtime `ClassCastException` on EDT 2027.1 where the field changed from `String` to `VersionWithBuild`.
- `edt_evaluate` no longer calls the removed `EvaluationRequestBuilder.setMultiLine(boolean)` setter (defaulting to `false` on both 2026.2 and 2027.1), and `edt_platform_installations` avoids removal warnings for `getVersionMask()` with a fallback to `getMask()`.

## 2026-12-26 – 0.78.2

### Added

- `edt-bridge-mcp validate`, `export`, and `check` now accept `--json` for compatibility with scripts that request JSON output explicitly. All three commands already print JSON to stdout, so the flag leaves output unchanged instead of failing argument parsing.

### Changed

- Updated `edt_platform_help` descriptions in the tool catalog and docs to state explicitly that it needs a live EDT bridge and to recommend offline `edt_platform_doc_search`, `edt_platform_doc_page`, and `edt_platform_doc_grep` when EDT is unavailable or `EDT_BRIDGE_AUTOSTART=0`.
- Unavailable-bridge and request-failure errors for `edt_project_errors` now include a direct hint to run offline validation with `edt-bridge-mcp validate --project-path <path>` (or `--workspace <ws> --project <name>`).

### Fixed

- `edt_test_form` (`printForm` mode) now prepares the print forms collection through `УправлениеПечатью.ПодготовитьКоллекциюПечатныхФорм`, matching the table schema expected by BSP print helpers. The fallback table also defines and indexes the `ИмяВРЕГ` column, preventing runtime column errors when an external print form calls `УправлениеПечатью.СведенияОПечатнойФорме`.

## 2026-12-25 – 0.78.0

### Added

- `edt_test_form` and `edt-bridge-mcp test-form` now accept `printForm` (`--print-form`) to test external print forms built for the Standard Subsystems Library. The loader connects the `.epf` in safe mode, calls its exported `Печать` method for the requested documents, and opens the standard `CommonForm.ПечатьДокументов` window in both thin and web clients. Per-scenario `printForm` overrides allow testing several target documents in a single run.

## 2026-12-24 – 0.77.2

### Fixed

- `edt-bridge-mcp validate` (and `headless.run_validate()`) now includes a localized `hint` in its JSON output and stderr when `1cedtcli validate` times out without an explicit `--heap` (or `-Xmx`) setting. Large configurations often exhaust the default heap from `1cedt.ini`, so the message points straight to retrying with `--heap 6g` (or higher) and raising `--timeout` if needed.
- `scripts/gen-tool-catalog.py` now checks for compiled plugin classes up front and intercepts `ClassNotFoundException` for `McpServer`, printing a short build hint (`scripts/build-nomaven.ps1` on Windows or `scripts/build-nomaven.sh` on Linux/macOS) with a non-zero exit code instead of dumping a raw Java stack trace in a fresh worktree.

## 2026-12-23 – 0.77.1

### Added

- `edt_semantic_index` and `edt-bridge-mcp semantic build` now accept `audit=true` (`--audit`) to populate an offline SQLite audit layer alongside the API index without starting EDT or vectorizing private code. It stores all BSL methods (including private procedures and form modules) with full bodies and FTS5 search, `.mdo` metadata objects and their attributes or tabular sections, `Form.form` handler bindings, and a static call graph (`local`, `common_module`, `global_module`, `manager`, `event_subscription`, `scheduled_job`, `http_service`, `web_service`, `form_handler`, `dynamic_exec`, and `unresolved`).
- Added the offline `edt_semantic_audit` tool (`method`, `search_methods`, `metadata`, `calls`) to read full method bodies, search across bodies with FTS5, inspect `.mdo` metadata descriptions and attributes, and traverse outgoing or incoming call graphs up to five hops.
- Added opt-in `embedMetadata=true` (`--embed-metadata`) and `source="metadata"` in `edt_semantic_search` to include compact metadata object cards in semantic search.

### Fixed

- `edt_test_form` (`webClient=true`) now detects a blocking 1C `ErrorWindow` modal during the test-manager wait instead of hanging until the overall timeout. After eight seconds without progress, it stops early with `form_open_error` or `unexpected_dialog`, preserves the dialog in the report, and extracts hidden `AdditionalInfo` and `ServerText` details when present.
- `edt_test_form` (`webClient=true`) now includes the elapsed wait time and starting budget (`waitedSeconds`, `remainingBudgetAtStartSeconds`) when `web_publication_failed` triggers while waiting for a web test port, and suggests raising `timeoutSeconds` if less than 90 seconds remained at client start.

## 2026-12-22 – 0.76.1

### Added

- `assert_field` in `edt_test_form` and `test-form` now supports `compareAs` (`"string"`, `"number"`, `"date"`) along with `numberEquals` and `dateEquals` shorthands. Numeric checks ignore thousands separators and match comma or dot decimals, and calendar-date checks match `DD.MM.YYYY` or `YYYY-MM-DD` while ignoring time-of-day tails such as `0:00:00`.
- `edt_test_form` (`webClient=true`) now captures transient user notifications (`ShowUserNotification` / `ПоказатьОповещениеПользователя`) in the `notifications` array (`[{title, text}]`), deduplicated in display order and filtered when `EDT_BRIDGE_PII` is active.

### Fixed

- Form and element event handlers stored inside `ExtInfo` (such as `AfterWrite` on object forms or item extension containers) are now read, validated, added, matched against base handlers, and removed across both the entity and its `ExtInfo` container.
- `edt_test_form` now promotes `messages`, `notifications`, `answeredWindows`, and `summary` ahead of large field, button, and read inventories, includes non-empty `webForm.messages` and per-scenario `answeredWindows`, and keeps accumulated `notifications` across multi-phase web checks.
- `edt_test_form` now extracts nested 1C exception chains (`по причине:` / `Caused by:`) and query or DCS error coordinates `{(line, col)}` from the infobase event log, surfaces concise `eventLogErrors` near the top of failed reports, and enriches `error` with the underlying root cause even on early session failures.

## 2026-12-21 – 0.75.1

### Added

- `edt_modify_dcs` now supports `addTotalField` (`dataPath`, `expression`) and `removeTotalField` (`dataPath`) to add and remove data composition resources without sending the whole schema XML.
- `edt_create_object` and `edt_modify_object` now return a style `warning` when `CommonModule` execution flags violate standard 1C code-style profiles (`SU194`, `SU215`).

### Fixed

- `edt_test_form` now disables scheduled jobs in temporary file-infobase runs: web publications set `allowexecutescheduledjobs="off"` in `default.vrd`, and thin-client runs pass `/AllowExecuteScheduledJobs -Off`. Background jobs no longer compete with session startup or delay opening the web test port.
- `edt_modify_object` now triggers revalidation of `Module.bsl` after `CommonModule` execution flags change, and form writes synchronize externally edited `Module.bsl` files from disk before checking markers.
- `edt_replace_dcs` and `edt_modify_dcs` now include the post-write `resultHash` in their completion message so callers do not mistake the pre-write `sourceHash` for the saved file hash.

## 2026-12-18 – 0.75.0

### Added

- `edt_form_render` and `edt_test_form` (`webClient=true`) now support guide-style callouts (`calloutStyle="guide"`): white cards with a circular number badge, bold label, and vector SVG connector arrows (`calloutArrow` / `arrow`: `auto`, `curved`, `orthogonal`, `straight`, `none`) placed over free space around form elements.
- `highlights` now accepts `calloutPalette="distinct"` for a distinct color per step, `separateFrames=true` to frame each target in an `items` group separately (returning per-target `frames`), and `calloutOffset: [dx, dy]` to shift a callout in CSS pixels.
- Added `cropToItems` (`true`, an item list, or `{items?, padding?}`) in `edt_form_render` and `edt_test_form` (`webClient=true`) to crop screenshots around selected elements and their callouts with adjustable margin, recalculating `highlights` coordinates relative to the cropped image.

## 2026-12-16 – 0.74.1

### Added

- `edt-bridge-mcp call` now accepts `--args-file` as an alias for `--json-file`, keeping mutual exclusion with `--json` and `--stdin`.

### Fixed

- `edt-bridge-mcp start` now launches headless EDT even when `EDT_BRIDGE_AUTOSTART=0` is set in the environment. Passing `--no-autostart` on the command line still prevents startup.

## 2026-12-15 – 0.74.0

### Added

- Added `edt-bridge-mcp export` to export an EDT project to configuration XML files through non-interactive `1cedtcli` with closed `stdin`, automatic JDK selection, and a hard timeout. Passing `--project-path` without `--workspace` creates and removes an isolated temporary workspace automatically, and `--out` / `--configuration-files` sets the output directory.
- `edt_test_form` `read_table` now returns `totalRows` and up to 10 `tailRows` when a spreadsheet or form table exceeds `maxRows`, so summary rows at the bottom remain visible without reading every intermediate row.
- Web-client highlight reports in `edt_test_form` now include `inCrop` and `clipped` edge flags (`left`, `top`, `right`, `bottom`) so callers can tell when a matched element falls outside the cropped form image.

### Fixed

- `edt_test_form` no longer rejects valid calls because of a redundant top-level `oneOf` constraint on its schema; input validation stays in the runtime checks.
- Web-client form lookup in `edt_test_form` now prefers in-viewport forms and inherits the active tab title for docked untitled report or processor forms in 1C:Enterprise 8.5, fixing false DOM lookup misses.

## 2026-12-14 – 0.73.1

### Added

- `edt_read_dcs` now accepts `section` (`summary`, `datasets`, `query`, `fields`, `resources`,
  `calculatedFields`, `parameters`, `settings`, or default `xml`) and an optional `dataSet` filter
  to return a compact JSON projection of a data composition schema or `ListSettings.dcss` instead
  of raw XML.
- `edt_modify_object` on managed forms now supports declarative `conditionalAppearance` rules
  (`[{use, fields, filter, appearance}]`, or `[]` to clear all rules) and reports current rules in
  dry-run and apply results.
- `edt_form_structure` now returns non-excluded `standardCommands` (name, Russian title, button
  name, default flag) and the `autoCommandBar` item tree.
- `edt_create_object` accepts `skipPrefix: true` to keep the passed object name without prepending
  the extension name prefix.
- `edt_modify_dcs` `replaceFragment` accepts `replaceAll: true` to replace every matching
  occurrence in one edit.
- `edt_remove_form_handler` accepts `removeMethod: true` to delete the handler procedure from the
  form module as well when no other event or command in the form still references it.
- `edt_test_form` scenario steps `expect_warning` and `expect_error_dialog` now accept `{text}`
  and `{contains}` objects in addition to exact strings, normalizing line breaks and non-breaking
  spaces. Timed-out or interrupted runs report `completedSteps`, `lastCompletedStep` and
  `timedOutAtStep`.

### Changed

- `edt_replace_method` no longer requires `force: true` for `apply: true` (`expectedHash` already
  protects against stale writes; `force` remains accepted for compatibility).
- `edt_test_form` exposes a flat schema for scenario `steps` without `oneOf`, clamps long field
  presentations and table cells to 4096 characters with `truncated: true` instead of failing
  validation, and caps inline table reads inside `read_form` to 50 rows.

### Fixed

- `edt_semantic_index` and `edt_semantic_search` now return quickly when called without
  `projectPaths`/`featurePaths`/`docPaths` and without `EDT_BRIDGE_WORKSPACE`: when
  `EDT_BRIDGE_AUTOSTART=0` no bridge probe runs, live-bridge workspace discovery uses a 1.5 s
  timeout, and `action: "status"` checks provider readiness without loading ONNX sessions while
  listing cached indexes and a clear hint.
- `edt-bridge-mcp status --all` now probes ports with daemon threads under a bounded overall
  deadline, uses short socket, HTTP and OS lookup timeouts with closed `stdin`, and skips corrupt
  or oversized workspace registry files so a hung socket or stale entry cannot stall the command.
- `scripts/gen-tool-catalog.py` now detects the Java version required by the EDT plugin pool,
  automatically selects a matching JDK (such as JDK 25 installed alongside EDT) when `JAVA_HOME`
  or `PATH` points to an older JDK, and always returns a non-zero exit code when `javac` or `java`
  fails.
- `edt_test_form` now allows `cropToForm`, `collapseEmpty` and `highlights` in thin-client runs
  when `screenshot: true` is set, and ignores small X11 notification popups (`< 480x240`) when
  selecting the active form window for cropping.
- `edt_test_form` with `webClient: true` now supports concurrent sessions instead of failing with
  `The standard web test port 1539 is already in use.` The bridge drops the exclusive lock on port
  `1539`, reads the platform `testcfg.xml` range (defaulting to `1538:1539`), waits for a free slot
  when all ports are busy, and passes the actual port opened by its own Apache worker to the test
  manager.

## 2026-12-13 – 0.72.3

### Added

- `edt-bridge-mcp semantic download-model` now downloads its int8 ONNX export of
  `PruhaNLP/USER2-1C-code` (Apache-2.0) from `keyfire/edt-bridge` releases
  (`semantic-model-user2-1c-code-int8-v1`, built reproducibly from Hugging Face via
  `scripts/export-semantic-model.py` and `.github/workflows/export-semantic-model.yml`) instead of
  a third-party GitHub repository, and accepts `--base-url` / `EDT_BRIDGE_SEMANTIC_MODEL_URL` for
  private mirrors.

- `edt_test_form` and `edt-bridge-mcp test-form` now accept opt-in `inPlace` (`--in-place`,
  default `false`) to run directly against an already isolated throwaway file infobase without
  copying `1Cv8.1CD` into a temporary directory. Extensions are installed into that infobase in
  place, and only temporary Apache/launcher/manager files are removed on cleanup while the
  infobase itself is preserved.

- Offline hybrid semantic search over BSL APIs, Gherkin `.feature` scenarios and Markdown docs
  without starting EDT: new tools `edt_semantic_search` and `edt_semantic_index` (with
  `async=true` background jobs and checkpointed cancellation), plus the `edt-bridge-mcp semantic`
  CLI command (`status`, `build`, `reindex`, `search`, `clear`, `download-model`). Search combines
  SQLite FTS5 BM25 with optional dense vectors (`edt-bridge-mcp[semantic]` local ONNX
  `USER2-1C-code` int8 or an OpenAI-compatible `/embeddings` endpoint) over a shared machine-wide
  content-hash vector cache, and degrades cleanly to keyword search when no provider is configured.
- `edt-bridge-mcp validate` no longer requires `--output`: when omitted, the wrapper creates a
  temporary TSV file for `1cedtcli validate`, returns the report in JSON stdout (`report`,
  `reportLines`, `reportExists`, `temporaryOutput: true`) and removes the temporary directory
  afterward. Explicit `--output` keeps its previous behavior.
- `edt_form_structure` lists the columns of form attributes: a value table or value tree attribute
  carries its columns in `columns`, and an attribute the form adds columns to, such as a tabular
  section of `Объект`, carries them in `additionalColumns` with the table's `tablePath`. Every column
  comes with its name and value type. Before, a column and its type could only be read from
  `Form.form`. ([#133](https://github.com/keyfire/edt-bridge/pull/133))
- `edt_create_external_object` takes `projectName` to add a processor or report to an existing
  external objects project instead of creating a project for it. The object gets the project's
  base configuration, platform version and script variant, and the name must be free among the
  project's objects; `baseProjectName` and `scriptVariant` may only repeat the project's own.
  `synonymRu` sets the object's Russian synonym in either case. Under a write scope the project
  named by `projectName` has to be open for writing.
  ([#130](https://github.com/keyfire/edt-bridge/pull/130))
- `edt_dump_external_object` and `edt_build_extension` take `infobase`: a file infobase that carries
  the base configuration, by its name or uuid in `edt_infobases` or by path. The on-disk build runs
  in a copy of it, so a form attribute of a catalog or enumeration type of the base configuration no
  longer fails the `.epf` with an XDTO exception. Until now only `EDT_BRIDGE_DUMP_INFOBASE` named that
  infobase, read from the environment of the EDT process, so a call could not choose it; the variable
  stays the default. For the dump, `infobase` takes the build to the on-disk route. A server
  infobase, or a path without `1Cv8.1CD`, is refused in the dry-run, and an unusable
  `EDT_BRIDGE_DUMP_INFOBASE` is reported there too.
  ([#131](https://github.com/keyfire/edt-bridge/pull/131))
- `edt_add_form_attribute` and `edt_modify_form_attribute` now take `fillChecking` (`ShowError` or
  `DontCheck`), on a column too, and `settingsSavedData`: the paths of the attribute that the form
  keeps in its saved settings. While the form saves no data in settings the result warns about it,
  and `edt_modify_object` now sets the form's `autoSaveDataInSettings` and `saveDataInSettings`.
  `edt_form_structure` shows both properties of an attribute (and `fillChecking` on its columns).
  ([#129](https://github.com/keyfire/edt-bridge/pull/129))
- `edt_metadata_details` now reports `hierarchical` and `hierarchyType` in `properties` for
  catalogs (and `hierarchical` for charts of characteristic types), plus `use` (`ForItem`,
  `ForFolder`, or `ForFolderAndItem`) on attributes and tabular sections of folder-hierarchical
  objects. This shows upfront which fields belong only to items and cannot be assigned on folders.

### Fixed

- `OnnxEmbedder` in `edt_bridge_mcp.semantic_embed` now reuses a pool of `InferenceSession`
  instances across `encode_documents()` checkpoints instead of keeping sessions in `threading.local`
  of short-lived `ThreadPoolExecutor` workers (which previously reloaded and re-optimized the
  143 MB ONNX model on every 256-item checkpoint – over a thousand times on a full configuration),
  and scales `intra_op_num_threads` to use available CPU cores.
- `edt_test_form` in web-client mode now reliably dismisses late-appearing BSP moved-infobase
  dialogs and Version 8.5 non-modal copy banners ("Это копия информационной базы" / "Информационная
  база была перемещена" and their confirmation buttons), as well as the BPO workplace prompt
  ("Создать рабочее место без установки компоненты") regardless of its window title – during
  startup, while waiting for the test manager, on `form_lookup` retries, and before capturing the
  final screenshot (without disturbing expected or failed dialogs).
- `edt_add_method` now writes a module it creates, or one that is still empty, with the line breaks
  of its owner's metadata: the `Form.form` beside a form module or the object's `.mdo`. When those
  files show none, the line delimiter EDT's preferences give new files of the project decides. Before,
  such a module got `\n` even where EDT writes the project's files with `\r\n`.
  ([#128](https://github.com/keyfire/edt-bridge/pull/128))
- `edt_add_form_item` now adds a field bound to a property of an attribute's value, such as
  `Период.ДатаНачала` of a `СтандартныйПериод` attribute. EDT's item service took the property for
  a table column and failed with a bare `IllegalStateException`. The field is now created unbound
  and bound to `Период.StartDate`, and EDT still picks its kind and name. The dry run resolves the
  whole data path in EDT and names an unknown property or a collection column that no table of the
  form shows; before, such a field passed the dry run and failed on apply.
  ([#132](https://github.com/keyfire/edt-bridge/pull/132))
- `edt_create_infobase` ignored `cf` when it created the base with a full install found on disk, and
  the base came out empty. That install now loads the `.cf` as the initial configuration, and a `cf`
  that is not a file is refused in the dry-run.
  ([#131](https://github.com/keyfire/edt-bridge/pull/131))
- `edt_dump_external_object` answered `ok: true` when EDT's own dumper refused and no disk route
  followed. It now answers `ok: false`, and with `route=edt` the message points at the disk route and
  `infobase`. ([#131](https://github.com/keyfire/edt-bridge/pull/131))
- `edt_adopt_object` now copies `hierarchical` (and `hierarchyType` for catalogs) with `Checked`
  extension property control when adopting a hierarchical catalog or chart of characteristic types
  (or any member of one) from the base configuration, so EDT's QL and BSL validators recognize
  standard fields like `ЭтоГруппа` / `IsFolder` and `Родитель` / `Parent` in the extension project.
- `edt_validate_query` now returns a `hint` pointing to the base configuration project when query
  validation fails on an extension project (including a specific note for `ЭтоГруппа` / `IsFolder`
  and `Родитель` / `Parent` on unadopted or uncontrolled hierarchical objects).
- `edt_test_form` in `webClient=true` multi-scenario navigation mode now switches between
  `e1cib/...` links through the built-in `Shift+F11` "Go to URL" dialog instead of assigning
  `window.location.hash`, which the 1C 8.5 web client ignores after startup, and waits for dialog
  initialization, verifies the filled input value, and commits it via `Tab` before clicking "Go".
  Consecutive scenarios on the same form FQN now open cleanly.
- `edt_test_form` now reads open `ErrorWindow` / `MessageBox` text on `form_not_found` and
  surfaces it in `dialog`, `dialogText`, `actualDialog`, and `error`, and reports an actionable
  `hint` when `form_not_found` occurs on an all-zero `navigationLink`
  (`?ref=00000000000000000000000000000000`), pointing to a real object ref or
  `e1cib/command/<Kind>.<Name>.StandardCommand.Create`.

## 2026-12-12 – 0.71.3

### Added

- `edt-bridge-mcp validate --project-path` now creates a temporary workspace automatically when
  `--workspace` is omitted and removes it after the check finishes.
- New CLI commands `edt-bridge-mcp check` and `edt-bridge-mcp run-update` run `ibcmd config check`
  and platform update commands with log collection. `edt-bridge-mcp call` now accepts
  `--project-path` and `--ephemeral` to start headless EDT for one call and shut it down afterward.
- `edt_test_form` and `edt-bridge-mcp test-form` can now run scenarios against an already published
  external web stand via `webUrl` and explicit opt-in `allowExternalStand=true`. Credentials use
  `user` and `passwordEnv` without copying a local infobase or starting Apache.
- `edt_form_render` and `edt_test_form` now support numbered callouts (`autoNumber`), automatic
  label overlap avoidance, group frames, and vertical empty-band collapse (`collapseEmpty`) marked
  with a double wavy break line. `edt_form_render` also accepts `items` and `cropToForm`, while
  `edt_test_form` highlights accept `text` and `row` selectors.
- `edt_test_form` click steps now accept `expect_question` to inspect a modal question dialog in
  both the thin client and the web client before answering or closing it. If the dialog text does
  not match, the scenario stops before clicking any button and reports the actual text and buttons.
- New tools `edt_add_html_template_language` and `edt_remove_html_template_language` add or remove
  a language page in an HTML template while keeping the EDT model and template files in sync.
- `edt_role_rights` and `edt_modify_role_rights` now handle role-level flags (`setForNewObjects`,
  `setForAttributesByDefault`, `independentRightsOfChildObjects`), data access restrictions
  (`restrictions`, `clearRestrictions`), restriction templates (`restrictionTemplates`), and child
  metadata objects.
- `edt_modify_form_attribute` now edits `DynamicList` settings (`mainTable`, `customQuery`,
  `queryText`, `autoSaveUserSettings`, `useAlways`, `listSettings`), and `edt_read_dcs` and
  `edt_replace_dcs` work with `ListSettings.dcss`. `edt_add_form_item` and `edt_modify_form_item`
  now support `passwordMode`, `choiceParameters`, `choiceParameterLinks`, `editMode`,
  `showInHeader`, `showInFooter`, `autoFill`, `autoCommandBarAutoFill`, `showRoot`, and
  `toolTipRu`.
- `edt_adopt_object` and `edt_modify_object` now support `extendModule=true` with optional
  `moduleType` across metadata objects that carry BSL modules, including `HTTPService`,
  `WebService`, catalogs, documents, and registers, creating missing extension module files
  automatically. `edt_modify_extension` and `edt_extension_properties` expose extension
  `Configuration` compatibility and run-mode settings, and form tools validate and clear
  `StdPicture` values.
- `edt_create_object` and `edt_modify_object` now support `EventSubscription`, `FunctionalOption`,
  `CommonForm`, `XDTOPackage`, and `ScheduledJob` settings, `Configuration.version`, and content
  lists for `FunctionalOption` and `ExchangePlan`. `edt_add_attribute`, `edt_modify_attribute`, and
  `edt_modify_object` now also support `fullTextSearch`, `fillChecking`, `denyIncompleteValues`,
  `choiceParameters`, and `choiceParameterLinks`.

### Fixed

- `edt_add_form_item` with `kind="table"` and an explicit `name` now gives auto-generated columns
  proper `<TableName><Column>` names instead of repeating the table name in every column.
- `edt_test_form` now skips 1C 8.5 dialog header buttons (`ФормаИзменитьФорму`, `ФормаСправка`)
  when classifying dialogs in both the thin client and the web client, so single-button warning
  boxes (`ShowMessageBox`) match `expect_warning` instead of failing as unexpected questions.
- `edt_test_form` with `cropToForm=true` now resets horizontal form scroll before taking a web
  screenshot so left-edge fields are not clipped, unless a requested highlight sits off to the right.
- Form-item write tools now place `ok`, `applied`, and `message` at the top of the JSON reply
  before `properties`, keeping dry-run results immediately visible.
- `edt_project_errors` now supports `waitSeconds` (0..600, default 0) on plain read calls without
  `refresh` or `baseline` to wait for background EDT model computations in a single call, places
  `modelReady`, `total`, `bySeverity`, `hint`, and `waited` ahead of `diagnostics` and `modelStatus`,
  and lists active EDT jobs in `hint` when the model is still busy with zero problems.
- `edt_test_form` now puts failure diagnostics (`ok`, `status`, `stage`, `error`, `failedStep`,
  `actualDialog`, `dialogText`, `warningText`, `similarFields`, and `visibleFields`) at the start of
  every JSON reply before large `webForm`, `reads`, `logs`, and `screenshotData` payloads.
- `edt_form_render` now caps oversized `v85` table column character widths (such as pixel-like values
  90..300) and scales oversized tables within a 1200 px budget while propagating `maxWidth` and
  `autoMaxWidth`, preventing 6000+ px `contentWidth` and `extreme_aspect` rejections.
- `edt_metadata_objects` now accepts common parameter aliases (`project` -> `projectName`,
  `nameContains` -> `nameFilter`, `kind`/`metadataType` -> `type`) in both the Java plugin and the
  Python MCP wrapper, with semantic hints on unknown argument names.
- `edt_metadata_details` now includes linked `functionalOptions` (`name`, `location`, and
  `parameters` when present) on the metadata object and its child elements (`attributes`,
  `dimensions`, `resources`, `tabularSections`, `tabularSections[].attributes`, `commands`, `forms`)
  via BM cross-references, omitting the field when empty.
- `edt_write_spreadsheet` now states clearly that `columns` widths are in pixels (`~8 px` per
  character, default `72 px`, typical `100-320 px`, not character counts) and warns on `dry-run`
  and `apply` when narrow pixel widths (`< 40 px`) would clip or overlap labels.
- `edt_spreadsheet_render` now forces `java.awt.headless=true` when the bridge runs in headless
  mode (`-Dedt.bridge.headless=1`), and both `SpreadsheetRenderTool` and `McpServer` catch
  `AWTError` and `LinkageError` cleanly instead of dropping the HTTP connection with `502`.

## 2026-12-09 – 0.69.0, 0.69.1, 0.70.0, 0.70.1

### Added

- `edt_test_form` and `edt-bridge-mcp test-form` now accept `screen`, `width`, and `height` to size
  the web-client viewport or Xvfb display and report the effective resolution in `display`. Standard
  desktop profiles such as `desktop`, `laptop`, `sxga`, `qhd`, and `4k` are shared with
  `edt_form_render`, while arbitrary pixel sizes cover mobile phones and tablets.
- `edt_form_structure` now accepts `flat=true`, `maxDepth`, and `rootItem` to inspect deeply nested
  managed forms without overflowing shallow JSON parsers. Flat output returns items in preorder with
  `parent` and `depth` fields; `maxDepth` marks trimmed containers with `hasChildren: true`.

### Fixed

- `edt-bridge-mcp call <tool>` now suggests passing tool arguments with `--json '{"key": "value"}'`
  or `--json-file <path>` whenever unknown CLI flags follow the tool name.
- Offline tool catalog loading now falls back cleanly in a source checkout without `*.egg-info`,
  while keeping the strict version mismatch check for installed packages.
- Hardened the Python test suite on Windows and busy CI runners: subprocess calls in `python/tests/`
  and `scripts/` explicitly close `stdin`, and web navigation scenario tests write checkpoint files
  atomically with a wider wait timeout.
- `edt_test_form` now also closes the browser-extension install prompt when it opens after the target
  form loads, both inside the test driver on `Activate()` and via a single web-client retry. It now
  matches the prompt anywhere in the window stack and handles the button that skips add-in setup.
- `edt_test_form` in web client mode now dismisses the browser-extension install prompt
  automatically both during file upload and on direct `navigationLink` runs, so it no longer blocks
  opening a form or overrides target form selection.

## 2026-12-08 – 0.67.0, 0.68.0, 0.68.1

### Added

- `edt_test_form` and `edt-bridge-mcp test-form` now run named `scenarios` with `webClient=true`,
  `navigationLink`, and `extensions` in one Apache and browser session without a launcher wrapper.
  Each scenario can override `navigationLink`, `form`, `formTitle`, and `screenshot` and returns its
  own `status`, `reads`, `messages`, `webForm`, and screenshot; a failed scenario does not hide the
  rest.
- `edt_test_form` now validates RU/EN `navigationLink` targets across `e1cib/app/` (`DataProcessor`,
  `Report`, `CommonForm`, `Constant`), `e1cib/list/` (catalogs, documents, journals, charts,
  exchange plans, business processes, tasks, registers), `e1cib/data/` (reference objects and
  register records with query keys), `e1cib/command/`, and `e1cib/navigationpoint/`, while keeping
  `&` intact in web client URL fragments.
- `edt_test_form` and `edt-bridge-mcp test-form` now accept `extensions` (`[{name, path}]` /
  `--extension NAME=PATH`) to load and apply `.cfe` extensions into the isolated test infobase
  copy before opening a form in the thin client or web client. Borrowed and extension-owned forms
  can now be exercised and captured end to end without modifying the reference infobase.
- `edt_add_form_handler` accepts extension call types `Before`, `After`, `Instead` (`Override`),
  and `ChangeAndValidate` (along with Russian aliases) and validates them against the base form's
  handlers. `edt_form_structure` now reports `callType` on form, item, and command handlers.
- New tool `edt_remove_form_handler` removes a form or item event handler with `apply` and `force`
  guards, returning matching candidates when more than one handler shares an event.
- `edt_create_extension` and `edt_modify_extension` now support `keepMappingByIds`
  (`keepMappingToExtendedConfigurationObjectsByIDs`), and `edt_property_reference` and
  `edt_metadata_details` expose the setting. Extensions can now switch off ID-based mapping
  directly in the EDT model so later saves do not revert `Configuration.mdo`.

### Changed

- The `extension` tool set now includes form write tools and `edt_test_form`, matching what
  extension development needs without widening to the full tool list.

### Fixed

- `edt-bridge-mcp validate` now passes `--file` instead of `--output-file` to `1cedtcli validate`,
  fixing exit code `204` on EDT 2026.2.
- `scripts/test-sdk.ps1` now finds cached `junit-platform-console-standalone` jars across git
  worktrees and downloads the jar automatically when missing.
- `edt_test_form` now validates `form` FQN before copying the test infobase or starting a client
  and immediately returns `invalid_input` with format hints for `navigationLink` and `path` targets;
  tool descriptions and refusals now state the required `form` FQN explicitly.
- `edt_remove_form_attribute`, `edt_remove_form_command`, `edt_remove_form_item`, and
  `edt_remove_form_handler` now return `ok: false` when `apply=true` is called without
  `force=true`.
- `edt_test_form` normalizes hyphenated UUIDs in `navigationLink` and supports `e1cib/list/...`
  navigation links in web client mode.

## 2026-12-07 – 0.65.3, 0.66.0, 0.66.1

### Added

- Form tools now assemble Version 8.5 master-detail lists without editing `Form.form` by hand.
  `edt_add_form_item` resolves `Items.<Table>.CurrentData.<Field>` and
  `Элементы.<Таблица>.ТекущиеДанные.<Поле>` paths against the EDT model and supports `LabelField`
  with `hyperlink`, `initialRowActivation`, and `cellHyperlinksRepresentation`.
  `edt_add_form_attribute`, `edt_modify_form_attribute`, and `edt_form_structure` read and write
  `DynamicList` `useAlways` lists
  ([#127](https://github.com/keyfire/edt-bridge/pull/127)).
- `edt_property_reference`, `edt_add_form_item`, `edt_modify_form_item`, and `edt_modify_object`
  expose Version 8.5 and Taxi form settings: `showAsCard`, `checkBoxType`, `tableAutoWidth`,
  `header`, tri-state `showCommandBar`, `pictureColor`, `backgroundDisplay`, embedded `InputField`
  pictures, `AutoScreenTypeSensitive` in `groupDirection`, plus form root `showCommandBar`,
  `createButtonsGroupTitleRu`, `createButtonsGroupPicture`, `useInInterfaceCompatibilityMode`, and
  `interfaceType` ([#127](https://github.com/keyfire/edt-bridge/pull/127)).
- `edt_property_reference` and `edt_modify_object` now read and update `Configuration`
  `interfaceCompatibilityMode`, `compatibilityMode`, and `briefInformationRu`, and assign or clear
  `default*Form` and `auxiliary*Form` slots on metadata objects by form name or full FQN
  ([#127](https://github.com/keyfire/edt-bridge/pull/127)).
- `edt_form_render` in `engine="client"` accepts a `screen` profile such as `"1920x1080"` and
  returns layout scroll metrics: `formVerticalScroll`, `formHorizontalScroll`, window and viewport
  dimensions, and each visible table's `horizontalScroll` and `visibleRows`
  ([#127](https://github.com/keyfire/edt-bridge/pull/127)).

### Changed

- `edt_test_form` in web client mode now returns the screenshot as image content even when
  `EDT_BRIDGE_PII` is off. When the personal data filter is enabled, MCP still withholds any
  screenshot that is not marked `screenshotMasked: true`.
- In `EDT_BRIDGE_PII` mode, web client screenshots blur matched personal data fields, text nodes,
  table bodies, and embedded media with soft CSS blur instead of solid `#202020` rectangles. SVG
  icons and Version 8.5 radio and checkbox controls stay visible.

### Fixed

- `edt_add_form_attribute` creates `DynamicListExtInfo` through `FormFactory.eINSTANCE` instead of
  the metadata object factory, fixing apply failures on EDT 2026.2 when adding a `DynamicList`
  attribute ([#127](https://github.com/keyfire/edt-bridge/pull/127)).
- `edt_test_form` with `cropToForm: true` now crops Version 8.5 modal dialogs to the dialog card
  inside the full-screen `.surfaceBlack` backdrop instead of capturing the whole viewport. It also
  ranks background system windows such as "First start" below user forms and leaves
  `screenshotCropped: false` when only a system window is visible.
- `edt_form_render` caps auto-sized forms to the viewport width and limits extreme table or input
  row heights to 25 rows with a warning. Very wide or tall forms now scroll inside their container
  instead of producing oversized PNG images.

## 2026-12-06 – 0.65.1, 0.65.2

### Added

- `edt_test_form` now supports named `scenarios` in web client mode for `.epf` and `.erf` files,
  running several scenarios in a single browser and Apache start instead of paying full startup
  overhead on each check. `navigationLink` still requires single-scenario `steps`.

### Changed

- `edt_test_form` copies the test infobase using Linux `FICLONE` copy-on-write cloning when the
  filesystem supports it and falls back to `shutil.copyfile` otherwise, avoiding repeated full
  copies of large `1Cv8.1CD` files.
- In "Version 8.5" web client mode, the fallback click on the Taxi menu bar now waits 3 seconds
  instead of 15 seconds if `Ctrl+O` misses on the first attempt.
- Reading form tables skips hidden column groups, stops row probing on the first readable column,
  and avoids reading an extra discarded row past `maxRows`.

### Fixed

- Cleaning up older plugin jars in `dropins` during `edt_open_gui` or headless auto-start now
  writes diagnostics to `stderr` instead of `stdout`. Previously, those lines leaked into the MCP
  JSON-RPC stream and caused the client to drop the connection.
- Reading a form table in `edt_test_form` no longer aborts the entire scenario when
  `GetCellText` fails on an individual cell; unreadable cells return empty strings while empty
  tables are still detected accurately.
- When the target form fails to open or its title does not match in web client mode, `webForm` now
  marks `targetMatched: false` and adds a warning naming the client window shown instead, rather
  than silently presenting a background window such as "First start" as the target form.

## 2026-12-05 – 0.64.1, 0.65.0

### Added

- `edt_test_form` and `edt-bridge-mcp test-form` now accept `cropToForm` (`--crop-to-form`) to
  crop screenshots to the active form area while keeping full captures by default. In the web
  client, cropping clips to the active form container in the DOM, keeps `EDT_BRIDGE_PII` masking,
  and recalculates `highlights` bounds relative to the cropped image. In the desktop client, it
  removes empty Xvfb margins and surrounding client panels in "Version 8.5" and "Taxi", and reports
  `screenshotCropped` and `screenshotCrop`.

### Fixed

- `edt-bridge-mcp` now sends the `Authorization: Bearer` header on `GET /status` probes when
  `EDT_BRIDGE_TOKEN` is set. Previously `/status` went out without the header, so an authenticating
  reverse proxy in front of the bridge answered HTTP 401 and made the wrapper treat a live bridge
  as missing.
- Diagnostics when the bridge is unreachable no longer report "Nothing is listening" on a port that
  accepted a connection when the OS hides the owning PID. The message now says that something is
  listening on the port, includes the HTTP status code from `/status` when one arrived, and hints
  to check `EDT_BRIDGE_TOKEN` on 401 or 403.

## 2026-12-04 – 0.63.3, 0.64.0

### Added

- `edt_modify_object`, `edt_create_object`, `edt_property_reference` and `edt_metadata_details` now
  support `descriptionLength` (for catalogs, charts, exchange plans and tasks) and `orderLength`
  (for charts of accounts), with dry-run planning and nonnegative-integer validation.
  ([#126](https://github.com/keyfire/edt-bridge/pull/126))

### Changed

- Error messages when the bridge is down with `EDT_BRIDGE_AUTOSTART=0` or when the port is held by
  another process now show the working `edt-bridge-mcp call` syntax (`--json`, `--json-file`,
  `--stdin`, without `--args`) and suggest starting an isolated bridge on a free port
  (`--port auto --workspace <scratch>`) or running offline checks with `edt-bridge-mcp validate` /
  `1cedtcli`. ([#126](https://github.com/keyfire/edt-bridge/pull/126))
- `edt_predefined` now returns the value type of `ChartOfCharacteristicTypes` items as `type` on
  each node, and the owner's own characteristic type as `characteristicType` in the result.
  ([#125](https://github.com/keyfire/edt-bridge/pull/125))
- `edt_add_predefined` requires `type` for `ChartOfCharacteristicTypes` items and checks it for
  containment in the owner's characteristic type before any write; an empty owner type accepts
  any. `edt_modify_predefined` changes the type under the same check and preserves the item id.
  Fields EDT marks non-editable (adopted or support-protected items) are refused, and the refusal
  names the field. ([#125](https://github.com/keyfire/edt-bridge/pull/125))

### Fixed

- `edt_test_form` with `webClient=true` and `interface="v85"` now opens external processors and
  reports in the Version 8.5 web client. Previously it failed to detect Version 8.5 modal overlays
  without `#modalSurface`, could click `#fileSelectDialogOk` while still disabled, and relied solely
  on the Taxi menu path instead of trying `Ctrl+O`.

## 2026-12-03 – 0.63.0, 0.63.1, 0.63.2

### Added

- `edt_test_form` and `edt-bridge-mcp test-form` now accept `interface` (`--interface`) with `taxi`
  or `v85` to launch the client in "Taxi" or "Version 8.5" instead of the configuration default
  (`iTaxi` / `i85` in the web client URL, `/iTaxi` / `/i85` for the desktop client) and report
  `interfaceRequested` in the result.
- Environment variable `EDT_BRIDGE_INTERFACE` (`taxi` or `v85`) sets the default client interface
  for both `edt_form_render` and `edt_test_form` when a call omits `interface`.

### Changed

- `edt_form_render` with `engine="client"` and `engine="model"` now builds the client layout model
  directly from EDT's read-only BM form model instead of invoking `HippoLayoutService`,
  `NativeRenderService`, or SWT. Managed forms can now be rendered in headless Linux environments
  that lack native platform visualizers (`core85`) or a graphical display. `engine="edt"` keeps using
  EDT's native form visualizer.

### Fixed

- `edt_form_render` with `engine="client"` and `engine="model"` now preserves false boolean settings
  on form groups, pages, tables, and items instead of turning default-false EMF values into `true`.
  Hidden group titles stay hidden, hidden items and pages stay hidden, `AutoScreenTypeSensitive`
  lays columns out horizontally on desktop, and wrapper groups inherit stretch from stretchable
  pages and tables.

## 2026-12-02 – 0.60.0, 0.61.0, 0.62.0, 0.62.1

### Added

- `edt_add_form` and `edt_add_form_attribute` now create and serialize `ListSettings.dcss` with
  default composition settings for `DynamicList` attributes. `edt_add_form_attribute` also accepts
  `DynamicList` (`ДинамическийСписок`) with optional `mainTable`, `customQuery`, `queryText`, and
  `autoSaveUserSettings`.
- `edt_add_form_item` now warns on both dry-run and apply when adding a button to a table command
  bar whose command still has `currentRowUse=Auto` (pointing to `DontUse` for table-wide actions),
  or to a command bar without explicit `buttonImportance` and `defaultButton=true` (warning about
  first-button highlighting in Version 8.5). `currentRowUse` and `buttonImportance` schema
  descriptions explain both defaults.
- `edt_predefined` reads the predefined items of a catalog or chart (`Catalog`,
  `ChartOfCharacteristicTypes`, `ChartOfAccounts`, `ChartOfCalculationTypes`) as a tree of slash
  paths with code, description, folder flag and id UUID. `limit` caps the output;
  `total`/`truncated` report the cut. ([#123](https://github.com/keyfire/edt-bridge/pull/123))
- `edt_add_predefined` and `edt_modify_predefined` add and change predefined items through EDT's
  own model API: sibling name checks, tree-wide code uniqueness, EDT code normalization, folder
  placement rules and the `ChartOfCharacteristicTypes` value type. Modify preserves the item id
  and refuses fields EDT marks non-editable. Both are dry-run by default; `apply=true` writes
  and serializes `Predefined.xml`. ([#123](https://github.com/keyfire/edt-bridge/pull/123))
- `edt_form_render` and `edt_test_form` (`webClient=true`) now accept `highlights` to draw
  non-shifting rectangular frames around named form elements on screenshots and return matched
  coordinates and missing items. Rendered form HTML annotates elements with `data-form-item` and
  messages with `data-form-message`, and `data.messages[]` accepts an optional `name`.
- `data.messages[]` in `edt_form_render` now accepts an optional `title` to draw a two-line
  important-message banner with a larger heading above the body text and a proportional icon in both
  "Version 8.5" and Taxi. Messages without `title` keep the compact single-line layout.

### Fixed

- `edt_platform_help` now lists active offline documentation plugin tools when the EDT bridge is
  unavailable or unreachable. Callers can switch straight to installed offline reference tools
  instead of retrying without EDT. The tool description also notes this behavior.
  ([#124](https://github.com/keyfire/edt-bridge/pull/124))

## 2026-12-01 – 0.59.1

### Fixed

- `/status` now reports `servicesReady` so `edt-bridge-mcp` waits until EDT registers its core OSGi
  services before declaring a fresh headless bridge ready, including under `--allow-empty-workspace`.
  Tool calls during those first startup seconds wait briefly for `IBmModelManager` instead of failing
  immediately on the cold-start race. ([#122](https://github.com/keyfire/edt-bridge/pull/122))

## 2026-11-30 – 0.59.0

### Added

- `edt-bridge-mcp start` launches a headless bridge for a workspace, and `--allow-empty-workspace`
  (or `EDT_BRIDGE_ALLOW_EMPTY_WORKSPACE`) lets autostart complete as soon as `/status` responds.
  Calling `edt_import_project` enables this mode automatically, so importing into a fresh workspace
  no longer times out waiting for open projects.
  ([#121](https://github.com/keyfire/edt-bridge/pull/121))
- `edt-bridge-mcp validate` runs headless EDT project validation with a mandatory `-command`,
  closed `stdin`, Java version pre-flight, and a hard timeout that cleans up the process tree.
  This prevents silent hangs when `1cedtcli` falls into its interactive shell.
  ([#121](https://github.com/keyfire/edt-bridge/pull/121))

### Changed

- Headless bridges now register their port per workspace, and `--workspace` reconnects to a running
  bridge regardless of port. Starting a new workspace with `--port auto`, or when port `8770` is
  held by another workspace, picks a free port automatically instead of failing on port conflict.
  ([#121](https://github.com/keyfire/edt-bridge/pull/121))

## 2026-11-29 – 0.58.1

### Changed

- When the bridge port is unreachable or `/status` times out, `edt-bridge-mcp` now reports the
  process name and PID listening on that port, or states that nothing is listening, and suggests
  the matching `status`, `doctor`, or `shutdown --force` commands without exposing the token.
  Previously the error only said the bridge was unavailable, leaving the caller to diagnose the
  port manually. ([#120](https://github.com/keyfire/edt-bridge/pull/120))
- Unknown-argument errors now suggest the closest schema parameter names by token match and list
  the allowed arguments, while `edt_support_status` accepts `fqn` as an alias for `objectFqn`.
  Earlier calls with `project`, `object`, or `fqn` failed without pointing to the expected name.
  ([#120](https://github.com/keyfire/edt-bridge/pull/120))
- `edt_create_object` accepts Russian and English metadata type names in singular or plural form,
  such as `РегламентноеЗадание` for `ScheduledJob`, and prints bilingual suggestions on an unknown
  type. Previously Russian type names were rejected outright.
  ([#120](https://github.com/keyfire/edt-bridge/pull/120))

## 2026-11-26 – 0.58.0

### Added

- `edt_add_template` creates an HTML template, `templateType=HTMLDocument`, and a text template,
  `templateType=TextDocument`. An HTML template gets one page in the language EDT edits the
  project in, and its `sourceHash` goes to `edt_replace_html_template`. A text template gets its
  `Template.txt`. The new `text` sets the starting text of either.
  ([#108](https://github.com/keyfire/edt-bridge/pull/108))
- `edt_add_form_item` and `edt_modify_form_item` set `groupDirection` (`Horizontal`, `Vertical`
  or `InCell`) and `showTitle` of a column group of a table. Both used to be refused with
  "requires a usual group", and a column group stayed vertical, as EDT creates it.
  ([#111](https://github.com/keyfire/edt-bridge/pull/111))
- `edt_add_form_command` and `edt_modify_form_command` set the command picture: `picture` takes
  `StdPicture.<Name>`, `CommonPicture.<Name>` or `БиблиотекаКартинок.<Name>`, and an empty string
  removes it. The answer and `edt_property_reference` report it.
  ([#111](https://github.com/keyfire/edt-bridge/pull/111))
- `edt_add_form_item` and `edt_modify_form_item` set `multiLine` and `wrap` of an input field, so
  that together with `height` the field shows several lines. Both arguments used to be refused as
  unknown. ([#114](https://github.com/keyfire/edt-bridge/pull/114))
- `edt_add_form_item` and `edt_modify_form_item` set the picture of a picture decoration with
  `picture`, by the same names as a command picture. A decoration of type `Picture` used to be
  created without a picture, and the argument was refused.
  ([#114](https://github.com/keyfire/edt-bridge/pull/114))
- `edt_copy_form` copies a managed form, with its items, attributes, commands, handlers and module,
  to another object of the same project, configuration or extension, or to the same object under
  another name. In an object of the same kind, references to the source object's types and
  attributes move to the target's namesakes, so the main attribute becomes the target's object.
  The plan lists the references the target cannot take. A form copied into an adopted object of
  an extension gets the extension prefix. A form used to be moved by creating an empty one and
  copying `Form.form` and the module on disk.
  ([#116](https://github.com/keyfire/edt-bridge/pull/116))

### Fixed

- `edt_add_form_handler` writes the stub of `OnGetDataAtServer` of a dynamic list
  (`ПриПолученииДанныхНаСервере`) as the platform help asks: `&НаСервереБезКонтекста` with
  `ИмяЭлемента, Настройки, Строки`. It used to write `&НаСервере` and an extra `Элемент` first.
  ([#109](https://github.com/keyfire/edt-bridge/pull/109))
- Before editing a form, the form tools and `edt_modify_object` with a form FQN refresh
  `Form.form` and wait for EDT to load any detected changes from disk. If the import times
  out after 30 seconds, the operation leaves the form unchanged.
  ([#109](https://github.com/keyfire/edt-bridge/pull/109))
- `edt_add_method` and `edt_move_method` leave one blank line on each side of the method. A
  method appended to a region used to get three blank lines before `#КонецОбласти`, and one put
  before another method got two blank lines above it.
  ([#111](https://github.com/keyfire/edt-bridge/pull/111))
- `edt_replace_module_fragment` writes the replacement with the line breaks of the module. A
  one-line `oldText` in a CRLF module used to bring the LF breaks of `newText` into it; a fragment
  of several lines was adapted already. ([#114](https://github.com/keyfire/edt-bridge/pull/114))

## 2026-11-25 – 0.56.0, 0.57.0

### Added

- `edt_test_form` with `webClient=true` lists spreadsheet cells with clipped text in
  `webForm.spreadsheets[].clipped`. Each entry shows the cell address and the widths of the
  text and cell.
  ([#119](https://github.com/keyfire/edt-bridge/pull/119))
- `edt_create_object` creates HTTP services, subsystems and scheduled jobs with their initial
  settings.
  ([#118](https://github.com/keyfire/edt-bridge/pull/118))
- `edt_add_attribute` adds enumeration values, tabular sections and their columns.
  `edt_modify_object`, `edt_modify_attribute` and `edt_property_reference` cover additional
  metadata settings.
  ([#118](https://github.com/keyfire/edt-bridge/pull/118))
- Role rights tools address HTTP methods and web service operations. The write response lists the
  changed rights.
  ([#118](https://github.com/keyfire/edt-bridge/pull/118))
- Pages and usual groups accept layout and scroll settings. Input fields accept display and edit
  formats and support disabling automatic maximum width.
  ([#118](https://github.com/keyfire/edt-bridge/pull/118))
- `edt_import_project` creates an EDT project from a configuration dump directory or a `.cf` file.
  ([#118](https://github.com/keyfire/edt-bridge/pull/118))

### Fixed

- Generated list forms for documents and catalogs include a hidden reference column with the
  dynamic list's use-always setting.
  ([#118](https://github.com/keyfire/edt-bridge/pull/118))
- `edt_clean_project` waits for project services to restart and reports the problem counts before
  and after the build.
  ([#118](https://github.com/keyfire/edt-bridge/pull/118))

## 2026-11-24 – 0.54.0, 0.55.0, 0.55.1, 0.55.2

### Added

- EDT-Bridge can read supplier support rules, enable editing for a fully supported configuration,
  and change the rules for selected objects. It restores a read-only rule only when EDT confirms
  that the object matches the recorded supplier release.
  ([#113](https://github.com/keyfire/edt-bridge/pull/113))
- `edt_test_form` with `webClient=true` and `test-form --web-client` return the form as text
  after the check. The output includes element positions, table rows, spreadsheet cells and panel
  messages. With personal data filtering enabled, MCP can also return a masked screenshot.
  ([#112](https://github.com/keyfire/edt-bridge/pull/112))

### Fixed

- `edt_test_form` with `webClient=true` opens an external file in a copy of an infobase built on the
  Standard Subsystems Library. The library opens a window about a moved infobase over the main
  window of every copy, and the check waited for File – Open until its time limit. Now the bridge
  answers "This is a copy of the infobase" and names the window in `answeredWindows`.
  ([#117](https://github.com/keyfire/edt-bridge/pull/117))
- A web check stops after 15 seconds with `web_start_window` when a window it has no answer for
  stays over the main window. A failed upload dialog names the windows over the main window in
  `blockingWindows`.
  ([#117](https://github.com/keyfire/edt-bridge/pull/117))
- The headless start now finds the JDK components of the 1C installer even when the MCP client
  launches the server without `ProgramFiles`; the bridge reads the directory from the Windows
  registry. Previously EDT took the older Java from `PATH` and stopped at its modal Java version
  dialog.
  ([#115](https://github.com/keyfire/edt-bridge/pull/115))
- If no suitable Java is found, the bridge refuses the headless start and reports the required
  version and the one on `PATH`. Previously EDT started anyway and waited on the same dialog.
  ([#115](https://github.com/keyfire/edt-bridge/pull/115))

## 2026-11-23 – 0.53.0

### Added

- `edt_form_render` displays sample statuses below the form header. Each status can use a common
  picture from the configuration.
  ([#110](https://github.com/keyfire/edt-bridge/pull/110))
- `edt_picture_export` reads standalone SVG files as well as picture archives.
  ([#110](https://github.com/keyfire/edt-bridge/pull/110))

### Fixed

- The form renderer opens parent tabs when selecting a nested page and draws calendar buttons
  for date fields bound to register resources or dimensions.
  ([#110](https://github.com/keyfire/edt-bridge/pull/110))
- In "Version 8.5", the renderer respects input width limits, aligns related fields and
  check boxes, and stretches eligible table columns. Both interfaces respect the table's
  horizontal-line setting.
  ([#110](https://github.com/keyfire/edt-bridge/pull/110))

## 2026-11-22 – 0.52.0

### Added

- `edt_modify_object` now changes root properties of a managed form (`autoTitle`, `showTitle`,
  `showCloseButton`, `allowFormCustomize`, `titleRu`, `windowOpeningMode`, `scaleVariant`, `width`
  and `height`), `edt_add_form_item` and `edt_modify_form_item` accept `selectionMode` and
  `initialTreeView` on tables and `defaultButton` and `buttonImportance` on buttons, and
  `edt_add_form_command` and `edt_modify_form_command` accept `actionPurpose`, `associatedTable`,
  `currentRowUse` and `selectedRowsUse`. `edt_form_structure` and `edt_property_reference` return
  these properties; `edt_property_reference` also accepts `command` for a form command.
  ([#107](https://github.com/keyfire/edt-bridge/pull/107))
- `edt_add_form_attribute` accepts `main=true` to mark a form's main attribute, and `edt_add_form`
  accepts the Russian alias `ФормаОбработки` for `OBJECT` forms.
  ([#107](https://github.com/keyfire/edt-bridge/pull/107))
- `edt_form_render` with `engine="client"` supports `width` and `height` (window height with
  internal scrolling in "Version 8.5", minimum height in Taxi), `data.pageTitles` for page
  captions and counters, `data.disabled` for unavailable fields, check boxes, switches and
  commands, `data.tables.<name>.title` for runtime table captions, and `{"items": [...],
  "more": N}` token chips in fields and table cells.
  ([#107](https://github.com/keyfire/edt-bridge/pull/107))
- `edt_form_render` renders switches and check boxes with three states in
  "Version 8.5", left-side tabs with counter badges, grouped multi-row table headers and header
  pictures, the empty-list placeholder, page extended-tooltip icons, the "+ Create" header action
  in "Version 8.5" lists, and project `CommonPicture` command icons in both interfaces.
  ([#107](https://github.com/keyfire/edt-bridge/pull/107))

### Fixed

- Form-model writes schedule revalidation of the form's BSL module, and `edt_project_errors` with
  `refresh=true` rechecks modified form modules and narrowed BSL targets. Previously, checks such
  as `SU243` kept stale markers after a `Form.form` change until EDT restarted.
  ([#107](https://github.com/keyfire/edt-bridge/pull/107))
- `edt_form_render` aligns Taxi field labels and columns without overlapping wrapped captions,
  keeps tables inside auto-sized Taxi windows without expanding to maximum width, preserves line
  breaks in multiline input fields, indents tree nodes in the first column without a check box
  with expand arrows, keeps disabled fields, check boxes and switches legible in "Version 8.5",
  and hides browser scrollbars in "Version 8.5" while keeping Taxi table scrollbars.
  ([#107](https://github.com/keyfire/edt-bridge/pull/107))
- `edt_form_render` orders the generated "Create based on" submenu before custom header commands,
  hides the generated list settings and search management submenus from "Version 8.5" table
  command bars, places table submenu arrows after captions, and top-aligns wrapping check-box and
  switch labels in "Version 8.5". ([#107](https://github.com/keyfire/edt-bridge/pull/107))

## 2026-11-21 – 0.51.0

### Added

- `edt_form_render` saves HTML and PNG previews in "Version 8.5" with a light or dark theme, and in
  Taxi. Choose a page and supply sample field values, table rows, and messages. Use `engine="edt"`
  for the EDT form editor preview. ([#106](https://github.com/keyfire/edt-bridge/pull/106))

## 2026-11-19 – 0.50.1

### Added

- `edt_create_object` creates a role with `objectType="Роль"`, in a configuration and in an
  extension. The role gets its `Rights.rights` in the same step, filled the way the platform
  designer fills a new role. In a configuration the role sets the main window modes and the
  analytics system client on the configuration. In an extension it sets no rights. Set rights on
  objects with `edt_modify_role_rights`. ([#103](https://github.com/keyfire/edt-bridge/pull/103))

### Changed

- `edt_create_object` adds the extension's name prefix to an object created in an extension,
  unless the name already starts with it. The response reports the prefix in `namePrefix` and
  the name as passed in `requestedName`. The object used to get the name exactly as passed.
  ([#103](https://github.com/keyfire/edt-bridge/pull/103))

### Fixed

- `doctor` and `self-update` no longer report a problem when the EDT configuration still
  registers the replaced jar right after an update. EDT rewrites that entry on its next start, so
  `doctor` shows it as a note and exits with 0. An entry EDT will not fix stays a problem: the
  same version under another file name, or an old entry after EDT has started since the update.
  ([#104](https://github.com/keyfire/edt-bridge/pull/104))
- `edt_role_rights` with `object` and `edt_modify_role_rights` work with a role without its own
  `Rights.rights`, such as a main role created by the New Configuration Extension wizard. Both
  stopped with a `ClassCastException`. The first write of rights now creates the file.
  ([#103](https://github.com/keyfire/edt-bridge/pull/103))

## 2026-11-18 – 0.50.0

### Added

- `edt-bridge-mcp doctor` checks what keeps the bridge from working, without a bridge and
  without starting or changing anything. It reports the jar in `dropins` and whether EDT can
  read it, the bridge version each EDT configuration registers (the install one, the workspace
  one and the per-user one in `~/.eclipse`), EDT processes running as administrator, and a plugin
  load error in the last session of the workspace log. Each problem goes to stderr with the step
  that fixes it, and the exit code is 1. `status` with no bridge running points to the command.
  ([#98](https://github.com/keyfire/edt-bridge/pull/98))

### Fixed

- `self-update` repairs a jar in `dropins` that does not take the permissions of the folder,
  instead of only naming the `icacls` command. An update from 0.47 installs the new jar with the
  old code, before it replaces the wrapper, so the jar lands unreadable for EDT started without
  administrator rights. The next `self-update`, run as administrator, writes the jar again
  beside itself, and the copy takes the permissions of `dropins`. Without the rights to do that,
  it still names the command. ([#99](https://github.com/keyfire/edt-bridge/pull/99))
- The fix that `self-update` names now says to start EDT from a console without administrator
  rights, and an elevated console gets that advice even when the jar step fails. The message
  used to end with "start EDT once with -clean", and EDT started from the same elevated console
  kept its configuration under Program Files. ([#99](https://github.com/keyfire/edt-bridge/pull/99))

## 2026-11-17 – 0.49.0

### Added

- `test-form` and `edt_test_form` run named scenarios in one client session. The form
  reopens for each scenario. JUnit and Allure report each scenario and show a separate
  session failure if the client cannot finish the run.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- `edt_modify_dcs` supports `setQuery`, `replaceFragment`, `setField` and `removeField`.
  Pass the `sourceHash` from `edt_read_dcs` to save a targeted change.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- `edt_search_queries` with `kind=dcsText` searches entire data composition schemas.
  Each match includes the template, line number and nearby text.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- `edt_module_text` reads a line range with a character limit. It returns the full
  saved module's `sourceHash` for a subsequent write.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- `edt_tool_help` lists active tools or returns a compact signature for one tool.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- BSL, query and platform documentation searches accept both `pattern`/`maxResults`
  and `query`/`limit`. Related tools accept aliases for object and check selectors.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- Form tests can use Apache and Playwright to capture masked screenshots when
  `EDT_BRIDGE_PII` is enabled. The web client opens EPF and ERF files or stored forms
  by navigation link. Allure attaches the screenshot, and MCP returns it as an image.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- The form testing guide explains how to open and close a new test infobase before
  the first run and measure client startup with `timings`.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))

### Fixed

- `assert_table_size` checks form tables, including row and visible column counts.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- A form test lists candidate buttons or fields on missing or ambiguous matches.
  `edt_test_form` rejects invalid steps before it copies the infobase or starts the client.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- `edt_replace_dcs` and `edt_modify_dcs` reject schemas the EDT reader cannot load.
  The result reports semantic problems separately. After a write, `revalidated`
  indicates whether EDT checked the new schema.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- `edt_project_errors` marks validation markers left behind after a schema fix as
  `leftover`. For stale markers it suggests a targeted edit to the schema.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- `edt_form_structure` returns a form command's caption in `title` and its tooltip in
  `toolTip`.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- With `EDT_BRIDGE_TOOLSET` set, descriptions and validation hints identify tools
  outside the active sets, including when the wrapper connects to a running EDT.
  The annotation leaves module text and schemas intact.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))

### Changed

- `edt_test_form` returns a compact verdict by default. Set `details=true` for the full
  diagnostic report after a completed check. The CLI and `result.json` keep the full report.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))
- `edt_dump_external_object` omits the EDT dumper output after a successful on-disk build.
  A failed build still includes it in `nativeError`.
  ([#101](https://github.com/keyfire/edt-bridge/pull/101))

## 2026-11-16 – 0.48.0, 0.48.1

### Added

- MCP Events clients can subscribe to `job.finished` to learn when a background job ends.
  Call `edt_job_status` to retrieve the result.
  ([#92](https://github.com/keyfire/edt-bridge/pull/92))
- `job.progress` reports the current state and stage for all 11 tools that accept
  `async=true`, including EDT validation and platform tests.
  ([#93](https://github.com/keyfire/edt-bridge/pull/93))

### Fixed

- The `edits` list in `edt_replace_module_fragment` returns a short preview for each
  replacement. `edt_replace_method` returns the full method texts in dry-run and
  leaves them out of apply. ([#97](https://github.com/keyfire/edt-bridge/pull/97))
- `self-update` stages the new JAR directly in `dropins` so it inherits the folder's
  permissions. If the permission check fails, the working JAR stays in place.
  ([#94](https://github.com/keyfire/edt-bridge/pull/94))
- `self-update` checks the per-user Equinox configuration for entries that point to
  the old JAR. When it finds one, it reports how to start EDT once with `-clean`.
  ([#95](https://github.com/keyfire/edt-bridge/pull/95))
- Headless auto-start reports why the plugin could not load and prevents two wrappers
  from starting EDT in the same workspace. It can retry after a failed launch and
  checks the chosen JAR before removing older copies.
  ([#96](https://github.com/keyfire/edt-bridge/pull/96))

## <span id="2026-11-14--0470"></span><span id="2026-11-15--0470"></span><span id="2026-11-15--0471"></span>2026-11-15 – 0.47.2

### Added

- `edt_modify_external_object` edits properties of external data processors and reports,
  including the synonym and the default managed form. `edt_modify_extension` edits extension
  properties in EDT. Both tools preview changes before applying them.
  ([#88](https://github.com/keyfire/edt-bridge/pull/88))
- `edt_compare_configurations` compares EDT projects or Git revisions, with an optional common
  ancestor. `edt_comparison_details` shows which properties and BSL methods changed. Long
  comparisons can run in the background, and the results are paginated.
  ([#87](https://github.com/keyfire/edt-bridge/pull/87))

### Fixed

- `test-form` and `edt_test_form` accept the exact expected warning from a new message
  in the message panel or a modal window. The result names the source.
  ([#91](https://github.com/keyfire/edt-bridge/pull/91))
- `edt_delete_object` finds forms of external data processors and reports by their FQN
  when previewing or applying deletion.
  ([#90](https://github.com/keyfire/edt-bridge/pull/90))
- When EDT-Bridge selects a JDK for EDT, it sets `JAVA_HOME` to that JDK and puts its
  `bin` directory first on `PATH` for the EDT process.
  ([#89](https://github.com/keyfire/edt-bridge/pull/89))

## 2026-11-14 – 0.46.0

### Added

- Long calls can run in the background. `edt_build_extension`, `edt_update_infobase`,
  `edt_project_errors` and the other tools that may take minutes accept `async=true` and answer
  with a `jobId` at once. `edt_job_status` gives the state and, at the end, the usual result;
  `edt_cancel_job` stops the job and lists what it had already applied. A job goes on when the
  client disconnects, and `edt_test_form` and `edt_unit_tests` run theirs as a process of its own.
  ([#86](https://github.com/keyfire/edt-bridge/pull/86))

### Changed

- The report of a form check keeps failed connection attempts apart. `managerStartup` used to
  count every restart of the test manager while the client did not yet accept a connection; now
  those seconds are in `connectRetries`, and `failedConnects` gives their count and the last
  error. ([#86](https://github.com/keyfire/edt-bridge/pull/86))
- The personal data filter has a page of its own on the site, next to the settings. It describes
  how to turn the filter on, which tools and files it covers, how it finds the data, what the two
  modes write and how to add rules. The pages of the tools, the form check results and the
  YAXUnit runs link to it. ([#85](https://github.com/keyfire/edt-bridge/pull/85))

### Fixed

- A busy bridge is no longer reported as stopped. Under several heavy calls `/status` could take
  longer than the three seconds the wrapper waits, or a port flooded with new connections could
  refuse one, and with autostart off the call failed with "bridge is not running". Now a bridge
  that answered before gets the call while its port accepts connections, and a refused connection
  is tried again for five seconds. `/status` answers within about 1.5 s and leaves out the model
  state it cannot read in time. ([#86](https://github.com/keyfire/edt-bridge/pull/86))
- Form checks no longer lose their virtual display when two start at once. The check closed the
  pipe Xvfb reports its display number through before Xvfb finished writing, and Xvfb stopped;
  under load that killed two displays in three. A client that exits before its listener now says
  why, and a setup retry gets a new display. ([#86](https://github.com/keyfire/edt-bridge/pull/86))
- A cancelled or failed `edt_infobase_dump` removes the unfinished `.dt` it wrote. Before, the
  file looked like a backup, and a repeated call with the same `outputPath` refused to overwrite
  it. ([#86](https://github.com/keyfire/edt-bridge/pull/86))

## <span id="2026-11-13--0430-0440"></span><span id="2026-11-13--0440"></span>2026-11-13 – 0.45.0

### Added

- `edt_unit_tests` and `edt-bridge-mcp unit-tests` run the YAXUnit tests of built extensions in a
  fresh copy of the test infobase. The extensions are loaded into the copy with `ibcmd`, YAXUnit
  runs their tests, narrowed by module or test, and the answer lists every test with its status,
  time, message, expected and actual values and the lines of the tested code it failed on, plus the
  errors of the event log. A test module that does not compile ends the run with `yaxunit_failed`
  and the compiler's text; an infobase without YAXUnit, an extension the platform refuses and a
  name that differs from the one in the file are refused with the cause.
  ([#84](https://github.com/keyfire/edt-bridge/pull/84))
- The report of `test-form` and `edt_test_form` says where the time went. `timings` gives the
  seconds of each stage – the manager infobase, the target metadata, every phase, the cleanup and
  the event log, plus the copy of the test infobase for the tool – and they add up to the whole
  run. Each phase is split into the client start, the test manager, the screenshot and the
  cleanup, and the manager measures its connection, the form lookup and every scenario step itself.
  ([#84](https://github.com/keyfire/edt-bridge/pull/84))
- `test-form` and `edt_test_form` prepare the manager infobase once per platform build. The first
  check of a build keeps it in the cache (`~/.cache/edt-bridge/test-manager`, or
  `EDT_BRIDGE_TEST_CACHE`), and later checks copy it instead of running `ibcmd` and the designer
  twice; `managerCache` in the report says whether the run took it from the cache. A damaged entry
  is built again, and `off` turns the cache off.
  ([#84](https://github.com/keyfire/edt-bridge/pull/84))
- `test-form` and `edt_test_form` read the main form of an EPF or ERF with
  `ibcmd config export --file` – about a second instead of about ten in the designer. The designer
  still reads a file `ibcmd` cannot, and `targetMetadata.source` says which one did.
  ([#84](https://github.com/keyfire/edt-bridge/pull/84))
- `test-form` and `unit-tests` write reports for CI next to `result.json`: `junit.xml` for GitLab
  (`artifacts:reports:junit`) and `allure-results/` for Allure. A form check gives one test per
  phase with its time, a failure for what the solution did and an error for what the environment
  did, and in Allure the steps with their times and the screenshot; the unit tests take both
  reports from YAXUnit. ([#84](https://github.com/keyfire/edt-bridge/pull/84))
- `EDT_BRIDGE_PII` filters personal data out of the answers that carry infobase data:
  `edt_debug_inspect`, `edt_evaluate`, `edt_infobase_sessions`, `edt_infobase_maintenance`,
  `edt_designer_agent`, `edt_test_form` and `edt_unit_tests`. E-mails, phones, SNILS and INN
  with their check digits, card numbers and passports are found by their shape, the values of
  fields such as `ФИО` by the field's name; `redact` writes their kind, `pseudonym` a salted HMAC
  pseudonym that is the same for the same value. Checks judge by the real values, screenshots are
  not kept, module texts are never touched. ([#84](https://github.com/keyfire/edt-bridge/pull/84))
- A write scope bounds what an agent may change. `EDT_BRIDGE_WRITE_PROJECTS` and
  `EDT_BRIDGE_READ_PROJECTS` name the projects the tools may change and read, and
  `EDT_BRIDGE_OUTPUT_DIR` the directory for the files they write. The bridge checks every call
  before the tool runs and names what is allowed; the wrapper does not forward calls to an EDT
  that holds another scope. ([#82](https://github.com/keyfire/edt-bridge/pull/82))
- `edt_role_rights` and `edt_modify_role_rights` read and set the rights of a role on one object
  through the live model, in a configuration and in an extension. Setting works the way the rights
  editor of EDT does and exports the role together with its `Rights.rights`. An unknown right is
  refused with the rights the object has, a right with a data access restriction is never changed,
  and a role or object of the base configuration that the extension has not adopted is refused with
  a pointer to `edt_adopt_object`. ([#82](https://github.com/keyfire/edt-bridge/pull/82))
- `edt_command_interface` and `edt_modify_command_interface` read and change the command interface
  of a subsystem section: which commands it shows, in which group and order, and their visibility
  in common and by role. Reading takes EDT's derived data, so the answer is the section the client
  builds; writing changes `CommandInterface.cmi` and creates one for an adopted subsystem that has
  none. ([#82](https://github.com/keyfire/edt-bridge/pull/82))
- `edt_test_form` and `test-form` scenarios take a warning window. `expect_warning` on a `click`
  gives the exact text of a `ShowMessageBox` window; the check closes it with OK and goes on, so
  a solution that warns in `BeforeWrite` is still checked on the written values. A window no step
  expected now ends the check with `unexpected_dialog`, its kind, text and buttons, instead of
  `scenario_error`. ([#82](https://github.com/keyfire/edt-bridge/pull/82))
- `edt_test_form` and `test-form` scenarios read the whole form. `read_form` returns the visible
  fields, form tables and spreadsheet fields with their values, `read_table` returns one of them, and
  `assert_table` now compares a form table too. Reads go to `reads` of the result; an attribute
  with no item on the form is not visible to the test client.
  ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `edt-bridge-mcp workspace` moves a ready EDT workspace to another machine, so a CI job does not
  index a large configuration again. `pack` archives the workspace of a stopped EDT, `restore`
  unpacks it under the same path, and `checks` compares the EDT checks before and after.
  ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `edt-bridge-mcp wait-ready` waits until EDT has loaded the models of the named projects. It exits
  with 0 when they are ready, 1 when EDT is not running and 2 on timeout, so a CI job no longer
  polls `edt_projects` itself. ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `EDT_BRIDGE_HEAP` (`--heap`) sets the JVM heap of an auto-started headless EDT, and
  `EDT_BRIDGE_VMARGS` (`--vmargs`) adds other JVM options. The auto-start used to take the heap
  from the installation's ini file. ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `test-form` and `edt_test_form` check `DisableUnsafeActionProtection` in `conf.cfg` before they
  start the client. When no file sets it, the run stops with `client_environment` and the message
  names the setting and a pattern for the infobase. Without it the client stopped at a security
  warning that nobody answered. ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `scripts/run-headless.ps1 -FromBuild` and `-Jar <path>` put the given bridge jar into `dropins/`
  before EDT starts. The script then compares `bridgeBundleVersion` with the jar and exits with
  code 3 on a mismatch; it used to start EDT with whatever jar was there.
  ([#81](https://github.com/keyfire/edt-bridge/pull/81))

### Changed

- `edt_module_text` with `method` returns the method without the module's list of procedures and
  says `methodsIncluded: false`; `includeMethods=true` brings the list back. On one form module the
  answer shrank from 35.5 KiB to 2.1 KiB. A method that is not found is answered with similar names.
  ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- The documentation site is divided into more pages, grouped in the sidebar. The tool catalogue
  takes eleven pages by subject, and installation, settings, headless EDT, wrapper plugins, the
  build and native form checks each have a page. The addresses and section anchors of the former
  pages still open. The README keeps the overview, the install commands and links to the site.
  ([#83](https://github.com/keyfire/edt-bridge/pull/83))

### Fixed

- When `test-form` and `edt_test_form` cannot prepare their manager infobase, the refusal names
  the stage and quotes the log and the output of the designer, and the setup is tried once more
  in a clean directory. A failed export of the empty manager configuration used to end the check
  with an exit code alone. ([#82](https://github.com/keyfire/edt-bridge/pull/82))
- The wrapper and the launch scripts pick the EDT installation by the build it records in
  `configuration/config.ini`. The 1C launcher updates a release line in one directory, so
  `1C_EDT 2026.2` held 2026.2.2 and still lost to `1C_EDT (Lite) 2026.2.0` because its name is
  shorter. ([#82](https://github.com/keyfire/edt-bridge/pull/82))
- An EDT installed by the 1C launcher starts from the wrapper and the launch scripts. Its ini names
  no `-vm`, EDT took java from PATH, and a Java older than it requires stopped the start with a
  modal dialog. The JDK from `JAVA_HOME` or from the JDK components of the 1C installer now goes
  first on PATH of the EDT process. ([#82](https://github.com/keyfire/edt-bridge/pull/82))
- `edt_build_extension` builds an extension with a borrowed form in a copy of the infobase named by
  `EDT_BRIDGE_DUMP_INFOBASE`. In an empty infobase ibcmd refused a borrowed form that excludes
  commands such as `Post`: they belong to the form's main attribute, which only the base
  configuration resolves. Without the setting the refusal now says so.
  ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `assert_messages` counts the messages the preceding click added, so a second click of the same
  command is checked with `count` 1 again. The step used to answer `message_baseline_not_empty`
  whenever the text was already on the panel. `panel` in the assertion says whether the click
  appended to the panel or cleared it. ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- A step whose `field` matches no field, or several, answers with `observedFields`: the fields of
  the open form with name, title and kind. The fields a form creates as it opens, such as the quick
  settings of a report form, could not be found any other way.
  ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `edt_test_form` describes its steps: the schema of `steps` lists the keys of each action, and a
  refused step names the unexpected and missing keys. The refusal used to say only
  `Invalid 'input' step 1 in steps.`, and models spent calls guessing.
  ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `edt_test_form` and `test-form` find a form whose window adds the object presentation to the
  title, as in "Shipment check: ShipmentCheck". `formTitle` and `--form-title` are now optional:
  without them the form is found by its name. ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `edt_replace_dcs` right after `edt_add_template` finds the new schema. EDT answered before the
  file was on disk, and the next call was sometimes refused. `edt_add_template` now answers once
  the file can be read and returns its `sourceHash`. ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `edt_dump_external_object` builds a report or data processor with an empty spreadsheet template.
  EDT exported such a template as a file with only the byte order mark, and DESIGNER refused the
  whole object. The build now writes the empty document DESIGNER writes itself.
  ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `test-form` and `edt_test_form` answer `license_unavailable` when Designer finds no free license
  on a shared key. The run used to say `setup_failed`, so a caller that retries on a busy license
  gave up. ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `test-form` creates the missing parent directories of `--output-dir`. A new path under a missing
  folder used to be refused with `io_error` before the check started.
  ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- `scripts/build-nomaven.ps1` builds from a git worktree. The javac command line got longer than
  Windows allows; the source list now goes in an argument file.
  ([#81](https://github.com/keyfire/edt-bridge/pull/81))
- The links between the command reference and the native form guide open their pages. They were
  relative file links and led to a 404 page on the site.
  ([#83](https://github.com/keyfire/edt-bridge/pull/83))

## <span id="2026-11-12--0420-0421-0422"></span>2026-11-12 – 0.42.2

### Changed

- `edt_add_form_handler` lists the allowed events in `allowedEvents` only when it refuses an
  unknown event. Other answers give just their number in `allowedEventCount`: a form allows about
  35 events, and every accepted call used to return all of them.
  ([#77](https://github.com/keyfire/edt-bridge/pull/77))
- `edt_project_errors` with `countOnly` leaves out the readiness diagnostics unless something made
  the counts partial, so a ready project's report shrinks from about 3.4 KB to 0.7 KB.
  `details=true` keeps them. ([#77](https://github.com/keyfire/edt-bridge/pull/77))

### Fixed

- `edt_test_form` runs when an MCP client calls it. The wrapper serves a call in a worker thread,
  and the form check installed a signal handler there, which Python allows in the main thread only.
  Every call ended with `signal only works in main thread`. The `test-form` command was not
  affected. ([#80](https://github.com/keyfire/edt-bridge/pull/80))
- `edt_test_form` plays a `steps` scenario. Every call with `steps` used to be refused with
  `invalid_input`: the wrapper wrote the scenario file without its `version`, and the scenario
  check requires it. ([#79](https://github.com/keyfire/edt-bridge/pull/79))
- `edt_check_info` resolves a short code such as `SU68`. Pass `projectName` with the code: the
  answer names the check in `resolvedId` and gives its description. The tool used to answer that a
  short code has no description, although `edt_project_errors` reports the standards checks by
  such codes. ([#79](https://github.com/keyfire/edt-bridge/pull/79))
- When the form item information service is unavailable, `edt_add_form_handler` reports that
  instead of saying that the form has no such event.
  ([#77](https://github.com/keyfire/edt-bridge/pull/77))
- `edt_apply_fix` applies a module fix in client EDT. It used to fail with `SWTException: Invalid
  thread access`; now the fix runs on the UI thread and the bridge saves the module editor
  (`editorSaved`). If that editor already holds unsaved changes, the fix is refused.
  ([#78](https://github.com/keyfire/edt-bridge/pull/78))

## <span id="2026-11-11--0390-0400-0410"></span>2026-11-11 – 0.41.0

### Added

- `EDT_BRIDGE_TOOLSET` limits the tool list to one kind of job: `processor`, `report` or
  `extension`, or several of them. The bridge and the wrapper list and run only the tools of those
  sets, and a call of another tool is refused with the sets that hold it. An unknown set name
  refuses the list and every call instead of falling back to all tools.
  ([#76](https://github.com/keyfire/edt-bridge/pull/76))
- `edt_tool_help` returns the description and parameter schema of one tool, with its tool sets.
  ([#76](https://github.com/keyfire/edt-bridge/pull/76))
- Print form layouts: `edt_add_template` creates a spreadsheet template with
  `templateType=SpreadsheetDocument`, `edt_read_spreadsheet` and `edt_write_spreadsheet` read and
  write it as column widths and named row areas of cells, and `edt_spreadsheet_render` draws it to
  a PNG. ([#76](https://github.com/keyfire/edt-bridge/pull/76))
- `test-form` and `edt_test_form` read the event log of the test infobase after the run.
  `eventLog.errors` gives the message, module, line and stack of every error the platform logged,
  such as a failed server call that the client shows only as an error window.
  ([#76](https://github.com/keyfire/edt-bridge/pull/76))
- `edt_property_reference` lists the properties a write tool can set on a common module, a field or
  a form item: the type of each property, the accepted enum values, the current value and the tool
  that takes them. The list comes from the code that validates the write, so it holds only the
  properties the object has. ([#76](https://github.com/keyfire/edt-bridge/pull/76))
- `edt_apply_fix` applies EDT's own quick fix to one marker of a check. A dry-run lists the fix
  variants, and a check without a quick fix is reported with `hasFix=false`. EDT applies a quick fix
  to a module only through the module editor, so on a headless bridge the call returns the variant
  and refuses to apply it. ([#76](https://github.com/keyfire/edt-bridge/pull/76))
- `edt_modify_dcs` adds a field to a data set and a parameter to a data composition schema without
  sending the whole XML. The rest of the file keeps its bytes, a duplicate field or parameter is
  refused, and apply needs the `sourceHash` of the dry-run.
  ([#76](https://github.com/keyfire/edt-bridge/pull/76))
- `edt_replace_module_fragment` edits a module outside its methods: directives, module variables,
  regions, a `#If` block. A batch of fragments opens and closes a region in one call, and the module
  has to parse afterwards. ([#75](https://github.com/keyfire/edt-bridge/pull/75))
- `edt_adopt_object` adopts a form, an attribute or a tabular section of an object, for example
  `Document.Order.Form.DocumentForm`. A form comes with its form model, so the extension can
  intercept its handlers. ([#74](https://github.com/keyfire/edt-bridge/pull/74))
- `edt_test_form` runs the main form of a built .epf or .erf in a fresh copy of a test infobase. It
  presses a command or plays a scenario and returns the messages and the error text. The wrapper
  serves it, and `EDT_BRIDGE_TEST_INFOBASE` names the infobase. ([#74](https://github.com/keyfire/edt-bridge/pull/74))
- `edt_add_template` creates a data composition schema template and can make it the report's main
  schema. `edt_read_dcs` and `edt_replace_dcs` read and replace the schema XML. A report built this
  way opens with the configuration's common report form. ([#74](https://github.com/keyfire/edt-bridge/pull/74))
- `edt_dump_external_object` can build in a copy of the infobase named by `EDT_BRIDGE_DUMP_INFOBASE`.
  Use it when the object refers to catalogs or enumerations of its base configuration: an empty
  infobase does not know those types, and the build fails with an XDTO error. ([#74](https://github.com/keyfire/edt-bridge/pull/74))

### Changed

- A refusal of `edt_modify_object`, `edt_modify_attribute` and the form-item tools names the
  accepted values: the enum literals for a misspelled value, the properties the target takes for an
  unknown or unavailable property. ([#76](https://github.com/keyfire/edt-bridge/pull/76))
- `test-form --form-title` and `formTitle` of `edt_test_form` take the platform wildcards `*` and
  `?`, so a title that carries a date matches in any locale. The form is still selected by its full
  name. On `form_not_found` the result lists the titles of the open forms in `observedTitles`.
  ([#76](https://github.com/keyfire/edt-bridge/pull/76))

### Fixed

- `edt_replace_dcs` and `edt_add_template` no longer say that `edt_project_errors` shows a malformed
  schema: EDT validation does not check the schema XML, the build does. When a build fails on a
  template file, the hint now names the template instead of the base configuration types.
  ([#76](https://github.com/keyfire/edt-bridge/pull/76))
- `edt_add_method` refuses a form module with no form model next to it. Such a module parsed and
  counted as an interception, but never ran. ([#74](https://github.com/keyfire/edt-bridge/pull/74))
- `edt_project_errors` says when the requested object is not in the project. It used to wait for a
  check that never started. ([#74](https://github.com/keyfire/edt-bridge/pull/74))

## <span id="2026-11-07--0373-0380-0381-0382"></span><span id="2026-11-07--0360-0370-0371-0372"></span><span id="2026-11-07--0372"></span>2026-11-07 – 0.38.2

### Added

- `test-form` opens the standard form of an external report that declares a main data
  composition schema and has no custom main form. A `click` step can use the button's
  internal name when several buttons share a caption.
  ([#71](https://github.com/keyfire/edt-bridge/pull/71))
- `edt_create_external_object` creates an external report with `kind=report`. The default
  remains an external data processor; both support a base project, managed forms and export.
  ([#67](https://github.com/keyfire/edt-bridge/pull/67))
- `test-form` opens ERF files and configuration object forms in an explicit file test infobase.
  JSON scenarios check fields, report cells, fresh messages and saved values after reopening.
  ([#67](https://github.com/keyfire/edt-bridge/pull/67))
- `edt_projects` and `edt_project_errors` report model and validation progress, workspace jobs,
  and the time of observed changes.
  ([#66](https://github.com/keyfire/edt-bridge/pull/66))
- `GET /status` reports JVM memory, garbage collection and available Linux cgroup v2 metrics.
  ([#66](https://github.com/keyfire/edt-bridge/pull/66))
- `edt_platform_build_readiness` tests the selected Designer's ability to run against a temporary
  file infobase.
  ([#66](https://github.com/keyfire/edt-bridge/pull/66))
- `edt-bridge-mcp test-form` checks a command on an EPF's main managed form in a file test
  infobase and saves a JSON report and PNG screenshot on Linux with Xvfb.
  ([#66](https://github.com/keyfire/edt-bridge/pull/66))

### Changed

- Rebuilt 0.38.0 for publication with PyPI attestations.
  ([#72](https://github.com/keyfire/edt-bridge/pull/72))

### Fixed

- `test-form` retries the connection to a slow-starting test client within the
  remaining `--timeout`. Previously, retries stopped after 30 seconds.
  ([#73](https://github.com/keyfire/edt-bridge/pull/73))

- `test-form` reads the message panel only when a scenario checks messages. A table
  check can now click "Generate" in an external report with an empty message panel.
  ([#70](https://github.com/keyfire/edt-bridge/pull/70))
- `/status` and `/shutdown` use separate workers from `/mcp`, so they can respond while
  both MCP workers are busy.
  ([#69](https://github.com/keyfire/edt-bridge/pull/69))
- `test-form` retries the connection when the client opens its port before it can accept
  a test session. The form scenario starts after the connection succeeds.
  ([#68](https://github.com/keyfire/edt-bridge/pull/68))
- Platform command failures identify the executable, operation and exit code.
  ([#66](https://github.com/keyfire/edt-bridge/pull/66))
- `edt_form_render` identifies missing display or renderer prerequisites and reports the stage
  when EDT cannot produce a PNG. Windows headless was verified for TAXI and VERSION8_5;
  the tested Linux GTK/Xvfb profile still fails in the native SCom renderer.
  ([#66](https://github.com/keyfire/edt-bridge/pull/66))
- `edt_add_form_item` accepts `decorationType=Label` or `decorationType=Picture` and creates the
  decoration through EDT with matching `extInfo`.
  ([#66](https://github.com/keyfire/edt-bridge/pull/66))

## 2026-11-06 – 0.35.0

### Added

- `self-update --version X.Y.Z` selects a released wrapper and JAR. The command checks the JAR's
  SHA256 before replacing it. ([#65](https://github.com/keyfire/edt-bridge/pull/65))
- `status` reports the wrapper version. `status --all` checks it against each running bridge and
  reports version mismatches on stderr. ([#65](https://github.com/keyfire/edt-bridge/pull/65))

### Fixed

- On Windows the wrapper and launch scripts find EDT under `%ProgramFiles%\1C\1CE\components`.
  They compare version and build numbers numerically. [Issue #64](https://github.com/keyfire/edt-bridge/issues/64).
  ([#65](https://github.com/keyfire/edt-bridge/pull/65))
- `/status` preserves `+` in the EDT installation path. This lets `status --all` find the JAR in
  `dropins`. ([#65](https://github.com/keyfire/edt-bridge/pull/65))
- If writing to `dropins` fails, the wrapper reports the cause. On Windows a permission error also
  explains how to retry the update. ([#65](https://github.com/keyfire/edt-bridge/pull/65))

<a id="2026-11-03--0340"></a>

## <span id="2026-11-03--0340-0341"></span>2026-11-03 – 0.34.1

### Added

- `edt_designer_agent list` reports the configurator sessions EDT keeps for its own infobases in `edtSessions` (infobase, bound projects, pid, `live`/`dead`/`external` state) and other thick-client processes in `otherConfigurators`. `action=stop-edt` closes EDT's session for one registered infobase through EDT.
  ([#62](https://github.com/keyfire/edt-bridge/pull/62))
- `edt_modify_form_item` and `edt_add_form_item` accept `choiceFoldersAndItems` for input fields: `Auto`, `Items`, `Folders` or `FoldersAndItems`. `edt_form_structure` reports the value.
  ([#62](https://github.com/keyfire/edt-bridge/pull/62))

### Fixed

- `shutdown` reports the headless session down only after its processes have exited. On Linux it also stops the runtime that the CLI starts from `1cedt -console`, together with the JVM under it. Fixes [issue #61](https://github.com/keyfire/edt-bridge/issues/61).
  ([#63](https://github.com/keyfire/edt-bridge/pull/63))
- `shutdown --force`, `gui` and the keepalive cleanup only touch the session of the requested workspace, installation and port. Before, they matched processes by name and could close another bridge's EDT on the same machine.
  ([#63](https://github.com/keyfire/edt-bridge/pull/63))
- `edt_add_method` creates the first method of a missing typed module of an existing object, such as a catalog's `ObjectModule`. The proxy check was limited to common modules and refused these slots.
  ([#62](https://github.com/keyfire/edt-bridge/pull/62))
- `edt_replace_html_template` no longer blocks EDT when an infobase update is waiting for an answer. The write waits for the project operation off the UI thread with a deadline and returns `busy=true` without writing when EDT does not release the project.
  ([#62](https://github.com/keyfire/edt-bridge/pull/62))

<a id="2026-11-01--0310"></a>

## <span id="2026-11-01--0310-0320-0330"></span>2026-11-01 – 0.33.0

### Added

- `edt_form_identifiers` audits every visual form ID and repairs selected duplicates. New items use EDT's allocator; open form editors block conflicting writes.
  ([#60](https://github.com/keyfire/edt-bridge/pull/60))
- `edt_read_html_template` and `edt_replace_html_template` read and replace the exact saved HTML source for one language. Hash checks and unsaved-editor guards protect the source; other languages stay unchanged.
  ([#60](https://github.com/keyfire/edt-bridge/pull/60))
- `edt_replace_method` edits an existing BSL method while preserving the rest of its module. Preview the replacement before applying it; stale source and unsaved editors prevent the write.
  ([#59](https://github.com/keyfire/edt-bridge/pull/59))
- Attribute writers accept `use` and `multiLine`. Managed-form fields support HTML documents, dimensions, stretch and choice options; tables expose row-set, insertion, ordering and read-only controls. Write replies include observed model properties.
  ([#58](https://github.com/keyfire/edt-bridge/pull/58))
- `edt_support_status` reads the object's direct-edit policy and reports `EDITABLE`, `READ_ONLY` or `UNKNOWN`.
  ([#58](https://github.com/keyfire/edt-bridge/pull/58))
- `edt_applications` lists native EDT applications, associates an existing registered infobase and starts or stops its thin client. Stop is limited to the exact process returned to this bridge instance.
  ([#58](https://github.com/keyfire/edt-bridge/pull/58))

### Fixed

- Associating an existing infobase uses the current branch context and verifies that the native EDT application appears. Repeated association does not create a duplicate.
  ([#60](https://github.com/keyfire/edt-bridge/pull/60))
- Scoped project checks request native metadata validation and report marker freshness, incomplete coverage and cancellation. Diagnostic messages redact credentials.
  ([#60](https://github.com/keyfire/edt-bridge/pull/60))
- Method ranges keep module code that precedes a method on the same line outside the edit. Replacing or moving a method leaves that code intact.
  ([#59](https://github.com/keyfire/edt-bridge/pull/59))
- The Bash build includes the native application-manager dependencies. A regression checks that Bash and PowerShell compile against the same bundles.
  ([#58](https://github.com/keyfire/edt-bridge/pull/58))
- Form creation assigns the default slot for the requested form kind, including catalog item and folder forms. Unlimited strings receive an explicit string qualifier.
  ([#58](https://github.com/keyfire/edt-bridge/pull/58))
- Form traversal includes the native `AutoCommandBar`. Buttons can be added or moved to it while the structural bar itself cannot be moved or removed.
  ([#58](https://github.com/keyfire/edt-bridge/pull/58))
- Reimporting an already registered project reopens it when closed and reuses it when open, preserving its settings and infobase associations.
  ([#58](https://github.com/keyfire/edt-bridge/pull/58))

## 2026-10-30 – 0.30.0

### Added

- `edt_metadata_details` returns scheduled-job properties, including model defaults that are omitted from `.mdo` files.
  ([#57](https://github.com/keyfire/edt-bridge/pull/57))

### Changed

- JSON examples in the Russian and English tool guides use multiline formatting.
  ([#57](https://github.com/keyfire/edt-bridge/pull/57))

### Fixed

- Metadata reference search finds tables in dynamic-list queries with data-composition `WHERE` and `JOIN` extensions. Invalid queries retain incomplete-coverage diagnostics.
  ([#57](https://github.com/keyfire/edt-bridge/pull/57))
- Auto-start reports early CLI exits with their code and a bounded output tail instead of waiting for the readiness timeout. Failed starts can be retried; the detached CLI remains independent of short-lived wrapper commands.
  ([#57](https://github.com/keyfire/edt-bridge/pull/57))

## <span id="2026-10-28--0291-0290-0280"></span>2026-10-28 – 0.29.1

### Added

- `edt_add_attribute` and `edt_modify_attribute` accept `kind=attribute|resource|dimension` for the four register kinds. Existing calls continue to address attributes; type, Russian synonym and comment are supported.
  ([#53](https://github.com/keyfire/edt-bridge/pull/53))
- Method placement accepts `beforeMethod`/`afterMethod` and nested region paths; `edt_move_method` preserves the method text, documentation and directives. Native method rename updates callers and previews affected files before applying.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- Managed-form items can be inserted or moved by sibling position while preserving IDs, children and handlers. Group layout properties, field kinds and scalar choice lists are available through the model.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- Common-module execution flags and result reuse can be set on create or with `edt_modify_object`. `edt_update_subsystem` edits membership; `extendModule` enables extending an adopted common module.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- `edt_project_errors` can save a bounded validation baseline and compare new and resolved problems within the same project and filters. Line shifts and duplicate markers are handled separately.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- `edt_register_infobase` registers an existing server infobase in EDT. `edt_import_external_object` imports an existing EPF/ERF through EDT or the platform on disk, with an optional base configuration.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- `edt_search_queries` searches dynamic-list and DCS dataset query fields. Metadata references include a separate query-source scan; form structure returns dynamic-list settings and bounded query text.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- `status --all` reports every detected bridge, its workspace, versions and project readiness without starting EDT. Explicit ports and ranges can be selected.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- `edt_update_infobase` with `transport=agent` loads only changed files after checking the infobase state.
  File loading is skipped when the export is unchanged; if partial-load conditions are not met,
  the full configuration is loaded. `fullLoad=true` requests a full load.
  ([#46](https://github.com/keyfire/edt-bridge/pull/46))

### Changed
- Creating or adopting metadata preserves an existing alphabetic Configuration list; a custom list order is retained.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- The wrapper ships the full generated tool catalog, so the same tool schemas remain available while EDT is stopped.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- Rewrote the Russian and English documentation and increased the article width to 960 px.
  ([#47](https://github.com/keyfire/edt-bridge/pull/47), [#48](https://github.com/keyfire/edt-bridge/pull/48))
- Repository instructions now require the `tooling-docs-writing` skill for documentation changes.
  ([#49](https://github.com/keyfire/edt-bridge/pull/49))

### Fixed

- Field additions check names across attributes, resources and dimensions, including inside the write transaction. Kind mismatches return the exact member FQN and modification/deletion/rename hints. Aggregate register resources require an explicit numeric type. A committed change keeps `applied=true` if its subsequent export fails.
  ([#53](https://github.com/keyfire/edt-bridge/pull/53))
- `edt_delete_object` reports possible remaining uses in BSL, queries and form bindings before and after deleting a metadata member. The response no longer promises a complete BSL cascade, and identifies controls whose data binding was cleared.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- Generated form-item handlers include the implicit item parameter. Native command-handler rename preserves its action container on EDT 2026.2. Adding the first method to an existing empty module creates its BSL file after model and parser checks.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- Validation no longer reports an unavailable or warming model as clean. Module paths include traced EDT-check markers; validation waits are configurable, and a timeout returns explicit partial results.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- Regular-expression searches use Unicode word classes and case folding. Common-attribute composition and event-subscription source/event/handler fields are exposed.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- External-object form attributes resolve reference types against their base configuration. Explicit button names survive EDT generation.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- Disk EPF/ERF builds replace the destination only after success, preserve an existing artifact on failure and decode platform logs correctly. Full Linux platform layouts are recognized without choosing a thin client first.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))
- Workspace ownership is checked independently of bridge port and install; live workspace locks are preserved. HTTP authentication failures are readable, and updates warn when EDT still refers to an older bundle.
  ([#52](https://github.com/keyfire/edt-bridge/pull/52))

## 2026-10-05 – 0.27.3

### Fixed
- **MCP startup no longer times out on Windows when EDT is not running.** The wrapper probes
  ports in parallel and returns the tool list while EDT starts in the background. A slow or
  non-HTTP service on a higher port no longer delays or breaks discovery of a working bridge.
  ([#22](https://github.com/keyfire/edt-bridge/pull/22))

## 2026-09-23 – 0.27.2

### Changed
- Python comments and docstrings consistently use hyphens. Ordinary string literals remain unchanged.
  ([#21](https://github.com/keyfire/edt-bridge/pull/21))

### Added
- **The documentation guard catches a sentence that explains a change by naming who asked for
  it.** The repository has one author, so that sentence gives the reader nothing to act on and
  suggests the code was written for somebody else; what belongs there is what the previous
  behaviour or text got wrong. Both editions of the pages and documents are read, and with them
  the comments of `python`, `scripts` and the Java of the plugin. The table comes from
  `docsguard@v0.10.0` and catches a turn of phrase rather than a word, so a form's owner and the
  owner's explicit override stay quiet. ([#20](https://github.com/keyfire/edt-bridge/pull/20))
- **The conventions guard requires a process started from `python/src` to name its stdin.** The
  check reads the shipped wrapper alone. A generator and a test run from a console, and a console
  stdin is safe to hand on. ([#19](https://github.com/keyfire/edt-bridge/pull/19))

### Fixed
- **A child process of the wrapper no longer inherits the stdin the MCP client speaks over.** On
  Windows a child holding that handle never reaches its own exit. Whether that hurts depends on
  the command. `tasklist`, `powershell` and `taskkill` close their end and leave, so the process
  lookup was unaffected, but pip did not exit during plugin self-update. Inside a live
  server `pip --version` answered in 0.3 seconds with an empty stdin and hung to the timeout
  without one. Six process starts in `python/src` pass `stdin=subprocess.DEVNULL` now.
  ([#19](https://github.com/keyfire/edt-bridge/pull/19))

## 2026-09-12 – 0.27.1

### Added
- **`python/tests/test_conventions.py` detects a test shadowed by another test with the same name.**
  Python keeps the last definition, so a new test can replace an existing one. The total test count
  can still rise when other tests are added. The [docsguard](https://github.com/keyfire/docsguard)
  check scans `python/tests` and reports the line of the new definition to rename.
  ([#18](https://github.com/keyfire/edt-bridge/pull/18))
- **`scripts/changelog-link.py` writes a pull request link into both changelog editions.** It takes
  the number, links every entry of the topmost section that lacks a link, moves the link to a
  continuation line where the entry already fills the width, and rebuilds the mirrored pages.
  Writing that by hand into two files is how one of them ends up wrong.
  ([#17](https://github.com/keyfire/edt-bridge/pull/17))
- **`python/tests/test_conventions.py` fails on a text file written without `newline=""`.** Text
  mode otherwise translates every line feed into the platform's ending. The check comes from the
  shared [docsguard](https://github.com/keyfire/docsguard) and reads `python/src` and `scripts`; a
  test writes into a temporary directory, so the test folder stays out of it.
  ([#16](https://github.com/keyfire/edt-bridge/pull/16))
- **`python/tests/test_headless_batch.py` reads the bytes of the batch file back.** Comparing
  strings walks straight past a doubled line ending, and that is what the file carried.
  ([#16](https://github.com/keyfire/edt-bridge/pull/16))
- **The jargon check now reads the wrapper's Russian help.** `scripts/check_docs.py` names the
  message catalog `python/src/edt_bridge_mcp/i18n.py` to the guard. Help text reaches a terminal the
  way a page reaches the site, and until now no check read it.
  ([#15](https://github.com/keyfire/edt-bridge/pull/15))
- **`python/tests/test_conventions.py` catches a process read as text without an encoding.** It
  parses the sources with `ast`: a text search walks past the `(run or subprocess.run)(...)` shape.
  The check comes from the shared [docsguard](https://github.com/keyfire/docsguard).
  ([#11](https://github.com/keyfire/edt-bridge/pull/11))
- **The Russian pages are checked for transliterated jargon.** `scripts/check_docs.py` takes the
  dictionary from the shared guard and fails on words like `прогон` and `воркспейс`. The guard finds
  `docs/*.ru.md` by itself, so the script names `docs/ru/*.ru.md` and `python/README.ru.md` as well.
  A word the text quotes as a word goes in backticks, and the check walks past those.
  ([#14](https://github.com/keyfire/edt-bridge/pull/14))

### Changed
- **`ci` installs `docsguard@v0.9.0` instead of `v0.8.0`.** In that release the source checks read a
  file as `utf-8-sig`. Editors on Windows write a byte-order mark without being asked, `ast`
  answered it with a `SyntaxError`, and one such file took down the findings from every other file
  with it. ([#18](https://github.com/keyfire/edt-bridge/pull/18))
- **The two coverage checks in `scripts/check_docs.py` use the shared guard.** Previously each
  check computed its own set difference. The environment-variable check had already lost the empty
  extraction check present in the tool check. `coverage_problems` checks differences in both
  directions and an empty extraction. ([#17](https://github.com/keyfire/edt-bridge/pull/17))
- **The environment-variable check includes names bound to constants.** This covers
  `EDT_BRIDGE_LANG` and `EDT_BRIDGE_PLUGIN_INDEX`, which the check previously missed. It also checks
  the reverse: a variable described on the installation page must exist in the code.
  ([#17](https://github.com/keyfire/edt-bridge/pull/17))
- **`ci` installs `docsguard@v0.8.0` instead of `v0.7.1`.** That version checks string literals in the sources. The dictionary also gained six words:
  `дашборд`, `бэкенд`, `лаунчер`, `мейнтейнер`, `топ-объект`, `легаси`.
  ([#15](https://github.com/keyfire/edt-bridge/pull/15))
- **`ci` installs `docsguard@v0.7.1` instead of `v0.4.0`.** That version added the jargon dictionary.
  ([#14](https://github.com/keyfire/edt-bridge/pull/14))
- **The Russian help uses `рабочая область` instead of the transliterated `воркспейс`.** It
  covers `--workspace` and the description of the `gui` command. A person reads that text in a
  terminal, which is no place for a transliteration.
  ([#13](https://github.com/keyfire/edt-bridge/pull/13))
- **The documentation is rewritten in plain language.** Long sentences are cut up, mid-sentence
  parentheticals and shouted words are gone, and the Russian edition drops its transliterations. The
  English edition reads as English rather than as a translation of the Russian.
  ([#13](https://github.com/keyfire/edt-bridge/pull/13))
- **The shared guard is installed by tag, not from `@main`.** On a branch pin, a `docsguard` commit
  landed in a run here in the middle of unrelated work, and a red run caused by no commit of ours is
  one nobody reads. `ci` now installs `docsguard@v0.4.0`, and raising the pin is a pull request of
  its own. ([#11](https://github.com/keyfire/edt-bridge/pull/11))

### Fixed
- **`.gitattributes` specifies line endings for the repository.** The `* text=auto eol=lf` line
  stores and checks out text files with LF regardless of the machine's settings. The `newline=""`
  option in Python generators controls writing, but does not remove carriage returns that
  `scripts/sync-docs.mjs` can copy from the tool catalogue page into both READMEs.
  ([#18](https://github.com/keyfire/edt-bridge/pull/18))
- **The batch file of the Windows auto-start gets one carriage return per line.** Its lines are
  joined with CRLF, and `write_text` in text mode translated each of those again, so every line went
  to disk as `\r\r\n`. Two writes beside it had the same shape: the pipx metadata the self-update
  corrects, and the staged copy of an SVG the diagram renderer hands to a browser.
  ([#16](https://github.com/keyfire/edt-bridge/pull/16))
- **Two processes read as text now name their encoding.** They are the POSIX half of the process
  lookup and the pip run behind a plugin update. Without an encoding the decode raises inside the
  reader thread, the output comes back empty, and the guard reads that emptiness as "no such
  process". ([#11](https://github.com/keyfire/edt-bridge/pull/11))
- **The entry about the Russian command help now quotes both words in backticks.** It named
  `воркспейс` while telling how that word had been replaced, and it became the first finding of the
  new check. ([#14](https://github.com/keyfire/edt-bridge/pull/14))

## 2026-09-11 – 0.27.0

### Fixed
- **Stopping an unavailable agent no longer waits for SSH reconnection.** A forcibly terminated
  agent can leave a Designer session holding the infobase lock. A graceful stop needs an active
  SSH session. Previously, a lost session caused a full reconnection cycle. The measured stop time
  fell from 35.6 to 0.1 seconds. ([#8](https://github.com/keyfire/edt-bridge/pull/8))
- **Stopping a terminated agent closes its session and removes its directory.** Previously, an
  agent whose process had exited was removed from the registry. `stop` returned "no agent is running for X".
  The directory recording its Designer session remained on disk, and the session
  held the infobase lock. `stop` now ends the session, removes the directory, and reports the
  result. ([#9](https://github.com/keyfire/edt-bridge/pull/9))

## 2026-09-10 – 0.26.0

### Fixed
- **A running agent does not execute a call for a different infobase user.** Credentials are
  bound to the agent at startup and used by its SSH session. Previously, `infobaseUser` on later
  calls was ignored. The call ran as the agent's user, or failed with `Auth fail` without identifying
  the user or cause if the agent had started without one. A request for another user is now refused
  with the active identity and instructions for changing it. A call without a specified user still
  uses the running agent. Authentication failures also include a hint unless the agent log identifies
  the configuration lock as the cause. ([#4](https://github.com/keyfire/edt-bridge/pull/4))
- **`transport=agent` substitutes the project's associated infobase.** `infobase` is documented as
  optional and the EDT synchronization route has always filled it in from the project, but the agent
  route answered a well-formed call with "an infobase name, uuid or address is required". ([#4](https://github.com/keyfire/edt-bridge/pull/4))
- **Stopping an agent removes its directory after the process exits.** When the platform disconnected
  SSH because it could not acquire the configuration lock, `stop` terminated the agent and removed
  its directory immediately. The process still held `agent.log`, leaving an `edtbridge-agent-*`
  directory in `%TEMP%` with an empty log and no ownership record. In one measurement, the process
  exited 150 ms after the record was removed. `stop` now waits for the process and retries removal
  for up to five seconds. On repetition, the directory was gone when stop returned.
  ([`1795fc6`](https://github.com/keyfire/edt-bridge/commit/1795fc6))
- **The agent listing distinguishes directories left by the current and previous bridge processes.**
  Previously, every directory was reported as "left over from an earlier bridge process". A directory
  created by the current process and not removed at stop can indicate that its agent still holds a
  Designer session and the infobase configuration lock. The bridge tracks directories it creates.
  The response identifies their origin in `origin` and counts the two categories separately.
  ([`1795fc6`](https://github.com/keyfire/edt-bridge/commit/1795fc6))
- **The caller supplies answers to platform questions.** Previously, no question handler was
  registered. For example, a locked infobase could prompt for cancellation or retry; for a change
  without table structure changes, it could also offer a dynamic update while sessions continued.
  The operation failed with "question delegate has not been specified" under every
  `sessionTermination` value, which controls a different branch. Dynamic updates were unavailable,
  and a code-only change required a maintenance window. A handler is now registered for every
  session. Without `answer`, the question and options are returned without an answer;
  `answer=<value>` selects an option. The bridge does not select one automatically because an option
  can terminate other users' sessions. ([#6](https://github.com/keyfire/edt-bridge/pull/6))
- **Errors after answering a platform question are distinguished from invalid answer choices.**
  Previously, an operation could fail after accepting an answer and report that the choice was not
  offered, hiding the platform error. The messages now distinguish these cases and identify the
  cause. The `sessionTermination` description also explains that `force` cannot resolve the lock
  when background jobs reconnect within a minute; use a maintenance window
  (`edt_infobase_maintenance`) in that case. ([#6](https://github.com/keyfire/edt-bridge/pull/6))
- **`edt_infobase_config_state` does not treat an empty structure-change list as proof that the
  database configuration is applied.** A change without table changes produces an empty list even
  when sessions still run old code. The response reports only the confirmed state.
  ([#6](https://github.com/keyfire/edt-bridge/pull/6))
- **The status page runs tools when a token is configured.** Previously, the tool list was requested
  at page load before a token could be entered. A 401 response became an empty list without a
  message, leaving only the "Expand all" and "Collapse all" buttons. Entering a token saved its
  value without requesting the list again, so tools could not be run. The list is now requested
  again after token entry, and HTTP failures are reported separately.
  ([#5](https://github.com/keyfire/edt-bridge/pull/5))

## <span id="2026-09-09--0230-0240-0250"></span>2026-09-09 – 0.25.0

### Added
- **`status` reports the jar version in dropins alongside the running bridge version.** A headless
  EDT started before the jar was replaced continues to run the previous code. For example,
  `/status` returned 0.21.0 when dropins already contained 0.22.0. The wrapper reads the jar from
  disk and returns `jarOnDisk` with its version, path, and `current` flag. When versions differ,
  the command reports that EDT must be restarted. `self-update` also reports both versions.

### Fixed
- **A slow tool no longer holds the requests behind it.** The wrapper read one frame from stdin,
  ran it to the end and only then read the next: while `edt_project_errors` refreshed a project,
  built it and waited for validation to settle, everything the client sent meanwhile sat unread
  and timed out - even though the bridge itself was answering other calls in under a second
  (measured: light calls returned in 0.4-1.4 s throughout a 15-second run over a large applied
  configuration). Requests are now served on a small pool (8 at a time). Measured on the
  same configuration: `edt_project_errors` took 11.5 s while `edt_projects` answered in 0.34 s
  and `ping` in 0.30 s, both of them behind it in the stream.
- **The shared options are accepted before the command, as the help promises.**
  `edt-bridge-mcp --port 8770 status` answered "unrecognized arguments: status" - the command was
  looked for in the first position only, while the help states that the connection options belong to the
  server mode and to every command, which reads as "in any order". The command is now found
  wherever it stands; an option that takes a value is skipped together with its value, so a port
  number is never mistaken for a command name.

### Fixed
- **A filter for a form named `Форма` excludes findings from other forms of the object.** An EDT
  marker uses an object presentation (`ВнешняяОбработка.Проба.Форма.Контроль.Форма.Модуль`).
  Previously, the filter matched the object and form names as segments in any position, so the
  form word also matched a sibling form. In a test with forms `Форма` and `Контроль` and one
  error in each, `...Form.Форма` returned 7 of 8 findings, including four from `Контроль`. The
  object, form type and form name segments must now appear consecutively and in order. The form
  type is recognized in both languages, including the plural used in paths.

- **A running agent from the requested version line can be reused.** Previously, reuse compared
  the agent against the newest installed build of that line. A server on 8.5.1.1302 with
  8.5.1.1464 installed rejected its own agent for `8.5.1` and suggested a restart on the
  incompatible build. A line now accepts any build in that line; a specific build accepts only
  itself. Remaining errors identify the build a restart would select. Reuse of a suitable agent
  no longer scans installation directories.

- **Installation directories are scanned once per call.** Previously, if no suitable installation
  was found, `rac`, `ibcmd` and the configurator agent scanned twice: to select a build and to list
  installed versions in the error. The agent also scanned when reusing a running agent. Both
  results now use one scan.

- **`edt_infobase_maintenance action=end` clears `sessions-deny`.** Previously the flag was
  cleared only if `sessionsDeny` was passed again to `end`. Arguments from the separate `begin`
  call are not retained. `end` reported "denial flags lowered" while access remained denied; the
  actual state was available in `flags`. `end` now clears the flags that `begin` can set and
  reports any flag that remains set.
- **An SSH login error reports an infobase lock.** When another configurator held the configuration
  lock, `edt_update_infobase transport=agent` returned `AuthenticationException` and "Auth fail"
  even though the cause was unrelated to credentials. The platform's explanation remained in the
  agent's `/Out` log. A refused login now checks the log, reports the lock and lists running
  thick-client processes.

- **An `fqn` form filter excludes other forms of the object.** Previously, the filter used only
  the object name, so a request for form Контроль also returned findings for form Форма. The
  filter now matches both the object and form names.

- **`self-update` tells a failed add-on from a failed update.** The jar and the wrapper reaching
  0.22.0 while the plugin step failed on an unreachable source exited 1, exactly like a run that
  updated nothing: the exit code could not answer the question a caller has. It now separates them –
  `0` everything asked for, `1` the bridge itself did not update (or nothing did), `2` the bridge is
  current and only a wrapper plugin is not – and closes with a line naming each step's outcome.

## 2026-09-08 – 0.22.0

### Fixed
- **`platformVersion` pins a build when it is written out in full.** Four digits were truncated to
  the line before anything was looked up, so `8.5.1.1302` resolved to the newest 8.5.1 build
  installed and the configurator died at the stand with "Несоответствие версий клиента и сервера" –
  the build a server infobase requires was the one thing a caller could not ask for. Four digits
  now admit that build alone; three (`8.5.1`) still mean the line and its newest build. The rule is
  one for the configurator agent, `rac` and `ibcmd`: a running agent serves only when it is the
  build a fresh start would have chosen, a request that is neither a build nor a line is refused
  instead of read as a line, and a refusal names the builds that ARE installed.

## 2026-09-06 – 0.21.0

### Added
- **`edt_project_errors` reports marker freshness.** Previously, the report did not distinguish
  old markers from current ones. Refreshing required `edt_clean_project` and a full rebuild, which
  could take minutes for one module in a large configuration. Each problem now has `stale` when its
  marker predates the file's last disk change, and `unsynchronized` when the workspace has not read
  that change. The summary includes counts, and `hint` suggests actions. `refresh=true` rereads the
  selected scope and runs an incremental build before reading markers; for one module this takes
  seconds.

## 2026-09-05 – 0.20.0

### Fixed
- **`edt_project_errors` accepts multiple severities: `severity: "ERROR,WARNING"`.** Previously,
  a comma-separated value matched no severity and returned zero results in a workspace with
  13 698 problems. Filtering only `ERROR` also omitted EDT's warning for a call to an undefined
  method.

## 2026-09-02 – 0.19.0

### Added
- **`edt_validate_query` checks temporary tables across a query batch.** Previously, EDT validated
  individual queries against metadata without considering the entire batch. A query could read a
  `ПОМЕСТИТЬ` table that earlier queries had not created or had already dropped, and the error
  appeared only on the platform. The bridge now tracks table creation and removal and reports the
  read position. It returns an ERROR for `queryText`, which is treated as a self-contained batch,
  and INFO for a module literal, where a shared temporary table manager or another literal may
  create the table. In a tested configuration, all 195 such reads in 3125 literals were valid.
- **`edt_project_errors` has a `brief` form.** It returns one line per problem with severity,
  resource and line, message, and check ID, below a one-line summary. Full objects with
  `extraInfo` and paths are omitted in this mode.

### Changed
- **The tools page describes `edt_project_errors` results.** EDT reports a call to a missing
  method in another module as warning `SU239`. An undefined call without a module name is an error.
  The `modulePath` filter returns only Eclipse markers, so checking generated code requires
  warnings and the `fqn` filter. This was verified against a running model where the earlier report
  had not indicated the problem.

## 2026-08-30 – 0.18.1

### Changed
- **The package description includes the bridge's capabilities.** The PyPI summary previously
  described only the wrapper forwarding requests to a running EDT. It now names diagnostics,
  metadata, query validation, write tools, infobases, and debugging.

## 2026-08-28 – 0.18.0

### Added
- **Plugins can call a running bridge.** A handler with a `bridge` parameter
  (`handler(arguments, bridge)`) receives a callable that invokes a tool and returns its result
  text. The call does not start EDT. If the bridge is unavailable, the callable raises an exception
  with a message, and the plugin returns the message without waiting for a headless EDT to start.
  The MCP server and the `call` command both pass the callable. For example, a documentation plugin
  can search its bundled books and the bridge's Syntax Helper together.
- **`self-update` updates the wrapper plugins too.** Every distribution publishing
  `edt_bridge.tools` entry points is updated through pip from the source it was installed
  from – its git repository (read from PEP 610 `direct_url.json`), or a package index by
  project name, with `EDT_BRIDGE_PLUGIN_INDEX` naming the index. pip is reached the way the
  environment allows: `pipx runpip` for a pipx venv (works on uv-built venvs that have no
  pip module), the venv's own pip otherwise; unlike the wrapper itself, a plugin has no exe
  for a running client to hold, so pip's route is safe here. `--plugins-only` limits the run
  to the plugins; each one is reported as `name: old -> new`.

## 2026-08-27 – 0.17.0

### Added
- **The wrapper accepts plugins.** External packages installed in the wrapper environment
  (`pipx inject edt-bridge-mcp <package>`) declare MCP tools through the `edt_bridge.tools`
  entry-point group. The wrapper lists and runs those tools even when EDT is not running.
  Plugins can provide reference material under a third-party license or tools for an internal
  service. The `plugins` command lists plugins and explains loading errors;
  `EDT_BRIDGE_NO_PLUGINS=1` disables discovery. A failing entry point, duplicate tool name or
  name that shadows a wrapper tool causes a discovery error. The MCP server continues serving
  the bridge and reports the error to stderr.

## 2026-08-26

### Added
- **`edt_validate_query` reads queries from a module.** Specify a module with `modulePath` and,
  optionally, one `method` instead of pasting the query text. The tool extracts query literals
  framed with `|` from the model, removes the framing and validates each query. One call checks
  the module's queries against their current text. A query must be a framed multiline literal
  whose first word is ВЫБРАТЬ or SELECT. Single-line captions and parts of concatenated queries
  are not recognized.

## <span id="2026-08-23--0150-0160"></span>2026-08-23 – 0.16.0

### Added
- **`edt_add_form_handler`** registers an event handler on a form or on one of its items – the
  `handlers` entry in `Form.form` without which the platform never calls the procedure. The
  allowed events come from EDT, and the optional stub contains the event's signature and
  directive.
- **`edt_modify_form_item` renames an item** (`newName`) – nothing could: `edt_rename` works on
  metadata, not on the pieces of a form.
- **Infobase credentials are in the schema of `edt_infobase_sessions`** – `infobaseUser` and
  `infobasePassword` were read but not declared, so no caller could find them.

### Changed
- **The form tools agree on one parameter name: `formFqn`.** `edt_form_structure` and
  `edt_form_render` called it `fqn` while everything that writes a form called it `formFqn` –
  cosmetic until an argument outside the schema started refusing the call. The old name is still
  read, and both answers now carry `formFqn` next to the old `fqn` key.

### Fixed
- **`shutdown` detects a session after its port closes.** The CLI can outlive the framework it
  hosted and retain the workspace lock. Previously, it answered "nothing to shut down" and the
  next start failed because of that lock.
- **`--json-file` accepts a file with a byte order mark**, which is what the Windows shells
  write by default.
- **`edt_dump_external_object` falls back to the on-disk route** when the EDT dumper refuses,
  for example for an object bound to a base configuration. It also restores auto-dump generation
  if the refusal disabled it. Use `route` to select the route explicitly.
- **`scripts/sync-docs.mjs` survives a CRLF checkout** – it used to leave the page frontmatter
  inside the README block, which then read as stale.
- **An argument outside the schema rejects the call.** Previously, the argument was ignored:
  an erase requested with `deleteContents` kept the files but returned a success response. The
  error now suggests a similar name and lists the accepted arguments.
- **The launchers report the EDT installation they use.** `run-headless.ps1` and `run-gui.ps1`
  print the selected installation, its dropins, and the bridge jar name and time. They warn if
  dropins contains two jars (Equinox loads an arbitrary one) or the jar in `build/` is newer than
  the installed jar. This helps identify a jar installed in another EDT copy.

## 2026-08-17 – 0.14.0

### Added
- **OBJECT types in the form-attribute grammar.** The tool parses
  `ВнешняяОбработкаОбъект.X`, `СправочникОбъект.X` and other object types, allowing it to add
  the main form attribute. Previously, only reference types parsed, `edt_add_form_attribute`
  returned "type does not parse", and the attribute used to reach the object module had to be
  added to `Form.form` by hand.

### Fixed
- **A table's title no longer lands on every generated column.** EDT hands the new-item
  descriptor to each column it generates from the bound attribute, so a table titled "Rates"
  came out with that same caption on all of its columns. The table is now created untitled and
  titled afterwards; the columns keep the default EDT gives them.

## 2026-08-16 – 0.13.0

### Added
- **`edt_import_project` registers an existing project directory in the workspace.** It is the
  programmatic equivalent of "Import existing project". Previously, the base project from a
  worktree of the target release, used to validate an extension in modification-and-control mode,
  had to be added through the GUI. A separate project name allows two checkouts of one repository
  to coexist. Files on disk are not rewritten.
- **Every `EDT_BRIDGE_*` variable is documented**, in two tables on the install page – the ones
  the wrapper reads at its start and the ones the plugin reads inside EDT, each with its flag or
  launch property and its default. `EDT_BRIDGE_PORT_SCAN` and `EDT_BRIDGE_WINDOW_WAIT` were
  readable and named nowhere at all; the rest lived only in the wrapper's README, off the site.
- **A guard for the documentation** – `scripts/docsguard.py`, run by the wrapper's suite and so
  by CI. It fails on a tool that has no row on the tools page, a page mentioning a tool that no
  longer exists, a variable the code reads and no page documents, a README block left stale, and
  an image no file backs. Each finding is provoked in the tests, because a check that quietly
  stops finding anything looks exactly like a clean repository.

### Changed
- **The tool catalogue has a single source.** Previously it was maintained by hand in the README
  and on the site page. `docs/tools*.md` is now the source; `scripts/sync-docs.mjs` inserts it
  between markers in both README editions.
- **The diagrams match the site theme.** Their palette moved into CSS variables with a
  `prefers-color-scheme` branch, so the site shows a picture that matches the page around it.
  README files still use PNG with a fixed palette independent of the
  machine rendering it: `scripts/render-diagrams.py` (replacing `render-diagrams.sh`) forces the
  palette before the screenshot.
- **The architecture diagram is on the front page.** Previously, it was available only from the
  READMEs on GitHub.

- **The security page no longer duplicates its content.** The README list and the threat model
  that repeated it were replaced by one list. Port settings link to the environment variables.

### Fixed
- **`edt_clean_project` no longer calls a count final before validation has run.** It waited
  for the problem count to stop changing, but EDT's checks are not part of the build job
  families it joins: right after a clean the count sits at zero simply because nothing has
  been reported yet, and "0 problems, settled" is the worst possible answer there – that
  number is what clean was called for. The wait now also requires the workspace to be idle,
  and the result reports whether validation ran.
- **`edt_build_extension` creates the directory of the file it writes.** `ibcmd` does not,
  and its refusal reads like a build problem rather than a missing folder. The dry-run plan
  now names the directory it is going to create.
- **The delivery diagram on the tools page follows the site theme.** Previously the page displayed
  the PNG with its fixed README palette, so the light theme showed a dark diagram. The page now
  uses SVG, and `scripts/sync-docs.mjs` substitutes PNG for the README. The documentation guard
  checks the file selection.
- **The README's copy of the tool catalogue had drifted from the site page** – `edt_designer_agent`
  had grown its `sweep` action and idle timeout, and the wrapper's own `edt_open_gui` had never
  been listed there at all. Both were only on the site; the two are one text now.

## 2026-08-07 – 0.12.0

### Added
- **`edt_project_errors` reports the directory of each validated project.** The directory is
  included in the report's `locations` object and described in the tool reference. EDT validates
  the registered directory, so someone editing a parallel checkout could receive a report for the
  other copy with matching file names. The path now makes that difference visible.
- **`edt_symbol_info` returns the inferred types of a local variable.** Previously, a variable
  reference returned `types: []` even when the editor showed its types. The tool now installs the
  tree type system on the module on demand and performs one inference pass per request. On a
  method-access name, the response includes `invocationTypes` with the inferred call types next
  to the declared return type of the access. Previously, callers could obtain them only at commas
  and closing parentheses.

### Changed
- **Building from source picks a JDK matching the EDT bundles by itself.** Newer EDT ships
  Java 25 class files, and compiling against that pool needs a JDK able to read them: the
  build script now reads the class-file level from the pool and finds a suitable JDK on its
  own, the one installed alongside EDT included, instead of dying on a too-old JAVA_HOME.
  The jar keeps targeting Java 17, so a single build still loads in EDT versions that run
  on Java 17.

## 2026-07-31 – 0.11.2

### Fixed
- **`self-update` detects a release immediately after publication.** Previously, the wrapper
  fetched its file list from PyPI JSON metadata, which can lag behind publication by minutes.
  During that interval the command reported "already current", or "no wheel" for an explicit
  version. It now uses the PEP 691 SIMPLE index. Releases are ordered numerically (`0.9.0` before
  `0.11.1`), excluding pre-releases and yanked files. JSON remains the fallback for an index without
  PEP 691. The change affects the wrapper; the jar still comes from GitHub release assets.

## 2026-07-31 – 0.11.1

### Fixed
- **`self-update --from` accepts the repository root.** Previously, the command required the
  `python/` subdirectory containing the wrapper. Passing the root returned "no edt_bridge_mcp package".
  The command now checks all three supported layouts and reports the paths checked when
  the package is absent.

## 2026-07-30 – 0.11.0

### Added
- **`edt_open_gui` transfers the workspace from headless EDT to GUI EDT.** Previously, the bridge
  could stop EDT, but opening a window required manually ending 1cedtcli and starting EDT. The tool
  stops headless EDT, waits for its processes to exit, and starts GUI EDT on the same workspace.
  A live check showed that `/shutdown` alone did not end the session: the OSGi framework stopped
  and the port closed, but 1cedtcli continued running with a keepalive pipe on stdin. After EDT
  stops, the keepalive shell is closed, the CLI receives EOF, and the process exits. Waiting for
  the port is insufficient because the runtime may still hold the workspace lock. `force` ends
  processes that do not stop in time, beginning with the parent keepalive shell: terminating the
  process tree from the CLI cannot reach its parent. The wrapper serves
  the tool because a tool inside EDT cannot return a result after stopping EDT. The command-line
  equivalent is `edt-bridge-mcp gui`.
- The window is brought to the foreground; a repeat call raises it again. Previously, a detached
  process had no foreground rights, so the window could open behind others. The launch is no longer
  detached. The window is found by traversing the launcher's process tree and belongs to javaw using
  the JDK resolved by the installation, which need not be inside the EDT directory. A large
  workspace can take minutes to load. The window wait is bounded (`EDT_BRIDGE_WINDOW_WAIT`,
  90 seconds), and a missing window is reported.

### Fixed
- **The wrapper detects EDT processes on localized Windows.** `tasklist` returns output in the
  console OEM code page, but the wrapper decoded it as UTF-8. The decoding error left an empty
  process list, so the guard against starting headless EDT while GUI EDT was running did not work.
  The output is now decoded with the console code page.

## 2026-07-27 – 0.10.0

### Added
- Each configurator agent records the infobase, process, and cluster session ID in its
  `/AgentBaseDir`. A normal stop removes the directory; a crash leaves it behind. If the agent
  process has exited, the bridge uses the record to end its session and remove the directory.
  An orphaned session holds the configuration lock, causing the next call to fail with
  "the infobase could not be locked for configuration" until the session is terminated. Ownership
  is established from the record; the session host and user are insufficient because EDT also
  starts configurator agents that appear identical to the cluster. Cleanup runs before every agent
  start and on request with `edt_designer_agent action=sweep`. `action=list` reports leftovers.
  `stopRunning=true` also stops running agents from a previous bridge process; it is off by default.
- An agent for a server infobase stops after an idle period. While running, it occupies a client
  license and a Designer session. Configure the timeout with `edt.bridge.agent-idle-minutes`,
  `EDT_BRIDGE_AGENT_IDLE_MINUTES`, or the `agentIdleMinutes` preference. The default is 30 minutes;
  `off`, `0`, or an unrecognized value disables the stop. The agent lock is held during stopping,
  so an operation in progress is not interrupted. `edt_designer_agent action=list` reports each
  agent's idle time and the configured timeout.

### Fixed
- Stopping an agent closes its cluster session. Previously the process was killed immediately
  after a graceful stop was requested, before it could close its infobase connection. The session
  remained in the cluster, and the open log could prevent removal of the agent directory. The process
  is now given 20 seconds to stop before forced termination. If it must be terminated, the session is
  closed explicitly.

## 2026-07-24 – 0.9.0

### Added
- `edt_infobase_maintenance` manages a maintenance window for database configuration updates
  through `rac`. `begin` sets `scheduled-jobs-deny` and optionally `sessions-deny` with a
  permission code, waits until only allowed applications remain, and returns "clear to update".
  `end` clears the flags; `status` reports their state. BackgroundJob sessions are recreated every
  minute on a running infobase; after denial is set, they finish within a minute. In a clustered
  infobase test, the denial stopped their recreation,
  and the queue returned within seconds after it was cleared. The configurator agent's SSH client
  cannot manage these flags; the tool uses `rac` and requires an infobase administrator.
- The command reference and its generator are under tests (`python/tests/test_cli_docs.py`):
  every argument documented, the Russian run actually Russian, the two language versions
  differing, every command covered by a page section and answering `--help` within a timeout,
  and the committed pages equal to what the generator produces. The generator itself gained
  the missing timeout – a command that does not parse `--help` starts the server and hangs.
- `edt_add_route` warns about an own URL template on an adopted extension service. EDT accepts and
  serializes it, but the platform cannot load it in extension compatibility mode 8.5.1 or earlier.
  The response includes `serviceAdopted`, the extension's `compatibilityMode`, and a warning.
  Previously the failure appeared when loading the infobase.
- `edt-bridge-mcp shutdown` gracefully stops the EDT serving the bridge. The wrapper sends a
  token-protected request to `/shutdown`, which stops the OSGi framework in order. The workspace
  `.lock` is released for GUI startup and configurator agents close their cluster sessions. A
  forcibly terminated process can leave a session holding the configuration lock. GUI EDT
  requires `--force` to prevent accidental window closure. If the bridge is not running, the
  command completes without action.

### Changed
- A fully applied `edt_infobase_sessions terminate` returns terminated session IDs and
  `terminatedCount` instead of the full list. Previously, the list was read before termination,
  so it included ended sessions and could be large. `list`, dry-runs and partial failures still
  return the list.

- The `edt_delete_object` description explains delete-cascade construction. References are
  analyzed across all open projects, so the operation can take minutes in a large workspace and
  continue after the client's timeout. During a check, the first deletion in an extension project
  took five minutes; the cascade finished in the background and left the model clean.
- `edt_update_infobase` (transport=edt) reports the synchronization scope. EDT synchronizes every
  workspace project associated with the infobase and pulls in extension projects through the
  configuration project's dependencies. The response lists projects in `syncProjects` and the
  plan names them. A multi-project update includes a warning pointing to transport=agent for loading
  one project. Previously, updating the base configuration also loaded two unrelated extension
  projects without a warning.
- A file infobase's configurator agent stops immediately after its operation. Previously, the
  agent kept the infobase open, causing the next batch Designer or user to receive
  "the infobase is already opened in Designer". A server infobase retains its agent between calls as before.

- The configuration-lock error ("Ошибка блокировки информационной базы для
  конфигурирования") includes a hint to use `edt_infobase_sessions`. A terminated agent's
  Designer session can remain in the cluster and hold the lock; the original platform message
  does not identify this cause.

### Fixed
- The agent reconnects when a database restructure interrupts its infobase connection. The
  response "Соединение с информационной базой не установлено" occurs before the command runs.
  Agent-backed operations now reconnect and retry once; previously they required a manual retry
  (five times in one evening in a measurement). Other errors remain unchanged.

- `edt_infobase_sessions` no longer passes infobase credentials to `rac session list`. That command
  accepts only `--infobase` and `--licenses` and does not authenticate to the infobase. Previously,
  credentials caused "Ошибка разбора параметра: --infobase-user". The tool no longer declares or
  passes those parameters.
- Agent error messages omit repeated licensing details. Previously, an error could reach tens of
  kilobytes: the hardware inventory was repeated for each license file and lookup stage, then
  included again by the SSH client. Gateways omit inventory lines and repetitions with an
  "N lines omitted" note; other messages are retained. In a live measurement, the response shrank
  from ~25 KB to 2.4 KB, with "no license" on the first line.

- Platform response recognition supports Russian and English text from the platform's resource
  bundles: configuration-lock refusal, the agent's "not connected to the infobase" response used
  for automatic reconnection, "extension not found", and the ibcmd credential prompt. The ibcmd
  recognizer's guessed "authentication is required" was replaced with the platform's actual
  "Authentication in the infobase is required...".

## 2026-07-22 – 0.8.0

### Added
- The wrapper's CLI help is bilingual. An i18n catalogue (`ru`/`en`, picked by `EDT_BRIDGE_LANG`,
  otherwise the locale) covers flag and command descriptions, usage, the epilogue, the built-in
  argparse strings and the hand-written `self-update` help. What the tools answer to the agent
  stays English – that is the plugin's protocol surface, not text for a human.
- `edt_project_errors` reports a marker's `sourceType` and `extraInfo` – what tells the two
  validation families apart: documented checks come from the standards framework, a short code
  like `SU200` comes from EDT's own metadata validation.
- `edt_check_info` recognizes a short code and identifies it instead of returning "nothing found". There is
  no code-to-slug mapping to dig out, as 0.7.1 assumed – the families are simply different, and
  matching by title stays the way to a description.

### Fixed
- `run-headless.ps1` refused to start whenever any GUI EDT process existed, including one that was
  still exiting. It now checks the real collisions – the port, the workspace lock, the shared
  `dropins`. Two neighbours: `-Port` only changed which port was polled, so a non-default port
  started a second server on 8770; and a workspace with no projects was reported as not ready
  although the server was up.

## <span id="2026-07-21--060-070-071"></span>2026-07-21 – 0.7.1

### Added
- **The configurator agent is a third transport to an infobase.** Started with `/AgentMode`, it
  keeps a session open, accepts SSH commands and authenticates **as the infobase user**. Neither
  EDT synchronization nor `ibcmd` provides this login. This makes server infobases that
  authenticate users and their extensions accessible. One agent is reused per infobase;
  `edt_designer_agent` lists and stops agents.

- `edt_infobase_config_state` checks whether a database configuration update is pending. The
  platform starts the update without confirmation, so nothing is applied and pending changes are
  returned as a list.

- `edt_update_database_config` applies the database configuration. Loading a project does not
  apply it, so sessions continue running the previous code until application. For example, a new
  HTTP route returns 404. `sessionTermination=force` denies sessions, terminates them and applies
  the configuration in one call.

- `edt_infobase_sessions` lists and terminates cluster sessions through `rac`; neither the agent
  nor `ibcmd` provides this operation. A forcibly terminated Designer can leave a session holding
  the configuration lock, causing later operations to fail.

- `edt_delete_extension` removes an extension from an infobase. The operation requires `force`
  and `apply`.

- `edt_infobase_dump` exports an infobase to `.dt` through `ibcmd`, allowing a backup before
  configuration application.

- `edt_update_infobase` accepts `transport=agent` to load Designer XML into the infobase without
  an intermediate infobase or `.cf`. This route supports configurations with a million objects.

- `edt_extension_properties` accepts `infobase` and uses the agent to access extensions in a server
  infobase.

- `edt_add_route` – add a route to an `HTTPService`. It used to mean editing the `.mdo` by hand and
  generating the uuids of the `urlTemplates` block and its nested `methods`.
- The ibcmd-backed tools take the 1C infobase credentials next to the DBMS ones. Without them ibcmd
  prompts for a user name on stdin – for a non-interactive caller a hang, not an error, and it
  ignores EOF (134 MB of prompts in 60 seconds, measured). Output is now read incrementally and the
  process killed the moment a prompt appears.
- Agent-backed tools accept an infobase not registered in EDT: `srv\base` or a file infobase
  directory.
- Each ibcmd invocation gets its own working directory; without it they lock the same one and the
  next invocation anywhere fails.

### Changed
- `edt_project_errors` supports checking a single module. It used to take a
  project name and return everything – 13 850 problems and ~5 MB on a large configuration. New
  `fqn` / `modulePath`, `severity` and `countOnly`, plus `total`, `bySeverity`, `bySource` and a
  capped list.
- `edt_module_text` takes `includeMethods` (default true): asking for one method no longer drags the
  module's entire catalogue along – 147 methods on one production module, re-sent on every read.
- `edt_module_text`, `edt_add_method` and `edt_delete_method` resolve `HTTPService.X` and
  `WebService.X`: all three were affected by one gap in the module resolver's folder map.
- The README tool tables include a section for tools that access a running infobase, with the
  transport identified for each tool. Both diagrams were redrawn.
- A test suite for the wrapper plus a `ci` workflow (Linux and Windows, 3.10 and 3.12) that both
  release workflows call first, so a red suite stops a release. The suite includes three regressions found after release.
- JUnit coverage for the EDT-independent part of the plugin, moved to `...edtbridge.core` so a plain
  JDK compiles and tests it.

### Fixed
- `self-update` left a stale jar in `dropins` when the release jar was already there – and two copies
  of one bundle are what makes Equinox resolve an arbitrary one.
- Transparent corners were removed from the diagrams. `scripts/render-diagrams.sh` now fixes the
  relevant flags, which were not previously documented.

## <span id="2026-07-19--030-031-040-041-050"></span>2026-07-19 – 0.5.0

### Added
- Form tools: `edt_add_form` creates a managed form with the EDT generator used by the "New form"
  wizard. `edt_add_form_item` and its modify/remove counterparts use the form editor's service;
  EDT sets names, IDs, field types and automatically generated table columns. Similarly,
  `edt_add_form_attribute` and `edt_add_form_command` and their counterparts use EDT's service
  for IDs and write handler stubs to the form module. Removals list remaining references and
  require `force`.

- `edt_adopt_object` adopts a base configuration object into an extension through EDT's adopter.
  The owning object must be adopted before its method can be intercepted.

- `edt_search_modules` searches a project's BSL modules through Eclipse buffers, including unsaved
  changes in modules open in an editor.

- `edt_clean_project` – discard build results so validation runs again, the programmatic equivalent
  of EDT's "Clean". A stale marker can otherwise outlive the code that caused it.
- `edt_delete_project` – remove a project from the workspace through Eclipse, so its resource tree is
  updated. Manually deleting the folder leaves a project in the workspace that occupies the name.
- `edt_extension_properties` reads and sets extension properties **inside an infobase**: safe
  mode, protection from dangerous actions, active state and scope. A newly registered extension
  has safe mode and dangerous-action protection **on**. An extension that changes base
  configuration methods cannot run with either option enabled.

- `edt_build_extension` and `edt_update_infobase` report `changesMethods` and, when true, name the
  two flags that must be off.
- `edt-bridge-mcp` provides shell commands: `call <tool>`, `tools` and `status`. Previously,
  use outside an MCP client required a custom client for port 8770. Exit code 1 means "the call
  could not be made"; code 2 means "the tool ran and failed".

- `self-update --from <checkout>` installs the wrapper from a local checkout instead of PyPI.
- Platform and infobase tools: `edt_platform_installations`, `edt_register_platform`,
  `edt_create_infobase`, `edt_build_extension` (a `.cfe` through `ibcmd`).
- `edt_metadata_details` reports a `CommonModule`'s compilation flags and an `ExchangePlan`'s
  content – both previously sent callers to grep the `.mdo` on disk.
- `edt_create_external_object` accepts `scriptVariant`: EDT defaults a standalone project to English,
  which made generated members come out as `Object` rather than `Объект`.
- An EDT-Bridge preferences page (token, port, evaluate switch), so a GUI EDT launched from a plain
  shortcut can authenticate the write tools.

### Fixed
- `edt_create_extension` produced a project no infobase would load – it failed with *"the load must
  not change the ownership of the main configuration object"*. The root `Configuration` was built by
  the md factory, which yields a plain full configuration. It is now the **base configuration
  adopted**, the same step EDT's own wizard performs, so the engine writes everything an extension
  needs. Two consequences closed with it: adopted objects now carry the uuid link to the base object
  instead of binding by name, and the base configuration's default language comes along.
- `edt_dump_external_object` builds an `.epf`/`.erf` when EDT cannot. EDT selects the newest build
  in a version line; a line topped by thin-client builds returned `MatchingRuntimeNotFound`.
  An on-disk route is now available and described in the dry-run plan.

- Modules of external objects resolve by FQN – `ExternalDataProcessor` and `ExternalReport` were
  simply absent from the folder map.
- `self-update` updates the wrapper in a pipx environment created with uv and no pip. The wheel
  is unpacked over the package with the standard library, without an installer.

- The wrapper reported an outdated version through two releases: `__init__.py` carried a literal that
  `pyproject.toml` did not use. The package version now derives from that one attribute.
- The MCP server reports the plugin version from the bundle manifest instead of a hard-coded
  string, so the dashboard and handshake report the same version.
- The stdio wrapper pins its standard streams to UTF-8. On Windows they defaulted to the ANSI code
  page, so a "→" in a tool description aborted `tools/list` and the client registered no tools at all.
- `edt_infobases` expands infobase groups, so grouped and server infobases are no longer omitted.

### Changed
- Internal: the single model gateway was split into focused per-area gateways (project, metadata read
  and write, form, platform, debug, BSL, docs). Pure refactor.

## <span id="2026-07-18--010-011-020-021"></span>2026-07-18 – 0.2.1

### Added
- The full create / develop / build / deliver cycle exposed over MCP, with the write tools dry-run by
  default.
- The `edt-bridge-mcp` stdio wrapper (pipx) forwards requests to a running EDT, starts headless
  EDT when none is running, and installs the plugin jar in EDT's `dropins/`.

- `edt_platform_help` provides a searchable 1C:Enterprise Syntax Helper bundled with EDT in
  Russian and English.

- A multi-threaded MCP server, and a free-port fallback: if 8770 is busy the next free port is used
  and the wrapper finds it.

### Fixed
- Project-creation `apply` builds and attaches a detached Configuration or external data processor
  while respecting the headless EDT lifecycle.

### Changed
- House typography across the repository – en-dash instead of em-dash, three dots instead of the
  ellipsis character – including tool descriptions and the wrapper.

## 2026-07-11 – 0.0.1

### Added
- Initial release: read tools over MCP (projects, validation problems, metadata details and listing,
  references, query validation, forms), the built-in dashboard and the localhost MCP server.

[0.5.0]: https://github.com/keyfire/edt-bridge/compare/v0.4.1...v0.5.0
[0.3.0]: https://github.com/keyfire/edt-bridge/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/keyfire/edt-bridge/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/keyfire/edt-bridge/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/keyfire/edt-bridge/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/keyfire/edt-bridge/compare/v0.0.1...v0.1.0
[0.0.1]: https://github.com/keyfire/edt-bridge/releases/tag/v0.0.1
