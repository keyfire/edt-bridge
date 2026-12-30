"""Command-line front-end for the bridge: call one tool and print what it returned.

The default mode of ``edt-bridge-mcp`` speaks JSON-RPC over stdin/stdout, which no human and no
shell script can drive. These sub-commands reach the same running bridge through the same
:class:`~edt_bridge_mcp.server.Backend` - the port scan, the token and the headless auto-start all
behave as they do for an MCP client:

    edt-bridge-mcp tools
    edt-bridge-mcp call edt_projects
    edt-bridge-mcp call edt_metadata_details --json '{"fqn": "CommonModule.Foo"}'
    edt-bridge-mcp call edt_create_extension --json-file args.json
    edt-bridge-mcp status
    edt-bridge-mcp wait-ready --project Demo --timeout 3600
    edt-bridge-mcp workspace pack --workspace <ws> --archive ready.tar.gz

Exit codes: 0 fine, 1 the call could not be made (no bridge, bad usage, transport error), 2 the
bridge ran the tool and the tool reported an error. `wait-ready` answers 1 when EDT is not running
or has exited and 2 when the time ran out with EDT still loading.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.error
from pathlib import Path

from . import __version__, i18n

BRIDGE_COMMANDS = ("call", "tools", "start", "status", "doctor", "wait-ready", "shutdown", "gui", "plugins")
COMMANDS = (*BRIDGE_COMMANDS, "workspace", "validate", "export", "change-platform-version", "clean-refs", "fix-form-ids", "check", "run-update", "test-form", "unit-tests", "semantic")

_TOKEN_HINT = (
    "the bridge refused the request (401). Write tools - and, on a token-protected server, every "
    "tool - need EDT_BRIDGE_TOKEN set to the token shown on the EDT-Bridge preference page."
)


def _port_option(text: str) -> int | str:
    value = text.strip().lower()
    if value == "auto":
        return "auto"
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("use a port number 1..65535 or 'auto'") from None
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("use a port number 1..65535 or 'auto'")
    return port


def add_connection_flags(parser: argparse.ArgumentParser) -> None:
    """Connection flags shared by the server mode and the commands that use it."""
    parser.add_argument("--workspace", help=i18n.t("conn.workspace"))
    parser.add_argument("--edt-dir", help=i18n.t("conn.edt-dir"))
    parser.add_argument("--port", type=_port_option, help=i18n.t("conn.port"))
    parser.add_argument("--start-timeout", type=int, help=i18n.t("conn.start-timeout"))
    parser.add_argument("--no-autostart", action="store_true", help=i18n.t("conn.no-autostart"))
    parser.add_argument("--allow-empty-workspace", action="store_true",
                        help=i18n.t("conn.allow-empty-workspace"))
    parser.add_argument("--heap", help=i18n.t("conn.heap"))
    parser.add_argument("--vmargs", metavar="OPTIONS", help=i18n.t("conn.vmargs"))


class _CallArgumentParser(i18n.ArgumentParser):
    """Remind callers that tool parameters go through --json or --json-file, not CLI flags."""

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(*args, **kwargs)

    def parse_args(self, args=None, namespace=None):
        parsed, extra = self.parse_known_args(args, namespace)
        if extra:
            tool = getattr(parsed, "tool", "<tool>") or "<tool>"
            self.error(
                f"unrecognized arguments: {' '.join(extra)}\n"
                + i18n.t("call.unknown-flags-hint").replace("{tool}", tool)
            )
        return parsed


class _ExportOutAction(argparse.Action):
    """Record every export output option so conflicting aliases are refused."""

    def __call__(self, parser, namespace, values, option_string=None):
        seen = getattr(namespace, "_export_out_values", None)
        if seen is None:
            seen = []
            setattr(namespace, "_export_out_values", seen)
        seen.append((option_string or self.dest, values))
        setattr(namespace, self.dest, values)


def build_parser(command: str) -> argparse.ArgumentParser:
    """The parser of one shell command; separate from parsing so tests can walk it."""
    parser_cls = _CallArgumentParser if command == "call" else i18n.ArgumentParser
    parser = parser_cls(
        prog=f"edt-bridge-mcp {command}",
        description=i18n.t(f"{command}.description"),
    )
    if command == "call":
        parser.add_argument("tool", help=i18n.t("call.tool"))
        source = parser.add_mutually_exclusive_group()
        source.add_argument("--json", dest="json_text", metavar="JSON",
                            help=i18n.t("call.json"))
        source.add_argument("--json-file", "--args-file", metavar="PATH", help=i18n.t("call.json-file"))
        source.add_argument("--stdin", action="store_true", help=i18n.t("call.stdin"))
        parser.add_argument("--project-path", metavar="PATH", help=i18n.t("call.project-path"))
        parser.add_argument("--ephemeral", action="store_true", help=i18n.t("call.ephemeral"))
    if command in ("call", "tools"):
        parser.add_argument("--raw", action="store_true", help=i18n.t("call.raw"))
    if command == "status":
        parser.add_argument("--all", dest="all_bridges", action="store_true", help=i18n.t("status.all"))
        parser.add_argument("--ports", type=_ports, help=i18n.t("status.ports"))
    if command == "shutdown":
        parser.add_argument("--force", action="store_true", help=i18n.t("shutdown.force"))
        parser.add_argument("--no-wait", action="store_true", help=i18n.t("shutdown.no-wait"))
    if command == "gui":
        parser.add_argument("--force", action="store_true", help=i18n.t("gui.force"))
        parser.add_argument("--timeout", type=int, default=90, help=i18n.t("gui.timeout"))
    if command == "wait-ready":
        parser.add_argument("--project", action="append", metavar="NAME", help=i18n.t("wait-ready.project"))
        parser.add_argument("--timeout", type=_positive, default=3600, help=i18n.t("wait-ready.timeout"))
        parser.add_argument("--interval", type=_positive, default=5, help=i18n.t("wait-ready.interval"))
    if command == "workspace":
        parser.add_argument("action", choices=("pack", "restore", "checks"), help=i18n.t("workspace.action"))
        parser.add_argument("--archive", metavar="PATH", help=i18n.t("workspace.archive"))
        parser.add_argument("--output", metavar="PATH", help=i18n.t("workspace.output"))
        parser.add_argument("--compare", metavar="PATH", help=i18n.t("workspace.compare"))
        parser.add_argument("--project", action="append", metavar="NAME", help=i18n.t("workspace.project"))
        parser.add_argument("--object", action="append", metavar="FQN", help=i18n.t("workspace.object"))
        parser.add_argument("--wait", type=_positive, default=600, help=i18n.t("workspace.wait"))
    if command == "test-form":
        from . import native_form
        native_form.add_arguments(parser)
    elif command == "unit-tests":
        from . import native_unit
        native_unit.add_arguments(parser)
    elif command == "check":
        from . import platform_cli
        platform_cli.add_check_arguments(parser)
    elif command == "run-update":
        from . import platform_cli
        platform_cli.add_run_update_arguments(parser)
    elif command == "semantic":
        parser.add_argument(
            "action",
            choices=("status", "build", "reindex", "search", "clear", "download-model"),
            help=i18n.t("semantic.action"),
        )
        parser.add_argument("--project-path", action="append", metavar="PATH", help=i18n.t("semantic.project-path"))
        parser.add_argument("--feature-path", action="append", metavar="PATH", help=i18n.t("semantic.feature-path"))
        parser.add_argument("--doc-path", action="append", metavar="PATH", help=i18n.t("semantic.doc-path"))
        parser.add_argument("--scope", choices=("export_no_forms", "export", "all"), default="export_no_forms",
                            help=i18n.t("semantic.scope"))
        parser.add_argument("--query", metavar="TEXT", help=i18n.t("semantic.query"))
        parser.add_argument("--mode", choices=("auto", "hybrid", "vector", "keyword"), default="auto",
                            help=i18n.t("semantic.mode"))
        parser.add_argument("--source", choices=("all", "bsl", "feature", "docs", "metadata"), default="all",
                            help=i18n.t("semantic.source"))
        parser.add_argument("--visibility", choices=("all", "publicApi", "internalApi", "exported"), default="all",
                            help=i18n.t("semantic.visibility"))
        parser.add_argument("--limit", type=int, default=10, help=i18n.t("semantic.limit"))
        parser.add_argument("--no-embed", action="store_true", help=i18n.t("semantic.no-embed"))
        parser.add_argument("--audit", action="store_true", help=i18n.t("semantic.audit"))
        parser.add_argument("--embed-metadata", action="store_true", help=i18n.t("semantic.embed-metadata"))
        parser.add_argument("--clear-vectors", action="store_true", help=i18n.t("semantic.clear-vectors"))
        parser.add_argument("--model-dir", metavar="PATH", help=i18n.t("semantic.model-dir"))
        parser.add_argument("--base-url", metavar="URL", help=i18n.t("semantic.base-url"))
    elif command == "validate":
        parser.add_argument("--workspace", help=i18n.t("validate.workspace"))
        parser.add_argument("--edt-dir", help=i18n.t("conn.edt-dir"))
        parser.add_argument("--output", metavar="PATH", help=i18n.t("validate.output"))
        parser.add_argument("--project", action="append", metavar="NAME", help=i18n.t("validate.project"))
        parser.add_argument("--project-path", action="append", metavar="PATH",
                            help=i18n.t("validate.project-path"))
        parser.add_argument("--timeout", type=_positive, default=600, help=i18n.t("validate.timeout"))
        parser.add_argument("--json", action="store_true", help=i18n.t("output.json"))
        parser.add_argument("--heap", help=i18n.t("conn.heap"))
        parser.add_argument("--vmargs", metavar="OPTIONS", help=i18n.t("conn.vmargs"))
    elif command == "export":
        parser.add_argument("--workspace", help=i18n.t("export.workspace"))
        parser.add_argument("--edt-dir", help=i18n.t("conn.edt-dir"))
        parser.add_argument("--out", "--output", "--configuration-files", dest="configuration_files",
                            metavar="PATH", action=_ExportOutAction, help=i18n.t("export.out"))
        parser.add_argument("--project", metavar="NAME", help=i18n.t("export.project"))
        parser.add_argument("--project-path", metavar="PATH", help=i18n.t("export.project-path"))
        parser.add_argument("--timeout", type=_positive, default=600, help=i18n.t("export.timeout"))
        parser.add_argument("--json", action="store_true", help=i18n.t("output.json"))
        parser.add_argument("--heap", help=i18n.t("conn.heap"))
        parser.add_argument("--vmargs", metavar="OPTIONS", help=i18n.t("conn.vmargs"))
    elif command == "change-platform-version":
        parser.add_argument("--workspace", help=i18n.t("change-platform-version.workspace"))
        parser.add_argument("--edt-dir", help=i18n.t("conn.edt-dir"))
        parser.add_argument("--project", metavar="NAME", help=i18n.t("change-platform-version.project"))
        parser.add_argument("--target-version", metavar="VERSION",
                            help=i18n.t("change-platform-version.target-version"))
        parser.add_argument("--resume", action="store_true", help=i18n.t("change-platform-version.resume"))
        parser.add_argument("--discard", action="store_true", help=i18n.t("change-platform-version.discard"))
        parser.add_argument("--strict-conversion", action="store_true",
                            help=i18n.t("change-platform-version.strict-conversion"))
        parser.add_argument("--change-compatibility-mode", action="store_true",
                            help=i18n.t("change-platform-version.change-compatibility-mode"))
        parser.add_argument("--use-fast-ibcmd", action="store_true",
                            help=i18n.t("change-platform-version.use-fast-ibcmd"))
        parser.add_argument("--with-extensions", action="store_true",
                            help=i18n.t("change-platform-version.with-extensions"))
        parser.add_argument("--extension", action="append", dest="extensions", metavar="NAME",
                            help=i18n.t("change-platform-version.extension"))
        parser.add_argument("--timeout", type=_positive, default=1800,
                            help=i18n.t("change-platform-version.timeout"))
        parser.add_argument("--json", action="store_true", help=i18n.t("output.json"))
        parser.add_argument("--heap", help=i18n.t("conn.heap"))
        parser.add_argument("--vmargs", metavar="OPTIONS", help=i18n.t("conn.vmargs"))
    elif command == "clean-refs":
        parser.add_argument("--workspace", help=i18n.t("clean-refs.workspace"))
        parser.add_argument("--edt-dir", help=i18n.t("conn.edt-dir"))
        parser.add_argument("--project", metavar="NAME", help=i18n.t("clean-refs.project"))
        parser.add_argument("--apply", action="store_true", help=i18n.t("clean-refs.apply"))
        parser.add_argument("--verbose", action="store_true", help=i18n.t("clean-refs.verbose"))
        parser.add_argument("--clean-spreadsheets", action="store_true",
                            help=i18n.t("clean-refs.clean-spreadsheets"))
        parser.add_argument("--timeout", type=_positive, default=600, help=i18n.t("clean-refs.timeout"))
        parser.add_argument("--json", action="store_true", help=i18n.t("output.json"))
        parser.add_argument("--heap", help=i18n.t("conn.heap"))
        parser.add_argument("--vmargs", metavar="OPTIONS", help=i18n.t("conn.vmargs"))
    elif command == "fix-form-ids":
        parser.add_argument("--workspace", help=i18n.t("fix-form-ids.workspace"))
        parser.add_argument("--edt-dir", help=i18n.t("conn.edt-dir"))
        parser.add_argument("--project", metavar="NAME", help=i18n.t("fix-form-ids.project"))
        parser.add_argument("--project-path", metavar="PATH", help=i18n.t("fix-form-ids.project-path"))
        parser.add_argument("--timeout", type=_positive, default=600, help=i18n.t("fix-form-ids.timeout"))
        parser.add_argument("--json", action="store_true", help=i18n.t("output.json"))
        parser.add_argument("--heap", help=i18n.t("conn.heap"))
        parser.add_argument("--vmargs", metavar="OPTIONS", help=i18n.t("conn.vmargs"))
    else:
        add_connection_flags(parser)
    parser.add_argument("--version", action="version", help=i18n.t("version"),
                        version=f"%(prog)s {__version__}")
    return parser


def _positive(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError("use a whole number of seconds, 1 or more")
    return value


def _ports(text: str) -> list[int]:
    """A bounded list of explicit loopback targets, accepting comma-separated ports and ranges."""
    ports = set()
    try:
        for part in text.split(","):
            bounds = part.strip().split("-")
            if len(bounds) == 1:
                start = end = int(bounds[0])
            elif len(bounds) == 2:
                start, end = map(int, bounds)
            else:
                raise ValueError()
            if not 1 <= start <= end <= 65535 or end - start > 127:
                raise ValueError()
            ports.update(range(start, end + 1))
            if len(ports) > 128:
                raise ValueError()
    except ValueError:
        raise argparse.ArgumentTypeError("use ports 1..65535, up to 128 targets, e.g. 8770,8772-8774") from None
    return sorted(ports)


def _parse(command: str, argv: list[str]) -> argparse.Namespace:
    return build_parser(command).parse_args(argv)


def _tool_arguments(args: argparse.Namespace) -> dict:
    """The JSON object to pass as the tool's arguments; raises ValueError with a usable message."""
    if args.json_file:
        # utf-8-sig, not utf-8: the Windows shells write a byte order mark by default
        # (Out-File -Encoding utf8), and a strict reader answers "unexpected UTF-8 BOM" to a file
        # the person just wrote with the tool at hand.
        try:
            with open(args.json_file, encoding="utf-8-sig") as handle:
                text = handle.read()
        except OSError as bad:
            if args.json_file.lstrip().startswith("{"):
                raise ValueError(
                    f"could not read the arguments: {bad}\n"
                    + i18n.t("call.json-file-inline-hint")
                ) from bad
            raise
    elif args.json_text:
        text = args.json_text
    elif args.stdin:
        text = sys.stdin.read()
    else:
        return {}
    text = text.strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as bad:
        raise ValueError(f"arguments are not valid JSON: {bad}") from bad
    if not isinstance(parsed, dict):
        raise ValueError("arguments must be a JSON object, e.g. {\"projectName\": \"SM\"}")
    return parsed


