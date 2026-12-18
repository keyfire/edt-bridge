"""Tests for EDT-RENDER-08: guide callout cards, curved/orthogonal/straight SVG arrows,
distinct multicolor palette, separateFrames for multi-item groups, calloutOffset,
and cropToItems (partial-context element cropping).
"""
from __future__ import annotations

import pytest

from edt_bridge_mcp import form_render, form_run, highlights
from test_form_crop import _png_size
from test_form_render import ASSETS, field, page as make_page, reply, view
from test_highlights import _count_near_color


# ---------------------------------------------------------------------------
# Normalization and validation
# ---------------------------------------------------------------------------


def test_normalize_guide_arrow_palette_separate_frames_and_offset():
    assert highlights.normalize_callout_style(None) == "compact"
    assert highlights.normalize_callout_style("GUIDE") == "guide"
    assert highlights.normalize_callout_arrow(None) == "auto"
    assert highlights.normalize_callout_arrow("CURVED") == "curved"
    assert highlights.normalize_callout_arrow("orthogonal") == "orthogonal"
    assert highlights.normalize_callout_arrow("straight") == "straight"
    assert highlights.normalize_callout_arrow("none") == "none"
    assert highlights.normalize_callout_palette(None) == "single"
    assert highlights.normalize_callout_palette("DISTINCT") == "distinct"

    specs = highlights.normalize(
        [
            {"item": "BtnSave", "label": "Save document", "arrow": "CURVED", "calloutOffset": [120, -40]},
            {"items": ["Code", "FooterNote"], "separateFrames": True, "label": "Check both"},
            {"item": "Amount", "color": "#2E7D32", "arrow": "orthogonal"},
        ],
        palette="distinct",
    )
    assert specs[0]["color"] == highlights.DISTINCT_PALETTE[0]
    assert specs[0]["arrow"] == "curved"
    assert specs[0]["calloutOffset"] == [120, -40]
    assert specs[1]["color"] == highlights.DISTINCT_PALETTE[1]
    assert specs[1]["separateFrames"] is True
    # Explicit color wins over distinct palette.
    assert specs[2]["color"] == "#2E7D32"
    assert specs[2]["arrow"] == "orthogonal"


@pytest.mark.parametrize("bad", [
    [{"item": "A", "arrow": "wavy"}],
    [{"item": "A", "arrow": 123}],
    [{"item": "A", "separateFrames": True}],
    [{"items": ["A"], "separateFrames": "yes"}],
    [{"item": "A", "calloutOffset": [10]}],
    [{"item": "A", "calloutOffset": [10, "20"]}],
    [{"item": "A", "calloutOffset": [True, 0]}],
    [{"item": "A", "calloutOffset": [5000, 0]}],
])
def test_normalize_rejects_invalid_edt_render_08_fields(bad):
    with pytest.raises(highlights.HighlightError):
        highlights.normalize(bad)


def test_normalize_crop_to_items():
    assert highlights.normalize_crop_to_items(None) is None
    assert highlights.normalize_crop_to_items(False) is None
    assert highlights.normalize_crop_to_items(True) == {
        "items": None,
        "padding": highlights.DEFAULT_CROP_ITEMS_PADDING,
    }
    assert highlights.normalize_crop_to_items(["Code", "Name"]) == {
        "items": ["Code", "Name"],
        "padding": highlights.DEFAULT_CROP_ITEMS_PADDING,
    }
    assert highlights.normalize_crop_to_items({"items": ["Code"], "padding": 72}) == {
        "items": ["Code"],
        "padding": 72,
    }
    assert highlights.normalize_crop_to_items({"padding": 30}) == {
        "items": None,
        "padding": 30,
    }
    for bad in ("Code", [], [""], {"padding": -1}, {"padding": 500}, {"unknown": 1}, {"padding": True}):
        with pytest.raises(highlights.HighlightError):
            highlights.normalize_crop_to_items(bad)


# ---------------------------------------------------------------------------
# Geometry: curved, orthogonal, straight arrows, separateFrames, crop box
# ---------------------------------------------------------------------------


