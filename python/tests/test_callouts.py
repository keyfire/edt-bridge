"""Tests for EDT-RENDER-07: numbered callouts, overlap-avoiding layout, group frames,
empty-band wavy collapse, cropToForm in edt_form_render, and text/row web selectors.
"""
from __future__ import annotations

import time

import pytest

from edt_bridge_mcp import (
    _png_collapse,
    cli,
    client_assets,
    form_render,
    form_run,
    highlights,
    native_web,
    pii,
)
from test_form_crop import _fill_rect, _png_size
from test_form_render import ASSETS, field, find, page as make_page, reply, table as make_table, view
from test_highlights import _chromium_page, _count_near_color


def _intersects(a: dict, b: dict) -> bool:
    return not (
        a["x"] + a["width"] <= b["x"]
        or b["x"] + b["width"] <= a["x"]
        or a["y"] + a["height"] <= b["y"]
        or b["y"] + b["height"] <= a["y"]
    )


def _inside(rect: dict, w: int, h: int) -> bool:
    return (
        rect["x"] >= 0
        and rect["y"] >= 0
        and rect["x"] + rect["width"] <= w
        and rect["y"] + rect["height"] <= h
    )


def _make_synthetic_form_png(
    width: int = 600,
    height: int = 560,
    *,
    bg: tuple[int, int, int] = (255, 255, 255),
    border: tuple[int, int, int] = (210, 210, 210),
    content_color: tuple[int, int, int] = (40, 60, 90),
    empty_bands: tuple[tuple[int, int], ...] = ((150, 440),),
) -> bytes:
    """Create a synthetic form PNG with header, table borders, tall empty bands, and footer."""
    buf = bytearray(width * height * 3)
    _fill_rect(buf, width, 0, 0, width, height, bg)
    # Left & right vertical window/table borders across the entire height.
    _fill_rect(buf, width, 12, 10, 14, height - 10, border)
    _fill_rect(buf, width, width - 14, 10, width - 12, height - 10, border)
    # Top non-empty header + populated rows.
    _fill_rect(buf, width, 28, 24, 320, 46, content_color)
    _fill_rect(buf, width, 28, 64, 540, 88, (220, 226, 236))
    _fill_rect(buf, width, 28, 100, 460, 122, content_color)
    # Paint non-empty content bands everywhere outside declared empty_bands.
    occupied_start = 135
    for band_start, band_end in empty_bands:
        if band_start > occupied_start + 20:
            _fill_rect(buf, width, 28, occupied_start + 8, 480, band_start - 8, content_color)
        occupied_start = band_end
    if height - occupied_start > 36:
        _fill_rect(buf, width, 28, occupied_start + 16, 240, height - 24, content_color)
        _fill_rect(buf, width, width - 180, occupied_start + 16, width - 28, height - 24, (255, 221, 0))
    return highlights.encode_png_rgb(bytes(buf), width, height)


# ---------------------------------------------------------------------------
# Normalization and validation
# ---------------------------------------------------------------------------


def test_normalize_supports_number_label_position_items_and_web_selectors():
    specs = highlights.normalize([
        {"item": "Title", "number": 1, "label": "Header", "labelPosition": "TOP-RIGHT"},
        {"items": ["Code", "Name"], "number": "2a", "label": "Identifiers", "labelPosition": "auto"},
    ])
    assert specs == [
        {
            "item": "Title",
            "color": "#E53935",
            "label": "Header",
            "padding": 4,
            "number": 1,
            "labelPosition": "top-right",
        },
        {
            "items": ["Code", "Name"],
            "color": "#E53935",
            "label": "Identifiers",
            "padding": 4,
            "number": "2a",
            "labelPosition": "auto",
        },
    ]

    web_specs = highlights.normalize(
        [
            {"text": "Access", "number": 1},
            {"item": "Lines", "row": 0, "label": "First row"},
            {"row": "Second item", "color": "#1976D2"},
            {"items": ["Code", {"text": "Post"}, {"item": "Lines", "row": 1}], "label": "Combined"},
        ],
        allow_web_selectors=True,
    )
    assert web_specs[0]["text"] == "Access"
    assert web_specs[1]["item"] == "Lines" and web_specs[1]["row"] == 0
    assert web_specs[2]["row"] == "Second item"
    assert web_specs[3]["items"] == ["Code", {"text": "Post"}, {"item": "Lines", "row": 1}]


