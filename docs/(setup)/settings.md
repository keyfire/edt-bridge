---
title: "Settings"
description: "The EDT-Bridge preference page in EDT, the EDT_BRIDGE_* environment variables of the wrapper and the plugin, and the write scope."
sidebar:
  label: "Settings"
  order: 2
---

The plugin reads its settings from the EDT-Bridge preference page in EDT, from `EDT_BRIDGE_*`
environment variables and from `-Dedt.bridge.*` launch properties. The wrapper reads
environment variables and command-line flags.

## Settings inside EDT

The plugin has a preference page of its own, **Window ▸ Preferences ▸ EDT-Bridge**. That is where the
token comes from when the bridge runs inside a GUI EDT:

| Setting | What it is |
|---------|------------|
| **Token for write tools** | The shared secret every write tool requires. An empty token means writes are refused, not that they are open to anyone. The client gets the same value as `EDT_BRIDGE_TOKEN`. |
| **MCP server port** | 8770 by default. **It takes effect after EDT restarts**, so the running server keeps the old port until then. |
| **Allow arbitrary BSL evaluation while debugging** | Off by default. It guards `edt_evaluate`, which executes code against a live infobase. Test stands only. |

**Launch parameters take precedence over this page.** `-Dedt.bridge.*` system properties and `EDT_BRIDGE_*`
environment variables given at startup take precedence over the stored values. That is how the
wrapper drives a headless EDT, and it is also why a token set here can look ignored when one was
passed on the command line as well.

## Environment variables

The wrapper and the plugin take their settings under the same `EDT_BRIDGE_*` names, but different
sides read them: the wrapper at its own start, the plugin inside EDT. Most wrapper settings have a
flag twin, documented in [Commands](/cli).

**Read by the `edt-bridge-mcp` wrapper**

