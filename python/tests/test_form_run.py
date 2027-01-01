"""edt_test_form: validation, the infobase copy and the hand-off to the native check."""
from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from edt_bridge_mcp import _file_copy, form_run, native_scenario, server


@pytest.fixture
def setup(tmp_path):
    infobase = tmp_path / "test-ib"
    infobase.mkdir()
    (infobase / "1Cv8.1CD").write_bytes(b"original")
    artifact = tmp_path / "Check.epf"
    artifact.write_bytes(b"epf")
    environ = {form_run.ENV_INFOBASE: str(infobase), form_run.ENV_PLATFORM: str(tmp_path / "bin")}
    return infobase, artifact, environ


def call(arguments, environ, seen=None):
    def runner(args):
        if seen is not None:
            seen.append(args)
            # The run works on a copy: changing it must not reach the configured infobase.
            (args.test_infobase / "1Cv8.1CD").write_bytes(b"changed by the run")
            if args.scenario:
                seen.append(json.loads(Path(args.scenario).read_text(encoding="utf-8")))
        return {"ok": True, "status": "scenario_completed", "testInfobase": str(args.test_infobase)}
    return form_run.run_tool(arguments, runner=runner, environ=environ)


def test_unconfigured_host_is_refused(setup):
    _, artifact, _ = setup
    report = call({"path": str(artifact), "form": "F", "formTitle": "T", "button": "B"}, {})
    assert report["status"] == "not_configured"


def test_button_run_uses_a_copy_and_leaves_the_infobase_alone(setup):
    infobase, artifact, environ = setup
    seen = []
    report = call({"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
                   "formTitle": "Check", "button": "Run"}, environ, seen)
    assert report["ok"] is True
    assert "testInfobase" not in report
    args = seen[0]
    assert args.epf == artifact and args.erf is None and args.button == "Run"
    assert args.test_infobase != infobase
    assert (infobase / "1Cv8.1CD").read_bytes() == b"original"


def test_steps_become_a_scenario_file(setup):
    _, artifact, environ = setup
    steps = [{"action": "click", "button": "Run"},
             {"action": "assert_messages", "text": "Done", "count": 1}]
    seen = []
    call({"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
          "formTitle": "Check", "steps": steps}, environ, seen)
    assert seen[1] == {"version": 1, "steps": steps}
    # The native run loads the file through this check: what the tool writes has to pass it.
    native_scenario.validate(seen[1])


@pytest.mark.parametrize("arguments, status", [
    ({"path": "missing.epf", "form": "F", "formTitle": "T", "button": "B"}, "invalid_input"),
    ({"form": "F", "formTitle": "T"}, "invalid_input"),
])
def test_bad_calls_are_refused_before_any_run(setup, arguments, status):
    _, artifact, environ = setup
    if arguments.get("path") is None and "button" not in arguments:
        arguments = {**arguments, "path": str(artifact)}  # neither button nor steps
    assert call(arguments, environ)["status"] == status


def test_the_wrapper_lists_the_tool():
    assert "edt_test_form" in server.LOCAL_TOOL_NAMES


def test_the_form_title_may_be_left_out(setup):
    # The window of an object form adds the object presentation to the title; without a title the form
    # is found by its name.
    _, artifact, environ = setup
    seen = []
    call({"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form", "button": "Run"}, environ, seen)
    assert seen[0].form_title is None
    assert "formTitle" not in form_run.DESCRIPTOR["inputSchema"]["required"]


def test_the_schema_describes_every_kind_of_step():
    step_item = form_run.DESCRIPTOR["inputSchema"]["properties"]["steps"]["items"]
    assert step_item["type"] == "object"
    assert "oneOf" not in step_item
    assert step_item["additionalProperties"] is False
    assert set(step_item["properties"]["action"]["enum"]) == set(native_scenario.ACTIONS)
    assert {"action", "field", "text", "button", "button_name", "expect_warning", "expect_error_dialog",
            "expect_question", "equals", "cell", "rows", "columns", "count"} <= set(step_item["properties"])
    assert "oneOf" not in step_item["properties"]["expect_question"]


def test_scenarios_schema_matches_native_scenario_keys():
    scenario_item = form_run.DESCRIPTOR["inputSchema"]["properties"]["scenarios"]["items"]
    assert scenario_item["additionalProperties"] is False
    assert set(scenario_item["properties"]) == set(native_scenario._SCENARIO_ALLOWED_KEYS)
    assert set(scenario_item["required"]) == set(native_scenario._SCENARIO_REQUIRED_KEYS)
    assert "assignedCommand" in scenario_item["properties"]
    for item in native_scenario.step_schemas():
        action = item["properties"]["action"]["const"]
        assert item["additionalProperties"] is False
        assert set(item["required"]) <= set(item["properties"])
        if action != "click":
            assert set(item["required"]) == native_scenario._KEYS[action]


def test_named_scenarios_become_a_scenario_file(setup):
    """EDT-TEST-20: several named scenarios in one call, played in one start of the client."""
    _, artifact, environ = setup
    scenarios = [{"name": "Empty period", "steps": [{"action": "read_form"}]},
                 {"name": "Two companies", "steps": [{"action": "click", "button": "Run"},
                                                     {"action": "assert_messages", "text": "Done", "count": 1}]}]
    seen = []
    call({"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form", "scenarios": scenarios},
         environ, seen)
    assert seen[1] == {"version": 1, "scenarios": scenarios}
    native_scenario.validate(seen[1])


@pytest.mark.parametrize("selection", [
    {"button": "Run", "scenarios": [{"name": "A", "steps": [{"action": "read_form"}]}]},
    {"steps": [{"action": "read_form"}], "scenarios": [{"name": "A", "steps": [{"action": "read_form"}]}]},
])
def test_scenarios_go_alone(setup, selection):
    _, artifact, environ = setup
    report = call({"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form", **selection}, environ)
    assert report["status"] == "invalid_input"
    assert "one of button, steps and scenarios" in report["error"]


def test_the_schema_describes_named_scenarios():
    schema = form_run.DESCRIPTOR["inputSchema"]["properties"]["scenarios"]
    assert schema["maxItems"] == native_scenario.MAX_SCENARIOS
    assert schema["items"]["required"] == ["name", "steps"]
    # The description says that the scenarios of one call share one copy of the infobase.
    assert "share one copy" in form_run.DESCRIPTOR["description"]
    assert "одной копии базы" in form_run.DESCRIPTOR["descriptionRu"]