@pytest.mark.parametrize("bad", [
    [{"item": "A", "items": ["B"]}],
    [{"items": []}],
    [{"items": [""]}],
    [{"items": [123]}],
    [{"item": "A", "number": 0}],
    [{"item": "A", "number": -2}],
    [{"item": "A", "number": True}],
    [{"item": "A", "number": "   "}],
    [{"item": "A", "number": "x" * 17}],
    [{"item": "A", "labelPosition": "middle"}],
    [{"item": "A", "labelPosition": 1}],
    [{"text": "Tab"}],
    [{"row": 0}],
])
def test_normalize_rejects_invalid_callout_fields(bad):
    with pytest.raises(highlights.HighlightError):
        highlights.normalize(bad, allow_web_selectors=False)


@pytest.mark.parametrize("bad", [
    [{"text": "   "}],
    [{"row": -1}],
    [{"row": True}],
    [{"row": ""}],
    [{"items": ["A"], "text": "B"}],
    [{"items": ["A"], "row": 0}],
    [{"items": [{}]}],
    [{"items": [{"unknown": "x"}]}],
])
def test_normalize_rejects_invalid_web_selectors(bad):
    with pytest.raises(highlights.HighlightError):
        highlights.normalize(bad, allow_web_selectors=True)


def test_normalize_auto_number_and_collapse_empty():
    assert highlights.normalize_auto_number(None) is False
    assert highlights.normalize_auto_number(False) is False
    assert highlights.normalize_auto_number(True) is True
    with pytest.raises(highlights.HighlightError):
        highlights.normalize_auto_number("yes")

    assert highlights.normalize_collapse_empty(None) is None
    assert highlights.normalize_collapse_empty(False) is None
    assert highlights.normalize_collapse_empty(True) == highlights.DEFAULT_COLLAPSE_EMPTY
    custom = highlights.normalize_collapse_empty({"minHeight": 120, "keepTop": 20, "maxBands": 2})
    assert custom == {"minHeight": 120, "keepTop": 20, "keepBottom": 16, "tolerance": 6, "maxBands": 2}
    for bad in ("yes", 10, {"unknown": 1}, {"minHeight": 10}, {"tolerance": 99}, {"maxBands": 0}, {"minHeight": True}):
        with pytest.raises(highlights.HighlightError):
            highlights.normalize_collapse_empty(bad)


# ---------------------------------------------------------------------------
# Pure-Python callout layout: autoNumber, labelPosition, overlap avoidance
# ---------------------------------------------------------------------------


def test_layout_callouts_auto_numbering_and_explicit_preservation():
    entries = [
        {"item": "First", "bounds": {"x": 40, "y": 50, "width": 120, "height": 28},
         "spec": {"color": "#E53935", "label": "One"}},
        {"item": "Second", "bounds": {"x": 40, "y": 140, "width": 120, "height": 28},
         "spec": {"color": "#1976D2", "number": 5, "label": "Explicit"}},
        {"item": "Third", "bounds": {"x": 40, "y": 230, "width": 120, "height": 28},
         "spec": {"color": "#2E7D32", "label": None}},
    ]
    planned_off = highlights.layout_callouts(500, 400, entries, auto_number=False)
    assert [p["number"] for p in planned_off] == [None, 5, None]
    report_off = highlights.build_matched_report(planned_off)
    assert "number" not in report_off[0]
    assert report_off[1]["number"] == 5
    assert "number" not in report_off[2]
    assert planned_off[2]["pill"] is None

    planned_on = highlights.layout_callouts(500, 400, entries, auto_number=True)
    assert [p["number"] for p in planned_on] == [1, 5, 2]
    report_on = highlights.build_matched_report(planned_on)
    assert [r["number"] for r in report_on] == [1, 5, 2]
    # Third entry has no label, so it gets a compact number-only badge.
    assert planned_on[2]["pill"] is not None
    assert planned_on[2]["pill"]["width"] < planned_on[0]["pill"]["width"]


