"""Modal, startup, extension, warning, error, and question dialog handlers for the 1C web client."""

from __future__ import annotations

import contextlib
import time

from .. import native_scenario
from ._hooks import facade_attr, playwright_error_type
from .apache_pub import (
    WebError,
    _milliseconds,
    format_console_errors,
    recent_console_errors,
    wait_for_browser,
)

MAX_TEXT = 200

_FACADE = "edt_bridge_mcp.native_web"


#: The buttons that answer a window a configuration opens over the main window when a session starts. The
#: Standard Subsystems Library opens one when a file infobase lies at another path than where it was opened before
#: and lacks its check file, as every copy of a test run does: "This is a copy of the infobase" keeps the scheduled
#: work with external resources of the copy blocked, the answer a test run needs.
START_ANSWERS = ("Это копия информационной базы", "This is a copy of the infobase")


#: Confirmation buttons shown after acknowledging a BSP moved/copied infobase prompt.
START_CONFIRM_ANSWERS = ("Продолжить", "Continue", "ОК", "OK", "Закрыть", "Close")


#: Titles of BSP moved/copied infobase dialogs where a safe fallback button may appear without START_ANSWERS.
MOVED_INFOBASE_TITLES = (
    "информационная база была перемещена",
    "информационная база перемещена",
    "это копия информационной базы",
    "работа с внешними ресурсами",
    "подтверждение перемещения информационной базы",
    "infobase was moved",
    "infobase moved",
    "this is a copy of the infobase",
)


#: Fallback buttons for a BSP moved-infobase dialog identified by title when START_ANSWERS is not present.
MOVED_INFOBASE_FALLBACK_ANSWERS = (
    "Продолжить",
    "Continue",
    "ОК",
    "OK",
    "Закрыть",
    "Close",
    "Информационная база перемещена",
    "The infobase was moved",
)


#: Unique button captions of the 1C BPO (UNF) workplace creation dialog when no equipment add-in is installed.
BPO_WORKPLACE_ANSWERS = (
    "Создать рабочее место без установки компоненты",
)


#: Floating browser-extension install prompts that the 1C web client may open automatically on large configs.
EXTENSION_PROMPT_TITLES = (
    "установка расширения",
    "установке расширения",
    "подключение расширения",
    "вопрособустановкерасширения",
    "расширение работы с файлами",
    "расширения работы с файлами",
    "install extension",
    "extension installation",
    "file system extension",
)
EXTENSION_PROMPT_UNIQUE_BUTTONS = (
    "Продолжить без установки",
    "Continue without installing",
)


EXTENSION_PROMPT_ANSWERS = (
    "Продолжить без установки",
    "Continue without installing",
    "Отмена",
    "Закрыть",
    "Создать рабочее место без установки компоненты",
    "Cancel",
    "Close",
)


#: How long one step of File - Open waits before the bridge looks for a window over the main window again.
OPEN_STEP_MS = 15_000


#: Short fallback wait for the Taxi menu selector when Version 8.5 is active and Ctrl+O did not open the dialog yet.
V85_MENU_STEP_MS = 3_000


#: How long a modal window without a known answer may stay before the run stops.
UNKNOWN_WINDOW_SECONDS = 15


# The titles of the floating windows, the top one first.
_WINDOWS = r"""
() => [...document.querySelectorAll("[id^=ps][id$=win]")]
    .filter(node => node.getClientRects().length > 0 && getComputedStyle(node).visibility === "visible")
    .sort((a, b) => (Number(getComputedStyle(b).zIndex) || 0) - (Number(getComputedStyle(a).zIndex) || 0))
    .map(node => {
        const caption = node.querySelector("[id$=headerTopLine_title]");
        return caption ? caption.getAttribute("title") || caption.parentElement.dataset.title || caption.innerText : "";
    })
    .map(title => String(title || "").replace(/\s+/g, " ").trim()).filter(Boolean).slice(0, 5)
"""


def _window_titles(page):
    try:
        return [str(title)[:MAX_TEXT] for title in page.evaluate(_WINDOWS) or []]
    except Exception:  # noqa: BLE001 - the titles only explain a failure that is reported anyway
        return []


def _modal(page):
    if page.locator("#modalSurface").is_visible():
        return True
    # Version 8.5 renders modal dialogs as [id^=ps][id$=win].surfaceBlack without #modalSurface.
    overlay = page.locator("[id^=ps][id$=win].surfaceBlack")
    first = getattr(overlay, "first", overlay)
    return bool(first.is_visible())


def _first_visible_match(locator):
    """Return the first visible element of a Playwright locator (or locator.first for test stubs)."""
    try:
        total = locator.count()
    except Exception:  # noqa: BLE001
        return None
    if not total:
        return None
    nth = getattr(locator, "nth", None)
    if callable(nth):
        for index in range(min(total, 10)):
            candidate = nth(index)
            vis = getattr(candidate, "is_visible", None)
            try:
                if not callable(vis) or vis():
                    return candidate
            except Exception:  # noqa: BLE001
                continue
        return None
    first = getattr(locator, "first", locator)
    vis = getattr(first, "is_visible", None)
    try:
        if callable(vis) and not vis():
            return None
    except Exception:  # noqa: BLE001
        return None
    return first


def _find_button_by_captions(page, captions):
    for caption in captions:
        match = _first_visible_match(page.get_by_title(caption, exact=True))
        if match is not None:
            return match
    get_by_role = getattr(page, "get_by_role", None)
    if callable(get_by_role):
        for role in ("button", "link"):
            for caption in captions:
                match = _first_visible_match(get_by_role(role, name=caption, exact=True))
                if match is not None:
                    return match
    get_by_text = getattr(page, "get_by_text", None)
    if callable(get_by_text):
        for caption in captions:
            match = _first_visible_match(get_by_text(caption, exact=True))
            if match is not None:
                return match
    return None


def _find_start_answer(page):
    return _find_button_by_captions(page, START_ANSWERS)


def _moved_infobase_title(titles):
    for title in titles or ():
        low = title.casefold()
        if any(marker in low for marker in MOVED_INFOBASE_TITLES):
            return title
    return None


def _is_moved_infobase_prompt(titles):
    return _moved_infobase_title(titles) is not None


