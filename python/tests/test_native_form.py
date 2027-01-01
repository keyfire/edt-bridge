import contextlib
import json
import re
import sys
import threading
import time
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import pytest

from edt_bridge_mcp import cli, native_form, native_scenario


def test_native_form_command_requires_explicit_test_base_and_scope():
    assert "test-form" in cli.COMMANDS
    parser = cli.build_parser("test-form")
    required = {action.dest for action in parser._actions if action.required}
    assert {"scope", "output_dir"} <= required
    option_dests = {action.dest for action in parser._actions}
    assert {"form", "test_infobase", "platform_bin", "web_url", "allow_external_stand", "password_env",
            "assigned_command", "form_parameters"} <= option_dests
    all_groups = [{action.dest for action in group._group_actions}
                  for group in parser._mutually_exclusive_groups]
    req_groups = [{action.dest for action in group._group_actions}
                  for group in parser._mutually_exclusive_groups if group.required]
    assert {"epf", "erf", "navigation_link"} in all_groups
    assert {"button", "scenario"} in req_groups
    scope = next(action for action in parser._actions if action.dest == "scope")
    assert set(scope.choices) == {"empty", "fixture", "application"}


def test_form_check_refuses_an_output_directory_in_the_selected_base(monkeypatch, tmp_path):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    args = _fixture_args(tmp_path)
    args.output_dir = args.test_infobase / "result"

    result = native_form.run(args)

    assert not result["ok"]
    assert result["status"] == "invalid_input"
    assert not args.output_dir.exists()


def test_missing_parents_of_the_output_directory_are_created(monkeypatch, tmp_path):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    started = []
    monkeypatch.setattr(native_form, "_native_check",
                        lambda args, base, external, output, report: started.append(output))
    args = _fixture_args(tmp_path)
    args.output_dir = tmp_path / "job-41" / "checks" / "order-form"

    report = native_form.run(args)

    assert started == [args.output_dir.resolve()], report
    assert (args.output_dir / "result.json").is_file()


def test_output_directory_that_exists_is_still_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    monkeypatch.setattr(native_form, "_native_check",
                        lambda *args: pytest.fail("an existing output directory must be refused first"))
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()

    report = native_form.run(args)

    assert (report["status"], report["stage"]) == ("invalid_input", "validation")
    assert list(args.output_dir.iterdir()) == []


def test_parent_that_cannot_be_created_is_named_in_the_refusal(monkeypatch, tmp_path):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    monkeypatch.setattr(native_form, "_native_check",
                        lambda *args: pytest.fail("the check must not start without its output directory"))
    blocker = tmp_path / "results.txt"
    blocker.write_text("a file where a directory is expected", encoding="utf-8")
    args = _fixture_args(tmp_path)
    args.output_dir = blocker / "order-form"

    report = native_form.run(args)

    assert (report["status"], report["stage"]) == ("io_error", "validation")
    assert "parent directory of --output-dir" in report["error"]
    assert str(blocker) in report["error"]


def test_empty_button_selector_is_rejected_before_starting_a_client(monkeypatch, tmp_path):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    args = _fixture_args(tmp_path)
    args.button = ""

    result = native_form.run(args)

    assert result["status"] == "invalid_input"
    assert not args.output_dir.exists()


@pytest.mark.parametrize("title", ["Order 7 dated *", "Order ? dated 25.09.2026", "Delete the item?"])
def test_form_title_may_carry_wildcards(monkeypatch, tmp_path, title):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    args = _fixture_args(tmp_path)
    args.form_title = title

    native_form._validated_paths(args)


@pytest.mark.parametrize(("option", "value"), [
    ("form_title", "*"), ("form_title", " ?* "), ("form_title", ""), ("button", "Che*"), ("button", "Check?"),
])
def test_wildcard_only_title_and_wildcard_button_are_rejected(monkeypatch, tmp_path, option, value):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    args = _fixture_args(tmp_path)
    setattr(args, option, value)

    result = native_form.run(args)

    assert result["status"] == "invalid_input"
    assert not args.output_dir.exists()