def test_layout_callouts_auto_avoids_pills_frames_obstacles_breaks_and_edges():
    cw, ch = 640, 420
    entries = [
        # Near top-left corner: cannot go above frame without clipping canvas top.
        {"item": "A", "bounds": {"x": 16, "y": 8, "width": 140, "height": 28},
         "spec": {"color": "#E53935", "label": "Top field"}},
        # Immediately to the right of A, also near top edge.
        {"item": "B", "bounds": {"x": 170, "y": 8, "width": 140, "height": 28},
         "spec": {"color": "#1976D2", "label": "Adjacent"}},
        # Tightly stacked vertical fields with obstacle tabs above and break strip below.
        {"item": "C", "bounds": {"x": 20, "y": 110, "width": 180, "height": 28},
         "spec": {"color": "#2E7D32", "label": "Customer"}},
        {"item": "D", "bounds": {"x": 20, "y": 148, "width": 180, "height": 28},
         "spec": {"color": "#8E24AA", "label": "Contract"}},
        # Near bottom-right edge.
        {"item": "E", "bounds": {"x": 490, "y": 380, "width": 136, "height": 28},
         "spec": {"color": "#EF6C00", "label": "Save"}},
    ]
    obstacles = [
        {"x": 20, "y": 72, "width": 260, "height": 28},   # tab bar directly above C
        {"x": 20, "y": 186, "width": 220, "height": 26},  # another field directly below D
    ]
    break_strips = [
        {"x": 0, "y": 240, "width": cw, "height": 24},
    ]
    planned = highlights.layout_callouts(
        cw, ch, entries, obstacles=obstacles, break_strips=break_strips, auto_number=True,
    )
    pills = [p["pill"] for p in planned]
    frames = [p["bounds"] for p in planned]
    assert all(p is not None for p in pills)

    for i, pill in enumerate(pills):
        assert _inside(pill, cw, ch), f"pill {i} outside canvas: {pill}"
        for j, other in enumerate(pills):
            if i != j:
                assert not _intersects(pill, other), f"pill {i} overlaps pill {j}: {pill} vs {other}"
        for j, frame in enumerate(frames):
            assert not _intersects(pill, frame), f"pill {i} overlaps frame {j}: {pill} vs {frame}"
        for obs in obstacles:
            assert not _intersects(pill, obs), f"pill {i} overlaps obstacle: {pill} vs {obs}"
        for brk in break_strips:
            assert not _intersects(pill, brk), f"pill {i} overlaps break strip: {pill} vs {brk}"


def test_layout_callouts_explicit_positions_and_inside_fallback():
    cw, ch = 400, 300
    # Explicit placement placed first; auto neighbor dodges it.
    entries = [
        {"item": "Target", "bounds": {"x": 140, "y": 120, "width": 100, "height": 40},
         "spec": {"color": "#E53935", "number": 1, "label": "Fixed", "labelPosition": "bottom-right"}},
        {"item": "Full", "bounds": {"x": 4, "y": 4, "width": 392, "height": 292},
         "spec": {"color": "#1976D2", "number": 2, "label": "Dialog", "labelPosition": "auto"}},
    ]
    planned = highlights.layout_callouts(cw, ch, entries)
    p0 = planned[0]["pill"]
    assert p0["position"] == "bottom-right"
    assert p0["y"] >= 160
    assert _inside(p0, cw, ch)

    p1 = planned[1]["pill"]
    assert p1["position"].startswith("inside-")
    assert _inside(p1, cw, ch)
    assert not _intersects(p1, p0)