def _dismiss_bpo_workplace_dialog(page, titles, deadline, failure):
    """Dismiss the 1C BPO (UNF) workplace creation dialog regardless of its window title."""
    button = _find_button_by_captions(page, BPO_WORKPLACE_ANSWERS)
    if button is None:
        return []
    first = getattr(button, "first", button)
    try:
        first.click(timeout=min(3_000, _milliseconds(deadline)))
        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, 0.4, failure)
        return [titles[0] if titles else BPO_WORKPLACE_ANSWERS[0]]
    except failure:
        return []


def _click_moved_infobase_confirm(page, deadline, failure):
    """Click a follow-up confirmation button after acknowledging a BSP moved/copied infobase prompt."""
    captions = (
        START_CONFIRM_ANSWERS
        if (_modal(page) or _is_moved_infobase_prompt(_window_titles(page)))
        else ("Продолжить", "Continue")
    )
    confirm = _find_button_by_captions(page, captions)
    if confirm is None:
        return False
    try:
        getattr(confirm, "first", confirm).click(timeout=min(3_000, _milliseconds(deadline)))
        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, 0.4, failure)
        return True
    except failure:
        return False


def _extension_prompt_title(titles):
    for title in titles or ():
        low = title.casefold()
        if any(marker in low for marker in EXTENSION_PROMPT_TITLES):
            return title
    return None


def _is_extension_prompt(titles):
    return _extension_prompt_title(titles) is not None


def _find_extension_prompt_dom_title(page):
    """Detect a 1C extension-install dialog by its form name or unique dismiss button when window title differs."""
    if not hasattr(page, "get_by_title") or not hasattr(page, "locator"):
        return None
    unique_btn = _find_button_by_captions(page, EXTENSION_PROMPT_UNIQUE_BUTTONS)
    if unique_btn is not None:
        titles = _window_titles(page)
        return titles[0] if titles else "ВопросОбУстановкеРасширения1СПредприятия"
    evaluate = getattr(page, "evaluate", None)
    if callable(evaluate):
        try:
            detected = evaluate(
                r"""() => {
                    const el = document.querySelector(
                        '[id*="ВопросОбУстановкеРасширения"], [id*="QuestionAboutInstalling1CEnterpriseExtension"]'
                    );
                    if (!el || !el.getClientRects().length) return "";
                    if (getComputedStyle(el).visibility !== "visible") return "";
                    return el.getAttribute("title") || "ВопросОбУстановкеРасширения1СПредприятия";
                }"""
            )
            if isinstance(detected, str) and detected.strip():
                return detected.strip()
        except Exception:  # noqa: BLE001
            pass
    return None


def _dismiss_extension_prompt(page, titles, deadline, failure):
    """Dismiss the web-client browser-extension install prompt without treating it as a blocking form."""
    matched = _extension_prompt_title(titles)
    by_unique_button = False
    if matched is None:
        matched = _find_extension_prompt_dom_title(page)
        by_unique_button = matched is not None
    if matched is None:
        return []
    captions = EXTENSION_PROMPT_ANSWERS if not by_unique_button else (
        EXTENSION_PROMPT_UNIQUE_BUTTONS + EXTENSION_PROMPT_ANSWERS
    )
    button = _find_button_by_captions(page, captions)
    try:
        if button is not None:
            first = getattr(button, "first", button)
            vis = getattr(first, "is_visible", None)
            if not callable(vis) or vis():
                first.click(timeout=min(3_000, _milliseconds(deadline)))
                facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, 0.4, failure)
                if not _is_extension_prompt(_window_titles(page)) and _find_extension_prompt_dom_title(page) is None:
                    return [matched]
        page.keyboard.press("Escape")
        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, 0.4, failure)
        return [matched]
    except failure:
        return []


def _dismiss_extension_prompt_if_present(page, deadline, failure):
    """Fast best-effort check for a late-appearing 1C extension-install prompt; no-op when absent."""
    if not hasattr(page, "get_by_title") or not hasattr(page, "locator"):
        return []
    titles = _window_titles(page)
    return _dismiss_extension_prompt(page, titles, deadline, failure)


def dismiss_extension_prompts(page, deadline):
    """Dismiss any late-appearing extension, BPO workplace, or moved-infobase prompts over an open form."""
    return dismiss_known_start_dialogs(page, deadline)


def dismiss_known_start_dialogs(page, deadline):
    """Public best-effort dismissal of known platform/SSL/BPO start prompts on a live web client page."""
    if not hasattr(page, "get_by_title") or not hasattr(page, "locator"):
        return []
    Error = playwright_error_type()

    return facade_attr(_FACADE, "_dismiss_known_start_dialogs", _dismiss_known_start_dialogs)(page, deadline, Error)


