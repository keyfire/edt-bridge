"""Read the event log of a file infobase in the platform's text format (1Cv8Log/*.lgf, *.lgp).

A form run reports what the client showed, and an error caught by the code under test, or one the
platform only shows as an "unexpected error" window, never reaches that report with its module and
line. The event log of the infobase has them: the platform writes the error of a server call, a
background job or a session there with its description. The check copies a fresh infobase for each
run, so the log of that copy holds exactly the run.

The text format is a dictionary file (1Cv8.lgf) and record files (YYYYMMDDHHMMSS.lgp). Both are a
sequence of brace lists; the dictionary maps the numeric codes of a record to names. The SQLite
format (1Cv8.lgd) is not read here: the platform writes the text format unless told otherwise.
"""
from __future__ import annotations

import datetime as _dt
import re
from pathlib import Path

SEVERITIES = {"I": "Information", "E": "Error", "W": "Warning", "N": "Note"}
# Dictionary entry kinds of 1Cv8.lgf: the record field each kind names.
_USER, _COMPUTER, _APP, _EVENT, _METADATA = 1, 2, 3, 4, 5
_MAX_FILE = 64 * 1024 * 1024
# A stack line of an error description: {Module(line)}:source text of that line.
_FRAME = re.compile(r"^\{(?P<module>[^{}()]+)\((?P<line>\d+)(?:,\d+)?\)\}:\s?(?P<code>.*)$")
# A query/DCS error position: {(line, col)}:reason text.
_QUERY_POS = re.compile(r"\{\((?P<line>\d+)\s*,\s*(?P<column>\d+)\)\}:\s*(?P<reason>.+)")
# Nested 1C exception chain separator ("по причине:" / "Caused by:").
_CAUSE_HEADER = re.compile(r"^(?:по причине|caused by)\s*:(?P<rest>.*)$", re.IGNORECASE)
_GENERIC_CAUSE_HEADERS = frozenset({
    "ошибка исполнения отчета",
    "ошибка в запросе набора данных",
    "report execution error",
    "data set query error",
})


class EventLogError(Exception):
    pass


def parse_lists(text: str) -> list:
    """Parse a sequence of brace lists: strings in double quotes ("" escapes a quote), bare tokens."""
    stack: list[list] = [[]]
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "{":
            stack.append([])
            i += 1
        elif c == "}":
            if len(stack) == 1:
                raise EventLogError(f"unbalanced closing brace at {i}")
            done = stack.pop()
            stack[-1].append(done)
            i += 1
        elif c == '"':
            j = i + 1
            parts = []
            while True:
                k = text.find('"', j)
                if k < 0:
                    raise EventLogError(f"unterminated string at {i}")
                parts.append(text[j:k])
                if k + 1 < n and text[k + 1] == '"':
                    parts.append('"')
                    j = k + 2
                    continue
                i = k + 1
                break
            stack[-1].append("".join(parts))
        elif c in ", \r\n\t﻿":
            i += 1
        else:
            j = i
            while j < n and text[j] not in ',{}"\r\n':
                j += 1
            stack[-1].append(text[i:j].strip())
            i = j
    if len(stack) != 1:
        raise EventLogError("unbalanced opening brace")
    return stack[0]


def _body(path: Path) -> str:
    if path.stat().st_size > _MAX_FILE:
        raise EventLogError(f"{path.name} exceeds {_MAX_FILE // (1024 * 1024)} MiB")
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    # The header is "1CV8LOG(ver 2.0)", the infobase id and an empty line; the lists follow.
    start = text.find("{")
    return text[start:] if start >= 0 else ""


def read_dictionary(folder: Path) -> dict[int, dict[int, str]]:
    names: dict[int, dict[int, str]] = {}
    path = folder / "1Cv8.lgf"
    if not path.is_file():
        raise EventLogError("the event log has no dictionary 1Cv8.lgf")
    for entry in parse_lists(_body(path)):
        if not isinstance(entry, list) or len(entry) < 3 or not str(entry[0]).isdigit():
            continue
        kind = int(entry[0])
        code = entry[-1]
        if not isinstance(code, str) or not code.isdigit():
            continue
        # Users and metadata carry a uuid before the name; the others only the name.
        name = entry[2] if kind in (_USER, _METADATA) and len(entry) >= 4 else entry[1]
        if isinstance(name, str):
            names.setdefault(kind, {})[int(code)] = name
    return names


def _time(stamp: str) -> _dt.datetime | None:
    try:
        return _dt.datetime.strptime(stamp, "%Y%m%d%H%M%S")
    except (TypeError, ValueError):
        return None


def _code(value) -> int | None:
    return int(value) if isinstance(value, str) and value.isdigit() else None


def _data(value) -> str:
    """The data field is a typed value: {"S","text"}, {"N",1}, {"U"} or a reference; keep its text."""
    if isinstance(value, list) and len(value) >= 2 and value[0] in ("S", "N", "B", "D") and isinstance(value[1], str):
        return value[1]
    return ""