# ---------------------------------------------------------------------------
# Pure-Python PNG empty-band collapse, wavy break line, and coordinate remap
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bg,expected_wave", [
    ((255, 255, 255), (150, 156, 163)),  # light theme
    ((26, 26, 26), (132, 138, 148)),     # dark theme
])
def test_collapse_empty_png_draws_wavy_break_and_remaps_boxes(bg, expected_wave):
    png = _make_synthetic_form_png(600, 560, bg=bg, empty_bands=((150, 440),))
    boxes = [
        {"item": "Header", "bounds": {"x": 24, "y": 20, "width": 300, "height": 30}, "spec": {"color": "#E53935"}},
        {"item": "TallTable", "bounds": {"x": 14, "y": 60, "width": 570, "height": 400}, "spec": {"color": "#1976D2"}},
        {"item": "FooterBtn", "bounds": {"x": 420, "y": 460, "width": 150, "height": 32}, "spec": {"color": "#2E7D32"}},
    ]
    obstacles = [
        {"x": 28, "y": 100, "width": 430, "height": 22},
        {"x": 28, "y": 460, "width": 200, "height": 32},
    ]
    res = highlights.collapse_empty_png(
        png, highlights.DEFAULT_COLLAPSE_EMPTY, scale_factor=1.0, boxes=boxes, obstacles=obstacles,
    )
    assert len(res["collapsedBands"]) == 1
    band = res["collapsedBands"][0]
    removed = band["removedHeight"]
    assert removed > 180
    assert res["height"] == 560 - removed
    assert _png_size(res["pngBytes"]) == (600, res["height"])
    # Double wavy break line pixels present in the collapsed PNG.
    assert _count_near_color(res["pngBytes"], expected_wave, tol=16) > 400

    # Verify wave is actually wavy (non-flat Y profile across X inside the break strip).
    w, h, rgb = highlights.decode_png_rgb(res["pngBytes"])
    wave_ys_by_col = []
    for x in range(40, w - 40, 12):
        ys = [
            y for y in range(band["top"], band["bottom"])
            if abs(rgb[(y * w + x) * 3] - expected_wave[0]) <= 24
            and abs(rgb[(y * w + x) * 3 + 1] - expected_wave[1]) <= 24
        ]
        if ys:
            wave_ys_by_col.append(min(ys))
    assert len(set(wave_ys_by_col)) >= 3

    # Exact coordinate remapping: above unchanged, spanning shrunk, below shifted.
    by_item = {b["item"]: b["bounds"] for b in res["boxes"]}
    assert by_item["Header"] == {"x": 24, "y": 20, "width": 300, "height": 30}
    assert by_item["TallTable"]["y"] == 60
    assert abs(by_item["TallTable"]["height"] - (400 - removed)) <= 1
    assert abs(by_item["FooterBtn"]["y"] - (460 - removed)) <= 1
    assert by_item["FooterBtn"]["height"] == 32
    # Obstacles remapped too and break strip added as an obstacle.
    assert abs(res["obstacles"][1]["y"] - (460 - removed)) <= 1
    assert len(res["breakStrips"]) == 1


def test_collapse_empty_png_multiple_bands_and_short_noop():
    # Two empty bands in one tall image.
    png_two = _make_synthetic_form_png(600, 760, empty_bands=((150, 360), (430, 640)))
    boxes = [
        {"item": "Middle", "bounds": {"x": 28, "y": 380, "width": 200, "height": 24}, "spec": {"color": "#E53935"}},
        {"item": "Bottom", "bounds": {"x": 420, "y": 660, "width": 150, "height": 32}, "spec": {"color": "#1976D2"}},
    ]
    res = highlights.collapse_empty_png(png_two, highlights.DEFAULT_COLLAPSE_EMPTY, boxes=boxes)
    assert len(res["collapsedBands"]) == 2
    total_removed = sum(b["removedHeight"] for b in res["collapsedBands"])
    assert res["height"] == 760 - total_removed
    assert abs(res["boxes"][0]["bounds"]["y"] - (380 - res["collapsedBands"][0]["removedHeight"])) <= 1
    assert abs(res["boxes"][1]["bounds"]["y"] - (660 - total_removed)) <= 1

    # Short empty band (< minHeight=80: gap y=122..186 is 64 px) produces no collapse.
    png_short = _make_synthetic_form_png(600, 230, empty_bands=((140, 170),))
    noop = highlights.collapse_empty_png(png_short, highlights.DEFAULT_COLLAPSE_EMPTY, boxes=[])
    assert noop["collapsedBands"] == []
    assert noop["pngBytes"] == png_short


# ---------------------------------------------------------------------------
# edt_form_render: validation, cropToForm, groups, autoNumber, collapseEmpty
# ---------------------------------------------------------------------------


