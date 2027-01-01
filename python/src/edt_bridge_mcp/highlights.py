"""Shared highlight normalization, validation, callout layout, empty-band collapse and overlay rendering.

Used by both ``form_render`` (rendered client HTML in Chromium) and ``native_web``
(live 1C web client DOM in Chromium).
"""
from __future__ import annotations

import base64
import json
import re
from typing import Any, Callable

from ._callout_layout import (
    ARROW_STYLES,
    CALLOUT_PALETTES,
    CALLOUT_STYLES,
    DEFAULT_COLOR,
    DISTINCT_PALETTE,
    compute_crop_box,
    estimate_pill_size,
    layout_callouts,
    resolve_effective_arrow,
    shift_planned_items,
)
from ._png_collapse import (
    DEFAULT_COLLAPSE_EMPTY,
    break_strip_height,
    collapse_empty_png,
    crop_png_rgb,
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
    "DEFAULT_CROP_ITEMS_PADDING",
    "LABEL_POSITIONS",
    "CALLOUT_STYLES",
    "ARROW_STYLES",
    "CALLOUT_PALETTES",
    "DISTINCT_PALETTE",
    "DEFAULT_COLLAPSE_EMPTY",
    "HighlightError",
    "validate_color",
    "normalize",
    "normalize_auto_number",
    "normalize_callout_style",
    "normalize_callout_arrow",
    "normalize_callout_palette",
    "normalize_crop_to_items",
    "normalize_collapse_empty",
    "schema",
    "auto_number_schema",
    "callout_style_schema",
    "callout_arrow_schema",
    "callout_palette_schema",
    "crop_to_items_schema",
    "collapse_empty_schema",
    "estimate_pill_size",
    "layout_callouts",
    "resolve_effective_arrow",
    "compute_crop_box",
    "shift_planned_items",
    "build_matched_report",
    "summarize",
    "OVERLAY_HELPER_JS",
    "RENDER_PLANNED_OVERLAY_JS",
    "composite_overlay_png",
    "collect_crop_targets",
    "apply_collapsed_overlay",
    "plan_live_overlay",
    "break_strip_height",
    "collapse_empty_png",
    "crop_png_rgb",
    "decode_png_rgb",
    "detect_empty_bands",
    "draw_wavy_break_strip",
    "encode_png_rgb",
    "remap_rect",
    "remap_y",
]

DEFAULT_PADDING = 4
MAX_PADDING = 64
MAX_NUMBER_LEN = 16
DEFAULT_CROP_ITEMS_PADDING = 48
MAX_CROP_ITEMS_PADDING = 400
MAX_CALLOUT_OFFSET = 2000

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
_CALLOUT_STYLE_SET = frozenset(CALLOUT_STYLES)
_ARROW_STYLE_SET = frozenset(ARROW_STYLES)
_CALLOUT_PALETTE_SET = frozenset(CALLOUT_PALETTES)

_HEX_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_RGB_COLOR = re.compile(
    r"^rgba?\(\s*(?:[01]?\d\d?|2[0-4]\d|25[0-5])\s*,\s*(?:[01]?\d\d?|2[0-4]\d|25[0-5])\s*,"
    r"\s*(?:[01]?\d\d?|2[0-4]\d|25[0-5])(?:\s*,\s*(?:0|1|0?\.\d+))?\s*\)$"
)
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

_BASE_ALLOWED_KEYS = frozenset({
    "item", "items", "color", "label", "padding", "number", "labelPosition",
    "arrow", "separateFrames", "calloutOffset",
})
_WEB_ALLOWED_KEYS = _BASE_ALLOWED_KEYS | frozenset({"text", "row"})
_GROUP_MEMBER_WEB_KEYS = frozenset({"item", "text", "row"})
_COLLAPSE_KEYS = frozenset(DEFAULT_COLLAPSE_EMPTY)
_CROP_ITEMS_KEYS = frozenset({"items", "padding"})


class HighlightError(ValueError):
    """Raised when ``highlights`` or a related callout/crop/collapse parameter is invalid."""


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


