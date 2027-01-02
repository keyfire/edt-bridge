"""Argument schema validation, typo suggestions, bilingual aliases, and reply post-processing."""

from __future__ import annotations

import difflib
import json
import re

_SHORT_ARG_NAME = 5
_MIN_TOKEN_LEN = 3
_SEMANTIC_ARG_HINTS: dict[str, tuple[str, ...]] = {
    "object": ("fqn", "objectFqn", "targetFqn", "ownerFqn"),
    "project": ("projectName", "baseProjectName"),
    "form": ("formFqn", "fqn"),
    "module": ("modulePath", "moduleFqn", "fqn"),
    "file": ("modulePath", "path"),
    "path": ("modulePath", "path"),
    "template": ("templateFqn",),
    "namecontains": ("nameFilter",),
    "contains": ("nameFilter",),
    "filter": ("nameFilter",),
    "kind": ("type", "objectType"),
    "metadatatype": ("type", "objectType"),
}

#: Bilingual Russian/English metadata object kinds accepted by edt_create_object.
_CREATE_OBJECT_KINDS: tuple[tuple[str, str, str, str], ...] = (
    ("Справочник", "Catalog", "Справочники", "Catalogs"),
    ("Документ", "Document", "Документы", "Documents"),
    ("Перечисление", "Enum", "Перечисления", "Enums"),
    ("РегистрСведений", "InformationRegister", "РегистрыСведений", "InformationRegisters"),
    ("РегистрНакопления", "AccumulationRegister", "РегистрыНакопления", "AccumulationRegisters"),
    ("РегистрБухгалтерии", "AccountingRegister", "РегистрыБухгалтерии", "AccountingRegisters"),
    ("РегистрРасчета", "CalculationRegister", "РегистрыРасчета", "CalculationRegisters"),
    ("Отчет", "Report", "Отчеты", "Reports"),
    ("Обработка", "DataProcessor", "Обработки", "DataProcessors"),
    ("ПланВидовХарактеристик", "ChartOfCharacteristicTypes",
     "ПланыВидовХарактеристик", "ChartsOfCharacteristicTypes"),
    ("ПланСчетов", "ChartOfAccounts", "ПланыСчетов", "ChartsOfAccounts"),
    ("ПланВидовРасчета", "ChartOfCalculationTypes",
     "ПланыВидовРасчета", "ChartsOfCalculationTypes"),
    ("БизнесПроцесс", "BusinessProcess", "БизнесПроцессы", "BusinessProcesses"),
    ("Задача", "Task", "Задачи", "Tasks"),
    ("ПланОбмена", "ExchangePlan", "ПланыОбмена", "ExchangePlans"),
    ("Константа", "Constant", "Константы", "Constants"),
    ("ОбщийМодуль", "CommonModule", "ОбщиеМодули", "CommonModules"),
    ("Роль", "Role", "Роли", "Roles"),
    ("HTTPСервис", "HTTPService", "HTTPСервисы", "HTTPServices"),
    ("Подсистема", "Subsystem", "Подсистемы", "Subsystems"),
    ("РегламентноеЗадание", "ScheduledJob", "РегламентныеЗадания", "ScheduledJobs"),
)


def _normalize_kind_key(value: str) -> str:
    return "".join(ch for ch in value.lower().replace("ё", "е") if ch.isalnum())


_OBJECT_TYPE_INDEX: dict[str, str] = {
    _normalize_kind_key(alias): english
    for ru, english, ru_plural, en_plural in _CREATE_OBJECT_KINDS
    for alias in (ru, ru_plural, english, en_plural)
}


def resolve_object_type(object_type: str | None) -> str | None:
    """Resolve Russian/English (singular/plural/spaced/yo) metadata kind to canonical English MdClass."""
    if not isinstance(object_type, str):
        return None
    key = _normalize_kind_key(object_type)
    return _OBJECT_TYPE_INDEX.get(key) if key else None


