"""Failure diagnostics reducer and answer formatter for ``edt_test_form`` reports."""

from __future__ import annotations

import difflib
import re
from typing import Any

from .. import event_log, native_scenario
from . import ci_reports
from ._hooks import facade_attr

#: The statuses of a run that reached its verdict: the form ran, and the solution passed or did not.
#: Any other status is the run's own failure, and its answer keeps the diagnostics.
VERDICTS = frozenset({"scenario_completed", "command_completed"}) | ci_reports.FAILURES

#: Diagnostic and verdict fields that MUST always appear first in every edt_test_form answer
#: so truncated JSON outputs still expose the exact failure cause before large trees/reads/logs.
_PRIORITY_KEYS = (
    "ok", "status", "stage", "error", "eventLogErrors", "hint", "failedStep", "step",
    "completedSteps", "lastCompletedStep", "timedOutAtStep",
    "actualDialog", "dialogText", "warningText",
    "similarFields", "visibleFields",
    "dialog", "questionDialog", "expectedQuestion", "questionButtons",
    "assertions", "warnings", "messages", "notifications", "answeredWindows", "summary",
    "webFormError", "interaction",
)
#: Compact metadata fields placed after diagnostics and before large payloads.
_COMPACT_KEYS = (
    "artifactSha256", "extensionArtifacts",
    "observedForms", "observedTitles", "defaultForm", "piiFilter", "clientType",
    "externalStand", "webUrl", "display", "interfaceRequested", "loadedExtensions",
    "highlights", "highlightsHint", "screenshotPath", "screenshots", "screenshotMasked", "screenshotWithheld",
    "screenshotCropped", "screenshotCrop", "collapsedBands", "omitted",
)
#: Large/verbose payloads always placed last so they never push error diagnostics past truncation limits.
_TRAILING_KEYS = (
    "observedFields", "matchedFields", "observedButtons", "matchedButtons",
    "reads", "scenarios", "webForm", "formTree", "eventLog", "screenshotData",
    "phases", "steps", "scenario", "timings", "clientEnvironment", "managerCache",
    "clientLog", "managerLog", "clientProcessLog", "managerProcessLog", "displayLog",
    "setupLog", "lastInteraction",
)
#: What the answer keeps of a run that reached its verdict: what the caller judges the solution by.
_ANSWER_KEYS = (
    *(key for key in _PRIORITY_KEYS if key != "interaction"),
    *(key for key in _COMPACT_KEYS if key != "omitted"),
    "observedFields", "matchedFields", "observedButtons", "matchedButtons",
    "reads", "scenarios", "webForm", "formTree", "screenshotData",
)
_FIELD_ERROR_STATUSES = frozenset({
    "field_not_found", "button_not_found", "ambiguous_field", "ambiguous_button", "scenario_error",
})
_FIELD_ERROR_STAGES = frozenset({
    "form_interaction", "input", "click", "field_lookup", "button_lookup", "step",
    "assert_field", "assert_cell", "assert_table", "read_table",
})
_QUOTED_IDENT_RE = re.compile(r"['\"«]([^'\"»\r\n]{2,80})['\"»]")
_MAX_VISIBLE_FIELDS = 30
_MAX_SIMILAR_FIELDS = 8