| Variable | Flag | Default | What it sets |
|----------|------|---------|--------------|
| `EDT_BRIDGE_PORT` | `--port` | `8770` | the port the wrapper looks for the bridge on; set `auto` to select a free port automatically. Without an explicit port, the default `8770` also picks a free port when another workspace already occupies it and discovers a running bridge by `--workspace` regardless of port |
| `EDT_BRIDGE_PORT_SCAN` | – | `20` | how many consecutive ports from that one to scan. A busy port makes the plugin take the next free one, and the bridge is then looked for across that same window |
| `EDT_BRIDGE_TOKEN` | – | empty | the write-tools token. It is sent as an `Authorization: Bearer` header and passed into the headless instance's JVM |
| `EDT_BRIDGE_WORKSPACE` | `--workspace` | – | the EDT workspace to serve when starting a headless EDT |
| `EDT_BRIDGE_EDT_DIR` | `--edt-dir` | the newest install | the EDT install directory (the folder with 1cedtcli and dropins). Without it the newest install is the one with the newest `eclipse.buildId` in `configuration/config.ini`, or by the version in the directory name when the file has none. If the ini has no `-vm` and the Java on `PATH` is too old, the bridge looks for a compatible JDK in `JAVA_HOME` and then among the 1C installer components. It sets `JAVA_HOME` and puts that JDK first on `PATH` for the EDT process. The components are looked up under `ProgramFiles`; when the MCP client starts the server without that variable, the directory is taken from the Windows registry. When no suitable JDK is found and the Java on `PATH` is older than required, the headless start is refused with both versions named |
| `EDT_BRIDGE_START_TIMEOUT` | `--start-timeout` | `360` | how many seconds to wait for a starting bridge |
| `EDT_BRIDGE_AUTOSTART` | `--no-autostart` | on | `0` never launches anything and only forwards requests. A call is then refused as "not running" only when nothing listens on the port. If the bridge answered before and has slowed down under heavy calls, the call still goes to it and waits its turn |
| `EDT_BRIDGE_ALLOW_EMPTY_WORKSPACE` | `--allow-empty-workspace` | off | `1` treats a live `/status` response as ready during auto-start even when the workspace has no open projects yet (`edt_import_project` uses this automatically) |
| `EDT_BRIDGE_HEAP` | `--heap` | from the EDT installation | the maximum JVM heap of an auto-started headless EDT: a number with `k`, `m` or `g`, e.g. `6g`. It is passed as `-Xmx` and replaces the value from the installation's ini file |
| `EDT_BRIDGE_VMARGS` | `--vmargs` | – | further JVM options of an auto-started headless EDT, separated by spaces, e.g. `-XX:+ExitOnOutOfMemoryError -Xlog:gc:file=gc.log`. Each option starts with a dash, and the bridge port is set with `EDT_BRIDGE_PORT` |
| `EDT_BRIDGE_WINDOW_WAIT` | – | `90` | how many seconds the `gui` command waits for the EDT window. A large workspace loads for minutes, so a miss here is not an error but a reason to run the command again |
| `EDT_BRIDGE_LANG` | – | the system locale | the language of the wrapper's help and messages (`ru` or `en`) |
| `EDT_BRIDGE_NO_PLUGINS` | – | off | `1` skips the discovery of [wrapper plugins](/plugins), leaving the wrapper's own capabilities only |
| `EDT_BRIDGE_TOOLSET` | – | every tool | one tool set or several, separated by commas: `processor`, `report`, `extension`. The wrapper then lists and runs only their tools, its own and plugin tools included. An unknown name refuses the list and every call |
| `EDT_BRIDGE_WRITE_PROJECTS`, `EDT_BRIDGE_READ_PROJECTS`, `EDT_BRIDGE_OUTPUT_DIR` | – | – | the [write scope](#write-scope) the wrapper expects. An auto-started EDT inherits it, and a call to an EDT that reports another scope is refused until the two agree |
| `EDT_BRIDGE_PLUGIN_INDEX` | – | – | the package index URL `self-update` names to pip for plugins installed by project name. A plugin installed from git records its source |
| `EDT_BRIDGE_SEMANTIC_CACHE` | – | `~/.cache/edt-bridge/semantic` | directory storing SQLite FTS5 semantic search indexes, the shared content-hash vector cache and downloaded ONNX models |
| `EDT_BRIDGE_SEMANTIC_MODEL_DIR` | – | `~/.cache/edt-bridge/semantic/models/user2-1c-code-int8` | directory containing `model-int8.onnx` and `tokenizer.json` for local ONNX embeddings in `edt_semantic_search` and `edt_semantic_index` |
| `EDT_BRIDGE_SEMANTIC_MODEL_URL` | `--base-url` | `keyfire/edt-bridge` release `semantic-model-user2-1c-code-int8-v1` | mirror base URL used by `edt-bridge-mcp semantic download-model` (SHA-256 verification still applies) |
| `EDT_BRIDGE_SEMANTIC_API_URL` | – | – | base URL of an OpenAI-compatible `/embeddings` server; takes precedence over the local ONNX model when set |
| `EDT_BRIDGE_SEMANTIC_API_KEY` | – | – | optional bearer token sent to `EDT_BRIDGE_SEMANTIC_API_URL`; never logged |
| `EDT_BRIDGE_SEMANTIC_MODEL` | – | `user2-1c-code` | model identifier passed in requests to `EDT_BRIDGE_SEMANTIC_API_URL` |

**Read by the plugin inside EDT**

| Variable | Launch property | Default | What it sets |
|----------|-----------------|---------|--------------|
| `EDT_BRIDGE_PORT` | `-Dedt.bridge.port` | `8770` | the MCP server's port. A busy one makes it take the next free port |
| `EDT_BRIDGE_TOKEN` | `-Dedt.bridge.token` | from the preference page | the shared secret every write tool requires |
| `EDT_BRIDGE_ALLOW_EVALUATE` | – | off | `1` enables `edt_evaluate`, arbitrary BSL executed against a live infobase. The preference page has the same switch |
| `EDT_BRIDGE_AGENT_IDLE_MINUTES` | `-Dedt.bridge.agent-idle-minutes` | `30` | after how many idle minutes a configurator agent stops itself. `off` keeps agents forever |
| `EDT_BRIDGE_DUMP_INFOBASE` | – | – | a file infobase (its directory, its `1Cv8.1CD` or `File="...";`) that carries the base configuration of external objects, for calls that pass no `infobase`. The disk route of `edt_dump_external_object` builds in a copy of it, so types of the base configuration resolve; without either the build runs in an empty infobase. `edt_build_extension` also imports the extension into a copy of it: a borrowed form whose excluded commands (Post, Write) belong to its main attribute, and the base configuration's types, are checked against that configuration |
| `EDT_BRIDGE_TEST_INFOBASE` | – | – | a file infobase with test data for `edt_test_form` and `edt_unit_tests`; every run works on a fresh copy of its `1Cv8.1CD`; `edt_unit_tests` needs the YAXUNIT extension in it |
| `EDT_BRIDGE_TEST_PLATFORM` | – | – | the platform `bin` directory with `1cv8` and `ibcmd` that `edt_test_form` and `edt_unit_tests` run |
| `EDT_BRIDGE_TEST_USER` | – | – | the infobase user `edt_test_form` and `edt_unit_tests` sign in as, when the test infobase has users |
| `EDT_BRIDGE_INTERFACE` | – | – | default client interface (`taxi` or `v85`) for `edt_form_render` and `edt_test_form` when a call omits `interface` |
| `EDT_BRIDGE_TEST_WEB_HTTPD` | – | `/usr/local/apache2/bin/httpd` | Apache 2.4 executable for the optional [masked web client](/native-forms/results#masked-web-client-screenshots) |
| `EDT_BRIDGE_TEST_CACHE` | – | `~/.cache/edt-bridge/test-manager` | where `test-form` and `edt_test_form` keep the prepared manager infobase of each platform build, so only the first check of a build creates it; `off` prepares it for every check. A runner image can carry a filled one; see [Prepare the environment](/native-forms#prepare-the-environment) |
| `EDT_BRIDGE_PLATFORM` | – | `C:\Program Files\1cv8\8.5.1.1529\bin` | the 1C:Enterprise 8.5 installation `edt_form_render` reads the web client icons and fonts from; by default the newest one installed. The call's `platformPath` takes precedence |
| `EDT_BRIDGE_ASSET_CACHE` | – | `~/.cache/edt-bridge/client-assets` | where `edt_form_render` keeps the icons and fonts it read from a platform build, so only the first drawing of a build reads the platform files |
| `EDT_BRIDGE_TOOLSET` | `-Dedt.bridge.toolset` | every tool | the same tool sets on the bridge side: `tools/list` returns only their tools, and a call of another tool is refused with the sets that hold it. `edt_tool_help` names the sets of any tool, and `/status` reports the active ones. Descriptions and validation hints mark tools outside the active sets at their first mention: `(outside the active tool set 'report': a call of it is refused)` |
| `EDT_BRIDGE_WRITE_PROJECTS` | `-Dedt.bridge.write.projects` | every project | the projects the tools may change, separated by commas; see [Write scope](#write-scope) |
| `EDT_BRIDGE_READ_PROJECTS` | `-Dedt.bridge.read.projects` | – | the projects the tools may only read |
| `EDT_BRIDGE_OUTPUT_DIR` | `-Dedt.bridge.output.dir` | anywhere | the absolute directory the files the tools write must lie in |
| `EDT_BRIDGE_PII` | `-Dedt.bridge.pii` | `off` | `redact` or `pseudonym` filters personal data out of the answers that carry infobase data, in the bridge and in the wrapper; see [Personal data](/personal-data) |
| `EDT_BRIDGE_PII_SALT` | `-Dedt.bridge.pii.salt` | per process | the secret salt of the pseudonyms: with it the same value has the same pseudonym in every session |
| `EDT_BRIDGE_PII_RULES` | `-Dedt.bridge.pii.rules` | – | a JSON file with rules of your own: `values` (`kind` and `pattern`) and `names` (`kind` and a field name `pattern`) |

## Write scope

A tool set limits which tools run, not where they write. Three settings bound an agent: the
projects it may change (`EDT_BRIDGE_WRITE_PROJECTS`), the projects it may only read
(`EDT_BRIDGE_READ_PROJECTS`) and the directory for the files the tools write
(`EDT_BRIDGE_OUTPUT_DIR`). The bridge checks every call before the tool runs, so a client that
calls the port directly is held to the same scope. A refusal names what is allowed.

With the project lists set, a tool marked WRITE may change only a project from the first list, and
any tool reads only the projects of both lists; a tool that reads every project when none is named
needs `projectName`. A new extension or external object project takes a name from the first list,
and an external object added to an existing project (`projectName`) needs that project there. The
files the tools write – `targetPath`, `logPath`, `outputPath`, `outPath` and the folder of a new infobase
– must lie under the output directory; once any of the settings is set, a file goes nowhere else.
A `modulePath` may not leave its project. `/status` reports the scope the bridge holds.

The settings reach EDT through the environment of its process: an EDT the wrapper starts inherits
them. When the wrapper has them and the running EDT reports another scope, the wrapper refuses its
calls until EDT is restarted with the same settings.

## Personal data

With `EDT_BRIDGE_PII` set, the answers that carry infobase data are filtered of personal data
before they leave, in the plugin and in the wrapper. Which tools it covers, how it finds the data,
pseudonyms, rules of your own and the fields of a filtered answer are described in
[Personal data](/personal-data).
