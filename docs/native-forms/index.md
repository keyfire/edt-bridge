---
title: "Native form checks"
description: "Check EPF and ERF forms and saved configuration objects through the platform's TestClient, with JSON assertions and screenshots."
sidebar:
  label: "Preparation and run"
  order: 0
---

`edt-bridge-mcp test-form` opens a managed form in a native 1C:Enterprise test client,
performs UI actions, and records the observed result. A JSON scenario can check field
presentations, spreadsheet cells, and user messages. An optional second session checks
the state after reopening the same target.

The command runs independently of EDT. It creates a temporary manager infobase and
starts separate TestManager and TestClient processes. Without `--extension`, the desktop
client uses the selected file infobase, and UI commands can change its data. With
`--extension`, with `edt_test_form`, or with the optional
[web client](/native-forms/results#masked-web-client-screenshots), the check runs on a
temporary copy and leaves the source infobase unchanged.

## Prepare the environment

1. Use an isolated Linux environment with a full platform installation containing `1cv8`
   and `ibcmd`, a platform license, `Xvfb`, and `libX11`.
2. Prepare a disposable file infobase containing `1Cv8.1CD`, the required configuration,
   and the test data. For an extension check, either install the `.cfe` beforehand or pass
   `--extension NAME=PATH` (`extensions` in `edt_test_form`): before starting the desktop
   client or Apache publication, the command loads and applies each `.cfe` into a fresh
   isolated copy via `ibcmd` with safe mode and unsafe action protection disabled in the
   copy, without changing the source infobase.
3. Prepare a test user that can start the client without an interactive login dialog.
   `--user` selects a user name; the CLI does not accept a password or answer login dialogs.
4. Allow the intended external files to run in this test environment. The CLI does not
   disable the platform's unsafe action protection or confirm its security prompt, and it
   checks the protection setting before it starts the client (see below).

For `edt_test_form`, open the test infobase once in the 1C:Enterprise client after
creating or updating it. Wait for the application to open, close the client, and
point `EDT_BRIDGE_TEST_INFOBASE` to the infobase directory. Each call copies
`1Cv8.1CD` from this directory. If the source infobase has yet to be opened in the
client, every copy incurs the first-start delay.

For an unattended disposable runner, the environment owner can configure protection
before running the check. In the Linux platform installation used by `--platform-bin`,
the file is `<platform-bin>/conf/conf.cfg`. For example, restrict the setting to
infobases below `/srv/test-bases/`:

```ini
DisableUnsafeActionProtection=.*/srv/test-bases/.*
```

This is a POSIX Basic Regular Expression matched against an infobase connection string,
not an external file path. It disables protection for all users of matching infobases.
Keep this setting in the disposable test environment and retain the surrounding `.*`
when adapting the example to its base directory. A `conf.cfg` on the Windows host does
not configure the Linux platform inside a container. If a security prompt remains,
the check leaves it visible and captures it when the client screen is available.

Before the client starts, `test-form` reads `<platform-bin>/conf/conf.cfg`, the directory its
`ConfLocation` names and the installation root's `conf/conf.cfg` (`/opt/1cv8/conf/conf.cfg` for
`/opt/1cv8/x86_64/<version>`); a setting is taken from the first file that has it. The user's
own `~/.1cv8/1C/1cv8/conf/conf.cfg` does not count, because the check gives the client a home
directory of its own.

When an `.epf` or `.erf` is checked without `--user` and none of these files sets
`DisableUnsafeActionProtection`, the command stops with `client_environment` before any
platform process starts. The message names the setting, the file and a pattern for this
infobase. When patterns are set but none of them matches, the check runs and records a
`warning`. The patterns are matched by the platform's rules as the check understands
them: a POSIX basic expression against the whole connection string `File="<test infobase>";`.
A bare path without the surrounding `.*` does not match: the platform kept its security
warning for one (8.5.1.1529). With `--user`, the user's own *Unsafe action protection*
flag can disable the protection, so the check runs and records a note. `edt_test_form`
works on a copy of the test infobase in a temporary directory named
`edt-bridge-form-run-*` under `TMPDIR`; the pattern `.*/edt-bridge-form-run-.*` covers
every copy.

