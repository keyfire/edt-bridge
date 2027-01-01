"""Offline extractors for BSL method showcases, Gherkin scenarios and Markdown sections.

Only declarations and leading doc comments are indexed for BSL modules - method bodies are
left out so the index stays compact and focused on API discovery rather than literal search.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

_REGION_START = re.compile(r"^\s*#(?:Область|Region)\s+([^\s/]+)", re.IGNORECASE)
_REGION_END = re.compile(r"^\s*#(?:КонецОбласти|EndRegion)\b", re.IGNORECASE)
_DIRECTIVE = re.compile(
    r"^\s*&(?:НаКлиенте|НаСервере|НаСервереБезКонтекста|НаКлиентеНаСервереБезКонтекста|"
    r"НаКлиентеНаСервере|AtClient|AtServer|AtServerNoContext|AtClientAtServerNoContext|"
    r"AtClientAtServer|Перед|После|Вместо|ИзменениеИКонтроль|Before|After|Instead|"
    r"ChangeAndValidate)\b",
    re.IGNORECASE,
)
_PROC_HEAD = re.compile(
    r"^\s*(?:Асинх\s+|Async\s+)?(?P<kind>Процедура|Функция|Procedure|Function)\s+"
    r"(?P<name>[A-Za-zА-Яа-яЁё_][A-Za-zА-Яа-яЁё0-9_]*)\s*\(",
    re.IGNORECASE,
)
_EXPORT_RE = re.compile(r"\)\s*(?:Экспорт|Export)\b", re.IGNORECASE)
_DEPRECATED_RE = re.compile(
    r"(?:@deprecated\b|устарел[аои]?\b|устаревш[а-яё]*\b|\bdeprecated\b)",
    re.IGNORECASE,
)
_CAMEL_RE = re.compile(
    r"[А-ЯЁ][а-яё]+|[A-Z][a-z]+|[А-ЯЁ]+(?=[А-ЯЁ][а-яё]|\b)|[A-Z]+(?=[A-Z][a-z]|\b)|[а-яё]+|[a-z]+|[0-9]+"
)

_PUBLIC_REGIONS = frozenset(("программныйинтерфейс", "public"))
_INTERNAL_REGIONS = frozenset(("служебныйпрограммныйинтерфейс", "internal"))

_KIND_DIRS = {
    "CommonModules": "CommonModule",
    "Catalogs": "Catalog",
    "Documents": "Document",
    "DataProcessors": "DataProcessor",
    "Reports": "Report",
    "InformationRegisters": "InformationRegister",
    "AccumulationRegisters": "AccumulationRegister",
    "AccountingRegisters": "AccountingRegister",
    "CalculationRegisters": "CalculationRegister",
    "ExchangePlans": "ExchangePlan",
    "ChartsOfCharacteristicTypes": "ChartOfCharacteristicTypes",
    "ChartsOfAccounts": "ChartOfAccounts",
    "ChartsOfCalculationTypes": "ChartOfCalculationTypes",
    "BusinessProcesses": "BusinessProcess",
    "Tasks": "Task",
    "HTTPServices": "HTTPService",
    "WebServices": "WebService",
    "CommonForms": "CommonForm",
    "CommonCommands": "CommonCommand",
    "Constants": "Constant",
    "Configuration": "Configuration",
    "ExternalDataProcessors": "ExternalDataProcessor",
    "ExternalReports": "ExternalReport",
    "ExternalDataSources": "ExternalDataSource",
}

_FEATURE_RE = re.compile(r"^\s*(?:Функционал|Функция|Feature)\s*:\s*(.+)$", re.IGNORECASE)
_SCENARIO_RE = re.compile(
    r"^\s*(?:Сценарий|Структура сценария|Scenario|Scenario Outline)\s*:\s*(.+)$",
    re.IGNORECASE,
)
_TAG_LINE_RE = re.compile(r"^\s*(@\S+(?:\s+@\S+)*)\s*$")
_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")

_DOC_CHAR_LIMIT = 1200
_EMBED_DOC_LIMIT = 900
_FIRST_DOC_LIMIT = 240


@dataclass(frozen=True, slots=True)
class IndexedItem:
    """One searchable entry extracted from a BSL, Gherkin or Markdown file."""

    source: str
    project: str
    path: str
    line: int
    call_path: str
    owner_fqn: str
    module_kind: str
    name: str
    name_tokens: str
    signature: str
    directive: str
    visibility: str
    deprecated: int
    doc: str
    first_doc: str
    embed_text: str
    content_hash: str


def split_camel(text: str) -> str:
    """Split Cyrillic/Latin CamelCase and snake_case identifiers into space-separated tokens."""
    return " ".join(_CAMEL_RE.findall(text.replace("_", " ")))


def content_hash_for(text: str) -> str:
    """Stable short SHA-256 content hash used to share cached embeddings across workspaces."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def classify_bsl_path(root: Path, path: Path) -> tuple[str, str, str]:
    """Return (call_prefix, module_kind, owner_fqn) for an EDT or XML-dump .bsl path."""
    parts = [p for p in path.relative_to(root).parts if p not in ("src", "Ext")]
    stem = path.stem
    if not parts:
        return (stem, "Other", stem)
    top = parts[0]
    kind = _KIND_DIRS.get(top, top)
    if top == "CommonModules" and len(parts) >= 2:
        obj = parts[1]
        return (obj, "CommonModule", f"CommonModule.{obj}")
    if top == "Configuration":
        return (f"Configuration.{stem}", stem, f"Configuration.{stem}")
    if len(parts) >= 2:
        obj = parts[1]
        if "Forms" in parts:
            idx = parts.index("Forms")
            form_name = parts[idx + 1] if idx + 1 < len(parts) else "Form"
            fqn = f"{kind}.{obj}.Form.{form_name}"
            return (fqn, "FormModule", fqn)
        if "Commands" in parts:
            idx = parts.index("Commands")
            cmd_name = parts[idx + 1] if idx + 1 < len(parts) else "Command"
            fqn = f"{kind}.{obj}.Command.{cmd_name}"
            return (fqn, "CommandModule", fqn)
        if top == "CommonForms":
            fqn = f"CommonForm.{obj}"
            return (fqn, "FormModule", fqn)
        if top == "CommonCommands":
            fqn = f"CommonCommand.{obj}"
            return (fqn, "CommandModule", fqn)
        return (f"{kind}.{obj}.{stem}", stem, f"{kind}.{obj}")
    return (f"{kind}.{stem}", stem, kind)


