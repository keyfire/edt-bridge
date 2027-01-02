"""Tests for audit-wave improvements across edt_test_form, edt_form_render and tool catalog."""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

import pytest

from edt_bridge_mcp import catalog, form_run, form_view, native_form, native_scenario


def _configured_env(tmp_path: Path) -> dict[str, str]:
    ib = tmp_path / "ib"
    ib.mkdir()
    (ib / form_run.DATA_FILE).write_bytes(b"1cd")
    plat = tmp_path / "plat"
    plat.mkdir()
    return {form_run.ENV_INFOBASE: str(ib), form_run.ENV_PLATFORM: str(plat)}


def test_edt_test_form_root_form_optional_when_each_scenario_defines_form(tmp_path):
    env = _configured_env(tmp_path)
    seen = {}

    def fake_runner(args):
        seen["form"] = args.form
        seen["nav"] = args.navigation_link
        seen["scenario_file"] = json.loads(args.scenario.read_text(encoding="utf-8"))
        return {
            "ok": True,
            "status": "scenario_completed",
            "scenarios": [
                {"name": "S1", "ok": True, "status": "scenario_completed", "reads": []},
                {"name": "S2", "ok": True, "status": "scenario_completed", "reads": []},
            ],
            "summary": {"total": 2, "passed": 2, "failed": 0},
        }

    result = form_run.run_tool(
        {
            "webClient": True,
            "scenarios": [
                {
                    "name": "S1",
                    "navigationLink": "e1cib/list/Catalog.Products",
                    "form": "Catalog.Products.Form.ListForm",
                    "steps": [{"action": "read_form"}],
                },
                {
                    "name": "S2",
                    "navigationLink": "e1cib/list/Document.Orders",
                    "form": "Document.Orders.Form.ListForm",
                    "steps": [{"action": "read_form"}],
                },
            ],
        },
        runner=fake_runner,
        environ=env,
    )
    assert result["ok"] is True
    assert seen["form"] == "Catalog.Products.Form.ListForm"
    assert seen["nav"] == "e1cib/list/Catalog.Products"
    assert [s["form"] for s in seen["scenario_file"]["scenarios"]] == [
        "Catalog.Products.Form.ListForm",
        "Document.Orders.Form.ListForm",
    ]


def test_edt_test_form_screenshot_scenario_and_per_scenario_highlights(tmp_path):
    env = _configured_env(tmp_path)
    captured = {}

    def fake_runner(args):
        captured["screenshot_scenario"] = args.screenshot_scenario
        captured["scenarios"] = json.loads(args.scenario.read_text(encoding="utf-8"))["scenarios"]
        args.output_dir.mkdir(parents=True, exist_ok=True)
        shot_b = args.output_dir / "scenario-2.png"
        shot_b.write_bytes(b"PNG-B")
        return {
            "ok": True,
            "status": "scenario_completed",
            "screenshot": str(shot_b),
            "scenarios": [
                {"name": "First", "ok": True, "status": "scenario_completed"},
                {"name": "Second", "ok": True, "status": "scenario_completed", "screenshot": str(shot_b)},
            ],
            "summary": {"total": 2, "passed": 2, "failed": 0},
        }

    # Invalid screenshotScenario name is refused upfront with available names.
    bad = form_run.run_tool(
        {
            "webClient": True,
            "form": "Catalog.Products.Form.ListForm",
            "navigationLink": "e1cib/list/Catalog.Products",
            "screenshotScenario": "Missing",
            "scenarios": [
                {"name": "First", "steps": [{"action": "read_form"}]},
                {"name": "Second", "steps": [{"action": "read_form"}]},
            ],
        },
        runner=fake_runner,
        environ=env,
    )
    assert bad["ok"] is False
    assert bad["status"] == "invalid_input"
    assert "First" in bad["error"] and "Second" in bad["error"]

    # Valid screenshotScenario + per-scenario highlights disables screenshot on First and enables on Second.
    ok = form_run.run_tool(
        {
            "webClient": True,
            "form": "Catalog.Products.Form.ListForm",
            "navigationLink": "e1cib/list/Catalog.Products",
            "screenshotScenario": "Second",
            "scenarios": [
                {"name": "First", "steps": [{"action": "read_form"}]},
                {"name": "Second", "highlights": ["Code"], "steps": [{"action": "read_form"}]},
            ],
        },
        runner=fake_runner,
        environ=env,
    )
    assert ok["ok"] is True
    assert captured["screenshot_scenario"] == "Second"
    assert captured["scenarios"][0]["screenshot"] is False
    assert captured["scenarios"][1]["screenshot"] is True
    assert captured["scenarios"][1]["highlights"] == [{"item": "Code", "color": "#E53935", "label": None, "padding": 4}]
    assert base64.b64decode(ok["screenshotData"]) == b"PNG-B"
    assert "screenshotData" not in ok["scenarios"][0]
    assert base64.b64decode(ok["scenarios"][1]["screenshotData"]) == b"PNG-B"