# EDT-OUT-03: the answer of the tool keeps what the caller judges by; the diagnostics come on request.
def _two_step_report():
    """The report of a passed two-step scenario as the native check writes it (Docker, 8.5.1.1529)."""
    interaction = {"status": "scenario_observed", "stage": "assert_field",
                   "observedForm": "ExternalDataProcessor.Check.Form.Form", "observedTitle": "Check: Check",
                   "observations": [{"action": "click", "completed": True},
                                    {"action": "assert_field", "actual": "A-100"}], "step": 2}
    assertions = [{"step": 2, "action": "assert_field", "expected": "A-100", "actual": "A-100", "ok": True}]
    reads = [{"step": 3, "action": "read_form", "actual": {"fields": [
        {"name": "Article", "title": "Article", "presentation": "A-100"}], "tables": [], "spreadsheets": [],
        "truncated": False}}]
    phase = {"name": "steps", "ok": True, "stage": "form_interaction", "connectAttempts": 1,
             "interaction": interaction, "status": "scenario_completed", "assertions": assertions, "reads": reads,
             "screenshot": "/tmp/run/output/steps/screenshot.png", "clientLog": "Done",
             "displayLog": "_XSERVTransSocketUNIXCreateListener: ...SocketCreateListener() failed\n"
                           "_XSERVTransMakeAllCOTSServerListeners: server already running", "cleanupComplete": True}
    return {
        "ok": True, "scope": "fixture", "scopeSource": "caller", "stage": "form_interaction",
        "form": "ExternalDataProcessor.Check.Form.Form", "formTitle": None,
        "scenario": {"version": 1, "steps": [{"action": "click", "button": "Fill"},
                                             {"action": "assert_field", "field": "Article", "equals": "A-100"},
                                             {"action": "read_form"}]},
        "clientEnvironment": {"confFiles": ["/opt/1cv8/x86_64/8.5.1.1529/conf/conf.cfg", "/opt/1cv8/conf/conf.cfg"],
                              "connectionString": 'File="/tmp/edt-bridge-form-run-x/infobase";',
                              "unsafeActionProtection": {"setting": "DisableUnsafeActionProtection",
                                                         "patterns": [".*/edt-bridge-form-run-.*"],
                                                         "source": "/opt/1cv8/conf/conf.cfg",
                                                         "disabledForTestInfobase": True,
                                                         "matchedPattern": ".*/edt-bridge-form-run-.*"},
                              "systemLanguage": {"setting": "SystemLanguage", "value": "RU",
                                                 "source": "/opt/1cv8/conf/conf.cfg"}},
        "managerCache": {"key": "ab253a51393a40954cf7", "path": "/root/.cache/edt-bridge/test-manager/ab253a5",
                         "status": "hit"},
        "targetMetadata": {"source": "ibcmd"}, "phases": [phase], "phase": "steps",
        "timings": {"totalSeconds": 22.27, "stages": {"preparation": 0.01, "managerDisplay": 0.04,
                                                      "managerInfobase": 0.01, "targetMetadata": 0.92,
                                                      "phases": 21.25, "cleanup": 0.03, "eventLog": 0.01},
                    "phases": [{"name": "steps", "seconds": 21.25, "clientStart": 9.3, "manager": 11.72,
                                "screenshot": 0.17, "cleanup": 0.06, "managerStartup": 9.7,
                                "driver": {"connect": 0.12, "formLookup": 0.52,
                                           "steps": [{"step": 1, "action": "click", "seconds": 0.87},
                                                     {"step": 2, "action": "assert_field", "seconds": 0.51}],
                                           "total": 2.02}}]},
        "connectAttempts": 1, "interaction": interaction, "status": "scenario_completed", "assertions": assertions,
        "reads": reads, "screenshot": "/tmp/run/output/steps/screenshot.png", "clientLog": "Done",
        "displayLog": phase["displayLog"], "setupLog": "[INFO] Export of the configuration to XML...\n[INFO] Done",
        "cleanupComplete": True, "eventLog": {"read": True, "errors": []},
    }


def _answer(report, environ, artifact, **extra):
    return form_run.run_tool({"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
                              "steps": [{"action": "read_form"}], **extra},
                             runner=lambda args: report, environ=environ)


def test_a_passed_scenario_answers_with_the_verdict_and_the_values_only(setup):
    _, artifact, environ = setup
    full = _two_step_report()

    answer = _answer(json.loads(json.dumps(full)), environ, artifact)

    text = json.dumps({key: value for key, value in answer.items() if key != "reads"}, ensure_ascii=False, indent=2)
    assert len(text) < 1500, text
    assert answer["ok"] is True and answer["status"] == "scenario_completed"
    assert answer["assertions"] == full["assertions"] and answer["reads"] == full["reads"]
    for key in ("phases", "timings", "clientEnvironment", "managerCache", "displayLog", "setupLog", "scenario",
                "interaction", "screenshot"):
        assert key not in answer, key
    # The way back to the diagnostics is named in the answer itself.
    assert "details" in answer["omitted"]


def test_details_bring_the_whole_report(setup):
    _, artifact, environ = setup
    answer = _answer(_two_step_report(), environ, artifact, details=True)
    assert {"phases", "timings", "clientEnvironment", "displayLog", "scenario"} <= set(answer)
    assert "omitted" not in answer


@pytest.mark.parametrize("status", ["setup_failed", "license_unavailable", "timeout", "startup_failed",
                                    "client_environment", "driver_failed"])
def test_a_run_that_did_not_reach_its_verdict_keeps_the_diagnostics(setup, status):
    _, artifact, environ = setup
    report = dict(_two_step_report(), ok=False, status=status, error="the platform refused")
    answer = _answer(report, environ, artifact)
    assert {"timings", "clientEnvironment", "displayLog", "setupLog"} <= set(answer)


@pytest.mark.parametrize("failure", [
    {"status": "assertion_failed"},
    {"status": "command_error", "interaction": {"status": "command_error", "error": "Division by zero {Form(13)}"}},
    {"status": "unexpected_dialog", "dialog": {"kind": "question", "text": "Save?", "buttons": ["Yes", "No"]}},
    {"status": "scenario_error", "observedFields": {"total": 1, "fields": [{"name": "Article"}]}},
])
def test_a_failed_solution_answers_with_what_it_did_short(setup, failure):
    _, artifact, environ = setup
    report = dict(_two_step_report(), ok=False, **failure,
                  eventLog={"read": True, "errors": [{"message": "Division by zero", "line": 13}]})
    answer = _answer(report, environ, artifact)
    assert "timings" not in answer and "clientEnvironment" not in answer
    assert answer["eventLog"]["errors"][0]["line"] == 13
    for key in ("dialog", "observedFields"):
        if key in failure:
            assert answer[key] == failure[key]
    if "interaction" in failure:
        assert answer["interaction"]["error"].startswith("Division by zero")


def test_the_descriptor_offers_details():
    assert form_run.DESCRIPTOR["inputSchema"]["properties"]["details"]["type"] == "boolean"


# EDT-TEST-21: refusals of steps name the reason and the candidates, and cost no run.
@pytest.mark.parametrize("selection, words", [
    ({"steps": [{"action": "input", "field": "Article"}, {"action": "read_form"}]}, "missing text"),
    ({"steps": [{"action": "click", "button": "Run"}]}, "must confirm the result"),
    ({"scenarios": [{"name": "A", "steps": [{"action": "read_from"}]}]}, "unknown action"),
])
def test_a_bad_scenario_is_refused_before_the_infobase_is_copied(setup, monkeypatch, selection, words):
    _, artifact, environ = setup
    copies = []
    monkeypatch.setattr(form_run, "fast_copyfile", lambda *args: copies.append(args))
    report = form_run.run_tool({"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form", **selection},
                               runner=lambda args: pytest.fail("no run for a refused scenario"), environ=environ)
    assert report["status"] == "invalid_input"
    assert words in report["error"]
    assert copies == []


def test_the_candidates_of_a_selector_stay_in_the_short_answer(setup):
    _, artifact, environ = setup
    matched = [{"name": "FormGenerate", "title": "Generate", "visible": True, "enabled": True},
               {"name": "GenerateMore", "title": "Generate", "visible": False, "enabled": True}]
    report = {"ok": False, "status": "ambiguous_button", "stage": "button_lookup", "matchedButtons": matched,
              "timings": {"stages": {}}, "clientEnvironment": {}}
    answer = form_run.run_tool({"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
                                "button": "Generate"}, runner=lambda args: report, environ=environ)
    assert answer["matchedButtons"] == matched
    assert "clientEnvironment" not in answer


def test_highlights_schema_and_validation(setup):
    _, artifact, environ = setup
    assert "highlights" in form_run.DESCRIPTOR["inputSchema"]["properties"]
    # Requires webClient=true.
    desktop = call({"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
                    "button": "Run", "highlights": ["Code"]}, environ)
    assert desktop["status"] == "invalid_input" and "webClient" in desktop["error"]
    # Requires screenshot enabled.
    no_shot = call({"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
                    "button": "Run", "webClient": True, "screenshot": False, "highlights": ["Code"]}, environ)
    assert no_shot["status"] == "invalid_input" and "screenshot" in no_shot["error"]
    # Invalid color is refused before copying infobase or running client.
    bad_color = call({"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
                      "button": "Run", "webClient": True,
                      "highlights": [{"item": "Code", "color": "not-a-color"}]}, environ)
    assert bad_color["status"] == "invalid_input"