def _strip_line_comment(line: str) -> str:
    """Remove a trailing BSL line comment while keeping string literals intact."""
    in_str = False
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == '"':
            in_str = not in_str
        elif not in_str and ch == "/" and i + 1 < n and line[i + 1] == "/":
            return line[:i].rstrip()
        i += 1
    return line.rstrip()


def build_bsl_indexed_item(
    *,
    project: str,
    rel_path: str,
    line: int,
    call_prefix: str,
    owner_fqn: str,
    module_kind: str,
    name: str,
    signature: str,
    directive: str,
    visibility: str,
    doc_lines: list[str] | None = None,
    doc: str | None = None,
) -> IndexedItem:
    """Construct one BSL IndexedItem from parsed declaration metadata."""
    if doc is None:
        raw_lines = doc_lines or []
        full_doc = "\n".join(raw_lines).strip()
    else:
        full_doc = doc.strip()
        raw_lines = doc_lines if doc_lines is not None else full_doc.splitlines()
    first_doc = next((c for c in raw_lines if c and not set(c) <= {"-", "=", "*"}), "")
    deprecated = 1 if _DEPRECATED_RE.search(full_doc[:400]) else 0
    call_path = f"{call_prefix}.{name}"
    name_tokens = f"{split_camel(call_prefix)} {split_camel(name)}".strip()
    embed_text = f"{call_path}\n{name_tokens}\n{signature}\n{full_doc[:_EMBED_DOC_LIMIT]}".strip()
    return IndexedItem(
        source="bsl",
        project=project,
        path=rel_path,
        line=line,
        call_path=call_path,
        owner_fqn=owner_fqn,
        module_kind=module_kind,
        name=name,
        name_tokens=name_tokens,
        signature=signature,
        directive=directive,
        visibility=visibility,
        deprecated=deprecated,
        doc=full_doc[:_DOC_CHAR_LIMIT],
        first_doc=first_doc[:_FIRST_DOC_LIMIT],
        embed_text=embed_text,
        content_hash=content_hash_for(embed_text),
    )


