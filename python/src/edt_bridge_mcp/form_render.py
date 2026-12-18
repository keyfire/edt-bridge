"""edt_form_render in the wrapper: a managed form drawn the way the 1C client shows it.

The bridge inside EDT reads the BM form model directly (edt_form_render with engine "model", without
SWT or EDT's native form visualizer) and hands over the client view model. The wrapper draws that
model as an HTML page in the look of the web client - "Version 8.5" or "Taxi", light or dark theme,
any page of the form, sample data from the call - and takes a PNG of it with Chromium. Icons and
fonts are the web client's own, read from the 1C:Enterprise platform installed here (client_assets.py).

engine "edt" keeps the earlier behaviour: the bridge's picture of the EDT form editor, passed through
unchanged.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any, Callable

from . import client_assets, form_view, highlights as form_highlights, toolsets

NAME = "edt_form_render"
ENGINES = ("client", "edt")
ENV_INTERFACE = form_view.ENV_INTERFACE

DESCRIPTOR = {
    "name": NAME,
    "description": (
        "Draw a managed form the way the 1C client shows it and save a PNG. engine \"client\" (default): "
        "the form laid out by EDT and drawn in the look of the web client - interface v85 (\"Version 8.5\") "
        "or taxi, theme light or dark (dark exists in v85 only), the page chosen by name or title, titles "
        "in the configuration language including the standard commands, the command bars the platform "
        "fills (autoCommandBar), sample values and table rows from data. Icons and fonts are read from the "
        "Chromium makes the PNG (pip extra edt-bridge-mcp[web], then playwright install chromium). "
        "Pass highlights to draw non-shifting rectangular frames, optional numbered callouts and connector "
        "arrows around named form items or item groups on the PNG (use autoNumber=true for sequential "
        "1..N badges, calloutStyle=\"guide\" for rounded guide cards, calloutArrow=\"curved\"/\"orthogonal\"/"
        "\"straight\", calloutPalette=\"distinct\" for multicolor steps). "
        "Pass cropToForm=true to crop to the form window card without the outer stage margin, or "
        "cropToItems to crop to specific form items/highlights with surrounding context. "
        "Pass collapseEmpty=true (or a threshold object) to collapse tall empty vertical areas into a double "
        "wavy break line and recalculate highlight coordinates before drawing. "
        "Pass screen (e.g. \"1920x1080\") or explicit width/height to evaluate the form inside fixed desktop "
        "bounds with the 8.5/Taxi main-window chrome accounted for. "
        "Returns the PNG and HTML paths, the pages of the form, layout scroll/table metrics "
        "(formVerticalScroll, formHorizontalScroll, content and viewport sizes, per-table horizontalScroll "
        "and visibleRows), highlight match bounds and numbers when requested, collapsedBands when requested, "
        "and warnings about anything left out. "
        "engine \"edt\": EDT's form editor preview, as before (variant, density, ratio, width, height apply to it)."
    ),
    "descriptionRu": (
        "Нарисовать управляемую форму так, как ее показывает клиент 1С, и сохранить PNG. engine \"client\" "
        "(по умолчанию): форма, разложенная EDT, в оформлении веб-клиента – интерфейс v85 (\"Версия 8.5\") "
        "или taxi, тема light или dark (темная есть только в 8.5), страница по имени или заголовку, подписи "
        "на языке конфигурации, включая стандартные команды, командные панели, которые заполняет платформа "
        "(autoCommandBar), значения и строки таблиц примера из data. Значки и шрифты берутся из платформы "
        "1С:Предприятие 8.5, установленной на этой машине; PNG делает Chromium (дополнение "
        "edt-bridge-mcp[web], затем playwright install chromium). Параметр highlights рисует на PNG "
        "прямоугольные рамки вокруг указанных элементов или групп элементов формы без смещения верстки, "
        "поддерживает нумерованные выноски (number или autoNumber=true), инструкторский стиль карточек "
        "(calloutStyle=\"guide\"), стрелки-выноски (calloutArrow: curved, orthogonal, straight), "
        "разноцветную палитру (calloutPalette=\"distinct\") и раскладку плашек с обходом наложений "
        "(labelPosition). Параметр cropToForm=true обрезает снимок до карточки окна формы без внешнего "
        "поля, а cropToItems – до отдельных элементов или выделений с частичным окружением. "
        "Параметр collapseEmpty схлопывает высокие пустые вертикальные области двойной "
        "волнистой линией разрыва и пересчитывает координаты выносок до отрисовки. Параметр screen "
        "(например \"1920x1080\") или явные width/height задают размер окна с учетом обрамления основного окна. "
        "Возвращает пути PNG и HTML, страницы формы, метрики раскладки и полос прокрутки (formVerticalScroll, "
        "formHorizontalScroll, размеры содержимого и видимой области, по каждой таблице horizontalScroll и "
        "visibleRows), сводку выделений с координатами и номерами (если заданы), collapsedBands (при сжатии "
        "пустых областей) и предупреждения о том, что не нарисовано. "
        "engine \"edt\": снимок редактора форм EDT, как раньше (параметры variant, density, ratio, width, height)."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "projectName": {"type": "string", "description": "EDT project name"},
            "formFqn": {"type": "string",
                        "description": "Form FQN, e.g. CommonForm.МояФорма, Catalog.Контрагенты.Form.ФормаЭлемента"},
            "fqn": {"type": "string", "description": "Alias for formFqn. Pass only one name."},
            "engine": {"type": "string", "enum": list(ENGINES),
                       "description": "client (default): the look of the 1C client; edt: EDT's form editor preview"},
            "interface": {"type": "string",
                          "description": "client engine: v85 (\"Version 8.5\") or taxi "
                                         "(default: EDT_BRIDGE_INTERFACE or v85)"},
            "theme": {"type": "string", "description": "light (default) or dark; dark exists in v85 only"},
            "page": {"type": "string",
                     "description": "client engine: the page to show, by name or title (default: the first one)"},
            "data": {
                "type": "object",
                "description": (
                    "client engine: sample data. title - the window title; values - {item name or data path: "
                    "value} for fields (a boolean for a check box, 2 for its third state, an item title or "
                    "index for a tumbler or radio buttons; {items: [display text, ...], more: count} "
                    "for tokens in a field or table cell); tables - {table name: {rows: [...], current: "
                    "index, title: caption}}, a row is a list of cell values in column order or an object by column name, "
                    "with _level, _open, _check for trees and marks; hidden / shown - item names whose "
                    "visibility the form code changes; disabled - unavailable item and command names; "
                    "pageTitles - {page name: displayed caption}; statuses - [{text, optional picture: common "
                    "picture name}] under the header; messages - [{text, type: info / warning / success / "
                    "error, group, optional title, optional name}] important messages the form code puts in a "
                    "group (none: under the header)"),
            },
            "highlights": form_highlights.schema(allow_web_selectors=False),
            "autoNumber": form_highlights.auto_number_schema(),
            "calloutStyle": form_highlights.callout_style_schema(),
            "calloutArrow": form_highlights.callout_arrow_schema(),
            "calloutPalette": form_highlights.callout_palette_schema(),
            "cropToForm": {
                "type": "boolean",
                "description": (
                    "client engine: crop the PNG to the active form window card without the outer stage "
                    "margin and shadow, recalculating highlight bounds relative to the cropped image "
                    "(default false)"
                ),
            },
            "cropToItems": form_highlights.crop_to_items_schema(allow_web_selectors=False),
            "collapseEmpty": form_highlights.collapse_empty_schema(),
            "density": {"type": "string",
                        "description": "client engine: auto (default, the form's own scale variant), normal or "
                                       "compact; edt engine: NORMAL or COMPACT"},
            "scale": {"type": "integer",
                      "description": "PNG scale in percent: client engine renders at it (default 150), edt "
                                     "engine upscales its raster"},
            "outPath": {"type": "string", "description": "Absolute PNG path (default: <tmp>/edt_form_<...>.png)"},
            "platformPath": {"type": "string",
                             "description": "client engine: the bin directory of the 1C:Enterprise 8.5 platform to "
                                            "read the web client icons and fonts from (default: the newest one "
                                            "installed; EDT_BRIDGE_PLATFORM)"},
            "variant": {"type": "string",
                        "description": "edt engine: TAXI or VERSION8_5; also accepted for interface"},
            "ratio": {"type": "integer", "description": "edt engine: interface common ratio in percent"},
            "width": {"type": "integer", "description": "Window width in px before scaling; client default: "
                                                        "fit the form (or derived from screen), edt default: 1280"},
            "height": {"type": "integer", "description": "Height in px before scaling; client: window height "
                                                         "(v85) or minimum height (taxi), edt: viewport height "
                                                         "(default 800)"},
            "screen": {"type": "string",
                       "description": "client engine: desktop screen profile such as \"1920x1080\" (also "
                                      "\"1920 x 1080\" or presets desktop/fhd, laptop/hd, wxga, sxga, wxga+, "
                                      "hd+, wuxga, qhd/2k, uhd/4k); subtracts the 1C main-window chrome "
                                      "to size the form window unless width/height override an axis"},
        },
        "required": ["projectName"],
    },
    "toolsets": list(toolsets.KNOWN),
}

#: Arguments the bridge's own edt_form_render takes (engine "edt").
_BRIDGE_ARGUMENTS = ("projectName", "formFqn", "fqn", "variant", "theme", "density", "ratio", "width", "height",
                     "scale", "outPath")


class RenderError(RuntimeError):
    pass


#: Library calls in a form module that add what the form as written does not have.
RUNTIME_ADDITIONS = {
    "ДобавитьСтатус": "a status in the header", "AddStatus": "a status in the header",
    "ДобавитьВажноеСообщение": "an important message under the header",
    "AddImportantMessage": "an important message under the header",
    "ВставитьВажноеСообщение": "an important message in a group",
    "InsertImportantMessage": "an important message in a group",
    "УправлениеСвойствами.ПриСозданииНаСервере": "the additional attributes page",
    "PropertyManager.OnCreateAtServer": "the additional attributes page",
    "Элементы.Добавить(": "new items", "Items.Add(": "new items",
}
#: Checks a form module makes to lay the form out one way for "Taxi" and another for 8.5.
INTERFACE_BRANCHES = ("ЭтоВариантИнтерфейса85", "IsInterfaceVariant85", "ВариантИнтерфейсаКлиентскогоПриложения",
                      "ClientApplicationInterfaceVariant")
_SET_BY_CODE = re.compile(r"(?:Элементы|Items)\.(\w+)\.(Видимость|Visible|РежимВыбораИзСписка|ListChoiceMode)\s*=")


def code_notes(source: str) -> list[str]:
    """What the drawing cannot show because the form code decides it, named from the module text."""
    notes = []
    added = sorted({what for call, what in RUNTIME_ADDITIONS.items() if call in source})
    if added:
        notes.append("the form code adds at runtime: " + ", ".join(added)
                     + " - not drawn unless passed in data (messages for important messages)")
    if any(marker in source for marker in INTERFACE_BRANCHES):
        notes.append("the form code lays the form out differently by interface variant: what it changes for "
                     "one interface is not drawn")
    found = {"visible": set(), "choice": set()}
    for match in _SET_BY_CODE.finditer(source):
        found["visible" if match.group(2) in ("Видимость", "Visible") else "choice"].add(match.group(1))
    if found["visible"]:
        notes.append("the form code sets the visibility of: " + ", ".join(sorted(found["visible"]))
                     + " - pass hidden or shown in data for the case to draw")
    if found["choice"]:
        notes.append("the form code turns on choice from a list for: " + ", ".join(sorted(found["choice"]))
                     + " - their drop-down buttons are not drawn")
    return notes


def _module_source(bridge: Callable[[str, dict], Any], project: str, fqn: str) -> str:
    """The form module text, or nothing when the bridge cannot give it (an old plugin, no module)."""
    try:
        module = _bridge_json(bridge("edt_module_text", {"projectName": project, "fqn": fqn,
                                                         "includeMethods": False}))
    except RenderError:
        return ""
    text = module.get("text") if isinstance(module, dict) else None
    return text if isinstance(text, str) else ""


def _default_path(fqn: str, interface: str, theme: str, page: str | None) -> Path:
    safe = re.sub(r"[^\w.-]", "_", fqn)
    suffix = f"_{re.sub(r'[^0-9A-Za-zА-Яа-яЁё_-]', '_', page)}" if page else ""
    return Path(tempfile.gettempdir()) / f"edt_form_{safe}_{interface}_{theme}{suffix}.png"


def _bridge_json(reply: Any) -> dict:
    """The JSON a bridge tool answered with, or RenderError with its message."""
    if not isinstance(reply, dict):
        raise RenderError("the bridge gave no answer")
    if "error" in reply:
        raise RenderError(str(reply["error"].get("message") if isinstance(reply["error"], dict) else reply["error"]))
    result = reply.get("result") or {}
    text = "".join(part.get("text", "") for part in result.get("content") or [] if isinstance(part, dict))
    if result.get("isError"):
        raise RenderError(text or "the bridge refused the call")
    try:
        return json.loads(text)
    except ValueError as error:
        raise RenderError(f"the bridge answered with something that is not JSON: {text[:200]}") from error


def _project_picture(bridge: Callable[[str, dict], Any], project: str, name: str,
                     interface: str = "taxi", theme: str = "light") -> str:
    """Select the project's picture matching the interface and theme."""
    params = {"projectName": project, "fqn": f"CommonPicture.{name}"}
    supported = ("image/png", "image/svg+xml", "image/gif", "image/jpeg", "image/bmp")
    try:
        collection = _bridge_json(bridge("edt_picture_export", params))
    except RenderError:
        collection = {}
    if collection.get("found") is False:
        return ""
    if interface == "v85":
        wanted_variants = ("", "version8_5", "version85", "v85", "8.5")
        wanted_themes = ("", theme)
    else:
        wanted_variants = ("", "taxi", "version8_2")
        wanted_themes = ("", "light")
    variants = [v for v in collection.get("variants") or [] if isinstance(v, dict)
                and isinstance(v.get("name"), str) and v.get("contentType") in supported
                and (v.get("interfaceVariant") or "").lower() in wanted_variants
                and (v.get("theme") or "").lower() in wanted_themes]
    if interface == "v85":
        variants.sort(key=lambda v: (not v.get("interfaceVariant"), (v.get("theme") or "").lower() != theme,
                                     v.get("contentType") != "image/svg+xml", v.get("screenDensity") != "ldpi"))
        fallbacks = ("svg", "best", "100.png", "Picture.png")
    else:
        variants.sort(key=lambda v: (not v.get("interfaceVariant"), v.get("screenDensity") != "ldpi",
                                     v.get("contentType") != "image/png", v.get("name") != "100.png"))
        fallbacks = ("100.png", "Picture.png", "best")
    preferred = [v["name"] for v in variants]
    for variant in dict.fromkeys([*preferred, *fallbacks]):
        try:
            image = _bridge_json(bridge("edt_picture_export", {**params, "variant": variant}))
        except RenderError:
            return ""
        if image.get("found") is False:
            return ""
        mime, encoded = image.get("contentType"), image.get("base64")
        if mime in supported and isinstance(encoded, str) \
                and re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", encoded):
            return f"data:{mime};base64,{encoded}"
    return ""


