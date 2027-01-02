"""Playwright browser session lifecycle: Apache start, external stand login, navigation, and form closing."""

from __future__ import annotations

import contextlib
import os
import secrets
import tempfile
import time
import weakref
from pathlib import Path
from urllib.parse import quote, urlsplit

from ._hooks import facade_attr, playwright_error_type
from .apache_pub import (
    DEFAULT_VIEWPORT,
    ENV_HTTPD,
    WebError,
    _apache_config,
    _milliseconds,
    _stash_apache_error_log,
    _test_ports,
    _wait_port,
    _wait_slot,
    _wait_test_port,
    client_url,
    external_stand_url,
    install_console_observer,
    wait_for_browser,
)
from .web_dialogs import (
    OPEN_STEP_MS,
    V85_MENU_STEP_MS,
    _answer_start_windows,
    _dismiss_known_start_dialogs,
    _find_button_by_captions,
    _window_titles,
)
from .web_dom_runner import ensure_notification_observer, install_notification_observer

_FACADE = "edt_bridge_mcp.native_web"


_CDP_SESSIONS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


_FROZEN_PAGES: weakref.WeakSet = weakref.WeakSet()


_NAVIGATE_HASH_JS = r"""
fragment => {
    const target = "#" + fragment;
    if (window.location.hash === target) {
        history.replaceState(null, "", window.location.pathname + window.location.search);
    }
    window.location.hash = target;
}
"""


_GOTO_URL_INPUT_SEL = 'input[id$="_CurrentUrlContent_i0"]'


_GOTO_URL_BUTTON_SEL = '[id$="_GotoUrl"]'


_GOTO_URL_READY_BUTTON_SEL = '[id$="_GotoUrl"]:not(.pressDisabled)'


_FIND_DISCARD_DIALOG_JS = r"""
() => {
    for (const el of document.querySelectorAll("[data-edt-bridge-fdiscard]")) {
        el.removeAttribute("data-edt-bridge-fdiscard");
    }
    const clean = text => String(text || "").replace(/\s+/g, " ").trim();
    const shown = node => {
        if (!node || !node.isConnected) return false;
        const style = getComputedStyle(node);
        return style.display !== "none" && style.visibility === "visible" && node.getClientRects().length > 0;
    };
    const isShell = node => {
        if (!node || node === document.body || node === document.documentElement) return true;
        return Boolean(node.querySelector(
            "#themesCell, #captionbar, #openedCell, #sidebar, #sidebarCell, #openbar, #openbarCell, #mainWorkArea"
        ));
    };
    const effectiveZ = node => {
        let best = 0;
        for (let cur = node; cur && cur !== document.body && cur !== document.documentElement; cur = cur.parentElement) {
            const z = Number(getComputedStyle(cur).zIndex);
            if (Number.isFinite(z) && z > best) best = z;
        }
        return best;
    };
    const DISCARD_CAPTIONS = new Set(["нет", "no", "не сохранять", "don't save"]);
    const CONFIRM_CAPTIONS = new Set(["да", "yes", "сохранить", "save", "отмена", "cancel"]);
    const HEADER_SEL = "[id$=headerTopLine], .dialogHeader, .boxHeader, .winHeader, .modalHeader";
    const BUTTON_SEL = "a.press, .press, button, [role=button], input[type=button], input[type=submit]";
    const modalSurface = document.getElementById("modalSurface");
    const modalVisible = shown(modalSurface);
    const modalZ = modalVisible ? effectiveZ(modalSurface) : 0;

    const containers = [];
    for (const sel of [
        "[id^=ps][id$=win].surfaceBlack",
        "[id^=ps][id$=win]",
        "[role=dialog], [role=alertdialog], .messageBox, .msgBox",
    ]) {
        for (const node of document.querySelectorAll(sel)) {
            if (!shown(node) || isShell(node)) continue;
            if (sel === "[id^=ps][id$=win]" && modalVisible && effectiveZ(node) < modalZ) continue;
            if (!containers.some(item => item.node === node)) {
                containers.push({node, z: effectiveZ(node)});
            }
        }
    }
    containers.sort((a, b) => b.z - a.z);
    for (const {node} of containers) {
        const raw = [...node.querySelectorAll(BUTTON_SEL)].filter(el => shown(el) && !el.closest(HEADER_SEL));
        const buttons = [];
        for (const el of raw) {
            if (raw.some(other => other !== el && other.contains(el))) continue;
            const enabled = !el.disabled
                && !el.classList.contains("pressDisabled")
                && el.getAttribute("aria-disabled") !== "true";
            if (!enabled) continue;
            const caption = el.matches("input[type=button], input[type=submit]")
                ? clean(el.value)
                : (clean(el.innerText) || clean(el.getAttribute("title") || "") || clean(el.getAttribute("aria-label") || ""));
            if (caption) buttons.push({el, caption, low: caption.toLowerCase()});
        }
        const discardBtn = buttons.find(btn => DISCARD_CAPTIONS.has(btn.low));
        const hasCompanion = buttons.some(btn => CONFIRM_CAPTIONS.has(btn.low));
        if (discardBtn && hasCompanion) {
            discardBtn.el.setAttribute("data-edt-bridge-fdiscard", "1");
            return {caption: discardBtn.caption};
        }
    }
    return null;
}
"""