def collect_visible_controls(report: dict, interaction: dict | None) -> list[tuple[str, str]]:
    """Collect (name, title) pairs of visible form fields/buttons from observedFields, buttons and webForm."""
    controls: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(name: Any, title: Any = "") -> None:
        if not isinstance(name, str):
            return
        clean = name.strip()
        if not clean or clean in seen:
            return
        seen.add(clean)
        controls.append((clean, str(title or "").strip()))

    for source in (report, interaction or {}):
        obs_fields = source.get("observedFields")
        if isinstance(obs_fields, dict):
            for entry in obs_fields.get("fields") or ():
                if isinstance(entry, dict):
                    if entry.get("visible") is False:
                        continue
                    add(entry.get("name"), entry.get("title"))
                elif isinstance(entry, str):
                    add(entry)
        elif isinstance(obs_fields, list):
            for entry in obs_fields:
                if isinstance(entry, dict):
                    if entry.get("visible") is False:
                        continue
                    add(entry.get("name"), entry.get("title"))
                elif isinstance(entry, str):
                    add(entry)
        for key in ("matchedFields", "observedButtons", "matchedButtons"):
            bucket = source.get(key)
            if isinstance(bucket, dict):
                bucket = bucket.get("buttons") or bucket.get("fields") or ()
            if isinstance(bucket, list):
                for entry in bucket:
                    if isinstance(entry, dict):
                        if entry.get("visible") is False:
                            continue
                        add(entry.get("name"), entry.get("title"))
                    elif isinstance(entry, str):
                        add(entry)

    web_form = report.get("webForm")
    if isinstance(web_form, dict) and isinstance(web_form.get("items"), list):
        for raw in web_form["items"]:
            if not isinstance(raw, str) or "|" not in raw:
                continue
            parts = [part.strip() for part in raw.split("|")]
            if len(parts) < 2:
                continue
            name = parts[0]
            kind = parts[1].lower()
            title = parts[2].rstrip(":") if len(parts) > 2 else ""
            flags = parts[5].lower() if len(parts) > 5 else ""
            if "hidden" in flags or "invisible" in flags:
                continue
            if kind in ("input", "checkbox", "radio", "select", "table", "button", "link", "label", "field"):
                add(name, title)
    return controls


def find_similar_controls(target: str, controls: list[tuple[str, str]]) -> list[str]:
    """Return control names closest to `target` (case-insensitive substring hits first, then fuzzy)."""
    needle = target.strip().lower()
    if not needle or not controls:
        return []
    hits: list[str] = []
    # 1. Substring / prefix match on control name (e.g. ДатаОтгрузки -> ДатаОтгрузкиБезОплаты).
    for name, _ in controls:
        low = name.lower()
        if needle in low or low in needle:
            if name not in hits:
                hits.append(name)
    # 2. Substring match on control title.
    for name, title in controls:
        if title and (needle in title.lower() or title.lower() in needle):
            if name not in hits:
                hits.append(name)
    # 3. Fuzzy name match.
    lower_to_name: dict[str, str] = {}
    for name, _ in controls:
        lower_to_name.setdefault(name.lower(), name)
    for close in difflib.get_close_matches(needle, list(lower_to_name), n=_MAX_SIMILAR_FIELDS, cutoff=0.5):
        cand = lower_to_name[close]
        if cand not in hits:
            hits.append(cand)
    return hits[:_MAX_SIMILAR_FIELDS]


def _dialog_text_from_dict(dialog: dict | None) -> str:
    """Extract the most informative human-readable dialog/error text from a dialog payload."""
    if not isinstance(dialog, dict):
        return ""
    text = str(dialog.get("text") or "").strip()
    detail = str(dialog.get("detail") or "").strip()
    title = str(dialog.get("title") or "").strip()
    message = str(dialog.get("message") or "").strip()
    primary = text or message or title
    if primary and detail and detail != primary:
        return detail if detail.startswith(primary) else f"{primary}\n{detail}"
    if primary or detail:
        return primary or detail
    decorations = dialog.get("decorations")
    if isinstance(decorations, list):
        parts = []
        for entry in decorations:
            if isinstance(entry, dict):
                dt = str(entry.get("title") or "").strip()
                dn = str(entry.get("name") or "").strip()
                if dt and dt != dn and dt not in parts:
                    parts.append(dt)
        if parts:
            return "\n".join(parts)
    form_name = str(dialog.get("formName") or "").strip()
    buttons = dialog.get("buttons")
    if form_name and isinstance(buttons, list) and buttons:
        return f"{form_name} ({', '.join(str(b) for b in buttons)})"
    return form_name


def _is_field_selector_error(status: str, error_text: str) -> bool:
    low = (error_text or "").lower()
    if status in ("field_not_found", "ambiguous_field"):
        return True
    return any(marker in low for marker in (
        "селектор поля должен соответствовать ровно одному",
        "field selector must match exactly one",
        "селектор поля соответствует нескольким полям",
        "field selector matches several fields",
        "селектор таблицы должен соответствовать ровно одному",
        "table selector must match exactly one",
    ))


