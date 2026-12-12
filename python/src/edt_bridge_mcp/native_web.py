"""An isolated Apache publication, form layout and Chromium screenshots."""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import socket
import tempfile
import time
import weakref
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

from . import highlights as form_highlights
from ._file_copy import fast_copyfile


ENV_HTTPD = "EDT_BRIDGE_TEST_WEB_HTTPD"
TEST_PORT = 1538
COPY_PREFIX = "edt-bridge-web-"
DEFAULT_VIEWPORT = (1280, 900)
INTERFACE_FLAGS = {"taxi": "iTaxi", "v85": "i85"}
_FIELD = re.compile(r"form[0-9]+_(.+?)(?:_[a-z][0-9]+)?$")
#: What one text of the web form holds at most: items, rows and columns of a table, characters of a value.
LAYOUT_LIMITS = {"maxItems": 300, "maxRows": 30, "maxColumns": 30, "maxValueLength": 2048, "maxRawLength": 512_000}
MAX_TEXT = 200
MAX_FORM_TEXT = 48_000
WEB_OBSERVATION_LIMITS = {
    "maxItems": 64, "maxColumns": 30,
    "maxMessages": 30, "maxMessageLength": 2048,
    "sheets": {"maxFields": 4, "maxRows": 30, "maxColumns": 15, "maxCellLength": 512},
}
#: The names of hidden items one text lists at most.
MAX_HIDDEN = 100
#: The clipped cells one spreadsheet field lists at most.
MAX_CLIPPED = 30
#: The fields of an item line of the web form text.
LEGEND = "name | kind | title | value | x,y wxh | flags"
_TAG = "data-edt-bridge-mask"
_MASK_STYLE = """
html, html * { animation: none !important; transition: none !important; }
iframe, frame, img, input[type=image], canvas, video, object, embed, math,
.gridBody, [role=grid] [role=rowgroup], table tbody, [role=listbox],
[data-edt-bridge-opaque] {
    filter: blur(10px) !important;
    -webkit-filter: blur(10px) !important;
    user-select: none !important;
}
"""


def _build_mask_style(indexes: list[int]) -> str:
    """Build CSS rules that softly blur matched PII nodes instead of drawing solid black boxes."""
    if not indexes:
        return _MASK_STYLE
    node_selectors = ", ".join(f'[{_TAG}~="{index}"]' for index in indexes)
    input_selectors = ", ".join(
        f'{sel} input, {sel} textarea, {sel} select, input{sel}, textarea{sel}, select{sel}'
        for sel in (f'[{_TAG}~="{index}"]' for index in indexes)
    )
    return (
        _MASK_STYLE
        + f"\n{node_selectors} {{ filter: blur(9px) !important; -webkit-filter: blur(9px) !important; user-select: none !important; }}\n"
        + f"{input_selectors} {{ filter: none !important; -webkit-filter: none !important; "
          "color: transparent !important; text-shadow: 0 0 11px rgba(60, 60, 60, 0.85) !important; }\n"
    )
# A text node can split its value between styled children. Examine both the node's parent and
# elements with direct text among children. Use the closest 1C element ID as the field name.
_SNAPSHOT = r"""
tag => {
    const rows = [];
    const nodes = [document.body, ...document.body.querySelectorAll("*")];
    for (const node of nodes) {
        node.removeAttribute(tag);
        node.removeAttribute("data-edt-bridge-opaque");
    }
    for (const node of nodes) {
        const style = getComputedStyle(node);
        if (style.visibility !== "visible" || (!node.getClientRects().length && style.display !== "contents")) continue;
        if (node.shadowRoot || node.localName.includes("-")) {
            node.setAttribute("data-edt-bridge-opaque", "");
            continue;
        }
        const control = node.matches("input, textarea, select, [contenteditable]:not([contenteditable=false])");
        const owner = node.closest("[id^=form]");
        const id = owner?.id || "";
        const direct = [...node.childNodes].some(child => child.nodeType === Node.TEXT_NODE && child.data.trim());
        const inline = node.children.length > 0 && [...node.children].every(
            child => /^(inline|contents)/.test(getComputedStyle(child).display));
        let text = direct || inline || control ? node.innerText : "";
        if (node.matches("input, textarea")) text = node.value || node.placeholder;
        if (node.matches("select")) text = [...node.selectedOptions].map(option => option.label).join("\n");
        if (!text) continue;
        let area = node;
        while (area && !area.getClientRects().length) area = area.parentElement;
        if (!area) throw new Error("No mask area for visible DOM text");
        area.setAttribute(tag, ((area.getAttribute(tag) || "") + " " + rows.length).trim());
        rows.push([id, text, control]);
    }
    return rows;
}
"""


# Shared helpers to locate the target form and collect its DOM elements in the 1C web client.
_TARGET_HELPERS_JS = r"""
    const clean = text => String(text || "").replace(/\s+/g, " ").trim();
    const shown = node => {
        if (!node || !node.isConnected) return false;
        const style = getComputedStyle(node);
        return style.display !== "none" && style.visibility === "visible" && node.getClientRects().length > 0;
    };
    const isSystemTitle = text => /^(?:первый запуск|добро пожаловать|блокировка работы|информационная база|начальная страница|установка расширения|подключение расширения|first start|welcome|install extension|extension installation)(?:$|[\s:!.,()\-\u2013\u2014])/i.test(clean(text));
    const windowTitle = node => {
        const stopAt = node.closest("[id^=ps][id$=win], [id^=workAreaItem_]:not([id$=formContent]), [id^=workAreaDialog_]:not([id$=_div]):not([id$=formContent])");
        for (let scope = node; scope && scope !== document.body && scope !== document.documentElement; scope = scope.parentElement) {
            const caption = scope.querySelector("[id$=headerTopLine_title], [id$=captionText]");
            if (caption && shown(caption)) {
                const text = caption.getAttribute("title") || (caption.parentElement && caption.parentElement.dataset ? caption.parentElement.dataset.title : "") || caption.innerText;
                if (clean(text)) return text;
            }
            if (scope === stopAt) break;
        }
        return "";
    };
    const findTarget = wanted => {
        const forms = [...document.querySelectorAll("[id^=form][id$=_mainGroup]")].filter(shown).map(group => {
            const floating = group.closest("[id^=ps][id$=win]");
            return {group, floating, prefix: group.id.slice(0, -"mainGroup".length), title: windowTitle(group),
                    z: floating ? Number(getComputedStyle(floating).zIndex) || 0 : -1,
                    area: floating ? floating.querySelector("[id$=formContent]") || floating : group};
        });
        if (!forms.length) return null;
        // The title of a modified object ends with an asterisk that the test manager does not report.
        const normal = text => clean(text).replace(/\s*\*$/, "").toLowerCase();
        const wantedNorm = normal(wanted);
        let named = wantedNorm ? forms.filter(form => normal(form.title) === wantedNorm) : [];
        if (named.length === 0 && wantedNorm.length >= 3) {
            named = forms.filter(form => {
                const ft = normal(form.title);
                return ft.length >= 3 && !isSystemTitle(ft) && (wantedNorm.includes(ft) || ft.includes(wantedNorm));
            });
        }
        const rank = form => [
            isSystemTitle(form.title) ? 0 : 1,
            form.floating ? 1 : 0,
            form.z,
        ];
        const sorted = [...forms].sort((a, b) => {
            const ra = rank(a), rb = rank(b);
            for (let i = 0; i < ra.length; i++) {
                if (rb[i] !== ra[i]) return rb[i] - ra[i];
            }
            return 0;
        });
        const target = named.length === 1 ? named[0] : sorted[0];
        return {target, forms, matchedTitle: named.length === 1};
    };
    // The parts of one item: form3_Number is the item, form3_Number_div its frame, form3_Number_i0 its input,
    // form3_Number#title_text its title, form3_Number_CB a button of the input.
    const part = /^(.*?)(#.*|_div|_i[0-9]+|_DLB|_CB|_OB|_CLR|_container|_right|_search|_col_[0-9]+|_cmd_[0-9_]+)$/;
    // Not items of the form layout: the entries of submenus and context menus, the editors of table columns.
    const service = /^(popup_|allActions)|_(all_)?sub(_submenu)?$|_submenu$|_preloader$/;
    const collectElements = target => {
        const items = new Map();
        const pages = new Map();
        for (const node of target.area.querySelectorAll("[id]")) {
            if (node.id.startsWith("thpage_" + target.prefix)) {
                pages.set(node.id.slice(("thpage_" + target.prefix).length), node);
                continue;
            }
            if (!node.id.startsWith(target.prefix)) continue;
            const id = node.id.slice(target.prefix.length);
            const match = part.exec(id);
            const name = match ? match[1] : id;
            if (!name || name.startsWith("$") || name === "mainGroup" || service.test(name)) continue;
            if (node.parentElement.closest(".grid, [id$=_submenu], .submenu")) continue;
            if (!items.has(name)) items.set(name, {});
            items.get(name)[match ? match[2] : ""] = node;
        }
        return {items, pages};
    };
"""

