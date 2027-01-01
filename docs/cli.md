---
title: "Commands"
description: "Reference of the edt-bridge-mcp wrapper commands: call a tool from a shell, list tools, report the bridge, self-update."
sidebar:
  label: Commands
  order: 3
---

<!-- Собрано из вывода `edt-bridge-mcp --help` скриптом scripts/gen-cli-docs.py. Не редактировать вручную. -->

The `edt-bridge-mcp` wrapper runs as a stdio MCP server for a client. From the command line, you can check bridge status, list tools, and call a tool without starting an agent.

With no command, the wrapper runs as an MCP server. Bridge commands use the same EDT instance. `check`, `run-update`, `test-form` and `unit-tests` run separate platform processes without starting EDT.

For tool calls, exit code **1** means the bridge did not start or the arguments were invalid. Exit code **2** means the tool ran and returned an error.

## No command: running as an MCP server

stdio MCP front-end for the edt-bridge 1C:EDT plugin: proxies to a running EDT, or auto-starts a headless one.

```bash
usage: edt-bridge-mcp [options]           (no command: run as an MCP server)
       edt-bridge-mcp <command> [options]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

**Commands**

| Command | Description |
|---|---|
| `call <tool>` | call one bridge tool and print what it returned |
| `tools` | list the tools the running bridge serves |
| `start` | start headless EDT and wait until the bridge is ready |
| `status` | report the running bridge (never starts one) |
| `doctor` | check what keeps the bridge from working, without a bridge |
| `wait-ready` | wait until the project models are loaded |
| `shutdown` | shut down the EDT behind the bridge |
| `gui` | stop the headless EDT and open the GUI one |
| `plugins` | list the wrapper's plugins and their tools |
| `workspace` | pack, restore and compare an EDT workspace |
| `validate` | validate projects via non-interactive 1cedtcli |
| `export` | export a project to configuration XML files via non-interactive 1cedtcli |
| `change-platform-version convert a project to another platform version via 1cedtcli (EDT 2027.1+)` |  |
| `clean-refs` | clean stale references in a project via 1cedtcli (EDT 2027.1+) |
| `fix-form-ids` | fix duplicate and missing form element IDs via 1cedtcli (EDT 2027.1+) |
| `check` | check a configuration or extension via ibcmd without starting EDT |
| `run-update` | run infobase update handlers via 1cv8 ENTERPRISE |
| `test-form` | check a form and scenario results in a test infobase |
| `unit-tests` | run the YAXUnit tests of extensions in a copy of a test infobase |
| `semantic` | offline semantic index and search over BSL methods and Gherkin tests |
| `self-update` | refresh the plugin jar and this wrapper |

Run 'edt-bridge-mcp &lt;command&gt; `--help`' for a command's own options. Connection options apply to the MCP server mode and the bridge commands.

## `edt-bridge-mcp call`

Call one bridge tool and print its result.

```bash
usage: edt-bridge-mcp call [-h] [--json JSON | --json-file PATH | --stdin]
                           [--project-path PATH] [--ephemeral] [--raw] [--workspace
                           WORKSPACE] [--edt-dir EDT_DIR] [--port PORT] [--start-timeout
                           START_TIMEOUT] [--no-autostart] [--allow-empty-workspace]
                           [--heap HEAP] [--vmargs OPTIONS] [--version] tool
```

**Arguments**

| Option | Description |
|---|---|
| `tool` | tool name, e.g. edt_projects (see: edt-bridge-mcp tools) |

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--json JSON` | tool arguments as a JSON object |
| `--json-file, --args-file PATH` | read the JSON object from a UTF-8 file - the reliable route for arguments with non-ASCII text on Windows |
| `--stdin` | read the JSON object from standard input |
| `--project-path PATH` | project directory path for a one-off call without `--workspace`: attaches to a running bridge that already knows this project, or launches a temporary workspace when autostart or `--ephemeral` is enabled |
| `--ephemeral` | explicitly start an isolated temporary workspace and bridge for `--project-path`, run the call, then gracefully shut down the bridge and remove the temporary directory |
| `--raw` | print the raw JSON result instead of the text the tool returned |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