def _taxi_project_picture(bridge: Callable[[str, dict], Any], project: str, name: str) -> str:
    """Select the project's light Taxi picture at the default density."""
    return _project_picture(bridge, project, name, interface="taxi", theme="light")


_MEASURE_CROP_JS = r"""
() => {
    const stage = document.querySelector(".stage");
    const win = document.querySelector(".win");
    if (!stage || !win) return null;
    const sr = stage.getBoundingClientRect();
    const wr = win.getBoundingClientRect();
    if (wr.width <= 0 || wr.height <= 0) return null;
    return {
        x: Math.max(0, Math.round(wr.left - sr.left)),
        y: Math.max(0, Math.round(wr.top - sr.top)),
        width: Math.max(1, Math.round(wr.width)),
        height: Math.max(1, Math.round(wr.height)),
    };
}
"""


_MEASURE_STAGE_HIGHLIGHTS_JS = r"""
({specs, selector = ".stage", cropItems = null}) => {
    const host = document.querySelector(selector) || document.querySelector(".stage");
    if (!host) {
        const missing = [];
        for (const s of specs) {
            if (Array.isArray(s.items)) missing.push(...s.items);
            else if (s.item) missing.push(s.item);
        }
        return {
            matched: [], missing, otherPage: [], obstacles: [],
            cropTargets: [], missingCropItems: Array.isArray(cropItems) ? [...cropItems] : [],
            canvasWidth: 1, canvasHeight: 1,
        };
    }
    const hostRect = host.getBoundingClientRect();
    const collectRects = (node) => {
        const st = getComputedStyle(node);
        if (st.display === "none" || st.visibility === "hidden") return [];
        if (st.display === "contents") {
            const out = [];
            for (const child of node.children) out.push(...collectRects(child));
            return out;
        }
        const r = node.getBoundingClientRect();
        return (r.width > 0 && r.height > 0) ? [r] : [];
    };
    const measureItem = (el) => {
        if (el.closest(".ghost")) return {status: "other_page"};
        for (let cur = el; cur && cur !== host && cur !== document.body; cur = cur.parentElement) {
            const st = getComputedStyle(cur);
            if (st.display === "none" || st.visibility === "hidden") return {status: "hidden"};
        }
        const rects = collectRects(el);
        if (!rects.length) return {status: "hidden"};
        let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
        for (const r of rects) {
            left = Math.min(left, r.left);
            top = Math.min(top, r.top);
            right = Math.max(right, r.right);
            bottom = Math.max(bottom, r.bottom);
        }
        return {status: "visible", rect: {left, top, right, bottom}};
    };
    const allItems = [...host.querySelectorAll("[data-form-item]")];
    const allMessages = [...host.querySelectorAll("[data-form-message]")];
    const resolveSingle = (name) => {
        let candidates = allItems.filter(el => el.getAttribute("data-form-item") === name);
        if (!candidates.length) {
            const msgMatch = /^(?:\$?message):(\d+)$/.exec(name);
            if (msgMatch) {
                candidates = allMessages.filter(el => el.getAttribute("data-form-message") === msgMatch[1]);
            }
        }
        let chosen = null;
        let onOtherPage = false;
        for (const el of candidates) {
            const res = measureItem(el);
            if (res.status === "visible") {
                chosen = res;
                break;
            }
            if (res.status === "other_page") onOtherPage = true;
        }
        return {chosen, onOtherPage};
    };
    const toBounds = (rect, pad) => {
        const left = Math.max(0, rect.left - hostRect.left - pad);
        const top = Math.max(0, rect.top - hostRect.top - pad);
        const right = Math.min(hostRect.width, rect.right - hostRect.left + pad);
        const bottom = Math.min(hostRect.height, rect.bottom - hostRect.top + pad);
        if (right <= left || bottom <= top) return null;
        return {
            x: Math.round(left),
            y: Math.round(top),
            width: Math.max(1, Math.round(right - left)),
            height: Math.max(1, Math.round(bottom - top)),
        };
    };
    const matched = [], missing = [], otherPage = [];
    for (const spec of specs) {
        const pad = spec.padding ?? 4;
        if (Array.isArray(spec.items)) {
            let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
            const foundNames = [];
            const missingNames = [];
            const memberFrames = [];
            for (const member of spec.items) {
                const {chosen, onOtherPage} = resolveSingle(member);
                if (!chosen) {
                    missingNames.push(member);
                    missing.push(member);
                    if (onOtherPage) otherPage.push(member);
                    continue;
                }
                foundNames.push(member);
                left = Math.min(left, chosen.rect.left);
                top = Math.min(top, chosen.rect.top);
                right = Math.max(right, chosen.rect.right);
                bottom = Math.max(bottom, chosen.rect.bottom);
                if (spec.separateFrames) {
                    const mb = toBounds(chosen.rect, pad);
                    if (mb) memberFrames.push(mb);
                }
            }
            if (!foundNames.length) continue;
            const bounds = toBounds({left, top, right, bottom}, pad);
            if (!bounds) {
                for (const name of foundNames) missing.push(name);
                continue;
            }
            const entry = {items: foundNames, bounds, spec};
            if (spec.separateFrames && memberFrames.length) entry.frames = memberFrames;
            if (missingNames.length) entry.missingItems = missingNames;
            matched.push(entry);
            continue;
        }
        const {chosen, onOtherPage} = resolveSingle(spec.item);
        if (!chosen) {
            missing.push(spec.item);
            if (onOtherPage) otherPage.push(spec.item);
            continue;
        }
        const bounds = toBounds(chosen.rect, pad);
        if (!bounds) {
            missing.push(spec.item);
            continue;
        }
        matched.push({item: spec.item, bounds, spec});
    }
    const obstacles = [];
    const obsSelector = [
        ".fld", ".lbl", ".inp", ".chkrow", ".btn", ".tbtn", ".pill", ".create-action",
        ".tab", ".stab", ".head .title", ".nav .ntitle", ".card > .ctitle", ".gtitle",
        ".msg", ".form-status", ".circ", ".more", "table.grid thead", "table.grid tbody > tr:not(.fill)",
        "[data-form-item]",
    ].join(",");
    for (const el of host.querySelectorAll(obsSelector)) {
        const res = measureItem(el);
        if (res.status !== "visible") continue;
        const r = res.rect;
        const x = Math.max(0, Math.round(r.left - hostRect.left));
        const y = Math.max(0, Math.round(r.top - hostRect.top));
        const w = Math.round(Math.min(hostRect.right, r.right) - Math.max(hostRect.left, r.left));
        const h = Math.round(Math.min(hostRect.bottom, r.bottom) - Math.max(hostRect.top, r.top));
        if (w > 2 && h > 2) obstacles.push({x, y, width: w, height: h});
    }
    const cropTargets = [], missingCropItems = [];
    if (Array.isArray(cropItems)) {
        for (const name of cropItems) {
            const {chosen} = resolveSingle(name);
            if (!chosen) {
                missingCropItems.push(name);
                continue;
            }
            const cb = toBounds(chosen.rect, 0);
            if (cb) cropTargets.push(cb);
            else missingCropItems.push(name);
        }
    }
    return {
        matched,
        missing,
        otherPage,
        obstacles,
        cropTargets,
        missingCropItems,
        canvasWidth: Math.max(1, Math.round(hostRect.width)),
        canvasHeight: Math.max(1, Math.round(hostRect.height)),
    };
}
"""