The result reports what the files say in `clientEnvironment`: the files read, the
connection string, the patterns and the one that matched, and the `SystemLanguage`
value. `SystemLanguage` sets the platform interface language. The captions of the
platform's standard forms, such as the buttons of the standard report form, are in that
language, so set it, for example `SystemLanguage=RU`, when a scenario presses such a
button by its caption.

The manager infobase, an empty infobase with the test driver loaded into it, is the same
for every check on one platform build. The first check of a build keeps its data file in
the cache, `~/.cache/edt-bridge/test-manager` (under `$XDG_CACHE_HOME` when it is set),
and later checks copy it instead of starting `ibcmd` and the designer for it; each check
still works on its own copy. `EDT_BRIDGE_TEST_CACHE` names another directory, for example
one filled while a runner image is built, or turns the cache off with `off`. Only a trusted
user may write to the cache directory: an entry is the manager infobase the next check runs, and
the wrapper creates the directory readable by its owner only. An entry is
checked against the sha256 in its manifest, and a damaged one is built again; a setup that
fails on a cached infobase is retried with a new one. The result says what happened in
`managerCache`: `status` is `hit`, `stored`, `rebuilt` (with `reason`), `storeFailed`
(with `error`; the check goes on), `miss` (the setup stopped before the new infobase was
stored; `reason` says why it was built) or `off`.

## Select a target

For a local disposable infobase, every run requires `--platform-bin`, `--test-infobase`, `--scope`, `--form` and
`--output-dir`; `--form-title` is optional. Choose exactly one target:

| Option | Target |
| --- | --- |
| `--epf FILE` | An existing external data processor and its main managed form, such as `ExternalDataProcessor.Check.Form.Main`. |
| `--erf FILE` | An existing external report with an assigned main form or a main data composition schema. |
| `--navigation-link LINK` | An internal `e1cib/` link to a configuration object, list, form, command or navigation point in the selected infobase. Requires `--scenario`. |
| `--web-url URL` | An already published external 1C web client stand (`http://` or `https://`, without embedded credentials). Requires `--allow-external-stand` and `--scenario`; `--platform-bin` and `--test-infobase` are not used. |

For an EPF or ERF with an assigned main form, use its full name, such as
`ExternalReport.PlannedShipments.Form.Main`. If an ERF has a main data composition
schema and no assigned form, select the platform-generated form with
`ExternalReport.PlannedShipments.Form`.

For a configuration object, use its actual form FQN, such as
`Document.CustomerOrder.Form.Main`, `Catalog.Items.Form.ItemForm`,
`DataProcessor.Loader.Form.Form`, `Report.Sales.Form`, `CommonForm.Settings`, or
`InformationRegister.Prices.Form.RecordForm`. Russian names such as
`ВнешнийОтчет.PlannedShipments.Форма` or `ОбщаяФорма.Настройки` are accepted.
`edt_test_form` validates the `form` FQN before copying the infobase or starting a client.

Without `--form-title` the check waits for the form by its full name and takes it when
one form of that name is open. `--form-title` is the window title shown by the client.
The window of an object form adds the object presentation to the form title, so a form
titled "Shipment check" opens in a window "Shipment check: ShipmentCheck" and the exact
title of the form does not match; pass a pattern such as `'Shipment check*'`. The platform reads `*` as
any run of characters and `?` as one character, so a title that carries a date or
a number can be given as a pattern, for example `'Customer order 7 dated *'`. The
date in a document title follows the regional settings of the session, and an exact
title taken in another locale does not match. The form is still selected by its
full name: windows that match the pattern but have another form name are ignored,
and two matching windows with the same form name give `ambiguous_form`. A title
that consists of wildcards only is refused. `--button` stays an exact caption.

On `form_not_found` the JSON lists the open forms in `observedForms` and their
titles in `observedTitles`. A found form is reported in `observedForm` and
`observedTitle`.

An ERF is opened by a fixed temporary EPF in the same test client using
`ExternalReports.Connect` and `OpenForm`, with `SafeMode=True`. The test user must be allowed to run
that launcher. This programmatic route checks report execution and data access;
permission to use the interactive File/Open command requires a separate check.

Supported internal `e1cib/` navigation link forms (Russian and English metadata kind names are accepted):

```text
e1cib/data/Document.CustomerOrder?ref=0123456789abcdef0123456789abcdef
e1cib/data/InformationRegister.Prices?Period=20260101000000&Item=0123456789abcdef0123456789abcdef
e1cib/list/Catalog.Items
e1cib/app/DataProcessor.Loader
e1cib/app/CommonForm.Settings
e1cib/command/CommonCommand.FindObjects
e1cib/navigationpoint/Sales
```