_QUESTION_DIALOG_INSPECT_JS = r"""
() => {
    const clean = text => String(text || "").replace(/\s+/g, " ").trim();
    const cleanMultiline = text => String(text || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();
    const shown = node => {
        if (!node || !node.isConnected) return false;
        const style = getComputedStyle(node);
        if (style.display === "none" || style.visibility !== "visible") return false;
        if (Number(style.opacity || "1") === 0) return false;
        const rects = node.getClientRects();
        if (!rects.length) return false;
        const box = node.getBoundingClientRect();
        return box.width > 0 && box.height > 0;
    };
    for (const el of document.querySelectorAll("[data-edt-bridge-qdialog], [data-edt-bridge-qbtn], [data-edt-bridge-qclose]")) {
        el.removeAttribute("data-edt-bridge-qdialog");
        el.removeAttribute("data-edt-bridge-qbtn");
        el.removeAttribute("data-edt-bridge-qclose");
    }
    const effectiveZ = node => {
        let best = 0;
        for (let cur = node; cur && cur !== document.body && cur !== document.documentElement; cur = cur.parentElement) {
            const z = Number(getComputedStyle(cur).zIndex);
            if (!Number.isNaN(z) && z > best) best = z;
        }
        return best;
    };
    const isShell = node => Boolean(node.querySelector(
        "#themesCell, #captionbar, #openedCell, #sidebar, #sidebarCell, #openbar, #openbarCell, #mainWorkArea"
    ));
    const modalSurface = document.getElementById("modalSurface");
    const taxiModalVisible = shown(modalSurface);
    const modalSurfaceZ = taxiModalVisible ? effectiveZ(modalSurface) : 0;

    const candidates = [];
    const seen = new Set();
    const addCandidate = (node, priority) => {
        if (!node || seen.has(node) || !shown(node) || isShell(node)) return;
        seen.add(node);
        candidates.push({node, priority, z: effectiveZ(node), order: candidates.length});
    };

    // 1. Version 8.5 modal windows (.surfaceBlack backdrop containing a dialog card).
    for (const win of document.querySelectorAll("[id^=ps][id$=win].surfaceBlack")) {
        if (!shown(win)) continue;
        const inner = win.querySelector(".messageBox, .msgBox, [role=dialog], [role=alertdialog], .cloud.modal, .box, [id$=formContent]");
        if (inner && shown(inner)) {
            addCandidate(inner, 3);
        } else {
            addCandidate(win, 2);
        }
    }
    // 2. Explicit modal dialog classes and ARIA dialogs (Taxi and Version 8.5).
    for (const node of document.querySelectorAll(".messageBox, .msgBox, .cloud.modal, [role=dialog], [role=alertdialog]")) {
        addCandidate(node, 3);
    }
    // 3. Taxi floating windows over #modalSurface.
    if (taxiModalVisible) {
        for (const win of document.querySelectorAll("[id^=ps][id$=win]")) {
            if (!shown(win)) continue;
            if (effectiveZ(win) >= modalSurfaceZ) {
                addCandidate(win, 2);
            }
        }
    }
    // 4. Generic .box overlays (must be positioned overlay or inside a modal wrapper).
    for (const box of document.querySelectorAll(".box")) {
        if (!shown(box)) continue;
        const pos = getComputedStyle(box).position;
        if (box.classList.contains("modal") || pos === "fixed" || pos === "absolute"
                || box.closest("#modalSurface, .surfaceBlack, [id^=ps][id$=win]")) {
            addCandidate(box, 1);
        }
    }

    if (!candidates.length) return null;

    // Prefer innermost dialog card when one candidate wraps another, then highest z-index, then priority and DOM order.
    const leafCandidates = candidates.filter(entry =>
        !candidates.some(other => other.node !== entry.node && entry.node.contains(other.node))
    );
    leafCandidates.sort((a, b) => (b.z - a.z) || (b.priority - a.priority) || (b.order - a.order));

    const HEADER_SEL = "[id$=headerTopLine], .dialogHeader, .boxHeader, .winHeader, .modalHeader";
    const CLOSE_SEL = [
        "[id$=headerTopLine_close]", "[id$=captionClose]", "[id$=CloseButton]",
        ".closeBtn", ".dialogClose", ".winClose", ".modalClose",
        "[data-action=close]", "button[aria-label=Close]", "button[aria-label='Закрыть']",
    ].join(", ");
    const BUTTON_SEL = "a.press, .press, button, [role=button], input[type=button], input[type=submit]";
    const MSG_SEL = [
        "[id$=_ErrorInfo]", "[id$=_Message]", "[id$='_Message#text']", "[id$=_Message_div]",
        ".messageBoxText", ".msgBoxText", ".dialogMessage", ".questionText", "[data-role=question-text]",
    ].join(", ");

    for (const {node: root} of leafCandidates) {
        const isError = Boolean(root.matches(".errorWindow") || root.querySelector("[id$=_ErrorInfo], .errorWindow"));
        const ownerWin = root.closest("[id^=ps][id$=win]");
        const headerScope = (ownerWin && !isShell(ownerWin)) ? ownerWin : root;

        // Find optional header close (X) button across the enclosing dialog window when root is formContent.
        let closeBtn = null;
        for (const candidate of headerScope.querySelectorAll(CLOSE_SEL)) {
            if (!shown(candidate)) continue;
            if (candidate.disabled || candidate.classList.contains("pressDisabled")
                    || candidate.getAttribute("aria-disabled") === "true") continue;
            closeBtn = candidate;
            break;
        }
        if (!closeBtn) {
            for (const header of headerScope.querySelectorAll(HEADER_SEL)) {
                for (const btn of header.querySelectorAll("button, a, [role=button]")) {
                    if (!shown(btn)) continue;
                    if (btn.disabled || btn.classList.contains("pressDisabled")
                            || btn.getAttribute("aria-disabled") === "true") continue;
                    const txt = clean(btn.innerText);
                    const ttl = clean(btn.getAttribute("title") || btn.getAttribute("aria-label") || "").toLowerCase();
                    if (txt === "" || txt === "×" || txt === "✕" || txt === "✖" || txt.toLowerCase() === "x"
                            || ttl === "close" || ttl === "закрыть") {
                        closeBtn = btn;
                        break;
                    }
                }
                if (closeBtn) break;
            }
        }

        // Collect visible answer buttons (excluding header controls, v85 dialog chrome, and close button).
        const CHROME_BUTTONS = new Set([
            "формаизменитьформу", "формасправка", "formcustomizeform", "formhelp",
        ]);
        const rawButtons = [...root.querySelectorAll(BUTTON_SEL)].filter(el => shown(el));
        const buttons = [];
        for (const el of rawButtons) {
            if (el === closeBtn || (closeBtn && closeBtn.contains(el))) continue;
            if (el.closest(HEADER_SEL)) continue;
            if (rawButtons.some(other => other !== el && other.contains(el))) continue;
            let caption = "";
            if (el.matches("input[type=button], input[type=submit]")) {
                caption = clean(el.value);
            } else {
                caption = clean(el.innerText) || clean(el.getAttribute("title") || "")
                    || clean(el.getAttribute("aria-label") || "");
            }
            if (!caption) continue;
            const idLow = String(el.id || "").toLowerCase();
            const capLow = caption.toLowerCase();
            if (CHROME_BUTTONS.has(capLow)
                    || [...CHROME_BUTTONS].some(name => idLow.endsWith("_" + name))) {
                continue;
            }
            const enabled = !el.disabled
                && !el.classList.contains("pressDisabled")
                && el.getAttribute("aria-disabled") !== "true";
            buttons.push({el, caption, enabled});
        }

        // Extract dialog title.
        const TITLE_SEL = "[id$=headerTopLine_title], [id$=captionText], .dialogTitle, .boxTitle, [role=heading]";
        const titleNode = root.querySelector(TITLE_SEL) || headerScope.querySelector(TITLE_SEL);
        const title = titleNode && shown(titleNode)
            ? clean(titleNode.getAttribute("title") || titleNode.innerText)
            : "";

        // Extract question message text.
        const extractLeafTexts = selector => {
            const nodes = [...root.querySelectorAll(selector)].filter(el =>
                shown(el)
                && !el.closest(HEADER_SEL)
                && !buttons.some(btn => btn.el === el || btn.el.contains(el))
            );
            const leaves = nodes.filter(el => !nodes.some(other => other !== el && el.contains(other)));
            return leaves.map(el => cleanMultiline(el.innerText)).filter(Boolean);
        };
        let textParts = extractLeafTexts(MSG_SEL);
        if (!textParts.length) {
            textParts = extractLeafTexts(".staticText");
        }
        if (!textParts.length) {
            textParts = extractLeafTexts("p, .message, .dialogBody, .boxBody, .content");
        }
        const text = textParts.join("\n").trim();

        if (!buttons.length && !text) continue;

        root.setAttribute("data-edt-bridge-qdialog", "1");
        if (closeBtn) closeBtn.setAttribute("data-edt-bridge-qclose", "1");
        const buttonList = buttons.map((btn, index) => {
            btn.el.setAttribute("data-edt-bridge-qbtn", String(index));
            return {index, caption: btn.caption, enabled: btn.enabled};
        });
        const kind = isError ? "error" : (buttonList.length > 1 ? "question" : "warning");
        return {
            kind,
            title,
            text,
            buttons: buttonList,
            hasClose: Boolean(closeBtn),
        };
    }
    return null;
}
"""