_MEASURE_LAYOUT_JS = """
target => {
    const win = document.querySelector(".win");
    const body = document.querySelector(".win > .body");
    if (!win || !body) return null;
    const winRect = win.getBoundingClientRect();
    const activeSidePbody = document.querySelector(".side-tabs > .pbody");
    let scrollEl = body;
    if (activeSidePbody) {
        const pStyle = getComputedStyle(activeSidePbody);
        if (pStyle.display !== "none" && pStyle.visibility !== "hidden") {
            const pOverflowV = activeSidePbody.scrollHeight - activeSidePbody.clientHeight;
            const bOverflowV = body.scrollHeight - body.clientHeight;
            if (pOverflowV > bOverflowV) scrollEl = activeSidePbody;
        }
    }
    let viewportWidth = Math.round(scrollEl.clientWidth);
    let viewportHeight = Math.round(scrollEl.clientHeight);
    const contentWidth = Math.max(Math.round(scrollEl.scrollWidth), Math.round(body.scrollWidth));
    const contentHeight = Math.max(Math.round(scrollEl.scrollHeight), Math.round(body.scrollHeight));
    const winHorizontalOverflow = win.scrollWidth > win.clientWidth + 1;
    let formVerticalScroll = (scrollEl.scrollHeight > scrollEl.clientHeight + 1)
        || (body.scrollHeight > body.clientHeight + 1);
    const formHorizontalScroll = (scrollEl.scrollWidth > scrollEl.clientWidth + 1)
        || (body.scrollWidth > body.clientWidth + 1)
        || winHorizontalOverflow;

    // Taxi renders sized height as min-height; detect vertical overflow against target window height too.
    const targetH = target && target.windowHeight ? Number(target.windowHeight) : 0;
    let effectiveClipBottom = scrollEl.getBoundingClientRect().bottom;
    if (targetH > 0 && winRect.height > targetH + 1) {
        const chromeHeight = Math.max(0, winRect.height - body.clientHeight);
        const targetBodyHeight = Math.max(0, Math.round(targetH - chromeHeight));
        if (contentHeight > targetBodyHeight + 1) {
            formVerticalScroll = true;
            viewportHeight = targetBodyHeight;
            effectiveClipBottom = Math.min(effectiveClipBottom, body.getBoundingClientRect().top + targetBodyHeight);
        }
    }

    const isVisible = (el) => {
        if (el.closest(".ghost")) return false;
        for (let cur = el; cur && cur !== document.body; cur = cur.parentElement) {
            const st = getComputedStyle(cur);
            if (st.display === "none" || st.visibility === "hidden") return false;
        }
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };

    const tables = [];
    for (const tbox of document.querySelectorAll(".tbox[data-form-item]")) {
        if (!isVisible(tbox)) continue;
        const name = tbox.getAttribute("data-form-item");
        const tbl = tbox.querySelector("table.grid");
        const tboxRect = tbox.getBoundingClientRect();
        const tableScrollW = tbl ? tbl.scrollWidth : tbox.scrollWidth;
        const clientW = tbox.clientWidth;
        const contentW = Math.max(tbox.scrollWidth, tableScrollW);
        const horizontalScroll = contentW > clientW + 1;

        const dataRows = tbl ? [...tbl.querySelectorAll("tbody > tr:not(.fill)")] : [];
        let rowHeight = 0;
        if (dataRows.length > 0) rowHeight = dataRows[0].getBoundingClientRect().height;
        if (!rowHeight || rowHeight < 1) {
            rowHeight = parseFloat(getComputedStyle(tbox).getPropertyValue("--row-h")) || 40;
        }
        const thead = tbl ? tbl.querySelector("thead") : null;
        const theadHeight = thead ? thead.getBoundingClientRect().height : 0;
        const hScrollbar = Math.max(0, tbox.offsetHeight - tbox.clientHeight);
        const clipContainer = tbox.closest(".side-tabs > .pbody") || body;
        const clipRect = clipContainer.getBoundingClientRect();
        const clipBottom = Math.min(clipRect.bottom, effectiveClipBottom);
        const visibleTop = Math.max(tboxRect.top + theadHeight, clipRect.top);
        const visibleBottom = Math.min(tboxRect.bottom - hScrollbar, clipBottom);
        const availableRowsHeight = Math.max(0, visibleBottom - visibleTop);
        const visibleRows = rowHeight > 0 ? Math.floor((availableRowsHeight + 1) / rowHeight) : 0;

        tables.push({
            name,
            horizontalScroll,
            visibleRows,
            renderedRows: dataRows.length,
            clientWidth: Math.round(clientW),
            contentWidth: Math.round(contentW),
            rowHeight: Math.round(rowHeight),
        });
    }

    return {
        windowWidth: Math.round(winRect.width),
        windowHeight: Math.round(winRect.height),
        viewportWidth,
        viewportHeight,
        contentWidth,
        contentHeight,
        formVerticalScroll,
        formHorizontalScroll,
        tables,
    };
}
"""


