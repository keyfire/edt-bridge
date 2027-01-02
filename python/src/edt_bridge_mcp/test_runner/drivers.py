"""Session drivers (ThinTestManagerDriver, WebTestManagerDriver, ExternalWebDomDriver) and run loop."""

from __future__ import annotations

import contextlib
import datetime
import json
import os
import re
import secrets
import select
import shutil
import signal
import socket
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Protocol

from .. import event_log, highlights as form_highlights, native_extensions, native_scenario, native_web, pii
from ._hooks import facade_attr
from . import ci_reports as native_reports, launcher_epf as native_report
from .config import (
    DISPLAY_HEIGHT,
    DISPLAY_WIDTH,
    INTERFACE_FLAGS,
    _ERROR_WINDOW_STALL_SECONDS,
    _OVERLAY_POLL_INTERVAL,
    _START_FLAGS,
    _CheckError,
    _Timeline,
    _driver_timings,
    _is_regular_file,
    _platform_failure_status,
    _record_error,
    RunConfig,
    RunReport,
    desugar_button_scenario,
    resolve_display_size,
)
from .provisioner import (
    InfobaseProvisioner,
    _log,
    _read_event_log,
    _require_exit,
    _seconds_left,
    _setup_logs,
    _spawn,
    _timeline,
)

_FACADE = "edt_bridge_mcp.native_form"


def _display(stack, xvfb, root, deadline, width=DISPLAY_WIDTH, height=DISPLAY_HEIGHT):
    root.mkdir()
    auth = root / "Xauthority"
    protocol = b"MIT-MAGIC-COOKIE-1"
    cookie = secrets.token_bytes(16)
    # Xauthority FamilyWild with empty address and display fields. Only these processes see the cookie.
    auth.write_bytes(struct.pack(">HHHH", 0xFFFF, 0, 0, len(protocol)) + protocol
                     + struct.pack(">H", len(cookie)) + cookie)
    home = root / "home"
    home.mkdir()
    runtime = root / "runtime"
    runtime.mkdir(mode=0o700)
    env = dict(os.environ, HOME=str(home), XAUTHORITY=str(auth),
               XDG_CONFIG_HOME=str(home / ".config"), XDG_DATA_HOME=str(home / ".local/share"),
               XDG_CACHE_HOME=str(home / ".cache"), XDG_STATE_HOME=str(home / ".local/state"),
               XDG_RUNTIME_DIR=str(runtime))
    read_fd, write_fd = os.pipe()
    try:
        try:
            facade_attr(_FACADE, "_spawn", _spawn)(stack, [xvfb, "-displayfd", str(write_fd), "-screen", "0", f"{width}x{height}x24",
                           "-nolisten", "tcp", "-auth", str(auth)], env, root / "xvfb.log",
                   pass_fds=(write_fd,))
        finally:
            os.close(write_fd)
        # Xvfb writes the number and its newline with two writes, and dies when the second one finds the
        # pipe closed ("Cannot write display number to fd N"). Under load the digits alone often arrive
        # first: closing the pipe then killed the display right after the check had taken its number.
        number = b""
        limit = time.monotonic() + min(10, _seconds_left(deadline))
        while not number.endswith(b"\n") and len(number) < 32:
            ready, _, _ = select.select([read_fd], [], [], max(0.0, limit - time.monotonic()))
            chunk = os.read(read_fd, 32) if ready else b""
            if not chunk:
                break
            number += chunk
        number = number.strip()
        if not number.isdigit():
            raise _CheckError("display_failed", "Xvfb did not allocate a private display.")
    finally:
        os.close(read_fd)
    return dict(env, DISPLAY=":" + number.decode("ascii"))


def _display_failure(path):
    """The fatal error a virtual display stopped with, from its log, or None while it reports none."""
    lines = [line.strip() for line in _log(path).splitlines()]
    if "Fatal server error:" not in lines:
        return None
    for line in lines[lines.index("Fatal server error:") + 1:]:
        text = line[len("(EE)"):].strip() if line.startswith("(EE)") else line
        if text:
            return text
    return "Fatal server error"


def _startup_cause(display_log, process_log):
    """Why a client exited before it opened its listener: its display stopped, or what it wrote itself."""
    failure = _display_failure(display_log)
    if failure:
        return f"its virtual display stopped: {failure}"
    written = next((line.strip() for line in _log(process_log).splitlines() if line.strip()), "")
    written = written.lstrip("* ").strip()
    return f"it wrote: {written}" if written else ""


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def _owns_listener(process, port):
    # The port reservation has to be released before 1C binds. Check socket ownership before connecting.
    port_suffix = f":{port:04X}"
    listening = set()
    for table in (Path("/proc/net/tcp"), Path("/proc/net/tcp6")):
        if table.is_file():
            for row in table.read_text().splitlines()[1:]:
                fields = row.split()
                if fields[1].endswith(port_suffix) and fields[3] == "0A":
                    listening.add(f"socket:[{fields[9]}]")
    if not listening:
        return False
    owned = set()
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal():
            continue
        with contextlib.suppress(ProcessLookupError, PermissionError, FileNotFoundError):
            if os.getpgid(int(proc.name)) == process.pid:
                for fd in (proc / "fd").iterdir():
                    with contextlib.suppress(FileNotFoundError, PermissionError):
                        owned.add(os.readlink(fd))
    return listening <= owned


def _wait_for_client(client, port, deadline):
    _t = facade_attr(_FACADE, "time", time)
    while not facade_attr(_FACADE, "_owns_listener", _owns_listener)(client, port):
        if client.poll() is not None:
            raise _CheckError("startup_failed", "The test client exited before opening its listener.")
        _t.sleep(min(0.2, _seconds_left(deadline)))