def unknown_object_type_message(object_type: str) -> str:
    """Actionable bilingual error for an unrecognized edt_create_object objectType."""
    candidates = [item for ru, en, _, _ in _CREATE_OBJECT_KINDS for item in (ru, en)]
    suggestion = nearest_argument(_normalize_kind_key(object_type), candidates)
    hint = ""
    if suggestion:
        en = resolve_object_type(suggestion)
        pair = f" / '{en}'" if en and en != suggestion else ""
        hint = f" (did you mean '{suggestion}'{pair}?)"
    supported = ", ".join(f"{ru} ({en})" for ru, en, _, _ in _CREATE_OBJECT_KINDS)
    return f'unknown objectType: "{object_type}"{hint} (supported: {supported})'


def _normalized_arg(name: str) -> str:
    return "".join(ch.lower() for ch in name if ch.isalnum())


def _word_tokens(name: str) -> list[str]:
    tokens: list[str] = []
    current: list[str] = []
    for index, ch in enumerate(name):
        if not ch.isalnum():
            if current:
                tokens.append("".join(current).lower())
                current.clear()
            continue
        if ch.isupper() and current:
            prev = name[index - 1]
            next_lower = index + 1 < len(name) and name[index + 1].islower()
            if prev.islower() or prev.isdigit() or (prev.isupper() and next_lower):
                tokens.append("".join(current).lower())
                current.clear()
        current.append(ch)
    if current:
        tokens.append("".join(current).lower())
    return tokens


def _levenshtein(left: str, right: str) -> int:
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            cost = 0 if a == b else 1
            current.append(min(previous[j - 1] + cost, previous[j] + 1, current[-1] + 1))
        previous = current
    return previous[-1]


def nearest_argument(name: str, declared) -> str | None:
    """Closest declared argument name for a typo or common shorthand, or None."""
    candidates = sorted(set(declared))
    if not name or not candidates:
        return None
    wanted = _normalized_arg(name)
    for candidate in candidates:
        if _normalized_arg(candidate) == wanted:
            return candidate
    best: str | None = None
    best_distance: int | None = None
    forgiven = 0
    for candidate in candidates:
        plain = _normalized_arg(candidate)
        dist = _levenshtein(wanted, plain)
        if best_distance is None or dist < best_distance:
            best_distance = dist
            best = candidate
            forgiven = 1 if min(len(wanted), len(plain)) < _SHORT_ARG_NAME else 2
    if best_distance is not None and best_distance <= forgiven:
        return best
    if len(wanted) >= _MIN_TOKEN_LEN:
        token_hits = [candidate for candidate in candidates if wanted in _word_tokens(candidate)]
        if len(token_hits) == 1:
            return token_hits[0]
    for target in _SEMANTIC_ARG_HINTS.get(wanted, ()):
        if target in candidates:
            return target
    near = difflib.get_close_matches(name, candidates, n=1, cutoff=0.7)
    return near[0] if near else None


def format_unknown_arguments(name: str, unknown: list[str], declared) -> str:
    """Format a refusal naming every unknown argument, closest suggestions, and allowed schema names."""
    ordered = sorted(set(declared))
    named = []
    for key in unknown:
        near = nearest_argument(key, ordered)
        named.append(f"'{key}'" + (f" (did you mean '{near}'?)" if near else ""))
    return (
        f"{name}: unknown argument{'s' if len(unknown) > 1 else ''} " + ", ".join(named)
        + ". Nothing was done - an argument that is not in the schema would be dropped, and "
        "the answer would read as success. Arguments this tool takes: "
        + (", ".join(ordered) or "(none)")
    )


# Client-injected UI annotation keys (such as `toolSummary`) that some MCP hosts attach to
# every `tools/call` payload for progress labels. Dropped before schema validation and
# dispatch unless the target tool explicitly declares the key in its schema.
CLIENT_METADATA_ARGUMENTS: frozenset[str] = frozenset({"toolSummary"})


def declared_arguments(name: str, tools: list[dict]) -> set[str] | None:
    """Return declared inputSchema property names for ``name``, or None when not found."""
    for tool in tools:
        if tool.get("name") == name:
            props = tool.get("inputSchema", {}).get("properties", {})
            return set(props) if isinstance(props, dict) else set()
    return None