def _forward(backend, payload: dict) -> dict:
    """One JSON-RPC round trip, with transport failures turned into readable messages."""
    try:
        return backend.forward(payload)
    except urllib.error.HTTPError as http:
        if http.code == 401:
            raise ValueError(_TOKEN_HINT) from http
        raise ValueError(f"the bridge answered HTTP {http.code}") from http
    except urllib.error.URLError as url:
        raise ValueError(f"could not reach the bridge: {url.reason}") from url


def _emit(text: str) -> None:
    """Print one chunk, treating a closed pipe as the end of the job rather than a crash.

    Piping into ``head`` is the normal way to look at a big result; without this it ends in a
    BrokenPipeError traceback.
    """
    try:
        print(text)
    except BrokenPipeError:
        raise _PipeClosed from None


class _PipeClosed(Exception):
    """The consumer stopped reading - stop writing, quietly."""


def _print_result(result: dict, raw: bool) -> None:
    if raw:
        _emit(json.dumps(result, ensure_ascii=False, indent=2))
        return
    for item in result.get("content", []):
        if item.get("type", "text") == "text":
            _emit(item.get("text", ""))


def _plugins_report() -> int:
    """The `plugins` command: what is plugged in, through which entry points, or why not.

    Needs no bridge and starts none - the plugins live in the wrapper's own environment.
    A discovery failure exits with 1 and the loader's message: this command is where a
    person looks when the MCP log says plugins are unavailable.
    """
    from . import plugins
    from .server import LOCAL_TOOL_NAMES

    if plugins.disabled():
        print(f"plugins are disabled ({plugins.ENV_DISABLE} is set)")
        return 0
    try:
        tools = plugins.plugin_tools(reserved=frozenset(LOCAL_TOOL_NAMES))
    except plugins.PluginError as bad:
        print(str(bad), file=sys.stderr)
        return 1
    packages = plugins.installed()
    if not tools and not packages:
        print(f"no plugins are installed (entry-point group {plugins.TOOLS_GROUP})")
        return 0
    for package in packages:
        print(f"{package['name']} {package['version']}".rstrip())
    by_source: dict[str, list[str]] = {}
    for tool in tools:
        by_source.setdefault(tool.source, []).append(tool.name)
    for source in sorted(by_source):
        print(f"  {source}: " + ", ".join(sorted(by_source[source])))
    return 0


