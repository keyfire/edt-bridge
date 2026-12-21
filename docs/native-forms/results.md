---
title: "Results"
description: "What test-form returns: result statuses, screenshots, event log errors and setup diagnostics."
sidebar:
  label: "Results"
  order: 3
---

If the test manager cannot connect during startup, `test-form` retries within the
remaining `--timeout` while the same client owns the port. Retries stop when the
manager connects or the platform reports an access or license error.
`connectAttempts` records the number of attempts for the phase.

`edt_test_form` answers shorter than the command. A run that reached its verdict, passed or not,
returns `ok`, `status`, `assertions`, `reads`, the messages, `notifications` (transient user notifications captured in the web client), the window over the form, `observedFields`,
`display` (`width`, `height`, and `screen` when a preset or `WxH` profile was passed),
`loadedExtensions` (when extensions were loaded),
the logged errors of `eventLog` (plus top-level `eventLogErrors` on failure) and, for a failed scenario, its `interaction`. The stages, the client
environment, the platform logs and the echo of the scenario come with `details=true`, or by
themselves when the run did not reach a verdict: setup, license, timeout and the like. `omitted`
says what was left out. `test-form` and its `result.json` keep the whole report.

The command prints JSON and writes `result.json` when it has created the output
directory. A scenario result contains `phases`, observations under each phase's
`interaction`, and `assertions` with `expected`, `actual`, and `ok`. Message assertions
also include `baselineCount`, the copies of the text on the panel before the click,
and `panel`. Screenshots are saved as `steps/screenshot.png` and,
when that phase runs, `reopen/screenshot.png`. A single-button run uses
`screenshot.png` in the output directory. The JSON records screenshot paths.