def _append_available_fields_to_error(error_text: str, controls: list[tuple[str, str]]) -> str:
    if not error_text or not controls:
        return error_text
    low = error_text.lower()
    if "available fields:" in low or "доступные поля:" in low:
        return error_text
    names = [name for name, _ in controls[:_MAX_VISIBLE_FIELDS]]
    suffix = ", ..." if len(controls) > _MAX_VISIBLE_FIELDS else ""
    return f"{error_text.rstrip()} Available fields: {', '.join(names)}{suffix}."


def _enrich_scenario_entries(report: dict) -> None:
    """Ensure failed scenarios carry dialogText/error for unexpected_dialog and available fields on selector errors."""
    scenarios = report.get("scenarios")
    if not isinstance(scenarios, list):
        return
    for entry in scenarios:
        if not isinstance(entry, dict) or entry.get("ok"):
            continue
        status = str(entry.get("status") or "")
        dlg = entry.get("dialog") if isinstance(entry.get("dialog"), dict) else None
        if dlg is not None:
            dtext = _dialog_text_from_dict(dlg)
            if dtext:
                entry.setdefault("actualDialog", dlg)
                entry.setdefault("dialogText", dtext)
                if status == "unexpected_dialog" and not (isinstance(entry.get("error"), str) and entry["error"].strip()):
                    kind = str(dlg.get("kind") or "modal")
                    step_no = entry.get("step")
                    prefix = f"Step {step_no}: " if isinstance(step_no, int) else ""
                    entry["error"] = f"{prefix}unexpected {kind} dialog: {dtext!r}"
        err = entry.get("error")
        if isinstance(err, str) and _is_field_selector_error(status, err):
            controls = collect_visible_controls(entry, None)
            if controls:
                entry["error"] = _append_available_fields_to_error(err, controls)
                entry.setdefault("visibleFields", [name for name, _ in controls[:_MAX_VISIBLE_FIELDS]])


def _deduplicate_report_notifications(payload: dict) -> None:
    """Deduplicate notifications across report, scenarios and phases, removing identical nested copies."""
    merged_top: list[dict] = []
    if isinstance(payload.get("notifications"), list):
        merged_top.extend(payload["notifications"])
    interaction = payload.get("interaction")
    if isinstance(interaction, dict) and isinstance(interaction.get("notifications"), list):
        merged_top.extend(interaction["notifications"])
        interaction = dict(interaction)
        interaction.pop("notifications", None)
        payload["interaction"] = interaction
    if isinstance(payload.get("phases"), list):
        cleaned_phases = []
        for phase in payload["phases"]:
            if not isinstance(phase, dict):
                cleaned_phases.append(phase)
                continue
            p = dict(phase)
            p_notifs: list[dict] = []
            if isinstance(p.get("notifications"), list):
                p_notifs.extend(p["notifications"])
            p_inter = p.get("interaction")
            if isinstance(p_inter, dict) and isinstance(p_inter.get("notifications"), list):
                p_notifs.extend(p_inter["notifications"])
                p_inter = dict(p_inter)
                p_inter.pop("notifications", None)
                p["interaction"] = p_inter
            deduped_p = _deduplicate_notifications(p_notifs)
            if deduped_p:
                merged_top.extend(deduped_p)
                p["notifications"] = deduped_p
            else:
                p.pop("notifications", None)
            cleaned_phases.append(p)
        payload["phases"] = cleaned_phases
    if isinstance(payload.get("scenarios"), list):
        for entry in payload["scenarios"]:
            if isinstance(entry, dict) and isinstance(entry.get("notifications"), list):
                deduped_s = _deduplicate_notifications(entry["notifications"])
                if deduped_s:
                    entry["notifications"] = deduped_s
                else:
                    entry.pop("notifications", None)
    deduped_top = _deduplicate_notifications(merged_top)
    if deduped_top:
        payload["notifications"] = deduped_top
        # If phases contains only redundant copies identical to top-level notifications, omit them from phases.
        if isinstance(payload.get("phases"), list):
            for p in payload["phases"]:
                if isinstance(p, dict) and p.get("notifications") == deduped_top:
                    p.pop("notifications", None)
    elif "notifications" in payload:
        payload.pop("notifications", None)


