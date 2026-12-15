"""Shared highlight normalization, validation, callout layout, empty-band collapse and overlay rendering.

Used by both ``form_render`` (rendered client HTML in Chromium) and ``native_web``
(live 1C web client DOM in Chromium).
"""
from __future__ import annotations

import base64
import json
import re
from typing import Any, Callable

from ._png_collapse import (
    DEFAULT_COLLAPSE_EMPTY,
    break_strip_height,
    collapse_empty_png,
    decode_png_rgb,
    detect_empty_bands,
    draw_wavy_break_strip,
    encode_png_rgb,
    remap_rect,
    remap_y,
)

__all__ = [
    "DEFAULT_COLOR",
    "DEFAULT_PADDING",
    "MAX_PADDING",
    "LABEL_POSITIONS",
    "DEFAULT_COLLAPSE_EMPTY",
    "HighlightError",
    "validate_color",
    "normalize",
    "normalize_auto_number",
    "normalize_collapse_empty",
    "schema",
    "auto_number_schema",
    "collapse_empty_schema",
    "estimate_pill_size",
    "layout_callouts",
    "summarize",
    "OVERLAY_HELPER_JS",
    "RENDER_PLANNED_OVERLAY_JS",
    "composite_overlay_png",
    "break_strip_height",
    "collapse_empty_png",
    "decode_png_rgb",
    "detect_empty_bands",
    "draw_wavy_break_strip",
    "encode_png_rgb",
    "remap_rect",
    "remap_y",
]

DEFAULT_COLOR = "#E53935"
DEFAULT_PADDING = 4
MAX_PADDING = 64
MAX_NUMBER_LEN = 16

LABEL_POSITIONS: tuple[str, ...] = (
    "auto",
    "top-left",
    "top-right",
    "bottom-left",
    "bottom-right",
    "top",
    "bottom",
    "left",
    "right",
    "inside-top-left",
    "inside-top-right",
    "inside-bottom-left",
    "inside-bottom-right",
)
_LABEL_POSITION_SET = frozenset(LABEL_POSITIONS)

_HEX_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_RGB_COLOR = re.compile(
    r"^rgba?\(\s*(?:[01]?\d\d?|2[0-4]\d|25[0-5])\s*,\s*(?:[01]?\d\d?|2[0-4]\d|25[0-5])\s*,"
    r"\s*(?:[01]?\d\d?|2[0-4]\d|25[0-5])(?:\s*,\s*(?:0|1|0?\.\d+))?\s*\)$"
)
# Standard CSS Level 4 named colors.
_NAMED_COLORS = frozenset({
    "aliceblue", "antiquewhite", "aqua", "aquamarine", "azure", "beige", "bisque", "black",
    "blanchedalmond", "blue", "blueviolet", "brown", "burlywood", "cadetblue", "chartreuse",
    "chocolate", "coral", "cornflowerblue", "cornsilk", "crimson", "cyan", "darkblue", "darkcyan",
    "darkgoldenrod", "darkgray", "darkgreen", "darkgrey", "darkkhaki", "darkmagenta",
    "darkolivegreen", "darkorange", "darkorchid", "darkred", "darksalmon", "darkseagreen",
    "darkslateblue", "darkslategray", "darkslategrey", "darkturquoise", "darkviolet", "deeppink",
    "deepskyblue", "dimgray", "dimgrey", "dodgerblue", "firebrick", "floralwhite", "forestgreen",
    "fuchsia", "gainsboro", "ghostwhite", "gold", "goldenrod", "gray", "green", "greenyellow",
    "grey", "honeydew", "hotpink", "indianred", "indigo", "ivory", "khaki", "lavender",
    "lavenderblush", "lawngreen", "lemonchiffon", "lightblue", "lightcoral", "lightcyan",
    "lightgoldenrodyellow", "lightgray", "lightgreen", "lightgrey", "lightpink", "lightsalmon",
    "lightseagreen", "lightskyblue", "lightslategray", "lightslategrey", "lightsteelblue",
    "lightyellow", "lime", "limegreen", "linen", "magenta", "maroon", "mediumaquamarine",
    "mediumblue", "mediumorchid", "mediumpurple", "mediumseagreen", "mediumslateblue",
    "mediumspringgreen", "mediumturquoise", "mediumvioletred", "midnightblue", "mintcream",
    "mistyrose", "moccasin", "navajowhite", "navy", "oldlace", "olive", "olivedrab", "orange",
    "orangered", "orchid", "palegoldenrod", "palegreen", "paleturquoise", "palevioletred",
    "papayawhip", "peachpuff", "peru", "pink", "plum", "powderblue", "purple", "rebeccapurple",
    "red", "rosybrown", "royalblue", "saddlebrown", "salmon", "sandybrown", "seagreen", "seashell",
    "sienna", "silver", "skyblue", "slateblue", "slategray", "slategrey", "snow", "springgreen",
    "steelblue", "tan", "teal", "thistle", "tomato", "turquoise", "violet", "wheat", "white",
    "whitesmoke", "yellow", "yellowgreen",
})

_BASE_ALLOWED_KEYS = frozenset({"item", "items", "color", "label", "padding", "number", "labelPosition"})
_WEB_ALLOWED_KEYS = _BASE_ALLOWED_KEYS | frozenset({"text", "row"})
_GROUP_MEMBER_WEB_KEYS = frozenset({"item", "text", "row"})
_COLLAPSE_KEYS = frozenset(DEFAULT_COLLAPSE_EMPTY)


class HighlightError(ValueError):
    """Raised when ``highlights``, ``autoNumber`` or ``collapseEmpty`` has an invalid shape or value."""


def validate_color(value: Any, index: int) -> str:
    """Validate and return a safe CSS color string."""
    if not isinstance(value, str):
        raise HighlightError(f"highlights[{index}].color must be a string")
    color = value.strip()
    if not color:
        raise HighlightError(f"highlights[{index}].color must not be empty")
    if _HEX_COLOR.fullmatch(color) or _RGB_COLOR.fullmatch(color) or color.lower() in _NAMED_COLORS:
        return color
    raise HighlightError(
        f"highlights[{index}].color is not a valid CSS color ({value!r}): "
        "use hex (#RGB, #RRGGBB, #RRGGBBAA), rgb()/rgba() or a standard CSS color name"
    )


def _validate_number(value: Any, index: int) -> int | str:
    if type(value) is int:
        if value < 1:
            raise HighlightError(f"highlights[{index}].number must be a positive integer or non-empty string")
        return value
    if isinstance(value, str):
        trimmed = value.strip()
        if not trimmed or len(trimmed) > MAX_NUMBER_LEN:
            raise HighlightError(
                f"highlights[{index}].number must be a non-empty string up to {MAX_NUMBER_LEN} characters"
            )
        return trimmed
    raise HighlightError(f"highlights[{index}].number must be a positive integer or non-empty string")


