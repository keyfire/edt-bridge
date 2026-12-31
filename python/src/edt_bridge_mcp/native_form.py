"""Check managed forms through the platform's native TestClient mode."""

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
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from . import (event_log, form_view, highlights as form_highlights, i18n, native_cache,
               native_extensions, native_report, native_reports, native_scenario, native_web, pii)
from ._file_copy import fast_copyfile


_SCOPES = ("empty", "fixture", "application")
INTERFACE_FLAGS = {key: "/" + flag for key, flag in native_web.INTERFACE_FLAGS.items()}
DISPLAY_WIDTH, DISPLAY_HEIGHT = native_web.DEFAULT_VIEWPORT
MIN_DISPLAY_SIZE = 240
MAX_DISPLAY_WIDTH, MAX_DISPLAY_HEIGHT = 7680, 4320
_START_FLAGS = ("/DisableStartupDialogs", "/DisableStartupMessages", "/DisableSplash",
                "/AllowExecuteScheduledJobs", "-Off")
_ACCESS_DENIED = (
    "access denied", "insufficient rights", "insufficient access rights",
    "доступ запрещен", "доступ запрещён", "недостаточно прав", "нарушение прав доступа",
)
#: A license that is missing or taken. The free-license texts are those of the platform resources
#: (backbas_ru.res, backbas_root.res): "Не обнаружено свободной лицензии!" / "There are no free licenses!",
#: and the COM connection and server variants "... did not detect any free license!".
_LICENSE_MISSING = ("license not found", "no license found", "не найдена лицензия",
                    "свободной лицензии", "no free licenses", "any free license")
#: The conf.cfg settings the client of the check depends on.
_CONF = "conf.cfg"
_UNSAFE_SETTING = "DisableUnsafeActionProtection"
_LANGUAGE_SETTING = "SystemLanguage"
#: The directory prefix edt_test_form copies its test infobase under.
_RUN_COPY_PREFIX = "edt-bridge-form-run-"
#: The test driver the manager infobase runs: its module is loaded into the manager configuration.
_DRIVER = Path(__file__).with_name("native_form_manager.bsl")
#: Seconds between web-client overlay/error-dialog polls while waiting for the test manager.
_OVERLAY_POLL_INTERVAL = 1.5
#: Seconds a blocking 1C ErrorWindow in the web client must remain unchanged without progress before fail-fast.
_ERROR_WINDOW_STALL_SECONDS = 8.0


class _CheckError(Exception):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


class _Timeline:
    """The seconds of each stage of a run. The stages follow each other on one monotonic clock, so they
    always add up to the total; a stage entered again adds to its seconds, and a failure leaves its time
    with the stage that was running."""

    def __init__(self, on_stage=None):
        self._started = self._mark = time.monotonic()
        self._stage = None
        self._seconds = {}
        self._on_stage = on_stage

    def enter(self, stage):
        now = time.monotonic()
        if self._stage is not None:
            self._seconds[self._stage] = self._seconds.get(self._stage, 0.0) + now - self._mark
        self._stage, self._mark = stage, now
        if stage is not None and self._on_stage is not None:
            self._on_stage(stage)

    def close(self):
        """(total, seconds of each stage) up to now; the running stage ends here."""
        self.enter(None)
        return round(self._mark - self._started, 2), {stage: round(seconds, 2) for stage, seconds in self._seconds.items()}


def _driver_timings(marks):
    """The seconds between the marks the test manager driver records: the connection, the form lookup,
    the command of a button check or each scenario step. The marks of named scenarios carry the number of
    the scenario, and so do their steps and the reopening of the form before each next one. A mark without
    a following one has no end yet (a manager that did not finish) and is left out."""
    if not isinstance(marks, list):
        return None
    marks = [mark for mark in marks if isinstance(mark, dict) and isinstance(mark.get("name"), str)
             and isinstance(mark.get("at"), (int, float)) and not isinstance(mark.get("at"), bool)]
    if len(marks) < 2:
        return None
    timings, steps, reopens = {}, [], []
    for mark, following in zip(marks, marks[1:]):
        seconds = (following["at"] - mark["at"]) / 1000
        if mark["name"] == "step":
            step = {"step": mark.get("step"), "action": mark.get("action"), "seconds": round(seconds, 2)}
            if "scenario" in mark:
                step = {"scenario": mark["scenario"], **step}
            steps.append(step)
        elif mark["name"] == "reopen":
            reopens.append({"scenario": mark.get("scenario"), "seconds": round(seconds, 2)})
        elif mark["name"] != "end":
            timings[mark["name"]] = round(timings.get(mark["name"], 0) + seconds, 2)
    if steps:
        timings["steps"] = steps
    if reopens:
        timings["reopens"] = reopens
    timings["total"] = round((marks[-1]["at"] - marks[0]["at"]) / 1000, 2)
    return timings


def _platform_failure_status(interaction_error, logs, *, connecting=False):
    logs = logs.casefold()
    detail = f"{str(interaction_error).casefold()} {logs}"
    if any(message in detail for message in _ACCESS_DENIED):
        return "access_denied"
    license_detail = detail if connecting else logs
    if any(message in license_detail for message in _LICENSE_MISSING):
        return "license_unavailable"
    return None


def _record_error(report, error, fallback):
    status = "access_denied" if isinstance(error, PermissionError) else getattr(error, "status", fallback)
    report.update(ok=False, status=status, error=str(error))
    report.update(getattr(error, "details", None) or {})


