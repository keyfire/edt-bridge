"""Offline audit layer for the semantic SQLite index: all BSL methods with bodies,
metadata objects and attributes from .mdo files, form bindings, and a static call graph.

Runs entirely on disk without starting 1C:EDT and without requiring vector embeddings for
private methods, form modules, or method bodies.
"""
from __future__ import annotations

import json
import re
import sqlite3
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from . import semantic_extract

AUDIT_SCHEMA_VERSION = "1"

_MDO_KIND_DIRS: dict[str, str] = {
    **semantic_extract._KIND_DIRS,
    "Subsystems": "Subsystem",
    "Roles": "Role",
    "SessionParameters": "SessionParameter",
    "CommonAttributes": "CommonAttribute",
    "CommonPictures": "CommonPicture",
    "CommonTemplates": "CommonTemplate",
    "CommandGroups": "CommandGroup",
    "DefinedTypes": "DefinedType",
    "Enums": "Enum",
    "EventSubscriptions": "EventSubscription",
    "FunctionalOptions": "FunctionalOption",
    "FunctionalOptionsParameters": "FunctionalOptionsParameter",
    "ScheduledJobs": "ScheduledJob",
    "SettingsStorages": "SettingsStorage",
    "StyleItems": "StyleItem",
    "Styles": "Style",
    "FilterCriteria": "FilterCriterion",
    "DocumentJournals": "DocumentJournal",
    "DocumentNumerators": "DocumentNumerator",
    "Sequences": "Sequence",
    "WSReferences": "WSReference",
    "XDTOPackages": "XDTOPackage",
    "IntegrationServices": "IntegrationService",
    "Bots": "Bot",
}

_MANAGER_COLLECTIONS: dict[str, str] = {
    "справочники": "Catalog",
    "catalogs": "Catalog",
    "документы": "Document",
    "documents": "Document",
    "обработки": "DataProcessor",
    "dataprocessors": "DataProcessor",
    "отчеты": "Report",
    "reports": "Report",
    "регистрысведений": "InformationRegister",
    "informationregisters": "InformationRegister",
    "регистрынакопления": "AccumulationRegister",
    "accumulationregisters": "AccumulationRegister",
    "регистрыбухгалтерии": "AccountingRegister",
    "accountingregisters": "AccountingRegister",
    "регистрырасчета": "CalculationRegister",
    "calculationregisters": "CalculationRegister",
    "планыобмена": "ExchangePlan",
    "exchangeplans": "ExchangePlan",
    "планывидовхарактеристик": "ChartOfCharacteristicTypes",
    "chartsofcharacteristictypes": "ChartOfCharacteristicTypes",
    "планысчетов": "ChartOfAccounts",
    "chartsofaccounts": "ChartOfAccounts",
    "планывидоврасчета": "ChartOfCalculationTypes",
    "chartsofcalculationtypes": "ChartOfCalculationTypes",
    "бизнеспроцессы": "BusinessProcess",
    "businessprocesses": "BusinessProcess",
    "задачи": "Task",
    "tasks": "Task",
    "константы": "Constant",
    "constants": "Constant",
    "перечисления": "Enum",
    "enums": "Enum",
    "журналыдокументов": "DocumentJournal",
    "documentjournals": "DocumentJournal",
    "критерииотбора": "FilterCriterion",
    "filtercriteria": "FilterCriterion",
    "хранилищанастроек": "SettingsStorage",
    "settingsstorages": "SettingsStorage",
    "внешниеисточникиданных": "ExternalDataSource",
    "externaldatasources": "ExternalDataSource",
}

_END_PROC_RE = re.compile(
    r"^\s*(?:КонецПроцедуры|КонецФункции|EndProcedure|EndFunction)\b",
    re.IGNORECASE,
)

# Matches qualified or unqualified calls: Ident(.Ident)* (
_CALL_TOKEN_RE = re.compile(
    r"(?P<chain>[A-Za-zА-Яа-яЁё_][A-Za-zА-Яа-яЁё0-9_]*"
    r"(?:\s*\.\s*[A-Za-zА-Яа-яЁё_][A-Za-zА-Яа-яЁё0-9_]*)*)\s*\("
)

_BSL_CONTROL_KEYWORDS = frozenset((
    "если", "иначеесли", "пока", "для", "не", "и", "или", "возврат",
    "новый", "вызватьисключение", "попытка", "исключение", "ждать",
    "if", "elsif", "while", "for", "not", "and", "or", "return",
    "new", "raise", "try", "except", "await",
))

_DYNAMIC_EXEC_NAMES = frozenset(("выполнить", "вычислить", "execute", "eval"))
_THIS_OBJECT_NAMES = frozenset(("этотобъект", "thisobject"))
_COMMON_MODULE_PREFIX = frozenset(("общиемодули", "commonmodules"))

_MEMBER_GROUPS: tuple[tuple[str, str], ...] = (
    ("attributes", "attribute"),
    ("dimensions", "dimension"),
    ("resources", "resource"),
    ("accountingFlags", "accountingFlag"),
    ("extDimensionAccountingFlags", "extDimensionAccountingFlag"),
    ("enumValues", "enumValue"),
    ("forms", "form"),
    ("commands", "command"),
    ("templates", "template"),
)

_COMMON_MODULE_BOOL_PROPS = (
    "global",
    "server",
    "serverCall",
    "clientManagedApplication",
    "clientOrdinaryApplication",
    "externalConnection",
    "privileged",
)

_SCALAR_MDO_PROPS = (
    "returnValuesReuse",
    "hierarchical",
    "hierarchyType",
    "codeLength",
    "descriptionLength",
    "posting",
    "periodicity",
    "writeMode",
    "registerType",
    "rootURL",
    "namespace",
    "event",
    "handler",
    "methodName",
    "use",
    "predefined",
    "key",
    "dataLockControlMode",
    "dataSeparation",
    "autoUse",
)


@dataclass(frozen=True, slots=True)
class AuditMethod:
    """Full BSL method entry (including private methods, form modules, and body text)."""

    project: str
    path: str
    owner_fqn: str
    module_kind: str
    call_prefix: str
    name: str
    name_tokens: str
    call_path: str
    kind: str
    is_export: int
    visibility: str
    region: str
    directive: str
    signature: str
    doc: str
    start_line: int
    end_line: int
    line_count: int
    body: str


@dataclass(frozen=True, slots=True)
class AuditMetadataObject:
    """Top-level or nested 1C metadata object parsed offline from a .mdo XML file."""

    project: str
    path: str
    fqn: str
    kind: str
    name: str
    name_tokens: str
    synonym_ru: str
    synonym_en: str
    comment: str
    properties_json: str
    summary_text: str


@dataclass(frozen=True, slots=True)
class AuditMetadataMember:
    """Child member of a metadata object (attribute, tabular section, dimension, etc.)."""

    project: str
    owner_fqn: str
    member_kind: str
    parent_member: str
    name: str
    synonym_ru: str
    comment: str
    tooltip_ru: str
    value_type: str
    indexing: str
    properties_json: str


@dataclass(frozen=True, slots=True)
class AuditCallEdge:
    """Static call-graph edge from a BSL method or declarative metadata/form binding."""

    project: str
    caller_path: str
    caller_fqn: str
    caller_module_kind: str
    caller_call_prefix: str
    caller_method: str
    caller_call_path: str
    callee_raw: str
    callee_qualifier: str
    callee_method: str
    callee_call_path: str
    edge_kind: str
    line: int
    call_count: int = 1


_STR_COMMENT_RE = re.compile(r'"(?:""|[^"])*"|//.*$')


def _mask_bsl_strings_and_comments(line: str, in_multiline_str: bool) -> tuple[str, bool]:
    """Strip BSL string literals and comments from one line, returning (code_only, next_in_str)."""
    stripped_lead = line.lstrip()
    if not stripped_lead or stripped_lead[0] in ("#", "&") or stripped_lead.startswith("//"):
        return "", in_multiline_str

    if not in_multiline_str:
        if '"' not in line:
            pos = line.find("//")
            return (line[:pos] if pos >= 0 else line), False
        cleaned = _STR_COMMENT_RE.sub(" ", line)
        qpos = cleaned.find('"')
        if qpos < 0:
            return cleaned, False
        # Unclosed quote starts a multiline BSL string literal
        return cleaned[:qpos], True

    # Inside a multiline string: continuation lines start with '|'
    if stripped_lead[0] != "|":
        return _mask_bsl_strings_and_comments(line, False)
    rest = line[line.index("|") + 1 :]
    # Find closing single quote (skipping escaped "")
    i = 0
    n = len(rest)
    while i < n:
        q = rest.find('"', i)
        if q < 0:
            return "", True
        if q + 1 < n and rest[q + 1] == '"':
            i = q + 2
            continue
        tail = rest[q + 1 :]
        if not tail:
            return "", False
        return _mask_bsl_strings_and_comments(tail, False)
    return "", True