def test_highlights_and_warnings_stay_in_short_answer(setup):
    _, artifact, environ = setup
    seen = []

    def runner(args):
        seen.append(args.web_highlights)
        return {
            "ok": True, "status": "scenario_completed",
            "highlights": {"matched": [{"item": "Code", "bounds": {"x": 10, "y": 20, "width": 80, "height": 24}}],
                           "missing": ["Ghost"]},
            "warnings": ["highlighted items not found on the drawn page: Ghost"],
            "timings": {"stages": {}},
        }

    answer = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
         "button": "Run", "webClient": True, "highlights": ["Code", "Ghost"]},
        runner=runner, environ=environ,
    )
    assert seen == [[{"item": "Code", "color": "#E53935", "label": None, "padding": 4},
                     {"item": "Ghost", "color": "#E53935", "label": None, "padding": 4}]]
    assert answer["highlights"]["matched"][0]["item"] == "Code"
    assert answer["highlights"]["missing"] == ["Ghost"]
    assert answer["warnings"] == ["highlighted items not found on the drawn page: Ghost"]
    assert "timings" not in answer


def test_interface_schema_validation_and_short_answer(setup, monkeypatch):
    _, artifact, environ = setup
    prop = form_run.DESCRIPTOR["inputSchema"]["properties"]["interface"]
    assert prop["enum"] == ["taxi", "v85"]

    copies = []
    monkeypatch.setattr(form_run, "fast_copyfile", lambda *args: copies.append(args))
    bad = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
         "button": "Run", "interface": "classic"},
        runner=lambda args: pytest.fail("no run for invalid interface"), environ=environ,
    )
    assert bad["status"] == "invalid_input" and "taxi or v85" in bad["error"]
    assert copies == []

    for mode in ("taxi", "v85"):
        seen = []

        def runner(args):
            seen.append(args.interface)
            return {"ok": True, "status": "scenario_completed", "clientType": "web",
                    "interfaceRequested": args.interface, "timings": {"stages": {}}}

        answer = form_run.run_tool(
            {"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
             "button": "Run", "webClient": True, "interface": mode},
            runner=runner, environ=environ,
        )
        assert seen == [mode]
        assert answer["interfaceRequested"] == mode
        assert "timings" not in answer


def test_env_interface_sets_default_and_argument_overrides(setup):
    _, artifact, environ = setup
    seen = []

    def runner(args):
        seen.append(args.interface)
        return {"ok": True, "status": "scenario_completed", "interfaceRequested": args.interface}

    env_taxi = {**environ, form_run.ENV_INTERFACE: "taxi"}
    default_ans = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form", "button": "Run"},
        runner=runner, environ=env_taxi,
    )
    assert default_ans["ok"] is True and default_ans["interfaceRequested"] == "taxi"

    override_ans = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form", "button": "Run",
         "interface": "v85"},
        runner=runner, environ=env_taxi,
    )
    assert override_ans["ok"] is True and override_ans["interfaceRequested"] == "v85"
    assert seen == ["taxi", "v85"]

    bad_env = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form", "button": "Run"},
        runner=lambda args: pytest.fail("no run for bad env interface"),
        environ={**environ, form_run.ENV_INTERFACE: "classic"},
    )
    assert bad_env["status"] == "not_configured" and form_run.ENV_INTERFACE in bad_env["error"]


def test_fast_copyfile_uses_ficlone_on_linux_and_falls_back_on_oserror(monkeypatch, tmp_path):
    import errno
    import shutil
    from types import SimpleNamespace

    src = tmp_path / "source.1CD"
    src.write_bytes(b"infobase-bytes")
    dst_cloned = tmp_path / "cloned.1CD"
    calls = []

    def ok_ioctl(dst_fd, request, src_fd):
        calls.append((dst_fd, request, src_fd))
        assert request == _file_copy._FICLONE
        return 0

    monkeypatch.setattr(_file_copy.sys, "platform", "linux")
    monkeypatch.setattr(_file_copy, "fcntl", SimpleNamespace(ioctl=ok_ioctl))
    real_copyfile = shutil.copyfile
    copyfile_calls = []
    monkeypatch.setattr(_file_copy.shutil, "copyfile", lambda s, d: copyfile_calls.append((s, d)))

    _file_copy.fast_copyfile(src, dst_cloned)
    assert len(calls) == 1
    assert copyfile_calls == []

    # When FICLONE is not supported (e.g. ext4 or cross-device EXDEV), fall back to shutil.copyfile.
    def unsupported_ioctl(dst_fd, request, src_fd):
        raise OSError(errno.EOPNOTSUPP, "not supported")

    monkeypatch.setattr(_file_copy, "fcntl", SimpleNamespace(ioctl=unsupported_ioctl))
    monkeypatch.setattr(_file_copy.shutil, "copyfile", real_copyfile)
    dst_fallback = tmp_path / "fallback.1CD"
    _file_copy.fast_copyfile(src, dst_fallback)
    assert dst_fallback.read_bytes() == b"infobase-bytes"

    # Same file must raise SameFileError without truncating source.
    with pytest.raises(shutil.SameFileError):
        _file_copy.fast_copyfile(src, src)
    assert src.read_bytes() == b"infobase-bytes"

    # Non-Linux platforms skip ioctl and copy directly.
    monkeypatch.setattr(_file_copy.sys, "platform", "win32")
    dst_win = tmp_path / "win.1CD"
    _file_copy.fast_copyfile(src, dst_win)
    assert dst_win.read_bytes() == b"infobase-bytes"


def test_web_client_accepts_named_scenarios_for_external_and_navigation_link(setup, tmp_path):
    infobase, epf, environ = setup
    erf = tmp_path / "Report.erf"
    erf.write_bytes(b"erf")
    scenarios = [
        {"name": "First", "steps": [{"action": "read_form"}]},
        {"name": "Second", "steps": [{"action": "click", "button": "Run"},
                                     {"action": "assert_messages", "text": "Done", "count": 1}]},
    ]
    for artifact, form_name in ((epf, "ExternalDataProcessor.Check.Form.Form"),
                                (erf, "ExternalReport.Report.Form")):
        seen = []
        report = form_run.run_tool(
            {"path": str(artifact), "form": form_name, "webClient": True, "scenarios": scenarios},
            runner=lambda args: (seen.append((args, json.loads(Path(args.scenario).read_text(encoding="utf-8"))))
                                 or {"ok": True, "status": "scenario_completed", "scenarios": [],
                                     "summary": {"passed": 2, "failed": []}}),
            environ=environ,
        )
        assert report["ok"] is True
        args, written = seen[0]
        assert args.web_client is True
        assert args.test_infobase == infobase
        assert written == {"version": 1, "scenarios": scenarios}

    # navigationLink + webClient + scenarios works in a single run (shared and/or per-scenario overrides).
    nav_seen = []
    dashed_ref = "00000000-0000-0000-0000-000000000000"
    nav_scenarios = [
        {"name": "Default card", "steps": [{"action": "read_form"}]},
        {"name": "Other form", "navigationLink": "e1cib/app/DataProcessor.Helper",
         "form": "DataProcessor.Helper.Form.Main", "screenshot": False,
         "steps": [{"action": "read_form"}]},
    ]
    nav_report = form_run.run_tool(
        {"navigationLink": f"e1cib/data/Catalog.People?ref={dashed_ref}",
         "form": "Catalog.People.Form.ItemForm", "webClient": True, "scenarios": nav_scenarios},
        runner=lambda args: (nav_seen.append((args, json.loads(Path(args.scenario).read_text(encoding="utf-8"))))
                             or {"ok": True, "status": "scenario_completed", "scenarios": [],
                                 "summary": {"passed": 2, "failed": []}}),
        environ=environ,
    )
    assert nav_report["ok"] is True
    nav_args, nav_written = nav_seen[0]
    assert nav_args.scope == "application"
    assert nav_args.navigation_link == "e1cib/data/Catalog.People?ref=" + "0" * 32
    assert nav_written["scenarios"][0]["navigationLink"] == "e1cib/data/Catalog.People?ref=" + "0" * 32
    assert nav_written["scenarios"][0]["form"] == "Catalog.People.Form.ItemForm"
    assert nav_written["scenarios"][1]["navigationLink"] == "e1cib/app/DataProcessor.Helper"
    assert nav_written["scenarios"][1]["form"] == "DataProcessor.Helper.Form.Main"
    assert nav_written["scenarios"][1]["screenshot"] is False

    # Per-scenario navigationLink without top-level navigationLink is also accepted.
    per_only_seen = []
    per_only = form_run.run_tool(
        {"form": "CommonForm.Settings", "webClient": True, "scenarios": [
            {"name": "Settings", "navigationLink": "e1cib/app/CommonForm.Settings",
             "steps": [{"action": "read_form"}]},
            {"name": "List", "navigationLink": "e1cib/list/Catalog.Items",
             "form": "Catalog.Items.Form.ListForm", "steps": [{"action": "read_form"}]},
        ]},
        runner=lambda args: (per_only_seen.append(args) or {"ok": True, "status": "scenario_completed",
                                                            "scenarios": [], "summary": {"passed": 2, "failed": []}}),
        environ=environ,
    )
    assert per_only["ok"] is True
    assert per_only_seen[0].navigation_link == "e1cib/app/CommonForm.Settings"

    # navigationLink + scenarios without webClient=true is refused before copying.
    refused = form_run.run_tool(
        {"navigationLink": "e1cib/data/Catalog.People?ref=" + "a" * 32,
         "form": "Catalog.People.Form.ItemForm", "scenarios": scenarios},
        runner=lambda args: pytest.fail("navigationLink + scenarios without webClient must be refused"),
        environ=environ,
    )
    assert refused["status"] == "invalid_input"
    assert "webClient" in refused["error"] and "form" in refused["error"]

    # Top-level schema omits oneOf so code-mode clients emit typed parameters instead of unknown;
    # runtime validation enforces the mode combinations.
    schema = form_run.DESCRIPTOR["inputSchema"]
    assert "oneOf" not in schema
    for key in ("path", "navigationLink", "webClient", "steps", "scenarios", "webUrl", "allowExternalStand"):
        assert key in schema["properties"]
    assert "scenarios" in schema["properties"]["webClient"]["description"]