# The form as text for a model without vision. The web client names the parts of an item by suffixes of
# its id: form3_Number is the item, form3_Number_i0 its input, form3_Number#title_text its title. Some
# captions are drawn from data attributes by CSS, so innerText misses them: window titles and page tabs
# are read from those attributes.
_LAYOUT = r"""
({title: wanted, maxItems, maxRows, maxColumns, maxValueLength, maxRawLength, sheetNames = []}) => {
""" + _TARGET_HELPERS_JS + r"""
    let rawLength = 0, rawTruncated = false;
    const readText = text => {
        const value = String(text ?? "");
        if (value.length > maxValueLength || rawLength + value.length > maxRawLength) {
            rawTruncated = true;
            return "";
        }
        rawLength += value.length;
        return value;
    };
    const rect = node => {
        const box = node.getBoundingClientRect();
        return [box.left, box.top, box.width, box.height];
    };
    const overflows = node => Boolean(node) && (node.scrollWidth > node.clientWidth + 1
                                                || node.scrollHeight > node.clientHeight + 1);
    const selected = node => Boolean(node) && (node.classList.contains("select") || node.classList.contains("checked")
                                               || node.getAttribute("aria-checked") === "true");
    // Every form on the screen: the one in the main window and those in the floating windows over it.
    const found = findTarget(wanted);
    if (!found) return null;
    const {target, forms, matchedTitle} = found;
    const origin = rect(target.group);
    const view = rect(target.area);
    // The share of a box inside the window and its scrolled containers: an item can lie in the form and still
    // be out of sight, past the window edge or below a scrolled panel.
    const visibleShare = node => {
        let [left, top, width, height] = rect(node);
        let right = left + width, bottom = top + height;
        const area = width * height;
        if (!area) return 1;
        const clip = (x, y, w, h) => {
            left = Math.max(left, x); top = Math.max(top, y);
            right = Math.min(right, x + w); bottom = Math.min(bottom, y + h);
        };
        clip(...view);
        clip(0, 0, innerWidth, innerHeight);
        for (let scope = node.parentElement; scope && scope !== target.area; scope = scope.parentElement) {
            if (getComputedStyle(scope).overflow !== "visible") clip(...rect(scope));
        }
        return Math.max(0, right - left) * Math.max(0, bottom - top) / area;
    };
    const place = node => {
        const [left, top, width, height] = rect(node);
        return `${Math.round(left - origin[0])},${Math.round(top - origin[1])} ${Math.round(width)}x${Math.round(height)}`;
    };
    const {items, pages} = collectElements(target);
    const lines = [], hidden = [], tables = [];
    let truncated = false;
    const describe = (name, kind, title, value, box, extra, options = []) => {
        if (lines.length >= maxItems) {
            truncated = true;
            return;
        }
        const flags = extra.filter(Boolean);
        const share = visibleShare(box);
        if (share === 0) flags.push("offscreen");
        else if (share < 0.98) flags.push("cut");
        lines.push([name, kind, readText(title), readText(value), place(box), flags, options.map(readText)]);
    };
    const describePages = (group) => {
        for (const [page, header] of pages) {
            if (header.closest(".frameTabs") !== group) continue;
            const content = document.getElementById(target.prefix + page + "_div");
            const label = header.querySelector("[data-content]");
            const text = label ? label.dataset.content : header.innerText;
            if (shown(header)) {
                describe(page, "page", text, "", header, [selected(header) && "current"]);
            } else if (shown(content)) {
                // Pages shown without tabs: the page in view is the current one.
                describe(page, "page", text, "", content, ["current"]);
            } else {
                hidden.push(page);
            }
        }
    };
    const describeTable = (name, main) => {
        const grid = document.getElementById("grid_" + target.prefix + name) || main;
        const indexed = cells => new Map([...cells].filter(shown).map(
            (cell, position) => [Number(cell.getAttribute("colindex") ?? position), cell.innerText]));
        const headers = indexed(grid.querySelectorAll(".gridHead:not(.gridFoot) .gridBox"));
        const body = grid.querySelector(".gridBody");
        const rows = [...grid.querySelectorAll(".gridBody .gridLine")].filter(shown);
        const sample = rows.slice(0, maxRows);
        const cells = sample.map(row => indexed(row.querySelectorAll(".gridBox")));
        const indexes = new Set(headers.keys());
        for (const row of cells) {
            for (const index of row.keys()) indexes.add(index);
        }
        const columns = [...indexes].sort((a, b) => a - b).slice(0, maxColumns);
        tables.push({name, columns: columns.map(index => readText(headers.get(index))), current: sample.findIndex(selected),
                     rows: cells.map(row => columns.map(index => readText(row.get(index)))),
                     more: rows.length > maxRows || indexes.size > maxColumns || overflows(body)});
    };
    for (const [name, parts] of items) {
        const main = parts[""] || parts["#text"] || parts["#image"];
        const caption = parts["#title_text"];
        const input = parts["_i0"];
        const box = [main, parts["_div"], parts["#text_div"], parts["#image_div"], input].find(shown);
        if (box && !(box.getBoundingClientRect().width && box.getBoundingClientRect().height)) continue;
        if (!box) {
            if (main && (parts["_div"] || parts["#text_div"])) hidden.push(name);
            continue;
        }
        const has = name => Boolean(main) && main.classList.contains(name);
        // A button of the form body wraps its press in a frame; a button of a command bar is the press itself.
        const press = has("press") ? main : main && main.querySelector(":scope > a.press");
        let title = caption && shown(caption) ? caption.innerText : "";
        let kind, value = "", extra = [], options = [];
        if (matchedTitle && sheetNames.includes(name)) {
            kind = "spreadsheet";
        } else if (input || has("field")) {
            kind = "input";
            value = input && input.type !== "password" ? String(input.value ?? "") : "";
            // An empty date or number shows its input mask, which is not a value.
            if (!/[^\s._:\-/()]/.test(value)) value = "";
            const hint = main && main.querySelector(".inputHint");
            if (!title && !value && hint && shown(hint)) {
                title = hint.innerText;
                extra.push("hint");
            }
            extra.push(input && input.disabled && "disabled",
                       ((input && input.readOnly) || has("fieldReadOnly")) && "readonly",
                       overflows(input) && "clipped", input && document.activeElement === input && "focus");
        } else if (has("checkbox")) {
            kind = "check";
            value = selected(main) ? "on" : "off";
        } else if (has("switch")) {
            kind = "switch";
            value = selected(main) ? "on" : "off";
        } else if (has("frameTumbler") || has("frameRadio")) {
            kind = "choice";
            const nodes = [...main.querySelectorAll(".tumblerItem, .radioItem")].filter(shown);
            value = nodes.filter(selected).map(option => option.innerText).join(", ");
            options = nodes.slice(0, maxColumns).map(option => option.innerText);
        } else if (press) {
            kind = "button";
            value = press.innerText.trim() ? press.innerText : press.getAttribute("title") || main.getAttribute("title");
            const state = name => press.classList.contains(name);
            extra.push(state("pressDisabled") && "disabled", state("pressDefault") && "default",
                       overflows(press) && "clipped");
        } else if (has("staticText")) {
            kind = has("staticTextHyper") ? "link" : "text";
            value = main.innerText;
            extra.push(overflows(main) && "clipped");
        } else if (has("frameTabs")) {
            kind = "pages";
        } else if (has("grid")) {
            kind = "table";
        } else if (main && main.querySelector(":scope > .imageContainer")) {
            kind = "picture";
        } else if (has("frameCommand")) {
            continue;
        } else if (title) {
            kind = "group";
        } else {
            continue;
        }
        if (title && overflows(caption) && !extra.includes("clipped")) extra.push("clipped");
        describe(name, kind, title, value, box, extra, options);
        if (kind === "pages") describePages(main);
        if (kind === "table") describeTable(name, main);
        if (truncated) break;
    }
    // A window over the form: a warning, a question or an error the form did not expect.
    const over = forms.filter(form => form.z > target.z)
        .sort((a, b) => b.z - a.z).map(form => form.title || form.group.innerText);
    const others = forms.filter(form => form !== target && form.z <= target.z).map(form => form.title)
        .filter(Boolean);
    const panel = document.getElementById((target.floating ? target.floating.id.slice(0, -3) : "") + "messageCell");
    const messages = shown(panel) ? [...panel.querySelectorAll(".gridBody .gridLine")].filter(shown)
        .map(line => line.innerText).filter(Boolean) : [];
    const limited = values => values.slice(0, maxRows).map(readText);
    return {title: readText(target.title), matchedTitle, prefix: target.prefix,
            size: `${Math.round(origin[2])}x${Math.round(origin[3])}`, items: lines, tables, hidden,
            messages: limited(messages), over: limited(over), others: limited(others),
            truncated: truncated || rawTruncated || [messages, over, others].some(values => values.length > maxRows)};
}
"""