def test_merge_scenario_web_states_prefers_screenshot_scenario():
    report = {
        "ok": True,
        "status": "scenario_completed",
        "scenarios": [{"name": "First"}, {"name": "Second"}],
    }
    native_form._merge_scenario_web_states(
        report,
        {
            0: {"screenshot": "/tmp/first.png", "webForm": {"title": "First"}},
            1: {"screenshot": "/tmp/second.png", "webForm": {"title": "Second"}},
        },
        screenshot_scenario="First",
    )
    assert report["screenshot"] == "/tmp/first.png"


def test_field_selector_error_lists_available_fields_in_error_message():
    report = {
        "ok": False,
        "status": "scenario_error",
        "step": 2,
        "error": "Селектор поля должен соответствовать ровно одному полю.",
        "observedFields": {
            "fields": [
                {"name": "Организация", "title": "Организация", "visible": True},
                {"name": "Контрагент", "title": "Контрагент", "visible": True},
                {"name": "СкрытоеПоле", "title": "Скрытое", "visible": False},
            ]
        },
    }
    ans = form_run.answer(report, details=False)
    assert "Организация" in ans["error"]
    assert "Контрагент" in ans["error"]
    assert "СкрытоеПоле" not in ans["error"]
    assert ans["visibleFields"] == ["Организация", "Контрагент"]

    # Also inside scenarios[].
    multi = {
        "ok": False,
        "status": "scenario_error",
        "scenarios": [
            {
                "name": "FillForm",
                "ok": False,
                "status": "scenario_error",
                "error": "Селектор поля должен соответствовать ровно одному полю.",
                "observedFields": {
                    "fields": [{"name": "ДатаНачала", "title": "Дата начала", "visible": True}]
                },
            }
        ],
    }
    ans_multi = form_run.answer(multi, details=False)
    assert "ДатаНачала" in ans_multi["error"]
    assert "ДатаНачала" in ans_multi["scenarios"][0]["error"]


def test_unexpected_dialog_surfaces_dialog_text_without_details():
    report = {
        "ok": False,
        "status": "unexpected_dialog",
        "step": 3,
        "interaction": {
            "status": "unexpected_dialog",
            "dialog": {
                "kind": "error",
                "formName": "ErrorWindow",
                "text": "Поле объекта не обнаружено (НесуществующееПоле)",
                "detail": "МодульФормы(42): Ошибка при вызове метода контекста",
                "buttons": ["ОК"],
            },
        },
    }
    ans = form_run.answer(report, details=False)
    assert ans["dialogText"].startswith("Поле объекта не обнаружено")
    assert "МодульФормы(42)" in ans["dialogText"]
    assert "Поле объекта не обнаружено" in ans["error"]
    assert ans["actualDialog"]["formName"] == "ErrorWindow"

    # Also inside scenarios[] when scenario entry has no explicit error field.
    multi = {
        "ok": False,
        "status": "unexpected_dialog",
        "scenarios": [
            {
                "name": "OpenPrint",
                "ok": False,
                "status": "unexpected_dialog",
                "step": 1,
                "dialog": {
                    "kind": "error",
                    "formName": "ErrorWindow",
                    "text": "",
                    "decorations": [{"name": "ErrorInfo", "title": "Деление на ноль"}],
                    "buttons": ["ОК"],
                },
            }
        ],
    }
    ans_multi = form_run.answer(multi, details=False)
    assert ans_multi["dialogText"] == "Деление на ноль"
    assert "Деление на ноль" in ans_multi["error"]
    assert "Деление на ноль" in ans_multi["scenarios"][0]["error"]