_FIND_CLOSABLE_FORM_JS = r"""
opts => {
    for (const el of document.querySelectorAll("[data-edt-bridge-fclose]")) {
        el.removeAttribute("data-edt-bridge-fclose");
    }
    for (const el of document.querySelectorAll("[data-edt-bridge-factive]")) {
        el.removeAttribute("data-edt-bridge-factive");
    }
    const clean = text => String(text || "").replace(/\s+/g, " ").trim();
    const norm = text => clean(text).replace(/\s*\*$/, "").toLowerCase();
    const shown = node => {
        if (!node || !node.isConnected) return false;
        const style = getComputedStyle(node);
        return style.display !== "none" && style.visibility === "visible" && node.getClientRects().length > 0;
    };
    const isShell = node => {
        if (!node || node === document.body || node === document.documentElement) return true;
        return Boolean(node.querySelector(
            "#themesCell, #captionbar, #openedCell, #sidebar, #sidebarCell, #openbar, #openbarCell, #mainWorkArea"
        ));
    };
    const effectiveZ = node => {
        let best = 0;
        for (let cur = node; cur && cur !== document.body && cur !== document.documentElement; cur = cur.parentElement) {
            const z = Number(getComputedStyle(cur).zIndex);
            if (Number.isFinite(z) && z > best) best = z;
        }
        return best;
    };
    const keptSet = new Set((opts && opts.keptTitles ? opts.keptTitles : []).map(norm).filter(Boolean));
    const skipSet = new Set(opts && opts.skipIds ? opts.skipIds : []);
    const HOME_TITLES = new Set(["начальная страница", "start page", "home page", "рабочий стол", "desktop"]);
    const SHELL_BAR_SEL = "#captionbar, #toolbar, #toolbarCell, #sidebar, #sidebarCell, #themesCell";
    const HEADER_SEL = "[id$=headerTopLine], .dialogHeader, .boxHeader, .winHeader, .modalHeader";
    const TITLE_SEL = "[id$=headerTopLine_title], [id$=captionText], .dialogTitle, .boxTitle, [role=heading]";
    const CLOSE_SEL = [
        "[id$=headerTopLine_close]", "[id$=captionClose]", "[id$=CloseButton]", "[id$=cmd_close]",
        ".closeBtn", ".dialogClose", ".winClose", ".modalClose",
        "[data-action=close]", "button[aria-label=Close]", "button[aria-label='Закрыть']",
        "a[title='Закрыть']", "a[title='Close']", "button[title='Закрыть']", "button[title='Close']",
    ].join(", ");
    const TAB_CLOSE_SEL = [
        "[id$=_close]", "[id$=close]", ".close", ".openedClose", ".closeBtn", ".tabClose",
        "[title^='Закрыть']", "[title^='Close']", "[aria-label^='Закрыть']", "[aria-label^='Close']",
    ].join(", ");

    const readTitle = scope => {
        const el = scope.querySelector(TITLE_SEL);
        if (!el || !shown(el)) return "";
        return clean(
            el.getAttribute("title")
            || (el.dataset ? el.dataset.title : "")
            || (el.parentElement && el.parentElement.dataset ? el.parentElement.dataset.title : "")
            || el.innerText
        );
    };
    const isEnabled = el => !el.disabled
        && !el.classList.contains("pressDisabled")
        && el.getAttribute("aria-disabled") !== "true";
    const findCloseInScope = scope => {
        for (const candidate of scope.querySelectorAll(CLOSE_SEL)) {
            if (!shown(candidate) || !isEnabled(candidate)) continue;
            if (candidate.closest(SHELL_BAR_SEL)) continue;
            return candidate;
        }
        for (const header of scope.querySelectorAll(HEADER_SEL)) {
            if (header.closest(SHELL_BAR_SEL)) continue;
            for (const btn of header.querySelectorAll("button, a, [role=button]")) {
                if (!shown(btn) || !isEnabled(btn)) continue;
                const txt = clean(btn.innerText);
                const ttl = clean(btn.getAttribute("title") || btn.getAttribute("aria-label") || "").toLowerCase();
                if (txt === "×" || txt === "✕" || txt === "✖" || txt.toLowerCase() === "x"
                        || ttl === "close" || ttl.startsWith("close (")
                        || ttl === "закрыть" || ttl.startsWith("закрыть (")) {
                    return btn;
                }
            }
        }
        return null;
    };
    const findTabClose = (normTitle, preferActive) => {
        const barSels = ["#openbar", "#openedCell", ".openbar", "#dialogsPanel"];
        for (const barSel of barSels) {
            const bar = document.querySelector(barSel);
            if (!bar || !shown(bar)) continue;
            const tabSels = preferActive
                ? [".select", "[aria-selected='true']", "[role=tab]", ".openItem", "li", "div"]
                : ["[role=tab]", ".openItem", ".select", "[aria-selected='true']"];
            for (const tabSel of tabSels) {
                for (const tab of bar.querySelectorAll(tabSel)) {
                    if (!shown(tab)) continue;
                    const tabText = norm(
                        tab.getAttribute("title")
                        || (tab.dataset ? tab.dataset.title : "")
                        || tab.innerText
                    );
                    if (HOME_TITLES.has(tabText) || keptSet.has(tabText)) continue;
                    if (normTitle && tabText && tabText !== normTitle
                            && !tabText.includes(normTitle) && !normTitle.includes(tabText)) {
                        continue;
                    }
                    for (const btn of tab.querySelectorAll(TAB_CLOSE_SEL)) {
                        if (shown(btn) && isEnabled(btn)) return btn;
                    }
                }
            }
        }
        return null;
    };

    const entries = [];
    const seen = new Set();
    const addNodes = (selector, kind, priority) => {
        let domIndex = 0;
        for (const node of document.querySelectorAll(selector)) {
            domIndex += 1;
            if (!shown(node) || isShell(node) || seen.has(node)) continue;
            const rect = node.getBoundingClientRect();
            const inViewport = rect.width > 0 && rect.height > 0 && rect.right > 0 && rect.bottom > 0
                && rect.left < innerWidth && rect.top < innerHeight;
            if (!inViewport && kind === "docked") continue;
            seen.add(node);
            const title = readTitle(node);
            const key = node.id || `${kind}:${norm(title)}:${domIndex}`;
            entries.push({node, kind, priority, z: effectiveZ(node), domIndex, title, key, inViewport});
        }
    };
    addNodes("[id^=ps][id$=win]", "floating", 3);
    addNodes("[id^=workAreaDialog_]:not([id$=_div]):not([id$=formContent])", "dialog", 2);
    addNodes("[id^=workAreaItem_]:not([id$=formContent])", "docked", 1);

    entries.sort((a, b) => (b.priority - a.priority) || (b.z - a.z) || (b.domIndex - a.domIndex));

    for (const entry of entries) {
        if (skipSet.has(entry.key)) continue;
        const nTitle = norm(entry.title);
        if (HOME_TITLES.has(nTitle) || (nTitle && keptSet.has(nTitle))) continue;
        let closeBtn = findCloseInScope(entry.node);
        if (!closeBtn && entry.kind === "docked") {
            closeBtn = findTabClose(nTitle, entry.inViewport);
        }
        if (closeBtn) {
            closeBtn.setAttribute("data-edt-bridge-fclose", "1");
            return {action: "click", key: entry.key, title: entry.title, kind: entry.kind, count: entries.length};
        }
        if (entry.kind === "floating" || entry.kind === "dialog") {
            return {action: "escape", key: entry.key, title: entry.title, kind: entry.kind, count: entries.length};
        }
        if (entry.kind === "docked") {
            entry.node.setAttribute("data-edt-bridge-factive", "1");
            return {action: "ctrl_f4", key: entry.key, title: entry.title, kind: entry.kind, count: entries.length};
        }
    }
    return null;
}
"""