_QUESTION_DIALOG_OPEN_JS = r"""
() => {
    const el = document.querySelector("[data-edt-bridge-qdialog='1']");
    if (!el || !el.isConnected) return false;
    const style = getComputedStyle(el);
    if (style.display === "none" || style.visibility !== "visible") return false;
    if (Number(style.opacity || "1") === 0) return false;
    const box = el.getBoundingClientRect();
    return el.getClientRects().length > 0 && box.width > 0 && box.height > 0;
}
"""


_ERROR_WINDOW_INSPECT_JS = r"""
() => {
    const shown = el => {
        if (!el || !el.isConnected) return false;
        const style = getComputedStyle(el);
        if (style.display === "none" || style.visibility !== "visible") return false;
        if (Number(style.opacity || "1") === 0) return false;
        const box = el.getBoundingClientRect();
        return el.getClientRects().length > 0 && box.width > 0 && box.height > 0;
    };
    const clean = text => String(text || "").replace(/\u00a0/g, " ").replace(/[ \t\r\n]+/g, " ").trim();
    const cleanMultiline = text => String(text || "")
        .replace(/\u00a0/g, " ")
        .replace(/\r\n/g, "\n")
        .split("\n")
        .map(line => line.replace(/[ \t]+/g, " ").trim())
        .filter(Boolean)
        .join("\n");

    const errorNodes = [...document.querySelectorAll(".errorWindow, [id$=_ErrorInfo]")].filter(shown);
    if (!errorNodes.length) return null;

    const containers = [];
    const seen = new Set();
    for (const node of errorNodes) {
        const root = node.closest(".errorWindow, [id^=ps][id$=win], .modal, [role=dialog], [role=alertdialog]") || node.parentElement || node;
        if (!root || seen.has(root) || !shown(root)) continue;
        seen.add(root);
        let z = 0;
        let cur = root;
        while (cur && cur !== document.body) {
            const parsed = Number.parseInt(getComputedStyle(cur).zIndex || "", 10);
            if (Number.isFinite(parsed) && parsed > z) z = parsed;
            cur = cur.parentElement;
        }
        containers.push({root, z});
    }
    if (!containers.length) return null;
    containers.sort((a, b) => b.z - a.z);
    const root = containers[0].root;

    const HEADER_SEL = "[id$=headerTopLine], .dialogHeader, .boxHeader, .winHeader, .modalHeader";
    const BUTTON_SEL = "a.press, .press, button, [role=button], input[type=button], input[type=submit]";
    const TITLE_SEL = "[id$=headerTopLine_title], [id$=captionText], .dialogTitle, .boxTitle, [role=heading]";

    const titleNode = root.querySelector(TITLE_SEL);
    const title = titleNode && shown(titleNode)
        ? clean(titleNode.getAttribute("title") || titleNode.innerText)
        : "";

    const rawButtons = [...root.querySelectorAll(BUTTON_SEL)].filter(shown);
    const buttons = [];
    for (const el of rawButtons) {
        if (el.closest(HEADER_SEL)) continue;
        if (rawButtons.some(other => other !== el && other.contains(el))) continue;
        const caption = el.matches("input[type=button], input[type=submit]")
            ? clean(el.value)
            : clean(el.innerText || el.getAttribute("title") || el.getAttribute("aria-label") || "");
        if (caption) buttons.push(caption);
    }

    const textNodes = [...root.querySelectorAll("[id$=_ErrorInfo]")].filter(shown);
    let text = textNodes.map(el => cleanMultiline(el.innerText)).filter(Boolean).join("\n").trim();
    if (!text) {
        const fallback = [...root.querySelectorAll(".staticText, .messageBoxText, .dialogMessage, p")]
            .filter(el => shown(el) && !el.closest(HEADER_SEL));
        text = fallback.map(el => cleanMultiline(el.innerText)).filter(Boolean).join("\n").trim();
    }

    const detailParts = [];
    const detailSelectors = [
        "[id$=_AdditionalInfo]", "[id$=_ServerText]",
        "[id$=_TechInfo]", "[id$=_TechnicalInfo]", "[id$=_Details]",
        "[id$=_ErrorDescription]", "[id$=_ReportText]", "[id$=_Report]",
        "[id$=_StackTrace]", "[id$=_ErrorText]", "[id$=_Information]", "[id$=_TechInfoText]",
        ".errorDetails", ".techInfo", ".errorReportText",
        "textarea", "pre",
    ];
    for (const sel of detailSelectors) {
        for (const el of root.querySelectorAll(sel)) {
            const raw = (el.matches("textarea, input") ? (el.value || "") : (el.textContent || ""));
            const val = cleanMultiline(raw);
            if (val && val !== text && !detailParts.includes(val)) {
                detailParts.push(val);
            }
        }
    }
    const detail = detailParts.join("\n").trim();
    if (!text && !detail) return null;
    return {kind: "error", title, text, detail, buttons};
}
"""


