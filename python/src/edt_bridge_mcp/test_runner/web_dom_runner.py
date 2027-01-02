"""DOM form inspection, notification observer, and bounded scenario execution for the 1C web client."""

from __future__ import annotations

import contextlib
import json
import re
import time

from .. import native_scenario
from ._hooks import facade_attr, playwright_error_type
from .apache_pub import WebError, _milliseconds, wait_for_browser
from .web_dialogs import (
    _dismiss_extension_prompt_if_present,
    _window_titles,
    answer_question_dialog,
    dismiss_error_dialog,
    find_error_dialog,
)

_FACADE = "edt_bridge_mcp.native_web"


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


def form_text(raw, flt, *, sheets=(), table_columns=None, clips=None):
    """The form read from the DOM as lines for a model, with the values passed through the filter.

    A value whose field name or title names personal data is replaced whole, other text by its shape, the
    same rules as in the other answers. Lines keep the answer compact: a JSON object per item would take
    several times the tokens."""
    remaining = facade_attr(_FACADE, "MAX_FORM_TEXT", MAX_FORM_TEXT)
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
              freeze=True, deadline=None, answered_windows=None, dismiss_extension_prompt=True):
    """The form in front, or the one titled `title`, as text; see form_text."""
    Error = playwright_error_type()

    from .web_capture import _SHEET_CLIPS
    from .web_session import _freeze

    if dismiss_extension_prompt:
        with contextlib.suppress(Exception):
            dismissed = facade_attr(
                _FACADE, "_dismiss_extension_prompt_if_present", _dismiss_extension_prompt_if_present
            )(page, deadline if deadline is not None else (time.monotonic() + 5.0), Error)
            if dismissed and isinstance(answered_windows, list):
                answered_windows.extend(dismissed)

    try:
        if freeze:
            facade_attr(_FACADE, "_freeze", _freeze)(page)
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


