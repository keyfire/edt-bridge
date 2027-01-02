"""Web client screenshot capture, PII masking, cropping, empty-band collapse, and callout overlays."""

from __future__ import annotations

import contextlib

from .. import highlights as form_highlights
from ._hooks import facade_attr, playwright_error_type
from .apache_pub import WebError, _milliseconds
from .web_dialogs import _dismiss_extension_prompt_if_present
from .web_dom_runner import _FIELD, _SNAPSHOT, _TARGET_HELPERS_JS
from .web_session import _freeze

_FACADE = "edt_bridge_mcp.native_web"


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


def mask_indexes(rows, flt):
    indexes = []
    for index, (element_id, value, control) in enumerate(rows):
        match = _FIELD.fullmatch(element_id)
        name = match[1] if match else None
        if (control and not name) or flt.named(name, value) != value:
            indexes.append(index)
    return indexes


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
        const unionVisibleRect = container => {
            if (!container || !container.querySelectorAll) return null;
            let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
            let foundAny = false;
            for (const child of container.querySelectorAll("*")) {
                if (!shown(child)) continue;
                const r = child.getBoundingClientRect();
                if (r.width <= 0 || r.height <= 0) continue;
                left = Math.min(left, r.left);
                top = Math.min(top, r.top);
                right = Math.max(right, r.right);
                bottom = Math.max(bottom, r.bottom);
                foundAny = true;
            }
            if (!foundAny || right <= left || bottom <= top) return null;
            return {left, top, right, bottom, width: right - left, height: bottom - top};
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
                const candidates = [main, parts["_div"], parts["_container"], parts["#text_div"], parts["#image_div"], input];
                for (const extra of Object.values(parts)) {
                    if (!candidates.includes(extra)) candidates.push(extra);
                }
                let box = candidates.find(shown);
                if (main && main.classList.contains("grid")) {
                    const grid = document.getElementById("grid_" + target.prefix + name);
                    if (shown(grid)) box = grid;
                }
                if (box && box.getBoundingClientRect().width && box.getBoundingClientRect().height) {
                    return {box, onOtherPage: false};
                }
                // Collapsed/display:contents group wrappers (e.g. UsualGroup) may have 0x0 own box
                // while enclosing visible child controls.
                for (const container of [parts["_div"], parts["_container"], main]) {
                    if (!container) continue;
                    if (hiddenPageDivs.some(div => div.contains(container))) continue;
                    const rect = unionVisibleRect(container);
                    if (rect) return {box: container, rect, onOtherPage: false};
                }
                const probe = parts["_div"] || parts["_container"] || main || parts["#text_div"] || parts["#image_div"] || input;
                const onOtherPage = Boolean(probe && hiddenPageDivs.some(div => div.contains(probe)));
                return {box: null, onOtherPage};
            }
            // Fallback for group containers (UsualGroup, CommandBar, etc.) whose DOM id uses a
            // suffix not in `part` or lives directly under target.area / command bar areas.
            const directIds = [
                target.prefix + name,
                target.prefix + name + "_div",
                target.prefix + name + "_container",
                target.prefix + name + "_group",
                target.prefix + name + "_frame",
            ];
            for (const directId of directIds) {
                const node = document.getElementById(directId);
                if (!node) continue;
                if (hiddenPageDivs.some(div => div.contains(node))) {
                    return {box: null, onOtherPage: true};
                }
                if (shown(node)) {
                    const r = node.getBoundingClientRect();
                    if (r.width > 0 && r.height > 0) return {box: node, onOtherPage: false};
                }
                const rect = unionVisibleRect(node);
                if (rect) return {box: node, rect, onOtherPage: false};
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
                    const r = res.rect || res.box.getBoundingClientRect();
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
            const rawRect = resolved.rect || resolved.box.getBoundingClientRect();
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
            const r = res.rect || res.box.getBoundingClientRect();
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
            callout_arrow="auto", callout_palette="single", collapse_empty=None, freeze=True,
            dismiss_extension_prompt=True):
    """Save the Chromium capture: with the field masks applied when the personal data filter is on.

    When ``crop_to_form`` is true, clips the capture to the active form container in the DOM while
    preserving ``EDT_BRIDGE_PII`` masking and recalculating ``highlights`` frames and reported
    bounds relative to the cropped frame. When ``crop_to_items`` is enabled, crops to the matched
    items (or highlights and callouts) with surrounding context padding. When ``collapse_empty``
    is enabled, collapses tall homogeneous empty vertical bands with a double wavy break line and
    recalculates highlight and obstacle coordinates before drawing frames, arrows and callouts.
    """
    Error = playwright_error_type()

    highlight_raw = None
    collapsed_bands = None
    clip = None
    items_crop_box = None
    warnings = []
    dismissed_windows = []
    if dismiss_extension_prompt:
        with contextlib.suppress(Exception):
            dismissed_windows = facade_attr(
                _FACADE, "_dismiss_extension_prompt_if_present", _dismiss_extension_prompt_if_present
            )(page, deadline, Error)
    try:
        if freeze:
            facade_attr(_FACADE, "_freeze", _freeze)(page)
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

            def _new_overlay_page(w, h):
                browser_obj = getattr(page.context, "browser", None)
                if browser_obj is not None:
                    return browser_obj.new_page(viewport={"width": max(1, w), "height": max(1, h)})
                overlay_page = page.context.new_page()
                overlay_page.set_viewport_size({"width": max(1, w), "height": max(1, h)})
                return overlay_page

            outcome = form_highlights.apply_collapsed_overlay(
                raw_png,
                collapse_empty,
                scale_factor=1.0,
                measured=measured if isinstance(measured, dict) else None,
                highlights=highlights,
                crop_to_items=crop_to_items,
                auto_number=auto_number,
                callout_style=callout_style,
                callout_arrow=callout_arrow,
                callout_palette=callout_palette,
                new_overlay_page=_new_overlay_page,
            )
            collapsed_bands = outcome["collapsedBands"]
            png = outcome["pngBytes"]
            items_crop_box = outcome["cropBox"]
            highlight_raw = outcome["highlightRaw"]
            if crop_to_items is not None and outcome["missingCropItems"]:
                warnings.append(
                    "cropToItems elements not found on the drawn page: "
                    + ", ".join(outcome["missingCropItems"])
                )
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
                    planned, items_crop_box, highlight_raw = form_highlights.plan_live_overlay(
                        canvas_w,
                        canvas_h,
                        measured,
                        highlights=highlights,
                        crop_to_items=crop_to_items,
                        auto_number=auto_number,
                        callout_style=callout_style,
                        callout_arrow=callout_arrow,
                        callout_palette=callout_palette,
                    )
                    if planned:
                        page.evaluate(_RENDER_PLANNED_WEB, {"items": planned, "clip": clip})
                    if crop_to_items is not None and measured.get("missingCropItems"):
                        warnings.append(
                            "cropToItems elements not found on the drawn page: "
                            + ", ".join(measured["missingCropItems"])
                        )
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
        if summary.get("missing"):
            result["highlightsHint"] = (
                "Some items were not found in the web client DOM; UsualGroup containers often have no "
                "DOM wrapper in the 1C web client - highlight leaf fields/buttons or pass "
                "{\"items\": [\"Field1\", \"Field2\"]} instead"
            )
        warnings.extend(highlight_warnings)
    if dismissed_windows:
        result["answeredWindows"] = dismissed_windows
    if warnings:
        result["warnings"] = warnings
    return result