def _is_regular_file(path):
    try:
        return stat.S_ISREG(path.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


def add_arguments(parser):
    parser.add_argument("--platform-bin", type=Path,
                        help=i18n.t("test-form.platform-bin"))
    parser.add_argument("--test-infobase", type=Path,
                        help=i18n.t("test-form.test-infobase"))
    parser.add_argument("--scope", required=True, choices=_SCOPES, help=i18n.t("test-form.scope"))
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--epf", type=Path, help=i18n.t("test-form.epf"))
    target.add_argument("--erf", type=Path, help=i18n.t("test-form.erf"))
    target.add_argument("--navigation-link", help=i18n.t("test-form.navigation-link"))
    parser.add_argument("--print-form", help=i18n.t("test-form.print-form"))
    parser.add_argument("--assigned-command", help=i18n.t("test-form.assigned-command"))
    parser.add_argument("--form-parameters", help=i18n.t("test-form.form-parameters"))
    parser.add_argument("--form", help=i18n.t("test-form.form"))
    parser.add_argument("--form-title", help=i18n.t("test-form.form-title"))
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--button", help=i18n.t("test-form.button"))
    operation.add_argument("--scenario", type=Path, help=i18n.t("test-form.scenario"))
    parser.add_argument("--expect-message", help=i18n.t("test-form.expect-message"))
    parser.add_argument("--user", help=i18n.t("test-form.user"))
    parser.add_argument("--password-env", metavar="VAR", help=i18n.t("test-form.password-env"))
    parser.add_argument("--extension", action="append", default=[], metavar="NAME=PATH",
                        help=i18n.t("test-form.extension"))
    parser.add_argument("--web-client", action="store_true", help=i18n.t("test-form.web-client"))
    parser.add_argument("--web-url", metavar="URL", help=i18n.t("test-form.web-url"))
    parser.add_argument("--allow-external-stand", action="store_true",
                        help=i18n.t("test-form.allow-external-stand"))
    parser.add_argument("--in-place", action="store_true",
                        help=i18n.t("test-form.in-place"))
    parser.add_argument("--interface", choices=INTERFACE_FLAGS, help=i18n.t("test-form.interface"))
    parser.add_argument("--screen", help=i18n.t("test-form.screen"))
    parser.add_argument("--width", type=int, help=i18n.t("test-form.width"))
    parser.add_argument("--height", type=int, help=i18n.t("test-form.height"))
    parser.add_argument("--crop-to-form", action="store_true", help=i18n.t("test-form.crop-to-form"))
    parser.add_argument("--collapse-empty", action="store_true", help=i18n.t("test-form.collapse-empty"))
    parser.add_argument("--output-dir", required=True, type=Path, help=i18n.t("test-form.output-dir"))
    parser.add_argument("--timeout", type=int, default=120, help=i18n.t("test-form.timeout"))


def validate_interface(interface):
    if interface is not None and (not isinstance(interface, str) or interface not in INTERFACE_FLAGS):
        raise ValueError("interface must be taxi or v85.")
    return interface


def resolve_display_size(width=None, height=None, screen=None) -> tuple[int, int, str | None]:
    """Validate and resolve the display/viewport size from a desktop preset, WxH string and/or explicit axes."""
    sw, sh = DISPLAY_WIDTH, DISPLAY_HEIGHT
    canonical_screen = None
    if screen is not None:
        if not isinstance(screen, str):
            raise ValueError("screen must be a WxH string or a desktop preset.")
        sw, sh = form_view.parse_screen_dimensions(screen)
        if not (MIN_DISPLAY_SIZE <= sw <= MAX_DISPLAY_WIDTH and MIN_DISPLAY_SIZE <= sh <= MAX_DISPLAY_HEIGHT):
            raise ValueError(
                f"screen {sw}x{sh} must be within "
                f"{MIN_DISPLAY_SIZE}x{MIN_DISPLAY_SIZE}..{MAX_DISPLAY_WIDTH}x{MAX_DISPLAY_HEIGHT}."
            )
        canonical_screen = f"{sw}x{sh}"
    for axis, value, upper in (("width", width, MAX_DISPLAY_WIDTH), ("height", height, MAX_DISPLAY_HEIGHT)):
        if value is not None and (type(value) is not int or not MIN_DISPLAY_SIZE <= value <= upper):
            raise ValueError(f"{axis} must be an integer from {MIN_DISPLAY_SIZE} to {upper}.")
    return (width if width is not None else sw), (height if height is not None else sh), canonical_screen


_UUID_RE = re.compile(
    r"^(?:[a-fA-F0-9]{32}|[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12})$"
)
_EXTERNAL_KINDS = {
    "ExternalDataProcessor": "ExternalDataProcessor",
    "ВнешняяОбработка": "ExternalDataProcessor",
    "ExternalReport": "ExternalReport",
    "ВнешнийОтчет": "ExternalReport",
}
_APP_KINDS = {
    "DataProcessor": "DataProcessor",
    "Обработка": "DataProcessor",
    "Report": "Report",
    "Отчет": "Report",
    "CommonForm": "CommonForm",
    "ОбщаяФорма": "CommonForm",
    "Constant": "Constant",
    "Константа": "Constant",
}
_REF_DATA_KINDS = {
    "Catalog": "Catalog",
    "Справочник": "Catalog",
    "Document": "Document",
    "Документ": "Document",
    "ChartOfCharacteristicTypes": "ChartOfCharacteristicTypes",
    "ПланВидовХарактеристик": "ChartOfCharacteristicTypes",
    "ChartOfAccounts": "ChartOfAccounts",
    "ПланСчетов": "ChartOfAccounts",
    "ChartOfCalculationTypes": "ChartOfCalculationTypes",
    "ПланВидовРасчета": "ChartOfCalculationTypes",
    "ExchangePlan": "ExchangePlan",
    "ПланОбмена": "ExchangePlan",
    "BusinessProcess": "BusinessProcess",
    "БизнесПроцесс": "BusinessProcess",
    "Task": "Task",
    "Задача": "Task",
}
_REGISTER_DATA_KINDS = {
    "InformationRegister": "InformationRegister",
    "РегистрСведений": "InformationRegister",
    "AccumulationRegister": "AccumulationRegister",
    "РегистрНакопления": "AccumulationRegister",
    "AccountingRegister": "AccountingRegister",
    "РегистрБухгалтерии": "AccountingRegister",
    "CalculationRegister": "CalculationRegister",
    "РегистрРасчета": "CalculationRegister",
}
_LIST_KINDS = {
    **_REF_DATA_KINDS,
    **_REGISTER_DATA_KINDS,
    "DocumentJournal": "DocumentJournal",
    "ЖурналДокументов": "DocumentJournal",
}
_CONFIG_KINDS = {**_APP_KINDS, **_LIST_KINDS}
_ALL_FORM_KINDS = {**_EXTERNAL_KINDS, **_CONFIG_KINDS}
_STANDARD_LIST_OBJECT_FORMS = {
    "ObjectForm": "ObjectForm",
    "ФормаОбъекта": "ObjectForm",
    "ListForm": "ListForm",
    "ФормаСписка": "ListForm",
    "ChoiceForm": "ChoiceForm",
    "ФормаВыбора": "ChoiceForm",
    "FolderForm": "FolderForm",
    "ФормаГруппы": "FolderForm",
    "FolderChoiceForm": "FolderChoiceForm",
    "ФормаВыбораГруппы": "FolderChoiceForm",
    "RecordForm": "RecordForm",
    "ФормаЗаписи": "RecordForm",
}
_STANDARD_NAV_COMMANDS = frozenset({
    "Create", "Создать",
    "CreateFolder", "СоздатьГруппу",
    "OpenList", "ОткрытьСписок",
    "Open", "Открыть",
})
_EXTERNAL_CANONICAL = frozenset({"ExternalDataProcessor", "ExternalReport"})
_CONFIG_AUTO_FORM_KINDS = frozenset({"Report", "DataProcessor", "Constant"})
_LIST_CANONICAL = frozenset(_LIST_KINDS.values())
PRINT_FORM_CANONICAL_FQN = "CommonForm.ПечатьДокументов"
_PRINT_FORM_CANONICAL_KEY = ("CommonForm", "печатьдокументов", None)
_MAX_PRINT_FORM_OBJECTS = 64


def _parse_print_form_object_ref(link):
    """Validate an e1cib/data/<Kind>.<Name>?ref=<uuid> link and derive both nav-link and RFC UUID strings."""
    if not isinstance(link, str) or not link or any(ch in link for ch in " \t\r\n#\x00"):
        raise ValueError(
            f"Invalid printForm.objects entry {link!r}: expected e1cib/data/<Kind>.<Name>?ref=<uuid>."
        )
    path_part, sep, query_part = link.partition("?")
    segments = path_part.split("/")
    if len(segments) != 3 or segments[0] != "e1cib" or segments[1] != "data" or sep != "?":
        raise ValueError(
            f"Invalid printForm.objects entry {link!r}: expected e1cib/data/<Kind>.<Name>?ref=<uuid>."
        )
    obj_parts = segments[2].split(".")
    if len(obj_parts) != 2 or not obj_parts[1].isidentifier():
        raise ValueError(
            f"Invalid printForm.objects entry {link!r}: expected e1cib/data/<Kind>.<Name>?ref=<uuid>."
        )
    raw_kind, obj_name = obj_parts
    ref_canonical = _REF_DATA_KINDS.get(raw_kind)
    if ref_canonical is None:
        raise ValueError(
            f"Unsupported metadata kind {raw_kind!r} in printForm.objects: expected Document, Catalog, "
            "BusinessProcess, Task, ChartOfCharacteristicTypes, ChartOfAccounts, ChartOfCalculationTypes, or ExchangePlan."
        )
    ref_match = re.fullmatch(r"ref=([^&]+)", query_part)
    if not ref_match or not _UUID_RE.fullmatch(ref_match[1]):
        raise ValueError(
            f"Invalid ref parameter in printForm.objects entry {link!r}: expected a 32-hex or hyphenated UUID."
        )
    raw_ref = ref_match[1]
    prefer_std = "-" in raw_ref
    compact = raw_ref.replace("-", "").lower()
    uuid_std = f"{compact[0:8]}-{compact[8:12]}-{compact[12:16]}-{compact[16:20]}-{compact[20:32]}"
    uuid_nav = f"{compact[24:32]}-{compact[20:24]}-{compact[16:20]}-{compact[0:4]}-{compact[4:16]}"
    return {
        "kind": ref_canonical,
        "name": obj_name,
        "uuidNav": uuid_nav,
        "uuidStd": uuid_std,
        "preferStd": prefer_std,
        "link": f"e1cib/data/{ref_canonical}.{obj_name}?ref={compact}",
    }


def normalize_print_form_spec(raw):
    """Validate and normalize printForm argument (True, JSON string, or {command?, objects?})."""
    if raw is None:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            raise ValueError("printForm must be true or a JSON object {command?, objects?}.")
        if text.lower() == "true":
            raw = True
        else:
            try:
                raw = json.loads(text)
            except json.JSONDecodeError as error:
                raise ValueError(f"printForm must be true or valid JSON object {{command?, objects?}}: {error}.") from error
    if raw is True:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("printForm must be true or an object {command?, objects?}.")
    extra = sorted(set(raw) - {"command", "objects"})
    if extra:
        raise ValueError(f"printForm has unexpected keys ({', '.join(extra)}): allowed keys are command, objects.")
    result = {}
    if "command" in raw and raw["command"] is not None:
        cmd = raw["command"]
        if not isinstance(cmd, str) or not cmd.strip() or len(cmd.strip()) > 512 or any(ch in cmd for ch in "\r\n\x00"):
            raise ValueError("printForm.command must be a nonempty single-line string of up to 512 characters.")
        result["command"] = cmd.strip()
    if "objects" in raw and raw["objects"] is not None:
        objs = raw["objects"]
        if not isinstance(objs, list):
            raise ValueError("printForm.objects must be an array of e1cib/data/<Kind>.<Name>?ref=<uuid> links.")
        if len(objs) > _MAX_PRINT_FORM_OBJECTS:
            raise ValueError(f"printForm.objects may contain at most {_MAX_PRINT_FORM_OBJECTS} links.")
        result["objects"] = [_parse_print_form_object_ref(item) for item in objs]
    return result


def resolve_print_form_scenarios(base_spec, scenarios):
    """Resolve per-scenario printForm specs (merging top-level printForm with each scenario's override)."""
    has_any = base_spec is not None or any(
        isinstance(item, dict) and "printForm" in item for item in (scenarios or ())
    )
    if not has_any:
        return None
    resolved = []
    for item in scenarios:
        merged = dict(base_spec or {})
        if "printForm" in item:
            try:
                override = normalize_print_form_spec(item["printForm"])
            except ValueError as error:
                raise ValueError(f"Scenario {item['name']!r}: {error}") from error
            if override is not None:
                merged.update(override)
        resolved.append(merged)
    return resolved


def normalize_assigned_command_spec(raw):
    """Validate and normalize assignedCommand argument (True, JSON string, or {command?, objects?})."""
    if raw is None:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            raise ValueError("assignedCommand must be true or a JSON object {command?, objects?}.")
        if text.lower() == "true":
            raw = True
        else:
            try:
                raw = json.loads(text)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"assignedCommand must be true or valid JSON object {{command?, objects?}}: {error}."
                ) from error
    if raw is True:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("assignedCommand must be true or an object {command?, objects?}.")
    extra = sorted(set(raw) - {"command", "objects"})
    if extra:
        raise ValueError(
            f"assignedCommand has unexpected keys ({', '.join(extra)}): allowed keys are command, objects."
        )
    result = {}
    if "command" in raw and raw["command"] is not None:
        cmd = raw["command"]
        if not isinstance(cmd, str) or not cmd.strip() or len(cmd.strip()) > 512 or any(ch in cmd for ch in "\r\n\x00"):
            raise ValueError("assignedCommand.command must be a nonempty single-line string of up to 512 characters.")
        result["command"] = cmd.strip()
    if "objects" in raw and raw["objects"] is not None:
        objs = raw["objects"]
        if not isinstance(objs, list):
            raise ValueError("assignedCommand.objects must be an array of e1cib/data/<Kind>.<Name>?ref=<uuid> links.")
        if len(objs) > _MAX_PRINT_FORM_OBJECTS:
            raise ValueError(f"assignedCommand.objects may contain at most {_MAX_PRINT_FORM_OBJECTS} links.")
        result["objects"] = [_parse_print_form_object_ref(item) for item in objs]
    return result


def resolve_assigned_command_scenarios(base_spec, scenarios):
    """Resolve per-scenario assignedCommand specs."""
    has_any = base_spec is not None or any(
        isinstance(item, dict) and "assignedCommand" in item for item in (scenarios or ())
    )
    if not has_any:
        return None
    resolved = []
    for item in scenarios:
        merged = dict(base_spec or {})
        if "assignedCommand" in item:
            try:
                override = normalize_assigned_command_spec(item["assignedCommand"])
            except ValueError as error:
                raise ValueError(f"Scenario {item['name']!r}: {error}") from error
            if override is not None:
                merged.update(override)
        resolved.append(merged)
    return resolved