# The cells of a spreadsheet field whose text the web client cuts. The field draws its cells inside same-origin
# frames: a row is div.R<n> with the row number in "y", a cell is div[x] with the column number in "x", its text an
# absolutely placed span. A cell lets a long text run on over empty neighbours (overflow visible) and cuts it when the
# next cell has a value (overflow hidden): a text wider or taller than such a cell is what the user cannot read.
_SHEET_CLIPS = r"""
({prefix, names, limit}) => {
    const result = Object.create(null);
    for (const name of names) {
        const field = document.getElementById(prefix + name);
        if (!field) continue;
        const found = [], seen = new Set();
        let more = false;
        frames: for (const frame of field.querySelectorAll("iframe")) {
            let doc = null;
            try { doc = frame.contentDocument; } catch (error) { continue; }
            if (!doc || !doc.body) continue;
            const view = doc.defaultView;
            for (const cell of doc.body.querySelectorAll("div[y] > div[x]")) {
                if (!cell.textContent.trim()) continue;
                const style = view.getComputedStyle(cell);
                const cutX = style.overflowX !== "visible", cutY = style.overflowY !== "visible";
                if (style.visibility !== "visible" || (!cutX && !cutY)) continue;
                // The glyphs, not the span: the span of a cell that may run on is wider than its text.
                const t = {left: Infinity, right: -Infinity, top: Infinity, bottom: -Infinity};
                const walker = doc.createTreeWalker(cell, 4);
                for (let node = walker.nextNode(); node; node = walker.nextNode()) {
                    if (!node.data.trim() || view.getComputedStyle(node.parentElement).visibility !== "visible") continue;
                    const range = doc.createRange();
                    range.selectNodeContents(node);
                    for (const box of range.getClientRects()) {
                        t.left = Math.min(t.left, box.left); t.right = Math.max(t.right, box.right);
                        t.top = Math.min(t.top, box.top); t.bottom = Math.max(t.bottom, box.bottom);
                    }
                }
                if (t.right < t.left) continue;
                t.width = t.right - t.left; t.height = t.bottom - t.top;
                const c = cell.getBoundingClientRect();
                const left = c.left + cell.clientLeft, top = c.top + cell.clientTop;
                const wide = cutX && (t.left < left - 1 || t.right > left + cell.clientWidth + 1);
                const tall = cutY && (t.top < top - 1 || t.bottom > top + cell.clientHeight + 1);
                if (!wide && !tall) continue;
                const text = cell.innerText.trim();
                if (!text) continue;
                const row = cell.parentElement.getAttribute("y"), column = cell.getAttribute("x");
                const key = row + ":" + column;
                if (seen.has(key)) continue;
                if (found.length >= limit) {
                    more = true;
                    break frames;
                }
                seen.add(key);
                found.push([Number(row) + 1, Number(column) + 1, text, Math.round(t.width), Math.round(c.width),
                            Math.round(t.height), Math.round(c.height), tall]);
            }
        }
        result[name] = {cells: found, more};
    }
    return result;
}
"""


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


def mask_indexes(rows, flt):
    indexes = []
    for index, (element_id, value, control) in enumerate(rows):
        match = _FIELD.fullmatch(element_id)
        name = match[1] if match else None
        if (control and not name) or flt.named(name, value) != value:
            indexes.append(index)
    return indexes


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
    fast_copyfile(external, staged)
    for path in (folder, staged):
        allow_worker_read(path)
    return folder, staged


def copy_infobase(stack, source):
    root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=COPY_PREFIX)))
    base = root / "base"
    base.mkdir(mode=0o700)
    fast_copyfile(source / "1Cv8.1CD", base / "1Cv8.1CD")
    ids = _worker_ids()
    if ids is not None:
        root.chmod(0o711)
        for path in (base, base / "1Cv8.1CD"):
            os.chown(path, *ids)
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
        from playwright.sync_api import Error as failure
    try:
        # Sync Playwright dispatches request interception callbacks only while its event loop runs.
        page.wait_for_timeout(max(1, int(seconds * 1000)))
    except failure as error:
        raise WebError("session_exited", "The browser closed during the form check.") from error


def _wait_port(process, port, deadline, owns_listener=None, pause=time.sleep):
    while process.poll() is None and time.monotonic() < deadline:
        if (owns_listener is None or owns_listener(process, port)) and _accepting(port):
            return
        pause(min(0.1, max(0.0, deadline - time.monotonic())))
    if process.poll() is not None:
        raise WebError("web_publication_failed", f"Apache exited with code {process.returncode} while opening port {port}.")
    raise WebError("web_publication_failed", f"Apache did not open port {port} before the time limit.")


def _milliseconds(deadline):
    return max(1, int((deadline - time.monotonic()) * 1000))


def _lock(stack):
    # Apache needs 1538 for its single worker. Reserving the other standard port serializes runs
    # before Apache opens the test listener, without leaving a lock file from an interrupted run.
    guard = stack.enter_context(socket.socket())
    try:
        guard.bind(("127.0.0.1", TEST_PORT + 1))
    except OSError as error:
        raise WebError("web_publication_failed", "The standard web test port 1539 is already in use.") from error
    if _accepting(TEST_PORT):
        raise WebError("web_publication_failed", "The standard web test ports 1538–1539 are already in use.")