def test_layout_guide_curved_orthogonal_straight_arrows():
    entries = [
        {
            "item": "FieldA",
            "bounds": {"x": 40, "y": 40, "width": 160, "height": 28},
            "spec": {"item": "FieldA", "label": "Check field A", "calloutOffset": [220, 80]},
        },
        {
            "item": "FieldB",
            "bounds": {"x": 40, "y": 120, "width": 160, "height": 28},
            "spec": {"item": "FieldB", "label": "Check field B", "arrow": "orthogonal", "calloutOffset": [220, 60]},
        },
        {
            "item": "FieldC",
            "bounds": {"x": 40, "y": 240, "width": 160, "height": 28},
            "spec": {"item": "FieldC", "label": "Check field C", "arrow": "straight", "calloutOffset": [220, 40]},
        },
    ]
    planned = highlights.layout_callouts(
        800, 500, entries,
        auto_number=True,
        callout_style="guide",
        callout_arrow="auto",
        callout_palette="distinct",
    )
    assert [p["number"] for p in planned] == [1, 2, 3]
    assert [p["color"] for p in planned] == list(highlights.DISTINCT_PALETTE[:3])
    assert planned[0]["calloutStyle"] == "guide"
    assert planned[0]["arrow"]["style"] == "curved"
    assert " Q " in planned[0]["arrow"]["path"] or " C " in planned[0]["arrow"]["path"]
    assert planned[1]["arrow"]["style"] == "orthogonal"
    assert planned[1]["arrow"]["path"].count(" L ") >= 2
    assert planned[2]["arrow"]["style"] == "straight"
    assert planned[2]["arrow"]["path"].count(" L ") == 1


def test_layout_arrow_mode_never_covers_small_button_with_inside_fallback():
    entries = [
        {
            "item": "BtnSave",
            "bounds": {"x": 517, "y": 24, "width": 105, "height": 40},
            "spec": {"item": "BtnSave", "label": "Click Save", "number": 3},
        }
    ]
    obstacles = [
        {"x": 20, "y": 24, "width": 400, "height": 36},
        {"x": 626, "y": 24, "width": 200, "height": 40},
        {"x": 830, "y": 24, "width": 180, "height": 40},
    ]
    planned = highlights.layout_callouts(
        1100, 580, entries,
        obstacles=obstacles,
        callout_style="guide",
        callout_arrow="orthogonal",
    )
    pill = planned[0]["pill"]
    btn = entries[0]["bounds"]
    # Card must stay outside the small button and connect via an arrow.
    assert not pill["position"].startswith("inside-")
    assert (
        pill["x"] + pill["width"] <= btn["x"]
        or pill["x"] >= btn["x"] + btn["width"]
        or pill["y"] + pill["height"] <= btn["y"]
        or pill["y"] >= btn["y"] + btn["height"]
    )
    assert planned[0].get("arrow") is not None
    assert planned[0]["arrow"]["style"] == "orthogonal"


def test_layout_separate_frames_marks_extra_frames_and_keeps_report():
    entries = [
        {
            "items": ["Header", "SideColumn"],
            "bounds": {"x": 20, "y": 20, "width": 480, "height": 340},
            "frames": [
                {"x": 20, "y": 20, "width": 480, "height": 44},
                {"x": 20, "y": 140, "width": 120, "height": 220},
            ],
            "spec": {
                "items": ["Header", "SideColumn"],
                "separateFrames": True,
                "label": "Verify header and list",
                "number": 1,
                "calloutOffset": [200, 260],
            },
        }
    ]
    planned = highlights.layout_callouts(
        800, 500, entries,
        callout_style="guide",
        callout_arrow="curved",
    )
    item = planned[0]
    assert len(item["frames"]) == 2
    assert len(item["extraFrames"]) == 1
    assert item["arrowTargetBounds"] == item["frames"][1]
    assert item["extraFrames"][0] == item["frames"][0]
    assert item["arrow"]["style"] == "curved"

    report = highlights.build_matched_report(planned)
    assert report[0]["frames"] == item["frames"]