def _normalize_form_param_value(val, *, depth: int = 0):
    if depth > 6:
        raise ValueError("formParameters nesting depth exceeds 6.")
    if val is None or isinstance(val, (bool, int, float)):
        return val
    if isinstance(val, str):
        if val.startswith("e1cib/data/"):
            return {"__edtBridgeRef": _parse_print_form_object_ref(val)}
        return val
    if isinstance(val, list):
        return [_normalize_form_param_value(item, depth=depth + 1) for item in val]
    if isinstance(val, dict):
        out = {}
        for k, v in val.items():
            if not isinstance(k, str) or not k.strip() or not k.strip().isidentifier():
                raise ValueError(f"formParameters key {k!r} must be a valid 1C identifier.")
            out[k.strip()] = _normalize_form_param_value(v, depth=depth + 1)
        return out
    raise ValueError(f"formParameters contains unsupported value type {type(val).__name__}.")


def normalize_form_parameters(raw):
    """Validate and normalize formParameters dict (resolving e1cib/data/... strings into ref descriptors)."""
    if raw is None:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError(f"formParameters must be a valid JSON object: {error}.") from error
    if not isinstance(raw, dict):
        raise ValueError("formParameters must be an object mapping parameter names to values.")
    if not raw:
        return None
    return _normalize_form_param_value(raw, depth=0)


def _form_key(name):
    if not isinstance(name, str) or not name:
        return None
    parts = name.split(".")
    if len(parts) == 2:
        if _APP_KINDS.get(parts[0]) == "CommonForm" and parts[1].isidentifier():
            return "CommonForm", parts[1].casefold(), None
        return None
    if len(parts) == 3:
        canonical = _ALL_FORM_KINDS.get(parts[0])
        if canonical is None or not parts[1].isidentifier():
            return None
        if parts[2] in ("Form", "Форма") and (
            canonical in ("ExternalReport", "ExternalDataProcessor") or canonical in _CONFIG_AUTO_FORM_KINDS
        ):
            return canonical, parts[1].casefold(), None
        std_form = _STANDARD_LIST_OBJECT_FORMS.get(parts[2])
        if std_form is not None and canonical in _LIST_CANONICAL:
            return canonical, parts[1].casefold(), std_form.casefold()
        return None
    if len(parts) == 4:
        canonical = _ALL_FORM_KINDS.get(parts[0])
        if (canonical is not None and canonical != "CommonForm"
                and parts[2] in ("Form", "Форма") and all(part.isidentifier() for part in parts)):
            return canonical, parts[1].casefold(), parts[3].casefold()
    return None


def validate_form_fqn(name, *, external_suffix=None, print_form=False, assigned_command=False):
    """Validate a managed form FQN and return its normalized key, or raise ValueError with format hints."""
    if name is None or (isinstance(name, str) and not name.strip()):
        if external_suffix in (".epf", ".erf") and not print_form:
            return None
        if print_form:
            raise ValueError(f"form is required: pass {PRINT_FORM_CANONICAL_FQN} for printForm.")
        raise ValueError(
            "form is required: pass the managed form FQN, e.g. "
            "Catalog.<Name>.Form.<FormName>, Document.<Name>.Form.<FormName>, "
            "DataProcessor.<Name>.Form.<FormName>, CommonForm.<FormName> for navigationLink, "
            "or ExternalDataProcessor.<Name>.Form.<FormName> / ExternalReport.<Name>.Form for path."
        )
    if not isinstance(name, str):
        if external_suffix in (".epf", ".erf") and not print_form:
            hint = ("ExternalDataProcessor.<Name>.Form.<FormName>" if external_suffix == ".epf"
                    else "ExternalReport.<Name>.Form.<FormName> or ExternalReport.<Name>.Form")
            raise ValueError(f"Invalid form FQN {name!r}: expected {hint}.")
        raise ValueError(
            f"Invalid form FQN {name!r}: expected Catalog.<Name>.Form.<FormName>, "
            "Document.<Name>.Form.<FormName>, DataProcessor.<Name>.Form.<FormName>, or CommonForm.<FormName>."
        )
    key = _form_key(name.strip())
    if key is None:
        if print_form:
            raise ValueError(f"Invalid form FQN {name!r}: expected {PRINT_FORM_CANONICAL_FQN} for printForm.")
        if external_suffix in (".epf", ".erf") and not assigned_command:
            hint = ("ExternalDataProcessor.<Name>.Form.<FormName>" if external_suffix == ".epf"
                    else "ExternalReport.<Name>.Form.<FormName> or ExternalReport.<Name>.Form")
            raise ValueError(f"Invalid form FQN {name!r}: expected {hint}.")
        raise ValueError(
            f"Invalid form FQN {name!r}: use a fully qualified form name such as "
            "Catalog.<Name>.Form.<FormName>, Document.<Name>.Form.<FormName>, "
            "DataProcessor.<Name>.Form.<FormName>, Report.<Name>.Form, CommonForm.<FormName> "
            "(Russian metadata names are accepted), or ExternalDataProcessor.<Name>.Form.<FormName> / "
            "ExternalReport.<Name>.Form for path."
        )
    if print_form:
        if key != _PRINT_FORM_CANONICAL_KEY:
            raise ValueError(
                f"form {name!r} does not match printForm: use {PRINT_FORM_CANONICAL_FQN} "
                "(or ОбщаяФорма.ПечатьДокументов)."
            )
        return key
    if assigned_command:
        # assignedCommand may open either the external object's own form or a configuration target form
        # (e.g. Document.<Name>.Form.<FormName> for linked_object_creation).
        return key
    if external_suffix == ".epf" and key[0] != "ExternalDataProcessor":
        raise ValueError(
            f"form {name!r} does not match .epf path: use ExternalDataProcessor.<Name>.Form.<FormName> "
            f"(or pass printForm with {PRINT_FORM_CANONICAL_FQN} for an external print form, "
            "or assignedCommand for a BSP assigned command)."
        )
    if external_suffix == ".erf" and key[0] != "ExternalReport":
        raise ValueError(
            f"form {name!r} does not match .erf path: use ExternalReport.<Name>.Form.<FormName> "
            "or ExternalReport.<Name>.Form."
        )
    if external_suffix is None and key[0] in _EXTERNAL_CANONICAL:
        raise ValueError(
            f"form {name!r} names an external object, which cannot be opened with navigationLink; "
            "use a configuration form FQN such as Catalog.<Name>.Form.<FormName>, "
            "Document.<Name>.Form.<FormName>, DataProcessor.<Name>.Form.<FormName>, or CommonForm.<FormName>."
        )
    return key


def _normalize_query_pairs(query, *, allowed_keys=None, normalize_uuids=False):
    """Parse and validate a non-empty key=value[&key=value...] query string without whitespace or fragments."""
    if not query or any(ch in query for ch in " \t\r\n#\x00?"):
        return None
    normalized = []
    for pair in query.split("&"):
        if not pair or "=" not in pair:
            return None
        key, value = pair.split("=", 1)
        if not key or not key.isidentifier() or not value:
            return None
        if allowed_keys is not None and key not in allowed_keys:
            return None
        if normalize_uuids and _UUID_RE.fullmatch(value):
            value = value.replace("-", "")
        normalized.append(f"{key}={value}")
    return "&".join(normalized)


def _validate_navigation_link(link, form):
    if not isinstance(link, str) or not link or any(ch in link for ch in " \t\r\n#\x00"):
        raise _CheckError(
            "invalid_input",
            "Use an internal e1cib/ navigation link (e1cib/data/, e1cib/list/, e1cib/app/, e1cib/command/, "
            "or e1cib/navigationpoint/) matching the selected form.",
        )
    key = _form_key(form)
    is_config_form = key is not None and key[0] not in _EXTERNAL_CANONICAL
    path_part, sep, query_part = link.partition("?")
    segments = path_part.split("/")

    if len(segments) == 3 and segments[0] == "e1cib":
        nav_kind, target = segments[1], segments[2]
        if nav_kind == "data" and sep == "?":
            obj_parts = target.split(".")
            if len(obj_parts) == 2 and obj_parts[1].isidentifier():
                raw_kind, obj_name = obj_parts
                ref_canonical = _REF_DATA_KINDS.get(raw_kind)
                if ref_canonical is not None:
                    ref_match = re.fullmatch(r"ref=([^&]+)", query_part)
                    if (ref_match and _UUID_RE.fullmatch(ref_match[1])
                            and is_config_form and (ref_canonical, obj_name.casefold()) == key[:2]):
                        ref = ref_match[1].replace("-", "")
                        return f"e1cib/data/{raw_kind}.{obj_name}?ref={ref}"
                reg_canonical = _REGISTER_DATA_KINDS.get(raw_kind)
                if reg_canonical is not None:
                    norm_query = _normalize_query_pairs(query_part, normalize_uuids=True)
                    if (norm_query is not None
                            and is_config_form and (reg_canonical, obj_name.casefold()) == key[:2]):
                        return f"e1cib/data/{raw_kind}.{obj_name}?{norm_query}"
        elif nav_kind == "list":
            obj_parts = target.split(".")
            if len(obj_parts) == 2 and obj_parts[1].isidentifier():
                raw_kind, obj_name = obj_parts
                list_canonical = _LIST_KINDS.get(raw_kind)
                if list_canonical is not None and is_config_form and (list_canonical, obj_name.casefold()) == key[:2]:
                    if not sep:
                        return link
                    norm_query = _normalize_query_pairs(query_part, allowed_keys={"stngs"})
                    if norm_query is not None:
                        return f"e1cib/list/{raw_kind}.{obj_name}?{norm_query}"
        elif nav_kind == "app":
            obj_parts = target.split(".")
            if len(obj_parts) == 2 and obj_parts[1].isidentifier():
                raw_kind, obj_name = obj_parts
                app_canonical = _APP_KINDS.get(raw_kind)
                if app_canonical is not None and is_config_form:
                    matches = (key == ("CommonForm", obj_name.casefold(), None)
                               if app_canonical == "CommonForm"
                               else (app_canonical, obj_name.casefold()) == key[:2])
                    if matches:
                        if not sep:
                            return link
                        if app_canonical == "Report":
                            norm_query = _normalize_query_pairs(query_part, allowed_keys={"vrn", "stngs"})
                            if norm_query is not None:
                                return f"e1cib/app/{raw_kind}.{obj_name}?{norm_query}"
        elif nav_kind == "command" and is_config_form:
            cmd_parts = target.split(".")
            norm_query = ""
            query_ok = True
            if sep:
                norm_query = _normalize_query_pairs(query_part, allowed_keys={"cmdprm", "extdata"})
                query_ok = norm_query is not None
            if query_ok and all(part.isidentifier() for part in cmd_parts):
                valid_cmd = False
                if len(cmd_parts) == 2 and cmd_parts[0] in ("CommonCommand", "ОбщаяКоманда"):
                    valid_cmd = True
                elif len(cmd_parts) == 4 and cmd_parts[0] in _CONFIG_KINDS:
                    if cmd_parts[2] in ("Command", "Команда"):
                        valid_cmd = True
                    elif (cmd_parts[2] in ("StandardCommand", "СтандартнаяКоманда")
                          and (_CONFIG_KINDS[cmd_parts[0]], cmd_parts[1].casefold()) == key[:2]):
                        valid_cmd = True
                elif (len(cmd_parts) == 3 and cmd_parts[0] in _CONFIG_KINDS
                      and cmd_parts[2] in _STANDARD_NAV_COMMANDS
                      and (_CONFIG_KINDS[cmd_parts[0]], cmd_parts[1].casefold()) == key[:2]):
                    valid_cmd = True
                if valid_cmd:
                    return f"e1cib/command/{target}?{norm_query}" if sep else link

    if (not sep and len(segments) in (3, 4) and segments[0] == "e1cib"
            and segments[1] == "navigationpoint" and is_config_form):
        section = segments[2]
        if len(segments) == 3 and section.isidentifier():
            return link
        if (len(segments) == 4 and section.isidentifier()
                and all(part.isidentifier() for part in segments[3].split("."))):
            return link

    raise _CheckError(
        "invalid_input",
        "Use an internal e1cib/ navigation link matching the selected form: "
        "e1cib/data/<Kind>.<Name>?ref=<uuid> (use a real object ref from the infobase; all-zero ref "
        "?ref=00000000000000000000000000000000 opens a new object form only when supported by the object/form, "
        "otherwise use e1cib/command/<Kind>.<Name>.StandardCommand.Create; hyphenated UUIDs are accepted; "
        "register records use key=value query pairs), "
        "e1cib/list/<Kind>.<Name>, e1cib/app/<DataProcessor|Report|CommonForm|Constant>.<Name>, "
        "e1cib/command/<CommonCommand.<Name>|<Kind>.<Name>.Command.<Name>>, "
        "or e1cib/navigationpoint/<Section>.",
    )


