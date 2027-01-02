"""Typed configuration, report DTO, CLI arguments, and input validation for ``edt_test_form``."""

from __future__ import annotations

import json
import os
import re
import stat
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import form_view, i18n, native_extensions, native_scenario
from ._hooks import facade_attr
from .apache_pub import (
    DEFAULT_VIEWPORT as _DEFAULT_VIEWPORT,
    INTERFACE_FLAGS as _WEB_INTERFACE_FLAGS,
    validate_external_url as _validate_external_url,
)

_FACADE = "edt_bridge_mcp.native_form"


_SCOPES = ("empty", "fixture", "application")


INTERFACE_FLAGS = {key: "/" + flag for key, flag in _WEB_INTERFACE_FLAGS.items()}


DISPLAY_WIDTH, DISPLAY_HEIGHT = _DEFAULT_VIEWPORT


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
_DRIVER = Path(__file__).resolve().parent.parent / "native_form_manager.bsl"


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
        t = facade_attr(_FACADE, "time", time)
        self._started = self._mark = t.monotonic()
        self._stage = None
        self._seconds = {}
        self._on_stage = on_stage

    def enter(self, stage):
        now = facade_attr(_FACADE, "time", time).monotonic()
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
            args._web_url = facade_attr(
                "edt_bridge_mcp.native_web", "validate_external_url", _validate_external_url
            )(web_url)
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
    if args.button is not None and (not isinstance(args.button, str) or not args.button.strip() or any(c in args.button for c in "*?\x00")):
        raise _CheckError("invalid_input", "Use an exact, nonempty button selector.")
    if args.scenario and args.button is not None:
        raise _CheckError("invalid_input", "Pass either --scenario or --button, not both.")
    if args.scenario and args.expect_message is not None:
        raise _CheckError("invalid_input", "Use assert_messages inside a scenario instead of --expect-message.")
    if args.expect_message is not None and (not isinstance(args.expect_message, str) or not args.expect_message.strip() or "\x00" in args.expect_message):
        raise _CheckError("invalid_input", "Use a nonempty string for --expect-message.")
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
    if args._assigned_command is not None:
        if not external:
            raise _CheckError("invalid_input", "--assigned-command requires --epf or --erf.")
        if args.button is not None:
            raise _CheckError("invalid_input", "--assigned-command requires --scenario (button checks are not supported).")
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


CheckError = _CheckError
Timeline = _Timeline


def desugar_button_scenario(button: str, expect_message: str | None = None) -> dict:
    """Convert deprecated ``--button`` / ``button`` shorthand into a standard version-1 steps scenario.

    When ``expect_message`` is provided, appends an ``assert_messages`` step (count=1).
    Otherwise appends ``read_form`` so the scenario still produces an explicit observation.
    """
    if not isinstance(button, str) or not button.strip() or any(c in button for c in "*?\x00"):
        raise ValueError("Use an exact, nonempty button selector.")
    steps: list[dict] = [{"action": "click", "button": button}]
    if expect_message is not None:
        if not isinstance(expect_message, str) or not expect_message.strip() or "\x00" in expect_message:
            raise ValueError("expectMessage must be a nonempty string.")
        steps.append({"action": "assert_messages", "text": expect_message, "count": 1})
    else:
        steps.append({"action": "read_form"})
    scenario = {"version": 1, "steps": steps}
    native_scenario.validate(scenario)
    return scenario