def _validate_offset(value: Any, index: int) -> list[int]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise HighlightError(f"highlights[{index}].calloutOffset must be a [dx, dy] pair of integers")
    dx, dy = value[0], value[1]
    if type(dx) is not int or type(dy) is not int:
        raise HighlightError(f"highlights[{index}].calloutOffset must be a [dx, dy] pair of integers")
    if not (-MAX_CALLOUT_OFFSET <= dx <= MAX_CALLOUT_OFFSET and -MAX_CALLOUT_OFFSET <= dy <= MAX_CALLOUT_OFFSET):
        raise HighlightError(
            f"highlights[{index}].calloutOffset values must be between {-MAX_CALLOUT_OFFSET} and {MAX_CALLOUT_OFFSET}"
        )
    return [dx, dy]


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


def normalize(
    raw: Any,
    *,
    allow_web_selectors: bool = False,
    palette: str = "single",
) -> list[dict[str, Any]] | None:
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
        default_color = (
            DISTINCT_PALETTE[index % len(DISTINCT_PALETTE)]
            if palette == "distinct"
            else DEFAULT_COLOR
        )
        if isinstance(entry, str):
            item = entry.strip()
            if not item:
                raise HighlightError(f"highlights[{index}] must be a non-empty item name")
            normalized.append({
                "item": item,
                "color": default_color,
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
            spec["color"] = default_color if raw_color is None else validate_color(raw_color, index)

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

            if entry.get("arrow") is not None:
                raw_arrow = entry["arrow"]
                if not isinstance(raw_arrow, str) or raw_arrow.strip().lower() not in _ARROW_STYLE_SET:
                    raise HighlightError(
                        f"highlights[{index}].arrow must be one of: {', '.join(ARROW_STYLES)}"
                    )
                spec["arrow"] = raw_arrow.strip().lower()

            if entry.get("separateFrames") is not None:
                raw_sep = entry["separateFrames"]
                if not isinstance(raw_sep, bool):
                    raise HighlightError(f"highlights[{index}].separateFrames must be a boolean")
                if raw_sep and not has_items:
                    raise HighlightError(f"highlights[{index}].separateFrames requires items")
                if raw_sep:
                    spec["separateFrames"] = True

            if entry.get("calloutOffset") is not None:
                spec["calloutOffset"] = _validate_offset(entry["calloutOffset"], index)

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


def normalize_callout_style(raw: Any) -> str:
    """Validate ``calloutStyle`` (default ``compact``)."""
    if raw is None:
        return "compact"
    if not isinstance(raw, str) or raw.strip().lower() not in _CALLOUT_STYLE_SET:
        raise HighlightError(f"calloutStyle must be one of: {', '.join(CALLOUT_STYLES)}")
    return raw.strip().lower()


def normalize_callout_arrow(raw: Any) -> str:
    """Validate ``calloutArrow`` (default ``auto``)."""
    if raw is None:
        return "auto"
    if not isinstance(raw, str) or raw.strip().lower() not in _ARROW_STYLE_SET:
        raise HighlightError(f"calloutArrow must be one of: {', '.join(ARROW_STYLES)}")
    return raw.strip().lower()


def normalize_callout_palette(raw: Any) -> str:
    """Validate ``calloutPalette`` (default ``single``)."""
    if raw is None:
        return "single"
    if not isinstance(raw, str) or raw.strip().lower() not in _CALLOUT_PALETTE_SET:
        raise HighlightError(f"calloutPalette must be one of: {', '.join(CALLOUT_PALETTES)}")
    return raw.strip().lower()


def normalize_crop_to_items(raw: Any, *, allow_web_selectors: bool = False) -> dict[str, Any] | None:
    """Validate ``cropToItems`` (bool, item list, or ``{items?, padding?}``) into config dict or None."""
    if raw is None or raw is False:
        return None
    if raw is True:
        return {"items": None, "padding": DEFAULT_CROP_ITEMS_PADDING}
    if isinstance(raw, list):
        items = _normalize_group_items(raw, 0, allow_web_selectors=allow_web_selectors)
        return {"items": items, "padding": DEFAULT_CROP_ITEMS_PADDING}
    if isinstance(raw, dict):
        unknown = set(raw) - _CROP_ITEMS_KEYS
        if unknown:
            raise HighlightError(f"cropToItems has unknown keys: {', '.join(sorted(unknown))}")
        items = None
        if raw.get("items") is not None:
            items = _normalize_group_items(raw["items"], 0, allow_web_selectors=allow_web_selectors)
        raw_pad = raw.get("padding")
        if raw_pad is None:
            pad = DEFAULT_CROP_ITEMS_PADDING
        elif type(raw_pad) is not int or not (0 <= raw_pad <= MAX_CROP_ITEMS_PADDING):
            raise HighlightError(
                f"cropToItems.padding must be an integer between 0 and {MAX_CROP_ITEMS_PADDING}"
            )
        else:
            pad = raw_pad
        return {"items": items, "padding": pad}
    raise HighlightError(
        "cropToItems must be a boolean, a non-empty list of item names, or an object {items?, padding?}"
    )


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
            "description": "List of form items to enclose in a group frame (or separate frames when separateFrames=true)",
        },
        "separateFrames": {
            "type": "boolean",
            "description": "With items: draw separate frames around each element instead of one bounding box (default false)",
        },
        "color": {"type": "string", "description": "CSS border, arrow and badge color (default #E53935 or palette color)"},
        "label": {"type": "string", "description": "Optional callout caption on the frame"},
        "number": {
            "oneOf": [{"type": "integer", "minimum": 1}, {"type": "string"}],
            "description": "Explicit callout number (integer >= 1 or short string) for a callout badge",
        },
        "labelPosition": {
            "type": "string",
            "enum": list(LABEL_POSITIONS),
            "description": "Callout placement relative to the frame (default auto: avoids overlaps and edges)",
        },
        "arrow": {
            "type": "string",
            "enum": list(ARROW_STYLES),
            "description": "Connector arrow style for this callout: auto, curved, orthogonal, straight, or none",
        },
        "calloutOffset": {
            "type": "array",
            "minItems": 2,
            "maxItems": 2,
            "items": {"type": "integer", "minimum": -MAX_CALLOUT_OFFSET, "maximum": MAX_CALLOUT_OFFSET},
            "description": "Explicit [dx, dy] CSS px offset for the callout card relative to the frame/labelPosition",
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
            "Highlight form elements on the screenshot with non-shifting rectangular frames, optional "
            "numbered callouts and connector arrows. Each entry is an item name (\"ItemName\") or an object "
            "{\"item\"?: name, \"items\"?: [...], \"separateFrames\"?: false, \"text\"?: caption, "
            "\"row\"?: index|text, \"color\"?: \"#E53935\", \"label\"?: text, \"number\"?: 1, "
            "\"labelPosition\"?: \"auto\", \"arrow\"?: \"auto\", \"calloutOffset\"?: [dx, dy], \"padding\"?: 4}."
        )
    else:
        default_desc = (
            "Highlight form elements on the PNG with non-shifting rectangular frames, optional "
            "numbered callouts and connector arrows. Each entry is an item name (\"ItemName\") or an object "
            "{\"item\"?: name, \"items\"?: [...], \"separateFrames\"?: false, \"color\"?: \"#E53935\", "
            "\"label\"?: text, \"number\"?: 1, \"labelPosition\"?: \"auto\", \"arrow\"?: \"auto\", "
            "\"calloutOffset\"?: [dx, dy], \"padding\"?: 4}."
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
            "drawing numbered callout badges and returning assigned numbers in highlights.matched[].number "
            "(default false)"
        ),
    }