def test_notifications_deduplicated_in_details_mode():
    dup = [
        {"title": "Записано", "text": "Документ проведен"},
        {"title": "Записано", "text": "Документ проведен"},
        {"title": "Инфо", "text": "Готово"},
    ]
    report = {
        "ok": True,
        "status": "scenario_completed",
        "notifications": list(dup),
        "interaction": {"status": "scenario_observed", "notifications": list(dup)},
        "phases": [
            {
                "name": "steps",
                "ok": True,
                "notifications": list(dup),
                "interaction": {"status": "scenario_observed", "notifications": list(dup)},
            }
        ],
    }
    ans = form_run.answer(report, details=True)
    assert ans["notifications"] == [
        {"title": "Записано", "text": "Документ проведен"},
        {"title": "Инфо", "text": "Готово"},
    ]
    assert "notifications" not in ans["interaction"]
    assert "notifications" not in ans["phases"][0]
    assert "notifications" not in ans["phases"][0]["interaction"]


def test_form_view_warns_on_unrecognized_top_level_data_keys():
    view = {
        "form": {"name": "Форма", "title": "Тест"},
        "lay": {
            "_c": "HippoLayForm",
            "name": "Форма",
            "children": [
                {
                    "_c": "HippoLayPanel",
                    "name": "$scrl",
                    "children": [
                        {
                            "_c": "HippoLayEdit",
                            "name": "Поле1",
                            "formModelElement": {"name": "Поле1", "dataPath": "Поле1"},
                        }
                    ],
                }
            ],
        },
    }
    rendered = form_view.build(
        view,
        data={"Поле1": "значение", "fields": {"Поле1": "x"}, "pageTitles": {"НетСтраницы": "Заголовок"}},
    )
    assert any("unrecognized top-level data key(s) ignored" in w and "Поле1" in w and "fields" in w for w in rendered.warnings)
    assert any("data.pageTitles" in w and "НетСтраницы" in w for w in rendered.warnings)


def test_native_scenario_validates_per_scenario_highlights():
    ok = native_scenario.validate(
        {
            "version": 1,
            "scenarios": [
                {"name": "A", "highlights": ["Field1"], "steps": [{"action": "read_form"}]},
            ],
        }
    )
    assert ok["scenarios"][0]["highlights"] == ["Field1"]


def test_packaged_catalog_exposes_audit_fix_schemas():
    by_name = {tool["name"]: tool for tool in catalog.bridge_tools()}
    dcs_actions = by_name["edt_modify_dcs"]["inputSchema"]["properties"]["edits"]["items"]["properties"]["action"]["enum"]
    assert "addQuickFilter" in dcs_actions
    assert "setDataParameter" in dcs_actions

    add_item_schema = by_name["edt_add_form_item"]["inputSchema"]
    assert "items" in add_item_schema["properties"]
    assert "kind" not in add_item_schema["required"]
    assert "NOT supported on kind=button" in add_item_schema["properties"]["picture"]["description"]
    assert "NOT kind=table" in add_item_schema["properties"]["tableAutoWidth"]["description"]

    adopt_desc = by_name["edt_adopt_object"]["inputSchema"]["properties"]["extendModule"]["description"]
    assert "*.Form.*" in adopt_desc

    add_form_def = by_name["edt_add_form"]["inputSchema"]["properties"]["defaultForm"]["description"]
    assert "ExternalDataProcessor" in add_form_def

    write_sheet_hash = by_name["edt_write_spreadsheet"]["inputSchema"]["properties"]["expectedHash"]["description"]
    assert "empty template" in write_sheet_hash

    assert "addCalculatedField" in dcs_actions
    dcs_props = by_name["edt_modify_dcs"]["inputSchema"]["properties"]["edits"]["items"]["properties"]
    assert "availableAsField" in dcs_props
    assert "minWidth" in dcs_props
    assert "userSettingAppearance" in dcs_props
    assert "CommandBar" in add_item_schema["properties"]["groupType"]["description"]
    assert "UsualGroup" in add_item_schema["properties"]["groupType"]["description"]