def _validated_paths(args):
    web_url = getattr(args, "web_url", None)
    allow_external = getattr(args, "allow_external_stand", False) is True
    password_env = getattr(args, "password_env", None)
    if web_url is not None:
        if not allow_external:
            raise _CheckError(
                "invalid_input",
                "Connecting to an external web stand requires explicit opt-in: "
                "pass --allow-external-stand (allowExternalStand=true).",
            )
        try:
            args._web_url = native_web.validate_external_url(web_url)
        except ValueError as error:
            raise _CheckError("invalid_input", str(error)) from error
        if not 1 <= args.timeout <= 900:
            raise _CheckError("invalid_input", "Timeout must be between 1 and 900 seconds.")
        try:
            validate_interface(getattr(args, "interface", None))
            disp_w, disp_h, disp_screen = resolve_display_size(
                getattr(args, "width", None), getattr(args, "height", None), getattr(args, "screen", None))
        except ValueError as error:
            raise _CheckError("invalid_input", str(error)) from error
        args._display_size = (disp_w, disp_h)
        args._display_screen = disp_screen
        key = _form_key(args.form)
        if key is None or key[0] in _EXTERNAL_CANONICAL:
            raise _CheckError(
                "invalid_input",
                "Select a configuration form FQN (e.g. Catalog.<Name>.Form.<FormName> or CommonForm.<Name>) "
                "when using --web-url.",
            )
        if args.form_title is not None and (not args.form_title.strip("*? \t") or "\x00" in args.form_title):
            raise _CheckError("invalid_input", "Use a form title with text in it; * and ? are wildcards.")
        if args.epf or args.erf:
            raise _CheckError("invalid_input", "--epf and --erf cannot be combined with --web-url.")
        if getattr(args, "print_form", None) is not None:
            raise _CheckError("invalid_input", "--print-form cannot be combined with --web-url.")
        if getattr(args, "extension", None):
            raise _CheckError("invalid_input", "--extension cannot be combined with --web-url.")
        if getattr(args, "in_place", False):
            raise _CheckError("invalid_input", "--in-place cannot be combined with --web-url.")
        if args.button is not None or args.expect_message is not None:
            raise _CheckError("invalid_input", "--web-url requires --scenario (button checks are not supported).")
        if not args.scenario:
            raise _CheckError("invalid_input", "--web-url requires --scenario with result assertions.")
        if args.navigation_link is not None:
            args.navigation_link = _validate_navigation_link(args.navigation_link, args.form)
        if password_env is not None:
            env_name = str(password_env).strip()
            environ = getattr(args, "_environ", os.environ)
            if not env_name or env_name not in environ:
                raise _CheckError(
                    "invalid_input",
                    f"Environment variable {env_name!r} (from --password-env) is not set.",
                )
            args._web_password = environ[env_name]
        else:
            args._web_password = None
        args._extensions = []
        output = args.output_dir.resolve()
        if output.exists():
            raise _CheckError("invalid_input", "Select a new output directory that does not exist yet.")
        return None, None, output

    if allow_external:
        raise _CheckError("invalid_input", "--allow-external-stand requires --web-url.")
    if password_env is not None:
        raise _CheckError("invalid_input", "--password-env requires --web-url.")
    if sys.platform != "linux":
        raise _CheckError("unsupported", "The native form check requires isolated Linux with Xvfb.")
    if not 1 <= args.timeout <= 900:
        raise _CheckError("invalid_input", "Timeout must be between 1 and 900 seconds.")
    try:
        validate_interface(getattr(args, "interface", None))
        disp_w, disp_h, disp_screen = resolve_display_size(
            getattr(args, "width", None), getattr(args, "height", None), getattr(args, "screen", None))
    except ValueError as error:
        raise _CheckError("invalid_input", str(error)) from error
    args._display_size = (disp_w, disp_h)
    args._display_screen = disp_screen
    external = args.epf or args.erf
    key = _form_key(args.form) if args.form else None
    if key is None and not external:
        raise _CheckError("invalid_input", "Use the fully qualified managed form name of the selected target.")
    if args.form and key is None:
        raise _CheckError("invalid_input", "Use the fully qualified managed form name of the selected target.")
    # The platform reads * and ? in a title as wildcards. A form title may carry them: the form
    # is still selected by its exact name. A button has no second selector, so it stays exact.
    if args.form_title is not None and (not args.form_title.strip("*? \t") or "\x00" in args.form_title):
        raise _CheckError("invalid_input", "Use a form title with text in it; * and ? are wildcards.")
    if args.button is not None and (not args.button.strip() or any(c in args.button for c in "*?\x00")):
        raise _CheckError("invalid_input", "Use an exact, nonempty button selector.")
    if args.scenario and args.expect_message:
        raise _CheckError("invalid_input", "Use assert_messages inside a scenario instead of --expect-message.")
    if args.platform_bin is None:
        raise _CheckError("invalid_input", "--platform-bin is required unless --web-url is used.")
    if args.test_infobase is None:
        raise _CheckError("invalid_input", "--test-infobase is required unless --web-url is used.")
    base = args.test_infobase.resolve()
    if not _is_regular_file(base / "1Cv8.1CD"):
        raise _CheckError("invalid_input", "The test infobase must contain 1Cv8.1CD.")
    try:
        args._print_form = normalize_print_form_spec(getattr(args, "print_form", None))
        args._assigned_command = normalize_assigned_command_spec(getattr(args, "assigned_command", None))
        args._form_parameters = normalize_form_parameters(getattr(args, "form_parameters", None))
    except ValueError as error:
        raise _CheckError("invalid_input", str(error)) from error
    args._print_forms = None
    args._assigned_commands = None
    if args._print_form is not None and args._assigned_command is not None:
        raise _CheckError("invalid_input", "--print-form and --assigned-command cannot be combined.")
    if args._print_form is not None:
        if not args.epf:
            raise _CheckError("invalid_input", "--print-form requires --epf (external print form .epf).")
        if args.button is not None:
            raise _CheckError("invalid_input", "--print-form requires --scenario (button checks are not supported).")
        if key != _PRINT_FORM_CANONICAL_KEY:
            raise _CheckError(
                "invalid_input",
                f"--print-form requires --form {PRINT_FORM_CANONICAL_FQN} (or ОбщаяФорма.ПечатьДокументов).",
            )
    if args._assigned_command is not None and not external:
        raise _CheckError("invalid_input", "--assigned-command requires --epf or --erf.")
    if external:
        external = external.resolve()
        extension, kind = (".epf", "ExternalDataProcessor") if args.epf else (".erf", "ExternalReport")
        print_form_candidate = (
            bool(args.epf) and key == _PRINT_FORM_CANONICAL_KEY
            and (args._print_form is not None or bool(args.scenario))
        )
        assigned_candidate = args._assigned_command is not None
        if (not _is_regular_file(external) or external.suffix.lower() != extension
                or (key is not None and key[0] != kind and not print_form_candidate and not assigned_candidate)):
            raise _CheckError("invalid_input", "Select an existing EPF/ERF file and its matching main form.")
    else:
        if key[0] in _EXTERNAL_CANONICAL:
            raise _CheckError(
                "invalid_input",
                "Select a configuration form FQN (not an external object) when using navigationLink.",
            )
        if args.navigation_link is not None:
            args.navigation_link = _validate_navigation_link(args.navigation_link, args.form)
        elif not (getattr(args, "web_client", False) and args.scenario):
            raise _CheckError(
                "invalid_input",
                "Use an internal e1cib/ navigation link matching the selected form.",
            )
        if not args.scenario:
            raise _CheckError("invalid_input", "A configuration form requires a scenario with result assertions.")
    args._extensions = native_extensions.parse_extension_specs(
        getattr(args, "extension", None), error_cls=_CheckError, is_regular_file=_is_regular_file)
    output = args.output_dir.resolve()
    if output.is_relative_to(base) or output.exists():
        raise _CheckError("invalid_input", "Select a new output directory outside the test infobase.")
    return base, external, output