@pytest.mark.parametrize("bad_form, use_path, expected_hint", [
    (None, False, "Catalog.<Name>.Form.<FormName>"),
    ("", False, "Catalog.<Name>.Form.<FormName>"),
    ("   ", False, "Catalog.<Name>.Form.<FormName>"),
    (123, False, "Catalog.<Name>.Form.<FormName>"),
    ("Catalog.Items", False, "Catalog.<Name>.Form.<FormName>"),
    ("ExternalDataProcessor.Check.Form.Form", False, "cannot be opened with navigationLink"),
    (123, True, "ExternalDataProcessor.<Name>.Form.<FormName>"),
    ("BadForm", True, "ExternalDataProcessor.<Name>.Form.<FormName>"),
    ("ExternalReport.Check.Form", True, "does not match .epf"),
])
def test_form_fqn_is_validated_before_infobase_copy(setup, monkeypatch, bad_form, use_path, expected_hint):
    _, artifact, environ = setup
    copies = []
    monkeypatch.setattr(form_run, "fast_copyfile", lambda *args: copies.append(args))
    arguments = (
        {"path": str(artifact), "button": "Run"}
        if use_path
        else {"webClient": True, "navigationLink": "e1cib/list/Catalog.Items",
              "steps": [{"action": "read_form"}]}
    )
    if bad_form is not None:
        arguments["form"] = bad_form
    report = form_run.run_tool(
        arguments,
        runner=lambda args: pytest.fail("runner must not start for invalid form FQN"),
        environ=environ,
    )
    assert report["ok"] is False
    assert report["status"] == "invalid_input"
    assert expected_hint in report["error"]
    assert copies == []


def test_descriptor_mentions_form_fqn_for_extensions_and_navigation_link():
    props = form_run.DESCRIPTOR["inputSchema"]["properties"]
    assert "form" in props["extensions"]["description"]
    assert "Catalog.<Name>.Form.<FormName>" in props["extensions"]["description"]
    assert "form" in props["navigationLink"]["description"]
    assert "Catalog.<Name>.Form.<FormName>" in props["navigationLink"]["description"]
    assert "e1cib/app/" in props["navigationLink"]["description"]
    assert "e1cib/command/" in props["navigationLink"]["description"]
    assert "ExternalDataProcessor.<Name>.Form.<FormName>" in props["form"]["description"]
    assert "CommonForm.<FormName>" in props["form"]["description"]
    assert set(props["scenarios"]["items"]["properties"]) >= {
        "name", "steps", "navigationLink", "form", "formTitle", "screenshot",
    }


def test_mcp_navigation_scenarios_attach_per_scenario_screenshots_and_enforce_pii(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "1Cv8.1CD").write_bytes(b"fixture")
    png_one = b"\x89PNG\r\n\x1a\nfirst"
    png_two = b"\x89PNG\r\n\x1a\nsecond"

    def run(args):
        p1 = args.output_dir / "scenarios" / "scenario-1" / "screenshot.png"
        p2 = args.output_dir / "scenarios" / "scenario-2" / "screenshot.png"
        p1.parent.mkdir(parents=True)
        p2.parent.mkdir(parents=True)
        p1.write_bytes(png_one)
        p2.write_bytes(png_two)
        return {
            "ok": False, "status": "assertion_failed",
            "screenshot": str(p2), "screenshotMasked": False,
            "scenarios": [
                {"name": "One", "ok": True, "status": "scenario_completed", "reads": [], "messages": ["Ok"],
                 "webForm": {"title": "First", "items": []}, "screenshot": str(p1), "screenshotMasked": False},
                {"name": "Two", "ok": False, "status": "assertion_failed", "reads": [],
                 "webForm": {"title": "Second", "items": []}, "screenshot": str(p2), "screenshotMasked": False},
            ],
            "summary": {"passed": 1, "failed": ["Two"]},
        }

    answer = form_run.run_tool(
        {"webClient": True, "navigationLink": "e1cib/app/CommonForm.Settings",
         "form": "CommonForm.Settings",
         "scenarios": [
             {"name": "One", "steps": [{"action": "read_form"}]},
             {"name": "Two", "steps": [{"action": "read_form"}]},
         ]},
        runner=run, environ={form_run.ENV_INFOBASE: str(source), form_run.ENV_PLATFORM: str(tmp_path)},
    )
    assert "screenshot" not in answer["scenarios"][0]
    assert "screenshot" not in answer["scenarios"][1]
    assert answer["scenarios"][0]["messages"] == ["Ok"]
    assert answer["scenarios"][0]["webForm"]["title"] == "First"
    assert answer["scenarios"][1]["webForm"]["title"] == "Second"
    assert "screenshotData" in answer["scenarios"][0] and "screenshotData" in answer["scenarios"][1]

    sent = []
    stdio = server.StdioServer(server.Backend())
    stdio._result = lambda req_id, payload: sent.append((req_id, payload))
    stdio._json_result(1, answer)
    content = sent[0][1]["content"]
    assert len(content) == 3  # JSON text + 2 per-scenario images (no duplicate top image)
    assert "screenshotData" not in content[0]["text"]
    import base64
    assert base64.b64decode(content[1]["data"]) == png_one
    assert base64.b64decode(content[2]["data"]) == png_two

    # Fail-closed when PII is active and per-scenario screenshot is unmasked.
    pii_answer = form_run.run_tool(
        {"webClient": True, "navigationLink": "e1cib/app/CommonForm.Settings",
         "form": "CommonForm.Settings",
         "scenarios": [
             {"name": "One", "steps": [{"action": "read_form"}]},
             {"name": "Two", "steps": [{"action": "read_form"}]},
         ]},
        runner=run,
        environ={form_run.ENV_INFOBASE: str(source), form_run.ENV_PLATFORM: str(tmp_path),
                 "EDT_BRIDGE_PII": "redact"},
    )
    assert "screenshotData" not in pii_answer
    assert all("screenshotData" not in item for item in pii_answer["scenarios"])