def shoot(html_path: Path, png_path: Path, scale: int, highlights: list[dict[str, Any]] | None = None,
          highlight_report: dict[str, Any] | None = None,
          layout_report: dict[str, Any] | None = None,
          window_size: tuple[int | None, int | None] | None = None,
          *,
          crop_to_form: bool = False,
          crop_to_items: dict[str, Any] | None = None,
          auto_number: bool = False,
          callout_style: str = "compact",
          callout_arrow: str = "auto",
          callout_palette: str = "single",
          collapse_empty: dict[str, int] | None = None,
          capture_meta: dict[str, Any] | None = None) -> tuple[int, int]:
    """PNG of the window on the page, at `scale` percent. Returns its size in pixels."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as error:
        raise RenderError("Chromium is not available to take the picture: install the extra "
                          "edt-bridge-mcp[web] and run playwright install chromium") from error
    factor = max(50, min(int(scale or 150), 400)) / 100
    target_w, target_h = window_size if window_size else (None, None)
    vp_width = max(1600, (target_w or 0) + 64)
    vp_height = max(1200, (target_h or 0) + 64)
    with sync_playwright() as playwright:
        browser = None
        problems = []
        for options in ({}, {"channel": "msedge"}, {"channel": "chrome"}):
            try:
                browser = playwright.chromium.launch(args=["--no-proxy-server"],
                                                    ignore_default_args=["--hide-scrollbars"], **options)
                break
            except Error as error:
                problems.append(str(error).splitlines()[0])
        if browser is None:
            raise RenderError("no Chromium could be started: " + "; ".join(problems)
                              + ". Run playwright install chromium.")
        try:
            page = browser.new_page(viewport={"width": vp_width, "height": vp_height}, device_scale_factor=factor)
            page.goto(html_path.resolve().as_uri())
            page.evaluate("document.fonts.ready")
            if layout_report is not None:
                measured = page.evaluate(_MEASURE_LAYOUT_JS, {"windowWidth": target_w, "windowHeight": target_h})
                if isinstance(measured, dict):
                    layout_report.update(measured)
            target_selector = ".stage"
            if crop_to_form:
                crop_box = page.evaluate(_MEASURE_CROP_JS)
                if isinstance(crop_box, dict):
                    target_selector = ".win"
                    if capture_meta is not None:
                        capture_meta["screenshotCropped"] = True
                        capture_meta["screenshotCrop"] = crop_box
                elif capture_meta is not None:
                    capture_meta["screenshotCropped"] = False
            window = page.locator(target_selector)

            measured_hi: dict[str, Any] | None = None
            if highlights is not None or crop_to_items is not None:
                outcome = page.evaluate(
                    _MEASURE_STAGE_HIGHLIGHTS_JS,
                    {
                        "specs": highlights or [],
                        "selector": target_selector,
                        "cropItems": crop_to_items["items"] if crop_to_items else None,
                    },
                )
                if isinstance(outcome, dict):
                    measured_hi = outcome

            def _collect_crop_targets(boxes_list: list[dict[str, Any]], explicit_targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
                if crop_to_items is None:
                    return []
                if crop_to_items["items"] is not None:
                    return list(explicit_targets)
                out_rects: list[dict[str, Any]] = []
                for entry in boxes_list:
                    if entry.get("frames"):
                        out_rects.extend(entry["frames"])
                    elif isinstance(entry.get("bounds"), dict):
                        out_rects.append(entry["bounds"])
                return out_rects

            if collapse_empty is not None:
                raw_png = window.screenshot()
                explicit_crop_targets = (measured_hi.get("cropTargets") or []) if measured_hi else []
                boxes_with_targets = list(measured_hi.get("matched") or []) if measured_hi else []
                extra_target_count = len(explicit_crop_targets)
                for tr in explicit_crop_targets:
                    boxes_with_targets.append({"bounds": tr, "_cropTarget": True})
                collapsed = form_highlights.collapse_empty_png(
                    raw_png,
                    collapse_empty,
                    scale_factor=factor,
                    boxes=boxes_with_targets,
                    obstacles=measured_hi.get("obstacles") if measured_hi else [],
                )
                if capture_meta is not None:
                    capture_meta["collapsedBands"] = collapsed["collapsedBands"]
                final_png = collapsed["pngBytes"]
                remapped_all = collapsed["boxes"]
                remapped_hi = remapped_all[:len(remapped_all) - extra_target_count] if extra_target_count else remapped_all
                remapped_crop_targets = [b["bounds"] for b in remapped_all[len(remapped_all) - extra_target_count:]] if extra_target_count else []
                crop_targets = _collect_crop_targets(remapped_hi, remapped_crop_targets)
                focus_box = (
                    form_highlights.compute_crop_box(
                        collapsed["cssWidth"], collapsed["cssHeight"], crop_targets,
                        padding=crop_to_items["padding"],
                    )
                    if crop_targets and crop_to_items is not None
                    else None
                )
                planned: list[dict[str, Any]] = []
                if highlights is not None and measured_hi is not None:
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
                out_px_w, out_px_h = collapsed["width"], collapsed["height"]
                if crop_to_items is not None:
                    crop_box = form_highlights.compute_crop_box(
                        out_css_w, out_css_h, crop_targets, planned,
                        padding=crop_to_items["padding"],
                    )
                    if crop_box is not None:
                        final_png, out_px_w, out_px_h = form_highlights.crop_png_rgb(
                            final_png, crop_box, scale_factor=factor
                        )
                        out_css_w, out_css_h = crop_box["width"], crop_box["height"]
                        planned = form_highlights.shift_planned_items(planned, crop_box["x"], crop_box["y"])
                        if capture_meta is not None:
                            capture_meta["screenshotCropped"] = True
                            capture_meta["screenshotCrop"] = crop_box
                    elif capture_meta is not None and not capture_meta.get("screenshotCropped"):
                        capture_meta["screenshotCropped"] = False
                if planned:
                    final_png = form_highlights.composite_overlay_png(
                        lambda w, h: browser.new_page(
                            viewport={"width": max(1, w), "height": max(1, h)},
                            device_scale_factor=factor,
                        ),
                        final_png,
                        out_css_w,
                        out_css_h,
                        planned,
                    )
                if highlights is not None and measured_hi is not None and highlight_report is not None:
                    highlight_report.update({
                        "matched": form_highlights.build_matched_report(planned),
                        "missing": measured_hi.get("missing") or [],
                        "otherPage": measured_hi.get("otherPage") or [],
                    })
                if crop_to_items is not None and measured_hi is not None and capture_meta is not None:
                    if measured_hi.get("missingCropItems"):
                        capture_meta["missingCropItems"] = measured_hi["missingCropItems"]
                png_path.write_bytes(final_png)
                return out_px_w, out_px_h

            planned = []
            crop_box = None
            if measured_hi is not None:
                canvas_w = measured_hi.get("canvasWidth") or 1
                canvas_h = measured_hi.get("canvasHeight") or 1
                crop_targets = _collect_crop_targets(
                    measured_hi.get("matched") or [],
                    measured_hi.get("cropTargets") or [],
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
                        measured_hi.get("matched") or [],
                        obstacles=measured_hi.get("obstacles") or [],
                        auto_number=auto_number,
                        callout_style=callout_style,
                        callout_arrow=callout_arrow,
                        callout_palette=callout_palette,
                        focus_bounds=focus_box,
                    )
                    if planned:
                        page.evaluate(
                            form_highlights.RENDER_PLANNED_OVERLAY_JS,
                            {"selector": target_selector, "items": planned},
                        )
                if crop_to_items is not None:
                    crop_box = form_highlights.compute_crop_box(
                        canvas_w, canvas_h, crop_targets, planned,
                        padding=crop_to_items["padding"],
                    )
                    if capture_meta is not None and measured_hi.get("missingCropItems"):
                        capture_meta["missingCropItems"] = measured_hi["missingCropItems"]
                if highlights is not None and highlight_report is not None:
                    reported = (
                        form_highlights.shift_planned_items(planned, crop_box["x"], crop_box["y"])
                        if crop_box is not None
                        else planned
                    )
                    highlight_report.update({
                        "matched": form_highlights.build_matched_report(reported),
                        "missing": measured_hi.get("missing") or [],
                        "otherPage": measured_hi.get("otherPage") or [],
                    })
            if crop_box is not None:
                raw_png = window.screenshot()
                cropped_png, out_px_w, out_px_h = form_highlights.crop_png_rgb(
                    raw_png, crop_box, scale_factor=factor
                )
                png_path.write_bytes(cropped_png)
                if capture_meta is not None:
                    capture_meta["screenshotCropped"] = True
                    capture_meta["screenshotCrop"] = crop_box
                return out_px_w, out_px_h
            window.screenshot(path=str(png_path))
            box = window.bounding_box() or {"width": 0, "height": 0}
        finally:
            browser.close()
    return int(round(box["width"] * factor)), int(round(box["height"] * factor))


def run(arguments: dict, bridge: Callable[[str, dict], Any]) -> dict:
    """Draw the form. `bridge(name, args)` calls a bridge tool and returns its JSON-RPC reply."""
    engine = str(arguments.get("engine") or "client").lower()
    if engine not in ENGINES:
        raise RenderError(f"engine must be one of {', '.join(ENGINES)}")
    try:
        callout_style = form_highlights.normalize_callout_style(arguments.get("calloutStyle"))
        callout_arrow = form_highlights.normalize_callout_arrow(arguments.get("calloutArrow"))
        callout_palette = form_highlights.normalize_callout_palette(arguments.get("calloutPalette"))
        highlight_specs = form_highlights.normalize(
            arguments.get("highlights"),
            allow_web_selectors=False,
            palette=callout_palette,
        )
        auto_number = form_highlights.normalize_auto_number(arguments.get("autoNumber"))
        crop_to_items = form_highlights.normalize_crop_to_items(
            arguments.get("cropToItems"), allow_web_selectors=False
        )
        collapse_empty = form_highlights.normalize_collapse_empty(arguments.get("collapseEmpty"))
    except form_highlights.HighlightError as error:
        raise RenderError(str(error)) from error
    if crop_to_items is not None and crop_to_items["items"] is None and not highlight_specs:
        raise RenderError("cropToItems=true requires highlights (or pass an explicit list of item names)")
    raw_crop = arguments.get("cropToForm")
    if raw_crop is not None and not isinstance(raw_crop, bool):
        raise RenderError("cropToForm must be a boolean")
    crop_to_form = raw_crop is True
    default_interface = (os.environ.get(ENV_INTERFACE) or "").strip()
    if engine == "edt":
        if highlight_specs is not None:
            raise RenderError("highlights are only supported with engine \"client\"")
        if auto_number:
            raise RenderError("autoNumber is only supported with engine \"client\"")
        if callout_style != "compact":
            raise RenderError("calloutStyle is only supported with engine \"client\"")
        if callout_arrow != "auto":
            raise RenderError("calloutArrow is only supported with engine \"client\"")
        if callout_palette != "single":
            raise RenderError("calloutPalette is only supported with engine \"client\"")
        if crop_to_form:
            raise RenderError("cropToForm is only supported with engine \"client\"")
        if crop_to_items is not None:
            raise RenderError("cropToItems is only supported with engine \"client\"")
        if collapse_empty is not None:
            raise RenderError("collapseEmpty is only supported with engine \"client\"")
        if arguments.get("screen") is not None:
            raise RenderError("screen is only supported with engine \"client\"")
        forwarded = {k: v for k, v in arguments.items() if k in _BRIDGE_ARGUMENTS}
        effective_interface = arguments.get("interface") or default_interface
        if effective_interface and not forwarded.get("variant"):
            forwarded["variant"] = "TAXI" if form_view.normalize_interface(effective_interface) == "taxi" else "VERSION8_5"
        return _bridge_json(bridge(NAME, forwarded))
    fqn = arguments.get("formFqn") or arguments.get("fqn")
    project = arguments.get("projectName")
    if not project or not fqn:
        raise RenderError("projectName and formFqn are required")
    interface = form_view.normalize_interface(
        arguments.get("interface") or arguments.get("variant") or default_interface or "v85"
    )
    theme = str(arguments.get("theme") or "light").lower()
    theme = "dark" if "dark" in theme else "light" if "light" in theme else theme
    density = str(arguments.get("density") or "auto").lower()
    if density not in ("auto", "normal", "compact"):
        raise RenderError("density must be auto, normal or compact")
    data = arguments.get("data")
    if data is not None and not isinstance(data, dict):
        raise RenderError("data must be an object: {title, values, tables, hidden, shown, disabled, pageTitles, statuses, messages}")
    if interface == "taxi" and theme == "dark":
        raise RenderError("the platform has no dark theme for Taxi: use theme light, or interface v85")
    page = arguments.get("page")
    out = Path(arguments.get("outPath") or _default_path(str(fqn), interface, theme, page))
    if not out.is_absolute():
        raise RenderError("outPath must be an absolute path")
    model = _bridge_json(bridge(NAME, {
        "projectName": project, "formFqn": fqn, "engine": "model",
        "variant": "TAXI" if interface == "taxi" else "VERSION8_5",
        "theme": "DARK" if theme == "dark" else "LIGHT",
        "outPath": str(out.with_suffix(".edt.png")),
    }))
    if not model.get("ok") or not isinstance(model.get("layModel"), dict):
        raise RenderError(model.get("message") or "the bridge returned no layout of the form - update the plugin "
                          "in EDT to a version with engine \"model\"")
    warnings = []
    try:
        assets = client_assets.load(arguments.get("platformPath"))
    except client_assets.AssetError as error:
        assets = form_view.Assets()
        warnings.append(f"the web client icons and fonts were not found ({error}); drawn with system fonts "
                        "and plain marks")
    assets = replace(assets, project_picture=cache(
        lambda name: _project_picture(bridge, project, name, interface=interface, theme=theme)))
    screen_raw = arguments.get("screen")
    screen_label: str | None = None
    screen_size: tuple[int, int] | None = None
    effective_width = arguments.get("width")
    effective_height = arguments.get("height")
    if screen_raw is not None:
        try:
            screen_label, screen_size, (screen_win_w, screen_win_h) = form_view.resolve_screen(screen_raw, interface)
        except ValueError as error:
            raise RenderError(str(error)) from error
        if effective_width is None:
            effective_width = screen_win_w
        if effective_height is None:
            effective_height = screen_win_h
    drawing = form_view.build(model["layModel"], interface=interface, theme=theme, page=page, data=data,
                              assets=assets, density=None if density == "auto" else density,
                              width=effective_width, height=effective_height)
    html_path = out.with_suffix(".html")
    out.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(drawing.html, encoding="utf-8", newline="")
    try:
        os.remove(out.with_suffix(".edt.png"))
    except OSError:
        pass
    scale = int(arguments.get("scale") or 150)
    highlight_report: dict[str, Any] = {}
    layout_report: dict[str, Any] = {}
    capture_meta: dict[str, Any] = {}
    shoot_kwargs: dict[str, Any] = {"layout_report": layout_report}
    if highlight_specs is not None:
        shoot_kwargs["highlights"] = highlight_specs
        shoot_kwargs["highlight_report"] = highlight_report
    if effective_width is not None or effective_height is not None:
        shoot_kwargs["window_size"] = (effective_width, effective_height)
    if crop_to_form:
        shoot_kwargs["crop_to_form"] = True
        shoot_kwargs["capture_meta"] = capture_meta
    if crop_to_items is not None:
        shoot_kwargs["crop_to_items"] = crop_to_items
        shoot_kwargs["capture_meta"] = capture_meta
    if auto_number:
        shoot_kwargs["auto_number"] = True
    if callout_style != "compact":
        shoot_kwargs["callout_style"] = callout_style
    if callout_arrow != "auto":
        shoot_kwargs["callout_arrow"] = callout_arrow
    if callout_palette != "single":
        shoot_kwargs["callout_palette"] = callout_palette
    if collapse_empty is not None:
        shoot_kwargs["collapse_empty"] = collapse_empty
        shoot_kwargs["capture_meta"] = capture_meta
    try:
        width, height = shoot(html_path, out, scale, **shoot_kwargs)
    except TypeError as error:
        # Support monkeypatched shoot(html_path, out, scale) in unit tests without swallowing internal TypeErrors.
        if "unexpected keyword argument" not in str(error):
            raise
        if highlight_specs is None:
            width, height = shoot(html_path, out, scale)
        else:
            width, height = shoot(html_path, out, scale, highlights=highlight_specs, highlight_report=highlight_report)
    report = {
        "ok": True, "formFqn": fqn, "engine": "client", "interface": interface, "theme": theme,
        "density": drawing.density, "page": drawing.page, "pages": drawing.pages, "title": drawing.title,
        "pngPath": str(out), "htmlPath": str(html_path), "width": width, "height": height, "scale": scale,
        "assets": assets.source,
    }
    if (crop_to_form or crop_to_items is not None) and "screenshotCropped" in capture_meta:
        report["screenshotCropped"] = capture_meta["screenshotCropped"]
        if "screenshotCrop" in capture_meta:
            report["screenshotCrop"] = capture_meta["screenshotCrop"]
    if capture_meta.get("missingCropItems"):
        warnings.append("cropToItems elements not found on the drawn page: " + ", ".join(capture_meta["missingCropItems"]))
    if collapse_empty is not None and "collapsedBands" in capture_meta:
        report["collapsedBands"] = capture_meta["collapsedBands"]
    if layout_report:
        if screen_label is not None and screen_size is not None:
            layout_report["screen"] = screen_label
            layout_report["screenWidth"] = screen_size[0]
            layout_report["screenHeight"] = screen_size[1]
        report["layout"] = layout_report
    if highlight_specs is not None:
        summary, highlight_warnings = form_highlights.summarize(highlight_report)
        report["highlights"] = summary
        warnings += highlight_warnings
    warnings += code_notes(_module_source(bridge, project, str(fqn)))
    if drawing.warnings or warnings:
        report["warnings"] = warnings + drawing.warnings
    return report
