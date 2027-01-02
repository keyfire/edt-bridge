"""Isolated Apache publication, port allocation, worker permissions, and browser/Apache error logs."""

from __future__ import annotations

import contextlib
import os
import re
import socket
import tempfile
import time
import weakref
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

from .._file_copy import fast_copyfile
from ._hooks import facade_attr, playwright_error_type

_FACADE = "edt_bridge_mcp.native_web"


ENV_HTTPD = "EDT_BRIDGE_TEST_WEB_HTTPD"


TEST_PORT = 1538


DEFAULT_TEST_PORTS = (TEST_PORT, TEST_PORT + 1)


_MAX_TEST_PORTS = 64


COPY_PREFIX = "edt-bridge-web-"


DEFAULT_VIEWPORT = (1280, 900)


INTERFACE_FLAGS = {"taxi": "iTaxi", "v85": "i85"}


class WebError(Exception):
    def __init__(self, status, message, details=None):
        super().__init__(message)
        self.status = status
        #: Fields the answer of the tool carries besides the status and the message.
        self.details = details or {}


def client_url(port, client_id, navigation_link, language, user, interface=None):
    locale = "ru_RU" if language.casefold().startswith("ru") else "en_US"
    flags = ["TestClient"]
    if interface is not None:
        if interface not in INTERFACE_FLAGS:
            raise ValueError("interface must be taxi or v85.")
        flags.append(INTERFACE_FLAGS[interface])
    query = "&".join([*flags, urlencode({"TestClientID": client_id, **({"N": user} if user else {})})])
    fragment = "#" + quote(navigation_link, safe="/.:?=&") if navigation_link else ""
    return f"http://127.0.0.1:{port}/test/{locale}/?{query}{fragment}"


def validate_external_url(url):
    """Validate an external published 1C web client URL (http/https, no embedded credentials)."""
    if not isinstance(url, str) or not url.strip() or any(ch in url for ch in " \t\r\n\x00"):
        raise ValueError("webUrl must be a valid http:// or https:// URL without whitespace.")
    cleaned = url.strip()
    parts = urlsplit(cleaned)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise ValueError("webUrl must start with http:// or https:// and include a host name.")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Do not embed credentials in webUrl; pass user and passwordEnv instead.")
    return cleaned


def external_stand_url(base_url, navigation_link=None, *, interface=None):
    """Build the target URL for an external published web stand without embedding secrets."""
    cleaned = validate_external_url(base_url)
    parts = urlsplit(cleaned)
    query_items = [item for item in parts.query.split("&") if item]
    if interface is not None:
        if interface not in INTERFACE_FLAGS:
            raise ValueError("interface must be taxi or v85.")
        flag = INTERFACE_FLAGS[interface]
        if flag not in query_items:
            query_items.append(flag)
    fragment = quote(navigation_link, safe="/.:?=&") if navigation_link else parts.fragment
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", "&".join(query_items), fragment))


def _worker_ids():
    if getattr(os, "geteuid", lambda: -1)() != 0:
        return None
    import pwd

    try:
        worker = pwd.getpwnam("www-data")
    except KeyError as error:
        raise WebError("dependency_missing", "Apache needs the www-data worker account.") from error
    return worker.pw_uid, worker.pw_gid


def allow_worker_read(path):
    """Make a file or directory under the web temp root readable by Apache's www-data worker."""
    ids = _worker_ids()
    if ids is not None:
        os.chown(path, *ids)


def allow_worker_tree(directory):
    """Make a directory and every file inside it owned by Apache's www-data worker."""
    ids = _worker_ids()
    if ids is None:
        return
    root = Path(directory)
    os.chown(root, *ids)
    for path in root.rglob("*"):
        os.chown(path, *ids)


def stage_launcher_files(web_root, external):
    """Stage an external object inside the web temp root so Apache's worker can read it."""
    folder = Path(web_root) / "launcher"
    folder.mkdir(mode=0o700, exist_ok=True)
    staged = folder / Path(external).name
    facade_attr(_FACADE, "fast_copyfile", fast_copyfile)(external, staged)
    allow_read = facade_attr(_FACADE, "allow_worker_read", allow_worker_read)
    for path in (folder, staged):
        allow_read(path)
    return folder, staged