#: The buttons that answer a window a configuration opens over the main window when a session starts. The
#: Standard Subsystems Library opens one when a file infobase lies at another path than where it was opened before
#: and lacks its check file, as every copy of a test run does: "This is a copy of the infobase" keeps the scheduled
#: work with external resources of the copy blocked, the answer a test run needs.
START_ANSWERS = ("Это копия информационной базы", "This is a copy of the infobase")
#: Floating browser-extension install prompts that the 1C web client may open automatically on large configs.
EXTENSION_PROMPT_TITLES = (
    "установка расширения",
    "подключение расширения",
    "install extension",
    "extension installation",
)
EXTENSION_PROMPT_ANSWERS = (
    "Отмена",
    "Закрыть",
    "Продолжить без установки",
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


def _find_button_by_captions(page, captions):
    for caption in captions:
        locator = page.get_by_title(caption, exact=True)
        if locator.count():
            return locator
    get_by_text = getattr(page, "get_by_text", None)
    if callable(get_by_text):
        for caption in captions:
            locator = get_by_text(caption, exact=True)
            if locator.count():
                return locator
    return None


def _find_start_answer(page):
    return _find_button_by_captions(page, START_ANSWERS)


def _extension_prompt_title(titles):
    for title in titles or ():
        low = title.casefold()
        if any(low.startswith(prefix) for prefix in EXTENSION_PROMPT_TITLES):
            return title
    return None


def _is_extension_prompt(titles):
    return _extension_prompt_title(titles) is not None


def _dismiss_extension_prompt(page, titles, deadline, failure):
    """Dismiss the web-client browser-extension install prompt without treating it as a blocking form."""
    matched = _extension_prompt_title(titles)
    if matched is None:
        return []
    button = _find_button_by_captions(page, EXTENSION_PROMPT_ANSWERS)
    try:
        if button is not None:
            first = getattr(button, "first", button)
            vis = getattr(first, "is_visible", None)
            if not callable(vis) or vis():
                first.click(timeout=min(3_000, _milliseconds(deadline)))
                wait_for_browser(page, 0.4, failure)
                if not _is_extension_prompt(_window_titles(page)):
                    return [matched]
        page.keyboard.press("Escape")
        wait_for_browser(page, 0.4, failure)
        return [matched]
    except failure:
        return []


def dismiss_extension_prompts(page, deadline):
    """Dismiss any late-appearing browser-extension install prompts over an open form."""
    from playwright.sync_api import Error

    dismissed = []
    for _ in range(3):
        titles = _window_titles(page)
        if not _is_extension_prompt(titles):
            break
        closed = _dismiss_extension_prompt(page, titles, deadline, Error)
        if not closed:
            break
        dismissed.extend(closed)
    return dismissed


def _dismiss_known_start_dialogs(page, deadline, failure):
    """Best-effort dismissal of known platform/SSL start prompts when navigating directly without File - Open."""
    answered = []
    for _ in range(3):
        titles = _window_titles(page)
        if _is_extension_prompt(titles):
            dismissed = _dismiss_extension_prompt(page, titles, deadline, failure)
            if dismissed:
                answered.extend(dismissed)
                continue
        if _modal(page):
            button = _find_start_answer(page)
            if button is not None:
                try:
                    button.first.click(timeout=min(5_000, _milliseconds(deadline)))
                    answered.append(titles[0] if titles else "")
                    wait_for_browser(page, 0.5, failure)
                    continue
                except failure:
                    pass
        banner = _dismiss_bsp_copy_banner(page, deadline, failure)
        if banner:
            answered.extend(banner)
            continue
        break
    return answered


def _dismiss_bsp_copy_banner(page, deadline, failure):
    """Dismiss a non-modal BSP 'infobase moved / copy' form on Version 8.5 start workspace if visible."""
    button = _find_start_answer(page)
    if button is None:
        return []
    first = getattr(button, "first", button)
    try:
        vis = getattr(first, "is_visible", None)
        if callable(vis) and not vis():
            return []
        first.click(timeout=min(3_000, _milliseconds(deadline)))
        wait_for_browser(page, 0.4, failure)
        for cont in ("Продолжить", "Continue"):
            cont_loc = page.get_by_title(cont, exact=True)
            if not cont_loc.count() and callable(getattr(page, "get_by_text", None)):
                cont_loc = page.get_by_text(cont, exact=True)
            if cont_loc.count():
                cont_btn = getattr(cont_loc, "first", cont_loc)
                cvis = getattr(cont_btn, "is_visible", None)
                if not callable(cvis) or cvis():
                    cont_btn.click(timeout=min(3_000, _milliseconds(deadline)))
                    wait_for_browser(page, 0.4, failure)
                    break
        return ["Это копия информационной базы"]
    except failure:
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
                button.first.click(timeout=min(5_000, _milliseconds(deadline)))
                answered.append(titles[0] if titles else "")
            except failure:
                # A window over it takes the click, such as a list a navigation link opened: Escape closes that one.
                page.keyboard.press("Escape")
        elif _is_extension_prompt(titles) and len(answered) < 5:
            answered.extend(_dismiss_extension_prompt(page, titles, deadline, failure))
        elif waited >= UNKNOWN_WINDOW_SECONDS or _milliseconds(deadline) <= 1_000:
            raise WebError("web_start_window", "A window over the main window of the web client blocks File - Open"
                           + (": " + "; ".join(titles) if titles else "") + ".",
                           {"blockingWindows": titles, "answeredWindows": answered})
        else:
            waited += 1
        wait_for_browser(page, 1, failure)
    if not answered:
        answered.extend(_dismiss_bsp_copy_banner(page, deadline, failure))
    titles = _window_titles(page)
    if _is_extension_prompt(titles):
        answered.extend(_dismiss_extension_prompt(page, titles, deadline, failure))
    return answered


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
    _lock(stack)
    root, base = paths
    folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="apache-", dir=root)))
    folder.chmod(0o711)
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
        prefix = f"http://127.0.0.1:{port}/"
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(prefix) else route.abort())
        websocket_prefix = f"ws://127.0.0.1:{port}/"
        page.route_web_socket("**/*", lambda route:
                              route.connect_to_server() if route.url.startswith(websocket_prefix) else route.close())
        client_id = "EdtBridge" + secrets.token_hex(12)
        url = client_url(port, client_id, navigation_link, language, user, interface=interface)
        response = page.goto(url, wait_until="domcontentloaded", timeout=_milliseconds(deadline))
    except Error as error:
        raise WebError("web_publication_failed", "Chromium could not open the temporary publication.") from error
    if response is None or not response.ok:
        status = response.status if response is not None else "no response"
        raise WebError("web_publication_failed", f"The temporary publication returned HTTP {status}.")
    _wait_port(process, TEST_PORT, deadline, pause=lambda seconds: wait_for_browser(page, seconds))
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
        answered = _dismiss_known_start_dialogs(page, deadline, Error)
    return process, page, client_id, answered


_CDP_SESSIONS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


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
    _set_script_execution(page, True)


def unfreeze(page):
    """Resume application scripts in the browser page after reading or capturing a form."""
    _set_script_execution(page, False)


_NAVIGATE_HASH_JS = r"""
fragment => {
    const target = "#" + fragment;
    if (window.location.hash === target) {
        history.replaceState(null, "", window.location.pathname + window.location.search);
    }
    window.location.hash = target;
}
"""


def navigate(page, navigation_link, deadline):
    """Navigate to an internal e1cib/... link in the running web client session via URL hash."""
    from playwright.sync_api import Error

    fragment = quote(navigation_link, safe="/.:?=&")
    try:
        unfreeze(page)
        page.evaluate(_NAVIGATE_HASH_JS, fragment)
        wait_for_browser(page, min(0.3, max(0.05, deadline - time.monotonic())), Error)
        _dismiss_known_start_dialogs(page, deadline, Error)
    except Error as error:
        raise WebError("navigation_failed", f"Chromium could not navigate to {navigation_link}.") from error