@pytest.mark.parametrize(("options", "expected_size", "expected_screen"), [
    ({}, (1280, 900), None),
    ({"screen": "desktop"}, (1920, 1080), "1920x1080"),
    ({"screen": "laptop"}, (1366, 768), "1366x768"),
    ({"screen": "sxga"}, (1280, 1024), "1280x1024"),
    ({"screen": "qhd"}, (2560, 1440), "2560x1440"),
    ({"screen": "4k"}, (3840, 2160), "3840x2160"),
    ({"screen": "390 x 844"}, (390, 844), "390x844"),
    ({"screen": "desktop", "width": 1440}, (1440, 1080), "1920x1080"),
    ({"width": 393, "height": 852}, (393, 852), None),
    ({"width": 768, "height": 1024}, (768, 1024), None),
    ({"width": 360}, (360, 900), None),
    ({"height": 800}, (1280, 800), None),
])
def test_display_size_presets_and_custom_mobile_viewports(setup, options, expected_size, expected_screen):
    _, artifact, environ = setup
    seen = []

    def runner(args):
        seen.append(args)
        display = {"width": args._display_size[0], "height": args._display_size[1]}
        if args._display_screen is not None:
            display["screen"] = args._display_screen
        return {"ok": True, "status": "scenario_completed", "display": display}

    answer = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
         "webClient": True, "steps": [{"action": "read_form"}], **options},
        runner=runner, environ=environ,
    )
    assert answer["ok"] is True
    args = seen[0]
    assert args._display_size == expected_size
    assert args._display_screen == expected_screen
    assert answer["display"]["width"] == expected_size[0]
    assert answer["display"]["height"] == expected_size[1]
    assert answer["display"].get("screen") == expected_screen


@pytest.mark.parametrize("bad_options", [
    {"width": True},
    {"height": False},
    {"width": 120},
    {"width": 9000},
    {"height": 200},
    {"height": 5000},
    {"width": "390"},
    {"screen": ""},
    {"screen": 1920},
    {"screen": "iphone16"},
    {"screen": "100x500"},
    {"screen": "1920x9999"},
])
def test_invalid_display_size_options_refused_before_copy(setup, bad_options):
    _, artifact, environ = setup
    answer = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalDataProcessor.Check.Form.Form",
         "button": "Run", **bad_options},
        runner=lambda _args: pytest.fail("invalid display size must stop before running the check"),
        environ=environ,
    )
    assert answer["ok"] is False
    assert answer["status"] == "invalid_input"


def test_failed_scenario_prioritizes_error_and_similar_fields_before_webform(setup):
    _, artifact, environ = setup
    huge_web_form = {
        "title": "Заказ покупателя 19 от 10.03.2024",
        "size": "1613x860",
        "items": [
            "Контрагент | input | Покупатель: | ООО Ромашка | 153,56 315x32 | focus",
            "Дата | input | от: | 10.03.2024 | 759,12 167x32 |",
            "ДатаОтгрузкиБезОплаты | input | Отгрузка: | 31.03.2024 | 570,100 334x32 | offscreen",
            *[f"Строка{i} | input | Поле {i}: | Значение {i} | 0,{i*30} 200x30 |" for i in range(60)],
        ],
    }
    report = {
        "ok": False,
        "status": "scenario_error",
        "stage": "form_interaction",
        "clientType": "web",
        "webForm": huge_web_form,
        "reads": [{"step": 1, "action": "read_form", "actual": {"fields": [{"name": "A"}] * 50}}],
        "interaction": {
            "status": "scenario_error",
            "stage": "input",
            "step": 1,
            "error": "Field 'ДатаОтгрузки' not found or hidden",
        },
        "timings": {"stages": {}},
    }
    answer = form_run.run_tool(
        {
            "path": str(artifact),
            "form": "ExternalDataProcessor.Check.Form.Form",
            "steps": [
                {"action": "input", "field": "ДатаОтгрузки", "text": "01.01.2020"},
                {"action": "read_form"},
            ],
        },
        runner=lambda _args: report,
        environ=environ,
    )
    keys = list(answer.keys())
    assert keys[:4] == ["ok", "status", "stage", "error"]
    assert answer["failedStep"] == {"step": 1, "action": "input", "field": "ДатаОтгрузки"}
    assert "ДатаОтгрузкиБезОплаты" in answer["similarFields"]
    assert "ДатаОтгрузкиБезОплаты" in answer["visibleFields"]
    for diag_key in ("error", "failedStep", "similarFields", "visibleFields", "interaction"):
        assert keys.index(diag_key) < keys.index("reads")
        assert keys.index(diag_key) < keys.index("webForm")
    # Even a short prefix slice shows the failure reason and similar field name.
    serialized = json.dumps(answer, ensure_ascii=False)
    assert serialized.index("ДатаОтгрузкиБезОплаты") < 600


def test_unexpected_dialog_and_expect_warning_promote_dialog_text_first(setup):
    _, artifact, environ = setup
    dlg = {
        "kind": "warning",
        "formName": "MessageBox85",
        "text": "Плановая дата отгрузки раньше даты заказа.",
        "buttons": ["OK"],
    }
    report = {
        "ok": False,
        "status": "unexpected_dialog",
        "stage": "form_interaction",
        "webForm": {"title": "Заказ", "items": ["A | input | A | 1 | 0,0 10x10 |"] * 40},
        "interaction": {
            "status": "unexpected_dialog",
            "stage": "click",
            "step": 2,
            "dialog": dlg,
        },
    }
    answer = form_run.answer(report, steps=[
        {"action": "input", "field": "ДатаОтгрузкиБезОплаты", "text": "01.01.2020"},
        {"action": "click", "button_name": "ФормаЗаписать"},
    ])
    keys = list(answer.keys())
    assert answer["actualDialog"] == dlg
    assert answer["dialogText"] == dlg["text"]
    assert answer["warningText"] == dlg["text"]
    assert "Плановая дата отгрузки" in answer["error"]
    assert answer["failedStep"]["step"] == 2
    assert keys.index("warningText") < keys.index("webForm")

    warn_fail = {
        "ok": False,
        "status": "assertion_failed",
        "stage": "form_interaction",
        "webForm": {"title": "Заказ", "items": ["A | input | A | 1 | 0,0 10x10 |"] * 40},
        "assertions": [{
            "step": 2,
            "action": "expect_warning",
            "expected": "Другой текст",
            "actual": "Плановая дата отгрузки раньше даты заказа.",
            "source": "dialog",
            "ok": False,
        }],
        "reads": [{"step": 3, "action": "read_form", "actual": {"fields": []}}],
    }
    warn_answer = form_run.answer(warn_fail)
    wkeys = list(warn_answer.keys())
    assert warn_answer["warningText"] == "Плановая дата отгрузки раньше даты заказа."
    assert warn_answer["dialogText"] == "Плановая дата отгрузки раньше даты заказа."
    assert warn_answer["failedStep"] == {"step": 2, "action": "expect_warning"}
    assert wkeys.index("warningText") < wkeys.index("reads") < wkeys.index("webForm")


def test_details_true_and_non_verdict_failures_prioritize_error_keys():
    report = {
        "clientLog": "x" * 2000,
        "webForm": {"title": "T", "items": ["A | input | A | 1 | 0,0 10x10 |"] * 20},
        "reads": [{"step": 1, "action": "read_form", "actual": {"fields": []}}],
        "timings": {"totalSeconds": 10},
        "ok": False,
        "status": "driver_failed",
        "stage": "form_interaction",
        "error": "Session exited unexpectedly",
    }
    for detailed in (False, True):
        out = form_run.answer(report, details=detailed)
        keys = list(out.keys())
        assert keys[:4] == ["ok", "status", "stage", "error"]
        assert keys.index("error") < keys.index("reads")
        assert keys.index("error") < keys.index("webForm")
        assert keys.index("error") < keys.index("clientLog")