_LOGIN_USER_SELECTORS = (
    "#userName",
    'input[name="user"]',
    'input[name="username"]',
    'input[autocomplete="username"]',
)


_LOGIN_PASSWORD_SELECTORS = (
    "#userPassword",
    'input[name="password"]',
    'input[type="password"]',
)


_LOGIN_SUBMIT_SELECTORS = (
    "#okButton",
    'button[type="submit"]',
    'input[type="submit"]',
)


_LOGIN_SUBMIT_CAPTIONS = ("Войти", "ОК", "OK", "Log in", "Sign in")


_DEFAULT_PORTS = {"http": 80, "ws": 80, "https": 443, "wss": 443}


def _open_dialog_by_shortcut(page, timeout_ms, failure):
    """Try Ctrl+O and wait briefly for #fileSelectInput; return True when the upload input appeared."""
    page.keyboard.press("Control+o")
    file_input = page.locator("#fileSelectInput")
    wait_for = getattr(file_input, "wait_for", None)
    if callable(wait_for):
        try:
            wait_for(state="attached", timeout=min(5_000, timeout_ms))
            return True
        except failure:
            return False
    return bool(file_input.is_visible())


def _open_external(page, external, deadline, failure, *, interface=None):
    """Submit the upload dialog; the titles of the start windows answered on the way.

    The platform handles any subsequent security prompt. A window can open over the main window after the menu was
    pressed, so each attempt of File - Open first answers the start windows and closes a menu left open.
    """
    answered = []
    for attempt in range(3):
        answered += _answer_start_windows(page, deadline, failure)
        step = min(OPEN_STEP_MS, _milliseconds(deadline))
        if interface == "v85" and _open_dialog_by_shortcut(page, step, failure):
            break
        menu_step = min(V85_MENU_STEP_MS, step) if interface == "v85" else step
        try:
            page.locator("#captionbarMore").click(timeout=menu_step)
            page.locator("#FileButton").hover(timeout=menu_step)
            page.locator("#fileOpen").click(timeout=menu_step)
            break
        except failure:
            if attempt == 2 and _open_dialog_by_shortcut(page, min(5_000, _milliseconds(deadline)), failure):
                break
            if attempt == 2 or _milliseconds(deadline) <= 1_000:
                raise
            page.keyboard.press("Escape")
    page.locator("#fileSelectInput").set_input_files(str(external), timeout=_milliseconds(deadline))
    confirm = page.locator("#fileSelectDialogOk")
    if confirm.is_visible():
        # In Version 8.5, #fileSelectDialogOk is an <a> gated by the pressDisabled class until the file attaches.
        ready = page.locator("#fileSelectDialogOk:not(.pressDisabled)")
        wait_for = getattr(ready, "wait_for", None)
        if callable(wait_for):
            wait_for(state="visible", timeout=min(OPEN_STEP_MS, _milliseconds(deadline)))
        confirm.click(timeout=_milliseconds(deadline))
    return answered