def extract_bsl_methods(
    root: Path,
    path: Path,
    project: str,
    *,
    scope: str = "export_no_forms",
) -> list[IndexedItem]:
    """Extract BSL procedure/function declarations from one saved module file."""
    call_prefix, module_kind, owner_fqn = classify_bsl_path(root, path)
    if scope == "export_no_forms" and module_kind == "FormModule":
        return []
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []

    rel_path = path.relative_to(root).as_posix()
    lines = text.splitlines()
    regions: list[str] = []
    comment_buf: list[str] = []
    directive_buf: list[str] = []
    items: list[IndexedItem] = []

    i = 0
    total = len(lines)
    while i < total:
        raw = lines[i]
        stripped = raw.strip()
        m_reg = _REGION_START.match(raw)
        if m_reg:
            regions.append(m_reg.group(1).lower())
            comment_buf.clear()
            directive_buf.clear()
            i += 1
            continue
        if _REGION_END.match(raw):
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
        if _DIRECTIVE.match(raw):
            directive_buf.append(stripped)
            i += 1
            continue
        if not stripped:
            if not directive_buf:
                comment_buf.clear()
            i += 1
            continue

        m_proc = _PROC_HEAD.match(raw)
        if m_proc:
            start_line = i + 1
            first_code = _strip_line_comment(raw).strip()
            sig_parts = [first_code]
            j = i
            while ")" not in sig_parts[-1] and j + 1 < total and j - i < 20:
                j += 1
                piece = _strip_line_comment(lines[j]).strip()
                if piece:
                    sig_parts.append(piece)
            full_sig = " ".join(sig_parts)
            is_export = bool(_EXPORT_RE.search(full_sig))
            if scope in ("export_no_forms", "export") and not is_export:
                comment_buf.clear()
                directive_buf.clear()
                i = j + 1
                continue

            name = m_proc.group("name")
            region_set = set(regions)
            if is_export and (region_set & _PUBLIC_REGIONS):
                visibility = "publicApi"
            elif is_export and (region_set & _INTERNAL_REGIONS):
                visibility = "internalApi"
            elif is_export:
                visibility = "exported"
            else:
                visibility = "private"

            doc_lines = comment_buf[-35:]
            items.append(build_bsl_indexed_item(
                project=project,
                rel_path=rel_path,
                line=start_line,
                call_prefix=call_prefix,
                owner_fqn=owner_fqn,
                module_kind=module_kind,
                name=name,
                signature=full_sig,
                directive=" ".join(directive_buf),
                visibility=visibility,
                doc_lines=doc_lines,
            ))
            comment_buf.clear()
            directive_buf.clear()
            i = j + 1
            continue

        comment_buf.clear()
        directive_buf.clear()
        i += 1

    return items