_ERROR_WINDOW_EXPAND_JS = r"""
() => {
    const shown = el => {
        if (!el || !el.isConnected) return false;
        const style = getComputedStyle(el);
        if (style.display === "none" || style.visibility !== "visible") return false;
        if (Number(style.opacity || "1") === 0) return false;
        const box = el.getBoundingClientRect();
        return el.getClientRects().length > 0 && box.width > 0 && box.height > 0;
    };
    const clean = text => String(text || "").replace(/\u00a0/g, " ").replace(/[ \t\r\n]+/g, " ").trim();
    const errorNodes = [...document.querySelectorAll(".errorWindow, [id$=_ErrorInfo]")].filter(shown);
    if (!errorNodes.length) return {clicked: false};

    const containers = [];
    const seen = new Set();
    for (const node of errorNodes) {
        const root = node.closest(".errorWindow, [id^=ps][id$=win], .modal, [role=dialog], [role=alertdialog]") || node.parentElement || node;
        if (!root || seen.has(root) || !shown(root)) continue;
        seen.add(root);
        let z = 0;
        let cur = root;
        while (cur && cur !== document.body) {
            const parsed = Number.parseInt(getComputedStyle(cur).zIndex || "", 10);
            if (Number.isFinite(parsed) && parsed > z) z = parsed;
            cur = cur.parentElement;
        }
        containers.push({root, z});
    }
    if (!containers.length) return {clicked: false};
    containers.sort((a, b) => b.z - a.z);
    const root = containers[0].root;

    const HEADER_SEL = "[id$=headerTopLine], .dialogHeader, .boxHeader, .winHeader, .modalHeader";
    const EXPAND_RE = /^(подробно|подробнее|показать подробности|техническая информация|открыть отч[её]т|показать отч[её]т|отч[её]т об ошибке|open\s*report|show\s*report|error\s*report|details|show details|more details|technical information)(?:\s|$|[.\u2026:])/i;
    const ID_EXPAND_RE = /(?:^|_)openreport$/i;
    const candidates = [
        ...root.querySelectorAll("a, button, [role=button], .press, .hyperlink, input[type=button], summary, span, div"),
    ].filter(el => (
        shown(el)
        && !el.closest(HEADER_SEL)
        && el.getAttribute("data-edt-bridge-expanded") !== "1"
        && !el.closest("[data-edt-bridge-expanded='1']")
        && !el.querySelector("[data-edt-bridge-expanded='1']")
    ));

    // Prefer innermost clickable elements matching the detail/technical-info/OpenReport caption or id.
    const matches = [];
    for (const el of candidates) {
        const caption = el.matches("input[type=button], input[type=submit]")
            ? clean(el.value)
            : clean(el.innerText || el.getAttribute("title") || el.getAttribute("aria-label") || "");
        const idMatch = ID_EXPAND_RE.test(String(el.id || ""));
        const captionMatch = Boolean(caption) && caption.length <= 60 && EXPAND_RE.test(caption);
        if (captionMatch || idMatch) {
            matches.push({el, caption: caption || String(el.id || "")});
        }
    }
    const leaf = matches.find(m => !matches.some(other => other.el !== m.el && m.el.contains(other.el)));
    if (!leaf) return {clicked: false};
    leaf.el.setAttribute("data-edt-bridge-expanded", "1");
    leaf.el.click();
    return {clicked: true, caption: leaf.caption};
}
"""


_ERROR_REPORT_EXTRACT_JS = r"""
(baseText) => {
    const shown = el => {
        if (!el || !el.isConnected) return false;
        const style = getComputedStyle(el);
        if (style.display === "none" || style.visibility !== "visible") return false;
        if (Number(style.opacity || "1") === 0) return false;
        const box = el.getBoundingClientRect();
        return el.getClientRects().length > 0 && box.width > 0 && box.height > 0;
    };
    const clean = text => String(text || "").replace(/\u00a0/g, " ").replace(/[ \t\r\n]+/g, " ").trim();
    const cleanMultiline = text => String(text || "")
        .replace(/\u00a0/g, " ")
        .replace(/\r\n/g, "\n")
        .split("\n")
        .map(line => line.replace(/[ \t]+/g, " ").trim())
        .filter(Boolean)
        .join("\n");
    const normBase = cleanMultiline(baseText || "");
    const HEADER_SEL = "[id$=headerTopLine], .dialogHeader, .boxHeader, .winHeader, .modalHeader";
    const TITLE_SEL = "[id$=headerTopLine_title], [id$=captionText], .dialogTitle, .boxTitle, [role=heading]";
    const REPORT_TITLE_RE = /(отч[её]т об ошибке|ошибк|техническая информация|подробн|error report|technical information|report)/i;
    const detailSelectors = [
        "[id$=_AdditionalInfo]", "[id$=_ServerText]",
        "[id$=_TechInfo]", "[id$=_TechnicalInfo]", "[id$=_Details]",
        "[id$=_ErrorDescription]", "[id$=_ReportText]", "[id$=_Report]",
        "[id$=_StackTrace]", "[id$=_ErrorText]", "[id$=_Information]", "[id$=_TechInfoText]",
        ".errorDetails", ".techInfo", ".errorReportText",
        "textarea", "pre",
    ];
    const roots = [
        ...document.querySelectorAll("[id^=ps][id$=win], .modal, [role=dialog], [role=alertdialog], .errorWindow"),
    ].filter(shown);
    const ranked = roots.map(root => {
        let z = 0;
        let cur = root;
        while (cur && cur !== document.body) {
            const parsed = Number.parseInt(getComputedStyle(cur).zIndex || "", 10);
            if (Number.isFinite(parsed) && parsed > z) z = parsed;
            cur = cur.parentElement;
        }
        return {root, z};
    }).sort((a, b) => b.z - a.z);

    for (const {root} of ranked) {
        const parts = [];
        for (const sel of detailSelectors) {
            for (const el of root.querySelectorAll(sel)) {
                const raw = el.matches("textarea, input") ? (el.value || "") : (el.textContent || "");
                const val = cleanMultiline(raw);
                if (val && val !== normBase && !parts.includes(val)) parts.push(val);
            }
        }
        if (parts.length) return parts.join("\n").trim();
        const titleNode = root.querySelector(TITLE_SEL);
        const title = titleNode && shown(titleNode) ? clean(titleNode.getAttribute("title") || titleNode.innerText) : "";
        if (REPORT_TITLE_RE.test(title)) {
            const staticParts = [...root.querySelectorAll(".staticText, .messageBoxText, .dialogMessage, p")]
                .filter(el => shown(el) && !el.closest(HEADER_SEL))
                .map(el => cleanMultiline(el.innerText))
                .filter(val => val && val !== normBase);
            if (staticParts.length) return [...new Set(staticParts)].join("\n").trim();
        }
    }
    return "";
}
"""