_WEB_FORM_ACTION_JS = r"""
({title: wanted, op, field, button, buttonName, pageName, pageTitle, cell, maxRows, maxColumns, maxItems}) => {
""" + _TARGET_HELPERS_JS + r"""
    const found = findTarget(wanted);
    if (!found) return {ok: false, status: "form_not_found", titles: []};
    const {target, forms} = found;
    const {items, pages} = collectElements(target);
    const panel = document.getElementById((target.floating ? target.floating.id.slice(0, -3) : "") + "messageCell");
    const readMessages = () => shown(panel)
        ? [...panel.querySelectorAll(".gridBody .gridLine")].filter(shown).map(n => clean(n.innerText)).filter(Boolean)
        : [];
    const selected = node => Boolean(node) && (node.classList.contains("select") || node.classList.contains("checked")
                                               || node.getAttribute("aria-checked") === "true"
                                               || node.getAttribute("aria-selected") === "true");
    const readPageTitle = (name, header) => {
        const label = header.querySelector("[data-content]");
        const raw = (label ? label.dataset.content : "")
            || (header.dataset ? header.dataset.title : "")
            || header.getAttribute("title")
            || header.innerText
            || name;
        return clean(raw);
    };
    const collectPages = () => {
        const out = [];
        const seen = new Set();
        for (const [name, header] of pages) {
            if (!header || seen.has(header)) continue;
            seen.add(header);
            const title = readPageTitle(name, header);
            const content = document.getElementById(target.prefix + name + "_div");
            out.push({name, title, node: header, visible: shown(header) || shown(content), current: selected(header) || shown(content)});
        }
        return out;
    };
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
        const parseColIndex = (cell, pos) => {
            const raw = cell.getAttribute("colindex");
            if (raw !== null && raw.trim() !== "") {
                const parsed = Number(raw);
                if (Number.isInteger(parsed) && parsed >= 0) return parsed;
            }
            return pos;
        };
        const indexed = cells => new Map([...cells].filter(shown).map(
            (c, pos) => [parseColIndex(c, pos), clampText(clean(c.innerText), tState)]));
        const headCells = grid.querySelectorAll(".gridHead:not(.gridFoot) .gridBox");
        const bodyRows = [...grid.querySelectorAll(".gridBody .gridLine")].filter(shown);
        if (headCells.length || bodyRows.length) {
            const headers = indexed(headCells);
            const sample = bodyRows.slice(0, maxRows);
            const cells = sample.map(r => indexed(r.querySelectorAll(".gridBox")));
            const rowTrunc = bodyRows.length > maxRows;
            const tailCells = rowTrunc
                ? bodyRows.slice(Math.max(maxRows, bodyRows.length - 5)).map(r => indexed(r.querySelectorAll(".gridBox")))
                : [];
            const indexes = new Set(headers.keys());
            for (const row of cells) for (const k of row.keys()) indexes.add(k);
            for (const row of tailCells) for (const k of row.keys()) indexes.add(k);
            const colIds = [...indexes].sort((a, b) => a - b).slice(0, maxColumns);
            const columns = colIds.map((idx, pos) => ({
                name: `Column${pos + 1}`,
                title: headers.get(idx) || `Column${pos + 1}`,
            }));
            const rows = cells.map(row => colIds.map(idx => row.get(idx) || ""));
            const tailRows = tailCells.map(m => colIds.map(idx => m.get(idx) || ""));
            return {columns, rows, totalRows: bodyRows.length, totalColumns: indexes.size,
                    tailRows,
                    truncated: tState.truncated || rowTrunc || indexes.size > maxColumns};
        }
        const trs = [...grid.querySelectorAll("tr")].filter(shown);
        if (trs.length) {
            const headTrs = trs.slice(0, maxRows);
            const rowTrunc = trs.length > maxRows;
            const tailTrs = rowTrunc ? trs.slice(Math.max(maxRows, trs.length - 5)) : [];
            const readTrRaw = tr => [...tr.querySelectorAll("th, td")];
            let maxColsRaw = 0;
            for (const tr of trs) {
                const len = readTrRaw(tr).length;
                if (len > maxColsRaw) maxColsRaw = len;
            }
            const colCount = Math.min(maxColsRaw, maxColumns);
            const formatTr = tr => {
                const r = readTrRaw(tr).slice(0, colCount).map(td => clampText(clean(td.innerText), tState));
                return r.concat(Array(Math.max(0, colCount - r.length)).fill(""));
            };
            const padded = headTrs.map(formatTr);
            const tailRows = tailTrs.map(formatTr);
            return {columns: null, rows: padded, totalRows: trs.length, totalColumns: maxColsRaw,
                    tailRows,
                    truncated: tState.truncated || rowTrunc || maxColsRaw > maxColumns};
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
            const allPages = collectPages();
            const pageHit = buttonName
                ? allPages.find(p => p.name === buttonName || p.name.toLowerCase() === String(buttonName).toLowerCase())
                : allPages.find(p => p.title === button || p.name === button);
            const res = {
                ok: false,
                status: "button_not_found",
                observedButtons: allButtons.map(b => ({name: b.name, title: b.caption})),
            };
            if (pageHit) {
                res.matchedPage = {name: pageHit.name, title: pageHit.title};
            }
            return res;
        }
        if (matched.length > 1) {
            return {ok: false, status: "ambiguous_button",
                    matchedButtons: matched.map(b => ({name: b.name, title: b.caption}))};
        }
        const node = matched[0].node;
        const ownerMain = items.get(matched[0].name)?.[""];
        const isDisabled = Boolean(
            node.disabled
            || node.getAttribute("aria-disabled") === "true"
            || node.classList.contains("disabled")
            || node.classList.contains("pressDisabled")
            || (ownerMain && (ownerMain.classList.contains("disabled") || ownerMain.getAttribute("aria-disabled") === "true"))
        );
        if (isDisabled) {
            return {ok: false, status: "button_unavailable"};
        }
        if (!node.id) node.id = "edt_bridge_tmp_btn_" + Math.random().toString(36).slice(2);
        return {ok: true, id: node.id, title: target.title};
    }
    if (op === "locate_page") {
        const allPages = collectPages();
        let matched = pageName
            ? allPages.filter(p => p.name === pageName)
            : allPages.filter(p => p.title === pageTitle);
        if (matched.length === 0 && pageName) {
            const lower = String(pageName).toLowerCase();
            matched = allPages.filter(p => p.name.toLowerCase() === lower);
        }
        if (matched.length === 0) {
            return {
                ok: false,
                status: "page_not_found",
                observedPages: allPages.map(p => ({name: p.name, title: p.title, current: p.current})),
            };
        }
        if (matched.length > 1) {
            return {
                ok: false,
                status: "ambiguous_page",
                matchedPages: matched.map(p => ({name: p.name, title: p.title})),
            };
        }
        const chosen = matched[0];
        if (!chosen.node.id) chosen.node.id = "edt_bridge_tmp_page_" + Math.random().toString(36).slice(2);
        return {ok: true, id: chosen.node.id, name: chosen.name, pageTitle: chosen.title, title: target.title};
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
                const colCount = td.rows.length ? td.rows[0].length : 0;
                const synthCols = td.columns !== null
                    ? td.columns
                    : Array.from({length: colCount}, (_, idx) => ({name: `Column${idx + 1}`, title: `Column${idx + 1}`}));
                const tblEntry = {name: clampText(name, formState), title: titleText, columns: synthCols, rows: td.rows, truncated: td.truncated};
                if (td.tailRows && td.tailRows.length) tblEntry.tailRows = td.tailRows;
                tables.push(tblEntry);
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
        ".submenu", "[id$=_submenu]", "[id^=popup_]", "[id^=allActions]",
        "[role=menu]", "[role=menubar]", "[role=menuitem]", "[role=listbox]", "[role=tooltip]",
        ".cloudMenu", ".popupMenu", ".contextMenu", ".menuPopup",
        ".selectList", ".dropDownList", ".dropdown", ".tooltip", ".hintWindow", ".balloonJump",
    ].join(", ");
    const MENU_OR_POPUP_SEL = [
        ".submenu", ".submenuItem", ".menuItem", ".cloudMenu", ".popupMenu", ".contextMenu", ".menuPopup",
        "[role=menu]", "[role=menubar]", "[role=menuitem]", "[role=option]", "[role=listbox]",
        ".selectList", ".selectListItem", ".dropDownList", ".dropDownItem",
        "[id$=_submenu]", "[id*=_sub_]", "[id^=popup_]", "[id^=allActions]",
    ].join(", ");
    const CARD_SEL = [
        "#notificationArea .notification",
        "#notificationArea > div",
        ".notification",
        ".notificationCard",
        ".notificationItem",
        ".notificationPopup",
        "#notification",
        ".userNotification",
        ".notificationWindow",
        "[id^=\"notification_\"]",
        ".toast",
        ".toastItem",
        ".toastNotification",
        "[data-notification]",
        "[data-role=notification]",
        "[role=alert]:not([role=alertdialog])",
        "[role=status]",
        ".cloud:not(.balloonJump)",
        ".balloon",
    ].join(", ");
    const CLOUD_TOAST_MARKER_SEL = [
        ".notification", ".notificationCard", ".notificationItem", ".notificationPopup",
        ".userNotification", ".notificationWindow", ".toast", ".toastItem", ".toastNotification",
        "[data-notification]", "[data-role=notification]", "[role=status]", "[role=alert]:not([role=alertdialog])",
    ].join(", ");
    const CLOUD_TOAST_INNER_SEL = [
        ".cloudTitle", ".cloudHeader", ".cloudText",
        ".notificationTitle", ".notificationHeader", ".notificationBody", ".notificationText", ".notificationMessage",
        ".toastTitle", ".toastHeader", ".toastBody", ".toastText", ".toastMessage",
    ].join(", ");
    const TITLE_SEL = [
        ".notificationTitle", ".notificationHeader", ".notificationCaption",
        ".toastTitle", ".toastHeader", ".balloonTitle", ".cloudTitle", ".cloudHeader",
        "[data-role=notification-title]",
    ].join(", ");
    const BODY_SEL = [
        ".notificationBody", ".notificationText", ".notificationMessage", ".notificationLink",
        ".toastBody", ".toastText", ".toastMessage",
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
        if (el.matches(MENU_OR_POPUP_SEL) || el.querySelector(MENU_OR_POPUP_SEL)) {
            return false;
        }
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
        if (el.classList.contains("cloud")) {
            if (el.style && el.style.display === "none") return false;
            try {
                if (getComputedStyle(el).display === "none") return false;
            } catch (e) {
                return false;
            }
            // In 1C Web Client (especially Version 8.5), submenus and dropdown popups are rendered
            // as floating .cloud divs attached directly to document.body. Accept .cloud only when
            // it explicitly represents a toast/notification card and not a command/submenu popup.
            if (el.querySelector("a.press, .press, [role=menuitem], [role=option]")) return false;
            const insideArea = Boolean(el.closest("#notificationArea"));
            const hasMarker = el.matches(CLOUD_TOAST_MARKER_SEL) || Boolean(el.querySelector(CLOUD_TOAST_INNER_SEL));
            if (!insideArea && !hasMarker) return false;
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
    Error = playwright_error_type()


    observations = []
    observed_title = form_title or ""
    baseline_messages = []
    answered_windows = []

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

    def _dismiss_ext_prompt():
        with contextlib.suppress(Exception):
            dismissed = facade_attr(
                _FACADE, "_dismiss_extension_prompt_if_present", _dismiss_extension_prompt_if_present
            )(page, deadline, Error)
            if dismissed:
                answered_windows.extend(dismissed)

    def _attach_notifs(payload: dict) -> dict:
        notifs = facade_attr(_FACADE, "read_notifications", read_notifications)(page, clear=False)
        if notifs:
            payload["notifications"] = notifs
        if answered_windows:
            payload["answeredWindows"] = list(answered_windows)
        return payload

    ensure_notification_observer(page)
    _dismiss_ext_prompt()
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
                    facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.6, max(0.05, deadline - time.monotonic())), Error)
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
                facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.1, max(0.02, deadline - time.monotonic())), Error)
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
                    btn_status = res.get("status", "button_not_found")
                    btn_label = step.get("button") or step.get("button_name")
                    matched_page = res.get("matchedPage") if isinstance(res.get("matchedPage"), dict) else None
                    if matched_page is not None:
                        p_name = matched_page.get("name") or ""
                        p_title = matched_page.get("title") or ""
                        btn_err = (
                            f"Element {btn_label!r} is a FormGroup/Page tab "
                            f"(name={p_name!r}, title={p_title!r}), not a button. "
                            "Use action 'select_page' to switch pages."
                        )
                    elif btn_status == "button_unavailable":
                        btn_err = f"Button {btn_label!r} is unavailable on form."
                    else:
                        btn_err = f"Button {btn_label!r} not found on form."
                    out = {
                        "status": btn_status,
                        "stage": "step",
                        "step": index + 1,
                        "error": btn_err,
                        "observedTitle": observed_title,
                        "observations": observations,
                    }
                    if matched_page is not None:
                        out["matchedPage"] = matched_page
                        out["hint"] = (
                            f'Use {{"action": "select_page", "name": {json.dumps(matched_page["name"], ensure_ascii=False)}}} '
                            f'(or "title": {json.dumps(matched_page["title"], ensure_ascii=False)}) to switch to this FormGroup/Page tab.'
                        )
                    if "observedButtons" in res:
                        out["observedButtons"] = res["observedButtons"]
                    if "matchedButtons" in res:
                        out["matchedButtons"] = res["matchedButtons"]
                    return _attach_notifs(out)
                page.locator(f"[id={json.dumps(res['id'], ensure_ascii=False)}]").click(timeout=min(10_000, _milliseconds(deadline)))
                facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.25, max(0.05, deadline - time.monotonic())), Error)
                obs = {"action": "click", "completed": True}
                if (
                    step.get("expect_error_dialog") is None
                    and step.get("expect_warning") is None
                    and step.get("expect_question") is None
                ):
                    _dismiss_ext_prompt()
                if step.get("expect_error_dialog") is not None or step.get("expect_warning") is not None:
                    poll_end = min(deadline, time.monotonic() + 1.5)
                    dialog = None
                    while True:
                        dlg_res = _run_op("top_dialog")
                        dialog = dlg_res.get("dialog") if dlg_res.get("ok") else None
                        if dialog is None:
                            with contextlib.suppress(Exception):
                                dialog = facade_attr(_FACADE, "find_error_dialog", find_error_dialog)(page)
                        if dialog is not None or time.monotonic() >= poll_end:
                            break
                        if step.get("expect_warning") is not None:
                            after_probe = _run_op("messages")
                            after_msgs = list(after_probe.get("messages") or []) if after_probe.get("ok") else []
                            if after_msgs != baseline_messages:
                                break
                        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.15, max(0.02, poll_end - time.monotonic())), Error)
                    if dialog is not None:
                        text = dialog.get("text") or dialog.get("title") or ""
                        page.keyboard.press("Escape")
                        facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.15, max(0.02, deadline - time.monotonic())), Error)
                        with contextlib.suppress(Exception):
                            still_open = facade_attr(_FACADE, "find_error_dialog", find_error_dialog)(page)
                            if isinstance(still_open, dict):
                                facade_attr(_FACADE, "dismiss_error_dialog", dismiss_error_dialog)(page, deadline)
                        if step.get("expect_error_dialog") is not None:
                            obs.update(errorDialog=text, dialogClosed=True)
                        else:
                            obs.update(warningDialog=text, dialogClosed=True)
                    elif step.get("expect_error_dialog") is not None:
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
                elif step.get("expect_question") is not None:
                    q_fn = facade_attr(_FACADE, "answer_question_dialog", answer_question_dialog)
                    q_res = q_fn(page, step["expect_question"], deadline)
                    if not q_res.get("ok"):
                        out = {
                            "status": q_res.get("status", "assertion_failed"),
                            "stage": q_res.get("stage", "expected_question"),
                            "step": index + 1,
                            "error": q_res.get("error", "Expected question dialog check failed."),
                            "observedTitle": observed_title,
                            "observations": observations,
                        }
                        for key in ("questionDialog", "expectedQuestion", "questionButtons", "dialog", "dialogClosed"):
                            if key in q_res:
                                out[key] = q_res[key]
                        return _attach_notifs(out)
                    obs.update(
                        questionDialog=q_res["questionDialog"],
                        questionButtons=q_res.get("questionButtons", []),
                        questionAnswer=q_res["questionAnswer"],
                        questionAction=q_res.get("questionAction", "button"),
                        dialogClosed=bool(q_res.get("dialogClosed", True)),
                    )
                observations.append(obs)
            elif action == "select_page":
                res = _run_op(
                    "locate_page",
                    pageName=step.get("name"),
                    pageTitle=step.get("title"),
                )
                if not res.get("ok"):
                    page_status = res.get("status", "page_not_found")
                    page_label = step.get("name") or step.get("title")
                    out = {
                        "status": page_status,
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Page {page_label!r} not found on form."
                        if page_status == "page_not_found"
                        else f"Page selector {page_label!r} matched multiple pages on form.",
                        "observedTitle": observed_title,
                        "observations": observations,
                    }
                    if "observedPages" in res:
                        out["observedPages"] = res["observedPages"]
                    if "matchedPages" in res:
                        out["matchedPages"] = res["matchedPages"]
                    return _attach_notifs(out)
                page.locator(f"[id={json.dumps(res['id'], ensure_ascii=False)}]").click(timeout=min(10_000, _milliseconds(deadline)))
                facade_attr(_FACADE, "wait_for_browser", wait_for_browser)(page, min(0.15, max(0.02, deadline - time.monotonic())), Error)
                observations.append({"action": "select_page", "completed": True})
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
                if action == "assert_table" and bool(res.get("truncated")):
                    return _attach_notifs({
                        "status": "scenario_error",
                        "stage": "step",
                        "step": index + 1,
                        "error": f"Table field {step['field']!r} exceeds the scenario observation limit.",
                        "observedTitle": observed_title,
                        "observations": observations,
                    })
                entry = {"action": action, "actual": res.get("rows") or [], "truncated": bool(res.get("truncated"))}
                if res.get("columns") is not None:
                    entry["columns"] = res["columns"]
                if action == "read_table":
                    raw_total = res.get("totalRows")
                    total_rows = raw_total if isinstance(raw_total, int) and not isinstance(raw_total, bool) else None
                    raw_tail = res.get("tailRows") if isinstance(res.get("tailRows"), list) and res["tailRows"] else None
                    rows_out, tail_out, total_out, trunc_out = native_scenario.compact_read_table(
                        entry["actual"],
                        total_rows=total_rows,
                        tail_rows=raw_tail,
                        truncated=entry["truncated"],
                        max_rows=step.get("maxRows"),
                    )
                    entry["actual"] = rows_out
                    entry["truncated"] = trunc_out
                    if total_out is not None:
                        entry["totalRows"] = total_out
                    if tail_out:
                        entry["tailRows"] = tail_out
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
                _dismiss_ext_prompt()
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
