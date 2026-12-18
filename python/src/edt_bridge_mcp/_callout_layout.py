"""Callout pill sizing, overlap-avoiding layout, and SVG connector arrow geometry.

Pure geometry module shared by ``highlights.layout_callouts`` for both
``edt_form_render`` and ``edt_test_form`` (web client).
"""
from __future__ import annotations

import math
from typing import Any

DEFAULT_COLOR = "#E53935"

CALLOUT_STYLES: tuple[str, ...] = ("compact", "guide")
ARROW_STYLES: tuple[str, ...] = ("auto", "curved", "orthogonal", "straight", "none")
CALLOUT_PALETTES: tuple[str, ...] = ("single", "distinct")

# High-contrast, color-distinguishable palette for multi-step guides on light and dark 1C forms.
DISTINCT_PALETTE: tuple[str, ...] = (
    "#D93025",  # vivid red
    "#1A73E8",  # clean blue
    "#188038",  # emerald green
    "#E37400",  # amber orange
    "#8E24AA",  # royal purple
    "#00838F",  # deep teal
    "#C2185B",  # crimson magenta
    "#5D4037",  # warm brown
)

Rect = tuple[int, int, int, int]  # (x0, y0, x1, y1)


def _text_width(text: str, scale: float = 1.0) -> int:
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
    return int(round(total * scale))


def estimate_pill_size(
    number: int | str | None,
    label: str | None,
    *,
    style: str = "compact",
) -> tuple[int, int] | None:
    """Estimate callout badge ``(width, height)`` in CSS pixels matching rendered metrics."""
    has_num = number is not None and str(number).strip() != ""
    has_lbl = bool(label and label.strip())
    if not has_num and not has_lbl:
        return None

    if style == "guide":
        if has_num and has_lbl:
            num_text = str(number).strip()
            circle_w = 26 if len(num_text) <= 1 else max(26, 12 + len(num_text) * 9)
            lbl_w = _text_width(label.strip(), scale=1.08) + 24
            return circle_w + lbl_w + 14, 38
        if has_num:
            num_text = str(number).strip()
            circle_w = 30 if len(num_text) <= 1 else max(30, 14 + len(num_text) * 9)
            return circle_w, 30
        lbl_w = _text_width(label.strip(), scale=1.08) + 26
        return lbl_w, 36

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


def _rect_intersection_area(a: Rect, b: Rect) -> int:
    x0 = a[0] if a[0] > b[0] else b[0]
    y0 = a[1] if a[1] > b[1] else b[1]
    x1 = a[2] if a[2] < b[2] else b[2]
    y1 = a[3] if a[3] < b[3] else b[3]
    if x1 <= x0 or y1 <= y0:
        return 0
    return (x1 - x0) * (y1 - y0)


def _expand(rect: Rect, pad: int) -> Rect:
    return (rect[0] - pad, rect[1] - pad, rect[2] + pad, rect[3] + pad)


def _to_xyxy(box: dict[str, Any]) -> Rect:
    x = int(round(box["x"]))
    y = int(round(box["y"]))
    w = max(1, int(round(box["width"])))
    h = max(1, int(round(box["height"])))
    return (x, y, x + w, y + h)


def _to_box_dict(box: dict[str, Any]) -> dict[str, int]:
    return {
        "x": int(round(box["x"])),
        "y": int(round(box["y"])),
        "width": max(1, int(round(box["width"]))),
        "height": max(1, int(round(box["height"]))),
    }