def _validate_row(value: Any, label: str) -> int | str:
    if type(value) is int:
        if value < 0:
            raise HighlightError(f"{label} must be a non-negative row index or non-empty row text")
        return value
    if isinstance(value, str):
        trimmed = value.strip()
        if not trimmed:
            raise HighlightError(f"{label} must be a non-negative row index or non-empty row text")
        return trimmed
    raise HighlightError(f"{label} must be a non-negative row index or non-empty row text")


def _normalize_group_items(raw_items: Any, index: int, *, allow_web_selectors: bool) -> list[Any]:
    if not isinstance(raw_items, list) or not raw_items:
        raise HighlightError(f"highlights[{index}].items must be a non-empty list")
    cleaned: list[Any] = []
    for pos, member in enumerate(raw_items):
        if isinstance(member, str):
            name = member.strip()
            if not name:
                raise HighlightError(f"highlights[{index}].items[{pos}] must be a non-empty string")
            cleaned.append(name)
            continue
        if allow_web_selectors and isinstance(member, dict):
            unknown = set(member) - _GROUP_MEMBER_WEB_KEYS
            if unknown:
                raise HighlightError(
                    f"highlights[{index}].items[{pos}] has unknown keys: {', '.join(sorted(unknown))}"
                )
            sub: dict[str, Any] = {}
            if member.get("item") is not None:
                if not isinstance(member["item"], str) or not member["item"].strip():
                    raise HighlightError(f"highlights[{index}].items[{pos}].item must be a non-empty string")
                sub["item"] = member["item"].strip()
            if member.get("text") is not None:
                if not isinstance(member["text"], str) or not member["text"].strip():
                    raise HighlightError(f"highlights[{index}].items[{pos}].text must be a non-empty string")
                sub["text"] = member["text"].strip()
            if member.get("row") is not None:
                sub["row"] = _validate_row(member["row"], f"highlights[{index}].items[{pos}].row")
            if "text" in sub and "row" in sub:
                raise HighlightError(
                    f"highlights[{index}].items[{pos}] cannot specify both text and row"
                )
            if not sub:
                raise HighlightError(
                    f"highlights[{index}].items[{pos}] must specify at least one of item, text or row"
                )
            cleaned.append(sub)
            continue
        expected = "a non-empty string or {item, text, row} object" if allow_web_selectors else "a non-empty string"
        raise HighlightError(f"highlights[{index}].items[{pos}] must be {expected}")
    return cleaned


def normalize(raw: Any, *, allow_web_selectors: bool = False) -> list[dict[str, Any]] | None:
    """Normalize ``highlights`` input into validated highlight specification dicts."""
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise HighlightError(
            "highlights must be a list of item names or highlight objects"
        )
    allowed_keys = _WEB_ALLOWED_KEYS if allow_web_selectors else _BASE_ALLOWED_KEYS
    normalized: list[dict[str, Any]] = []
    for index, entry in enumerate(raw):
        if isinstance(entry, str):
            item = entry.strip()
            if not item:
                raise HighlightError(f"highlights[{index}] must be a non-empty item name")
            normalized.append({
                "item": item,
                "color": DEFAULT_COLOR,
                "label": None,
                "padding": DEFAULT_PADDING,
            })
            continue
        if isinstance(entry, dict):
            unknown = set(entry) - allowed_keys
            if unknown:
                if not allow_web_selectors and (unknown & {"text", "row"}):
                    raise HighlightError(
                        f"highlights[{index}]: text and row selectors are only supported in edt_test_form "
                        "with webClient=true"
                    )
                raise HighlightError(
                    f"highlights[{index}] has unknown keys: {', '.join(sorted(unknown))}"
                )
            has_item = "item" in entry and entry["item"] is not None
            has_items = "items" in entry and entry["items"] is not None
            has_text = "text" in entry and entry["text"] is not None
            has_row = "row" in entry and entry["row"] is not None

            if has_item and has_items:
                raise HighlightError(f"highlights[{index}] cannot specify both item and items")
            if has_items and (has_text or has_row):
                raise HighlightError(
                    f"highlights[{index}] cannot combine items with text or row (put selectors inside items[])"
                )
            if has_text and has_row:
                raise HighlightError(f"highlights[{index}] cannot specify both text and row")
            if not (has_item or has_items or has_text or has_row):
                if "item" in entry:
                    raise HighlightError(f"highlights[{index}].item must be a non-empty string")
                if allow_web_selectors:
                    raise HighlightError(
                        f"highlights[{index}] must specify item, items, text or row"
                    )
                raise HighlightError(f"highlights[{index}] must specify item or items")

            spec: dict[str, Any] = {}
            if has_item:
                raw_item = entry["item"]
                if not isinstance(raw_item, str) or not raw_item.strip():
                    raise HighlightError(f"highlights[{index}].item must be a non-empty string")
                spec["item"] = raw_item.strip()
            if has_items:
                spec["items"] = _normalize_group_items(
                    entry["items"], index, allow_web_selectors=allow_web_selectors
                )
            if has_text:
                raw_text = entry["text"]
                if not isinstance(raw_text, str) or not raw_text.strip():
                    raise HighlightError(f"highlights[{index}].text must be a non-empty string")
                spec["text"] = raw_text.strip()
            if has_row:
                spec["row"] = _validate_row(entry["row"], f"highlights[{index}].row")

            raw_color = entry.get("color")
            spec["color"] = DEFAULT_COLOR if raw_color is None else validate_color(raw_color, index)

            raw_label = entry.get("label")
            if raw_label is None:
                spec["label"] = None
            elif isinstance(raw_label, str):
                spec["label"] = raw_label.strip() or None
            else:
                raise HighlightError(f"highlights[{index}].label must be a string")

            raw_padding = entry.get("padding")
            if raw_padding is None:
                spec["padding"] = DEFAULT_PADDING
            elif type(raw_padding) is not int or not (0 <= raw_padding <= MAX_PADDING):
                raise HighlightError(
                    f"highlights[{index}].padding must be an integer between 0 and {MAX_PADDING}"
                )
            else:
                spec["padding"] = raw_padding

            if entry.get("number") is not None:
                spec["number"] = _validate_number(entry["number"], index)

            if entry.get("labelPosition") is not None:
                raw_pos = entry["labelPosition"]
                if not isinstance(raw_pos, str) or raw_pos.strip().lower() not in _LABEL_POSITION_SET:
                    raise HighlightError(
                        f"highlights[{index}].labelPosition must be one of: {', '.join(LABEL_POSITIONS)}"
                    )
                spec["labelPosition"] = raw_pos.strip().lower()

            normalized.append(spec)
            continue
        raise HighlightError(
            f"highlights[{index}] must be an item name string or a highlight object"
        )
    return normalized


