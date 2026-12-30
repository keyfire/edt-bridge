"""Tests for highlight normalization, HTML item tagging, and Chromium overlay rendering."""
from __future__ import annotations

import struct
import time
import zlib

import pytest

from edt_bridge_mcp import client_assets, form_render, form_view, highlights, native_web, pii
from test_form_render import ASSETS, field, find, reply, view


def _count_near_color(png_bytes: bytes, rgb: tuple[int, int, int], tol: int = 8) -> int:
    """Count RGB/RGBA PNG pixels within ``tol`` of ``rgb`` without materializing tuple lists."""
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
    assert bit_depth == 8 and color_type in (2, 6), f"unsupported PNG format: {bit_depth}/{color_type}"
    bpp = 3 if color_type == 2 else 4
    stride = width * bpp
    raw = zlib.decompress(bytes(idat))
    r0, g0, b0 = rgb
    count = 0
    prev = bytearray(stride)
    offset = 0
    for _ in range(height):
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
        for i in range(0, stride, bpp):
            if abs(row[i] - r0) <= tol and abs(row[i + 1] - g0) <= tol and abs(row[i + 2] - b0) <= tol:
                count += 1
    return count


def _chromium_page(playwright):
    for options in ({}, {"channel": "msedge"}, {"channel": "chrome"}):
        try:
            return playwright.chromium.launch(args=["--no-proxy-server"], **options)
        except Exception:
            continue
    return None


def test_normalize_accepts_strings_and_objects_with_defaults():
    assert highlights.normalize(None) is None
    assert highlights.normalize([]) == []
    normalized = highlights.normalize([
        "Code",
        {"item": "Status", "color": "#1976D2", "label": "Added", "padding": 6},
        {"item": "Save", "color": "rgb(10, 20, 30)", "padding": 0},
        {"item": "Group", "color": "crimson"},
    ])
    assert normalized == [
        {"item": "Code", "color": "#E53935", "label": None, "padding": 4},
        {"item": "Status", "color": "#1976D2", "label": "Added", "padding": 6},
        {"item": "Save", "color": "rgb(10, 20, 30)", "label": None, "padding": 0},
        {"item": "Group", "color": "crimson", "label": None, "padding": 4},
    ]


@pytest.mark.parametrize("bad", [
    "Code",
    123,
    {},
    [""],
    ["   "],
    [123],
    [True],
    [{"color": "#E53935"}],
    [{"item": ""}],
    [{"item": "Code", "colour": "#E53935"}],
    [{"item": "Code", "color": "not-a-color"}],
    [{"item": "Code", "color": "notacolor"}],
    [{"item": "Code", "color": "#12345"}],
    [{"item": "Code", "color": "red; position:fixed"}],
    [{"item": "Code", "color": 123}],
    [{"item": "Code", "label": 42}],
    [{"item": "Code", "padding": -1}],
    [{"item": "Code", "padding": 65}],
    [{"item": "Code", "padding": True}],
    [{"item": "Code", "padding": "4"}],
])
def test_normalize_rejects_invalid_inputs(bad):
    with pytest.raises(highlights.HighlightError):
        highlights.normalize(bad)


def test_form_view_annotates_all_element_kinds_and_messages():
    model = view()
    content = find(model["lay"], "Главное#content")
    content["children"].extend([
        {"_c": "HippoLayCheckBox", "name": "Flag", "title": "Flag"},
        {"_c": "HippoLaySwitcher", "name": "Toggle"},
        {"_c": "HippoLayTumbler", "name": "Mode", "items": [{"title": "A"}, {"title": "B"}]},
        {"_c": "HippoLayRadioGroup", "name": "Choice", "titles": ["X", "Y"]},
        {"_c": "HippoLayButton", "name": "ActionBtn", "title": "Run"},
        {"_c": "HippoLayStaticText", "name": "HintLabel", "title": "Hint"},
        {"_c": "HippoLayLogicGroup", "name": "BoxGroup", "showTitle": True, "children": [
            {"_c": "HippoLayStaticText", "name": "BoxGroup#title", "title": "Section"},
            field("Inner", "Inner", "Object.Inner"),
        ]},
    ])
    data = {
        "messages": [
            {"text": "First warning", "type": "warning", "name": "NamedBanner"},
            {"text": "Second info", "type": "info"},
        ],
    }
    html = form_view.build(model, data=data, assets=ASSETS).html
    for name in ("Наименование", "Владелец", "Flag", "Toggle", "Mode", "Choice",
                 "ActionBtn", "HintLabel", "BoxGroup", "Inner", "Страницы",
                 "Главное", "Адреса", "ФормаЗаписатьИЗакрыть", "NamedBanner"):
        assert f'data-form-item="{name}"' in html, name
    assert 'data-form-message="0"' in html
    assert 'data-form-message="1"' in html
    # Page content group must not duplicate the page's data-form-item.
    assert html.count('data-form-item="Главное"') == 1


