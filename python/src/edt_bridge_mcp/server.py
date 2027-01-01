"""stdio MCP front-end for the edt-bridge 1C:EDT plugin.

The Java plugin serves plain JSON-RPC over HTTP on 127.0.0.1:8770 - but an MCP client
configured with an HTTP URL simply loses the server whenever EDT is not running. This
wrapper is what the client talks to instead (stdio, install via pipx):

- if the bridge port is alive (a GUI EDT or a headless one), every request is forwarded;
- if not, it starts a detached supervisor that keeps 1cedtcli stdin open, captures a
  bounded output tail and reports early exits, then forwards once EDT is ready;
- `initialize` / `tools/list` never block a client session: while the backend is starting,
  `tools/list` returns the packaged catalog for this wrapper version, plus local tools.
  Once EDT starts, the live bridge supplies its current descriptors.

Configuration (CLI flags override the environment):
    EDT_BRIDGE_PORT           bridge port (default 8770)
    EDT_BRIDGE_TOKEN          write-tools token, forwarded as Authorization: Bearer
    EDT_BRIDGE_WORKSPACE      EDT workspace path - required for the headless auto-start
    EDT_BRIDGE_EDT_DIR        EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted
    EDT_BRIDGE_START_TIMEOUT  seconds to wait for a starting backend (default 360)
    EDT_BRIDGE_AUTOSTART      set to 0/false to never launch anything (proxy-only)
    EDT_BRIDGE_HEAP           maximum JVM heap of an auto-started EDT, e.g. 4096m or 6g (-Xmx)
    EDT_BRIDGE_VMARGS         further JVM options of an auto-started EDT, e.g. -XX:+ExitOnOutOfMemoryError
    EDT_BRIDGE_TOOLSET        tool sets to list and run (processor, report, extension); empty - all tools
    EDT_BRIDGE_WRITE_PROJECTS projects the tools may change, separated by commas (the write scope)
    EDT_BRIDGE_READ_PROJECTS  projects the tools may only read
    EDT_BRIDGE_OUTPUT_DIR     directory the files the tools write must go to

Registration in Claude Code:
    claude mcp add edt-bridge -- edt-bridge-mcp --workspace <path-to-edt-workspace>
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import hashlib
import http.client
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from . import __version__
from . import cli, form_render, form_run, headless, i18n, job_events, jobs, plugins, scope, semantic_tools, toolsets, unit_run

PROTOCOL_FALLBACK = "2024-11-05"

_WINDOWS = os.name == "nt"


def _console_encoding() -> str:
    """The codepage console tools answer in - the OEM one on Windows, not UTF-8."""
    if not _WINDOWS:
        return "utf-8"
    try:
        import ctypes

        return f"cp{ctypes.windll.kernel32.GetOEMCP()}"
    except Exception:  # no ctypes, or a stub kernel32 - the fields we read are ASCII anyway
        return "cp437"


_CONSOLE_ENCODING = _console_encoding()
#: Process images of an EDT installation. The GUI workbench is one process; a headless session
#: is two - the CLI launcher and the runtime it spawns - and both have to go before the GUI can
#: take the workspace.
GUI_IMAGE = "1cedt.exe" if _WINDOWS else "1cedt"
CLI_IMAGE = "1cedtcli.exe" if _WINDOWS else "1cedtcli"
RUNTIME_IMAGE = "1cedtc.exe" if _WINDOWS else "1cedtc"
HEADLESS_IMAGES = (CLI_IMAGE, RUNTIME_IMAGE)
#: The switch the CLI passes to the runtime it spawns. On Linux that runtime is the workbench
#: binary itself (1cedt), so this switch is the only thing telling it apart from a GUI EDT.
CONSOLE_SWITCH = "-console"
#: How long to wait for the workbench WINDOW after the process is up. The window is what a
#: person is waiting for, but a large workspace loads for minutes - waiting that out would hang
#: the command, so a miss is reported and the next run brings the window forward.
WINDOW_WAIT = int(os.environ.get("EDT_BRIDGE_WINDOW_WAIT", "90"))
#: How long a port probe waits for the TCP handshake. A bridge on the loopback is answered by the
#: kernel at once, even while EDT itself is busy, so the limit only matters for a port nobody
#: listens on. Linux and macOS refuse such a port immediately; Windows retries the SYN and reports
#: the refusal after about two seconds, which made one scan of the default 21 ports take ~42 s.
PROBE_CONNECT_TIMEOUT = 0.5
#: How long /status may take on a port that accepted the connection. The bridge answers it on a pool
#: of its own, but under several heavy calls an answer can still come later.
STATUS_TIMEOUT = 3
#: Tight budgets for `status --all` so a hung socket or stale registry never stalls the command.
STATUS_ALL_CONNECT_TIMEOUT = 0.4
STATUS_ALL_HTTP_TIMEOUT = 1.5
STATUS_ALL_TIMEOUT = 4.0
#: Timeout for quick OS process/socket lookups (`netstat`, `tasklist`, `ss`, `lsof`, `ps`).
SUBPROCESS_PROBE_TIMEOUT = 2
_REGISTRY_MAX_BYTES = 16384
_REGISTRY_MAX_FILES = 256
#: How long a bridge this wrapper has not talked to yet gets to answer /status once its port is
#: open and the first probe ran out. A bridge it has talked to is not asked again: the call is
#: forwarded and waits its turn there. A port that stays silent this long is not taken for a
#: bridge, since the workspace check needs the answer.
BUSY_STATUS_TIMEOUT = 20
#: How long the port of a bridge this wrapper has talked to is retried before it counts as closed.
#: A server whose queue of new connections is full under a burst of calls refuses them (Windows) or
#: drops them (Linux) for a moment, while a stopped bridge refuses every one.
CONFIRMED_CONNECT_SECONDS = 5


def force_utf8_streams() -> None:
    """Pin the standard streams to UTF-8 - MCP stdio frames are UTF-8 by spec.

    Without this, Windows opens them with the ANSI code page and a single character the
    code page cannot represent (e.g. the "→" in a tool description, under cp1251) aborts
    the whole frame - `tools/list` then fails and the client registers no tools at all.
    Input and diagnostics replace undecodable bytes rather than raise: a mangled request
    line is already handled as non-JSON, and a log message must never kill the process.
    """
    for stream, errors in ((sys.stdin, "replace"), (sys.stdout, None), (sys.stderr, "replace")):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:  # not a TextIOWrapper (redirected in tests, embedded host)
            continue
        if errors is None:
            reconfigure(encoding="utf-8")
        else:
            reconfigure(encoding="utf-8", errors=errors)


def log(message: str) -> None:
    """Diagnostics go to stderr - stdout carries only JSON-RPC frames."""
    print(f"[edt-bridge-mcp] {message}", file=sys.stderr, flush=True)


_SS_USER = re.compile(r'"([^"]+)",pid=(\d+)')
_SS_PID = re.compile(r'\bpid=(\d+)')


def _process_name(pid: int) -> str | None:
    """Best-effort executable name for a running PID on Windows or POSIX; None when unavailable."""
    if pid <= 0:
        return None
    if _WINDOWS:
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.QueryFullProcessImageNameW.argtypes = [
                wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
            ]
            kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
            handle = kernel32.OpenProcess(0x1000, False, pid)
            if handle:
                try:
                    size = wintypes.DWORD(1024)
                    buf = ctypes.create_unicode_buffer(size.value)
                    if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)) and buf.value:
                        return Path(buf.value).name
                finally:
                    kernel32.CloseHandle(handle)
        except Exception:
            pass
        try:
            raw = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True, timeout=SUBPROCESS_PROBE_TIMEOUT, check=False,
                stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
            ).stdout
            text = raw.decode(_CONSOLE_ENCODING, errors="replace")
            for line in text.splitlines():
                line = line.strip()
                if line.startswith('"'):
                    first = line.split('","', 1)[0].strip('"')
                    if first and not first.upper().startswith("INFO:"):
                        return first
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        return None
    try:
        comm = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8", errors="replace").strip()
        if comm:
            return comm
    except OSError:
        pass
    try:
        raw_out = subprocess.run(
            ["ps", "-p", str(pid), "-o", "comm="],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=SUBPROCESS_PROBE_TIMEOUT, check=False, stdin=subprocess.DEVNULL,
        ).stdout
        out = raw_out.strip()
        if out:
            return Path(out).name
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def _parse_windows_netstat(text: str, port: int) -> int | None:
    """PID of the TCP listener on `port` from `netstat -ano -p TCP` output, preferring loopback."""
    suffix = f":{port}"
    fallback: int | None = None
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP":
            continue
        local, foreign, state, pid_text = parts[1], parts[2], parts[3], parts[-1]
        if not local.endswith(suffix) or not pid_text.isdigit():
            continue
        if state.upper() != "LISTENING" and foreign not in ("0.0.0.0:0", "[::]:0"):
            continue
        pid = int(pid_text)
        if pid <= 0:
            continue
        if local.startswith(("127.0.0.1:", "[::1]:")):
            return pid
        if fallback is None:
            fallback = pid
    return fallback


def _parse_posix_ss(text: str, port: int) -> tuple[int, str | None] | None:
    """(pid, name) of the TCP listener on `port` from `ss -tlnp` output."""
    suffix = f":{port}"
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5 or not any(part.endswith(suffix) for part in parts[:5]):
            continue
        match = _SS_USER.search(line)
        if match:
            return int(match.group(2)), match.group(1)
        pid_match = _SS_PID.search(line)
        if pid_match:
            return int(pid_match.group(1)), None
    return None


def _parse_posix_lsof(text: str) -> tuple[int, str | None] | None:
    """(pid, name) from `lsof -nP -iTCP:<port> -sTCP:LISTEN -F pc` output."""
    pid: int | None = None
    name: str | None = None
    for line in text.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            if pid is not None:
                return pid, name
            pid = int(line[1:])
        elif line.startswith("c") and pid is not None and name is None:
            name = line[1:].strip() or None
    return (pid, name) if pid is not None else None


def port_listener(port: int) -> tuple[int, str | None] | None:
    """Identify the process listening on TCP `port` as (pid, name), or None when unknown."""
    if _WINDOWS:
        try:
            raw = subprocess.run(
                ["netstat", "-ano", "-p", "TCP"],
                capture_output=True, timeout=SUBPROCESS_PROBE_TIMEOUT, check=False,
                stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
            ).stdout
            pid = _parse_windows_netstat(raw.decode(_CONSOLE_ENCODING, errors="replace"), port)
            return (pid, _process_name(pid)) if pid is not None else None
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
    for command, parser in (
        (["ss", "-tlnp", f"sport = :{port}"], lambda out: _parse_posix_ss(out, port)),
        (["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-F", "pc"], _parse_posix_lsof),
    ):
        try:
            out = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=SUBPROCESS_PROBE_TIMEOUT, check=False, stdin=subprocess.DEVNULL,
            ).stdout
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        found = parser(out)
        if found is not None:
            pid, name = found
            return pid, (name or _process_name(pid))
    return None


def write_headless_batch(path: Path, cli: Path, workspace: Path, token: str = "",
                         allow_evaluate: str = "", port: int | None = None) -> Path:
    """Write the legacy Windows headless batch recipe, and return its path.

    A batch file wants CRLF, so the lines are joined with it. The `newline=""` beside the
    encoding is the other half of that, and it was missing: `write_text` opens in TEXT mode and
    translates every "\\n" it is handed into the platform's ending, so on Windows each of these
    CRLFs went to disk as "\\r\\r\\n". The stray CR sat in every line of the file for as long as
    the auto-start existed.

    Writing lives in a function of its own so a test can read the bytes back. The shape of the
    text is the point of it: the keepalive pipe feeds 1cedtcli one command and then holds its
    stdin open, which is what keeps the headless session alive.
    """
    lines = ["@echo off"]
    if port is not None:
        lines.append(f'set "EDT_BRIDGE_PORT={port}"')
    if token:
        lines.append(f'set "EDT_BRIDGE_TOKEN={token}"')
    if allow_evaluate.strip():
        lines.append(f'set "EDT_BRIDGE_ALLOW_EVALUATE={allow_evaluate.strip()}"')
    vmargs = f" -vmargs -Dedt.bridge.port={port}" if port is not None else ""
    lines.append(
        f'(echo version& ping -n 999999 127.0.0.1 >nul) | "{cli}" -data "{workspace}" -nl en_US{vmargs}'
    )
    path.write_text("\r\n".join(lines) + "\r\n", encoding="ascii", newline="")
    return path


#: A heap size for -Xmx: a number with k, m or g. The JVM reads a bare number as bytes, so 4096 would
#: ask for 4 KiB and stop the start with a message that names neither the setting nor the unit.
_HEAP = re.compile(r"[1-9][0-9]*[kKmMgG]")


def jvm_options(heap: str | None, vmargs: str | None) -> list[str]:
    """The JVM options of an auto-started EDT, after the bridge port; ValueError explains a refusal.

    The CLI passes them after -vmargs, behind the options of the installation's ini file, and the
    JVM takes the last -Xmx it is given - so the heap set here replaces the installation's one.
    On Windows the options are split the way a command line is, and a backslash stays a backslash:
    a path such as -Xlog:gc:file=C:\\logs\\gc.log must reach the JVM unchanged.
    """
    options = []
    if heap:
        if not _HEAP.fullmatch(heap):
            raise ValueError(f"EDT_BRIDGE_HEAP={heap!r} is not a heap size; use a number with k, m or g, "
                             "e.g. 4096m or 6g")
        options.append("-Xmx" + heap)
    if vmargs and vmargs.strip():
        try:
            parts = shlex.split(vmargs, posix=not _WINDOWS)
        except ValueError as bad:
            raise ValueError(f"EDT_BRIDGE_VMARGS cannot be split into options: {bad}") from None
        if _WINDOWS:
            parts = [part[1:-1] if len(part) > 1 and part[0] == part[-1] == '"' else part for part in parts]
        for part in parts:
            if not part.startswith("-"):
                raise ValueError(f"EDT_BRIDGE_VMARGS: {part!r} is not a JVM option; every option starts with -")
            if part.startswith("-Dedt.bridge.port="):
                raise ValueError("EDT_BRIDGE_VMARGS must not set the bridge port; use EDT_BRIDGE_PORT or --port")
        options += parts
    return options


def request_failure(error: Exception) -> str:
    if isinstance(error, urllib.error.HTTPError) and error.code == 401:
        return cli._TOKEN_HINT
    return str(error)


#: What EDT writes to the workspace log when the bridge plugin cannot load. EDT itself starts all
#: the same, so nothing exits: without reading the log, the wrapper only sees a silent port.
_UNREADABLE_JAR = re.compile(r"FileNotFoundException: (\S[^\r\n]*?io\.github\.keyfire\.edtbridge_"
                             r"[^\s\\/]*?\.jar) \(([^\r\n)]+)\)")
_UNRESOLVED_PLUGIN = re.compile(r"Could not resolve module: io\.github\.keyfire\.edtbridge\b[^\r\n]*")
_CONSOLE_PROMPT = b"1C:EDT>"


def _jar_problem(jar: Path, reason: str) -> str:
    message = f"EDT cannot read the plugin jar {jar} ({reason})"
    if _WINDOWS:
        message += f'. Run icacls "{jar}" /reset as administrator, then retry'
    return message


def _unreadable_jar(jar: Path) -> str | None:
    """Why a headless EDT started by this wrapper could not read ``jar``; None when it can.

    EDT runs as the user of the wrapper that starts it, so what the wrapper cannot open, EDT
    cannot either. Checked before the start, the cause is named at once: otherwise EDT comes up
    without the bridge and the wrapper waits out the whole start timeout on a silent port."""
    try:
        with open(jar, "rb"):
            return None
    except OSError as error:
        return _jar_problem(jar, error.strerror or str(error))


#: Tools that operate on an empty workspace (no projects open yet), so autostart readiness
#: requires only a live /status response with core EDT services ready rather than open projects.
EMPTY_WORKSPACE_TOOLS = frozenset({"edt_import_project"})


def services_ready(status: dict | None) -> bool:
    """Whether a /status payload reports core EDT OSGi services as ready.

    Older bridges do not emit ``servicesReady``; omitting the field stays compatible and counts
    as ready so older plugins keep working unchanged. An explicit ``False`` means Equinox DS has
    not finished registering ``IBmModelManager`` yet.
    """
    if not isinstance(status, dict):
        return False
    value = status.get("servicesReady")
    return True if value is None else bool(value)


class Backend:
    """The HTTP side: probe / start / wait for the Java bridge, and forward requests."""

    def __init__(self) -> None:
        raw_port = (os.environ.get("EDT_BRIDGE_PORT") or "").strip()
        self.port_auto = raw_port.lower() == "auto"
        self._port_explicit = bool(raw_port) and not self.port_auto
        self.port = 8770 if not self._port_explicit else int(raw_port)
        self.token = (os.environ.get("EDT_BRIDGE_TOKEN") or "").strip() or None
        self.workspace = (os.environ.get("EDT_BRIDGE_WORKSPACE") or "").strip() or None
        self.edt_dir = (os.environ.get("EDT_BRIDGE_EDT_DIR") or "").strip() or None
        self.start_timeout = int(os.environ.get("EDT_BRIDGE_START_TIMEOUT", "360"))
        autostart = (os.environ.get("EDT_BRIDGE_AUTOSTART") or "1").strip().lower()
        self.autostart = autostart not in ("0", "false", "no")
        allow_empty = (os.environ.get("EDT_BRIDGE_ALLOW_EMPTY_WORKSPACE") or "0").strip().lower()
        self.allow_empty_workspace = allow_empty in ("1", "true", "yes")
        self.scan_range = int(os.environ.get("EDT_BRIDGE_PORT_SCAN", "20"))
        self.heap = (os.environ.get("EDT_BRIDGE_HEAP") or "").strip() or None
        self.vmargs = (os.environ.get("EDT_BRIDGE_VMARGS") or "").strip() or None
        self._active_port = self.port  # the port the live bridge was last found on
        self._confirmed_port = None  # the port whose bridge answered this wrapper, workspace checked
        self._other = set()  # ports whose last answer was not the bridge of this workspace
        self._other_http: dict[int, int] = {}  # last HTTP error status seen on a port in _other
        self._local = threading.local()  # why the last is_up() of this thread did not take a held port
        self._start_lock = threading.Lock()
        self._starting = False
        self._headless_process = None
        self._headless_dir: Path | None = None
        self._headless_state = None
        self._headless_output = None
        self._log_offset = None  # where the workspace log stood when this wrapper started EDT
        self._plugin_version_noted = False

    @property
    def _can_auto_port(self) -> bool:
        """Whether this backend may discover, adopt or auto-select another port for its workspace."""
        return self.port_auto or (not self._port_explicit and self.port == 8770)

    # -- workspace port registry -----------------------------------------

    def _workspace_port_file(self, workspace: str | None = None) -> Path | None:
        target = workspace or self.workspace
        if not target:
            return None
        key = hashlib.sha256(self._path_key(target).encode("utf-8")).hexdigest()[:16]
        return Path(tempfile.gettempdir()) / f"edtbridge-{key}.port.json"

    def _read_workspace_port(self) -> int | None:
        path = self._workspace_port_file()
        if path is None or not self.workspace:
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        port = data.get("port")
        recorded_ws = data.get("workspace")
        if (type(port) is not int or not 1 <= port <= 65535
                or not isinstance(recorded_ws, str)
                or self._path_key(recorded_ws) != self._path_key(self.workspace)):
            return None
        return port

    def _record_workspace_port(self, port: int, workspace: str | None = None) -> None:
        target = workspace or self.workspace
        path = self._workspace_port_file(target)
        if path is None or not 1 <= port <= 65535:
            return
        payload = json.dumps({"workspace": target, "port": port}, ensure_ascii=False)
        staged = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            staged.write_text(payload, encoding="utf-8", newline="")
            staged.replace(path)
        except OSError:
            with contextlib.suppress(OSError):
                staged.unlink(missing_ok=True)

    def _clear_workspace_port(self) -> None:
        path = self._workspace_port_file()
        if path is not None:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)

    @staticmethod
    def _registered_ports() -> list[int]:
        ports: list[int] = []
        try:
            candidates = Path(tempfile.gettempdir()).glob("edtbridge-*.port.json")
        except OSError:
            return ports
        seen = 0
        for path in candidates:
            seen += 1
            if seen > _REGISTRY_MAX_FILES:
                break
            try:
                if not path.is_file() or path.stat().st_size > _REGISTRY_MAX_BYTES:
                    continue
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, UnicodeError):
                continue
            port = data.get("port") if isinstance(data, dict) else None
            if type(port) is int and 1 <= port <= 65535:
                ports.append(port)
        return sorted(set(ports))

    # -- probing ---------------------------------------------------------

    def _listening(self, port: int, timeout: float = PROBE_CONNECT_TIMEOUT) -> bool:
        """Whether anything accepts a connection on the port, within PROBE_CONNECT_TIMEOUT.

        urlopen has one timeout for connecting and reading, and a refused connection on
        Windows does not wait for it: the refusal itself takes two seconds there. A plain
        connect with a short limit answers the common case - nothing listens - first.
        """
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=timeout):
                return True
        except OSError:
            return False

    def _is_port_free(self, port: int) -> bool:
        """Whether `port` on loopback is currently free to bind for a new headless bridge."""
        if port in self._other:
            return False
        if self._listening(port, timeout=0.2):
            return False
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False

    def _choose_free_port(self) -> int:
        """Pick the first free loopback port in the discovery window, falling back to an OS port."""
        span = max(self.scan_range, 20)
        start = self.port if 1 <= self.port <= 65535 else 8770
        for candidate in range(start, min(65535, start + span) + 1):
            if self._is_port_free(candidate):
                return candidate
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            return probe.getsockname()[1]

    def _status_request(self, port: int) -> str | urllib.request.Request:
        url = f"http://127.0.0.1:{port}/status"
        if self.token:
            return urllib.request.Request(url, headers={"Authorization": "Bearer " + self.token})
        return url

    def _status_on(self, port: int, timeout: float | None = None) -> dict | None:
        """The /status of the port, or None. A port that answers, but not with the status of a
        bridge, is noted in _other; one that only lets the request run out is not."""
        if not self._listening(port):
            self._other.discard(port)
            self._other_http.pop(port, None)
            return None
        try:
            with urllib.request.urlopen(
                self._status_request(port), timeout=timeout or STATUS_TIMEOUT
            ) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                self._other_http.pop(port, None)
                return data
        except urllib.error.HTTPError as error:
            self._other.add(port)
            self._other_http[port] = error.code
            with contextlib.suppress(Exception):
                error.close()
            return None
        except ValueError:
            self._other.add(port)
            self._other_http.pop(port, None)
            return None
        except (OSError, http.client.HTTPException):
            return None

    def _probe_ports(self, ports: list[int]) -> tuple[int, dict] | None:
        if not ports:
            return None

        def probe(port: int, answer: Future) -> None:
            if not answer.set_running_or_notify_cancel():
                return
            try:
                answer.set_result(self._target_status(port))
            except BaseException as exc:
                answer.set_exception(exc)

        answers = []
        try:
            for port in ports:
                answer = Future()
                answers.append(answer)
                # Executor workers are joined at Python exit even after shutdown(wait=False).
                # An unused network probe must not hold a short-lived CLI open.
                threading.Thread(target=probe, args=(port, answer), daemon=True,
                                 name=f"edt-bridge-probe-{port}").start()
            for port, answer in zip(ports, answers):
                s = answer.result()
                if s is not None:
                    return port, s
        finally:
            for answer in answers:
                answer.cancel()
        return None

    def status(self) -> dict | None:
        """The bridge /status payload, or None when no bridge is up in the scan range.

        The Java server binds the configured port or the next free one (a second EDT instance),
        so probe the configured port, then scan upward; the port that answers is remembered and
        used for forwarding. When `--workspace` is set without an explicit port (or with
        `--port auto`), also look up the workspace's recorded port and running EDT processes so a
        bridge on any port is found automatically."""
        s = self._target_status(self._active_port)
        if s is not None:
            self._confirmed_port = self._active_port
            if self.workspace:
                self._record_workspace_port(self._active_port)
            self._note_plugin_version(s)
            return s
        others: list[int] = []
        if self.workspace and self._can_auto_port:
            recorded = self._read_workspace_port()
            if recorded is not None and recorded != self._active_port:
                others.append(recorded)
        for port in range(self.port, min(65535, self.port + self.scan_range) + 1):
            if port != self._active_port and port not in others:
                others.append(port)
        found = self._probe_ports(others)
        if found is None and self.workspace and self._can_auto_port:
            already = {self._active_port, *others}
            extra = [port for port in self._workspace_process_ports() if port not in already]
            found = self._probe_ports(extra)
        if found is not None:
            port, s = found
            self._active_port = port
            self._confirmed_port = port
            if self.workspace:
                self._record_workspace_port(port)
            self._note_plugin_version(s)
            return s
        return None

    def _note_plugin_version(self, status: dict) -> None:
        """Say once per process when the plugin answering is not on this wrapper's version."""
        if self._plugin_version_noted:
            return
        self._plugin_version_noted = True
        from . import update

        gap = update.plugin_version_gap(status.get("version"))
        if gap:
            log(gap)

    def status_all(self, ports: list[int] | None = None, *, timeout: float | None = None) -> list[dict]:
        """Inspect every target without changing forwarding state, filtering workspaces, or starting EDT.

        Uses daemon worker threads and an overall wall-clock deadline so a hung socket, slow-trickle
        peer, or stale registry entry can neither stall the command nor hold interpreter exit open.
        """
        optional_ports: set[int] = set()
        if ports is not None:
            targets = sorted(set(ports))
        else:
            base = set(range(self.port, min(65535, self.port + self.scan_range) + 1))
            extra = [port for port in self._registered_ports() if port not in base]
            optional_ports = set(extra[: max(0, 128 - len(base))])
            targets = sorted(base | optional_ports)
        if len(targets) > 128 or any(not 1 <= port <= 65535 for port in targets):
            raise ValueError("status --all accepts up to 128 ports in the range 1..65535")
        if not targets:
            return []

        effective_timeout = STATUS_ALL_TIMEOUT if timeout is None else float(timeout)
        deadline = time.monotonic() + max(0.1, effective_timeout)
        results: dict[int, dict] = {}
        connected: set[int] = set()
        lock = threading.Lock()
        done = threading.Condition(lock)
        remaining = [len(targets)]
        gate = threading.BoundedSemaphore(min(32, len(targets)))

        def probe(port: int) -> None:
            acquired = gate.acquire(timeout=max(0.0, deadline - time.monotonic()))
            if not acquired:
                with done:
                    remaining[0] -= 1
                    if remaining[0] == 0:
                        done.notify_all()
                return
            try:
                def mark_connected() -> None:
                    with lock:
                        connected.add(port)

                snapshot = self._status_snapshot(port, deadline=deadline, on_connected=mark_connected)
                with done:
                    results[port] = snapshot
                    remaining[0] -= 1
                    if remaining[0] == 0:
                        done.notify_all()
            except Exception:
                with done:
                    results.setdefault(port, {"port": port, "state": "unresponsive"})
                    remaining[0] -= 1
                    if remaining[0] == 0:
                        done.notify_all()
            finally:
                gate.release()

        for port in targets:
            threading.Thread(
                target=probe, args=(port,), daemon=True, name=f"edt-bridge-status-{port}"
            ).start()

        with done:
            while remaining[0] > 0:
                wait_for = deadline - time.monotonic()
                if wait_for <= 0:
                    break
                done.wait(timeout=wait_for)
            completed = dict(results)
            was_connected = set(connected)

        rows: list[dict] = []
        for port in targets:
            row = completed.get(port)
            if row is not None:
                if port in optional_ports and row.get("state") == "unavailable":
                    continue
                rows.append(row)
            elif port not in optional_ports or port in was_connected:
                rows.append({"port": port, "state": "unresponsive"})
        return rows

    def _status_snapshot(
        self,
        port: int,
        *,
        deadline: float | None = None,
        on_connected=None,
    ) -> dict:
        row = {"port": port}
        now = time.monotonic()
        remaining = STATUS_ALL_HTTP_TIMEOUT if deadline is None else (deadline - now)
        if remaining <= 0:
            return {**row, "state": "unresponsive"}
        connect_timeout = min(STATUS_ALL_CONNECT_TIMEOUT, remaining)
        if not self._listening(port, timeout=connect_timeout):
            return {**row, "state": "unavailable"}
        if on_connected is not None:
            on_connected()
        now = time.monotonic()
        http_timeout = STATUS_ALL_HTTP_TIMEOUT if deadline is None else min(STATUS_ALL_HTTP_TIMEOUT, deadline - now)
        if http_timeout <= 0:
            return {**row, "state": "unresponsive"}
        try:
            with urllib.request.urlopen(self._status_request(port), timeout=http_timeout) as response:
                raw = response.read(1 << 20)
            try:
                status = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeError):
                return {**row, "state": "foreign_http"}
            if (not isinstance(status, dict) or status.get("name") != "edt-bridge"
                    or not isinstance(status.get("version"), str)
                    or not isinstance(status.get("workspace"), str)):
                return {**row, "state": "foreign_http"}
            row = {**status, "port": port, "state": "bridge"}
            if "projects" not in row:
                # Old bridges expose only open project names on /status. Unknown is not ready.
                row["projects"] = [{"name": name, "modelReady": None}
                                   for name in status.get("openProjects", [])]
                row["modelStatusHint"] = "This bridge does not report per-project model readiness"
            row.setdefault("edtVersion", None)
            row.setdefault("bridgeBundleVersion", None)
            return row
        except urllib.error.HTTPError as error:
            code = error.code
            with contextlib.suppress(Exception):
                error.close()
            return {**row, "state": "http_error", "httpStatus": code}
        except http.client.HTTPException:
            return {**row, "state": "non_http"}
        except (OSError, ValueError):
            return {**row, "state": "unresponsive"}

    def _target_status(self, port: int, timeout: float | None = None) -> dict | None:
        status = self._status_on(port, timeout) if timeout else self._status_on(port)
        if status is None:
            return None
        if self.workspace:
            actual = status.get("workspace") if isinstance(status, dict) else None
            if not actual or self._path_key(actual) != self._path_key(self.workspace):
                self._other.add(port)
                return None
        self._other.discard(port)
        self._other_http.pop(port, None)
        return status

    @staticmethod
    def _path_key(path: str) -> str:
        return os.path.normcase(os.path.realpath(os.path.expanduser(path)))

    def _port_listener(self, port: int) -> tuple[int, str | None] | None:
        return port_listener(port)

    def _cli_command(self, *subcommand: str, port: int | None = None) -> str:
        """Format a safe diagnostic/control CLI command for this target (never includes tokens)."""
        command = ["edt-bridge-mcp", *subcommand, "--port", str(self._active_port if port is None else port)]
        if self.workspace:
            command += ["--workspace", self.workspace]
        if self.edt_dir:
            command += ["--edt-dir", self.edt_dir]
        return subprocess.list2cmdline(command) if _WINDOWS else shlex.join(command)

    def _diagnostic_commands(self, port: int) -> str:
        check_cmd = self._cli_command("status", "--all", port=port)
        doctor_cmd = self._cli_command("doctor", port=port)
        stop_cmd = self._cli_command("shutdown", "--force", port=port)
        return f"Check with `{check_cmd}` or `{doctor_cmd}`; stop a stuck headless bridge with `{stop_cmd}`"

    @staticmethod
    def _format_holder(holder: tuple[int, str | None] | None) -> str:
        if holder is None:
            return ""
        pid, name = holder
        return f"PID {pid} ({name})" if name else f"PID {pid}"

    def _port_down_detail(self, port: int) -> tuple[str, bool]:
        """Human-readable status of `port` when no bridge answered, plus whether anything is bound."""
        occupied = port in self._other or self._listening(port)
        if not occupied:
            return f"Nothing is listening on 127.0.0.1:{port}", False
        holder = self._port_listener(port)
        code = self._other_http.get(port)
        if holder is not None:
            detail = (f"Port 127.0.0.1:{port} is held by {self._format_holder(holder)}, "
                      "which did not answer as the bridge of this workspace")
            if code is not None:
                auth_hint = "; check EDT_BRIDGE_TOKEN" if code in (401, 403) else ""
                detail += f" (/status returned HTTP {code}{auth_hint})"
            return detail, True
        if code in (401, 403):
            return (f"Something is listening on 127.0.0.1:{port}, "
                    f"but /status returned HTTP {code} (check EDT_BRIDGE_TOKEN)"), True
        if code is not None:
            return (f"Something is listening on 127.0.0.1:{port}, "
                    f"but /status returned HTTP {code} and did not answer as the bridge of this workspace"), True
        return (f"Something is listening on 127.0.0.1:{port}, "
                "but it did not answer as the bridge of this workspace"), True

    def _down_diagnostic(self) -> str:
        port = self._active_port
        detail, occupied = self._port_down_detail(port)
        bypass = (". To avoid a held port or GUI EDT workspace, launch an isolated bridge with "
                  "`--port auto --workspace <scratch>` or use `edt-bridge-mcp validate` / `1cedtcli`"
                  if occupied else "")
        return (
            "bridge is not running and autostart is disabled (EDT_BRIDGE_AUTOSTART=0). "
            f"{detail}. {self._diagnostic_commands(port)}{bypass}"
        )

    def start_hint(self) -> str:
        command = ["edt-bridge-mcp", "call", "edt_projects", "--workspace",
                   self.workspace or "<workspace>", "--port", str(self.port)]
        if self.edt_dir:
            command += ["--edt-dir", self.edt_dir]
        formatted = subprocess.list2cmdline(command) if _WINDOWS else shlex.join(command)
        return (
            "Start EDT with the bridge plugin, or run " + formatted
            + " with EDT_BRIDGE_AUTOSTART=1 in its environment. "
            + "Pass tool arguments to `edt-bridge-mcp call <tool>` via `--json '{...}'`, "
            + "`--json-file <path>`, or `--stdin` (there is no `--args` flag). "
            + "If the default port or workspace is held by GUI EDT, launch an isolated bridge on a free port with "
            + "`--port auto --workspace <scratch>`, or run offline checks via `edt-bridge-mcp validate` / `1cedtcli`. "
            + "For a token-protected bridge, set EDT_BRIDGE_TOKEN to the token in EDT preferences."
        )

    def is_ready(self, *, allow_empty_workspace: bool = False) -> bool:
        """Ready = server up, core EDT services registered (when reported), and at least one open
        project (or an empty workspace when explicitly allowed)."""
        if allow_empty_workspace or self.allow_empty_workspace:
            return self.is_up() and self._services_ready_now()
        s = self.status()
        return bool(s and services_ready(s) and s.get("openProjects"))

    def is_up(self) -> bool:
        """A bridge answered /status, or it is busy: see _busy."""
        self._local.why = None
        self._local.status = None
        s = self.status()
        if s is not None:
            self._local.status = s
            return True
        return self._busy()

    def _services_ready_now(self) -> bool:
        """Whether the /status observed by the last is_up() on this thread reported servicesReady."""
        last = getattr(self._local, "status", None)
        return True if last is None else services_ready(last)

    def _busy(self) -> bool:
        """Whether the bridge is there but slow to answer /status or to accept a connection.

        A port whose last answer was not the bridge of this workspace never counts. The port of a
        bridge this wrapper has talked to counts while it accepts connections, and the call waits
        its turn there. Another port gets BUSY_STATUS_TIMEOUT to answer /status, so the workspace
        check still applies and a program that only holds the port is not used.
        """
        port = self._active_port
        if port in self._other:
            return False
        if port == self._confirmed_port:
            return self._accepts(port)
        if not self._listening(port):
            return False
        if (s := self._target_status(port, BUSY_STATUS_TIMEOUT)) is not None:
            self._confirmed_port = port
            self._local.status = s
            return True
        if port not in self._other:
            holder = self._port_listener(port)
            who = f" (held by {self._format_holder(holder)})" if holder is not None else ""
            self._local.why = (
                f"port {port} accepts connections{who}, but /status gave no answer in {BUSY_STATUS_TIMEOUT} s, "
                "so it is not known to be the bridge of this workspace: EDT may be busy, or another "
                f"program holds the port. Retry the call, isolate on a free port with "
                "`--port auto --workspace <scratch>`, or use `edt-bridge-mcp validate` / `1cedtcli`. "
                f"{self._diagnostic_commands(port)}")
        return False

    def _accepts(self, port: int) -> bool:
        """Whether the port takes a connection within CONFIRMED_CONNECT_SECONDS, trying again after
        a refused or dropped one."""
        deadline = time.monotonic() + CONFIRMED_CONNECT_SECONDS
        while True:
            if self._listening(port, timeout=max(0.1, min(1.5, deadline - time.monotonic()))):
                return True
            if time.monotonic() + 0.2 >= deadline:
                return False
            time.sleep(0.2)

    def _why_not_up(self) -> str | None:
        """Why the last is_up() of this thread did not take a port that accepts connections."""
        return getattr(self._local, "why", None)

    # -- forwarding ------------------------------------------------------

    def forward(self, payload: dict, *, timeout: float | None = None) -> dict:
        """POST one JSON-RPC message to the live bridge (the port status() found)."""
        data = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(
            f"http://127.0.0.1:{self._active_port}/mcp", data=data, headers=headers, method="POST"
        )
        if timeout is None:
            timeout = 600
            params = payload.get("params") or {}
            arguments = params.get("arguments") or {}
            if (payload.get("method") == "tools/call"
                    and params.get("name") == "edt_project_errors"
                    and (arguments.get("refresh") is True or arguments.get("baseline") in ("save", "compare"))):
                wait = arguments.get("waitSeconds", 120)
                if type(wait) is int and 1 <= wait <= 600:
                    timeout += wait
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def call_tool(self, name: str, arguments: dict) -> str:
        """One tools/call to the live bridge; the text of its result.

        The `bridge` callable handed to plugin handlers (see plugins.Tool).
        Deliberately never starts an EDT: a plugin tool answers fast by
        contract, and a headless start takes minutes - the caller degrades
        with this error's message instead, and the bridge tool called
        directly keeps its usual autostart.
        """
        if not self.is_up():
            why = self._why_not_up()
            if why is None:
                port = self._active_port
                detail, _ = self._port_down_detail(port)
                why = f"no EDT bridge is running. {detail}. {self._diagnostic_commands(port)}. " + self.start_hint()
            raise RuntimeError(why)
        try:
            arguments = strip_client_metadata_arguments(name, arguments)
            answer = self.forward({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                   "params": {"name": name, "arguments": arguments}})
            _enhance_bridge_reply(name, arguments, answer)
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"the bridge did not answer: {request_failure(exc)}") from exc
        error = answer.get("error")
        if error is not None:
            message = error.get("message") if isinstance(error, dict) else None
            raise RuntimeError(str(message or error))
        result = answer.get("result") or {}
        parts = [part.get("text", "") for part in result.get("content") or []
                 if isinstance(part, dict)]
        text = "\n".join(part for part in parts if part)
        if result.get("isError"):
            raise RuntimeError(text or f"{name} reported an error without a message")
        return text

    def shutdown(self, force: bool = False) -> dict:
        """POST /shutdown to the live bridge - the graceful stop of the EDT behind it.

        The bridge refuses (HTTP 409) when a GUI workbench is running and force is not set,
        so a script cannot close somebody's window by accident. HTTP errors propagate to the
        caller, which turns them into readable messages and exit codes."""
        data = json.dumps({"force": bool(force)}).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(
            f"http://127.0.0.1:{self._active_port}/shutdown", data=data, headers=headers,
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))

    # -- headless auto-start --------------------------------------------

    def ensure(self, wait: bool, *, allow_empty_workspace: bool = False) -> tuple[bool, str]:
        """Make sure a backend is reachable.

        wait=True blocks until ready (or timeout); wait=False only kicks off a background
        start. When `allow_empty_workspace` is set (either here or on the backend), a live
        `/status` response with `servicesReady` not False counts as ready even with no open
        projects. Returns (ready, message) - message explains a False.
        """
        accept_empty = allow_empty_workspace or self.allow_empty_workspace
        if self.is_up():
            if self._services_ready_now():
                return True, "up"
            if not wait:
                return False, "starting"
            return self._wait_until_ready(accept_empty=accept_empty)
        if not self.autostart:
            return False, (self._why_not_up() or self._down_diagnostic())
        with self._start_lock:
            if self._starting:
                failure = self._startup_failure()
                if failure:
                    self._starting = False
                    return False, failure
            if not self._starting:
                if not self.launched_alive():
                    self._headless_process = None
                    self._cleanup_headless_dir()
                    self._log_offset = None
                ok, msg = self._launch_headless()
                if not ok:
                    return False, msg
                # Another wrapper can exit at any point. Recheck ownership on the next call.
                self._starting = self._headless_process is not None
        if not wait:
            return False, "starting"
        return self._wait_until_ready(accept_empty=accept_empty)

    def _wait_until_ready(self, *, accept_empty: bool) -> tuple[bool, str]:
        deadline = time.monotonic() + self.start_timeout
        while True:
            with self._start_lock:
                failure = self._startup_failure()
                if not failure and (failure := self._plugin_failure()):
                    failure += self._stop_launched()
                if failure:
                    self._starting = False
                    return False, failure
            ready_now = (self.is_up() and self._services_ready_now()) if accept_empty else self.is_ready()
            if ready_now:
                self._starting = False
                return True, "started"
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(1, remaining))
        return False, self._not_ready()

    def _not_ready(self) -> str:
        """Why the start timed out, as far as can be told. The advice to wait suits only a bridge
        that answers and is still loading its projects: a port that never opened while the EDT
        console already answered means the plugin is not running, and waiting will not help."""
        waited = f"headless EDT did not become ready in {self.start_timeout}s"
        if self.is_up():
            if not self._services_ready_now():
                return (waited + " (the bridge answered /status, but EDT core services are not "
                        "registered yet: servicesReady=false - retry, or raise EDT_BRIDGE_START_TIMEOUT)")
            return (waited + " (first model load of a big workspace can take longer – retry, or "
                    "raise EDT_BRIDGE_START_TIMEOUT)")
        process = self._headless_process
        kept = ""
        if process is not None and process.poll() is None:
            kept = (f" The headless EDT keeps running and holds the workspace (supervisor pid "
                    f"{process.pid}): the next call waits for it again, and "
                    "edt-bridge-mcp shutdown --force stops it.")
        if self._console_answered():
            log_file = Path(self.workspace) / ".metadata" / ".log"
            return (f"{waited}: EDT itself started (its console answered), but the bridge port "
                    f"{self.port} never opened, so the edt-bridge plugin is not running - see "
                    f"{log_file}.{kept}")
        return (f"{waited}: the bridge port {self.port} has not opened yet - retry, or raise "
                f"EDT_BRIDGE_START_TIMEOUT.{kept}")

    def _console_answered(self) -> bool:
        try:
            return _CONSOLE_PROMPT in self._headless_output.read_bytes()
        except (AttributeError, OSError):
            return False

    def _plugin_failure(self) -> str | None:
        """Why the bridge plugin did not load, read from the workspace log since this wrapper
        started EDT; None while nothing says so."""
        if self._log_offset is None or not self.workspace:
            return None
        log_file = Path(self.workspace) / ".metadata" / ".log"
        try:
            with open(log_file, "rb") as handle:
                size = handle.seek(0, os.SEEK_END)
                handle.seek(self._log_offset if self._log_offset <= size else 0)
                text = handle.read().decode("utf-8", errors="replace")
        except OSError:
            return None
        if match := _UNREADABLE_JAR.search(text):
            return "the edt-bridge plugin did not load: " + _jar_problem(Path(match[1]), match[2])
        if match := _UNRESOLVED_PLUGIN.search(text):
            return f"the edt-bridge plugin did not load: {match[0].strip()} (see {log_file})"
        return None

    def _stop_launched(self) -> str:
        """Stop the headless EDT this wrapper started and say so. Ending the supervisor closes
        the stdin of 1cedtcli, and the CLI exits on its own."""
        process = self._headless_process
        if process is None or process.poll() is not None:
            return ""
        process.terminate()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            return (f". Stopping the headless EDT (supervisor pid {process.pid}) did not finish - "
                    "stop it with edt-bridge-mcp shutdown --force")
        return (". The wrapper stopped the headless EDT it had started without the bridge; the "
                "workspace is released as that EDT exits")

    def startup_failure(self) -> str | None:
        """Why the headless EDT this process launched has exited, or None while it runs or if none was."""
        return self._startup_failure()

    def launched_alive(self) -> bool:
        """Whether this process launched a headless EDT whose supervisor is still running."""
        return self._headless_process is not None and self._headless_process.poll() is None

    def _startup_failure(self) -> str | None:
        """Read the supervised CLI exit, not the lifetime of its stdin feeder."""
        if self._headless_process is None:
            return None
        # Poll first: an exited supervisor has already published its final child status.
        code = self._headless_process.poll()
        state = {}
        try:
            state = json.loads(self._headless_state.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if "exitCode" in state:
            message = f"headless EDT exited with exit code {state['exitCode']} before becoming ready"
        elif state.get("error"):
            message = f"failed to launch 1cedtcli: {state['error']}"
        elif code is not None:
            message = f"headless EDT supervisor exited with exit code {code} before becoming ready"
        else:
            return None
        try:
            tail = self._headless_output.read_bytes()[-16384:].decode("utf-8", errors="replace").strip()
        except OSError:
            tail = ""
        return message + (f"\nLast EDT output:\n{tail}" if tail else "")

    def gui_pids(self) -> list[int]:
        """The GUI workbench, never a headless runtime that runs the same 1cedt binary.

        With a workspace or an installation configured, only the workbench on it: another EDT
        on the machine is somebody else's, and open_gui must neither raise nor count it.
        """
        return [process["ProcessId"] for process in self._edt_processes()
                if self._process_matches(process, GUI_IMAGE) and not self._is_console_runtime(process)]

    def headless_pids(self) -> list[int]:
        """Every process of THIS bridge's headless session - the CLI, the runtime and, outside
        Windows, what they spawned.

        Matched the way _process_matches matches - workspace, installation, port - and never by
        image name alone: several EDTs on one machine are a supported setup, and a name-only
        search let shutdown --force for one bridge kill the EDT of another. The workspace is the
        key that holds the halves together: the runtime does not always carry the port, but it
        always carries the -data of the CLI that started it.
        """
        processes = self._edt_processes()
        clis = [process for process in processes
                if self._process_matches(process, CLI_IMAGE, match_port=True)]
        if self.workspace:
            workspaces = {self._path_key(self.workspace)}
        else:
            workspaces = {key for process in clis if (key := self._workspace_key(process))}
        pids = {process["ProcessId"] for process in clis}
        for process in processes:
            runtime = (self._process_matches(process, RUNTIME_IMAGE)
                       or (self._process_matches(process, GUI_IMAGE) and self._is_console_runtime(process)))
            # Without a workspace and without a live CLI (it already exited) the port is all
            # that is left to recognize an orphaned runtime by.
            if runtime and (self._workspace_key(process) in workspaces if workspaces
                            else self._port_matches(process)):
                pids.add(process["ProcessId"])
        if not _WINDOWS:
            # taskkill /T takes the whole tree on Windows; SIGKILL takes one process, and the
            # JVM a Linux launcher spawned outlived it holding the workspace lock.
            for _ in range(8):  # depth cap - a pid loop must not spin
                children = {process["ProcessId"] for process in processes
                            if process.get("ParentProcessId") in pids} - pids
                if not children:
                    break
                pids |= children
        return sorted(pids)

    def _gui_edt_running(self) -> bool:
        """True when a GUI EDT (1cedt) process exists - we then refuse to launch headless
        (the GUI holds the workspace lock; the user likely just lacks the plugin there)."""
        return bool(self.gui_pids())

    def _edt_processes(self) -> list[dict]:
        """Read executable and arguments together; process names alone do not identify a workspace."""
        try:
            if _WINDOWS:
                query = ("[Console]::OutputEncoding = [Text.UTF8Encoding]::new(); "
                         "Get-CimInstance Win32_Process | Where-Object { "
                         "$_.Name -in @('1cedt.exe','1cedtcli.exe','1cedtc.exe') } | "
                         "Select-Object ProcessId,Name,ExecutablePath,CommandLine | ConvertTo-Json -Compress")
                raw = subprocess.run(["powershell", "-NoProfile", "-Command", query],
                                     capture_output=True, timeout=30, check=False,
                                     stdin=subprocess.DEVNULL).stdout
                rows = json.loads(raw.decode("utf-8", errors="replace") or "[]")
                return rows if isinstance(rows, list) else [rows]
            out = subprocess.run(["ps", "-eo", "pid=,ppid=,args="], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=15, check=False,
                                 stdin=subprocess.DEVNULL).stdout
            return [{"ProcessId": int(pid), "ParentProcessId": int(parent), "CommandLine": command}
                    for line in out.splitlines() if len(parts := line.strip().split(None, 2)) == 3
                    for pid, parent, command in [parts] if pid.isdigit() and parent.isdigit()]
        except (OSError, ValueError, subprocess.SubprocessError):
            return []

    @staticmethod
    def _args(process: dict) -> list[str]:
        command = process.get("CommandLine") or ""
        try:
            return ([part.strip('"') for part in re.findall(r'"[^"]*"|\S+', command)]
                    if _WINDOWS else shlex.split(command))
        except ValueError:
            return []

    def _workspace_key(self, process: dict) -> str | None:
        args = self._args(process)
        try:
            return self._path_key(args[args.index("-data") + 1])
        except (ValueError, IndexError):
            return None

    def _is_console_runtime(self, process: dict) -> bool:
        return CONSOLE_SWITCH in self._args(process)

    def _process_port(self, process: dict) -> int | None:
        for arg in self._args(process):
            if arg.startswith("-Dedt.bridge.port="):
                raw = arg.split("=", 1)[1].strip()
                if raw.isdigit():
                    port = int(raw)
                    if 1 <= port <= 65535:
                        return port
                return None
        return None

    def _workspace_process_ports(self) -> list[int]:
        if not self.workspace:
            return []
        wanted = self._path_key(self.workspace)
        found: list[int] = []
        for process in self._edt_processes():
            if self._workspace_key(process) != wanted:
                continue
            port = self._process_port(process)
            if port is not None and port not in found:
                found.append(port)
        return found

    def _port_matches(self, process: dict) -> bool:
        port_arg = next((arg.split("=", 1)[1] for arg in self._args(process)
                         if arg.startswith("-Dedt.bridge.port=")), "8770")
        return port_arg == str(self.port)

    def _process_matches(self, process: dict, image: str, match_port: bool = False,
                         match_install: bool = True) -> bool:
        args = self._args(process)
        if not args:
            return False
        executable = process.get("ExecutablePath") or args[0]
        if Path(executable).name.lower() != image.lower():
            return False
        if (match_install and self.edt_dir
                and self._path_key(str(Path(executable).parent)) != self._path_key(self.edt_dir)):
            return False
        if self.workspace and self._workspace_key(process) != self._path_key(self.workspace):
            return False
        return not match_port or self._port_matches(process)

    def _headless_cli_running(self) -> bool:
        return any(self._process_matches(process, CLI_IMAGE, match_port=True)
                   for process in self._edt_processes())

    def _workspace_owner(self) -> dict | None:
        """A workspace can be owned by any EDT version or port."""
        if self.workspace:
            for process in self._edt_processes():
                if any(self._process_matches(process, image, match_install=False)
                       for image in (GUI_IMAGE, *HEADLESS_IMAGES)):
                    return process
        return None

    def _workspace_locked(self) -> bool:
        """Probe Eclipse's first-byte OS lock without replacing its file or inode."""
        if not self.workspace:
            return False
        lock = Path(self.workspace) / ".metadata" / ".lock"
        try:
            with lock.open("r+b", buffering=0) as handle:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.lockf(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB, 1)
                    fcntl.lockf(handle.fileno(), fcntl.LOCK_UN, 1)
        except FileNotFoundError:
            return False
        except OSError:
            return True
        return False

    def _find_exe(self, exe: str) -> Path | None:
        """Locate one executable of the EDT installation - the CLI and the GUI live side by side."""
        if self.edt_dir:
            p = Path(self.edt_dir) / exe
            return p if p.exists() else None
        if os.name == "nt":
            from . import update

            for edt in update.windows_installs():
                p = edt / exe
                if p.exists():
                    return p
        else:
            for pattern in ("~/1C/1CE/components/*/1cedt*/Contents/Eclipse", "~/1cedt"):
                for cand in sorted(Path().glob(os.path.expanduser(pattern)), reverse=True):
                    p = cand / exe
                    if p.exists():
                        return p
        return None

    def _find_cli(self) -> Path | None:
        return self._find_exe(CLI_IMAGE)

    def _ensure_plugin_jar(self, cli_dir: Path) -> tuple[bool, str]:
        """Deliver the plugin jar into EDT's dropins when it is missing: the wrapper installs
        from PyPI, the jar comes from the latest GitHub release - so a bare
        `pipx install edt-bridge-mcp` is enough to get a working bridge."""
        from . import update

        dropins = cli_dir / "dropins"
        if installed := update.installed_jar(dropins):
            _, jar = installed
            if problem := _unreadable_jar(jar):
                return False, problem
            update.purge_stale_jars(dropins, emit=log, keep=jar, keep_newer=True)
            return True, "jar present"
        log("plugin jar is missing in dropins – delivering the latest release jar")
        notes: list[str] = []

        def note(message: str) -> None:
            log(message)
            notes.append(message)

        if update.install_latest_jar(dropins, emit=note):
            return True, "jar delivered"
        return False, (
            "the edt-bridge plugin jar is missing in EDT's dropins and could not be delivered"
            + (f" ({notes[-1]})" if notes else "")
            + " – install it manually (see the repository README)"
        )

    def _session_lock(self) -> Path:
        """The file the supervisor of this workspace's headless EDT keeps locked while it lives.

        A process list cannot tell that reliably: on Windows it comes from a PowerShell query with
        a 30 s timeout, and a query that runs out reads as "nothing runs". A second 1cedtcli once
        went for a workspace a first one was starting in, and exited with code 202."""
        key = hashlib.sha256(self._path_key(self.workspace).encode("utf-8")).hexdigest()[:16]
        return Path(tempfile.gettempdir()) / f"edtbridge-{key}.lock"

    @contextlib.contextmanager
    def _launch_turn(self, lock: Path, wait: float = 30):
        """One wrapper at a time from the check for a running headless EDT to the moment its
        supervisor holds the workspace lock. Yields False when another wrapper kept the turn."""
        try:
            handle = open(lock.with_suffix(".launch"), "a+b", buffering=0)
        except OSError:
            yield True  # no way to take turns: start as before
            return
        with handle:
            deadline = time.monotonic() + wait
            while not headless.lock_first_byte(handle):
                if time.monotonic() >= deadline:
                    yield False
                    return
                time.sleep(0.2)
            try:
                yield True
            finally:
                headless.unlock_first_byte(handle)

    def _wait_for_session(self, lock: Path, wait: float = 15) -> None:
        """Keep the launch turn until the new supervisor holds the workspace lock or has exited."""
        poll, deadline = getattr(self._headless_process, "poll", None), time.monotonic() + wait
        while (time.monotonic() < deadline and poll is not None and poll() is None
               and not headless.lock_held(lock)):
            time.sleep(0.1)

    def _workspace_in_use(self, owner: dict) -> tuple[bool, str]:
        return False, (f"workspace {self.workspace} is already in use by EDT process "
                       f"{owner.get('ProcessId', 'unknown')}; close that EDT or choose another "
                       "--workspace. A different port or EDT installation cannot share its workspace.")

    def _wait_for_other_headless(self, message: str) -> tuple[bool, str]:
        # The lock prevents a duplicate launch even if no process is visible yet.
        owner = self._workspace_owner()
        if owner is not None:
            if self._can_auto_port and self._process_matches(owner, CLI_IMAGE, match_port=False):
                owner_port = self._process_port(owner)
                if owner_port is not None:
                    self._active_port = owner_port
                return True, message
            if (not self._process_matches(owner, CLI_IMAGE, match_port=True)
                    and not self._headless_cli_running()):
                return self._workspace_in_use(owner)
        return True, message

    def _launch_headless(self) -> tuple[bool, str]:
        """Start a detached supervisor that holds the CLI stdin and reports its exit."""
        if self.workspace and headless.lock_held(self._session_lock()):
            return self._wait_for_other_headless(
                "a headless EDT for this workspace is already running – waiting for it")
        if self._headless_cli_running():
            return True, "a headless 1cedtcli is already starting – waiting for it"
        owner = self._workspace_owner()
        if owner is not None:
            if self._can_auto_port and self._process_matches(owner, CLI_IMAGE, match_port=False):
                owner_port = self._process_port(owner)
                if owner_port is not None:
                    self._active_port = owner_port
                return True, "a headless 1cedtcli is already starting – waiting for it"
            return self._workspace_in_use(owner)
        if self._workspace_locked():
            return False, (f"workspace lock is held: {Path(self.workspace) / '.metadata' / '.lock'}; "
                           "close the EDT using this workspace or choose another --workspace")
        if self._gui_edt_running():
            gui_hint = ("bridge port is dead but a GUI EDT is running – refusing to start a "
                        "headless one (workspace lock).")
            cli = self._find_cli()
            if cli is not None:
                delivered, why = self._ensure_plugin_jar(cli.parent)
                if delivered:
                    return False, gui_hint + (" The plugin jar is in dropins – restart that "
                                              "EDT to activate the bridge, or close it.")
                gui_hint += f" {why}."
            return False, gui_hint + (" Install/enable the edt-bridge plugin in that EDT, "
                                      "or close it.")
        if not self.workspace:
            return False, (
                "bridge is not running and no workspace is configured for auto-start – "
                "pass --workspace or set EDT_BRIDGE_WORKSPACE (or open EDT with the "
                "edt-bridge plugin yourself)"
            )
        cli = self._find_cli()
        if cli is None:
            return False, (
                "1cedtcli not found – pass --edt-dir or set EDT_BRIDGE_EDT_DIR to the "
                "EDT install directory (the folder with 1cedtcli and dropins)"
            )
        try:
            options = jvm_options(self.heap, self.vmargs)
        except ValueError as bad:
            return False, str(bad)
        jar_ok, jar_msg = self._ensure_plugin_jar(cli.parent)
        if not jar_ok:
            return False, jar_msg
        ws = Path(self.workspace)
        lock = self._session_lock()
        with self._launch_turn(lock) as turn:
            if not turn or headless.lock_held(lock):
                return self._wait_for_other_headless(
                    "another edt-bridge-mcp is starting a headless EDT for this workspace – waiting for it")
            from . import update

            java = update.edt_java(cli.parent)
            environment = update.with_edt_java(os.environ.copy(), cli.parent)
            # Started with an older Java, EDT waits on a modal dialog nobody sees: refuse instead.
            problem = update.java_problem(cli.parent, environment)
            if problem:
                log(problem)
                return False, problem
            launch_port = self.port
            if self.port_auto or (self._can_auto_port and not self._is_port_free(launch_port)):
                launch_port = self._choose_free_port()
                self.port = launch_port
                self._active_port = launch_port
            log(f"starting headless EDT on port {launch_port}: {cli} -data {ws}"
                + (f" with {' '.join(options)}" if options else ""))
            if java is not None:
                log(f"EDT needs a newer Java than the one on PATH - starting it with {java}")
            folder: Path | None = None
            try:
                folder = Path(tempfile.mkdtemp(prefix="edtbridge-headless-"))
                self._headless_dir = folder
                self._headless_state = folder / "state.json"
                self._headless_output = folder / "output.log"
                environment = headless.isolate_cli_temp(environment, folder / "tmp")
                command = [sys.executable, str(Path(__file__).with_name("headless.py")),
                           "--state", str(self._headless_state),
                           "--output", str(self._headless_output), "--lock", str(lock),
                           "--", str(cli), "-data", str(ws), "-nl", "en_US",
                           "-vmargs", f"-Dedt.bridge.port={launch_port}", *options]
                environment["EDT_BRIDGE_PORT"] = str(launch_port)
                if self.token:
                    environment["EDT_BRIDGE_TOKEN"] = self.token
                popen_options = ({"creationflags": subprocess.CREATE_NO_WINDOW
                                  | subprocess.CREATE_NEW_PROCESS_GROUP}
                                 if os.name == "nt" else {"start_new_session": True})
                try:
                    self._log_offset = (ws / ".metadata" / ".log").stat().st_size
                except OSError:
                    self._log_offset = 0
                self._headless_process = subprocess.Popen(
                    command, cwd=str(cli.parent), env=environment,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    **popen_options,
                )
            except OSError as exc:
                self._cleanup_headless_dir()
                return False, f"failed to launch 1cedtcli: {exc}"
            self._record_workspace_port(launch_port)
            self._wait_for_session(lock)
        return True, "launched"

    def _cleanup_headless_dir(self) -> None:
        """Remove this backend's temporary ``edtbridge-headless-*`` directory once no longer needed."""
        folder = self._headless_dir
        self._headless_dir = None
        self._headless_state = None
        self._headless_output = None
        if folder is not None and folder.name.startswith("edtbridge-headless-"):
            headless._remove_tree(folder, attempts=3, delay=0.1)

    # -- handing the workspace over to the GUI ---------------------------

    def _keepalive_pids(self) -> list[int]:
        """The supervisor or legacy shell that holds the headless CLI stdin open.

        It is the PARENT of 1cedtcli, so killing the tree below the CLI does not reach it, and
        while it lives it keeps the dropins jar locked. Matched by command line - the same
        marker scripts/toggle-headless.ps1 uses - and by being the parent of THIS session's CLI.
        """
        if self._headless_process is not None and self._headless_process.poll() is None:
            return [self._headless_process.pid]
        if not _WINDOWS:
            found = []
            for process in self._edt_processes():
                try:
                    args = shlex.split(process.get("CommandLine") or "")
                    boundary = args.index("--")
                    if (any(Path(arg).name == "headless.py" for arg in args[:boundary])
                            and any("edtbridge-headless-" in arg for arg in args[:boundary])
                            and self._process_matches({"CommandLine": shlex.join(args[boundary + 1:])},
                                                      CLI_IMAGE, match_port=True)):
                        found.append(process["ProcessId"])
                except (ValueError, KeyError):
                    continue
            return found
        # $PID excludes the query itself: the pattern we look for is part of THIS command line,
        # so without it the shell reports - and force would kill - its own process.
        query = (
            "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and "
            "$_.CommandLine -match 'edtbridge-headless|999999 127\\.0\\.0\\.1' } | "
            "ForEach-Object { $_.ProcessId }"
        )
        try:
            raw = subprocess.run(["powershell", "-NoProfile", "-Command", query],
                                 capture_output=True, timeout=30, check=False,
                                 stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        candidates = {int(item) for item in raw.decode(_CONSOLE_ENCODING, errors="replace").split()
                      if item.isdigit()}
        # Every headless EDT on the machine is kept alive the same way, so the marker alone also
        # finds the keepalive of another bridge - and closing it ends that EDT. Only the shell
        # above THIS session's CLI is ours, with the pipe it spawned (cmd -> cmd -> ping).
        parents = self._parents()
        ours = {parents.get(pid) for pid in self.headless_pids()} & candidates
        for _ in range(8):  # depth cap - a pid loop must not spin
            grown = {pid for pid in candidates if parents.get(pid) in ours} - ours
            if not grown:
                break
            ours |= grown
        return sorted(ours)

    def _kill(self, pid: int) -> None:
        """Kill one process and its children - the headless CLI is started from a keepalive shell."""
        try:
            if _WINDOWS:
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               capture_output=True, timeout=30, check=False,
                               stdin=subprocess.DEVNULL)
            else:
                os.kill(pid, signal.SIGKILL)
        except (OSError, subprocess.SubprocessError):
            pass

    def _wait(self, until, deadline: float) -> bool:
        while time.monotonic() < deadline:
            if until():
                return True
            time.sleep(1)
        return until()

    def stop_headless(self, force: bool = False, timeout: int = 90,
                      report=None) -> tuple[bool, list[int]]:
        """Stop the headless EDT and wait until its processes are really gone.

        Two steps, because /shutdown alone provably does not end the session. It stops the OSGi
        framework - the port falls silent - but 1cedtcli keeps running: it was started with a
        keepalive pipe on stdin, and it lives as long as that pipe is open. So once the bridge is
        down, the keepalive shell is closed. That is not killing EDT (it has already stopped
        itself); it is closing the pipe that holds the process, after which the CLI reaches EOF
        and exits on its own. Only what survives even that needs force.

        Returns (stopped, survivors).
        """
        say = report or log
        deadline = time.monotonic() + timeout
        if self.status() is not None:
            try:
                answer = self.shutdown(force=force)
                say(answer.get("message", "shutdown requested"))
            except urllib.error.HTTPError as http:
                if http.code == 409:
                    return False, []  # a GUI workbench answers here - not ours to stop
                say(f"the bridge answered HTTP {http.code} to the shutdown request")
            except urllib.error.URLError as url:
                say(f"could not ask the bridge to stop: {url.reason}")
            self._wait(lambda: self.status() is None, deadline)
        if self.headless_pids():
            keepalive = self._keepalive_pids()
            if keepalive:
                say(f"closing the keepalive that holds the CLI's stdin open: {keepalive}")
                for pid in keepalive:
                    self._kill(pid)
        if self._wait(lambda: not self.headless_pids(), deadline):
            stopped = self.status() is None
            if stopped:
                self._clear_workspace_port()
                self._headless_process = None
                self._cleanup_headless_dir()
            return stopped, []
        survivors = self.headless_pids()
        if not force:
            return False, survivors
        say(f"killing what is left of the headless session: {survivors}")
        for pid in survivors:
            self._kill(pid)
        if self._wait(lambda: not self.headless_pids(), time.monotonic() + 10):
            self._clear_workspace_port()
            self._headless_process = None
            self._cleanup_headless_dir()
            return True, []
        return False, self.headless_pids()

    def _parents(self) -> dict[int, int]:
        """pid -> parent pid for every process, in one query."""
        if not _WINDOWS:
            return {}
        query = ("Get-CimInstance Win32_Process | ForEach-Object "
                 "{ \"$($_.ProcessId) $($_.ParentProcessId)\" }")
        try:
            raw = subprocess.run(["powershell", "-NoProfile", "-Command", query],
                                 capture_output=True, timeout=30, check=False,
                                 stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError):
            return {}
        table = {}
        for line in raw.decode(_CONSOLE_ENCODING, errors="replace").splitlines():
            pair = line.split()
            if len(pair) == 2 and pair[0].isdigit() and pair[1].isdigit():
                table[int(pair[0])] = int(pair[1])
        return table

    def _gui_family(self) -> set[int]:
        """The launcher pids and everything under them.

        The workbench WINDOW belongs to the javaw the launcher starts, and that javaw runs from
        whatever JDK the installation resolved - here a Liberica under Program Files, nowhere
        near the EDT folder. So the family is walked by process tree: no assumption about where
        the runtime lives, and none about the language of the window title.
        """
        family = set(self.gui_pids())
        if not family:
            return family
        parents = self._parents()
        for _ in range(8):  # depth cap - a pid loop must not spin
            grown = {pid for pid, parent in parents.items() if parent in family}
            if grown <= family:
                break
            family |= grown
        return family

    def _window_of(self, pids: set[int]):
        """A visible titled window owned by one of these processes, or None."""
        if not _WINDOWS or not pids:
            return None
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _visit(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd) or not user32.GetWindowTextLengthW(hwnd):
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids:
                found.append(hwnd)
                return False
            return True

        user32.EnumWindows(_visit, 0)
        return found[0] if found else None

    def raise_gui_window(self, wait: int = 0) -> bool:
        """Bring the EDT window to the front, waiting for it to appear if asked.

        A detached launch has no foreground rights, so the workbench came up BEHIND everything
        else and looked as if it had not started at all. Loading a large workspace takes minutes,
        so the wait is bounded and a miss is reported rather than endured.
        """
        if not _WINDOWS:
            return False
        import ctypes

        user32 = ctypes.windll.user32
        deadline = time.monotonic() + max(0, wait)
        while True:
            window = self._window_of(self._gui_family())
            if window:
                user32.ShowWindow(window, 9)  # SW_RESTORE - also un-minimizes
                user32.BringWindowToTop(window)
                user32.SetForegroundWindow(window)
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(2)

    def launch_gui(self, report=None) -> tuple[bool, str]:
        """Start the GUI EDT on the configured workspace, detached from this process."""
        say = report or log
        exe = self._find_exe(GUI_IMAGE)
        if exe is None:
            return False, (
                f"{GUI_IMAGE} not found - pass --edt-dir or set EDT_BRIDGE_EDT_DIR to the "
                "EDT install directory (the folder with 1cedtcli and dropins)"
            )
        # Same care as the launch scripts: one jar in dropins, and it is the current one -
        # otherwise the GUI comes up without the bridge, or with two versions of it.
        self._ensure_plugin_jar(exe.parent)
        command = [str(exe)]
        if self.workspace:
            command += ["-data", self.workspace]
        say(f"starting the GUI EDT: {' '.join(command)}")
        from . import update

        environment = update.with_edt_java(os.environ.copy(), exe.parent)
        try:
            if _WINDOWS:
                # NOT detached: a detached process gets no foreground rights, and the workbench
                # came up BEHIND every other window - indistinguishable from "it did not start".
                # Its own process group only keeps a Ctrl+C in our console away from EDT.
                subprocess.Popen(
                    command, cwd=str(exe.parent), env=environment,
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            else:
                subprocess.Popen(
                    command, cwd=str(exe.parent), env=environment, start_new_session=True,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
        except OSError as exc:
            return False, f"failed to launch {GUI_IMAGE}: {exc}"
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            pids = self.gui_pids()
            if pids:
                if self.raise_gui_window(wait=WINDOW_WAIT):
                    return True, f"the GUI EDT is up and in front (pid {pids[0]})"
                return True, (
                    f"the GUI EDT is starting (pid {pids[0]}); its window has not appeared within "
                    f"{WINDOW_WAIT} s - loading a large workspace takes minutes, and it may open "
                    "behind the other windows. Run the command again to bring it to the front."
                )
            time.sleep(1)
        return False, ("the GUI EDT was launched but no process showed up within 60 s - "
                       "check the installation")

    def open_gui(self, force: bool = False, timeout: int = 90) -> tuple[bool, list[str]]:
        """Hand the workspace over: stop the headless EDT, then open the GUI one on it.

        The whole point of doing this in the wrapper rather than in a bridge tool: the wrapper
        outlives the EDT it stops, so it can report what happened and start the next one.
        """
        lines: list[str] = []
        say = lines.append
        already = self.gui_pids()
        if already and not self.headless_pids():
            # Not "nothing to do": a workbench that is still loading, or simply buried under
            # other windows, is exactly why the command gets run a second time.
            raised = self.raise_gui_window()
            say(f"a GUI EDT is already running (pid {already[0]}) - "
                + ("brought to the front" if raised
                   else "its window has not appeared yet, it is still loading"))
            return True, lines
        if self.headless_pids() or self.status() is not None:
            stopped, survivors = self.stop_headless(force=force, timeout=timeout, report=say)
            if not stopped:
                if survivors:
                    say(f"the headless EDT is still alive (pid {survivors}) after {timeout} s - "
                        "rerun with --force to kill it")
                else:
                    say("the bridge refused to stop - it belongs to a GUI EDT; "
                        "close that window or rerun with --force")
                return False, lines
            say("the headless EDT is down")
        if already:
            say(f"a GUI EDT is already running (pid {already[0]})")
            return True, lines
        ok, message = self.launch_gui(report=say)
        say(message)
        return ok, lines


#: Tools the WRAPPER serves itself, on top of whatever the bridge inside EDT offers. The one
#: thing they have in common: they must survive the EDT they act on, which a tool running
#: inside that EDT cannot. They are listed alongside the bridge tools and never forwarded.
LOCAL_TOOLS = [
    {
        "name": "edt_open_gui",
        "description": (
            "Stop the headless EDT that serves the bridge and open the GUI EDT on the same "
            "workspace. Use it when a person needs the EDT window: a headless session holds the "
            "workspace lock, so it has to end first, and its processes have to be gone - not just "
            "its port. Served by the wrapper, which is why it can still answer after the EDT it "
            "stopped is gone. The bridge comes back by itself once the GUI EDT has loaded the "
            "plugin; until then no bridge tool is available."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "force": {
                    "type": "boolean",
                    "description": "kill the headless session when it does not stop in time "
                                   "(default false)",
                },
                "timeoutSeconds": {
                    "type": "integer",
                    "description": "how long to wait for the headless EDT to stop, default 90",
                },
            },
        },
        # Outside every tool set: it ends the headless session a job runs in, for a person.
        "toolsets": [],
    },
    form_run.DESCRIPTOR,
    unit_run.DESCRIPTOR,
    # Shadows the bridge's own edt_form_render: the client look is drawn here from the direct BM
    # view model the bridge returns for engine "model".
    form_render.DESCRIPTOR,
    semantic_tools.SEARCH_DESCRIPTOR,
    semantic_tools.INDEX_DESCRIPTOR,
    semantic_tools.AUDIT_DESCRIPTOR,
]
LOCAL_TOOL_NAMES = {tool["name"] for tool in LOCAL_TOOLS}


def load_plugin_tools() -> tuple[dict[str, plugins.Tool], str | None]:
    """Plugin tools by name, and the discovery failure if there was one.

    A broken plugin must not take the bridge's own tools down with it: the MCP
    server keeps serving, reports the failure on stderr, and the `plugins`
    command shows the same message to a person. Loud where it can be, alive
    where it must be.
    """
    try:
        found = plugins.plugin_tools(reserved=frozenset(LOCAL_TOOL_NAMES))
    except plugins.PluginError as exc:
        return {}, str(exc)
    return {tool.name: tool for tool in found}, None


_PROJECT_ERRORS_OFFLINE_HINT = (
    "For offline project validation without a live EDT bridge, run "
    "`edt-bridge-mcp validate --project-path <path>` "
    "(or `--workspace <ws> --project <name>`)."
)


def offline_tool_hint(
    tool_name: str | None,
    plugin_tools_map: dict[str, plugins.Tool],
    selection=None,
) -> str:
    """Return a tool-specific offline fallback hint when the live EDT bridge cannot answer."""
    if tool_name == "edt_project_errors":
        return _PROJECT_ERRORS_OFFLINE_HINT
    return plugins.offline_doc_hint(tool_name, plugin_tools_map, selection)


_SHORT_ARG_NAME = 5
_MIN_TOKEN_LEN = 3
_SEMANTIC_ARG_HINTS: dict[str, tuple[str, ...]] = {
    "object": ("fqn", "objectFqn", "targetFqn", "ownerFqn"),
    "project": ("projectName", "baseProjectName"),
    "form": ("formFqn", "fqn"),
    "module": ("modulePath", "moduleFqn", "fqn"),
    "file": ("modulePath", "path"),
    "path": ("modulePath", "path"),
    "template": ("templateFqn",),
    "namecontains": ("nameFilter",),
    "contains": ("nameFilter",),
    "filter": ("nameFilter",),
    "kind": ("type", "objectType"),
    "metadatatype": ("type", "objectType"),
}

#: Bilingual Russian/English metadata object kinds accepted by edt_create_object.
_CREATE_OBJECT_KINDS: tuple[tuple[str, str, str, str], ...] = (
    ("Справочник", "Catalog", "Справочники", "Catalogs"),
    ("Документ", "Document", "Документы", "Documents"),
    ("Перечисление", "Enum", "Перечисления", "Enums"),
    ("РегистрСведений", "InformationRegister", "РегистрыСведений", "InformationRegisters"),
    ("РегистрНакопления", "AccumulationRegister", "РегистрыНакопления", "AccumulationRegisters"),
    ("РегистрБухгалтерии", "AccountingRegister", "РегистрыБухгалтерии", "AccountingRegisters"),
    ("РегистрРасчета", "CalculationRegister", "РегистрыРасчета", "CalculationRegisters"),
    ("Отчет", "Report", "Отчеты", "Reports"),
    ("Обработка", "DataProcessor", "Обработки", "DataProcessors"),
    ("ПланВидовХарактеристик", "ChartOfCharacteristicTypes",
     "ПланыВидовХарактеристик", "ChartsOfCharacteristicTypes"),
    ("ПланСчетов", "ChartOfAccounts", "ПланыСчетов", "ChartsOfAccounts"),
    ("ПланВидовРасчета", "ChartOfCalculationTypes",
     "ПланыВидовРасчета", "ChartsOfCalculationTypes"),
    ("БизнесПроцесс", "BusinessProcess", "БизнесПроцессы", "BusinessProcesses"),
    ("Задача", "Task", "Задачи", "Tasks"),
    ("ПланОбмена", "ExchangePlan", "ПланыОбмена", "ExchangePlans"),
    ("Константа", "Constant", "Константы", "Constants"),
    ("ОбщийМодуль", "CommonModule", "ОбщиеМодули", "CommonModules"),
    ("Роль", "Role", "Роли", "Roles"),
    ("HTTPСервис", "HTTPService", "HTTPСервисы", "HTTPServices"),
    ("Подсистема", "Subsystem", "Подсистемы", "Subsystems"),
    ("РегламентноеЗадание", "ScheduledJob", "РегламентныеЗадания", "ScheduledJobs"),
)


def _normalize_kind_key(value: str) -> str:
    return "".join(ch for ch in value.lower().replace("ё", "е") if ch.isalnum())


_OBJECT_TYPE_INDEX: dict[str, str] = {
    _normalize_kind_key(alias): english
    for ru, english, ru_plural, en_plural in _CREATE_OBJECT_KINDS
    for alias in (ru, ru_plural, english, en_plural)
}


def resolve_object_type(object_type: str | None) -> str | None:
    """Resolve Russian/English (singular/plural/spaced/yo) metadata kind to canonical English MdClass."""
    if not isinstance(object_type, str):
        return None
    key = _normalize_kind_key(object_type)
    return _OBJECT_TYPE_INDEX.get(key) if key else None


def unknown_object_type_message(object_type: str) -> str:
    """Actionable bilingual error for an unrecognized edt_create_object objectType."""
    candidates = [item for ru, en, _, _ in _CREATE_OBJECT_KINDS for item in (ru, en)]
    suggestion = nearest_argument(_normalize_kind_key(object_type), candidates)
    hint = ""
    if suggestion:
        en = resolve_object_type(suggestion)
        pair = f" / '{en}'" if en and en != suggestion else ""
        hint = f" (did you mean '{suggestion}'{pair}?)"
    supported = ", ".join(f"{ru} ({en})" for ru, en, _, _ in _CREATE_OBJECT_KINDS)
    return f'unknown objectType: "{object_type}"{hint} (supported: {supported})'


def _normalized_arg(name: str) -> str:
    return "".join(ch.lower() for ch in name if ch.isalnum())


def _word_tokens(name: str) -> list[str]:
    tokens: list[str] = []
    current: list[str] = []
    for index, ch in enumerate(name):
        if not ch.isalnum():
            if current:
                tokens.append("".join(current).lower())
                current.clear()
            continue
        if ch.isupper() and current:
            prev = name[index - 1]
            next_lower = index + 1 < len(name) and name[index + 1].islower()
            if prev.islower() or prev.isdigit() or (prev.isupper() and next_lower):
                tokens.append("".join(current).lower())
                current.clear()
        current.append(ch)
    if current:
        tokens.append("".join(current).lower())
    return tokens


def _levenshtein(left: str, right: str) -> int:
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            cost = 0 if a == b else 1
            current.append(min(previous[j - 1] + cost, previous[j] + 1, current[-1] + 1))
        previous = current
    return previous[-1]


def nearest_argument(name: str, declared) -> str | None:
    """Closest declared argument name for a typo or common shorthand, or None."""
    candidates = sorted(set(declared))
    if not name or not candidates:
        return None
    wanted = _normalized_arg(name)
    for candidate in candidates:
        if _normalized_arg(candidate) == wanted:
            return candidate
    best: str | None = None
    best_distance: int | None = None
    forgiven = 0
    for candidate in candidates:
        plain = _normalized_arg(candidate)
        dist = _levenshtein(wanted, plain)
        if best_distance is None or dist < best_distance:
            best_distance = dist
            best = candidate
            forgiven = 1 if min(len(wanted), len(plain)) < _SHORT_ARG_NAME else 2
    if best_distance is not None and best_distance <= forgiven:
        return best
    if len(wanted) >= _MIN_TOKEN_LEN:
        token_hits = [candidate for candidate in candidates if wanted in _word_tokens(candidate)]
        if len(token_hits) == 1:
            return token_hits[0]
    for target in _SEMANTIC_ARG_HINTS.get(wanted, ()):
        if target in candidates:
            return target
    near = difflib.get_close_matches(name, candidates, n=1, cutoff=0.7)
    return near[0] if near else None


def format_unknown_arguments(name: str, unknown: list[str], declared) -> str:
    """Format a refusal naming every unknown argument, closest suggestions, and allowed schema names."""
    ordered = sorted(set(declared))
    named = []
    for key in unknown:
        near = nearest_argument(key, ordered)
        named.append(f"'{key}'" + (f" (did you mean '{near}'?)" if near else ""))
    return (f"{name}: unknown argument{'s' if len(unknown) > 1 else ''} " + ", ".join(named)
            + ". Nothing was done - an argument that is not in the schema would be dropped, and "
            "the answer would read as success. Arguments this tool takes: "
            + (", ".join(ordered) or "(none)"))


# Client-injected UI annotation keys (such as `toolSummary`) that some MCP hosts attach to
# every `tools/call` payload for progress labels. Dropped before schema validation and
# dispatch unless the target tool explicitly declares the key in its schema.
CLIENT_METADATA_ARGUMENTS: frozenset[str] = frozenset({"toolSummary"})


def _declared_arguments(name: str, tools: list[dict] | None = None) -> set[str] | None:
    """Return declared inputSchema property names for `name`, or None when not found."""
    for tool in (LOCAL_TOOLS if tools is None else tools):
        if tool.get("name") == name:
            props = tool.get("inputSchema", {}).get("properties", {})
            return set(props) if isinstance(props, dict) else set()
    return None


def _bridge_declared_arguments(name: str) -> set[str] | None:
    """Look up declared inputSchema property names for a packaged bridge tool, if known."""
    from .catalog import bridge_tools

    try:
        return _declared_arguments(name, bridge_tools(allow_dev_mismatch=True))
    except (OSError, RuntimeError, ValueError):
        return None


def strip_client_metadata_arguments(
    name: str | None,
    arguments: dict,
    tools: list[dict] | None = None,
    *,
    declared: set[str] | frozenset[str] | None = None,
) -> dict:
    """Return arguments without undeclared client UI metadata keys (e.g. `toolSummary`).

    Keys that the target tool explicitly declares in its `inputSchema` are preserved.
    Never mutates `arguments`; returns it unchanged when nothing needs to be stripped.
    """
    if not isinstance(arguments, dict) or not arguments:
        return arguments
    present = [key for key in CLIENT_METADATA_ARGUMENTS if key in arguments]
    if not present:
        return arguments
    if declared is None and isinstance(name, str):
        if tools is not None:
            declared = _declared_arguments(name, tools)
        else:
            declared = _declared_arguments(name, LOCAL_TOOLS)
            if declared is None:
                declared = _bridge_declared_arguments(name)
    allowed = set(declared) if declared is not None else set()
    to_drop = {key for key in present if key not in allowed}
    if not to_drop:
        return arguments
    return {key: value for key, value in arguments.items() if key not in to_drop}


def unknown_arguments(name: str, arguments: dict, tools: list[dict] | None = None) -> str | None:
    """The refusal for a local call carrying names the tool does not declare, or None.

    The bridge itself judges the names of its own tools; the wrapper serves edt_open_gui
    and the plugin tools by itself, so the same judgement has to be made here. Dropping a
    name in silence is worse than refusing: the answer then reads as a done deed for a
    call that did something else.
    """
    declared = _declared_arguments(name, tools)
    if declared is None:
        return None
    cleaned = strip_client_metadata_arguments(name, arguments, declared=declared)
    unknown = [key for key in cleaned if key not in declared]
    if not unknown:
        return None
    return format_unknown_arguments(name, unknown, declared)


def normalize_bridge_arguments(
    name: str | None,
    arguments: dict,
    *,
    declared: set[str] | frozenset[str] | None = None,
) -> tuple[dict, str | None]:
    """Normalize compatibility aliases and bilingual values before forwarding to the bridge.

    Returns (normalized_arguments, error_message). Keeps the wrapper forward-compatible with
    older bridge jars already loaded in EDT.
    """
    if not isinstance(name, str) or not isinstance(arguments, dict):
        return arguments, None
    arguments = strip_client_metadata_arguments(name, arguments, declared=declared)
    if name == "edt_support_status" and "fqn" in arguments:
        if "objectFqn" in arguments:
            return arguments, "edt_support_status: pass only one of 'objectFqn' and 'fqn'"
        normalized = dict(arguments)
        normalized["objectFqn"] = normalized.pop("fqn")
        return normalized, None
    if name == "edt_metadata_objects":
        aliases = (
            ("project", "projectName"),
            ("nameContains", "nameFilter"),
            ("kind", "type"),
            ("metadataType", "type"),
        )
        if any(alias in arguments for alias, _ in aliases):
            normalized = dict(arguments)
            for alias, canonical in aliases:
                if alias in normalized:
                    if canonical in normalized:
                        return arguments, f"edt_metadata_objects: pass only one of '{canonical}' and '{alias}'"
                    normalized[canonical] = normalized.pop(alias)
            return normalized, None
    if name == "edt_create_object" and isinstance(arguments.get("objectType"), str):
        resolved = resolve_object_type(arguments["objectType"])
        if resolved is not None and resolved != arguments["objectType"]:
            normalized = dict(arguments)
            normalized["objectType"] = resolved
            return normalized, None
    return arguments, None


_BRIDGE_UNKNOWN_ARG_RE = re.compile(
    r"^(?P<tool>[\w-]+): unknown arguments? .+?\. Arguments this tool takes: (?P<declared>.+)$",
    re.S,
)


def _attach_structured_content(result: object) -> None:
    """Mirror a JSON-object text block into MCP result.structuredContent.

    Code-execution MCP clients unwrap structuredContent directly into an object instead of
    passing a raw {content: [{type: "text", text: "..."}]} envelope. Keeping it in sync with
    content[0].text guarantees both Java-side and wrapper-side tool results (and replies edited
    by wrapper post-processing) expose the same parsed payload.
    """
    if not isinstance(result, dict):
        return
    content = result.get("content")
    if not isinstance(content, list):
        return
    text: str | None = None
    for item in content:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        body = item.get("text")
        if isinstance(body, str) and (item_type is None or item_type == "text"):
            text = body
            break
    if text is not None:
        stripped = text.lstrip()
        if stripped.startswith("{"):
            try:
                parsed = json.loads(stripped)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                result["structuredContent"] = parsed
                return
    result.pop("structuredContent", None)


def _enhance_bridge_reply(name: str | None, arguments: dict, reply: dict) -> None:
    """Upgrade unknown-argument, unknown-objectType, and LinkageError diagnostics from a bridge jar."""
    if not isinstance(reply, dict):
        return
    err = reply.get("error")
    if isinstance(err, dict) and isinstance(err.get("message"), str):
        msg = err["message"]
        if ("NoClassDefFoundError" in msg or "LinkageError" in msg) and "restart EDT" not in msg:
            err["message"] = (
                f"{msg} - the edt-bridge jar in dropins may have been updated while EDT was running; "
                "restart EDT (edt-bridge-mcp shutdown) and check edt-bridge-mcp doctor"
            )
    if not isinstance(name, str) or not isinstance(arguments, dict):
        return
    result = reply.get("result")
    if not isinstance(result, dict):
        return
    content = result.get("content")
    if not isinstance(content, list) or not content or not isinstance(content[0], dict):
        return
    text = content[0].get("text")
    if not isinstance(text, str):
        return
    if result.get("isError"):
        match = _BRIDGE_UNKNOWN_ARG_RE.match(text.strip())
        if match and match.group("tool") == name:
            raw_declared = match.group("declared").strip()
            declared = [] if raw_declared == "(none)" else [
                item.strip() for item in raw_declared.split(",") if item.strip()
            ]
            cleaned_args = strip_client_metadata_arguments(name, arguments, declared=set(declared))
            unknown = [key for key in cleaned_args if key not in declared]
            if unknown:
                content[0]["text"] = format_unknown_arguments(name, unknown, declared)
                return
    if name == "edt_create_object" and '"unknown objectType:' in text and "(ScheduledJob)" not in text:
        try:
            payload = json.loads(text)
        except ValueError:
            return
        if isinstance(payload, dict) and payload.get("typeKnown") is False and isinstance(payload.get("objectType"), str):
            payload["message"] = unknown_object_type_message(payload["objectType"])
            content[0]["text"] = json.dumps(payload, ensure_ascii=False, indent=2)


# How many requests the wrapper serves at once. Enough that a slow tool does not block the
# session, small enough that a client which fires everything it has does not start a headless
# EDT thread per call.
MAX_INFLIGHT = 8


class StdioServer:
    """Newline-delimited JSON-RPC over stdio; forwards to the Backend."""

    def __init__(self, backend: Backend) -> None:
        self.backend = backend
        self._out_lock = threading.Lock()
        self._job_events = job_events.JobEvents(lambda frame: self._send(frame), self._job_event_status)
        self._announced_ready = False
        self._plugin_tools, self._plugin_error = load_plugin_tools()
        if self._plugin_error:
            log(f"plugins are unavailable: {self._plugin_error}")
        elif self._plugin_tools:
            log(f"plugins add {len(self._plugin_tools)} tool(s): "
                + ", ".join(sorted(self._plugin_tools)))
        self._toolset = toolsets.active()
        self._scope = scope.from_environment()
        #: When the running bridge's scope was last compared with the wrapper's, and the verdict.
        self._scope_checked: tuple[float, str | None] | None = None
        #: The sets each bridge tool belongs to, as the descriptors listed so far declare.
        self._bridge_sets: dict[str, list | None] = {}
        #: Declared inputSchema property names seen from live bridge tools/list responses.
        self._bridge_declared: dict[str, set[str]] = {}
        self._unlabelled_noted = False
        if self._toolset.problem:
            log(self._toolset.problem)
        elif self._toolset.limits:
            log("tool sets: " + ", ".join(self._toolset.names))

    def _local_descriptors(self) -> list[dict]:
        """What the wrapper serves by itself: its own tools plus the plugin tools.

        All of them, whatever tool set is selected: the names here are never forwarded, and
        edt_tool_help describes a tool outside the set too. A listing goes through _shown.
        """
        return list(LOCAL_TOOLS) + [t.descriptor() for t in self._plugin_tools.values()]

    def _local_descriptor(self, name) -> dict | None:
        """The descriptor of one tool the wrapper serves by itself, or None for any other name."""
        for tool in self._local_descriptors():
            if tool["name"] == name:
                return tool
        return None

    def _shown(self, tools: list[dict]) -> list[dict]:
        """The part of a tool list the selected tool sets leave (toolsets.Selection.shows)."""
        return [tool for tool in tools if self._toolset.shows(tool)]

    def _bridge_shown(self, tools: list[dict], *, live: bool = True) -> list[dict]:
        """Narrow a list of bridge descriptors, and remember where each tool belongs.

        The bridge narrows its own list when it was started with the same tool sets. A bridge
        started without them - a GUI EDT a person opened - answers with every tool, so the
        selection of this wrapper is applied to its descriptors here, and a later call of a
        tool that was left out is refused the same way (see handle).
        """
        if not self._toolset.limits:
            return tools
        declared = {tool["name"]: tool.get("toolsets") if isinstance(tool.get("toolsets"), list) else None
                    for tool in tools}
        # A live descriptor wins over the packaged fallback, including an older bridge that
        # does not report toolset membership.
        self._bridge_sets = ({**self._bridge_sets, **declared} if live else {**declared, **self._bridge_sets})
        if None in declared.values() and not self._unlabelled_noted:
            self._unlabelled_noted = True
            log("some bridge tools do not say which tool sets carry them (a bridge or a catalog "
                "older than this wrapper?) - they are listed whatever is selected")
        return self._shown(tools)

    def _unavailable_references(self) -> set[str]:
        """Names a tool description or advisory can mark against this wrapper's selection."""
        if not self._toolset.names:
            return set()
        from .catalog import bridge_tools

        try:
            declared = {tool["name"]: tool.get("toolsets") for tool in bridge_tools()}
        except (OSError, RuntimeError, ValueError):
            declared = {}
        declared.update(self._bridge_sets)
        declared.update({tool["name"]: tool.get("toolsets") for tool in self._local_descriptors()})
        return {name for name, memberships in declared.items() if not self._toolset.shows({"toolsets": memberships})}

    def _annotated_descriptors(self, tools: list[dict]) -> list[dict]:
        unavailable = self._unavailable_references()
        return [toolsets.annotated_descriptor(tool, self._toolset, unavailable) for tool in tools]

    def _offline_descriptors(self) -> list[dict]:
        from .catalog import bridge_tools

        local = self._local_descriptors()
        names = {tool["name"] for tool in local}
        return self._annotated_descriptors(
            self._bridge_shown([tool for tool in bridge_tools() if tool["name"] not in names], live=False)
            + self._shown(local))

    # -- frames ----------------------------------------------------------

    def _send(self, message: dict) -> None:
        with self._out_lock:
            sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    def _result(self, req_id, result: dict) -> None:
        self._send({"jsonrpc": "2.0", "id": req_id, "result": result})

    def _error(self, req_id, code: int, message: str) -> None:
        self._send({"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}})

    def _tool_error(self, req_id, message: str) -> None:
        """A tools/call failure as an in-band tool result (isError), not a protocol error."""
        self._result(req_id, {
            "content": [{"type": "text", "text": message}],
            "isError": True,
        })

    def _notify_tools_changed(self) -> None:
        self._send({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"})

    # -- background readiness announcement ------------------------------

    def _announce_when_ready(self) -> None:
        deadline = time.monotonic() + self.backend.start_timeout
        while time.monotonic() < deadline:
            ready = (self.backend.is_up() and self.backend._services_ready_now()
                     if self.backend.allow_empty_workspace
                     else self.backend.is_ready())
            if ready:
                if not self._announced_ready:
                    self._announced_ready = True
                    log("backend is ready – announcing tools/list_changed")
                    self._notify_tools_changed()
                return
            time.sleep(3)
        log("backend did not become ready – no tools to announce")

    def _kick_background_start(self) -> None:
        ready, msg = self.backend.ensure(wait=False)
        if ready:
            if not self._announced_ready:
                self._announced_ready = True
                self._notify_tools_changed()
            return
        log(f"backend not up ({msg})")
        if msg in ("starting", "a headless 1cedtcli is already starting – waiting for it"):
            threading.Thread(target=self._announce_when_ready, daemon=True).start()

    # -- dispatch --------------------------------------------------------

    def handle(self, message: dict) -> None:
        method = message.get("method")
        req_id = message.get("id")
        params = message.get("params") or {}

        if method == "initialize":
            proto = params.get("protocolVersion") or PROTOCOL_FALLBACK
            capabilities = params.get("capabilities")
            events = self._job_events.negotiate(capabilities if isinstance(capabilities, dict) else {})
            self._result(req_id, {
                "protocolVersion": proto,
                "capabilities": {"tools": {"listChanged": True}, **events},
                "serverInfo": {"name": "edt-bridge-mcp", "version": __version__},
            })
            return
        if method == "notifications/initialized":
            threading.Thread(target=self._kick_background_start, daemon=True).start()
            return
        if method == "ping":
            self._result(req_id, {})
            return
        if method == "notifications/cancelled":
            self._job_events.cancel(params.get("requestId"))
            return
        if isinstance(method, str) and method.startswith("events/"):
            if type(req_id) not in (str, int):
                return
            if not self._job_events.enabled or method not in ("events/list", "events/stream"):
                self._error(req_id, -32601, "Event method not available")
            elif method == "events/list":
                self._result(req_id, self._job_events.catalog())
            elif error := self._job_events.subscribe(req_id, params):
                self._error(req_id, *error)
            return
        if method == "tools/list":
            if self._toolset.problem:
                # Not an empty list and not the whole one: a misspelled set name fails the
                # listing, the way the bridge itself answers it.
                self._error(req_id, -32000, self._toolset.problem)
                return
            if self.backend.is_up():
                self._forward_tools_list(message, req_id)
                self._announced_ready = True
                return
            # Kicked off in the background, as after notifications/initialized: ensure() probes
            # the ports once more and may launch a headless EDT, and the answer the client is
            # waiting for needs neither - the packaged descriptors are available immediately.
            threading.Thread(target=self._kick_background_start, daemon=True).start()
            self._result(req_id, {"tools": self._offline_descriptors()})
            return
        if method == "tools/call":
            if self._toolset.problem:
                self._tool_error(req_id, self._toolset.problem)
                return
            arguments = params.get("arguments") or {}
            if params.get("name") == toolsets.HELP_TOOL:
                try:
                    wanted, brief = toolsets.help_options(arguments)
                except ValueError as invalid:
                    self._tool_error(req_id, f"{toolsets.HELP_TOOL}: {invalid}")
                    return
                described = self._local_descriptor(wanted)
                if described is not None:
                    if not brief:
                        described = self._annotated_descriptors([described])[0]
                    self._result(req_id, {"content": [{"type": "text",
                        "text": toolsets.describe(described, self._toolset, brief=brief)}]})
                    return
                if wanted is None:
                    self._result(req_id, {"content": [{"type": "text",
                        "text": toolsets.list_help(self._offline_descriptors(), self._toolset)}]})
                    return
            if (params.get("name") in (jobs.STATUS_TOOL, jobs.CANCEL_TOOL) and isinstance(arguments, dict)
                    and self._job_call(req_id, params.get("name"), arguments)):
                # A job of the wrapper, the list of jobs, or a bridge job with no EDT to ask.
                return
            local = self._local_descriptor(params.get("name"))
            if local is not None and not self._toolset.shows(local):
                self._tool_error(req_id, self._toolset.refusal(local))
                return
            if params.get("name") in LOCAL_TOOL_NAMES:
                # Before ensure(): this tool ENDS a headless session, and autostarting one
                # first would only give it something new to stop.
                self._call_local(req_id, params.get("name"), arguments)
                return
            if params.get("name") in self._plugin_tools:
                # Also before ensure(): a plugin tool runs in the wrapper and needs no EDT,
                # so a call must not spend minutes starting one.
                self._call_plugin(req_id, self._plugin_tools[params.get("name")], arguments)
                return
            name = params.get("name")
            declared = self._bridge_sets.get(name) if isinstance(name, str) else None
            if declared is not None and not self._toolset.shows({"toolsets": declared}):
                # A bridge tool this wrapper left out of the list it served. The bridge refuses
                # it too when it was started with the same sets; one started without them
                # would run it. Refused before ensure(): no EDT is started for a refusal.
                self._tool_error(req_id, self._toolset.refusal({"name": name, "toolsets": declared}))
                return
            if name in EMPTY_WORKSPACE_TOOLS:
                ready, msg = self.backend.ensure(wait=True, allow_empty_workspace=True)
            else:
                ready, msg = self.backend.ensure(wait=True)
            if not ready:
                detail = f"edt-bridge backend is unavailable: {msg}. " + self.backend.start_hint()
                hint = offline_tool_hint(name, self._plugin_tools, self._toolset)
                if hint:
                    detail = f"{detail} {hint}"
                self._tool_error(req_id, detail)
                return
            outside = self._scope_problem()
            if outside:
                self._tool_error(req_id, outside)
                return
            normalized_args, arg_error = normalize_bridge_arguments(
                name,
                arguments,
                declared=self._bridge_declared.get(name) if isinstance(name, str) else None,
            )
            if arg_error is not None:
                self._tool_error(req_id, arg_error)
                return
            if normalized_args is not arguments:
                message = {**message, "params": {**params, "arguments": normalized_args}}
            self._forward_or_error(message, req_id)
            return
        if method is None:
            return
        if req_id is None:
            return  # unknown notification - drop
        if self.backend.is_up():
            self._forward_or_error(message, req_id)
        else:
            self._error(req_id, -32601, f"method not available while the backend is down: {method}")

    def _scope_problem(self) -> str | None:
        """Why a bridge call must not be forwarded: the running EDT holds another write scope.

        The bridge enforces its own scope; this catches an EDT started without the settings this
        wrapper has. The verdict is kept for a while, so a burst of calls asks /status once."""
        if not self._scope.active:
            return None
        now = time.monotonic()
        if self._scope_checked is not None and now - self._scope_checked[0] < 30:
            return self._scope_checked[1]
        status = self.backend.status()
        if status is None:
            # A busy bridge let /status run out. Silence says nothing of its scope: the last verdict
            # stands, and without one the bridge applies its own scope to the call.
            return self._scope_checked[1] if self._scope_checked is not None else None
        verdict = scope.mismatch(self._scope, status)
        self._scope_checked = (now, verdict)
        return verdict

    def _call_local(self, req_id, name: str, arguments: dict) -> None:
        """Run a wrapper-served tool and report as a normal tool result."""
        if name not in LOCAL_TOOL_NAMES:
            self._tool_error(req_id, f"unknown local tool: {name}")
            return
        arguments = strip_client_metadata_arguments(name, arguments)
        misnamed = unknown_arguments(name, arguments)
        if misnamed:
            self._tool_error(req_id, misnamed)
            return
        if name == form_render.NAME:
            self._call_form_render(req_id, arguments)
            return
        runners = {
            form_run.DESCRIPTOR["name"]: form_run.run_tool,
            unit_run.DESCRIPTOR["name"]: unit_run.run_tool,
            semantic_tools.SEARCH_NAME: semantic_tools.run_search,
            semantic_tools.INDEX_NAME: semantic_tools.run_index,
            semantic_tools.AUDIT_NAME: semantic_tools.run_audit,
        }
        async_capable = {
            form_run.DESCRIPTOR["name"],
            unit_run.DESCRIPTOR["name"],
            semantic_tools.INDEX_NAME,
        }
        if name in runners:
            # These wrapper tools run directly against the platform or saved sources without EDT.
            arguments = dict(arguments)
            if name in async_capable and arguments.pop("async", False) is True:
                self._start_local_job(req_id, name, arguments)
                return
            try:
                report = runners[name](arguments)
            except Exception as exc:  # a failed run must not take the server loop down
                self._tool_error(req_id, f"{name} failed: {exc}")
                return
            is_err = isinstance(report, dict) and report.get("ok") is False and name in (
                semantic_tools.SEARCH_NAME,
                semantic_tools.INDEX_NAME,
                semantic_tools.AUDIT_NAME,
            )
            self._json_result(req_id, report, is_error=is_err)
            return
        try:
            seconds = max(1, int(arguments.get("timeoutSeconds")))
        except (TypeError, ValueError):
            seconds = 90
        ok, lines = self.backend.open_gui(force=bool(arguments.get("force")), timeout=seconds)
        text = "\n".join(lines) or ("done" if ok else "nothing happened")
        if not ok:
            self._tool_error(req_id, text)
            return
        self._result(req_id, {"content": [{"type": "text", "text": text}]})
        # The tool set just changed under the client: the bridge went down with the headless
        # EDT and comes back when the GUI one has loaded the plugin.
        self._announced_ready = False
        self._notify_tools_changed()
        threading.Thread(target=self._announce_when_ready, daemon=True).start()

    def _call_form_render(self, req_id, arguments: dict) -> None:
        """edt_form_render: the layout comes from the bridge, the drawing is made here."""
        ready, msg = self.backend.ensure(wait=True)
        if not ready:
            self._tool_error(req_id, f"edt-bridge backend is unavailable: {msg}. " + self.backend.start_hint())
            return
        outside = self._scope_problem()
        if outside:
            self._tool_error(req_id, outside)
            return

        def bridge(tool: str, args: dict):
            return self.backend.forward({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": tool, "arguments": args}})

        try:
            report = form_render.run(arguments, bridge)
        except (form_render.RenderError, ValueError) as exc:
            self._tool_error(req_id, f"{form_render.NAME}: {exc}")
            return
        except (OSError, RuntimeError) as exc:  # Chromium or the file system; the loop must survive it
            self._tool_error(req_id, f"{form_render.NAME} failed: {exc}")
            return
        self._json_result(req_id, report)

    def _json_result(self, req_id, answer: dict, is_error: bool = False) -> None:
        body = answer.get("result", answer)
        pii_active = bool(body.get("piiFilter")) if isinstance(body, dict) else False
        images: list[str] = []
        if isinstance(body, dict):
            top_shot = (
                body.get("screenshotData")
                if not body.get("screenshotWithheld")
                and (not pii_active or body.get("screenshotMasked") is True)
                else None
            )
            clean = {key: value for key, value in body.items() if key != "screenshotData"}
            scenarios = body.get("scenarios")
            if isinstance(scenarios, list):
                clean_scenarios = []
                for item in scenarios:
                    if isinstance(item, dict) and "screenshotData" in item:
                        shot = (
                            item.get("screenshotData")
                            if not item.get("screenshotWithheld")
                            and (not pii_active or item.get("screenshotMasked") is True)
                            else None
                        )
                        if isinstance(shot, str):
                            images.append(shot)
                        clean_scenarios.append({k: v for k, v in item.items() if k != "screenshotData"})
                    else:
                        clean_scenarios.append(item)
                clean["scenarios"] = clean_scenarios
            if not images and isinstance(top_shot, str):
                images.append(top_shot)
            answer = clean if body is answer else dict(answer, result=clean)
        result: dict = {"content": [{"type": "text", "text": json.dumps(answer, ensure_ascii=False, indent=2)}]}
        if isinstance(answer, dict):
            result["structuredContent"] = answer
        for image in images:
            result["content"].append({"type": "image", "mimeType": "image/png", "data": image})
        if is_error:
            result["isError"] = True
        self._result(req_id, result)

    def _start_local_job(self, req_id, name: str, arguments: dict) -> None:
        """Run a wrapper tool as a job of its own process; a run that ends at once answers as itself."""
        try:
            job_id = jobs.start(name, arguments)
            answer, failed = jobs.status(job_id, jobs.INLINE_SECONDS)
        except OSError as exc:
            self._tool_error(req_id, f"{name} could not start a background job: {exc}")
            return
        if answer.get("status") == "succeeded" and "result" in answer:
            self._json_result(req_id, answer["result"])
        elif failed:
            self._tool_error(req_id, answer.get("error") or f"{name} failed")
        else:
            answer["message"] = "started as a background job"
            self._job_events.remember(answer)
            self._json_result(req_id, answer)

    def _job_event_status(self, job_id: str) -> dict | None:
        """Read a job without starting EDT or making a bridge worker wait for it."""
        if jobs.is_local(job_id):
            answer, _ = jobs.status(job_id, 0)
        else:
            reply = self.backend.forward({
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": jobs.STATUS_TOOL, "arguments": {"jobId": job_id, "waitSeconds": 0}},
            }, timeout=5)
            # A failed EDT job carries its final status in an isError tool result.
            answer = job_events.tool_payload(reply, allow_error=True)
        if isinstance(answer, dict) and answer.get("jobId") == job_id:
            return answer
        return None

    def _job_call(self, req_id, name: str, arguments: dict) -> bool:
        """Answer edt_job_status or edt_cancel_job here when the wrapper can; False leaves it to the bridge.

        A wrapper job is answered from its directory. The list joins the jobs of the bridge and of the
        wrapper. A bridge job with no EDT running is lost with the EDT that ran it, and asking would start
        a new EDT only to hear that."""
        job_id = arguments.get("jobId")
        if name == jobs.STATUS_TOOL and not job_id:
            answer = {"jobs": jobs.listing()}
            if self.backend.is_up():
                try:
                    bridge = json.loads(self.backend.call_tool(jobs.STATUS_TOOL, {}))
                    answer = {"run": bridge.get("run"), "jobs": (bridge.get("jobs") or []) + answer["jobs"]}
                except (RuntimeError, ValueError) as exc:
                    answer["bridgeJobs"] = f"the bridge did not list its jobs: {exc}"
            else:
                answer["bridgeJobs"] = "no EDT is running, so the bridge has no jobs"
            self._json_result(req_id, answer)
            return True
        if not isinstance(job_id, str):
            return False
        if jobs.is_local(job_id):
            if name == jobs.STATUS_TOOL:
                answer, failed = jobs.status(job_id, arguments.get("waitSeconds", jobs.DEFAULT_WAIT_SECONDS))
            else:
                answer, failed = jobs.cancel(job_id)
            if isinstance(answer, str):
                self._tool_error(req_id, answer)
            else:
                self._json_result(req_id, answer, failed)
            return True
        if not self.backend.is_up():
            self._tool_error(req_id, f"no EDT is running here, so the bridge job {job_id.strip()} ended with the "
                             "EDT that ran it and its result is lost. Run the call again.")
            return True
        return False

    def _call_plugin(self, req_id, tool: plugins.Tool, arguments: dict) -> None:
        """Run a plugin tool and report as a normal tool result."""
        descriptor = tool.descriptor()
        arguments = strip_client_metadata_arguments(tool.name, arguments, tools=[descriptor])
        misnamed = unknown_arguments(tool.name, arguments, tools=[descriptor])
        if misnamed:
            self._tool_error(req_id, misnamed)
            return
        try:
            arguments = tool.normalize_arguments(arguments)
            if plugins.wants_bridge(tool.handler):
                answer = tool.handler(arguments, bridge=self.backend.call_tool)
            else:
                answer = tool.handler(arguments)
        except Exception as exc:  # a plugin must not take the server loop down
            self._tool_error(req_id, f"{tool.name} failed: {exc}")
            return
        text = answer if isinstance(answer, str) else json.dumps(
            answer, ensure_ascii=False, indent=2)
        payload: dict = {"content": [{"type": "text", "text": text}]}
        if isinstance(answer, dict):
            payload["structuredContent"] = answer
        else:
            _attach_structured_content(payload)
        self._result(req_id, payload)

    def _forward_tools_list(self, message: dict, req_id) -> None:
        """Forward tools/list and add the tools the wrapper serves itself.

        The wrapper's own and plugin descriptors win over a bridge tool of the same
        name: the dispatch never forwards those names, so the listing has to match it.
        """
        try:
            reply = self.backend.forward(message)
        except (OSError, ValueError) as exc:
            log(f"live tool catalog unavailable: {request_failure(exc)}")
            self._result(req_id, {"tools": self._offline_descriptors()})
            return
        result = reply.get("result")
        if isinstance(result, dict) and isinstance(result.get("tools"), list):
            for tool in result["tools"]:
                if isinstance(tool, dict) and isinstance(tool.get("name"), str):
                    props = tool.get("inputSchema", {}).get("properties", {})
                    if isinstance(props, dict):
                        self._bridge_declared[tool["name"]] = set(props)
            local = self._local_descriptors()
            local_names = {tool["name"] for tool in local}
            shadowed = sorted(tool.get("name") for tool in result["tools"]
                              if tool.get("name") in local_names)
            if shadowed:
                log("bridge tools shadowed by the wrapper or a plugin: " + ", ".join(shadowed))
            result["tools"] = self._annotated_descriptors(
                self._bridge_shown([tool for tool in result["tools"] if tool.get("name") not in local_names])
                + self._shown(local))
        reply.setdefault("jsonrpc", "2.0")
        reply["id"] = req_id
        self._send(reply)

    def _forward_or_error(self, message: dict, req_id) -> None:
        try:
            reply = self.backend.forward(message)
        except (OSError, ValueError) as exc:
            if message.get("method") == "tools/call":
                params = message.get("params") or {}
                detail = f"edt-bridge request failed: {request_failure(exc)}"
                hint = offline_tool_hint(params.get("name"), self._plugin_tools, self._toolset)
                if hint:
                    detail = f"{detail} {hint}"
                self._tool_error(req_id, detail)
            else:
                self._error(req_id, -32000, f"edt-bridge request failed: {request_failure(exc)}")
            return
        params = message.get("params") or {}
        if message.get("method") == "tools/call" and params.get("name") == toolsets.HELP_TOOL:
            # The bridge judged the name against its own tools, and the tool against its own
            # variable; the answer is completed with what this wrapper serves and selects.
            arguments = params.get("arguments")
            toolsets.add_wrapper_names(
                reply.get("result"), arguments.get("tool") if isinstance(arguments, dict) else None,
                [tool["name"] for tool in self._local_descriptors()])
            toolsets.agree_with_selection(reply.get("result"), self._toolset, self._unavailable_references())
        elif message.get("method") == "tools/call" and toolsets.has_advisory(params.get("name")):
            toolsets.annotate_advisory(params["name"], reply.get("result"), self._toolset,
                                       self._unavailable_references())
        if message.get("method") == "tools/call":
            _enhance_bridge_reply(params.get("name"), params.get("arguments") or {}, reply)
            _attach_structured_content(reply.get("result"))
        if req_id is not None:
            arguments = params.get("arguments")
            if (self._job_events.enabled and message.get("method") == "tools/call"
                    and isinstance(arguments, dict) and arguments.get("async") is True):
                answer = job_events.tool_payload(reply)
                if answer.get("message") == "started as a background job" and answer.get("tool") == params.get("name"):
                    self._job_events.remember(answer)
            reply.setdefault("jsonrpc", "2.0")
            reply["id"] = req_id
            self._send(reply)

    # -- main loop -------------------------------------------------------

    def _serve(self, message: dict) -> None:
        try:
            self.handle(message)
        except Exception as exc:  # keep serving no matter what one request does
            log(f"handler crashed: {exc!r}")
            if message.get("id") is not None:
                self._error(message.get("id"), -32000, f"internal error: {exc}")

    def run(self) -> int:
        # Requests are served on a small pool, not one after another on the reading thread. A
        # long tool held the whole wrapper: edt_project_errors refreshes the project, builds it
        # and waits for validation to settle - minutes on a large configuration - and every
        # later request sat unread on stdin until it returned, so the client timed them out
        # while the bridge itself was answering other calls in under a second. JSON-RPC matches
        # an answer to its request by id, so replies may come back out of order; writing them
        # is already serialized by _out_lock, and a headless start by the backend's own lock.
        pool = ThreadPoolExecutor(max_workers=MAX_INFLIGHT, thread_name_prefix="edt-bridge")
        try:
            for raw in sys.stdin:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    message = json.loads(raw)
                except ValueError:
                    log(f"dropping a non-JSON line ({len(raw)} chars)")
                    continue
                if not isinstance(message, dict):
                    continue
                # Register event streams in wire order so a following cancellation cannot race ahead.
                if message.get("method") in ("initialize", "events/stream", "notifications/cancelled"):
                    self._serve(message)
                else:
                    pool.submit(self._serve, message)
        finally:
            self._job_events.close()
            # stdin is closed: the client is gone. What was already accepted still runs to the
            # end (the interpreter waits for the pool at exit) - a request is not dropped just
            # because it was the last one read.
            pool.shutdown(wait=False)
        return 0


def apply_connection_options(args) -> None:
    """Move the shared connection flags into the environment Backend reads at construction."""
    if getattr(args, "workspace", None):
        os.environ["EDT_BRIDGE_WORKSPACE"] = args.workspace
    if getattr(args, "edt_dir", None):
        os.environ["EDT_BRIDGE_EDT_DIR"] = args.edt_dir
    if getattr(args, "port", None):
        os.environ["EDT_BRIDGE_PORT"] = str(args.port)
    if getattr(args, "start_timeout", None):
        os.environ["EDT_BRIDGE_START_TIMEOUT"] = str(args.start_timeout)
    if getattr(args, "no_autostart", False):
        os.environ["EDT_BRIDGE_AUTOSTART"] = "0"
    if getattr(args, "allow_empty_workspace", False):
        os.environ["EDT_BRIDGE_ALLOW_EMPTY_WORKSPACE"] = "1"
    if getattr(args, "heap", None):
        os.environ["EDT_BRIDGE_HEAP"] = args.heap
    if getattr(args, "vmargs", None):
        os.environ["EDT_BRIDGE_VMARGS"] = args.vmargs


def build_parser() -> argparse.ArgumentParser:
    """The server-mode parser (no command); separate from main so tests can walk it."""
    parser = i18n.ArgumentParser(
        prog="edt-bridge-mcp",
        usage=i18n.t("server.usage"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=i18n.t("server.description"),
        epilog=i18n.t("server.epilog"),
    )
    cli.add_connection_flags(parser)
    parser.add_argument("--version", action="version", help=i18n.t("version"),
                        version=f"%(prog)s {__version__}")
    return parser


ALL_COMMANDS = (*cli.COMMANDS, "self-update")


def split_command(argv: list[str]) -> tuple[str | None, list[str]]:
    """The command and the arguments to give it, with the shared options on EITHER side.

    The help says the connection options belong to the server mode and to every command, which
    reads as "in any order" - but the command used to be looked for in the first position only,
    so ``--port 8770 status`` answered "unrecognized arguments: status". An option that TAKES a
    value is skipped together with its value, or the port number would be read as the command;
    the option names come from the parser itself, so a new one is covered without a list here.
    """
    takes_value = {
        name
        for action in cli.build_parser("call")._actions
        if action.nargs != 0
        for name in action.option_strings
    }
    skip = False
    for i, token in enumerate(argv):
        if skip:
            skip = False
            continue
        if token.startswith("-") and token != "-":
            skip = "=" not in token and token in takes_value
            continue
        if token in ALL_COMMANDS:
            return token, argv[:i] + argv[i + 1:]
        # A bare word that is no command: the server parser says so in its own words.
        return None, argv
    return None, argv


def main() -> int:
    force_utf8_streams()
    command, rest = split_command(sys.argv[1:])
    if command == "self-update":
        from . import update
        args = update.parse_args(rest)
        apply_connection_options(args)
        return update.run(args)
    if command:
        return cli.run(command, rest)
    args = build_parser().parse_args()
    apply_connection_options(args)

    backend = Backend()
    log(f"port {backend.port}, autostart {'on' if backend.autostart else 'off'}, "
        f"workspace {backend.workspace or '<unset>'}")
    return StdioServer(backend).run()


if __name__ == "__main__":
    raise SystemExit(main())