def normalize_auto_number(raw: Any) -> bool:
    """Validate ``autoNumber`` (default False)."""
    if raw is None:
        return False
    if isinstance(raw, bool):
        return raw
    raise HighlightError("autoNumber must be a boolean")


def normalize_collapse_empty(raw: Any) -> dict[str, int] | None:
    """Validate ``collapseEmpty`` (bool or settings object) into a config dict or None."""
    if raw is None or raw is False:
        return None
    if raw is True:
        return dict(DEFAULT_COLLAPSE_EMPTY)
    if not isinstance(raw, dict):
        raise HighlightError(
            "collapseEmpty must be a boolean or an object "
            "{minHeight, keepTop, keepBottom, tolerance, maxBands}"
        )
    unknown = set(raw) - _COLLAPSE_KEYS
    if unknown:
        raise HighlightError(f"collapseEmpty has unknown keys: {', '.join(sorted(unknown))}")
    bounds = {
        "minHeight": (24, 2000),
        "keepTop": (0, 400),
        "keepBottom": (0, 400),
        "tolerance": (0, 40),
        "maxBands": (1, 10),
    }
    cfg = dict(DEFAULT_COLLAPSE_EMPTY)
    for key, (lo, hi) in bounds.items():
        val = raw.get(key)
        if val is None:
            continue
        if type(val) is not int or not (lo <= val <= hi):
            raise HighlightError(f"collapseEmpty.{key} must be an integer between {lo} and {hi}")
        cfg[key] = val
    return cfg


def schema(description: str | None = None, *, allow_web_selectors: bool = False) -> dict[str, Any]:
    """JSON schema for the ``highlights`` parameter."""
    item_props: dict[str, Any] = {
        "item": {"type": "string", "description": "Form item name (or table name when combined with row)"},
        "items": {
            "type": "array",
            "minItems": 1,
            "items": (
                {
                    "oneOf": [
                        {"type": "string"},
                        {
                            "type": "object",
                            "properties": {
                                "item": {"type": "string"},
                                "text": {"type": "string"},
                                "row": {"oneOf": [{"type": "integer", "minimum": 0}, {"type": "string"}]},
                            },
                            "additionalProperties": False,
                        },
                    ]
                }
                if allow_web_selectors
                else {"type": "string"}
            ),
            "description": "List of form items to enclose in a single group frame",
        },
        "color": {"type": "string", "description": "CSS border and badge color (default #E53935)"},
        "label": {"type": "string", "description": "Optional callout caption on the frame"},
        "number": {
            "oneOf": [{"type": "integer", "minimum": 1}, {"type": "string"}],
            "description": "Explicit callout number (integer >= 1 or short string) for a two-part badge",
        },
        "labelPosition": {
            "type": "string",
            "enum": list(LABEL_POSITIONS),
            "description": "Callout placement relative to the frame (default auto: avoids overlaps and edges)",
        },
        "padding": {
            "type": "integer",
            "minimum": 0,
            "maximum": MAX_PADDING,
            "description": "Padding around the element in CSS px (default 4)",
        },
    }
    if allow_web_selectors:
        item_props["text"] = {
            "type": "string",
            "description": "Visible caption of a tab, button, section switch or radio/tumbler option",
        }
        item_props["row"] = {
            "oneOf": [{"type": "integer", "minimum": 0}, {"type": "string"}],
            "description": "Table row by 0-based visible index or visible row text (with optional table item)",
        }
        default_desc = (
            "Highlight form elements on the screenshot with non-shifting rectangular frames and optional "
            "numbered callouts. Each entry is an item name (\"ItemName\") or an object "
            "{\"item\"?: name, \"items\"?: [...], \"text\"?: caption, \"row\"?: index|text, "
            "\"color\"?: \"#E53935\", \"label\"?: text, \"number\"?: 1, \"labelPosition\"?: \"auto\", "
            "\"padding\"?: 4}."
        )
    else:
        default_desc = (
            "Highlight form elements on the PNG with non-shifting rectangular frames and optional "
            "numbered callouts. Each entry is an item name (\"ItemName\") or an object "
            "{\"item\"?: name, \"items\"?: [...], \"color\"?: \"#E53935\", \"label\"?: text, "
            "\"number\"?: 1, \"labelPosition\"?: \"auto\", \"padding\"?: 4}."
        )
    return {
        "type": "array",
        "description": description or default_desc,
        "items": {
            "oneOf": [
                {"type": "string"},
                {
                    "type": "object",
                    "properties": item_props,
                    "additionalProperties": False,
                },
            ],
        },
    }


def auto_number_schema() -> dict[str, Any]:
    """JSON schema for the ``autoNumber`` parameter."""
    return {
        "type": "boolean",
        "description": (
            "Automatically assign sequential numbers 1..N to matched highlights without an explicit number, "
            "drawing numbered two-part callout pills and returning assigned numbers in highlights.matched[].number "
            "(default false)"
        ),
    }


def collapse_empty_schema() -> dict[str, Any]:
    """JSON schema for the ``collapseEmpty`` parameter."""
    return {
        "oneOf": [
            {"type": "boolean"},
            {
                "type": "object",
                "properties": {
                    "minHeight": {
                        "type": "integer",
                        "minimum": 24,
                        "maximum": 2000,
                        "description": "Minimum height of an empty vertical band in CSS px before collapsing (default 80)",
                    },
                    "keepTop": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 400,
                        "description": "Empty margin kept above the break line in CSS px (default 16)",
                    },
                    "keepBottom": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 400,
                        "description": "Empty margin kept below the break line in CSS px (default 16)",
                    },
                    "tolerance": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 40,
                        "description": "RGB channel tolerance for uniform scanlines (default 6)",
                    },
                    "maxBands": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 10,
                        "description": "Maximum number of empty vertical bands to collapse (default 4)",
                    },
                },
                "additionalProperties": False,
            },
        ],
        "description": (
            "Collapse tall homogeneous empty vertical areas (empty table rows, blank multiline fields, "
            "empty window space) into a double wavy break line and recalculate highlight coordinates "
            "before drawing frames and callouts (default false)"
        ),
    }


