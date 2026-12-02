"""Shared highlight normalization, validation, overlay drawing and reporting.

Used by both ``form_render`` (rendered client HTML in Chromium) and ``native_web``
(live 1C web client DOM in Chromium).
"""
from __future__ import annotations

import re
from typing import Any

DEFAULT_COLOR = "#E53935"
DEFAULT_PADDING = 4
MAX_PADDING = 64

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

_ALLOWED_KEYS = frozenset({"item", "color", "label", "padding"})


class HighlightError(ValueError):
    """Raised when ``highlights`` has an invalid shape, color, label or padding."""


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


def normalize(raw: Any) -> list[dict[str, Any]] | None:
    """Normalize ``highlights`` input into a list of ``{item, color, label, padding}`` dicts."""
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise HighlightError(
            "highlights must be a list of item names or {item, color, label, padding} objects"
        )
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
            unknown = set(entry) - _ALLOWED_KEYS
            if unknown:
                raise HighlightError(
                    f"highlights[{index}] has unknown keys: {', '.join(sorted(unknown))}"
                )
            raw_item = entry.get("item")
            if not isinstance(raw_item, str) or not raw_item.strip():
                raise HighlightError(f"highlights[{index}].item must be a non-empty string")
            item = raw_item.strip()
            raw_color = entry.get("color")
            color = DEFAULT_COLOR if raw_color is None else validate_color(raw_color, index)
            raw_label = entry.get("label")
            if raw_label is None:
                label = None
            elif isinstance(raw_label, str):
                label = raw_label.strip() or None
            else:
                raise HighlightError(f"highlights[{index}].label must be a string")
            raw_padding = entry.get("padding")
            if raw_padding is None:
                padding = DEFAULT_PADDING
            elif type(raw_padding) is not int or not (0 <= raw_padding <= MAX_PADDING):
                raise HighlightError(
                    f"highlights[{index}].padding must be an integer between 0 and {MAX_PADDING}"
                )
            else:
                padding = raw_padding
            normalized.append({
                "item": item,
                "color": color,
                "label": label,
                "padding": padding,
            })
            continue
        raise HighlightError(
            f"highlights[{index}] must be an item name string or an object {{item, color, label, padding}}"
        )
    return normalized


def schema(description: str | None = None) -> dict[str, Any]:
    """JSON schema for the ``highlights`` parameter."""
    return {
        "type": "array",
        "description": description or (
            "Highlight form elements on the PNG with non-shifting rectangular frames. "
            "Each entry is an item name (\"ItemName\") or an object "
            "{\"item\": name, \"color\"?: \"#E53935\", \"label\"?: text, \"padding\"?: 4}."
        ),
        "items": {
            "oneOf": [
                {"type": "string"},
                {
                    "type": "object",
                    "properties": {
                        "item": {"type": "string", "description": "Form item name"},
                        "color": {"type": "string", "description": "CSS border color (default #E53935)"},
                        "label": {"type": "string", "description": "Optional pill label on the frame"},
                        "padding": {
                            "type": "integer",
                            "minimum": 0,
                            "maximum": MAX_PADDING,
                            "description": "Padding around the element in CSS px (default 4)",
                        },
                    },
                    "required": ["item"],
                    "additionalProperties": False,
                },
            ],
        },
    }


#: Shared JS helper to append one non-shifting rectangular highlight overlay inside ``container``.
OVERLAY_HELPER_JS = r"""
const appendHighlightBox = (container, bounds, spec) => {
    const box = document.createElement("div");
    box.className = "edt-bridge-highlight-box";
    box.style.cssText = [
        "position:absolute",
        `left:${bounds.x}px`,
        `top:${bounds.y}px`,
        `width:${bounds.width}px`,
        `height:${bounds.height}px`,
        `border:2px solid ${spec.color}`,
        "border-radius:4px",
        "box-sizing:border-box",
        "pointer-events:none",
    ].join(";");
    if (spec.label) {
        const pill = document.createElement("span");
        pill.className = "edt-bridge-highlight-label";
        pill.textContent = spec.label;
        const pillTop = bounds.y >= 18 ? "-18px" : "-2px";
        pill.style.cssText = [
            "position:absolute",
            "left:-2px",
            `top:${pillTop}`,
            `background-color:${spec.color}`,
            "color:#ffffff",
            "font-family:sans-serif",
            "font-size:11px",
            "font-weight:600",
            "line-height:16px",
            "padding:0 5px",
            "border-radius:3px",
            "white-space:nowrap",
            "pointer-events:none",
        ].join(";");
        box.appendChild(pill);
    }
    container.appendChild(box);
};
"""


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