def start(stack, paths, platform, navigation_link, external, user, language, deadline, spawn, free_port,
          owns_listener, *, interface=None, viewport=None):
    httpd = Path(os.environ.get(ENV_HTTPD, "/usr/local/apache2/bin/httpd")).resolve()
    modules = httpd.parent.parent / "modules"
    if not modules.is_dir() and httpd.name == "apache2":
        modules = Path("/usr/lib/apache2/modules")
    wsap = platform / "wsap24.so"
    if (not httpd.is_file() or not wsap.is_file() or
            any(not (modules / f"mod_{name}.so").is_file() for name in ("mpm_event", "authz_core", "alias"))):
        raise WebError("dependency_missing", f"Set {ENV_HTTPD} to Apache 2.4 with its event MPM, authz_core "
                                             "and alias modules. The platform installation needs wsap24.so.")
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as error:
        raise WebError("dependency_missing", "The web client requires Playwright and its Chromium browser.") from error
    test_ports = _test_ports(platform)
    _wait_slot(test_ports, deadline)
    root, base = paths
    folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="apache-", dir=root)))
    folder.chmod(0o711)
    # LIFO callback: runs right after Apache exits and before TemporaryDirectory removes folder.
    stack.callback(_stash_apache_error_log, root, folder / "httpd-error.log")
    port = free_port()
    config = folder / "httpd.conf"
    config.write_text(_apache_config(folder, base, port, modules, wsap), encoding="utf-8", newline="")
    process = spawn(stack, [str(httpd), "-f", str(config), "-DFOREGROUND"], os.environ, folder / "httpd-process.log")
    _wait_port(process, port, deadline, owns_listener)
    vp_width, vp_height = viewport if viewport is not None else DEFAULT_VIEWPORT
    try:
        playwright = stack.enter_context(sync_playwright())
        browser = playwright.chromium.launch(args=["--no-proxy-server"], timeout=_milliseconds(deadline))
        stack.callback(browser.close)
        page = browser.new_page(viewport={"width": vp_width, "height": vp_height},
                                accept_downloads=False, service_workers="block")
        install_console_observer(page)
        install_notification_observer(page)
        prefix = f"http://127.0.0.1:{port}/"
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(prefix) else route.abort())
        websocket_prefix = f"ws://127.0.0.1:{port}/"
        page.route_web_socket("**/*", lambda route:
                              route.connect_to_server() if route.url.startswith(websocket_prefix) else route.close())
        client_id = "EdtBridge" + secrets.token_hex(12)
        url = client_url(port, client_id, navigation_link, language, user, interface=interface)
        response = page.goto(url, wait_until="domcontentloaded", timeout=_milliseconds(deadline))
        ensure_notification_observer(page)
    except Error as error:
        raise WebError("web_publication_failed", "Chromium could not open the temporary publication.") from error
    if response is None or not response.ok:
        status = response.status if response is not None else "no response"
        raise WebError("web_publication_failed", f"The temporary publication returned HTTP {status}.")
    test_port = _wait_test_port(
        process, test_ports, deadline,
        owns_listener=owns_listener,
        pause=lambda seconds: facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, seconds),
    )
    answered = []
    if external:
        try:
            answered = _open_external(page, external, deadline, Error, interface=interface)
        except Error as error:
            detail = " ".join(str(error).splitlines()[:2]).strip()[:240]
            info = {"blockingWindows": _window_titles(page)}
            if detail:
                info["cause"] = detail
            raise WebError("web_publication_failed", "Chromium could not open the external file upload dialog.",
                           info) from error
    else:
        answered = facade_attr(_FACADE, "_dismiss_known_start_dialogs", _dismiss_known_start_dialogs)(page, deadline, Error)
    return process, page, client_id, answered, test_port