_NEW_PREFIX_RE = re.compile(r"(?:^|[^A-Za-zА-Яа-яЁё0-9_])(?:Новый|New)\s+$", re.IGNORECASE)


def _extract_calls_from_lines(
    lines: Sequence[str],
    start_idx: int,
    end_idx: int,
    *,
    skip_header_end: int,
) -> list[tuple[str, str, str, int, int]]:
    """Scan BSL lines [start_idx..end_idx] for calls.

    Returns list of (callee_raw, callee_qualifier, callee_method, first_line, count).
    """
    agg: dict[tuple[str, str], list] = {}
    in_str = False
    for idx in range(start_idx, end_idx + 1):
        code, in_str = _mask_bsl_strings_and_comments(lines[idx], in_str)
        if idx <= skip_header_end or not code:
            continue
        line_no = idx + 1
        for m in _CALL_TOKEN_RE.finditer(code):
            chain = re.sub(r"\s+", "", m.group("chain"))
            if not chain:
                continue
            prefix_before = code[: m.start()]
            if _NEW_PREFIX_RE.search(prefix_before):
                continue
            parts = chain.split(".")
            if len(parts) == 1:
                method = parts[0]
                if method.lower() in _BSL_CONTROL_KEYWORDS:
                    continue
                qual = ""
            else:
                method = parts[-1]
                qual = ".".join(parts[:-1])
                if parts[0].lower() in _BSL_CONTROL_KEYWORDS:
                    continue
            key = (qual.lower(), method.lower())
            entry = agg.get(key)
            if entry is None:
                agg[key] = [chain, qual, method, line_no, 1]
            else:
                entry[4] += 1
    return [(v[0], v[1], v[2], v[3], v[4]) for v in agg.values()]


def extract_audit_bsl(
    root: Path,
    path: Path,
    project: str,
) -> tuple[list[AuditMethod], list[AuditCallEdge]]:
    """Extract ALL BSL methods (with full bodies) and raw call edges from one .bsl file."""
    call_prefix, module_kind, owner_fqn = semantic_extract.classify_bsl_path(root, path)
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return [], []

    rel_path = path.relative_to(root).as_posix()
    lines = text.splitlines()
    total = len(lines)

    regions: list[str] = []
    comment_buf: list[str] = []
    directive_buf: list[str] = []
    methods: list[AuditMethod] = []
    edges: list[AuditCallEdge] = []
    module_level_ranges: list[tuple[int, int]] = []
    mod_block_start: int | None = None

    i = 0
    while i < total:
        raw = lines[i]
        stripped = raw.strip()
        m_reg = semantic_extract._REGION_START.match(raw)
        if m_reg:
            regions.append(m_reg.group(1))
            comment_buf.clear()
            directive_buf.clear()
            i += 1
            continue
        if semantic_extract._REGION_END.match(raw):
            if regions:
                regions.pop()
            comment_buf.clear()
            directive_buf.clear()
            i += 1
            continue
        if stripped.startswith("//"):
            comment_buf.append(stripped[2:].strip())
            i += 1
            continue
        if semantic_extract._DIRECTIVE.match(raw):
            directive_buf.append(stripped)
            i += 1
            continue
        if not stripped:
            if not directive_buf:
                comment_buf.clear()
            i += 1
            continue

        m_proc = semantic_extract._PROC_HEAD.match(raw)
        if m_proc:
            if mod_block_start is not None:
                module_level_ranges.append((mod_block_start, i - 1))
                mod_block_start = None
            start_line = i + 1
            first_code = semantic_extract._strip_line_comment(raw).strip()
            sig_parts = [first_code]
            j = i
            while ")" not in sig_parts[-1] and j + 1 < total and j - i < 20:
                j += 1
                piece = semantic_extract._strip_line_comment(lines[j]).strip()
                if piece:
                    sig_parts.append(piece)
            header_end_idx = j
            full_sig = " ".join(sig_parts)
            is_export = 1 if semantic_extract._EXPORT_RE.search(full_sig) else 0

            # Find matching EndProcedure / EndFunction
            end_idx = header_end_idx
            unclosed = False
            k = header_end_idx + 1
            while k < total:
                if _END_PROC_RE.match(lines[k]):
                    end_idx = k
                    break
                if semantic_extract._PROC_HEAD.match(lines[k]):
                    end_idx = k - 1
                    unclosed = True
                    break
                k += 1
            else:
                end_idx = total - 1
                unclosed = True

            name = m_proc.group("name")
            raw_kind = m_proc.group("kind").lower()
            proc_kind = "Function" if raw_kind in ("функция", "function") else "Procedure"
            region_lowers = {r.lower() for r in regions}
            if is_export and (region_lowers & semantic_extract._PUBLIC_REGIONS):
                visibility = "publicApi"
            elif is_export and (region_lowers & semantic_extract._INTERNAL_REGIONS):
                visibility = "internalApi"
            elif is_export:
                visibility = "exported"
            else:
                visibility = "private"

            doc = "\n".join(comment_buf[-35:]).strip()[: semantic_extract._DOC_CHAR_LIMIT]
            call_path = f"{call_prefix}.{name}"
            name_tokens = f"{semantic_extract.split_camel(call_prefix)} {semantic_extract.split_camel(name)}".strip()
            body = "\n".join(lines[i : end_idx + 1])

            methods.append(AuditMethod(
                project=project,
                path=rel_path,
                owner_fqn=owner_fqn,
                module_kind=module_kind,
                call_prefix=call_prefix,
                name=name,
                name_tokens=name_tokens,
                call_path=call_path,
                kind=proc_kind,
                is_export=is_export,
                visibility=visibility,
                region="/".join(regions),
                directive=" ".join(directive_buf),
                signature=full_sig,
                doc=doc,
                start_line=start_line,
                end_line=end_idx + 1,
                line_count=(end_idx - i) + 1,
                body=body,
            ))

            for raw_call, qual, callee_name, line_no, count in _extract_calls_from_lines(
                lines, i, end_idx, skip_header_end=header_end_idx
            ):
                edges.append(AuditCallEdge(
                    project=project,
                    caller_path=rel_path,
                    caller_fqn=owner_fqn,
                    caller_module_kind=module_kind,
                    caller_call_prefix=call_prefix,
                    caller_method=name,
                    caller_call_path=call_path,
                    callee_raw=raw_call,
                    callee_qualifier=qual,
                    callee_method=callee_name,
                    callee_call_path="",
                    edge_kind="raw",
                    line=line_no,
                    call_count=count,
                ))

            comment_buf.clear()
            directive_buf.clear()
            i = (header_end_idx + 1) if unclosed else (end_idx + 1)
            continue

        if mod_block_start is None:
            mod_block_start = i
        comment_buf.clear()
        directive_buf.clear()
        i += 1

    if mod_block_start is not None:
        module_level_ranges.append((mod_block_start, total - 1))

    for r_start, r_end in module_level_ranges:
        for raw_call, qual, callee_name, line_no, count in _extract_calls_from_lines(
            lines, r_start, r_end, skip_header_end=-1
        ):
            edges.append(AuditCallEdge(
                project=project,
                caller_path=rel_path,
                caller_fqn=owner_fqn,
                caller_module_kind=module_kind,
                caller_call_prefix=call_prefix,
                caller_method="<module>",
                caller_call_path=f"{call_prefix}.<module>",
                callee_raw=raw_call,
                callee_qualifier=qual,
                callee_method=callee_name,
                callee_call_path="",
                edge_kind="raw",
                line=line_no,
                call_count=count,
            ))

    return methods, edges


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _child_text(elem: ET.Element, tag_name: str) -> str:
    for child in elem:
        if _local_tag(child.tag) == tag_name:
            return (child.text or "").strip()
    return ""


def _child_texts(elem: ET.Element, tag_name: str) -> list[str]:
    out: list[str] = []
    for child in elem:
        if _local_tag(child.tag) == tag_name:
            val = (child.text or "").strip()
            if val:
                out.append(val)
    return out