def copy_infobase(stack, source):
    root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=COPY_PREFIX)))
    base = root / "base"
    base.mkdir(mode=0o700)
    facade_attr(_FACADE, "fast_copyfile", fast_copyfile)(source / "1Cv8.1CD", base / "1Cv8.1CD")
    ids = _worker_ids()
    if ids is not None:
        root.chmod(0o711)
        for path in (base, base / "1Cv8.1CD"):
            os.chown(path, *ids)
    return root, base


def use_infobase_in_place(stack, source):
    """Prepare a temporary Apache root while serving an already isolated throwaway infobase in place."""
    root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=COPY_PREFIX)))
    base = Path(source).resolve()
    ids = _worker_ids()
    if ids is not None:
        root.chmod(0o711)
        facade_attr(_FACADE, "allow_worker_tree", allow_worker_tree)(base)
    return root, base


def _quote_config(path):
    value = str(path)
    if any(char in value for char in '\r\n"\\$'):
        raise WebError("web_publication_failed", "Apache paths cannot contain quotes, backslashes or dollar signs.")
    return f'"{value}"'


def _apache_config(folder, base, port, modules, wsap):
    pub = folder / "publication"
    pub.mkdir(mode=0o755)
    descriptor = pub / "default.vrd"
    ET.ElementTree(ET.Element("point", {
        "xmlns": "http://v8.1c.ru/8.2/virtual-resource-system", "base": "/test", "ib": f'File="{base}";',
        "allowexecutescheduledjobs": "off",
    })).write(descriptor, encoding="utf-8", xml_declaration=True)
    unixd = modules / "mod_unixd.so"
    load_unixd = f"LoadModule unixd_module {_quote_config(unixd)}" if unixd.is_file() else ""
    # Apache runs one worker: the test socket and the browser session must share a process.
    return f"""
ServerRoot {_quote_config(folder)}
Listen 127.0.0.1:{port}
ServerName 127.0.0.1
PidFile {_quote_config(folder / "httpd.pid")}
ErrorLog {_quote_config(folder / "httpd-error.log")}
LoadModule mpm_event_module {_quote_config(modules / "mod_mpm_event.so")}
LoadModule authz_core_module {_quote_config(modules / "mod_authz_core.so")}
LoadModule alias_module {_quote_config(modules / "mod_alias.so")}
{load_unixd}
LoadModule _1cws_module {_quote_config(wsap)}
{"User www-data" if os.geteuid() == 0 else ""}
{"Group www-data" if os.geteuid() == 0 else ""}
ServerLimit 1
ThreadLimit 64
StartServers 1
ThreadsPerChild 64
MinSpareThreads 1
MaxSpareThreads 64
MaxRequestWorkers 64
Alias "/test" {_quote_config(str(pub) + "/")}
<Directory {_quote_config(pub)}>
    AllowOverride None
    Options None
    Require all granted
    SetHandler 1c-application
    ManagedApplicationDescriptor {_quote_config(descriptor)}
</Directory>
"""


def _accepting(port):
    with socket.socket() as listener:
        listener.settimeout(0.2)
        return listener.connect_ex(("127.0.0.1", port)) == 0


def wait_for_browser(page, seconds, failure=None):
    if failure is None:
        failure = playwright_error_type()
    try:
        # Sync Playwright dispatches request interception callbacks only while its event loop runs.
        page.wait_for_timeout(max(1, int(seconds * 1000)))
    except failure as error:
        raise WebError("session_exited", "The browser closed during the form check.") from error


def _wait_port(process, port, deadline, owns_listener=None, pause=time.sleep):
    accept_fn = facade_attr(_FACADE, "_accepting", _accepting)
    while process.poll() is None and time.monotonic() < deadline:
        if (owns_listener is None or owns_listener(process, port)) and accept_fn(port):
            return
        pause(min(0.1, max(0.0, deadline - time.monotonic())))
    if process.poll() is not None:
        raise WebError("web_publication_failed", f"Apache exited with code {process.returncode} while opening port {port}.")
    raise WebError("web_publication_failed", f"Apache did not open port {port} before the time limit.")


def _milliseconds(deadline):
    return max(1, int((deadline - time.monotonic()) * 1000))