def _set_script_execution(page, disabled):
    session = _CDP_SESSIONS.get(page)
    if session is None:
        session = page.context.new_cdp_session(page)
        try:
            _CDP_SESSIONS[page] = session
        except TypeError:
            pass
    session.send("Emulation.setScriptExecutionDisabled", {"value": disabled})


def _freeze(page):
    # Chromium leaves DevTools evaluation enabled while application scripts are suspended.
    # An application callback cannot change the form between reading it and the capture.
    facade_attr(_FACADE, "_set_script_execution", _set_script_execution)(page, True)
    with contextlib.suppress(TypeError):
        _FROZEN_PAGES.add(page)


def unfreeze(page):
    """Resume application scripts in the browser page after reading or capturing a form."""
    try:
        was_frozen = page in _FROZEN_PAGES
    except TypeError:
        was_frozen = True
    if not was_frozen:
        return
    facade_attr(_FACADE, "_set_script_execution", _set_script_execution)(page, False)
    with contextlib.suppress(TypeError):
        _FROZEN_PAGES.discard(page)


def _open_goto_url_dialog(page, deadline, failure):
    """Open the 1C web client 'Go to URL' dialog via Shift+F11 and return its input locator, or None."""
    url_input = page.locator(_GOTO_URL_INPUT_SEL).last
    try:
        if url_input.is_visible():
            return url_input
    except failure:
        pass
    for attempt in range(2):
        if attempt > 0:
            try:
                page.keyboard.press("Escape")
            except failure:
                pass
        for selector in ("#captionbar", "#mainWorkArea", "body"):
            try:
                target = page.locator(selector).first
                if target.count():
                    target.click(
                        position={"x": 8, "y": 8},
                        timeout=min(1_000, _milliseconds(deadline)),
                        force=True,
                    )
                    break
            except failure:
                continue
        try:
            page.keyboard.press("Shift+F11")
            wait_for = getattr(url_input, "wait_for", None)
            if callable(wait_for):
                wait_for(state="visible", timeout=min(3_000, _milliseconds(deadline)))
            elif not url_input.is_visible():
                continue
            # Let the 1C web client finish dialog OnOpen/focus initialization before typing.
            facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.5, max(0.05, deadline - time.monotonic())), failure)
            return url_input
        except failure:
            continue
    return None