def _call_plugin_tool(tool, args: argparse.Namespace, backend) -> int:
    """Run one plugin tool in-process - the same dispatch the MCP server applies.

    Exit codes follow the house rule: 1 the call could not be made (bad arguments JSON),
    2 the tool was judged or ran and refused - the same distinction bridge calls get.
    """
    from . import plugins
    from .server import strip_client_metadata_arguments, unknown_arguments

    try:
        arguments = _tool_arguments(args)
    except ValueError as bad:
        print(str(bad), file=sys.stderr)
        return 1
    except OSError as bad:
        print(f"could not read the arguments: {bad}", file=sys.stderr)
        return 1
    descriptor = tool.descriptor()
    arguments = strip_client_metadata_arguments(tool.name, arguments, tools=[descriptor])
    misnamed = unknown_arguments(tool.name, arguments, tools=[descriptor])
    if misnamed:
        print(misnamed, file=sys.stderr)
        return 2
    try:
        arguments = tool.normalize_arguments(arguments)
        if plugins.wants_bridge(tool.handler):
            answer = tool.handler(arguments, bridge=backend.call_tool)
        else:
            answer = tool.handler(arguments)
    except Exception as exc:  # the tool's own refusal or failure - report, not crash
        print(f"{tool.name} failed: {exc}", file=sys.stderr)
        return 2
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False, indent=2)
    _print_result({"content": [{"type": "text", "text": text}]}, args.raw)
    return 0


def _shutdown(backend, args: argparse.Namespace) -> int:
    """Ask the bridge to stop the EDT behind it - the graceful end of a headless session.

    Deliberately never starts a backend: shutting down what is not running is a no-op, not a
    reason to launch one. Exit codes follow the house rule - 0 done (or nothing to do), 2 the
    bridge refused (a GUI EDT without --force), 1 the request could not be made.
    """
    if backend.status() is None:
        survivors = backend.headless_pids()
        if not survivors:
            print("no bridge is running in the scanned port range - nothing to shut down")
            return 0
        print(f"the bridge is silent, but its headless session is still there: {survivors}")
        return _end_headless_session(backend, args)
    try:
        answer = backend.shutdown(force=args.force)
    except urllib.error.HTTPError as http:
        if http.code == 401:
            print(_TOKEN_HINT, file=sys.stderr)
            return 1
        detail = ""
        try:
            detail = json.loads(http.read().decode("utf-8")).get("message", "")
        except (OSError, ValueError):
            pass
        if http.code == 409:
            print(detail or "the bridge refused: a GUI EDT is running - close it from its "
                            "window, or pass --force", file=sys.stderr)
            return 2
        print(detail or f"the bridge answered HTTP {http.code}", file=sys.stderr)
        return 1
    except urllib.error.URLError as url:
        print(f"could not reach the bridge: {url.reason}", file=sys.stderr)
        return 1
    print(answer.get("message", "shutting down"))
    if args.no_wait:
        return 0
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if backend.status() is None:
            print("the bridge is down")
            if not backend.headless_pids():
                return 0
            return _end_headless_session(backend, args)
        time.sleep(1)
    print("the bridge is still answering after 60 s - it may be finishing a long operation",
          file=sys.stderr)
    return 1


def _end_headless_session(backend, args: argparse.Namespace) -> int:
    """Wait the headless processes out after the port fell silent.

    A silent port is not an ended session: the CLI outlives the framework it hosted, and it keeps
    the workspace lock - the next start then fails with the lock held by a process nobody is
    looking at. So the session is reported down only when none of its processes is left.
    """
    stopped, left = backend.stop_headless(force=args.force, report=print)
    if stopped and not left:
        print("the headless session is down")
        return 0
    print("still running: " + ", ".join(str(pid) for pid in left)
          + ("" if args.force else " - pass --force to end them"), file=sys.stderr)
    return 2


#: How often wait-ready says how far the projects are while nothing changes, in seconds.
_PROGRESS_EVERY = 300


def _project_rows(status: dict) -> list[dict] | None:
    """The per-project rows of /status, or None for a bridge too old to report readiness."""
    rows = status.get("projects")
    if not isinstance(rows, list):
        return None
    return [row for row in rows if isinstance(row, dict) and isinstance(row.get("name"), str)]


def _readiness(rows: list[dict], names: list[str], *, allow_empty: bool = False) -> tuple[bool, list[dict]]:
    """Whether the projects are ready, and the state of each one waited for.

    Named projects must all be there and ready; one that is not in the workspace yet may still be
    imported, so it counts as not ready rather than as an error. Without names every open EDT
    project counts; an empty workspace counts as ready only when ``allow_empty`` is set.
    """
    by_name = {row["name"]: row for row in rows}
    if names:
        state = [{"name": name, "modelReady": bool(by_name.get(name, {}).get("modelReady")),
                  **({} if name in by_name else {"present": False})} for name in names]
        return all(item["modelReady"] for item in state), state
    state = [{"name": row["name"], "modelReady": bool(row.get("modelReady"))}
             for row in rows if row.get("dtProject", True) and row.get("open", True)]
    return (allow_empty or bool(state)) and all(item["modelReady"] for item in state), state