_DISMISS_ERROR_DIALOG_JS = r"""
() => {
    const shown = el => {
        if (!el || !el.isConnected) return false;
        const style = getComputedStyle(el);
        if (style.display === "none" || style.visibility !== "visible") return false;
        if (Number(style.opacity || "1") === 0) return false;
        const box = el.getBoundingClientRect();
        return el.getClientRects().length > 0 && box.width > 0 && box.height > 0;
    };
    const clean = text => String(text || "").replace(/\u00a0/g, " ").replace(/[ \t\r\n]+/g, " ").trim();
    const nodes = [...document.querySelectorAll(".errorWindow, [id$=_ErrorInfo], .messageBox, .msgBox")].filter(shown);
    if (!nodes.length) return {closed: false, found: false};
    const containers = [];
    const seen = new Set();
    for (const node of nodes) {
        const root = node.closest(".errorWindow, .messageBox, .msgBox, [id^=ps][id$=win], .modal, [role=dialog], [role=alertdialog]") || node.parentElement || node;
        if (!root || seen.has(root) || !shown(root)) continue;
        seen.add(root);
        let z = 0;
        let cur = root;
        while (cur && cur !== document.body) {
            const parsed = Number.parseInt(getComputedStyle(cur).zIndex || "", 10);
            if (Number.isFinite(parsed) && parsed > z) z = parsed;
            cur = cur.parentElement;
        }
        containers.push({root, z});
    }
    if (!containers.length) return {closed: false, found: false};
    containers.sort((a, b) => b.z - a.z);
    const root = containers[0].root;
    const HEADER_SEL = "[id$=headerTopLine], .dialogHeader, .boxHeader, .winHeader, .modalHeader";
    const BUTTON_SEL = "a.press, .press, button, [role=button], input[type=button], input[type=submit]";
    const OK_RE = /^(ok|ок|закрыть|close)$/i;
    const buttons = [...root.querySelectorAll(BUTTON_SEL)].filter(el => shown(el) && !el.closest(HEADER_SEL));
    const leafButtons = buttons.filter(el => !buttons.some(other => other !== el && el.contains(other)));
    let target = leafButtons.find(el => {
        const caption = el.matches("input[type=button], input[type=submit]")
            ? clean(el.value)
            : clean(el.innerText || el.getAttribute("title") || el.getAttribute("aria-label") || "");
        return OK_RE.test(caption) || /(?:^|_)ok$/i.test(String(el.id || ""));
    });
    if (!target && leafButtons.length === 1) target = leafButtons[0];
    if (!target) return {closed: false, found: true};
    const rect = target.getBoundingClientRect();
    const cx = rect.width > 0 ? rect.left + rect.width / 2 : null;
    const cy = rect.height > 0 ? rect.top + rect.height / 2 : null;
    try {
        target.dispatchEvent(new MouseEvent("mousedown", {bubbles: true, cancelable: true, button: 0}));
        target.dispatchEvent(new MouseEvent("mouseup", {bubbles: true, cancelable: true, button: 0}));
    } catch (_e) {}
    target.click();
    return {closed: true, found: true, x: cx, y: cy};
}
"""


def dismiss_error_dialog(page, deadline=None) -> bool:
    """Click the OK/Close button of a visible error/message modal in the web client DOM."""
    if page is None or not callable(getattr(page, "evaluate", None)):
        return False

    def _pause(sec: float) -> None:
        wait_sec = sec
        if deadline is not None:
            wait_sec = min(wait_sec, max(0.02, deadline - time.monotonic()))
        with contextlib.suppress(Exception):
            facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, wait_sec)

    def _still_open() -> bool:
        try:
            return bool(find_error_dialog(page))
        except Exception:  # noqa: BLE001
            return False

    try:
        res = page.evaluate(_DISMISS_ERROR_DIALOG_JS)
    except Exception:  # noqa: BLE001
        return False
    clicked = isinstance(res, dict) and bool(res.get("closed"))
    if clicked:
        _pause(0.25)
    # In 1C 8.5 web client, synthetic JS click() alone may not close modal dialogs
    # that require real pointer events or keyboard confirmation.
    if isinstance(res, dict) and res.get("found") and (not clicked or _still_open()):
        x = res.get("x")
        y = res.get("y")
        mouse = getattr(page, "mouse", None)
        if x is not None and y is not None and mouse is not None and callable(getattr(mouse, "click", None)):
            with contextlib.suppress(Exception):
                mouse.click(float(x), float(y))
                clicked = True
                _pause(0.25)
    if (not clicked) or (isinstance(res, dict) and res.get("found") and _still_open()):
        keyboard = getattr(page, "keyboard", None)
        if keyboard is not None and callable(getattr(keyboard, "press", None)):
            for key_name in ("Enter", "Escape"):
                with contextlib.suppress(Exception):
                    keyboard.press(key_name)
                    clicked = True
                    _pause(0.2)
                if not _still_open():
                    break
    return clicked


def find_error_dialog(page):
    """Inspect a visible 1C ErrorWindow modal in the web client DOM without mutating it, or return None."""
    if page is None or not callable(getattr(page, "evaluate", None)):
        return None
    return page.evaluate(_ERROR_WINDOW_INSPECT_JS)