def test_edt_test_form_exposes_screenshot_path_in_answer_and_structured_content(tmp_path):
    from edt_bridge_mcp import server

    environ = _configured_env(tmp_path)

    def runner(args):
        args.output_dir.mkdir(parents=True, exist_ok=True)
        shot = args.output_dir / "screenshot.png"
        shot.write_bytes(b"\x89PNG\r\n\x1a\nFAKE")
        return {
            "ok": True,
            "status": "scenario_completed",
            "screenshot": str(shot),
            "screenshotMasked": False,
        }

    ans = form_run.run_tool(
        {
            "form": "CommonForm.Demo",
            "navigationLink": "e1cib/app/CommonForm.Demo",
            "webClient": True,
            "steps": [{"action": "read_form"}],
        },
        runner=runner,
        environ=environ,
    )
    assert ans["ok"] is True
    assert "screenshot" not in ans
    assert "screenshotPath" in ans
    saved = Path(ans["screenshotPath"])
    assert saved.is_file() and saved.read_bytes() == b"\x89PNG\r\n\x1a\nFAKE"

    # Server _json_result strips screenshotData from structuredContent but preserves screenshotPath.
    sent = []

    class _DummyServer(server.StdioServer):
        def __init__(self):
            pass

        def _result(self, req_id, result):
            sent.append(result)

    _DummyServer()._json_result(1, ans)
    structured = sent[0]["structuredContent"]
    assert "screenshotData" not in structured
    assert structured["screenshotPath"] == ans["screenshotPath"]
    saved.unlink(missing_ok=True)


def test_dismiss_extension_prompt_after_click_and_before_read_form():
    import time

    from edt_bridge_mcp import native_web

    class _FakeBtn:
        def __init__(self, state, name):
            self._state = state
            self._name = name
            self.first = self

        def count(self):
            return 1 if self._state["prompt_open"] and self._name == "Продолжить без установки" else 0

        def is_visible(self):
            return self.count() > 0

        def click(self, timeout=None):
            self._state["prompt_open"] = False
            self._state["clicked"].append(self._name)

    class _FakeLoc:
        def __init__(self, state, selector):
            self._state = state
            self._selector = selector
            self.first = self

        def click(self, timeout=None):
            # Clicking the form button triggers a late extension-install prompt.
            self._state["prompt_open"] = True

    class _FakePage:
        def __init__(self):
            self.state = {"prompt_open": False, "clicked": []}

        def evaluate(self, script, arg=None):
            if isinstance(arg, dict) and arg.get("op") == "messages":
                return {"ok": True, "title": "Форма", "messages": []}
            if isinstance(arg, dict) and arg.get("op") == "locate_button":
                return {"ok": True, "id": "form1_BtnRun"}
            if isinstance(arg, dict) and arg.get("op") == "read_form":
                assert not self.state["prompt_open"], "extension prompt must be dismissed before read_form"
                return {"ok": True, "actual": {"Поле1": "ОК"}}
            if "headerTopLine_title" in str(script):
                return ["ВопросОбУстановкеРасширения1СПредприятия"] if self.state["prompt_open"] else []
            return True

        def get_by_title(self, caption, exact=True):
            return _FakeBtn(self.state, caption)

        def locator(self, selector):
            return _FakeLoc(self.state, selector)

        def wait_for_timeout(self, ms):
            pass

    page = _FakePage()
    res = native_web.execute_web_steps(
        page,
        [{"action": "click", "button": "Выполнить"}, {"action": "read_form"}],
        "Форма",
        time.monotonic() + 30,
    )
    assert res["status"] == "scenario_observed"
    assert res["answeredWindows"] == ["ВопросОбУстановкеРасширения1СПредприятия"]
    assert page.state["clicked"] == ["Продолжить без установки"]