def _seconds_left(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise _CheckError("timeout", "The native form check reached its time limit.")
    return remaining


def _stop_group(process):
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=2)
    # The group can still contain a platform subprocess after its leader has exited.
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired as error:
        raise _CheckError("cleanup_failed", "An owned native process did not exit.") from error


def _spawn(stack, argv, env, log, *, pass_fds=()):
    with log.open("wb") as output:
        process = subprocess.Popen(argv, cwd=log.parent, env=env, stdin=subprocess.DEVNULL, stdout=output,
                                   stderr=subprocess.STDOUT, start_new_session=True,
                                   pass_fds=pass_fds)
    stack.callback(_stop_group, process)
    return process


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
            _spawn(stack, [xvfb, "-displayfd", str(write_fd), "-screen", "0", f"{width}x{height}x24",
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


def _log(path):
    if not path.exists():
        return ""
    with path.open("rb") as stream:
        data = stream.read(16_384)
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace").strip()
    return data.decode("utf-8-sig", errors="replace").strip()


def _require_exit(process, deadline, message):
    try:
        code = process.wait(timeout=_seconds_left(deadline))
    except subprocess.TimeoutExpired as error:
        raise _CheckError("timeout", "The native form check reached its time limit.") from error
    if code != 0:
        raise _CheckError("setup_failed", f"{message} (exit code {code}).")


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
    while not _owns_listener(client, port):
        if client.poll() is not None:
            raise _CheckError("startup_failed", "The test client exited before opening its listener.")
        time.sleep(min(0.2, _seconds_left(deadline)))


def _capture(stack, env, root, output, crop_to_form=False, collapse_empty=None):
    image = root / "screenshot.png"
    script = Path(__file__).with_name("_x11_capture.py")
    log = root / "screenshot.log"
    command = [sys.executable, "-B", str(script), str(image)]
    meta_file = None
    if crop_to_form:
        meta_file = root / "screenshot-meta.json"
        command.extend(["--crop-to-form", "--meta", str(meta_file)])
    process = _spawn(stack, command, env, log)
    try:
        _require_exit(process, time.monotonic() + 3, "Could not capture the Xvfb display")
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


def _prepare_web_navigation_scenarios(args, scenarios, *, require_navigation_link=True):
    """Validate and resolve per-scenario form/navigationLink/formTitle for web navigation scenarios."""
    resolved = []
    for item in scenarios:
        name = item["name"]
        eff_form = item.get("form") or args.form
        try:
            validate_form_fqn(eff_form, external_suffix=None)
        except ValueError as error:
            raise _CheckError("invalid_input", f"Scenario {name!r}: {error}") from error
        eff_link = item.get("navigationLink") or args.navigation_link
        norm_link = None
        if eff_link:
            try:
                norm_link = _validate_navigation_link(eff_link, eff_form)
            except _CheckError as error:
                raise _CheckError("invalid_input", f"Scenario {name!r}: {error}") from error
        elif require_navigation_link:
            raise _CheckError(
                "invalid_input",
                f"Scenario {name!r} requires navigationLink (either top-level or inside the scenario).",
            )
        entry = dict(item, form=eff_form)
        if norm_link is not None:
            entry["navigationLink"] = norm_link
        if "formTitle" not in entry and args.form_title is not None:
            entry["formTitle"] = args.form_title
        resolved.append(entry)
    return resolved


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
    if kind is not None:
        return max(_ERROR_WINDOW_STALL_SECONDS, float(wait_seconds) + 5.0)
    return _ERROR_WINDOW_STALL_SECONDS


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
                       freeze=True):
    """Read webForm and optionally capture screenshot for the current browser page state."""
    state = {}
    if not preserve_dialog:
        with contextlib.suppress(Exception):
            dismissed = native_web.dismiss_known_start_dialogs(page, deadline)
            if dismissed:
                state["answeredWindows"] = dismissed
    notifications = native_web.read_notifications(page, args._web_filter, clear=True)
    if notifications:
        state["notifications"] = notifications
    if timeline is not None:
        timeline.enter("formText")
    try:
        columns = {item["name"]: item["columns"] for item in web_observations.get("tables", [])}
        web_form = state["webForm"] = native_web.read_form(
            page, args._web_filter, target_title,
            sheets=web_observations.get("spreadsheets", ()), table_columns=columns,
            panel_messages=web_observations.get("panelMessages", ()),
            panel_truncated=web_observations.get("panelTruncated", False),
            freeze=freeze)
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
            web_highlights = getattr(args, "web_highlights", None)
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
            want_shot = scenario.get("screenshot", screenshot_required)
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


def _merge_scenario_web_states(report, per_scenario_web):
    if not per_scenario_web or not isinstance(report.get("scenarios"), list):
        return
    last_web_form = None
    last_shot_state = None
    for index, entry in enumerate(report["scenarios"]):
        state = per_scenario_web.get(index)
        if not state:
            continue
        for key in ("webForm", "webFormError", "screenshot", "screenshotMasked", "screenshotWithheld",
                    "screenshotError", "screenshotCropped", "screenshotCrop", "collapsedBands", "highlights"):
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
    if last_web_form is not None:
        for key in ("webForm", "webFormError"):
            if key in last_web_form:
                report[key] = last_web_form[key]
        if last_web_form.get("warnings"):
            report.setdefault("warnings", []).extend(last_web_form["warnings"])
    if last_shot_state is not None:
        for key in ("screenshot", "screenshotMasked", "screenshotWithheld", "screenshotError",
                    "screenshotCropped", "screenshotCrop", "collapsedBands", "highlights"):
            if key in last_shot_state:
                report[key] = last_shot_state[key]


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
    pause = time.sleep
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
                    args._web_language, deadline, _spawn, _free_port, _owns_listener,
                    interface=interface, viewport=(disp_w, disp_h))
                client, page, client_id, answered = started[:4]
                port = started[4] if len(started) > 4 else native_web.TEST_PORT
                if answered:
                    # Windows of the configuration over the main window that the bridge answered before File - Open.
                    report["answeredWindows"] = answered
                screenshot_required = getattr(args, "web_screenshot", True)
                pause = lambda seconds: native_web.wait_for_browser(page, seconds)
            else:
                client_env = (_display(stack, xvfb, root / "client-display", deadline)
                              if (disp_w, disp_h) == (DISPLAY_WIDTH, DISPLAY_HEIGHT)
                              else _display(stack, xvfb, root / "client-display", deadline, disp_w, disp_h))
                port = _free_port()
                auth = ["/N" + args.user] if args.user else []
                interface_args = [INTERFACE_FLAGS[interface]] if interface is not None else []
                target = (["/Execute", str(launch_external or external)] if external
                          else ["/URL", args.navigation_link])
                client = _spawn(stack, [*enterprise, *interface_args, "/F" + str(base), *auth, "/TestClient",
                                       f"-TPort{port}", *target, "/Out", str(client_log)],
                                client_env, client_process_log)
                _wait_for_client(client, port, deadline)

            timeline.enter("manager")
            report["stage"] = "form_interaction"
            request = root / "request.json"
            result = root / "manager-result.json"
            # No title: the manager waits for the form by its name.
            payload = {"port": port, "form": args.form, "formTitle": args.form_title or "",
                       "button": args.button or "", "expectedMessage": args.expect_message or "",
                       "waitSeconds": min(10, max(1, int(_seconds_left(deadline) / 2))),
                       "result": str(result), "progress": str(progress)}
            if args.navigation_link:
                payload["navigationLink"] = args.navigation_link
            # The limits of what the driver reads and lists; a button check lists candidate buttons as well.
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
                attempt_started = time.monotonic()
                last_overlay_check = attempt_started
                error_dialog_since = None
                error_dialog_progress_mtime = None
                expected_dialog_dismiss_tried = False
                manager = _spawn(manager_stack, manager_args, manager_env, manager_process_log)
                report["connectAttempts"] += 1
                while not result.is_file():
                    if checkpoint_dir is not None:
                        _service_web_checkpoints(checkpoint_dir, page, args, output, scenarios,
                                                 per_scenario_web, screenshot_required, deadline)
                    if web_action_dir is not None:
                        _service_web_question_actions(web_action_dir, page, deadline)
                    if page is not None and time.monotonic() - last_overlay_check >= _OVERLAY_POLL_INTERVAL:
                        now = time.monotonic()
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
                            stall_limit = _error_dialog_stall_seconds(active_step, payload["waitSeconds"])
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
                                            error_dialog_since = time.monotonic()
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
                                                   + time.monotonic() - attempt_started, 2)
                failed_connects["lastError"] = str(data.get("error") or "")[:300]
                report["failedConnects"] = failed_connects
                pause(min(1, _seconds_left(deadline)))
                _seconds_left(deadline)
                if client.poll() is not None or (page is None and not _owns_listener(client, port)):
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
                _merge_scenario_web_states(report, per_scenario_web)
            elif steps is not None:
                if data["status"] == "scenario_observed":
                    report.update(native_scenario.evaluate(steps, data.get("observations")))
            elif data["status"] == "command_completed":
                messages = data.get("messages")
                if (data.get("clickReturned") is not True or not args.expect_message
                        or not isinstance(messages, list) or args.expect_message not in messages):
                    raise _CheckError("driver_failed", "The test manager did not report the expected result.")
                report["ok"] = True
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
                                _merge_scenario_web_states(report, per_scenario_web)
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
                    if collapse_empty:
                        capture = _capture(stack, client_env, root, output, crop_to_form, collapse_empty)
                    elif crop_to_form:
                        capture = _capture(stack, client_env, root, output, True)
                    else:
                        capture = _capture(stack, client_env, root, output)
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
        report["eventLog"] = _read_event_log(Path(log_base), session_started)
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


def _conf_files(platform):
    """The conf.cfg files the client of the check reads: the version's, the directory its ConfLocation
    names, and the installation root's.

    The platform also reads ~/.1cv8/1C/1cv8/conf/conf.cfg, but the check gives the client a HOME of
    its own, so the file of the person running it is not among them.
    """
    version = platform / "conf" / _CONF
    candidates = [version]
    if _is_regular_file(version):
        location = _read_conf(version).get("conflocation", (None, ""))[1]
        if location:
            candidates.append(Path(location) / _CONF)
    if len(platform.parents) >= 2:
        candidates.append(platform.parents[1] / "conf" / _CONF)
    return [path for path in dict.fromkeys(candidates) if _is_regular_file(path)]