def expand_error_dialog_details(page, deadline=None):
    """Expand 'Details' / 'Technical information' / 'OpenReport' inside an active error modal and re-inspect it.

    Clicks up to two detail-reveal controls (e.g. 'Подробно', 'Техническая информация', 'OpenReport' /
    'Открыть отчет'), collects the expanded stack/description text (including a newly opened report
    window if applicable), and appends deduplicated recent browser console errors if any.
    """
    if page is None or not callable(getattr(page, "evaluate", None)):
        return None
    try:
        before = find_error_dialog(page)
    except Exception:  # noqa: BLE001
        before = None
    expanded_any = False
    for _ in range(2):
        try:
            res = page.evaluate(_ERROR_WINDOW_EXPAND_JS)
        except Exception:  # noqa: BLE001
            break
        if not isinstance(res, dict) or not res.get("clicked"):
            break
        expanded_any = True
        wait_sec = 0.25
        if deadline is not None:
            wait_sec = min(wait_sec, max(0.02, deadline - time.monotonic()))
        with contextlib.suppress(Exception):
            facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, wait_sec)
    try:
        dialog = find_error_dialog(page)
    except Exception:  # noqa: BLE001
        dialog = None
    if expanded_any and (not isinstance(dialog, dict) or not str(dialog.get("detail") or "").strip()):
        base_text = ""
        if isinstance(dialog, dict):
            base_text = str(dialog.get("text") or "")
        elif isinstance(before, dict):
            base_text = str(before.get("text") or "")
        extracted = ""
        with contextlib.suppress(Exception):
            extracted = str(page.evaluate(_ERROR_REPORT_EXTRACT_JS, base_text) or "").strip()
        if not isinstance(dialog, dict) and isinstance(before, dict):
            dialog = dict(before)
        if isinstance(dialog, dict) and extracted:
            existing_detail = str(dialog.get("detail") or "").strip()
            if extracted not in existing_detail:
                dialog["detail"] = f"{existing_detail}\n{extracted}".strip() if existing_detail else extracted
    if not isinstance(dialog, dict):
        return dialog
    console_lines = format_console_errors(recent_console_errors(page))
    if console_lines:
        existing = str(dialog.get("detail") or "").strip()
        missing = [line for line in console_lines if line not in existing]
        if missing:
            block = "[browser console]\n" + "\n".join(missing)
            dialog["detail"] = f"{existing}\n{block}".strip() if existing else block
    if expanded_any:
        dialog["expanded"] = True
    return dialog


def find_question_dialog(page):
    """Inspect the topmost visible modal question dialog in the web client DOM, or return None."""
    return page.evaluate(_QUESTION_DIALOG_INSPECT_JS)


def _wait_question_dialog_closed(page, wait_limit, deadline, failure):
    end = min(deadline, time.monotonic() + wait_limit)
    while time.monotonic() < end:
        if not page.evaluate(_QUESTION_DIALOG_OPEN_JS):
            return True
        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.05, max(0.01, end - time.monotonic())), failure)
    return not page.evaluate(_QUESTION_DIALOG_OPEN_JS)


def answer_question_dialog(page, expectation, deadline, *, wait_seconds=5.0):
    """Verify a web-client modal question dialog BEFORE clicking, then answer or close it.

    If the dialog does not appear or its text does not match ``expectation`` (exact ``text`` or
    substring ``contains``), this stops without clicking any button or closing the dialog so the
    underlying form stays untouched and the mismatch is reported with the actual text and buttons.
    """
    Error = playwright_error_type()

    wait_end = min(deadline, time.monotonic() + max(0.1, float(wait_seconds)))
    found = None
    try:
        while True:
            found = find_question_dialog(page)
            if found is not None or time.monotonic() >= wait_end:
                break
            facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.05, max(0.01, wait_end - time.monotonic())), Error)
    except Error as error:
        return {
            "ok": False, "status": "driver_failed", "stage": "expected_question",
            "error": f"Chromium could not inspect the question dialog: {error}",
            "expectedQuestion": dict(expectation), "dialogClosed": False,
        }

    if found is None:
        return {
            "ok": False, "status": "assertion_failed", "stage": "expected_question",
            "error": "The expected question dialog did not appear.",
            "expectedQuestion": dict(expectation), "dialogClosed": False,
        }

    actual_text = str(found.get("text") or "")
    buttons = found.get("buttons") or []
    button_captions = [str(btn.get("caption") or "") for btn in buttons]
    described = {"kind": str(found.get("kind") or "question"), "text": actual_text, "buttons": button_captions}

    if described["kind"] == "error":
        return {
            "ok": False, "status": "unexpected_dialog", "stage": "expected_question",
            "error": "An error dialog appeared instead of the expected question dialog.",
            "expectedQuestion": dict(expectation),
            "dialog": described, "dialogClosed": False,
        }

    if not native_scenario.match_question_text(actual_text, expectation):
        return {
            "ok": False, "status": "assertion_failed", "stage": "expected_question",
            "error": native_scenario.question_mismatch_error(actual_text, expectation, button_captions),
            "questionDialog": actual_text, "expectedQuestion": dict(expectation),
            "questionButtons": button_captions, "dialog": described, "dialogClosed": False,
        }

    requested_answer = str(expectation["answer"]).strip()
    answer_info = native_scenario.normalize_question_answer(requested_answer)
    close_timeout = min(max(0.5, float(wait_seconds)), max(0.1, deadline - time.monotonic()))

    try:
        if answer_info["kind"] == "close":
            closed = False
            if found.get("hasClose"):
                close_loc = page.locator("[data-edt-bridge-qclose='1']")
                if close_loc.count() > 0:
                    close_loc.first.click(timeout=min(3_000, _milliseconds(deadline)))
                    closed = _wait_question_dialog_closed(page, min(1.5, close_timeout), deadline, Error)
            if not closed:
                page.keyboard.press("Escape")
                closed = _wait_question_dialog_closed(page, min(1.5, close_timeout), deadline, Error)
            if not closed:
                close_matches = [btn for btn in buttons if native_scenario.match_question_button(btn["caption"], requested_answer)]
                if len(close_matches) == 1 and close_matches[0].get("enabled"):
                    page.locator(f"[data-edt-bridge-qbtn='{close_matches[0]['index']}']").first.click(
                        timeout=min(3_000, _milliseconds(deadline))
                    )
                    closed = _wait_question_dialog_closed(page, close_timeout, deadline, Error)
            if not closed:
                return {
                    "ok": False, "status": "scenario_error", "stage": "expected_question",
                    "error": "The question dialog did not close.",
                    "questionDialog": actual_text, "expectedQuestion": dict(expectation),
                    "questionButtons": button_captions, "dialog": described, "dialogClosed": False,
                }
            return {
                "ok": True, "status": "question_answered",
                "questionDialog": actual_text, "questionButtons": button_captions,
                "questionAnswer": "close", "questionAction": "close", "dialogClosed": True,
            }

        matched = [btn for btn in buttons if native_scenario.match_question_button(btn["caption"], requested_answer)]
        if not matched:
            return {
                "ok": False, "status": "scenario_error", "stage": "expected_question",
                "error": (f"The requested answer button was not found in the question dialog: "
                          f"{requested_answer!r}. Available buttons: {', '.join(button_captions)}."),
                "questionDialog": actual_text, "expectedQuestion": dict(expectation),
                "questionButtons": button_captions, "dialog": described, "dialogClosed": False,
            }
        if len(matched) > 1:
            return {
                "ok": False, "status": "scenario_error", "stage": "expected_question",
                "error": f"The requested answer matches several buttons in the question dialog: {requested_answer!r}.",
                "questionDialog": actual_text, "expectedQuestion": dict(expectation),
                "questionButtons": button_captions, "dialog": described, "dialogClosed": False,
            }
        chosen = matched[0]
        if not chosen.get("enabled"):
            return {
                "ok": False, "status": "scenario_error", "stage": "expected_question",
                "error": f"The requested answer button in the question dialog is unavailable: {chosen['caption']!r}.",
                "questionDialog": actual_text, "expectedQuestion": dict(expectation),
                "questionButtons": button_captions, "dialog": described, "dialogClosed": False,
            }
        page.locator(f"[data-edt-bridge-qbtn='{chosen['index']}']").first.click(
            timeout=min(3_000, _milliseconds(deadline))
        )
        if not _wait_question_dialog_closed(page, close_timeout, deadline, Error):
            return {
                "ok": False, "status": "scenario_error", "stage": "expected_question",
                "error": "The question dialog did not close after pressing the answer button.",
                "questionDialog": actual_text, "expectedQuestion": dict(expectation),
                "questionButtons": button_captions, "dialog": described, "dialogClosed": False,
            }
        return {
            "ok": True, "status": "question_answered",
            "questionDialog": actual_text, "questionButtons": button_captions,
            "questionAnswer": str(chosen["caption"]), "questionAction": "button", "dialogClosed": True,
        }
    except Error as error:
        return {
            "ok": False, "status": "scenario_error", "stage": "expected_question",
            "error": f"Chromium failed while answering the question dialog: {error}",
            "questionDialog": actual_text, "expectedQuestion": dict(expectation),
            "questionButtons": button_captions, "dialog": described, "dialogClosed": False,
        }