def extract_failure_diagnostics(report: dict, steps: list | None = None) -> dict:
    """Derive concise top-level diagnostic fields when a run did not succeed."""
    if report.get("ok"):
        return {}
    interaction = report.get("interaction") if isinstance(report.get("interaction"), dict) else None
    assertions = report.get("assertions") if isinstance(report.get("assertions"), list) else []
    failed_assertion = next((a for a in assertions if isinstance(a, dict) and a.get("ok") is False), None)
    status = str(report.get("status") or (interaction.get("status") if interaction else "") or "")
    stage = str(report.get("stage") or (interaction.get("stage") if interaction else "") or "")

    step_list = steps
    if not isinstance(step_list, list):
        scen = report.get("scenario")
        if isinstance(scen, dict) and isinstance(scen.get("steps"), list):
            step_list = scen["steps"]

    diag: dict = {}

    # 1. failedStep: combine step index with action/field/button from scenario steps or interaction.
    step_no = report.get("step")
    if not isinstance(step_no, int) and interaction and isinstance(interaction.get("step"), int):
        step_no = interaction["step"]
    if not isinstance(step_no, int) and failed_assertion and isinstance(failed_assertion.get("step"), int):
        step_no = failed_assertion["step"]

    step_spec = None
    if isinstance(step_no, int) and isinstance(step_list, list) and 1 <= step_no <= len(step_list):
        if isinstance(step_list[step_no - 1], dict):
            step_spec = step_list[step_no - 1]

    if isinstance(step_no, int):
        failed_step: dict = {"step": step_no}
        action = (step_spec.get("action") if step_spec else None) or (
            failed_assertion.get("action") if failed_assertion else None
        ) or (interaction.get("stage") if interaction else None)
        if action:
            failed_step["action"] = action
        if step_spec:
            keys = ["field", "button", "button_name", "name", "title", "expect_warning", "expect_error_dialog"]
            if action == "assert_messages":
                keys.extend(["text", "contains", "match"])
            for key in keys:
                if key in step_spec and step_spec[key] is not None:
                    failed_step[key] = step_spec[key]
        elif interaction:
            for key in ("field", "button", "button_name", "name", "title"):
                if key in interaction and interaction[key] is not None:
                    failed_step[key] = interaction[key]
        diag["failedStep"] = failed_step

    # Propagate actionable hint reported by the driver (e.g. click on a FormGroup/Page tab).
    for src in (report, interaction):
        if isinstance(src, dict) and isinstance(src.get("hint"), str) and src["hint"].strip():
            diag.setdefault("hint", src["hint"].strip())
            break

    # 2. Dialog / warning diagnostics (unexpected_dialog, expect_warning, expect_question, expect_error_dialog).
    dialog = report.get("dialog") if isinstance(report.get("dialog"), dict) else None
    if dialog is None and interaction and isinstance(interaction.get("dialog"), dict):
        dialog = interaction["dialog"]
    if dialog is None and isinstance(report.get("lastInteraction"), dict) and isinstance(report["lastInteraction"].get("dialog"), dict):
        dialog = report["lastInteraction"]["dialog"]
    question_dialog = report.get("questionDialog")
    if question_dialog is None and interaction and "questionDialog" in interaction:
        question_dialog = interaction["questionDialog"]

    if dialog is not None:
        diag["actualDialog"] = dialog
        dtext = _dialog_text_from_dict(dialog)
        if dtext:
            diag["dialogText"] = dtext
            if "warning" in str(dialog.get("kind") or "").lower():
                diag["warningText"] = dtext
    elif question_dialog is not None:
        if isinstance(question_dialog, dict):
            diag["actualDialog"] = question_dialog
            qtext = _dialog_text_from_dict(question_dialog)
            if qtext:
                diag["dialogText"] = qtext
        elif isinstance(question_dialog, str) and question_dialog:
            diag["dialogText"] = question_dialog
    elif isinstance(report.get("errorDialog"), str) and report["errorDialog"].strip():
        diag["dialogText"] = report["errorDialog"].strip()

    if failed_assertion:
        a_action = failed_assertion.get("action")
        actual = failed_assertion.get("actual")
        if a_action == "expect_warning":
            if isinstance(actual, str) and actual:
                diag.setdefault("warningText", actual)
                if failed_assertion.get("source") == "dialog":
                    diag.setdefault("dialogText", actual)
                    diag.setdefault("actualDialog", {"kind": "warning", "text": actual})
            elif failed_assertion.get("source") == "message_panel" and interaction:
                obs_list = interaction.get("observations")
                if isinstance(obs_list, list) and isinstance(step_no, int) and 1 <= step_no <= len(obs_list):
                    obs = obs_list[step_no - 1]
                    panel = obs.get("warningPanel") if isinstance(obs, dict) else None
                    if isinstance(panel, dict) and isinstance(panel.get("actual"), list):
                        before = panel.get("before") if isinstance(panel.get("before"), list) else []
                        added = [m for m in panel["actual"] if m not in before]
                        diag["warningText"] = "; ".join(added) if added else "(no warning message appeared)"
        elif a_action == "expect_question" and isinstance(actual, str) and actual:
            diag.setdefault("dialogText", actual)
            if "actualDialog" not in diag:
                q_obj = {"kind": "question", "text": actual}
                if isinstance(failed_assertion.get("buttons"), list):
                    q_obj["buttons"] = failed_assertion["buttons"]
                diag["actualDialog"] = q_obj
        elif a_action == "expect_error_dialog" and isinstance(actual, str) and actual:
            diag.setdefault("dialogText", actual)
            diag.setdefault("actualDialog", {"kind": "error", "text": actual})
        elif a_action == "assert_messages":
            if isinstance(failed_assertion.get("actualMessages"), list):
                diag["actualMessages"] = failed_assertion["actualMessages"]
            if isinstance(failed_assertion.get("hint"), str) and failed_assertion["hint"].strip():
                diag.setdefault("hint", failed_assertion["hint"].strip())

    # 3. Top-level error summary if not already set on report.
    error_text = report.get("error")
    if not (isinstance(error_text, str) and error_text.strip()):
        inter_err = interaction.get("error") if interaction else None
        if isinstance(inter_err, str) and inter_err.strip():
            diag["error"] = inter_err.strip()
        elif status == "unexpected_dialog" and diag.get("dialogText"):
            kind = str((dialog or {}).get("kind") or "modal")
            prefix = f"Step {step_no}: " if isinstance(step_no, int) else ""
            diag["error"] = f"{prefix}unexpected {kind} dialog: {diag['dialogText']!r}"
        elif failed_assertion:
            a_step = failed_assertion.get("step")
            a_act = failed_assertion.get("action") or "assertion"
            base_msg = (
                f"Step {a_step} ({a_act}) failed: expected {failed_assertion.get('expected')!r}, "
                f"actual {failed_assertion.get('actual')!r}"
            )
            if a_act == "assert_messages":
                act_msgs = failed_assertion.get("actualMessages")
                if isinstance(act_msgs, list):
                    base_msg += f"; actualMessages={act_msgs!r}"
                msg_hint = failed_assertion.get("hint")
                if isinstance(msg_hint, str) and msg_hint.strip():
                    base_msg += f". {msg_hint.strip()}"
            diag["error"] = base_msg
        elif isinstance(report.get("scenarios"), list):
            failed_scen = next((s for s in report["scenarios"] if isinstance(s, dict) and not s.get("ok")), None)
            if failed_scen:
                scen_dlg = failed_scen.get("dialog")
                sd_text = _dialog_text_from_dict(scen_dlg) if isinstance(scen_dlg, dict) else ""
                if isinstance(scen_dlg, dict):
                    diag.setdefault("actualDialog", scen_dlg)
                    if sd_text:
                        diag.setdefault("dialogText", sd_text)
                scen_err = failed_scen.get("error")
                if not (isinstance(scen_err, str) and scen_err.strip()):
                    if failed_scen.get("status") == "unexpected_dialog" and sd_text:
                        kind = str((scen_dlg or {}).get("kind") or "modal")
                        scen_err = f"unexpected {kind} dialog: {sd_text!r}"
                    else:
                        scen_err = failed_scen.get("status")
                if scen_err:
                    diag["error"] = f"Scenario {failed_scen.get('name')!r} failed: {scen_err}"
                if isinstance(failed_scen.get("hint"), str) and failed_scen["hint"].strip():
                    diag.setdefault("hint", failed_scen["hint"].strip())

    # 3b. Actionable form_not_found diagnostics (especially for all-zero data refs).
    if status == "form_not_found":
        nav_link = report.get("navigationLink")
        hint = native_scenario.form_not_found_hint(nav_link)
        if hint:
            diag.setdefault("hint", hint)
        fnf_dlg = report.get("dialog")
        if not isinstance(fnf_dlg, dict) and interaction:
            fnf_dlg = interaction.get("dialog")
        fnf_dlg_text = ""
        if isinstance(fnf_dlg, dict):
            diag.setdefault("actualDialog", fnf_dlg)
            raw_text = fnf_dlg.get("text") or fnf_dlg.get("title")
            if isinstance(raw_text, str) and raw_text.strip():
                fnf_dlg_text = raw_text.strip()
                diag.setdefault("dialogText", fnf_dlg_text)
        if not (isinstance(diag.get("error"), str) and diag["error"].strip()) and not (
            isinstance(report.get("error"), str) and report["error"].strip()
        ):
            expected_form = report.get("form")
            observed = report.get("observedForms")
            if observed is None and interaction:
                observed = interaction.get("observedForms")
            obs_note = (
                f"observedForms: {', '.join(str(f) for f in observed)}"
                if isinstance(observed, list) and observed
                else "no matching form opened"
            )
            dlg_note = f": {fnf_dlg_text!r}" if fnf_dlg_text else ""
            if expected_form and nav_link:
                diag["error"] = f"Form {expected_form!r} did not open for {nav_link!r}{dlg_note} ({obs_note})."
            elif expected_form:
                diag["error"] = f"Form {expected_form!r} did not open{dlg_note} ({obs_note})."
            elif nav_link:
                diag["error"] = f"Target form did not open for {nav_link!r}{dlg_note} ({obs_note})."

    # 3d. EventLog errors & root-cause enrichment (form_open_error, scenario_error, client crashes, DCS/query errors).
    log = report.get("eventLog")
    log_errors = log.get("errors") if isinstance(log, dict) and isinstance(log.get("errors"), list) else None
    if log_errors:
        compact_log_errors = event_log.compact_errors(log_errors)
        if compact_log_errors:
            diag["eventLogErrors"] = compact_log_errors
        base_err = diag.get("error")
        if not (isinstance(base_err, str) and base_err.strip()):
            rep_err = report.get("error")
            base_err = rep_err if isinstance(rep_err, str) else None
        enriched_err = event_log.enrich_failure_error(base_err, log_errors, status=status)
        if enriched_err:
            diag["error"] = enriched_err

    # 4. Field/button lookup diagnostics (visibleFields & similarFields).
    effective_error = str(diag.get("error") or report.get("error") or "")
    target_name = None
    if step_spec:
        target_name = step_spec.get("field") or step_spec.get("button_name") or step_spec.get("button")
    if not target_name and interaction:
        target_name = interaction.get("field") or interaction.get("button_name") or interaction.get("button")
    if not target_name and effective_error:
        match = _QUOTED_IDENT_RE.search(effective_error)
        if match:
            target_name = match.group(1)

    looks_like_lookup_failure = (
        status in _FIELD_ERROR_STATUSES
        or stage in _FIELD_ERROR_STAGES
        or any(tok in effective_error.lower() for tok in ("not found", "не найден", "скрыт", "hidden", "invisible"))
        or _is_field_selector_error(status, effective_error)
    )
    if looks_like_lookup_failure and status not in ("assertion_failed", "unexpected_dialog", "command_error"):
        controls = collect_visible_controls(report, interaction)
        if not controls and isinstance(report.get("scenarios"), list):
            failed_scen = next((s for s in report["scenarios"] if isinstance(s, dict) and not s.get("ok")), None)
            if failed_scen:
                controls = collect_visible_controls(failed_scen, None)
        if controls:
            if isinstance(target_name, str) and target_name.strip():
                similar = find_similar_controls(target_name, controls)
                if similar:
                    diag["similarFields"] = similar
            diag["visibleFields"] = [name for name, _ in controls[:_MAX_VISIBLE_FIELDS]]
            if _is_field_selector_error(status, effective_error):
                diag["error"] = _append_available_fields_to_error(effective_error, controls)

    # 3c. Progress diagnostics on timeout/interrupted runs (from manager-progress.json).
    last_inter = report.get("lastInteraction")
    if isinstance(last_inter, dict) and status in ("timeout", "driver_failed", "client_exited"):
        obs = last_inter.get("observations")
        completed_n = len(obs) if isinstance(obs, list) else 0
        diag["completedSteps"] = completed_n
        src_steps = step_list if isinstance(step_list, list) else (
            report.get("steps") if isinstance(report.get("steps"), list) else None
        )

        def _brief_step(num: int, raw_step: Any, fallback_action: Any = None) -> dict:
            info: dict[str, Any] = {"step": num}
            if isinstance(raw_step, dict):
                if raw_step.get("action"):
                    info["action"] = raw_step["action"]
                for target_key in ("field", "button_name", "button", "cell"):
                    if raw_step.get(target_key):
                        info[target_key] = raw_step[target_key]
            elif fallback_action:
                info["action"] = str(fallback_action)
            return info

        if completed_n > 0:
            last_raw = src_steps[completed_n - 1] if (src_steps and completed_n <= len(src_steps)) else None
            last_obs_act = obs[-1].get("action") if (isinstance(obs, list) and isinstance(obs[-1], dict)) else None
            diag["lastCompletedStep"] = _brief_step(completed_n, last_raw, last_obs_act)
        cur_step = last_inter.get("step")
        if isinstance(cur_step, int) and cur_step >= 1:
            cur_raw = src_steps[cur_step - 1] if (src_steps and cur_step <= len(src_steps)) else None
            cur_info = _brief_step(cur_step, cur_raw, last_inter.get("stage"))
            diag["timedOutAtStep"] = cur_info
            if status == "timeout":
                target_part = next(
                    (f" {k}={cur_info[k]!r}" for k in ("field", "button_name", "button", "cell") if k in cur_info),
                    "",
                )
                act_part = cur_info.get("action") or last_inter.get("stage") or "unknown"
                diag.setdefault(
                    "hint",
                    f"Timed out during step {cur_step} ({act_part}{target_part}); {completed_n} step(s) completed.",
                )

    return diag