def bridge_declared_arguments(name: str) -> set[str] | None:
    """Look up declared inputSchema property names for a packaged bridge tool, if known."""
    from .catalog import bridge_tools

    try:
        return declared_arguments(name, bridge_tools(allow_dev_mismatch=True))
    except (OSError, RuntimeError, ValueError):
        return None


def strip_client_metadata_arguments(
    name: str | None,
    arguments: dict,
    tools: list[dict] | None = None,
    *,
    declared: set[str] | frozenset[str] | None = None,
    default_tools: list[dict] | None = None,
) -> dict:
    """Return arguments without undeclared client UI metadata keys (e.g. ``toolSummary``).

    Keys that the target tool explicitly declares in its ``inputSchema`` are preserved.
    Never mutates ``arguments``; returns it unchanged when nothing needs to be stripped.
    """
    if not isinstance(arguments, dict) or not arguments:
        return arguments
    present = [key for key in CLIENT_METADATA_ARGUMENTS if key in arguments]
    if not present:
        return arguments
    if declared is None and isinstance(name, str):
        if tools is not None:
            declared = declared_arguments(name, tools)
        else:
            declared = declared_arguments(name, default_tools or [])
            if declared is None:
                declared = bridge_declared_arguments(name)
    allowed = set(declared) if declared is not None else set()
    to_drop = {key for key in present if key not in allowed}
    if not to_drop:
        return arguments
    return {key: value for key, value in arguments.items() if key not in to_drop}


def unknown_arguments(
    name: str,
    arguments: dict,
    tools: list[dict] | None = None,
    *,
    default_tools: list[dict] | None = None,
) -> str | None:
    """The refusal for a local call carrying names the tool does not declare, or None."""
    declared = declared_arguments(name, default_tools if tools is None else tools)
    if declared is None:
        return None
    cleaned = strip_client_metadata_arguments(name, arguments, declared=declared)
    unknown = [key for key in cleaned if key not in declared]
    if not unknown:
        return None
    return format_unknown_arguments(name, unknown, declared)


def normalize_bridge_arguments(
    name: str | None,
    arguments: dict,
    *,
    declared: set[str] | frozenset[str] | None = None,
    default_tools: list[dict] | None = None,
) -> tuple[dict, str | None]:
    """Normalize compatibility aliases and bilingual values before forwarding to the bridge.

    Returns (normalized_arguments, error_message). Keeps the wrapper forward-compatible with
    older bridge jars already loaded in EDT.
    """
    if not isinstance(name, str) or not isinstance(arguments, dict):
        return arguments, None
    arguments = strip_client_metadata_arguments(
        name, arguments, declared=declared, default_tools=default_tools,
    )
    if name == "edt_support_status":
        aliases = (("fqn", "objectFqn"), ("project", "projectName"))
        if any(alias in arguments for alias, _ in aliases):
            normalized = dict(arguments)
            for alias, canonical in aliases:
                if alias in normalized:
                    if canonical in normalized:
                        return arguments, f"edt_support_status: pass only one of '{canonical}' and '{alias}'"
                    normalized[canonical] = normalized.pop(alias)
            return normalized, None
    if name == "edt_property_reference":
        aliases = (
            ("project", "projectName"),
            ("objectFqn", "fqn"),
            ("itemName", "item"),
            ("commandName", "command"),
        )
        if any(alias in arguments for alias, _ in aliases):
            normalized = dict(arguments)
            for alias, canonical in aliases:
                if alias in normalized:
                    if canonical in normalized:
                        return arguments, f"edt_property_reference: pass only one of '{canonical}' and '{alias}'"
                    normalized[canonical] = normalized.pop(alias)
            return normalized, None
    if name == "edt_metadata_objects":
        aliases = (
            ("project", "projectName"),
            ("nameContains", "nameFilter"),
            ("kind", "type"),
            ("metadataType", "type"),
        )
        if any(alias in arguments for alias, _ in aliases):
            normalized = dict(arguments)
            for alias, canonical in aliases:
                if alias in normalized:
                    if canonical in normalized:
                        return arguments, f"edt_metadata_objects: pass only one of '{canonical}' and '{alias}'"
                    normalized[canonical] = normalized.pop(alias)
            return normalized, None
    if name == "edt_create_object" and isinstance(arguments.get("objectType"), str):
        resolved = resolve_object_type(arguments["objectType"])
        if resolved is not None and resolved != arguments["objectType"]:
            normalized = dict(arguments)
            normalized["objectType"] = resolved
            return normalized, None
    return arguments, None