def _localized_map(elem: ET.Element, tag_name: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for child in elem:
        if _local_tag(child.tag) == tag_name:
            k = _child_text(child, "key")
            v = _child_text(child, "value")
            if k and v:
                values[k] = v
    return values


def _render_xml_type(type_elem: ET.Element | None) -> str:
    if type_elem is None:
        return ""
    raw_types = _child_texts(type_elem, "types")
    if not raw_types:
        return ""
    str_len = ""
    num_qual = ""
    date_frac = ""
    for child in type_elem:
        lt = _local_tag(child.tag)
        if lt == "stringQualifiers":
            ln = _child_text(child, "length")
            str_len = f"({ln})" if ln else ""
        elif lt == "numberQualifiers":
            prec = _child_text(child, "precision")
            scale = _child_text(child, "scale")
            if prec:
                num_qual = f"({prec},{scale})" if scale else f"({prec})"
        elif lt == "dateQualifiers":
            frac = _child_text(child, "dateFractions")
            if frac:
                date_frac = f"({frac})"
    rendered: list[str] = []
    for t in raw_types:
        if t == "String" and str_len:
            rendered.append(f"String{str_len}")
        elif t == "Number" and num_qual:
            rendered.append(f"Number{num_qual}")
        elif t == "Date" and date_frac:
            rendered.append(f"Date{date_frac}")
        else:
            rendered.append(t)
    return " | ".join(rendered)


def _classify_mdo_path(root: Path, path: Path, root_tag: str, xml_name: str) -> tuple[str, str, str]:
    """Return (fqn, kind, name) for an EDT .mdo file."""
    parts = [p for p in path.relative_to(root).parts if p != "src"]
    kind = root_tag or "MetadataObject"
    name = xml_name or path.stem
    if not parts:
        return (f"{kind}.{name}", kind, name)
    if parts[0] == "Configuration":
        return ("Configuration", "Configuration", name)
    # Handle nested Subsystems/A/Subsystems/B/B.mdo
    if parts[0] == "Subsystems" and len(parts) >= 5:
        segments: list[str] = []
        idx = 0
        while idx + 1 < len(parts) and parts[idx] == "Subsystems":
            segments.append(f"Subsystem.{parts[idx + 1]}")
            idx += 2
        if segments:
            return (".".join(segments), "Subsystem", name)
    top_kind = _MDO_KIND_DIRS.get(parts[0], kind)
    obj_name = parts[1] if len(parts) >= 2 else name
    return (f"{top_kind}.{obj_name}", top_kind, name)


def _normalize_handler_target(raw_handler: str) -> tuple[str, str]:
    """Convert 'CommonModule.Foo.Bar' -> ('Foo', 'Bar'), or ('', raw) otherwise."""
    text = raw_handler.strip()
    if not text:
        return "", ""
    parts = [p.strip() for p in text.split(".") if p.strip()]
    if len(parts) >= 3 and parts[0].lower() in ("commonmodule", "общиймодуль"):
        return parts[1], parts[2]
    if len(parts) == 2:
        return parts[0], parts[1]
    return "", parts[-1]


def extract_mdo_metadata(
    root: Path,
    path: Path,
    project: str,
) -> tuple[AuditMetadataObject | None, list[AuditMetadataMember], list[AuditCallEdge]]:
    """Parse one EDT .mdo XML file into an object record, child members, and declarative edges."""
    try:
        tree = ET.parse(path)
    except (ET.ParseError, OSError):
        return None, [], []
    xml_root = tree.getroot()
    root_tag = _local_tag(xml_root.tag)
    xml_name = _child_text(xml_root, "name") or path.stem
    fqn, kind, name = _classify_mdo_path(root, path, root_tag, xml_name)
    rel_path = path.relative_to(root).as_posix()

    synonyms = _localized_map(xml_root, "synonym")
    syn_ru = synonyms.get("ru", "")
    syn_en = synonyms.get("en", "")
    comment = _child_text(xml_root, "comment")

    props: dict[str, object] = {}
    if kind == "CommonModule":
        for flag in _COMMON_MODULE_BOOL_PROPS:
            val = _child_text(xml_root, flag)
            if val:
                props[flag] = val.lower() == "true"
    for prop_name in _SCALAR_MDO_PROPS:
        val = _child_text(xml_root, prop_name)
        if val:
            if val.lower() in ("true", "false"):
                props[prop_name] = val.lower() == "true"
            else:
                props[prop_name] = val

    type_elem = next((c for c in xml_root if _local_tag(c.tag) == "type"), None)
    own_type = _render_xml_type(type_elem)
    if own_type:
        props["valueType"] = own_type

    reg_records = _child_texts(xml_root, "registerRecords")
    if reg_records:
        props["registerRecords"] = reg_records

    sources: list[str] = []
    for child in xml_root:
        if _local_tag(child.tag) == "source":
            sources.extend(_child_texts(child, "types"))
    if sources:
        props["sources"] = sources

    members: list[AuditMetadataMember] = []
    edges: list[AuditCallEdge] = []

    def _parse_member(elem: ET.Element, member_kind: str, parent_member: str = "") -> AuditMetadataMember | None:
        m_name = _child_text(elem, "name")
        if not m_name:
            return None
        m_syn = _localized_map(elem, "synonym").get("ru", "")
        m_tip = _localized_map(elem, "toolTip").get("ru", "")
        m_comment = _child_text(elem, "comment")
        m_type_el = next((c for c in elem if _local_tag(c.tag) == "type"), None)
        m_type = _render_xml_type(m_type_el)
        m_index = _child_text(elem, "indexing")
        m_props: dict[str, str] = {}
        for extra in ("use", "fillChecking", "mainFilter", "mainTable", "httpMethod", "handler", "template", "procedureName"):
            ev = _child_text(elem, extra)
            if ev:
                m_props[extra] = ev
        return AuditMetadataMember(
            project=project,
            owner_fqn=fqn,
            member_kind=member_kind,
            parent_member=parent_member,
            name=m_name,
            synonym_ru=m_syn,
            comment=m_comment,
            tooltip_ru=m_tip,
            value_type=m_type,
            indexing=m_index,
            properties_json=json.dumps(m_props, ensure_ascii=False) if m_props else "",
        )

    for tag_name, m_kind in _MEMBER_GROUPS:
        for child in xml_root:
            if _local_tag(child.tag) == tag_name:
                parsed = _parse_member(child, m_kind)
                if parsed is not None:
                    members.append(parsed)

    # Tabular sections and their nested attributes
    for child in xml_root:
        if _local_tag(child.tag) == "tabularSections":
            ts = _parse_member(child, "tabularSection")
            if ts is not None:
                members.append(ts)
                for sub in child:
                    if _local_tag(sub.tag) == "attributes":
                        sub_attr = _parse_member(sub, "tabularAttribute", parent_member=ts.name)
                        if sub_attr is not None:
                            members.append(sub_attr)

    # HTTPService urlTemplates + methods
    for child in xml_root:
        if _local_tag(child.tag) == "urlTemplates":
            ut = _parse_member(child, "urlTemplate")
            if ut is not None:
                members.append(ut)
                for m_el in child:
                    if _local_tag(m_el.tag) == "methods":
                        um = _parse_member(m_el, "urlMethod", parent_member=ut.name)
                        if um is not None:
                            members.append(um)
                            handler = _child_text(m_el, "handler")
                            if handler:
                                edges.append(AuditCallEdge(
                                    project=project,
                                    caller_path=rel_path,
                                    caller_fqn=fqn,
                                    caller_module_kind="HTTPService",
                                    caller_call_prefix=fqn,
                                    caller_method=f"<http:{ut.name}.{um.name}>",
                                    caller_call_path=f"{fqn}.{ut.name}.{um.name}",
                                    callee_raw=handler,
                                    callee_qualifier=f"{fqn}.Module",
                                    callee_method=handler,
                                    callee_call_path=f"{fqn}.Module.{handler}",
                                    edge_kind="http_service",
                                    line=1,
                                    call_count=1,
                                ))

    # WebService operations
    for child in xml_root:
        if _local_tag(child.tag) == "operations":
            op = _parse_member(child, "wsOperation")
            if op is not None:
                members.append(op)
                proc = _child_text(child, "procedureName")
                if proc:
                    edges.append(AuditCallEdge(
                        project=project,
                        caller_path=rel_path,
                        caller_fqn=fqn,
                        caller_module_kind="WebService",
                        caller_call_prefix=fqn,
                        caller_method=f"<ws:{op.name}>",
                        caller_call_path=f"{fqn}.{op.name}",
                        callee_raw=proc,
                        callee_qualifier=f"{fqn}.Module",
                        callee_method=proc,
                        callee_call_path=f"{fqn}.Module.{proc}",
                        edge_kind="web_service",
                        line=1,
                        call_count=1,
                    ))

    # Standard attributes with custom synonym / fillChecking / indexing
    for child in xml_root:
        if _local_tag(child.tag) == "standardAttributes":
            sa = _parse_member(child, "standardAttribute")
            if sa is not None and (sa.synonym_ru or sa.indexing or sa.properties_json):
                members.append(sa)

    # Declarative EventSubscription / ScheduledJob edges
    if kind == "EventSubscription" and isinstance(props.get("handler"), str):
        qual, meth = _normalize_handler_target(str(props["handler"]))
        if meth:
            ev_name = str(props.get("event") or "Event")
            edges.append(AuditCallEdge(
                project=project,
                caller_path=rel_path,
                caller_fqn=fqn,
                caller_module_kind="EventSubscription",
                caller_call_prefix=fqn,
                caller_method=f"<event:{ev_name}>",
                caller_call_path=fqn,
                callee_raw=str(props["handler"]),
                callee_qualifier=qual,
                callee_method=meth,
                callee_call_path=f"{qual}.{meth}" if qual else "",
                edge_kind="event_subscription",
                line=1,
                call_count=1,
            ))
    elif kind == "ScheduledJob" and isinstance(props.get("methodName"), str):
        qual, meth = _normalize_handler_target(str(props["methodName"]))
        if meth:
            edges.append(AuditCallEdge(
                project=project,
                caller_path=rel_path,
                caller_fqn=fqn,
                caller_module_kind="ScheduledJob",
                caller_call_prefix=fqn,
                caller_method="<scheduledJob>",
                caller_call_path=fqn,
                callee_raw=str(props["methodName"]),
                callee_qualifier=qual,
                callee_method=meth,
                callee_call_path=f"{qual}.{meth}" if qual else "",
                edge_kind="scheduled_job",
                line=1,
                call_count=1,
            ))

    member_labels: list[str] = []
    for mem in members:
        if mem.member_kind in ("attribute", "dimension", "resource", "tabularSection", "tabularAttribute", "enumValue"):
            label = f"{mem.parent_member}.{mem.name}" if mem.parent_member else mem.name
            if mem.synonym_ru and mem.synonym_ru.lower() != mem.name.lower():
                label = f"{label} ({mem.synonym_ru})"
            if mem.value_type:
                label = f"{label}: {mem.value_type}"
            member_labels.append(label)

    summary_parts = [fqn]
    if syn_ru:
        summary_parts.append(syn_ru)
    if syn_en and syn_en != syn_ru:
        summary_parts.append(syn_en)
    if comment:
        summary_parts.append(comment)
    if own_type:
        summary_parts.append(f"Type: {own_type}")
    if member_labels:
        summary_parts.append("Members: " + "; ".join(member_labels[:80]))
    summary_text = "\n".join(summary_parts).strip()

    obj = AuditMetadataObject(
        project=project,
        path=rel_path,
        fqn=fqn,
        kind=kind,
        name=name,
        name_tokens=f"{semantic_extract.split_camel(kind)} {semantic_extract.split_camel(name)} {syn_ru}".strip(),
        synonym_ru=syn_ru,
        synonym_en=syn_en,
        comment=comment,
        properties_json=json.dumps(props, ensure_ascii=False) if props else "{}",
        summary_text=summary_text,
    )
    return obj, members, edges


def metadata_to_indexed_item(obj: AuditMetadataObject) -> semantic_extract.IndexedItem:
    """Convert an AuditMetadataObject into a compact IndexedItem for optional vector search."""
    embed_text = f"{obj.fqn}\n{obj.name_tokens}\n{obj.summary_text[: semantic_extract._EMBED_DOC_LIMIT]}".strip()
    first_doc = obj.synonym_ru or obj.comment or obj.fqn
    return semantic_extract.IndexedItem(
        source="metadata",
        project=obj.project,
        path=obj.path,
        line=1,
        call_path=obj.fqn,
        owner_fqn=obj.fqn,
        module_kind=obj.kind,
        name=obj.name,
        name_tokens=obj.name_tokens,
        signature=f"{obj.kind}.{obj.name}" + (f" ({obj.synonym_ru})" if obj.synonym_ru else ""),
        directive="",
        visibility="publicApi",
        deprecated=0,
        doc=obj.summary_text[: semantic_extract._DOC_CHAR_LIMIT],
        first_doc=first_doc[: semantic_extract._FIRST_DOC_LIMIT],
        embed_text=embed_text,
        content_hash=semantic_extract.content_hash_for(embed_text),
    )


def extract_form_bindings(root: Path, path: Path, project: str) -> list[AuditCallEdge]:
    """Extract declarative event handler and command action bindings from a Form.form file."""
    call_prefix, _module_kind, form_fqn = semantic_extract.classify_bsl_path(root, path)
    try:
        tree = ET.parse(path)
    except (ET.ParseError, OSError):
        return []
    xml_root = tree.getroot()
    rel_path = path.relative_to(root).as_posix()

    edges: list[AuditCallEdge] = []
    seen: set[tuple[str, str]] = set()

    def _walk(elem: ET.Element, owner_label: str) -> None:
        elem_name = _child_text(elem, "name")
        lt = _local_tag(elem.tag)
        cur_label = elem_name if (elem_name and lt not in ("handlers", "formCommands", "Form")) else owner_label

        if lt == "handlers":
            ev = _child_text(elem, "event")
            handler = _child_text(elem, "name")
            if handler:
                caller_m = f"<form:{owner_label}.{ev}>" if owner_label else f"<form:{ev or 'Event'}>"
                key = (caller_m.lower(), handler.lower())
                if key not in seen:
                    seen.add(key)
                    edges.append(AuditCallEdge(
                        project=project,
                        caller_path=rel_path,
                        caller_fqn=form_fqn,
                        caller_module_kind="Form",
                        caller_call_prefix=call_prefix,
                        caller_method=caller_m,
                        caller_call_path=f"{form_fqn}.{caller_m}",
                        callee_raw=handler,
                        callee_qualifier=call_prefix,
                        callee_method=handler,
                        callee_call_path=f"{call_prefix}.{handler}",
                        edge_kind="form_handler",
                        line=1,
                        call_count=1,
                    ))
            return

        if lt == "formCommands":
            cmd_name = _child_text(elem, "name")
            action = _child_text(elem, "action")
            if action:
                caller_m = f"<form:Command.{cmd_name}>" if cmd_name else "<form:Command>"
                key = (caller_m.lower(), action.lower())
                if key not in seen:
                    seen.add(key)
                    edges.append(AuditCallEdge(
                        project=project,
                        caller_path=rel_path,
                        caller_fqn=form_fqn,
                        caller_module_kind="Form",
                        caller_call_prefix=call_prefix,
                        caller_method=caller_m,
                        caller_call_path=f"{form_fqn}.{caller_m}",
                        callee_raw=action,
                        callee_qualifier=call_prefix,
                        callee_method=action,
                        callee_call_path=f"{call_prefix}.{action}",
                        edge_kind="form_handler",
                        line=1,
                        call_count=1,
                    ))
            return

        for child in elem:
            _walk(child, cur_label)

    _walk(xml_root, "")
    return edges


_DECLARATIVE_EDGE_KINDS = frozenset((
    "event_subscription",
    "scheduled_job",
    "http_service",
    "web_service",
    "form_handler",
))


def init_audit_tables(conn: sqlite3.Connection) -> None:
    """Create the offline audit tables and indexes inside the semantic index SQLite database."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_methods (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_key TEXT NOT NULL,
            project TEXT NOT NULL,
            path TEXT NOT NULL,
            owner_fqn TEXT NOT NULL,
            module_kind TEXT NOT NULL,
            call_prefix TEXT NOT NULL,
            name TEXT NOT NULL,
            name_tokens TEXT NOT NULL,
            call_path TEXT NOT NULL,
            kind TEXT NOT NULL,
            is_export INTEGER NOT NULL,
            visibility TEXT NOT NULL,
            region TEXT NOT NULL,
            directive TEXT NOT NULL,
            signature TEXT NOT NULL,
            doc TEXT NOT NULL,
            start_line INTEGER NOT NULL,
            end_line INTEGER NOT NULL,
            line_count INTEGER NOT NULL,
            body TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS audit_methods_fts USING fts5(
            call_path,
            name_tokens,
            signature,
            doc,
            body,
            content='audit_methods',
            content_rowid='id',
            tokenize='unicode61 remove_diacritics 0'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS metadata_objects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_key TEXT NOT NULL,
            project TEXT NOT NULL,
            path TEXT NOT NULL,
            fqn TEXT NOT NULL,
            kind TEXT NOT NULL,
            name TEXT NOT NULL,
            name_tokens TEXT NOT NULL,
            synonym_ru TEXT NOT NULL,
            synonym_en TEXT NOT NULL,
            comment TEXT NOT NULL,
            properties_json TEXT NOT NULL,
            summary_text TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS metadata_objects_fts USING fts5(
            fqn,
            name_tokens,
            synonym_ru,
            comment,
            summary_text,
            content='metadata_objects',
            content_rowid='id',
            tokenize='unicode61 remove_diacritics 0'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS metadata_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            object_id INTEGER NOT NULL,
            file_key TEXT NOT NULL,
            project TEXT NOT NULL,
            owner_fqn TEXT NOT NULL,
            member_kind TEXT NOT NULL,
            parent_member TEXT NOT NULL,
            name TEXT NOT NULL,
            synonym_ru TEXT NOT NULL,
            comment TEXT NOT NULL,
            tooltip_ru TEXT NOT NULL,
            value_type TEXT NOT NULL,
            indexing TEXT NOT NULL,
            properties_json TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS call_edges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_key TEXT NOT NULL,
            project TEXT NOT NULL,
            caller_path TEXT NOT NULL,
            caller_fqn TEXT NOT NULL,
            caller_module_kind TEXT NOT NULL,
            caller_call_prefix TEXT NOT NULL,
            caller_method TEXT NOT NULL,
            caller_call_path TEXT NOT NULL,
            callee_raw TEXT NOT NULL,
            callee_qualifier TEXT NOT NULL,
            callee_method TEXT NOT NULL,
            callee_call_path TEXT NOT NULL,
            edge_kind TEXT NOT NULL,
            line INTEGER NOT NULL,
            call_count INTEGER NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_methods_file ON audit_methods(file_key)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_methods_call_path ON audit_methods(call_path COLLATE NOCASE)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_methods_owner ON audit_methods(owner_fqn COLLATE NOCASE, name COLLATE NOCASE)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_methods_filter ON audit_methods(module_kind, visibility, is_export)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_md_obj_file ON metadata_objects(file_key)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_md_obj_fqn ON metadata_objects(fqn COLLATE NOCASE)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_md_obj_kind ON metadata_objects(kind, name)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_md_mem_obj ON metadata_members(object_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_md_mem_file ON metadata_members(file_key)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_md_mem_owner ON metadata_members(owner_fqn COLLATE NOCASE, member_kind)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_call_edges_file ON call_edges(file_key)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_call_edges_caller ON call_edges(caller_call_path COLLATE NOCASE)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_call_edges_callee ON call_edges(callee_call_path COLLATE NOCASE)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_call_edges_callee_m ON call_edges(callee_method COLLATE NOCASE)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_call_edges_kind ON call_edges(edge_kind)")


def audit_methods_to_indexed_items(
    methods: Sequence[AuditMethod],
    *,
    scope: str = "export_no_forms",
) -> list[semantic_extract.IndexedItem]:
    """Derive showcase IndexedItems from already-parsed AuditMethods without re-reading BSL."""
    items: list[semantic_extract.IndexedItem] = []
    for m in methods:
        if scope == "export_no_forms" and m.module_kind == "FormModule":
            continue
        if scope in ("export_no_forms", "export") and not m.is_export:
            continue
        items.append(semantic_extract.build_bsl_indexed_item(
            project=m.project,
            rel_path=m.path,
            line=m.start_line,
            call_prefix=m.call_prefix,
            owner_fqn=m.owner_fqn,
            module_kind=m.module_kind,
            name=m.name,
            signature=m.signature,
            directive=m.directive,
            visibility=m.visibility,
            doc=m.doc,
        ))
    return items


def _fts_delete_audit_methods(conn: sqlite3.Connection, file_key: str) -> None:
    conn.execute(
        """
        INSERT INTO audit_methods_fts(
            audit_methods_fts, rowid, call_path, name_tokens, signature, doc, body
        )
        SELECT 'delete', id, call_path, name_tokens, signature, doc, body
        FROM audit_methods WHERE file_key = ?
        """,
        (file_key,),
    )


def _fts_insert_audit_methods(conn: sqlite3.Connection, file_key: str) -> None:
    conn.execute(
        """
        INSERT INTO audit_methods_fts(rowid, call_path, name_tokens, signature, doc, body)
        SELECT id, call_path, name_tokens, signature, doc, body
        FROM audit_methods WHERE file_key = ?
        """,
        (file_key,),
    )


def _fts_delete_metadata_objects(conn: sqlite3.Connection, file_key: str) -> None:
    conn.execute(
        """
        INSERT INTO metadata_objects_fts(
            metadata_objects_fts, rowid, fqn, name_tokens, synonym_ru, comment, summary_text
        )
        SELECT 'delete', id, fqn, name_tokens, synonym_ru, comment, summary_text
        FROM metadata_objects WHERE file_key = ?
        """,
        (file_key,),
    )


def _fts_insert_metadata_objects(conn: sqlite3.Connection, file_key: str) -> None:
    conn.execute(
        """
        INSERT INTO metadata_objects_fts(rowid, fqn, name_tokens, synonym_ru, comment, summary_text)
        SELECT id, fqn, name_tokens, synonym_ru, comment, summary_text
        FROM metadata_objects WHERE file_key = ?
        """,
        (file_key,),
    )


def delete_audit_file(
    conn: sqlite3.Connection,
    file_key: str,
    *,
    update_fts: bool = False,
) -> None:
    """Remove all audit rows owned by one file_key."""
    if update_fts:
        _fts_delete_audit_methods(conn, file_key)
        _fts_delete_metadata_objects(conn, file_key)
    conn.execute("DELETE FROM audit_methods WHERE file_key = ?", (file_key,))
    conn.execute("DELETE FROM metadata_members WHERE file_key = ?", (file_key,))
    conn.execute("DELETE FROM metadata_objects WHERE file_key = ?", (file_key,))
    conn.execute("DELETE FROM call_edges WHERE file_key = ?", (file_key,))


def _insert_call_edges(conn: sqlite3.Connection, file_key: str, edges: Sequence[AuditCallEdge]) -> None:
    if not edges:
        return
    conn.executemany(
        """
        INSERT INTO call_edges (
            file_key, project, caller_path, caller_fqn, caller_module_kind,
            caller_call_prefix, caller_method, caller_call_path, callee_raw,
            callee_qualifier, callee_method, callee_call_path, edge_kind, line, call_count
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                file_key, e.project, e.caller_path, e.caller_fqn, e.caller_module_kind,
                e.caller_call_prefix, e.caller_method, e.caller_call_path, e.callee_raw,
                e.callee_qualifier, e.callee_method, e.callee_call_path, e.edge_kind,
                e.line, e.call_count,
            )
            for e in edges
        ],
    )


