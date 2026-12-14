"""Tests for EDT-TEST-24: active-form screenshot cropping in web and desktop clients."""
from __future__ import annotations

import json
import struct
import time
import zlib
from pathlib import Path

import pytest

from edt_bridge_mcp import _x11_capture, cli, form_run, highlights, native_form, native_web, pii
from test_highlights import _chromium_page, _count_near_color


def _png_size(png_bytes: bytes) -> tuple[int, int]:
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", png_bytes[16:24])
    return width, height


def _decode_png_rgb(png_bytes: bytes) -> tuple[int, int, bytes]:
    """Decode an 8-bit RGB/RGBA PNG into tightly packed RGB bytes."""
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    pos = 8
    width = height = bit_depth = color_type = 0
    idat = bytearray()
    while pos < len(png_bytes):
        length = struct.unpack(">I", png_bytes[pos:pos + 4])[0]
        chunk_type = png_bytes[pos + 4:pos + 8]
        data = png_bytes[pos + 8:pos + 8 + length]
        pos += 12 + length
        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type = struct.unpack(">IIBB", data[:10])
        elif chunk_type == b"IDAT":
            idat.extend(data)
        elif chunk_type == b"IEND":
            break
    assert bit_depth == 8 and color_type in (2, 6)
    bpp = 3 if color_type == 2 else 4
    stride = width * bpp
    raw = zlib.decompress(bytes(idat))
    out = bytearray(width * height * 3)
    prev = bytearray(stride)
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
        prev = row
        dst = y * width * 3
        if bpp == 3:
            out[dst:dst + stride] = row
        else:
            for x in range(width):
                out[dst + x * 3:dst + x * 3 + 3] = row[x * 4:x * 4 + 3]
    return width, height, bytes(out)


def _region_diff_count(png_a: bytes, png_b: bytes, box: dict, tol: int = 12) -> int:
    wa, ha, ra = _decode_png_rgb(png_a)
    wb, hb, rb = _decode_png_rgb(png_b)
    assert (wa, ha) == (wb, hb)
    x0 = max(0, int(box["x"]))
    y0 = max(0, int(box["y"]))
    x1 = min(wa, int(box["x"] + box["width"]))
    y1 = min(ha, int(box["y"] + box["height"]))
    diff = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            idx = (y * wa + x) * 3
            if (abs(ra[idx] - rb[idx]) > tol or abs(ra[idx + 1] - rb[idx + 1]) > tol
                    or abs(ra[idx + 2] - rb[idx + 2]) > tol):
                diff += 1
    return diff


def _fill_rect(buf: bytearray, width: int, x0: int, y0: int, x1: int, y1: int, rgb: tuple[int, int, int]) -> None:
    r, g, b = rgb
    row = bytes((r, g, b)) * (x1 - x0)
    for y in range(y0, y1):
        start = (y * width + x0) * 3
        buf[start:start + len(row)] = row


def test_mcp_and_cli_expose_crop_to_form_and_keep_full_default(tmp_path):
    infobase = tmp_path / "ib"
    infobase.mkdir()
    (infobase / "1Cv8.1CD").write_bytes(b"ib")
    artifact = tmp_path / "Sample.epf"
    artifact.write_bytes(b"epf")
    environ = {form_run.ENV_INFOBASE: str(infobase), form_run.ENV_PLATFORM: str(tmp_path / "bin")}

    seen = []

    def runner(args):
        seen.append(args)
        report = {"ok": True, "status": "scenario_completed"}
        if args.crop_to_form:
            report["screenshotCropped"] = True
            report["screenshotCrop"] = {"x": 248, "y": 40, "width": 980, "height": 840}
        return report

    default_ans = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Sample.Form.Form",
         "steps": [{"action": "read_form"}]},
        runner=runner, environ=environ,
    )
    assert seen[-1].crop_to_form is False
    assert "screenshotCropped" not in default_ans

    cropped_ans = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Sample.Form.Form",
         "cropToForm": True, "steps": [{"action": "read_form"}]},
        runner=runner, environ=environ,
    )
    assert seen[-1].crop_to_form is True
    assert cropped_ans["screenshotCropped"] is True
    assert cropped_ans["screenshotCrop"] == {"x": 248, "y": 40, "width": 980, "height": 840}

    bad_type = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Sample.Form.Form",
         "cropToForm": "yes", "steps": [{"action": "read_form"}]},
        runner=runner, environ=environ,
    )
    assert bad_type["status"] == "invalid_input"
    assert "cropToForm" in bad_type["error"]

    no_shot = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Sample.Form.Form",
         "webClient": True, "screenshot": False, "cropToForm": True,
         "steps": [{"action": "read_form"}]},
        runner=runner, environ=environ,
    )
    assert no_shot["status"] == "invalid_input"
    assert "screenshot" in no_shot["error"]

    parser = cli.build_parser("test-form")
    base_argv = [
        "--platform-bin", str(tmp_path), "--test-infobase", str(infobase),
        "--scope", "fixture", "--epf", str(artifact),
        "--form", "ExternalDataProcessor.Sample.Form.Form", "--button", "Run",
        "--output-dir", str(tmp_path / "out"),
    ]
    assert parser.parse_args(base_argv).crop_to_form is False
    assert parser.parse_args([*base_argv, "--crop-to-form"]).crop_to_form is True
    assert "cropToForm" in form_run.DESCRIPTOR["inputSchema"]["properties"]
    assert "cropToForm" in form_run.DESCRIPTOR["description"]
    assert "cropToForm" in form_run.DESCRIPTOR["descriptionRu"]