_BRIDGE_UNKNOWN_ARG_RE = re.compile(
    r"^(?P<tool>[\w-]+): unknown arguments? .+?\. Arguments this tool takes: (?P<declared>.+)$",
    re.S,
)


def attach_structured_content(result: object) -> None:
    """Mirror a JSON-object text block into MCP result.structuredContent."""
    if not isinstance(result, dict):
        return
    content = result.get("content")
    if not isinstance(content, list):
        return
    text: str | None = None
    for item in content:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        body = item.get("text")
        if isinstance(body, str) and (item_type is None or item_type == "text"):
            text = body
            break
    if text is not None:
        stripped = text.lstrip()
        if stripped.startswith("{"):
            try:
                parsed = json.loads(stripped)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                result["structuredContent"] = parsed
                return
    result.pop("structuredContent", None)


def enhance_bridge_reply(name: str | None, arguments: dict, reply: dict) -> None:
    """Upgrade unknown-argument, unknown-objectType, and LinkageError diagnostics from a bridge jar."""
    if not isinstance(reply, dict):
        return
    err = reply.get("error")
    if isinstance(err, dict) and isinstance(err.get("message"), str):
        msg = err["message"]
        if ("NoClassDefFoundError" in msg or "LinkageError" in msg) and "restart EDT" not in msg:
            err["message"] = (
                f"{msg} - the edt-bridge jar in dropins may have been updated while EDT was running; "
                "restart EDT (edt-bridge-mcp shutdown) and check edt-bridge-mcp doctor"
            )
    if not isinstance(name, str) or not isinstance(arguments, dict):
        return
    result = reply.get("result")
    if not isinstance(result, dict):
        return
    content = result.get("content")
    if not isinstance(content, list) or not content or not isinstance(content[0], dict):
        return
    item_type = content[0].get("type")
    if item_type is not None and item_type != "text":
        return
    text = content[0].get("text")
    if not isinstance(text, str):
        return
    if result.get("isError"):
        match = _BRIDGE_UNKNOWN_ARG_RE.match(text.strip())
        if match and match.group("tool") == name:
            raw_declared = match.group("declared").strip()
            declared = [] if raw_declared == "(none)" else [
                item.strip() for item in raw_declared.split(",") if item.strip()
            ]
            cleaned_args = strip_client_metadata_arguments(name, arguments, declared=set(declared))
            unknown = [key for key in cleaned_args if key not in declared]
            if unknown:
                content[0]["text"] = format_unknown_arguments(name, unknown, declared)
                result.pop("structuredContent", None)
                return
    if name == "edt_create_object":
        sc = result.get("structuredContent")
        payload = dict(sc) if isinstance(sc, dict) else None
        if payload is None and '"unknown objectType:' in text and "(ScheduledJob)" not in text:
            try:
                parsed = json.loads(text)
            except ValueError:
                return
            payload = parsed if isinstance(parsed, dict) else None
        if (
            isinstance(payload, dict)
            and payload.get("typeKnown") is False
            and isinstance(payload.get("objectType"), str)
            and "(ScheduledJob)" not in str(payload.get("message") or "")
        ):
            payload["message"] = unknown_object_type_message(payload["objectType"])
            content[0]["text"] = json.dumps(payload, ensure_ascii=False, indent=2)
            if isinstance(sc, dict):
                result["structuredContent"] = payload