def _parse_test_ports(text):
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return ()
    ports = []
    seen = set()
    for elem in root.iter():
        tag = elem.tag.rsplit("}", 1)[-1]
        if tag != "testports":
            continue
        raw = (elem.attrib.get("range") or "").strip()
        for chunk in re.split(r"[,;\s]+", raw):
            if not chunk:
                continue
            match = re.fullmatch(r"(\d+)(?:[:-](\d+))?", chunk)
            if not match:
                continue
            start = int(match.group(1))
            end = int(match.group(2)) if match.group(2) else start
            if not (1 <= start <= end <= 65535):
                continue
            for port in range(start, end + 1):
                if port not in seen:
                    seen.add(port)
                    ports.append(port)
                    if len(ports) >= _MAX_TEST_PORTS:
                        return tuple(ports)
    return tuple(ports)


def _test_ports(platform):
    platform_path = Path(platform)
    candidates = [
        platform_path / "conf" / "testcfg.xml",
        platform_path.parent.parent / "conf" / "testcfg.xml",
        Path("/opt/1cv8/conf/testcfg.xml"),
    ]
    for candidate in candidates:
        try:
            if candidate.is_file():
                parsed = _parse_test_ports(candidate.read_text(encoding="utf-8", errors="replace"))
                if parsed:
                    return parsed
        except OSError:
            continue
    return DEFAULT_TEST_PORTS


def _wait_slot(ports, deadline, pause=time.sleep):
    accept_fn = facade_attr(_FACADE, "_accepting", _accepting)
    while True:
        if any(not accept_fn(port) for port in ports):
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            span = f"{ports[0]}–{ports[-1]}" if len(ports) > 1 else str(ports[0])
            raise WebError("web_publication_failed", f"All web test ports ({span}) are already in use.")
        pause(min(0.25, remaining))


def _wait_test_port(process, ports, deadline, owns_listener=None, pause=time.sleep):
    started = time.monotonic()
    initial_budget = max(0.0, deadline - started)
    accept_fn = facade_attr(_FACADE, "_accepting", _accepting)
    while process.poll() is None and time.monotonic() < deadline:
        for port in ports:
            if (owns_listener is None or owns_listener(process, port)) and accept_fn(port):
                return port
        pause(min(0.1, max(0.0, deadline - time.monotonic())))
    if process.poll() is not None:
        raise WebError("web_publication_failed", f"Apache exited with code {process.returncode} while opening a web test port.")
    waited = max(0.0, time.monotonic() - started)
    span = f"{ports[0]}–{ports[-1]}" if len(ports) > 1 else str(ports[0])
    budget_note = (
        f"; remaining budget at client start was {initial_budget:.1f}s, increase timeoutSeconds for heavy configurations or extensions"
        if initial_budget < 90.0 else ""
    )
    raise WebError(
        "web_publication_failed",
        f"Apache did not open a web test port ({span}) before the time limit (waited {waited:.1f}s{budget_note}).",
        {
            "waitedSeconds": round(waited, 2),
            "remainingBudgetAtStartSeconds": round(initial_budget, 2),
        },
    )


_PANEL_MESSAGES_JS = r"""
() => {
    const shown = node => {
        if (!node || !node.isConnected) return false;
        const style = getComputedStyle(node);
        return style.display !== "none" && style.visibility === "visible" && node.getClientRects().length > 0;
    };
    const clean = text => String(text || "").replace(/\u00a0/g, " ").replace(/[ \t\r\n]+/g, " ").trim();
    const seen = new Set();
    const out = [];
    for (const panel of document.querySelectorAll("#messageCell, [id$=messageCell]")) {
        if (!shown(panel)) continue;
        let lines = [...panel.querySelectorAll(".gridBody .gridLine")].filter(shown);
        if (!lines.length) {
            lines = [...panel.querySelectorAll(".messageText, .messageLine, [role=listitem]")].filter(shown);
        }
        for (const line of lines) {
            const text = clean(line.innerText);
            if (text && !seen.has(text)) {
                seen.add(text);
                out.push(text);
            }
        }
    }
    return out;
}
"""


_CONSOLE_ERRORS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


_MAX_CONSOLE_ERRORS = 25


_APACHE_ERROR_LOGS: dict[str, str] = {}


_APACHE_NOISE_RE = re.compile(
    r"(?:mpm_event:notice|resuming normal operations|caught SIGTERM|shutting down"
    r"|AH00489:|AH00491:|AH00094:|AH00558:)",
    re.IGNORECASE,
)