def test_v85_notification_observer_ignores_cloud_submenus_and_captures_toasts():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

    from edt_bridge_mcp import native_web

    html = """<!doctype html><html><body>
    <div id="form1_mainGroup"></div>
    <div id="notificationArea"></div>
    <div id="allActions_submenu" class="cloud">
        <a class="press submenuItem">Изменить форму...</a>
        <a class="press submenuItem">Справка</a>
    </div>
    <div class="cloud">
        <div role="menuitem">Печать</div>
        <div role="menuitem">Выгрузить</div>
    </div>
    <script>
    window.fireToast = () => {
        const area = document.getElementById("notificationArea");
        const card = document.createElement("div");
        card.className = "notificationCard";
        card.innerHTML = '<div class="notificationHeader">Готово</div><div class="notificationMessage">Документ записан</div>';
        area.appendChild(card);
    };
    </script>
    </body></html>"""

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.set_content(html)
            native_web.install_notification_observer(page)
            assert native_web.read_notifications(page, clear=False) == []
            page.evaluate("window.fireToast()")
            notifs = native_web.read_notifications(page, clear=True)
            assert notifs == [{"title": "Готово", "text": "Документ записан"}]
        finally:
            browser.close()


def test_web_highlights_resolves_usual_group_container_and_hints_when_missing():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

    from edt_bridge_mcp import native_web

    html = """<!doctype html><html><body style="margin:0">
    <div id="mainWorkArea" style="width:800px;height:600px;">
      <div id="form1_mainGroup" style="width:800px;height:600px;position:relative;">
        <div id="form1_ГруппаСтатус_div" style="display:contents;">
          <div id="form1_Поле1" style="position:absolute;left:20px;top:30px;width:150px;height:24px;">A</div>
          <div id="form1_Поле2" style="position:absolute;left:200px;top:30px;width:120px;height:24px;">B</div>
        </div>
      </div>
    </div>
    </body></html>"""

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 800, "height": 600})
            page.set_content(html)
            measured = page.evaluate(
                native_web._MEASURE_HIGHLIGHTS_WEB,
                {"specs": [{"item": "ГруппаСтатус"}, {"item": "НесуществующаяГруппа"}], "title": ""},
            )
            assert len(measured["matched"]) == 1
            b = measured["matched"][0]["bounds"]
            assert b["x"] <= 20 and b["width"] >= 300
            assert measured["missing"] == ["НесуществующаяГруппа"]
        finally:
            browser.close()


def test_form_view_warns_on_long_auto_max_width_field():
    view = {
        "form": {"name": "Форма", "title": "Форма"},
        "lay": {
            "_c": "HippoLayForm",
            "name": "Форма",
            "children": [
                {
                    "_c": "HippoLayPanel",
                    "name": "$scrl",
                    "children": [
                        {
                            "_c": "HippoLayEdit",
                            "name": "СтрокаСтатуса",
                            "width": 20,
                            "autoMaxWidth": True,
                            "formModelElement": {"name": "СтрокаСтатуса", "dataPath": "СтрокаСтатуса"},
                        }
                    ],
                }
            ],
        },
    }
    rendered = form_view.build(
        view,
        data={"values": {"СтрокаСтатуса": "Очень длинная строка состояния обмена данными с сервером"}},
    )
    assert any("clipped/overflow risk" in w and "СтрокаСтатуса" in w and "autoMaxWidth=false" in w
               for w in rendered.warnings)


def test_server_normalizes_property_reference_and_support_status_aliases():
    from edt_bridge_mcp import server

    norm, err = server.normalize_bridge_arguments(
        "edt_property_reference",
        {"project": "MyConf", "objectFqn": "Catalog.Items", "itemName": "Code"},
    )
    assert err is None
    assert norm == {"projectName": "MyConf", "fqn": "Catalog.Items", "item": "Code"}

    norm2, err2 = server.normalize_bridge_arguments(
        "edt_support_status",
        {"project": "MyConf", "fqn": "Catalog.Items"},
    )
    assert err2 is None
    assert norm2 == {"projectName": "MyConf", "objectFqn": "Catalog.Items"}