def form_text(raw, flt, *, sheets=(), table_columns=None, clips=None):
    """The form read from the DOM as lines for a model, with the values passed through the filter.

    A value whose field name or title names personal data is replaced whole, other text by its shape, the
    same rules as in the other answers. Lines keep the answer compact: a JSON object per item would take
    several times the tokens."""
    remaining = MAX_FORM_TEXT
    limit_reached = False

    def shortened(text):
        flat = " ".join(text.split())
        return (flt.text(flat) if flat != text else text)[:MAX_TEXT]

    def caption(text):
        return shortened(flt.text(text))

    def value(name, title, text):
        return shortened(flt.named(name if flt.kind_of(name) else title, text))

    def line(fields, flags=()):
        return " | ".join(fields) + (" | " + " ".join(flags) if flags else "")

    def fits(text):
        nonlocal remaining, limit_reached
        if len(text) > remaining:
            limit_reached = True
            return False
        remaining -= len(text) + 1
        return True

    def bounded(lines):
        result = []
        for text in lines:
            if not fits(text):
                break
            result.append(text)
        return result

    items = []
    for name, kind, title, text, box, flags, options in raw.get("items") or []:
        if options:
            labels = "/".join(value(name, title, option) for option in options)
            flags = [*flags, "options=" + labels[:MAX_TEXT]]
        item = line([name, kind, caption(title), value(name, title, text), box], flags)
        if not fits(item):
            break
        items.append(item)
    tables = []
    for table in raw.get("tables") or []:
        name = table["name"]
        columns = table.get("columns") or []
        by_title = {}
        for column in (table_columns or {}).get(name, []):
            key = " ".join(column["title"].split()).casefold()
            by_title.setdefault(key, []).append(column["name"])
        keys = [" ".join(title.split()).casefold() for title in columns]
        owners = [by_title[key][0] if keys.count(key) == 1 and len(by_title.get(key, ())) == 1 else ""
                  for key in keys]
        header = line(caption(title) for title in columns)
        if not fits(header):
            break
        raw_rows = table.get("rows") or []
        withheld = False

        def table_cell(index, cell):
            nonlocal withheld
            owner = owners[index] if index < len(owners) else ""
            title = columns[index] if index < len(columns) else ""
            if cell and flt.active and not owner and not flt.kind_of(title):
                withheld = True
                return "[withheld]"
            return value(owner, title, cell)

        rows = bounded(line(table_cell(index, cell) for index, cell in enumerate(row)) for row in raw_rows)
        entry = {"name": name, "columns": header, "rows": rows}
        if withheld:
            entry["withheld"] = True
        current = table.get("current", -1)
        if 0 <= current < len(rows):
            entry["currentRow"] = current + 1
        if table.get("more") or len(rows) < len(raw_rows):
            entry["more"] = True
        tables.append(entry)
    spreadsheets = []
    sheets = tuple(sheets)
    for sheet in sheets:
        name, title = sheet["name"], sheet["title"]
        header = caption(title)
        if not fits(header):
            break
        rows = bounded(line(value(name, title, cell) for cell in row) for row in sheet["rows"])
        entry = {"name": name, "title": header, "rows": rows}
        if sheet.get("truncated") or len(rows) < len(sheet["rows"]):
            entry["more"] = True
        spreadsheets.append(entry)
    clip_groups = clips or {}
    for sheet, entry in zip(sheets, spreadsheets):
        name, title = sheet["name"], sheet["title"]
        clipped = clip_groups.get(name) or {}
        if clipped.get("cells"):
            entry["clipped"] = bounded(
                line([f"R{row}C{column}", value(name, title, text),
                      f"{width}/{cell_width} px" + (f", {height}/{cell_height} px high" if cut_vertically
                                                    else "")])
                for row, column, text, width, cell_width, height, cell_height, cut_vertically in clipped["cells"])
            if clipped.get("more") or len(entry["clipped"]) < len(clipped["cells"]):
                entry["clippedMore"] = True
    text = {"title": caption(raw.get("title") or ""), "size": raw.get("size", ""), "legend": LEGEND,
            "items": items}
    for key, found in (("tables", tables), ("spreadsheets", spreadsheets),
                       ("messages", [caption(item) for item in raw.get("messages") or []]),
                       ("overForm", [caption(item) for item in raw.get("over") or []]),
                       ("otherWindows", [caption(item) for item in raw.get("others") or []])):
        if found:
            text[key] = found
    hidden = list(dict.fromkeys(raw.get("hidden") or []))
    if hidden:
        # A large configuration hides dozens of items by its options; the first ones are enough to tell
        # a hidden item from an absent one.
        more = len(hidden) - MAX_HIDDEN
        text["hidden"] = ", ".join(hidden[:MAX_HIDDEN]) + (f" and {more} more" if more > 0 else "")
    if raw.get("truncated") or limit_reached:
        text["truncated"] = True
    return text


def read_form(page, flt, title, *, sheets=(), table_columns=None, panel_messages=(), panel_truncated=False):
    """The form in front, or the one titled `title`, as text; see form_text."""
    from playwright.sync_api import Error

    try:
        _freeze(page)
        raw = page.evaluate(_LAYOUT, dict(LAYOUT_LIMITS, title=title or "",
                                          sheetNames=[sheet["name"] for sheet in sheets]))
    except Error as error:
        raise WebError("form_text_failed", "Chromium could not read the form from the DOM.") from error
    if not raw:
        raise WebError("form_text_failed", "The web client shows no form.")
    if not raw.get("matchedTitle"):
        result = form_text(raw, flt)
        if title or raw.get("matchedTitle") is False:
            result["targetMatched"] = False
        return result
    if not raw.get("messages"):
        raw = dict(raw, messages=panel_messages, truncated=raw.get("truncated") or panel_truncated)
    clips = None
    if sheets and raw.get("prefix"):
        try:
            clips = page.evaluate(_SHEET_CLIPS, {"prefix": raw["prefix"], "names": [sheet["name"] for sheet in sheets],
                                                 "limit": MAX_CLIPPED})
        except Error:
            # The cells are read anyway; only the marks of a cut text are missing.
            clips = None
    return form_text(raw, flt, sheets=sheets, table_columns=table_columns, clips=clips)


_FORM_CROP_BOX = r"""
({title: wanted}) => {
""" + _TARGET_HELPERS_JS + r"""
    const found = findTarget(wanted);
    if (!found) return null;
    const {target, matchedTitle} = found;
    if (!matchedTitle && isSystemTitle(target.title)) return null;
    const clampRect = (left, top, right, bottom) => {
        const l = Math.max(0, Math.floor(left));
        const t = Math.max(0, Math.floor(top));
        const r = Math.min(innerWidth, Math.ceil(right));
        const b = Math.min(innerHeight, Math.ceil(bottom));
        if (r <= l || b <= t) return null;
        return {x: l, y: t, width: r - l, height: b - t};
    };
    const isShellContainer = node => {
        if (!node || node === document.body || node === document.documentElement) return true;
        if (node.classList.contains("surfaceBlack")) return true;
        return Boolean(node.querySelector(
            "#themesCell, #captionbar, #openedCell, #sidebar, #sidebarCell, #openbar, #openbarCell, #toolbar, #toolbarCell"
        ));
    };
    const groupRect = target.group.getBoundingClientRect();
    const formContent = target.group.closest("[id$=formContent]");
    const candidates = [];
    if (target.floating && target.floating.classList.contains("surfaceBlack")) {
        // Version 8.5 modal dialog card lives inside the full-screen .surfaceBlack backdrop.
        const backdropRect = target.floating.getBoundingClientRect();
        let card = null;
        for (let cur = target.group; cur && cur !== target.floating; cur = cur.parentElement) {
            if (!shown(cur) || isShellContainer(cur)) continue;
            const r = cur.getBoundingClientRect();
            const smallerThanBackdrop = (r.width < backdropRect.width - 8) || (r.height < backdropRect.height - 8);
            if (smallerThanBackdrop && r.width >= Math.max(1, groupRect.width - 2) && r.height >= Math.max(1, groupRect.height - 2)) {
                card = cur;
            }
        }
        if (card) candidates.push(card);
    }
    const workItem = target.group.closest(
        "[id^=workAreaItem_]:not([id$=formContent]), "
        + "[id^=workAreaDialog_]:not([id$=_div]):not([id$=formContent]), #mainWorkArea"
    );
    if (workItem) candidates.push(workItem);
    if (formContent) {
        if (formContent.parentElement) candidates.push(formContent.parentElement);
        candidates.push(formContent);
    }
    if (target.floating && !target.floating.classList.contains("surfaceBlack")) {
        candidates.push(target.floating);
    }
    if (target.group.parentElement) candidates.push(target.group.parentElement);
    candidates.push(target.group);
    for (const node of candidates) {
        if (!node || !shown(node) || isShellContainer(node)) continue;
        const rect = node.getBoundingClientRect();
        if (rect.width >= Math.max(1, groupRect.width - 2) && rect.height >= Math.max(1, groupRect.height - 2)) {
            return clampRect(rect.left, rect.top, rect.right, rect.bottom);
        }
    }
    // Fallback when a wrapper collapses because its children are absolutely positioned.
    let left = groupRect.left, top = groupRect.top, right = groupRect.right, bottom = groupRect.bottom;
    const scope = (formContent && formContent.parentElement && !isShellContainer(formContent.parentElement))
        ? formContent.parentElement : target.group.parentElement;
    if (scope && !isShellContainer(scope)) {
        for (const part of scope.querySelectorAll(
            "[id$=headerTopLine], [id$=headerTopLine_title], [id$=navigatorArea], "
            + "[id$=topCommandBarArea], [id$=messageCell]"
        )) {
            if (!shown(part)) continue;
            const pr = part.getBoundingClientRect();
            if (pr.width > 0 && pr.height > 0) {
                left = Math.min(left, pr.left);
                top = Math.min(top, pr.top);
                right = Math.max(right, pr.right);
                bottom = Math.max(bottom, pr.bottom);
            }
        }
    }
    return clampRect(left, top, right, bottom);
}
"""