def promote_web_messages(target: dict) -> None:
    """Surface non-empty panel messages from webForm onto the scenario/report root so truncation of
    large webForm trees never hides messages emitted during steps."""
    if "messages" not in target:
        web_form = target.get("webForm")
        if isinstance(web_form, dict):
            panel_msgs = web_form.get("messages")
            if isinstance(panel_msgs, list) and panel_msgs:
                target["messages"] = list(panel_msgs)
    scenarios = target.get("scenarios")
    if isinstance(scenarios, list):
        for entry in scenarios:
            if isinstance(entry, dict) and "messages" not in entry:
                entry_wf = entry.get("webForm")
                if isinstance(entry_wf, dict):
                    entry_msgs = entry_wf.get("messages")
                    if isinstance(entry_msgs, list) and entry_msgs:
                        entry["messages"] = list(entry_msgs)


def order_dict_keys(payload: dict, *, leading: tuple[str, ...] = (), extra_trailing: tuple[str, ...] = ()) -> dict:
    ordered: dict = {}
    for key in leading:
        if key in payload:
            ordered[key] = payload[key]
    for key in _PRIORITY_KEYS:
        if key in payload and key not in ordered:
            ordered[key] = payload[key]
    for key in _COMPACT_KEYS:
        if key in payload and key not in ordered:
            ordered[key] = payload[key]
    trailing_keys = (*_TRAILING_KEYS, *extra_trailing)
    trailing_set = set(trailing_keys)
    for key, value in payload.items():
        if key not in ordered and key not in trailing_set:
            ordered[key] = value
    for key in trailing_keys:
        if key in payload and key not in ordered:
            ordered[key] = payload[key]
    return ordered