def test_assert_messages_contains_and_exact_failure_hint():
    import pytest
    from edt_bridge_mcp import native_scenario
    from edt_bridge_mcp.test_runner import diagnostics

    steps_contains = [
        {"action": "click", "button": "Post"},
        {"action": "assert_messages", "contains": "1 250,00", "count": 1},
    ]
    native_scenario.validate({"version": 1, "steps": steps_contains})
    obs = [
        {"action": "click", "completed": True},
        {"action": "assert_messages", "before": [], "actual": ["Total amount: 1\u00a0250,00 RUB posted"]},
    ]
    ok_res = native_scenario.evaluate(steps_contains, obs)
    assert ok_res["ok"] is True
    assert ok_res["assertions"][0]["match"] == "contains"
    assert ok_res["assertions"][0]["contains"] == "1 250,00"

    steps_match = [
        {"action": "click", "button": "Post"},
        {"action": "assert_messages", "text": "Total amount:", "match": "contains", "count": 1},
    ]
    native_scenario.validate({"version": 1, "steps": steps_match})
    assert native_scenario.evaluate(steps_match, obs)["ok"] is True

    # Failed exact match returns actualMessages and a hint to use contains / match="contains".
    steps_exact = [
        {"action": "click", "button": "Post"},
        {"action": "assert_messages", "text": "Total amount:", "count": 1},
    ]
    fail_res = native_scenario.evaluate(steps_exact, obs)
    assert fail_res["ok"] is False
    a0 = fail_res["assertions"][0]
    assert a0["actualMessages"] == ["Total amount: 1\u00a0250,00 RUB posted"]
    assert "contains" in a0["hint"] and "StrTemplate" in a0["hint"]

    ans = diagnostics.answer(fail_res, steps=steps_exact)
    assert ans["actualMessages"] == ["Total amount: 1\u00a0250,00 RUB posted"]
    assert "contains" in ans["hint"]
    assert "actualMessages" in ans["error"]

    with pytest.raises(native_scenario.ScenarioError):
        native_scenario.validate({
            "version": 1,
            "steps": [
                {"action": "click", "button": "Post"},
                {"action": "assert_messages", "text": "A", "contains": "B", "count": 1},
            ],
        })
    with pytest.raises(native_scenario.ScenarioError):
        native_scenario.validate({
            "version": 1,
            "steps": [
                {"action": "click", "button": "Post"},
                {"action": "assert_messages", "contains": "B", "match": "exact", "count": 1},
            ],
        })


def test_select_page_validation_web_execution_and_click_on_page_hint(monkeypatch):
    import time
    import pytest
    from edt_bridge_mcp import native_scenario, native_web
    from edt_bridge_mcp.test_runner import diagnostics, web_dom_runner

    native_scenario.validate({
        "version": 1,
        "steps": [
            {"action": "select_page", "name": "PageDetails"},
            {"action": "select_page", "title": "Totals"},
            {"action": "read_form"},
        ],
    })
    with pytest.raises(native_scenario.ScenarioError):
        native_scenario.validate({"version": 1, "steps": [{"action": "select_page", "name": "PageDetails"}]})
    with pytest.raises(native_scenario.ScenarioError):
        native_scenario.validate({
            "version": 1,
            "steps": [{"action": "select_page", "name": "A", "title": "B"}, {"action": "read_form"}],
        })

    clicked_ids = []

    class FakeLocator:
        def __init__(self, sel):
            self.sel = sel

        def click(self, timeout=None):
            clicked_ids.append(self.sel)

    class FakePage:
        def locator(self, sel):
            return FakeLocator(sel)

        def evaluate(self, script, payload=None):
            if payload is None:
                return True
            op = payload.get("op")
            if op == "messages":
                return {"ok": True, "title": "Order", "messages": []}
            if op == "locate_page":
                return {"ok": True, "id": "thpage_form1_PageDetails", "name": "PageDetails", "pageTitle": "Details", "title": "Order"}
            if op == "read_form":
                return {"ok": True, "title": "Order", "actual": {"fields": [], "tables": [], "spreadsheets": [], "truncated": False}}
            if op == "locate_button":
                return {
                    "ok": False,
                    "status": "button_not_found",
                    "observedButtons": [{"name": "Save", "title": "Save"}],
                    "matchedPage": {"name": "PageDetails", "title": "Details"},
                }
            return {"ok": True}

    monkeypatch.setattr(native_web, "read_notifications", lambda *a, **kw: [])
    monkeypatch.setattr(native_web, "wait_for_browser", lambda *a, **kw: None)

    steps = [{"action": "select_page", "name": "PageDetails"}, {"action": "read_form"}]
    res = web_dom_runner.execute_web_steps(FakePage(), steps, "Order", time.monotonic() + 10)
    assert res["status"] == "scenario_observed"
    assert len(clicked_ids) == 1 and "thpage_form1_PageDetails" in clicked_ids[0]
    verdict = native_scenario.evaluate(steps, res["observations"])
    assert verdict["ok"] is True

    click_steps = [{"action": "click", "button": "Details"}, {"action": "read_form"}]
    bad = web_dom_runner.execute_web_steps(FakePage(), click_steps, "Order", time.monotonic() + 10)
    assert bad["status"] == "button_not_found"
    assert bad["matchedPage"] == {"name": "PageDetails", "title": "Details"}
    assert "select_page" in bad["hint"]
    assert "select_page" in bad["error"]
    ans = diagnostics.answer(bad, steps=click_steps)
    assert "select_page" in ans["hint"]