- `e1cib/data/` opens a reference object (catalog, document, chart of characteristic types, chart of accounts, chart of calculation types, exchange plan, business process, task) by `?ref=<uuid>` (all-zero ref opens a new object; hyphenated UUIDs are normalized automatically) or a register record (information, accumulation, accounting, calculation register) by `key=value` query pairs.
- `e1cib/list/` opens a list of a catalog, document, document journal, chart, exchange plan, business process, task or register (optional `?stngs=...`).
- `e1cib/app/` opens a `DataProcessor`, `Report` (optional `?vrn=...&stngs=...`), `CommonForm` or `Constant`.
- `e1cib/command/` invokes a `CommonCommand`, an object command (`<Kind>.<Name>.Command.<Name>`), or a standard navigation command (`Create`, `CreateFolder`, `OpenList`, `Open`, or `StandardCommand.<Name>`).
- `e1cib/navigationpoint/` navigates to a section or `startpage`/`desktop`.

For `e1cib/data/`, `e1cib/list/`, `e1cib/app/` and standard object commands, the object kind and metadata name must match `--form`. External URLs, `e1ccs/` links, temporary storage links and arbitrary extra parameters are rejected.

`--extension NAME=PATH` (repeatable; `extensions: [{name, path}]` in `edt_test_form`) loads
and applies built `.cfe` extensions into the isolated copy of the infobase in the order
given before the desktop or web client starts. `NAME` must match the extension name in its
project; otherwise the check stops with `extension_name_mismatch`. To check a borrowed or
added form of an extension via `edt_test_form`, pass `webClient=true`, `extensions`,
`navigationLink` (for example `e1cib/data/Catalog.Items?ref=00000000000000000000000000000000`,
`e1cib/list/Catalog.Items`, `e1cib/app/DataProcessor.MyTool`, or `e1cib/app/CommonForm.Settings`),
`form` (FQN), and `steps` or `scenarios`. Extensions can also be combined with `--epf`
or `--erf` (`path` in `edt_test_form`).

`--scope` records the caller's declared coverage: `empty`, `fixture`, or `application`.
It does not inspect the database to verify that classification. `--interface` selects the
client interface mode (`taxi` or `v85`; `/iTaxi` or `/i85` for the desktop client, `iTaxi`
or `i85` in the web client URL); omitting it keeps the configuration default. `--screen`
selects a standard desktop resolution preset (`desktop` / `fhd` `1920x1080`, `laptop` / `hd`
`1366x768`, `wxga` `1280x800`, `sxga` `1280x1024`, `wxga+` `1440x900`, `hd+` `1600x900`,
`wuxga` `1920x1200`, `qhd` / `2k` `2560x1440`, `uhd` / `4k` `3840x2160`) or any `WxH` string,
while `--width` (`240..7680`) and `--height` (`240..4320`) set arbitrary pixel dimensions for
the web client viewport or Xvfb display (default `1280x900`, overriding `--screen` on the given
axis; pass custom `width` and `height` for mobile phones and tablets). `--output-dir` must be
a new directory outside the infobase; missing parent directories are created. `--timeout`
is 1–900 seconds, with a default of 120; it covers setup and all scenario phases. Process
cleanup has a separate short deadline. See the [CLI reference](/cli#edt-bridge-mcp-test-form) for all options.

## Existing single-button checks

The EPF profile remains available with `--epf`, `--button`, and `--expect-message`.
The expected message must gain an occurrence after the click. Without
`--expect-message`, the result is `command_observed`, `ok=false`, and exit code 2.
For exact message counts, absence checks, or data assertions, use `--scenario`.
`--button` and `--scenario` are mutually exclusive; `--expect-message` cannot be
combined with a scenario.

## Scenario, examples and results

The rest of the guide is on separate pages:

- <a id="scenario-format"></a>[Scenario format](/native-forms/scenario) – the steps of a JSON scenario and their limits.
- <a id="check-an-external-report"></a><a id="check-an-installed-extension-and-saved-values"></a>[Scenario examples](/native-forms/examples) – an external report, an installed extension and saved values.
- <a id="results"></a>[Results](/native-forms/results) – the result statuses, the event log and the diagnostics of a failed run.
