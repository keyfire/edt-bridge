"""Unit tests for Wave 3 edt_test_form improvements (DefaultForm, formParameters, assignedCommand, choose)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from edt_bridge_mcp import form_run, native_form, native_report, native_scenario


def test_validate_form_fqn_allows_omitted_form_for_epf_and_erf():
    assert native_form.validate_form_fqn(None, external_suffix=".epf") is None
    assert native_form.validate_form_fqn("", external_suffix=".erf") is None
    assert native_form.validate_form_fqn(
        "ExternalDataProcessor.Demo.Form", external_suffix=".epf"
    ) == ("ExternalDataProcessor", "demo", None)
    assert native_form.validate_form_fqn(
        "Document.Event.Form.DocumentForm", external_suffix=".epf", assigned_command=True
    ) == ("Document", "event", "documentform")
    with pytest.raises(ValueError):
        native_form.validate_form_fqn(None, external_suffix=None)


def test_normalize_form_parameters_resolves_e1cib_refs_and_validates():
    uid = "11111111222233334444555566667777"
    norm = native_form.normalize_form_parameters({
        "ОбъектыНазначения": [f"e1cib/data/Document.ЗаказПокупателя?ref={uid}"],
        "Режим": "Тест",
        "Количество": 5,
        "Флаг": True,
    })
    assert isinstance(norm, dict)
    ref_entry = norm["ОбъектыНазначения"][0]
    assert "__edtBridgeRef" in ref_entry
    assert ref_entry["__edtBridgeRef"]["kind"] == "Document"
    assert ref_entry["__edtBridgeRef"]["name"] == "ЗаказПокупателя"
    assert norm["Режим"] == "Тест"
    assert norm["Количество"] == 5
    assert norm["Флаг"] is True

    with pytest.raises(ValueError):
        native_form.normalize_form_parameters({"bad key": 1})
    with pytest.raises(ValueError):
        native_form.normalize_form_parameters({"Obj": "e1cib/data/BadLink"})


def test_normalize_assigned_command_and_scenarios():
    uid = "11111111-2222-3333-4444-555566667777"
    assert native_form.normalize_assigned_command_spec(True) == {}
    spec = native_form.normalize_assigned_command_spec({
        "command": "СоздатьСобытие",
        "objects": [f"e1cib/data/Document.ЗаказПокупателя?ref={uid}"],
    })
    assert spec["command"] == "СоздатьСобытие"
    assert len(spec["objects"]) == 1
    assert spec["objects"][0]["kind"] == "Document"

    scenarios = [
        {"name": "First", "steps": [{"action": "read_form"}]},
        {"name": "Empty", "assignedCommand": {"objects": []}, "steps": [{"action": "read_form"}]},
    ]
    resolved = native_form.resolve_assigned_command_scenarios(spec, scenarios)
    assert len(resolved) == 2
    assert len(resolved[0]["objects"]) == 1
    assert resolved[1]["objects"] == []


def test_write_launcher_serializes_form_parameters_and_assigned_command(tmp_path: Path):
    epf = tmp_path / "Demo.epf"
    epf.write_bytes(b"epf")
    out_dir = tmp_path / "launcher"
    out_dir.mkdir()
    native_report.write_launcher(
        out_dir,
        epf,
        "MainForm",
        "2.18",
        kind="ExternalDataProcessor",
        form_parameters={"Flag": True},
        assigned_command={"command": "RunMe", "objects": []},
    )
    req = json.loads((out_dir / "report-request.json").read_text(encoding="utf-8"))
    assert req["formParameters"] == {"Flag": True}
    assert req["assignedCommand"] == {"command": "RunMe", "objects": []}
    form_xml = (out_dir / "EdtBridgeFormLauncher/Forms/Main/Ext/Form.xml").read_text(encoding="utf-8")
    assert 'name="AssignedCommandMode"' in form_xml


def test_scenario_accepts_input_choose_and_assigned_command():
    doc = {
        "version": 1,
        "steps": [
            {"action": "input", "field": "Customer", "text": "Acme", "choose": True},
            {"action": "read_form"},
        ],
    }
    assert native_scenario.validate(doc) == doc

    with pytest.raises(native_scenario.ScenarioError):
        native_scenario.validate({
            "version": 1,
            "steps": [
                {"action": "input", "field": "Customer", "text": "Acme", "choose": "yes"},
                {"action": "read_form"},
            ],
        })

    sc = {
        "version": 1,
        "scenarios": [
            {"name": "Ctx", "assignedCommand": {"command": "Cmd1"}, "steps": [{"action": "read_form"}]},
        ],
    }
    assert native_scenario.validate(sc) == sc


def test_form_run_allows_epf_without_form_and_forwards_form_parameters(tmp_path: Path):
    ib = tmp_path / "ib"
    ib.mkdir()
    (ib / "1Cv8.1CD").write_bytes(b"db")
    epf = tmp_path / "Tool.epf"
    epf.write_bytes(b"epf")
    captured = {}

    def fake_runner(args):
        captured["form"] = args.form
        captured["form_parameters"] = args.form_parameters
        captured["assigned_command"] = args.assigned_command
        return {"ok": True, "status": "scenario_completed", "reads": []}

    env = {
        form_run.ENV_INFOBASE: str(ib),
        form_run.ENV_PLATFORM: str(tmp_path),
    }
    res = form_run.run_tool(
        {
            "path": str(epf),
            "formParameters": {"ОбъектыНазначения": ["e1cib/data/Document.Order?ref=11111111222233334444555566667777"]},
            "steps": [{"action": "read_form"}],
        },
        runner=fake_runner,
        environ=env,
    )
    assert res["ok"] is True
    assert captured["form"] is None
    assert "ОбъектыНазначения" in captured["form_parameters"]

    bad = form_run.run_tool(
        {
            "path": str(epf),
            "printForm": True,
            "assignedCommand": True,
            "steps": [{"action": "read_form"}],
        },
        runner=fake_runner,
        environ=env,
    )
    assert bad["ok"] is False
    assert bad["status"] == "invalid_input"