def upsert_audit_bsl(
    conn: sqlite3.Connection,
    file_key: str,
    methods: Sequence[AuditMethod],
    edges: Sequence[AuditCallEdge],
    *,
    update_fts: bool = False,
) -> None:
    """Replace audit methods and raw BSL call edges for one .bsl file."""
    if update_fts:
        _fts_delete_audit_methods(conn, file_key)
    conn.execute("DELETE FROM audit_methods WHERE file_key = ?", (file_key,))
    conn.execute("DELETE FROM call_edges WHERE file_key = ?", (file_key,))
    if methods:
        conn.executemany(
            """
            INSERT INTO audit_methods (
                file_key, project, path, owner_fqn, module_kind, call_prefix,
                name, name_tokens, call_path, kind, is_export, visibility,
                region, directive, signature, doc, start_line, end_line, line_count, body
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    file_key, m.project, m.path, m.owner_fqn, m.module_kind, m.call_prefix,
                    m.name, m.name_tokens, m.call_path, m.kind, m.is_export, m.visibility,
                    m.region, m.directive, m.signature, m.doc, m.start_line, m.end_line,
                    m.line_count, m.body,
                )
                for m in methods
            ],
        )
        if update_fts:
            _fts_insert_audit_methods(conn, file_key)
    _insert_call_edges(conn, file_key, edges)


def upsert_audit_mdo(
    conn: sqlite3.Connection,
    file_key: str,
    obj: AuditMetadataObject | None,
    members: Sequence[AuditMetadataMember],
    edges: Sequence[AuditCallEdge],
    *,
    update_fts: bool = False,
) -> None:
    """Replace metadata object, members, and declarative edges for one .mdo file."""
    if update_fts:
        _fts_delete_metadata_objects(conn, file_key)
    conn.execute("DELETE FROM metadata_members WHERE file_key = ?", (file_key,))
    conn.execute("DELETE FROM metadata_objects WHERE file_key = ?", (file_key,))
    conn.execute("DELETE FROM call_edges WHERE file_key = ?", (file_key,))
    if obj is None:
        return
    cur = conn.execute(
        """
        INSERT INTO metadata_objects (
            file_key, project, path, fqn, kind, name, name_tokens,
            synonym_ru, synonym_en, comment, properties_json, summary_text
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            file_key, obj.project, obj.path, obj.fqn, obj.kind, obj.name,
            obj.name_tokens, obj.synonym_ru, obj.synonym_en, obj.comment,
            obj.properties_json, obj.summary_text,
        ),
    )
    obj_id = int(cur.lastrowid)
    if update_fts:
        _fts_insert_metadata_objects(conn, file_key)
    if members:
        conn.executemany(
            """
            INSERT INTO metadata_members (
                object_id, file_key, project, owner_fqn, member_kind, parent_member,
                name, synonym_ru, comment, tooltip_ru, value_type, indexing, properties_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    obj_id, file_key, mem.project, mem.owner_fqn, mem.member_kind,
                    mem.parent_member, mem.name, mem.synonym_ru, mem.comment,
                    mem.tooltip_ru, mem.value_type, mem.indexing, mem.properties_json,
                )
                for mem in members
            ],
        )
    _insert_call_edges(conn, file_key, edges)


def upsert_audit_form(
    conn: sqlite3.Connection,
    file_key: str,
    edges: Sequence[AuditCallEdge],
) -> None:
    """Replace declarative form handler/command call edges for one Form.form file."""
    conn.execute("DELETE FROM call_edges WHERE file_key = ?", (file_key,))
    _insert_call_edges(conn, file_key, edges)


def resolve_call_edges(conn: sqlite3.Connection) -> dict[str, int]:
    """Resolve raw BSL call sites against indexed audit_methods and metadata_objects.

    Drops noisy unqualified platform builtin calls while keeping resolved configuration calls,
    declarative bindings, dynamic execution calls (Execute/Eval), and unresolved qualified calls.
    """
    # Build case-insensitive lookup maps from audit_methods and metadata_objects
    # 1. Per-file local methods: (project, path, method_lower) -> canonical call_path
    # 2. Full call_path lookup: (project, call_path_lower) -> canonical call_path
    # 3. CommonModule names per project: (project, mod_lower) -> canonical mod_name
    # 4. Global CommonModule exported methods: (project, method_lower) -> canonical call_path
    # 5. Known metadata FQNs: (project, fqn_lower) -> canonical fqn
    local_methods: dict[tuple[str, str, str], str] = {}
    call_path_map: dict[tuple[str, str], str] = {}
    common_modules: dict[tuple[str, str], str] = {}
    global_mod_names: set[tuple[str, str]] = set()
    known_md_fqns: dict[tuple[str, str], str] = {}

    for project, fqn, kind, name, props_json in conn.execute(
        "SELECT project, fqn, kind, name, properties_json FROM metadata_objects"
    ).fetchall():
        known_md_fqns[(project, fqn.lower())] = fqn
        if kind == "CommonModule":
            common_modules[(project, name.lower())] = name
            if props_json and '"global": true' in props_json.lower():
                global_mod_names.add((project, name.lower()))

    global_methods: dict[tuple[str, str], str] = {}
    for project, path, module_kind, call_prefix, name, call_path, is_export in conn.execute(
        "SELECT project, path, module_kind, call_prefix, name, call_path, is_export FROM audit_methods"
    ).fetchall():
        n_low = name.lower()
        local_methods[(project, path, n_low)] = call_path
        call_path_map[(project, call_path.lower())] = call_path
        if module_kind == "CommonModule":
            cp_low = call_prefix.lower()
            common_modules.setdefault((project, cp_low), call_prefix)
            if is_export and (project, cp_low) in global_mod_names:
                global_methods.setdefault((project, n_low), call_path)

    updates: list[tuple[str, str, int]] = []
    to_delete: list[tuple[int]] = []

    rows = conn.execute(
        """
        SELECT id, project, caller_path, caller_call_prefix,
               callee_qualifier, callee_method, callee_call_path, edge_kind
        FROM call_edges
        """
    ).fetchall()

    for edge_id, project, caller_path, caller_prefix, qual, method, cur_target, cur_kind in rows:
        m_low = method.lower()

        if cur_kind in _DECLARATIVE_EDGE_KINDS:
            canon = call_path_map.get((project, cur_target.lower()))
            if canon and canon != cur_target:
                updates.append((canon, cur_kind, edge_id))
            continue

        if not qual:
            # Unqualified call: local method -> global CommonModule export -> dynamic_exec -> drop builtin
            local_hit = local_methods.get((project, caller_path, m_low))
            if local_hit is not None:
                if cur_target != local_hit or cur_kind != "local":
                    updates.append((local_hit, "local", edge_id))
                continue
            global_hit = global_methods.get((project, m_low))
            if global_hit is not None:
                if cur_target != global_hit or cur_kind != "global_module":
                    updates.append((global_hit, "global_module", edge_id))
                continue
            if m_low in _DYNAMIC_EXEC_NAMES:
                if cur_target != method or cur_kind != "dynamic_exec":
                    updates.append((method, "dynamic_exec", edge_id))
                continue
            to_delete.append((edge_id,))
            continue

        q_parts = qual.split(".")
        first_low = q_parts[0].lower()

        # ThisObject.Method(...) / ЭтотОбъект.Метод(...)
        if len(q_parts) == 1 and first_low in _THIS_OBJECT_NAMES:
            local_hit = local_methods.get((project, caller_path, m_low))
            target = local_hit or f"{caller_prefix}.{method}"
            if cur_target != target or cur_kind != "this_object":
                updates.append((target, "this_object", edge_id))
            continue

        # CommonModules.ModName.Method(...) / ОбщиеМодули.ИмяМодуля.Метод(...)
        if len(q_parts) == 2 and first_low in _COMMON_MODULE_PREFIX:
            mod_canon = common_modules.get((project, q_parts[1].lower()), q_parts[1])
            candidate = f"{mod_canon}.{method}"
            resolved = call_path_map.get((project, candidate.lower()), candidate)
            if cur_target != resolved or cur_kind != "common_module":
                updates.append((resolved, "common_module", edge_id))
            continue

        # Direct CommonModule.Method(...)
        if len(q_parts) == 1:
            mod_canon = common_modules.get((project, first_low))
            if mod_canon is not None:
                candidate = f"{mod_canon}.{method}"
                resolved = call_path_map.get((project, candidate.lower()), candidate)
                if cur_target != resolved or cur_kind != "common_module":
                    updates.append((resolved, "common_module", edge_id))
                continue

        # Metadata manager calls: Справочники.Товары.Метод(...) / Catalogs.Products.Method(...)
        if len(q_parts) == 2 and first_low in _MANAGER_COLLECTIONS:
            md_kind = _MANAGER_COLLECTIONS[first_low]
            md_fqn_cand = f"{md_kind}.{q_parts[1]}"
            md_fqn = known_md_fqns.get((project, md_fqn_cand.lower()), md_fqn_cand)
            mgr_cand = f"{md_fqn}.ManagerModule.{method}"
            mgr_hit = call_path_map.get((project, mgr_cand.lower()))
            if mgr_hit is not None:
                if cur_target != mgr_hit or cur_kind != "manager":
                    updates.append((mgr_hit, "manager", edge_id))
                continue
            if (project, md_fqn_cand.lower()) in known_md_fqns:
                platform_target = f"{md_fqn}.{method}"
                if cur_target != platform_target or cur_kind != "manager_platform":
                    updates.append((platform_target, "manager_platform", edge_id))
                continue

        # Qualified call through a variable or expression (unresolved statically)
        if cur_target != "" or cur_kind != "unresolved":
            updates.append(("", "unresolved", edge_id))

    if to_delete:
        conn.executemany("DELETE FROM call_edges WHERE id = ?", to_delete)
    if updates:
        conn.executemany(
            "UPDATE call_edges SET callee_call_path = ?, edge_kind = ? WHERE id = ?",
            updates,
        )

    total_edges = int(conn.execute("SELECT COUNT(*) FROM call_edges").fetchone()[0])
    resolved_edges = int(
        conn.execute("SELECT COUNT(*) FROM call_edges WHERE edge_kind != 'unresolved'").fetchone()[0]
    )
    return {"total": total_edges, "resolved": resolved_edges, "droppedBuiltins": len(to_delete)}


def rebuild_audit_fts(conn: sqlite3.Connection) -> None:
    """Rebuild both audit FTS5 tables after incremental changes."""
    conn.execute("INSERT INTO audit_methods_fts(audit_methods_fts) VALUES('rebuild')")
    conn.execute("INSERT INTO metadata_objects_fts(metadata_objects_fts) VALUES('rebuild')")


def has_audit_tables(conn: sqlite3.Connection) -> bool:
    """Return True if the audit_methods table exists in this index database."""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_methods'"
    ).fetchone()
    return row is not None


def audit_status(conn: sqlite3.Connection) -> dict:
    """Return compact statistics for the offline audit layer in an open index connection."""
    if not has_audit_tables(conn):
        return {"ready": False}
    meta = dict(conn.execute("SELECT key, value FROM meta WHERE key LIKE 'audit_%'").fetchall())
    total_methods = int(conn.execute("SELECT COUNT(*) FROM audit_methods").fetchone()[0])
    private_methods = int(
        conn.execute("SELECT COUNT(*) FROM audit_methods WHERE is_export = 0").fetchone()[0]
    )
    form_methods = int(
        conn.execute("SELECT COUNT(*) FROM audit_methods WHERE module_kind = 'FormModule'").fetchone()[0]
    )
    md_objects = int(conn.execute("SELECT COUNT(*) FROM metadata_objects").fetchone()[0])
    md_members = int(conn.execute("SELECT COUNT(*) FROM metadata_members").fetchone()[0])
    total_edges = int(conn.execute("SELECT COUNT(*) FROM call_edges").fetchone()[0])
    resolved_edges = int(
        conn.execute("SELECT COUNT(*) FROM call_edges WHERE edge_kind != 'unresolved'").fetchone()[0]
    )
    by_edge_kind = dict(
        conn.execute("SELECT edge_kind, COUNT(*) FROM call_edges GROUP BY edge_kind").fetchall()
    )
    by_module_kind = dict(
        conn.execute("SELECT module_kind, COUNT(*) FROM audit_methods GROUP BY module_kind").fetchall()
    )
    ready = meta.get("audit_enabled") == "1" and (total_methods > 0 or md_objects > 0)
    return {
        "ready": ready,
        "schemaVersion": meta.get("audit_schema_version", ""),
        "methods": total_methods,
        "privateMethods": private_methods,
        "formMethods": form_methods,
        "metadataObjects": md_objects,
        "metadataMembers": md_members,
        "callEdges": total_edges,
        "resolvedCallEdges": resolved_edges,
        "byEdgeKind": by_edge_kind,
        "byModuleKind": by_module_kind,
    }


def _not_built_error(db_path: Path) -> dict:
    return {
        "ok": False,
        "error": (
            "offline audit layer has not been built for this index yet; "
            "run edt_semantic_index with action='build' and audit=true "
            "(or 'edt-bridge-mcp semantic build --audit')"
        ),
        "indexPath": str(db_path),
    }


def _format_method_row(
    row: sqlite3.Row,
    *,
    include_body: bool = True,
    max_body_chars: int = 20000,
) -> dict:
    entry: dict = {
        "project": row["project"],
        "path": row["path"],
        "ownerFqn": row["owner_fqn"],
        "moduleKind": row["module_kind"],
        "callPath": row["call_path"],
        "name": row["name"],
        "kind": row["kind"],
        "export": bool(row["is_export"]),
        "visibility": row["visibility"],
        "startLine": row["start_line"],
        "endLine": row["end_line"],
        "lineCount": row["line_count"],
        "signature": row["signature"],
    }
    if row["region"]:
        entry["region"] = row["region"]
    if row["directive"]:
        entry["directive"] = row["directive"]
    if row["doc"]:
        entry["doc"] = row["doc"]
    if include_body:
        body = row["body"] or ""
        if max_body_chars > 0 and len(body) > max_body_chars:
            entry["body"] = body[:max_body_chars]
            entry["bodyTruncated"] = True
        else:
            entry["body"] = body
    return entry


def get_method(
    db_path: Path,
    *,
    call_path: str | None = None,
    owner_fqn: str | None = None,
    name: str | None = None,
    project: str | None = None,
    include_body: bool = True,
    max_body_chars: int = 20000,
    include_calls: bool = True,
    include_unresolved: bool = False,
    limit: int = 10,
) -> dict:
    """Fetch full audit details (including body and immediate calls) for matching method(s)."""
    if not db_path.is_file():
        return _not_built_error(db_path)
    limit = max(1, min(int(limit), 50))
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        if not has_audit_tables(conn):
            return _not_built_error(db_path)
        clauses: list[str] = []
        params: list = []
        if call_path:
            clauses.append("call_path = ? COLLATE NOCASE")
            params.append(call_path.strip())
        if owner_fqn:
            clauses.append("owner_fqn = ? COLLATE NOCASE")
            params.append(owner_fqn.strip())
        if name:
            clauses.append("name = ? COLLATE NOCASE")
            params.append(name.strip())
        if project:
            clauses.append("project = ?")
            params.append(project.strip())
        if not clauses:
            raise ValueError("method lookup requires at least one of callPath, ownerFqn, or name")

        rows = conn.execute(
            f"SELECT * FROM audit_methods WHERE {' AND '.join(clauses)} ORDER BY call_path LIMIT ?",
            [*params, limit],
        ).fetchall()

        methods_out: list[dict] = []
        for row in rows:
            item = _format_method_row(row, include_body=include_body, max_body_chars=max_body_chars)
            if include_calls:
                cp = row["call_path"]
                out_clause = "" if include_unresolved else "AND edge_kind != 'unresolved'"
                out_rows = conn.execute(
                    f"""
                    SELECT callee_raw, callee_call_path, edge_kind, line, call_count
                    FROM call_edges
                    WHERE caller_call_path = ? COLLATE NOCASE {out_clause}
                    ORDER BY line LIMIT 100
                    """,
                    (cp,),
                ).fetchall()
                in_rows = conn.execute(
                    """
                    SELECT caller_call_path, caller_fqn, caller_module_kind, caller_method,
                           edge_kind, line, call_count
                    FROM call_edges
                    WHERE callee_call_path = ? COLLATE NOCASE
                    ORDER BY caller_call_path LIMIT 100
                    """,
                    (cp,),
                ).fetchall()
                item["outgoingCalls"] = [
                    {
                        "callee": r["callee_call_path"] or r["callee_raw"],
                        "raw": r["callee_raw"],
                        "edgeKind": r["edge_kind"],
                        "line": r["line"],
                        "count": r["call_count"],
                    }
                    for r in out_rows
                ]
                item["incomingCallers"] = [
                    {
                        "caller": r["caller_call_path"],
                        "ownerFqn": r["caller_fqn"],
                        "moduleKind": r["caller_module_kind"],
                        "method": r["caller_method"],
                        "edgeKind": r["edge_kind"],
                        "line": r["line"],
                        "count": r["call_count"],
                    }
                    for r in in_rows
                ]
            methods_out.append(item)

        return {
            "ok": True,
            "action": "method",
            "total": len(methods_out),
            "methods": methods_out,
        }
    finally:
        conn.close()


def _fts_queries_from_text(query: str) -> list[tuple[str, str]]:
    """Build ordered (match_mode, fts_expr) attempts preserving exact CamelCase identifiers."""
    from . import semantic_index

    raw_words = [w.lower() for w in semantic_index._WORD_RE.findall(query)]
    raw_dedup = list(dict.fromkeys(raw_words))
    raw_terms = [w for w in raw_dedup if len(w) >= 2 and w not in semantic_index._STOPWORDS] or raw_dedup
    split_terms = semantic_index._query_terms(query)

    attempts: list[tuple[str, str]] = []
    seen_expr: set[str] = set()

    def _add(mode: str, expr: str) -> None:
        if expr and expr not in seen_expr:
            seen_expr.add(expr)
            attempts.append((mode, expr))

    if raw_terms:
        raw_toks = [f'"{t}"*' for t in raw_terms]
        _add("exact", " AND ".join(raw_toks))
    if split_terms:
        split_toks = semantic_index._fts_tokens(split_terms)
        _add("and", " AND ".join(split_toks))
        if len(split_toks) > 1:
            _add("or", " OR ".join(split_toks))
    return attempts


def search_methods(
    db_path: Path,
    query: str,
    *,
    projects: Sequence[str] | None = None,
    module_kinds: Sequence[str] | None = None,
    visibility: str = "all",
    owner_fqn: str | None = None,
    include_body: bool = False,
    max_body_chars: int = 8000,
    limit: int = 20,
    offset: int = 0,
) -> dict:
    """Full-text FTS5 search across all audit_methods (including private, forms, and bodies)."""
    if not db_path.is_file():
        return _not_built_error(db_path)
    query_clean = (query or "").strip()
    if not query_clean:
        raise ValueError("query must be a non-empty string for search_methods")
    limit = max(1, min(int(limit), 50))
    offset = max(0, int(offset))

    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        if not has_audit_tables(conn):
            return _not_built_error(db_path)
        attempts = _fts_queries_from_text(query_clean)
        if not attempts:
            return {"ok": True, "action": "search_methods", "query": query_clean, "returned": 0, "items": []}

        clauses: list[str] = []
        params: list = []
        if projects:
            ph = ",".join("?" for _ in projects)
            clauses.append(f"m.project IN ({ph})")
            params.extend(projects)
        if module_kinds:
            ph = ",".join("?" for _ in module_kinds)
            clauses.append(f"m.module_kind IN ({ph})")
            params.extend(module_kinds)
        if visibility == "publicApi":
            clauses.append("m.visibility = 'publicApi'")
        elif visibility == "internalApi":
            clauses.append("m.visibility IN ('publicApi', 'internalApi')")
        elif visibility == "exported":
            clauses.append("m.is_export = 1")
        elif visibility == "private":
            clauses.append("m.is_export = 0")
        if owner_fqn:
            clauses.append("m.owner_fqn = ? COLLATE NOCASE")
            params.append(owner_fqn.strip())
        where_sql = " AND ".join(clauses) if clauses else "1=1"

        sql = (
            f"SELECT m.*, bm25(audit_methods_fts, 3.0, 2.5, 1.5, 1.2, 0.8) AS score "
            f"FROM audit_methods_fts f JOIN audit_methods m ON m.id = f.rowid "
            f"WHERE audit_methods_fts MATCH ? AND {where_sql} "
            f"ORDER BY score LIMIT ? OFFSET ?"
        )
        rows = []
        match_mode = attempts[0][0]
        for mode_name, expr in attempts:
            rows = conn.execute(sql, [expr, *params, limit, offset]).fetchall()
            match_mode = mode_name
            if rows:
                break

        items = [
            {
                **_format_method_row(r, include_body=include_body, max_body_chars=max_body_chars),
                "score": round(-float(r["score"]), 4),
            }
            for r in rows
        ]
        return {
            "ok": True,
            "action": "search_methods",
            "query": query_clean,
            "matchMode": match_mode,
            "returned": len(items),
            "items": items,
        }
    finally:
        conn.close()


def query_metadata(
    db_path: Path,
    *,
    fqn: str | None = None,
    query: str | None = None,
    kind: str | None = None,
    projects: Sequence[str] | None = None,
    include_members: bool = True,
    limit: int = 20,
    offset: int = 0,
) -> dict:
    """Read offline metadata objects and their attributes/tabular sections/properties."""
    if not db_path.is_file():
        return _not_built_error(db_path)
    limit = max(1, min(int(limit), 50))
    offset = max(0, int(offset))

    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        if not has_audit_tables(conn):
            return _not_built_error(db_path)

        clauses: list[str] = []
        params: list = []
        if fqn:
            clauses.append("o.fqn = ? COLLATE NOCASE")
            params.append(fqn.strip())
        if kind:
            clauses.append("o.kind = ? COLLATE NOCASE")
            params.append(kind.strip())
        if projects:
            ph = ",".join("?" for _ in projects)
            clauses.append(f"o.project IN ({ph})")
            params.extend(projects)
        where_sql = " AND ".join(clauses) if clauses else "1=1"

        if query and query.strip() and not fqn:
            attempts = _fts_queries_from_text(query.strip())
            rows = []
            if attempts:
                sql = (
                    f"SELECT o.* FROM metadata_objects_fts f "
                    f"JOIN metadata_objects o ON o.id = f.rowid "
                    f"WHERE metadata_objects_fts MATCH ? AND {where_sql} "
                    f"ORDER BY bm25(metadata_objects_fts, 3.0, 2.5, 2.0, 1.2, 0.8) LIMIT ? OFFSET ?"
                )
                for _mode_name, expr in attempts:
                    rows = conn.execute(sql, [expr, *params, limit, offset]).fetchall()
                    if rows:
                        break
        else:
            rows = conn.execute(
                f"SELECT o.* FROM metadata_objects o WHERE {where_sql} ORDER BY o.fqn LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()

        objects_out: list[dict] = []
        for row in rows:
            try:
                props = json.loads(row["properties_json"]) if row["properties_json"] else {}
            except ValueError:
                props = {}
            entry: dict = {
                "project": row["project"],
                "path": row["path"],
                "fqn": row["fqn"],
                "kind": row["kind"],
                "name": row["name"],
                "synonymRu": row["synonym_ru"],
            }
            if row["synonym_en"]:
                entry["synonymEn"] = row["synonym_en"]
            if row["comment"]:
                entry["comment"] = row["comment"]
            if props:
                entry["properties"] = props
            if include_members:
                mem_rows = conn.execute(
                    """
                    SELECT member_kind, parent_member, name, synonym_ru, comment,
                           tooltip_ru, value_type, indexing, properties_json
                    FROM metadata_members
                    WHERE object_id = ?
                    ORDER BY id
                    """,
                    (row["id"],),
                ).fetchall()
                members_out: list[dict] = []
                for mr in mem_rows:
                    m_item: dict = {"kind": mr["member_kind"], "name": mr["name"]}
                    if mr["parent_member"]:
                        m_item["parent"] = mr["parent_member"]
                    if mr["synonym_ru"]:
                        m_item["synonymRu"] = mr["synonym_ru"]
                    if mr["value_type"]:
                        m_item["valueType"] = mr["value_type"]
                    if mr["indexing"]:
                        m_item["indexing"] = mr["indexing"]
                    if mr["comment"]:
                        m_item["comment"] = mr["comment"]
                    if mr["tooltip_ru"]:
                        m_item["toolTipRu"] = mr["tooltip_ru"]
                    if mr["properties_json"]:
                        try:
                            m_item["properties"] = json.loads(mr["properties_json"])
                        except ValueError:
                            pass
                    members_out.append(m_item)
                entry["members"] = members_out
            objects_out.append(entry)

        return {
            "ok": True,
            "action": "metadata",
            "returned": len(objects_out),
            "objects": objects_out,
        }
    finally:
        conn.close()


def query_calls(
    db_path: Path,
    *,
    call_path: str | None = None,
    owner_fqn: str | None = None,
    direction: str = "both",
    depth: int = 1,
    edge_kinds: Sequence[str] | None = None,
    include_unresolved: bool = False,
    limit: int = 100,
) -> dict:
    """Traverse the offline static call graph (outgoing, incoming, or both) up to `depth` hops."""
    if not db_path.is_file():
        return _not_built_error(db_path)
    if direction not in ("outgoing", "incoming", "both"):
        raise ValueError("direction must be one of: outgoing, incoming, both")
    if not (call_path and call_path.strip()) and not (owner_fqn and owner_fqn.strip()):
        raise ValueError("calls query requires callPath or ownerFqn")
    depth = max(1, min(int(depth), 5))
    limit = max(1, min(int(limit), 500))

    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        if not has_audit_tables(conn):
            return _not_built_error(db_path)

        kind_clauses: list[str] = []
        kind_params: list = []
        if edge_kinds:
            ph = ",".join("?" for _ in edge_kinds)
            kind_clauses.append(f"edge_kind IN ({ph})")
            kind_params.extend(edge_kinds)
        elif not include_unresolved:
            kind_clauses.append("edge_kind != 'unresolved'")
        kind_sql = (" AND " + " AND ".join(kind_clauses)) if kind_clauses else ""

        seeds: list[str] = []
        if call_path and call_path.strip():
            seeds.append(call_path.strip())
        elif owner_fqn and owner_fqn.strip():
            rows = conn.execute(
                "SELECT call_path FROM audit_methods WHERE owner_fqn = ? COLLATE NOCASE ORDER BY start_line",
                (owner_fqn.strip(),),
            ).fetchall()
            seeds = [r["call_path"] for r in rows]
            if not seeds:
                seeds = [owner_fqn.strip()]

        def _bfs(go_outgoing: bool) -> tuple[list[dict], bool]:
            collected: list[dict] = []
            seen_edges: set[tuple[str, str, str, int]] = set()
            visited: set[str] = {s.lower() for s in seeds}
            q: deque[tuple[str, int]] = deque((s, 1) for s in seeds)
            truncated = False

            while q:
                node, hop = q.popleft()
                if go_outgoing:
                    rows = conn.execute(
                        f"""
                        SELECT caller_call_path, callee_call_path, callee_raw, edge_kind, line, call_count
                        FROM call_edges
                        WHERE caller_call_path = ? COLLATE NOCASE {kind_sql}
                        ORDER BY line
                        """,
                        [node, *kind_params],
                    ).fetchall()
                else:
                    rows = conn.execute(
                        f"""
                        SELECT caller_call_path, callee_call_path, callee_raw, edge_kind, line, call_count
                        FROM call_edges
                        WHERE callee_call_path = ? COLLATE NOCASE {kind_sql}
                        ORDER BY caller_call_path, line
                        """,
                        [node, *kind_params],
                    ).fetchall()

                for r in rows:
                    caller = r["caller_call_path"]
                    callee = r["callee_call_path"] or r["callee_raw"]
                    ekey = (caller.lower(), callee.lower(), r["edge_kind"], int(r["line"]))
                    if ekey in seen_edges:
                        continue
                    if len(collected) >= limit:
                        truncated = True
                        return collected, truncated
                    seen_edges.add(ekey)
                    collected.append({
                        "hop": hop,
                        "caller": caller,
                        "callee": callee,
                        "raw": r["callee_raw"],
                        "edgeKind": r["edge_kind"],
                        "line": r["line"],
                        "count": r["call_count"],
                    })
                    if hop < depth:
                        nxt = r["callee_call_path"] if go_outgoing else caller
                        if nxt and nxt.lower() not in visited:
                            visited.add(nxt.lower())
                            q.append((nxt, hop + 1))
            return collected, truncated

        out_edges: list[dict] = []
        in_edges: list[dict] = []
        out_trunc = False
        in_trunc = False
        if direction in ("outgoing", "both"):
            out_edges, out_trunc = _bfs(True)
        if direction in ("incoming", "both"):
            in_edges, in_trunc = _bfs(False)

        result: dict = {
            "ok": True,
            "action": "calls",
            "direction": direction,
            "depth": depth,
            "seedCount": len(seeds),
            "truncated": out_trunc or in_trunc,
        }
        if direction in ("outgoing", "both"):
            result["outgoing"] = out_edges
        if direction in ("incoming", "both"):
            result["incoming"] = in_edges
        return result
    finally:
        conn.close()