def test_read_table_compacts_large_tables_consistently_for_web_and_thin(monkeypatch):
    import time
    from edt_bridge_mcp import native_scenario, native_web
    from edt_bridge_mcp.test_runner import web_dom_runner

    rows_100 = [[f"Item {i}", str(i)] for i in range(1, 101)]
    rows_30 = [[f"Item {i}", str(i)] for i in range(1, 31)]

    # Thin-client / evaluate path: >30 rows compacted to first 20 + last 5 tailRows + totalRows + truncated=True.
    verdict = native_scenario.evaluate(
        [{"action": "read_table", "field": "Goods"}],
        [{"action": "read_table", "actual": rows_100, "truncated": False}],
    )
    assert verdict["ok"] is True
    r = verdict["reads"][0]
    assert len(r["actual"]) == 20
    assert r["actual"][0] == ["Item 1", "1"]
    assert r["actual"][-1] == ["Item 20", "20"]
    assert r["tailRows"] == rows_100[-5:]
    assert r["totalRows"] == 100
    assert r["truncated"] is True

    # Exactly 30 rows stays untruncated.
    verdict_30 = native_scenario.evaluate(
        [{"action": "read_table", "field": "Goods"}],
        [{"action": "read_table", "actual": rows_30, "truncated": False}],
    )
    r30 = verdict_30["reads"][0]
    assert len(r30["actual"]) == 30
    assert r30["truncated"] is False
    assert "tailRows" not in r30

    # Custom maxRows overrides threshold.
    verdict_custom = native_scenario.evaluate(
        [{"action": "read_table", "field": "Goods", "maxRows": 10}],
        [{"action": "read_table", "actual": rows_30, "truncated": False}],
    )
    rc = verdict_custom["reads"][0]
    assert len(rc["actual"]) == 10
    assert rc["tailRows"] == rows_30[-5:]
    assert rc["totalRows"] == 30
    assert rc["truncated"] is True

    # Web DOM runner path applies the exact same compaction.
    class FakePage:
        def evaluate(self, script, payload=None):
            if payload is None:
                return True
            if payload.get("op") == "read_table":
                return {
                    "ok": True,
                    "title": "List",
                    "columns": [{"name": "Column1", "title": "Item"}, {"name": "Column2", "title": "Qty"}],
                    "rows": rows_100,
                    "totalRows": 100,
                    "totalColumns": 2,
                    "tailRows": [],
                    "truncated": False,
                }
            return {"ok": True, "title": "List", "messages": []}

    monkeypatch.setattr(native_web, "read_notifications", lambda *a, **kw: [])
    web_res = web_dom_runner.execute_web_steps(
        FakePage(), [{"action": "read_table", "field": "Goods"}], "List", time.monotonic() + 10
    )
    obs_read = web_res["observations"][0]
    assert len(obs_read["actual"]) == 20
    assert obs_read["tailRows"] == rows_100[-5:]
    assert obs_read["totalRows"] == 100
    assert obs_read["truncated"] is True


