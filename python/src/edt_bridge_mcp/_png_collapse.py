"""Pure-Python PNG codec, empty vertical band collapsing and wavy break-line drawing.

Detects tall vertically-invariant background bands (such as empty table fillers, blank
multiline fields, or empty window padding), cuts them out, draws a smooth anti-aliased
double wavy break line, and remaps highlight and obstacle coordinates in CSS pixels.

Uses only the Python standard library (``struct``, ``zlib``, ``math``) so ``edt-bridge-mcp``
requires no Pillow dependency.
"""
from __future__ import annotations

import math
import struct
import zlib
from typing import Any

DEFAULT_COLLAPSE_EMPTY: dict[str, int] = {
    "minHeight": 80,
    "keepTop": 16,
    "keepBottom": 16,
    "tolerance": 6,
    "maxBands": 4,
}

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_LIGHT_WAVE_RGB = (150, 156, 163)
_LIGHT_GAP_RGB = (248, 249, 250)
_DARK_WAVE_RGB = (132, 138, 148)
_DARK_GAP_RGB = (34, 37, 42)


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def decode_png_rgb(png_bytes: bytes) -> tuple[int, int, bytes]:
    """Decode an 8-bit RGB, RGBA, Grayscale or Grayscale+Alpha PNG into packed RGB bytes."""
    if not png_bytes.startswith(_PNG_SIGNATURE):
        raise ValueError("input is not a valid PNG image")
    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    idat = bytearray()
    total = len(png_bytes)
    while pos + 8 <= total:
        length = struct.unpack(">I", png_bytes[pos:pos + 4])[0]
        chunk_type = png_bytes[pos + 4:pos + 8]
        data = png_bytes[pos + 8:pos + 8 + length]
        pos += 12 + length
        if chunk_type == b"IHDR":
            if len(data) < 13:
                raise ValueError("truncated PNG IHDR chunk")
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", data[:13])
        elif chunk_type == b"IDAT":
            idat.extend(data)
        elif chunk_type == b"IEND":
            break
    if width <= 0 or height <= 0:
        raise ValueError("PNG has empty dimensions")
    if interlace != 0:
        raise ValueError(f"unsupported interlaced PNG: interlace={interlace}")
    if bit_depth != 8 or color_type not in (0, 2, 4, 6):
        raise ValueError(f"unsupported PNG format: bit_depth={bit_depth}, color_type={color_type}")
    bpp = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
    stride = width * bpp
    raw = zlib.decompress(bytes(idat))
    if len(raw) < height * (stride + 1):
        raise ValueError("truncated PNG image data")
    out = bytearray(width * height * 3)
    prev = bytearray(stride)
    opaque_alpha = b"\xff" * width
    offset = 0
    for y in range(height):
        filt = raw[offset]
        offset += 1
        row = bytearray(raw[offset:offset + stride])
        offset += stride
        if filt == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        elif filt != 0:
            raise ValueError(f"unsupported PNG scanline filter: {filt}")
        prev = row
        dst = y * width * 3
        if color_type == 2:
            out[dst:dst + stride] = row
        elif color_type == 6:
            # Drop alpha channel (fast slice path for opaque rows, composite over white otherwise).
            row_end = dst + width * 3
            if row[3::4] == opaque_alpha:
                out[dst:row_end:3] = row[0::4]
                out[dst + 1:row_end:3] = row[1::4]
                out[dst + 2:row_end:3] = row[2::4]
            else:
                for x in range(width):
                    s = x * 4
                    d = dst + x * 3
                    alpha = row[s + 3]
                    if alpha == 255:
                        out[d] = row[s]
                        out[d + 1] = row[s + 1]
                        out[d + 2] = row[s + 2]
                    elif alpha == 0:
                        out[d] = out[d + 1] = out[d + 2] = 255
                    else:
                        inv = 255 - alpha
                        out[d] = (row[s] * alpha + 255 * inv) // 255
                        out[d + 1] = (row[s + 1] * alpha + 255 * inv) // 255
                        out[d + 2] = (row[s + 2] * alpha + 255 * inv) // 255
        elif color_type == 0:
            row_end = dst + width * 3
            out[dst:row_end:3] = row
            out[dst + 1:row_end:3] = row
            out[dst + 2:row_end:3] = row
        else:
            for x in range(width):
                v = row[x * 2]
                alpha = row[x * 2 + 1]
                if alpha == 0:
                    c = 255
                elif alpha == 255:
                    c = v
                else:
                    c = (v * alpha + 255 * (255 - alpha)) // 255
                d = dst + x * 3
                out[d] = out[d + 1] = out[d + 2] = c
    return width, height, bytes(out)