_HIGHLIGHT_OVERLAY_ID = "edt-bridge-highlights-overlay"
_REMOVE_HIGHLIGHTS = f'() => {{ const el = document.getElementById("{_HIGHLIGHT_OVERLAY_ID}"); if (el) el.remove(); }}'
_HIGHLIGHT_WEB = r"""
({specs, title: wanted, clip = null}) => {
""" + _TARGET_HELPERS_JS + form_highlights.OVERLAY_HELPER_JS + r"""
    const old = document.getElementById("edt-bridge-highlights-overlay");
    if (old) old.remove();
    const found = findTarget(wanted);
    if (!found) {
        return {matched: [], missing: specs.map(s => s.item), otherPage: []};
    }
    const {target} = found;
    const {items, pages} = collectElements(target);
    const hiddenPageDivs = [];
    for (const pageName of pages.keys()) {
        const content = document.getElementById(target.prefix + pageName + "_div");
        if (content && !shown(content)) hiddenPageDivs.push(content);
    }
    const resolveNode = name => {
        if (pages.has(name)) {
            const header = pages.get(name);
            const content = document.getElementById(target.prefix + name + "_div");
            if (shown(header)) return {box: header, onOtherPage: false};
            if (shown(content)) return {box: content, onOtherPage: false};
            return {box: null, onOtherPage: Boolean(content)};
        }
        const parts = items.get(name);
        if (parts) {
            const main = parts[""] || parts["#text"] || parts["#image"];
            const input = parts["_i0"];
            let box = [main, parts["_div"], parts["#text_div"], parts["#image_div"], input].find(shown);
            if (main && main.classList.contains("grid")) {
                const grid = document.getElementById("grid_" + target.prefix + name);
                if (shown(grid)) box = grid;
            }
            if (box && box.getBoundingClientRect().width && box.getBoundingClientRect().height) {
                return {box, onOtherPage: false};
            }
            const probe = parts["_div"] || main || parts["#text_div"] || parts["#image_div"] || input;
            const onOtherPage = Boolean(probe && hiddenPageDivs.some(div => div.contains(probe)));
            return {box: null, onOtherPage};
        }
        const msgMatch = /^(?:\$?message):(\d+)$/.exec(name);
        if (msgMatch) {
            const panel = document.getElementById((target.floating ? target.floating.id.slice(0, -3) : "") + "messageCell");
            if (shown(panel)) {
                const lines = [...panel.querySelectorAll(".gridBody .gridLine")].filter(shown);
                const line = lines[Number(msgMatch[1])];
                if (line) return {box: line, onOtherPage: false};
            }
        }
        return {box: null, onOtherPage: false};
    };
    const clipX = clip ? clip.x : 0;
    const clipY = clip ? clip.y : 0;
    const clipW = clip ? clip.width : innerWidth;
    const clipH = clip ? clip.height : innerHeight;
    const container = document.createElement("div");
    container.id = "edt-bridge-highlights-overlay";
    container.style.cssText = (
        `position:fixed;left:${clipX}px;top:${clipY}px;width:${clipW}px;height:${clipH}px;`
        + "overflow:hidden;pointer-events:none;z-index:2147483647;"
    );
    document.body.appendChild(container);
    const matched = [], missing = [], otherPage = [];
    for (const spec of specs) {
        const resolved = resolveNode(spec.item);
        if (!resolved.box) {
            missing.push(spec.item);
            if (resolved.onOtherPage) otherPage.push(spec.item);
            continue;
        }
        const rect = resolved.box.getBoundingClientRect();
        const pad = spec.padding ?? 4;
        const left = Math.max(clipX, rect.left - pad);
        const top = Math.max(clipY, rect.top - pad);
        const right = Math.min(clipX + clipW, rect.right + pad);
        const bottom = Math.min(clipY + clipH, rect.bottom + pad);
        if (right <= left || bottom <= top) {
            missing.push(spec.item);
            continue;
        }
        const bounds = {
            x: Math.round(left - clipX),
            y: Math.round(top - clipY),
            width: Math.max(1, Math.round(right - left)),
            height: Math.max(1, Math.round(bottom - top)),
        };
        appendHighlightBox(container, bounds, spec);
        matched.push({item: spec.item, bounds});
    }
    return {matched, missing, otherPage};
}
"""


def _normalize_clip(raw):
    if not isinstance(raw, dict):
        return None
    try:
        x = int(raw["x"])
        y = int(raw["y"])
        width = int(raw["width"])
        height = int(raw["height"])
    except (KeyError, TypeError, ValueError):
        return None
    if x < 0 or y < 0 or width < 1 or height < 1:
        return None
    return {"x": x, "y": y, "width": width, "height": height}


def capture(page, output, flt, deadline, *, highlights=None, title="", crop_to_form=False):
    """Save the Chromium capture: with the field masks applied when the personal data filter is on.

    When ``crop_to_form`` is true, clips the capture to the active form container in the DOM while
    preserving ``EDT_BRIDGE_PII`` masking and recalculating ``highlights`` frames and reported
    bounds relative to the cropped frame.
    """
    from playwright.sync_api import Error

    highlight_raw = None
    clip = None
    warnings = []
    try:
        _freeze(page)
        options = {"animations": "disabled", "caret": "hide", "timeout": _milliseconds(deadline)}
        if crop_to_form:
            clip = _normalize_clip(page.evaluate(_FORM_CROP_BOX, {"title": title or ""}))
            if clip is not None:
                options["clip"] = clip
            else:
                warnings.append("cropToForm: active form container not found in DOM; saved full screenshot")
        if flt.active:
            rows = page.evaluate(_SNAPSHOT, _TAG)
            if not rows:
                raise WebError("screenshot_failed", "No visible DOM content was available for filtering.")
            options["style"] = _build_mask_style(mask_indexes(rows, flt))
        if highlights is not None:
            payload = {"specs": highlights, "title": title or ""}
            if clip is not None:
                payload["clip"] = clip
            highlight_raw = page.evaluate(_HIGHLIGHT_WEB, payload)
        try:
            png = page.screenshot(**options)
        finally:
            if highlights is not None:
                try:
                    page.evaluate(_REMOVE_HIGHLIGHTS)
                except Error:
                    pass
    except Error as error:
        raise WebError("screenshot_failed", "Chromium could not capture the masked DOM.") from error
    destination = output / "screenshot.png"
    destination.write_bytes(png)
    result = {"screenshot": str(destination), "screenshotMasked": flt.active}
    if crop_to_form:
        result["screenshotCropped"] = clip is not None
        if clip is not None:
            result["screenshotCrop"] = clip
    if highlights is not None:
        summary, highlight_warnings = form_highlights.summarize(highlight_raw)
        result["highlights"] = summary
        warnings.extend(highlight_warnings)
    if warnings:
        result["warnings"] = warnings
    return result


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
        wait_for_browser(page, min(0.25, max(0.05, wait_until - time.monotonic())), failure)
    if _first_visible(page, _LOGIN_PASSWORD_SELECTORS) is not None and not _has_open_form(page):
        raise WebError("access_denied", "Authentication failed on the external web stand.")
    return True


_DEFAULT_PORTS = {"http": 80, "ws": 80, "https": 443, "wss": 443}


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
    except Error as error:
        raise WebError("web_publication_failed", "Chromium could not open the external web stand.") from error

    if response is None:
        raise WebError("web_publication_failed", "The external web stand returned no HTTP response.")
    if response.status in (401, 403):
        raise WebError("access_denied", f"The external web stand refused access (HTTP {response.status}).")
    if not response.ok:
        raise WebError("web_publication_failed", f"The external web stand returned HTTP {response.status}.")

    _authenticate_web_login(page, user, password, deadline, Error)
    answered = _dismiss_known_start_dialogs(page, deadline, Error)
    wait_until = min(deadline, time.monotonic() + 15.0)
    while not _has_open_form(page) and time.monotonic() < wait_until:
        answered.extend(_dismiss_known_start_dialogs(page, deadline, Error))
        if _has_open_form(page):
            break
        wait_for_browser(page, min(0.25, max(0.05, wait_until - time.monotonic())), Error)
    return page, answered