def test_r4_catalog_exposes_auto_max_width_and_register_type_docs():
    tools = {t["name"]: t for t in catalog.bridge_tools()}
    amw = tools["edt_add_form_item"]["inputSchema"]["properties"]["autoMaxWidth"]["description"]
    assert "InputField" in amw and "LabelField" in amw
    assert "FormGroup" in amw and "CheckBox" in amw

    md_desc = tools["edt_metadata_details"]["description"]
    assert "AccumulationRegister" in md_desc and "registerType" in md_desc


def test_edt_test_form_returns_artifact_sha256_for_external_object_and_extension(tmp_path):
    import hashlib

    env = _configured_env(tmp_path)
    epf = tmp_path / "SampleTool.epf"
    epf.write_bytes(b"epf-build-v1")
    expected_v1 = hashlib.sha256(b"epf-build-v1").hexdigest()

    def fake_runner(args):
        return {"ok": True, "status": "scenario_completed", "reads": []}

    # External .epf run exposes artifactSha256 even in compact (details=False) answer.
    res_v1 = form_run.run_tool(
        {
            "path": str(epf),
            "form": "ExternalDataProcessor.SampleTool.Form.Main",
            "steps": [{"action": "read_form"}],
        },
        runner=fake_runner,
        environ=env,
    )
    assert res_v1["ok"] is True
    assert res_v1["artifactSha256"] == expected_v1

    # Rebuilding the same file path with new bytes produces a different artifactSha256.
    epf.write_bytes(b"epf-build-v2")
    expected_v2 = hashlib.sha256(b"epf-build-v2").hexdigest()
    res_v2 = form_run.run_tool(
        {
            "path": str(epf),
            "form": "ExternalDataProcessor.SampleTool.Form.Main",
            "steps": [{"action": "read_form"}],
        },
        runner=fake_runner,
        environ=env,
    )
    assert res_v2["artifactSha256"] == expected_v2
    assert res_v2["artifactSha256"] != res_v1["artifactSha256"]

    # Extension-only (.cfe) web run exposes artifactSha256 matching the .cfe file and extensionArtifacts.
    cfe = tmp_path / "SampleExt.cfe"
    cfe.write_bytes(b"cfe-build-v1")
    expected_cfe = hashlib.sha256(b"cfe-build-v1").hexdigest()
    res_ext = form_run.run_tool(
        {
            "webClient": True,
            "extensions": [{"name": "SampleExt", "path": str(cfe)}],
            "navigationLink": "e1cib/list/Catalog.Items",
            "form": "Catalog.Items.Form.ListForm",
            "steps": [{"action": "read_form"}],
        },
        runner=fake_runner,
        environ=env,
    )
    assert res_ext["ok"] is True
    assert res_ext["artifactSha256"] == expected_cfe
    assert res_ext["extensionArtifacts"] == [{"name": "SampleExt", "sha256": expected_cfe}]


def test_r5_catalog_exposes_dcs_parameter_fields_adopt_warning_and_modify_properties_wrapper():
    tools = {t["name"]: t for t in catalog.bridge_tools()}

    dcs_edit_props = tools["edt_modify_dcs"]["inputSchema"]["properties"]["edits"]["items"]["properties"]
    assert "useRestriction" in dcs_edit_props
    assert "availableAsField" in dcs_edit_props
    assert "defaultValue" in dcs_edit_props

    adopt_desc = tools["edt_adopt_object"]["description"]
    adopt_fqn_desc = tools["edt_adopt_object"]["inputSchema"]["properties"]["fqn"]["description"]
    assert "Standard attributes" in adopt_desc
    assert "standard attributes" in adopt_fqn_desc

    mod_item_props = tools["edt_modify_form_item"]["inputSchema"]["properties"]
    assert "properties" in mod_item_props
    assert mod_item_props["properties"]["type"] == "object"

    add_item_props = tools["edt_add_form_item"]["inputSchema"]["properties"]
    assert "titleLocation" in add_item_props and "readOnly" in add_item_props
    batch_props = add_item_props["items"]["items"]["properties"]
    assert "titleLocation" in batch_props and "readOnly" in batch_props


