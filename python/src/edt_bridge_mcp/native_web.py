"""An isolated Apache publication, form layout and Chromium screenshots."""
from __future__ import annotations

import contextlib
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
from collections import deque
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

from . import highlights as form_highlights, native_scenario
from ._file_copy import fast_copyfile


ENV_HTTPD = "EDT_BRIDGE_TEST_WEB_HTTPD"
TEST_PORT = 1538
DEFAULT_TEST_PORTS = (TEST_PORT, TEST_PORT + 1)
_MAX_TEST_PORTS = 64
COPY_PREFIX = "edt-bridge-web-"
DEFAULT_VIEWPORT = (1280, 900)
INTERFACE_FLAGS = {"taxi": "iTaxi", "v85": "i85"}
_FIELD = re.compile(r"form[0-9]+_(.+?)(?:_[a-z][0-9]+)?$")
#: What one text of the web form holds at most: items, rows and columns of a table, characters of a value.
LAYOUT_LIMITS = {"maxItems": 300, "maxRows": 30, "maxColumns": 30, "maxValueLength": 2048, "maxRawLength": 512_000}
MAX_TEXT = 200
MAX_FORM_TEXT = 48_000
WEB_OBSERVATION_LIMITS = {
    "maxItems": 128, "maxColumns": 30,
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
        const readCaptionText = el => clean(
            el.getAttribute("title")
            || (el.dataset ? el.dataset.title : "")
            || (el.parentElement && el.parentElement.dataset ? el.parentElement.dataset.title : "")
            || el.innerText
        );
        for (let scope = node; scope && scope !== document.body && scope !== document.documentElement; scope = scope.parentElement) {
            const caption = scope.querySelector("[id$=headerTopLine_title], [id$=captionText]");
            if (caption && shown(caption)) {
                const text = readCaptionText(caption);
                if (text) return text;
            }
            if (scope === stopAt) break;
        }
        if (stopAt) {
            const fallback = stopAt.querySelector(
                "[id$=headerTopLine] [data-title], [id$=headerTopLine] [title], .formTitle, .boxTitle, [role=heading]"
            );
            if (fallback && shown(fallback)) {
                const text = readCaptionText(fallback);
                if (text) return text;
            }
        }
        return "";
    };
    const activeTabTitle = () => {
        const sels = [
            "#openbar .select", "#openedCell .select", ".openbar .select",
            "#openbar [aria-selected='true']", "#openedCell [aria-selected='true']",
        ];
        for (const sel of sels) {
            const tab = document.querySelector(sel);
            if (!tab || !shown(tab)) continue;
            const text = clean(
                tab.getAttribute("title")
                || (tab.dataset ? tab.dataset.title : "")
                || tab.innerText
            );
            if (text && !isSystemTitle(text)) return text;
        }
        return "";
    };
    const findTarget = wanted => {
        const forms = [...document.querySelectorAll("[id^=form][id$=_mainGroup]")].filter(shown).map((group, domIndex) => {
            const floating = group.closest("[id^=ps][id$=win]");
            const r = group.getBoundingClientRect();
            const inViewport = r.width > 0 && r.height > 0 && r.right > 0 && r.bottom > 0
                && r.left < innerWidth && r.top < innerHeight;
            return {group, floating, domIndex, inViewport, prefix: group.id.slice(0, -"mainGroup".length),
                    title: windowTitle(group),
                    z: floating ? Number(getComputedStyle(floating).zIndex) || 0 : -1,
                    area: floating ? floating.querySelector("[id$=formContent]") || floating : group};
        });
        if (!forms.length) return null;
        // In 1C 8.5 web client, a docked DataProcessor/Report form tab can omit headerTopLine_title;
        // when there is a single untitled non-floating in-viewport form, inherit the active openbar tab title.
        const untitledDocked = forms.filter(f => !f.floating && f.inViewport && !clean(f.title));
        if (untitledDocked.length === 1) {
            const tabTitle = activeTabTitle();
            if (tabTitle) untitledDocked[0].title = tabTitle;
        }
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
        if (named.length > 1) {
            const visibleNamed = named.filter(f => f.inViewport);
            if (visibleNamed.length === 1) named = visibleNamed;
        }
        const rank = form => [
            form.inViewport ? 1 : 0,
            (clean(form.title) && !isSystemTitle(form.title)) ? 1 : 0,
            isSystemTitle(form.title) ? 0 : 1,
            form.floating ? 1 : 0,
            form.z,
            form.domIndex,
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
    const isShellContainer = node => {
        if (!node || node === document.body || node === document.documentElement) return true;
        if (node.classList.contains("surfaceBlack")) return true;
        return Boolean(node.querySelector(
            "#themesCell, #captionbar, #openedCell, #sidebar, #sidebarCell, #openbar, #openbarCell, #toolbar, #toolbarCell"
        ));
    };
    // In 1C Version 8.5, a docked form's top command bar sits in a sibling [id$=topCommandBarArea]
    // inside the form's workAreaItem / formContent parent, outside formN_mainGroup.
    const formCommandBarAreas = target => {
        const formContent = target.group.closest("[id$=formContent]");
        const workItem = target.group.closest(
            "[id^=workAreaItem_]:not([id$=formContent]), "
            + "[id^=workAreaDialog_]:not([id$=_div]):not([id$=formContent])"
        );
        let scope = null;
        for (const cand of [workItem, formContent && formContent.parentElement, target.floating, target.group.parentElement]) {
            if (cand && !isShellContainer(cand)) {
                scope = cand;
                break;
            }
        }
        if (!scope) return [];
        const bars = [];
        for (const bar of scope.querySelectorAll("[id$=topCommandBarArea], [id$=bottomCommandBarArea]")) {
            if (!target.area.contains(bar) && !bars.includes(bar)) bars.push(bar);
        }
        return bars;
    };
    // The parts of one item: form3_Number is the item, form3_Number_div its frame, form3_Number_i0 its input,
    // form3_Number#title_text its title, form3_Number_CB a button of the input.
    const part = /^(.*?)(#.*|_div|_i[0-9]+|_DLB|_CB|_OB|_CLR|_container|_right|_search|_col_[0-9]+|_cmd_[0-9_]+)$/;
    // Not items of the form layout: the entries of submenus and context menus, the editors of table columns.
    const service = /^(popup_|allActions)|_(all_)?sub(_submenu)?$|_submenu$|_preloader$/;
    const collectElements = target => {
        const items = new Map();
        const pages = new Map();
        const seen = new Set();
        const scan = root => {
            if (!root) return;
            for (const node of root.querySelectorAll("[id]")) {
                if (seen.has(node)) continue;
                seen.add(node);
                if (node.id.startsWith("thpage_" + target.prefix)) {
                    pages.set(node.id.slice(("thpage_" + target.prefix).length), node);
                    continue;
                }
                if (!node.id.startsWith(target.prefix)) continue;
                const id = node.id.slice(target.prefix.length);
                const match = part.exec(id);
                const name = match ? match[1] : id;
                if (!name || name.startsWith("$") || name === "mainGroup" || service.test(name)) continue;
                if (node.parentElement && node.parentElement.closest(".grid, [id$=_submenu], .submenu")) continue;
                if (!items.has(name)) items.set(name, {});
                items.get(name)[match ? match[2] : ""] = node;
            }
        };
        scan(target.area);
        for (const bar of formCommandBarAreas(target)) scan(bar);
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
    const barAreas = formCommandBarAreas(target);
    // The share of a box inside the window and its scrolled containers: an item can lie in the form and still
    // be out of sight, past the window edge or below a scrolled panel.
    const clipsAxis = val => val === "hidden" || val === "scroll" || val === "auto" || val === "clip";
    const isFixedContainingBlock = st => (st.transform && st.transform !== "none")
        || (st.perspective && st.perspective !== "none")
        || (st.filter && st.filter !== "none")
        || /\b(paint|layout|strict|content)\b/.test(st.contain || "");
    const isAbsContainingBlock = st => st.position !== "static" || isFixedContainingBlock(st);
    const visibleShare = node => {
        let [left, top, width, height] = rect(node);
        let right = left + width, bottom = top + height;
        const area = width * height;
        if (!area) return 1;
        const clip = (x, y, w, h) => {
            left = Math.max(left, x); top = Math.max(top, y);
            right = Math.min(right, x + w); bottom = Math.min(bottom, y + h);
        };
        const bar = barAreas.find(b => b.contains(node));
        const root = bar || target.area;
        const nodePos = getComputedStyle(node).position;
        if (nodePos !== "fixed" || isFixedContainingBlock(getComputedStyle(root))) {
            clip(...(bar ? rect(bar) : view));
        }
        clip(0, 0, innerWidth, innerHeight);
        let flow = (nodePos === "fixed" || nodePos === "absolute") ? nodePos : "normal";
        const isPageContent = !node.closest("[role=tab], .tab, .stab");
        for (let scope = node.parentElement; scope && scope !== root; scope = scope.parentElement) {
            const st = getComputedStyle(scope);
            if (flow === "fixed") {
                if (!isFixedContainingBlock(st)) continue;
            } else if (flow === "absolute") {
                if (!isAbsContainingBlock(st)) continue;
            }
            const [sx, sy, sw, sh] = rect(scope);
            const isPagesHeaderWrapper = isPageContent
                && sh > 0 && sh <= 48
                && (scope.classList.contains("frameTabs")
                    || (Boolean(scope.closest(".frameTabs")) && !scope.closest("[id$='_div']")));
            if (clipsAxis(st.overflowX)) {
                left = Math.max(left, sx);
                right = Math.min(right, sx + sw);
            }
            if (clipsAxis(st.overflowY) && !isPagesHeaderWrapper) {
                top = Math.max(top, sy);
                bottom = Math.min(bottom, sy + sh);
            }
            flow = (st.position === "fixed" || st.position === "absolute") ? st.position : "normal";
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


def use_infobase_in_place(stack, source):
    """Prepare a temporary Apache root while serving an already isolated throwaway infobase in place."""
    root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=COPY_PREFIX)))
    base = Path(source).resolve()
    ids = _worker_ids()
    if ids is not None:
        root.chmod(0o711)
        allow_worker_tree(base)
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
    while True:
        if any(not _accepting(port) for port in ports):
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            span = f"{ports[0]}–{ports[-1]}" if len(ports) > 1 else str(ports[0])
            raise WebError("web_publication_failed", f"All web test ports ({span}) are already in use.")
        pause(min(0.25, remaining))


def _wait_test_port(process, ports, deadline, owns_listener=None, pause=time.sleep):
    started = time.monotonic()
    initial_budget = max(0.0, deadline - started)
    while process.poll() is None and time.monotonic() < deadline:
        for port in ports:
            if (owns_listener is None or owns_listener(process, port)) and _accepting(port):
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
        wait_for_browser(page, 0.4, failure)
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
        wait_for_browser(page, 0.4, failure)
        return True
    except failure:
        return False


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
    """Dismiss any late-appearing extension, BPO workplace, or moved-infobase prompts over an open form."""
    return dismiss_known_start_dialogs(page, deadline)


def dismiss_known_start_dialogs(page, deadline):
    """Public best-effort dismissal of known platform/SSL/BPO start prompts on a live web client page."""
    if not hasattr(page, "get_by_title") or not hasattr(page, "locator"):
        return []
    from playwright.sync_api import Error

    return _dismiss_known_start_dialogs(page, deadline, Error)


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


def dismiss_error_dialog(page, deadline=None) -> bool:
    """Click the OK/Close button of a visible error/message modal in the web client DOM."""
    if page is None or not callable(getattr(page, "evaluate", None)):
        return False

    def _pause(sec: float) -> None:
        wait_sec = sec
        if deadline is not None:
            wait_sec = min(wait_sec, max(0.02, deadline - time.monotonic()))
        with contextlib.suppress(Exception):
            wait_for_browser(page, wait_sec)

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
            wait_for_browser(page, wait_sec)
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
        wait_for_browser(page, min(0.05, max(0.01, end - time.monotonic())), failure)
    return not page.evaluate(_QUESTION_DIALOG_OPEN_JS)


def answer_question_dialog(page, expectation, deadline, *, wait_seconds=5.0):
    """Verify a web-client modal question dialog BEFORE clicking, then answer or close it.

    If the dialog does not appear or its text does not match ``expectation`` (exact ``text`` or
    substring ``contains``), this stops without clicking any button or closing the dialog so the
    underlying form stays untouched and the mismatch is reported with the actual text and buttons.
    """
    from playwright.sync_api import Error

    wait_end = min(deadline, time.monotonic() + max(0.1, float(wait_seconds)))
    found = None
    try:
        while True:
            found = find_question_dialog(page)
            if found is not None or time.monotonic() >= wait_end:
                break
            wait_for_browser(page, min(0.05, max(0.01, wait_end - time.monotonic())), Error)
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
        if _is_extension_prompt(titles):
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
                    wait_for_browser(page, 0.5, failure)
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
            wait_for_browser(page, 0.4, failure)
            _click_moved_infobase_confirm(page, deadline, failure)
            return [moved_title or START_ANSWERS[0]]
        except failure:
            return []
    if moved_title is not None:
        fallback = _find_button_by_captions(page, MOVED_INFOBASE_FALLBACK_ANSWERS)
        if fallback is not None:
            try:
                getattr(fallback, "first", fallback).click(timeout=min(3_000, _milliseconds(deadline)))
                wait_for_browser(page, 0.4, failure)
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
                wait_for_browser(page, 0.4, failure)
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
        wait_for_browser(page, 1, failure)
    answered.extend(_dismiss_known_start_dialogs(page, deadline, failure))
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
        owns_listener=owns_listener, pause=lambda seconds: wait_for_browser(page, seconds),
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
        answered = _dismiss_known_start_dialogs(page, deadline, Error)
    return process, page, client_id, answered, test_port


_CDP_SESSIONS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_FROZEN_PAGES: weakref.WeakSet = weakref.WeakSet()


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
    _set_script_execution(page, False)
    with contextlib.suppress(TypeError):
        _FROZEN_PAGES.discard(page)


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
            wait_for_browser(page, min(0.5, max(0.05, deadline - time.monotonic())), failure)
            return url_input
        except failure:
            continue
    return None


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
        wait_for_browser(page, min(0.25, max(0.05, deadline - time.monotonic())), failure)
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
    from playwright.sync_api import Error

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
        wait_for_browser(page, min(0.25, max(0.05, deadline - time.monotonic())), Error)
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
    from playwright.sync_api import Error

    try:
        unfreeze(page)
        _dismiss_known_start_dialogs(page, deadline, Error)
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
            wait_for_browser(page, min(0.2, max(0.05, deadline - time.monotonic())), Error)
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
            wait_for_browser(page, min(0.3, max(0.05, deadline - time.monotonic())), Error)
            _dismiss_known_start_dialogs(page, deadline, Error)
            return
        fragment = quote(navigation_link, safe="/.:?=&")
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


def read_form(page, flt, title, *, sheets=(), table_columns=None, panel_messages=(), panel_truncated=False,
              freeze=True):
    """The form in front, or the one titled `title`, as text; see form_text."""
    from playwright.sync_api import Error

    try:
        if freeze:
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

_WEB_RESOLVE_HELPERS_JS = r"""
    const normText = text => clean(text).toLowerCase();
    const captionOf = node => {
        if (!node) return "";
        const dc = node.querySelector && node.querySelector("[data-content]");
        if (dc && dc.dataset && dc.dataset.content) return dc.dataset.content;
        if (node.dataset && node.dataset.content) return node.dataset.content;
        const inner = (node.innerText || "").trim();
        if (inner) return inner;
        return node.getAttribute("title") || node.getAttribute("aria-label") || "";
    };
    const specLabel = sel => {
        if (typeof sel === "string") return sel;
        if (sel.item && sel.row !== undefined) return `${sel.item}[row=${sel.row}]`;
        if (sel.item && sel.text) return `${sel.item}[text=${sel.text}]`;
        if (sel.item) return sel.item;
        if (sel.row !== undefined) return `row:${sel.row}`;
        if (sel.text) return `text:${sel.text}`;
        return "target";
    };
    const resolveTargetWeb = (sel, target, items, pages, hiddenPageDivs, clipX, clipY, clipW, clipH) => {
        const s = typeof sel === "string" ? {item: sel} : sel;
        const inClip = node => {
            const r = node.getBoundingClientRect();
            return r.width > 0 && r.height > 0
                && r.right > clipX && r.left < clipX + clipW
                && r.bottom > clipY && r.top < clipY + clipH;
        };
        const resolveByName = name => {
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

        // 1. Table row selector (optional table item + row index or row text).
        if (s.row !== undefined && s.row !== null) {
            const grids = [];
            if (s.item) {
                const explicitGrid = document.getElementById("grid_" + target.prefix + s.item);
                if (shown(explicitGrid)) {
                    grids.push(explicitGrid);
                } else {
                    const named = resolveByName(s.item);
                    if (!named.box) return named;
                    grids.push(named.box);
                }
            } else {
                const foundGrids = [];
                for (const [name, parts] of items) {
                    const main = parts[""];
                    if (main && main.classList.contains("grid")) {
                        const g = document.getElementById("grid_" + target.prefix + name) || main;
                        if (shown(g)) foundGrids.push(g);
                    }
                }
                if (!foundGrids.length) {
                    for (const g of target.area.querySelectorAll(".grid, table")) {
                        if (shown(g)) foundGrids.push(g);
                    }
                }
                // Prefer the table that currently has a selected or focused row.
                foundGrids.sort((a, b) => {
                    const sa = a.querySelector(".gridBody .gridLine.select, tbody tr.select, tbody tr.cur") ? 1 : 0;
                    const sb = b.querySelector(".gridBody .gridLine.select, tbody tr.select, tbody tr.cur") ? 1 : 0;
                    return sb - sa;
                });
                grids.push(...foundGrids);
            }
            const getRows = grid => {
                let rows = [...grid.querySelectorAll(".gridBody .gridLine")].filter(shown);
                if (!rows.length) rows = [...grid.querySelectorAll("tbody tr, [role='row']")].filter(shown);
                return rows;
            };
            if (typeof s.row === "number") {
                for (const grid of grids) {
                    const rows = getRows(grid);
                    if (s.row >= 0 && s.row < rows.length) {
                        return {box: rows[s.row], onOtherPage: false};
                    }
                }
                return {box: null, onOtherPage: false};
            }
            const needle = normText(s.row);
            for (const exact of [true, false]) {
                for (const grid of grids) {
                    const rows = getRows(grid);
                    for (const rowEl of rows) {
                        const cells = [...rowEl.querySelectorAll(".gridBox, td, th, [role='gridcell']")].filter(shown);
                        const rowNorm = normText(rowEl.innerText);
                        if (exact) {
                            if (rowNorm === needle || cells.some(c => normText(c.innerText) === needle)) {
                                return {box: rowEl, onOtherPage: false};
                            }
                        } else if (rowNorm.includes(needle)) {
                            return {box: rowEl, onOtherPage: false};
                        }
                    }
                }
            }
            return {box: null, onOtherPage: false};
        }

        // 2. Visible text selector (tabs, buttons, section switches, radio/tumbler items).
        if (s.text) {
            const needle = normText(s.text);
            let scopes = [target.area, ...formCommandBarAreas(target)];
            if (s.item) {
                const scoped = resolveByName(s.item);
                if (!scoped.box) return scoped;
                scopes = [scoped.box];
            }
            const searchLists = [];
            // Tier 1: page tabs inside scope.
            const tabNodes = [];
            for (const header of pages.values()) {
                if (shown(header) && scopes.some(sc => sc.contains(header)) && inClip(header)) tabNodes.push(header);
            }
            for (const sc of scopes) {
                for (const tab of sc.querySelectorAll("[role='tab'], .tab, .stab")) {
                    if (shown(tab) && inClip(tab) && !tabNodes.includes(tab)) tabNodes.push(tab);
                }
            }
            searchLists.push(tabNodes);
            // Tier 2: interactive controls inside scope.
            const controlNodes = [];
            for (const sc of scopes) {
                for (const el of sc.querySelectorAll(
                    "a.press, .press, button, [role='button'], .tumblerItem, .radioItem, "
                    + ".checkbox, .switch, .staticTextHyper, [role='menuitem'], [role='option']"
                )) {
                    if (shown(el) && inClip(el) && !controlNodes.includes(el)) controlNodes.push(el);
                }
            }
            searchLists.push(controlNodes);
            // Tier 3: client shell section switches and open-bar tabs (when not scoped to a single item).
            if (!s.item) {
                const shellRoots = [
                    ...document.querySelectorAll("#themesCell, #sidebar, #sidebarCell, #openbar, #openbarCell, #openedCell, #toolbar"),
                ].filter(shown);
                const shellNodes = [];
                for (const root of shellRoots) {
                    for (const el of root.querySelectorAll(
                        "a, button, [role='tab'], [role='button'], [role='menuitem'], "
                        + ".themeItem, .funcItem, .navItem, .press, li, div, span"
                    )) {
                        if (!shown(el) || !inClip(el)) continue;
                        // Skip large container wrappers; prefer leaf or near-leaf clickable items.
                        const r = el.getBoundingClientRect();
                        if (r.height > 80 || r.width > 420) continue;
                        if (el.children.length > 0 && [...el.children].some(ch => shown(ch) && normText(captionOf(ch)) === normText(captionOf(el)))) {
                            continue;
                        }
                        shellNodes.push(el);
                    }
                }
                searchLists.push(shellNodes);
            }
            for (const exact of [true, false]) {
                for (const list of searchLists) {
                    for (const el of list) {
                        const txt = normText(captionOf(el));
                        if (!txt) continue;
                        if (exact ? (txt === needle) : txt.includes(needle)) {
                            return {box: el, onOtherPage: false};
                        }
                    }
                }
            }
            return {box: null, onOtherPage: false};
        }

        return resolveByName(s.item);
    };

    const collectWebObstacles = (target, items, pages, clipX, clipY, clipW, clipH) => {
        const obs = [];
        const pushNode = node => {
            if (!shown(node)) return;
            const r = node.getBoundingClientRect();
            const l = Math.max(clipX, r.left), t = Math.max(clipY, r.top);
            const rr = Math.min(clipX + clipW, r.right), bb = Math.min(clipY + clipH, r.bottom);
            const w = Math.round(rr - l), h = Math.round(bb - t);
            if (w > 2 && h > 2) obs.push({x: Math.round(l - clipX), y: Math.round(t - clipY), width: w, height: h});
        };
        for (const header of pages.values()) pushNode(header);
        for (const parts of items.values()) {
            const main = parts[""] || parts["#text"] || parts["#image"];
            const input = parts["_i0"];
            const box = [main, parts["_div"], parts["#text_div"], parts["#image_div"], input].find(shown);
            if (box) pushNode(box);
            if (parts["#title_text"]) pushNode(parts["#title_text"]);
        }
        for (const el of target.area.querySelectorAll(".gridHead, .gridBody .gridLine, [id$=headerTopLine_title]")) {
            pushNode(el);
        }
        return obs;
    };

    const measureWebSpecs = (specs, target, items, pages, hiddenPageDivs, clipX, clipY, clipW, clipH) => {
        const entries = [], missing = [], otherPage = [];
        const toBounds = (rect, pad) => {
            const left = Math.max(clipX, rect.left - pad);
            const top = Math.max(clipY, rect.top - pad);
            const right = Math.min(clipX + clipW, rect.right + pad);
            const bottom = Math.min(clipY + clipH, rect.bottom + pad);
            if (right <= left || bottom <= top) return null;
            return {
                x: Math.round(left - clipX),
                y: Math.round(top - clipY),
                width: Math.max(1, Math.round(right - left)),
                height: Math.max(1, Math.round(bottom - top)),
            };
        };
        const cropGeometry = rect => {
            const clipped = [];
            if (rect.left < clipX - 1) clipped.push("left");
            if (rect.top < clipY - 1) clipped.push("top");
            if (rect.right > clipX + clipW + 1) clipped.push("right");
            if (rect.bottom > clipY + clipH + 1) clipped.push("bottom");
            return {inCrop: clipped.length === 0, clipped};
        };
        for (const spec of specs) {
            const pad = spec.padding ?? 4;
            if (Array.isArray(spec.items)) {
                let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
                const foundLabels = [], missingLabels = [], memberFrames = [];
                for (const member of spec.items) {
                    const label = specLabel(member);
                    const res = resolveTargetWeb(member, target, items, pages, hiddenPageDivs, clipX, clipY, clipW, clipH);
                    if (!res.box) {
                        missingLabels.push(label);
                        missing.push(label);
                        if (res.onOtherPage) otherPage.push(label);
                        continue;
                    }
                    const r = res.box.getBoundingClientRect();
                    foundLabels.push(label);
                    left = Math.min(left, r.left);
                    top = Math.min(top, r.top);
                    right = Math.max(right, r.right);
                    bottom = Math.max(bottom, r.bottom);
                    if (spec.separateFrames) {
                        const mb = toBounds(r, pad);
                        if (mb) memberFrames.push(mb);
                    }
                }
                if (!foundLabels.length) continue;
                const rawRect = {left, top, right, bottom};
                const bounds = toBounds(rawRect, pad);
                if (!bounds) {
                    for (const lbl of foundLabels) missing.push(lbl);
                    continue;
                }
                const geom = cropGeometry(rawRect);
                const report = {items: foundLabels, bounds, inCrop: geom.inCrop};
                if (spec.separateFrames && memberFrames.length) report.frames = memberFrames;
                if (geom.clipped.length) report.clipped = geom.clipped;
                if (missingLabels.length) report.missingItems = missingLabels;
                entries.push({bounds, spec, report});
                continue;
            }
            const label = specLabel(spec);
            const resolved = resolveTargetWeb(spec, target, items, pages, hiddenPageDivs, clipX, clipY, clipW, clipH);
            if (!resolved.box) {
                missing.push(label);
                if (resolved.onOtherPage) otherPage.push(label);
                continue;
            }
            const rawRect = resolved.box.getBoundingClientRect();
            const bounds = toBounds(rawRect, pad);
            if (!bounds) {
                missing.push(label);
                continue;
            }
            const geom = cropGeometry(rawRect);
            const report = {bounds, inCrop: geom.inCrop};
            if (geom.clipped.length) report.clipped = geom.clipped;
            if (spec.item && spec.row === undefined && !spec.text) {
                report.item = spec.item;
            } else {
                report.item = label;
                if (spec.text) report.text = spec.text;
                if (spec.row !== undefined) report.row = spec.row;
            }
            entries.push({bounds, spec, report});
        }
        return {entries, missing, otherPage};
    };
"""

_RENDER_PLANNED_WEB = r"""
({items, clip = null}) => {
""" + form_highlights.OVERLAY_HELPER_JS + r"""
    const old = document.getElementById("edt-bridge-highlights-overlay");
    if (old) old.remove();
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
    renderPlannedItems(container, items);
    return true;
}
"""

_MEASURE_HIGHLIGHTS_WEB = r"""
({specs, title: wanted, clip = null, cropItems = null}) => {
""" + _TARGET_HELPERS_JS + _WEB_RESOLVE_HELPERS_JS + r"""
    const found = findTarget(wanted);
    const clipX = clip ? clip.x : 0;
    const clipY = clip ? clip.y : 0;
    const clipW = clip ? clip.width : innerWidth;
    const clipH = clip ? clip.height : innerHeight;
    if (!found) {
        const missing = [];
        for (const s of specs) {
            if (Array.isArray(s.items)) missing.push(...s.items.map(specLabel));
            else missing.push(specLabel(s));
        }
        return {
            matched: [], missing, otherPage: [], obstacles: [],
            cropTargets: [], missingCropItems: Array.isArray(cropItems) ? cropItems.map(specLabel) : [],
            canvasWidth: clipW, canvasHeight: clipH,
        };
    }
    const {target} = found;
    const {items, pages} = collectElements(target);
    const hiddenPageDivs = [];
    for (const pageName of pages.keys()) {
        const content = document.getElementById(target.prefix + pageName + "_div");
        if (content && !shown(content)) hiddenPageDivs.push(content);
    }
    const {entries, missing, otherPage} = measureWebSpecs(
        specs, target, items, pages, hiddenPageDivs, clipX, clipY, clipW, clipH
    );
    const obstacles = collectWebObstacles(target, items, pages, clipX, clipY, clipW, clipH);
    const matched = entries.map(e => Object.assign({}, e.report, {spec: e.spec}));
    const cropTargets = [], missingCropItems = [];
    if (Array.isArray(cropItems)) {
        for (const member of cropItems) {
            const label = specLabel(member);
            const res = resolveTargetWeb(member, target, items, pages, hiddenPageDivs, clipX, clipY, clipW, clipH);
            if (!res.box) {
                missingCropItems.push(label);
                continue;
            }
            const r = res.box.getBoundingClientRect();
            const left = Math.max(clipX, r.left);
            const top = Math.max(clipY, r.top);
            const right = Math.min(clipX + clipW, r.right);
            const bottom = Math.min(clipY + clipH, r.bottom);
            if (right > left && bottom > top) {
                cropTargets.push({
                    x: Math.round(left - clipX),
                    y: Math.round(top - clipY),
                    width: Math.max(1, Math.round(right - left)),
                    height: Math.max(1, Math.round(bottom - top)),
                });
            } else {
                missingCropItems.push(label);
            }
        }
    }
    return {matched, missing, otherPage, obstacles, cropTargets, missingCropItems, canvasWidth: clipW, canvasHeight: clipH};
}
"""


_RESET_FORM_HSCROLL_JS = r"""
({title: wanted, restore = null}) => {
    if (Array.isArray(restore)) {
        for (const entry of restore) {
            const node = document.querySelector(`[data-edt-bridge-hscroll='${entry.token}']`);
            if (node) {
                node.scrollLeft = entry.scrollLeft;
                node.removeAttribute("data-edt-bridge-hscroll");
            }
        }
        return [];
    }
""" + _TARGET_HELPERS_JS + r"""
    const found = findTarget(wanted);
    if (!found) return [];
    const {target} = found;
    const saved = [];
    let token = 0;
    const resetNode = node => {
        if (!node || !shown(node)) return;
        if (node.scrollLeft > 0) {
            token += 1;
            const t = String(token);
            node.setAttribute("data-edt-bridge-hscroll", t);
            saved.push({token: t, scrollLeft: node.scrollLeft});
            node.scrollLeft = 0;
        }
    };
    for (let cur = target.group; cur && cur !== document.body && cur !== document.documentElement; cur = cur.parentElement) {
        resetNode(cur);
        if (cur.id === "mainWorkArea") break;
    }
    for (const child of target.group.querySelectorAll("*")) {
        if (child.scrollLeft > 0 && !child.closest("[class*=grid], [id$=_grid]")) {
            resetNode(child);
        }
    }
    return saved;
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


def capture(page, output, flt, deadline, *, highlights=None, title="", crop_to_form=False,
            crop_to_items=None, auto_number=False, callout_style="compact",
            callout_arrow="auto", callout_palette="single", collapse_empty=None, freeze=True):
    """Save the Chromium capture: with the field masks applied when the personal data filter is on.

    When ``crop_to_form`` is true, clips the capture to the active form container in the DOM while
    preserving ``EDT_BRIDGE_PII`` masking and recalculating ``highlights`` frames and reported
    bounds relative to the cropped frame. When ``crop_to_items`` is enabled, crops to the matched
    items (or highlights and callouts) with surrounding context padding. When ``collapse_empty``
    is enabled, collapses tall homogeneous empty vertical bands with a double wavy break line and
    recalculates highlight and obstacle coordinates before drawing frames, arrows and callouts.
    """
    from playwright.sync_api import Error

    highlight_raw = None
    collapsed_bands = None
    clip = None
    items_crop_box = None
    warnings = []
    try:
        if freeze:
            _freeze(page)
        options = {"animations": "disabled", "caret": "hide", "timeout": _milliseconds(deadline)}
        if crop_to_form:
            # Reset horizontal scroll shifted by earlier input/focus steps so left-edge fields are
            # not clipped, reverting if any requested highlight would move outside the cropped frame.
            saved_hscroll = page.evaluate(_RESET_FORM_HSCROLL_JS, {"title": title or ""})
            clip = _normalize_clip(page.evaluate(_FORM_CROP_BOX, {"title": title or ""}))
            if saved_hscroll and highlights is not None and clip is not None:
                probe = page.evaluate(
                    _MEASURE_HIGHLIGHTS_WEB,
                    {"specs": highlights, "title": title or "", "clip": clip},
                )
                if isinstance(probe, dict) and probe.get("missing"):
                    page.evaluate(_RESET_FORM_HSCROLL_JS, {"title": title or "", "restore": saved_hscroll})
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

        def _collect_web_crop_targets(boxes_list, explicit_targets):
            if crop_to_items is None:
                return []
            if crop_to_items["items"] is not None:
                return list(explicit_targets)
            out_rects = []
            for entry in boxes_list:
                if entry.get("frames"):
                    out_rects.extend(entry["frames"])
                elif isinstance(entry.get("bounds"), dict):
                    out_rects.append(entry["bounds"])
            return out_rects

        if collapse_empty is not None:
            measured = None
            if highlights is not None or crop_to_items is not None:
                payload = {
                    "specs": highlights or [],
                    "title": title or "",
                    "cropItems": crop_to_items["items"] if crop_to_items else None,
                }
                if clip is not None:
                    payload["clip"] = clip
                measured = page.evaluate(_MEASURE_HIGHLIGHTS_WEB, payload)
            raw_png = page.screenshot(**options)
            explicit_targets = (measured.get("cropTargets") or []) if isinstance(measured, dict) else []
            boxes_with_targets = list(measured.get("matched") or []) if isinstance(measured, dict) else []
            extra_count = len(explicit_targets)
            for tr in explicit_targets:
                boxes_with_targets.append({"bounds": tr, "_cropTarget": True})
            collapsed = form_highlights.collapse_empty_png(
                raw_png,
                collapse_empty,
                scale_factor=1.0,
                boxes=boxes_with_targets,
                obstacles=(measured.get("obstacles") if isinstance(measured, dict) else []),
            )
            collapsed_bands = collapsed["collapsedBands"]
            png = collapsed["pngBytes"]
            remapped_all = collapsed["boxes"]
            remapped_hi = remapped_all[:len(remapped_all) - extra_count] if extra_count else remapped_all
            remapped_targets = [b["bounds"] for b in remapped_all[len(remapped_all) - extra_count:]] if extra_count else []
            crop_targets = _collect_web_crop_targets(remapped_hi, remapped_targets)
            focus_box = (
                form_highlights.compute_crop_box(
                    collapsed["cssWidth"], collapsed["cssHeight"], crop_targets,
                    padding=crop_to_items["padding"],
                )
                if crop_targets and crop_to_items is not None
                else None
            )
            planned = []
            if highlights is not None and isinstance(measured, dict):
                planned = form_highlights.layout_callouts(
                    collapsed["cssWidth"],
                    collapsed["cssHeight"],
                    remapped_hi,
                    obstacles=collapsed["obstacles"],
                    break_strips=collapsed["breakStrips"],
                    auto_number=auto_number,
                    callout_style=callout_style,
                    callout_arrow=callout_arrow,
                    callout_palette=callout_palette,
                    focus_bounds=focus_box,
                )
            out_css_w, out_css_h = collapsed["cssWidth"], collapsed["cssHeight"]
            if crop_to_items is not None:
                items_crop_box = form_highlights.compute_crop_box(
                    out_css_w, out_css_h, crop_targets, planned,
                    padding=crop_to_items["padding"],
                )
                if items_crop_box is not None:
                    png, _, _ = form_highlights.crop_png_rgb(png, items_crop_box, scale_factor=1.0)
                    out_css_w, out_css_h = items_crop_box["width"], items_crop_box["height"]
                    planned = form_highlights.shift_planned_items(planned, items_crop_box["x"], items_crop_box["y"])
                if isinstance(measured, dict) and measured.get("missingCropItems"):
                    warnings.append(
                        "cropToItems elements not found on the drawn page: "
                        + ", ".join(measured["missingCropItems"])
                    )
            if planned:
                def _new_overlay_page(w, h):
                    browser_obj = getattr(page.context, "browser", None)
                    if browser_obj is not None:
                        return browser_obj.new_page(viewport={"width": max(1, w), "height": max(1, h)})
                    overlay_page = page.context.new_page()
                    overlay_page.set_viewport_size({"width": max(1, w), "height": max(1, h)})
                    return overlay_page

                png = form_highlights.composite_overlay_png(
                    _new_overlay_page,
                    png,
                    out_css_w,
                    out_css_h,
                    planned,
                )
            if highlights is not None and isinstance(measured, dict):
                highlight_raw = {
                    "matched": form_highlights.build_matched_report(planned),
                    "missing": measured.get("missing") or [],
                    "otherPage": measured.get("otherPage") or [],
                }
        else:
            planned = []
            measured = None
            if highlights is not None or crop_to_items is not None:
                payload = {
                    "specs": highlights or [],
                    "title": title or "",
                    "cropItems": crop_to_items["items"] if crop_to_items else None,
                }
                if clip is not None:
                    payload["clip"] = clip
                measured = page.evaluate(_MEASURE_HIGHLIGHTS_WEB, payload)
                if isinstance(measured, dict):
                    canvas_w = measured.get("canvasWidth") or (clip["width"] if clip else 1280)
                    canvas_h = measured.get("canvasHeight") or (clip["height"] if clip else 900)
                    crop_targets = _collect_web_crop_targets(
                        measured.get("matched") or [],
                        measured.get("cropTargets") or [],
                    )
                    focus_box = (
                        form_highlights.compute_crop_box(
                            canvas_w, canvas_h, crop_targets,
                            padding=crop_to_items["padding"],
                        )
                        if crop_targets and crop_to_items is not None
                        else None
                    )
                    if highlights is not None:
                        planned = form_highlights.layout_callouts(
                            canvas_w,
                            canvas_h,
                            measured.get("matched") or [],
                            obstacles=measured.get("obstacles") or [],
                            auto_number=auto_number,
                            callout_style=callout_style,
                            callout_arrow=callout_arrow,
                            callout_palette=callout_palette,
                            focus_bounds=focus_box,
                        )
                        if planned:
                            page.evaluate(_RENDER_PLANNED_WEB, {"items": planned, "clip": clip})
                    if crop_to_items is not None:
                        items_crop_box = form_highlights.compute_crop_box(
                            canvas_w, canvas_h, crop_targets, planned,
                            padding=crop_to_items["padding"],
                        )
                        if measured.get("missingCropItems"):
                            warnings.append(
                                "cropToItems elements not found on the drawn page: "
                                + ", ".join(measured["missingCropItems"])
                            )
                    if highlights is not None:
                        reported = (
                            form_highlights.shift_planned_items(planned, items_crop_box["x"], items_crop_box["y"])
                            if items_crop_box is not None
                            else planned
                        )
                        highlight_raw = {
                            "matched": form_highlights.build_matched_report(reported),
                            "missing": measured.get("missing") or [],
                            "otherPage": measured.get("otherPage") or [],
                        }
            try:
                png = page.screenshot(**options)
            finally:
                if planned:
                    try:
                        page.evaluate(_REMOVE_HIGHLIGHTS)
                    except Error:
                        pass
            if items_crop_box is not None:
                png, _, _ = form_highlights.crop_png_rgb(png, items_crop_box, scale_factor=1.0)
    except Error as error:
        raise WebError("screenshot_failed", "Chromium could not capture the masked DOM.") from error
    destination = output / "screenshot.png"
    destination.write_bytes(png)
    result = {"screenshot": str(destination), "screenshotMasked": flt.active}
    if crop_to_form or crop_to_items is not None:
        effective_crop = items_crop_box if items_crop_box is not None else clip
        result["screenshotCropped"] = effective_crop is not None
        if effective_crop is not None:
            result["screenshotCrop"] = effective_crop
    if collapsed_bands is not None:
        result["collapsedBands"] = collapsed_bands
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
    const clampText = (v, state) => {
        const s = String(v ?? "");
        if (s.length > 4096) {
            if (state) state.truncated = true;
            return s.slice(0, 4096);
        }
        return s;
    };
    const readTableData = (name, parts) => {
        const main = parts[""] || parts["#text"];
        const grid = document.getElementById("grid_" + target.prefix + name) || main;
        if (!grid) return null;
        const tState = {truncated: false};
        const indexed = cells => new Map([...cells].filter(shown).map(
            (c, pos) => [Number(c.getAttribute("colindex") ?? pos), clampText(clean(c.innerText), tState)]));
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
                    truncated: tState.truncated || bodyRows.length > maxRows || indexes.size > maxColumns};
        }
        const trs = [...grid.querySelectorAll("tr")].filter(shown);
        if (trs.length) {
            const rows = trs.slice(0, maxRows).map(tr =>
                [...tr.querySelectorAll("th, td")].slice(0, maxColumns).map(td => clampText(clean(td.innerText), tState)));
            const colCount = rows.reduce((m, r) => Math.max(m, r.length), 0);
            const padded = rows.map(r => r.concat(Array(Math.max(0, colCount - r.length)).fill("")));
            return {columns: null, rows: padded, totalRows: trs.length, totalColumns: colCount,
                    truncated: tState.truncated || trs.length > maxRows};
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
        return {ok: true, value: clampText(readFieldValue(parts)), title: target.title};
    }
    if (op === "read_cell") {
        const parts = items.get(field);
        const main = parts && (parts[""] || parts["#text"]);
        if (!main) return {ok: false, status: "field_not_found", observedFields: observedFields()};
        const m = /^R(\d+)C(\d+)$/.exec(cell || "");
        if (!m) return {ok: false, status: "invalid_input"};
        return {ok: true, value: clampText(readSheetCell(main, Number(m[1]) - 1, Number(m[2]) - 1)), title: target.title};
    }
    if (op === "read_table") {
        const parts = items.get(field);
        if (!parts) return {ok: false, status: "field_not_found", observedFields: observedFields()};
        const data = readTableData(field, parts);
        return {ok: true, ...data, title: target.title};
    }
    if (op === "read_form") {
        const fields = [], tables = [], spreadsheets = [];
        const formState = {truncated: false};
        for (const [name, parts] of items) {
            if (fields.length + tables.length + spreadsheets.length >= maxItems) {
                formState.truncated = true;
                break;
            }
            const main = parts[""] || parts["#text"] || parts["#image"];
            const caption = parts["#title_text"];
            const titleText = clampText(caption && shown(caption) ? clean(caption.innerText) : name, formState);
            const input = parts["_i0"] || (main && main.querySelector("input, textarea, select"));
            const box = [main, parts["_div"], input].find(shown);
            if (!box) continue;
            if (main && main.classList.contains("grid")) {
                const td = readTableData(name, parts);
                tables.push({name: clampText(name, formState), title: titleText, columns: td.columns || [], rows: td.rows, truncated: td.truncated});
            } else if (input || (main && (main.classList.contains("field") || main.classList.contains("checkbox")
                       || main.classList.contains("switch") || main.classList.contains("staticText")
                       || main.classList.contains("frameTumbler") || main.classList.contains("frameRadio")))) {
                fields.push({name: clampText(name, formState), title: titleText, presentation: clampText(readFieldValue(parts), formState)});
            }
        }
        return {ok: true, actual: {fields, tables, spreadsheets, truncated: formState.truncated}, title: target.title};
    }
    if (op === "top_dialog") {
        const candidates = [];
        for (const f of forms) {
            if (f.z > target.z) {
                const isErr = Boolean(f.group.closest(".errorWindow") || f.group.querySelector("[id$=_ErrorInfo]"));
                const msgNode = f.group.querySelector("[id$=_ErrorInfo], [id$=_Message], .messageBoxText, .dialogMessage");
                const txt = msgNode && shown(msgNode) ? clean(msgNode.innerText) : clean(f.group.innerText);
                candidates.push({z: f.z, kind: isErr ? "error" : "dialog", title: f.title, text: txt});
            }
        }
        const HEADER_SEL = "[id$=headerTopLine], .dialogHeader, .boxHeader, .winHeader, .modalHeader";
        const TITLE_SEL = "[id$=headerTopLine_title], [id$=captionText], .dialogTitle, .boxTitle, [role=heading]";
        const modalNodes = [
            ...document.querySelectorAll(".errorWindow, [id$=_ErrorInfo], .messageBox, .msgBox, [role=dialog], [role=alertdialog]"),
        ].filter(shown);
        const seenRoots = new Set();
        for (const node of modalNodes) {
            const root = node.closest(".errorWindow, .messageBox, .msgBox, [id^=ps][id$=win], .modal, [role=dialog], [role=alertdialog]") || node;
            if (!root || seenRoots.has(root) || !shown(root)) continue;
            if (root === target.group || root === target.floating) continue;
            if (target.floating && root.contains(target.floating)) continue;
            if (root.contains(target.group)) continue;
            seenRoots.add(root);
            let z = 0;
            let cur = root;
            while (cur && cur !== document.body) {
                const parsed = Number.parseInt(getComputedStyle(cur).zIndex || "", 10);
                if (Number.isFinite(parsed) && parsed > z) z = parsed;
                cur = cur.parentElement;
            }
            if (z < target.z) continue;
            const titleNode = root.querySelector(TITLE_SEL);
            const title = titleNode && shown(titleNode) ? clean(titleNode.getAttribute("title") || titleNode.innerText) : "";
            const isErr = Boolean(root.classList.contains("errorWindow") || root.querySelector("[id$=_ErrorInfo]"));
            const textNodes = [...root.querySelectorAll("[id$=_ErrorInfo], [id$=_Message], .messageBoxText, .dialogMessage")]
                .filter(el => shown(el) && !el.closest(HEADER_SEL));
            let text = textNodes.map(el => clean(el.innerText)).filter(Boolean).join(" ").trim();
            if (!text) {
                const staticNodes = [...root.querySelectorAll(".staticText, p")]
                    .filter(el => shown(el) && !el.closest(HEADER_SEL));
                text = staticNodes.map(el => clean(el.innerText)).filter(Boolean).join(" ").trim();
            }
            if (!text) text = clean(root.innerText);
            if (text || title) {
                candidates.push({z, kind: isErr ? "error" : "warning", title, text});
            }
        }
        if (!candidates.length) return {ok: true, dialog: null, title: target.title};
        candidates.sort((a, b) => b.z - a.z);
        const top = candidates[0];
        return {ok: true, dialog: {kind: top.kind, title: top.title, text: top.text}, title: target.title};
    }
    return {ok: false, status: "driver_failed"};
}
"""


_NOTIFICATION_OBSERVER_JS = r"""
(() => {
    if (window.__edtBridgeNotificationState) {
        return window.__edtBridgeNotificationState.attach();
    }
    const MAX_NOTIFICATIONS = 200;
    const MAX_LEN = 2048;
    const clean = value => String(value || "").replace(/\s+/g, " ").trim().slice(0, MAX_LEN);
    const EXCLUDED_SEL = [
        "[id$=messageCell]",
        ".messagesSurface", "#messagesSurface", "[id$=messagesSurface]",
        "[id^=form][id$=_mainGroup]", "[id$=formContent]",
        "#modalSurface", ".surfaceBlack", "[id^=ps][id$=win]",
        ".messageBox", ".msgBox", "[role=dialog]", "[role=alertdialog]",
        "#notificationsPanel", "#historyPanel", "#favoritesPanel", "#openedPanel",
        "#sidebar", "#openbar", "#captionbar",
    ].join(", ");
    const CARD_SEL = [
        "#notificationArea .notification",
        ".notification",
        "#notification",
        ".userNotification",
        ".notificationWindow",
        "[id^=\"notification_\"]",
        ".toast",
        "[data-notification]",
        "[data-role=notification]",
        "[role=alert]:not([role=alertdialog])",
        "[role=status]",
        ".cloud:not(.balloonJump)",
        ".balloon",
    ].join(", ");
    const TITLE_SEL = ".notificationTitle, .notificationCaption, .toastTitle, .balloonTitle, .cloudTitle, [data-role=notification-title]";
    const BODY_SEL = [
        ".notificationBody", ".notificationText", ".notificationLink", ".toastBody", ".toastText",
        ".balloonMessage", ".balloonText", ".cloudText", "[data-role=notification-text]",
    ].join(", ");
    const SKIP_SEL = [
        ".notificationClose", ".balloonClose", ".toastClose", ".closeBtn", ".close",
        "button", "[role=button]", "svg", "script", "style",
    ].join(", ");

    let items = [];
    let byElement = new WeakMap();

    const isToastCard = el => {
        if (!el || el.nodeType !== 1 || el.id === "notificationArea") return false;
        if (el.closest(EXCLUDED_SEL)) return false;
        if (el.classList.contains("balloon")) {
            if (el.classList.contains("panelsBackRed") || el.querySelector(".balloonJump, .balloonCorner")) {
                return false;
            }
            if (el.style && el.style.display === "none") return false;
            try {
                if (getComputedStyle(el).display === "none") return false;
            } catch (e) {
                return false;
            }
        }
        const outer = el.parentElement ? el.parentElement.closest(CARD_SEL) : null;
        if (outer && outer.id !== "notificationArea" && !outer.closest(EXCLUDED_SEL)) {
            return false;
        }
        return true;
    };

    const extract = el => {
        const titleNode = el.querySelector(TITLE_SEL);
        const bodyNode = el.querySelector(BODY_SEL);
        if (titleNode || bodyNode) {
            const title = clean(titleNode ? titleNode.textContent : "");
            const text = clean(bodyNode ? bodyNode.textContent : "");
            return (title || text) ? {title, text} : null;
        }
        const parts = [];
        const walker = document.createTreeWalker(el, 4);
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            const parent = node.parentElement;
            if (parent && parent.closest(SKIP_SEL)) continue;
            const piece = clean(node.data);
            if (piece) parts.push(piece);
        }
        const text = clean(parts.join(" "));
        return text ? {title: "", text} : null;
    };

    const recordCard = el => {
        if (!isToastCard(el)) return;
        const entry = extract(el);
        if (!entry) return;
        if (byElement.has(el)) {
            const idx = byElement.get(el);
            if (idx >= 0 && idx < items.length) {
                const prev = items[idx];
                items[idx] = {
                    title: entry.title || prev.title,
                    text: entry.text || prev.text,
                };
            }
            return;
        }
        if (items.length >= MAX_NOTIFICATIONS) return;
        byElement.set(el, items.length);
        items.push(entry);
    };

    const scan = root => {
        if (!root) return;
        if (root.nodeType === 1) {
            if (root.matches && root.matches(CARD_SEL)) {
                recordCard(root);
            } else {
                const enclosing = root.closest ? root.closest(CARD_SEL) : null;
                if (enclosing) recordCard(enclosing);
            }
        }
        if (root.querySelectorAll) {
            for (const el of root.querySelectorAll(CARD_SEL)) {
                recordCard(el);
            }
        }
    };

    const dedup = list => {
        const out = [];
        const seen = new Set();
        for (const item of list) {
            if (!item || (!item.title && !item.text)) continue;
            const key = item.title + "\u0000" + item.text;
            if (seen.has(key)) continue;
            seen.add(key);
            out.push({title: item.title, text: item.text});
        }
        return out;
    };

    const observer = new MutationObserver(mutations => {
        for (const m of mutations) {
            if (m.type === "childList") {
                for (const added of m.addedNodes) {
                    if (added.nodeType === 1) {
                        scan(added);
                    } else if (added.nodeType === 3 && added.parentElement) {
                        const card = added.parentElement.closest(CARD_SEL);
                        if (card) recordCard(card);
                    }
                }
            } else if (m.type === "characterData") {
                const parent = m.target && m.target.parentElement;
                const card = parent ? parent.closest(CARD_SEL) : null;
                if (card) recordCard(card);
            } else if (m.type === "attributes" && m.target && m.target.nodeType === 1) {
                scan(m.target);
            }
        }
    });

    let observedRoot = null;
    const attach = () => {
        const target = document.documentElement || document.body;
        if (!target) return false;
        if (observedRoot !== target) {
            observer.disconnect();
            observer.observe(target, {
                childList: true,
                subtree: true,
                characterData: true,
                attributes: true,
                attributeFilter: ["style", "class", "hidden"],
            });
            observedRoot = target;
        }
        scan(target);
        return true;
    };
    if (!attach()) {
        document.addEventListener("DOMContentLoaded", attach, {once: true});
    }

    window.__edtBridgeNotificationState = {
        attach,
        scan,
        drain(clear) {
            attach();
            const result = dedup(items);
            if (clear) {
                items = [];
                byElement = new WeakMap();
            }
            return result;
        },
    };
    return true;
})()
"""

_DRAIN_NOTIFICATIONS_JS = r"""
({clear = false} = {}) => {
    const state = window.__edtBridgeNotificationState;
    if (!state) return [];
    return state.drain(Boolean(clear));
}
"""


def deduplicate_notifications(items, flt=None) -> list[dict]:
    """Return deduplicated non-empty `{"title": str, "text": str}` notification records in display order."""
    if not isinstance(items, (list, tuple)):
        return []
    limit = WEB_OBSERVATION_LIMITS["maxMessageLength"]
    active = flt is not None and getattr(flt, "active", False)
    result: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for raw in items:
        if isinstance(raw, str):
            title, text = "", " ".join(raw.split())[:limit]
        elif isinstance(raw, dict):
            title = " ".join(str(raw.get("title") or "").split())[:limit]
            text = " ".join(str(raw.get("text") or "").split())[:limit]
        else:
            continue
        if active:
            if title:
                title = flt.text(title)[:limit]
            if text:
                text = flt.text(text)[:limit]
        if not title and not text:
            continue
        key = (title, text)
        if key in seen:
            continue
        seen.add(key)
        result.append({"title": title, "text": text})
    return result


def ensure_notification_observer(page) -> bool:
    """Ensure the non-modal toast MutationObserver is active in the current page document."""
    evaluate = getattr(page, "evaluate", None)
    if not callable(evaluate):
        return False
    if not (callable(getattr(page, "add_init_script", None)) or hasattr(page, "set_content")):
        return False
    try:
        return bool(evaluate(_NOTIFICATION_OBSERVER_JS))
    except Exception:  # noqa: BLE001
        return False


def install_notification_observer(page) -> None:
    """Register the toast MutationObserver for future navigations and on the current document."""
    add_init = getattr(page, "add_init_script", None)
    if callable(add_init):
        with contextlib.suppress(Exception):
            add_init(_NOTIFICATION_OBSERVER_JS)
    ensure_notification_observer(page)


def read_notifications(page, flt=None, *, clear: bool = False) -> list[dict]:
    """Read (and optionally drain) non-modal user notifications observed in the web client DOM."""
    evaluate = getattr(page, "evaluate", None)
    if not callable(evaluate):
        return []
    if not (callable(getattr(page, "add_init_script", None)) or hasattr(page, "set_content")):
        return []
    ensure_notification_observer(page)
    try:
        raw = evaluate(_DRAIN_NOTIFICATIONS_JS, {"clear": bool(clear)})
    except Exception:  # noqa: BLE001
        return []
    return deduplicate_notifications(raw, flt)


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

    def _attach_notifs(payload: dict) -> dict:
        notifs = read_notifications(page, clear=False)
        if notifs:
            payload["notifications"] = notifs
        return payload

    ensure_notification_observer(page)
    try:
        probe = _run_op("messages")
        if not probe.get("ok"):
            return _attach_notifs({
                "status": "form_not_found",
                "stage": "form_lookup",
                "error": "Target form was not found in the external web client DOM.",
                "observedTitles": _window_titles(page),
            })
        observed_title = probe.get("title") or observed_title
        baseline_messages = list(probe.get("messages") or [])

        for index, step in enumerate(steps):
            action = step["action"]
            if action == "input":
                res = _run_op("locate_input", field=step["field"])
                if not res.get("ok"):
                    return _attach_notifs({
                        "status": res.get("status", "field_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Field {step['field']!r} not found on form.",
                        "observedFields": res.get("observedFields") or {},
                        "observedTitle": observed_title,
                        "observations": observations,
                    })
                loc = page.locator(f"[id={json.dumps(res['id'], ensure_ascii=False)}]")
                loc.fill(step["text"], timeout=min(10_000, _milliseconds(deadline)))
                if step.get("choose"):
                    # Reference fields in 1C Taxi open a completion dropdown after typing; wait briefly
                    # for a selectable option and confirm with a click or Enter before blurring.
                    wait_for_browser(page, min(0.6, max(0.05, deadline - time.monotonic())), Error)
                    dropdown_sel = (
                        ".selectList .selectListItem, [role=listbox] [role=option], "
                        ".dropDownList .dropDownItem, .cloud .select, .selectItem"
                    )
                    picked = False
                    try:
                        opt = page.locator(dropdown_sel).first
                        if opt.is_visible():
                            opt.click(timeout=min(3_000, _milliseconds(deadline)))
                            picked = True
                    except Exception:
                        picked = False
                    if not picked:
                        try:
                            loc.press("Enter", timeout=min(3_000, _milliseconds(deadline)))
                        except Exception:
                            pass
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
                    return _attach_notifs(out)
                page.locator(f"[id={json.dumps(res['id'], ensure_ascii=False)}]").click(timeout=min(10_000, _milliseconds(deadline)))
                wait_for_browser(page, min(0.25, max(0.05, deadline - time.monotonic())), Error)
                obs = {"action": "click", "completed": True}
                if "expect_error_dialog" in step or "expect_warning" in step:
                    dlg_res = _run_op("top_dialog")
                    dialog = dlg_res.get("dialog") if dlg_res.get("ok") else None
                    if dialog is None:
                        with contextlib.suppress(Exception):
                            dialog = find_error_dialog(page)
                    if dialog is not None:
                        text = dialog.get("text") or dialog.get("title") or ""
                        page.keyboard.press("Escape")
                        wait_for_browser(page, min(0.15, max(0.02, deadline - time.monotonic())), Error)
                        with contextlib.suppress(Exception):
                            still_open = find_error_dialog(page)
                            if isinstance(still_open, dict):
                                dismiss_error_dialog(page, deadline)
                        if "expect_error_dialog" in step:
                            obs.update(errorDialog=text, dialogClosed=True)
                        else:
                            obs.update(warningDialog=text, dialogClosed=True)
                    elif "expect_error_dialog" in step:
                        return _attach_notifs({
                            "status": "expected_error_dialog_missing",
                            "stage": "step",
                            "step": index + 1,
                            "error": "Expected error dialog did not appear after click.",
                            "expectedErrorDialog": step["expect_error_dialog"],
                            "observedTitle": observed_title,
                            "observations": observations,
                        })
                    else:
                        after_probe = _run_op("messages")
                        after_msgs = list(after_probe.get("messages") or []) if after_probe.get("ok") else []
                        obs["warningPanel"] = {"before": list(baseline_messages), "actual": after_msgs}
                observations.append(obs)
            elif action == "assert_field":
                res = _run_op("read_field", field=step["field"])
                if not res.get("ok"):
                    return _attach_notifs({
                        "status": res.get("status", "field_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Field {step['field']!r} not found on form.",
                        "observedFields": res.get("observedFields") or {},
                        "observedTitle": observed_title,
                        "observations": observations,
                    })
                observations.append({"action": "assert_field", "actual": res.get("value", "")})
            elif action == "assert_cell":
                res = _run_op("read_cell", field=step["field"], cell=step["cell"])
                if not res.get("ok"):
                    return _attach_notifs({
                        "status": res.get("status", "field_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Spreadsheet field {step['field']!r} not found on form.",
                        "observedFields": res.get("observedFields") or {},
                        "observedTitle": observed_title,
                        "observations": observations,
                    })
                observations.append({"action": "assert_cell", "actual": res.get("value", "")})
            elif action in ("assert_table", "read_table"):
                res = _run_op("read_table", field=step["field"])
                if not res.get("ok"):
                    return _attach_notifs({
                        "status": res.get("status", "field_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Table field {step['field']!r} not found on form.",
                        "observedFields": res.get("observedFields") or {},
                        "observedTitle": observed_title,
                        "observations": observations,
                    })
                entry = {"action": action, "actual": res.get("rows") or [], "truncated": bool(res.get("truncated"))}
                if res.get("columns") is not None:
                    entry["columns"] = res["columns"]
                observations.append(entry)
            elif action == "assert_table_size":
                res = _run_op("read_table", field=step["field"])
                if not res.get("ok"):
                    return _attach_notifs({
                        "status": res.get("status", "field_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Table field {step['field']!r} not found on form.",
                        "observedFields": res.get("observedFields") or {},
                        "observedTitle": observed_title,
                        "observations": observations,
                    })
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
                    return _attach_notifs({
                        "status": res.get("status", "form_not_found"),
                        "stage": "step",
                        "step": index + 1,
                        "error": "Could not read form fields from DOM.",
                        "observedTitle": observed_title,
                        "observations": observations,
                    })
                observations.append({"action": "read_form", "actual": res["actual"]})
        final_msgs = _run_op("messages")
        return _attach_notifs({
            "status": "scenario_observed",
            "observations": observations,
            "observedTitle": observed_title,
            "messages": list(final_msgs.get("messages") or []) if final_msgs.get("ok") else [],
        })
    except Error as error:
        raise WebError("session_exited", f"Browser interaction failed on external web stand: {error}") from error