def _dismiss_discard_dialog(page, deadline, failure):
    """Click the 'No / Don't save' button if a 1C save-changes confirmation dialog is visible."""
    try:
        found = page.evaluate(_FIND_DISCARD_DIALOG_JS)
    except failure:
        return False
    if not isinstance(found, dict):
        return False
    try:
        page.locator("[data-edt-bridge-fdiscard='1']").first.click(
            timeout=min(2_000, _milliseconds(deadline)),
        )
        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.25, max(0.05, deadline - time.monotonic())), failure)
        return True
    except failure:
        return False


def close_open_forms(page, deadline, *, kept_titles=(), discard_changes=True):
    """Close leftover non-kept dialogs and docked forms in the 1C web client before navigating.

    In 1C Version 8.5 and Taxi web clients, non-modal docked forms and work-area dialogs live inside
    the main client window (`Window.IsMain = True`), so TestManager's `Window.Close()` cannot close
    them without terminating the client session. Clicking each form's header/tab close button (and
    answering save-changes prompts when `discard_changes=True`) clears them before `Shift+F11`
    navigation so the next scenario opens its target form cleanly.
    """
    Error = playwright_error_type()

    closed = []
    if not hasattr(page, "evaluate") or not hasattr(page, "locator"):
        return closed
    try:
        unfreeze(page)
    except Error:
        return closed
    skip_ids: set[str] = set()
    attempts: dict[str, int] = {}
    for _ in range(12):
        if deadline - time.monotonic() <= 0.2:
            break
        if discard_changes and _dismiss_discard_dialog(page, deadline, Error):
            continue
        try:
            target = page.evaluate(
                _FIND_CLOSABLE_FORM_JS,
                {"keptTitles": list(kept_titles or ()), "skipIds": list(skip_ids)},
            )
        except Error:
            break
        if not isinstance(target, dict) or not target.get("key"):
            break
        key = str(target["key"])
        attempts[key] = attempts.get(key, 0) + 1
        if attempts[key] > 1:
            # The previous close attempt left this container open; skip it to avoid looping.
            skip_ids.add(key)
            continue
        action = target.get("action")
        try:
            if action == "click":
                page.locator("[data-edt-bridge-fclose='1']").first.click(
                    timeout=min(2_000, _milliseconds(deadline)),
                )
            elif action == "escape":
                page.keyboard.press("Escape")
            elif action == "ctrl_f4":
                with contextlib.suppress(Error):
                    page.evaluate(
                        """() => {
                            const el = document.querySelector("[data-edt-bridge-factive='1']");
                            if (el && typeof el.focus === "function") el.focus();
                        }"""
                    )
                page.keyboard.press("Control+F4")
            else:
                skip_ids.add(key)
                continue
        except Error:
            skip_ids.add(key)
            continue
        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.25, max(0.05, deadline - time.monotonic())), Error)
        if discard_changes:
            _dismiss_discard_dialog(page, deadline, Error)
        if action == "ctrl_f4":
            still_open = True
            try:
                still_open = bool(page.evaluate(
                    """() => {
                        const el = document.querySelector("[data-edt-bridge-factive='1']");
                        if (!el || !el.isConnected) return false;
                        const style = getComputedStyle(el);
                        return style.display !== "none" && style.visibility === "visible" && el.getClientRects().length > 0;
                    }"""
                ))
            except Error:
                still_open = True
            if still_open:
                skip_ids.add(key)
                continue
        closed.append(str(target.get("title") or key))
    return closed