def _edt_alive(backend) -> bool:
    """Whether an EDT is there for the bridge to come back from: a process, not the port."""
    return backend.launched_alive() or bool(backend.headless_pids()) or bool(backend.gui_pids())


def _wait_ready(backend, args: argparse.Namespace) -> int:
    """Wait until the EDT models of the projects are loaded - the step between a start and a job.

    The bridge answers long before a big project is indexed, and a call made in between is refused
    with "no BM model". This command polls /status, which the bridge serves apart from the tools,
    so a busy model does not slow the poll down. Exit codes: 0 ready, 1 no EDT to wait for (it did
    not start, exited, or autostart is off and nothing runs), 2 the time ran out while EDT runs.
    """
    from .server import services_ready

    names = list(dict.fromkeys(args.project or []))
    allow_empty = bool(getattr(args, "allow_empty_workspace", False)
                       or getattr(backend, "allow_empty_workspace", False))
    ok, why = backend.ensure(wait=False)
    if not ok and why != "starting":
        print(f"no bridge to wait for: {why}", file=sys.stderr)
        return 1
    started = time.monotonic()
    deadline = started + args.timeout
    last, last_said = None, started
    state: list[dict] = []
    last_services_ready: bool | None = None

    def finish(code: int, reason: str | None) -> int:
        summary = {"ready": code == 0, "projects": state,
                   "waitedSeconds": round(time.monotonic() - started, 1)}
        if last_services_ready is not None:
            summary["servicesReady"] = last_services_ready
        if reason:
            summary["reason"] = reason
            print(reason, file=sys.stderr)
        _emit(json.dumps(summary, ensure_ascii=False, indent=2))
        return code

    while True:
        status = backend.status()
        if status is None:
            failure = backend.startup_failure()
            if failure:
                return finish(1, failure)
            if not _edt_alive(backend):
                return finish(1, "EDT is not running: it exited, or nothing serves the bridge port "
                                 f"{backend.port}" + (f" for workspace {backend.workspace}" if backend.workspace else ""))
        else:
            if "servicesReady" in status:
                last_services_ready = bool(status["servicesReady"])
            if not services_ready(status):
                now = time.monotonic()
                marker = ("servicesReady", False)
                if marker != last or now - last_said >= _PROGRESS_EVERY:
                    print(f"waiting for EDT core services ({round(now - started)} s)", file=sys.stderr)
                    last, last_said = marker, now
            else:
                rows = _project_rows(status)
                if rows is None:
                    return finish(1, f"the bridge {status.get('version')} does not report per-project "
                                     "readiness; update it (edt-bridge-mcp self-update)")
                ready, state = _readiness(rows, names, allow_empty=allow_empty)
                if ready:
                    return finish(0, None)
                now = time.monotonic()
                if state != last or now - last_said >= _PROGRESS_EVERY:
                    waiting = ", ".join(item["name"] + ("" if item.get("present", True) else " (not in the workspace)")
                                        for item in state if not item["modelReady"]) or "an open project"
                    print(f"waiting for {waiting} ({round(now - started)} s)", file=sys.stderr)
                    last, last_said = state, now
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            pending = [item["name"] for item in state if not item["modelReady"]]
            if pending:
                why_timeout = ", ".join(pending)
            elif last_services_ready is False:
                why_timeout = "EDT core services are not registered yet (servicesReady=false)"
            else:
                why_timeout = "the bridge did not answer"
            return finish(2, f"not ready after {args.timeout} s: {why_timeout}")
        time.sleep(min(args.interval, remaining))


def _edt_on_workspace(backend):
    """The probe workspace pack and restore use: what still holds the workspace, or None."""
    def probe(path) -> str | None:
        backend.workspace = str(path)
        if backend.status() is not None:
            return "a bridge for it answers"
        owner = backend._workspace_owner()
        if owner is not None:
            return f"EDT process {owner.get('ProcessId', 'unknown')} runs on it"
        if backend._workspace_locked():
            return "its .metadata/.lock is held"
        return None
    return probe