def _read_conf(path):
    """key (case-folded) -> (key, value) of one conf.cfg; the first line of a key wins."""
    settings = {}
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        key, separator, value = line.partition("=")
        key = key.strip()
        if separator and key and not key.startswith("#"):
            settings.setdefault(key.casefold(), (key, value.strip()))
    return settings


def _posix_bre(pattern):
    """A POSIX basic regular expression, the syntax conf.cfg patterns use, as a Python pattern.

    In a basic expression ( ) { } | + ? are plain characters and the escaped forms are the operators.
    """
    converted, index = [], 0
    while index < len(pattern):
        char = pattern[index]
        if char == "\\" and index + 1 < len(pattern):
            following = pattern[index + 1]
            converted.append(following if following in "(){}|" else
                             "\\" + following if following.isdigit() else re.escape(following))
            index += 2
            continue
        converted.append("\\" + char if char in "(){}|+?" else char)
        index += 1
    return re.compile("".join(converted))


def _bre_literal(text):
    return re.sub(r"([\\.\[\]*^$])", r"\\\1", text)


def _client_environment(platform, base):
    """What the conf.cfg files say about the client of this check, for the report and the preflight.

    DisableUnsafeActionProtection lists patterns that are matched against the whole connection string
    of an infobase, File="<path>"; for a file infobase: the platform opened the external object for
    .*/<path>.* and showed the warning for the bare path (measured with 8.5.1.1529 on 12.11.2026).
    Where one matches, the client opens an external data processor or report without the
    unsafe action warning; where none does, it stops at that warning, which nothing in the check can
    answer. SystemLanguage sets the platform interface language, which the captions of the standard
    report form are in. Each setting is taken from the first file that has it.
    """
    files = _conf_files(platform)
    found = {}
    for path in files:
        for folded, (_key, value) in _read_conf(path).items():
            found.setdefault(folded, (value, str(path)))
    connection = f'File="{base}";'
    patterns, source = found.get(_UNSAFE_SETTING.casefold(), ("", None))
    patterns = [pattern for pattern in patterns.split(";") if pattern.strip()]
    matched, invalid = None, []
    for pattern in patterns:
        try:
            if _posix_bre(pattern).fullmatch(connection):
                matched = pattern
                break
        except re.error:
            invalid.append(pattern)
    language, language_source = found.get(_LANGUAGE_SETTING.casefold(), (None, None))
    protection = {"setting": _UNSAFE_SETTING, "patterns": patterns, "source": source,
                  "disabledForTestInfobase": matched is not None}
    if matched is not None:
        protection["matchedPattern"] = matched
    if invalid:
        protection["invalidPatterns"] = invalid
    return {"confFiles": [str(path) for path in files], "connectionString": connection,
            "unsafeActionProtection": protection,
            "systemLanguage": {"setting": _LANGUAGE_SETTING, "value": language, "source": language_source}}


def _suggested_pattern(base):
    if base.parent.name.startswith(_RUN_COPY_PREFIX):
        # edt_test_form works on a fresh copy in a directory with a random suffix.
        return f".*/{_RUN_COPY_PREFIX}.*"
    if base.parent.name.startswith(native_web.COPY_PREFIX):
        return f".*/{native_web.COPY_PREFIX}.*"
    return ".*" + _bre_literal(str(base)) + ".*"


def _require_client_environment(args, platform, base, external, report):
    environment = _client_environment(platform, base)
    report["clientEnvironment"] = environment
    protection = environment["unsafeActionProtection"]
    if protection["disabledForTestInfobase"] or not external:
        return
    if args.user:
        # The flag "Unsafe action protection" of the infobase user disables it as well; the file
        # cannot tell whether the user has it cleared.
        protection["note"] = (f"{_UNSAFE_SETTING} does not cover the test infobase; the check relies on "
                              f"the unsafe action protection flag of user {args.user} being cleared")
        return
    # The file that already holds the setting is the one the patterns are added to; patterns are
    # separated by ";".
    target = protection["source"] or platform / "conf" / _CONF
    advice = (f"Add {_suggested_pattern(base)} to {_UNSAFE_SETTING} in {target}, or sign in with --user whose "
              "unsafe action protection is cleared.")
    if protection["patterns"]:
        # The patterns are matched here by a model of the platform's rules: POSIX basic expressions over
        # the whole connection string. A pattern it misreads must not stop a run the platform would allow,
        # so the run goes on and the report says what to look at if the warning appears.
        protection["warning"] = (f"no {_UNSAFE_SETTING} pattern matches {environment['connectionString']} as the "
                                 "check reads them; if the client stops at the unsafe action warning, " + advice)
        return
    looked = [platform / "conf"] + ([platform.parents[1] / "conf"] if len(platform.parents) >= 2 else [])
    read = ", ".join(environment["confFiles"]) or f"no {_CONF} in " + " or ".join(map(str, looked))
    raise _CheckError(
        "client_environment",
        f"no {_CONF} the client reads sets {_UNSAFE_SETTING}, so the client would stop at the unsafe action "
        f"warning when it opens the external object in {environment['connectionString']}. {advice} "
        f"Read: {read}.")


def _setup_logs(root):
    """What the platform wrote while one attempt prepared the manager infobase: the designer's own
    log (/Out), the output of the designer process and the log of ibcmd."""
    logs = {}
    for key, name in (("designerLog", "designer.log"), ("designerProcessLog", "designer-process.log"),
                      ("setupLog", "ibcmd.log")):
        detail = _log(root / name)
        if detail:
            logs[key] = detail
    return logs


def _require_setup_exit(process, deadline, message, root):
    """_require_exit for a step of the manager setup: a refusal carries what the platform wrote about
    the cause, not only the exit code. A designer that fails early leaves /Out empty and says why in
    its own output."""
    try:
        _require_exit(process, deadline, message)
    except _CheckError as error:
        if error.status != "setup_failed":
            raise
        logs = _setup_logs(root)
        detail = "; ".join(f"{key}: {' '.join(logs[key].split())[:800]}" for key in
                           ("designerLog", "designerProcessLog", "setupLog") if key in logs)
        raise _CheckError("setup_failed", f"{error} {detail or 'The platform wrote nothing about the cause.'}") from None


def _format_version(driver):
    """The format version of the exported manager configuration, which the report launcher is written in."""
    try:
        return ET.parse(driver / "Configuration.xml").getroot().attrib.get("version")
    except (OSError, ET.ParseError):
        return None


def _prepare_manager(args, external, ibcmd, client_exe, stack, manager_env, root, deadline, report, *,
                     refresh=None):
    """Create the manager infobase in root, load the test driver into it and, for a report, build its
    launcher. Returns the manager infobase and the external object the client opens.

    The manager infobase is the same for every run of a platform build, so it comes from the cache when
    the cache has it (native_cache); the target metadata and the report launcher belong to the target.
    `refresh` names why a cached infobase must not be used: it is built again and replaces the entry."""
    timeline = _timeline(args)
    timeline.enter("managerInfobase")
    report["stage"] = "manager_setup"
    manager_base = root / "manager-infobase"
    designer_log = root / "designer.log"
    process_log = root / "designer-process.log"
    cache, why = native_cache.entry(client_exe, _DRIVER)
    manifest = None
    if cache is None:
        cache_report = {"status": "off", "reason": why}
    else:
        cache_report = {"key": cache.path.name, "path": str(cache.path)}
        if refresh is None:
            try:
                manifest, why = cache.take(manager_base)
            except OSError as error:
                manifest, why = None, f"unreadable: {error}"
    report["managerCache"] = cache_report
    if manifest is not None:
        cache_report["status"] = "hit"
    else:
        if cache is not None:
            # Until the new infobase is stored: a setup that fails before then still says why it built one.
            cache_report.update(status="miss", reason=refresh or why)
        create = _spawn(stack, [str(ibcmd), "infobase", "--data=" + str(root / "ibcmd-data"),
                                "--db-path=" + str(manager_base), "create"],
                        manager_env, root / "ibcmd.log")
        _require_setup_exit(create, deadline, "Could not create the manager infobase", root)
        if not (manager_base / "1Cv8.1CD").is_file():
            raise _CheckError("setup_failed", "The platform did not create the manager infobase.")

    designer = [str(client_exe), "DESIGNER", "/F" + str(manager_base), *_START_FLAGS]
    standard_report_form = False
    print_form_spec = getattr(args, "_print_form", None)
    print_form_specs = getattr(args, "_print_forms", None)
    is_print_form = print_form_spec is not None or print_form_specs is not None
    assigned_cmd_spec = getattr(args, "_assigned_command", None)
    assigned_cmd_specs = getattr(args, "_assigned_commands", None)
    is_assigned_command = assigned_cmd_spec is not None or assigned_cmd_specs is not None
    form_parameters = getattr(args, "_form_parameters", None)
    launcher_form_name = ""
    if external:
        timeline.enter("targetMetadata")
        report["stage"] = "target_metadata"
        metadata = _export_target(stack, ibcmd, designer, root, manager_base, external, manager_env, deadline, report)
        ext_kind = "ExternalReport" if args.erf else "ExternalDataProcessor"
        try:
            properties = ET.parse(metadata).find("./{*}" + ext_kind + "/{*}Properties")
            default = properties.findtext("{*}DefaultForm", "").strip() if properties is not None else ""
            obj_name = properties.findtext("{*}Name", "").strip() if properties is not None else ""
        except PermissionError:
            raise
        except (OSError, ET.ParseError) as error:
            raise _CheckError("metadata_unavailable", "The platform did not export readable external object metadata.") from error
        if is_print_form:
            if properties is None:
                raise _CheckError("metadata_unavailable", "The platform did not export readable external data processor metadata.")
        elif is_assigned_command:
            if properties is None:
                raise _CheckError("metadata_unavailable", "The platform did not export readable external object metadata.")
            if default and _form_key(default) is not None and _form_key(default)[2]:
                launcher_form_name = default.rsplit(".", 1)[1]
            if not args.form:
                if default:
                    args.form = default
                    report["form"] = default
                elif obj_name:
                    args.form = f"{ext_kind}.{obj_name}.Form"
                    report["form"] = args.form
        else:
            if not args.form:
                if default:
                    args.form = default
                    report["form"] = default
                elif ext_kind == "ExternalReport" and properties is not None and obj_name and properties.findtext("{*}MainDataCompositionSchema", "").strip():
                    args.form = f"ExternalReport.{obj_name}.Form"
                    report["form"] = args.form
                else:
                    report["defaultForm"] = default
                    raise _CheckError(
                        "form_not_default",
                        "This external object declares no DefaultForm; pass form, printForm, or assignedCommand.",
                    )
            form_key = _form_key(args.form)
            kind, object_name, form_name = form_key
            if form_name is None and properties is not None and not default:
                standard_report_form = (
                    properties.findtext("{*}Name", "").casefold() == object_name
                    and bool(properties.findtext("{*}MainDataCompositionSchema", "").strip())
                )
            explicit_main_form = form_name is not None and _form_key(default) == form_key
            if not (standard_report_form or explicit_main_form):
                report["defaultForm"] = default
                raise _CheckError("form_not_default", "Select the main managed form declared by this external object.")
            if form_name is not None:
                launcher_form_name = args.form.rsplit(".", 1)[1]

    if manifest is None:
        format_version = _build_manager(stack, designer, root, manager_env, deadline, timeline, report)
        if cache is not None:
            _store_manager(cache, manager_base, format_version, cache_report, refresh or why)
    else:
        format_version = manifest["formatVersion"]

    launch_external = external
    scenario = getattr(args, "_scenario", None)
    named = isinstance(scenario, dict) and "scenarios" in scenario
    if (is_print_form or is_assigned_command or bool(form_parameters)
            or (args.erf and not getattr(args, "_web_filter", None)) or (external and named)):
        # A print form, assigned command, parameterized form or report is opened by the launcher;
        # a regular data processor also uses it when named scenarios need the form reopened between them.
        timeline.enter("reportLauncher")
        report["stage"] = "report_launcher_setup"
        launcher = root / "report-loader"
        launcher.mkdir()
        if not format_version:
            raise _CheckError("setup_failed", "The exported manager configuration names no format version.")
        kind = "ExternalReport" if args.erf else "ExternalDataProcessor"
        web_paths = getattr(args, "_web_paths", None)
        launcher_target = external
        request_dir = None
        if web_paths is not None:
            # Apache's www-data worker runs OnCreateAtServer of the launcher and cannot read files inside
            # a root-owned 0700 directory: stage the target and request file inside the web temp root.
            request_dir, launcher_target = native_web.stage_launcher_files(web_paths[0], external)
        launcher_xml = native_report.write_launcher(
            launcher, launcher_target,
            "" if (standard_report_form or is_print_form) else launcher_form_name,
            format_version,
            kind=kind, request_dir=request_dir,
            print_form=print_form_spec if not print_form_specs else None,
            print_forms=print_form_specs,
            form_parameters=form_parameters,
            assigned_command=assigned_cmd_spec if not assigned_cmd_specs else None,
            assigned_commands=assigned_cmd_specs)
        if web_paths is not None:
            native_web.allow_worker_read(request_dir / "report-request.json")
        args._launcher_form = native_report.launcher_form(
            native_report.REPORT_LAUNCHER if args.erf else native_report.FORM_LAUNCHER)
        launch_external = root / "report-loader.epf"
        build = _spawn(stack, [*designer, "/LoadExternalDataProcessorOrReportFromFiles",
                              str(launcher_xml), str(launch_external), "/Out", str(designer_log)],
                       manager_env, process_log)
        _require_setup_exit(build, deadline, "Could not build the report launcher", root)
        if not _is_regular_file(launch_external):
            raise _CheckError("setup_failed", "Designer did not build the report launcher.")
    return manager_base, launch_external