def test_form_not_found_on_all_zero_ref_reports_actionable_hint_in_scenario_and_top_level():
    from edt_bridge_mcp import native_scenario

    zero_link = "e1cib/data/Catalog.Номенклатура?ref=" + "0" * 32
    scenarios = [
        {"name": "Existing", "form": "Catalog.Номенклатура.Form.ФормаЭлемента",
         "navigationLink": "e1cib/data/Catalog.Номенклатура?ref=" + "a" * 32,
         "steps": [{"action": "read_form"}]},
        {"name": "EmptyRef", "form": "Catalog.Номенклатура.Form.ФормаЭлемента",
         "navigationLink": zero_link,
         "steps": [{"action": "read_form"}]},
    ]
    parts = [
        {"name": "Existing", "status": "scenario_observed", "finished": True,
         "observations": [{"action": "read_form",
                           "actual": {"fields": [], "tables": [], "spreadsheets": [], "truncated": False}}]},
        {"name": "EmptyRef", "status": "form_not_found", "finished": True,
         "observedForms": ["CommonForm.Desktop"], "observedTitles": ["Начальная страница"]},
    ]
    results = native_scenario.scenario_results(scenarios, parts)
    assert results[0]["ok"] is True
    assert results[1]["ok"] is False
    assert results[1]["navigationLink"] == zero_link
    assert "StandardCommand.Create" in results[1]["hint"]
    assert "e1cib/data/Catalog.Номенклатура?ref=<real-uuid>" in results[1]["hint"]
    assert "observedForms: CommonForm.Desktop" in results[1]["error"]

    verdict = native_scenario.scenarios_verdict(results)
    verdict["reads"] = [{"step": 1, "action": "read_form", "actual": {"fields": []}}]
    out = form_run.answer(verdict)
    keys = list(out.keys())
    assert "StandardCommand.Create" in out["hint"]
    assert "EmptyRef" in out["error"]
    assert keys.index("error") < keys.index("hint") < keys.index("scenarios")

    # Top-level single-scenario form_not_found on all-zero ref also gets hint & error.
    single = form_run.answer({
        "ok": False,
        "status": "form_not_found",
        "stage": "form_lookup",
        "form": "Catalog.Products.Form.ItemForm",
        "navigationLink": "e1cib/data/Catalog.Products?ref=00000000-0000-0000-0000-000000000000",
        "observedForms": [],
    })
    assert "StandardCommand.Create" in single["hint"]
    assert "Catalog.Products.Form.ItemForm" in single["error"]

    # Non-zero ref form_not_found omits empty-ref hint but still gets clear error.
    real_ref = form_run.answer({
        "ok": False,
        "status": "form_not_found",
        "stage": "form_lookup",
        "form": "Catalog.Products.Form.ItemForm",
        "navigationLink": "e1cib/data/Catalog.Products?ref=" + "b" * 32,
        "observedForms": ["Catalog.Products.Form.ListForm"],
    })
    assert "hint" not in real_ref
    assert "Catalog.Products.Form.ListForm" in real_ref["error"]


def test_form_not_found_surfaces_error_window_dialog_text_single_and_multi():
    from edt_bridge_mcp import native_scenario

    err_dlg = {
        "kind": "error",
        "formName": "ErrorWindow",
        "text": "Не удалось перейти по навигационной ссылке.",
        "buttons": ["OK"],
    }
    link = "e1cib/data/Catalog.Номенклатура?ref=" + "c" * 32
    # Multi-scenario
    scenarios = [
        {"name": "Second", "form": "Catalog.Номенклатура.Form.ФормаЭлемента",
         "navigationLink": link, "steps": [{"action": "read_form"}]},
    ]
    parts = [
        {"name": "Second", "status": "form_not_found", "finished": True,
         "observedForms": ["ErrorWindow"], "observedTitles": ["Ошибка"],
         "dialog": err_dlg},
    ]
    results = native_scenario.scenario_results(scenarios, parts)
    assert results[0]["dialog"] == err_dlg
    assert "Не удалось перейти по навигационной ссылке." in results[0]["error"]

    out = form_run.answer(native_scenario.scenarios_verdict(results))
    assert out["actualDialog"] == err_dlg
    assert out["dialogText"] == err_dlg["text"]
    assert "Не удалось перейти по навигационной ссылке." in out["error"]

    # Single-scenario
    single = form_run.answer({
        "ok": False,
        "status": "form_not_found",
        "stage": "form_lookup",
        "form": "Catalog.Номенклатура.Form.ФормаЭлемента",
        "navigationLink": link,
        "observedForms": ["ErrorWindow"],
        "dialog": err_dlg,
    })
    assert single["actualDialog"] == err_dlg
    assert single["dialogText"] == err_dlg["text"]
    assert "Не удалось перейти по навигационной ссылке." in single["error"]


def test_in_place_skips_copy_and_preserves_source_infobase(monkeypatch, tmp_path):
    source = tmp_path / "disposable_ib"
    source.mkdir()
    data_file = source / "1Cv8.1CD"
    data_file.write_bytes(b"disposable-data")
    epf = tmp_path / "Tool.epf"
    epf.write_bytes(b"epf")
    env = {form_run.ENV_INFOBASE: str(source), form_run.ENV_PLATFORM: str(tmp_path)}

    copied = []
    real_copy = form_run.fast_copyfile

    def tracked_copy(src, dst):
        copied.append((src, dst))
        return real_copy(src, dst)

    monkeypatch.setattr(form_run, "fast_copyfile", tracked_copy)

    seen_in_place = []

    def run_in_place(args):
        seen_in_place.append((args.test_infobase, args.in_place, args._infobase_is_copy))
        return {"ok": True, "status": "command_completed", "timings": {"totalSeconds": 1.0, "stages": {"manager": 1.0}}}

    res = form_run.run_tool(
        {"path": str(epf), "form": "ExternalDataProcessor.Tool.Form.Form", "button": "Run", "inPlace": True},
        runner=run_in_place, environ=env,
    )
    assert res["ok"] is True
    assert copied == []
    assert seen_in_place == [(source, True, True)]
    assert data_file.is_file() and data_file.read_bytes() == b"disposable-data"
    assert "infobaseCopy" not in (res.get("timings") or {}).get("stages", {})

    # Default (inPlace omitted / False) keeps copying into a temporary directory.
    seen_default = []

    def run_default(args):
        seen_default.append((args.test_infobase, args.in_place, args._infobase_is_copy))
        return {"ok": True, "status": "command_completed", "timings": {"totalSeconds": 1.0, "stages": {"manager": 1.0}}}

    res_default = form_run.run_tool(
        {"path": str(epf), "form": "ExternalDataProcessor.Tool.Form.Form", "button": "Run"},
        runner=run_default, environ=env,
    )
    assert res_default["ok"] is True
    assert len(copied) == 1 and copied[0][0] == data_file
    assert seen_default[0][0] != source
    assert seen_default[0][1] is False
    assert data_file.is_file()

    # Validation checks.
    bad_type = form_run.run_tool(
        {"path": str(epf), "form": "ExternalDataProcessor.Tool.Form.Form", "button": "Run", "inPlace": "yes"},
        runner=run_in_place, environ=env,
    )
    assert bad_type["ok"] is False and bad_type["status"] == "invalid_input"

    bad_combo = form_run.run_tool(
        {"webUrl": "https://stand.example.invalid/base", "allowExternalStand": True,
         "form": "Catalog.Items.Form.ItemForm", "steps": [{"action": "read_form"}], "inPlace": True},
        runner=run_in_place, environ=env,
    )
    assert bad_combo["ok"] is False and bad_combo["status"] == "invalid_input"


def test_timeout_exposes_last_completed_and_timed_out_step():
    steps = [
        {"action": "click", "button_name": "ВыполнитьПроверку"},
        {"action": "read_table", "field": "ТаблицаРезультатов"},
        {"action": "read_form"},
    ]
    report = {
        "ok": False,
        "status": "timeout",
        "stage": "form_interaction",
        "error": "The native form check reached its time limit.",
        "lastInteraction": {
            "status": "scenario_error",
            "stage": "read_table",
            "step": 2,
            "observations": [{"action": "click", "completed": True}],
        },
    }
    ans = form_run.answer(report, details=False, steps=steps)
    assert ans["completedSteps"] == 1
    assert ans["lastCompletedStep"] == {"step": 1, "action": "click", "button_name": "ВыполнитьПроверку"}
    assert ans["timedOutAtStep"] == {"step": 2, "action": "read_table", "field": "ТаблицаРезультатов"}
    assert "step 2" in ans["hint"] and "ТаблицаРезультатов" in ans["hint"]
    keys = list(ans.keys())
    assert keys.index("timedOutAtStep") < keys.index("lastInteraction")