def _workspace_checks(backend, args: argparse.Namespace) -> int:
    from . import workspace as packing

    if bool(args.output) == bool(args.compare):
        print("pass --output to save the checks or --compare to compare with saved ones", file=sys.stderr)
        return 1
    status = backend.status()
    if status is None:
        print("no bridge serves this workspace; start EDT and run wait-ready first", file=sys.stderr)
        return 1
    rows = _project_rows(status)
    if rows is None:
        print(f"the bridge {status.get('version')} does not report per-project readiness", file=sys.stderr)
        return 1
    ready, state = _readiness(rows, list(dict.fromkeys(args.project or [])))
    if not ready:
        pending = ", ".join(item["name"] for item in state if not item["modelReady"]) or "no open EDT project"
        print(f"not ready: {pending}; run wait-ready first", file=sys.stderr)
        return 1
    snapshot = {"workspace": status.get("workspace"), "bridgeVersion": status.get("version"), "projects": {}}
    # A whole large configuration can outgrow the problem limit; --object narrows the check to the
    # objects whose checks depend on the indexed model, the way a ready workspace is usually proven.
    targets = [(item["name"], fqn) for item in state for fqn in (args.object or [None])]
    for name, fqn in targets:
        key = packing.check_key(name, fqn)
        try:
            answer = json.loads(backend.call_tool("edt_project_errors",
                                                  packing.check_arguments(name, args.wait, fqn)))
        except (RuntimeError, ValueError) as failure:
            print(f"{key}: edt_project_errors failed: {failure}", file=sys.stderr)
            return 1
        project = packing.snapshot_project(answer)
        if project["truncated"]:
            print(f"{key}: the list of problems was cut at its limit; a partial list proves nothing either "
                  "way - narrow the check with --object", file=sys.stderr)
            return 1
        if not packing.usable(project):
            print(f"{key}: the validation did not finish (complete={project['complete']}, "
                  f"settled={project['settled']}); a partial list proves nothing either way - raise --wait",
                  file=sys.stderr)
            return 1
        snapshot["projects"][key] = project
    totals = {name: project["total"] for name, project in snapshot["projects"].items()}
    if args.output:
        try:
            with open(args.output, "x", encoding="utf-8", newline="") as handle:
                json.dump(snapshot, handle, ensure_ascii=False, indent=2)
        except OSError as failure:
            print(f"could not write {args.output}: {failure}", file=sys.stderr)
            return 1
        _emit(json.dumps({"saved": args.output, "totals": totals}, ensure_ascii=False, indent=2))
        return 0
    try:
        with open(args.compare, encoding="utf-8-sig") as handle:
            before = json.load(handle)["projects"]
    except (OSError, ValueError, KeyError, TypeError) as failure:
        print(f"could not read the saved checks {args.compare}: {failure}", file=sys.stderr)
        return 1
    if not args.project:
        # Without names the saved snapshot says which projects count.
        missing = sorted(set(before) - set(snapshot["projects"]))
        if missing:
            print("not in this workspace now: " + ", ".join(missing), file=sys.stderr)
    result = packing.compare(before, snapshot["projects"])
    _emit(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["equal"]:
        print("the checks of EDT differ from the saved ones", file=sys.stderr)
    return 0 if result["equal"] else 2


def _workspace(backend, args: argparse.Namespace) -> int:
    """pack, restore or compare the checks of a workspace - see the workspace module."""
    from . import workspace as packing

    if args.action == "checks":
        return _workspace_checks(backend, args)
    if not args.archive:
        print(f"workspace {args.action} needs --archive", file=sys.stderr)
        return 1
    try:
        if args.action == "pack":
            if not backend.workspace:
                print("workspace pack needs --workspace", file=sys.stderr)
                return 1
            result = packing.pack(Path(backend.workspace), Path(args.archive), edt_running=_edt_on_workspace(backend))
        else:
            result = packing.restore(Path(args.archive), Path(args.workspace) if args.workspace else None,
                                     edt_running=_edt_on_workspace(backend))
    except (packing.WorkspaceError, OSError, ValueError) as failure:
        print(f"workspace {args.action} refused: {failure}", file=sys.stderr)
        return 1
    except tarfile.TarError as failure:
        print(f"workspace {args.action} failed: the archive cannot be read: {failure}", file=sys.stderr)
        return 1
    _emit(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _with_jar_on_disk(status: dict) -> dict:
    """The bridge's own status plus the jar lying in dropins - the code it would load next.

    A headless session that started before the jar was replaced keeps answering with the old
    version, and nothing said so: `/status` reported 0.21.0 while 0.22.0 lay in dropins, and the
    session went on believing the new tools were there. The jar is read here, in the wrapper -
    the running bridge cannot see what replaced its own file. `current` is false when the two
    differ, which is the sign to restart EDT (`edt-bridge-mcp shutdown`).
    """
    from .update import installed_jar

    found = installed_jar()
    if found is None:
        return status
    version, path = found
    live = status.get("version")
    return {**status, "jarOnDisk": {
        "version": version,
        "path": str(path),
        "current": bool(live) and version.startswith(str(live)),
    }}


def _start(backend, args: argparse.Namespace) -> int:
    """Start or attach to a headless bridge and report its /status."""
    backend.autostart = not getattr(args, "no_autostart", False)
    if getattr(args, "allow_empty_workspace", False):
        ready, why = backend.ensure(wait=True, allow_empty_workspace=True)
    else:
        ready, why = backend.ensure(wait=True)
    if not ready:
        print(f"could not start bridge: {why}", file=sys.stderr)
        return 1
    status = backend.status()
    payload = _with_jar_on_disk(status) if status is not None else {}
    payload = {**payload, "port": backend._active_port, "wrapperVersion": __version__}
    _emit(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _validate(backend, args: argparse.Namespace) -> int:
    """Run non-interactive 1cedtcli project validation with interactive-hang guards."""
    from . import headless
    from .server import jvm_options

    projects = [name for name in (args.project or []) if name]
    project_paths = [path for path in (args.project_path or []) if path]
    auto_workspace = (not backend.workspace) and bool(project_paths) and not projects
    if not backend.workspace and not auto_workspace:
        if projects:
            print("validate with --project needs --workspace or EDT_BRIDGE_WORKSPACE", file=sys.stderr)
        else:
            print("validate needs --workspace or EDT_BRIDGE_WORKSPACE", file=sys.stderr)
        return 1
    if not projects and not project_paths:
        print("validate needs at least one --project or --project-path", file=sys.stderr)
        return 1
    cli_exe = backend._find_cli()
    if cli_exe is None:
        print("1cedtcli not found - pass --edt-dir or set EDT_BRIDGE_EDT_DIR to the "
              "EDT install directory (the folder with 1cedtcli and dropins)", file=sys.stderr)
        return 1
    try:
        options = jvm_options(backend.heap, backend.vmargs)
    except ValueError as bad:
        print(str(bad), file=sys.stderr)
        return 1
    result = headless.run_validate(
        cli_exe,
        Path(backend.workspace) if backend.workspace else None,
        Path(args.output) if args.output else None,
        projects=projects or None,
        project_paths=project_paths or None,
        timeout=args.timeout,
        vmargs=options,
    )
    _emit(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("cleanupWarning"):
        print(f"warning: {result['cleanupWarning']}", file=sys.stderr)
    if result.get("error"):
        print(result["error"], file=sys.stderr)
        if result.get("hint"):
            print(f"hint: {result['hint']}", file=sys.stderr)
        return 2 if result["timedOut"] else 1
    return 0 if result["ok"] else 2


def _export(backend, args: argparse.Namespace) -> int:
    """Run non-interactive 1cedtcli project XML export with interactive-hang guards."""
    from . import headless
    from .server import jvm_options

    project = (args.project or "").strip()
    project_path = (args.project_path or "").strip()
    raw_outputs = getattr(args, "_export_out_values", None) or []
    if len(raw_outputs) > 1:
        normalized = set()
        for _flag, raw in raw_outputs:
            trimmed = (raw or "").strip()
            normalized.add(str(Path(trimmed)) if trimmed else "")
        if len(normalized) > 1:
            print("export received conflicting output paths (--out / --output / --configuration-files); "
                  "pass only one", file=sys.stderr)
            return 1
    configuration_files = (args.configuration_files or "").strip()

    if not project and not project_path:
        print("export needs --project or --project-path", file=sys.stderr)
        return 1
    if project and project_path:
        print("export accepts either --project or --project-path, not both", file=sys.stderr)
        return 1
    if not configuration_files:
        print("export needs --out (or --output / --configuration-files)", file=sys.stderr)
        return 1
    if project and not backend.workspace:
        print("export with --project needs --workspace or EDT_BRIDGE_WORKSPACE", file=sys.stderr)
        return 1
    cli_exe = backend._find_cli()
    if cli_exe is None:
        print("1cedtcli not found - pass --edt-dir or set EDT_BRIDGE_EDT_DIR to the "
              "EDT install directory (the folder with 1cedtcli and dropins)", file=sys.stderr)
        return 1
    try:
        options = jvm_options(backend.heap, backend.vmargs)
    except ValueError as bad:
        print(str(bad), file=sys.stderr)
        return 1
    try:
        result = headless.run_export(
            cli_exe,
            Path(backend.workspace) if backend.workspace else None,
            Path(configuration_files),
            project=project or None,
            project_path=project_path or None,
            timeout=args.timeout,
            vmargs=options,
        )
    except (OSError, ValueError) as bad:
        print(f"export failed: {bad}", file=sys.stderr)
        return 1
    _emit(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("cleanupWarning"):
        print(f"warning: {result['cleanupWarning']}", file=sys.stderr)
    if result.get("error"):
        print(result["error"], file=sys.stderr)
        if result.get("hint"):
            print(f"hint: {result['hint']}", file=sys.stderr)
        return 2 if result["timedOut"] else 1
    return 0 if result["ok"] else 2


def _emit_headless_result(result: dict) -> int:
    _emit(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("cleanupWarning"):
        print(f"warning: {result['cleanupWarning']}", file=sys.stderr)
    if result.get("error"):
        print(result["error"], file=sys.stderr)
        if result.get("hint"):
            print(f"hint: {result['hint']}", file=sys.stderr)
        return 2 if result["timedOut"] else 1
    return 0 if result["ok"] else 2


def _change_platform_version(backend, args: argparse.Namespace) -> int:
    """Run non-interactive 1cedtcli changePlatformVersion (EDT 2027.1+)."""
    from . import headless
    from .server import jvm_options

    project = (args.project or "").strip()
    if not backend.workspace:
        print("change-platform-version needs --workspace or EDT_BRIDGE_WORKSPACE", file=sys.stderr)
        return 1
    if not project:
        print("change-platform-version needs --project", file=sys.stderr)
        return 1
    cli_exe = backend._find_cli()
    if cli_exe is None:
        print("1cedtcli not found - pass --edt-dir or set EDT_BRIDGE_EDT_DIR to the "
              "EDT install directory (the folder with 1cedtcli and dropins)", file=sys.stderr)
        return 1
    try:
        options = jvm_options(backend.heap, backend.vmargs)
        result = headless.run_change_platform_version(
            cli_exe,
            Path(backend.workspace),
            project,
            target_version=args.target_version,
            resume=bool(args.resume),
            discard=bool(args.discard),
            strict_conversion=bool(args.strict_conversion),
            change_compatibility_mode=bool(args.change_compatibility_mode),
            use_fast_ibcmd=bool(args.use_fast_ibcmd),
            with_extensions=bool(args.with_extensions),
            extensions=args.extensions,
            timeout=args.timeout,
            vmargs=options,
        )
    except (OSError, ValueError) as bad:
        print(f"change-platform-version failed: {bad}", file=sys.stderr)
        return 1
    return _emit_headless_result(result)


def _clean_refs(backend, args: argparse.Namespace) -> int:
    """Run non-interactive 1cedtcli experimental:clean-refs (EDT 2027.1+)."""
    from . import headless
    from .server import jvm_options

    project = (args.project or "").strip()
    if not backend.workspace:
        print("clean-refs needs --workspace or EDT_BRIDGE_WORKSPACE", file=sys.stderr)
        return 1
    if not project:
        print("clean-refs needs --project", file=sys.stderr)
        return 1
    cli_exe = backend._find_cli()
    if cli_exe is None:
        print("1cedtcli not found - pass --edt-dir or set EDT_BRIDGE_EDT_DIR to the "
              "EDT install directory (the folder with 1cedtcli and dropins)", file=sys.stderr)
        return 1
    try:
        options = jvm_options(backend.heap, backend.vmargs)
        result = headless.run_clean_refs(
            cli_exe,
            Path(backend.workspace),
            project,
            apply=bool(args.apply),
            verbose=bool(args.verbose),
            clean_spreadsheets=bool(args.clean_spreadsheets),
            timeout=args.timeout,
            vmargs=options,
        )
    except (OSError, ValueError) as bad:
        print(f"clean-refs failed: {bad}", file=sys.stderr)
        return 1
    return _emit_headless_result(result)


def _fix_form_ids(backend, args: argparse.Namespace) -> int:
    """Run non-interactive 1cedtcli fix-form-element-ids (EDT 2027.1+)."""
    from . import headless
    from .server import jvm_options

    project = (args.project or "").strip()
    project_path = (args.project_path or "").strip()
    if not project and not project_path:
        print("fix-form-ids needs --project or --project-path", file=sys.stderr)
        return 1
    if project and project_path:
        print("fix-form-ids accepts either --project or --project-path, not both", file=sys.stderr)
        return 1
    if project and not backend.workspace:
        print("fix-form-ids with --project needs --workspace or EDT_BRIDGE_WORKSPACE", file=sys.stderr)
        return 1
    cli_exe = backend._find_cli()
    if cli_exe is None:
        print("1cedtcli not found - pass --edt-dir or set EDT_BRIDGE_EDT_DIR to the "
              "EDT install directory (the folder with 1cedtcli and dropins)", file=sys.stderr)
        return 1
    try:
        options = jvm_options(backend.heap, backend.vmargs)
        result = headless.run_fix_form_ids(
            cli_exe,
            Path(backend.workspace) if backend.workspace else None,
            project=project or None,
            project_path=project_path or None,
            timeout=args.timeout,
            vmargs=options,
        )
    except (OSError, ValueError) as bad:
        print(f"fix-form-ids failed: {bad}", file=sys.stderr)
        return 1
    return _emit_headless_result(result)


def run(command: str, argv: list[str]) -> int:
    try:
        return _run(command, argv)
    except _PipeClosed:
        # Downstream (head, less, a script) stopped reading. Detach stdout so the interpreter does
        # not retry the flush at shutdown and print the traceback we just avoided.
        try:
            sys.stdout.close()
        except BrokenPipeError:
            pass
        return 0


def _find_bridge_for_project(backend, project_dir: Path) -> dict | None:
    """Return the /status row of a running bridge that already knows `project_dir`, or None."""
    path_key = getattr(backend, "_path_key", lambda p: str(Path(p).resolve()).casefold())
    target_key = path_key(str(project_dir))
    try:
        rows = backend.status_all()
    except (ValueError, OSError):
        return None
    saved_active = getattr(backend, "_active_port", None)
    saved_confirmed = getattr(backend, "_confirmed_port", None)
    try:
        for row in rows:
            if row.get("state") != "bridge":
                continue
            for item in row.get("projects") or ():
                loc = item.get("location") if isinstance(item, dict) else None
                if isinstance(loc, str) and loc and path_key(loc) == target_key:
                    return row
            backend._active_port = row["port"]
            backend._confirmed_port = row["port"]
            try:
                answer = _forward(backend, {
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "edt_projects", "arguments": {}},
                })
            except ValueError:
                continue
            result = answer.get("result") if isinstance(answer, dict) else None
            if not isinstance(result, dict) or result.get("isError"):
                continue
            for part in result.get("content") or ():
                if not isinstance(part, dict) or part.get("type", "text") != "text":
                    continue
                try:
                    payload = json.loads(part.get("text") or "{}")
                except ValueError:
                    continue
                for proj in payload.get("projects") or ():
                    loc = proj.get("location") if isinstance(proj, dict) else None
                    if isinstance(loc, str) and loc and path_key(loc) == target_key:
                        return row
    finally:
        if saved_active is not None:
            backend._active_port = saved_active
        backend._confirmed_port = saved_confirmed
    return None


def _teardown_ephemeral_bridge(backend, temp_ws: Path) -> None:
    """Gracefully shut down a temporary ephemeral bridge and remove its workspace."""
    with contextlib.suppress(urllib.error.URLError, urllib.error.HTTPError, OSError, RuntimeError):
        backend.shutdown(force=True)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if backend.status() is None:
            break
        time.sleep(0.25)
    with contextlib.suppress(OSError, RuntimeError):
        if backend.headless_pids():
            backend.stop_headless(force=True)
    clear_port = getattr(backend, "_clear_workspace_port", None)
    if callable(clear_port):
        with contextlib.suppress(OSError):
            clear_port()
    shutil.rmtree(temp_ws, ignore_errors=True)


def _start_ephemeral_project_bridge(backend, project_dir: Path) -> tuple[bool, str | None, Path | None]:
    """Start an isolated temporary bridge, import `project_dir`, and wait until its model is ready."""
    if (project_dir / ".project").is_file():
        import_args = {"path": str(project_dir), "mode": "existing", "apply": True}
    elif (project_dir / "Configuration.xml").is_file():
        import_args = {"path": str(project_dir), "mode": "configuration", "name": project_dir.name, "apply": True}
    else:
        return False, f"--project-path {project_dir} has neither .project nor Configuration.xml", None

    temp_ws = Path(tempfile.mkdtemp(prefix="edt-bridge-ephemeral-ws-"))
    try:
        backend.workspace = str(temp_ws)
        backend.port_auto = True
        backend._port_explicit = False
        backend.autostart = True
        backend.allow_empty_workspace = True
        backend._confirmed_port = None
        choose_port = getattr(backend, "_choose_free_port", None)
        if callable(choose_port):
            chosen = choose_port()
            backend.port = chosen
            backend._active_port = chosen
        ready, why = backend.ensure(wait=True, allow_empty_workspace=True)
        if not ready:
            _teardown_ephemeral_bridge(backend, temp_ws)
            return False, f"could not start ephemeral bridge: {why}", None

        answer = _forward(backend, {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "edt_import_project", "arguments": import_args},
        })
        if "error" in answer:
            err = answer["error"]
            _teardown_ephemeral_bridge(backend, temp_ws)
            return False, f"edt_import_project error {err.get('code')}: {err.get('message')}", None
        result = answer.get("result") or {}
        text = "\n".join(
            part.get("text", "") for part in result.get("content", [])
            if isinstance(part, dict) and part.get("type", "text") == "text"
        ).strip()
        if result.get("isError"):
            _teardown_ephemeral_bridge(backend, temp_ws)
            return False, f"edt_import_project failed: {text or 'unknown error'}", None
        imported_name: str | None = None
        if text:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    if parsed.get("ok") is False:
                        _teardown_ephemeral_bridge(backend, temp_ws)
                        return False, f"edt_import_project refused: {parsed.get('message') or text}", None
                    if isinstance(parsed.get("name"), str) and parsed["name"]:
                        imported_name = parsed["name"]
            except ValueError:
                pass

        deadline = time.monotonic() + max(1, int(getattr(backend, "start_timeout", 360)))
        names = [imported_name] if imported_name else []
        while True:
            status = backend.status()
            if status is not None:
                rows = _project_rows(status)
                if rows is None:
                    break
                model_ready, _ = _readiness(rows, names, allow_empty=False)
                if model_ready:
                    break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _teardown_ephemeral_bridge(backend, temp_ws)
                return False, f"ephemeral project {imported_name or project_dir.name} did not become ready in time", None
            time.sleep(min(0.5, remaining))
        return True, None, temp_ws
    except Exception as exc:
        _teardown_ephemeral_bridge(backend, temp_ws)
        return False, f"ephemeral bridge setup failed: {exc}", None
    except BaseException:
        _teardown_ephemeral_bridge(backend, temp_ws)
        raise


def _run_semantic(args: argparse.Namespace) -> int:
    """Offline semantic index, search and explicit model download without EDT."""
    from . import semantic_embed, semantic_tools

    if args.action == "download-model":
        dest = Path(args.model_dir) if args.model_dir else None
        try:
            report = semantic_embed.download_default_model(
                dest,
                base_url=args.base_url,
                progress=lambda line: print(line, file=sys.stderr),
            )
        except Exception as exc:
            print(f"model download failed: {exc}", file=sys.stderr)
            return 1
        _emit(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    payload: dict = {"scope": args.scope}
    if args.project_path:
        payload["projectPaths"] = args.project_path
    if args.feature_path:
        payload["featurePaths"] = args.feature_path
    if args.doc_path:
        payload["docPaths"] = args.doc_path

    if args.action == "search":
        if not args.query:
            print("semantic search requires --query TEXT", file=sys.stderr)
            return 1
        payload.update({
            "query": args.query,
            "mode": args.mode,
            "source": args.source,
            "visibility": args.visibility,
            "limit": args.limit,
        })
        report = semantic_tools.run_search(payload)
    else:
        payload["action"] = args.action
        if args.action in ("build", "reindex"):
            if args.no_embed:
                payload["embed"] = False
            if args.audit:
                payload["audit"] = True
            if args.embed_metadata:
                payload["embedMetadata"] = True
        if args.action == "clear" and args.clear_vectors:
            payload["clearVectors"] = True
        report = semantic_tools.run_index(
            payload,
            on_stage=lambda stage: print(f"[semantic] {stage}", file=sys.stderr),
        )

    _emit(json.dumps(report, ensure_ascii=False, indent=2))
    if report.get("ok") is False:
        if report.get("error"):
            print(report["error"], file=sys.stderr)
        return 2
    return 0


def _run(command: str, argv: list[str]) -> int:
    args = _parse(command, argv)

    if command == "plugins":
        return _plugins_report()

    if command in ("check", "run-update"):
        from . import platform_cli
        result = platform_cli.run_check(args) if command == "check" else platform_cli.run_update(args)
        _emit(json.dumps(result, ensure_ascii=False, indent=2))
        if not result["ok"] and result.get("error"):
            print(result["error"], file=sys.stderr)
        if result["ok"]:
            return 0
        return 1 if result.get("stage") in ("validation", "discovery") else 2

    if command == "semantic":
        return _run_semantic(args)

    if command in ("test-form", "unit-tests"):
        if command == "test-form":
            from . import native_form as native
        else:
            from . import native_unit as native
        result = native.run(args)
        _emit(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else (1 if result["stage"] == "validation" else 2)

    from . import toolsets
    from .server import EMPTY_WORKSPACE_TOOLS, LOCAL_TOOLS, Backend, apply_connection_options, load_plugin_tools
    apply_connection_options(args)
    backend = Backend()

    plugin_tools, plugin_error = ({}, None)
    selection = toolsets.Selection()
    if command in ("call", "tools"):
        plugin_tools, plugin_error = load_plugin_tools()
        if plugin_error:
            print(f"plugins are unavailable: {plugin_error}", file=sys.stderr)
        # The shell commands show and run what an MCP client is shown and may run.
        selection = toolsets.active()
        if selection.problem:
            print(selection.problem, file=sys.stderr)
            return 1

    arguments = None
    if command == "call" and args.tool == toolsets.HELP_TOOL:
        # The bridge describes its own tools. A tool served by the wrapper or a plugin is
        # described here, without a bridge - the MCP server answers the same call the same way.
        try:
            arguments = _tool_arguments(args)
        except ValueError as bad:
            print(str(bad), file=sys.stderr)
            return 1
        except OSError as bad:
            print(f"could not read the arguments: {bad}", file=sys.stderr)
            return 1
        try:
            wanted, brief = toolsets.help_options(arguments)
        except ValueError as bad:
            print(f"{toolsets.HELP_TOOL}: {bad}", file=sys.stderr)
            return 2
        served = list(LOCAL_TOOLS) + [plugin_tools[name].descriptor() for name in sorted(plugin_tools)]
        described = next((tool for tool in served if tool["name"] == wanted), None)
        if described is not None:
            _print_result({"content": [{"type": "text",
                                        "text": toolsets.describe(described, selection, brief=brief)}]}, args.raw)
            return 0
        if wanted is None:
            from .catalog import bridge_tools

            local_names = {tool["name"] for tool in served}
            descriptors = [tool for tool in bridge_tools() if tool["name"] not in local_names] + served
            _print_result({"content": [{"type": "text", "text": toolsets.list_help(descriptors, selection)}]}, args.raw)
            return 0

    if command == "call" and args.tool in ("edt_semantic_search", "edt_semantic_index", "edt_semantic_audit"):
        from . import semantic_tools

        descriptors = {
            semantic_tools.SEARCH_NAME: semantic_tools.SEARCH_DESCRIPTOR,
            semantic_tools.INDEX_NAME: semantic_tools.INDEX_DESCRIPTOR,
            semantic_tools.AUDIT_NAME: semantic_tools.AUDIT_DESCRIPTOR,
        }
        descriptor = descriptors[args.tool]
        if not selection.shows(descriptor):
            print(selection.refusal(descriptor), file=sys.stderr)
            return 2
        try:
            if arguments is None:
                arguments = _tool_arguments(args)
        except (ValueError, OSError) as bad:
            print(str(bad), file=sys.stderr)
            return 1
        from .server import strip_client_metadata_arguments, unknown_arguments
        arguments = strip_client_metadata_arguments(args.tool, arguments)
        misnamed = unknown_arguments(args.tool, arguments)
        if misnamed:
            print(misnamed, file=sys.stderr)
            return 2
        if args.tool == semantic_tools.SEARCH_NAME:
            report = semantic_tools.run_search(arguments)
        elif args.tool == semantic_tools.INDEX_NAME:
            report = semantic_tools.run_index(arguments)
        else:
            report = semantic_tools.run_audit(arguments)
        _print_result(
            {
                "content": [{"type": "text", "text": json.dumps(report, ensure_ascii=False, indent=2)}],
                "isError": report.get("ok") is False,
            },
            args.raw,
        )
        return 2 if report.get("ok") is False else 0

    if command == "call" and args.tool in plugin_tools:
        descriptor = plugin_tools[args.tool].descriptor()
        if not selection.shows(descriptor):
            print(selection.refusal(descriptor), file=sys.stderr)
            return 2
        # A plugin tool runs in the wrapper and needs no EDT - calling one must not
        # spend minutes starting a headless session. The backend still travels along:
        # a handler declaring `bridge` may enrich its answer from a bridge that is
        # ALREADY up (and degrades itself when none is).
        return _call_plugin_tool(plugin_tools[args.tool], args, backend)

    if command == "doctor":
        from . import doctor

        report = doctor.diagnose(backend)
        _emit(json.dumps(report, ensure_ascii=False, indent=2))
        if report["elevatedConsole"]:
            print("this console runs as administrator: start EDT from a console without "
                  "administrator rights", file=sys.stderr)
        for problem in report["problems"]:
            print(problem, file=sys.stderr)
        for note in report["notes"]:
            print("note: " + note, file=sys.stderr)
        return 1 if report["problems"] else 0

    if command == "status":
        if args.ports is not None and not args.all_bridges:
            print("--ports requires --all", file=sys.stderr)
            return 1
        if args.all_bridges:
            try:
                rows = backend.status_all(args.ports)
            except ValueError as invalid:
                print(str(invalid), file=sys.stderr)
                return 1
            from .update import installed_jar, plugin_version_gap
            bridges = []
            for row in rows:
                if row["state"] != "bridge":
                    continue
                row = {**row, "wrapperVersion": __version__}
                gap = plugin_version_gap(row.get("version"))
                if gap:
                    print(f"port {row['port']}: {gap}", file=sys.stderr)
                install = row.get("edtInstall")
                found = installed_jar(Path(install) / "dropins") if install else None
                if found:
                    version, path = found
                    row = {**row, "jarOnDisk": {"version": version, "path": str(path),
                            "current": bool(row.get("version")) and version.startswith(str(row["version"]))}}
                bridges.append(row)
            _emit(json.dumps({"bridges": bridges,
                  "unavailable": [r for r in rows if r["state"] == "unavailable"],
                  "otherServices": [r for r in rows if r["state"] not in ("bridge", "unavailable")]},
                  ensure_ascii=False, indent=2))
            return 0 if bridges else 1
        status = backend.status()
        if status is None:
            print("no bridge is running in the scanned port range - edt-bridge-mcp doctor "
                  "checks what keeps it down", file=sys.stderr)
            return 1
        status = {**_with_jar_on_disk(status), "wrapperVersion": __version__}
        _emit(json.dumps(status, ensure_ascii=False, indent=2))
        jar = status.get("jarOnDisk")
        if jar and not jar["current"]:
            # A false flag inside a long json is easy to read past; the sentence is not.
            print(f"the jar in dropins is {jar['version']}, the bridge answering is "
                  f"{status.get('version')} - restart EDT (edt-bridge-mcp shutdown) to load it",
                  file=sys.stderr)
        return 0

    if command == "start":
        return _start(backend, args)

    if command == "shutdown":
        return _shutdown(backend, args)

    if command == "wait-ready":
        return _wait_ready(backend, args)

    if command == "workspace":
        return _workspace(backend, args)

    if command == "validate":
        return _validate(backend, args)

    if command == "export":
        return _export(backend, args)

    if command == "change-platform-version":
        return _change_platform_version(backend, args)

    if command == "clean-refs":
        return _clean_refs(backend, args)

    if command == "fix-form-ids":
        return _fix_form_ids(backend, args)

    if command == "gui":
        # Never starts a backend on the way: the point of the command is to END the headless
        # session, and autostart would race the GUI for the workspace lock.
        ok, lines = backend.open_gui(force=args.force, timeout=args.timeout)
        for line in lines:
            print(line, file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1

    ephemeral_ws: Path | None = None
    if command == "call" and getattr(args, "ephemeral", False) and not getattr(args, "project_path", None):
        print("--ephemeral requires --project-path", file=sys.stderr)
        return 1
    if command == "call" and getattr(args, "project_path", None):
        if getattr(args, "workspace", None):
            print("--project-path cannot be combined with --workspace", file=sys.stderr)
            return 1
        if getattr(args, "ephemeral", False) and getattr(args, "no_autostart", False):
            print("--ephemeral cannot be combined with --no-autostart", file=sys.stderr)
            return 1
        project_dir = Path(args.project_path).resolve()
        if not project_dir.is_dir():
            print(f"--project-path directory does not exist: {project_dir}", file=sys.stderr)
            return 1
        matched = None if getattr(args, "ephemeral", False) else _find_bridge_for_project(backend, project_dir)
        if matched is not None:
            backend._active_port = matched["port"]
            backend._confirmed_port = matched["port"]
            backend.workspace = matched.get("workspace")
        else:
            if not getattr(args, "ephemeral", False) and not backend.autostart:
                print(
                    f"no running bridge knows project {project_dir} and autostart is disabled; "
                    "start a bridge with this project or pass --ephemeral to run in a temporary workspace",
                    file=sys.stderr,
                )
                return 1
            ok, why, ephemeral_ws = _start_ephemeral_project_bridge(backend, project_dir)
            if not ok:
                print(why, file=sys.stderr)
                return 1

    try:
        if ephemeral_ws is None:
            allow_empty = (
                bool(getattr(args, "allow_empty_workspace", False))
                or (command == "call" and args.tool in EMPTY_WORKSPACE_TOOLS)
            )
            if allow_empty:
                ready, why = backend.ensure(wait=True, allow_empty_workspace=True)
            else:
                ready, why = backend.ensure(wait=True)
            if not ready:
                detail = f"no bridge to call: {why}"
                hint_fn = getattr(backend, "start_hint", None)
                if callable(hint_fn):
                    sep = " " if detail.endswith(".") else ". "
                    detail = f"{detail}{sep}{hint_fn()}"
                if command == "call":
                    from .server import offline_tool_hint

                    hint = offline_tool_hint(args.tool, plugin_tools, selection)
                    if hint:
                        detail = f"{detail} {hint}"
                print(detail, file=sys.stderr)
                return 1

        if command == "call" and args.tool == "edt_form_render":
            # Drawn here, as in the MCP server: the bridge gives the layout, the wrapper the picture.
            from . import form_render

            try:
                if arguments is None:
                    arguments = _tool_arguments(args)
                from .server import strip_client_metadata_arguments

                arguments = strip_client_metadata_arguments(args.tool, arguments)
                report = form_render.run(arguments, lambda name, a: _forward(backend, {
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": a}}))
            except (form_render.RenderError, ValueError) as bad:
                print(f"edt_form_render: {bad}", file=sys.stderr)
                return 2
            except OSError as bad:
                print(f"edt_form_render failed: {bad}", file=sys.stderr)
                return 1
            _print_result({"content": [{"type": "text", "text": json.dumps(report, ensure_ascii=False, indent=2)}]},
                          args.raw)
            return 0

        try:
            if command == "tools":
                answer = _forward(backend, {"jsonrpc": "2.0", "id": 1, "method": "tools/list",
                                            "params": {}})
            else:
                from .server import _enhance_bridge_reply, normalize_bridge_arguments

                if arguments is None:  # already read for edt_tool_help; stdin is read once
                    arguments = _tool_arguments(args)
                arguments, arg_error = normalize_bridge_arguments(args.tool, arguments)
                if arg_error is not None:
                    print(arg_error, file=sys.stderr)
                    return 2
                answer = _forward(backend, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                            "params": {"name": args.tool, "arguments": arguments}})
                _enhance_bridge_reply(args.tool, arguments, answer)
        except ValueError as bad:
            print(str(bad), file=sys.stderr)
            return 1
        except OSError as bad:
            print(f"could not read the arguments: {bad}", file=sys.stderr)
            return 1

        if "error" in answer:
            error = answer["error"]
            print(f"bridge error {error.get('code')}: {error.get('message')}", file=sys.stderr)
            return 1
        result = answer.get("result", {})

        if command == "tools":
            served = result.get("tools", [])
            names = {tool.get("name") for tool in served}
            served = served + [plugin_tools[name].descriptor()
                               for name in sorted(plugin_tools) if name not in names]
            served = [tool for tool in served if selection.shows(tool)]
            if args.raw:
                _emit(json.dumps(dict(result, tools=served), ensure_ascii=False, indent=2))
            else:
                for tool in served:
                    _emit(tool.get("name", ""))
            return 0

        if args.tool == toolsets.HELP_TOOL:
            # The bridge judged the name against its own tools only.
            toolsets.add_wrapper_names(
                result, arguments.get("tool"),
                [tool["name"] for tool in LOCAL_TOOLS] + sorted(plugin_tools))
            toolsets.agree_with_selection(result, selection)
        _print_result(result, args.raw)
        # A tool that reports isError has run and failed - worth a distinct code so scripts can tell it
        # apart from "the call never happened".
        return 2 if result.get("isError") else 0
    finally:
        if ephemeral_ws is not None:
            _teardown_ephemeral_bridge(backend, ephemeral_ws)