def read(folder: Path, since: _dt.datetime | None = None, until: _dt.datetime | None = None,
         severities: tuple[str, ...] = ("E",), limit: int = 200) -> list[dict]:
    """Records of the given severities between since and until (local time, whole seconds)."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    names = read_dictionary(folder)
    found: list[dict] = []
    for path in sorted(folder.glob("*.lgp")):
        for record in parse_lists(_body(path)):
            if not isinstance(record, list) or len(record) < 13:
                continue
            when = _time(record[0])
            severity = record[8] if isinstance(record[8], str) else ""
            if when is None or severity not in severities:
                continue
            if since is not None and when < since.replace(microsecond=0):
                continue
            if until is not None and when > until:
                continue
            event = names.get(_EVENT, {}).get(_code(record[7]), record[7])
            entry = {
                "time": when.isoformat(sep=" "),
                "severity": SEVERITIES.get(severity, severity),
                "event": event,
                "application": names.get(_APP, {}).get(_code(record[5]), record[5]),
                "user": names.get(_USER, {}).get(_code(record[3]), ""),
                "comment": record[9] if isinstance(record[9], str) else "",
            }
            metadata = names.get(_METADATA, {}).get(_code(record[10]))
            if metadata:
                entry["metadata"] = metadata
            data = _data(record[11])
            if data:
                entry["data"] = data
            entry.update(_stack(entry["comment"]))
            found.append(entry)
            if len(found) >= limit:
                return found
    return found


def _stack(comment: str) -> dict:
    """Split an error description into its message, causal chain/query position and stack lines.

    The first stack line is where the error was raised, the following ones are its callers, so the
    module and line of the first one are the place to look at. When the platform appends a causal
    chain ("по причине:" / "Caused by:") or a DCS/query position {(line, col)}, keep the root cause
    and query coordinates instead of truncating at the outer wrapper header.
    """
    header: list[str] = []
    frames: list[dict] = []
    categories: list[str] = []
    causes: list[list[str]] = []
    current_cause: list[str] | None = None
    query_line: int | None = None
    query_col: int | None = None

    for raw_line in comment.splitlines():
        text = raw_line.strip()
        if not text:
            continue
        cause_match = _CAUSE_HEADER.match(text)
        if cause_match:
            current_cause = []
            causes.append(current_cause)
            rest = cause_match["rest"].strip()
            if rest:
                current_cause.append(rest)
                qmatch = _QUERY_POS.search(rest)
                if qmatch and query_line is None:
                    query_line, query_col = int(qmatch["line"]), int(qmatch["column"])
            continue
        match = _FRAME.match(text)
        if match:
            frames.append({"module": match["module"], "line": int(match["line"]), "code": match["code"].strip()})
            continue
        if text.startswith("[") and text.endswith("]") and (frames or causes or query_line is not None):
            # 8.5 closes the description with the error categories, e.g. [ОшибкаВоВремяВыполненияВстроенногоЯзыка].
            categories = [part.strip() for part in text[1:-1].split(",") if part.strip()]
            continue
        qmatch = _QUERY_POS.search(text)
        if qmatch and query_line is None:
            query_line, query_col = int(qmatch["line"]), int(qmatch["column"])
        if current_cause is not None:
            current_cause.append(text)
        elif not frames:
            header.append(text)

    cause_blocks = ["\n".join(block).strip() for block in causes if block]
    if not frames and not cause_blocks and query_line is None:
        return {}

    if not cause_blocks and query_line is None:
        found: dict = {
            "message": "\n".join(header),
            "module": frames[0]["module"],
            "line": frames[0]["line"],
            "stack": frames,
        }
        if categories:
            found["categories"] = categories
        return found

    if cause_blocks:
        query_block = next((block for block in reversed(cause_blocks) if _QUERY_POS.search(block)), None)
        if query_block is not None:
            qmatch = _QUERY_POS.search(query_block)
            if qmatch:
                query_line, query_col = int(qmatch["line"]), int(qmatch["column"])
        root_cause = query_block or cause_blocks[-1]
    else:
        root_cause = "\n".join(header).strip()

    top_header = "\n".join(header).strip() or (frames[0]["code"] if frames else "")
    chain_parts: list[str] = []
    if top_header and top_header != root_cause:
        chain_parts.append(top_header)
    for mid in cause_blocks:
        if mid in (top_header, root_cause):
            continue
        if mid.rstrip(".").casefold() in _GENERIC_CAUSE_HEADERS:
            continue
        chain_parts.append(mid)
    if root_cause and root_cause not in chain_parts:
        chain_parts.append(root_cause)

    found = {"message": "\nпо причине:\n".join(chain_parts) if chain_parts else root_cause}
    if root_cause:
        found["cause"] = root_cause
    if query_line is not None and query_col is not None:
        found["queryLine"] = query_line
        found["queryColumn"] = query_col
    if frames:
        found["module"] = frames[0]["module"]
        found["line"] = frames[0]["line"]
        found["stack"] = frames
    if categories:
        found["categories"] = categories
    return found


def _strip_category_lines(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    while lines and lines[-1].startswith("[") and lines[-1].endswith("]"):
        lines.pop()
    return "\n".join(lines)


def _flatten_error_text(text: str) -> str:
    parts = [part.strip() for part in re.split(r"\n(?:по причине|caused by):\n", text, flags=re.IGNORECASE) if part.strip()]
    rendered = [" | ".join(line.strip() for line in part.splitlines() if line.strip()) for part in parts]
    return " -> ".join(part for part in rendered if part)


def summarize_error(entry: dict) -> str:
    """Build a single-line summary preserving module/line, root cause and {(line, col)} query position."""
    if not isinstance(entry, dict):
        return ""
    module = entry.get("module") if isinstance(entry.get("module"), str) else ""
    line = entry.get("line") if isinstance(entry.get("line"), int) else None
    loc = f"{{{module}({line})}}" if module and line is not None else ""

    raw_msg = entry.get("message") if isinstance(entry.get("message"), str) else ""
    if not raw_msg.strip():
        stack = entry.get("stack")
        if isinstance(stack, list) and stack and isinstance(stack[0], dict) and isinstance(stack[0].get("code"), str):
            raw_msg = stack[0]["code"]
    if not raw_msg.strip() and isinstance(entry.get("comment"), str):
        raw_msg = _strip_category_lines(entry["comment"])

    flat = _flatten_error_text(raw_msg.strip())
    if not flat:
        return loc
    if loc and loc not in flat:
        flat = f"{loc}: {flat}"
    if len(flat) > 600:
        cause = entry.get("cause")
        if isinstance(cause, str) and cause.strip():
            flat_cause = _flatten_error_text(cause.strip())
            head_budget = max(80, 580 - len(flat_cause))
            if flat_cause not in flat[:head_budget]:
                return f"{flat[:head_budget].rstrip()} ... -> {flat_cause}"
        return flat[:597].rstrip() + "..."
    return flat


def compact_errors(entries: list[dict], *, limit: int = 5) -> list[dict]:
    """Return up to the last `limit` concise error records for top-level failure diagnostics."""
    if not isinstance(entries, list) or not entries:
        return []
    result: list[dict] = []
    for entry in entries[-limit:]:
        if not isinstance(entry, dict):
            continue
        summary = summarize_error(entry)
        if not summary:
            continue
        item: dict = {"message": summary}
        if isinstance(entry.get("cause"), str) and entry["cause"].strip():
            item["cause"] = entry["cause"].strip()
        if isinstance(entry.get("module"), str) and entry["module"].strip():
            item["module"] = entry["module"].strip()
        if isinstance(entry.get("line"), int):
            item["line"] = entry["line"]
        if isinstance(entry.get("queryLine"), int):
            item["queryLine"] = entry["queryLine"]
        if isinstance(entry.get("queryColumn"), int):
            item["queryColumn"] = entry["queryColumn"]
        if isinstance(entry.get("metadata"), str) and entry["metadata"].strip():
            item["metadata"] = entry["metadata"].strip()
        if isinstance(entry.get("event"), str) and entry["event"].strip():
            item["event"] = entry["event"].strip()
        result.append(item)
    return result


_KEEP_OWN_ERROR_STATUSES = frozenset({
    "assertion_failed",
    "message_not_found",
    "message_baseline_not_empty",
    "unexpected_dialog",
    "expected_error_dialog_missing",
})


def enrich_failure_error(current_error: str | None, entries: list[dict], *, status: str = "") -> str | None:
    """Enrich or populate a top-level failure `error` string from infobase EventLog errors."""
    if not isinstance(entries, list) or not entries:
        return None
    dict_entries = [e for e in entries[-5:] if isinstance(e, dict)]
    if not dict_entries:
        return None
    best = next(
        (e for e in reversed(dict_entries) if e.get("queryLine") is not None or e.get("cause") or e.get("module")),
        dict_entries[-1],
    )
    summary = summarize_error(best)
    if not summary:
        return None
    cur = (current_error or "").strip()
    if not cur:
        return summary
    if status in _KEEP_OWN_ERROR_STATUSES:
        return cur
    if summary in cur or "EventLog:" in cur:
        return cur
    cause = best.get("cause") if isinstance(best.get("cause"), str) else ""
    flat_cause = _flatten_error_text(cause) if cause else ""
    qline, qcol = best.get("queryLine"), best.get("queryColumn")
    qpos = f"{{({qline}, {qcol})}}" if isinstance(qline, int) and isinstance(qcol, int) else ""
    module = best.get("module") if isinstance(best.get("module"), str) else ""
    msg = (best.get("message") or "").strip() if isinstance(best.get("message"), str) else ""
    if (
        not qpos
        and not flat_cause
        and msg
        and msg in cur
        and (not module or module in cur)
    ):
        return cur
    if qpos and qpos in cur and (not flat_cause or flat_cause in cur):
        return cur
    return f"{cur} [EventLog: {summary}]"