_WEB_FORM_ACTION_JS = r"""
({title: wanted, op, field, button, buttonName, cell, maxRows, maxColumns, maxItems}) => {
""" + _TARGET_HELPERS_JS + r"""
    const found = findTarget(wanted);
    if (!found) return {ok: false, status: "form_not_found", titles: []};
    const {target, forms} = found;
    const {items} = collectElements(target);
    const panel = document.getElementById((target.floating ? target.floating.id.slice(0, -3) : "") + "messageCell");
    const readMessages = () => shown(panel)
        ? [...panel.querySelectorAll(".gridBody .gridLine")].filter(shown).map(n => clean(n.innerText)).filter(Boolean)
        : [];
    const selected = node => Boolean(node) && (node.classList.contains("select") || node.classList.contains("checked")
                                               || node.getAttribute("aria-checked") === "true");
    const observedFields = () => {
        const out = {};
        for (const [name, parts] of items) {
            const main = parts[""] || parts["#text"] || parts["#image"];
            const caption = parts["#title_text"];
            if (main && shown(main)) {
                out[name] = caption && shown(caption) ? clean(caption.innerText) : name;
            }
        }
        return out;
    };
    const readFieldValue = parts => {
        const main = parts[""] || parts["#text"] || parts["#image"];
        const input = parts["_i0"] || (main && main.querySelector("input, textarea, select"));
        if (input) {
            if (input.type === "checkbox") return input.checked ? "on" : "off";
            if (input.tagName === "SELECT") return [...input.selectedOptions].map(o => o.label).join(", ");
            return String(input.value ?? "");
        }
        if (main && (main.classList.contains("checkbox") || main.classList.contains("switch"))) {
            return selected(main) ? "on" : "off";
        }
        if (main && (main.classList.contains("frameTumbler") || main.classList.contains("frameRadio"))) {
            const nodes = [...main.querySelectorAll(".tumblerItem, .radioItem")].filter(shown);
            return nodes.filter(selected).map(o => clean(o.innerText)).join(", ");
        }
        return main ? clean(main.innerText) : "";
    };
    const readTableData = (name, parts) => {
        const main = parts[""] || parts["#text"];
        const grid = document.getElementById("grid_" + target.prefix + name) || main;
        if (!grid) return null;
        const indexed = cells => new Map([...cells].filter(shown).map(
            (c, pos) => [Number(c.getAttribute("colindex") ?? pos), clean(c.innerText)]));
        const headCells = grid.querySelectorAll(".gridHead:not(.gridFoot) .gridBox");
        const bodyRows = [...grid.querySelectorAll(".gridBody .gridLine")].filter(shown);
        if (headCells.length || bodyRows.length) {
            const headers = indexed(headCells);
            const sample = bodyRows.slice(0, maxRows);
            const cells = sample.map(r => indexed(r.querySelectorAll(".gridBox")));
            const indexes = new Set(headers.keys());
            for (const row of cells) for (const k of row.keys()) indexes.add(k);
            const colIds = [...indexes].sort((a, b) => a - b).slice(0, maxColumns);
            const columns = colIds.map((idx, pos) => ({
                name: `Column${pos + 1}`,
                title: headers.get(idx) || `Column${pos + 1}`,
            }));
            const rows = cells.map(row => colIds.map(idx => row.get(idx) || ""));
            return {columns, rows, totalRows: bodyRows.length, totalColumns: indexes.size,
                    truncated: bodyRows.length > maxRows || indexes.size > maxColumns};
        }
        const trs = [...grid.querySelectorAll("tr")].filter(shown);
        if (trs.length) {
            const rows = trs.slice(0, maxRows).map(tr =>
                [...tr.querySelectorAll("th, td")].slice(0, maxColumns).map(td => clean(td.innerText)));
            const colCount = rows.reduce((m, r) => Math.max(m, r.length), 0);
            const padded = rows.map(r => r.concat(Array(Math.max(0, colCount - r.length)).fill("")));
            return {columns: null, rows: padded, totalRows: trs.length, totalColumns: colCount,
                    truncated: trs.length > maxRows};
        }
        return {columns: [], rows: [], totalRows: 0, totalColumns: 0, truncated: false};
    };
    const readSheetCell = (main, rowIdx, colIdx) => {
        const docs = [document];
        for (const frame of main.querySelectorAll("iframe")) {
            try { if (frame.contentDocument) docs.push(frame.contentDocument); } catch (e) {}
        }
        for (const doc of docs) {
            const scope = doc === document ? main : doc.body;
            if (!scope) continue;
            const node = scope.querySelector(`div[y="${rowIdx}"] > div[x="${colIdx}"]`);
            if (node) return clean(node.innerText);
            const tr = scope.querySelectorAll("tr")[rowIdx];
            if (tr) {
                const td = tr.querySelectorAll("th, td")[colIdx];
                if (td) return clean(td.innerText);
            }
        }
        return "";
    };
    if (op === "messages") {
        return {ok: true, title: target.title, messages: readMessages()};
    }
    if (op === "locate_input") {
        const parts = items.get(field);
        if (!parts) return {ok: false, status: "field_not_found", observedFields: observedFields()};
        const main = parts[""] || parts["#text"];
        const input = parts["_i0"] || (main && main.querySelector("input, textarea, select"));
        if (!input || !shown(input)) return {ok: false, status: "field_not_found", observedFields: observedFields()};
        if (!input.id) input.id = "edt_bridge_tmp_input_" + Math.random().toString(36).slice(2);
        return {ok: true, id: input.id, title: target.title};
    }
    if (op === "locate_button") {
        const allButtons = [];
        const seenNodes = new Set();
        for (const [name, parts] of items) {
            const main = parts[""];
            if (!main || !shown(main)) continue;
            const press = main.classList.contains("press") ? main
                : (main.tagName === "BUTTON" ? main : main.querySelector(":scope > a.press, :scope > button"));
            if (!press || !shown(press) || seenNodes.has(press)) continue;
            seenNodes.add(press);
            const caption = clean(press.innerText) || clean(press.getAttribute("title")) || clean(main.getAttribute("title"));
            allButtons.push({name, caption, node: press});
        }
        const matched = buttonName
            ? allButtons.filter(b => b.name === buttonName)
            : allButtons.filter(b => b.caption === button);
        if (matched.length === 0) {
            return {ok: false, status: "button_not_found",
                    observedButtons: allButtons.map(b => ({name: b.name, title: b.caption}))};
        }
        if (matched.length > 1) {
            return {ok: false, status: "ambiguous_button",
                    matchedButtons: matched.map(b => ({name: b.name, title: b.caption}))};
        }
        const node = matched[0].node;
        if (!node.id) node.id = "edt_bridge_tmp_btn_" + Math.random().toString(36).slice(2);
        return {ok: true, id: node.id, title: target.title};
    }
    if (op === "read_field") {
        const parts = items.get(field);
        if (!parts) return {ok: false, status: "field_not_found", observedFields: observedFields()};
        return {ok: true, value: readFieldValue(parts), title: target.title};
    }
    if (op === "read_cell") {
        const parts = items.get(field);
        const main = parts && (parts[""] || parts["#text"]);
        if (!main) return {ok: false, status: "field_not_found", observedFields: observedFields()};
        const m = /^R(\d+)C(\d+)$/.exec(cell || "");
        if (!m) return {ok: false, status: "invalid_input"};
        return {ok: true, value: readSheetCell(main, Number(m[1]) - 1, Number(m[2]) - 1), title: target.title};
    }
    if (op === "read_table") {
        const parts = items.get(field);
        if (!parts) return {ok: false, status: "field_not_found", observedFields: observedFields()};
        const data = readTableData(field, parts);
        return {ok: true, ...data, title: target.title};
    }
    if (op === "read_form") {
        const fields = [], tables = [], spreadsheets = [];
        let truncated = false;
        for (const [name, parts] of items) {
            if (fields.length + tables.length + spreadsheets.length >= maxItems) {
                truncated = true;
                break;
            }
            const main = parts[""] || parts["#text"] || parts["#image"];
            const caption = parts["#title_text"];
            const titleText = caption && shown(caption) ? clean(caption.innerText) : name;
            const input = parts["_i0"] || (main && main.querySelector("input, textarea, select"));
            const box = [main, parts["_div"], input].find(shown);
            if (!box) continue;
            if (main && main.classList.contains("grid")) {
                const td = readTableData(name, parts);
                tables.push({name, title: titleText, columns: td.columns || [], rows: td.rows, truncated: td.truncated});
            } else if (input || (main && (main.classList.contains("field") || main.classList.contains("checkbox")
                       || main.classList.contains("switch") || main.classList.contains("staticText")
                       || main.classList.contains("frameTumbler") || main.classList.contains("frameRadio")))) {
                fields.push({name, title: titleText, presentation: readFieldValue(parts)});
            }
        }
        return {ok: true, actual: {fields, tables, spreadsheets, truncated}, title: target.title};
    }
    if (op === "top_dialog") {
        const over = forms.filter(f => f.z > target.z).sort((a, b) => b.z - a.z);
        if (!over.length) return {ok: true, dialog: null, title: target.title};
        return {ok: true, dialog: {title: over[0].title, text: clean(over[0].group.innerText)}, title: target.title};
    }
    return {ok: false, status: "driver_failed"};
}
"""