Tool arguments come from `--json`, a file (`--json-file` / `--args-file`) or standard input (`--stdin`). On Windows, pass non-ASCII arguments in a file because the console code page can corrupt them on the command line.

## `edt-bridge-mcp tools`

List the tools the running bridge serves.

```bash
usage: edt-bridge-mcp tools [-h] [--raw] [--workspace WORKSPACE] [--edt-dir EDT_DIR]
                            [--port PORT] [--start-timeout START_TIMEOUT]
                            [--no-autostart] [--allow-empty-workspace] [--heap HEAP]
                            [--vmargs OPTIONS] [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--raw` | print the raw JSON result instead of the text the tool returned |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp start`

Start a headless EDT (or connect to a running bridge for the workspace) and print its /status payload. Ignores EDT_BRIDGE_AUTOSTART=0 unless the `--no-autostart` flag is passed. With `--allow-empty-workspace`, readiness requires only a live /status response even when no project is open.

```bash
usage: edt-bridge-mcp start [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR] [--port
                            PORT] [--start-timeout START_TIMEOUT] [--no-autostart]
                            [--allow-empty-workspace] [--heap HEAP] [--vmargs OPTIONS]
                            [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp status`

Report the running bridge and the version of the JAR in dropins. Version mismatches between the wrapper and the plugin are reported on stderr. With `--all`, check each bridge found.

```bash
usage: edt-bridge-mcp status [-h] [--all] [--ports PORTS] [--workspace WORKSPACE]
                             [--edt-dir EDT_DIR] [--port PORT] [--start-timeout
                             START_TIMEOUT] [--no-autostart] [--allow-empty-workspace]
                             [--heap HEAP] [--vmargs OPTIONS] [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--all` | inspect every port in the scan range without filtering workspaces or starting EDT |
| `--ports PORTS` | ports for `--all`, comma-separated or ranges: 8770,8772-8774 (up to 128 ports) |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

`edt-bridge-mcp status --all` checks the bridge discovery port range without starting EDT. Use `--ports 8770,8771` to select ports explicitly. Each detected bridge reports its workspace, port, bridge bundle version, EDT product version and project readiness. Unreachable ports and other HTTP services are distinguished from a running bridge.

## `edt-bridge-mcp doctor`

Check what keeps the bridge from working: the jar in dropins and its permissions, the bridge versions the EDT configurations register, whether EDT runs as administrator, and plugin load errors in the workspace log. Needs no bridge and no EDT: the command starts and changes nothing. Problems and their fixes go to stderr, with exit code 1. What EDT puts right by itself on its next start, such as the entry of the replaced jar right after self-update, goes there as a note and leaves the exit code alone.

```bash
usage: edt-bridge-mcp doctor [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR] [--port
                             PORT] [--start-timeout START_TIMEOUT] [--no-autostart]
                             [--allow-empty-workspace] [--heap HEAP] [--vmargs OPTIONS]
                             [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp wait-ready`

Wait until the EDT models of the projects are loaded (modelReady), starting a headless EDT if needed. Exit code 0 the projects are ready, 1 EDT is not running or has exited, 2 the time ran out while EDT is still loading.

```bash
usage: edt-bridge-mcp wait-ready [-h] [--project NAME] [--timeout TIMEOUT] [--interval
                                 INTERVAL] [--workspace WORKSPACE] [--edt-dir EDT_DIR]
                                 [--port PORT] [--start-timeout START_TIMEOUT]
                                 [--no-autostart] [--allow-empty-workspace] [--heap
                                 HEAP] [--vmargs OPTIONS] [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--project NAME` | a project to wait for; repeat for several. Without it every open EDT project counts |
| `--timeout TIMEOUT` | seconds to wait (default 3600) |
| `--interval INTERVAL` | seconds between polls (default 5) |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp shutdown`

Shut down the EDT behind the bridge - instead of killing its processes. A headless one is relaunched on the next call; a GUI is left alone without `--force`.

```bash
usage: edt-bridge-mcp shutdown [-h] [--force] [--no-wait] [--workspace WORKSPACE]
                               [--edt-dir EDT_DIR] [--port PORT] [--start-timeout
                               START_TIMEOUT] [--no-autostart] [--allow-empty-workspace]
                               [--heap HEAP] [--vmargs OPTIONS] [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--force` | shut a GUI EDT down too: without this flag the bridge refuses rather than close somebody's window |
| `--no-wait` | do not wait for the bridge to go down (the default waits up to 60 seconds) |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp gui`

Hand the workspace over to the GUI EDT: stop the headless one, wait until its processes are really gone, and open the EDT window on the same workspace. Never starts a headless EDT on the way.

```bash
usage: edt-bridge-mcp gui [-h] [--force] [--timeout TIMEOUT] [--workspace WORKSPACE]
                          [--edt-dir EDT_DIR] [--port PORT] [--start-timeout
                          START_TIMEOUT] [--no-autostart] [--allow-empty-workspace]
                          [--heap HEAP] [--vmargs OPTIONS] [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--force` | kill the headless session when it does not stop within the timeout |
| `--timeout TIMEOUT` | seconds to wait for the headless EDT to stop (default 90) |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp plugins`

List the wrapper's plugins: packages, entry points and the tools they add. Plugins are installed in the wrapper's environment (pipx inject); no bridge is needed for this command.

```bash
usage: edt-bridge-mcp plugins [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR] [--port
                              PORT] [--start-timeout START_TIMEOUT] [--no-autostart]
                              [--allow-empty-workspace] [--heap HEAP] [--vmargs OPTIONS]
                              [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp workspace`

A ready EDT workspace: pack archives the workspace of a stopped EDT as a tar with its modification times, restore unpacks it under the same path, checks saves the EDT checks of the projects to a file (`--output`) or compares them with one (`--compare`). The .metadata logs, which carry the EDT command line, stay out of the archive.

```bash
usage: edt-bridge-mcp workspace [-h] [--archive PATH] [--output PATH] [--compare PATH]
                                [--project NAME] [--object FQN] [--wait WAIT]
                                [--workspace WORKSPACE] [--edt-dir EDT_DIR] [--port
                                PORT] [--start-timeout START_TIMEOUT] [--no-autostart]
                                [--allow-empty-workspace] [--heap HEAP] [--vmargs
                                OPTIONS] [--version] {pack,restore,checks}
```

**Arguments**

| Option | Description |
|---|---|
| `{pack,restore,checks}` | action: pack, restore or checks |

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--archive PATH` | workspace archive: .tar, .tar.gz or .tar.zst (Python 3.14 or newer) |
| `--output PATH` | checks: a new file to save the checks to |
| `--compare PATH` | checks: a saved checks file to compare with; exit code 2 when they differ |
| `--project NAME` | checks: a project to check; repeat for several. Without it every open EDT project counts |
| `--object FQN` | checks: a metadata object whose problems are compared, e.g. Document.Order; repeat for several. Without it the whole project is checked, which on a large configuration runs into the problem limit |
| `--wait WAIT` | checks: seconds to wait for the validation of each project (default 600) |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp validate`

Run non-interactive 1cedtcli `-command` validate with closed stdin, automatic JDK selection and a hard timeout that terminates the process tree.

```bash
usage: edt-bridge-mcp validate [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR]
                               [--output PATH] [--project NAME] [--project-path PATH]
                               [--timeout TIMEOUT] [--json] [--heap HEAP] [--vmargs
                               OPTIONS] [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--workspace WORKSPACE` | EDT workspace path; required for `--project`. With `--project-path` and no EDT_BRIDGE_WORKSPACE, a temporary workspace is created and removed automatically |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--output PATH` | validation report file passed to validate `--file`; when omitted, a temporary TSV file is created, its contents are returned in the JSON output and the file is removed |
| `--project NAME` | project name in the workspace to validate (`--project-name-list`); repeatable |
| `--project-path PATH` | project directory path to validate (`--project-list`); repeatable |
| `--timeout TIMEOUT` | hard time limit for 1cedtcli in seconds (default 600) |
| `--json` | print the result as JSON (JSON is already the default output; accepted as a no-op for compatibility) |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp export`

Export an EDT project to configuration XML files via non-interactive 1cedtcli `-command` export with closed stdin, automatic JDK selection and a hard timeout that terminates the process tree.

```bash
usage: edt-bridge-mcp export [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR] [--out
                             PATH] [--project NAME] [--project-path PATH] [--timeout
                             TIMEOUT] [--json] [--heap HEAP] [--vmargs OPTIONS]
                             [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--workspace WORKSPACE` | EDT workspace path; required for `--project`. With `--project-path` and no EDT_BRIDGE_WORKSPACE, a temporary workspace is created and removed automatically |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--out, --output, --configuration-files PATH` | target directory for exported configuration XML files (aliases `--output`, `--configuration-files`); created if missing |
| `--project NAME` | project name in the workspace to export (`--project-name`) |
| `--project-path PATH` | project directory path to export (`--project`) |
| `--timeout TIMEOUT` | hard time limit for 1cedtcli in seconds (default 600) |
| `--json` | print the result as JSON (JSON is already the default output; accepted as a no-op for compatibility) |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp change-platform-version`

Convert an EDT configuration project (and optionally its extensions) to another 1C:Enterprise platform version via non-interactive 1cedtcli `-command` changePlatformVersion (requires 1C:EDT 2027.1+).

```bash
usage: edt-bridge-mcp change-platform-version [-h] [--workspace WORKSPACE] [--edt-dir
                                              EDT_DIR] [--project NAME]
                                              [--target-version VERSION] [--resume]
                                              [--discard] [--strict-conversion]
                                              [--change-compatibility-mode]
                                              [--use-fast-ibcmd] [--with-extensions]
                                              [--extension NAME] [--timeout TIMEOUT]
                                              [--json] [--heap HEAP] [--vmargs OPTIONS]
                                              [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--workspace WORKSPACE` | EDT workspace containing the project (required) |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--project NAME` | configuration project name in the workspace (`--project`) |
| `--target-version VERSION` | target platform version, e.g. 8.5.1 or 8.3.27 (required unless `--resume` or `--discard`) |
| `--resume` | resume an interrupted platform version conversion task (`--resume` true) |
| `--discard` | discard an interrupted conversion task and remove temporary files (`--discard` true) |
| `--strict-conversion` | strict conversion: remove files absent from the converted tree (`--strict-conversion` true) |
| `--change-compatibility-mode` | update configuration compatibility mode via temporary infobase (`--change-compatibility-mode` true) |
| `--use-fast-ibcmd` | use native ibcmd for eligible temporary infobase operations (`--use-fast-ibcmd` true) |
| `--with-extensions` | convert all matching extension projects together with the configuration (`--with-extensions` true) |
| `--extension NAME` | extension project name to convert together with the configuration (repeatable) |
| `--timeout TIMEOUT` | hard time limit for 1cedtcli in seconds (default 1800) |
| `--json` | print the result as JSON (JSON is already the default output; accepted as a no-op for compatibility) |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp clean-refs`

Find and clean stale references in a project via 1cedtcli `-command` experimental:clean- refs (requires 1C:EDT 2027.1+). Runs in dry-run mode by default; pass `--apply` to delete stale references.

```bash
usage: edt-bridge-mcp clean-refs [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR]
                                 [--project NAME] [--apply] [--verbose]
                                 [--clean-spreadsheets] [--timeout TIMEOUT] [--json]
                                 [--heap HEAP] [--vmargs OPTIONS] [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--workspace WORKSPACE` | EDT workspace containing the project (required) |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--project NAME` | project name in the workspace |
| `--apply` | actually remove stale references (without this flag `--dry-run` true is passed) |
| `--verbose` | print references being removed to stdout (`--verbose` true) |
| `--clean-spreadsheets` | also clean spreadsheet documents (`--clean-spreadsheets` true; slower) |
| `--timeout TIMEOUT` | hard time limit for 1cedtcli in seconds (default 600) |
| `--json` | print the result as JSON (JSON is already the default output; accepted as a no-op for compatibility) |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp fix-form-ids`

Fix duplicate and missing form element identifiers via non-interactive 1cedtcli `-command` fix-form-element-ids (requires 1C:EDT 2027.1+).

```bash
usage: edt-bridge-mcp fix-form-ids [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR]
                                   [--project NAME] [--project-path PATH] [--timeout
                                   TIMEOUT] [--json] [--heap HEAP] [--vmargs OPTIONS]
                                   [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--workspace WORKSPACE` | EDT workspace path; required for `--project`. With `--project-path` and no EDT_BRIDGE_WORKSPACE, a temporary workspace is created and removed automatically |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--project NAME` | project name in the workspace (`--project-name`) |
| `--project-path PATH` | project directory path (`--project`) |
| `--timeout TIMEOUT` | hard time limit for 1cedtcli in seconds (default 600) |
| `--json` | print the result as JSON (JSON is already the default output; accepted as a no-op for compatibility) |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |
| `--version` | show the version and exit |

## `edt-bridge-mcp check`

Fast local configuration or extension check via ibcmd config check without starting EDT. Creates a disposable file infobase for an XML dump, .cf or .cfe and removes it afterwards.

```bash
usage: edt-bridge-mcp check [-h] [--xml-dir PATH | --cf PATH | --cfe PATH |
                            --project-path PATH] [--infobase PATH] [--extension NAME]
                            [--platform-bin PATH] [--user USER] [--password-env VAR]
                            [--timeout TIMEOUT] [--json] [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--xml-dir PATH` | exported configuration XML directory containing Configuration.xml |
| `--cf PATH` | configuration .cf file to load into a temporary infobase and check |
| `--cfe PATH` | extension .cfe file to load into a temporary infobase (or a copy of `--infobase`) and check |
| `--project-path PATH` | project directory containing Configuration.xml to check via ibcmd |
| `--infobase PATH` | file infobase directory containing 1Cv8.1CD (checked directly, or copied when loading .cfe/.cf/XML) |
| `--extension NAME` | extension name to check (defaults to the .cfe file stem when `--cfe` is passed) |
| `--platform-bin PATH` | platform directory containing ibcmd; auto-detected from EDT_BRIDGE_TEST_PLATFORM or installed 1C versions when omitted |
| `--user USER` | infobase user name for ibcmd |
| `--password-env VAR` | environment variable name holding the infobase password; the secret value is never printed or returned |
| `--timeout TIMEOUT` | hard time limit for ibcmd in seconds (default 300) |
| `--json` | print the result as JSON (JSON is already the default output; accepted as a no-op for compatibility) |
| `--version` | show the version and exit |

## `edt-bridge-mcp run-update`

Run infobase update handlers (or a custom /C command) through 1cv8 ENTERPRISE with /Out capture and a hard timeout without starting EDT.

```bash
usage: edt-bridge-mcp run-update [-h] [--platform-bin PATH] [--ib-path PATH]
                                 [--ib-server HOST] [--ib-ref NAME] [--connection-string
                                 STR] [--user USER] [--password-env VAR] [--command
                                 TEXT] [--execute PATH] [--uc CODE] [--timeout TIMEOUT]
                                 [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--platform-bin PATH` | platform directory containing 1cv8; auto-detected from EDT_BRIDGE_TEST_PLATFORM or installed 1C versions when omitted |
| `--ib-path PATH` | file infobase directory (/F) |
| `--ib-server HOST` | 1C cluster server address for a server infobase (with `--ib-ref`, /S) |
| `--ib-ref NAME` | infobase name on the cluster server (with `--ib-server`, /S) |
| `--connection-string STR` | arbitrary infobase connection string (/IBConnectionString) |
| `--user USER` | infobase user name (/N) |
| `--password-env VAR` | environment variable name holding the infobase password (/P); the secret value is redacted from output |
| `--command TEXT` | startup command string passed to /C (defaults to ЗапуститьОбновлениеИнформационнойБазы; ЗавершитьРаботуСистемы) |
| `--execute PATH` | path to an external data processor .epf to run on startup (/Execute) |
| `--uc CODE` | unlock code for a locked infobase (/UC) |
| `--timeout TIMEOUT` | hard time limit for 1cv8 in seconds (default 600) |
| `--version` | show the version and exit |

## `edt-bridge-mcp test-form`

Check an EPF, ERF or configuration object form in an explicitly selected file test infobase on isolated Linux.

```bash
usage: edt-bridge-mcp test-form [-h] [--platform-bin PLATFORM_BIN] [--test-infobase
                                TEST_INFOBASE] --scope {empty,fixture,application}
                                [--epf EPF | --erf ERF | --navigation-link
                                NAVIGATION_LINK] [--print-form PRINT_FORM]
                                [--assigned-command ASSIGNED_COMMAND] [--form-parameters
                                FORM_PARAMETERS] [--form FORM] [--form-title FORM_TITLE]
                                (--button BUTTON | --scenario SCENARIO)
                                [--expect-message EXPECT_MESSAGE] [--user USER]
                                [--password-env VAR] [--extension NAME=PATH]
                                [--web-client] [--web-url URL] [--allow-external-stand]
                                [--in-place] [--interface {taxi,v85}] [--screen SCREEN]
                                [--width WIDTH] [--height HEIGHT] [--crop-to-form]
                                [--collapse-empty] --output-dir OUTPUT_DIR [--timeout
                                TIMEOUT] [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--platform-bin PLATFORM_BIN` | platform directory containing the 1cv8 and ibcmd executables |
| `--test-infobase TEST_INFOBASE` | dedicated file test infobase directory containing 1Cv8.1CD |
| `--scope {empty,fixture,application}` | declared test scope: empty infobase, fixture configuration, or application environment |
| `--epf EPF` | external data processor file to check |
| `--erf ERF` | external report file to check |
| `--navigation-link NAVIGATION_LINK` | internal e1cib/ navigation link (e1cib/data/, e1cib/list/, e1cib/app/, e1cib/command/, e1cib/navigationpoint/) in the test infobase |
| `--print-form PRINT_FORM` | run a BSP external print form (.epf, Вид=ПечатнаяФорма) via Печать(...) and CommonForm.ПечатьДокументов: true or JSON {"command"?: "...", "objects"?: ["e1cib/data/..."]} |
| `--assigned-command ASSIGNED_COMMAND` | run a BSP assigned external object command from СведенияОВнешнейОбработке().Команды: true or JSON {"command"?: "...", "objects"?: ["e1cib/data/..."]} |
| `--form-parameters FORM_PARAMETERS` | JSON object of OpenForm parameters (e1cib/data/... strings are resolved to 1C references) |
| `--form FORM` | fully qualified managed form name (FQN), e.g. Catalog.Items.Form.ItemForm, DataProcessor.Tool.Form.Form, CommonForm.Settings or ExternalReport.Sales.Form |
| `--form-title FORM_TITLE` | window title of the form in the client; * and ? are wildcards. The window of an object form adds the object presentation to the title, so pass a pattern such as "Title*". Without it the form is found by its `--form` name |
| `--button BUTTON` | deprecated shorthand: exact title of the button to press (desugared into a steps scenario with click) |
| `--scenario SCENARIO` | JSON scenario containing inputs, commands and assertions of observed results |
| `--expect-message EXPECT_MESSAGE` | deprecated companion to `--button`: exact new user message (desugared into an assert_messages step) |
| `--user USER` | user name for the test infobase or external web stand |
| `--password-env VAR` | environment variable name holding the password for an external web stand (`--web-url`); the value is never printed |
| `--extension NAME=PATH` | configuration extension (.cfe) to load into a copy of the test infobase before starting the client: its name in the project and the path of its .cfe; repeatable |
| `--web-client` | open the form in the web client: describe it as text in webForm and save a screenshot, masked with EDT_BRIDGE_PII |
| `--web-url URL` | URL of an already published external 1C web stand (http:// or https:// without embedded credentials); requires `--allow-external-stand` and `--scenario` |
| `--allow-external-stand` | explicit opt-in to connect to an external web stand via `--web-url` without copying a local infobase or starting Apache |
| `--in-place` | use `--test-infobase` directly without copying 1Cv8.1CD (ONLY for an already isolated throwaway copy of an infobase; modified in place and not deleted) |
| `--interface {taxi,v85}` | client interface mode: taxi (Taxi) or v85 (Version 8.5); omit to use the configuration default |
| `--screen SCREEN` | display resolution or desktop preset (desktop/fhd 1920x1080, laptop/hd 1366x768, wxga 1280x800, sxga 1280x1024, wxga+ 1440x900, hd+ 1600x900, wuxga 1920x1200, qhd/2k 2560x1440, uhd/4k 3840x2160, or WxH such as 390x844) |
| `--width WIDTH` | web client viewport or Xvfb display width in pixels, 240 to 7680 (default 1280; overrides `--screen` width) |
| `--height HEIGHT` | web client viewport or Xvfb display height in pixels, 240 to 4320 (default 900; overrides `--screen` height) |
| `--crop-to-form` | crop the screenshot to the active form area without client panels and empty Xvfb margins |
| `--collapse-empty` | collapse tall empty vertical areas of the screenshot into a double wavy break line |
| `--output-dir OUTPUT_DIR` | new directory for the JSON report and PNG screenshot; missing parent directories are created |
| `--timeout TIMEOUT` | check time limit in seconds, default 120 |
| `--version` | show the version and exit |

Run the check in an isolated Linux environment with `1cv8`, `ibcmd`, `Xvfb`, and `libX11`. Select a disposable file infobase and one target: `--epf`, `--erf`, or `--navigation-link`. For an EPF or ERF with an assigned form, specify its full name. For an ERF with a main data composition schema and no assigned form, use `ExternalReport.<Name>.Form`. A configuration object requires `--scenario`. Repeatable `--extension NAME=PATH` loads and applies built `.cfe` extensions into a fresh copy of the infobase via `ibcmd` before starting the client, leaving the source infobase unchanged.

A JSON scenario checks actual fields, spreadsheet cells, and fresh message counts. The `reopen` phase opens the same target in a new session to read its saved state. The command writes `result.json`, a screenshot of each phase when the client display is available, and the CI reports `junit.xml` and `allure-results/`. Unsafe action protection is configured by the test environment owner; the CLI does not change it.

The `--button` (and `--expect-message`) flags are deprecated shorthands desugared into a standard `steps` scenario (`click` + `assert_messages` or `read_form`); prefer `--scenario` for new checks. The time limit covers setup and all phases; process cleanup has a separate short deadline. See the [native form guide](/native-forms) for preparation, the scenario format, and examples.

## `edt-bridge-mcp unit-tests`

Load built extensions into a copy of a file test infobase on isolated Linux and run their YAXUnit tests.

```bash
usage: edt-bridge-mcp unit-tests [-h] --platform-bin PLATFORM_BIN --test-infobase
                                 TEST_INFOBASE --extension NAME=PATH [--module MODULE]
                                 [--test MODULE.TEST[.CONTEXT]] [--user USER]
                                 --output-dir OUTPUT_DIR [--timeout TIMEOUT] [--version]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--platform-bin PLATFORM_BIN` | platform directory containing the 1cv8 and ibcmd executables |
| `--test-infobase TEST_INFOBASE` | directory of the file test infobase that has the YAXUNIT extension; the infobase is not changed, the tests run in a copy |
| `--extension NAME=PATH` | an extension to load into the copy: its name in the project and the path of its .cfe; repeatable |
| `--module MODULE` | run only the tests of this module; repeatable |
| `--test MODULE.TEST[.CONTEXT]` | run only this test: Module.Test or Module.Test.Context; repeatable |
| `--user USER` | test infobase user for ibcmd and the client |
| `--output-dir OUTPUT_DIR` | new directory for the JSON report, the jUnit report and the YAXUnit log; missing parent directories are created |
| `--timeout TIMEOUT` | run time limit in seconds, default 300 |
| `--version` | show the version and exit |

Run the command in the same isolated Linux environment as `test-form`. The test infobase needs YAXUnit loaded beforehand (the `YAXUNIT` extension). The command copies the infobase's `1Cv8.1CD`, loads the `--extension` files into the copy and runs their tests; the infobase itself is not changed. `NAME` is the name the extension has in its project.

The command writes `result.json`, the `junit.xml` and `allure-results/` reports and the `yaxunit.log` log. Success means at least one test ran and none failed; otherwise the exit code is **2**. See the [YAXUnit tests](/native-forms/unit-tests) page for preparing the infobase and the result fields.

## `edt-bridge-mcp semantic`

Build the offline index, search BSL methods and Gherkin scenarios, and download the local embeddings model without starting EDT.

```bash
usage: edt-bridge-mcp semantic [-h] [--project-path PATH] [--feature-path PATH]
                               [--doc-path PATH] [--scope {export_no_forms,export,all}]
                               [--query TEXT] [--mode {auto,hybrid,vector,keyword}]
                               [--source {all,bsl,feature,docs,metadata}] [--visibility
                               {all,publicApi,internalApi,exported}] [--limit LIMIT]
                               [--no-embed] [--audit] [--embed-metadata]
                               [--clear-vectors] [--model-dir PATH] [--base-url URL]
                               [--version]
                               {status,build,reindex,search,clear,download-model}
```

**Arguments**

| Option | Description |
|---|---|
| `{status,build,reindex,search,clear,download-model}` | action: status, build, reindex, search, clear, or download-model |

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--project-path PATH` | 1C project directory (repeatable); defaults to projects discovered in EDT_BRIDGE_WORKSPACE |
| `--feature-path PATH` | directory with Gherkin .feature files (repeatable) |
| `--doc-path PATH` | directory with Markdown .md files (repeatable) |
| `--scope {export_no_forms,export,all}` | BSL indexing scope: export_no_forms (default), export, or all |
| `--query TEXT` | search query text for the search action |
| `--mode {auto,hybrid,vector,keyword}` | ranking mode for search: auto (default), hybrid, vector, or keyword |
| `--source {all,bsl,feature,docs,metadata}` | source filter: all (default), bsl, feature, docs, or metadata |
| `--visibility {all,publicApi,internalApi,exported}` | BSL visibility filter: all (default), publicApi, internalApi, or exported |
| `--limit LIMIT` | maximum results for search, 1-50 (default 10) |
| `--no-embed` | for build or reindex, build only the SQLite FTS5 keyword index without computing vectors |
| `--audit` | for build or reindex, populate the offline SQLite audit layer (all methods including private and forms with bodies, .mdo metadata objects and attributes, and static call graph) without embedding bodies |
| `--embed-metadata` | when building with `--audit`, also index compact metadata object cards (source=metadata) into the semantic search table |
| `--clear-vectors` | for clear, also remove the machine-wide vector cache |
| `--model-dir PATH` | destination directory for download-model (defaults to the model directory in the cache) |
| `--base-url URL` | mirror base URL for download-model (overrides EDT_BRIDGE_SEMANTIC_MODEL_URL) |
| `--version` | show the version and exit |

## `edt-bridge-mcp self-update`

Update the plugin jar in EDT's dropins, the wrapper and its plugins.

```bash
usage: edt-bridge-mcp self-update [-h] [--jar-only | --pip-only | --plugins-only]
                                  [--from PATH | --version X.Y.Z] [--workspace
                                  WORKSPACE] [--edt-dir EDT_DIR] [--port PORT]
                                  [--start-timeout START_TIMEOUT] [--no-autostart]
                                  [--allow-empty-workspace] [--heap HEAP] [--vmargs
                                  OPTIONS]
```

**Options**

| Option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--jar-only` | update only the plugin jar |
| `--pip-only` | update only the wrapper |
| `--plugins-only` | update only the wrapper plugins |
| `--from PATH` | install the wrapper from a checkout |
| `--version X.Y.Z` | install this release of the jar and wrapper, or just the selected component |
| `--workspace WORKSPACE` | EDT workspace path for the headless auto-start |
| `--edt-dir EDT_DIR` | EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted |
| `--port PORT` | bridge port (default 8770, or auto to select a free port) |
| `--start-timeout START_TIMEOUT` | seconds to wait for a starting backend |
| `--no-autostart` | never launch a headless EDT |
| `--allow-empty-workspace` | treat a live /status response as ready even when the workspace has no open projects |
| `--heap HEAP` | maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g |
| `--vmargs OPTIONS` | further JVM options of an auto-started headless EDT, separated by spaces; join them to the flag with = because they start with a dash |

With `--version`, the command gets the jar from the vX.Y.Z tag on GitHub and the wrapper from PyPI. Both `--version` and `--from` require a mode other than `--plugins-only`. The `--from` option also requires a mode other than `--jar-only`.

Restart EDT to load the updated jar and restart the MCP client to load the wrapper.

Wrapper plugins are updated through pip from their installation sources. Use EDT_BRIDGE_PLUGIN_INDEX to set the package index URL.

Exit code 0 means all selected steps succeeded. Code 1 means the jar or wrapper update failed, or none of the selected steps succeeded. Code 2 means the arguments are invalid or only the wrapper plugin step failed.