@dataclass(frozen=True)
class RunConfig:
    """Typed, validated configuration for a single ``edt_test_form`` execution."""

    scope: str
    form: str | None
    form_title: str | None
    output_dir: Path
    timeout: int
    base: Path | None = None
    external: Path | None = None
    epf: Path | None = None
    erf: Path | None = None
    platform_bin: Path | None = None
    navigation_link: str | None = None
    user: str | None = None
    web_client: bool = False
    web_url: str | None = None
    web_password: str | None = None
    in_place: bool = False
    interface: str | None = None
    display_size: tuple[int, int] = (DISPLAY_WIDTH, DISPLAY_HEIGHT)
    display_screen: str | None = None
    extensions: tuple[tuple[str, Path], ...] = ()
    print_form: dict | None = None
    print_forms: tuple[dict, ...] | None = None
    assigned_command: dict | None = None
    assigned_commands: tuple[dict, ...] | None = None
    form_parameters: dict | None = None
    scenario: dict | None = None
    deprecated_button: str | None = None
    web_screenshot: bool = True
    crop_to_form: bool = False
    crop_to_items: dict | None = None
    collapse_empty: dict | None = None
    web_highlights: list | None = None
    web_auto_number: bool = False
    web_callout_style: str = "compact"
    web_callout_arrow: str = "auto"
    web_callout_palette: str = "single"

    @property
    def driver_kind(self) -> str:
        """Select one of the three session drivers: ``external_web``, ``web``, or ``thin``."""
        if self.web_url is not None:
            return "external_web"
        if self.web_client:
            return "web"
        return "thin"

    @classmethod
    def from_namespace(cls, args) -> "RunConfig":
        """Validate an ``argparse.Namespace`` (CLI or ``form_run``) into a typed ``RunConfig``."""
        validated_fn = facade_attr(_FACADE, "_validated_paths", _validated_paths)
        base, external, destination = validated_fn(args)
        external_stand = getattr(args, "web_url", None) is not None
        raw_scenario = getattr(args, "scenario", None)
        raw_button = getattr(args, "button", None)
        if raw_scenario:
            scenario = native_scenario.load(raw_scenario)
        elif raw_button is not None:
            scenario = desugar_button_scenario(raw_button, getattr(args, "expect_message", None))
        else:
            scenario = None

        print_form = getattr(args, "_print_form", None)
        print_forms = None
        assigned_command = getattr(args, "_assigned_command", None)
        assigned_commands = None
        nav_link = getattr(args, "navigation_link", None)
        epf = getattr(args, "epf", None)
        erf = getattr(args, "erf", None)
        form = getattr(args, "form", None)
        form_title = getattr(args, "form_title", None)

        if scenario and "scenarios" in scenario:
            if external:
                for item in scenario["scenarios"]:
                    for forbidden in ("navigationLink", "form", "formTitle"):
                        if forbidden in item:
                            raise _CheckError(
                                "invalid_input",
                                f"Scenario {item['name']!r}: {forbidden} is only supported with webClient and navigationLink.",
                            )
                    if "printForm" in item and not epf:
                        raise _CheckError(
                            "invalid_input",
                            f"Scenario {item['name']!r}: printForm is only supported with --epf.",
                        )
                try:
                    print_forms = resolve_print_form_scenarios(print_form, scenario["scenarios"])
                    assigned_commands = resolve_assigned_command_scenarios(
                        assigned_command, scenario["scenarios"]
                    )
                except ValueError as error:
                    raise _CheckError("invalid_input", str(error)) from error
                if print_forms is not None and _form_key(form) != _PRINT_FORM_CANONICAL_KEY:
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
                for item in scenario["scenarios"]:
                    if "printForm" in item:
                        raise _CheckError(
                            "invalid_input",
                            f"Scenario {item['name']!r}: printForm is only supported with --epf.",
                        )
                scenario = dict(
                    scenario,
                    scenarios=_prepare_web_navigation_scenarios(
                        args, scenario["scenarios"], require_navigation_link=not external_stand,
                    ),
                )
                if nav_link is None:
                    nav_link = scenario["scenarios"][0].get("navigationLink")
        elif not external and not external_stand and nav_link is None:
            raise _CheckError("invalid_input", "Use an internal e1cib/ navigation link matching the selected form.")

        if (external and epf and _form_key(form) == _PRINT_FORM_CANONICAL_KEY
                and print_form is None and print_forms is None):
            raise _CheckError(
                "invalid_input",
                f"--form {PRINT_FORM_CANONICAL_FQN} with --epf requires --print-form (or printForm in scenarios).",
            )

        # Mirror resolved fields back onto args for downstream helpers/tests inspecting args directly.
        args._scenario = scenario
        args._print_forms = print_forms
        args._assigned_commands = assigned_commands
        args.navigation_link = nav_link

        disp = getattr(args, "_display_size", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
        exts = tuple(getattr(args, "_extensions", None) or ())
        return cls(
            scope=getattr(args, "scope", "fixture"),
            form=form,
            form_title=form_title,
            output_dir=destination,
            timeout=getattr(args, "timeout", 120),
            base=base,
            external=external,
            epf=epf,
            erf=erf,
            platform_bin=getattr(args, "platform_bin", None),
            navigation_link=nav_link,
            user=getattr(args, "user", None),
            web_client=bool(external_stand or getattr(args, "web_client", False)),
            web_url=getattr(args, "_web_url", None),
            web_password=getattr(args, "_web_password", None),
            in_place=bool(getattr(args, "in_place", False)),
            interface=getattr(args, "interface", None),
            display_size=(disp[0], disp[1]),
            display_screen=getattr(args, "_display_screen", None),
            extensions=exts,
            print_form=print_form,
            print_forms=tuple(print_forms) if print_forms is not None else None,
            assigned_command=assigned_command,
            assigned_commands=tuple(assigned_commands) if assigned_commands is not None else None,
            form_parameters=getattr(args, "_form_parameters", None),
            scenario=scenario,
            deprecated_button=raw_button,
            web_screenshot=getattr(args, "web_screenshot", True),
            crop_to_form=bool(getattr(args, "crop_to_form", False)),
            crop_to_items=getattr(args, "crop_to_items", None),
            collapse_empty=getattr(args, "collapse_empty", None),
            web_highlights=getattr(args, "web_highlights", None),
            web_auto_number=bool(getattr(args, "web_auto_number", False)),
            web_callout_style=getattr(args, "web_callout_style", "compact") or "compact",
            web_callout_arrow=getattr(args, "web_callout_arrow", "auto") or "auto",
            web_callout_palette=getattr(args, "web_callout_palette", "single") or "single",
        )


@dataclass
class RunReport:
    """Explicit result container for a test-form run with dict serialization."""

    scope: str
    scope_source: str = "caller"
    data: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.data.setdefault("ok", False)
        self.data.setdefault("scope", self.scope)
        self.data.setdefault("scopeSource", self.scope_source)
        self.data.setdefault("stage", "validation")

    def apply_config(self, config: RunConfig) -> None:
        if config.base is not None:
            self.data["testInfobase"] = str(config.base)
        self.data.update(form=config.form, formTitle=config.form_title)
        if config.extensions:
            self.data["extensions"] = [{"name": name, "file": str(file)} for name, file in config.extensions]
        if config.external:
            self.data["epf" if config.epf else "erf"] = str(config.external)
        elif config.navigation_link is not None:
            self.data["navigationLink"] = config.navigation_link
        if config.scenario is not None:
            self.data["scenario"] = config.scenario
        if config.deprecated_button is not None:
            self.data["button"] = config.deprecated_button

    def record_error(self, error: BaseException, fallback: str = "driver_failed") -> None:
        _record_error(self.data, error, fallback)

    def finalize_timings(self, total: float, stages: dict) -> None:
        self.data["timings"] = {
            "totalSeconds": total,
            "stages": stages,
            "phases": self.data.get("timings", {}).get("phases", []),
        }

    def to_dict(self) -> dict:
        return self.data