def test_form_render_rejects_invalid_highlights_and_edt_engine(tmp_path):
    with pytest.raises(form_render.RenderError, match="must be a list"):
        form_render.run({"projectName": "P", "formFqn": "CommonForm.F", "highlights": "Bad"},
                        lambda n, a: reply({}))
    with pytest.raises(form_render.RenderError, match="engine \"client\""):
        form_render.run({"projectName": "P", "formFqn": "CommonForm.F", "engine": "edt",
                         "highlights": ["Code"]}, lambda n, a: reply({}))


def test_form_render_without_highlights_keeps_report_unchanged(tmp_path, monkeypatch):
    seen = []

    def fake_shoot(html, png, scale):
        seen.append((html, png, scale))
        return 300, 200

    monkeypatch.setattr(client_assets, "load", lambda platform=None: ASSETS)
    monkeypatch.setattr(form_render, "shoot", fake_shoot)
    out = tmp_path / "plain.png"
    report = form_render.run({"projectName": "P", "formFqn": "CommonForm.F", "outPath": str(out)},
                             lambda n, a: reply({"ok": True, "layModel": view()}))
    assert "highlights" not in report
    assert len(seen) == 1


@pytest.mark.parametrize("interface", ["v85", "taxi"])
def test_form_render_chromium_draws_highlights_and_reports_missing(tmp_path, monkeypatch, interface):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        browser = _chromium_page(playwright)
        if browser is None:
            pytest.skip("no Chromium for Playwright")
        browser.close()

    monkeypatch.setattr(client_assets, "load", lambda platform=None: ASSETS)
    model = view()
    bridge = lambda n, a: reply({"ok": True, "layModel": model})

    plain_png = tmp_path / f"plain_{interface}.png"
    plain_report = form_render.run({
        "projectName": "P", "formFqn": "CommonForm.F", "interface": interface,
        "scale": 100, "outPath": str(plain_png),
    }, bridge)
    assert "highlights" not in plain_report
    assert _count_near_color(plain_png.read_bytes(), (229, 57, 53)) == 0

    hi_png = tmp_path / f"hi_{interface}.png"
    hi_report = form_render.run({
        "projectName": "P", "formFqn": "CommonForm.F", "interface": interface,
        "scale": 100, "outPath": str(hi_png),
        "data": {"messages": [{"text": "Important notice", "type": "warning", "name": "Banner"}]},
        "highlights": [
            "Наименование",
            {"item": "Владелец", "color": "#1976D2", "label": "Owner", "padding": 6},
            "Banner",
            "АдресаДобавить",  # on inactive page Адреса
            "MissingElement",
        ],
    }, bridge)
    matched_names = [entry["item"] for entry in hi_report["highlights"]["matched"]]
    assert matched_names == ["Наименование", "Владелец", "Banner"]
    for entry in hi_report["highlights"]["matched"]:
        b = entry["bounds"]
        assert b["width"] > 20 and b["height"] > 10
    assert hi_report["highlights"]["missing"] == ["АдресаДобавить", "MissingElement"]
    warnings_text = "\n".join(hi_report["warnings"])
    assert "on another page" in warnings_text and "АдресаДобавить" in warnings_text
    assert "not found" in warnings_text and "MissingElement" in warnings_text
    assert _count_near_color(hi_png.read_bytes(), (229, 57, 53)) > 100
    assert _count_near_color(hi_png.read_bytes(), (25, 118, 210)) > 100

    # Negative control: only an unknown item produces zero red pixels.
    neg_png = tmp_path / f"neg_{interface}.png"
    neg_report = form_render.run({
        "projectName": "P", "formFqn": "CommonForm.F", "interface": interface,
        "scale": 100, "outPath": str(neg_png),
        "highlights": ["DoesNotExist"],
    }, bridge)
    assert neg_report["highlights"] == {"matched": [], "missing": ["DoesNotExist"]}
    assert _count_near_color(neg_png.read_bytes(), (229, 57, 53)) == 0