@pytest.mark.parametrize(("answer", "status"), [
    ({"status": "command_completed", "stage": "after_observation", "clickAttempted": True,
      "clickReturned": True, "messages": ["Done"], "observedTitle": "Order 7 dated 9/25/2026"},
     "command_completed"),
    ({"status": "form_not_found", "stage": "form_lookup", "observedForms": ["Document.Order.Form.Main"],
      "observedTitles": ["Order 8 dated 25.09.2026"]}, "form_not_found"),
    ({"status": "ambiguous_form", "stage": "form_lookup"}, "ambiguous_form"),
])
def test_title_pattern_reaches_the_test_manager_unchanged(monkeypatch, tmp_path, answer, status):
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args.form_title = "Order 7 dated *"
    args.expect_message = "Done"
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    monkeypatch.setattr(native_form, "_owns_listener", lambda *args: True)
    monkeypatch.setattr(native_form, "_capture", lambda *args: {"screenshot": "screenshot.png"})
    requests = []

    def spawn(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C")))
                                 .read_text(encoding="utf-8"))
            requests.append(request)
            Path(request["result"]).write_text(json.dumps(answer), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    report = native_form._run_session(args, args.test_infobase, args.epf, args.output_dir,
                                      tmp_path / "session", tmp_path / "manager", {},
                                      ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 5, None)

    assert [request["formTitle"] for request in requests] == ["Order 7 dated *"]
    assert report["status"] == status
    assert report["ok"] is (status == "command_completed")
    assert report["interaction"] == answer


def test_early_client_exit_preserves_process_diagnostics(monkeypatch, tmp_path):
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    monkeypatch.setattr(native_form, "_owns_listener", lambda *args: False)
    monkeypatch.setattr(native_form, "_capture", lambda *args: {"screenshotError": "Display unavailable."})

    def spawn(_stack, argv, env, log):
        log.write_text("Unable to initialize GTK+ or connect to the windowing system.", encoding="utf-8")
        return SimpleNamespace(poll=lambda: 255)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    result = native_form._run_session(args, args.test_infobase, args.epf, args.output_dir,
                                      tmp_path / "session", tmp_path / "manager", {},
                                      ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 5, None)
    assert result["status"] == "startup_failed"
    assert not result["ok"]
    assert result["clientExitCode"] == 255
    assert "Unable to initialize GTK+" in result["clientProcessLog"]
    assert result["cleanupComplete"] is True
    # The error itself says why, not only the logs next to it.
    assert "Unable to initialize GTK+" in result["error"]


_DEAD_DISPLAY_LOG = """_XSERVTransSocketUNIXCreateListener: ...SocketCreateListener() failed
_XSERVTransMakeAllCOTSServerListeners: server already running
_XSERVTransmkdir: Owner of /tmp/.X11-unix should be set to root
(EE)
Fatal server error:
(EE) Cannot write display number to fd 4
(EE)
"""


def test_a_display_that_died_is_named_by_its_fatal_error(tmp_path):
    log = tmp_path / "xvfb.log"
    log.write_text(_DEAD_DISPLAY_LOG, encoding="utf-8")
    assert native_form._display_failure(log) == "Cannot write display number to fd 4"
    log.write_text("_XSERVTransmkdir: Owner of /tmp/.X11-unix should be set to root\n", encoding="utf-8")
    assert native_form._display_failure(log) is None
    assert native_form._display_failure(tmp_path / "missing.log") is None


def test_a_client_whose_display_died_says_so(monkeypatch, tmp_path):
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()

    def display(stack, xvfb, root, deadline):
        root.mkdir(parents=True)
        (root / "xvfb.log").write_text(_DEAD_DISPLAY_LOG, encoding="utf-8")
        return {}

    monkeypatch.setattr(native_form, "_display", display)
    monkeypatch.setattr(native_form, "_owns_listener", lambda *args: False)
    monkeypatch.setattr(native_form, "_capture", lambda *args: {"screenshotError": "Display unavailable."})

    def spawn(_stack, argv, env, log):
        log.write_text("Unable to initialize GTK+ or connect to the windowing system.", encoding="utf-8")
        return SimpleNamespace(poll=lambda: 255)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    result = native_form._run_session(args, args.test_infobase, args.epf, args.output_dir,
                                      tmp_path / "session", tmp_path / "manager", {},
                                      ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 5, None)
    assert result["status"] == "startup_failed"
    assert "virtual display" in result["error"] and "Cannot write display number" in result["error"]


@pytest.mark.parametrize(
    ("first_result", "listener_still_owned", "response_time", "timeout", "expected_status", "attempts"),
    [
        ({"status": "driver_failed", "stage": "connect",
          "error": "Cannot find a test client with matching version and ID."}, True, 0, 5, "command_completed", 2),
        ({"status": "driver_failed", "stage": "connect",
          "error": "Cannot find a test client with matching version and ID."}, True, 35, 60, "command_completed", 2),
        ({"status": "driver_failed", "stage": "connect",
          "error": "Cannot find a test client with matching version and ID."}, True, 35, 36, "timeout", 1),
        ({"status": "driver_failed", "stage": "connect",
          "error": "Cannot find a test client with matching version and ID."}, False, 0, 5, "driver_failed", 1),
        ({"status": "driver_failed", "stage": "connect", "error": "Access denied."},
         True, 0, 60, "access_denied", 1),
        ({"status": "driver_failed", "stage": "connect", "error": "License not found."},
         True, 0, 60, "license_unavailable", 1),
        ({"status": "command_error", "stage": "click", "error": "Command failed."}, True, 60, 60, "command_error", 1),
    ],
)
def test_retries_connection_without_repeating_form_actions(
        monkeypatch, tmp_path, first_result, listener_still_owned, response_time, timeout, expected_status, attempts):
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args.expect_message = "Done"
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    listener_states = iter((True, listener_still_owned))
    monkeypatch.setattr(native_form, "_owns_listener", lambda *args: next(listener_states))
    monkeypatch.setattr(native_form, "_capture", lambda *args: {"screenshot": "screenshot.png"})
    now = 100.0

    def advance(seconds):
        nonlocal now
        now += seconds

    monkeypatch.setattr(native_form, "time", SimpleNamespace(monotonic=lambda: now, sleep=advance))
    responses = iter(((first_result, response_time), ({
        "status": "command_completed", "stage": "after_observation",
        "clickAttempted": True, "clickReturned": True, "messages": ["Done"],
    }, 0)))

    def spawn(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            request = Path(next(arg[2:] for arg in argv if arg.startswith("/C")))
            result = Path(json.loads(request.read_text(encoding="utf-8"))["result"])
            assert not result.exists()
            response, elapsed = next(responses)
            advance(elapsed)
            result.write_text(json.dumps(response), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    report = native_form._run_session(args, args.test_infobase, args.epf, args.output_dir,
                                      tmp_path / "session", tmp_path / "manager", {},
                                      ["1cv8", "ENTERPRISE"], "Xvfb", now + timeout, None)

    assert report["status"] == expected_status
    assert report["ok"] is (expected_status == "command_completed")
    assert report["connectAttempts"] == attempts
    # A failed Connect is kept apart with its seconds, so it does not read as a slow manager start.
    retried = first_result["stage"] == "connect" and expected_status not in ("access_denied", "license_unavailable")
    if retried:
        assert report["failedConnects"]["count"] == 1
        assert report["failedConnects"]["seconds"] == response_time
        assert "matching version" in report["failedConnects"]["lastError"]
        assert report["timings"].get("connectRetries", 0) == response_time
    else:
        assert "failedConnects" not in report and "connectRetries" not in report["timings"]
    if expected_status == "timeout":
        assert report["interaction"] == first_result
        assert now == 100 + timeout
    assert report["cleanupComplete"] is True


@pytest.mark.skipif(sys.platform != "linux", reason="POSIX process groups and Linux socket ownership")
def test_client_readiness_timeout_reaps_the_owned_process(tmp_path):
    port = native_form._free_port()
    with contextlib.ExitStack() as processes:
        client = native_form._spawn(
            processes, [sys.executable, "-B", "-c", "import time; time.sleep(30)"],
            None, tmp_path / "client.log",
        )
        with pytest.raises(native_form._CheckError) as timeout:
            native_form._wait_for_client(client, port, time.monotonic() + 0.2)
        assert timeout.value.status == "timeout"
        assert client.poll() is None
    assert client.poll() is not None


_SLOW_XVFB = '''#!/usr/bin/env python3
"""Writes its display number the way Xvfb does: the digits, then the newline in a second write."""
import os, sys, time
fd = int(sys.argv[sys.argv.index("-displayfd") + 1])
os.write(fd, b"7")
time.sleep(0.3)
try:
    os.write(fd, b"\\n")
    outcome = "written"
except OSError as error:  # Xvfb dies here: "Cannot write display number to fd N"
    outcome = type(error).__name__
with open(sys.argv[0] + ".partial", "w") as stream:
    stream.write(outcome)
os.replace(sys.argv[0] + ".partial", sys.argv[0] + ".outcome")  # the test never sees it half written
'''


@pytest.mark.skipif(sys.platform != "linux", reason="a display started with -displayfd on a POSIX pipe")
def test_the_display_waits_for_the_whole_number_before_it_closes_the_pipe(tmp_path):
    """Xvfb writes the number and the newline apart. Reading the digits and closing the pipe at once made
    the second write fail, and Xvfb died right after the check took its number (EDT-TEST-17)."""
    xvfb = tmp_path / "slow-xvfb"
    xvfb.write_text(_SLOW_XVFB, encoding="utf-8")
    xvfb.chmod(0o755)
    with contextlib.ExitStack() as processes:
        env = native_form._display(processes, str(xvfb), tmp_path / "display", time.monotonic() + 10)
        assert env["DISPLAY"] == ":7"
        outcome = Path(str(xvfb) + ".outcome")
        for _ in range(50):
            if outcome.exists():
                break
            time.sleep(0.1)
        assert outcome.read_text() == "written"


def _fixture_args(tmp_path):
    platform = tmp_path / "platform"
    platform.mkdir()
    for program in ("1cv8", "ibcmd"):
        (platform / program).touch()
    # The client opens the external object without the unsafe action warning in this base.
    (platform / "conf").mkdir()
    (platform / "conf" / "conf.cfg").write_text("DisableUnsafeActionProtection=.*test-infobase.*\n",
                                                encoding="utf-8")
    base = tmp_path / "test-infobase"
    base.mkdir()
    (base / "1Cv8.1CD").touch()
    epf = tmp_path / "sample.epf"
    epf.touch()
    return cli.build_parser("test-form").parse_args([
        "--platform-bin", str(platform),
        "--test-infobase", str(base), "--scope", "empty", "--epf", str(epf),
        "--form", "ExternalDataProcessor.Sample.Form.Main", "--form-title", "Sample",
        "--button", "Check", "--output-dir", str(tmp_path / "result"),
    ])


def _substitute_metadata_export(monkeypatch, *, default_form=None, refusal=None):
    # Only the native processes are replaced. The Python runner still reads their
    # exported files and produces its report through the normal entry point.
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    monkeypatch.setattr(native_form.shutil, "which", lambda name: name)
    monkeypatch.setattr(native_form, "_display", lambda *args: {})

    def spawn(_stack, argv, _env, log):
        if Path(argv[0]).name == "ibcmd" and "export" in argv:
            if refusal:
                log.write_text(refusal, encoding="utf-8", newline="")
                return SimpleNamespace(wait=lambda timeout: 1)
            property_xml = f"<DefaultForm>{default_form}</DefaultForm>" if default_form else ""
            Path(argv[-1] + ".xml").write_text(
                "<MetaDataObject>"
                f"<ExternalDataProcessor><Properties>{property_xml}</Properties>"
                "</ExternalDataProcessor></MetaDataObject>", encoding="utf-8", newline="",
            )
            return SimpleNamespace(wait=lambda timeout: 0)
        if Path(argv[0]).name == "ibcmd":
            directory = Path(next(arg.split("=", 1)[1] for arg in argv if arg.startswith("--db-path=")))
            directory.mkdir()
            (directory / "1Cv8.1CD").touch()
            return SimpleNamespace(wait=lambda timeout: 0)
        if "/DumpExternalDataProcessorOrReportToFiles" in argv:
            if refusal:
                Path(argv[argv.index("/Out") + 1]).write_text(refusal, encoding="utf-8", newline="")
                return SimpleNamespace(wait=lambda timeout: 1)
            xml = Path(argv[argv.index("/DumpExternalDataProcessorOrReportToFiles") + 1])
            property_xml = f"<DefaultForm>{default_form}</DefaultForm>" if default_form else ""
            xml.write_text(
                '<MetaDataObject xmlns="http://v8.1c.ru/8.3/MDClasses">'
                f"<ExternalDataProcessor><Properties>{property_xml}</Properties>"
                "</ExternalDataProcessor></MetaDataObject>", encoding="utf-8", newline="",
            )
            return SimpleNamespace(wait=lambda timeout: 0)
        pytest.fail(f"Metadata rejection must happen before another platform process starts: {argv[1]}")

    monkeypatch.setattr(native_form, "_spawn", spawn)


@pytest.mark.parametrize("default_form", [None, "ExternalDataProcessor.Sample.Form.Other"])
def test_preflight_rejects_absent_or_mismatched_default_form(monkeypatch, tmp_path, default_form):
    _substitute_metadata_export(monkeypatch, default_form=default_form)

    report = native_form.run(_fixture_args(tmp_path))

    assert report["status"] == "form_not_default"
    assert report["stage"] == "target_metadata"
    assert report["defaultForm"] == (default_form or "")
    assert report["ok"] is False


@pytest.mark.parametrize("refusal", ["Access denied", "Нарушение прав доступа"])
def test_native_platform_refusal_is_reported_as_access_denied(monkeypatch, tmp_path, refusal):
    _substitute_metadata_export(monkeypatch, refusal=refusal)

    report = native_form.run(_fixture_args(tmp_path))

    assert report["status"] == "access_denied"
    assert report["designerLog"] == refusal
    assert report["setupLog"] == refusal
    assert report["targetMetadata"]["source"] == "designer"
    assert report["ok"] is False


def test_os_permission_error_is_reported_as_access_denied(monkeypatch, tmp_path):
    class UnreadablePath:
        def resolve(self):
            raise PermissionError("Test EPF cannot be read.")

    monkeypatch.setattr(native_form.sys, "platform", "linux")
    args = _fixture_args(tmp_path)
    args.epf = UnreadablePath()

    report = native_form.run(args)

    assert report["status"] == "access_denied"
    assert report["error"] == "Test EPF cannot be read."
    assert not args.output_dir.exists()


def test_failed_reopen_does_not_reuse_the_previous_phase_evidence(monkeypatch, tmp_path):
    monkeypatch.setattr(native_form.shutil, "which", lambda name: name)
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args._scenario = {
        "version": 1,
        "steps": [{"action": "assert_field", "field": "Date", "equals": "07.11.2026"}],
        "reopen": [{"action": "assert_field", "field": "Date", "equals": "07.11.2026"}],
    }

    def spawn(_stack, argv, _env, _log):
        if Path(argv[0]).name == "ibcmd" and "export" in argv:
            Path(argv[-1] + ".xml").write_text("<MetaDataObject><ExternalDataProcessor><Properties>"
                                               f"<DefaultForm>{args.form}</DefaultForm>"
                                               "</Properties></ExternalDataProcessor></MetaDataObject>",
                                               encoding="utf-8")
        elif Path(argv[0]).name == "ibcmd":
            directory = Path(next(x.split("=", 1)[1] for x in argv if x.startswith("--db-path=")))
            directory.mkdir()
            (directory / "1Cv8.1CD").touch()
        elif "/DumpConfigToFiles" in argv:
            (Path(argv[argv.index("/DumpConfigToFiles") + 1]) / "Configuration.xml").touch()
        else:
            assert "/LoadConfigFromFiles" in argv or "/UpdateDBCfg" in argv
        return SimpleNamespace(wait=lambda timeout: 0)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    phases = iter([
        {"ok": True, "status": "scenario_completed", "stage": "form_interaction",
         "screenshot": "first-phase.png", "interaction": {"observations": ["first"]},
         "assertions": [{"ok": True}], "cleanupComplete": True},
        {"ok": False, "status": "startup_failed", "stage": "client_startup", "cleanupComplete": True},
    ])
    monkeypatch.setattr(native_form, "_run_session", lambda *args: next(phases))
    report = {"ok": False}

    native_form._native_check(args, args.test_infobase, args.epf, args.output_dir, report)

    assert report["status"] == "startup_failed"
    assert report["phase"] == "reopen"
    assert "screenshot" not in report
    assert "interaction" not in report
    assert "assertions" not in report
    assert report["phases"][0]["screenshot"] == "first-phase.png"
    assert report["cleanupComplete"] is True


def _manager_setup(monkeypatch, tmp_path, exports):
    """A check whose designer answers each export of the manager configuration from `exports`:
    None exports it, a text is what the failing designer prints before it exits with 255."""
    monkeypatch.setattr(native_form.shutil, "which", lambda name: name)
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    managers = []

    def spawn(_stack, argv, _env, log):
        if Path(argv[0]).name == "ibcmd" and "export" in argv:
            Path(argv[-1] + ".xml").write_text("<MetaDataObject><ExternalDataProcessor><Properties>"
                                               f"<DefaultForm>{args.form}</DefaultForm>"
                                               "</Properties></ExternalDataProcessor></MetaDataObject>",
                                               encoding="utf-8")
        elif Path(argv[0]).name == "ibcmd":
            directory = Path(next(x.split("=", 1)[1] for x in argv if x.startswith("--db-path=")))
            directory.mkdir()
            (directory / "1Cv8.1CD").touch()
            managers.append(directory)
        elif "/DumpExternalDataProcessorOrReportToFiles" in argv:
            xml = Path(argv[argv.index("/DumpExternalDataProcessorOrReportToFiles") + 1])
            xml.write_text("<MetaDataObject><ExternalDataProcessor><Properties>"
                           f"<DefaultForm>{args.form}</DefaultForm>"
                           "</Properties></ExternalDataProcessor></MetaDataObject>", encoding="utf-8")
        elif "/DumpConfigToFiles" in argv:
            output = exports.pop(0)
            if output is not None:
                log.write_text(output, encoding="utf-8")
                return SimpleNamespace(wait=lambda timeout: 255)
            (Path(argv[argv.index("/DumpConfigToFiles") + 1]) / "Configuration.xml").touch()
        return SimpleNamespace(wait=lambda timeout: 0)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    sessions = []

    def session(*session_args):
        sessions.append(session_args[5])
        return {"ok": True, "status": "command_completed", "screenshot": "screenshot.png", "cleanupComplete": True}

    monkeypatch.setattr(native_form, "_run_session", session)
    return args, managers, sessions


def test_a_failed_manager_setup_is_retried_once_in_a_clean_directory(monkeypatch, tmp_path):
    args, managers, sessions = _manager_setup(monkeypatch, tmp_path, ["Unable to connect to the display", None])
    report = {"ok": False}

    native_form._native_check(args, args.test_infobase, args.epf, args.output_dir, report)

    assert report["ok"] is True
    assert [retry["stage"] for retry in report["setupRetries"]] == ["manager_setup"]
    retry = report["setupRetries"][0]
    assert "exit code 255" in retry["error"] and "Unable to connect to the display" in retry["error"]
    assert retry["designerProcessLog"] == "Unable to connect to the display"
    assert managers[0].parent != managers[1].parent
    assert sessions == [managers[1]]


def test_a_setup_retry_after_the_display_died_gets_a_new_display(monkeypatch, tmp_path):
    """A display that stopped fails every designer after it: the retry has to start a new one (EDT-TEST-17)."""
    args, managers, sessions = _manager_setup(monkeypatch, tmp_path, [
        "*** Unable to initialize GTK+ or connect to the windowing system. Is DISPLAY set properly?", None])
    displays = []

    def display(stack, xvfb, root, deadline):
        root.mkdir(parents=True)
        # The first display dies before the designer reaches it; the next one is healthy.
        (root / "xvfb.log").write_text(_DEAD_DISPLAY_LOG if not displays else "", encoding="utf-8")
        displays.append(root.name)
        return {"DISPLAY": f":{len(displays)}"}

    monkeypatch.setattr(native_form, "_display", display)
    report = {"ok": False}

    native_form._native_check(args, args.test_infobase, args.epf, args.output_dir, report)

    assert report["ok"] is True
    assert displays == ["manager-display", "manager-display-2"]
    retry = report["setupRetries"][0]
    assert "Cannot write display number" in retry["managerDisplayLog"]
    assert sessions == [managers[1]]


def test_a_manager_setup_that_fails_twice_names_what_the_designer_wrote(monkeypatch, tmp_path):
    args, _, sessions = _manager_setup(monkeypatch, tmp_path, ["The infobase is damaged", "The infobase is damaged"])
    report = {"ok": False}

    native_form._native_check(args, args.test_infobase, args.epf, args.output_dir, report)

    assert report["status"] == "setup_failed"
    assert report["stage"] == "manager_setup"
    assert report["error"].startswith("Could not export the empty manager configuration (exit code 255).")
    assert "designerProcessLog: The infobase is damaged" in report["error"]
    assert report["designerProcessLog"] == "The infobase is damaged"
    assert len(report["setupRetries"]) == 1
    assert sessions == []


def test_a_license_refusal_in_the_manager_setup_is_not_retried(monkeypatch, tmp_path):
    args, managers, _ = _manager_setup(monkeypatch, tmp_path, ["Не обнаружено свободной лицензии!", None])
    report = {"ok": False}

    native_form._native_check(args, args.test_infobase, args.epf, args.output_dir, report)

    assert report["status"] == "license_unavailable"
    assert "setupRetries" not in report
    assert len(managers) == 1


def test_the_check_runs_in_a_worker_thread(monkeypatch, tmp_path):
    # The MCP wrapper serves a tool call in a worker thread, and Python installs signal handlers
    # in the main thread only.
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    started = []
    monkeypatch.setattr(native_form, "_native_check",
                        lambda args, base, external, output, report: started.append(base))
    reports = []
    worker = threading.Thread(target=lambda: reports.append(native_form.run(_fixture_args(tmp_path))))
    worker.start()
    worker.join(30)

    assert not worker.is_alive()
    assert started, reports
    assert reports and reports[0]["eventLog"] == {"read": True, "errors": []}


# -- the client environment: conf.cfg of the platform ---------------------------------------------


def _environment_args(tmp_path, conf=None, *, root_conf=None, user=None, link=False):
    installation = tmp_path / "opt" / "1cv8"
    platform = installation / "x86_64" / "8.3.27.1859"
    platform.mkdir(parents=True)
    for location, text in ((platform / "conf", conf), (installation / "conf", root_conf)):
        if text is not None:
            location.mkdir(parents=True, exist_ok=True)
            (location / "conf.cfg").write_text(text, encoding="utf-8")
    base = tmp_path / "srv" / "tests" / "orders-base"
    base.mkdir(parents=True)
    args = SimpleNamespace(user=user)
    return args, platform, base, None if link else tmp_path / "sample.epf"


def test_a_platform_without_the_setting_is_refused_with_its_name_and_a_pattern(tmp_path):
    args, platform, base, external = _environment_args(tmp_path, "SystemLanguage=RU\n")
    report = {}

    with pytest.raises(native_form._CheckError) as refusal:
        native_form._require_client_environment(args, platform, base, external, report)

    assert refusal.value.status == "client_environment"
    message = str(refusal.value)
    assert "DisableUnsafeActionProtection" in message
    assert f"in {platform / 'conf' / 'conf.cfg'}" in message
    assert native_form._posix_bre(native_form._suggested_pattern(base)).fullmatch(f'File="{base}";')
    environment = report["clientEnvironment"]
    assert environment["unsafeActionProtection"]["disabledForTestInfobase"] is False
    assert environment["systemLanguage"] == {"setting": "SystemLanguage", "value": "RU",
                                             "source": str(platform / "conf" / "conf.cfg")}


def test_patterns_that_match_nothing_warn_and_name_the_file_that_holds_them(tmp_path):
    args, platform, base, external = _environment_args(
        tmp_path, "SystemLanguage=RU\n", root_conf="DisableUnsafeActionProtection=stage_only_[0-9]x\n")
    report = {}

    native_form._require_client_environment(args, platform, base, external, report)

    protection = report["clientEnvironment"]["unsafeActionProtection"]
    assert protection["disabledForTestInfobase"] is False
    assert f"in {platform.parents[1] / 'conf' / 'conf.cfg'}, or sign in" in protection["warning"]


def test_conf_location_of_the_version_is_read(tmp_path):
    shared = tmp_path / "etc" / "1c"
    shared.mkdir(parents=True)
    (shared / "conf.cfg").write_text("DisableUnsafeActionProtection=.*orders-base.*\n", encoding="utf-8")
    args, platform, base, external = _environment_args(tmp_path, f"ConfLocation={shared}\n")
    report = {}

    native_form._require_client_environment(args, platform, base, external, report)

    protection = report["clientEnvironment"]["unsafeActionProtection"]
    assert protection["disabledForTestInfobase"] is True
    assert protection["source"] == str(shared / "conf.cfg")


def test_no_conf_file_at_all_names_where_it_was_looked_for(tmp_path):
    args, platform, base, external = _environment_args(tmp_path)

    with pytest.raises(native_form._CheckError) as refusal:
        native_form._require_client_environment(args, platform, base, external, {})

    assert f"no conf.cfg in {platform / 'conf'}" in str(refusal.value)


@pytest.mark.parametrize("conf, root_conf", [
    # Separator-agnostic patterns: the tests also run on Windows, the check itself on Linux.
    ("DisableUnsafeActionProtection=.*srv.tests.orders-base.*\n", None),
    ("SystemLanguage=System\n", r"DisableUnsafeActionProtection=stage_.*;.*orders-\(base\|copy\).*;" + "\n"),
    ("disableunsafeactionprotection = .*orders-base.*\n", None),
])
def test_a_pattern_of_the_version_or_the_installation_conf_lets_the_check_run(tmp_path, conf, root_conf):
    args, platform, base, external = _environment_args(tmp_path, conf, root_conf=root_conf)
    report = {}

    native_form._require_client_environment(args, platform, base, external, report)

    protection = report["clientEnvironment"]["unsafeActionProtection"]
    assert protection["disabledForTestInfobase"] is True
    assert protection["matchedPattern"]


def test_a_pattern_must_match_the_whole_connection_string(tmp_path):
    # Measured with the platform: a bare path left the security warning, the same path inside .* did not.
    bare = native_form._bre_literal(str(tmp_path / "srv" / "tests" / "orders-base"))
    args, platform, base, external = _environment_args(tmp_path, "DisableUnsafeActionProtection=" + bare + "\n")
    report = {}

    native_form._require_client_environment(args, platform, base, external, report)

    protection = report["clientEnvironment"]["unsafeActionProtection"]
    assert protection["disabledForTestInfobase"] is False
    assert native_form._suggested_pattern(base) in protection["warning"]


def test_the_version_conf_wins_over_the_installation_conf(tmp_path):
    args, platform, base, external = _environment_args(
        tmp_path, "DisableUnsafeActionProtection=stage_only_[0-9]x\n",
        root_conf="DisableUnsafeActionProtection=.*orders-base.*\n")
    report = {}

    native_form._require_client_environment(args, platform, base, external, report)

    protection = report["clientEnvironment"]["unsafeActionProtection"]
    assert protection["source"] == str(platform / "conf" / "conf.cfg")
    assert protection["disabledForTestInfobase"] is False


def test_basic_expression_operators_are_escaped_and_plain_characters_stay_plain():
    assert native_form._posix_bre(r"base-\(a\|b\)").search('File="/x/base-b";')
    assert not native_form._posix_bre(r"base-(a|b)").search('File="/x/base-b";')
    assert native_form._posix_bre(r"c++").search('File="/x/c++";')
    assert native_form._posix_bre(r"a\{2\}").search("aa")


def test_a_user_or_a_configuration_form_is_not_refused(tmp_path):
    args, platform, base, external = _environment_args(tmp_path, "", user="Tester")
    report = {}
    native_form._require_client_environment(args, platform, base, external, report)
    assert "Tester" in report["clientEnvironment"]["unsafeActionProtection"]["note"]

    args, platform, base, external = _environment_args(tmp_path / "link", "", link=True)
    report = {}
    native_form._require_client_environment(args, platform, base, external, report)
    assert report["clientEnvironment"]["unsafeActionProtection"]["disabledForTestInfobase"] is False


def test_the_copy_of_edt_test_form_gets_a_pattern_for_every_copy(tmp_path):
    # The check runs on Linux, so the copy has a POSIX path.
    base = PurePosixPath("/tmp/edt-bridge-form-run-k2x9/infobase")
    pattern = native_form._suggested_pattern(base)
    assert pattern == ".*/edt-bridge-form-run-.*"
    assert native_form._posix_bre(pattern).search('File="/tmp/edt-bridge-form-run-77aa/infobase";')


def test_the_refusal_comes_before_any_platform_process(monkeypatch, tmp_path):
    _substitute_metadata_export(monkeypatch)
    monkeypatch.setattr(native_form, "_spawn", lambda *args: pytest.fail("no process may start"))
    args = _fixture_args(tmp_path)
    (args.platform_bin / "conf" / "conf.cfg").unlink()

    report = native_form.run(args)

    assert (report["status"], report["stage"]) == ("client_environment", "client_environment")
    assert "clientEnvironment" in report
    assert (args.output_dir / "result.json").is_file()


def test_a_selector_that_missed_brings_the_fields_of_the_open_form(monkeypatch, tmp_path):
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    monkeypatch.setattr(native_form, "_owns_listener", lambda *args: True)
    monkeypatch.setattr(native_form, "_capture", lambda *args: {"screenshot": "screenshot.png"})
    observed = {"total": 2, "fields": [
        {"name": "КомпоновщикНастроекПользовательскиеНастройкиЭлемент0ДатаНачала", "title": "Период",
         "kind": "Поле ввода", "visible": True, "enabled": True},
        {"name": "Период1ДатаНачала", "title": "", "kind": "Поле ввода", "visible": False, "enabled": True}]}
    requests = []

    def spawn(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            requests.append(request)
            Path(request["result"]).write_text(json.dumps({
                "status": "scenario_error", "stage": "input", "step": 1, "observations": [],
                "error": "The field selector must match exactly one field.", "observedFields": observed},
                ensure_ascii=False), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    steps = [{"action": "input", "field": "ПериодДатаНачала", "text": "01.01.2026"}, {"action": "read_form"}]
    report = native_form._run_session(args, args.test_infobase, args.epf, args.output_dir,
                                      tmp_path / "session", tmp_path / "manager", {},
                                      ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, steps)

    assert requests[0]["maxListed"] == native_scenario.MAX_LISTED
    assert report["status"] == "scenario_error"
    assert report["observedFields"] == observed


@pytest.mark.parametrize("expect_warning, dialog", [
    ({}, {"kind": "warning", "formName": "MessageBox", "text": "Check the shipment date", "buttons": ["OK"]}),
    ({"expect_warning": "Check the shipment date"},
     {"kind": "question", "formName": "MessageBox", "text": "Check the shipment date", "buttons": ["Yes", "No"]}),
])
def test_an_unexpected_window_is_reported_with_its_text(monkeypatch, tmp_path, expect_warning, dialog):
    """A window over the form stops the scenario even if its text matches the expected warning."""
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    monkeypatch.setattr(native_form, "_owns_listener", lambda *args: True)
    monkeypatch.setattr(native_form, "_capture", lambda *args: {"screenshot": "screenshot.png"})

    def spawn(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            Path(request["result"]).write_text(json.dumps({
                "status": "unexpected_dialog", "stage": "click", "step": 1, "observations": [], "dialog": dialog},
                ensure_ascii=False), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    steps = [{"action": "click", "button": "Save", **expect_warning}, {"action": "read_form"}]
    report = native_form._run_session(args, args.test_infobase, args.epf, args.output_dir,
                                      tmp_path / "session", tmp_path / "manager", {},
                                      ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, steps)

    assert report["status"] == "unexpected_dialog"
    assert report["dialog"] == dialog
    assert not report["ok"]


@pytest.mark.parametrize("refusal", ["Не обнаружено свободной лицензии!", "There are no free licenses!",
                                     "1C:Enterprise server did not detect any free license!"])
def test_a_taken_network_license_is_reported_as_unavailable(monkeypatch, tmp_path, refusal):
    # Seen on a shared network key: Designer wrote this and exited, and the run said setup_failed,
    # so nothing retried it.
    _substitute_metadata_export(monkeypatch, refusal=refusal)

    report = native_form.run(_fixture_args(tmp_path))

    assert report["status"] == "license_unavailable"
    assert report["designerLog"] == refusal


# EDT-TEST-20: named scenarios in one start of the client.
_NAMED = [{"name": "Empty period", "steps": [{"action": "read_form"}]},
          {"name": "Two companies", "steps": [{"action": "assert_field", "field": "Company", "equals": "Two"}]}]
_EMPTY = {"fields": [], "tables": [], "spreadsheets": [], "truncated": False}


def _scenario_session(monkeypatch, tmp_path, answer, *, progress=None):
    """A session whose test manager answers `answer` (None: it exits after writing `progress`)."""
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args._launcher_form = "ExternalDataProcessor.EdtBridgeFormLauncher.Form.Main"
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    monkeypatch.setattr(native_form, "_owns_listener", lambda *args: True)
    monkeypatch.setattr(native_form, "_capture", lambda *args: {"screenshot": "screenshot.png"})
    requests = []

    def spawn(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            requests.append(request)
            if answer is None:
                Path(request["progress"]).write_text(json.dumps(progress), encoding="utf-8")
                return SimpleNamespace(poll=lambda: 1)
            Path(request["result"]).write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    report = native_form._run_session(args, args.test_infobase, args.epf, args.output_dir,
                                      tmp_path / "session", tmp_path / "manager", {},
                                      ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, None,
                                      scenarios=_NAMED)
    return report, requests


def test_named_scenarios_go_to_one_manager_with_the_launcher_that_reopens_the_form(monkeypatch, tmp_path):
    answer = {"status": "scenarios_observed", "stage": "scenarios", "scenarios": [
        {"name": "Empty period", "status": "scenario_observed", "finished": True,
         "observations": [{"action": "read_form", "actual": _EMPTY}]},
        {"name": "Two companies", "status": "scenario_observed", "finished": True,
         "observations": [{"action": "assert_field", "actual": "One"}]}],
        "timingMarks": [{"name": "connect", "at": 0}, {"name": "formLookup", "at": 500},
                        {"name": "step", "at": 1000, "step": 1, "action": "read_form", "scenario": 1},
                        {"name": "reopen", "at": 1500, "scenario": 2},
                        {"name": "step", "at": 3500, "step": 1, "action": "assert_field", "scenario": 2},
                        {"name": "end", "at": 3700}]}

    report, requests = _scenario_session(monkeypatch, tmp_path, answer)

    request, = requests
    assert request["scenarios"] == _NAMED and "steps" not in request
    assert request["launcherForm"] == "ExternalDataProcessor.EdtBridgeFormLauncher.Form.Main"
    assert request["reopenButton"] == "EdtBridgeReopen"
    assert report["ok"] is False and report["status"] == "assertion_failed"
    assert [(item["name"], item["status"]) for item in report["scenarios"]] == [
        ("Empty period", "scenario_completed"), ("Two companies", "assertion_failed")]
    assert report["summary"] == {"passed": 1, "failed": ["Two companies"]}
    # The observations are judged into the results and not carried a second time.
    assert all("observations" not in part for part in report["interaction"]["scenarios"])
    driver = report["timings"]["driver"]
    assert driver["reopens"] == [{"scenario": 2, "seconds": 2.0}]
    assert [(step["scenario"], step["seconds"]) for step in driver["steps"]] == [(1, 0.5), (2, 0.2)]


def test_a_form_that_was_not_reached_runs_no_scenario(monkeypatch, tmp_path):
    report, _ = _scenario_session(monkeypatch, tmp_path, {"status": "form_not_found", "stage": "form_lookup",
                                                          "observedForms": [], "observedTitles": []})

    assert report["status"] == "form_not_found" and report["ok"] is False
    assert [item["status"] for item in report["scenarios"]] == ["not_run", "not_run"]
    assert "form_not_found" in report["scenarios"][0]["error"]


def test_a_session_that_died_keeps_the_scenarios_that_finished(monkeypatch, tmp_path):
    progress = {"status": "scenario_error", "stage": "assert_field", "timingMarks": [], "scenarios": [
        {"name": "Empty period", "status": "scenario_observed", "finished": True,
         "observations": [{"action": "read_form", "actual": _EMPTY}]},
        {"name": "Two companies", "status": "scenario_error", "stage": "assert_field", "step": 1}]}

    report, _ = _scenario_session(monkeypatch, tmp_path, None, progress=progress)

    assert report["status"] == "session_exited"
    assert [(item["name"], item["status"]) for item in report["scenarios"]] == [
        ("Empty period", "scenario_completed"), ("Two companies", "interrupted")]
    assert report["scenarios"][1]["error"] == report["error"]
    assert "observations" not in report["lastInteraction"]["scenarios"][0]


def test_named_scenarios_without_external_require_web_client(monkeypatch, tmp_path):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    monkeypatch.setattr(native_form, "_native_check", lambda *args: pytest.fail("the check must not start"))
    args = _fixture_args(tmp_path)
    scenario = tmp_path / "scenario.json"
    scenario.write_text(json.dumps({"version": 1, "scenarios": _NAMED}), encoding="utf-8")
    args.button, args.scenario, args.epf = None, scenario, None
    args.navigation_link = "e1cib/data/Catalog.Products?ref=" + "0" * 32
    args.form = "Catalog.Products.Form.ItemForm"

    report = native_form.run(args)

    assert report["status"] == "invalid_input"
    assert "--web-client" in report["error"]


@pytest.mark.parametrize("named", [True, False])
def test_a_data_processor_is_opened_by_the_launcher_only_for_named_scenarios(monkeypatch, tmp_path, named):
    monkeypatch.setattr(native_form.shutil, "which", lambda name: name)
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    monkeypatch.setattr(native_form.native_cache, "entry", lambda *args: (None, "off for the test"))
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args._scenario = {"version": 1, "scenarios": _NAMED} if named else {"version": 1, "steps": _NAMED[0]["steps"]}
    built = []

    def spawn(_stack, argv, _env, _log):
        if Path(argv[0]).name == "ibcmd" and "export" in argv:
            Path(argv[-1] + ".xml").write_text(
                "<MetaDataObject><ExternalDataProcessor><Properties>"
                f"<DefaultForm>{args.form}</DefaultForm></Properties></ExternalDataProcessor></MetaDataObject>",
                encoding="utf-8")
        elif Path(argv[0]).name == "ibcmd":
            directory = Path(next(x.split("=", 1)[1] for x in argv if x.startswith("--db-path=")))
            directory.mkdir()
            (directory / "1Cv8.1CD").touch()
        elif "/DumpConfigToFiles" in argv:
            (Path(argv[argv.index("/DumpConfigToFiles") + 1]) / "Configuration.xml").write_text(
                '<MetaDataObject version="2.21"/>', encoding="utf-8")
        elif "/LoadExternalDataProcessorOrReportFromFiles" in argv:
            index = argv.index("/LoadExternalDataProcessorOrReportFromFiles")
            source = Path(argv[index + 1])
            built.append(json.loads((source.parent / "report-request.json").read_text(encoding="utf-8")))
            Path(argv[index + 2]).touch()
        return SimpleNamespace(wait=lambda timeout: 0)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    opened = []

    def session(*session_args, **named_args):
        opened.append((session_args[11], named_args.get("scenarios")))
        return {"ok": True, "status": "scenario_completed", "screenshot": "s.png", "cleanupComplete": True}

    monkeypatch.setattr(native_form, "_run_session", session)
    report = {"ok": False}

    native_form._native_check(args, args.test_infobase, args.epf, args.output_dir, report)

    assert report["ok"] is True, report
    if named:
        assert built == [{"file": str(args.epf), "formName": "Main", "kind": "ExternalDataProcessor"}]
        assert opened[0][0].name == "report-loader.epf"
        assert opened[0][1] == _NAMED
        assert args._launcher_form == "ExternalDataProcessor.EdtBridgeFormLauncher.Form.Main"
        assert [phase["name"] for phase in report["phases"]] == ["scenarios"]
    else:
        assert built == []
        assert opened == [(args.epf, None)]


# EDT-TEST-21: a selector that matched several elements or none brings the candidates.
@pytest.mark.parametrize("answer", [
    {"status": "ambiguous_button", "stage": "button_lookup", "clickAttempted": False, "clickReturned": False,
     "matchedButtons": [{"name": "FormGenerate", "title": "Generate", "visible": True, "enabled": True},
                        {"name": "Generate", "title": "Generate", "visible": True, "enabled": True}]},
    {"status": "button_not_found", "stage": "button_lookup", "clickAttempted": False, "clickReturned": False,
     "observedButtons": {"total": 1, "buttons": [{"name": "FormGenerate", "title": "Generate", "visible": True,
                                                   "enabled": True}]}},
])
def test_a_button_selector_that_missed_brings_the_buttons(monkeypatch, tmp_path, answer):
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args.expect_message = "Done"
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    monkeypatch.setattr(native_form, "_owns_listener", lambda *args: True)
    monkeypatch.setattr(native_form, "_capture", lambda *args: {"screenshot": "screenshot.png"})
    requests = []

    def spawn(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            requests.append(request)
            Path(request["result"]).write_text(json.dumps(answer), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    report = native_form._run_session(args, args.test_infobase, args.epf, args.output_dir,
                                      tmp_path / "session", tmp_path / "manager", {},
                                      ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, None)

    key = "matchedButtons" if answer["status"] == "ambiguous_button" else "observedButtons"
    # A button check sends the limit of the lists too: without it the driver failed on the first list.
    assert requests[0]["maxListed"] == native_scenario.MAX_LISTED
    assert report["status"] == answer["status"]
    assert report[key] == answer[key]


def test_the_driver_resolves_a_table_the_same_way_for_every_table_step():
    """assert_table_size took only a spreadsheet field, so a form table that read_table found failed it."""
    driver = native_form._DRIVER.read_text(encoding="utf-8-sig")
    assert ('If Step.action = "assert_table" Or Step.action = "read_table" Or Step.action = "assert_table_size" Then'
            in driver)
    for key in ("matchedButtons", "observedButtons", "matchedFields"):
        assert f'Report.Insert("{key}"' in driver


def test_native_form_command_accepts_interface_choices():
    parser = cli.build_parser("test-form")
    option = next(action for action in parser._actions if action.dest == "interface")
    assert set(option.choices) == {"taxi", "v85"}


def test_invalid_interface_is_refused_before_starting_a_client(monkeypatch, tmp_path):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    args = _fixture_args(tmp_path)
    args.interface = "classic"

    result = native_form.run(args)

    assert result["status"] == "invalid_input"
    assert "taxi or v85" in result["error"]
    assert not args.output_dir.exists()


@pytest.mark.parametrize(("interface", "flag"), [("taxi", "/iTaxi"), ("v85", "/i85"), (None, None)])
def test_desktop_session_passes_interface_flag(monkeypatch, tmp_path, interface, flag):
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args.interface = interface
    args.expect_message = "Done"
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    monkeypatch.setattr(native_form, "_owns_listener", lambda *args: True)
    monkeypatch.setattr(native_form, "_capture", lambda *args: {"screenshot": "screenshot.png"})
    client_argvs = []

    def spawn(_stack, argv, _env, _log):
        if "/TestClient" in argv:
            client_argvs.append(argv)
        if "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C")))
                                 .read_text(encoding="utf-8"))
            Path(request["result"]).write_text(json.dumps(
                {"status": "command_completed", "clickReturned": True, "messages": ["Done"]}), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    report = native_form._run_session(args, args.test_infobase, args.epf, args.output_dir,
                                      tmp_path / "session", tmp_path / "manager", {},
                                      ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, None)

    assert report["ok"] is True
    assert len(client_argvs) == 1
    if flag is None:
        assert "/iTaxi" not in client_argvs[0] and "/i85" not in client_argvs[0]
        assert "interfaceRequested" not in report
    else:
        assert flag in client_argvs[0]
        assert report["interfaceRequested"] == interface


@pytest.mark.parametrize("interface", ["taxi", "v85", None])
def test_web_session_forwards_interface_to_native_web_start(monkeypatch, tmp_path, interface):
    from edt_bridge_mcp import native_web, pii

    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args.interface = interface
    args.expect_message = "Done"
    args._web_filter = pii.Filter()
    args._web_paths = (tmp_path, args.test_infobase)
    args._web_language = "ru"
    args._web_screenshots = set()
    args.web_screenshot = False
    seen = []

    def fake_start(*pos, **kw):
        seen.append(kw.get("interface"))
        return SimpleNamespace(poll=lambda: None), object(), "EdtClient1", []

    def spawn(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C")))
                                 .read_text(encoding="utf-8"))
            Path(request["result"]).write_text(json.dumps(
                {"status": "command_completed", "clickReturned": True, "messages": ["Done"]}), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_web, "start", fake_start)
    monkeypatch.setattr(native_web, "wait_for_browser", lambda page, seconds: None)
    monkeypatch.setattr(native_web, "read_form", lambda *a, **kw: {"title": "Form", "items": []})
    monkeypatch.setattr(native_form, "_spawn", spawn)

    report = native_form._run_session(args, args.test_infobase, args.epf, args.output_dir,
                                      tmp_path / "session", tmp_path / "manager", {},
                                      ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, None)

    assert report["ok"] is True
    assert seen == [interface]
    if interface is None:
        assert "interfaceRequested" not in report
    else:
        assert report["interfaceRequested"] == interface


@pytest.mark.parametrize("is_report", [False, True])
def test_web_named_scenarios_build_and_upload_launcher_and_collect_web_layout(monkeypatch, tmp_path, is_report):
    from edt_bridge_mcp import native_web, pii

    monkeypatch.setattr(native_form.shutil, "which", lambda name: name)
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    monkeypatch.setattr(native_form.native_cache, "entry", lambda *args: (None, "off for the test"))
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    if is_report:
        erf = tmp_path / "report.erf"
        erf.write_bytes(b"erf-bytes")
        args.epf, args.erf = None, erf
        args.form = "ExternalReport.Sample.Form.Main"
        tag = "ExternalReport"
    else:
        args.epf.write_bytes(b"epf-bytes")
        tag = "ExternalDataProcessor"
    args._web_filter = pii.Filter()
    args._web_screenshots = set()
    args.web_screenshot = False
    args._scenario = {"version": 1, "scenarios": _NAMED}

    web_root = tmp_path / "web-root"
    web_base = web_root / "base"
    web_base.mkdir(parents=True)
    (web_base / "1Cv8.1CD").touch()
    (args.platform_bin / "conf" / "conf.cfg").write_text(
        f"DisableUnsafeActionProtection=.*{web_base.name}.*\nSystemLanguage=RU\n", encoding="utf-8")
    monkeypatch.setattr(native_web, "copy_infobase", lambda stack, source: (web_root, web_base))

    started_externals = []

    def fake_start(_stack, _paths, _platform, _nav, external, *_rest, **_kw):
        started_externals.append(external)
        return SimpleNamespace(poll=lambda: None), object(), "EdtClient1", []

    monkeypatch.setattr(native_web, "start", fake_start)
    monkeypatch.setattr(native_web, "wait_for_browser", lambda page, seconds: None)
    monkeypatch.setattr(native_web, "read_form", lambda *a, **kw: {"title": "Sample", "items": []})

    built_requests = []

    def spawn(_stack, argv, _env, _log):
        if Path(argv[0]).name == "ibcmd" and "export" in argv:
            Path(argv[-1] + ".xml").write_text(
                f"<MetaDataObject><{tag}><Properties><DefaultForm>{args.form}</DefaultForm>"
                f"</Properties></{tag}></MetaDataObject>", encoding="utf-8")
        elif Path(argv[0]).name == "ibcmd":
            directory = Path(next(x.split("=", 1)[1] for x in argv if x.startswith("--db-path=")))
            directory.mkdir()
            (directory / "1Cv8.1CD").touch()
        elif "/DumpConfigToFiles" in argv:
            (Path(argv[argv.index("/DumpConfigToFiles") + 1]) / "Configuration.xml").write_text(
                '<MetaDataObject version="2.21"/>', encoding="utf-8")
        elif "/LoadExternalDataProcessorOrReportFromFiles" in argv:
            index = argv.index("/LoadExternalDataProcessorOrReportFromFiles")
            built_requests.append(json.loads((web_root / "launcher" / "report-request.json").read_text(encoding="utf-8")))
            Path(argv[index + 2]).touch()
        elif "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            assert request["scenarios"] == _NAMED
            assert request["launcherForm"] == args._launcher_form
            Path(request["result"]).write_text(json.dumps({
                "status": "scenarios_observed", "stage": "scenarios", "webFormTitle": "Sample",
                "scenarios": [
                    {"name": "Empty period", "status": "scenario_observed", "finished": True,
                     "observations": [{"action": "read_form", "actual": _EMPTY}]},
                    {"name": "Two companies", "status": "scenario_observed", "finished": True,
                     "observations": [{"action": "assert_field", "actual": "Two"}]},
                ]}), encoding="utf-8")
            return SimpleNamespace(poll=lambda: None)
        return SimpleNamespace(wait=lambda timeout: 0, poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    report = {"ok": False}
    native_form._native_check(args, args.test_infobase, args.erf or args.epf, args.output_dir, report)

    assert report["ok"] is True, report
    assert len(started_externals) == 1 and started_externals[0].name == "report-loader.epf"
    assert len(built_requests) == 1
    assert Path(built_requests[0]["file"]).parent == web_root / "launcher"
    assert Path(built_requests[0]["file"]).is_file()
    assert built_requests[0]["kind"] == tag


def test_driver_protects_row_cells_and_supports_web_scenarios_layout():
    driver = native_form._DRIVER.read_text(encoding="utf-8-sig")
    loader = (native_form._DRIVER.parent / "native_report_loader.bsl").read_text(encoding="utf-8-sig")
    # Launcher compiles in WebClient so OnOpen and EdtBridgeReopen run in the browser.
    assert "WebClient" in loader.splitlines()[0]
    # Named scenarios collect webLayout after finishing when Target is open.
    assert 'Or Report.status = "scenarios_observed"' in driver
    assert 'If Request.Property("webLayout") And Target <> Undefined' in driver
    # RowCells wraps GetCellText in Try/Except while keeping RequireReadable for empty-table detection.
    row_cells = driver.split("Function RowCells(")[1].split("EndFunction")[0]
    assert "Try" in row_cells and "Except" in row_cells
    assert "FormTable.GetCellText(Column.name)" in row_cells
    assert "RequireReadable" in row_cells
    # ReadFormTable checks EffectiveMaxRows (bounded by Request.maxRows) before reading the discarded next row.
    read_table = driver.split("Function ReadFormTable(")[1].split("EndFunction")[0]
    assert "EffectiveMaxRows = ?(RowLimit = Undefined Or RowLimit > Request.maxRows, Request.maxRows, RowLimit);" in read_table
    assert read_table.index("Rows.Count() >= EffectiveMaxRows") < read_table.index("Cells = RowCells(FormTable, Columns, False)")
    # CollectColumns skips hidden column groups.
    collect_columns = driver.split("Procedure CollectColumns(")[1].split("EndProcedure")[0]
    assert "If Item.CurrentVisible() Then" in collect_columns.split('Type("TestedFormGroup")')[1]
    # Navigation scenarios run without a launcher and normalize all RU/EN metadata kinds.
    assert "Procedure RunNavigationScenarios(" in driver
    assert "Function DismissDiscardDialog(" in driver
    assert 'Parts[0] = "CommonForm"' in driver
    assert 'Parts[0] = "InformationRegister"' in driver


def test_web_navigation_scenarios_run_in_one_client_without_launcher(monkeypatch, tmp_path):
    """EDT-TEST-27: multiple navigation scenarios in one Apache + browser start without EdtBridgeFormLauncher."""
    import threading
    from edt_bridge_mcp import native_web, pii

    monkeypatch.setattr(native_form.shutil, "which", lambda name: name)
    monkeypatch.setattr(native_form, "_display", lambda *args: {})
    monkeypatch.setattr(native_form.native_cache, "entry", lambda *args: (None, "off for the test"))

    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args.epf = args.erf = None
    args.form = "Catalog.Products.Form.ItemForm"
    args.navigation_link = "e1cib/data/Catalog.Products?ref=" + "0" * 32
    args.web_client = True
    args._web_filter = pii.Filter()
    args._web_screenshots = set()
    args.web_screenshot = True
    scenarios = native_form._prepare_web_navigation_scenarios(args, [
        {"name": "Empty card", "steps": [{"action": "read_form"}]},
        {"name": "Failing card", "steps": [{"action": "assert_field", "field": "Code", "equals": "EXPECTED"}]},
        {"name": "Settings form", "navigationLink": "e1cib/app/CommonForm.Settings",
         "form": "CommonForm.Settings", "screenshot": False,
         "steps": [{"action": "read_form"}]},
    ])
    args._scenario = {"version": 1, "scenarios": scenarios}

    web_root = tmp_path / "web-root"
    web_base = web_root / "base"
    web_base.mkdir(parents=True)
    (web_base / "1Cv8.1CD").touch()
    (args.platform_bin / "conf" / "conf.cfg").write_text("SystemLanguage=RU\n", encoding="utf-8")
    monkeypatch.setattr(native_web, "copy_infobase", lambda stack, source: (web_root, web_base))

    start_calls = []
    navigate_calls = []
    unfreeze_calls = []
    read_freeze_flags = []
    capture_freeze_flags = []
    captured_dirs = []
    fake_page = object()

    def fake_start(_stack, _paths, _platform, nav_link, external, *_rest, **_kw):
        start_calls.append((nav_link, external))
        return SimpleNamespace(poll=lambda: None), fake_page, "EdtClientNav", []

    def fake_read_form(_page, _flt, title, **kw):
        read_freeze_flags.append(kw.get("freeze"))
        return {"title": title or "Window", "items": [f"Title | text |  | {title} | 0,0 10x10"]}

    def fake_capture(_page, output_dir, _flt, _deadline, **kw):
        capture_freeze_flags.append(kw.get("freeze"))
        shot = Path(output_dir) / "screenshot.png"
        shot.write_bytes(b"\x89PNG\r\n\x1a\n" + Path(output_dir).name.encode("ascii"))
        captured_dirs.append(Path(output_dir).name)
        return {"screenshot": str(shot), "screenshotMasked": False}

    monkeypatch.setattr(native_web, "start", fake_start)
    monkeypatch.setattr(native_web, "wait_for_browser", lambda page, seconds: time.sleep(0.01))
    monkeypatch.setattr(native_web, "read_form", fake_read_form)
    monkeypatch.setattr(native_web, "capture", fake_capture)
    monkeypatch.setattr(native_web, "unfreeze", lambda page: unfreeze_calls.append(page))
    monkeypatch.setattr(native_web, "navigate", lambda page, link, deadline: navigate_calls.append(link))

    launcher_builds = []
    manager_requests = []
    threads = []
    worker_errors = []

    def write_json_atomic(path, payload):
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(path)

    def simulate_manager(request):
        try:
            cdir = Path(request["checkpointDir"])

            def wait_done(name):
                done = cdir / f"{name}.done"
                deadline = time.monotonic() + 30
                while not done.is_file() and time.monotonic() < deadline:
                    time.sleep(0.01)
                assert done.is_file(), f"host did not complete {name}"

            # Scenario 0 capture
            write_json_atomic(cdir / "capture-0.ready", {
                "index": 0, "name": "Empty card", "status": "scenario_observed",
                "form": "Catalog.Products.Form.ItemForm", "webFormTitle": "Product (create)",
            })
            wait_done("capture-0")

            # Navigate to scenario 1 (same link) and capture
            write_json_atomic(cdir / "navigate-1.ready", {
                "index": 1, "navigationLink": scenarios[1]["navigationLink"], "form": scenarios[1]["form"],
            })
            wait_done("navigate-1")
            write_json_atomic(cdir / "capture-1.ready", {
                "index": 1, "name": "Failing card", "status": "scenario_observed",
                "form": "Catalog.Products.Form.ItemForm", "webFormTitle": "Product (create)",
            })
            wait_done("capture-1")

            # Navigate to scenario 2 (different form and link) and capture
            write_json_atomic(cdir / "navigate-2.ready", {
                "index": 2, "navigationLink": "e1cib/app/CommonForm.Settings", "form": "CommonForm.Settings",
            })
            wait_done("navigate-2")
            write_json_atomic(cdir / "capture-2.ready", {
                "index": 2, "name": "Settings form", "status": "scenario_observed",
                "form": "CommonForm.Settings", "webFormTitle": "Settings",
            })
            wait_done("capture-2")

            write_json_atomic(Path(request["result"]), {
                "status": "scenarios_observed", "stage": "scenarios",
                "scenarios": [
                    {"name": "Empty card", "status": "scenario_observed", "finished": True,
                     "messages": ["Opened"], "observations": [{"action": "read_form", "actual": _EMPTY}]},
                    {"name": "Failing card", "status": "scenario_observed", "finished": True,
                     "messages": ["Wrong value"], "observations": [{"action": "assert_field", "actual": "ACTUAL"}]},
                    {"name": "Settings form", "status": "scenario_observed", "finished": True,
                     "observations": [{"action": "read_form", "actual": _EMPTY}]},
                ],
            })
        except BaseException as exc:  # noqa: BLE001
            worker_errors.append(exc)

    def spawn(_stack, argv, _env, _log):
        if Path(argv[0]).name == "ibcmd":
            directory = Path(next(x.split("=", 1)[1] for x in argv if x.startswith("--db-path=")))
            directory.mkdir()
            (directory / "1Cv8.1CD").touch()
        elif "/DumpConfigToFiles" in argv:
            (Path(argv[argv.index("/DumpConfigToFiles") + 1]) / "Configuration.xml").write_text(
                '<MetaDataObject version="2.21"/>', encoding="utf-8")
        elif "/LoadExternalDataProcessorOrReportFromFiles" in argv:
            launcher_builds.append(argv)
        elif "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            manager_requests.append(request)
            worker = threading.Thread(target=simulate_manager, args=(request,), daemon=True)
            worker.start()
            threads.append(worker)
            return SimpleNamespace(poll=lambda: None)
        return SimpleNamespace(wait=lambda timeout: 0, poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    report = {"ok": False}
    native_form._native_check(args, args.test_infobase, None, args.output_dir, report)
    for worker in threads:
        worker.join(timeout=30)
    assert not worker_errors, worker_errors

    # Single Apache + browser start, no launcher .epf built.
    assert start_calls == [("e1cib/data/Catalog.Products?ref=" + "0" * 32, None)]
    assert launcher_builds == []
    assert len(manager_requests) == 1
    assert "launcherForm" not in manager_requests[0]
    assert "checkpointDir" in manager_requests[0]
    assert navigate_calls == ["e1cib/data/Catalog.Products?ref=" + "0" * 32, "e1cib/app/CommonForm.Settings"]
    assert read_freeze_flags == [False, False, False]
    assert capture_freeze_flags == [False, False]
    assert unfreeze_calls == []
    assert captured_dirs == ["scenario-1", "scenario-2"]  # scenario-3 had screenshot=False

    # Failing scenario 2 does not hide scenario 1 or scenario 3.
    assert report["ok"] is False
    assert report["status"] == "assertion_failed"
    assert report["summary"] == {"passed": 2, "failed": ["Failing card"]}
    s1, s2, s3 = report["scenarios"]
    assert (s1["ok"], s1["status"], s1["messages"]) == (True, "scenario_completed", ["Opened"])
    assert s1["webForm"]["title"] == "Product (create)" and s1["screenshot"].endswith("scenario-1\\screenshot.png") or s1["screenshot"].endswith("scenario-1/screenshot.png")
    assert (s2["ok"], s2["status"], s2["messages"]) == (False, "assertion_failed", ["Wrong value"])
    assert s2["assertions"][0]["actual"] == "ACTUAL"
    assert s3["ok"] is True and s3["status"] == "scenario_completed"
    assert s3["webForm"]["title"] == "Settings" and "screenshot" not in s3


def test_service_web_checkpoints_closes_open_forms_and_falls_back_to_top_navigation_link(monkeypatch, tmp_path):
    """navigate-* checkpoints close open forms when requested and fall back to top-level args.navigation_link."""
    from edt_bridge_mcp import native_web

    cdir = tmp_path / "checkpoints"
    cdir.mkdir()
    (cdir / "navigate-1.ready").write_text(
        json.dumps({
            "index": 1,
            "navigationLink": "",
            "form": "Document.Order.Form.DocumentForm",
            "closeOpenForms": True,
            "keptTitles": ["Start Page"],
        }),
        encoding="utf-8",
    )

    events = []
    monkeypatch.setattr(
        native_web,
        "close_open_forms",
        lambda page, deadline, *, kept_titles=(), discard_changes=True: events.append(
            ("close", list(kept_titles), discard_changes)
        ),
    )
    monkeypatch.setattr(
        native_web,
        "navigate",
        lambda page, link, deadline: events.append(("navigate", link)),
    )

    args = SimpleNamespace(
        navigation_link="e1cib/data/Document.Order?ref=" + "0" * 32,
        form="Document.Order.Form.DocumentForm",
    )
    native_form._service_web_checkpoints(
        cdir, object(), args, tmp_path, [{"name": "s1"}, {"name": "s2"}], {}, False, time.monotonic() + 30
    )

    assert events == [
        ("close", ["Start Page"], True),
        ("navigate", "e1cib/data/Document.Order?ref=" + "0" * 32),
    ]
    assert json.loads((cdir / "navigate-1.done").read_text(encoding="utf-8")) == {"ok": True}



@pytest.mark.parametrize(("manager_answer", "dom_form", "expect_unmatched", "warning_fragment"), [
    ({"status": "form_open_error", "stage": "form_lookup", "error": "Exception in OnCreateAtServer"},
     {"title": "Первый запуск", "items": [], "targetMatched": False}, True, "did not open"),
    ({"status": "command_error", "stage": "click", "observedTitle": "Сапер", "error": "Boom"},
     {"title": "Первый запуск", "items": [], "targetMatched": False}, True, "not matched in DOM"),
    ({"status": "command_error", "stage": "click", "observedTitle": "Сапер", "error": "Boom"},
     {"title": "Сапер", "items": []}, False, None),
])
def test_web_form_marks_unmatched_client_window_on_open_or_runtime_error(
        monkeypatch, tmp_path, manager_answer, dom_form, expect_unmatched, warning_fragment):
    from edt_bridge_mcp import native_web, pii

    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args._web_filter = pii.Filter()
    args._web_paths = (tmp_path, args.test_infobase)
    args._web_language = "ru"
    args._web_screenshots = set()
    args.web_screenshot = False

    monkeypatch.setattr(native_web, "start", lambda *a, **kw: (SimpleNamespace(poll=lambda: None), object(), "Id1", []))
    monkeypatch.setattr(native_web, "wait_for_browser", lambda page, seconds: None)
    monkeypatch.setattr(native_web, "read_form", lambda *a, **kw: dict(dom_form))

    def spawn(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            Path(request["result"]).write_text(json.dumps(manager_answer, ensure_ascii=False), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    report = native_form._run_session(args, args.test_infobase, args.epf, args.output_dir,
                                      tmp_path / "session", tmp_path / "manager", {},
                                      ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, None)

    if expect_unmatched:
        assert report["webForm"]["targetMatched"] is False
        assert any(warning_fragment in w and "Первый запуск" in w for w in report.get("warnings", []))
    else:
        assert "targetMatched" not in report["webForm"]
        assert not report.get("warnings")


def test_web_and_xvfb_sessions_forward_custom_and_preset_display_sizes(monkeypatch, tmp_path):
    from edt_bridge_mcp import native_web, pii

    def spawn(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            Path(request["result"]).write_text(
                json.dumps({"status": "command_completed", "clickReturned": True, "messages": ["Done"]}),
                encoding="utf-8",
            )
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn)
    monkeypatch.setattr(native_form, "_owns_listener", lambda *a: True)
    monkeypatch.setattr(native_form, "_capture", lambda *a: {"screenshot": "shot.png"})

    # 1. Desktop Xvfb session with a standard laptop preset (1366x768).
    desktop_dir = tmp_path / "desktop"
    desktop_dir.mkdir()
    desktop_args = _fixture_args(desktop_dir)
    desktop_args.expect_message = "Done"
    desktop_args.screen = "laptop"
    desktop_args.width = None
    desktop_args.height = None
    desktop_args.output_dir.mkdir(parents=True)
    xvfb_sizes = []

    def fake_display(_stack, _xvfb, _root, _deadline, width=1280, height=900):
        xvfb_sizes.append((width, height))
        return {}

    monkeypatch.setattr(native_form, "_display", fake_display)
    desktop_report = native_form._run_session(
        desktop_args, desktop_args.test_infobase, desktop_args.epf, desktop_args.output_dir,
        tmp_path / "desktop-session", tmp_path / "desktop-manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, None,
    )
    assert desktop_report["ok"] is True
    assert xvfb_sizes == [(1366, 768)]
    assert desktop_report["display"] == {"width": 1366, "height": 768, "screen": "1366x768"}

    # 2. Web client session with a custom mobile portrait viewport (390x844) under PII filtering.
    mobile_dir = tmp_path / "mobile"
    mobile_dir.mkdir()
    web_args = _fixture_args(mobile_dir)
    web_args.expect_message = "Done"
    web_args.screen = None
    web_args.width = 390
    web_args.height = 844
    web_args.output_dir.mkdir(parents=True)
    web_args._web_filter = pii.Filter("redact")
    web_args._web_paths = (tmp_path / "mobile", web_args.test_infobase)
    web_args._web_language = "ru"
    web_args._web_screenshots = set()
    web_args.web_screenshot = False
    seen_viewports = []

    def fake_web_start(*_pos, **kw):
        seen_viewports.append(kw.get("viewport"))
        return SimpleNamespace(poll=lambda: None), object(), "EdtMobile1", []

    monkeypatch.setattr(native_web, "start", fake_web_start)
    monkeypatch.setattr(native_web, "wait_for_browser", lambda page, seconds: None)
    monkeypatch.setattr(native_web, "read_form", lambda *a, **kw: {"title": "Mobile", "items": []})

    web_report = native_form._run_session(
        web_args, web_args.test_infobase, web_args.epf, web_args.output_dir,
        tmp_path / "mobile-session", tmp_path / "mobile-manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, None,
    )
    assert web_report["ok"] is True
    assert seen_viewports == [(390, 844)]
    assert web_report["display"] == {"width": 390, "height": 844}
    assert pii.mask(web_report, pii.Filter("redact"))["display"] == {"width": 390, "height": 844}


def test_native_form_manager_bsl_question_dialog_structure_and_order():
    bsl = (Path(native_form.__file__).parent / "native_form_manager.bsl").read_text(encoding="utf-8")
    for symbol in (
        "AnswerExpectedQuestion", "QuestionTextMatches", "QuestionMismatchError",
        "QuestionAnswerKey", "IsQuestionCloseAnswer", "FindQuestionButtons", "TryWebQuestionDialog",
    ):
        assert symbol in bsl
    # Negative control: text match must happen BEFORE clicking any button or closing the window.
    fn_start = bsl.index("Function AnswerExpectedQuestion(")
    fn_end = bsl.index("EndFunction", fn_start)
    body = bsl[fn_start:fn_end]
    assert body.index("QuestionTextMatches(") < body.index("ActiveWindow.Close()")
    assert body.index("QuestionTextMatches(") < body.index("ChosenButton.Click()")
    # BSL rules: no em/en dashes, no guillemets, balanced Function/Procedure blocks.
    assert "\u2013" not in bsl and "\u2014" not in bsl
    assert "\u00ab" not in bsl and "\u00bb" not in bsl
    assert len(re.findall(r"(?m)^\s*Function\s+", bsl)) == len(re.findall(r"(?m)^\s*EndFunction\b", bsl))
    assert len(re.findall(r"(?m)^\s*Procedure\s+", bsl)) == len(re.findall(r"(?m)^\s*EndProcedure\b", bsl))


def test_question_dialog_mismatch_and_web_action_service(monkeypatch, tmp_path):
    from edt_bridge_mcp import form_run, native_web

    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    monkeypatch.setattr(native_form, "_display", lambda *a: {})
    monkeypatch.setattr(native_form, "_owns_listener", lambda *a: True)
    monkeypatch.setattr(native_form, "_capture", lambda *a: {"screenshot": "screenshot.png"})

    steps = [
        {"action": "click", "button": "Очистить", "expect_question": {"text": "Удалить все?", "answer": "Да"}},
        {"action": "assert_field", "field": "RowCount", "equals": "1"},
    ]
    requests = []

    def spawn_mismatch(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            requests.append(request)
            Path(request["result"]).write_text(json.dumps({
                "status": "assertion_failed", "stage": "expected_question", "step": 1,
                "error": "Question dialog text did not match expectation; stopped before answering.",
                "questionDialog": "Другой вопрос?", "questionButtons": ["Да", "Нет"],
                "expectedQuestion": steps[0]["expect_question"],
                "dialog": {"kind": "question", "formName": "MessageBox", "text": "Другой вопрос?", "buttons": ["Да", "Нет"]},
            }, ensure_ascii=False), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn_mismatch)
    report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-mismatch", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, steps,
    )
    assert requests[0]["steps"] == steps
    assert report["ok"] is False
    assert report["status"] == "assertion_failed"
    assert report["questionDialog"] == "Другой вопрос?"
    assert report["questionButtons"] == ["Да", "Нет"]
    assert report["dialog"]["text"] == "Другой вопрос?"
    assert "stopped before answering" in report["error"]
    short = form_run.answer(report)
    assert short["questionDialog"] == "Другой вопрос?"
    assert short["questionButtons"] == ["Да", "Нет"]
    assert short["expectedQuestion"] == steps[0]["expect_question"]

    # Web action dir servicing calls native_web.answer_question_dialog and writes .done JSON.
    action_dir = tmp_path / "web-actions"
    action_dir.mkdir()
    (action_dir / "question-1.ready").write_text(
        json.dumps({"expectQuestion": {"text": "Удалить все?", "answer": "Да"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    called = []
    monkeypatch.setattr(
        native_web, "answer_question_dialog",
        lambda page, expectation, deadline: (
            called.append(expectation),
            {"ok": True, "status": "question_answered", "questionDialog": "Удалить все?",
             "questionButtons": ["Да", "Нет"], "questionAnswer": "Да", "questionAction": "button",
             "dialogClosed": True},
        )[1],
    )
    native_form._service_web_question_actions(action_dir, object(), time.monotonic() + 10)
    assert called == [{"text": "Удалить все?", "answer": "Да"}]
    done = json.loads((action_dir / "question-1.done").read_text(encoding="utf-8"))
    assert done["ok"] is True and done["questionAnswer"] == "Да"


def test_manager_filters_v85_dialog_chrome_buttons():
    """Version 8.5 MessageBox windows expose FormCustomizeForm/FormHelp buttons; VisibleButtons must skip them."""
    bsl = (Path(native_form.__file__).resolve().parent / "native_form_manager.bsl").read_text(encoding="utf-8")
    assert "Function IsDialogChromeButton(Button)" in bsl
    assert '"формаизменитьформу"' in bsl
    assert '"формасправка"' in bsl
    assert '"formcustomizeform"' in bsl
    assert '"formhelp"' in bsl
    assert "Not IsDialogChromeButton(Button)" in bsl


def test_cli_parser_supports_in_place_flag(tmp_path):
    import argparse

    parser = argparse.ArgumentParser()
    native_form.add_arguments(parser)
    default_args = parser.parse_args([
        "--platform-bin", str(tmp_path),
        "--test-infobase", str(tmp_path),
        "--scope", "fixture",
        "--epf", str(tmp_path / "A.epf"),
        "--form", "ExternalDataProcessor.A.Form.Form",
        "--button", "Run",
        "--output-dir", str(tmp_path / "out"),
    ])
    assert default_args.in_place is False

    in_place_args = parser.parse_args([
        "--platform-bin", str(tmp_path),
        "--test-infobase", str(tmp_path),
        "--scope", "fixture",
        "--epf", str(tmp_path / "A.epf"),
        "--form", "ExternalDataProcessor.A.Form.Form",
        "--button", "Run",
        "--in-place",
        "--output-dir", str(tmp_path / "out"),
    ])
    assert in_place_args.in_place is True

    # --in-place cannot be combined with --web-url.
    scenario = tmp_path / "s.json"
    scenario.write_text('{"version": 1, "steps": [{"action": "read_form"}]}', encoding="utf-8")
    combo_args = parser.parse_args([
        "--web-url", "https://stand.example.invalid/base",
        "--allow-external-stand",
        "--in-place",
        "--scope", "application",
        "--form", "Catalog.Items.Form.ItemForm",
        "--scenario", str(scenario),
        "--output-dir", str(tmp_path / "out2"),
    ])
    with pytest.raises(native_form._CheckError) as exc:
        native_form._validated_paths(combo_args)
    assert exc.value.status == "invalid_input"
    assert "--in-place" in str(exc.value)


def test_native_check_in_place_web_client_uses_source_without_copy_or_deletion(monkeypatch, tmp_path):
    from edt_bridge_mcp import native_web, pii

    platform = tmp_path / "bin"
    platform.mkdir()
    for exe in ("1cv8", "ibcmd"):
        (platform / exe).write_text("stub", encoding="utf-8")
    source = tmp_path / "work_ib"
    source.mkdir()
    data_file = source / "1Cv8.1CD"
    data_file.write_bytes(b"work-copy")
    ext_file = tmp_path / "Ext.cfe"
    ext_file.write_bytes(b"cfe")
    output = tmp_path / "out"
    output.mkdir()

    copy_called = []
    in_place_called = []
    loaded_into = []

    def fail_copy(stack, src):
        copy_called.append(src)
        raise AssertionError("copy_infobase must not be called when in_place=True")

    real_in_place = native_web.use_infobase_in_place

    def tracked_in_place(stack, src):
        in_place_called.append(src)
        return real_in_place(stack, src)

    monkeypatch.setattr(native_form.shutil, "which", lambda name: "/usr/bin/Xvfb" if name == "Xvfb" else None)
    monkeypatch.setattr(native_web, "copy_infobase", fail_copy)
    monkeypatch.setattr(native_web, "use_infobase_in_place", tracked_in_place)
    monkeypatch.setattr(native_web, "allow_worker_tree", lambda path: None)
    monkeypatch.setattr(
        native_form, "_require_client_environment",
        lambda args, plat, base, ext, rep: rep.setdefault(
            "clientEnvironment", {"systemLanguage": {"value": "ru"}}
        ),
    )
    monkeypatch.setattr(
        native_form.native_extensions, "load_extensions",
        lambda infobase, specs, error_cls: (loaded_into.append(infobase.copy), [{"name": "Ext"}])[1],
    )
    monkeypatch.setattr(native_form, "_display", lambda *a, **kw: {})
    monkeypatch.setattr(native_form, "_prepare_manager", lambda *a, **kw: (tmp_path / "mgr", None))
    monkeypatch.setattr(
        native_form, "_run_session",
        lambda *a, **kw: {"ok": True, "status": "scenario_completed"},
    )

    args = SimpleNamespace(
        platform_bin=platform,
        test_infobase=source,
        user=None,
        timeout=60,
        in_place=True,
        _web_filter=pii.Filter(),
        _extensions=[("Ext", ext_file)],
        _scenario={"version": 1, "steps": [{"action": "read_form"}]},
    )
    report = {"ok": False}
    native_form._native_check(args, source, None, output, report)
    assert report["ok"] is True
    assert copy_called == []
    assert in_place_called == [source]
    assert loaded_into == [source.resolve()]
    assert data_file.is_file() and data_file.read_bytes() == b"work-copy"


def test_capture_web_state_dismisses_late_dialogs_before_screenshot(monkeypatch, tmp_path):
    from edt_bridge_mcp import native_web, pii

    dismiss_calls = []
    order = []

    def fake_dismiss(page, deadline):
        dismiss_calls.append(True)
        order.append("dismiss")
        return ["Информационная база была перемещена"]

    def fake_read(page, flt, title, **kw):
        order.append("read")
        return {"title": "Form", "items": []}

    def fake_capture(page, out, flt, deadline, **kw):
        order.append("capture")
        shot = out / "screenshot.png"
        shot.write_bytes(b"png")
        return {"screenshot": str(shot), "screenshotMasked": False}

    monkeypatch.setattr(native_web, "dismiss_known_start_dialogs", fake_dismiss)
    monkeypatch.setattr(native_web, "read_form", fake_read)
    monkeypatch.setattr(native_web, "capture", fake_capture)

    args = SimpleNamespace(_web_filter=pii.Filter(), _web_screenshots=set(), crop_to_form=False)
    state = native_form._capture_web_state(
        object(), args, tmp_path, "Form", {}, False, "Catalog.A.Form.F", True, True, time.monotonic() + 10,
    )
    assert order == ["dismiss", "read", "capture"]
    assert state["answeredWindows"] == ["Информационная база была перемещена"]

    # When preserve_dialog=True (failed run with unexpected/mismatched dialog), dismissal is skipped.
    dismiss_calls.clear()
    order.clear()
    state_preserved = native_form._capture_web_state(
        object(), args, tmp_path, "Form", {}, False, "Catalog.A.Form.F", False, False, time.monotonic() + 10,
        preserve_dialog=True,
    )
    assert dismiss_calls == []
    assert order == ["read"]
    assert "answeredWindows" not in state_preserved


def test_web_session_forwards_discovered_test_port_to_manager(monkeypatch, tmp_path):
    from edt_bridge_mcp import native_web, pii

    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args.expect_message = "Done"
    args._web_filter = pii.Filter()
    args._web_paths = (tmp_path, args.test_infobase)
    args._web_language = "ru"
    args._web_screenshots = set()
    args.web_screenshot = False
    seen_ports = []

    def fake_start(*_pos, **_kw):
        return SimpleNamespace(poll=lambda: None), object(), "EdtClient2", [], 1539

    def spawn(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            request = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C")))
                                 .read_text(encoding="utf-8"))
            seen_ports.append(request["port"])
            Path(request["result"]).write_text(json.dumps(
                {"status": "command_completed", "clickReturned": True, "messages": ["Done"]}), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_web, "start", fake_start)
    monkeypatch.setattr(native_web, "wait_for_browser", lambda page, seconds: None)
    monkeypatch.setattr(native_web, "read_form", lambda *a, **kw: {"title": "Form", "items": []})
    monkeypatch.setattr(native_form, "_spawn", spawn)

    report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, None,
    )
    assert report["ok"] is True
    assert seen_ports == [1539]


def test_start_flags_disable_scheduled_jobs():
    idx = native_form._START_FLAGS.index("/AllowExecuteScheduledJobs")
    assert native_form._START_FLAGS[idx + 1] == "-Off"


def test_run_session_propagates_web_notifications_and_enriches_form_open_error_from_event_log(monkeypatch, tmp_path):
    import datetime
    from edt_bridge_mcp import native_web, pii

    def write_dcs_log(base: Path) -> None:
        stamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
        comment = (
            "Ошибка компоновки данных\n"
            "по причине:\n"
            'Ошибка создания набора данных "ПродажиЗаПериод"\n'
            "по причине:\n"
            '{(14, 9)}: Неверные параметры "ДОБАВИТЬКДАТЕ"\n'
            'ВЫБРАТЬ <<?>>ДОБАВИТЬКДАТЕ(&НачалоПериода, 1, "ДЕНЬ")'
        ).replace('"', '""')
        folder = base / "1Cv8Log"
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

    # 1. Web session with notifications merges deduplicated notifications onto report.
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args.expect_message = "Done"
    args._web_filter = pii.Filter()
    args._web_paths = (tmp_path, args.test_infobase)
    args._web_language = "ru"
    args._web_screenshots = set()
    args.web_screenshot = False

    monkeypatch.setattr(native_web, "start", lambda *a, **kw: (SimpleNamespace(poll=lambda: None), object(), "Id1", []))
    monkeypatch.setattr(native_web, "wait_for_browser", lambda page, seconds: None)
    monkeypatch.setattr(native_web, "read_form", lambda *a, **kw: {"title": "Form", "items": []})
    monkeypatch.setattr(
        native_web,
        "read_notifications",
        lambda *a, **kw: [{"title": "Записано", "text": "Успешно"}],
    )

    def spawn_ok(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            req = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            Path(req["result"]).write_text(
                json.dumps({"status": "command_completed", "clickReturned": True, "messages": ["Done"]}),
                encoding="utf-8",
            )
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn_ok)
    ok_report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-ok", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, None,
    )
    assert ok_report["ok"] is True
    assert ok_report["notifications"] == [{"title": "Записано", "text": "Успешно"}]

    # 2. form_open_error reads 1Cv8Log of the temp infobase and enriches report["error"] & eventLogErrors.
    monkeypatch.setattr(native_web, "read_notifications", lambda *a, **kw: [])

    def spawn_fail(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            write_dcs_log(args.test_infobase)
            req = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            Path(req["result"]).write_text(
                json.dumps({"status": "form_open_error", "stage": "form_lookup", "error": "Ошибка компоновки данных"},
                           ensure_ascii=False),
                encoding="utf-8",
            )
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn_fail)
    fail_report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-fail", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, None,
    )
    assert fail_report["ok"] is False
    assert fail_report["status"] == "form_open_error"
    assert "notifications" not in fail_report
    assert '{(14, 9)}: Неверные параметры "ДОБАВИТЬКДАТЕ"' in fail_report["error"]
    assert fail_report["eventLogErrors"][0]["queryLine"] == 14
    assert fail_report["eventLogErrors"][0]["queryColumn"] == 9


def test_web_session_fail_fast_on_blocking_error_window(monkeypatch, tmp_path):
    """A blocking 1C ErrorWindow in the web client aborts the manager wait early instead of timing out."""
    from edt_bridge_mcp import native_web, pii

    monkeypatch.setattr(native_form, "_OVERLAY_POLL_INTERVAL", 0.0)
    monkeypatch.setattr(native_form, "_ERROR_WINDOW_STALL_SECONDS", 0.02)
    monkeypatch.setattr(native_web, "start", lambda *a, **kw: (SimpleNamespace(poll=lambda: None), object(), "IdErr", []))
    monkeypatch.setattr(native_web, "wait_for_browser", lambda page, seconds: time.sleep(min(0.01, seconds)))
    monkeypatch.setattr(native_web, "dismiss_known_start_dialogs", lambda page, deadline: [])
    monkeypatch.setattr(native_web, "read_form", lambda *a, **kw: {"title": "", "items": ["ErrorInfo | text | ..."]})
    monkeypatch.setattr(native_web, "read_notifications", lambda *a, **kw: [])

    # 1. ErrorWindow during form open (no manager progress yet) -> form_open_error with dialog details.
    monkeypatch.setattr(
        native_web,
        "find_error_dialog",
        lambda _page: {
            "kind": "error",
            "title": "",
            "text": "К сожалению, возникла непредвиденная ошибка",
            "detail": "Таблица не найдена &ТаблицаЗапасов",
            "buttons": ["OK", "Сообщить об ошибке"],
        },
    )
    monkeypatch.setattr(native_form, "_spawn", lambda *_a, **_kw: SimpleNamespace(poll=lambda: None))

    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args._web_filter = pii.Filter()
    args._web_paths = (tmp_path, args.test_infobase)
    args._web_language = "ru"
    args._web_screenshots = set()
    args.web_screenshot = False

    open_report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-open-err", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, [{"action": "read_form"}],
    )
    assert open_report["ok"] is False
    assert open_report["status"] == "form_open_error"
    assert "Таблица не найдена &ТаблицаЗапасов" in open_report["error"]
    assert open_report["dialog"]["kind"] == "error"
    assert open_report["dialog"]["detail"] == "Таблица не найдена &ТаблицаЗапасов"
    assert open_report["dialog"]["buttons"] == ["OK", "Сообщить об ошибке"]

    # 2. ErrorWindow after manager progress started -> unexpected_dialog.
    def spawn_with_progress(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            req = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            Path(req["progress"]).write_text(json.dumps({"stage": "click", "step": 1}), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn_with_progress)
    step_report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-step-err", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, [{"action": "read_form"}],
    )
    assert step_report["ok"] is False
    assert step_report["status"] == "unexpected_dialog"
    assert step_report["dialog"]["kind"] == "error"

    # 3. Transient ErrorWindow that clears before stall threshold lets manager finish normally.
    monkeypatch.setattr(native_form, "_ERROR_WINDOW_STALL_SECONDS", 12.0)
    polls = {"n": 0}
    req_holder: dict[str, Path] = {}

    def spawn_slow_ok(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            req = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            req_holder["result"] = Path(req["result"])
        return SimpleNamespace(poll=lambda: None)

    def transient_dialog(_page):
        polls["n"] += 1
        if polls["n"] == 1:
            return {"kind": "error", "title": "", "text": "Ошибка", "detail": "", "buttons": ["OK"]}
        if "result" in req_holder and not req_holder["result"].is_file():
            req_holder["result"].write_text(
                json.dumps({
                    "status": "scenario_observed",
                    "observations": [{"action": "read_form", "actual": _EMPTY}],
                }),
                encoding="utf-8",
            )
        return None

    monkeypatch.setattr(native_form, "_spawn", spawn_slow_ok)
    monkeypatch.setattr(native_web, "find_error_dialog", transient_dialog)
    ok_report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-transient", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, [{"action": "read_form"}],
    )
    assert ok_report["ok"] is True


def test_bsl_templates_avoid_reserved_keywords_in_parameter_names():
    """Formal parameter names in embedded BSL templates must never use BSL keywords like Val."""
    reserved = {
        "val", "знач", "export", "экспорт", "var", "перем",
        "if", "если", "then", "тогда", "else", "иначе", "elsif", "иначеесли",
        "return", "возврат", "function", "функция", "procedure", "процедура",
        "new", "новый", "true", "false", "истина", "ложь",
        "undefined", "неопределено", "null", "and", "or", "not", "и", "или", "не",
        "for", "для", "while", "пока", "try", "попытка", "except", "исключение",
    }
    sig_re = re.compile(r"^\s*(?:Function|Procedure|Функция|Процедура)\s+\w+\s*\(([^)]*)\)", re.IGNORECASE | re.MULTILINE)
    bsl_files = sorted(native_form._DRIVER.parent.glob("*.bsl"))
    assert len(bsl_files) >= 2
    for bsl_file in bsl_files:
        text = bsl_file.read_text(encoding="utf-8-sig")
        for m in sig_re.finditer(text):
            raw_params = m.group(1).strip()
            if not raw_params:
                continue
            for param in raw_params.split(","):
                head = param.split("=", 1)[0].strip()
                tokens = head.split()
                assert tokens, f"Empty parameter in {bsl_file.name}: {m.group(0)}"
                # Allow `Val ParamName` / `Знач ИмяПараметра`, reject bare `Val` or keyword as name.
                if tokens[0].lower() in ("val", "знач"):
                    assert len(tokens) == 2, f"Missing parameter name after Val in {bsl_file.name}: {m.group(0)}"
                    param_name = tokens[1]
                else:
                    assert len(tokens) == 1, f"Unexpected parameter syntax in {bsl_file.name}: {m.group(0)}"
                    param_name = tokens[0]
                assert param_name.lower() not in reserved, (
                    f"BSL reserved keyword used as parameter name '{param_name}' in {bsl_file.name}: {m.group(0)}"
                )


def test_blocking_generic_error_dialog_auto_expands_details_and_attaches_event_log(tmp_path, monkeypatch):
    """Before failing with form_open_error/unexpected_dialog on a generic error modal, expand details and attach console/event log."""
    from edt_bridge_mcp import native_web, pii

    monkeypatch.setattr(native_form, "_OVERLAY_POLL_INTERVAL", 0.0)
    monkeypatch.setattr(native_form, "_ERROR_WINDOW_STALL_SECONDS", 0.02)
    monkeypatch.setattr(native_web, "start", lambda *a, **kw: (SimpleNamespace(poll=lambda: None), object(), "IdExp", []))
    monkeypatch.setattr(native_web, "wait_for_browser", lambda page, seconds: time.sleep(min(0.01, seconds)))
    monkeypatch.setattr(native_web, "dismiss_known_start_dialogs", lambda page, deadline: [])
    monkeypatch.setattr(native_web, "read_form", lambda *a, **kw: {"title": "", "items": []})
    monkeypatch.setattr(native_web, "read_notifications", lambda *a, **kw: [])
    monkeypatch.setattr(
        native_web,
        "find_error_dialog",
        lambda _page: {
            "kind": "error",
            "title": "",
            "text": "К сожалению, возникла непредвиденная ошибка",
            "detail": "",
            "buttons": ["OK", "Подробно"],
        },
    )
    expand_calls = {"n": 0}

    def fake_expand(_page, _deadline=None):
        expand_calls["n"] += 1
        return {
            "kind": "error",
            "title": "",
            "text": "К сожалению, возникла непредвиденная ошибка",
            "detail": "Form.Module(17): Attribute not found",
            "buttons": ["OK", "Подробно", "Техническая информация"],
        }

    monkeypatch.setattr(native_web, "expand_error_dialog_details", fake_expand)
    monkeypatch.setattr(native_web, "recent_console_errors", lambda _page: ["console.error: HTTP 500 on form open"])
    monkeypatch.setattr(native_form, "_spawn", lambda *_a, **_kw: SimpleNamespace(poll=lambda: None))

    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    (args.test_infobase / "1Cv8Log").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        native_form,
        "_read_event_log",
        lambda _base, _started: {"errors": [{"event": "_$Session$_.Error", "comment": "Server exception in OnCreateAtServer"}]},
    )
    args._web_filter = pii.Filter()
    args._web_paths = (tmp_path, args.test_infobase)
    args._web_language = "ru"
    args._web_screenshots = set()
    args.web_screenshot = False

    report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-expand-err", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, [{"action": "read_form"}],
    )
    assert expand_calls["n"] == 1
    assert report["ok"] is False
    assert report["status"] == "form_open_error"
    assert "Form.Module(17): Attribute not found" in report["dialog"]["detail"]
    assert "HTTP 500 on form open" in report["dialog"]["detail"]
    assert "Server exception in OnCreateAtServer" in report["dialog"]["detail"]
    assert "Form.Module(17): Attribute not found" in report["error"]


def test_web_error_dialog_summary_keeps_dialog_text_first_and_collects_messages(tmp_path, monkeypatch):
    """Top-level error must lead with dialog text (never displaced by repeated 400 console noise) and keep panel messages."""
    from edt_bridge_mcp import native_web, pii

    monkeypatch.setattr(native_form, "_OVERLAY_POLL_INTERVAL", 0.0)
    monkeypatch.setattr(native_form, "_ERROR_WINDOW_STALL_SECONDS", 0.02)
    monkeypatch.setattr(native_web, "start", lambda *a, **kw: (SimpleNamespace(poll=lambda: None), object(), "IdMsg", []))
    monkeypatch.setattr(native_web, "wait_for_browser", lambda page, seconds: time.sleep(min(0.01, seconds)))
    monkeypatch.setattr(native_web, "dismiss_known_start_dialogs", lambda page, deadline: [])
    monkeypatch.setattr(native_web, "read_form", lambda *a, **kw: {"title": "", "items": []})
    monkeypatch.setattr(native_web, "read_notifications", lambda *a, **kw: [])
    monkeypatch.setattr(
        native_web,
        "read_panel_messages",
        lambda _page, _flt=None: ["Не заполнена ставка НДС", "Документ не проведен"],
    )
    monkeypatch.setattr(
        native_web,
        "find_error_dialog",
        lambda _page: {
            "kind": "error",
            "title": "",
            "text": "Не удалось провести документ РеализацияТоваровУслуг 00001",
            "detail": "",
            "buttons": ["OK"],
        },
    )
    monkeypatch.setattr(native_web, "expand_error_dialog_details", lambda _page, _deadline=None: None)
    monkeypatch.setattr(
        native_web,
        "recent_console_errors",
        lambda _page: [
            "console.error: Failed to load resource: the server responded with a status of 400 (Bad Request)"
        ] * 10,
    )

    def spawn_with_progress(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            req = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            Path(req["progress"]).write_text(json.dumps({"stage": "click", "step": 1}), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn_with_progress)

    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    apache_dir = tmp_path / "apache-test"
    apache_dir.mkdir()
    (apache_dir / "httpd-error.log").write_text(
        "[mpm_event:notice] AH00489: resuming normal operations\n"
        "[1cws:error] Request /test/e1cib/data failed with status 400\n",
        encoding="utf-8",
    )
    args._web_filter = pii.Filter()
    args._web_paths = (tmp_path, args.test_infobase)
    args._web_language = "ru"
    args._web_screenshots = set()
    args.web_screenshot = False

    report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-400-msg", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, [{"action": "click", "button": "Провести"}],
    )
    assert report["ok"] is False
    assert report["status"] == "unexpected_dialog"
    dialog_text = "Не удалось провести документ РеализацияТоваровУслуг 00001"
    assert dialog_text in report["error"]
    assert report["error"].index(dialog_text) < report["error"].index("[browser console]")
    assert "(x10)" in report["dialog"]["detail"]
    assert "[httpd-error.log]" in report["dialog"]["detail"]
    assert "Request /test/e1cib/data failed with status 400" in report["dialog"]["detail"]
    assert "AH00489" not in report["dialog"]["detail"]
    assert report["messages"] == ["Не заполнена ставка НДС", "Документ не проведен"]


def test_web_poller_respects_expect_error_dialog_and_avoids_false_unexpected_dialog(tmp_path, monkeypatch):
    """Overlay poller waits past _ERROR_WINDOW_STALL_SECONDS when the active step sets expect_error_dialog."""
    from edt_bridge_mcp import native_web, pii

    monkeypatch.setattr(native_form, "_OVERLAY_POLL_INTERVAL", 0.0)
    monkeypatch.setattr(native_form, "_ERROR_WINDOW_STALL_SECONDS", 0.02)
    monkeypatch.setattr(native_web, "start", lambda *a, **kw: (SimpleNamespace(poll=lambda: None), object(), "IdExpDlg", []))
    monkeypatch.setattr(native_web, "wait_for_browser", lambda page, seconds: time.sleep(min(0.01, seconds)))
    monkeypatch.setattr(native_web, "dismiss_known_start_dialogs", lambda page, deadline: [])
    monkeypatch.setattr(native_web, "read_form", lambda *a, **kw: {"title": "", "items": []})
    monkeypatch.setattr(native_web, "read_notifications", lambda *a, **kw: [])
    monkeypatch.setattr(native_web, "read_panel_messages", lambda _page, _flt=None: [])

    steps = [{"action": "click", "button": "Провести", "expect_error_dialog": {"contains": "Не удалось провести"}}]
    state = {"polls": 0, "result_path": None}

    def spawn_delayed_ok(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            req = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            Path(req["progress"]).write_text(json.dumps({"stage": "click", "step": 1}), encoding="utf-8")
            state["result_path"] = Path(req["result"])
        return SimpleNamespace(poll=lambda: None)

    def delayed_expected_dialog(_page):
        state["polls"] += 1
        # Stay visible longer than _ERROR_WINDOW_STALL_SECONDS (0.02s), then let manager finish.
        if state["polls"] < 5:
            return {
                "kind": "error",
                "title": "",
                "text": "Не удалось провести документ",
                "detail": "",
                "buttons": ["OK"],
            }
        if state["result_path"] is not None and not state["result_path"].is_file():
            state["result_path"].write_text(
                json.dumps({
                    "status": "scenario_observed",
                    "observations": [{"action": "click", "completed": True, "errorDialog": "Не удалось провести документ", "dialogClosed": True}],
                }),
                encoding="utf-8",
            )
        return None

    monkeypatch.setattr(native_form, "_spawn", spawn_delayed_ok)
    monkeypatch.setattr(native_web, "find_error_dialog", delayed_expected_dialog)

    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args._web_filter = pii.Filter()
    args._web_paths = (tmp_path, args.test_infobase)
    args._web_language = "ru"
    args._web_screenshots = set()
    args.web_screenshot = False

    ok_report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-exp-ok", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, steps,
    )
    assert ok_report["ok"] is True

    # If stall threshold IS reached and the dialog matches expect_error_dialog, poller tries browser dismiss instead of unexpected_dialog.
    monkeypatch.setattr(native_form, "_error_dialog_stall_seconds", lambda _step, _wait: 0.02)
    dismissed = {"calls": 0}
    state2 = {"result_path": None}

    def spawn_blocked_until_dismiss(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            req = json.loads(Path(next(arg[2:] for arg in argv if arg.startswith("/C"))).read_text(encoding="utf-8"))
            Path(req["progress"]).write_text(json.dumps({"stage": "click", "step": 1}), encoding="utf-8")
            state2["result_path"] = Path(req["result"])
        return SimpleNamespace(poll=lambda: None)

    def fake_dismiss(_page, _deadline=None):
        dismissed["calls"] += 1
        if state2["result_path"] is not None:
            state2["result_path"].write_text(
                json.dumps({
                    "status": "scenario_observed",
                    "observations": [{"action": "click", "completed": True, "errorDialog": "Не удалось провести документ", "dialogClosed": True}],
                }),
                encoding="utf-8",
            )
        return True

    monkeypatch.setattr(native_form, "_spawn", spawn_blocked_until_dismiss)
    monkeypatch.setattr(native_web, "dismiss_error_dialog", fake_dismiss)
    monkeypatch.setattr(
        native_web,
        "find_error_dialog",
        lambda _page: None if dismissed["calls"] else {"kind": "error", "text": "Не удалось провести документ", "buttons": ["OK"]},
    )

    ok_after_dismiss = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-exp-dismiss", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, steps,
    )
    assert dismissed["calls"] == 1
    assert ok_after_dismiss["ok"] is True

    # If stall threshold IS reached and the dialog does NOT match expect_error_dialog -> assertion_failed, not unexpected_dialog.
    monkeypatch.setattr(
        native_web,
        "find_error_dialog",
        lambda _page: {"kind": "error", "text": "Другая ошибка сервера", "buttons": ["OK"]},
    )
    def spawn_mismatch(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            req = json.loads(Path(next(a[2:] for a in argv if a.startswith("/C"))).read_text(encoding="utf-8"))
            Path(req["progress"]).write_text(json.dumps({"stage": "click", "step": 1}), encoding="utf-8")
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn_mismatch)
    mismatch_report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-exp-mismatch", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, steps,
    )
    assert mismatch_report["ok"] is False
    assert mismatch_report["status"] == "assertion_failed"
    assert mismatch_report["errorDialog"] == "Другая ошибка сервера"


def test_in_place_native_check_rereads_event_log_on_failure(tmp_path, monkeypatch):
    """When in_place=True (owns_copy=False) and a session fails without eventLogErrors, _native_check re-reads 1Cv8Log."""
    from edt_bridge_mcp import native_web, pii

    platform = tmp_path / "platform"
    platform.mkdir()
    for exe in ("1cv8", "ibcmd"):
        (platform / exe).write_text("", encoding="utf-8")
    ib = tmp_path / "ib"
    (ib / "1Cv8Log").mkdir(parents=True)
    (ib / "1Cv8.1CD").write_text("", encoding="utf-8")
    epf = tmp_path / "sample.epf"
    epf.write_bytes(b"epf")
    out = tmp_path / "out"
    out.mkdir()

    args = SimpleNamespace(
        platform_bin=platform,
        test_infobase=ib,
        epf=epf,
        erf=None,
        form="ExternalDataProcessor.Sample.Form.Form",
        form_title=None,
        navigation_link=None,
        button=None,
        expect_message=None,
        user=None,
        timeout=30,
        in_place=True,
        _web_filter=pii.Filter(),
        _extensions=(),
        _scenario={"steps": [{"action": "read_form"}]},
    )

    monkeypatch.setattr(native_form.shutil, "which", lambda _name: "/usr/bin/Xvfb")
    monkeypatch.setattr(native_web, "use_infobase_in_place", lambda _stack, base: (tmp_path, base))
    monkeypatch.setattr(
        native_form,
        "_require_client_environment",
        lambda _a, _p, _b, _e, report: report.setdefault(
            "clientEnvironment", {"systemLanguage": {"value": "ru"}}
        ),
    )
    monkeypatch.setattr(native_form, "_display", lambda *_a, **_kw: {})
    monkeypatch.setattr(native_form, "_prepare_manager", lambda *_a, **_kw: (tmp_path / "mgr", epf))
    monkeypatch.setattr(
        native_form,
        "_run_session",
        lambda *_a, **_kw: {
            "ok": False,
            "status": "form_open_error",
            "error": "The web client displayed an error dialog while opening the form",
            "eventLog": {"read": True, "errors": []},
        },
    )
    monkeypatch.setattr(
        native_form,
        "_read_event_log",
        lambda _base, _started: {
            "read": True,
            "errors": [{"event": "_$Session$_.Error", "comment": "Module compilation error at line 12"}],
        },
    )

    report = {"ok": False}
    native_form._native_check(args, ib, epf, out, report)
    assert report["ok"] is False
    assert report["eventLogErrors"]
    assert "Module compilation error at line 12" in report["error"]


def test_bsl_driver_supports_table_input_expected_error_dialog_and_diagnostic_messages():
    """Verify BSL driver handles table-column input, MessageBox/ErrorWindow expect_error_dialog, and messages on unexpected_dialog."""
    bsl = native_form._DRIVER.read_text(encoding="utf-8-sig")
    # Table-column input support
    assert "FindContainingFormTable(Target, Field)" in bsl
    assert "PrepareTableRowForInput(OwnerTable)" in bsl
    assert "FormTable.ChangeRow();" in bsl
    assert "FormTable.AddRow();" in bsl
    assert "OwnerTable.EndEditRow(False);" in bsl
    # CloseExpectedErrorDialog supports both ErrorWindow and MessageBox with wait loop
    assert "CloseExpectedErrorDialog(Application, Target, ExpectedText, Observation, Request, Report)" in bsl
    assert "IsMessageBox(Candidate.FormName)" in bsl
    # Poll loops yield via PausePoll instead of busy-spinning 100% CPU
    assert "Procedure PausePoll(Application, RemainingMs" in bsl
    assert bsl.count("PausePoll(Application,") >= 5
    # Diagnostic messages collected on UnexpectedDialog
    assert "CollectDiagnosticMessages(MessageWindow, Report);" in bsl
    # BSL typography hygiene on the driver file
    assert "ё" not in bsl.lower()
    assert "\u2014" not in bsl
    assert "\u2013" not in bsl
    assert "\u00ab" not in bsl and "\u00bb" not in bsl


def test_unexpected_dialog_from_manager_propagates_panel_messages_to_report_and_answer(tmp_path, monkeypatch):
    """Messages returned by the BSL manager on unexpected_dialog survive onto report['messages'] and form_run.answer()."""
    from edt_bridge_mcp import form_run

    monkeypatch.setattr(native_form, "_display", lambda *_a, **_kw: {})
    monkeypatch.setattr(native_form, "_free_port", lambda: 1538)
    monkeypatch.setattr(native_form, "_wait_for_client", lambda *_a, **_kw: None)
    monkeypatch.setattr(native_form, "_capture", lambda *_a, **_kw: {})

    def spawn_unexpected_with_messages(_stack, argv, _env, _log):
        if "/TestManager" in argv:
            req = json.loads(Path(next(a[2:] for a in argv if a.startswith("/C"))).read_text(encoding="utf-8"))
            Path(req["result"]).write_text(
                json.dumps({
                    "status": "unexpected_dialog",
                    "stage": "click",
                    "step": 1,
                    "dialog": {"kind": "error", "text": "Не удалось провести документ", "buttons": ["OK"]},
                    "messages": ["Поле Контрагент не заполнено", "Отказ при проведении"],
                }),
                encoding="utf-8",
            )
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(native_form, "_spawn", spawn_unexpected_with_messages)
    args = _fixture_args(tmp_path)
    args.output_dir.mkdir()
    args.web_screenshot = False

    report = native_form._run_session(
        args, args.test_infobase, args.epf, args.output_dir,
        tmp_path / "session-bsl-msgs", tmp_path / "manager", {},
        ["1cv8", "ENTERPRISE"], "Xvfb", time.monotonic() + 30, [{"action": "click", "button": "Провести"}],
    )
    assert report["ok"] is False
    assert report["status"] == "unexpected_dialog"
    assert report["messages"] == ["Поле Контрагент не заполнено", "Отказ при проведении"]

    ans = form_run.answer(report)
    assert ans["messages"] == ["Поле Контрагент не заполнено", "Отказ при проведении"]
    assert ans["dialogText"] == "Не удалось провести документ"






