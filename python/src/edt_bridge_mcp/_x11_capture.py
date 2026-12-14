"""Write the private Xvfb display to PNG in a bounded subprocess.

When ``--crop-to-form`` is given, trim the black Xvfb padding around the 1C client
window and crop away the surrounding client chrome (sidebar, top tabs bar, right
toolbar in Version 8.5; caption bar, sections bar and opened windows bar in Taxi).
Floating dialog windows stacked above the main window are kept as-is.
"""
from __future__ import annotations

import argparse
import ctypes as c
import json
import struct
import sys
import zlib
from pathlib import Path

_IS_VIEWABLE = 2


class _XImage(c.Structure):
    _fields_ = [
        ("width", c.c_int), ("height", c.c_int), ("xoffset", c.c_int), ("format", c.c_int),
        ("data", c.c_void_p), ("byte_order", c.c_int), ("bitmap_unit", c.c_int),
        ("bitmap_bit_order", c.c_int), ("bitmap_pad", c.c_int), ("depth", c.c_int),
        ("bytes_per_line", c.c_int), ("bits_per_pixel", c.c_int), ("red_mask", c.c_ulong),
        ("green_mask", c.c_ulong), ("blue_mask", c.c_ulong),
    ]


class _XWindowAttributes(c.Structure):
    _fields_ = [
        ("x", c.c_int), ("y", c.c_int), ("width", c.c_int), ("height", c.c_int),
        ("border_width", c.c_int), ("depth", c.c_int), ("visual", c.c_void_p),
        ("root", c.c_ulong), ("c_class", c.c_int), ("bit_gravity", c.c_int),
        ("win_gravity", c.c_int), ("backing_store", c.c_int),
        ("backing_planes", c.c_ulong), ("backing_pixel", c.c_ulong),
        ("save_under", c.c_int), ("colormap", c.c_ulong),
        ("map_installed", c.c_int), ("map_state", c.c_int),
        ("all_event_masks", c.c_long), ("your_event_mask", c.c_long),
        ("do_not_propagate_mask", c.c_long), ("override_redirect", c.c_int),
        ("screen", c.c_void_p),
    ]


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data)))


def encode_png(rgb: bytes, width: int, height: int) -> bytes:
    """Encode packed 24-bit RGB bytes (width * height * 3) as a PNG image."""
    row_bytes = width * 3
    scanline = row_bytes + 1
    filtered = bytearray(scanline * height)
    for y in range(height):
        src_start = y * row_bytes
        dst_start = y * scanline + 1
        filtered[dst_start:dst_start + row_bytes] = rgb[src_start:src_start + row_bytes]
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(filtered)) + _chunk(b"IEND", b""))