def execute_web_steps(page, steps, form_title, deadline):
    """Execute bounded native_scenario steps directly against the 1C web client DOM via Playwright."""
    from playwright.sync_api import Error

    from . import native_scenario

    observations = []
    observed_title = form_title or ""
    baseline_messages = []

    def _run_op(op, **extra):
        payload = {
            "title": form_title or "",
            "op": op,
            "maxRows": native_scenario.MAX_ROWS,
            "maxColumns": native_scenario.MAX_COLUMNS,
            "maxItems": native_scenario.MAX_ITEMS,
            **extra,
        }
        return page.evaluate(_WEB_FORM_ACTION_JS, payload)

    try:
        probe = _run_op("messages")
        if not probe.get("ok"):
            return {
                "status": "form_not_found",
                "stage": "form_lookup",
                "error": "Target form was not found in the external web client DOM.",
                "observedTitles": _window_titles(page),
            }
        observed_title = probe.get("title") or observed_title
        baseline_messages = list(probe.get("messages") or [])

        for index, step in enumerate(steps):
            action = step["action"]
            if action == "input":
                res = _run_op("locate_input", field=step["field"])
                if not res.get("ok"):
                    return {
                        "status": res.get("status", "field_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Field {step['field']!r} not found on form.",
                        "observedFields": res.get("observedFields") or {},
                        "observedTitle": observed_title,
                        "observations": observations,
                    }
                loc = page.locator(f"[id={json.dumps(res['id'])}]")
                loc.fill(step["text"], timeout=min(10_000, _milliseconds(deadline)))
                loc.dispatch_event("change")
                loc.blur()
                wait_for_browser(page, min(0.1, max(0.02, deadline - time.monotonic())), Error)
                observations.append({"action": "input", "completed": True})
            elif action == "click":
                msg_probe = _run_op("messages")
                if msg_probe.get("ok"):
                    baseline_messages = list(msg_probe.get("messages") or [])
                res = _run_op(
                    "locate_button",
                    button=step.get("button"),
                    buttonName=step.get("button_name"),
                )
                if not res.get("ok"):
                    out = {
                        "status": res.get("status", "button_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Button {step.get('button') or step.get('button_name')!r} not found on form.",
                        "observedTitle": observed_title,
                        "observations": observations,
                    }
                    if "observedButtons" in res:
                        out["observedButtons"] = res["observedButtons"]
                    if "matchedButtons" in res:
                        out["matchedButtons"] = res["matchedButtons"]
                    return out
                page.locator(f"[id={json.dumps(res['id'])}]").click(timeout=min(10_000, _milliseconds(deadline)))
                wait_for_browser(page, min(0.25, max(0.05, deadline - time.monotonic())), Error)
                obs = {"action": "click", "completed": True}
                if "expect_error_dialog" in step or "expect_warning" in step:
                    dlg_res = _run_op("top_dialog")
                    dialog = dlg_res.get("dialog") if dlg_res.get("ok") else None
                    if dialog is not None:
                        text = dialog.get("text") or dialog.get("title") or ""
                        page.keyboard.press("Escape")
                        wait_for_browser(page, min(0.15, max(0.02, deadline - time.monotonic())), Error)
                        if "expect_error_dialog" in step:
                            obs.update(errorDialog=text, dialogClosed=True)
                        else:
                            obs.update(warningDialog=text, dialogClosed=True)
                    elif "expect_error_dialog" in step:
                        return {
                            "status": "expected_error_dialog_missing",
                            "stage": "step",
                            "step": index + 1,
                            "error": "Expected error dialog did not appear after click.",
                            "expectedErrorDialog": step["expect_error_dialog"],
                            "observedTitle": observed_title,
                            "observations": observations,
                        }
                    else:
                        after_probe = _run_op("messages")
                        after_msgs = list(after_probe.get("messages") or []) if after_probe.get("ok") else []
                        obs["warningPanel"] = {"before": list(baseline_messages), "actual": after_msgs}
                observations.append(obs)
            elif action == "assert_field":
                res = _run_op("read_field", field=step["field"])
                if not res.get("ok"):
                    return {
                        "status": res.get("status", "field_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Field {step['field']!r} not found on form.",
                        "observedFields": res.get("observedFields") or {},
                        "observedTitle": observed_title,
                        "observations": observations,
                    }
                observations.append({"action": "assert_field", "actual": res.get("value", "")})
            elif action == "assert_cell":
                res = _run_op("read_cell", field=step["field"], cell=step["cell"])
                if not res.get("ok"):
                    return {
                        "status": res.get("status", "field_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Spreadsheet field {step['field']!r} not found on form.",
                        "observedFields": res.get("observedFields") or {},
                        "observedTitle": observed_title,
                        "observations": observations,
                    }
                observations.append({"action": "assert_cell", "actual": res.get("value", "")})
            elif action in ("assert_table", "read_table"):
                res = _run_op("read_table", field=step["field"])
                if not res.get("ok"):
                    return {
                        "status": res.get("status", "field_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Table field {step['field']!r} not found on form.",
                        "observedFields": res.get("observedFields") or {},
                        "observedTitle": observed_title,
                        "observations": observations,
                    }
                entry = {"action": action, "actual": res.get("rows") or [], "truncated": bool(res.get("truncated"))}
                if res.get("columns") is not None:
                    entry["columns"] = res["columns"]
                observations.append(entry)
            elif action == "assert_table_size":
                res = _run_op("read_table", field=step["field"])
                if not res.get("ok"):
                    return {
                        "status": res.get("status", "field_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Table field {step['field']!r} not found on form.",
                        "observedFields": res.get("observedFields") or {},
                        "observedTitle": observed_title,
                        "observations": observations,
                    }
                observations.append({
                    "action": "assert_table_size",
                    "actual": {"rows": int(res.get("totalRows", 0)), "columns": int(res.get("totalColumns", 0))},
                })
            elif action == "assert_messages":
                res = _run_op("messages")
                after_msgs = list(res.get("messages") or []) if res.get("ok") else []
                observations.append({
                    "action": "assert_messages",
                    "before": list(baseline_messages),
                    "actual": after_msgs,
                })
            elif action == "read_form":
                res = _run_op("read_form")
                if not res.get("ok"):
                    return {
                        "status": res.get("status", "form_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": "Could not read form fields from DOM.",
                        "observedTitle": observed_title,
                        "observations": observations,
                    }
                observations.append({"action": "read_form", "actual": res["actual"]})
        final_msgs = _run_op("messages")
        return {
            "status": "scenario_observed",
            "observations": observations,
            "observedTitle": observed_title,
            "messages": list(final_msgs.get("messages") or []) if final_msgs.get("ok") else [],
        }
    except Error as error:
        raise WebError("session_exited", f"Browser interaction failed on external web stand: {error}") from error