def test_form_render_validates_new_parameters_and_edt_engine_guards():
    bridge = lambda n, a: reply({})
    with pytest.raises(form_render.RenderError, match="cropToForm must be a boolean"):
        form_render.run({"projectName": "P", "formFqn": "CommonForm.F", "cropToForm": "yes"}, bridge)
    with pytest.raises(form_render.RenderError, match="autoNumber must be a boolean"):
        form_render.run({"projectName": "P", "formFqn": "CommonForm.F", "autoNumber": 1}, bridge)
    with pytest.raises(form_render.RenderError, match="collapseEmpty"):
        form_render.run({"projectName": "P", "formFqn": "CommonForm.F", "collapseEmpty": "yes"}, bridge)
    with pytest.raises(form_render.RenderError, match="text and row selectors"):
        form_render.run({"projectName": "P", "formFqn": "CommonForm.F", "highlights": [{"text": "Tab"}]}, bridge)
    for param, value in (("cropToForm", True), ("autoNumber", True), ("collapseEmpty", True)):
        with pytest.raises(form_render.RenderError, match='engine "client"'):
            form_render.run({"projectName": "P", "formFqn": "CommonForm.F", "engine": "edt", param: value}, bridge)


def test_form_render_chromium_crop_groups_auto_number_and_collapse_empty(tmp_path, monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        browser = _chromium_page(playwright)
        if browser is None:
            pytest.skip("no Chromium for Playwright")
        browser.close()

    monkeypatch.setattr(client_assets, "load", lambda platform=None: ASSETS)
    # Build a form with two header fields and a tall table (10 rows tall, only 1 row filled -> big empty area).
    model = view()
    tall_tbl = make_table("СписокСтрок", ["Код", "Наименование"])
    find(tall_tbl, "СписокСтрок")["height"] = 10
    content = find(model["lay"], "Главное#content")
    content["children"].append(tall_tbl)
    bridge = lambda n, a: reply({"ok": True, "layModel": model})
    data = {
        "values": {"Наименование": "Заказ 42", "Владелец": "ООО Пример"},
        "tables": {"СписокСтрок": {"rows": [["001", "Товар А"]]}},
    }

    full_png = tmp_path / "full.png"
    full_rep = form_render.run({
        "projectName": "P", "formFqn": "CommonForm.F", "scale": 100, "data": data, "outPath": str(full_png),
    }, bridge)

    crop_png = tmp_path / "crop_groups.png"
    crop_rep = form_render.run({
        "projectName": "P", "formFqn": "CommonForm.F", "scale": 100, "data": data,
        "cropToForm": True, "autoNumber": True, "outPath": str(crop_png),
        "highlights": [
            {"items": ["Наименование", "Владелец"], "label": "Шапка", "color": "#1976D2"},
            {"items": ["СписокСтрок", "MissingInGroup"], "label": "Таблица", "color": "#2E7D32"},
            {"items": ["MissingA", "MissingB"], "label": "Нет"},
            {"item": "ФормаЗаписатьИЗакрыть", "label": "Сохранить", "color": "#E53935"},
        ],
    }, bridge)
    assert crop_rep["screenshotCropped"] is True
    assert crop_rep["screenshotCrop"]["x"] > 0 and crop_rep["screenshotCrop"]["y"] > 0
    assert crop_rep["width"] < full_rep["width"] and crop_rep["height"] < full_rep["height"]
    matched = crop_rep["highlights"]["matched"]
    assert len(matched) == 3
    assert [m["number"] for m in matched] == [1, 2, 3]
    assert matched[0]["items"] == ["Наименование", "Владелец"]
    assert matched[1]["items"] == ["СписокСтрок"]
    assert matched[1]["missingItems"] == ["MissingInGroup"]
    assert crop_rep["highlights"]["missing"] == ["MissingInGroup", "MissingA", "MissingB"]
    assert _count_near_color(crop_png.read_bytes(), (25, 118, 210)) > 150
    assert _count_near_color(crop_png.read_bytes(), (229, 57, 53)) > 100

    # Collapse empty table filler area with wavy break line BEFORE drawing highlights.
    col_png = tmp_path / "collapsed.png"
    col_rep = form_render.run({
        "projectName": "P", "formFqn": "CommonForm.F", "scale": 100, "data": data,
        "cropToForm": True, "collapseEmpty": True, "autoNumber": True, "outPath": str(col_png),
        "highlights": [
            {"items": ["Наименование", "Владелец"], "label": "Шапка", "color": "#1976D2"},
            {"item": "СписокСтрок", "label": "Таблица", "color": "#2E7D32"},
            {"item": "ФормаЗаписатьИЗакрыть", "label": "Сохранить", "color": "#E53935"},
        ],
    }, bridge)
    assert len(col_rep["collapsedBands"]) >= 1
    assert col_rep["height"] < crop_rep["height"] - 80
    col_bytes = col_png.read_bytes()
    assert _png_size(col_bytes) == (col_rep["width"], col_rep["height"])
    assert _count_near_color(col_bytes, (150, 156, 163), tol=18) > 200
    # Bottom button highlight remapped inside collapsed image height.
    btn_entry = col_rep["highlights"]["matched"][2]
    assert btn_entry["number"] == 3
    assert btn_entry["bounds"]["y"] + btn_entry["bounds"]["height"] <= col_rep["height"]
    assert btn_entry["bounds"]["y"] < crop_rep["highlights"]["matched"][2]["bounds"]["y"] - 80
    assert _count_near_color(col_bytes, (229, 57, 53)) > 100


# ---------------------------------------------------------------------------
# edt_test_form (form_run + native_web): text/row selectors, items, collapseEmpty
# ---------------------------------------------------------------------------


def test_form_run_validates_auto_number_collapse_empty_and_cli_flag(tmp_path):
    infobase = tmp_path / "ib"
    infobase.mkdir()
    (infobase / "1Cv8.1CD").write_bytes(b"ib")
    artifact = tmp_path / "Sample.epf"
    artifact.write_bytes(b"epf")
    environ = {form_run.ENV_INFOBASE: str(infobase), form_run.ENV_PLATFORM: str(tmp_path / "bin")}
    seen = []

    def runner(args):
        seen.append(args)
        return {
            "ok": True,
            "status": "scenario_completed",
            "collapsedBands": [{"originalTop": 200, "originalBottom": 420, "top": 200, "bottom": 224, "removedHeight": 196}],
        }

    ans = form_run.run_tool(
        {
            "path": str(artifact), "form": "ExternalDataProcessor.Sample.Form.Form",
            "webClient": True, "autoNumber": True, "collapseEmpty": True,
            "highlights": [{"text": "Access"}, {"item": "Lines", "row": 0}],
            "steps": [{"action": "read_form"}],
        },
        runner=runner, environ=environ,
    )
    assert ans["ok"] is True
    assert seen[-1].web_auto_number is True
    assert seen[-1].collapse_empty == highlights.DEFAULT_COLLAPSE_EMPTY
    assert ans["collapsedBands"][0]["removedHeight"] == 196

    bad_auto = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Sample.Form.Form",
         "autoNumber": True, "steps": [{"action": "read_form"}]},
        runner=runner, environ=environ,
    )
    assert bad_auto["status"] == "invalid_input" and "webClient" in bad_auto["error"]

    bad_col = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Sample.Form.Form",
         "webClient": True, "screenshot": False, "collapseEmpty": True, "steps": [{"action": "read_form"}]},
        runner=runner, environ=environ,
    )
    assert bad_col["status"] == "invalid_input" and "screenshot" in bad_col["error"]

    parser = cli.build_parser("test-form")
    base_argv = [
        "--platform-bin", str(tmp_path), "--test-infobase", str(infobase),
        "--scope", "fixture", "--epf", str(artifact),
        "--form", "ExternalDataProcessor.Sample.Form.Form", "--button", "Run",
        "--output-dir", str(tmp_path / "out"),
    ]
    assert parser.parse_args(base_argv).collapse_empty is False
    assert parser.parse_args([*base_argv, "--collapse-empty"]).collapse_empty is True
    assert "autoNumber" in form_run.DESCRIPTOR["inputSchema"]["properties"]
    assert "collapseEmpty" in form_run.DESCRIPTOR["inputSchema"]["properties"]