def crop_rgb(rgb: bytes, width: int, height: int, box: tuple[int, int, int, int]) -> tuple[bytes, int, int]:
    """Slice a packed 24-bit RGB buffer to (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = box
    x0 = max(0, min(width, x0))
    y0 = max(0, min(height, y0))
    x1 = max(x0, min(width, x1))
    y1 = max(y0, min(height, y1))
    new_w, new_h = x1 - x0, y1 - y0
    if new_w <= 0 or new_h <= 0:
        return rgb, width, height
    if x0 == 0 and y0 == 0 and x1 == width and y1 == height:
        return rgb, width, height
    src_stride = width * 3
    dst_stride = new_w * 3
    out = bytearray(dst_stride * new_h)
    col_off = x0 * 3
    for row in range(new_h):
        s0 = (y0 + row) * src_stride + col_off
        d0 = row * dst_stride
        out[d0:d0 + dst_stride] = rgb[s0:s0 + dst_stride]
    return bytes(out), new_w, new_h


def _close(a: tuple[int, int, int], b: tuple[int, int, int], tol: int = 4) -> bool:
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol and abs(a[2] - b[2]) <= tol


def _is_neutral(color: tuple[int, int, int], max_chroma: int = 14) -> bool:
    return max(color) - min(color) <= max_chroma


def _is_white(color: tuple[int, int, int], thresh: int = 248) -> bool:
    return color[0] >= thresh and color[1] >= thresh and color[2] >= thresh


def _pix(rgb: bytes, width: int, x: int, y: int) -> tuple[int, int, int]:
    idx = (y * width + x) * 3
    return rgb[idx], rgb[idx + 1], rgb[idx + 2]


def find_non_black_bbox(rgb: bytes, width: int, height: int, thresh: int = 8) -> tuple[int, int, int, int] | None:
    """Tight bounding box (x0, y0, x1, y1) of pixels brighter than ``thresh``."""
    row_bytes = width * 3
    top = None
    for y in range(height):
        start = y * row_bytes
        if max(rgb[start:start + row_bytes]) > thresh:
            top = y
            break
    if top is None:
        return None
    bottom = top + 1
    for y in range(height - 1, top - 1, -1):
        start = y * row_bytes
        if max(rgb[start:start + row_bytes]) > thresh:
            bottom = y + 1
            break
    left = width
    right = 0
    for y in range(top, bottom):
        base = y * row_bytes
        for x in range(left):
            i = base + x * 3
            if rgb[i] > thresh or rgb[i + 1] > thresh or rgb[i + 2] > thresh:
                left = x
                break
        for x in range(width - 1, right - 1, -1):
            i = base + x * 3
            if rgb[i] > thresh or rgb[i + 1] > thresh or rgb[i + 2] > thresh:
                right = x + 1
                break
        if left == 0 and right == width:
            break
    if right <= left or bottom <= top:
        return None
    return left, top, right, bottom


def _detect_v85(rgb: bytes, width: int, x0: int, y0: int, x1: int, y1: int) -> tuple[int, int, int, int] | None:
    """Detect the active form card inside a Version 8.5 thin client main window."""
    ww, wh = x1 - x0, y1 - y0
    if ww < 320 or wh < 200:
        return None
    anchors = [
        _pix(rgb, width, x0 + 4, y0 + 4),
        _pix(rgb, width, x0 + 4, y1 - 5),
        _pix(rgb, width, x1 - 5, y0 + 4),
        _pix(rgb, width, x1 - 5, y1 - 5),
        _pix(rgb, width, x0 + 4, y0 + wh // 2),
        _pix(rgb, width, x1 - 5, y0 + wh // 2),
    ]
    shell_bg = None
    for cand in anchors:
        if _is_neutral(cand, 12) and sum(1 for a in anchors if _close(a, cand, 4)) >= 4:
            shell_bg = cand
            break
    if shell_bg is None:
        return None

    y_lo = y0 + max(60, int(wh * 0.15))
    y_hi = y1 - max(10, int(wh * 0.03))
    ys = range(y_lo, y_hi, 2)
    n_y = len(ys)
    if n_y < 20:
        return None

    def col_shell_frac(x: int) -> float:
        return sum(1 for y in ys if _close(_pix(rgb, width, x, y), shell_bg, 4)) / n_y

    left = x0
    max_left = x0 + int(ww * 0.45)
    last_shell = None
    for x in range(x0 + 14, max_left):
        frac = col_shell_frac(x)
        if frac >= 0.85:
            last_shell = x
        elif last_shell is not None and x - last_shell <= 2 and frac <= 0.20 and col_shell_frac(x + 1) <= 0.20:
            left = x
            break

    right = x1
    min_right = x1 - int(ww * 0.30)
    last_shell = None
    for x in range(x1 - 14, min_right, -1):
        frac = col_shell_frac(x)
        if frac >= 0.85:
            last_shell = x
        elif last_shell is not None and last_shell - x <= 2 and frac <= 0.20 and col_shell_frac(x - 1) <= 0.20:
            right = x + 1
            break

    if right - left < max(200, int(ww * 0.40)):
        return None

    samples = []
    for y in ys:
        samples.append(_pix(rgb, width, min(right - 1, left + 2), y))
        samples.append(_pix(rgb, width, max(left, right - 3), y))
    buckets: dict[tuple[int, int, int], int] = {}
    for color in samples:
        if _close(color, shell_bg, 6):
            continue
        key = (color[0] // 4, color[1] // 4, color[2] // 4)
        buckets[key] = buckets.get(key, 0) + 1
    if not buckets:
        return None
    best_key = max(buckets, key=buckets.__getitem__)
    card_bg = next(c for c in samples if (c[0] // 4, c[1] // 4, c[2] // 4) == best_key)
    if max(abs(card_bg[i] - shell_bg[i]) for i in range(3)) < 8:
        return None

    xs = range(left + 24, right - 24, 2)
    n_x = len(xs)
    if n_x < 40:
        return None
    top = y0
    max_top = min(y0 + 160, y0 + int(wh * 0.30))
    last_gap = None
    for y in range(y0, max_top):
        s_frac = sum(1 for x in xs if _close(_pix(rgb, width, x, y), shell_bg, 4)) / n_x
        if s_frac >= 0.85:
            last_gap = y
        elif last_gap is not None and y - last_gap <= 3:
            c_frac = sum(1 for x in xs if _close(_pix(rgb, width, x, y), card_bg, 5)) / n_x
            if c_frac >= 0.85:
                top = y
                break

    bottom = y1
    if sum(1 for x in xs if _close(_pix(rgb, width, x, y1 - 4), shell_bg, 4)) / n_x >= 0.85:
        for y in range(y1 - 4, max(top + 100, y1 - 120), -1):
            c_frac = sum(1 for x in xs if _close(_pix(rgb, width, x, y), card_bg, 5)) / n_x
            if c_frac >= 0.85:
                bottom = y + 1
                break

    if left == x0 and right == x1 and top == y0 and bottom == y1:
        return None
    if bottom - top < max(150, int(wh * 0.40)):
        return None
    return left, top, right, bottom


def _detect_taxi(rgb: bytes, width: int, x0: int, y0: int, x1: int, y1: int) -> tuple[int, int, int, int] | None:
    """Detect the active form area inside a Taxi thin client main window."""
    ww, wh = x1 - x0, y1 - y0
    if ww < 300 or wh < 200:
        return None
    ix0, iy0, ix1, iy1 = x0, y0, x1, y1
    border = _pix(rgb, width, x0, y0 + wh // 2)
    if not _is_white(border, 250) and _is_neutral(border, 12):
        ys_b = range(iy0 + 10, iy1 - 10, 4)
        xs_b = range(ix0 + 10, ix1 - 10, 4)
        n_yb, n_xb = max(1, len(ys_b)), max(1, len(xs_b))
        for _ in range(6):
            if sum(1 for y in ys_b if _close(_pix(rgb, width, ix0, y), border, 4)) / n_yb >= 0.90:
                ix0 += 1
            else:
                break
        for _ in range(6):
            if sum(1 for y in ys_b if _close(_pix(rgb, width, ix1 - 1, y), border, 4)) / n_yb >= 0.90:
                ix1 -= 1
            else:
                break
        for _ in range(6):
            if sum(1 for x in xs_b if _close(_pix(rgb, width, x, iy0), border, 4)) / n_xb >= 0.90:
                iy0 += 1
            else:
                break
        for _ in range(6):
            if sum(1 for x in xs_b if _close(_pix(rgb, width, x, iy1 - 1), border, 4)) / n_xb >= 0.90:
                iy1 -= 1
            else:
                break

    probe_xs = range(ix0 + 16, ix1 - 16, 4)
    n_p = len(probe_xs)
    if n_p < 20:
        return None
    if sum(1 for x in probe_xs if _is_white(_pix(rgb, width, x, iy0 + 6), 248)) / n_p >= 0.65:
        return None

    right_xs = range(ix0 + int((ix1 - ix0) * 0.35), ix1 - 16, 2)
    n_r = len(right_xs)
    if n_r < 20:
        return None
    top = None
    max_top = min(iy0 + 180, iy0 + int((iy1 - iy0) * 0.35))
    for y in range(iy0 + 22, max_top):
        sample = _pix(rgb, width, right_xs[n_r // 2], y)
        if _is_white(sample, 235):
            continue
        if sum(1 for x in right_xs if _close(_pix(rgb, width, x, y), sample, 8)) / n_r < 0.80:
            continue
        if all(sum(1 for x in right_xs if _is_white(_pix(rgb, width, x, y + d), 248)) / n_r >= 0.80
               for d in (1, 2, 3)):
            top = y + 1
            break
    if top is None:
        return None

    bottom = iy1
    full_xs = range(ix0 + 16, ix1 - 16, 2)
    n_f = len(full_xs)
    min_bot = max(top + 120, iy1 - 70)
    for y in range(iy1 - 20, min_bot, -1):
        sample = _pix(rgb, width, full_xs[n_f // 2], y)
        if not (_is_neutral(sample, 16) and 90 <= sample[0] <= 220):
            continue
        if sum(1 for x in full_xs if _close(_pix(rgb, width, x, y), sample, 8)) / n_f < 0.85:
            continue
        below_g = sum(
            1 for x in full_xs
            if _is_neutral(_pix(rgb, width, x, y + 3), 10) and 225 <= _pix(rgb, width, x, y + 3)[0] <= 248
        ) / n_f
        above_g = sum(
            1 for x in full_xs
            if _is_neutral(_pix(rgb, width, x, y - 1), 10) and 225 <= _pix(rgb, width, x, y - 1)[0] <= 248
        ) / n_f
        if below_g >= 0.25 and above_g < 0.50:
            bottom = y
            break

    left = ix0
    ys = range(top + 10, bottom - 10, 2)
    n_y = len(ys)
    if n_y >= 30:
        if sum(1 for y in ys if _is_white(_pix(rgb, width, ix0 + 8, y), 248)) / n_y < 0.30:
            max_left = min(ix0 + 380, ix0 + int((ix1 - ix0) * 0.40))
            for x in range(ix0 + 50, max_left):
                sample = _pix(rgb, width, x, ys[n_y // 2])
                if _is_white(sample, 235):
                    continue
                if sum(1 for y in ys if _close(_pix(rgb, width, x, y), sample, 8)) / n_y >= 0.80:
                    if sum(1 for y in ys if _is_white(_pix(rgb, width, x + 1, y), 248)) / n_y >= 0.75:
                        left = x + 1
                        break

    right = ix1
    if right - left < 200 or bottom - top < 120:
        return None
    return left, top, right, bottom


def find_form_crop(
    rgb: bytes,
    width: int,
    height: int,
    *,
    window_box: tuple[int, int, int, int] | None = None,
    floating: bool = False,
) -> tuple[tuple[int, int, int, int], bool]:
    """Compute the active form crop rectangle (x0, y0, x1, y1) and whether cropping applied."""
    if window_box is not None:
        wx0 = max(0, min(width, window_box[0]))
        wy0 = max(0, min(height, window_box[1]))
        wx1 = max(wx0, min(width, window_box[2]))
        wy1 = max(wy0, min(height, window_box[3]))
        bbox = (wx0, wy0, wx1, wy1) if wx1 > wx0 and wy1 > wy0 else None
    else:
        bbox = find_non_black_bbox(rgb, width, height)
    if bbox is None:
        return (0, 0, width, height), False
    x0, y0, x1, y1 = bbox
    if floating:
        return bbox, bbox != (0, 0, width, height)
    detected = _detect_v85(rgb, width, x0, y0, x1, y1) or _detect_taxi(rgb, width, x0, y0, x1, y1)
    chosen = detected if detected is not None else bbox
    return chosen, chosen != (0, 0, width, height)


_MIN_FLOATING_FORM_W = 480
_MIN_FLOATING_FORM_H = 240


def _select_active_window(
    windows: list[tuple[int, int, int, int]],
) -> tuple[tuple[int, int, int, int] | None, bool]:
    """Select the active form/client window from bottom-to-top X11 viewable windows.

    Small notification/toast popups (e.g. 346x128 on 1280x900 or 454x164 on 1920x1080
    bottom-corner 1C alerts) sit above the main client window in XQueryTree order;
    ignore them so cropToForm targets a real floating form (>= 480x240) or falls back
    to the main window for v85/Taxi crop.
    """
    if not windows:
        return None, False
    largest = max(windows, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    if len(windows) == 1:
        return windows[0], False
    for box in reversed(windows):
        bw, bh = box[2] - box[0], box[3] - box[1]
        if box == largest:
            return box, False
        if bw >= _MIN_FLOATING_FORM_W and bh >= _MIN_FLOATING_FORM_H:
            return box, True
    return largest, False


def _query_active_window(
    x11: c.CDLL, display: c.c_void_p, root: int, root_w: int, root_h: int
) -> tuple[tuple[int, int, int, int] | None, bool]:
    """Return (topmost viewable normal window rect, is_floating_over_main) or (None, False)."""
    root_ret = c.c_ulong()
    parent_ret = c.c_ulong()
    children_ptr = c.POINTER(c.c_ulong)()
    count = c.c_uint(0)
    if not x11.XQueryTree(
        display, root, c.byref(root_ret), c.byref(parent_ret), c.byref(children_ptr), c.byref(count)
    ):
        return None, False
    windows: list[tuple[int, int, int, int]] = []
    try:
        attrs = _XWindowAttributes()
        for idx in range(count.value):
            win = children_ptr[idx]
            if not x11.XGetWindowAttributes(display, win, c.byref(attrs)):
                continue
            if attrs.map_state != _IS_VIEWABLE or attrs.override_redirect:
                continue
            x0 = max(0, attrs.x)
            y0 = max(0, attrs.y)
            x1 = min(root_w, attrs.x + attrs.width)
            y1 = min(root_h, attrs.y + attrs.height)
            if x1 - x0 >= 120 and y1 - y0 >= 80:
                windows.append((x0, y0, x1, y1))
    finally:
        if children_ptr:
            x11.XFree(children_ptr)
    return _select_active_window(windows)


def capture(path: Path, *, crop_to_form: bool = False, meta_path: Path | None = None) -> None:
    x11 = c.CDLL("libX11.so.6")
    x11.XOpenDisplay.argtypes = [c.c_char_p]
    x11.XOpenDisplay.restype = c.c_void_p
    x11.XDefaultRootWindow.argtypes = [c.c_void_p]
    x11.XDefaultRootWindow.restype = c.c_ulong
    x11.XGetWindowAttributes.argtypes = [c.c_void_p, c.c_ulong, c.POINTER(_XWindowAttributes)]
    x11.XGetWindowAttributes.restype = c.c_int
    x11.XQueryTree.argtypes = [
        c.c_void_p, c.c_ulong, c.POINTER(c.c_ulong), c.POINTER(c.c_ulong),
        c.POINTER(c.POINTER(c.c_ulong)), c.POINTER(c.c_uint),
    ]
    x11.XQueryTree.restype = c.c_int
    x11.XFree.argtypes = [c.c_void_p]
    x11.XFree.restype = c.c_int
    x11.XGetImage.argtypes = [
        c.c_void_p, c.c_ulong, c.c_int, c.c_int, c.c_uint, c.c_uint, c.c_ulong, c.c_int,
    ]
    x11.XGetImage.restype = c.POINTER(_XImage)
    x11.XDestroyImage.argtypes = [c.POINTER(_XImage)]
    x11.XCloseDisplay.argtypes = [c.c_void_p]
    display = x11.XOpenDisplay(None)
    if not display:
        raise OSError("Could not open the private Xvfb display.")
    window_box = None
    floating = False
    try:
        root = x11.XDefaultRootWindow(display)
        width, height = 1280, 900
        root_attrs = _XWindowAttributes()
        if x11.XGetWindowAttributes(display, root, c.byref(root_attrs)):
            if root_attrs.width > 0 and root_attrs.height > 0:
                width, height = root_attrs.width, root_attrs.height
        if crop_to_form:
            try:
                window_box, floating = _query_active_window(x11, display, root, width, height)
            except Exception:  # noqa: BLE001 - fall back to pixel-based crop if XQueryTree fails
                window_box, floating = None, False
        pointer = x11.XGetImage(display, root, 0, 0, width, height, c.c_ulong(-1).value, 2)
        if not pointer:
            raise OSError("Could not read the Xvfb root window.")
        try:
            image = pointer.contents
            masks = (image.red_mask, image.green_mask, image.blue_mask)
            if image.bits_per_pixel != 32 or image.byte_order != 0 or masks != (0xFF0000, 0xFF00, 0xFF):
                raise OSError("The Xvfb pixel format is unsupported.")
            stride = image.bytes_per_line
            pixels = c.string_at(image.data, stride * height)
        finally:
            x11.XDestroyImage(pointer)
    finally:
        x11.XCloseDisplay(display)

    row_bytes = width * 3
    rgb_buf = bytearray(row_bytes * height)
    for y in range(height):
        src = pixels[y * stride:y * stride + width * 4]
        start = y * row_bytes
        end = start + row_bytes
        rgb_buf[start:end:3] = src[2::4]
        rgb_buf[start + 1:end:3] = src[1::4]
        rgb_buf[start + 2:end:3] = src[0::4]
    rgb = bytes(rgb_buf)
    cropped = False
    crop_box = (0, 0, width, height)
    if crop_to_form:
        crop_box, cropped = find_form_crop(rgb, width, height, window_box=window_box, floating=floating)
        if cropped:
            rgb, width, height = crop_rgb(rgb, width, height, crop_box)
    path.write_bytes(encode_png(rgb, width, height))
    if meta_path is not None:
        x0, y0, x1, y1 = crop_box
        meta = {"cropped": cropped}
        if cropped:
            meta["crop"] = {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}
        meta_path.write_text(json.dumps(meta), encoding="utf-8", newline="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("output", type=Path)
    parser.add_argument("--crop-to-form", action="store_true")
    parser.add_argument("--meta", type=Path)
    parsed = parser.parse_args()
    try:
        capture(parsed.output, crop_to_form=parsed.crop_to_form, meta_path=parsed.meta)
    except OSError as error:
        sys.exit(str(error))