def estimate_pill_size(number: int | str | None, label: str | None) -> tuple[int, int] | None:
    """Estimate callout pill ``(width, height)`` in CSS pixels matching the rendered badge metrics."""
    has_num = number is not None and str(number).strip() != ""
    has_lbl = bool(label and label.strip())
    if not has_num and not has_lbl:
        return None

    def _text_width(text: str) -> int:
        total = 0.0
        for ch in text:
            if ch in " ilI1.,:;!'|()[]":
                total += 4.4
            elif ch in "mwMWЖШЩЮФЫжшщюфы":
                total += 9.4
            elif ch.isupper() or ord(ch) > 127:
                total += 7.6
            else:
                total += 6.8
        return int(round(total))

    if has_num and has_lbl:
        num_text = str(number).strip()
        num_w = max(24, 12 + len(num_text) * 8)
        lbl_w = _text_width(label.strip()) + 18
        return num_w + lbl_w + 4, 24
    if has_num:
        num_text = str(number).strip()
        num_w = max(24, 12 + len(num_text) * 8)
        return num_w, 24
    lbl_w = _text_width(label.strip()) + 16
    return lbl_w, 22


def _rect_intersection_area(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> int:
    x0 = a[0] if a[0] > b[0] else b[0]
    y0 = a[1] if a[1] > b[1] else b[1]
    x1 = a[2] if a[2] < b[2] else b[2]
    y1 = a[3] if a[3] < b[3] else b[3]
    if x1 <= x0 or y1 <= y0:
        return 0
    return (x1 - x0) * (y1 - y0)


def _expand(rect: tuple[int, int, int, int], pad: int) -> tuple[int, int, int, int]:
    return (rect[0] - pad, rect[1] - pad, rect[2] + pad, rect[3] + pad)


def _to_xyxy(box: dict[str, Any]) -> tuple[int, int, int, int]:
    x = int(round(box["x"]))
    y = int(round(box["y"]))
    w = max(1, int(round(box["width"])))
    h = max(1, int(round(box["height"])))
    return (x, y, x + w, y + h)


def _position_origin(
    pos: str,
    frame: tuple[int, int, int, int],
    pw: int,
    ph: int,
    gap: int = 5,
    inset: int = 4,
) -> tuple[int, int]:
    fx0, fy0, fx1, fy1 = frame
    fw = fx1 - fx0
    fh = fy1 - fy0
    if pos == "top-left":
        return fx0, fy0 - ph - gap
    if pos == "top-right":
        return fx1 - pw, fy0 - ph - gap
    if pos == "top":
        return fx0 + (fw - pw) // 2, fy0 - ph - gap
    if pos == "bottom-left":
        return fx0, fy1 + gap
    if pos == "bottom-right":
        return fx1 - pw, fy1 + gap
    if pos == "bottom":
        return fx0 + (fw - pw) // 2, fy1 + gap
    if pos == "right":
        return fx1 + gap, fy0 + (fh - ph) // 2
    if pos == "right-top":
        return fx1 + gap, fy0
    if pos == "right-bottom":
        return fx1 + gap, fy1 - ph
    if pos == "left":
        return fx0 - pw - gap, fy0 + (fh - ph) // 2
    if pos == "left-top":
        return fx0 - pw - gap, fy0
    if pos == "left-bottom":
        return fx0 - pw - gap, fy1 - ph
    if pos == "inside-top-left":
        return fx0 + inset, fy0 + inset
    if pos == "inside-top-right":
        return fx1 - pw - inset, fy0 + inset
    if pos == "inside-bottom-left":
        return fx0 + inset, fy1 - ph - inset
    if pos == "inside-bottom-right":
        return fx1 - pw - inset, fy1 - ph - inset
    return fx0, fy0 - ph - gap


def _clamp_in_canvas(x: int, y: int, pw: int, ph: int, cw: int, ch: int, margin: int = 2) -> tuple[int, int]:
    max_x = max(margin, cw - pw - margin)
    max_y = max(margin, ch - ph - margin)
    return max(margin, min(max_x, x)), max(margin, min(max_y, y))


def _dist_to_frame(cand: tuple[int, int, int, int], frame: tuple[int, int, int, int]) -> float:
    dx = max(0, frame[0] - cand[2], cand[0] - frame[2])
    dy = max(0, frame[1] - cand[3], cand[1] - frame[3])
    return float(dx + dy)


def layout_callouts(
    canvas_width: int,
    canvas_height: int,
    entries: list[dict[str, Any]],
    *,
    obstacles: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    break_strips: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    auto_number: bool = False,
) -> list[dict[str, Any]]:
    """Assign callout numbers and compute non-overlapping pill placements for matched highlights.

    Each entry in ``entries`` must have ``bounds`` (``{x, y, width, height}``) and ``spec``
    (normalized highlight spec dict, or inline ``color``, ``label``, ``number``, ``labelPosition``).
    Returns a list of planned dicts (same order as ``entries``), each carrying ``bounds``,
    ``color``, ``label``, ``number`` (when present), and ``pill`` (``{x, y, width, height, position}``
    or ``None``).
    """
    cw = max(1, int(round(canvas_width)))
    ch = max(1, int(round(canvas_height)))
    canvas_area = cw * ch

    # 1. Resolve effective numbers (explicit numbers kept; autoNumber fills sequential 1..N).
    used_explicit_ints = {
        (e.get("spec") or e).get("number")
        for e in entries
        if type((e.get("spec") or e).get("number")) is int
    }
    next_auto = 1
    planned: list[dict[str, Any]] = []
    frames: list[tuple[int, int, int, int]] = []
    for entry in entries:
        spec = entry.get("spec") if isinstance(entry.get("spec"), dict) else entry
        bounds = {
            "x": int(round(entry["bounds"]["x"])),
            "y": int(round(entry["bounds"]["y"])),
            "width": max(1, int(round(entry["bounds"]["width"]))),
            "height": max(1, int(round(entry["bounds"]["height"]))),
        }
        num = spec.get("number")
        if num is None and auto_number:
            while next_auto in used_explicit_ints:
                next_auto += 1
            num = next_auto
            used_explicit_ints.add(num)
            next_auto += 1
        label = spec.get("label")
        color = spec.get("color") or DEFAULT_COLOR
        req_pos = spec.get("labelPosition") or "auto"
        planned_item = {
            "bounds": bounds,
            "color": color,
            "label": label,
            "number": num,
            "requestedPosition": req_pos,
            "pill": None,
        }
        # Preserve identifying metadata for report assembly.
        for key in ("item", "items", "missingItems", "text", "row"):
            if key in entry:
                planned_item[key] = entry[key]
        planned.append(planned_item)
        frames.append(_to_xyxy(bounds))

    # Filter out huge backdrop/wrapper containers from DOM obstacles so only real UI controls block pills.
    dom_obs: list[tuple[int, int, int, int]] = []
    for obs in obstacles:
        r = _to_xyxy(obs)
        area = (r[2] - r[0]) * (r[3] - r[1])
        if area <= 0 or area > canvas_area * 0.45:
            continue
        dom_obs.append(r)

    break_obs = [_to_xyxy(b) for b in break_strips if b.get("width", 0) > 0 and b.get("height", 0) > 0]
    placed_pills: list[tuple[int, int, int, int]] = []
    margin = 2

    # Place explicit positions first so auto callouts dodge them.
    order = sorted(
        range(len(planned)),
        key=lambda idx: (0 if planned[idx]["requestedPosition"] != "auto" else 1, idx),
    )

    for idx in order:
        item = planned[idx]
        size = estimate_pill_size(item["number"], item["label"])
        if size is None:
            continue
        pw, ph = size
        frame = frames[idx]
        req_pos = item["requestedPosition"]

        if req_pos != "auto":
            ox, oy = _position_origin(req_pos, frame, pw, ph)
            cx, cy = _clamp_in_canvas(ox, oy, pw, ph, cw, ch, margin=margin)
            rect = (cx, cy, cx + pw, cy + ph)
            placed_pills.append(rect)
            item["pill"] = {"x": cx, "y": cy, "width": pw, "height": ph, "position": req_pos}
            continue

        # Build rich candidate list: primary outside slots -> slid outside -> inside corners -> outer ring.
        candidates: list[tuple[str, int, int, bool, float]] = []
        primary_outside = (
            "top-left", "top-right", "right-top", "bottom-left", "bottom-right",
            "left-top", "top", "bottom", "right", "left", "right-bottom", "left-bottom",
        )
        for rank, slot in enumerate(primary_outside):
            ox, oy = _position_origin(slot, frame, pw, ph)
            candidates.append((slot, ox, oy, False, float(rank)))
            # Clamped version if slightly overhanging canvas edge on x or y
            clx, cly = _clamp_in_canvas(ox, oy, pw, ph, cw, ch, margin=margin)
            if (clx, cly) != (ox, oy):
                candidates.append((slot, clx, cly, False, float(rank) + 3.0))

        # Horizontal slides along top & bottom edges and vertical slides along right & left edges.
        fx0, fy0, fx1, fy1 = frame
        step_x = max(24, pw // 2)
        for dy_tag, y_edge in (("top", fy0 - ph - 5), ("bottom", fy1 + 5)):
            if margin <= y_edge <= ch - ph - margin:
                for shift in (-step_x, step_x, -2 * step_x, 2 * step_x):
                    for base_x in (fx0, fx1 - pw):
                        sx = max(margin, min(max(margin, cw - pw - margin), base_x + shift))
                        candidates.append((dy_tag, sx, y_edge, False, 24.0))
        step_y = max(20, ph + 4)
        for dx_tag, x_edge in (("right", fx1 + 5), ("left", fx0 - pw - 5)):
            if margin <= x_edge <= cw - pw - margin:
                for shift in (-step_y, step_y, -2 * step_y, 2 * step_y):
                    sy = max(margin, min(max(margin, ch - ph - margin), fy0 + shift))
                    candidates.append((dx_tag, x_edge, sy, False, 26.0))

        # Secondary outer ring (one pill-height further out) for tightly packed control rows.
        for rank, slot in enumerate(("top-left", "top-right", "bottom-left", "bottom-right", "right-top", "left-top")):
            ox, oy = _position_origin(slot, frame, pw, ph, gap=ph + 12)
            clx, cly = _clamp_in_canvas(ox, oy, pw, ph, cw, ch, margin=margin)
            candidates.append((slot, clx, cly, False, 48.0 + rank))

        # Inside corners as fallback (especially for large frames near canvas edges).
        for rank, slot in enumerate(("inside-top-right", "inside-bottom-right", "inside-top-left", "inside-bottom-left")):
            ox, oy = _position_origin(slot, frame, pw, ph)
            clx, cly = _clamp_in_canvas(ox, oy, pw, ph, cw, ch, margin=margin)
            candidates.append((slot, clx, cly, True, 65.0 + rank))

        # Filter obstacles relevant to this highlight: ignore obstacles that are essentially this frame itself.
        own_area = max(1, (fx1 - fx0) * (fy1 - fy0))
        relevant_obs: list[tuple[int, int, int, int]] = []
        for obs in dom_obs:
            inter = _rect_intersection_area(obs, frame)
            obs_area = max(1, (obs[2] - obs[0]) * (obs[3] - obs[1]))
            # Skip obstacles that completely enclose the highlight (parent wrapper) or match it 1-to-1.
            if inter >= own_area * 0.92 and obs_area >= own_area * 0.85:
                continue
            relevant_obs.append(obs)

        best_score: float | None = None
        best_choice: tuple[int, int, str] | None = None
        seen_coords: set[tuple[int, int, bool]] = set()
        for slot, cx, cy, is_inside, base_rank in candidates:
            key = (cx, cy, is_inside)
            if key in seen_coords:
                continue
            seen_coords.add(key)
            cand = (cx, cy, cx + pw, cy + ph)
            cand_halo = _expand(cand, 3)

            # Out-of-canvas overflow area.
            in_x0 = max(margin, cand[0])
            in_y0 = max(margin, cand[1])
            in_x1 = min(cw - margin, cand[2])
            in_y1 = min(ch - margin, cand[3])
            in_area = max(0, in_x1 - in_x0) * max(0, in_y1 - in_y0)
            overflow = (pw * ph) - in_area
            score = overflow * 100_000.0

            # Overlap with already-placed pills (including halo buffer).
            for other_pill in placed_pills:
                score += _rect_intersection_area(cand_halo, _expand(other_pill, 2)) * 50_000.0

            # Overlap with break strips.
            for brk in break_obs:
                score += _rect_intersection_area(cand_halo, brk) * 10_000.0

            # Overlap with highlight frames.
            for other_idx, other_frame in enumerate(frames):
                if other_idx == idx:
                    if not is_inside:
                        score += _rect_intersection_area(cand, other_frame) * 4_000.0
                else:
                    score += _rect_intersection_area(cand_halo, _expand(other_frame, 2)) * 5_000.0

            # Overlap with DOM obstacles (other visible controls, labels, tabs, buttons).
            for obs in relevant_obs:
                if is_inside:
                    # For inside placement, still avoid covering inner text/controls inside the box.
                    score += _rect_intersection_area(cand, obs) * 800.0
                else:
                    score += _rect_intersection_area(cand, obs) * 1_000.0

            score += base_rank + 0.25 * _dist_to_frame(cand, frame)

            if best_score is None or score < best_score:
                best_score = score
                best_choice = (cx, cy, slot)

        assert best_choice is not None
        bx, by, chosen_slot = best_choice
        # Final clamp to guarantee callout never leaves canvas bounds.
        bx, by = _clamp_in_canvas(bx, by, pw, ph, cw, ch, margin=margin)
        rect = (bx, by, bx + pw, by + ph)
        placed_pills.append(rect)
        # Canonicalize internal right-top / left-top slot names to public enum values.
        public_slot = chosen_slot.split("-")[0] if chosen_slot in (
            "right-top", "right-bottom", "left-top", "left-bottom"
        ) else chosen_slot
        item["pill"] = {"x": bx, "y": by, "width": pw, "height": ph, "position": public_slot}

    return planned


def build_matched_report(planned: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert ``layout_callouts`` output into clean ``highlights.matched[]`` entries."""
    matched: list[dict[str, Any]] = []
    for item in planned:
        entry: dict[str, Any] = {}
        if "item" in item:
            entry["item"] = item["item"]
        if "items" in item:
            entry["items"] = item["items"]
        if "missingItems" in item and item["missingItems"]:
            entry["missingItems"] = item["missingItems"]
        if "text" in item:
            entry["text"] = item["text"]
        if "row" in item:
            entry["row"] = item["row"]
        if item.get("number") is not None:
            entry["number"] = item["number"]
        entry["bounds"] = item["bounds"]
        if "inCrop" in item:
            entry["inCrop"] = bool(item["inCrop"])
        if item.get("clipped"):
            entry["clipped"] = list(item["clipped"])
        matched.append(entry)
    return matched


#: Shared JS helpers to render highlight frames, two-part callout pills with light halo,
#: and overlap-avoiding auto placement inside ``container``.
OVERLAY_HELPER_JS = r"""
const appendHighlightFrame = (container, bounds, color) => {
    const box = document.createElement("div");
    box.className = "edt-bridge-highlight-box";
    box.style.cssText = [
        "position:absolute",
        `left:${bounds.x}px`,
        `top:${bounds.y}px`,
        `width:${bounds.width}px`,
        `height:${bounds.height}px`,
        `border:2.5px solid ${color}`,
        "border-radius:5px",
        "box-shadow:0 0 0 2px rgba(255,255,255,0.88)",
        "box-sizing:border-box",
        "pointer-events:none",
    ].join(";");
    container.appendChild(box);
    return box;
};

const appendCalloutPill = (container, pill, color, number, label) => {
    const hasNum = number !== null && number !== undefined && String(number).trim() !== "";
    const hasLbl = Boolean(label && String(label).trim());
    if (!hasNum && !hasLbl) return null;
    const el = document.createElement("div");
    el.className = "edt-bridge-highlight-label";
    const font = "system-ui,-apple-system,'Segoe UI',Roboto,Arial,sans-serif";
    if (hasNum && hasLbl) {
        el.style.cssText = [
            "position:absolute",
            `left:${pill.x}px`,
            `top:${pill.y}px`,
            "display:inline-flex",
            "align-items:stretch",
            "height:24px",
            `border:1.5px solid ${color}`,
            "border-radius:6px",
            "background:#ffffff",
            "box-shadow:0 0 0 2.5px rgba(255,255,255,0.95),0 2px 6px rgba(0,0,0,0.22)",
            "overflow:hidden",
            `font-family:${font}`,
            "white-space:nowrap",
            "box-sizing:border-box",
            "pointer-events:none",
            "z-index:2",
        ].join(";");
        const numSpan = document.createElement("span");
        numSpan.className = "edt-bridge-highlight-number";
        numSpan.textContent = String(number);
        numSpan.style.cssText = [
            "display:inline-flex",
            "align-items:center",
            "justify-content:center",
            "min-width:22px",
            "padding:0 6px",
            `background:${color}`,
            "color:#ffffff",
            "font-size:12px",
            "font-weight:700",
            "line-height:1",
        ].join(";");
        const lblSpan = document.createElement("span");
        lblSpan.className = "edt-bridge-highlight-text";
        lblSpan.textContent = String(label);
        lblSpan.style.cssText = [
            "display:inline-flex",
            "align-items:center",
            "padding:0 8px 0 6px",
            "background:#ffffff",
            "color:#1A1F29",
            "font-size:12px",
            "font-weight:600",
            "line-height:1",
        ].join(";");
        el.appendChild(numSpan);
        el.appendChild(lblSpan);
    } else if (hasNum) {
        el.style.cssText = [
            "position:absolute",
            `left:${pill.x}px`,
            `top:${pill.y}px`,
            "display:inline-flex",
            "align-items:center",
            "justify-content:center",
            "min-width:24px",
            "height:24px",
            "padding:0 6px",
            "border-radius:12px",
            `background:${color}`,
            "color:#ffffff",
            `font-family:${font}`,
            "font-size:12px",
            "font-weight:700",
            "line-height:1",
            "box-shadow:0 0 0 2.5px rgba(255,255,255,0.95),0 2px 6px rgba(0,0,0,0.22)",
            "box-sizing:border-box",
            "pointer-events:none",
            "z-index:2",
        ].join(";");
        el.textContent = String(number);
    } else {
        el.style.cssText = [
            "position:absolute",
            `left:${pill.x}px`,
            `top:${pill.y}px`,
            "display:inline-flex",
            "align-items:center",
            "height:22px",
            "padding:0 7px",
            "border-radius:4px",
            `background:${color}`,
            "color:#ffffff",
            `font-family:${font}`,
            "font-size:12px",
            "font-weight:600",
            "line-height:1",
            "white-space:nowrap",
            "box-shadow:0 0 0 2px rgba(255,255,255,0.92),0 1px 4px rgba(0,0,0,0.18)",
            "box-sizing:border-box",
            "pointer-events:none",
            "z-index:2",
        ].join(";");
        el.textContent = String(label);
    }
    container.appendChild(el);
    return el;
};

const appendHighlightBox = (container, bounds, spec, pillPlan = null) => {
    const color = (spec && spec.color) || "#E53935";
    appendHighlightFrame(container, bounds, color);
    const number = (pillPlan && pillPlan.number !== undefined) ? pillPlan.number : (spec ? spec.number : null);
    const label = spec ? spec.label : null;
    if (pillPlan) {
        appendCalloutPill(container, pillPlan, color, number, label);
    } else if ((number !== null && number !== undefined) || label) {
        const y = bounds.y >= 28 ? bounds.y - 28 : Math.max(2, bounds.y + 4);
        appendCalloutPill(container, {x: bounds.x, y}, color, number, label);
    }
};

const layoutAndRenderHighlights = (container, canvasW, canvasH, entries, obstacles = [], autoNumber = false) => {
    const cw = Math.max(1, Math.round(canvasW));
    const ch = Math.max(1, Math.round(canvasH));
    const margin = 2;
    const interArea = (a, b) => {
        const x0 = Math.max(a[0], b[0]), y0 = Math.max(a[1], b[1]);
        const x1 = Math.min(a[2], b[2]), y1 = Math.min(a[3], b[3]);
        return (x1 > x0 && y1 > y0) ? (x1 - x0) * (y1 - y0) : 0;
    };
    const expand = (r, p) => [r[0] - p, r[1] - p, r[2] + p, r[3] + p];
    const clamp = (x, y, pw, ph) => [
        Math.max(margin, Math.min(Math.max(margin, cw - pw - margin), x)),
        Math.max(margin, Math.min(Math.max(margin, ch - ph - margin), y)),
    ];
    const posOrigin = (pos, f, pw, ph, gap = 5, inset = 4) => {
        const [fx0, fy0, fx1, fy1] = f;
        const fw = fx1 - fx0, fh = fy1 - fy0;
        switch (pos) {
            case "top-left": return [fx0, fy0 - ph - gap];
            case "top-right": return [fx1 - pw, fy0 - ph - gap];
            case "top": return [fx0 + Math.floor((fw - pw) / 2), fy0 - ph - gap];
            case "bottom-left": return [fx0, fy1 + gap];
            case "bottom-right": return [fx1 - pw, fy1 + gap];
            case "bottom": return [fx0 + Math.floor((fw - pw) / 2), fy1 + gap];
            case "right": return [fx1 + gap, fy0 + Math.floor((fh - ph) / 2)];
            case "right-top": return [fx1 + gap, fy0];
            case "right-bottom": return [fx1 + gap, fy1 - ph];
            case "left": return [fx0 - pw - gap, fy0 + Math.floor((fh - ph) / 2)];
            case "left-top": return [fx0 - pw - gap, fy0];
            case "left-bottom": return [fx0 - pw - gap, fy1 - ph];
            case "inside-top-left": return [fx0 + inset, fy0 + inset];
            case "inside-top-right": return [fx1 - pw - inset, fy0 + inset];
            case "inside-bottom-left": return [fx0 + inset, fy1 - ph - inset];
            case "inside-bottom-right": return [fx1 - pw - inset, fy1 - ph - inset];
            default: return [fx0, fy0 - ph - gap];
        }
    };
    const usedInts = new Set();
    for (const e of entries) {
        if (typeof e.spec.number === "number" && Number.isInteger(e.spec.number)) usedInts.add(e.spec.number);
    }
    let nextAuto = 1;
    const frames = [];
    const prepared = entries.map(e => {
        let num = e.spec.number !== undefined ? e.spec.number : null;
        if (num === null && autoNumber) {
            while (usedInts.has(nextAuto)) nextAuto++;
            num = nextAuto;
            usedInts.add(num);
            nextAuto++;
        }
        const b = e.bounds;
        frames.push([b.x, b.y, b.x + b.width, b.y + b.height]);
        return {entry: e, number: num, reqPos: e.spec.labelPosition || "auto"};
    });
    const canvasArea = cw * ch;
    const domObs = [];
    for (const o of obstacles) {
        const r = [o.x, o.y, o.x + o.width, o.y + o.height];
        const area = o.width * o.height;
        if (area > 0 && area <= canvasArea * 0.45) domObs.push(r);
    }
    const order = prepared.map((_, i) => i).sort((a, b) => {
        const ea = prepared[a].reqPos === "auto" ? 1 : 0;
        const eb = prepared[b].reqPos === "auto" ? 1 : 0;
        return ea !== eb ? ea - eb : a - b;
    });
    const placedPills = [];
    for (const idx of order) {
        const p = prepared[idx];
        const spec = p.entry.spec;
        const b = p.entry.bounds;
        const color = spec.color || "#E53935";
        appendHighlightFrame(container, b, color);
        const hasNum = p.number !== null && p.number !== undefined && String(p.number).trim() !== "";
        const hasLbl = Boolean(spec.label && String(spec.label).trim());
        if (!hasNum && !hasLbl) continue;
        // Measure exact pill size by appending offscreen inside container first.
        const pillEl = appendCalloutPill(container, {x: 0, y: 0}, color, p.number, spec.label);
        const pr = pillEl.getBoundingClientRect();
        const pw = Math.max(20, Math.ceil(pr.width));
        const ph = Math.max(20, Math.ceil(pr.height));
        const frame = frames[idx];
        let chosenX = 0, chosenY = 0;
        if (p.reqPos !== "auto") {
            const [ox, oy] = posOrigin(p.reqPos, frame, pw, ph);
            [chosenX, chosenY] = clamp(ox, oy, pw, ph);
        } else {
            const cands = [];
            const primary = ["top-left", "top-right", "right-top", "bottom-left", "bottom-right",
                             "left-top", "top", "bottom", "right", "left", "right-bottom", "left-bottom"];
            primary.forEach((slot, rank) => {
                const [ox, oy] = posOrigin(slot, frame, pw, ph);
                cands.push([ox, oy, false, rank]);
                const [cx, cy] = clamp(ox, oy, pw, ph);
                if (cx !== ox || cy !== oy) cands.push([cx, cy, false, rank + 3]);
            });
            const [fx0, fy0, fx1, fy1] = frame;
            const stepX = Math.max(24, Math.floor(pw / 2));
            for (const yEdge of [fy0 - ph - 5, fy1 + 5]) {
                if (yEdge >= margin && yEdge <= ch - ph - margin) {
                    for (const shift of [-stepX, stepX, -2 * stepX, 2 * stepX]) {
                        for (const bx of [fx0, fx1 - pw]) {
                            const [sx] = clamp(bx + shift, yEdge, pw, ph);
                            cands.push([sx, yEdge, false, 24]);
                        }
                    }
                }
            }
            const stepY = Math.max(20, ph + 4);
            for (const xEdge of [fx1 + 5, fx0 - pw - 5]) {
                if (xEdge >= margin && xEdge <= cw - pw - margin) {
                    for (const shift of [-stepY, stepY, -2 * stepY, 2 * stepY]) {
                        const [, sy] = clamp(xEdge, fy0 + shift, pw, ph);
                        cands.push([xEdge, sy, false, 26]);
                    }
                }
            }
            ["top-left", "top-right", "bottom-left", "bottom-right", "right-top", "left-top"].forEach((slot, rank) => {
                const [ox, oy] = posOrigin(slot, frame, pw, ph, ph + 12);
                const [cx, cy] = clamp(ox, oy, pw, ph);
                cands.push([cx, cy, false, 48 + rank]);
            });
            ["inside-top-right", "inside-bottom-right", "inside-top-left", "inside-bottom-left"].forEach((slot, rank) => {
                const [ox, oy] = posOrigin(slot, frame, pw, ph);
                const [cx, cy] = clamp(ox, oy, pw, ph);
                cands.push([cx, cy, true, 65 + rank]);
            });
            const ownArea = Math.max(1, (fx1 - fx0) * (fy1 - fy0));
            const relObs = domObs.filter(obs => {
                const inter = interArea(obs, frame);
                const oa = Math.max(1, (obs[2] - obs[0]) * (obs[3] - obs[1]));
                return !(inter >= ownArea * 0.92 && oa >= ownArea * 0.85);
            });
            let bestScore = Infinity;
            const seen = new Set();
            for (const [cx, cy, isInside, rank] of cands) {
                const key = `${cx},${cy},${isInside ? 1 : 0}`;
                if (seen.has(key)) continue;
                seen.add(key);
                const cand = [cx, cy, cx + pw, cy + ph];
                const candHalo = expand(cand, 3);
                const inW = Math.max(0, Math.min(cw - margin, cand[2]) - Math.max(margin, cand[0]));
                const inH = Math.max(0, Math.min(ch - margin, cand[3]) - Math.max(margin, cand[1]));
                let score = ((pw * ph) - inW * inH) * 100000;
                for (const op of placedPills) score += interArea(candHalo, expand(op, 2)) * 50000;
                for (let oi = 0; oi < frames.length; oi++) {
                    if (oi === idx) {
                        if (!isInside) score += interArea(cand, frames[oi]) * 4000;
                    } else {
                        score += interArea(candHalo, expand(frames[oi], 2)) * 5000;
                    }
                }
                for (const obs of relObs) score += interArea(cand, obs) * (isInside ? 800 : 1000);
                const dist = Math.max(0, frame[0] - cand[2], cand[0] - frame[2])
                           + Math.max(0, frame[1] - cand[3], cand[1] - frame[3]);
                score += rank + 0.25 * dist;
                if (score < bestScore) {
                    bestScore = score;
                    chosenX = cx;
                    chosenY = cy;
                }
            }
            [chosenX, chosenY] = clamp(chosenX, chosenY, pw, ph);
        }
        pillEl.style.left = `${chosenX}px`;
        pillEl.style.top = `${chosenY}px`;
        placedPills.push([chosenX, chosenY, chosenX + pw, chosenY + ph]);
    }
    return prepared.map(p => {
        const out = Object.assign({}, p.entry.report);
        if (p.number !== null && p.number !== undefined) out.number = p.number;
        return out;
    });
};
"""


RENDER_PLANNED_OVERLAY_JS = f"""
({{selector, items}}) => {{
    {OVERLAY_HELPER_JS}
    const host = selector ? document.querySelector(selector) : document.body;
    if (!host) return false;
    if (getComputedStyle(host).position === "static") {{
        host.style.position = "relative";
    }}
    for (const old of host.querySelectorAll(":scope > .edt-bridge-highlights")) {{
        old.remove();
    }}
    const container = document.createElement("div");
    container.className = "edt-bridge-highlights";
    container.style.cssText = "position:absolute;inset:0;overflow:visible;pointer-events:none;z-index:9999;";
    host.appendChild(container);
    for (const item of items) {{
        appendHighlightFrame(container, item.bounds, item.color || "#E53935");
        if (item.pill) {{
            appendCalloutPill(container, item.pill, item.color || "#E53935", item.number, item.label);
        }}
    }}
    return true;
}}
"""


def composite_overlay_png(
    new_page: Callable[[int, int], Any],
    png_bytes: bytes,
    css_width: int,
    css_height: int,
    planned_items: list[dict[str, Any]],
) -> bytes:
    """Render planned highlight frames and two-part callout pills onto ``png_bytes`` using Chromium."""
    if not planned_items:
        return png_bytes
    b64 = base64.b64encode(png_bytes).decode("ascii")
    payload_json = json.dumps(planned_items, ensure_ascii=False).replace("</", "<\\/")
    html = (
        "<!doctype html><html><head><meta charset=\"utf-8\"><style>"
        "html,body{margin:0;padding:0;overflow:hidden;background:transparent;}"
        f"#wrap{{position:relative;width:{css_width}px;height:{css_height}px;overflow:hidden;}}"
        f"#bg{{display:block;width:{css_width}px;height:{css_height}px;}}"
        "</style></head><body>"
        f"<div id=\"wrap\"><img id=\"bg\" src=\"data:image/png;base64,{b64}\"></div>"
        f"<script>{OVERLAY_HELPER_JS}\n"
        "const wrap = document.getElementById('wrap');\n"
        f"const items = {payload_json};\n"
        "for (const item of items) {\n"
        "  appendHighlightFrame(wrap, item.bounds, item.color || '#E53935');\n"
        "  if (item.pill) appendCalloutPill(wrap, item.pill, item.color || '#E53935', item.number, item.label);\n"
        "}\n"
        "</script></body></html>"
    )
    overlay_page = new_page(css_width, css_height)
    try:
        overlay_page.set_content(html, wait_until="load")
        return overlay_page.screenshot(
            clip={"x": 0, "y": 0, "width": css_width, "height": css_height},
            animations="disabled",
        )
    finally:
        overlay_page.close()


def summarize(raw: dict[str, Any] | None) -> tuple[dict[str, Any], list[str]]:
    """Build the ``highlights`` report block and any warnings from Chromium's overlay result."""
    raw = raw if isinstance(raw, dict) else {}
    matched = list(raw.get("matched") or [])
    missing = list(raw.get("missing") or [])
    other_page = set(raw.get("otherPage") or [])
    warnings: list[str] = []
    on_other_page = [item for item in missing if item in other_page]
    not_found = [item for item in missing if item not in other_page]
    if on_other_page:
        warnings.append(
            "highlighted items on another page (not visible on the drawn page): " + ", ".join(on_other_page)
        )
    if not_found:
        warnings.append(
            "highlighted items not found on the drawn page: " + ", ".join(not_found)
        )
    return {"matched": matched, "missing": missing}, warnings