def test_native_web_capture_text_row_group_selectors_crop_and_collapse(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        browser = _chromium_page(playwright)
        if browser is None:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1100, "height": 760})
            page.set_content("""
                <style>
                    body { margin: 0; font-family: sans-serif; background: #f2f2f2; }
                    #sidebar { position: fixed; left: 0; top: 0; width: 180px; height: 760px; background: #e8eef5; padding: 12px; box-sizing: border-box; }
                    .navItem { padding: 8px 10px; margin-bottom: 6px; background: #fff; border-radius: 4px; }
                    #workAreaItem_0 { position: fixed; left: 180px; top: 0; width: 920px; height: 760px; background: #ffffff; padding: 16px; box-sizing: border-box; }
                    .grid { border: 1px solid #d0d0d0; width: 840px; }
                    .gridHead { display: flex; background: #f5f5f5; border-bottom: 1px solid #d0d0d0; }
                    .gridBody { min-height: 320px; background: #ffffff; }
                    .gridLine { display: flex; border-bottom: 1px solid #eee; height: 28px; align-items: center; }
                    .gridBox { padding: 0 10px; width: 200px; }
                    .press { display: inline-block; padding: 5px 12px; background: #ffdd00; border-radius: 4px; }
                </style>
                <div id="sidebar">
                    <div class="navItem">Sales</div>
                    <div class="navItem">Reports</div>
                </div>
                <div id="workAreaItem_0">
                    <div id="workAreaItem_0headerTopLine" style="height: 30px;">
                        <span id="workAreaItem_0headerTopLine_title">Invoice</span>
                    </div>
                    <div id="workAreaItem_0formContent">
                        <div id="form1_mainGroup">
                            <div id="form1_Pages" class="frameTabs" style="display:flex;gap:12px;margin:8px 0;">
                                <div id="thpage_form1_TabMain" class="select" data-content="Main">Main</div>
                                <div id="thpage_form1_TabAccess" data-content="Access">Access</div>
                            </div>
                            <div style="display:flex;gap:16px;margin:10px 0;">
                                <div id="form1_Code" class="field" style="width:140px;height:26px;">
                                    <input id="form1_Code_i0" value="INV-10" style="width:130px;height:22px;">
                                </div>
                                <div id="form1_Owner" class="field" style="width:180px;height:26px;">
                                    <input id="form1_Owner_i0" value="Sample Person" style="width:170px;height:22px;">
                                </div>
                                <div id="form1_Post" class="press">Post</div>
                            </div>
                            <div id="grid_form1_Lines" class="grid" style="margin-top: 12px;">
                                <div id="form1_Lines" class="grid" style="border:0;">
                                    <div class="gridHead"><div class="gridBox">Item</div><div class="gridBox">Qty</div></div>
                                    <div class="gridBody">
                                        <div class="gridLine select"><div class="gridBox">Alpha Widget</div><div class="gridBox">3</div></div>
                                        <div class="gridLine"><div class="gridBox">Beta Module</div><div class="gridBox">7</div></div>
                                    </div>
                                </div>
                            </div>
                            <div id="form1_Footer" class="press" style="margin-top: 14px;">Close</div>
                        </div>
                    </div>
                </div>
            """)

            # 1. Full window with text selector (section switch, tab, button) + row selectors + group.
            full_dir = tmp_path / "full"
            full_dir.mkdir()
            specs_full = highlights.normalize([
                {"text": "Sales", "label": "Section", "color": "#8E24AA"},
                {"text": "Access", "label": "Tab", "color": "#1976D2"},
                {"text": "Post", "label": "Action", "color": "#2E7D32"},
                {"item": "Lines", "row": 0, "label": "Row 0", "color": "#E53935"},
                {"row": "Beta Module", "label": "By text", "color": "#EF6C00"},
                {"items": ["Code", "Owner"], "label": "Header pair", "color": "#00838F"},
            ], allow_web_selectors=True)
            res_full = native_web.capture(
                page, full_dir, pii.Filter(), time.monotonic() + 30,
                highlights=specs_full, title="Invoice", auto_number=True,
            )
            assert page.locator(f"#{native_web._HIGHLIGHT_OVERLAY_ID}").count() == 0
            assert len(res_full["highlights"]["matched"]) == 6
            assert res_full["highlights"]["missing"] == []
            assert [m["number"] for m in res_full["highlights"]["matched"]] == [1, 2, 3, 4, 5, 6]
            # Section switch in left sidebar has x < 180.
            assert res_full["highlights"]["matched"][0]["bounds"]["x"] < 180
            # Row 1 ("Beta Module") is below Row 0 ("Alpha Widget").
            assert res_full["highlights"]["matched"][4]["bounds"]["y"] > res_full["highlights"]["matched"][3]["bounds"]["y"]

            # 2. Combined cropToForm + collapseEmpty + autoNumber + PII masking.
            col_dir = tmp_path / "collapsed"
            col_dir.mkdir()
            specs_col = highlights.normalize([
                {"items": ["Code", "Owner"], "label": "Header", "color": "#1976D2"},
                {"item": "Lines", "row": "Beta Module", "label": "Selected", "color": "#2E7D32"},
                {"text": "Close", "label": "Footer", "color": "#E53935"},
            ], allow_web_selectors=True)
            res_col = native_web.capture(
                page, col_dir, pii.Filter("redact"), time.monotonic() + 30,
                highlights=specs_col, title="Invoice", crop_to_form=True, auto_number=True,
                collapse_empty=highlights.DEFAULT_COLLAPSE_EMPTY,
            )
            assert res_col["screenshotMasked"] is True
            assert res_col["screenshotCropped"] is True
            assert len(res_col["collapsedBands"]) >= 1
            col_png = (col_dir / "screenshot.png").read_bytes()
            cw, ch = _png_size(col_png)
            assert cw == 920 and ch < 700
            assert [m["number"] for m in res_col["highlights"]["matched"]] == [1, 2, 3]
            # Footer button remapped inside the shorter collapsed frame.
            footer = res_col["highlights"]["matched"][2]["bounds"]
            assert footer["y"] + footer["height"] <= ch
            assert _count_near_color(col_png, (150, 156, 163), tol=18) > 200
            assert _count_near_color(col_png, (229, 57, 53)) > 80
            assert _count_near_color(col_png, (25, 118, 210)) > 80
        finally:
            browser.close()