def _export_target(stack, ibcmd, designer, root, manager_base, external, manager_env, deadline, report):
    """Export the metadata of the external object; returns the main XML file.

    ibcmd exports an .epf or .erf the same way the designer does (<path>.xml next to a directory) in
    about a second, the designer takes about ten: 0.9 s against 11.1 s with 8.5.1.1529 on 13.11.2026.
    The designer stays the way when ibcmd does not manage."""
    exported = root / "target-ibcmd"
    export = _spawn(stack, [str(ibcmd), "config", "export", "--data=" + str(root / "ibcmd-data"),
                            "--db-path=" + str(manager_base), "--file=" + str(external), str(exported)],
                    manager_env, root / "ibcmd.log")
    try:
        _require_exit(export, deadline, "ibcmd could not export the external object")
        if not exported.with_suffix(".xml").is_file():
            raise _CheckError("setup_failed", "ibcmd exported no metadata file")
    except _CheckError as error:
        if error.status != "setup_failed":
            raise
        detail = " ".join(_log(root / "ibcmd.log").split())[:800]
        ibcmd_error = f"{error} {detail}".strip()
    else:
        report["targetMetadata"] = {"source": "ibcmd"}
        return exported.with_suffix(".xml")
    metadata = root / "target.xml"
    export = _spawn(stack, [*designer, "/DumpExternalDataProcessorOrReportToFiles",
                            str(metadata), str(external), "/Out", str(root / "designer.log")],
                    manager_env, root / "designer-process.log")
    report["targetMetadata"] = {"source": "designer", "ibcmdError": ibcmd_error}
    _require_setup_exit(export, deadline, "Could not read the selected external object metadata", root)
    return metadata


def _build_manager(stack, designer, root, manager_env, deadline, timeline, report):
    """Load the test driver into the new manager infobase; returns the format version of its configuration."""
    timeline.enter("managerInfobase")
    report["stage"] = "manager_setup"
    designer_log = root / "designer.log"
    process_log = root / "designer-process.log"
    driver = root / "driver"
    driver.mkdir()
    dump = _spawn(stack, [*designer, "/DumpConfigToFiles", str(driver), "-Format", "Hierarchical",
                          "/Out", str(designer_log)], manager_env, process_log)
    _require_setup_exit(dump, deadline, "Could not export the empty manager configuration", root)
    if not (driver / "Configuration.xml").is_file():
        raise _CheckError("setup_failed", "Designer did not export the manager configuration.")
    module = driver / "Ext/ManagedApplicationModule.bsl"
    module.parent.mkdir(exist_ok=True)
    shutil.copyfile(_DRIVER, module)
    for command in (["/LoadConfigFromFiles", str(driver)], ["/UpdateDBCfg"]):
        load = _spawn(stack, [*designer, *command, "/Out", str(designer_log)], manager_env, process_log)
        _require_setup_exit(load, deadline, "Could not prepare the temporary manager configuration", root)
    return _format_version(driver)


def _store_manager(cache, manager_base, format_version, cache_report, why):
    """Keep the prepared manager infobase for the next checks. A cache that cannot be written costs the
    next check a setup, not this one its result. `why` is why the entry was not used: missing on the
    first check of a build, otherwise what was wrong with it."""
    rebuilt = bool(why) and why != "missing"
    try:
        if not format_version:
            raise OSError("the exported manager configuration names no format version")
        if rebuilt:
            cache.discard()
        cache.put(manager_base, format_version)
    except OSError as error:
        cache_report.update(status="storeFailed", error=str(error))
        return
    if rebuilt:
        cache_report.update(status="rebuilt", reason=why)
    else:
        cache_report.pop("reason", None)
        cache_report["status"] = "stored"


def _timeline(args):
    """The timeline of the run: run() starts it, a check called on its own gets one of its own."""
    timeline = getattr(args, "_timeline", None)
    if timeline is None:
        timeline = args._timeline = _Timeline()
    return timeline