def callout_style_schema() -> dict[str, Any]:
    """JSON schema for the ``calloutStyle`` parameter."""
    return {
        "type": "string",
        "enum": list(CALLOUT_STYLES),
        "description": (
            "Visual style of highlight callouts: \"compact\" (default two-part pill flush to frame) or "
            "\"guide\" (rounded white card with circular number badge, larger bold text and connector arrows)"
        ),
    }


def callout_arrow_schema() -> dict[str, Any]:
    """JSON schema for the ``calloutArrow`` parameter."""
    return {
        "type": "string",
        "enum": list(ARROW_STYLES),
        "description": (
            "Default connector arrow style from callout cards to highlight frames: \"auto\" (default: "
            "curved for guide style, none for compact), \"curved\" (smooth Bezier), \"orthogonal\" "
            "(90-degree elbow), \"straight\", or \"none\""
        ),
    }


def callout_palette_schema() -> dict[str, Any]:
    """JSON schema for the ``calloutPalette`` parameter."""
    return {
        "type": "string",
        "enum": list(CALLOUT_PALETTES),
        "description": (
            "Color palette for highlights without an explicit color: \"single\" (default #E53935) or "
            "\"distinct\" (high-contrast distinct colors per step across frames, arrows and badges)"
        ),
    }


def crop_to_items_schema(*, allow_web_selectors: bool = False) -> dict[str, Any]:
    """JSON schema for the ``cropToItems`` parameter."""
    item_schema = (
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
    )
    return {
        "oneOf": [
            {"type": "boolean"},
            {"type": "array", "minItems": 1, "items": item_schema},
            {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "minItems": 1,
                        "items": item_schema,
                        "description": "Form elements to crop around (default: all matched highlights)",
                    },
                    "padding": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": MAX_CROP_ITEMS_PADDING,
                        "description": "Surrounding context margin around the cropped elements in CSS px (default 48)",
                    },
                },
                "additionalProperties": False,
            },
        ],
        "description": (
            "Crop the screenshot to specific form elements with surrounding context: true crops around "
            "all matched highlights and their callouts (48 px margin), an item name list crops around "
            "those items even without highlight frames, or {items?, padding?} customizes the margin"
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
        if item.get("frames"):
            entry["frames"] = item["frames"]
        if "inCrop" in item:
            entry["inCrop"] = bool(item["inCrop"])
        if item.get("clipped"):
            entry["clipped"] = list(item["clipped"])
        matched.append(entry)
    return matched


#: Shared JS helpers to render highlight frames, mini badges, compact/guide callout cards,
#: and crisp vector SVG connector arrows inside ``container``.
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

const CALLOUT_FONT_STACK = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Oxygen,Ubuntu,'Fira Sans','Droid Sans','Helvetica Neue',sans-serif";

const appendMiniBadge = (container, bounds, color, number) => {
    if (number === null || number === undefined || String(number).trim() === "") return null;
    const badge = document.createElement("div");
    badge.className = "edt-bridge-highlight-mini-badge";
    const numStr = String(number);
    const left = Math.max(0, Math.round(bounds.x + bounds.width - 11));
    const top = Math.max(0, Math.round(bounds.y + bounds.height - 11));
    badge.style.cssText = [
        "position:absolute",
        `left:${left}px`,
        `top:${top}px`,
        "display:inline-flex",
        "align-items:center",
        "justify-content:center",
        numStr.length <= 1 ? "width:22px" : "min-width:22px;padding:0 5px",
        "height:22px",
        "line-height:1",
        "padding-top:1px",
        "border-radius:999px",
        `background:${color}`,
        "color:#ffffff",
        `font-family:${CALLOUT_FONT_STACK}`,
        "font-variant-numeric:lining-nums tabular-nums",
        "font-size:13px",
        "font-weight:700",
        "box-shadow:0 0 0 2px rgba(255,255,255,0.96),0 1px 4px rgba(0,0,0,0.22)",
        "box-sizing:border-box",
        "pointer-events:none",
        "z-index:2",
    ].join(";");
    badge.textContent = numStr;
    container.appendChild(badge);
    return badge;
};

const appendCalloutPill = (container, pill, color, number, label, style = "compact") => {
    const hasNum = number !== null && number !== undefined && String(number).trim() !== "";
    const hasLbl = Boolean(label && String(label).trim());
    if (!hasNum && !hasLbl) return null;
    const el = document.createElement("div");
    el.className = style === "guide"
        ? "edt-bridge-highlight-label edt-bridge-highlight-guide"
        : "edt-bridge-highlight-label";
    const font = CALLOUT_FONT_STACK;

    if (style === "guide") {
        if (hasNum && hasLbl) {
            const numStr = String(number);
            el.style.cssText = [
                "position:absolute",
                `left:${pill.x}px`,
                `top:${pill.y}px`,
                "display:inline-flex",
                "align-items:center",
                "gap:9px",
                "height:38px",
                "padding:0 14px 0 6px",
                `border:2px solid ${color}`,
                "border-radius:10px",
                "background:#ffffff",
                "box-shadow:0 0 0 2.5px rgba(255,255,255,0.95),0 3px 10px rgba(0,0,0,0.22)",
                `font-family:${font}`,
                "white-space:nowrap",
                "box-sizing:border-box",
                "pointer-events:none",
                "z-index:2",
            ].join(";");
            const numSpan = document.createElement("span");
            numSpan.className = "edt-bridge-highlight-number";
            numSpan.textContent = numStr;
            numSpan.style.cssText = [
                "display:inline-flex",
                "align-items:center",
                "justify-content:center",
                "flex:0 0 auto",
                numStr.length <= 1 ? "width:26px" : "min-width:26px;padding:0 7px",
                "height:26px",
                "line-height:1",
                "padding-top:1px",
                "border-radius:999px",
                `background:${color}`,
                "color:#ffffff",
                `font-family:${font}`,
                "font-variant-numeric:lining-nums tabular-nums",
                "font-size:15px",
                "font-weight:700",
                "box-sizing:border-box",
            ].join(";");
            const lblSpan = document.createElement("span");
            lblSpan.className = "edt-bridge-highlight-text";
            lblSpan.textContent = String(label);
            lblSpan.style.cssText = [
                "display:inline-flex",
                "align-items:center",
                "color:#14181F",
                `font-family:${font}`,
                "font-size:14.5px",
                "font-weight:600",
                "letter-spacing:-0.01em",
                "line-height:1.15",
            ].join(";");
            el.appendChild(numSpan);
            el.appendChild(lblSpan);
        } else if (hasNum) {
            const numStr = String(number);
            el.style.cssText = [
                "position:absolute",
                `left:${pill.x}px`,
                `top:${pill.y}px`,
                "display:inline-flex",
                "align-items:center",
                "justify-content:center",
                numStr.length <= 1 ? "width:30px" : "min-width:30px;padding:0 8px",
                "height:30px",
                "line-height:1",
                "padding-top:1px",
                "border-radius:999px",
                `background:${color}`,
                "color:#ffffff",
                `font-family:${font}`,
                "font-variant-numeric:lining-nums tabular-nums",
                "font-size:15px",
                "font-weight:700",
                "box-shadow:0 0 0 2.5px rgba(255,255,255,0.96),0 3px 8px rgba(0,0,0,0.24)",
                "box-sizing:border-box",
                "pointer-events:none",
                "z-index:2",
            ].join(";");
            el.textContent = numStr;
        } else {
            el.style.cssText = [
                "position:absolute",
                `left:${pill.x}px`,
                `top:${pill.y}px`,
                "display:inline-flex",
                "align-items:center",
                "height:36px",
                "padding:0 13px",
                `border:2px solid ${color}`,
                "border-radius:10px",
                "background:#ffffff",
                "color:#14181F",
                `font-family:${font}`,
                "font-size:14.5px",
                "font-weight:600",
                "letter-spacing:-0.01em",
                "line-height:1.15",
                "white-space:nowrap",
                "box-shadow:0 0 0 2.5px rgba(255,255,255,0.95),0 3px 10px rgba(0,0,0,0.22)",
                "box-sizing:border-box",
                "pointer-events:none",
                "z-index:2",
            ].join(";");
            el.textContent = String(label);
        }
        container.appendChild(el);
        return el;
    }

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

const renderArrowsSvg = (container, items) => {
    const withArrows = items.filter(it => it && it.arrow && it.arrow.path);
    if (!withArrows.length) return null;
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "edt-bridge-highlight-arrows");
    svg.style.cssText = (
        "position:absolute;left:0;top:0;width:100%;height:100%;"
        + "overflow:visible;pointer-events:none;z-index:1;"
    );
    const defs = document.createElementNS(ns, "defs");
    const markerIds = new Map();
    let colorIdx = 0;
    const ensureMarker = (color) => {
        if (markerIds.has(color)) return markerIds.get(color);
        const id = `edt-bridge-arrow-${colorIdx++}`;
        const marker = document.createElementNS(ns, "marker");
        marker.setAttribute("id", id);
        marker.setAttribute("viewBox", "0 0 18 16");
        marker.setAttribute("refX", "14");
        marker.setAttribute("refY", "8");
        marker.setAttribute("markerWidth", "16");
        marker.setAttribute("markerHeight", "15");
        marker.setAttribute("markerUnits", "userSpaceOnUse");
        marker.setAttribute("orient", "auto");
        const head = document.createElementNS(ns, "path");
        head.setAttribute("d", "M 1 1 L 16 8 L 1 15 L 4.8 8 z");
        head.setAttribute("fill", color);
        head.setAttribute("stroke", "rgba(255,255,255,0.92)");
        head.setAttribute("stroke-width", "1.1");
        head.setAttribute("stroke-linejoin", "round");
        head.setAttribute("paint-order", "stroke fill");
        marker.appendChild(head);
        defs.appendChild(marker);
        markerIds.set(color, id);
        return id;
    };
    svg.appendChild(defs);
    for (const item of withArrows) {
        const color = item.color || "#E53935";
        const markerId = ensureMarker(color);
        let d = item.arrow.path;
        // Snap arrow start cleanly to the actual rendered right/bottom edge of the DOM pill
        // so font-width variance never leaves a gap between card and stem.
        if (item._pillEl && item.arrow.startEdge === "right" && Array.isArray(item.arrow.start)) {
            const realRight = Math.round(item._pillEl.offsetLeft + item._pillEl.offsetWidth);
            const oldX = item.arrow.start[0];
            if (Math.abs(realRight - oldX) >= 1) {
                d = d.replace(/^M\s+[-0-9.]+\s+([-0-9.]+)/, `M ${realRight} $1`);
            }
        }
        const halo = document.createElementNS(ns, "path");
        halo.setAttribute("d", d);
        halo.setAttribute("fill", "none");
        halo.setAttribute("stroke", "rgba(255,255,255,0.94)");
        halo.setAttribute("stroke-width", "6.4");
        halo.setAttribute("stroke-linecap", "round");
        halo.setAttribute("stroke-linejoin", "round");
        svg.appendChild(halo);

        const stroke = document.createElementNS(ns, "path");
        stroke.setAttribute("class", "edt-bridge-highlight-arrow-path");
        stroke.setAttribute("d", d);
        stroke.setAttribute("fill", "none");
        stroke.setAttribute("stroke", color);
        stroke.setAttribute("stroke-width", "2.8");
        stroke.setAttribute("stroke-linecap", "round");
        stroke.setAttribute("stroke-linejoin", "round");
        stroke.setAttribute("marker-end", `url(#${markerId})`);
        svg.appendChild(stroke);
    }
    container.appendChild(svg);
    return svg;
};

const renderPlannedItems = (container, items) => {
    for (const item of items) {
        const color = item.color || "#E53935";
        if (Array.isArray(item.frames) && item.frames.length > 0) {
            for (const fb of item.frames) {
                appendHighlightFrame(container, fb, color);
            }
            if (Array.isArray(item.extraFrames) && item.number !== null && item.number !== undefined) {
                for (const ef of item.extraFrames) {
                    appendMiniBadge(container, ef, color, item.number);
                }
            }
        } else {
            appendHighlightFrame(container, item.bounds, color);
        }
    }
    for (const item of items) {
        const color = item.color || "#E53935";
        if (item.pill) {
            item._pillEl = appendCalloutPill(
                container, item.pill, color, item.number, item.label, item.calloutStyle || "compact"
            );
        }
    }
    renderArrowsSvg(container, items);
};

const appendHighlightBox = (container, bounds, spec, pillPlan = null) => {
    const color = (spec && spec.color) || "#E53935";
    appendHighlightFrame(container, bounds, color);
    const number = (pillPlan && pillPlan.number !== undefined) ? pillPlan.number : (spec ? spec.number : null);
    const label = spec ? spec.label : null;
    const style = (pillPlan && pillPlan.calloutStyle) || "compact";
    if (pillPlan) {
        appendCalloutPill(container, pillPlan, color, number, label, style);
    } else if ((number !== null && number !== undefined) || label) {
        const y = bounds.y >= 28 ? bounds.y - 28 : Math.max(2, bounds.y + 4);
        appendCalloutPill(container, {x: bounds.x, y}, color, number, label, style);
    }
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
    renderPlannedItems(container, items);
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
    """Render planned highlight frames, arrows and callout cards onto ``png_bytes`` using Chromium."""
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
        "renderPlannedItems(wrap, items);\n"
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


def collect_crop_targets(
    boxes_list: list[dict[str, Any]],
    explicit_targets: list[dict[str, Any]] | None = None,
    *,
    crop_to_items: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Collect frame/bounds rectangles used as crop targets for ``cropToItems``."""
    if crop_to_items is None:
        return []
    if crop_to_items.get("items") is not None:
        return list(explicit_targets or ())
    out_rects: list[dict[str, Any]] = []
    for entry in boxes_list:
        if entry.get("frames"):
            out_rects.extend(entry["frames"])
        elif isinstance(entry.get("bounds"), dict):
            out_rects.append(entry["bounds"])
    return out_rects


def apply_collapsed_overlay(
    raw_png: bytes,
    collapse_empty: dict[str, int],
    *,
    scale_factor: float,
    measured: dict[str, Any] | None,
    highlights: list[dict[str, Any]] | None,
    crop_to_items: dict[str, Any] | None,
    auto_number: bool,
    callout_style: str,
    callout_arrow: str,
    callout_palette: str,
    new_overlay_page: Callable[[int, int], Any],
) -> dict[str, Any]:
    """Collapse empty bands, lay out callouts, apply optional cropToItems, and composite overlays."""
    has_measured = isinstance(measured, dict)
    explicit_targets = (measured.get("cropTargets") or []) if has_measured else []
    boxes_with_targets = list(measured.get("matched") or []) if has_measured else []
    extra_count = len(explicit_targets)
    for tr in explicit_targets:
        boxes_with_targets.append({"bounds": tr, "_cropTarget": True})
    collapsed = collapse_empty_png(
        raw_png,
        collapse_empty,
        scale_factor=scale_factor,
        boxes=boxes_with_targets,
        obstacles=(measured.get("obstacles") if has_measured else []),
    )
    final_png = collapsed["pngBytes"]
    remapped_all = collapsed["boxes"]
    remapped_hi = remapped_all[:len(remapped_all) - extra_count] if extra_count else remapped_all
    remapped_targets = (
        [b["bounds"] for b in remapped_all[len(remapped_all) - extra_count:]] if extra_count else []
    )
    crop_targets = collect_crop_targets(
        remapped_hi, remapped_targets, crop_to_items=crop_to_items,
    )
    focus_box = (
        compute_crop_box(
            collapsed["cssWidth"],
            collapsed["cssHeight"],
            crop_targets,
            padding=crop_to_items["padding"],
        )
        if crop_targets and crop_to_items is not None
        else None
    )
    planned: list[dict[str, Any]] = []
    if highlights is not None and has_measured:
        planned = layout_callouts(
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
    crop_box: dict[str, int] | None = None
    if crop_to_items is not None:
        crop_box = compute_crop_box(
            out_css_w,
            out_css_h,
            crop_targets,
            planned,
            padding=crop_to_items["padding"],
        )
        if crop_box is not None:
            final_png, out_px_w, out_px_h = crop_png_rgb(
                final_png, crop_box, scale_factor=scale_factor
            )
            out_css_w, out_css_h = crop_box["width"], crop_box["height"]
            planned = shift_planned_items(planned, crop_box["x"], crop_box["y"])
    if planned:
        final_png = composite_overlay_png(
            new_overlay_page,
            final_png,
            out_css_w,
            out_css_h,
            planned,
        )
    highlight_raw: dict[str, Any] | None = None
    if highlights is not None and has_measured:
        highlight_raw = {
            "matched": build_matched_report(planned),
            "missing": measured.get("missing") or [],
            "otherPage": measured.get("otherPage") or [],
        }
    return {
        "pngBytes": final_png,
        "width": out_px_w,
        "height": out_px_h,
        "collapsedBands": collapsed["collapsedBands"],
        "cropBox": crop_box,
        "highlightRaw": highlight_raw,
        "missingCropItems": (measured.get("missingCropItems") or []) if has_measured else [],
    }


def plan_live_overlay(
    canvas_w: int,
    canvas_h: int,
    measured: dict[str, Any],
    *,
    highlights: list[dict[str, Any]] | None,
    crop_to_items: dict[str, Any] | None,
    auto_number: bool,
    callout_style: str,
    callout_arrow: str,
    callout_palette: str,
) -> tuple[list[dict[str, Any]], dict[str, int] | None, dict[str, Any] | None]:
    """Compute live DOM overlay plan, optional crop box, and highlight report without collapsing."""
    crop_targets = collect_crop_targets(
        measured.get("matched") or [],
        measured.get("cropTargets") or [],
        crop_to_items=crop_to_items,
    )
    focus_box = (
        compute_crop_box(
            canvas_w,
            canvas_h,
            crop_targets,
            padding=crop_to_items["padding"],
        )
        if crop_targets and crop_to_items is not None
        else None
    )
    planned: list[dict[str, Any]] = []
    if highlights is not None:
        planned = layout_callouts(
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
    crop_box: dict[str, int] | None = None
    if crop_to_items is not None:
        crop_box = compute_crop_box(
            canvas_w,
            canvas_h,
            crop_targets,
            planned,
            padding=crop_to_items["padding"],
        )
    highlight_raw: dict[str, Any] | None = None
    if highlights is not None:
        reported = (
            shift_planned_items(planned, crop_box["x"], crop_box["y"])
            if crop_box is not None
            else planned
        )
        highlight_raw = {
            "matched": build_matched_report(reported),
            "missing": measured.get("missing") or [],
            "otherPage": measured.get("otherPage") or [],
        }
    return planned, crop_box, highlight_raw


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