def test_normalize_rejects_text_and_row_together() -> None:
    with pytest.raises(highlights.HighlightError, match="both text and row"):
        highlights.normalize([{"text": "Main", "row": 0}], allow_web_selectors=True)
    with pytest.raises(highlights.HighlightError, match="both text and row"):
        highlights.normalize(
            [{"items": [{"text": "Main", "row": "Alpha"}]}],
            allow_web_selectors=True,
        )


def test_decode_png_rgb_edge_formats() -> None:
    import struct
    import zlib

    def build_png(w: int, h: int, color_type: int, raw: bytes, interlace: int = 0) -> bytes:
        ihdr = struct.pack(">IIBBBBB", w, h, 8, color_type, 0, 0, interlace)
        return (
            _png_collapse._PNG_SIGNATURE
            + _png_collapse._chunk(b"IHDR", ihdr)
            + _png_collapse._chunk(b"IDAT", zlib.compress(raw))
            + _png_collapse._chunk(b"IEND", b"")
        )

    # Interlaced PNG must be rejected explicitly.
    interlaced = build_png(2, 1, 2, b"\x00" + b"\x10\x20\x30" * 2, interlace=1)
    with pytest.raises(ValueError, match="interlaced"):
        _png_collapse.decode_png_rgb(interlaced)

    # Opaque RGBA row uses the fast slice path.
    rgba_opaque = build_png(2, 1, 6, b"\x00\x10\x20\x30\xff\x40\x50\x60\xff")
    w, h, rgb = _png_collapse.decode_png_rgb(rgba_opaque)
    assert (w, h, rgb) == (2, 1, b"\x10\x20\x30\x40\x50\x60")

    # Grayscale+Alpha composites over white.
    ga = build_png(3, 1, 4, b"\x00\x00\x00\x00\xff\x00\x80")
    w2, h2, rgb2 = _png_collapse.decode_png_rgb(ga)
    assert (w2, h2) == (3, 1)
    assert rgb2[0:3] == b"\xff\xff\xff"
    assert rgb2[3:6] == b"\x00\x00\x00"
    assert rgb2[6:9] == bytes([127, 127, 127])