def test_native_web_capture_draws_highlights_and_cleans_dom(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        browser = _chromium_page(playwright)
        if browser is None:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 800, "height": 600})
            page.set_content("""
                <section>
                    <div id="form3_headerTopLine_title">Order</div>
                    <div id="form3_mainGroup" style="padding: 20px; width: 600px;">
                        <div id="thpage_form3_PageMain" class="select">Main</div>
                        <div id="thpage_form3_PageOther">Other</div>
                        <div id="form3_Number_div" style="margin: 10px 0;">
                            <span id="form3_Number#title_text">Number:</span>
                            <div id="form3_Number" class="field" style="display:inline-block;width:160px;height:28px;">
                                <input id="form3_Number_i0" value="ORD-1" style="width:150px;height:24px;">
                            </div>
                        </div>
                        <div id="form3_Customer_div" style="margin: 10px 0;">
                            <div id="form3_Customer" class="field" style="display:inline-block;width:200px;height:28px;">
                                <input id="form3_Customer_i0" value="Sample Person" style="width:190px;height:24px;">
                            </div>
                        </div>
                        <div id="form3_PageOther_div" style="display: none;">
                            <div id="form3_HiddenOnOtherPage" class="field" style="width:120px;height:24px;"></div>
                        </div>
                        <div id="messageCell" style="margin-top: 10px;">
                            <div class="gridBody"><div class="gridLine" style="height:22px;">Saved</div></div>
                        </div>
                    </div>
                </section>
            """)
            specs = highlights.normalize([
                "Number",
                {"item": "Customer", "color": "#1976D2", "label": "Masked"},
                "message:0",
                "HiddenOnOtherPage",
                "NoSuchField",
            ])
            result = native_web.capture(
                page, tmp_path, pii.Filter("redact"), time.monotonic() + 30,
                highlights=specs, title="Order",
            )
            assert page.locator(f"#{native_web._HIGHLIGHT_OVERLAY_ID}").count() == 0
        finally:
            browser.close()

    assert result["screenshotMasked"] is True
    matched = [entry["item"] for entry in result["highlights"]["matched"]]
    assert matched == ["Number", "Customer", "message:0"]
    assert result["highlights"]["missing"] == ["HiddenOnOtherPage", "NoSuchField"]
    warnings_text = "\n".join(result["warnings"])
    assert "HiddenOnOtherPage" in warnings_text and "on another page" in warnings_text
    assert "NoSuchField" in warnings_text and "not found" in warnings_text
    png_bytes = (tmp_path / "screenshot.png").read_bytes()
    assert _count_near_color(png_bytes, (229, 57, 53)) > 80
    assert _count_near_color(png_bytes, (25, 118, 210)) > 80


def test_native_web_capture_highlights_mock_injects_and_cleans_up(tmp_path):
    pytest.importorskip("playwright.sync_api")

    class _HighlightPage:
        def __init__(self):
            self.calls = []
            self.context = self

        def new_cdp_session(self, page):
            return self

        def send(self, method, params):
            self.calls.append((method, params))

        def evaluate(self, script, argument=None):
            self.calls.append(("evaluate", script, argument))
            if script == native_web._MEASURE_HIGHLIGHTS_WEB:
                return {
                    "matched": [
                        {
                            "item": "Code",
                            "bounds": {"x": 10, "y": 20, "width": 50, "height": 24},
                            "spec": argument["specs"][0],
                        }
                    ],
                    "missing": ["Ghost"],
                    "otherPage": [],
                    "obstacles": [],
                    "cropTargets": [],
                    "missingCropItems": [],
                    "canvasWidth": 800,
                    "canvasHeight": 600,
                }
            if script == native_web._RENDER_PLANNED_WEB:
                return True
            return None

        def screenshot(self, **options):
            self.calls.append(("screenshot", options))
            return b"\x89PNG\r\n\x1a\nproof"

    page = _HighlightPage()
    specs = highlights.normalize(["Code", "Ghost"])
    result = native_web.capture(page, tmp_path, pii.Filter(), time.monotonic() + 30, highlights=specs, title="Doc")
    assert result["highlights"] == {
        "matched": [{"item": "Code", "bounds": {"x": 10, "y": 20, "width": 50, "height": 24}}],
        "missing": ["Ghost"],
    }
    assert result["warnings"] == ["highlighted items not found on the drawn page: Ghost"]
    # Overlay measured and injected before screenshot, and removed after screenshot.
    order = [c[1] if c[0] == "evaluate" else c[0] for c in page.calls if c[0] in ("evaluate", "screenshot")]
    assert order == [
        native_web._MEASURE_HIGHLIGHTS_WEB,
        native_web._RENDER_PLANNED_WEB,
        "screenshot",
        native_web._REMOVE_HIGHLIGHTS,
    ]


