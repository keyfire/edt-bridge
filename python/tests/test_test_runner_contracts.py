"""Wave 3 contract tests for the ``test_runner`` package, step matrix parity, and legacy removal."""

from __future__ import annotations

import argparse
import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from edt_bridge_mcp import (
    form_run,
    native_form,
    native_report,
    native_reports,
    native_scenario,
    native_web,
)
from edt_bridge_mcp.test_runner import (
    DiagnosticReducer,
    ExternalWebDomDriver,
    InfobaseProvisioner,
    RunConfig,
    RunReport,
    ThinTestManagerDriver,
    WebTestManagerDriver,
    ci_reports,
    config as tr_config,
    desugar_button_scenario,
    drivers as tr_drivers,
    launcher_epf,
    select_driver,
    web_dom_runner,
)

SRC_ROOT = Path(__file__).resolve().parent.parent / "src" / "edt_bridge_mcp"
BSL_TEXT = (SRC_ROOT / "native_form_manager.bsl").read_text(encoding="utf-8-sig")
WEB_DOM_TEXT = (SRC_ROOT / "test_runner" / "web_dom_runner.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Step matrix parity contract: Schema <-> Validator <-> BSL <-> Web DOM
# ---------------------------------------------------------------------------


def test_step_matrix_parity_across_schema_bsl_and_web_dom():
    expected_actions = set(native_scenario.ACTIONS)
    assert expected_actions == {
        "input",
        "click",
        "select_page",
        "assert_field",
        "assert_cell",
        "assert_table",
        "assert_table_size",
        "assert_messages",
        "read_form",
        "read_table",
    }

    # 1. Flat JSON schema enum and per-action schemas cover every action.
    flat = native_scenario.flat_step_schema()
    assert set(flat["properties"]["action"]["enum"]) == expected_actions
    schema_actions = {s["properties"]["action"]["const"] for s in native_scenario.step_schemas()}
    assert schema_actions == expected_actions

    # 2. BSL TestManager driver handles every action in RunScenario.
    bsl_actions = set(re.findall(r'Step\.action\s*=\s*"([a-z_]+)"', BSL_TEXT))
    assert expected_actions <= bsl_actions, f"Missing in BSL: {sorted(expected_actions - bsl_actions)}"

    # 3. Web DOM execute_web_steps handles every action.
    exec_src = WEB_DOM_TEXT[WEB_DOM_TEXT.index("def execute_web_steps"):]
    web_actions = set(re.findall(r'action\s*==\s*"([a-z_]+)"', exec_src))
    for grp in re.findall(r"action\s+in\s+\(([^)]+)\)", exec_src):
        web_actions.update(re.findall(r'"([a-z_]+)"', grp))
    assert expected_actions <= web_actions, f"Missing in Web DOM: {sorted(expected_actions - web_actions)}"

    # 4. Step options parity between BSL and Web DOM.
    for opt in ("choose", "button_name", "expect_error_dialog", "expect_warning", "expect_question"):
        assert opt in flat["properties"], f"{opt} missing from flat_step_schema"
        assert opt in BSL_TEXT, f"{opt} missing from native_form_manager.bsl"
        assert opt in exec_src, f"{opt} missing from web_dom_runner.execute_web_steps"

    # 5. read_table truncation metadata parity (totalRows + tailRows).
    for field in ("totalRows", "tailRows"):
        assert field in BSL_TEXT, f"{field} missing from native_form_manager.bsl"
        assert field in exec_src, f"{field} missing from web_dom_runner.execute_web_steps"


def test_web_dom_execute_web_steps_supports_expect_question_and_evaluates(monkeypatch):
    class FakeLocator:
        def click(self, timeout=None):
            return None

    class FakePage:
        def evaluate(self, script, payload=None):
            if payload is None:
                return True
            op = payload.get("op")
            if op == "messages":
                return {"ok": True, "title": "Order", "messages": []}
            if op == "locate_button":
                return {"ok": True, "id": "btn_del", "title": "Order"}
            return {"ok": True, "title": "Order"}

        def locator(self, selector):
            return FakeLocator()

    monkeypatch.setattr(native_web, "wait_for_browser", lambda *a, **kw: None)
    monkeypatch.setattr(native_web, "read_notifications", lambda *a, **kw: [])
    monkeypatch.setattr(
        native_web,
        "answer_question_dialog",
        lambda page, exp, deadline: {
            "ok": True,
            "status": "question_answered",
            "questionDialog": "Delete selected row?",
            "questionButtons": ["Yes", "No"],
            "questionAnswer": "Yes",
            "questionAction": "button",
            "dialogClosed": True,
        },
    )

    steps = [{"action": "click", "button": "Delete", "expect_question": {"contains": "Delete", "answer": "Yes"}}]
    res = web_dom_runner.execute_web_steps(FakePage(), steps, "Order", time.monotonic() + 10)
    assert res["status"] == "scenario_observed"
    verdict = native_scenario.evaluate(steps, res["observations"])
    assert verdict["ok"] is True
    assert verdict["assertions"][0]["action"] == "expect_question"
    assert verdict["assertions"][0]["answer"] == "Yes"


def test_web_dom_execute_web_steps_reports_question_mismatch(monkeypatch):
    class FakeLocator:
        def click(self, timeout=None):
            return None

    class FakePage:
        def evaluate(self, script, payload=None):
            if payload is None:
                return True
            op = payload.get("op")
            if op == "messages":
                return {"ok": True, "title": "Order", "messages": []}
            if op == "locate_button":
                return {"ok": True, "id": "btn_del", "title": "Order"}
            return {"ok": True, "title": "Order"}

        def locator(self, selector):
            return FakeLocator()

    monkeypatch.setattr(native_web, "wait_for_browser", lambda *a, **kw: None)
    monkeypatch.setattr(native_web, "read_notifications", lambda *a, **kw: [])
    monkeypatch.setattr(
        native_web,
        "answer_question_dialog",
        lambda page, exp, deadline: {
            "ok": False,
            "status": "assertion_failed",
            "stage": "expected_question",
            "error": "Question dialog text did not match.",
            "questionDialog": "Close without saving?",
            "expectedQuestion": dict(exp),
            "questionButtons": ["Yes", "No"],
            "dialog": {"kind": "question", "text": "Close without saving?", "buttons": ["Yes", "No"]},
        },
    )

    steps = [{"action": "click", "button": "Delete", "expect_question": {"text": "Delete?", "answer": "Yes"}}]
    res = web_dom_runner.execute_web_steps(FakePage(), steps, "Order", time.monotonic() + 10)
    assert res["status"] == "assertion_failed"
    assert res["stage"] == "expected_question"
    assert res["step"] == 1
    assert res["questionDialog"] == "Close without saving?"
    assert res["questionButtons"] == ["Yes", "No"]


def test_web_dom_read_table_propagates_total_rows_and_tail_rows(monkeypatch):
    class FakePage:
        def evaluate(self, script, payload=None):
            if payload is None:
                return True
            op = payload.get("op")
            if op == "messages":
                return {"ok": True, "title": "Report", "messages": []}
            if op == "read_table":
                return {
                    "ok": True,
                    "title": "Report",
                    "columns": [{"name": "Column1", "title": "Item"}],
                    "rows": [["Row 1"], ["Row 2"]],
                    "totalRows": 250,
                    "totalColumns": 1,
                    "tailRows": [["Row 249"], ["Row 250"]],
                    "truncated": True,
                }
            return {"ok": True}

    monkeypatch.setattr(native_web, "read_notifications", lambda *a, **kw: [])
    steps = [{"action": "read_table", "field": "Goods"}]
    res = web_dom_runner.execute_web_steps(FakePage(), steps, "Report", time.monotonic() + 10)
    assert res["status"] == "scenario_observed"
    verdict = native_scenario.evaluate(steps, res["observations"])
    assert verdict["ok"] is True
    read = verdict["reads"][0]
    assert read["truncated"] is True
    assert read["totalRows"] == 250
    assert read["tailRows"] == [["Row 249"], ["Row 250"]]


# ---------------------------------------------------------------------------
# 2. Legacy CheckButton / phase=="legacy" removal & --button desugaring
# ---------------------------------------------------------------------------


def test_legacy_check_button_and_legacy_phase_removed():
    for forbidden in (
        "Procedure CheckButton",
        "CheckButton(",
        "Function CountMatches",
        "CountMatches(",
        '"command_completed"',
        '"command_observed"',
        '"message_not_found"',
        "clickAttempted",
        "clickReturned",
        "Request.button",
        "Request.expectedMessage",
    ):
        assert forbidden not in BSL_TEXT, f"Legacy symbol {forbidden!r} still in native_form_manager.bsl"

    drivers_src = (SRC_ROOT / "test_runner" / "drivers.py").read_text(encoding="utf-8")
    ci_src = (SRC_ROOT / "test_runner" / "ci_reports.py").read_text(encoding="utf-8")
    assert '"legacy"' not in drivers_src
    assert '"legacy"' not in ci_src
    assert "expected_error_dialog_missing" in ci_reports.FAILURES


def test_cli_keeps_deprecated_button_flag_for_docker_verify_image():
    parser = argparse.ArgumentParser(prog="edt-bridge-mcp test-form")
    native_form.add_arguments(parser)
    help_text = parser.format_help()
    for required_flag in ("--epf", "--erf", "--button", "--scenario", "--interface", "--crop-to-form"):
        assert required_flag in help_text


def test_desugar_button_scenario_produces_valid_scenarios():
    without_msg = desugar_button_scenario("Run")
    native_scenario.validate(without_msg)
    assert without_msg == {
        "version": 1,
        "steps": [
            {"action": "click", "button": "Run"},
            {"action": "read_form"},
        ],
    }

    with_msg = desugar_button_scenario("Run", "Done")
    native_scenario.validate(with_msg)
    assert with_msg == {
        "version": 1,
        "steps": [
            {"action": "click", "button": "Run"},
            {"action": "assert_messages", "text": "Done", "count": 1},
        ],
    }

    with pytest.raises(ValueError):
        desugar_button_scenario("Run", "")
    with pytest.raises(ValueError):
        desugar_button_scenario("   ")
    with pytest.raises(ValueError):
        desugar_button_scenario(123)  # type: ignore[arg-type]


def test_run_config_from_namespace_desugars_cli_button(monkeypatch, tmp_path):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    ib = tmp_path / "ib"
    ib.mkdir()
    (ib / "1Cv8.1CD").write_bytes(b"ib")
    epf = tmp_path / "Demo.epf"
    epf.write_bytes(b"epf")
    parser = argparse.ArgumentParser(prog="edt-bridge-mcp test-form")
    native_form.add_arguments(parser)
    args = parser.parse_args([
        "--platform-bin", str(tmp_path),
        "--test-infobase", str(ib),
        "--scope", "fixture",
        "--epf", str(epf),
        "--form", "ExternalDataProcessor.Demo.Form.Main",
        "--button", "Run",
        "--expect-message", "Saved",
        "--output-dir", str(tmp_path / "out"),
    ])
    cfg = RunConfig.from_namespace(args)
    assert cfg.driver_kind == "thin"
    assert cfg.deprecated_button == "Run"
    assert cfg.scenario == {
        "version": 1,
        "steps": [
            {"action": "click", "button": "Run"},
            {"action": "assert_messages", "text": "Saved", "count": 1},
        ],
    }


def test_web_dom_assert_table_rejects_truncated_table_and_button_unavailable(monkeypatch):
    class FakePage:
        def __init__(self, op_reply):
            self._op_reply = op_reply

        def evaluate(self, script, payload=None):
            if payload is None:
                return True
            op = payload.get("op")
            if op == "messages":
                return {"ok": True, "title": "Report", "messages": []}
            return self._op_reply(op)

    monkeypatch.setattr(native_web, "read_notifications", lambda *a, **kw: [])

    # 1. Truncated assert_table must fail with scenario_error (matching BSL Truncate=False).
    p_trunc = FakePage(lambda op: {
        "ok": True, "title": "Report", "rows": [["A"]], "totalRows": 250, "totalColumns": 1, "truncated": True
    })
    res_trunc = web_dom_runner.execute_web_steps(
        p_trunc, [{"action": "assert_table", "field": "Goods", "equals": [["A"]]}], "Report", time.monotonic() + 10
    )
    assert res_trunc["status"] == "scenario_error"
    assert "observation limit" in res_trunc["error"]

    # 2. Disabled button returns button_unavailable cleanly.
    p_dis = FakePage(lambda op: {"ok": False, "status": "button_unavailable"})
    res_dis = web_dom_runner.execute_web_steps(
        p_dis, [{"action": "click", "button": "Post"}], "Report", time.monotonic() + 10
    )
    assert res_dis["status"] == "button_unavailable"
    assert "unavailable" in res_dis["error"]


# ---------------------------------------------------------------------------
# 3. Package structure, typed RunConfig / RunReport, Drivers, Shims
# ---------------------------------------------------------------------------


def test_reexport_shims_and_driver_selection():
    assert native_report.write_launcher is launcher_epf.write_launcher
    assert native_report.launcher_form is launcher_epf.launcher_form
    assert native_reports.write_form_reports is ci_reports.write_form_reports
    sample = {"ok": True, "status": "scenario_completed", "assertions": []}
    assert form_run.answer(sample) == DiagnosticReducer.reduce(sample)

    assert isinstance(select_driver(SimpleNamespace(web_url="https://x.test/base")), ExternalWebDomDriver)
    assert isinstance(select_driver(SimpleNamespace(web_url=None, web_client=True)), WebTestManagerDriver)
    assert isinstance(select_driver(SimpleNamespace(web_url=None, _web_filter=object())), WebTestManagerDriver)
    assert isinstance(select_driver(SimpleNamespace(web_url=None, web_client=False, _web_filter=None)), ThinTestManagerDriver)
    assert callable(InfobaseProvisioner.read_event_log)


def test_run_config_and_run_report_roundtrip(tmp_path):
    cfg = RunConfig(
        scope="fixture",
        form="ExternalDataProcessor.Demo.Form.Main",
        form_title="Demo",
        output_dir=tmp_path / "out",
        timeout=120,
        base=tmp_path / "ib",
        external=tmp_path / "demo.epf",
        epf=tmp_path / "demo.epf",
        scenario=desugar_button_scenario("Run", "OK"),
        deprecated_button="Run",
    )
    assert cfg.driver_kind == "thin"

    rr = RunReport(scope=cfg.scope)
    rr.apply_config(cfg)
    rr.finalize_timings(1.5, {"preparation": 1.5})
    data = rr.to_dict()
    assert data["form"] == "ExternalDataProcessor.Demo.Form.Main"
    assert data["scenario"]["steps"][0] == {"action": "click", "button": "Run"}
    assert data["timings"]["totalSeconds"] == 1.5
    assert tr_config.CheckError is native_form._CheckError
    assert tr_drivers.run is native_form.run