def test_web_v85_crop_removes_chrome_keeps_pii_mask_and_recalculates_highlights(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        browser = _chromium_page(playwright)
        if browser is None:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_content("""
                <style>
                    body { margin: 0; background: #f2f2f2; font-family: sans-serif; }
                    #sidebar { position: fixed; left: 0; top: 0; width: 220px; height: 900px; background: #00b400; }
                    #openbar { position: fixed; left: 220px; top: 0; width: 1000px; height: 44px; background: #00b4dc; }
                    #toolbar { position: fixed; left: 1220px; top: 0; width: 60px; height: 900px; background: #c800c8; }
                    #workArea { position: fixed; left: 220px; top: 44px; width: 1000px; height: 856px; background: #fff; }
                    #workAreaItem_0 { width: 1000px; height: 856px; box-sizing: border-box; padding: 16px; background: #fff; }
                    .v85-radio { display: inline-flex; align-items: center; gap: 8px; margin: 12px 0; }
                    .v85-radio::before {
                        content: ""; display: inline-block; width: 18px; height: 18px;
                        border-radius: 50%; background: #009688;
                    }
                </style>
                <div id="sidebar">
                    <span id="sidebar_user">Sample Person</span>
                </div>
                <div id="openbar">Home | Settings</div>
                <div id="toolbar">Icons</div>
                <div id="workArea">
                    <div id="workAreaItem_0">
                        <div id="workAreaItem_0headerTopLine" style="height: 32px;">
                            <span id="workAreaItem_0headerTopLine_title">Settings</span>
                        </div>
                        <div id="workAreaItem_0formContent">
                            <div id="form1_mainGroup">
                                <div id="form1_Pages" class="frameTabs" style="display:flex;gap:12px;margin:8px 0;">
                                    <div id="thpage_form1_TabMain" class="select">General</div>
                                    <div id="thpage_form1_TabAccess">Access</div>
                                    <div id="thpage_form1_TabExtra">Extra</div>
                                </div>
                                <div id="form1_TabMain_div">
                                    <div id="form1_Code_div" style="margin: 12px 0;">
                                        <span id="form1_Code#title_text">Code:</span>
                                        <div id="form1_Code" class="field" style="display:inline-block;width:160px;height:28px;">
                                            <input id="form1_Code_i0" value="CFG-1" style="width:150px;height:24px;">
                                        </div>
                                    </div>
                                    <div id="form1_ФИО_div" style="margin: 12px 0;">
                                        <span id="form1_ФИО#title_text">Owner:</span>
                                        <div id="form1_ФИО" class="field" style="display:inline-block;width:220px;height:28px;">
                                            <input id="form1_ФИО_i0" value="Sample Person" style="width:210px;height:24px;color:#000;">
                                        </div>
                                    </div>
                                    <div id="form1_ContactNote_div" style="margin: 12px 0;">
                                        <span id="form1_ContactNote" style="color:#000;font-size:16px;">sample@example.invalid</span>
                                    </div>
                                    <div style="margin: 12px 0; display: flex; align-items: center; gap: 16px;">
                                        <svg id="form1_CloseIcon" width="24" height="24" viewBox="0 0 24 24">
                                            <circle cx="12" cy="12" r="10" fill="#FF9800" />
                                        </svg>
                                        <div id="form1_ModeRadio" class="v85-radio">Mode A</div>
                                    </div>
                                </div>
                                <div id="form1_TabAccess_div" style="display: none;">
                                    <div id="form1_RoleFlag" class="field" style="width:120px;height:24px;"></div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            """)
            specs = highlights.normalize([
                {"item": "Code", "color": "#E53935", "label": "TopField"},
                {"item": "ФИО", "color": "#1976D2", "label": "Masked"},
                "RoleFlag",
                "MissingItem",
            ])
            full_dir = tmp_path / "full"
            full_dir.mkdir()
            full_res = native_web.capture(
                page, full_dir, pii.Filter("redact"), time.monotonic() + 30,
                highlights=specs, title="Settings", crop_to_form=False,
            )
            crop_dir = tmp_path / "crop"
            crop_dir.mkdir()
            crop_res = native_web.capture(
                page, crop_dir, pii.Filter("redact"), time.monotonic() + 30,
                highlights=specs, title="Settings", crop_to_form=True,
            )
            plain_crop_dir = tmp_path / "plain_crop"
            plain_crop_dir.mkdir()
            plain_crop_res = native_web.capture(
                page, plain_crop_dir, pii.Filter(), time.monotonic() + 30,
                highlights=specs, title="Settings", crop_to_form=True,
            )
            note_box = page.locator("#form1_ContactNote").bounding_box()
            assert page.locator(f"#{native_web._HIGHLIGHT_OVERLAY_ID}").count() == 0
        finally:
            browser.close()

    full_png = (full_dir / "screenshot.png").read_bytes()
    crop_png = (crop_dir / "screenshot.png").read_bytes()
    plain_crop_png = (plain_crop_dir / "screenshot.png").read_bytes()
    assert _png_size(full_png) == (1280, 900)
    assert "screenshotCropped" not in full_res
    assert _count_near_color(full_png, (0, 180, 0)) > 1000
    assert _count_near_color(full_png, (0, 180, 220)) > 1000
    assert _count_near_color(full_png, (200, 0, 200)) > 1000

    assert crop_res["screenshotMasked"] is True
    assert plain_crop_res["screenshotMasked"] is False
    assert crop_res["screenshotCropped"] is True
    crop = crop_res["screenshotCrop"]
    assert crop == {"x": 220, "y": 44, "width": 1000, "height": 856}
    assert _png_size(crop_png) == (1000, 856)
    # Zero pixels from left sidebar, top openbar, or right toolbar remain.
    assert _count_near_color(crop_png, (0, 180, 0)) == 0
    assert _count_near_color(crop_png, (0, 180, 220)) == 0
    assert _count_near_color(crop_png, (200, 0, 200)) == 0
    # Soft CSS blur masks both the PII input and PII text node without solid #202020 boxes.
    full_by_item = {m["item"]: m["bounds"] for m in full_res["highlights"]["matched"]}
    crop_by_item = {m["item"]: m["bounds"] for m in crop_res["highlights"]["matched"]}
    assert _region_diff_count(crop_png, plain_crop_png, crop_by_item["ФИО"]) > 150
    note_rel = {
        "x": note_box["x"] - crop["x"], "y": note_box["y"] - crop["y"],
        "width": note_box["width"], "height": note_box["height"],
    }
    assert _region_diff_count(crop_png, plain_crop_png, note_rel) > 150
    assert _count_near_color(crop_png, (32, 32, 32), tol=4) < 50
    # SVG icons (#FF9800) and Version 8.5 ::before radio circles (#009688) survive PII blur.
    assert _count_near_color(crop_png, (255, 152, 0)) > 150
    assert _count_near_color(crop_png, (0, 150, 136)) > 150
    # Both highlight frames (#E53935, #1976D2) are preserved.
    assert _count_near_color(crop_png, (229, 57, 53)) > 80
    assert _count_near_color(crop_png, (25, 118, 210)) > 80

    # Highlight coordinates are recalculated relative to the cropped frame.
    assert list(crop_by_item) == ["Code", "ФИО"]
    for item in ("Code", "ФИО"):
        assert abs(crop_by_item[item]["x"] - (full_by_item[item]["x"] - crop["x"])) <= 1
        assert abs(crop_by_item[item]["y"] - (full_by_item[item]["y"] - crop["y"])) <= 1
        assert crop_by_item[item]["width"] == full_by_item[item]["width"]
        assert crop_by_item[item]["height"] == full_by_item[item]["height"]
    assert crop_res["highlights"]["missing"] == ["RoleFlag", "MissingItem"]


def test_web_taxi_modal_and_missing_form_fallback(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        browser = _chromium_page(playwright)
        if browser is None:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            # 1. Taxi layout: yellow top captionbar, left themesCell, bottom openedCell.
            page.set_content("""
                <style>
                    body { margin: 0; }
                    #captionbar { position: fixed; left: 0; top: 0; width: 1280px; height: 36px; background: #fbed9e; }
                    #themesCell { position: fixed; left: 0; top: 36px; width: 200px; height: 828px; background: #e8dc88; }
                    #openedCell { position: fixed; left: 0; top: 864px; width: 1280px; height: 36px; background: #00b400; }
                    #pagesArea { position: fixed; left: 200px; top: 36px; width: 1080px; height: 828px; }
                    #tab0 { width: 1080px; height: 828px; background: #fff; }
                </style>
                <div id="captionbar">1C:Enterprise</div>
                <div id="themesCell">Sections</div>
                <div id="pagesArea">
                    <div id="pages_container">
                        <div id="tab0">
                            <div id="tab0headerTopLine" style="height: 30px;">
                                <span id="tab0headerTopLine_title">Document</span>
                            </div>
                            <div id="tab0formContent">
                                <div id="form2_mainGroup" style="height: 400px;">
                                    <div id="form2_Num" class="field" style="width: 140px; height: 24px;">
                                        <input id="form2_Num_i0" value="D-1">
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
                <div id="openedCell">Home | Document</div>
            """)
            taxi_dir = tmp_path / "taxi"
            taxi_dir.mkdir()
            taxi_res = native_web.capture(
                page, taxi_dir, pii.Filter(), time.monotonic() + 30, title="Document", crop_to_form=True,
            )
            assert taxi_res["screenshotCropped"] is True
            assert taxi_res["screenshotCrop"] == {"x": 200, "y": 36, "width": 1080, "height": 828}
            taxi_png = (taxi_dir / "screenshot.png").read_bytes()
            assert _png_size(taxi_png) == (1080, 828)
            assert _count_near_color(taxi_png, (251, 237, 158)) == 0
            assert _count_near_color(taxi_png, (0, 180, 0)) == 0

            # 2. Version 8.5 modal dialog over dimmed surfaceBlack backdrop.
            page.set_content("""
                <style>
                    body { margin: 0; }
                    #workAreaDialog_0_div { position: fixed; inset: 0; background: #00b400; }
                    #workAreaDialog_0 { position: fixed; left: 340px; top: 180px; width: 600px; height: 500px; background: #fff; }
                </style>
                <div id="workAreaDialog_0_div" class="surface surfaceBlack">
                    <div id="workAreaDialog_0" class="cloudBox">
                        <div id="workAreaDialog_0headerTopLine" style="height: 32px;">
                            <span id="workAreaDialog_0headerTopLine_title">Dialog</span>
                        </div>
                        <div id="workAreaDialog_0formContent">
                            <div id="form4_mainGroup" style="height: 300px;">
                                <div id="form4_Title" class="field" style="width: 120px; height: 24px;">
                                    <input id="form4_Title_i0" value="Item">
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            """)
            modal_dir = tmp_path / "modal"
            modal_dir.mkdir()
            modal_res = native_web.capture(
                page, modal_dir, pii.Filter(), time.monotonic() + 30, title="Dialog", crop_to_form=True,
            )
            assert modal_res["screenshotCropped"] is True
            assert modal_res["screenshotCrop"] == {"x": 340, "y": 180, "width": 600, "height": 500}
            modal_png = (modal_dir / "screenshot.png").read_bytes()
            assert _png_size(modal_png) == (600, 500)
            assert _count_near_color(modal_png, (0, 180, 0)) == 0

            # 3. Negative control: no form in DOM falls back to full screenshot with warning.
            page.set_content("<div style='width:200px;height:100px;background:#fff;'>Empty</div>")
            empty_dir = tmp_path / "empty"
            empty_dir.mkdir()
            empty_res = native_web.capture(
                page, empty_dir, pii.Filter(), time.monotonic() + 30, title="Missing", crop_to_form=True,
            )
            assert empty_res["screenshotCropped"] is False
            assert "screenshotCrop" not in empty_res
            assert any("cropToForm" in w for w in empty_res.get("warnings", []))
            assert _png_size((empty_dir / "screenshot.png").read_bytes()) == (1280, 900)
        finally:
            browser.close()


@pytest.mark.parametrize("shell_bg,card_bg", [
    ((242, 242, 242), (255, 255, 255)),  # Version 8.5 Light theme
    ((30, 30, 30), (46, 46, 46)),        # Version 8.5 Dark theme
])
def test_thin_client_v85_crop_removes_xvfb_margins_and_client_panels(shell_bg, card_bg):
    w, h = 1280, 900
    buf = bytearray(w * h * 3)  # pure black Xvfb canvas
    # 1C Version 8.5 main window at (100, 50) .. (1200, 830) -> 1100x780
    wx0, wy0, wx1, wy1 = 100, 50, 1200, 830
    _fill_rect(buf, w, wx0, wy0, wx1, wy1, shell_bg)
    # Active tab pill in top openbar (y = wy0+6 .. wy0+32)
    _fill_rect(buf, w, wx0 + 300, wy0 + 6, wx0 + 520, wy0 + 32, card_bg)
    # Active form card: left sidebar 220 px, top tabs bar 40 px, right toolbar 44 px
    fx0, fy0, fx1, fy1 = wx0 + 220, wy0 + 40, wx1 - 44, wy1
    _fill_rect(buf, w, fx0, fy0, fx1, fy1, card_bg)
    # Draw multi-tab headers and fields inside the form card
    _fill_rect(buf, w, fx0 + 30, fy0 + 60, fx0 + 400, fy0 + 64, (235, 200, 0))
    _fill_rect(buf, w, fx0 + 30, fy0 + 120, fx0 + 300, fy0 + 148, (200, 200, 200))

    box, cropped = _x11_capture.find_form_crop(bytes(buf), w, h)
    assert cropped is True
    assert box == (fx0, fy0, fx1, fy1)
    cropped_rgb, cw, ch = _x11_capture.crop_rgb(bytes(buf), w, h, box)
    assert (cw, ch) == (fx1 - fx0, fy1 - fy0)
    png = _x11_capture.encode_png(cropped_rgb, cw, ch)
    assert _png_size(png) == (cw, ch)


@pytest.mark.parametrize("with_left_sections", [False, True])
def test_thin_client_taxi_crop_removes_xvfb_margins_and_taxi_bars(with_left_sections):
    w, h = 1280, 900
    buf = bytearray(w * h * 3)
    wx0, wy0, wx1, wy1 = 40, 100, 1000, 700
    # 4 px outer Taxi resize frame
    _fill_rect(buf, w, wx0, wy0, wx1, wy1, (246, 245, 244))
    ix0, iy0, ix1, iy1 = wx0 + 4, wy0 + 4, wx1 - 4, wy1 - 4
    # White form interior
    _fill_rect(buf, w, ix0, iy0, ix1, iy1, (255, 255, 255))
    # Top yellow captionbar + divider (+ optional top sections bar)
    yellow = (251, 237, 158)
    top_bar_h = 30 if with_left_sections else 67
    _fill_rect(buf, w, ix0, iy0, ix1, iy0 + top_bar_h, yellow)
    _fill_rect(buf, w, ix0, iy0 + top_bar_h, ix1, iy0 + top_bar_h + 1, (188, 174, 95))
    form_top = iy0 + top_bar_h + 1
    # Bottom opened-windows bar (divider + gray bar with white active tab)
    form_bot = iy1 - 32
    _fill_rect(buf, w, ix0, form_bot, ix1, form_bot + 1, (160, 160, 160))
    _fill_rect(buf, w, ix0, form_bot + 1, ix1, iy1, (242, 242, 242))
    _fill_rect(buf, w, ix0 + 200, form_bot + 1, ix0 + 440, iy1, (255, 255, 255))
    # Optional left sections panel
    form_left = ix0
    if with_left_sections:
        _fill_rect(buf, w, ix0, form_top, ix0 + 180, form_bot, yellow)
        _fill_rect(buf, w, ix0 + 180, form_top, ix0 + 181, form_bot, (188, 174, 95))
        form_left = ix0 + 181
    # Form controls inside active form area
    _fill_rect(buf, w, form_left + 20, form_top + 40, form_left + 260, form_top + 68, (255, 215, 0))

    box, cropped = _x11_capture.find_form_crop(bytes(buf), w, h)
    assert cropped is True
    assert box == (form_left, form_top, ix1, form_bot)


def test_thin_client_floating_window_and_empty_display():
    w, h = 1280, 900
    empty = bytes(w * h * 3)
    box, cropped = _x11_capture.find_form_crop(empty, w, h)
    assert cropped is False
    assert box == (0, 0, w, h)

    floating_box, floating_cropped = _x11_capture.find_form_crop(
        empty, w, h, window_box=(320, 140, 980, 760), floating=True,
    )
    assert floating_cropped is True
    assert floating_box == (320, 140, 980, 760)

    # Small bottom-left toast/notification popups (346x128 on 1280x900, 454x164 on 1920x1080)
    # must not shadow the main 1C window.
    main_win = (0, 0, 1280, 900)
    toast = (0, 772, 346, 900)
    assert _x11_capture._select_active_window([main_win, toast]) == (main_win, False)
    fhd_win = (0, 0, 1920, 1080)
    fhd_toast = (0, 916, 454, 1080)
    assert _x11_capture._select_active_window([fhd_win, fhd_toast]) == (fhd_win, False)
    real_floating = (240, 120, 1020, 760)
    assert _x11_capture._select_active_window([main_win, real_floating, toast]) == (real_floating, True)
    assert _x11_capture._select_active_window([main_win]) == (main_win, False)
    assert _x11_capture._select_active_window([]) == (None, False)


def test_native_form_capture_passes_crop_flag_and_reads_metadata(tmp_path, monkeypatch):
    seen_commands = []
    valid_png = _x11_capture.encode_png(bytes(4 * 4 * 3), 4, 4)

    class _Done:
        def wait(self, timeout=None):
            return 0

    def fake_spawn(stack, argv, env, log):
        seen_commands.append(argv)
        out_png = Path(argv[3])
        out_png.write_bytes(valid_png)
        if "--meta" in argv:
            meta_path = Path(argv[argv.index("--meta") + 1])
            meta_path.write_text(json.dumps({
                "cropped": True,
                "crop": {"x": 248, "y": 40, "width": 980, "height": 740},
            }), encoding="utf-8")
        return _Done()

    monkeypatch.setattr(native_form, "_spawn", fake_spawn)
    root = tmp_path / "run"
    root.mkdir()
    out_plain = tmp_path / "out-plain"
    out_plain.mkdir()
    plain = native_form._capture(None, {}, root, out_plain)
    assert "--crop-to-form" not in seen_commands[-1]
    assert "screenshotCropped" not in plain

    out_crop = tmp_path / "out-crop"
    out_crop.mkdir()
    cropped = native_form._capture(None, {}, root, out_crop, True)
    assert "--crop-to-form" in seen_commands[-1]
    assert cropped["screenshotCropped"] is True
    assert cropped["screenshotCrop"] == {"x": 248, "y": 40, "width": 980, "height": 740}


def test_web_crop_skips_first_start_and_crops_modal_card_inside_surface_black(tmp_path):
    playwright_mod = pytest.importorskip("playwright.sync_api")
    with playwright_mod.sync_playwright() as playwright:
        browser = _chromium_page(playwright)
        if browser is None:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            # 1. Version 8.5: "Первый запуск" in background + modal dialog "Сапер" inside ps1_win.surfaceBlack.
            page.set_content("""
                <style>
                    body { margin: 0; }
                    #workAreaItem_0 { position: fixed; left: 160px; top: 60px; width: 1050px; height: 820px; background: #00b400; }
                    #ps1_win { position: fixed; inset: 0; z-index: 200; background: rgba(0, 0, 0, 0.5); }
                    #ps1_card { position: fixed; left: 320px; top: 140px; width: 640px; height: 520px; background: #fff; }
                </style>
                <div id="workAreaItem_0">
                    <div id="workAreaItem_0headerTopLine"><span id="workAreaItem_0headerTopLine_title">Первый запуск</span></div>
                    <div id="workAreaItem_0formContent">
                        <div id="form1_mainGroup" style="height: 400px;">BSP Moved Dialog</div>
                    </div>
                </div>
                <div id="ps1_win" class="surfaceBlack">
                    <div id="ps1_card">
                        <div id="ps1_head"><span id="ps1_captionText">Сапер</span></div>
                        <div id="ps1_formContent">
                            <div id="form2_mainGroup" style="height: 360px;">
                                <div id="form2_Btn" class="field" style="width: 120px; height: 30px;"><input id="form2_Btn_i0" value="10"></div>
                            </div>
                        </div>
                    </div>
                </div>
            """)
            modal_dir = tmp_path / "modal-over-bsp"
            modal_dir.mkdir()
            res = native_web.capture(
                page, modal_dir, pii.Filter(), time.monotonic() + 30,
                title="Сапер - игра Minesweeper", crop_to_form=True,
            )
            assert res["screenshotCropped"] is True
            assert res["screenshotCrop"] == {"x": 320, "y": 140, "width": 640, "height": 520}
            png = (modal_dir / "screenshot.png").read_bytes()
            assert _png_size(png) == (640, 520)
            assert _count_near_color(png, (0, 180, 0)) == 0

            # 2. Only "Первый запуск" is open while looking for "Сапер": must NOT claim cropped!
            page.set_content("""
                <div id="workAreaItem_0" style="position:fixed;left:160px;top:60px;width:1050px;height:820px;background:#fff;">
                    <div id="workAreaItem_0headerTopLine"><span id="workAreaItem_0headerTopLine_title">Первый запуск</span></div>
                    <div id="workAreaItem_0formContent"><div id="form1_mainGroup" style="height:400px;">BSP</div></div>
                </div>
            """)
            sys_dir = tmp_path / "only-first-start"
            sys_dir.mkdir()
            res2 = native_web.capture(
                page, sys_dir, pii.Filter(), time.monotonic() + 30,
                title="Сапер", crop_to_form=True,
            )
            assert res2["screenshotCropped"] is False
            assert any("cropToForm" in w for w in res2.get("warnings", []))
        finally:
            browser.close()


def test_web_crop_resets_horizontal_scroll_unless_highlight_requires_it(tmp_path):
    playwright_mod = pytest.importorskip("playwright.sync_api")
    with playwright_mod.sync_playwright() as playwright:
        browser = _chromium_page(playwright)
        if browser is None:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1000, "height": 600})
            page.set_content("""
                <style>
                    body { margin: 0; }
                    #workAreaItem_0 { position: fixed; left: 80px; top: 40px; width: 800px; height: 500px; background: #fff; }
                    #workAreaItem_0formContent { width: 800px; height: 460px; overflow-x: auto; }
                    #form1_mainGroup { width: 1400px; height: 420px; position: relative; }
                    #form1_LeftField { position: absolute; left: 10px; top: 20px; width: 120px; height: 30px; background: #ff0000; }
                    #form1_RightField { position: absolute; left: 1100px; top: 20px; width: 120px; height: 30px; background: #0000ff; }
                </style>
                <div id="workAreaItem_0">
                    <div id="workAreaItem_0headerTopLine"><span id="workAreaItem_0headerTopLine_title">Заказ покупателя</span></div>
                    <div id="workAreaItem_0formContent">
                        <div id="form1_mainGroup">
                            <div id="form1_LeftField">Left</div>
                            <div id="form1_RightField">Right</div>
                        </div>
                    </div>
                </div>
            """)
            # Simulate horizontal scroll shifted right by an earlier input step.
            page.evaluate("() => { document.getElementById('workAreaItem_0formContent').scrollLeft = 400; }")
            out_reset = tmp_path / "reset"
            out_reset.mkdir()
            res = native_web.capture(
                page, out_reset, pii.Filter(), time.monotonic() + 30,
                title="Заказ покупателя", crop_to_form=True,
            )
            assert res["screenshotCropped"] is True
            assert page.evaluate("() => document.getElementById('workAreaItem_0formContent').scrollLeft") == 0

            # If a highlight targets an element on the far right, keep the scroll that shows it.
            page.evaluate("() => { document.getElementById('workAreaItem_0formContent').scrollLeft = 450; }")
            out_keep = tmp_path / "keep"
            out_keep.mkdir()
            res_keep = native_web.capture(
                page, out_keep, pii.Filter(), time.monotonic() + 30,
                title="Заказ покупателя", crop_to_form=True, highlights=[{"item": "RightField"}],
            )
            assert res_keep["screenshotCropped"] is True
            assert page.evaluate("() => document.getElementById('workAreaItem_0formContent').scrollLeft") == 450
            assert not res_keep["highlights"]["missing"]
        finally:
            browser.close()