def test_thin_client_explicit_screenshot_attaches_screenshot_data_and_validates_crop(tmp_path):
    source = tmp_path / "ib"
    source.mkdir()
    (source / "1Cv8.1CD").write_bytes(b"ib")
    erf = tmp_path / "Report.erf"
    erf.write_bytes(b"erf")
    env = {form_run.ENV_INFOBASE: str(source), form_run.ENV_PLATFORM: str(tmp_path / "bin")}

    png_bytes = b"\x89PNG\r\n\x1a\n" + b"fake-report-png"

    def fake_runner(args):
        args.output_dir.mkdir(parents=True, exist_ok=True)
        shot = args.output_dir / "screenshot.png"
        shot.write_bytes(png_bytes)
        return {
            "ok": True,
            "status": "scenario_completed",
            "screenshot": str(shot),
            "screenshotCropped": True,
            "screenshotCrop": {"x": 100, "y": 40, "width": 900, "height": 700},
        }

    # Thin client with explicit screenshot=True must attach screenshotData so Vision QA can inspect reports.
    res = form_run.run_tool(
        {
            "path": str(erf),
            "form": "ExternalReport.Sales.Form",
            "webClient": False,
            "screenshot": True,
            "cropToForm": True,
            "inPlace": True,
            "steps": [{"action": "read_form"}],
        },
        runner=fake_runner,
        environ=env,
    )
    assert res["ok"] is True
    assert "screenshot" not in res
    assert base64.b64decode(res["screenshotData"]) == png_bytes

    # Thin client with screenshot omitted keeps backward-compatible lean payload (no screenshotData).
    res_default = form_run.run_tool(
        {
            "path": str(erf),
            "form": "ExternalReport.Sales.Form",
            "webClient": False,
            "inPlace": True,
            "steps": [{"action": "read_form"}],
        },
        runner=fake_runner,
        environ=env,
    )
    assert res_default["ok"] is True
    assert "screenshotData" not in res_default

    # Pre-launch validation rejects cropToForm=True with screenshot=False on thin client too.
    bad = form_run.run_tool(
        {
            "path": str(erf),
            "form": "ExternalReport.Sales.Form",
            "webClient": False,
            "screenshot": False,
            "cropToForm": True,
            "steps": [{"action": "read_form"}],
        },
        runner=fake_runner,
        environ=env,
    )
    assert bad["ok"] is False and bad["status"] == "invalid_input"


def test_form_run_keeps_notifications_and_enriches_early_failures_with_temp_ib_event_log(tmp_path):
    import datetime

    ib = tmp_path / "ib"
    ib.mkdir()
    (ib / "1Cv8.1CD").write_bytes(b"ib")
    erf = tmp_path / "Report.erf"
    erf.write_bytes(b"erf")
    env = {form_run.ENV_INFOBASE: str(ib), form_run.ENV_PLATFORM: str(tmp_path / "bin")}

    # 1. Passing webClient run preserves notifications in compact answer right after messages; omits when absent.
    passed = form_run.run_tool(
        {
            "path": str(erf),
            "form": "ExternalReport.Sales.Form",
            "webClient": True,
            "screenshot": False,
            "steps": [{"action": "read_form"}],
        },
        runner=lambda _args: {
            "ok": True,
            "status": "scenario_completed",
            "clientType": "web",
            "messages": ["Готово"],
            "notifications": [{"title": "Запись выполнена", "text": "Отчет сохранен"}],
            "reads": [{"step": 1, "action": "read_form", "actual": {"fields": []}}],
        },
        environ=env,
    )
    assert passed["ok"] is True
    assert passed["notifications"] == [{"title": "Запись выполнена", "text": "Отчет сохранен"}]
    pkeys = list(passed.keys())
    assert pkeys.index("messages") < pkeys.index("notifications") < pkeys.index("reads")

    # 2. Early form_open_error / client crash where runner did not collect eventLog yet:
    # run_tool extracts 1Cv8Log from the temporary infobase copy before cleanup and surfaces {(line, col)} in error!
    def crashing_runner(args):
        stamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
        comment = (
            "Ошибка при вызове метода контекста (Выполнить)\n"
            "{ВнешнийОтчет.АнализПродаж.Форма.ФормаОтчета.Форма(31)}:Макет = КомпоновщикМакета.Выполнить(Схема, Настройки);\n"
            "по причине:\n"
            "Ошибка компоновки данных\n"
            "по причине:\n"
            '{(8, 14)}: Несовместимые типы "ВЫРАЗИТЬ"\n'
            "ГДЕ ВЫРАЗИТЬ(Сумма КАК <<?>>Дата) = &Период\n"
            "[ОшибкаВоВремяВыполненияВстроенногоЯзыка]"
        ).replace('"', '""')
        folder = args.test_infobase / "1Cv8Log"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "1Cv8.lgf").write_text(
            '1CV8LOG(ver 2.0)\r\n0f1e2d3c-0000-4000-8000-000000000001\r\n\r\n'
            '{1,071523a4-516f-4fce-ba4b-0d11ab7a1893,"",1},\r\n'
            '{2,"host",1},\r\n{3,"1CV8C",1},\r\n{4,"_$PerformError$_",2},\r\n',
            encoding="utf-8",
            newline="",
        )
        (folder / "20261111220000.lgp").write_text(
            f'1CV8LOG(ver 2.0)\r\n0f1e2d3c-0000-4000-8000-000000000001\r\n\r\n'
            f'{{{stamp},N,\r\n{{0,0}},1,1,1,1,2,E,"{comment}",0,\r\n{{"U"}},"",0,0,0,1,0,\r\n{{0}}\r\n}},\r\n',
            encoding="utf-8",
            newline="",
        )
        return {
            "ok": False,
            "status": "form_open_error",
            "stage": "form_lookup",
            "webForm": {"title": "Отчет", "items": ["A | input | A | 1 | 0,0 10x10 |"] * 30},
            "interaction": {"status": "form_open_error", "stage": "form_lookup", "error": "Ошибка компоновки данных"},
        }

    failed = form_run.run_tool(
        {
            "path": str(erf),
            "form": "ExternalReport.Sales.Form",
            "webClient": False,
            "steps": [{"action": "read_form"}],
        },
        runner=crashing_runner,
        environ=env,
    )
    fkeys = list(failed.keys())
    assert fkeys[:5] == ["ok", "status", "stage", "error", "eventLogErrors"]
    assert fkeys.index("eventLogErrors") < fkeys.index("webForm") < fkeys.index("eventLog")
    assert '{(8, 14)}: Несовместимые типы "ВЫРАЗИТЬ"' in failed["error"]
    assert "{ВнешнийОтчет.АнализПродаж.Форма.ФормаОтчета.Форма(31)}" in failed["error"]
    assert failed["eventLogErrors"][0]["queryLine"] == 8
    assert failed["eventLogErrors"][0]["queryColumn"] == 14