def _native_check(args, base, external, output, report):
    timeline = _timeline(args)
    platform = args.platform_bin.resolve()
    client_exe, ibcmd = (platform / name for name in ("1cv8", "ibcmd"))
    xvfb = shutil.which("Xvfb")
    if not client_exe.is_file() or not ibcmd.is_file() or not xvfb:
        raise _CheckError("dependency_missing", "The check requires 1cv8, ibcmd, Xvfb and libX11.")
    report["stage"] = "client_environment"
    web_client = getattr(args, "_web_filter", None) is not None
    extensions = getattr(args, "_extensions", None)
    if extensions is None:
        extensions = native_extensions.parse_extension_specs(
            getattr(args, "extension", None), error_cls=_CheckError, is_regular_file=_is_regular_file)
    in_place = bool(getattr(args, "in_place", False))
    needs_copy = not web_client and bool(extensions) and not getattr(args, "_infobase_is_copy", False) and not in_place
    if not web_client and not needs_copy:
        _require_client_environment(args, platform, base, external, report)

    deadline = time.monotonic() + args.timeout
    with tempfile.TemporaryDirectory(prefix="edt-bridge-form-") as temporary, contextlib.ExitStack() as stack:
        root = Path(temporary)
        attempt_root = root
        owns_copy = False
        started = datetime.datetime.now()
        try:
            if web_client:
                report["stage"] = "web_publication"
                started = datetime.datetime.now()
                if in_place:
                    args._web_paths = native_web.use_infobase_in_place(stack, base)
                    base = args._web_paths[1]
                else:
                    timeline.enter("infobaseCopy")
                    args._web_paths = native_web.copy_infobase(stack, base)
                    base = args._web_paths[1]
                    owns_copy = True
                report["stage"] = "client_environment"
                _require_client_environment(args, platform, base, external, report)
                args._web_language = report["clientEnvironment"]["systemLanguage"]["value"] or "en"
            elif needs_copy:
                timeline.enter("infobaseCopy")
                started = datetime.datetime.now()
                copy_root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=_RUN_COPY_PREFIX)))
                copy = copy_root / "infobase"
                copy.mkdir()
                fast_copyfile(base / "1Cv8.1CD", copy / "1Cv8.1CD")
                base = copy
                owns_copy = True
                report["stage"] = "client_environment"
                _require_client_environment(args, platform, base, external, report)
            if extensions:
                report["stage"] = "extensions"
                timeline.enter("extensions")
                ext_root = root / "extensions"
                ext_root.mkdir()
                ext_home = ext_root / "home"
                ext_home.mkdir()
                infobase = native_extensions.Infobase(
                    stack, ibcmd, dict(os.environ, HOME=str(ext_home)), ext_root, base, args.user, deadline,
                    spawn=_spawn, log_reader=_log, failure_status=_platform_failure_status,
                    remaining=_seconds_left, error_cls=_CheckError,
                    timeout_message="The native form check reached its time limit.",
                )
                report["loadedExtensions"] = native_extensions.load_extensions(
                    infobase, extensions, error_cls=_CheckError)
                if web_client:
                    native_web.allow_worker_tree(base)
            report["stage"] = "manager_setup"
            timeline.enter("managerDisplay")
            display_root = root / "manager-display"
            manager_env = _display(stack, xvfb, display_root, deadline)
            refresh = None
            for attempt in (1, 2):
                attempt_root = root / f"setup-{attempt}"
                attempt_root.mkdir()
                attempt_started = time.monotonic()
                try:
                    manager_base, launch_external = _prepare_manager(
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
                        # A display that stopped fails every designer after it: the retry gets a new one.
                        display_root = root / "manager-display-2"
                        manager_env = _display(stack, xvfb, display_root, deadline)
                    if report.get("managerCache", {}).get("status") == "hit":
                        # The cached infobase may be what failed: the retry builds it again and replaces it.
                        refresh = f"the setup failed on the cached infobase: {error}"
                    # The manager infobase is disposable and the test infobase is not touched yet, so a
                    # designer that failed while preparing it gets one more try in a clean directory.
                    report.setdefault("setupRetries", []).append(dict(
                        stage=report["stage"], error=str(error),
                        seconds=round(time.monotonic() - attempt_started, 2), **logs))

            enterprise = [str(client_exe), "ENTERPRISE", "/RunModeManagedApplication", *_START_FLAGS]
            scenario = getattr(args, "_scenario", None)
            if scenario and "scenarios" in scenario:
                # Named scenarios share one session of the client: one phase plays them all.
                phases = [("scenarios", None)]
            else:
                phases = [("steps", scenario["steps"])] if scenario else [("legacy", None)]
            if scenario and "reopen" in scenario:
                phases.append(("reopen", scenario["reopen"]))
            if scenario:
                report["phases"] = []
            previous_keys = set()
            timeline.enter("phases")
            for name, steps in phases:
                for key in previous_keys:
                    report.pop(key, None)
                report.update(ok=False, phase=name)
                phase_output = output / name if scenario else output
                if scenario:
                    phase_output.mkdir()
                named = {"scenarios": scenario["scenarios"]} if name == "scenarios" else {}
                result = _run_session(args, base, external, phase_output, root / name, manager_base,
                                      manager_env, enterprise, xvfb, deadline, steps, launch_external, **named)
                # The phase timings go to the timings of the run, not over the fields of the report.
                phase_timings = result.pop("timings", None)
                if isinstance(phase_timings, dict):
                    report.setdefault("timings", {"phases": []})["phases"].append(dict(name=name, **phase_timings))
                latest = {key: value for key, value in result.items() if key != "cleanupComplete"}
                report.update(latest)
                previous_keys = set(latest)
                if scenario:
                    report["phases"].append(dict(name=name, **result))
                if not result["ok"]:
                    break
        except (_CheckError, native_web.WebError, OSError, ValueError) as error:
            _record_error(report, error, "driver_failed")
        finally:
            if owns_copy:
                report["eventLog"] = _read_event_log(base, started)
            elif (not report.get("ok") and base is not None and (Path(base) / "1Cv8Log").is_dir()
                  and not _has_event_log_errors(report)):
                reread = _read_event_log(Path(base), started)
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
                _apply_event_log_diagnostics(report)
            # Stopping the processes of the run and removing its directory.
            timeline.enter("cleanup")
    report["cleanupComplete"] = True


def _read_event_log(base, started):
    """Errors the platform logged in the test infobase while the check ran, with module and line."""
    folder = base / "1Cv8Log"
    if not folder.is_dir():
        return {"read": True, "errors": []}
    if not (folder / "1Cv8.lgf").is_file() and (folder / "1Cv8.lgd").is_file():
        return {"read": False, "errors": [], "error": "the event log is in the SQLite format (1Cv8.lgd), which the check does not read"}
    try:
        # The log stamps whole seconds, so the second the check started in belongs to it.
        errors = event_log.read(folder, since=started - datetime.timedelta(seconds=1))
    except (event_log.EventLogError, OSError, ValueError) as error:
        return {"read": False, "errors": [], "error": str(error)}
    return {"read": True, "errors": errors}


def _external_web_check(args, output, report):
    """Run scenario(s) against an already published external 1C web stand via Playwright."""
    timeline = _timeline(args)
    deadline = time.monotonic() + args.timeout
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
                    part = dict(data, name=item["name"], finished=True)
                    parts.append(part)
                    want_shot = item.get("screenshot", screenshot_required)
                    scen_out = scenarios_dir / f"scenario-{index + 1}"
                    scen_out.mkdir(exist_ok=True)
                    target_title = data.get("observedTitle") or eff_title
                    ok_part = data.get("status") == "scenario_observed"
                    per_scenario_web[index] = _capture_web_state(
                        page, args, scen_out, target_title, {}, False, eff_form, ok_part, want_shot, deadline,
                        timeline=timeline,
                        preserve_dialog=bool(not ok_part and (data.get("dialog") or data.get("expectedQuestion"))),
                        freeze=(index == len(scenarios) - 1),
                    )
                    if data.get("notifications"):
                        _merge_notifications(per_scenario_web[index], data["notifications"], args._web_filter)
                results = native_scenario.scenario_results(scenarios, parts)
                report.update(native_scenario.scenarios_verdict(results))
                report["phases"] = [{"name": "scenarios", "ok": report["ok"], "status": report["status"]}]
                _merge_scenario_web_states(report, per_scenario_web)
                need_any_screenshot = any(item.get("screenshot", screenshot_required) for item in scenarios)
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
    report = {"ok": False, "scope": args.scope, "scopeSource": "caller", "stage": "validation"}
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
        base, external, destination = _validated_paths(args)
        external_stand = getattr(args, "web_url", None) is not None
        if external_stand or getattr(args, "web_client", False):
            # Without EDT_BRIDGE_PII the filter is off: the form text and the screenshot carry the values as is.
            args._web_filter = flt
        args._scenario = native_scenario.load(args.scenario) if args.scenario else None
        if args._scenario and "scenarios" in args._scenario:
            if external:
                for item in args._scenario["scenarios"]:
                    for forbidden in ("navigationLink", "form", "formTitle"):
                        if forbidden in item:
                            raise _CheckError(
                                "invalid_input",
                                f"Scenario {item['name']!r}: {forbidden} is only supported with webClient and navigationLink.",
                            )
                    if "printForm" in item and not args.epf:
                        raise _CheckError(
                            "invalid_input",
                            f"Scenario {item['name']!r}: printForm is only supported with --epf.",
                        )
                try:
                    args._print_forms = resolve_print_form_scenarios(args._print_form, args._scenario["scenarios"])
                    args._assigned_commands = resolve_assigned_command_scenarios(
                        args._assigned_command, args._scenario["scenarios"]
                    )
                except ValueError as error:
                    raise _CheckError("invalid_input", str(error)) from error
                if args._print_forms is not None and _form_key(args.form) != _PRINT_FORM_CANONICAL_KEY:
                    raise _CheckError(
                        "invalid_input",
                        f"printForm requires --form {PRINT_FORM_CANONICAL_FQN} (or ОбщаяФорма.ПечатьДокументов).",
                    )
            elif not (external_stand or getattr(args, "web_client", False)):
                raise _CheckError(
                    "invalid_input",
                    "Named scenarios without an .epf or .erf require --web-client (webClient=true) with navigationLink.",
                )
            else:
                for item in args._scenario["scenarios"]:
                    if "printForm" in item:
                        raise _CheckError(
                            "invalid_input",
                            f"Scenario {item['name']!r}: printForm is only supported with --epf.",
                        )
                args._scenario = dict(
                    args._scenario,
                    scenarios=_prepare_web_navigation_scenarios(
                        args, args._scenario["scenarios"], require_navigation_link=not external_stand,
                    ),
                )
                if args.navigation_link is None:
                    args.navigation_link = args._scenario["scenarios"][0].get("navigationLink")
        elif not external and not external_stand and args.navigation_link is None:
            raise _CheckError("invalid_input", "Use an internal e1cib/ navigation link matching the selected form.")
        if (external and args.epf and _form_key(args.form) == _PRINT_FORM_CANONICAL_KEY
                and args._print_form is None and args._print_forms is None):
            raise _CheckError(
                "invalid_input",
                f"--form {PRINT_FORM_CANONICAL_FQN} with --epf requires --print-form (or printForm in scenarios).",
            )
        try:
            # A run often names a directory per check inside a folder nobody has made yet.
            destination.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise _CheckError("io_error", "Could not create the parent directory of --output-dir "
                                          f"{destination.parent}: {error}") from error
        destination.mkdir(mode=0o700)
        output = destination
        if base is not None:
            report["testInfobase"] = str(base)
        report.update(form=args.form, formTitle=args.form_title)
        extensions = getattr(args, "_extensions", None) or []
        if extensions:
            report["extensions"] = [{"name": name, "file": str(file)} for name, file in extensions]
        if external:
            report["epf" if args.epf else "erf"] = str(external)
        elif args.navigation_link is not None:
            report["navigationLink"] = args.navigation_link
        if args._scenario:
            report["scenario"] = args._scenario
        else:
            report["button"] = args.button
        # Python installs a signal handler in the main thread only. The MCP wrapper serves a call in
        # a worker thread: there the check runs without the handler, and SIGTERM ends the wrapper.
        in_main_thread = threading.current_thread() is threading.main_thread()
        previous = signal.signal(signal.SIGTERM, _cancel_check) if in_main_thread else None
        started = datetime.datetime.now()
        try:
            if external_stand:
                _external_web_check(args, output, report)
            else:
                _native_check(args, base, external, output, report)
        finally:
            if in_main_thread:
                signal.signal(signal.SIGTERM, previous)
            # Read after every session is stopped: the platform writes the log as the session runs and
            # finishes it on exit, and the error of a server call is only complete there.
            if base is not None:
                timeline.enter("eventLog")
                if "eventLog" not in report:
                    report["eventLog"] = _read_event_log(base, started)
                _apply_event_log_diagnostics(report)
    except (_CheckError, OSError, native_scenario.ScenarioError) as error:
        _record_error(report, error, "io_error")
    except KeyboardInterrupt:
        report.update(ok=False, status="cancelled", error="The native form check was cancelled.")
    total, stages = timeline.close()
    report["timings"] = {"totalSeconds": total, "stages": stages,
                         "phases": report.get("timings", {}).get("phases", [])}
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
            report["reports"] = native_reports.write_form_reports(report, output)
        except (OSError, ValueError) as error:
            report["reportsError"] = str(error)
        try:
            (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8", newline="")
        except OSError as error:
            _record_error(report, error, "io_error")
    return report