def navigate(page, navigation_link, deadline):
    """Navigate to an internal e1cib/... link in the running web client session.

    Changing window.location.hash after startup is ignored by the 1C 8.5 web client, so navigate
    uses the built-in Shift+F11 'Go to URL' dialog (CurrentUrlContent / GotoUrl) and falls back
    to URL hash assignment only when the dialog does not appear.
    """
    Error = playwright_error_type()

    try:
        facade_attr(_FACADE, "unfreeze", unfreeze)(page)
        dismiss_fn = facade_attr(_FACADE, "_dismiss_known_start_dialogs", _dismiss_known_start_dialogs)
        dismiss_fn(page, deadline, Error)
        url_input = _open_goto_url_dialog(page, deadline, Error)
        if url_input is not None:
            timeout_ms = min(5_000, _milliseconds(deadline))
            try:
                url_input.click(timeout=timeout_ms)
            except Error:
                pass
            # Type via keyboard events so 1C 8.5.1 GotoURLForm updates its internal edit buffer
            # cleanly; Playwright fill() + Tab + GotoUrl click triggers a client-side error dialog.
            kb_type = getattr(page.keyboard, "type", None)

            def _enter_link():
                if callable(kb_type):
                    try:
                        page.keyboard.press("Control+A")
                        page.keyboard.press("Backspace")
                        kb_type(navigation_link, delay=10)
                        return
                    except Error:
                        pass
                url_input.fill(navigation_link, timeout=timeout_ms)

            _enter_link()
            input_value_fn = getattr(url_input, "input_value", None)
            if callable(input_value_fn):
                try:
                    if input_value_fn(timeout=min(1_000, _milliseconds(deadline))) != navigation_link:
                        _enter_link()
                except Error:
                    pass
            facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.2, max(0.05, deadline - time.monotonic())), Error)
            # GotoURLForm uses enterKeyBehavior=DefaultButton; submitting via Enter avoids the
            # client-side error seen with Tab + GotoUrl click on 1C 8.5.1, falling back to click
            # only if the dialog remains open.
            submitted = False
            wait_hide = getattr(url_input, "wait_for", None)
            try:
                page.keyboard.press("Enter")
                if callable(wait_hide):
                    wait_hide(state="hidden", timeout=min(3_000, _milliseconds(deadline)))
                    submitted = True
                elif not url_input.is_visible():
                    submitted = True
            except Error:
                submitted = False
            if not submitted:
                goto_btn = page.locator(_GOTO_URL_BUTTON_SEL).last
                try:
                    if goto_btn.count() and goto_btn.is_visible():
                        ready_btn = page.locator(_GOTO_URL_READY_BUTTON_SEL).last
                        wait_ready = getattr(ready_btn, "wait_for", None)
                        if callable(wait_ready):
                            try:
                                wait_ready(state="visible", timeout=min(2_000, _milliseconds(deadline)))
                            except Error:
                                pass
                        goto_btn.click(timeout=timeout_ms)
                except Error:
                    pass
                if callable(wait_hide):
                    try:
                        wait_hide(state="hidden", timeout=min(3_000, _milliseconds(deadline)))
                    except Error:
                        # Leave any raised 1C error/warning dialog open for the test manager's ReadClientError.
                        pass
            facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.3, max(0.05, deadline - time.monotonic())), Error)
            dismiss_fn(page, deadline, Error)
            return
        fragment = quote(navigation_link, safe="/.:?=&")
        page.evaluate(_NAVIGATE_HASH_JS, fragment)
        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.3, max(0.05, deadline - time.monotonic())), Error)
        dismiss_fn(page, deadline, Error)
    except Error as error:
        raise WebError("navigation_failed", f"Chromium could not navigate to {navigation_link}.") from error


def _first_visible(page, selectors):
    for selector in selectors:
        locator = page.locator(selector)
        if locator.count():
            first = getattr(locator, "first", locator)
            try:
                if first.is_visible():
                    return first
            except Exception:
                continue
    return None


def _has_open_form(page):
    try:
        return bool(page.evaluate(
            '() => [...document.querySelectorAll("[id^=form][id$=_mainGroup]")]'
            '.some(n => getComputedStyle(n).display !== "none" && getComputedStyle(n).visibility === "visible" '
            '&& n.getClientRects().length > 0)'
        ))
    except Exception:
        return False