def test_web_messages_notifications_and_answered_windows_precede_large_inventories_and_scenarios(tmp_path):
    ib = tmp_path / "ib"
    ib.mkdir()
    (ib / "1Cv8.1CD").write_bytes(b"ib")
    env = {form_run.ENV_INFOBASE: str(ib), form_run.ENV_PLATFORM: str(tmp_path / "bin")}

    huge_observed = {
        "fields": [
            {"name": f"Field{i:03d}", "title": f"Order field caption {i:03d}", "visible": True}
            for i in range(150)
        ]
    }
    huge_reads = [
        {
            "step": 3,
            "action": "read_form",
            "actual": {
                "fields": [{"name": f"Field{i:03d}", "title": f"Caption {i}", "presentation": "Value"} for i in range(150)],
                "tables": [],
                "spreadsheets": [],
                "truncated": False,
            },
        }
    ]
    huge_web_form = {
        "title": "Sales order 19 dated 10.03.2024",
        "items": [f"Field{i:03d} | input | Caption {i}: | Value {i} | 0,{i * 28} 320x28 |" for i in range(150)],
        "messages": ["Planned shipment date is earlier than order date."],
    }

    nav_link = "e1cib/data/Document.SalesOrder?ref=" + "a" * 32
    single = form_run.run_tool(
        {
            "form": "Document.SalesOrder.Form.DocumentForm",
            "navigationLink": nav_link,
            "webClient": True,
            "screenshot": False,
            "steps": [{"action": "read_form"}],
        },
        runner=lambda _args: {
            "ok": True,
            "status": "scenario_completed",
            "clientType": "web",
            "observedFields": huge_observed,
            "reads": huge_reads,
            "webForm": huge_web_form,
            "notifications": [{"title": "Warning", "text": "Shipment date precedes order date."}],
            "answeredWindows": [{"kind": "warning", "text": "Document state notice"}],
        },
        environ=env,
    )
    assert single["messages"] == ["Planned shipment date is earlier than order date."]
    skeys = list(single.keys())
    for early in ("messages", "notifications", "answeredWindows"):
        assert skeys.index(early) < skeys.index("observedFields")
        assert skeys.index(early) < skeys.index("reads")
        assert skeys.index(early) < skeys.index("webForm")
    rendered_single = json.dumps(single, ensure_ascii=False, indent=2)
    assert len(rendered_single) > 25_000
    assert rendered_single.index("Planned shipment date is earlier than order date.") < 700
    assert rendered_single.index("Shipment date precedes order date.") < 700
    assert rendered_single.index("Document state notice") < 700

    multi = form_run.run_tool(
        {
            "form": "Document.SalesOrder.Form.DocumentForm",
            "navigationLink": nav_link,
            "webClient": True,
            "screenshot": False,
            "scenarios": [
                {"name": "EarlierDate", "steps": [{"action": "read_form"}]},
            ],
        },
        runner=lambda _args: {
            "ok": True,
            "status": "scenario_completed",
            "clientType": "web",
            "summary": {"passed": 1, "failed": []},
            "scenarios": [
                {
                    "name": "EarlierDate",
                    "ok": True,
                    "status": "scenario_completed",
                    "reads": huge_reads,
                    "webForm": huge_web_form,
                    "warnings": ["Notice"],
                    "notifications": [{"title": "Warning", "text": "Shipment date precedes order date."}],
                    "answeredWindows": [{"kind": "warning", "text": "Auto-closed dialog"}],
                }
            ],
        },
        environ=env,
    )
    entry = multi["scenarios"][0]
    assert entry["messages"] == ["Planned shipment date is earlier than order date."]
    ekeys = list(entry.keys())
    assert ekeys[:3] == ["name", "ok", "status"]
    for early in ("warnings", "messages", "notifications", "answeredWindows"):
        assert ekeys.index(early) < ekeys.index("reads")
        assert ekeys.index(early) < ekeys.index("webForm")



def test_print_form_spec_normalization_and_uuid_byte_order():
    import pytest
    from edt_bridge_mcp import native_form

    assert native_form.normalize_print_form_spec(None) is None
    assert native_form.normalize_print_form_spec(True) == {}
    assert native_form.normalize_print_form_spec("true") == {}

    # 1C navigation link uses swapped byte order: R16 + M2 + M1 + L8.
    # For RFC UUID 11223344-5566-7788-99aa-bbccddeeff00, nav ref is 99aabbccddeeff007788556611223344.
    nav = "e1cib/data/Документ.РасходнаяНакладная?ref=99aabbccddeeff007788556611223344"
    spec = native_form.normalize_print_form_spec({"command": " ПечатьНакладной ", "objects": [nav]})
    assert spec["command"] == "ПечатьНакладной"
    assert spec["objects"] == [{
        "kind": "Document",
        "name": "РасходнаяНакладная",
        "uuidNav": "11223344-5566-7788-99aa-bbccddeeff00",
        "uuidStd": "99aabbcc-ddee-ff00-7788-556611223344",
        "preferStd": False,
        "link": "e1cib/data/Document.РасходнаяНакладная?ref=99aabbccddeeff007788556611223344",
    }]

    # Hyphenated RFC UUID sets preferStd=True while keeping fallback uuidNav.
    std = "e1cib/data/Document.СчетФактура?ref=11223344-5566-7788-99aa-bbccddeeff00"
    spec_std = native_form.normalize_print_form_spec({"objects": [std]})
    assert spec_std["objects"][0]["preferStd"] is True
    assert spec_std["objects"][0]["uuidStd"] == "11223344-5566-7788-99aa-bbccddeeff00"

    # Explicit empty objects list is preserved (for empty_base testing).
    assert native_form.normalize_print_form_spec({"objects": []}) == {"objects": []}

    with pytest.raises(ValueError):
        native_form.normalize_print_form_spec(False)
    with pytest.raises(ValueError):
        native_form.normalize_print_form_spec({"unknown": 1})
    with pytest.raises(ValueError):
        native_form.normalize_print_form_spec({"objects": ["e1cib/list/Document.РасходнаяНакладная"]})
    with pytest.raises(ValueError):
        native_form.normalize_print_form_spec({"objects": ["e1cib/data/InformationRegister.Цены?ref=112233445566778899aabbccddeeff00"]})


def test_form_run_accepts_print_form_single_and_multi_scenario_and_rejects_invalid(tmp_path):
    ib = tmp_path / "ib"
    ib.mkdir()
    (ib / "1Cv8.1CD").write_bytes(b"ib")
    epf = tmp_path / "PrintForm.epf"
    epf.write_bytes(b"epf")
    erf = tmp_path / "Report.erf"
    erf.write_bytes(b"erf")
    env = {form_run.ENV_INFOBASE: str(ib), form_run.ENV_PLATFORM: str(tmp_path / "bin")}

    seen = []

    def fake_runner(args):
        seen.append(args)
        return {
            "ok": True,
            "status": "scenario_completed",
            "reads": [{"step": 1, "action": "read_form", "actual": {"fields": []}}],
        }

    # 1. Single-step printForm with CommonForm.ПечатьДокументов (Russian alias also accepted).
    res = form_run.run_tool(
        {
            "path": str(epf),
            "form": "ОбщаяФорма.ПечатьДокументов",
            "printForm": {
                "command": "ПечатнаяФорма",
                "objects": ["e1cib/data/Document.РасходнаяНакладная?ref=99aabbccddeeff007788556611223344"],
            },
            "webClient": True,
            "screenshot": False,
            "steps": [{"action": "read_form"}],
        },
        runner=fake_runner,
        environ=env,
    )
    assert res["ok"] is True
    assert seen[-1].form == "ОбщаяФорма.ПечатьДокументов"
    assert seen[-1].print_form["command"] == "ПечатнаяФорма"

    # 2. Multi-document scenarios with per-scenario printForm overrides and omitted form default.
    res_multi = form_run.run_tool(
        {
            "path": str(epf),
            "printForm": {"command": "ПечатнаяФорма"},
            "webClient": True,
            "screenshot": False,
            "scenarios": [
                {
                    "name": "РасходнаяНакладная",
                    "printForm": {"objects": ["e1cib/data/Document.РасходнаяНакладная?ref=99aabbccddeeff007788556611223344"]},
                    "steps": [{"action": "read_form"}],
                },
                {
                    "name": "СчетФактура",
                    "printForm": {"objects": ["e1cib/data/Document.СчетФактура?ref=112233445566778899aabbccddeeff00"]},
                    "steps": [{"action": "read_form"}],
                },
            ],
        },
        runner=fake_runner,
        environ=env,
    )
    assert res_multi["ok"] is True
    assert seen[-1].form == "CommonForm.ПечатьДокументов"

    # 3. Refusals: .erf, wrong form, button, navigationLink.
    bad_erf = form_run.run_tool(
        {"path": str(erf), "form": "CommonForm.ПечатьДокументов", "printForm": True, "steps": [{"action": "read_form"}]},
        runner=fake_runner,
        environ=env,
    )
    assert bad_erf["ok"] is False and bad_erf["status"] == "invalid_input"

    bad_form = form_run.run_tool(
        {"path": str(epf), "form": "ExternalDataProcessor.PrintForm.Form.Форма", "printForm": True, "steps": [{"action": "read_form"}]},
        runner=fake_runner,
        environ=env,
    )
    assert bad_form["ok"] is False and bad_form["status"] == "invalid_input"

    bad_btn = form_run.run_tool(
        {"path": str(epf), "form": "CommonForm.ПечатьДокументов", "printForm": True, "button": "Печать"},
        runner=fake_runner,
        environ=env,
    )
    assert bad_btn["ok"] is False and bad_btn["status"] == "invalid_input"