def test_build_matched_report_preserves_in_crop_and_clipped_flags():
    report = highlights.build_matched_report([
        {"item": "FieldA", "bounds": {"x": 10, "y": 20, "width": 80, "height": 24}, "inCrop": True},
        {
            "item": "FieldB",
            "bounds": {"x": 920, "y": 700, "width": 80, "height": 26},
            "inCrop": False,
            "clipped": ["right", "bottom"],
        },
    ])
    assert report[0]["inCrop"] is True
    assert "clipped" not in report[0]
    assert report[1]["inCrop"] is False
    assert report[1]["clipped"] == ["right", "bottom"]


def test_v85_docked_form_top_command_bar_area_collected_in_layout_and_highlights(tmp_path):
    """In 1C 8.5, docked-form top command bar buttons live in sibling [id$=topCommandBarArea] outside formN_mainGroup."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        browser = _chromium_page(playwright)
        if browser is None:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.set_content("""
                <style>
                    body { margin: 0; font: 14px sans-serif; }
                    #sidebar { position: fixed; left: 0; top: 0; width: 200px; height: 800px; background: #eee; }
                    #mainWorkArea { position: fixed; left: 200px; top: 0; width: 1080px; height: 800px; }
                    #workAreaItem_0 { width: 1080px; height: 800px; background: #fff; }
                    #workAreaItem_0headerTopLine { height: 32px; padding: 4px 12px; }
                    #workAreaItem_0topCommandBarArea { height: 40px; padding: 4px 12px; display: flex; gap: 8px; }
                    #workAreaItem_0formContent { height: 700px; padding: 12px; }
                    .press { display: inline-block; padding: 4px 12px; border: 1px solid #888; background: #f5f5f5; }
                </style>
                <div id="sidebar">Navigation</div>
                <div id="mainWorkArea">
                    <div id="workAreaItem_0">
                        <div id="workAreaItem_0headerTopLine">
                            <span id="workAreaItem_0headerTopLine_title">Sales Order 42</span>
                        </div>
                        <div id="workAreaItem_0topCommandBarArea">
                            <a id="form1_FormPostAndClose" class="press pressDefault" href="#">Post and close</a>
                            <a id="form1_OrderHistory" class="press" href="#">Order history</a>
                            <a id="form2_ForeignButton" class="press" href="#">Other form button</a>
                        </div>
                        <div id="workAreaItem_0formContent">
                            <div id="form1_mainGroup" style="height: 400px;">
                                <div id="form1_Number" class="field" style="width: 160px; height: 26px;">
                                    <span id="form1_Number#title_text">Number</span>
                                    <input id="form1_Number_i0" value="SO-42">
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            """)

            raw_layout = page.evaluate(
                native_web._LAYOUT,
                dict(native_web.LAYOUT_LIMITS, title="Sales Order 42", sheetNames=[]),
            )
            assert raw_layout is not None
            items_by_name = {row[0]: row for row in raw_layout["items"]}
            assert "Number" in items_by_name
            assert "FormPostAndClose" in items_by_name
            assert "OrderHistory" in items_by_name
            # Strict prefix filter: form2_ button must never leak into form1.
            assert "ForeignButton" not in items_by_name
            # Command bar buttons sit in visible topCommandBarArea and must not be marked offscreen.
            assert "offscreen" not in items_by_name["FormPostAndClose"][5]
            assert "offscreen" not in items_by_name["OrderHistory"][5]

            # Highlighting by item name and by visible text both resolve buttons in topCommandBarArea.
            specs = highlights.normalize(
                [
                    "OrderHistory",
                    {"text": "Post and close", "color": "#1976D2"},
                    "Number",
                ],
                allow_web_selectors=True,
            )
            result = native_web.capture(
                page, tmp_path, pii.Filter(), time.monotonic() + 30,
                highlights=specs, title="Sales Order 42",
            )
        finally:
            browser.close()

    matched = [entry["item"] for entry in result["highlights"]["matched"]]
    assert matched == ["OrderHistory", "text:Post and close", "Number"]
    assert result["highlights"].get("missing", []) == []
    assert result.get("warnings", []) == []
    png_bytes = (tmp_path / "screenshot.png").read_bytes()
    assert _count_near_color(png_bytes, (229, 57, 53)) > 80
    assert _count_near_color(png_bytes, (25, 118, 210)) > 80