def _dismiss_known_start_dialogs(page, deadline, failure):
    """Best-effort dismissal of known platform/SSL/BPO start prompts when navigating directly without File - Open."""
    if not hasattr(page, "get_by_title") or not hasattr(page, "locator"):
        return []
    answered = []
    for _ in range(5):
        titles = _window_titles(page)
        dismissed = _dismiss_extension_prompt(page, titles, deadline, failure)
        if dismissed:
            answered.extend(dismissed)
            continue
        bpo = _dismiss_bpo_workplace_dialog(page, titles, deadline, failure)
        if bpo:
            answered.extend(bpo)
            continue
        if _modal(page):
            button = _find_start_answer(page)
            if button is not None:
                try:
                    getattr(button, "first", button).click(timeout=min(5_000, _milliseconds(deadline)))
                    answered.append(titles[0] if titles else START_ANSWERS[0])
                    facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, 0.5, failure)
                    _click_moved_infobase_confirm(page, deadline, failure)
                    continue
                except failure:
                    pass
        banner = _dismiss_bsp_copy_banner(page, deadline, failure, titles=titles)
        if banner:
            answered.extend(banner)
            continue
        break
    return answered


def _dismiss_bsp_copy_banner(page, deadline, failure, *, titles=None):
    """Dismiss a BSP 'infobase moved / copy' form or non-modal banner on Version 8.5 workspace if visible."""
    current_titles = _window_titles(page) if titles is None else titles
    moved_title = _moved_infobase_title(current_titles)
    button = _find_start_answer(page)
    if button is not None:
        first = getattr(button, "first", button)
        try:
            first.click(timeout=min(3_000, _milliseconds(deadline)))
            facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, 0.4, failure)
            _click_moved_infobase_confirm(page, deadline, failure)
            return [moved_title or START_ANSWERS[0]]
        except failure:
            return []
    if moved_title is not None:
        fallback = _find_button_by_captions(page, MOVED_INFOBASE_FALLBACK_ANSWERS)
        if fallback is not None:
            try:
                getattr(fallback, "first", fallback).click(timeout=min(3_000, _milliseconds(deadline)))
                facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, 0.4, failure)
                return [moved_title]
            except failure:
                return []
    return []


def _answer_start_windows(page, deadline, failure):
    """Answer the windows over the main window; the titles of those answered.

    A window the bridge has no answer for may be a short one, a wait indicator, so it gets a few seconds. A window
    that stays is reported with its title at once: the run would otherwise wait for File - Open until its time limit.
    """
    answered = []
    waited = 0.0
    while _modal(page):
        titles = _window_titles(page)
        button = _find_start_answer(page)
        if button is not None and len(answered) < 3:
            try:
                getattr(button, "first", button).click(timeout=min(5_000, _milliseconds(deadline)))
                answered.append(titles[0] if titles else "")
                facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, 0.4, failure)
                _click_moved_infobase_confirm(page, deadline, failure)
                continue
            except failure:
                # A window over it takes the click, such as a list a navigation link opened: Escape closes that one.
                page.keyboard.press("Escape")
        elif _is_extension_prompt(titles) and len(answered) < 5:
            answered.extend(_dismiss_extension_prompt(page, titles, deadline, failure))
        elif len(answered) < 5 and _find_button_by_captions(page, BPO_WORKPLACE_ANSWERS) is not None:
            answered.extend(_dismiss_bpo_workplace_dialog(page, titles, deadline, failure))
        elif len(answered) < 5 and _is_moved_infobase_prompt(titles):
            closed = _dismiss_bsp_copy_banner(page, deadline, failure, titles=titles)
            if closed:
                answered.extend(closed)
            elif waited >= UNKNOWN_WINDOW_SECONDS or _milliseconds(deadline) <= 1_000:
                raise WebError("web_start_window", "A window over the main window of the web client blocks File - Open"
                               + (": " + "; ".join(titles) if titles else "") + ".",
                               {"blockingWindows": titles, "answeredWindows": answered})
            else:
                waited += 1
        elif waited >= UNKNOWN_WINDOW_SECONDS or _milliseconds(deadline) <= 1_000:
            raise WebError("web_start_window", "A window over the main window of the web client blocks File - Open"
                           + (": " + "; ".join(titles) if titles else "") + ".",
                           {"blockingWindows": titles, "answeredWindows": answered})
        else:
            waited += 1
        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, 1, failure)
    answered.extend(facade_attr(_FACADE, "_dismiss_known_start_dialogs", _dismiss_known_start_dialogs)(page, deadline, failure))
    return answered