def encode_png_rgb(rgb: bytes, width: int, height: int) -> bytes:
    """Encode packed 24-bit RGB bytes (``width * height * 3``) into a PNG image."""
    row_bytes = width * 3
    scanline = row_bytes + 1
    filtered = bytearray(scanline * height)
    for y in range(height):
        src_start = y * row_bytes
        dst_start = y * scanline + 1
        filtered[dst_start:dst_start + row_bytes] = rgb[src_start:src_start + row_bytes]
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        _PNG_SIGNATURE
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(bytes(filtered), level=6))
        + _chunk(b"IEND", b"")
    )


def break_strip_height(width: int) -> int:
    """Height of the double wavy break strip in image pixels."""
    return max(20, min(36, width // 50))


def _row_is_background_dominated(rgb: bytes, row_offset: int, sample_xs: list[int], tolerance: int) -> bool:
    """True when at least 85% of sampled pixels on the row share one dominant flat color."""
    n = len(sample_xs)
    if n < 4:
        return True
    # Probe three interior quantiles as candidate dominant background colors.
    probes = (sample_xs[n // 4], sample_xs[n // 2], sample_xs[(3 * n) // 4])
    best = 0
    seen: list[tuple[int, int, int]] = []
    for px in probes:
        idx = row_offset + px * 3
        ref = (rgb[idx], rgb[idx + 1], rgb[idx + 2])
        if any(abs(ref[0] - s[0]) <= tolerance and abs(ref[1] - s[1]) <= tolerance
               and abs(ref[2] - s[2]) <= tolerance for s in seen):
            continue
        seen.append(ref)
        r0, g0, b0 = ref
        hits = 0
        for x in sample_xs:
            p = row_offset + x * 3
            if (abs(rgb[p] - r0) <= tolerance
                    and abs(rgb[p + 1] - g0) <= tolerance
                    and abs(rgb[p + 2] - b0) <= tolerance):
                hits += 1
        if hits > best:
            best = hits
            if best * 100 >= n * 85:
                return True
    return best * 100 >= n * 85


def _rows_match(rgb: bytes, row_a: int, row_b: int, dense_xs: list[int], tolerance: int, max_mismatches: int) -> bool:
    """True when two scanlines match across almost all sampled columns within ``tolerance``."""
    mismatches = 0
    for x in dense_xs:
        pa = row_a + x * 3
        pb = row_b + x * 3
        if (abs(rgb[pa] - rgb[pb]) > tolerance
                or abs(rgb[pa + 1] - rgb[pb + 1]) > tolerance
                or abs(rgb[pa + 2] - rgb[pb + 2]) > tolerance):
            mismatches += 1
            if mismatches > max_mismatches:
                return False
    return True


def detect_empty_bands(
    rgb: bytes,
    width: int,
    height: int,
    *,
    min_height: int = 80,
    keep_top: int = 16,
    keep_bottom: int = 16,
    tolerance: int = 6,
    max_bands: int = 4,
    break_height: int | None = None,
) -> list[tuple[int, int]]:
    """Find ``(cut_top, cut_bottom)`` pixel ranges of tall vertically-invariant empty bands."""
    if width < 8 or height < max(24, min_height):
        return []
    strip_h = break_strip_height(width) if break_height is None else max(12, int(break_height))
    row_bytes = width * 3
    step_bg = max(1, width // 128)
    sample_xs = list(range(0, width, step_bg))
    step_v = max(1, width // 320)
    dense_xs = list(range(0, width, step_v))
    max_mismatches = max(1, len(dense_xs) // 200)

    empty_row = [False] * height
    prev_bg = _row_is_background_dominated(rgb, 0, sample_xs, tolerance)
    for y in range(1, height):
        cur_off = y * row_bytes
        prev_off = cur_off - row_bytes
        if _rows_match(rgb, prev_off, cur_off, dense_xs, tolerance, max_mismatches):
            if prev_bg or _row_is_background_dominated(rgb, cur_off, sample_xs, tolerance):
                empty_row[y] = True
                prev_bg = True
                continue
        prev_bg = _row_is_background_dominated(rgb, cur_off, sample_xs, tolerance)

    candidates: list[tuple[int, int, int]] = []
    run_start: int | None = None
    for y in range(height + 1):
        flag = empty_row[y] if y < height else False
        if flag and run_start is None:
            # Row y matched row y-1, so the uniform band starts at y-1.
            run_start = max(0, y - 1)
        elif not flag and run_start is not None:
            run_end = y
            run_len = run_end - run_start
            # Skip a pure empty margin at the very top (nothing above to separate from).
            if run_start > 0 and run_len >= min_height:
                cut_top = run_start + keep_top
                cut_bottom = run_end - keep_bottom
                if cut_bottom - cut_top >= strip_h + 12:
                    candidates.append((cut_bottom - cut_top, cut_top, cut_bottom))
            run_start = None

    if not candidates:
        return []
    # Keep up to max_bands tallest bands, then order top-to-bottom.
    candidates.sort(key=lambda item: item[0], reverse=True)
    selected = sorted((top, bottom) for _, top, bottom in candidates[:max_bands])
    return selected


def draw_wavy_break_strip(top_row: bytes, bottom_row: bytes, width: int, strip_height: int) -> bytes:
    """Render an anti-aliased double wavy break strip separating ``top_row`` and ``bottom_row``."""
    step = max(1, width // 64)
    luma_sum = 0
    luma_cnt = 0
    for x in range(0, width, step):
        p = x * 3
        luma_sum += (top_row[p] * 299 + top_row[p + 1] * 587 + top_row[p + 2] * 114) // 1000
        luma_cnt += 1
    avg_luma = luma_sum / max(1, luma_cnt)
    if avg_luma >= 128:
        wave_r, wave_g, wave_b = _LIGHT_WAVE_RGB
        gap_r, gap_g, gap_b = _LIGHT_GAP_RGB
    else:
        wave_r, wave_g, wave_b = _DARK_WAVE_RGB
        gap_r, gap_g, gap_b = _DARK_GAP_RGB

    period = max(48.0, width / 24.0)
    omega = 2.0 * math.pi / period
    amplitude = max(2.2, min(strip_height * 0.22, strip_height / 5.2))
    stroke = max(1.5, min(3.2, width / 700.0))
    half_stroke = stroke * 0.5
    c1 = amplitude + half_stroke + 1.5
    c2 = strip_height - amplitude - half_stroke - 1.5
    if c2 - c1 < 4.0:
        mid = strip_height * 0.5
        c1 = mid - 2.0
        c2 = mid + 2.0

    # Precompute sine wave positions and perpendicular distance scaling per column.
    w1 = [0.0] * width
    w2 = [0.0] * width
    inv_norm = [1.0] * width
    for x in range(width):
        angle = omega * x
        offset = amplitude * math.sin(angle)
        w1[x] = c1 + offset
        w2[x] = c2 + offset
        slope = amplitude * omega * math.cos(angle)
        inv_norm[x] = 1.0 / math.hypot(1.0, slope)

    out = bytearray(width * strip_height * 3)
    for y in range(strip_height):
        yf = float(y)
        row_out = y * width * 3
        for x in range(width):
            y1 = w1[x]
            y2 = w2[x]
            px = x * 3
            if yf < y1:
                br, bg, bb = top_row[px], top_row[px + 1], top_row[px + 2]
            elif yf > y2:
                br, bg, bb = bottom_row[px], bottom_row[px + 1], bottom_row[px + 2]
            else:
                br, bg, bb = gap_r, gap_g, gap_b

            d1 = abs(yf - y1) * inv_norm[x]
            d2 = abs(yf - y2) * inv_norm[x]
            d = d1 if d1 < d2 else d2
            alpha = half_stroke + 0.65 - d
            dst = row_out + px
            if alpha <= 0.0:
                out[dst] = br
                out[dst + 1] = bg
                out[dst + 2] = bb
            elif alpha >= 1.0:
                out[dst] = wave_r
                out[dst + 1] = wave_g
                out[dst + 2] = wave_b
            else:
                inv = 1.0 - alpha
                out[dst] = int(br * inv + wave_r * alpha + 0.5)
                out[dst + 1] = int(bg * inv + wave_g * alpha + 0.5)
                out[dst + 2] = int(bb * inv + wave_b * alpha + 0.5)
    return bytes(out)


def remap_y(y: float, cuts: list[tuple[float, float, float]]) -> float:
    """Map a Y coordinate through ordered non-overlapping ``(cut_top, cut_bottom, strip_h)`` cuts."""
    shift = 0.0
    for c_top, c_bot, strip_h in cuts:
        if y <= c_top:
            break
        if y < c_bot:
            span = max(1.0, c_bot - c_top)
            return c_top - shift + ((y - c_top) / span) * strip_h
        shift += (c_bot - c_top) - strip_h
    return y - shift


def remap_rect(
    rect: dict[str, Any],
    cuts: list[tuple[float, float, float]],
    new_height: int,
) -> dict[str, Any]:
    """Remap a ``{x, y, width, height}`` rectangle through collapsed vertical cuts."""
    y0 = float(rect["y"])
    y1 = y0 + float(rect["height"])
    ny0 = max(0, min(new_height - 1, int(round(remap_y(y0, cuts)))))
    ny1 = max(ny0 + 1, min(new_height, int(round(remap_y(y1, cuts)))))
    return {
        "x": int(rect["x"]),
        "y": ny0,
        "width": int(rect["width"]),
        "height": max(1, ny1 - ny0),
    }


def collapse_empty_png(
    png_bytes: bytes,
    config: dict[str, int],
    *,
    scale_factor: float = 1.0,
    boxes: list[dict[str, Any]] | None = None,
    obstacles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Collapse tall empty vertical bands in ``png_bytes`` and remap CSS-pixel geometry.

    Returns a dict with:
    - ``pngBytes``: resulting PNG bytes (unchanged if no bands qualified)
    - ``width``, ``height``: resulting PNG dimensions in image pixels
    - ``cssWidth``, ``cssHeight``: resulting dimensions in CSS pixels
    - ``collapsedBands``: list of ``{originalTop, originalBottom, top, bottom, removedHeight}`` in CSS px
    - ``breakStrips``: list of ``{x, y, width, height}`` obstacle rects for break lines in CSS px
    - ``boxes``: remapped highlight entries (preserving all non-``bounds`` fields)
    - ``obstacles``: remapped obstacle rects in CSS px
    """
    factor = max(0.5, float(scale_factor or 1.0))
    width, height, rgb = decode_png_rgb(png_bytes)
    css_width = max(1, int(round(width / factor)))
    css_height = max(1, int(round(height / factor)))

    min_h_px = max(20, int(round(config["minHeight"] * factor)))
    keep_top_px = max(0, int(round(config["keepTop"] * factor)))
    keep_bot_px = max(0, int(round(config["keepBottom"] * factor)))
    tolerance = int(config["tolerance"])
    max_bands = int(config["maxBands"])
    strip_h_px = break_strip_height(width)

    cuts_px = detect_empty_bands(
        rgb,
        width,
        height,
        min_height=min_h_px,
        keep_top=keep_top_px,
        keep_bottom=keep_bot_px,
        tolerance=tolerance,
        max_bands=max_bands,
        break_height=strip_h_px,
    )
    if not cuts_px:
        return {
            "pngBytes": png_bytes,
            "width": width,
            "height": height,
            "cssWidth": css_width,
            "cssHeight": css_height,
            "collapsedBands": [],
            "breakStrips": [],
            "boxes": list(boxes) if boxes is not None else [],
            "obstacles": list(obstacles) if obstacles is not None else [],
        }

    row_bytes = width * 3
    chunks: list[bytes] = []
    cursor = 0
    for cut_top, cut_bottom in cuts_px:
        if cut_top > cursor:
            chunks.append(rgb[cursor * row_bytes:cut_top * row_bytes])
        top_idx = max(0, cut_top - 1) * row_bytes
        bot_idx = min(height - 1, cut_bottom) * row_bytes
        chunks.append(
            draw_wavy_break_strip(
                rgb[top_idx:top_idx + row_bytes],
                rgb[bot_idx:bot_idx + row_bytes],
                width,
                strip_h_px,
            )
        )
        cursor = cut_bottom
    if cursor < height:
        chunks.append(rgb[cursor * row_bytes:height * row_bytes])

    new_rgb = b"".join(chunks)
    new_height_px = len(new_rgb) // row_bytes
    new_css_height = max(1, int(round(new_height_px / factor)))
    new_png = encode_png_rgb(new_rgb, width, new_height_px)

    cuts_css = [(c_top / factor, c_bot / factor, strip_h_px / factor) for c_top, c_bot in cuts_px]
    collapsed_bands: list[dict[str, int]] = []
    break_strips: list[dict[str, int]] = []
    shift_css = 0.0
    for c_top_css, c_bot_css, strip_h_css in cuts_css:
        new_top = max(0, int(round(c_top_css - shift_css)))
        new_h = max(1, int(round(strip_h_css)))
        new_bot = min(new_css_height, new_top + new_h)
        removed = max(0, int(round((c_bot_css - c_top_css) - strip_h_css)))
        collapsed_bands.append({
            "originalTop": int(round(c_top_css)),
            "originalBottom": int(round(c_bot_css)),
            "top": new_top,
            "bottom": new_bot,
            "removedHeight": removed,
        })
        break_strips.append({
            "x": 0,
            "y": new_top,
            "width": css_width,
            "height": max(1, new_bot - new_top),
        })
        shift_css += (c_bot_css - c_top_css) - strip_h_css

    remapped_boxes: list[dict[str, Any]] = []
    for entry in (boxes or []):
        remapped = dict(entry)
        if isinstance(entry.get("bounds"), dict):
            remapped["bounds"] = remap_rect(entry["bounds"], cuts_css, new_css_height)
        if isinstance(entry.get("frames"), list):
            remapped["frames"] = [
                remap_rect(fb, cuts_css, new_css_height) if isinstance(fb, dict) else fb
                for fb in entry["frames"]
            ]
        remapped_boxes.append(remapped)

    remapped_obstacles = [remap_rect(obs, cuts_css, new_css_height) for obs in (obstacles or [])]

    return {
        "pngBytes": new_png,
        "width": width,
        "height": new_height_px,
        "cssWidth": css_width,
        "cssHeight": new_css_height,
        "collapsedBands": collapsed_bands,
        "breakStrips": break_strips,
        "boxes": remapped_boxes,
        "obstacles": remapped_obstacles,
    }


def crop_png_rgb(
    png_bytes: bytes,
    crop_box: dict[str, int],
    *,
    scale_factor: float = 1.0,
) -> tuple[bytes, int, int]:
    """Crop RGB ``png_bytes`` to CSS ``crop_box`` at ``scale_factor``; return ``(png, px_w, px_h)``."""
    width, height, rgb = decode_png_rgb(png_bytes)
    factor = max(0.5, float(scale_factor or 1.0))
    x0 = max(0, min(width - 1, int(round(crop_box["x"] * factor))))
    y0 = max(0, min(height - 1, int(round(crop_box["y"] * factor))))
    x1 = max(x0 + 1, min(width, int(round((crop_box["x"] + crop_box["width"]) * factor))))
    y1 = max(y0 + 1, min(height, int(round((crop_box["y"] + crop_box["height"]) * factor))))
    out_w = x1 - x0
    out_h = y1 - y0
    row_bytes = width * 3
    x0_b = x0 * 3
    x1_b = x1 * 3
    chunks = [rgb[y * row_bytes + x0_b:y * row_bytes + x1_b] for y in range(y0, y1)]
    return encode_png_rgb(b"".join(chunks), out_w, out_h), out_w, out_h