def extract_feature_scenarios(root: Path, path: Path, project: str) -> list[IndexedItem]:
    """Extract Gherkin scenario titles, tags and leading comments (steps are skipped)."""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []

    rel_path = path.relative_to(root).as_posix()
    feature_title = path.stem
    feature_tags: list[str] = []
    pending_tags: list[str] = []
    pending_comments: list[str] = []
    items: list[IndexedItem] = []

    for line_no, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped:
            pending_comments.clear()
            continue
        if stripped.startswith("//") or stripped.startswith("#"):
            if not stripped.lower().startswith("#language"):
                pending_comments.append(stripped.lstrip("/# ").strip())
            continue
        m_tag = _TAG_LINE_RE.match(raw)
        if m_tag:
            pending_tags.extend(m_tag.group(1).split())
            continue
        m_feat = _FEATURE_RE.match(raw)
        if m_feat:
            feature_title = m_feat.group(1).strip()
            feature_tags = list(pending_tags)
            pending_tags.clear()
            pending_comments.clear()
            continue
        m_scen = _SCENARIO_RE.match(raw)
        if m_scen:
            title = m_scen.group(1).strip()
            tags_list = feature_tags + pending_tags
            all_tags = " ".join(tags_list)
            doc = "\n".join(pending_comments[-10:]).strip()
            call_path = f"{rel_path} :: {title}"
            is_export_scenario = any(t.lower() == "@exportscenarios" for t in tags_list)
            visibility = "publicApi" if is_export_scenario else "exported"
            embed_text = f"{feature_title}\n{title}\n{all_tags}\n{doc[:_EMBED_DOC_LIMIT]}".strip()
            items.append(IndexedItem(
                source="feature",
                project=project,
                path=rel_path,
                line=line_no,
                call_path=call_path,
                owner_fqn=feature_title,
                module_kind="Feature",
                name=title,
                name_tokens=f"{feature_title} {title} {all_tags}".strip(),
                signature=title,
                directive=all_tags,
                visibility=visibility,
                deprecated=0,
                doc=doc[:_DOC_CHAR_LIMIT],
                first_doc=feature_title[:_FIRST_DOC_LIMIT],
                embed_text=embed_text,
                content_hash=content_hash_for(embed_text),
            ))
            pending_tags.clear()
            pending_comments.clear()
            continue
        pending_tags.clear()
        pending_comments.clear()

    return items


def extract_markdown_sections(root: Path, path: Path, project: str) -> list[IndexedItem]:
    """Extract Markdown sections delimited by ATX headings (# .. ####)."""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []

    rel_path = path.relative_to(root).as_posix()
    lines = text.splitlines()
    sections: list[tuple[int, str, list[str]]] = []
    cur_line = 1
    cur_heading = path.stem
    cur_body: list[str] = []
    in_fence = False

    for line_no, raw in enumerate(lines, start=1):
        if raw.lstrip().startswith("```"):
            in_fence = not in_fence
            cur_body.append(raw)
            continue
        if not in_fence:
            m_head = _MD_HEADING_RE.match(raw)
            if m_head:
                if cur_body or sections:
                    sections.append((cur_line, cur_heading, cur_body))
                cur_line = line_no
                cur_heading = m_head.group(2).strip()
                cur_body = []
                continue
        cur_body.append(raw)
    if cur_body or not sections:
        sections.append((cur_line, cur_heading, cur_body))

    items: list[IndexedItem] = []
    for line_no, heading, body_lines in sections:
        body = "\n".join(body_lines).strip()
        if not heading and not body:
            continue
        first_para = next((ln.strip() for ln in body_lines if ln.strip() and not ln.strip().startswith("```")), "")
        call_path = f"{rel_path}#{heading}"
        embed_text = f"{path.stem}\n{heading}\n{body[:_EMBED_DOC_LIMIT]}".strip()
        items.append(IndexedItem(
            source="docs",
            project=project,
            path=rel_path,
            line=line_no,
            call_path=call_path,
            owner_fqn=rel_path,
            module_kind="Markdown",
            name=heading,
            name_tokens=f"{split_camel(path.stem)} {heading}".strip(),
            signature=heading,
            directive="",
            visibility="publicApi",
            deprecated=0,
            doc=body[:_DOC_CHAR_LIMIT],
            first_doc=(first_para or heading)[:_FIRST_DOC_LIMIT],
            embed_text=embed_text,
            content_hash=content_hash_for(embed_text),
        ))
    return items
