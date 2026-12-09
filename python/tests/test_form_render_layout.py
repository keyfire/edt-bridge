"""Layout scroll and visible-row metrics for edt_form_render (EDT-RENDER-06)."""
from __future__ import annotations

import json
import pytest

from edt_bridge_mcp import form_render, form_view


def _field(name: str, title: str, width: int = 36) -> dict:
    model = {"_ref": "FormField", "name": name, "dataPath": f"Object.{name}"}
    edit = {"_c": "HippoLayEdit", "name": name, "logFormElementName": name, "formModelElement": model,
            "width": width, "height": 1, "stretchableMode": "Hor"}
    caption = {"_c": "HippoLayStaticText", "name": name + "#title", "logFormElementName": name, "title": title,
               "formModelElement": model}
    return {"_c": "HippoLayFormRichElement", "name": name + "#richGroup", "titlePlacement": "Auto",
            "children": [caption, edit]}


def _table(name: str, columns: list[tuple[str, int]], height: int = 5) -> dict:
    cols = [{
        "_c": "HippoLayTableColumn", "name": name + col, "title": col, "width": width,
        "formModelElement": {"_ref": "FormField", "name": name + col, "dataPath": f"List.{col}"},
    } for col, width in columns]
    grid = {"_c": "HippoLayTable", "name": name, "height": height, "stretchableMode": "Any",
            "rowsSelectionMode": "SingleRow",
            "formModelElement": {"_ref": "Table", "name": name, "dataPath": "List"}, "children": cols}
    group = {"_c": "HippoLayLogicGroup", "name": name + "#group", "role": "TableGroupRole", "children": [grid]}
    return {"_c": "HippoLayFormRichElement", "name": name + "#richGroup", "titlePlacement": "None",
            "children": [group]}


def _wrap_form(children: list[dict]) -> dict:
    lay = {"_c": "HippoLayForm", "languageCode": "ru", "children": [
        {"_c": "HippoLayPanel", "name": "$scrl", "children": children}
    ]}
    return {"languageCode": "ru", "form": {"scaleVariant": "Normal"}, "lay": lay}


def test_resolve_screen_parses_profiles_and_subtracts_chrome():
    label, screen, win = form_view.resolve_screen("1920 x 1080", "v85")
    assert label == "1920x1080"
    assert screen == (1920, 1080)
    assert win == (1920 - form_view.V85_SCREEN_CHROME[0], 1080 - form_view.V85_SCREEN_CHROME[1])

    assert form_view.resolve_screen("desktop", "v85")[0] == "1920x1080"
    assert form_view.resolve_screen("laptop", "v85")[1] == (1366, 768)
    assert form_view.resolve_screen("qhd", "v85")[1] == (2560, 1440)
    assert form_view.resolve_screen("4k", "v85")[1] == (3840, 2160)
    assert form_view.resolve_screen("1920×1080", "taxi")[2] == (
        1920 - form_view.TAXI_SCREEN_CHROME[0], 1080 - form_view.TAXI_SCREEN_CHROME[1]
    )

    with pytest.raises(ValueError):
        form_view.resolve_screen("bad-profile", "v85")
    with pytest.raises(ValueError):
        form_view.resolve_screen("320x240", "v85")


def test_screen_rejected_for_edt_engine():
    with pytest.raises(form_render.RenderError, match="engine \"client\""):
        form_render.run({"projectName": "P", "formFqn": "CommonForm.F", "engine": "edt", "screen": "1920x1080"},
                        lambda name, args: {})


def test_run_propagates_screen_and_layout_metrics(monkeypatch, tmp_path):
    model = _wrap_form([_field("Code", "Code")])
    captured = {}

    def fake_shoot(html_path, png_path, scale, highlights=None, highlight_report=None,
                   layout_report=None, window_size=None):
        captured["window_size"] = window_size
        png_path.write_bytes(b"PNG")
        if layout_report is not None:
            layout_report.update({
                "windowWidth": window_size[0], "windowHeight": window_size[1],
                "viewportWidth": window_size[0] - 48, "viewportHeight": window_size[1] - 120,
                "contentWidth": 400, "contentHeight": 200,
                "formVerticalScroll": False, "formHorizontalScroll": False, "tables": [],
            })
        return window_size[0], window_size[1]

    monkeypatch.setattr(form_render, "shoot", fake_shoot)
    monkeypatch.setattr(form_render.client_assets, "load", lambda path=None: form_view.Assets(source="test"))

    def fake_bridge(tool, args):
        if tool == "edt_form_render":
            return {"result": {"content": [{"text": json.dumps({"ok": True, "layModel": model})}]}}
        return {"result": {"content": [{"text": "{}"}]}}

    out = tmp_path / "form.png"
    report = form_render.run({
        "projectName": "Demo", "formFqn": "CommonForm.Main", "screen": "1920x1080", "outPath": str(out),
    }, fake_bridge)

    assert captured["window_size"] == (1640, 940)
    assert report["layout"]["screen"] == "1920x1080"
    assert report["layout"]["screenWidth"] == 1920
    assert report["layout"]["screenHeight"] == 1080
    assert report["layout"]["formVerticalScroll"] is False
    assert report["layout"]["formHorizontalScroll"] is False
    assert report["layout"]["tables"] == []