def _stash_apache_error_log(root, log_path) -> None:
    """Capture the tail of httpd-error.log right after Apache exits and before TemporaryDirectory cleanup."""
    key = str(root)
    with contextlib.suppress(OSError):
        path = Path(log_path)
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            if text.strip():
                if len(_APACHE_ERROR_LOGS) >= 32:
                    _APACHE_ERROR_LOGS.pop(next(iter(_APACHE_ERROR_LOGS)), None)
                _APACHE_ERROR_LOGS[key] = text[-16_000:]


def consume_apache_error_log(root) -> str:
    """Return and remove the stashed httpd-error.log tail for ``root``, or fall back to scanning disk."""
    if root is None:
        return ""
    key = str(root)
    stashed = _APACHE_ERROR_LOGS.pop(key, "")
    if stashed:
        return stashed
    root_path = Path(root)
    candidates = [root_path / "httpd-error.log"]
    with contextlib.suppress(OSError):
        candidates.extend(sorted(root_path.glob("apache-*/httpd-error.log")))
    for cand in candidates:
        with contextlib.suppress(OSError):
            if cand.is_file():
                text = cand.read_text(encoding="utf-8", errors="replace")
                if text.strip():
                    return text[-16_000:]
    return ""


def extract_relevant_apache_errors(raw_text: str, *, max_lines: int = 15, max_chars: int = 1500) -> str:
    """Filter routine Apache startup/shutdown notices and return a compact relevant tail."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        return ""
    relevant = []
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line or _APACHE_NOISE_RE.search(line):
            continue
        relevant.append(line)
    if not relevant:
        return ""
    tail = relevant[-max(1, int(max_lines)):]
    joined = "\n".join(tail)
    return joined[-max_chars:] if len(joined) > max_chars else joined


def format_console_errors(lines) -> list[str]:
    """Deduplicate identical browser console error lines as '<line> (xN)' preserving first-seen order."""
    counts: dict[str, int] = {}
    order: list[str] = []
    for raw in lines or ():
        line = str(raw or "").strip()
        if not line:
            continue
        if line not in counts:
            counts[line] = 1
            order.append(line)
        else:
            counts[line] += 1
    return [f"{line} (x{counts[line]})" if counts[line] > 1 else line for line in order]


def install_console_observer(page) -> None:
    """Capture browser console errors and uncaught page errors for diagnostics."""
    on = getattr(page, "on", None)
    if not callable(on):
        return
    try:
        if page in _CONSOLE_ERRORS:
            return
        bucket: deque[str] = deque(maxlen=_MAX_CONSOLE_ERRORS)
        _CONSOLE_ERRORS[page] = bucket
    except TypeError:
        return

    def _on_console(msg) -> None:
        with contextlib.suppress(Exception):
            kind = str(getattr(msg, "type", "") or "").lower()
            if kind in ("error", "assert"):
                text = str(getattr(msg, "text", "") or "").strip()
                if text:
                    bucket.append(f"console.{kind}: {text[:400]}")

    def _on_pageerror(err) -> None:
        with contextlib.suppress(Exception):
            text = str(err or "").strip()
            if text:
                bucket.append(f"pageerror: {text[:400]}")

    with contextlib.suppress(Exception):
        on("console", _on_console)
        on("pageerror", _on_pageerror)


def recent_console_errors(page, limit: int = 10) -> list[str]:
    """Return the most recent deduplicated browser console / page errors recorded for ``page``."""
    if page is None:
        return []
    try:
        bucket = _CONSOLE_ERRORS.get(page)
    except TypeError:
        return []
    if not bucket:
        return []
    return format_console_errors(list(bucket))[-max(1, int(limit)):]


def read_panel_messages(page, flt=None) -> list[str]:
    """Read visible 1C message-panel entries from any visible #messageCell in the web client DOM."""
    if page is None or not callable(getattr(page, "evaluate", None)):
        return []
    try:
        raw = page.evaluate(_PANEL_MESSAGES_JS)
    except Exception:  # noqa: BLE001
        return []
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        text = str(item or "").strip()
        if not text:
            continue
        if flt is not None:
            text = flt.text(text)
        if text and text not in out:
            out.append(text)
    return out