def _authenticate_web_login(page, user, password, deadline, failure):
    """Detect and submit a 1C web client / HTML login form when shown on an external stand."""
    user_field = _first_visible(page, _LOGIN_USER_SELECTORS)
    pass_field = _first_visible(page, _LOGIN_PASSWORD_SELECTORS)
    if user_field is None and pass_field is None:
        return False
    if not user and not password:
        raise WebError(
            "access_denied",
            "The external web stand shows a login form; pass user and passwordEnv.",
        )
    timeout_ms = min(10_000, _milliseconds(deadline))
    try:
        if user_field is not None and user:
            user_field.fill(user, timeout=timeout_ms)
        if pass_field is not None and password is not None:
            pass_field.fill(password, timeout=timeout_ms)
        submit = _first_visible(page, _LOGIN_SUBMIT_SELECTORS)
        if submit is None:
            submit = _find_button_by_captions(page, _LOGIN_SUBMIT_CAPTIONS)
            if submit is not None:
                submit = getattr(submit, "first", submit)
        if submit is not None:
            submit.click(timeout=timeout_ms)
        elif pass_field is not None:
            pass_field.press("Enter", timeout=timeout_ms)
        elif user_field is not None:
            user_field.press("Enter", timeout=timeout_ms)
    except failure as error:
        raise WebError("access_denied", "Could not submit the external web stand login form.") from error

    wait_until = min(deadline, time.monotonic() + 10)
    while time.monotonic() < wait_until:
        if _has_open_form(page):
            return True
        if _first_visible(page, _LOGIN_USER_SELECTORS) is None and _first_visible(page, _LOGIN_PASSWORD_SELECTORS) is None:
            return True
        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.25, max(0.05, wait_until - time.monotonic())), failure)
    if _first_visible(page, _LOGIN_PASSWORD_SELECTORS) is not None and not _has_open_form(page):
        raise WebError("access_denied", "Authentication failed on the external web stand.")
    return True


def _normalized_origin(url):
    """Return (scheme, hostname, effective_port) for http/https/ws/wss URLs, or None."""
    try:
        parts = urlsplit(str(url))
        scheme = parts.scheme.lower()
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return None
    default_port = _DEFAULT_PORTS.get(scheme)
    if default_port is None or not host:
        return None
    return scheme, host, port or default_port


def _external_origins(url):
    """Return (http_origin, ws_origin) normalized tuples for routing an external stand."""
    http_origin = _normalized_origin(url)
    if http_origin is None:
        raise ValueError("webUrl must start with http:// or https:// and include a host name.")
    scheme, host, port = http_origin
    ws_scheme = "wss" if scheme == "https" else "ws"
    return http_origin, (ws_scheme, host, port)


def connect_external(
    stack,
    web_url,
    navigation_link,
    *,
    user=None,
    password=None,
    interface=None,
    viewport=None,
    deadline=None,
):
    """Open an already published external 1C web stand in Chromium without local Apache."""
    if deadline is None:
        deadline = time.monotonic() + 120
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as error:
        raise WebError("dependency_missing", "The web client requires Playwright and its Chromium browser.") from error

    target_url = external_stand_url(web_url, navigation_link, interface=interface)
    http_origin, ws_origin = _external_origins(target_url)
    vp_width, vp_height = viewport if viewport is not None else DEFAULT_VIEWPORT

    try:
        playwright = stack.enter_context(sync_playwright())
        browser = playwright.chromium.launch(timeout=_milliseconds(deadline))
        stack.callback(browser.close)
        context_kwargs = {
            "viewport": {"width": vp_width, "height": vp_height},
            "accept_downloads": False,
            "service_workers": "block",
        }
        if user:
            context_kwargs["http_credentials"] = {"username": user, "password": password or ""}
        context = browser.new_context(**context_kwargs)
        stack.callback(context.close)
        page = context.new_page()
        install_console_observer(page)
        install_notification_observer(page)
        page.route(
            "**/*",
            lambda route: route.continue_()
            if _normalized_origin(route.request.url) == http_origin
            else route.abort(),
        )
        page.route_web_socket(
            "**/*",
            lambda route: route.connect_to_server()
            if _normalized_origin(route.url) == ws_origin
            else route.close(),
        )
        response = page.goto(target_url, wait_until="domcontentloaded", timeout=_milliseconds(deadline))
        ensure_notification_observer(page)
    except Error as error:
        raise WebError("web_publication_failed", "Chromium could not open the external web stand.") from error

    if response is None:
        raise WebError("web_publication_failed", "The external web stand returned no HTTP response.")
    if response.status in (401, 403):
        raise WebError("access_denied", f"The external web stand refused access (HTTP {response.status}).")
    if not response.ok:
        raise WebError("web_publication_failed", f"The external web stand returned HTTP {response.status}.")

    _authenticate_web_login(page, user, password, deadline, Error)
    dismiss_fn = facade_attr(_FACADE, "_dismiss_known_start_dialogs", _dismiss_known_start_dialogs)
    answered = dismiss_fn(page, deadline, Error)
    wait_until = min(deadline, time.monotonic() + 15.0)
    while not _has_open_form(page) and time.monotonic() < wait_until:
        answered.extend(dismiss_fn(page, deadline, Error))
        if _has_open_form(page):
            break
        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.25, max(0.05, wait_until - time.monotonic())), Error)
    return page, answered