A run of [named scenarios](/native-forms/scenario#named-scenarios) has one phase, `scenarios`.
For `.epf`/`.erf` it saves one screenshot, `scenarios/screenshot.png`, taken after the last
scenario; in web-client `navigationLink` mode each scenario captures its own `webForm` and
`scenarios/scenario-N/screenshot.png` (unless disabled with `screenshot: false`). `scenarios` in
the result holds the result of each scenario in the order of the file: `name`, `ok`, `status`,
`assertions`, `reads`, `messages` (when messages were shown), and optional `webForm`/screenshot.
A scenario that stopped on a step also carries `stage`, `step`, `error` and the observations of
the steps before it. `summary` gives the number of passed scenarios and the names of the failed
ones. `ok` is true when every scenario passed, and `status` is that of the first scenario that did
not.

With `EDT_BRIDGE_PII` enabled, the wrapper filters personal data from the answer, `result.json`
and the CI reports. `piiFilter` shows the mode and the number of replacements. The verdict uses
the original values. The desktop client's screenshot is withheld and the report sets
`screenshotWithheld` in place of its path. See [Personal data](/personal-data).

<a id="masked-web-client-screenshots"></a>

## Web client

`--web-client` of `test-form` and `webClient=true` of `edt_test_form` open the form in the web
client of a temporary publication. Pass `--interface` (`interface` in `edt_test_form`) with
`taxi` or `v85` to request Taxi or Version 8.5; the report records it in `interfaceRequested`.
The result describes the form as text in `webForm` and keeps
a screenshot. `EDT_BRIDGE_PII` is optional: with it set to `redact` or `pseudonym`, the values in
`webForm` pass the filter and the screenshot is masked.

- For an external `.epf` or `.erf`, supply the file path, the form name and a button, a
  single scenario or a batch of named `scenarios`.
- For a configuration object, list, form, command or navigation point, pass `--navigation-link`
  and `--scenario` to `test-form`, with `--form` (FQN). In `edt_test_form`, pass `navigationLink`
  (top-level and/or inside each scenario), `form` (FQN) and `steps` or `scenarios`.

1. In the isolated Linux runner, provide Apache 2.4 with the event MPM and the platform's
   `wsap24.so` module. `EDT_BRIDGE_TEST_WEB_HTTPD` selects Apache and defaults to
   `/usr/local/apache2/bin/httpd`. When the runner uses root, Apache needs a `www-data` worker account.
2. Install `edt-bridge-mcp[web]` and run `python -m playwright install chromium` in that environment.
   Add `--with-deps` on a minimal Linux image to install Chromium's system libraries.
   Keep TCP ports 1538–1539 free and private to the runner. The bridge binds HTTP to loopback;
   the platform's test listener binds to the runner's network interfaces.
3. Run the check. The wrapper publishes a private copy of `1Cv8.1CD` in a temporary Apache
   process. It closes Chromium and Apache and removes the copy when the check finishes.

### External published web stand

To run a scenario against an already published web client without copying a local file infobase
or starting Apache, pass `--web-url` with `--allow-external-stand` (`webUrl` with
`allowExternalStand=true` in `edt_test_form`), optional `--navigation-link`, and `--scenario`
(`steps` or `scenarios`). Without the explicit opt-in flag, the check refuses the request before
opening a browser.

- Pass `--user` (`user`) and `--password-env VAR` (`passwordEnv`) when the stand requires
  authentication. Do not embed credentials in the URL; the secret value is read from the
  environment and never written to logs or JSON reports.
- Playwright executes the scenario steps directly against the web client DOM, restricts browser
  requests to the stand origin, and returns the standard `edt_test_form` report with `webForm`,
  `screenshot`, `highlights`, `cropToForm` and `EDT_BRIDGE_PII` masking.
- Because no local `1Cv8.1CD` copy or `1cv8` binary is required, this mode runs on any OS with
  Playwright and Chromium installed. It cannot be combined with `--epf`, `--erf` or `--extension`.

The web client opens external files through its file upload dialog and leaves any security
prompt for the file unanswered. To prepare the runner for unattended checks of trusted
files, use a test user with the appropriate platform setting or scope
`DisableUnsafeActionProtection` to the temporary copies with `.*/edt-bridge-web-.*`.

A configuration can open a window over the main window when the session starts. The Standard
Subsystems Library does so for a file infobase that lies at another path than before and lacks
its `DoNotCopy.txt`, which is the case for every temporary copy. Before File – Open the bridge
answers that window with "This is a copy of the infobase" (Russian caption: "Это копия
информационной базы"), so the scheduled work with external resources of the copy stays
blocked; `answeredWindows` lists the titles of the windows it answered. A window without a
known answer that stays for 15 seconds stops the run with `web_start_window`, and
`blockingWindows` gives the titles of the windows over the main window.

### Form as text

`webForm` describes the form for a model without vision. It is read from the page after the
last step of the scenario or after the click of a button check, right before the screenshot.
The tool matches the form by the window title reported by the test manager. If the title
is missing or ambiguous, it reads the front window. Each item takes one line.

| Field | Content |
| --- | --- |
| `title`, `size` | The window title and the size of the form area in pixels. |
| `targetMatched` | `false` when the target form did not open or its title was not found in the DOM, so `webForm` describes the front client window instead. |
| `legend` | The fields of an item line: `name \| kind \| title \| value \| x,y wxh \| flags`. |
| `items` | The visible items in the order of the form, up to 300. |
| `tables` | Each form table has `name`, `columns`, up to 30 DOM `rows` and 30 columns, and `currentRow` (numbered from 1) when the selected row is included. `more` marks additional content. With the filter enabled, `withheld` marks a table with cells hidden because their column could not be identified. |
| `spreadsheets` | The test manager reads up to four visible spreadsheet fields after a completed sequence of actions. Each entry has `name`, `title` and `rows` with up to 30 rows and 15 columns. `more` marks additional cells. The browser reads up to 30 clipped cells per field from same-origin frames. Each `clipped` line has the format `R<row>C<column> \| text \| text width/cell width px`. Row and column numbers start at 1. Vertical clipping also includes the text and cell heights. `clippedMore` marks additional clipped cells that could not fit the count or text limit. |
| `spreadsheetsTruncated`, `spreadsheetsError` | The spreadsheet field limit was reached, or the test manager could not read spreadsheets or column names. |
| `messages` | Up to 30 lines from the message panel. The test manager supplies them when the browser DOM has no visible messages for the matched form. |
| `overForm` | The windows over the form, such as a warning or an error window: the title, or the text of a window without one. |
| `otherWindows` | The titles of the other windows under the form. |
| `hidden` | Up to 100 names of hidden items that the client keeps in the DOM. |
| `truncated` | `true` when the client omits items, text or messages due to a limit. Items, table headers and rows share a 48,000-character limit. |

`name` is the item name from the id of its web client element, `title` its caption, and
`value` the text the client shows: the content of an input, a decoration or a button, the state
of a check box. `x,y` counts pixels from the top left corner of the form area, `wxh` is the size.
Titles and values are limited to 200 characters after filtering.

| Kind | Item |
| --- | --- |
| `input` | An input field. |
| `check`, `switch` | A check box or a switch, with the value `on` or `off`. |
| `choice` | A tumbler or radio buttons: the selected option, and all options in the `options=` flag. |
| `button`, `link` | A button, a hyperlink or a decoration that acts as one. |
| `text`, `picture` | A label or a picture decoration. |
| `table` | A form table; its rows are in `tables`. |
| `spreadsheet` | A spreadsheet document field. Its cells are in `spreadsheets`. |
| `pages`, `page` | A group of pages and each of its pages. |
| `group` | A group with a visible caption. |

| Flag | Meaning |
| --- | --- |
| `clipped` | The caption or the value does not fit the item. |
| `cut` | Part of the item lies outside the window or a scrolled panel. |
| `offscreen` | The whole item lies outside the visible area: past the window edge or below a scrolled panel. |
| `current` | The open page. |
| `readonly`, `disabled` | The item accepts no input or click. |
| `default` | The default button. |
| `focus` | The input has the focus. |
| `hint` | The field is empty, and `title` holds its input hint. |

An item line looks like `Customer | input | Customer: | Sample LLC | 93,73 399x25 | focus`.
If Chromium cannot read the form, `webFormError` gives the reason. If MCP has no screenshot to
return either, a successful check returns `form_text_failed`.

### Screenshot

With `EDT_BRIDGE_PII` set, the web client blurs visible DOM content matched by the field and
value rules (using soft CSS blur on matched fields and text nodes, and on table bodies, embedded
images, canvas, and frames) while keeping SVG icons and Version 8.5 radio and checkbox controls
visible. A saved screenshot sets `screenshotMasked: true` and appears in `result.json` and the
Allure attachments. With the filter off, the web client saves an unmasked screenshot and sets
`screenshotMasked` to `false`. In both modes, the MCP tool returns the final web client screenshot
as image content unless `screenshot=false` is passed; when `EDT_BRIDGE_PII` is enabled, MCP still
withholds any screenshot that is not marked `screenshotMasked: true`. If capture fails, the report
sets `screenshotWithheld` and gives the reason in `screenshotError`. Pass `cropToForm=true` in
`edt_test_form` (or `--crop-to-form` in `test-form`) to crop the screenshot to the active form
area without the client panels (and without empty Xvfb margins in the desktop client); the default
keeps the full capture. In the web client, cropping preserves `EDT_BRIDGE_PII` masking and
recalculates `highlights` frames and their reported bounds relative to the cropped image; the
report adds `screenshotCropped` and `screenshotCrop`. In `edt_test_form` with `webClient=true`, pass `highlights` (item names or objects `{item?, items?, separateFrames?,
text?, row?, color?, label?, number?, labelPosition?, arrow?, calloutOffset?, padding?}`) to draw non-shifting rectangular
frames, optional numbered callout badges and vector SVG connector arrows with overlap avoidance (`auto` by default, or an explicit
corner/side) over matched targets and return `highlights` (`matched` bounds, `frames` for `separateFrames`, and `number` values, plus
`missing`). Pass `autoNumber=true` to assign sequential `1..N` numbers, `calloutStyle="guide"` for rounded white guide cards with circular number badges, `calloutArrow` (`auto`, `curved`, `orthogonal`, `straight`, `none`), `calloutPalette="distinct"` for multicolor steps, and `cropToItems` (`true`, an item list, or `{items?, padding?}`) to crop around specific elements with surrounding context. In the
web client, `items` groups multiple targets into one frame (or separate frames with `separateFrames=true`), `text` matches a visible tab, button,
section switch or choice option by caption, and `row` matches a table row by 0-based visible index
or visible row text (with optional table `item`). Pass `collapseEmpty=true` (or a threshold object,
or `--collapse-empty` in `test-form`) to collapse tall empty vertical areas into a double wavy break
line and remap highlight coordinates before drawing; the report adds `collapsedBands`.

| Result | Meaning |
| --- | --- |
| `scenario_completed`, `ok=true` | All assertions in all requested phases passed and the required screenshots were captured. |
| `assertion_failed` | An observed value or message count differs from the expectation. |
| `message_baseline_not_empty` | The message panel did not change and already held the expected text, so whether the click wrote it again is not established. |
| `scenario_error`, `command_error` | An action, element lookup, or platform operation failed. |
| `reopen_failed`, `not_run`, `interrupted` | Named scenarios only. The form could not be opened again before this scenario; the scenario was not reached; the session stopped while it ran. |
| `unexpected_dialog` | A click raised a warning or a question window over the form that the step did not expect. `dialog` holds its `kind` (`warning`, `question`), `text` and visible `buttons`; the scenario stops there and a question is left unanswered unless the `click` declares `expect_question`. |
| `dependency_missing`, `license_unavailable`, `access_denied`, `setup_failed` | The environment or permissions do not allow the check to run. |
| `extension_load_failed` | `ibcmd` could not load or apply a `.cfe` extension into the infobase copy; `error` quotes the `ibcmd` output. |
| `extension_name_mismatch` | The `.cfe` file holds an extension with a different name than passed in `--extension` / `extensions`. |
| `web_publication_failed` | Apache or Chromium could not start the temporary publication or open its test channel. When the upload dialog did not open, `blockingWindows` gives the titles of the windows over the main window. |
| `web_start_window` | A window over the main window of the web client, without a known answer, blocks File – Open; `blockingWindows` gives the titles. |
| `client_environment` | No `conf.cfg` the client reads sets `DisableUnsafeActionProtection`, so the client would stop at the security warning; see `clientEnvironment` and [Prepare the environment](/native-forms#prepare-the-environment). |
| `timeout` | The overall time limit expired. The recorded progress and available screenshot show where execution stopped. |
| `screenshot_failed` | Observations passed but the required screenshot was not obtained. |
| `pii_filter_failed` | The [personal data](/personal-data) filter failed with an error. The answer is withheld and the output directory is emptied; `notRemoved` lists a file that could not be deleted. |

`eventLog.errors` lists the errors the platform wrote to the event log of the test
infobase while the check ran. A server call that fails shows the client only an error
window, while the log keeps the description: each entry has `message`, `module` and
`line` of the place the error was raised, optional `cause` and `queryLine` /
`queryColumn` when the log contains a nested `"по причине:"` / `"Caused by:"` chain or
a `{(line, col)}` query/DCS error position, `stack` with the calling lines, `event`
(`_$PerformError$_` for a runtime error) and `time`. On a failed run, `edt_test_form`
also places up to five concise summaries in top-level `eventLogErrors` and enriches
`error` with the root cause. An error the code catches in
`Try` is not logged and is not listed. The log is read in the platform's text format
(`1Cv8Log/*.lgf`, `*.lgp`); for an infobase that keeps it in SQLite (`1Cv8.lgd`),
`eventLog.read` is `false` with an explanation.

When the manager infobase cannot be prepared, `setup_failed` names the stage and quotes what
the platform wrote: the designer's log (`designerLog`), the output of the designer process
(`designerProcessLog`) and the log of `ibcmd` (`setupLog`). The manager infobase is disposable,
so a failed setup is tried once more in a clean directory before the check gives up;
`setupRetries` records the stage, the error and the `seconds` of the failed attempt. A refused
license or access is not retried. When the virtual display of the manager stopped, its log is in
`managerDisplayLog` and the retry starts a new display. A client that exits before it opens its
listener (`startup_failed`) has the cause in `error`: the fatal error of its display or the first
line it wrote.

`timings` says where the time of the run went. `totalSeconds` is the whole run and `stages` its
parts in seconds, which add up to it: `preparation` (the input and the client environment),
`extensions` (when `.cfe` extensions are loaded via `ibcmd`),
`managerDisplay`, `managerInfobase` (creating the manager infobase and loading the test driver into
it, the same for every run of a platform build), `targetMetadata` and `reportLauncher` (what the
target needs), `phases`, `cleanup` (stopping the processes and removing the temporary directory)
and `eventLog`. `edt_test_form` adds `infobaseCopy`, the copy of the test infobase. Each entry of
`timings.phases` has the phase `name`, its `seconds` and their parts: `clientStart`, `manager` (from
the start of the test manager to its result, earlier connection attempts included), `formText`
(reading the web form as text), `screenshot` and `cleanup`. `driver` holds what the test manager
measured itself: `connect`, `formLookup`, the
`command` of a button check or `steps` with the `seconds` of each scenario step, and `total`;
`managerStartup` is the rest of `manager`, the start of the manager's platform. When the
first connection to the client failed, the manager is started again, and `connectRetries` holds
the seconds the failed attempts took; `failedConnects` gives their `count`, `seconds` and
`lastError`. A client that opens an infobase for the first time after a change of its
configuration or extensions can take a minute to accept a test connection. A step that was
still running when the check stopped has no time of its own. With a `managerCache` hit,
`managerInfobase` is only the copy of the cached manager infobase.

When a step's `field` matches no field or several, the result carries `observedFields`:
the fields and form tables the test client sees on the form, each with `name`, `title`,
`kind`, `visible` and `enabled`, the visible ones first, up to 200, and `total`. Fields
that the form creates as it opens, such as the quick settings of a standard report form,
are named nowhere else. A name that matches several fields adds `matchedFields`: those fields.
A button caption that matches several buttons answers `ambiguous_button` in a button check and
`scenario_error` in a scenario, with `matchedButtons`; one that matches none adds
`observedButtons`, the buttons of the form with `name`, `title`, `visible` and `enabled`.

The metadata of the selected EPF or ERF (its main form, name and main data composition
schema) is read by `ibcmd config export --file`, which takes about a second where the designer
takes about ten. When `ibcmd` cannot read the file, the designer reads it as before;
`targetMetadata.source` says which one did, with `ibcmdError` when it was the designer.

## Reports for CI

When a shared session fails and no named scenario contains that failure, JUnit and Allure
record it under `scenario session`. Scenarios that did not run remain skipped.

Next to `result.json` the command writes `junit.xml`, a JUnit XML report that GitLab shows in a
merge request (`artifacts:reports:junit`), and `allure-results/`, the results Allure builds its
report from. Each phase is a test: `steps` and `reopen` of a scenario, every named scenario under its
name, or `click <button>` of a button check; a check that stopped before its first phase is one test named `setup`. A phase whose
solution did not behave (`assertion_failed`, `scenario_error`, `unexpected_dialog` and the like) is
a JUnit `failure` and an Allure `failed` test; a phase the check could not finish (`setup_failed`,
`timeout`, `license_unavailable` and the like) is an `error` and `broken`; a phase that was not
reached is `skipped`. The time of a test is the time of its phase from `timings`, and the first test
also carries the setup. In Allure the steps of a test are the setup stages, the client start, the
start of the test manager, the connection, the form lookup, every scenario step with its expected
and actual values, and the screenshot, which is attached. `reports` in the result names both paths.

```yaml
form-check:
  script:
    - edt-bridge-mcp test-form --platform-bin /opt/1cv8/x86_64/8.5.1.1529 --test-infobase /srv/test-bases/orders
      --scope fixture --epf build/Orders.epf --form ExternalDataProcessor.Orders.Form.Form
      --scenario checks/orders.json --output-dir out/orders
  artifacts:
    when: always
    paths: [out/]
    reports:
      junit: out/*/junit.xml
```

`allure generate out/*/allure-results` builds one Allure report of every check.

Other diagnostic statuses, including form-selection and driver errors, are retained
in the JSON. Exit code 0 means success, 1 means failure during input validation, and 2
means a later failure or an unconfirmed result. Read `status`, `stage`, and the phase
details to distinguish an application failure from an environment failure. A click
without a successful assertion is not a passed scenario.