def _position_origin(
    pos: str,
    frame: Rect,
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


def _dist_to_frame(cand: Rect, frame: Rect) -> float:
    dx = max(0, frame[0] - cand[2], cand[0] - frame[2])
    dy = max(0, frame[1] - cand[3], cand[1] - frame[3])
    return float(dx + dy)


def _clamp_f(val: float, lo: float, hi: float) -> float:
    if lo > hi:
        return (lo + hi) * 0.5
    return max(lo, min(hi, val))


def _segment_intersects_rect(
    p0: tuple[float, float],
    p1: tuple[float, float],
    rect: Rect,
) -> bool:
    """Liang-Barsky segment vs axis-aligned rectangle intersection test."""
    x0, y0 = p0
    x1, y1 = p1
    rx0, ry0, rx1, ry1 = rect
    dx = x1 - x0
    dy = y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - rx0), (dx, rx1 - x0), (-dy, y0 - ry0), (dy, ry1 - y0)):
        if p == 0:
            if q < 0:
                return False
        else:
            r = q / p
            if p < 0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def _segments_intersect(
    a0: tuple[float, float],
    a1: tuple[float, float],
    b0: tuple[float, float],
    b1: tuple[float, float],
) -> bool:
    def _orient(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = _orient(a0, a1, b0)
    o2 = _orient(a0, a1, b1)
    o3 = _orient(b0, b1, a0)
    o4 = _orient(b0, b1, a1)
    return (o1 * o2 < 0) and (o3 * o4 < 0)


def _ray_rect_exit(cx: float, cy: float, tx: float, ty: float, rect: Rect, pad: float = 0.0) -> tuple[float, float]:
    """Point where the ray from center ``(cx, cy)`` toward ``(tx, ty)`` exits ``rect``."""
    dx = tx - cx
    dy = ty - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return cx, cy
    rx0, ry0, rx1, ry1 = rect[0] - pad, rect[1] - pad, rect[2] + pad, rect[3] + pad
    ts: list[float] = []
    if dx > 1e-6:
        ts.append((rx1 - cx) / dx)
    elif dx < -1e-6:
        ts.append((rx0 - cx) / dx)
    if dy > 1e-6:
        ts.append((ry1 - cy) / dy)
    elif dy < -1e-6:
        ts.append((ry0 - cy) / dy)
    pos_ts = [t for t in ts if t > 0]
    t = min(pos_ts) if pos_ts else 0.0
    return cx + dx * t, cy + dy * t


def _fmt(v: float) -> str:
    r = round(v, 1)
    if r == int(r):
        return str(int(r))
    return f"{r:.1f}"


def _build_arrow_geometry(
    pill: Rect,
    frame: Rect,
    arrow_style: str,
    *,
    avoid_rects: list[Rect] = (),
) -> dict[str, Any] | None:
    """Compute an SVG path string and endpoints from ``pill`` to ``frame``.

    Returns ``None`` if ``arrow_style == 'none'`` or ``pill`` overlaps/touches ``frame``
    with less than 8 px gap.
    """
    if arrow_style == "none":
        return None
    if _rect_intersection_area(pill, frame) > 0:
        return None
    if _dist_to_frame(pill, frame) < 8:
        return None

    px0, py0, px1, py1 = pill
    fx0, fy0, fx1, fy1 = frame
    pcx, pcy = (px0 + px1) * 0.5, (py0 + py1) * 0.5
    fcx, fcy = (fx0 + fx1) * 0.5, (fy0 + fy1) * 0.5

    # Small outward stand-off so the arrowhead kisses the frame outer edge cleanly.
    frame_gap = 2.0
    pill_inset_x = min(20.0, max(6.0, (px1 - px0) * 0.2))
    frame_inset_x = min(10.0, max(2.0, (fx1 - fx0) * 0.25))
    frame_inset_y = min(6.0, max(2.0, (fy1 - fy0) * 0.2))

    if arrow_style == "straight":
        sx, sy = _ray_rect_exit(pcx, pcy, fcx, fcy, pill, pad=0.0)
        ex, ey = _ray_rect_exit(fcx, fcy, pcx, pcy, frame, pad=frame_gap)
        return {
            "style": "straight",
            "path": f"M {_fmt(sx)} {_fmt(sy)} L {_fmt(ex)} {_fmt(ey)}",
            "start": [round(sx, 1), round(sy, 1)],
            "end": [round(ex, 1), round(ey, 1)],
            "startEdge": "center",
            "segments": [((sx, sy), (ex, ey))],
        }

    # Check axis overlap: strictly left/right or strictly above/below vs diagonal.
    y_overlap = min(py1, fy1) - max(py0, fy0)
    x_overlap = min(px1, fx1) - max(px0, fx0)

    if y_overlap > 0 and (px0 >= fx1 or px1 <= fx0):
        # Pill is to the right or left of the frame.
        if px0 >= fx1:
            sx, ex = float(px0), float(fx1) + frame_gap
        else:
            sx, ex = float(px1), float(fx0) - frame_gap
        sy = pcy
        ey = _clamp_f(pcy, fy0 + frame_inset_y, fy1 - frame_inset_y)
        span_x = abs(ex - sx)
        if abs(sy - ey) <= 5.0 or (arrow_style == "curved" and span_x < 28.0 and abs(sy - ey) <= 10.0):
            ey = sy = _clamp_f((sy + ey) * 0.5, fy0 + frame_inset_y, fy1 - frame_inset_y)
            path = f"M {_fmt(sx)} {_fmt(sy)} L {_fmt(ex)} {_fmt(ey)}"
            segs = [((sx, sy), (ex, ey))]
        elif arrow_style == "orthogonal":
            mx = (sx + ex) * 0.5
            path = f"M {_fmt(sx)} {_fmt(sy)} L {_fmt(mx)} {_fmt(sy)} L {_fmt(mx)} {_fmt(ey)} L {_fmt(ex)} {_fmt(ey)}"
            segs = [((sx, sy), (mx, sy)), ((mx, sy), (mx, ey)), ((mx, ey), (ex, ey))]
        else:
            # Smooth horizontal-entry cubic Bezier with enough tangent pull so the arrowhead stays crisp.
            sign = 1.0 if ex > sx else -1.0
            pull = max(span_x * 0.52, min(span_x * 0.85, 22.0))
            c1x = sx + sign * pull
            c2x = ex - sign * pull
            path = f"M {_fmt(sx)} {_fmt(sy)} C {_fmt(c1x)} {_fmt(sy)}, {_fmt(c2x)} {_fmt(ey)}, {_fmt(ex)} {_fmt(ey)}"
            segs = [((sx, sy), (c1x, sy)), ((c1x, sy), (c2x, ey)), ((c2x, ey), (ex, ey))]
        return {
            "style": arrow_style,
            "path": path,
            "start": [round(sx, 1), round(sy, 1)],
            "end": [round(ex, 1), round(ey, 1)],
            "startEdge": "left" if px0 >= fx1 else "right",
            "segments": segs,
        }

    if x_overlap > 0 and (py0 >= fy1 or py1 <= fy0):
        # Pill is below or above the frame.
        if py0 >= fy1:
            sy, ey = float(py0), float(fy1) + frame_gap
        else:
            sy, ey = float(py1), float(fy0) - frame_gap
        sx = _clamp_f(fcx, px0 + pill_inset_x, px1 - pill_inset_x)
        ex = _clamp_f(sx, fx0 + frame_inset_x, fx1 - frame_inset_x)
        span_y = abs(ey - sy)
        if abs(sx - ex) <= 5.0 or (arrow_style == "curved" and span_y < 28.0 and abs(sx - ex) <= 10.0):
            ex = sx = _clamp_f((sx + ex) * 0.5, fx0 + frame_inset_x, fx1 - frame_inset_x)
            path = f"M {_fmt(sx)} {_fmt(sy)} L {_fmt(ex)} {_fmt(ey)}"
            segs = [((sx, sy), (ex, ey))]
        elif arrow_style == "orthogonal":
            my = (sy + ey) * 0.5
            path = f"M {_fmt(sx)} {_fmt(sy)} L {_fmt(sx)} {_fmt(my)} L {_fmt(ex)} {_fmt(my)} L {_fmt(ex)} {_fmt(ey)}"
            segs = [((sx, sy), (sx, my)), ((sx, my), (ex, my)), ((ex, my), (ex, ey))]
        else:
            sign = 1.0 if ey > sy else -1.0
            pull = max(span_y * 0.52, min(span_y * 0.85, 22.0))
            c1y = sy + sign * pull
            c2y = ey - sign * pull
            path = f"M {_fmt(sx)} {_fmt(sy)} C {_fmt(sx)} {_fmt(c1y)}, {_fmt(ex)} {_fmt(c2y)}, {_fmt(ex)} {_fmt(ey)}"
            segs = [((sx, sy), (sx, c1y)), ((sx, c1y), (ex, c2y)), ((ex, c2y), (ex, ey))]
        return {
            "style": arrow_style,
            "path": path,
            "start": [round(sx, 1), round(sy, 1)],
            "end": [round(ex, 1), round(ey, 1)],
            "startEdge": "top" if py0 >= fy1 else "bottom",
            "segments": segs,
        }

    # Diagonal placement: compare HV (exit pill side -> enter frame top/bottom) vs
    # VH (exit pill top/bottom -> enter frame side) and pick the route with fewer collisions.
    def _diagonal_variant(mode: str) -> tuple[int, dict[str, Any]]:
        if mode == "hv":
            sx = float(px0) if pcx >= fcx else float(px1)
            sy = pcy
            ex = _clamp_f(fcx, fx0 + frame_inset_x, fx1 - frame_inset_x)
            ey = float(fy0) - frame_gap if pcy < fcy else float(fy1) + frame_gap
            cx, cy = ex, sy
        else:
            sx = _clamp_f(fcx, px0 + pill_inset_x, px1 - pill_inset_x)
            sy = float(py1) if pcy < fcy else float(py0)
            ex = float(fx1) + frame_gap if pcx >= fcx else float(fx0) - frame_gap
            ey = _clamp_f(fcy, fy0 + frame_inset_y, fy1 - frame_inset_y)
            cx, cy = sx, ey

        segs = [((sx, sy), (cx, cy)), ((cx, cy), (ex, ey))]
        hits = 0
        for rect in avoid_rects:
            if any(_segment_intersects_rect(a, b, rect) for a, b in segs):
                hits += 1
        if arrow_style == "orthogonal":
            path = f"M {_fmt(sx)} {_fmt(sy)} L {_fmt(cx)} {_fmt(cy)} L {_fmt(ex)} {_fmt(ey)}"
        else:
            path = f"M {_fmt(sx)} {_fmt(sy)} Q {_fmt(cx)} {_fmt(cy)}, {_fmt(ex)} {_fmt(ey)}"
        return hits, {
            "style": arrow_style,
            "path": path,
            "start": [round(sx, 1), round(sy, 1)],
            "end": [round(ex, 1), round(ey, 1)],
            "startEdge": ("left" if pcx >= fcx else "right") if mode == "hv" else ("bottom" if pcy < fcy else "top"),
            "segments": segs,
        }

    hits_hv, geom_hv = _diagonal_variant("hv")
    hits_vh, geom_vh = _diagonal_variant("vh")
    # Prefer HV on tie: exiting the narrow left/right edge of a wide pill looks cleanest.
    return geom_hv if hits_hv <= hits_vh else geom_vh


def resolve_effective_arrow(
    spec_arrow: str | None,
    global_arrow: str,
    callout_style: str,
    has_manual_offset: bool = False,
) -> str:
    """Resolve ``auto`` into a concrete arrow kind (``curved``, ``orthogonal``, ``straight`` or ``none``)."""
    raw = spec_arrow if spec_arrow is not None else global_arrow
    if raw == "auto":
        if callout_style == "guide" or has_manual_offset:
            return "curved"
        return "none"
    return raw


def _bbox_of_rects(rects: list[Rect]) -> Rect:
    return (
        min(r[0] for r in rects),
        min(r[1] for r in rects),
        max(r[2] for r in rects),
        max(r[3] for r in rects),
    )


def compute_crop_box(
    canvas_width: int,
    canvas_height: int,
    target_rects: list[dict[str, Any]],
    planned_items: list[dict[str, Any]] = (),
    *,
    padding: int = 48,
    callout_margin: int = 16,
) -> dict[str, int] | None:
    """Compute a clamped crop box around ``target_rects`` (plus padding) and any planned callouts/arrows."""
    if not target_rects:
        return None
    cw = max(1, int(round(canvas_width)))
    ch = max(1, int(round(canvas_height)))
    pad = max(0, int(padding))

    t_xyxy = [_to_xyxy(r) for r in target_rects]
    bx0, by0, bx1, by1 = _bbox_of_rects(t_xyxy)
    x0 = bx0 - pad
    y0 = by0 - pad
    x1 = bx1 + pad
    y1 = by1 + pad

    for item in planned_items:
        b = item.get("bounds")
        if isinstance(b, dict):
            rx0, ry0, rx1, ry1 = _to_xyxy(b)
            x0 = min(x0, rx0 - callout_margin)
            y0 = min(y0, ry0 - callout_margin)
            x1 = max(x1, rx1 + callout_margin)
            y1 = max(y1, ry1 + callout_margin)
        for fb in item.get("frames") or ():
            if isinstance(fb, dict):
                rx0, ry0, rx1, ry1 = _to_xyxy(fb)
                x0 = min(x0, rx0 - callout_margin)
                y0 = min(y0, ry0 - callout_margin)
                x1 = max(x1, rx1 + callout_margin)
                y1 = max(y1, ry1 + callout_margin)
        pill = item.get("pill")
        if isinstance(pill, dict):
            px0, py0, px1, py1 = _to_xyxy(pill)
            x0 = min(x0, px0 - callout_margin)
            y0 = min(y0, py0 - callout_margin)
            x1 = max(x1, px1 + callout_margin)
            y1 = max(y1, py1 + callout_margin)

    x0 = max(0, int(math.floor(x0)))
    y0 = max(0, int(math.floor(y0)))
    x1 = min(cw, int(math.ceil(x1)))
    y1 = min(ch, int(math.ceil(y1)))
    if x1 <= x0 or y1 <= y0:
        return None
    return {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}


def shift_planned_items(planned: list[dict[str, Any]], dx: int, dy: int) -> list[dict[str, Any]]:
    """Return a copy of ``planned`` shifted by ``(-dx, -dy)`` for cropped coordinate space."""
    if dx == 0 and dy == 0:
        return planned
    shifted: list[dict[str, Any]] = []
    for item in planned:
        copy = dict(item)
        b = item.get("bounds")
        if isinstance(b, dict):
            copy["bounds"] = {"x": b["x"] - dx, "y": b["y"] - dy, "width": b["width"], "height": b["height"]}
        if item.get("frames"):
            copy["frames"] = [
                {"x": fb["x"] - dx, "y": fb["y"] - dy, "width": fb["width"], "height": fb["height"]}
                for fb in item["frames"]
            ]
        if item.get("extraFrames"):
            copy["extraFrames"] = [
                {"x": fb["x"] - dx, "y": fb["y"] - dy, "width": fb["width"], "height": fb["height"]}
                for fb in item["extraFrames"]
            ]
        pill = item.get("pill")
        if isinstance(pill, dict):
            copy["pill"] = dict(pill, x=pill["x"] - dx, y=pill["y"] - dy)
        arrow = item.get("arrow")
        if isinstance(arrow, dict) and isinstance(copy.get("pill"), dict):
            target_b = copy.get("arrowTargetBounds")
            if isinstance(target_b, dict):
                shifted_target = {
                    "x": target_b["x"] - dx,
                    "y": target_b["y"] - dy,
                    "width": target_b["width"],
                    "height": target_b["height"],
                }
                copy["arrowTargetBounds"] = shifted_target
                geom = _build_arrow_geometry(
                    _to_xyxy(copy["pill"]),
                    _to_xyxy(shifted_target),
                    arrow["style"],
                )
                if geom is not None:
                    geom.pop("segments", None)
                    copy["arrow"] = geom
                else:
                    copy.pop("arrow", None)
            else:
                geom = _build_arrow_geometry(
                    _to_xyxy(copy["pill"]),
                    _to_xyxy(copy["bounds"]),
                    arrow["style"],
                )
                if geom is not None:
                    geom.pop("segments", None)
                    copy["arrow"] = geom
                else:
                    copy.pop("arrow", None)
        shifted.append(copy)
    return shifted


def layout_callouts(
    canvas_width: int,
    canvas_height: int,
    entries: list[dict[str, Any]],
    *,
    obstacles: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    break_strips: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    auto_number: bool = False,
    callout_style: str = "compact",
    callout_arrow: str = "auto",
    callout_palette: str = "single",
    focus_bounds: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Assign callout numbers, colors, non-overlapping pill placements, and optional SVG arrows.

    Each entry in ``entries`` must have ``bounds`` (``{x, y, width, height}``) and ``spec``
    (normalized highlight spec dict, or inline ``color``, ``label``, ``number``, ``labelPosition``).
    Entries with ``separateFrames`` also carry ``frames`` (list of individual bounds dicts).
    """
    cw = max(1, int(round(canvas_width)))
    ch = max(1, int(round(canvas_height)))
    canvas_area = cw * ch
    focus_rect = _to_xyxy(focus_bounds) if isinstance(focus_bounds, dict) else None

    # 1. Resolve effective numbers and colors.
    used_explicit_ints = {
        (e.get("spec") or e).get("number")
        for e in entries
        if type((e.get("spec") or e).get("number")) is int
    }
    next_auto = 1
    planned: list[dict[str, Any]] = []
    # Each entry may have 1 frame or N separate frames.
    entry_frames_list: list[list[Rect]] = []
    entry_arrows: list[str] = []
    entry_offsets: list[tuple[int, int] | None] = []

    for idx, entry in enumerate(entries):
        spec = entry.get("spec") if isinstance(entry.get("spec"), dict) else entry
        bounds = _to_box_dict(entry["bounds"])
        raw_frames = entry.get("frames")
        if isinstance(raw_frames, list) and len(raw_frames) > 0:
            item_frame_dicts = [_to_box_dict(fb) for fb in raw_frames if isinstance(fb, dict)]
        else:
            item_frame_dicts = [bounds]
        item_frames = [_to_xyxy(fb) for fb in item_frame_dicts]

        num = spec.get("number")
        if num is None and auto_number:
            while next_auto in used_explicit_ints:
                next_auto += 1
            num = next_auto
            used_explicit_ints.add(num)
            next_auto += 1

        label = spec.get("label")
        raw_color = spec.get("color")
        if raw_color:
            color = raw_color
        elif callout_palette == "distinct":
            color = DISTINCT_PALETTE[idx % len(DISTINCT_PALETTE)]
        else:
            color = DEFAULT_COLOR

        req_pos = spec.get("labelPosition") or "auto"
        raw_offset = spec.get("calloutOffset")
        offset: tuple[int, int] | None = None
        if isinstance(raw_offset, (list, tuple)) and len(raw_offset) == 2:
            offset = (int(raw_offset[0]), int(raw_offset[1]))

        eff_arrow = resolve_effective_arrow(
            spec.get("arrow"),
            callout_arrow,
            callout_style,
            has_manual_offset=offset is not None,
        )

        planned_item: dict[str, Any] = {
            "bounds": bounds,
            "color": color,
            "label": label,
            "number": num,
            "requestedPosition": req_pos,
            "calloutStyle": callout_style,
            "pill": None,
        }
        if isinstance(raw_frames, list) and len(raw_frames) > 0:
            planned_item["frames"] = item_frame_dicts
        for key in ("item", "items", "missingItems", "text", "row", "inCrop", "clipped"):
            if key in entry:
                planned_item[key] = entry[key]

        planned.append(planned_item)
        entry_frames_list.append(item_frames)
        entry_arrows.append(eff_arrow)
        entry_offsets.append(offset)

    # All individual highlight frames across all entries (for collision avoidance).
    all_frames_by_entry = entry_frames_list

    # Filter out huge backdrop/wrapper containers from DOM obstacles so only real UI controls block pills.
    dom_obs: list[Rect] = []
    for obs in obstacles:
        r = _to_xyxy(obs)
        area = (r[2] - r[0]) * (r[3] - r[1])
        if area <= 0 or area > canvas_area * 0.45:
            continue
        dom_obs.append(r)

    break_obs = [_to_xyxy(b) for b in break_strips if b.get("width", 0) > 0 and b.get("height", 0) > 0]
    placed_pills: list[Rect] = []
    placed_arrow_segments: list[list[tuple[tuple[float, float], tuple[float, float]]]] = []
    margin = 2

    # Place explicit positions / manual offsets first so auto callouts dodge them.
    order = sorted(
        range(len(planned)),
        key=lambda idx: (
            0 if (planned[idx]["requestedPosition"] != "auto" or entry_offsets[idx] is not None) else 1,
            idx,
        ),
    )

    for idx in order:
        item = planned[idx]
        my_frames = all_frames_by_entry[idx]
        primary_frame = my_frames[0]
        eff_arrow = entry_arrows[idx]
        offset = entry_offsets[idx]
        use_arrows = eff_arrow != "none"

        size = estimate_pill_size(item["number"], item["label"], style=callout_style)
        if size is None:
            if len(my_frames) > 1:
                item["extraFrames"] = item["frames"][1:]
            continue
        pw, ph = size
        req_pos = item["requestedPosition"]

        chosen_frame_idx = 0

        if offset is not None or req_pos != "auto":
            base_gap = 32 if use_arrows else 5
            if req_pos != "auto":
                ox, oy = _position_origin(req_pos, primary_frame, pw, ph, gap=base_gap)
            else:
                ox, oy = primary_frame[0], primary_frame[1]
            if offset is not None:
                ox += offset[0]
                oy += offset[1]
            cx, cy = _clamp_in_canvas(ox, oy, pw, ph, cw, ch, margin=margin)
            rect = (cx, cy, cx + pw, cy + ph)
            # Pick nearest frame for multi-frame groups.
            if len(my_frames) > 1:
                chosen_frame_idx = min(range(len(my_frames)), key=lambda fi: _dist_to_frame(rect, my_frames[fi]))
            placed_pills.append(rect)
            item["pill"] = {"x": cx, "y": cy, "width": pw, "height": ph, "position": req_pos}
        else:
            candidates: list[tuple[str, int, int, bool, float, int]] = []
            if not use_arrows:
                primary_outside = (
                    "top-left", "top-right", "right-top", "bottom-left", "bottom-right",
                    "left-top", "top", "bottom", "right", "left", "right-bottom", "left-bottom",
                )
                for fi, frame in enumerate(my_frames):
                    f_pen = float(fi * 8)
                    fx0, fy0, fx1, fy1 = frame
                    for rank, slot in enumerate(primary_outside):
                        ox, oy = _position_origin(slot, frame, pw, ph)
                        candidates.append((slot, ox, oy, False, f_pen + float(rank), fi))
                        clx, cly = _clamp_in_canvas(ox, oy, pw, ph, cw, ch, margin=margin)
                        if (clx, cly) != (ox, oy):
                            candidates.append((slot, clx, cly, False, f_pen + float(rank) + 3.0, fi))

                    step_x = max(24, pw // 2)
                    for dy_tag, y_edge in (("top", fy0 - ph - 5), ("bottom", fy1 + 5)):
                        if margin <= y_edge <= ch - ph - margin:
                            for shift in (-step_x, step_x, -2 * step_x, 2 * step_x):
                                for base_x in (fx0, fx1 - pw):
                                    sx = max(margin, min(max(margin, cw - pw - margin), base_x + shift))
                                    candidates.append((dy_tag, sx, y_edge, False, f_pen + 24.0, fi))
                    step_y = max(20, ph + 4)
                    for dx_tag, x_edge in (("right", fx1 + 5), ("left", fx0 - pw - 5)):
                        if margin <= x_edge <= cw - pw - margin:
                            for shift in (-step_y, step_y, -2 * step_y, 2 * step_y):
                                sy = max(margin, min(max(margin, ch - ph - margin), fy0 + shift))
                                candidates.append((dx_tag, x_edge, sy, False, f_pen + 26.0, fi))

                    for rank, slot in enumerate(("top-left", "top-right", "bottom-left", "bottom-right", "right-top", "left-top")):
                        ox, oy = _position_origin(slot, frame, pw, ph, gap=ph + 12)
                        clx, cly = _clamp_in_canvas(ox, oy, pw, ph, cw, ch, margin=margin)
                        candidates.append((slot, clx, cly, False, f_pen + 48.0 + rank, fi))

                    for rank, slot in enumerate(("inside-top-right", "inside-bottom-right", "inside-top-left", "inside-bottom-left")):
                        ox, oy = _position_origin(slot, frame, pw, ph)
                        clx, cly = _clamp_in_canvas(ox, oy, pw, ph, cw, ch, margin=margin)
                        candidates.append((slot, clx, cly, True, f_pen + 65.0 + rank, fi))
            else:
                # Arrow mode: search progressively wider rings to find open whitespace
                # so callout cards never cover adjacent controls.
                ring_slots = (
                    "right", "right-top", "top", "bottom", "top-left", "top-right",
                    "bottom-left", "bottom-right", "left", "left-top", "right-bottom", "left-bottom",
                )
                for fi, frame in enumerate(my_frames):
                    f_pen = float(fi * 6)
                    fx0, fy0, fx1, fy1 = frame
                    for ring_rank, gap in ((0.0, 22), (8.0, 38), (22.0, 78), (40.0, 136), (58.0, 200)):
                        for rank, slot in enumerate(ring_slots):
                            ox, oy = _position_origin(slot, frame, pw, ph, gap=gap)
                            clx, cly = _clamp_in_canvas(ox, oy, pw, ph, cw, ch, margin=margin)
                            candidates.append((slot, clx, cly, False, f_pen + ring_rank + rank * 0.8, fi))
                    # Horizontal and vertical corridor slides at arrow stand-off distances.
                    for gap_rank, gap in ((6.0, 22), (14.0, 38), (28.0, 82), (46.0, 145)):
                        for dy_tag, y_edge in (("top", fy0 - ph - gap), ("bottom", fy1 + gap)):
                            if margin <= y_edge <= ch - ph - margin:
                                for shift in (-160, -80, 80, 160, 240):
                                    sx = max(margin, min(max(margin, cw - pw - margin), fx0 + shift))
                                    candidates.append((dy_tag, sx, y_edge, False, f_pen + gap_rank + 6.0, fi))
                        for dx_tag, x_edge in (("right", fx1 + gap), ("left", fx0 - pw - gap)):
                            if margin <= x_edge <= cw - pw - margin:
                                for shift in (-90, -45, 45, 90, 150):
                                    sy = max(margin, min(max(margin, ch - ph - margin), fy0 + shift))
                                    candidates.append((dx_tag, x_edge, sy, False, f_pen + gap_rank + 6.0, fi))
                    # Inside fallback only for spacious containers (e.g. tables or chat panes)
                    # that comfortably fit the card without covering small buttons or single-line fields.
                    if (fx1 - fx0) >= pw + 32 and (fy1 - fy0) >= ph + 24:
                        for rank, slot in enumerate(("inside-top-right", "inside-bottom-right", "inside-top-left", "inside-bottom-left")):
                            ox, oy = _position_origin(slot, frame, pw, ph, inset=10)
                            clx, cly = _clamp_in_canvas(ox, oy, pw, ph, cw, ch, margin=margin)
                            candidates.append((slot, clx, cly, True, f_pen + 95.0 + rank, fi))

            # Filter obstacles relevant to this highlight's frames.
            relevant_obs: list[Rect] = []
            for obs in dom_obs:
                obs_area = max(1, (obs[2] - obs[0]) * (obs[3] - obs[1]))
                skip = False
                for mf in my_frames:
                    own_area = max(1, (mf[2] - mf[0]) * (mf[3] - mf[1]))
                    inter = _rect_intersection_area(obs, mf)
                    if inter >= own_area * 0.92 and obs_area >= own_area * 0.85:
                        skip = True
                        break
                if not skip:
                    relevant_obs.append(obs)

            best_score: float | None = None
            best_choice: tuple[int, int, str, int] | None = None
            seen_coords: set[tuple[int, int, bool, int]] = set()
            for slot, cx, cy, is_inside, base_rank, fi in candidates:
                key = (cx, cy, is_inside, fi)
                if key in seen_coords:
                    continue
                seen_coords.add(key)
                cand = (cx, cy, cx + pw, cy + ph)
                cand_halo = _expand(cand, 3)
                target_frame = my_frames[fi]

                in_x0 = max(margin, cand[0])
                in_y0 = max(margin, cand[1])
                in_x1 = min(cw - margin, cand[2])
                in_y1 = min(ch - margin, cand[3])
                in_area = max(0, in_x1 - in_x0) * max(0, in_y1 - in_y0)
                overflow = (pw * ph) - in_area
                score = overflow * 100_000.0

                for other_pill in placed_pills:
                    score += _rect_intersection_area(cand_halo, _expand(other_pill, 3 if use_arrows else 2)) * 50_000.0

                for brk in break_obs:
                    score += _rect_intersection_area(cand_halo, brk) * 10_000.0

                for other_idx, other_frames in enumerate(all_frames_by_entry):
                    for ofi, other_frame in enumerate(other_frames):
                        if other_idx == idx and ofi == fi:
                            if not is_inside:
                                score += _rect_intersection_area(cand, other_frame) * 4_000.0
                        else:
                            score += _rect_intersection_area(cand_halo, _expand(other_frame, 2)) * 5_000.0

                for obs in relevant_obs:
                    if is_inside:
                        score += _rect_intersection_area(cand, obs) * 800.0
                    else:
                        score += _rect_intersection_area(cand, obs) * (1_200.0 if use_arrows else 1_000.0)

                dist = _dist_to_frame(cand, target_frame)
                if use_arrows and not is_inside and dist < 14:
                    # Keep a minimum readable arrow stem when arrows are active.
                    score += (14.0 - dist) * 120.0

                if focus_rect is not None:
                    score += 0.6 * _dist_to_frame(cand, focus_rect)

                if use_arrows and not is_inside and placed_pills:
                    # Quick line-crossing check against already placed pills and arrows.
                    p_center = ((cand[0] + cand[2]) * 0.5, (cand[1] + cand[3]) * 0.5)
                    f_center = ((target_frame[0] + target_frame[2]) * 0.5, (target_frame[1] + target_frame[3]) * 0.5)
                    for op in placed_pills:
                        if _segment_intersects_rect(p_center, f_center, op):
                            score += 25_000.0
                    for prev_segs in placed_arrow_segments:
                        if any(_segments_intersect(p_center, f_center, a, b) for a, b in prev_segs):
                            score += 6_000.0

                score += base_rank + (0.35 if use_arrows else 0.25) * dist

                if best_score is None or score < best_score:
                    best_score = score
                    best_choice = (cx, cy, slot, fi)

            assert best_choice is not None
            bx, by, chosen_slot, chosen_frame_idx = best_choice
            bx, by = _clamp_in_canvas(bx, by, pw, ph, cw, ch, margin=margin)
            rect = (bx, by, bx + pw, by + ph)
            placed_pills.append(rect)
            public_slot = chosen_slot.split("-")[0] if chosen_slot in (
                "right-top", "right-bottom", "left-top", "left-bottom"
            ) else chosen_slot
            item["pill"] = {"x": bx, "y": by, "width": pw, "height": ph, "position": public_slot}

        # Record separate frames (primary gets arrow, extras get mini number badges).
        target_frame = my_frames[chosen_frame_idx]
        if len(my_frames) > 1:
            all_frame_dicts = item["frames"]
            item["arrowTargetBounds"] = all_frame_dicts[chosen_frame_idx]
            item["extraFrames"] = [fb for fi, fb in enumerate(all_frame_dicts) if fi != chosen_frame_idx]

        # Build SVG arrow geometry if enabled and pill is outside the target frame.
        if use_arrows and item["pill"] is not None:
            avoid = [op for op in placed_pills[:-1]]
            for oi, oframes in enumerate(all_frames_by_entry):
                if oi != idx:
                    avoid.extend(oframes)
            geom = _build_arrow_geometry(
                _to_xyxy(item["pill"]),
                target_frame,
                eff_arrow,
                avoid_rects=avoid,
            )
            if geom is not None:
                placed_arrow_segments.append(geom.pop("segments"))
                item["arrow"] = geom

    return planned