def test_chromium_measures_scroll_and_table_rows_on_1920x1080(tmp_path):
    pytest.importorskip("playwright.sync_api")
    _, _, (win_w, win_h) = form_view.resolve_screen("1920x1080", "v85")
    assets = form_view.Assets()

    # 1. Single-column tall record form -> vertical scroll on form body.
    tall_model = _wrap_form([_field(f"Field{i}", f"Field {i}") for i in range(20)])
    tall_html = tmp_path / "tall.html"
    tall_html.write_text(form_view.build(tall_model, interface="v85", assets=assets,
                                         width=win_w, height=win_h).html, encoding="utf-8", newline="")
    tall_metrics: dict = {}
    form_render.shoot(tall_html, tmp_path / "tall.png", 100, layout_report=tall_metrics,
                      window_size=(win_w, win_h))
    assert tall_metrics["formVerticalScroll"] is True
    assert tall_metrics["formHorizontalScroll"] is False
    assert tall_metrics["contentHeight"] > tall_metrics["viewportHeight"]

    # 2. Wide list with hash-like columns -> table horizontalScroll=True, >=5 visibleRows, no form vertical scroll.
    wide_cols = [(f"HashCol{i}", 32) for i in range(10)]
    wide_model = _wrap_form([_table("WideList", wide_cols, height=6)])
    wide_rows = [[f"sha256:{i:02d}{'a' * 30}" for _ in range(10)] for i in range(12)]
    wide_html = tmp_path / "wide.html"
    wide_html.write_text(form_view.build(wide_model, interface="v85", assets=assets,
                                         data={"tables": {"WideList": {"rows": wide_rows}}},
                                         width=win_w, height=win_h).html, encoding="utf-8", newline="")
    wide_metrics: dict = {}
    form_render.shoot(wide_html, tmp_path / "wide.png", 100, layout_report=wide_metrics,
                      window_size=(win_w, win_h))
    assert wide_metrics["formVerticalScroll"] is False
    assert len(wide_metrics["tables"]) == 1
    assert wide_metrics["tables"][0]["name"] == "WideList"
    assert wide_metrics["tables"][0]["horizontalScroll"] is True
    assert wide_metrics["tables"][0]["visibleRows"] >= 5

    # 3. Master-detail layout -> no scrollbars on form or table, >=5 visible rows.
    master = _table("ItemsList", [("Code", 12), ("Description", 28), ("Status", 14)], height=6)
    details = {"_c": "HippoLayLogicGroup", "name": "DetailsCard", "group": "Vertical", "showAsCard": True,
               "title": "Details", "children": [_field("DetailCode", "Code", 24),
                                                _field("DetailDesc", "Description", 24),
                                                _field("DetailComment", "Comment", 24)]}
    split = {"_c": "HippoLayLogicGroup", "name": "MasterDetail", "group": "AlwaysHorizontal",
             "stretchableMode": "Any", "children": [master, details]}
    md_model = _wrap_form([split])
    md_rows = [[f"00{i}", f"Item {i}", "Active"] for i in range(35)]
    md_html = tmp_path / "md.html"
    md_html.write_text(form_view.build(md_model, interface="v85", assets=assets,
                                       data={"tables": {"ItemsList": {"rows": md_rows}}},
                                       width=win_w, height=win_h).html, encoding="utf-8", newline="")
    md_metrics: dict = {}
    form_render.shoot(md_html, tmp_path / "md.png", 100, layout_report=md_metrics,
                      window_size=(win_w, win_h))
    assert md_metrics["formVerticalScroll"] is False
    assert md_metrics["formHorizontalScroll"] is False
    assert len(md_metrics["tables"]) == 1
    assert md_metrics["tables"][0]["name"] == "ItemsList"
    assert md_metrics["tables"][0]["horizontalScroll"] is False
    assert md_metrics["tables"][0]["visibleRows"] >= 5