def test_compute_crop_box_and_shift_planned_items():
    planned = highlights.layout_callouts(
        1000, 700,
        [
            {
                "item": "Btn",
                "bounds": {"x": 300, "y": 250, "width": 120, "height": 32},
                "spec": {"item": "Btn", "label": "Click here", "number": 1, "calloutOffset": [160, -60]},
            }
        ],
        callout_style="guide",
        callout_arrow="curved",
    )
    crop = highlights.compute_crop_box(1000, 700, [planned[0]["bounds"]], planned, padding=48)
    assert crop is not None
    assert crop["x"] <= 300 - 48
    assert crop["y"] <= planned[0]["pill"]["y"] - 16
    assert crop["x"] + crop["width"] >= planned[0]["pill"]["x"] + planned[0]["pill"]["width"] + 16
    assert crop["width"] < 1000 and crop["height"] < 700

    shifted = highlights.shift_planned_items(planned, crop["x"], crop["y"])
    assert shifted[0]["bounds"]["x"] == planned[0]["bounds"]["x"] - crop["x"]
    assert shifted[0]["pill"]["x"] == planned[0]["pill"]["x"] - crop["x"]
    assert shifted[0]["arrow"]["start"][0] == pytest.approx(planned[0]["arrow"]["start"][0] - crop["x"], abs=0.2)


# ---------------------------------------------------------------------------
# Engine / tool input guards
# ---------------------------------------------------------------------------


def test_form_render_rejects_new_options_for_edt_engine_and_empty_crop_to_items(tmp_path):
    for extra in (
        {"calloutStyle": "guide"},
        {"calloutArrow": "curved"},
        {"calloutPalette": "distinct"},
        {"cropToItems": ["Code"]},
    ):
        with pytest.raises(form_render.RenderError, match='engine "client"'):
            form_render.run(
                {"projectName": "Demo", "formFqn": "CommonForm.F", "engine": "edt", **extra},
                lambda _n, _a: {},
            )

    with pytest.raises(form_render.RenderError, match="cropToItems=true requires highlights"):
        form_render.run(
            {"projectName": "Demo", "formFqn": "CommonForm.F", "cropToItems": True},
            lambda _n, _a: {},
        )


def test_form_run_validates_new_callout_and_crop_options(tmp_path):
    dummy = tmp_path / "demo.epf"
    dummy.write_bytes(b"epf")
    ib = tmp_path / "ib"
    ib.mkdir()
    (ib / "1Cv8.1CD").write_bytes(b"db")
    plat = tmp_path / "plat"
    plat.mkdir()
    env = {
        form_run.ENV_INFOBASE: str(ib),
        form_run.ENV_PLATFORM: str(plat),
    }
    res = form_run.run_tool(
        {
            "path": str(dummy),
            "form": "ExternalDataProcessor.Demo.Form.Form",
            "button": "Run",
            "webClient": False,
            "calloutStyle": "guide",
        },
        environ=env,
    )
    assert res["status"] == "invalid_input"
    assert "webClient=true" in res["error"]

    res_crop = form_run.run_tool(
        {
            "path": str(dummy),
            "form": "ExternalDataProcessor.Demo.Form.Form",
            "button": "Run",
            "webClient": True,
            "cropToItems": True,
        },
        environ=env,
    )
    assert res_crop["status"] == "invalid_input"
    assert "cropToItems=true requires highlights" in res_crop["error"]


# ---------------------------------------------------------------------------
# End-to-end Chromium rendering checks
# ---------------------------------------------------------------------------


def _sample_form_model() -> dict:
    cmd_bar = {
        "_c": "HippoLayCommandBar",
        "name": "FormCommandBar",
        "location": "Auto",
        "children": [
            {
                "_c": "HippoLayCommand",
                "name": "BtnSave",
                "title": "Save",
                "representation": "Text",
                "importance": "Main",
                "locationInCommandBar": "InCommandBar",
                "formModelElement": {"_ref": "Button", "name": "BtnSave", "defaultButton": True},
            },
            {
                "_c": "HippoLayCommand",
                "name": "BtnCheck",
                "title": "Check connection",
                "representation": "Text",
                "locationInCommandBar": "InCommandBar",
                "formModelElement": {"_ref": "Button", "name": "BtnCheck"},
            },
        ],
    }
    lay = {
        "_c": "HippoLayForm",
        "languageCode": "en",
        "children": [
            cmd_bar,
            {
                "_c": "HippoLayPanel",
                "name": "$scrl",
                "children": [
                    field("ServerUrl", "Server URL", "ServerUrl", width=36),
                    field("AccessToken", "Access token", "AccessToken", width=36),
                    field("TimeoutSec", "Timeout (sec)", "TimeoutSec", width=12),
                    field("Notes", "Notes", "Notes", width=40, height=4, multiLine=True),
                ],
            },
        ],
    }
    return {
        "languageCode": "en",
        "form": {"scaleVariant": "Normal", "title": "Connection settings"},
        "lay": lay,
    }