def _capture(stack, env, root, output, crop_to_form=False, collapse_empty=None):
    image = root / "screenshot.png"
    script = Path(__file__).resolve().parent.parent / "_x11_capture.py"
    log = root / "screenshot.log"
    command = [sys.executable, "-B", str(script), str(image)]
    meta_file = None
    if crop_to_form:
        meta_file = root / "screenshot-meta.json"
        command.extend(["--crop-to-form", "--meta", str(meta_file)])
    process = facade_attr(_FACADE, "_spawn", _spawn)(stack, command, env, log)
    try:
        _t = facade_attr(_FACADE, "time", time)
        _require_exit(process, _t.monotonic() + 3, "Could not capture the Xvfb display")
        with image.open("rb") as stream:
            if stream.read(8) != b"\x89PNG\r\n\x1a\n" or image.stat().st_size <= 8:
                raise OSError("The screenshot is not a PNG image.")
    except (OSError, _CheckError) as error:
        return {"screenshotError": _log(log) or str(error)}
    destination = output / "screenshot.png"
    shutil.copyfile(image, destination)
    result = {"screenshot": str(destination)}
    if crop_to_form:
        meta = {}
        if meta_file is not None and meta_file.is_file():
            with contextlib.suppress(OSError, ValueError):
                loaded = json.loads(meta_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
        cropped = bool(meta.get("cropped"))
        result["screenshotCropped"] = cropped
        if cropped and isinstance(meta.get("crop"), dict):
            result["screenshotCrop"] = meta["crop"]
        elif not cropped:
            result["warnings"] = ["cropToForm: active form area not detected; saved full screenshot"]
    collapse_cfg = form_highlights.normalize_collapse_empty(collapse_empty)
    if collapse_cfg is not None:
        collapsed = form_highlights.collapse_empty_png(destination.read_bytes(), collapse_cfg, scale_factor=1.0)
        destination.write_bytes(collapsed["pngBytes"])
        result["collapsedBands"] = collapsed["collapsedBands"]
    return result


def _interaction(data):
    """The answer of the test manager as the report keeps it. The observations of named scenarios are
    already judged into their results, so they are left out here instead of being carried twice."""
    if not isinstance(data.get("scenarios"), list):
        return data
    parts = [{key: value for key, value in part.items() if key != "observations"} if isinstance(part, dict)
             else part for part in data["scenarios"]]
    return dict(data, scenarios=parts)


def _observed_title(report):
    """The window title of the form the test manager worked with, from its result or its last progress."""
    for key in ("interaction", "lastInteraction"):
        data = report.get(key)
        if isinstance(data, dict) and isinstance(data.get("observedTitle"), str):
            return data["observedTitle"]
    return ""


def _merge_notifications(target, incoming, flt=None):
    if not incoming:
        return
    merged = native_web.deduplicate_notifications([*(target.get("notifications") or ()), *incoming], flt)
    if merged:
        target["notifications"] = merged


_HTTP_ERROR_SIGNAL_RE = re.compile(
    r"(?:HTTP\s+[45]\d\d|\b(?:400|403|404|500|502|503|504)\b|bad\s+request|internal\s+server\s+error)",
    re.IGNORECASE,
)


def _format_dialog_summary(dialog_info, limit=600):
    """Build a concise top-level error summary with dialog text ALWAYS first and detail appended."""
    text = str(dialog_info.get("text") or "").strip()
    detail = str(dialog_info.get("detail") or "").strip()
    if text and detail and detail != text:
        combined = detail if detail.startswith(text) else f"{text}\n{detail}"
    else:
        combined = text or detail
    return combined[:limit]


def _normalize_dialog_text(text):
    return (
        str(text or "")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\u00a0", " ")
        .replace("\u202f", " ")
    )


def _dialog_matches_expectation(dialog_info, expected_spec):
    """Check whether a visible web error/warning dialog matches expect_error_dialog / expect_warning."""
    if expected_spec is None or not isinstance(dialog_info, dict):
        return False
    candidates = [
        _normalize_dialog_text(dialog_info.get("text") or ""),
        _normalize_dialog_text(dialog_info.get("detail") or ""),
    ]
    if isinstance(expected_spec, dict):
        if "text" in expected_spec:
            want = _normalize_dialog_text(expected_spec["text"]).strip()
            return any(cand.strip() == want for cand in candidates if cand.strip())
        if "contains" in expected_spec:
            needle = _normalize_dialog_text(expected_spec["contains"])
            return bool(needle) and any(needle in cand for cand in candidates)
        return False
    want = _normalize_dialog_text(expected_spec).strip()
    return any(cand.strip() == want for cand in candidates if cand.strip())


def _active_step_spec(progress_path, steps, scenarios):
    """Return the currently running step dict from progress.json and the scenario specification, or None."""
    if not progress_path.is_file():
        return None
    try:
        prog = json.loads(progress_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(prog, dict):
        return None
    if isinstance(steps, list):
        step_no = prog.get("step")
        if isinstance(step_no, int) and 1 <= step_no <= len(steps):
            cand = steps[step_no - 1]
            return cand if isinstance(cand, dict) else None
    if isinstance(scenarios, list) and isinstance(prog.get("scenarios"), list):
        parts = prog["scenarios"]
        active_idx = None
        for idx, part in enumerate(parts):
            if isinstance(part, dict) and not part.get("finished"):
                active_idx = idx
        if active_idx is None and parts:
            active_idx = len(parts) - 1
        if active_idx is not None and 0 <= active_idx < len(scenarios):
            part = parts[active_idx]
            scen_steps = scenarios[active_idx].get("steps") if isinstance(scenarios[active_idx], dict) else None
            step_no = part.get("step") if isinstance(part, dict) else None
            if isinstance(scen_steps, list) and isinstance(step_no, int) and 1 <= step_no <= len(scen_steps):
                cand = scen_steps[step_no - 1]
                return cand if isinstance(cand, dict) else None
    return None


def _step_dialog_expectation(step_spec):
    """Return (kind, spec) when step_spec expects an error/warning/question dialog, else (None, None)."""
    if not isinstance(step_spec, dict):
        return None, None
    for key in ("expect_error_dialog", "expect_warning", "expect_question"):
        if key in step_spec and step_spec[key] is not None:
            return key, step_spec[key]
    return None, None


def _error_dialog_stall_seconds(step_spec, wait_seconds):
    """Give the test manager at least waitSeconds + buffer before fail-fast when the step expects a dialog."""
    kind, _ = _step_dialog_expectation(step_spec)
    stall = facade_attr(_FACADE, "_ERROR_WINDOW_STALL_SECONDS", _ERROR_WINDOW_STALL_SECONDS)
    if kind is not None:
        return max(stall, float(wait_seconds) + 5.0)
    return stall


def _has_event_log_errors(report):
    if report.get("eventLogErrors"):
        return True
    log = report.get("eventLog")
    return isinstance(log, dict) and bool(log.get("errors"))


def _attach_httpd_error_log_fallback(report, web_paths):
    """When form_open_error/unexpected_dialog has HTTP 4xx/5xx and empty eventLogErrors, append httpd-error.log tail."""
    web_root = web_paths[0] if isinstance(web_paths, (tuple, list)) and web_paths else None
    raw_log = native_web.consume_apache_error_log(web_root)
    if report.get("ok"):
        return
    if report.get("status") not in ("form_open_error", "unexpected_dialog"):
        return
    if _has_event_log_errors(report) or not raw_log:
        return
    dialog = report.get("dialog") if isinstance(report.get("dialog"), dict) else None
    haystack = " ".join(
        str(part or "")
        for part in (
            report.get("error"),
            dialog.get("text") if dialog else "",
            dialog.get("detail") if dialog else "",
        )
    )
    if not _HTTP_ERROR_SIGNAL_RE.search(haystack):
        return
    tail = native_web.extract_relevant_apache_errors(raw_log)
    if not tail:
        return
    if dialog is not None:
        existing = str(dialog.get("detail") or "").strip()
        if "[httpd-error.log]" not in existing:
            block = f"[httpd-error.log]\n{tail}"
            dialog["detail"] = f"{existing}\n{block}".strip() if existing else block
    report["httpdErrorLog"] = tail


def _apply_event_log_diagnostics(report):
    if report.get("ok"):
        return
    log = report.get("eventLog")
    if not isinstance(log, dict):
        return
    errors = log.get("errors")
    if not isinstance(errors, list) or not errors:
        return
    compact = event_log.compact_errors(errors)
    if compact:
        report["eventLogErrors"] = compact
        dialog = report.get("dialog")
        if isinstance(dialog, dict):
            existing_detail = str(dialog.get("detail") or "").strip()
            log_lines = []
            for entry in compact[-5:]:
                if isinstance(entry, dict):
                    msg = str(entry.get("message") or entry.get("comment") or entry.get("event") or "").strip()
                else:
                    msg = str(entry or "").strip()
                if msg and msg not in existing_detail and msg not in log_lines:
                    log_lines.append(msg)
            if log_lines:
                block = "[event log]\n" + "\n".join(log_lines)
                dialog["detail"] = f"{existing_detail}\n{block}".strip() if existing_detail else block
    inter = report.get("interaction") if isinstance(report.get("interaction"), dict) else None
    base_err = report.get("error")
    if not (isinstance(base_err, str) and base_err.strip()) and inter:
        base_err = inter.get("error")
    enriched = event_log.enrich_failure_error(
        base_err if isinstance(base_err, str) else None,
        errors,
        status=str(report.get("status") or (inter.get("status") if inter else "") or ""),
    )
    if enriched:
        report["error"] = enriched


def _capture_web_state(page, args, output, target_title, web_observations, layout_error, target_form,
                       ok, screenshot_required, deadline, timeline=None, *, preserve_dialog=False,
                       freeze=True, highlights_override=None, use_global_highlights=True):
    """Read webForm and optionally capture screenshot for the current browser page state."""
    state = {}
    if not preserve_dialog:
        with contextlib.suppress(Exception):
            dismissed = native_web.dismiss_known_start_dialogs(page, deadline)
            if dismissed:
                state.setdefault("answeredWindows", []).extend(dismissed)
    notifications = native_web.read_notifications(page, args._web_filter, clear=True)
    if notifications:
        state["notifications"] = notifications
    if timeline is not None:
        timeline.enter("formText")
    try:
        columns = {item["name"]: item["columns"] for item in web_observations.get("tables", [])}
        read_answered = []
        read_kwargs = dict(
            sheets=web_observations.get("spreadsheets", ()),
            table_columns=columns,
            panel_messages=web_observations.get("panelMessages", ()),
            panel_truncated=web_observations.get("panelTruncated", False),
            freeze=freeze,
        )
        try:
            web_form = state["webForm"] = native_web.read_form(
                page, args._web_filter, target_title,
                deadline=deadline,
                answered_windows=read_answered,
                dismiss_extension_prompt=not preserve_dialog,
                **read_kwargs,
            )
        except TypeError as exc:
            if "unexpected keyword argument" not in str(exc):
                raise
            web_form = state["webForm"] = native_web.read_form(
                page, args._web_filter, target_title, **read_kwargs,
            )
        if read_answered:
            state.setdefault("answeredWindows", []).extend(read_answered)
        if web_observations.get("spreadsheetsTruncated"):
            web_form["spreadsheetsTruncated"] = True
        if layout_error:
            web_form["spreadsheetsError"] = "The test manager could not read spreadsheets or column names."
        if web_form.get("targetMatched") is False or (not target_title and not ok):
            web_form["targetMatched"] = False
            shown_title = web_form.get("title") or ""
            if not target_title:
                note = (f"webForm: target form {target_form} did not open; "
                        f"showing client window {shown_title!r}" if shown_title
                        else f"webForm: target form {target_form} did not open; showing front client window")
            else:
                safe_target = args._web_filter.text(target_title)
                note = (f"webForm: target form {safe_target!r} not matched in DOM; "
                        f"showing client window {shown_title!r}" if shown_title
                        else f"webForm: target form {safe_target!r} not matched in DOM; "
                             "showing front client window")
            state.setdefault("warnings", []).append(note)
    except native_web.WebError as error:
        state["webFormError"] = str(error)
    if screenshot_required:
        if timeline is not None:
            timeline.enter("screenshot")
        try:
            crop_to_form = bool(getattr(args, "crop_to_form", False))
            crop_to_items = getattr(args, "crop_to_items", None)
            if highlights_override is not None:
                web_highlights = highlights_override
            elif use_global_highlights:
                web_highlights = getattr(args, "web_highlights", None)
            else:
                web_highlights = None
            web_auto_number = bool(getattr(args, "web_auto_number", False))
            web_callout_style = getattr(args, "web_callout_style", "compact") or "compact"
            web_callout_arrow = getattr(args, "web_callout_arrow", "auto") or "auto"
            web_callout_palette = getattr(args, "web_callout_palette", "single") or "single"
            collapse_cfg = form_highlights.normalize_collapse_empty(getattr(args, "collapse_empty", None))
            if (
                web_highlights is not None
                or crop_to_form
                or crop_to_items is not None
                or web_auto_number
                or web_callout_style != "compact"
                or web_callout_arrow != "auto"
                or web_callout_palette != "single"
                or collapse_cfg is not None
            ):
                capture_kwargs = {"title": target_title}
                if web_highlights is not None:
                    capture_kwargs["highlights"] = web_highlights
                if crop_to_form:
                    capture_kwargs["crop_to_form"] = True
                if crop_to_items is not None:
                    capture_kwargs["crop_to_items"] = crop_to_items
                if web_auto_number:
                    capture_kwargs["auto_number"] = True
                if web_callout_style != "compact":
                    capture_kwargs["callout_style"] = web_callout_style
                if web_callout_arrow != "auto":
                    capture_kwargs["callout_arrow"] = web_callout_arrow
                if web_callout_palette != "single":
                    capture_kwargs["callout_palette"] = web_callout_palette
                if collapse_cfg is not None:
                    capture_kwargs["collapse_empty"] = collapse_cfg
                if not freeze:
                    capture_kwargs["freeze"] = False
                capture = native_web.capture(page, output, args._web_filter, deadline, **capture_kwargs)
            elif not freeze:
                capture = native_web.capture(page, output, args._web_filter, deadline, freeze=False)
            else:
                capture = native_web.capture(page, output, args._web_filter, deadline)
            args._web_screenshots.add(capture["screenshot"])
            capture_warnings = capture.pop("warnings", None)
            if capture_warnings:
                state.setdefault("warnings", []).extend(capture_warnings)
            capture_answered = capture.pop("answeredWindows", None)
            if capture_answered:
                state.setdefault("answeredWindows", []).extend(capture_answered)
            state.update(capture)
        except (native_web.WebError, OSError) as error:
            state["screenshotError"] = str(error)
            state["screenshotWithheld"] = True
    return state


def _write_done_marker(done_path, payload):
    tmp = done_path.with_suffix(".done.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8", newline="")
    tmp.replace(done_path)


def _service_web_checkpoints(checkpoint_dir, page, args, output, scenarios, per_scenario_web,
                             screenshot_required, deadline):
    for ready_path in sorted(checkpoint_dir.glob("*.ready")):
        done_path = ready_path.with_suffix(".done")
        if done_path.exists():
            continue
        payload = json.loads(ready_path.read_text(encoding="utf-8-sig"))
        stem = ready_path.stem
        if stem.startswith("capture-"):
            index = int(stem.split("-", 1)[1])
            scenario = scenarios[index]
            shot_target = getattr(args, "screenshot_scenario", None)
            default_shot = (scenario.get("name") == shot_target) if shot_target else screenshot_required
            want_shot = scenario.get("screenshot", default_shot)
            use_global_hi = (not shot_target) or (scenario.get("name") == shot_target)
            scenario_out = output / f"scenario-{index + 1}"
            scenario_out.mkdir(exist_ok=True)
            web_obs = payload.get("webLayout") if isinstance(payload.get("webLayout"), dict) else {}
            target_title = payload.get("webFormTitle") or ""
            target_form = payload.get("form") or scenario.get("form") or args.form
            ok = payload.get("status") == "scenario_observed"
            # Never suspend page script execution via CDP Emulation.setScriptExecutionDisabled
            # while TestManager is still connected: suspending JS drops 1C /TestClient long-poll
            # callbacks in Chromium and deadlocks the next TestManager RPC (e.g. reopen LeftWindow).
            state = _capture_web_state(
                page, args, scenario_out, target_title, web_obs,
                bool(payload.get("webLayoutError")), target_form, ok, want_shot, deadline,
                preserve_dialog=bool(not ok and (payload.get("dialog") or payload.get("expectedQuestion"))),
                freeze=False,
                highlights_override=scenario.get("highlights"),
                use_global_highlights=use_global_hi,
            )
            per_scenario_web[index] = state
            _write_done_marker(done_path, {"ok": True})
        elif stem.startswith("navigate-"):
            link = payload.get("navigationLink") or args.navigation_link
            if payload.get("closeOpenForms"):
                native_web.close_open_forms(
                    page,
                    deadline,
                    kept_titles=payload.get("keptTitles") or (),
                    discard_changes=True,
                )
            native_web.navigate(page, link, deadline)
            _write_done_marker(done_path, {"ok": True})


def _service_web_question_actions(web_action_dir, page, deadline):
    for ready_path in sorted(web_action_dir.glob("question-*.ready")):
        done_path = ready_path.with_suffix(".done")
        if done_path.exists():
            continue
        payload = json.loads(ready_path.read_text(encoding="utf-8-sig"))
        expectation = payload.get("expectQuestion")
        if not isinstance(expectation, dict):
            _write_done_marker(done_path, {"ok": False, "status": "driver_failed",
                                           "error": "Invalid expectQuestion payload."})
            continue
        result = native_web.answer_question_dialog(page, expectation, deadline)
        _write_done_marker(done_path, result)


def _merge_scenario_web_states(report, per_scenario_web, *, screenshot_scenario=None):
    if not per_scenario_web or not isinstance(report.get("scenarios"), list):
        return
    last_web_form = None
    last_shot_state = None
    preferred_shot_state = None
    for index, entry in enumerate(report["scenarios"]):
        state = per_scenario_web.get(index)
        if not state:
            continue
        for key in ("webForm", "webFormError", "screenshot", "screenshotMasked", "screenshotWithheld",
                    "screenshotError", "screenshotCropped", "screenshotCrop", "collapsedBands", "highlights",
                    "highlightsHint"):
            if key in state:
                entry[key] = state[key]
        if state.get("warnings"):
            entry.setdefault("warnings", []).extend(state["warnings"])
        if state.get("answeredWindows"):
            entry.setdefault("answeredWindows", []).extend(state["answeredWindows"])
            report.setdefault("answeredWindows", []).extend(state["answeredWindows"])
        if state.get("notifications"):
            _merge_notifications(entry, state["notifications"])
            _merge_notifications(report, state["notifications"])
        entry_wf = entry.get("webForm")
        if "messages" not in entry and isinstance(entry_wf, dict):
            panel_msgs = entry_wf.get("messages")
            if isinstance(panel_msgs, list) and panel_msgs:
                entry["messages"] = list(panel_msgs)
        if "webForm" in state or "webFormError" in state:
            last_web_form = state
        if any(k in state for k in ("screenshot", "screenshotWithheld", "screenshotError")):
            last_shot_state = state
            if screenshot_scenario and entry.get("name") == screenshot_scenario:
                preferred_shot_state = state
    if last_web_form is not None:
        for key in ("webForm", "webFormError"):
            if key in last_web_form:
                report[key] = last_web_form[key]
        if last_web_form.get("warnings"):
            report.setdefault("warnings", []).extend(last_web_form["warnings"])
    chosen_shot_state = preferred_shot_state or last_shot_state
    if chosen_shot_state is not None:
        for key in ("screenshot", "screenshotMasked", "screenshotWithheld", "screenshotError",
                    "screenshotCropped", "screenshotCrop", "collapsedBands", "highlights",
                    "highlightsHint"):
            if key in chosen_shot_state:
                report[key] = chosen_shot_state[key]


def _run_session(args, base, external, output, root, manager_base, manager_env, enterprise,
                 xvfb, deadline, steps, launch_external=None, scenarios=None):
    report = {"ok": False, "stage": "client_startup"}
    session_started = datetime.datetime.now()
    timeline = _Timeline(getattr(args, "_on_stage", None))
    timeline.enter("clientStart")
    marks = None
    root.mkdir()
    progress = root / "manager-progress.json"
    client_log = root / "client-platform.log"
    manager_log = root / "manager-platform.log"
    client_process_log = root / "client-process.log"
    manager_process_log = root / "manager-process.log"
    client = None
    manager = None
    page = None
    web_observations = {}
    web_title = ""
    layout_error = False
    screenshot_required = True
    web_nav_scenarios = bool(getattr(args, "_web_filter", None) is not None and external is None and scenarios is not None)
    checkpoint_dir = None
    web_action_dir = None
    per_scenario_web = {}
    _t = facade_attr(_FACADE, "time", time)
    pause = _t.sleep
    with contextlib.ExitStack() as stack:
        try:
            raw_size = getattr(args, "_display_size", None)
            if raw_size is None:
                disp_w, disp_h, disp_screen = resolve_display_size(
                    getattr(args, "width", None), getattr(args, "height", None), getattr(args, "screen", None))
            else:
                disp_w, disp_h = raw_size
                disp_screen = getattr(args, "_display_screen", None)
            display_info = {"width": disp_w, "height": disp_h}
            if disp_screen is not None:
                display_info["screen"] = disp_screen
            report["display"] = display_info
            interface = getattr(args, "interface", None)
            if interface is not None:
                report["interfaceRequested"] = interface
            if getattr(args, "_web_filter", None):
                report.update(stage="web_publication", clientType="web")
                initial_link = scenarios[0]["navigationLink"] if web_nav_scenarios else args.navigation_link
                started = native_web.start(
                    stack, args._web_paths, Path(enterprise[0]).parent, initial_link,
                    launch_external or external, args.user,
                    args._web_language, deadline,
                    facade_attr(_FACADE, "_spawn", _spawn),
                    facade_attr(_FACADE, "_free_port", _free_port),
                    facade_attr(_FACADE, "_owns_listener", _owns_listener),
                    interface=interface, viewport=(disp_w, disp_h))
                client, page, client_id, answered = started[:4]
                port = started[4] if len(started) > 4 else native_web.TEST_PORT
                if answered:
                    # Windows of the configuration over the main window that the bridge answered before File - Open.
                    report["answeredWindows"] = answered
                screenshot_required = getattr(args, "web_screenshot", True)
                pause = lambda seconds: native_web.wait_for_browser(page, seconds)
            else:
                _disp_fn = facade_attr(_FACADE, "_display", _display)
                client_env = (_disp_fn(stack, xvfb, root / "client-display", deadline)
                              if (disp_w, disp_h) == (DISPLAY_WIDTH, DISPLAY_HEIGHT)
                              else _disp_fn(stack, xvfb, root / "client-display", deadline, disp_w, disp_h))
                port = facade_attr(_FACADE, "_free_port", _free_port)()
                auth = ["/N" + args.user] if args.user else []
                interface_args = [INTERFACE_FLAGS[interface]] if interface is not None else []
                target = (["/Execute", str(launch_external or external)] if external
                          else ["/URL", args.navigation_link])
                client = facade_attr(_FACADE, "_spawn", _spawn)(stack, [*enterprise, *interface_args, "/F" + str(base), *auth, "/TestClient",
                                       f"-TPort{port}", *target, "/Out", str(client_log)],
                                client_env, client_process_log)
                facade_attr(_FACADE, "_wait_for_client", _wait_for_client)(client, port, deadline)

            timeline.enter("manager")
            report["stage"] = "form_interaction"
            request = root / "request.json"
            result = root / "manager-result.json"
            # No title: the manager waits for the form by its name.
            payload = {"port": port, "form": args.form, "formTitle": args.form_title or "",
                       "waitSeconds": min(10, max(1, int(_seconds_left(deadline) / 2))),
                       "result": str(result), "progress": str(progress)}
            if args.navigation_link:
                payload["navigationLink"] = args.navigation_link
            # The limits of what the driver reads and lists for scenario observations.
            payload.update(maxRows=native_scenario.MAX_ROWS,
                           maxColumns=native_scenario.MAX_COLUMNS, maxItems=native_scenario.MAX_ITEMS,
                           maxListed=native_scenario.MAX_LISTED)
            if page is not None:
                payload.update(clientId=client_id, webLayout=native_web.WEB_OBSERVATION_LIMITS)
                if native_scenario.has_question_expectation(steps, scenarios):
                    web_action_dir = root / "web-actions"
                    web_action_dir.mkdir(exist_ok=True)
                    payload["webActionDir"] = str(web_action_dir)
            if steps is not None:
                payload["steps"] = steps
            if scenarios is not None:
                if web_nav_scenarios:
                    checkpoint_dir = root / "checkpoints"
                    checkpoint_dir.mkdir(exist_ok=True)
                    payload.update(scenarios=scenarios, checkpointDir=str(checkpoint_dir))
                else:
                    # The launcher behind the form opens it again before each next scenario.
                    payload.update(scenarios=scenarios, launcherForm=getattr(args, "_launcher_form", ""),
                                   reopenButton=native_report.REOPEN_BUTTON)
            request.write_text(json.dumps(payload), encoding="utf-8", newline="")
            manager_args = [*enterprise, "/F" + str(manager_base), "/TestManager",
                            "/C" + str(request), "/Out", str(manager_log)]
            manager_stack = stack.enter_context(contextlib.ExitStack())
            report["connectAttempts"] = 0
            failed_connects = {"count": 0, "seconds": 0.0, "lastError": ""}
            extension_prompt_retries = 0
            while True:
                _seconds_left(deadline)
                attempt_started = _t.monotonic()
                last_overlay_check = attempt_started
                error_dialog_since = None
                error_dialog_progress_mtime = None
                expected_dialog_dismiss_tried = False
                manager = facade_attr(_FACADE, "_spawn", _spawn)(manager_stack, manager_args, manager_env, manager_process_log)
                report["connectAttempts"] += 1
                while not result.is_file():
                    if checkpoint_dir is not None:
                        _service_web_checkpoints(checkpoint_dir, page, args, output, scenarios,
                                                 per_scenario_web, screenshot_required, deadline)
                    if web_action_dir is not None:
                        _service_web_question_actions(web_action_dir, page, deadline)
                    poll_interval = facade_attr(_FACADE, "_OVERLAY_POLL_INTERVAL", _OVERLAY_POLL_INTERVAL)
                    if page is not None and _t.monotonic() - last_overlay_check >= poll_interval:
                        now = _t.monotonic()
                        last_overlay_check = now
                        with contextlib.suppress(Exception):
                            dismissed = native_web.dismiss_known_start_dialogs(page, deadline)
                            if dismissed:
                                report.setdefault("answeredWindows", []).extend(dismissed)
                        err_dialog = None
                        with contextlib.suppress(Exception):
                            err_dialog = native_web.find_error_dialog(page)
                        if isinstance(err_dialog, dict) and (err_dialog.get("text") or err_dialog.get("detail")):
                            prog_mtime = progress.stat().st_mtime if progress.is_file() else None
                            active_step = _active_step_spec(progress, steps, scenarios)
                            expected_kind, expected_spec = _step_dialog_expectation(active_step)
                            stall_limit = facade_attr(_FACADE, "_error_dialog_stall_seconds", _error_dialog_stall_seconds)(active_step, payload["waitSeconds"])
                            if error_dialog_since is None or prog_mtime != error_dialog_progress_mtime:
                                error_dialog_since = now
                                error_dialog_progress_mtime = prog_mtime
                                expected_dialog_dismiss_tried = False
                            elif now - error_dialog_since >= stall_limit and not result.is_file():
                                dialog_text_low = str(err_dialog.get("text") or "").lower()
                                matches_expected = (
                                    expected_kind in ("expect_error_dialog", "expect_warning")
                                    and _dialog_matches_expectation(err_dialog, expected_spec)
                                )
                                needs_expand = not matches_expected and (
                                    not str(err_dialog.get("detail") or "").strip()
                                    or "непредвиденная ошибка" in dialog_text_low
                                    or "unexpected error" in dialog_text_low
                                )
                                if needs_expand:
                                    with contextlib.suppress(Exception):
                                        expanded = native_web.expand_error_dialog_details(page, deadline)
                                        if isinstance(expanded, dict) and (expanded.get("text") or expanded.get("detail")):
                                            merged = dict(err_dialog)
                                            for key in ("title", "text", "detail", "buttons"):
                                                if expanded.get(key):
                                                    merged[key] = expanded[key]
                                            err_dialog = merged
                                console_lines = []
                                with contextlib.suppress(Exception):
                                    console_lines = native_web.format_console_errors(
                                        native_web.recent_console_errors(page)
                                    )
                                detail_text = str(err_dialog.get("detail") or "").strip()
                                if console_lines:
                                    missing = [line for line in console_lines if line not in detail_text]
                                    if missing:
                                        block = "[browser console]\n" + "\n".join(missing)
                                        detail_text = f"{detail_text}\n{block}".strip() if detail_text else block
                                dialog_info = {
                                    "kind": "error",
                                    "text": str(err_dialog.get("text") or ""),
                                    "buttons": list(err_dialog.get("buttons") or []),
                                }
                                if err_dialog.get("title"):
                                    dialog_info["title"] = str(err_dialog["title"])
                                if detail_text:
                                    dialog_info["detail"] = detail_text
                                panel_msgs = []
                                with contextlib.suppress(Exception):
                                    panel_msgs = native_web.read_panel_messages(
                                        page, getattr(args, "_web_filter", None)
                                    )
                                if panel_msgs:
                                    report["messages"] = panel_msgs
                                if expected_kind in ("expect_error_dialog", "expect_warning"):
                                    if _dialog_matches_expectation(dialog_info, expected_spec):
                                        if not expected_dialog_dismiss_tried:
                                            expected_dialog_dismiss_tried = True
                                            with contextlib.suppress(Exception):
                                                native_web.dismiss_error_dialog(page, deadline)
                                            error_dialog_since = _t.monotonic()
                                            continue
                                        report["dialog"] = dialog_info
                                        summary = _format_dialog_summary(dialog_info)
                                        raise _CheckError(
                                            "driver_failed",
                                            f"Expected dialog matched but stayed open in the web client: {summary}",
                                        )
                                    report["dialog"] = dialog_info
                                    if expected_kind == "expect_error_dialog":
                                        report["errorDialog"] = dialog_info["text"]
                                        report["expectedErrorDialog"] = expected_spec
                                    else:
                                        report["warningDialog"] = dialog_info["text"]
                                        report["expectedWarning"] = expected_spec
                                    summary = _format_dialog_summary(dialog_info)
                                    raise _CheckError(
                                        "assertion_failed",
                                        f"The web client error dialog did not match {expected_kind}: {summary}",
                                    )
                                report["dialog"] = dialog_info
                                summary = _format_dialog_summary(dialog_info)
                                if progress.is_file():
                                    raise _CheckError(
                                        "unexpected_dialog",
                                        f"The web client displayed a blocking error dialog: {summary}",
                                    )
                                raise _CheckError(
                                    "form_open_error",
                                    f"The web client displayed an error dialog while opening the form: {summary}",
                                )
                        else:
                            error_dialog_since = None
                            error_dialog_progress_mtime = None
                            expected_dialog_dismiss_tried = False
                    if client.poll() is not None or manager.poll() is not None:
                        raise _CheckError("session_exited", "A native session exited before reporting a result.")
                    pause(min(0.15, _seconds_left(deadline)))
                if checkpoint_dir is not None:
                    _service_web_checkpoints(checkpoint_dir, page, args, output, scenarios,
                                             per_scenario_web, screenshot_required, deadline)
                if web_action_dir is not None:
                    _service_web_question_actions(web_action_dir, page, deadline)
                if result.stat().st_size > 16_777_216:
                    raise _CheckError("driver_failed", "The test manager result exceeds 16 MiB.")
                data = json.loads(result.read_text(encoding="utf-8-sig"))
                if not isinstance(data, dict) or not isinstance(data.get("status"), str):
                    raise _CheckError("driver_failed", "The test manager returned an invalid result.")
                marks = data.pop("timingMarks", None)
                web_observations = data.pop("webLayout", {})
                web_title = data.pop("webFormTitle", "")
                layout_error = data.pop("webLayoutError", False)
                report.update(interaction=_interaction(data), status=data["status"])
                if isinstance(data.get("observedFields"), dict):
                    # A selector that missed: the fields of the open form, where the caller looks first.
                    report["observedFields"] = data["observedFields"]
                for key in ("matchedButtons", "observedButtons", "matchedFields"):
                    if isinstance(data.get(key), (list, dict)):
                        # A selector that matched several elements or none: the candidates by name and title.
                        report[key] = data[key]
                if isinstance(data.get("dialog"), dict):
                    # A window over the form that no step expected: what the solution showed, not a failure
                    # of the check, so the caller can judge it.
                    report["dialog"] = data["dialog"]
                if isinstance(data.get("messages"), list) and data["messages"] and "messages" not in report:
                    report["messages"] = list(data["messages"])
                for key in ("questionDialog", "expectedQuestion", "questionButtons"):
                    if key in data:
                        report[key] = data[key]
                if isinstance(data.get("expectedQuestion"), dict) and data["status"] != "scenario_observed":
                    if isinstance(data.get("error"), str) and "error" not in report:
                        report["error"] = data["error"]
                    if isinstance(data.get("step"), int) and "step" not in report:
                        report["step"] = data["step"]
                if (data["status"] in ("driver_failed", "form_not_found")
                        and data.get("stage") == "form_lookup"
                        and page is not None and extension_prompt_retries < 2):
                    dismissed = native_web.dismiss_extension_prompts(page, deadline)
                    if dismissed:
                        extension_prompt_retries += 1
                        report.setdefault("answeredWindows", []).extend(dismissed)
                        manager_stack.close()
                        manager = None
                        pause(min(0.5, _seconds_left(deadline)))
                        _seconds_left(deadline)
                        if client.poll() is not None:
                            break
                        result.unlink()
                        progress.unlink(missing_ok=True)
                        continue
                # The owned listener can open before the platform accepts a test connection.
                if data["status"] != "driver_failed" or data.get("stage") != "connect":
                    break
                logs = " ".join(_log(path) for path in
                                (client_log, manager_log, client_process_log, manager_process_log))
                failure = _platform_failure_status(data.get("error", ""), logs, connecting=True)
                if failure:
                    report["status"] = failure
                    break
                manager_stack.close()
                manager = None
                # The client listens before it accepts a test connection, and a client opening an
                # infobase for the first time after a change can take a minute to accept one. Each
                # attempt until then costs a whole manager start: the sum is kept apart, so it does not
                # read as a slow start of the manager.
                failed_connects["count"] += 1
                failed_connects["seconds"] = round(failed_connects["seconds"]
                                                   + _t.monotonic() - attempt_started, 2)
                failed_connects["lastError"] = str(data.get("error") or "")[:300]
                report["failedConnects"] = failed_connects
                pause(min(1, _seconds_left(deadline)))
                _seconds_left(deadline)
                if client.poll() is not None or (page is None and not facade_attr(_FACADE, "_owns_listener", _owns_listener)(client, port)):
                    break
                result.unlink()
                progress.unlink(missing_ok=True)
            if scenarios is not None:
                if data["status"] == "scenarios_observed":
                    report.update(native_scenario.scenarios_verdict(
                        native_scenario.scenario_results(scenarios, data.get("scenarios"))))
                else:
                    # The form was not reached: no scenario ran, and the status of the run says why.
                    report["scenarios"] = native_scenario.scenario_results(
                        scenarios, [], stopped=f"The form was not reached: {data['status']}.")
                _merge_scenario_web_states(
                    report, per_scenario_web, screenshot_scenario=getattr(args, "screenshot_scenario", None)
                )
            elif steps is not None:
                if data["status"] == "scenario_observed":
                    report.update(native_scenario.evaluate(steps, data.get("observations")))
        except (_CheckError, native_web.WebError, OSError, ValueError) as error:
            _record_error(report, error, "driver_failed")
            if progress.is_file():
                with contextlib.suppress(OSError, ValueError):
                    last = json.loads(progress.read_text(encoding="utf-8-sig"))
                    if isinstance(last, dict):
                        # A manager that never finished: its progress has the marks up to the running step.
                        progress_marks = last.pop("timingMarks", None)
                        marks = progress_marks if marks is None else marks
                        if scenarios is not None and "scenarios" not in report:
                            # The scenarios that finished before the run stopped keep their results.
                            with contextlib.suppress(native_scenario.DriverResultError):
                                report["scenarios"] = native_scenario.scenario_results(
                                    scenarios, last.get("scenarios") or [], stopped=report["error"])
                                _merge_scenario_web_states(
                                    report, per_scenario_web,
                                    screenshot_scenario=getattr(args, "screenshot_scenario", None),
                                )
                            last = _interaction(last)
                    report["lastInteraction"] = last
        finally:
            captured_all = web_nav_scenarios and len(per_scenario_web) == len(scenarios)
            if client is not None and page is not None and not captured_all:
                target_title = web_title or _observed_title(report)
                state = _capture_web_state(
                    page, args, output, target_title, web_observations, layout_error,
                    args.form, report.get("ok"), screenshot_required, deadline, timeline=timeline,
                    preserve_dialog=bool(not report.get("ok") and (report.get("dialog") or report.get("expectedQuestion"))),
                )
                capture_answered = state.pop("answeredWindows", None)
                if capture_answered:
                    report.setdefault("answeredWindows", []).extend(capture_answered)
                capture_notifications = state.pop("notifications", None)
                if capture_notifications:
                    _merge_notifications(report, capture_notifications)
                warnings = state.pop("warnings", None)
                if warnings:
                    report.setdefault("warnings", []).extend(warnings)
                report.update(state)
                if not report.get("ok") and not report.get("messages"):
                    web_form = state.get("webForm") if isinstance(state.get("webForm"), dict) else None
                    wf_msgs = web_form.get("messages") if isinstance(web_form, dict) else None
                    if isinstance(wf_msgs, list) and wf_msgs:
                        report["messages"] = list(wf_msgs)
                    else:
                        with contextlib.suppress(Exception):
                            dom_msgs = native_web.read_panel_messages(page, getattr(args, "_web_filter", None))
                            if dom_msgs:
                                report["messages"] = dom_msgs
            elif client is not None and page is None and screenshot_required:
                timeline.enter("screenshot")
                try:
                    crop_to_form = bool(getattr(args, "crop_to_form", False))
                    collapse_empty = getattr(args, "collapse_empty", None)
                    _cap_fn = facade_attr(_FACADE, "_capture", _capture)
                    if collapse_empty:
                        capture = _cap_fn(stack, client_env, root, output, crop_to_form, collapse_empty)
                    elif crop_to_form:
                        capture = _cap_fn(stack, client_env, root, output, True)
                    else:
                        capture = _cap_fn(stack, client_env, root, output)
                    capture_warnings = capture.pop("warnings", None)
                    if capture_warnings:
                        report.setdefault("warnings", []).extend(capture_warnings)
                    report.update(capture)
                except OSError as error:
                    report["screenshotError"] = str(error)
            timeline.enter("cleanup")
            for key, process in (("clientExitCode", client), ("managerExitCode", manager)):
                if process is not None and process.poll() is not None:
                    report[key] = process.poll()
            for key, log in (("clientLog", client_log), ("managerLog", manager_log),
                             ("clientProcessLog", client_process_log),
                             ("managerProcessLog", manager_process_log),
                             ("displayLog", root / "client-display/xvfb.log")):
                detail = _log(log)
                if detail:
                    report[key] = detail
            if report.get("status") == "startup_failed":
                # The logs say why, and the error names it, so a reader of the error alone is not left with
                # "exited" and nothing else.
                cause = _startup_cause(root / "client-display/xvfb.log", client_process_log)
                if cause:
                    report["error"] = f"{report.get('error', '').rstrip('.')}: {cause}"
            need_any_screenshot = (
                any(s.get("screenshot", screenshot_required) for s in scenarios)
                if web_nav_scenarios else screenshot_required
            )
            if report["ok"] and need_any_screenshot and "screenshot" not in report:
                report.update(ok=False, status="screenshot_failed")
    log_base = base
    if log_base is None:
        web_paths = getattr(args, "_web_paths", None)
        if isinstance(web_paths, (tuple, list)) and len(web_paths) >= 2:
            log_base = web_paths[1]
    if not report.get("ok") and log_base is not None and (Path(log_base) / "1Cv8Log").is_dir():
        report["eventLog"] = facade_attr(_FACADE, "_read_event_log", _read_event_log)(Path(log_base), session_started)
        _apply_event_log_diagnostics(report)
    _attach_httpd_error_log_fallback(report, getattr(args, "_web_paths", None))
    total, stages = timeline.close()
    timings = {"seconds": total, **stages}
    driver = _driver_timings(marks)
    retries = (report.get("failedConnects") or {}).get("seconds", 0)
    if retries:
        # The attempts whose Connect failed: the time the client took to accept a test connection.
        timings["connectRetries"] = retries
    if driver:
        # The manager stage outside the driver and the failed attempts: the start of its platform.
        timings["managerStartup"] = round(max(0.0, stages.get("manager", 0.0) - driver["total"] - retries), 2)
        timings["driver"] = driver
    report["timings"] = timings
    report["cleanupComplete"] = True
    return report


class SessionDriver(Protocol):
    """Protocol for the three 1C form-testing session drivers."""

    kind: str

    def run(self, args, output: Path, report: dict, *, base: Path | None = None,
            external: Path | None = None) -> None: ...


class _ManagedSessionDriver:
    """Shared TestManager orchestration for Thin Client and local Apache Web Client drivers."""

    kind: str = "thin"
    is_web: bool = False

    def __init__(self, provisioner: InfobaseProvisioner | None = None) -> None:
        self._provisioner = provisioner or InfobaseProvisioner()

    def run(self, args, output: Path, report: dict, *, base: Path | None = None,
            external: Path | None = None) -> None:
        timeline = _timeline(args)
        platform = args.platform_bin.resolve()
        client_exe, ibcmd = (platform / name for name in ("1cv8", "ibcmd"))
        xvfb = shutil.which("Xvfb")
        if not client_exe.is_file() or not ibcmd.is_file() or not xvfb:
            raise _CheckError("dependency_missing", "The check requires 1cv8, ibcmd, Xvfb and libX11.")
        report["stage"] = "client_environment"
        web_client = self.is_web
        if web_client:
            if getattr(args, "_web_filter", None) is None:
                args._web_filter = pii.Filter()
            if getattr(args, "_web_screenshots", None) is None:
                args._web_screenshots = set()
        extensions = getattr(args, "_extensions", None)
        if extensions is None:
            ext_mod = facade_attr(_FACADE, "native_extensions", native_extensions)
            extensions = ext_mod.parse_extension_specs(
                getattr(args, "extension", None), error_cls=_CheckError, is_regular_file=_is_regular_file)
        in_place = bool(getattr(args, "in_place", False))

        _t = facade_attr(_FACADE, "time", time)
        deadline = _t.monotonic() + args.timeout
        with tempfile.TemporaryDirectory(prefix="edt-bridge-form-") as temporary, contextlib.ExitStack() as stack:
            root = Path(temporary)
            attempt_root = root
            owns_copy = False
            started = datetime.datetime.now()
            try:
                base, owns_copy, started = self._provisioner.prepare_infobase(
                    stack, args, platform, base, external, root, deadline, report, timeline,
                    web_client=web_client, extensions=extensions, in_place=in_place,
                )
                report["stage"] = "manager_setup"
                timeline.enter("managerDisplay")
                display_root = root / "manager-display"
                disp_fn = facade_attr(_FACADE, "_display", _display)
                manager_env = disp_fn(stack, xvfb, display_root, deadline)
                refresh = None
                for attempt in (1, 2):
                    attempt_root = root / f"setup-{attempt}"
                    attempt_root.mkdir()
                    attempt_started = _t.monotonic()
                    try:
                        manager_base, launch_external = self._provisioner.prepare_manager(
                            args, external, ibcmd, client_exe, stack, manager_env, attempt_root, deadline, report,
                            refresh=refresh)
                        break
                    except _CheckError as error:
                        logs = _setup_logs(attempt_root)
                        refused = _platform_failure_status("", " ".join(logs.values()))
                        display_failure = _display_failure(display_root / "xvfb.log")
                        if display_failure:
                            logs["managerDisplayLog"] = _log(display_root / "xvfb.log")
                        if attempt == 2 or error.status != "setup_failed" or refused:
                            if display_failure:
                                report["managerDisplayLog"] = logs["managerDisplayLog"]
                            raise
                        if display_failure:
                            display_root = root / "manager-display-2"
                            manager_env = disp_fn(stack, xvfb, display_root, deadline)
                        if report.get("managerCache", {}).get("status") == "hit":
                            refresh = f"the setup failed on the cached infobase: {error}"
                        report.setdefault("setupRetries", []).append(dict(
                            stage=report["stage"], error=str(error),
                            seconds=round(_t.monotonic() - attempt_started, 2), **logs))

                enterprise = [str(client_exe), "ENTERPRISE", "/RunModeManagedApplication", *_START_FLAGS]
                scenario = getattr(args, "_scenario", None)
                if scenario is None and getattr(args, "button", None) is not None:
                    scenario = desugar_button_scenario(args.button, getattr(args, "expect_message", None))
                    args._scenario = scenario
                if scenario is None:
                    raise _CheckError("invalid_input", "A scenario (steps or scenarios) is required.")
                if "scenarios" in scenario:
                    phases = [("scenarios", None)]
                else:
                    phases = [("steps", scenario["steps"])]
                if "reopen" in scenario:
                    phases.append(("reopen", scenario["reopen"]))
                report["phases"] = []
                previous_keys = set()
                timeline.enter("phases")
                run_sess_fn = facade_attr(_FACADE, "_run_session", _run_session)
                for name, steps in phases:
                    for key in previous_keys:
                        report.pop(key, None)
                    report.update(ok=False, phase=name)
                    phase_output = output / name
                    phase_output.mkdir(parents=True, exist_ok=True)
                    named = {"scenarios": scenario["scenarios"]} if name == "scenarios" else {}
                    result = run_sess_fn(args, base, external, phase_output, root / name, manager_base,
                                         manager_env, enterprise, xvfb, deadline, steps, launch_external, **named)
                    phase_timings = result.pop("timings", None)
                    if isinstance(phase_timings, dict):
                        report.setdefault("timings", {"phases": []})["phases"].append(dict(name=name, **phase_timings))
                    latest = {key: value for key, value in result.items() if key != "cleanupComplete"}
                    report.update(latest)
                    previous_keys = set(latest)
                    report["phases"].append(dict(name=name, **result))
                    if not result["ok"]:
                        break
            except (_CheckError, native_web.WebError, OSError, ValueError) as error:
                _record_error(report, error, "driver_failed")
            finally:
                if owns_copy:
                    report["eventLog"] = self._provisioner.read_event_log(base, started)
                elif (not report.get("ok") and base is not None and (Path(base) / "1Cv8Log").is_dir()
                      and not _has_event_log_errors(report)):
                    reread = self._provisioner.read_event_log(Path(base), started)
                    if reread.get("errors") or "eventLog" not in report:
                        report["eventLog"] = reread
                report.update(_setup_logs(attempt_root))
                if not report["ok"]:
                    platform_logs = " ".join(report.get(key, "") for key in
                                             ("clientLog", "managerLog", "clientProcessLog", "managerProcessLog",
                                              "designerLog", "designerProcessLog", "setupLog"))
                    failure = _platform_failure_status(report.get("interaction", {}).get("error", ""), platform_logs)
                    if failure:
                        report["status"] = failure
                    facade_attr(_FACADE, "_apply_event_log_diagnostics", _apply_event_log_diagnostics)(report)
                timeline.enter("cleanup")
        report["cleanupComplete"] = True


class ThinTestManagerDriver(_ManagedSessionDriver):
    """Session driver for Linux Thin Client + Xvfb + 1C TestManager."""

    kind = "thin"
    is_web = False


class WebTestManagerDriver(_ManagedSessionDriver):
    """Session driver for local Apache Web Client + Playwright + 1C TestManager."""

    kind = "web"
    is_web = True


class ExternalWebDomDriver:
    """Session driver for an already published external 1C web stand driven via Playwright DOM."""

    kind = "external_web"

    def run(self, args, output: Path, report: dict, *, base: Path | None = None,
            external: Path | None = None) -> None:
        facade_attr(_FACADE, "_external_web_check", _external_web_check)(args, output, report)


def select_driver(args) -> SessionDriver:
    """Choose the concrete ``SessionDriver`` for ``args``."""
    if getattr(args, "web_url", None) is not None:
        return ExternalWebDomDriver()
    if bool(getattr(args, "web_client", False)) or getattr(args, "_web_filter", None) is not None:
        return WebTestManagerDriver()
    return ThinTestManagerDriver()


def _native_check(args, base, external, output, report):
    is_web = bool(getattr(args, "web_client", False)) or getattr(args, "_web_filter", None) is not None
    driver = WebTestManagerDriver() if is_web else ThinTestManagerDriver()
    driver.run(args, output, report, base=base, external=external)


def _external_web_check(args, output, report):
    """Run scenario(s) against an already published external 1C web stand via Playwright."""
    timeline = _timeline(args)
    deadline = facade_attr(_FACADE, "time", time).monotonic() + args.timeout
    disp_w, disp_h = args._display_size
    disp_screen = getattr(args, "_display_screen", None)
    display_info = {"width": disp_w, "height": disp_h}
    if disp_screen is not None:
        display_info["screen"] = disp_screen
    report["display"] = display_info
    interface = getattr(args, "interface", None)
    if interface is not None:
        report["interfaceRequested"] = interface
    report.update(clientType="web", externalStand=True, webUrl=args._web_url)
    screenshot_required = getattr(args, "web_screenshot", True)
    scenario = getattr(args, "_scenario", None)

    with contextlib.ExitStack() as stack:
        try:
            report["stage"] = "web_publication"
            timeline.enter("clientStart")
            initial_link = (
                scenario["scenarios"][0].get("navigationLink")
                if (scenario and "scenarios" in scenario)
                else args.navigation_link
            )
            page, answered = native_web.connect_external(
                stack,
                args._web_url,
                initial_link,
                user=getattr(args, "user", None),
                password=getattr(args, "_web_password", None),
                interface=interface,
                viewport=(disp_w, disp_h),
                deadline=deadline,
            )
            if answered:
                report["answeredWindows"] = answered

            report["stage"] = "form_interaction"
            timeline.enter("phases")

            if scenario and "scenarios" in scenario:
                scenarios = scenario["scenarios"]
                parts = []
                per_scenario_web = {}
                scenarios_dir = output / "scenarios"
                scenarios_dir.mkdir(exist_ok=True)
                for index, item in enumerate(scenarios):
                    if index > 0:
                        native_web.unfreeze(page)
                        native_web.close_open_forms(page, deadline, discard_changes=True)
                        next_link = item.get("navigationLink") or args.navigation_link
                        if next_link:
                            native_web.navigate(page, next_link, deadline)
                    eff_title = item.get("formTitle") or args.form_title or ""
                    eff_form = item.get("form") or args.form
                    data = native_web.execute_web_steps(page, item["steps"], eff_title, deadline)
                    if data.get("answeredWindows"):
                        report.setdefault("answeredWindows", []).extend(data["answeredWindows"])
                    part = dict(data, name=item["name"], finished=True)
                    parts.append(part)
                    shot_target = getattr(args, "screenshot_scenario", None)
                    default_shot = (item.get("name") == shot_target) if shot_target else screenshot_required
                    want_shot = item.get("screenshot", default_shot)
                    use_global_hi = (not shot_target) or (item.get("name") == shot_target)
                    scen_out = scenarios_dir / f"scenario-{index + 1}"
                    scen_out.mkdir(exist_ok=True)
                    target_title = data.get("observedTitle") or eff_title
                    ok_part = data.get("status") == "scenario_observed"
                    per_scenario_web[index] = _capture_web_state(
                        page, args, scen_out, target_title, {}, False, eff_form, ok_part, want_shot, deadline,
                        timeline=timeline,
                        preserve_dialog=bool(not ok_part and (data.get("dialog") or data.get("expectedQuestion"))),
                        freeze=(index == len(scenarios) - 1),
                        highlights_override=item.get("highlights"),
                        use_global_highlights=use_global_hi,
                    )
                    if data.get("notifications"):
                        _merge_notifications(per_scenario_web[index], data["notifications"], args._web_filter)
                results = native_scenario.scenario_results(scenarios, parts)
                report.update(native_scenario.scenarios_verdict(results))
                report["phases"] = [{"name": "scenarios", "ok": report["ok"], "status": report["status"]}]
                _merge_scenario_web_states(
                    report, per_scenario_web, screenshot_scenario=getattr(args, "screenshot_scenario", None)
                )
                shot_target = getattr(args, "screenshot_scenario", None)
                need_any_screenshot = any(
                    item.get("screenshot", (item.get("name") == shot_target) if shot_target else screenshot_required)
                    for item in scenarios
                )
            else:
                phases = [("steps", scenario["steps"])]
                if "reopen" in scenario:
                    phases.append(("reopen", scenario["reopen"]))
                report["phases"] = []
                need_any_screenshot = screenshot_required
                previous_keys = set()
                accumulated_notifs: dict = {}
                for phase_idx, (phase_name, steps) in enumerate(phases):
                    for key in previous_keys:
                        report.pop(key, None)
                    report.update(ok=False, phase=phase_name)
                    if phase_idx > 0:
                        native_web.unfreeze(page)
                        if args.navigation_link:
                            native_web.navigate(page, args.navigation_link, deadline)
                    phase_out = output / phase_name
                    phase_out.mkdir(exist_ok=True)
                    data = native_web.execute_web_steps(page, steps, args.form_title or "", deadline)
                    if data.get("answeredWindows"):
                        report.setdefault("answeredWindows", []).extend(data["answeredWindows"])
                    phase_report = {"ok": False, "phase": phase_name, "status": data["status"], "interaction": data}
                    for key in ("observedFields", "matchedButtons", "observedButtons", "matchedFields",
                                "observedTitles", "stage", "step", "error"):
                        if key in data:
                            phase_report[key] = data[key]
                    if data["status"] == "scenario_observed":
                        verdict = native_scenario.evaluate(steps, data.get("observations"))
                        phase_report.update(verdict)
                        if data.get("messages"):
                            phase_report["messages"] = data["messages"]
                    target_title = data.get("observedTitle") or args.form_title or ""
                    state = _capture_web_state(
                        page, args, phase_out, target_title, {}, False, args.form,
                        phase_report["ok"], screenshot_required, deadline, timeline=timeline,
                        preserve_dialog=bool(not phase_report["ok"] and (data.get("dialog") or data.get("expectedQuestion"))),
                        freeze=(phase_idx == len(phases) - 1),
                    )
                    warnings = state.pop("warnings", None)
                    if warnings:
                        phase_report.setdefault("warnings", []).extend(warnings)
                    capture_answered = state.pop("answeredWindows", None)
                    if capture_answered:
                        report.setdefault("answeredWindows", []).extend(capture_answered)
                    capture_notifications = state.pop("notifications", None)
                    _merge_notifications(phase_report, data.get("notifications"), args._web_filter)
                    _merge_notifications(phase_report, capture_notifications, args._web_filter)
                    _merge_notifications(accumulated_notifs, phase_report.get("notifications"), args._web_filter)
                    phase_report.update(state)
                    report["phases"].append(dict(name=phase_name, **phase_report))
                    report.update(phase_report)
                    if accumulated_notifs.get("notifications"):
                        report["notifications"] = list(accumulated_notifs["notifications"])
                    previous_keys = set(phase_report) - {"notifications"}
                    if not phase_report["ok"]:
                        break

            if report["ok"] and need_any_screenshot and "screenshot" not in report:
                report.update(ok=False, status="screenshot_failed")
        except (_CheckError, native_web.WebError, OSError, ValueError) as error:
            _record_error(report, error, "driver_failed")
        finally:
            timeline.enter("cleanup")
    report["cleanupComplete"] = True


def _cancel_check(_signal, _frame):
    raise _CheckError("cancelled", "The native form check was cancelled.")


def run(args):
    timeline = args._timeline = _Timeline(getattr(args, "_on_stage", None))
    timeline.enter("preparation")
    run_report = RunReport(scope=args.scope, scope_source="caller")
    report = run_report.data
    output = None
    flt = pii.Filter()
    args._web_filter = None
    args._web_paths = None
    args._web_screenshots = set()
    try:
        try:
            flt = pii.Filter.from_env()
        except pii.RulesError as error:
            raise _CheckError("invalid_input", str(error)) from error
        config = RunConfig.from_namespace(args)
        if config.web_client:
            # Without EDT_BRIDGE_PII the filter is off: the form text and the screenshot carry the values as is.
            args._web_filter = flt
        try:
            # A run often names a directory per check inside a folder nobody has made yet.
            config.output_dir.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise _CheckError("io_error", "Could not create the parent directory of --output-dir "
                                          f"{config.output_dir.parent}: {error}") from error
        config.output_dir.mkdir(mode=0o700)
        output = config.output_dir
        run_report.apply_config(config)
        # Python installs a signal handler in the main thread only. The MCP wrapper serves a call in
        # a worker thread: there the check runs without the handler, and SIGTERM ends the wrapper.
        in_main_thread = threading.current_thread() is threading.main_thread()
        previous = signal.signal(signal.SIGTERM, _cancel_check) if in_main_thread else None
        started = datetime.datetime.now()
        try:
            if config.driver_kind == "external_web":
                ExternalWebDomDriver().run(args, output, report)
            else:
                native_fn = facade_attr(_FACADE, "_native_check", _native_check)
                native_fn(args, config.base, config.external, output, report)
        finally:
            if in_main_thread:
                signal.signal(signal.SIGTERM, previous)
            # Read after every session is stopped: the platform writes the log as the session runs and
            # finishes it on exit, and the error of a server call is only complete there.
            if config.base is not None:
                timeline.enter("eventLog")
                if "eventLog" not in report:
                    read_log_fn = facade_attr(_FACADE, "_read_event_log", _read_event_log)
                    report["eventLog"] = read_log_fn(config.base, started)
                facade_attr(_FACADE, "_apply_event_log_diagnostics", _apply_event_log_diagnostics)(report)
    except (_CheckError, OSError, native_scenario.ScenarioError) as error:
        run_report.record_error(error, "io_error")
    except KeyboardInterrupt:
        report.update(ok=False, status="cancelled", error="The native form check was cancelled.")
    total, stages = timeline.close()
    run_report.finalize_timings(total, stages)
    if flt.active:
        # The verdict is already taken on the values the check saw; only what leaves is masked.
        try:
            pii.withhold_screenshots(report, preserved=args._web_screenshots)
            report = pii.mask(report, flt)
            report["piiFilter"] = flt.marker()
        except Exception as error:  # any failure of the filter: nothing unmasked may leave
            report = pii.withheld(output, error)
    if output is not None:
        try:
            # For CI: GitLab reads the JUnit file, Allure the results directory.
            write_reports_fn = facade_attr(
                "edt_bridge_mcp.native_reports", "write_form_reports", native_reports.write_form_reports
            )
            report["reports"] = write_reports_fn(report, output)
        except (OSError, ValueError) as error:
            report["reportsError"] = str(error)
        try:
            (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8", newline="")
        except OSError as error:
            _record_error(report, error, "io_error")
    return report