def order_report_keys(payload: dict) -> dict:
    """Return a copy of `payload` with diagnostic keys first and large trees/reads/logs last."""
    ordered = order_dict_keys(payload)
    if isinstance(ordered.get("scenarios"), list):
        ordered["scenarios"] = [
            order_dict_keys(item, leading=("name",), extra_trailing=("observations",))
            if isinstance(item, dict) else item
            for item in ordered["scenarios"]
        ]
    if isinstance(ordered.get("phases"), list):
        ordered["phases"] = [
            order_dict_keys(item, leading=("name", "phase"), extra_trailing=("observations",))
            if isinstance(item, dict) else item
            for item in ordered["phases"]
        ]
    return ordered


def _deduplicate_notifications(items: list) -> list[dict]:
    from . import web_dom_runner

    fn = facade_attr("edt_bridge_mcp.native_web", "deduplicate_notifications", web_dom_runner.deduplicate_notifications)
    return fn(items)


class DiagnosticReducer:
    """Reduces a raw test-form run report into a concise, priority-ordered tool answer."""

    @staticmethod
    def collect_visible_controls(report: dict, interaction: dict | None) -> list[tuple[str, str]]:
        return collect_visible_controls(report, interaction)

    @staticmethod
    def find_similar_controls(target: str, controls: list[tuple[str, str]]) -> list[str]:
        return find_similar_controls(target, controls)

    @staticmethod
    def extract(report: dict, *, steps: list | None = None) -> dict:
        return extract_failure_diagnostics(report, steps=steps)

    @staticmethod
    def reduce(report: dict, *, details: bool = False, steps: list | None = None) -> dict:
        """Reduce ``report`` into the MCP tool answer, placing failure diagnostics first."""
        diag = extract_failure_diagnostics(report, steps=steps)
        if details or report.get("status") not in VERDICTS:
            merged = dict(report)
            if isinstance(merged.get("scenarios"), list):
                merged["scenarios"] = [dict(item) if isinstance(item, dict) else item for item in merged["scenarios"]]
            _enrich_scenario_entries(merged)
            promote_web_messages(merged)
            for key, value in diag.items():
                if key in ("error", "eventLogErrors"):
                    merged[key] = value
                else:
                    merged.setdefault(key, value)
            _deduplicate_report_notifications(merged)
            return order_report_keys(merged)
        short = {key: report[key] for key in _ANSWER_KEYS if key in report}
        if isinstance(short.get("scenarios"), list):
            short["scenarios"] = [dict(item) if isinstance(item, dict) else item for item in short["scenarios"]]
        _enrich_scenario_entries(short)
        for key, value in diag.items():
            if key in ("error", "eventLogErrors"):
                short[key] = value
            else:
                short.setdefault(key, value)
        if report.get("ok"):
            short.pop("stage", None)
        interaction = report.get("interaction")
        if isinstance(interaction, dict):
            if "messages" not in short and isinstance(interaction.get("messages"), list):
                short["messages"] = interaction["messages"]
            if "notifications" not in short and isinstance(interaction.get("notifications"), list):
                notifs = _deduplicate_notifications(interaction["notifications"])
                if notifs:
                    short["notifications"] = notifs
            if not report.get("ok"):
                kept = {key: value for key, value in interaction.items()
                        if key not in ("observedForm", "observedTitle", "timingMarks", "scenarios", "notifications")}
                if kept:
                    short["interaction"] = kept
        promote_web_messages(short)
        _deduplicate_report_notifications(short)
        log = report.get("eventLog")
        if isinstance(log, dict) and (log.get("errors") or log.get("read") is False):
            short["eventLog"] = log
        short["omitted"] = "the stages, the client environment and the logs: pass details=true"
        return order_report_keys(short)


def answer(report: dict, details: bool = False, *, steps: list | None = None) -> dict:
    """The answer of the tool. A run that reached its verdict answers with the verdict, the assertions, the
    reads, the messages, the window and the errors the platform logged; the stages, the client environment,
    the logs and the echo of the scenario come with details or when the run itself failed.

    Diagnostic fields (ok, status, stage, error, failedStep, actualDialog/dialogText/warningText,
    messages/notifications/answeredWindows, similarFields/visibleFields) always precede large payloads
    (observedFields, reads, scenarios, webForm, logs, screenshotData).
    """
    return DiagnosticReducer.reduce(report, details=details, steps=steps)