def test_form_render_guide_curved_distinct_and_separate_frames_png(tmp_path, monkeypatch):
    pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(form_render.client_assets, "load", lambda _p=None: ASSETS)
    out = tmp_path / "guide_curved.png"
    res = form_render.run(
        {
            "projectName": "Demo",
            "formFqn": "CommonForm.Settings",
            "outPath": str(out),
            "width": 960,
            "height": 540,
            "scale": 100,
            "autoNumber": True,
            "calloutStyle": "guide",
            "calloutArrow": "curved",
            "calloutPalette": "distinct",
            "data": {
                "values": {
                    "ServerUrl": "wss://example.invalid/v1/realtime",
                    "AccessToken": "token-demo",
                    "TimeoutSec": "30",
                }
            },
            "highlights": [
                {"item": "ServerUrl", "label": "Verify server address"},
                {"item": "AccessToken", "label": "Paste access token", "arrow": "orthogonal"},
                {"items": ["BtnSave", "Notes"], "separateFrames": True, "label": "Save changes"},
            ],
        },
        lambda _n, _a: reply({"ok": True, "layModel": _sample_form_model()}),
    )
    assert res["ok"] is True
    png = out.read_bytes()
    # Distinct colors 0 (#D93025 -> 217,48,37), 1 (#1A73E8 -> 26,115,232), 2 (#188038 -> 24,128,56) are present.
    assert _count_near_color(png, (217, 48, 37)) > 200
    assert _count_near_color(png, (26, 115, 232)) > 200
    assert _count_near_color(png, (24, 128, 56)) > 200
    matched = res["highlights"]["matched"]
    assert [m["number"] for m in matched] == [1, 2, 3]
    assert len(matched[2]["frames"]) == 2


def test_form_render_crop_to_items_partial_context_with_and_without_highlights(tmp_path, monkeypatch):
    pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(form_render.client_assets, "load", lambda _p=None: ASSETS)
    full_out = tmp_path / "full.png"
    full_res = form_render.run(
        {
            "projectName": "Demo",
            "formFqn": "CommonForm.Settings",
            "outPath": str(full_out),
            "width": 960,
            "height": 560,
            "scale": 100,
        },
        lambda _n, _a: reply({"ok": True, "layModel": _sample_form_model()}),
    )
    full_w, full_h = _png_size(full_out.read_bytes())

    # 1. Crop around named items WITHOUT highlights (clean UI fragment with surrounding context).
    frag_out = tmp_path / "fragment.png"
    frag_res = form_render.run(
        {
            "projectName": "Demo",
            "formFqn": "CommonForm.Settings",
            "outPath": str(frag_out),
            "width": 960,
            "height": 560,
            "scale": 100,
            "cropToItems": {"items": ["ServerUrl", "AccessToken"], "padding": 36},
        },
        lambda _n, _a: reply({"ok": True, "layModel": _sample_form_model()}),
    )
    assert frag_res["ok"] is True
    assert frag_res["screenshotCropped"] is True
    frag_w, frag_h = _png_size(frag_out.read_bytes())
    assert frag_h < full_h - 100
    assert frag_w <= full_w

    # 2. Crop around highlights + guide callouts (cropToItems=true keeps callouts and arrows inside).
    hi_out = tmp_path / "fragment_guide.png"
    hi_res = form_render.run(
        {
            "projectName": "Demo",
            "formFqn": "CommonForm.Settings",
            "outPath": str(hi_out),
            "width": 960,
            "height": 560,
            "scale": 100,
            "autoNumber": True,
            "calloutStyle": "guide",
            "calloutArrow": "curved",
            "calloutPalette": "distinct",
            "cropToItems": True,
            "highlights": [
                {"item": "ServerUrl", "label": "Verify server address"},
                {"item": "AccessToken", "label": "Paste token"},
            ],
        },
        lambda _n, _a: reply({"ok": True, "layModel": _sample_form_model()}),
    )
    assert hi_res["ok"] is True
    assert hi_res["screenshotCropped"] is True
    hi_w, hi_h = _png_size(hi_out.read_bytes())
    assert hi_h < full_h - 60
    for m in hi_res["highlights"]["matched"]:
        assert 0 <= m["bounds"]["x"] < hi_w
        assert 0 <= m["bounds"]["y"] < hi_h
