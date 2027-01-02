"""Validate bounded native UI scenarios and compare their observed results."""

from __future__ import annotations

import datetime as _dt
import decimal
import json
import math
import re


class ScenarioError(ValueError):
    status = "invalid_input"


class DriverResultError(ValueError):
    status = "driver_failed"


_KEYS = {
    "input": {"action", "field", "text"},
    "assert_field": {"action", "field", "equals"},
    "assert_cell": {"action", "field", "cell", "equals"},
    "assert_table": {"action", "field", "equals"},
    "assert_table_size": {"action", "field", "rows", "columns"},
    "assert_messages": {"action", "text", "count"},
    "read_form": {"action"},
    "read_table": {"action", "field"},
}
#: Steps that return what the form shows without comparing it: the caller judges the values.
_READS = {"read_form", "read_table"}
_READ_ONLY = {"assert_field", "assert_cell", "assert_table", "assert_table_size"} | _READS
MAX_ROWS = 200
MAX_COLUMNS = 50
#: Default read_table compaction: tables over 30 rows return first 20 + last 5 tailRows + totalRows + truncated=True.
READ_TABLE_TRUNCATE_THRESHOLD = 30
READ_TABLE_HEAD_ROWS = 20
READ_TABLE_TAIL_ROWS = 5
#: Fields, form tables and spreadsheet fields one read_form returns at most.
MAX_ITEMS = 500
#: Fields a selector that missed lists at most, the visible ones first.
MAX_LISTED = 200
#: Named scenarios one run plays at most, and the longest name of one.
MAX_SCENARIOS = 20
MAX_NAME = 200
#: Standard 1C QuestionDialogMode button captions in English and Russian.
QUESTION_ANSWER_ALIASES = {
    "yes": ("Yes", "Да"),
    "no": ("No", "Нет"),
    "ok": ("OK", "ОК"),
    "cancel": ("Cancel", "Отмена"),
    "abort": ("Abort", "Прервать"),
    "retry": ("Retry", "Повторить"),
    "ignore": ("Ignore", "Пропустить"),
}
#: Answers that close the question window without choosing Yes/No/OK/Cancel.
QUESTION_CLOSE_ALIASES = frozenset({"close", "закрыть"})
_QUESTION_ALIAS_MAP = {
    alias.casefold(): canonical
    for canonical, aliases in QUESTION_ANSWER_ALIASES.items()
    for alias in aliases
}
#: What the test manager reports about a scenario that did not complete, carried into its result.
_FAILURE_KEYS = ("stage", "step", "error", "hint", "observedFields", "matchedButtons", "observedButtons", "matchedFields",
                 "observedPages", "matchedPages", "matchedPage",
                 "dialog", "errorDialog", "expectedErrorDialog",
                 "warningDialog", "expectedWarning", "warningPanel",
                 "questionDialog", "expectedQuestion", "questionButtons",
                 "observedForms", "observedTitles")


def _text(value, *, selector=False):
    return (isinstance(value, str) and len(value) <= 4096 and "\x00" not in value
            and (not selector or (bool(value.strip()) and not any(c in value for c in "*?"))))


def _integer(value, maximum):
    return type(value) is int and 0 <= value <= maximum


def _table(value):
    return (isinstance(value, list) and len(value) <= MAX_ROWS
            and all(isinstance(row, list) and len(row) <= MAX_COLUMNS for row in value)
            and len({len(row) for row in value}) <= 1
            and all(_text(cell) for row in value for cell in row))


def _columns(value):
    return (isinstance(value, list) and len(value) <= MAX_COLUMNS
            and all(isinstance(column, dict) and set(column) == {"name", "title"}
                    and _text(column["name"]) and _text(column["title"]) for column in value))


def _form_values(value):
    """The shape read_form returns: named fields, form tables and spreadsheet fields."""
    if (not isinstance(value, dict) or set(value) != {"fields", "tables", "spreadsheets", "truncated"}
            or not isinstance(value["truncated"], bool)):
        return False
    fields, tables, sheets = value["fields"], value["tables"], value["spreadsheets"]
    if not all(isinstance(group, list) for group in (fields, tables, sheets)):
        return False
    if len(fields) + len(tables) + len(sheets) > MAX_ITEMS:
        return False
    for field in fields:
        if (not isinstance(field, dict) or not _text(field.get("name")) or not _text(field.get("title"))
                or set(field) - {"name", "title", "presentation", "error"}
                or len({"presentation", "error"} & set(field)) != 1
                or not _text(field.get("presentation", field.get("error")))):
            return False
    for table in tables:
        if (not isinstance(table, dict)
                or not {"name", "title", "columns", "rows", "truncated"} <= set(table)
                or set(table) - {"name", "title", "columns", "rows", "truncated", "tailRows"}
                or not isinstance(table["truncated"], bool)
                or not _text(table["name"]) or not _text(table["title"]) or not _columns(table["columns"])
                or not _table(table["rows"]) or any(len(row) != len(table["columns"]) for row in table["rows"])
                or ("tailRows" in table and not _table(table["tailRows"]))):
            return False
    for sheet in sheets:
        if (not isinstance(sheet, dict)
                or not {"name", "title", "rows", "truncated"} <= set(sheet)
                or set(sheet) - {"name", "title", "rows", "truncated", "totalRows", "tailRows"}
                or not isinstance(sheet["truncated"], bool)
                or not _text(sheet["name"]) or not _text(sheet["title"]) or not _table(sheet["rows"])
                or ("totalRows" in sheet and (not isinstance(sheet["totalRows"], int) or isinstance(sheet["totalRows"], bool) or sheet["totalRows"] < 0))
                or ("tailRows" in sheet and not _table(sheet["tailRows"]))):
            return False
    return True


#: The value of each key a step takes, as a JSON schema and as the words of a refusal.
_VALUES = {
    "field": ({"type": "string", "description": "Internal name of a visible form item, not its caption"},
              "the internal name of a visible form item (an identifier, no * or ?)"),
    "button": ({"type": "string", "description": "Exact visible caption of the button"},
               "the exact visible caption of the button (no * or ?)"),
    "button_name": ({"type": "string", "description": "Internal name of the button item"},
                    "the internal name of the button item (an identifier)"),
    "name": ({"type": "string", "description": "Internal item name of a FormGroup/Page tab for select_page"},
             "the internal name of a FormGroup/Page item (an identifier)"),
    "title": ({"type": "string", "description": "Exact visible tab caption of a FormGroup/Page for select_page"},
              "the exact visible caption of the page tab (no * or ?)"),
    "expect_error_dialog": (
        {
            "description": (
                "Expected native error dialog raised by the click (string for exact match, or "
                "{text} / {contains} object; NBSP and line breaks are normalized); the dialog is then closed"
            ),
        },
        "a nonempty string or an object with either text or contains",
    ),
    "expect_warning": (
        {
            "description": (
                "Expected warning added to the message panel or shown in a warning window that the driver closes "
                "(string for exact match, or {text} / {contains} object; NBSP and line breaks are normalized)"
            ),
        },
        "a nonempty string or an object with either text or contains",
    ),
    "expect_question": (
        {
            "type": "object",
            "description": (
                "Expected native question dialog (ShowQueryBox) raised by the click. "
                "Verify the text with text (exact) or contains (substring) before answering: "
                "if the text does not match, execution stops without pressing any button. "
                "answer selects a button (Yes/Да, No/Нет, OK/ОК, Cancel/Отмена, Abort/Прервать, "
                "Retry/Повторить, Ignore/Пропустить, or a custom caption) or closes the window "
                "with close/Закрыть"
            ),
            "properties": {
                "text": {"type": "string", "description": "Exact text of the question dialog"},
                "contains": {"type": "string", "description": "Substring that must appear in the question dialog text"},
                "answer": {
                    "type": "string",
                    "description": (
                        "Button to press after the text matches (Yes/Да, No/Нет, OK/ОК, Cancel/Отмена, "
                        "Abort/Прервать, Retry/Повторить, Ignore/Пропустить, or an exact custom caption), "
                        "or close (Закрыть) to close the question window"
                    ),
                },
            },
            "required": ["answer"],
            "additionalProperties": False,
        },
        "an object with answer and either text or contains",
    ),
    "text": ({"type": "string", "description": "Text to type for input (empty string clears the field) or message text for assert_messages"},
             "a string of up to 4096 characters"),
    "contains": ({"type": "string",
                  "description": "Substring that must appear in the added message(s) for assert_messages (NBSP and line breaks normalized)"},
                 "a nonempty string of up to 4096 characters"),
    "match": ({"type": "string", "enum": ["exact", "contains"],
               "description": "Match mode for assert_messages with text: \"exact\" (default) or \"contains\" (substring match, recommended for dynamically formatted messages)"},
              'either "exact" or "contains"'),
    "maxRows": ({"type": "integer", "minimum": 1, "maximum": MAX_ROWS,
                 "description": (
                     f"Optional row threshold/cap for read_table (default: tables with >{READ_TABLE_TRUNCATE_THRESHOLD} "
                     f"rows return first {READ_TABLE_HEAD_ROWS} rows + last {READ_TABLE_TAIL_ROWS} in tailRows + "
                     "totalRows + truncated=true)"
                 )},
                f"a whole number from 1 to {MAX_ROWS}"),
    "cell": ({"type": "string", "pattern": "^R[1-9][0-9]{0,5}C[1-9][0-9]{0,4}$",
              "description": "Spreadsheet cell address, e.g. R3C6"},
             "a cell address such as R3C6"),
    "rows": ({"type": "integer", "minimum": 0, "maximum": 999999}, "a whole number from 0"),
    "columns": ({"type": "integer", "minimum": 0, "maximum": 99999}, "a whole number from 0"),
    "count": ({"type": "integer", "minimum": 0, "maximum": 10000,
               "description": "How many messages with this text the preceding click added; messages already "
                              "on the panel before the click are not counted, 0 checks that none was added"},
              "a whole number from 0 to 10000"),
    "compareAs": (
        {
            "type": "string",
            "enum": ["string", "number", "date"],
            "description": (
                "Comparison mode for assert_field: \"string\" (exact presentation match, default), "
                "\"number\" (numeric value ignoring space/NBSP thousands separators and comma/dot decimal separator), "
                "or \"date\" (calendar date DD.MM.YYYY or YYYY-MM-DD ignoring time-of-day tails such as 0:00:00)"
            ),
        },
        'one of "string", "number", "date"',
    ),
    "numberEquals": (
        {
            "description": (
                "Shorthand for assert_field numeric comparison (compareAs=\"number\"): matches formatted 1C numbers "
                "such as \"13\\u00a0724\\u00a0516,74\" against \"13724516.74\" or 13724516.74"
            ),
        },
        "a valid number or numeric string",
    ),
    "dateEquals": (
        {
            "type": "string",
            "description": (
                "Shorthand for assert_field calendar-date comparison (compareAs=\"date\"): matches DD.MM.YYYY or "
                "YYYY-MM-DD ignoring time-of-day tails such as \"0:00:00\" or \"00:00\""
            ),
        },
        "a calendar date string in DD.MM.YYYY or YYYY-MM-DD format",
    ),
    "choose": (
        {
            "type": "boolean",
            "description": (
                "For input on a reference field in 1C Taxi: confirm selection from the autocomplete dropdown "
                "(or ChooseFromList) after typing text (default false)"
            ),
        },
        "a boolean",
    ),
}
#: equals differs by action: a string for one value (or number with compareAs="number"), rows of strings for a table.
_EQUALS = {
    "assert_field": ({"description": "Expected presentation as the client shows it (or number when compareAs=\"number\")"},
                     "a string, written as the client shows the value"),
    "assert_cell": ({"type": "string", "description": "Expected cell text"}, "a string"),
    "assert_table": ({"type": "array", "items": {"type": "array", "items": {"type": "string"}},
                      "description": "Expected rows, each a list of cell texts"},
                     f"a rectangular list of rows of strings, up to {MAX_ROWS} rows by {MAX_COLUMNS} columns"),
}
COMPARE_MODES = ("string", "number", "date")
_ASSERT_FIELD_EXPECT_KEYS = ("equals", "numberEquals", "dateEquals")
_DESCRIPTIONS = {
    "input": "Type text into a field and move to the next item",
    "click": "Press a button by its caption (button) or item name (button_name)",
    "select_page": "Switch to a FormGroup/Page tab by its internal item name (name) or visible tab caption (title)",
    "assert_field": "Compare the presentation of a field",
    "assert_cell": "Compare one cell of a spreadsheet field",
    "assert_table": "Compare a spreadsheet field or a form table with the expected rows",
    "assert_table_size": "Compare the populated size of a spreadsheet field, or the rows and visible columns of a "
                         "form table",
    "assert_messages": "Count the messages matching text (exact or match=\"contains\") or contains that the preceding click added to the message panel",
    "read_form": "Return every visible field, form table and spreadsheet of the form",
    "read_table": "Return one form table or spreadsheet field (tables over 30 rows are compacted to first 20 + last 5 tailRows + totalRows + truncated=true unless maxRows is set)",
}
ACTIONS = ("input", "click", "select_page", *(action for action in _KEYS if action != "input"))
#: A scenario of the shape the tool takes, for descriptions and refusals.
EXAMPLE = ('[{"action": "input", "field": "Article", "text": "A-100"}, '
           '{"action": "click", "button": "Check"}, '
           '{"action": "assert_messages", "text": "Done", "count": 1}]')


def _shapes(action):
    """The key sets a step of this action takes, and its optional keys."""
    if action == "input":
        return [_KEYS["input"]], {"choose"}
    if action == "click":
        return ([{"action", "button"}, {"action", "button_name"}],
                {"expect_error_dialog", "expect_warning", "expect_question"})
    if action == "select_page":
        return [{"action", "name"}, {"action", "title"}], set()
    if action == "assert_field":
        return [_KEYS["assert_field"]], {"compareAs"}
    if action == "assert_messages":
        return [{"action", "text", "count"}, {"action", "contains", "count"}], {"match"}
    if action == "read_table":
        return [_KEYS["read_table"]], {"maxRows"}
    return [_KEYS[action]], set()


def _shape_text(action):
    if action == "input":
        return "action, field, text (optionally choose)"
    if action == "click":
        return ("action and either button or button_name, optionally expect_error_dialog, "
                "expect_warning or expect_question")
    if action == "select_page":
        return "action and either name or title"
    if action == "assert_field":
        return "action, field and equals (with optional compareAs), or numberEquals / dateEquals"
    if action == "assert_messages":
        return "action, count, and either text (optionally match: exact|contains) or contains"
    if action == "read_table":
        return "action, field (optionally maxRows)"
    return ", ".join(["action"] + sorted(_KEYS[action] - {"action"}))


def _value(action, key):
    return _EQUALS[action] if key == "equals" else _VALUES[key]


def step_schemas():
    """One JSON schema per kind of step: the value of action and the keys that go with it."""
    schemas = []
    for action in ACTIONS:
        alternatives, optional = _shapes(action)
        for required in alternatives:
            properties = {"action": {"const": action}}
            for key in sorted((required | optional) - {"action"}):
                properties[key] = _value(action, key)[0]
            schemas.append({"type": "object", "description": _DESCRIPTIONS[action], "properties": properties,
                            "required": sorted(required), "additionalProperties": False})
    return schemas


def flat_step_schema():
    """Flat object JSON schema for scenario steps without oneOf so code-mode clients emit typed fields."""
    properties = {
        "action": {
            "type": "string",
            "enum": list(ACTIONS),
            "description": "; ".join(f"{action}: {_DESCRIPTIONS[action]}" for action in ACTIONS),
        },
        "field": dict(_VALUES["field"][0]),
        "text": {
            "type": "string",
            "description": "Text to type for input (empty string clears the field) or message text for assert_messages",
        },
        "contains": dict(_VALUES["contains"][0]),
        "match": dict(_VALUES["match"][0]),
        "choose": dict(_VALUES["choose"][0]),
        "button": dict(_VALUES["button"][0]),
        "button_name": dict(_VALUES["button_name"][0]),
        "name": dict(_VALUES["name"][0]),
        "title": dict(_VALUES["title"][0]),
        "cell": dict(_VALUES["cell"][0]),
        "equals": {
            "description": "Expected value: string for assert_field/assert_cell (or number with compareAs=\"number\"), or 2D string array for assert_table",
        },
        "compareAs": dict(_VALUES["compareAs"][0]),
        "numberEquals": dict(_VALUES["numberEquals"][0]),
        "dateEquals": dict(_VALUES["dateEquals"][0]),
        "rows": dict(_VALUES["rows"][0]),
        "columns": dict(_VALUES["columns"][0]),
        "maxRows": dict(_VALUES["maxRows"][0]),
        "count": dict(_VALUES["count"][0]),
        "expect_error_dialog": dict(_VALUES["expect_error_dialog"][0]),
        "expect_warning": dict(_VALUES["expect_warning"][0]),
        "expect_question": dict(_VALUES["expect_question"][0]),
    }
    return {
        "type": "object",
        "description": (
            "One scenario step. Required keys depend on action: input(field, text), "
            "click(button or button_name, optional expect_warning/expect_error_dialog/expect_question), "
            "select_page(name or title), "
            "read_form(), read_table(field, optional maxRows), "
            "assert_field(field, equals [optional compareAs] or numberEquals/dateEquals), "
            "assert_cell(field, cell, equals), "
            "assert_table(field, equals), assert_table_size(field, rows, columns), "
            "assert_messages(text [optional match] or contains, count)."
        ),
        "properties": properties,
        "required": ["action"],
        "additionalProperties": False,
    }


def normalize_question_answer(answer: str) -> dict:
    """Resolve a question answer to its canonical action (close or button) and RU/EN captions."""
    trimmed = " ".join(answer.split())
    folded = trimmed.casefold()
    if folded in QUESTION_CLOSE_ALIASES:
        return {"kind": "close", "canonical": "close", "captions": ()}
    canonical = _QUESTION_ALIAS_MAP.get(folded)
    if canonical is not None:
        return {"kind": "button", "canonical": canonical, "captions": QUESTION_ANSWER_ALIASES[canonical]}
    return {"kind": "button", "canonical": trimmed, "captions": (trimmed,)}


def match_question_button(caption: str, requested_answer: str) -> bool:
    """Whether a dialog button caption matches the requested question answer."""
    normalized_caption = " ".join(caption.split()).casefold()
    info = normalize_question_answer(requested_answer)
    if info["kind"] == "close":
        return normalized_caption in QUESTION_CLOSE_ALIASES
    return any(normalized_caption == candidate.casefold() for candidate in info["captions"])


def _normalize_line_breaks(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _normalize_dialog_text(text: str) -> str:
    """Normalize line endings and non-breaking spaces (e.g. from 1C Format() thousands separators)."""
    return _normalize_line_breaks(text).replace("\u00a0", " ").replace("\u202f", " ")


def match_dialog_text(actual: str, expectation) -> bool:
    """Compare observed warning/error dialog text against a string (exact) or {text|contains} object."""
    actual_norm = _normalize_dialog_text(actual)
    if isinstance(expectation, dict):
        if "text" in expectation:
            return actual_norm == _normalize_dialog_text(expectation["text"])
        return _normalize_dialog_text(expectation["contains"]) in actual_norm
    return actual_norm == _normalize_dialog_text(expectation)


def dialog_expectation_summary(expectation) -> tuple[str, str]:
    """Return (expected_text, match_mode) for a string or {text|contains} dialog expectation."""
    if isinstance(expectation, dict):
        if "text" in expectation:
            return expectation["text"], "exact"
        return expectation["contains"], "contains"
    return expectation, "exact"


def match_question_text(actual: str, expectation: dict) -> bool:
    """Compare observed question text against an exact text or contains expectation."""
    actual_norm = _normalize_dialog_text(actual)
    if "text" in expectation:
        return actual_norm == _normalize_dialog_text(expectation["text"])
    return _normalize_dialog_text(expectation["contains"]) in actual_norm


def question_mismatch_error(actual: str, expectation: dict, buttons=None) -> str:
    """Describe why a question dialog stopped execution before pressing any answer."""
    if "text" in expectation:
        want = f"exact text {expectation['text']!r}"
    else:
        want = f"substring {expectation['contains']!r}"
    message = f"Question dialog text did not match {want}; stopped before answering. Actual: {actual!r}."
    if isinstance(buttons, list) and buttons:
        message += f" Available buttons: {', '.join(buttons)}."
    return message


def answer_matches_request(requested_answer: str, actual_answer: str, actual_action: str | None = None) -> bool:
    """Verify that the reported question answer matches what the step asked for."""
    info = normalize_question_answer(requested_answer)
    if info["kind"] == "close":
        return actual_action in (None, "close") and actual_answer.strip().casefold() in QUESTION_CLOSE_ALIASES
    return actual_action in (None, "button") and match_question_button(actual_answer, requested_answer)


def has_question_expectation(steps=None, scenarios=None) -> bool:
    """Whether any step in the steps list or named scenarios expects a question dialog."""
    groups = []
    if isinstance(steps, list):
        groups.append(steps)
    if isinstance(scenarios, list):
        for item in scenarios:
            if isinstance(item, dict) and isinstance(item.get("steps"), list):
                groups.append(item["steps"])
    return any(
        isinstance(step, dict) and step.get("action") == "click" and "expect_question" in step
        for group in groups
        for step in group
    )


def _question_problem(value):
    """Validate an expect_question object; return a human-readable problem string or None."""
    if not isinstance(value, dict):
        return f"expect_question must be {_VALUES['expect_question'][1]}"
    keys = set(value)
    allowed = {"text", "contains", "answer"}
    extra = sorted(keys - allowed)
    parts = []
    if extra:
        parts.append("unexpected " + ", ".join(extra))
    if "answer" not in keys:
        parts.append("missing answer")
    if {"text", "contains"} <= keys:
        parts.append("both text and contains")
    elif not (keys & {"text", "contains"}):
        parts.append("missing text or contains")
    if parts:
        return f"expect_question has {'; '.join(parts)}; expect_question takes answer and either text or contains"
    for key in sorted(keys):
        item = value[key]
        if not (_text(item) and bool(item.strip())):
            return f"expect_question.{key} must be a nonempty string of up to 4096 characters"
    return None


def _dialog_expectation_problem(key, value):
    """Validate an expect_warning or expect_error_dialog value (string or {text|contains} object)."""
    if isinstance(value, str):
        if _text(value) and bool(value.strip()):
            return None
        return f"{key} must be {_VALUES[key][1]}"
    if not isinstance(value, dict):
        return f"{key} must be {_VALUES[key][1]}"
    keys = set(value)
    allowed = {"text", "contains"}
    extra = sorted(keys - allowed)
    parts = []
    if extra:
        parts.append("unexpected " + ", ".join(extra))
    if {"text", "contains"} <= keys:
        parts.append("both text and contains")
    elif not (keys & allowed):
        parts.append("missing text or contains")
    if parts:
        return f"{key} has {'; '.join(parts)}; {key} takes a string or an object with either text or contains"
    for field_name in sorted(keys):
        item = value[field_name]
        if not (_text(item) and bool(item.strip())):
            return f"{key}.{field_name} must be a nonempty string of up to 4096 characters"
    return None


_SPACE_SEPS_RE = re.compile(r"[ \u00a0\u202f\u2007\u2009]")
_DATE_DMY_RE = re.compile(r"^(?P<day>\d{1,2})\.(?P<month>\d{1,2})\.(?P<year>\d{4})(?P<tail>.*)$")
_DATE_ISO_RE = re.compile(r"^(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?P<tail>.*)$")
_TIME_TAIL_RE = re.compile(
    r"^(?:[T ]|\s+)(?P<h>\d{1,2}):(?P<m>\d{2})(?::(?P<s>\d{2})(?:\.\d{1,9})?)?"
    r"(?:\s*(?P<ampm>AM|PM))?(?:Z|[+-]\d{2}:?\d{2})?$",
    re.IGNORECASE,
)


def parse_number_value(raw) -> decimal.Decimal | None:
    """Parse a 1C formatted number (with space/NBSP thousands separators and comma/dot decimal) or int/float."""
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        if isinstance(raw, float) and not math.isfinite(raw):
            return None
        try:
            return decimal.Decimal(str(raw))
        except decimal.InvalidOperation:
            return None
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    sign = ""
    if text[0] in "+-\u2212\u2013":
        sign = "-" if text[0] in "-\u2212\u2013" else ""
        text = text[1:].lstrip(" \u00a0\u202f\u2007\u2009")
    if not text or not re.fullmatch(r"[\d., \u00a0\u202f\u2007\u2009]+", text):
        return None

    has_comma = "," in text
    has_dot = "." in text
    if has_comma and has_dot:
        if _SPACE_SEPS_RE.search(text):
            return None
        if text.rfind(".") > text.rfind(","):
            int_part, frac_part = text.rsplit(".", 1)
            if not (frac_part.isdigit() and re.fullmatch(r"\d{1,3}(?:,\d{3})+", int_part)):
                return None
            normalized = int_part.replace(",", "") + "." + frac_part
        else:
            int_part, frac_part = text.rsplit(",", 1)
            if not (frac_part.isdigit() and re.fullmatch(r"\d{1,3}(?:\.\d{3})+", int_part)):
                return None
            normalized = int_part.replace(".", "") + "." + frac_part
    elif has_comma:
        if text.count(",") == 1:
            int_part, frac_part = text.split(",", 1)
            if not frac_part.isdigit():
                return None
            if _SPACE_SEPS_RE.search(int_part):
                if not re.fullmatch(r"\d{1,3}(?:[ \u00a0\u202f\u2007\u2009]\d{3})+", int_part):
                    return None
                int_part = _SPACE_SEPS_RE.sub("", int_part)
            elif not int_part.isdigit():
                return None
            normalized = f"{int_part}.{frac_part}"
        else:
            if _SPACE_SEPS_RE.search(text) or not re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}", text):
                return None
            normalized = text.replace(",", "")
    elif has_dot:
        if text.count(".") > 1:
            return None
        int_part, frac_part = text.split(".", 1)
        if not frac_part.isdigit():
            return None
        if _SPACE_SEPS_RE.search(int_part):
            if not re.fullmatch(r"\d{1,3}(?:[ \u00a0\u202f\u2007\u2009]\d{3})+", int_part):
                return None
            int_part = _SPACE_SEPS_RE.sub("", int_part)
        elif not int_part.isdigit():
            return None
        normalized = f"{int_part}.{frac_part}"
    else:
        if _SPACE_SEPS_RE.search(text):
            if not re.fullmatch(r"\d{1,3}(?:[ \u00a0\u202f\u2007\u2009]\d{3})+", text):
                return None
            normalized = _SPACE_SEPS_RE.sub("", text)
        elif text.isdigit():
            normalized = text
        else:
            return None

    try:
        return decimal.Decimal(sign + normalized)
    except decimal.InvalidOperation:
        return None


def parse_calendar_date(raw) -> _dt.date | None:
    """Parse a calendar date in DD.MM.YYYY or YYYY-MM-DD format, ignoring a valid time-of-day tail."""
    if not isinstance(raw, str):
        return None
    text = _SPACE_SEPS_RE.sub(" ", raw).strip()
    if not text:
        return None
    match = _DATE_DMY_RE.match(text) or _DATE_ISO_RE.match(text)
    if not match:
        return None
    tail = match["tail"]
    if tail:
        tmatch = _TIME_TAIL_RE.match(tail)
        if not tmatch:
            return None
        hour = int(tmatch["h"])
        minute = int(tmatch["m"])
        second = int(tmatch["s"]) if tmatch["s"] is not None else 0
        ampm = tmatch["ampm"]
        hour_ok = (1 <= hour <= 12) if ampm else (0 <= hour <= 23)
        if not (hour_ok and 0 <= minute <= 59 and 0 <= second <= 59):
            return None
    try:
        return _dt.date(int(match["year"]), int(match["month"]), int(match["day"]))
    except ValueError:
        return None


def _resolve_assert_field_expectation(step: dict) -> tuple[str, object]:
    if "numberEquals" in step:
        return "number", step["numberEquals"]
    if "dateEquals" in step:
        return "date", step["dateEquals"]
    return step.get("compareAs", "string"), step.get("equals")


def compare_field_value(actual: str, expected, mode: str = "string") -> bool:
    """Compare an observed field presentation string with `expected` under `mode`."""
    if mode == "number":
        act_num = parse_number_value(actual)
        exp_num = parse_number_value(expected)
        return act_num is not None and exp_num is not None and act_num == exp_num
    if mode == "date":
        act_date = parse_calendar_date(actual)
        exp_date = parse_calendar_date(expected)
        return act_date is not None and exp_date is not None and act_date == exp_date
    return actual == expected


def _assert_field_problem(step: dict) -> str | None:
    keys = set(step)
    allowed = {"action", "field", "equals", "compareAs", "numberEquals", "dateEquals"}
    extra = sorted(keys - allowed)
    expect_keys = [k for k in _ASSERT_FIELD_EXPECT_KEYS if k in keys]
    parts = []
    if extra:
        parts.append("unexpected " + ", ".join(extra))
    if "field" not in keys:
        parts.append("missing field")
    if not expect_keys:
        parts.append("missing equals")
    elif len(expect_keys) > 1:
        parts.append("multiple expectation keys (" + ", ".join(expect_keys) + ")")
    if parts:
        return "; ".join(parts) + f"; assert_field takes {_shape_text('assert_field')}"

    field_val = step["field"]
    if not (_text(field_val, selector=True) and field_val.isidentifier()):
        return f"field must be {_VALUES['field'][1]}"

    if "compareAs" in step:
        mode_raw = step["compareAs"]
        if not isinstance(mode_raw, str) or mode_raw not in COMPARE_MODES:
            return f"compareAs must be {_VALUES['compareAs'][1]}"
        if "numberEquals" in step and mode_raw != "number":
            return 'numberEquals cannot be combined with compareAs other than "number"'
        if "dateEquals" in step and mode_raw != "date":
            return 'dateEquals cannot be combined with compareAs other than "date"'

    mode, expected = _resolve_assert_field_expectation(step)
    expect_key = expect_keys[0]
    if mode == "string":
        if not _text(expected):
            return f"equals must be {_EQUALS['assert_field'][1]}"
    elif mode == "number":
        if isinstance(expected, str) and not _text(expected):
            return f"{expect_key} must be {_VALUES['numberEquals'][1]}"
        if parse_number_value(expected) is None:
            return f"{expect_key} must be {_VALUES['numberEquals'][1]}"
    elif mode == "date":
        if not (_text(expected) and parse_calendar_date(expected) is not None):
            return f"{expect_key} must be {_VALUES['dateEquals'][1]}"
    return None


def _step_problem(phase, action, step, has_click):
    """What is wrong with one step, in words that name the keys; None for a valid step."""
    if action not in ("click", "select_page") and action not in _KEYS:
        return f"unknown action; the actions are {', '.join(ACTIONS)}"
    if action == "assert_field":
        return _assert_field_problem(step)
    alternatives, optional = _shapes(action)
    keys = set(step)
    if not any(keys - optional == required for required in alternatives):
        allowed = set().union(*alternatives) | optional
        parts = []
        extra = sorted(keys - allowed)
        if extra:
            parts.append("unexpected " + ", ".join(extra))
        if action == "click" and {"button", "button_name"} <= keys:
            parts.append("both button and button_name")
        elif action == "click":
            if not keys & {"button", "button_name"}:
                parts.append("missing button or button_name")
        elif action == "select_page" and {"name", "title"} <= keys:
            parts.append("both name and title")
        elif action == "select_page":
            if not keys & {"name", "title"}:
                parts.append("missing name or title")
        elif action == "assert_messages":
            if {"text", "contains"} <= keys:
                parts.append("both text and contains")
            elif not keys & {"text", "contains"}:
                parts.append("missing text or contains")
            if "count" not in keys:
                parts.append("missing count")
        else:
            missing = sorted(alternatives[0] - keys)
            if missing:
                parts.append("missing " + ", ".join(missing))
        return "; ".join(parts) + f"; {action} takes {_shape_text(action)}"
    if phase == "reopen" and action not in _READ_ONLY:
        return "reopen takes reads and assertions only: " + ", ".join(sorted(_READ_ONLY))
    for key in sorted(keys - {"action"}):
        value = step[key]
        if key == "expect_question":
            problem = _question_problem(value)
            if problem:
                return problem
            continue
        if key in ("expect_error_dialog", "expect_warning"):
            problem = _dialog_expectation_problem(key, value)
            if problem:
                return problem
            continue
        if key in ("field", "button", "button_name", "name", "title"):
            valid = _text(value, selector=True) and (key in ("button", "title") or value.isidentifier())
        elif key == "text":
            valid = _text(value)
        elif key == "contains":
            valid = _text(value) and bool(value)
        elif key == "match":
            valid = isinstance(value, str) and value in ("exact", "contains")
        elif key == "maxRows":
            valid = type(value) is int and 1 <= value <= MAX_ROWS
        elif key == "choose":
            valid = isinstance(value, bool)
        elif key == "equals":
            valid = _table(value) if action == "assert_table" else _text(value)
        elif key == "cell":
            valid = isinstance(value, str) and re.fullmatch(r"R[1-9][0-9]{0,5}C[1-9][0-9]{0,4}", value)
        elif key == "rows":
            valid = _integer(value, 999999)
        elif key == "columns":
            valid = _integer(value, 99999)
        else:  # count
            valid = _integer(value, 10000)
        if not valid:
            return f"{key} must be {_value(action, key)[1]}"
    expectations = [key for key in ("expect_error_dialog", "expect_warning", "expect_question") if key in keys]
    if len(expectations) == 2:
        return f"a click takes {expectations[0]} or {expectations[1]}, not both"
    if len(expectations) > 2:
        return "a click takes only one of expect_error_dialog, expect_warning and expect_question"
    if action == "assert_messages":
        if not has_click:
            return "assert_messages checks the messages of a click, and no click precedes it"
        if "contains" in step and step.get("match") == "exact":
            return 'contains cannot be combined with match="exact"; use text for exact match'
        if "text" in step and not step["text"]:
            return "text must name the message to count"
    return None


def _validate_steps(steps, phase, where):
    """Check one list of steps; `phase` is steps or reopen, `where` names the list in a refusal."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= 128:
        raise ScenarioError(f"{where} must contain between 1 and 128 steps.")
    has_click = False
    assertion_after_action = False
    for index, step in enumerate(steps):
        if not isinstance(step, dict) or not isinstance(step.get("action"), str):
            raise ScenarioError(f"Invalid step {index + 1} in {where}: a step is an object with an action, "
                                f"e.g. {EXAMPLE}.")
        action = step["action"]
        problem = _step_problem(phase, action, step, has_click)
        if problem:
            raise ScenarioError(f"Invalid {action!r} step {index + 1} in {where}: {problem}.")
        if action in ("input", "click", "select_page"):
            assertion_after_action = False
            if action in ("input", "click"):
                has_click = action == "click"
        else:
            assertion_after_action = True
    if not assertion_after_action:
        raise ScenarioError(f"{where} must confirm the result after its last action with an assertion or a read.")


_SCENARIO_REQUIRED_KEYS = frozenset({"name", "steps"})
_SCENARIO_OPTIONAL_KEYS = frozenset({"navigationLink", "form", "formTitle", "screenshot", "highlights", "printForm", "assignedCommand"})
_SCENARIO_ALLOWED_KEYS = _SCENARIO_REQUIRED_KEYS | _SCENARIO_OPTIONAL_KEYS


def _validate_scenarios(scenarios):
    if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= MAX_SCENARIOS:
        raise ScenarioError(f"scenarios must contain between 1 and {MAX_SCENARIOS} named scenarios.")
    names = set()
    for index, scenario in enumerate(scenarios):
        if not isinstance(scenario, dict):
            raise ScenarioError(f"Scenario {index + 1} must be an object with name and steps, e.g. "
                                f'{{"name": "Empty period", "steps": {EXAMPLE}}}.')
        keys = set(scenario)
        missing = sorted(_SCENARIO_REQUIRED_KEYS - keys)
        extra = sorted(keys - _SCENARIO_ALLOWED_KEYS)
        if missing or extra:
            parts = []
            if extra:
                parts.append("unexpected " + ", ".join(extra))
            if missing:
                parts.append("missing " + ", ".join(missing))
            raise ScenarioError(
                f"Scenario {index + 1} has invalid keys ({'; '.join(parts)}): required name and steps, "
                "optional navigationLink, form, formTitle, screenshot, highlights, printForm, assignedCommand."
            )
        name = scenario["name"]
        if not _text(name) or not name.strip() or len(name) > MAX_NAME:
            raise ScenarioError(f"Scenario {index + 1} needs a name of 1 to {MAX_NAME} characters.")
        if name in names:
            raise ScenarioError(f"Scenario names must be unique: {name!r} repeats.")
        names.add(name)
        for opt_key in ("navigationLink", "form"):
            if opt_key in scenario:
                val = scenario[opt_key]
                if not _text(val) or not val.strip():
                    raise ScenarioError(f"Scenario {name!r}: {opt_key} must be a nonempty string.")
        if "formTitle" in scenario:
            val = scenario["formTitle"]
            if not _text(val) or not val.strip("*? \t"):
                raise ScenarioError(f"Scenario {name!r}: formTitle must be a string with text in it; * and ? are wildcards.")
        if "screenshot" in scenario and not isinstance(scenario["screenshot"], bool):
            raise ScenarioError(f"Scenario {name!r}: screenshot must be a boolean.")
        if "highlights" in scenario and not isinstance(scenario["highlights"], list):
            raise ScenarioError(f"Scenario {name!r}: highlights must be an array of highlight entries.")
        if "printForm" in scenario:
            pf = scenario["printForm"]
            if pf is not True and not isinstance(pf, dict):
                raise ScenarioError(f"Scenario {name!r}: printForm must be true or an object {{command?, objects?}}.")
        if "assignedCommand" in scenario:
            ac = scenario["assignedCommand"]
            if ac is not True and not isinstance(ac, dict):
                raise ScenarioError(f"Scenario {name!r}: assignedCommand must be true or an object {{command?, objects?}}.")
        _validate_steps(scenario["steps"], "steps", f"scenario {name!r}")


def validate(value):
    if (not isinstance(value, dict) or set(value) - {"version", "steps", "reopen", "scenarios"}
            or type(value.get("version")) is not int or value["version"] != 1):
        raise ScenarioError("A scenario must contain version 1 and either steps (optionally with reopen) or "
                            "scenarios.")
    if "scenarios" in value:
        if "steps" in value or "reopen" in value:
            raise ScenarioError("Use either steps (optionally with reopen) or scenarios, not both: each named "
                                "scenario carries its own steps.")
        _validate_scenarios(value["scenarios"])
        return value
    for phase in ("steps", "reopen"):
        if phase == "reopen" and phase not in value:
            continue
        _validate_steps(value.get(phase), phase, phase)
    return value


def _unique_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ScenarioError(f"Duplicate scenario key: {key}.")
        value[key] = item
    return value


def load(path):
    with path.open("rb") as stream:
        raw = stream.read(1_048_577)
    if len(raw) > 1_048_576:
        raise ScenarioError("The scenario must not exceed 1 MiB.")
    try:
        return validate(json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_pairs))
    except RecursionError as error:
        raise ScenarioError("The scenario JSON is nested too deeply.") from error
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ScenarioError("The scenario must be valid UTF-8 JSON.") from error


def _new_messages(before, after):
    """How a click changed the message panel, and the messages it added.

    A command appends to the panel, and clearing the panel removes every earlier message. So when the
    messages seen before the click still lead the panel, the rest is new ("appended"); when they do
    not, the panel was cleared and all of it is new ("cleared"). An unchanged panel is either a command
    that wrote nothing or one that cleared the panel and wrote the same messages again.
    """
    if after == before:
        return "unchanged", []
    if after[:len(before)] == before:
        return "appended", after[len(before):]
    return "cleared", list(after)


def _message_list(value):
    return isinstance(value, list) and len(value) <= 10000 and all(_text(text) for text in value)


def _expected_warning(expected, observed):
    if "warningPanel" in observed:
        panel = observed["warningPanel"]
        if ("warningDialog" in observed or observed.get("dialogClosed") is True
                or not isinstance(panel, dict) or not _message_list(panel.get("before"))
                or not _message_list(panel.get("actual"))):
            raise DriverResultError("The test manager returned an invalid warning panel observation.")
        _, added = _new_messages(panel["before"], panel["actual"])
        matched = next((msg for msg in added if match_dialog_text(msg, expected)), None)
        return matched, "message_panel"
    actual = observed.get("warningDialog")
    if not _text(actual) or observed.get("dialogClosed") is not True:
        raise DriverResultError("The test manager did not observe and close the expected warning window.")
    return actual, "dialog"


def compact_read_table(
    rows: list,
    *,
    total_rows: int | None = None,
    tail_rows: list | None = None,
    truncated: bool = False,
    max_rows: int | None = None,
) -> tuple[list, list | None, int | None, bool]:
    """Compact large read_table payloads consistently across web and thin-client drivers.

    Default policy: when rows exceed READ_TABLE_TRUNCATE_THRESHOLD (30), return the first
    READ_TABLE_HEAD_ROWS (20) rows plus up to READ_TABLE_TAIL_ROWS (5) trailing rows in
    tailRows, along with totalRows and truncated=True. When max_rows is explicitly set on
    the step, rows above max_rows are cut to max_rows head rows plus up to 5 tail rows.
    """
    threshold = max_rows if max_rows is not None else READ_TABLE_TRUNCATE_THRESHOLD
    head_limit = max_rows if max_rows is not None else READ_TABLE_HEAD_ROWS
    if len(rows) > threshold:
        out_rows = list(rows[:head_limit])
        if tail_rows:
            out_tail = list(tail_rows[-READ_TABLE_TAIL_ROWS:])
        else:
            tail_start = max(head_limit, len(rows) - READ_TABLE_TAIL_ROWS)
            out_tail = list(rows[tail_start:])
        out_total = total_rows if total_rows is not None else len(rows)
        return out_rows, out_tail or None, out_total, True
    out_tail = list(tail_rows) if tail_rows else None
    return list(rows), out_tail, total_rows, bool(truncated)


def evaluate(steps, observations):
    if not isinstance(observations, list) or len(observations) != len(steps):
        raise DriverResultError("The test manager did not observe every scenario step.")
    assertions = []
    reads = []
    status = "scenario_completed"
    for index, (step, observed) in enumerate(zip(steps, observations)):
        action = step["action"]
        if not isinstance(observed, dict) or observed.get("action") != action:
            raise DriverResultError("The test manager returned an unexpected observation.")
        if action in _READS:
            actual = observed.get("actual")
            columns = observed.get("columns")
            truncated = observed.get("truncated", False)
            total_rows = observed.get("totalRows")
            tail_rows = observed.get("tailRows")
            if not (_form_values(actual) if action == "read_form" else _table(actual)) or (
                    columns is not None and not _columns(columns)) or not isinstance(truncated, bool) or (
                    total_rows is not None and (not isinstance(total_rows, int) or isinstance(total_rows, bool) or total_rows < 0)) or (
                    tail_rows is not None and not _table(tail_rows)):
                raise DriverResultError(f"The test manager returned invalid data for step {index + 1}.")
            if action == "read_table":
                actual, tail_rows, total_rows, truncated = compact_read_table(
                    actual,
                    total_rows=total_rows,
                    tail_rows=tail_rows,
                    truncated=truncated,
                    max_rows=step.get("maxRows"),
                )
            read = {"step": index + 1, "action": action, "actual": actual}
            if action == "read_table":
                read.update(field=step["field"], truncated=truncated)
                if columns is not None:
                    read["columns"] = columns
                if total_rows is not None:
                    read["totalRows"] = total_rows
                if tail_rows:
                    read["tailRows"] = tail_rows
            reads.append(read)
            continue
        if action in ("input", "click", "select_page"):
            if observed.get("completed") is not True:
                raise DriverResultError("The test manager did not complete a scenario action.")
            if "expect_error_dialog" in step:
                actual = observed.get("errorDialog")
                if not _text(actual) or observed.get("dialogClosed") is not True:
                    raise DriverResultError("The test manager did not observe and close the expected error dialog.")
                expected = step["expect_error_dialog"]
                expected_text, match_mode = dialog_expectation_summary(expected)
                assertion = {"step": index + 1, "action": "expect_error_dialog",
                             "expected": expected_text, "actual": actual,
                             "ok": match_dialog_text(actual, expected)}
                if isinstance(expected, dict):
                    assertion["match"] = match_mode
            elif "expect_warning" in step:
                expected = step["expect_warning"]
                expected_text, match_mode = dialog_expectation_summary(expected)
                actual, source = _expected_warning(expected, observed)
                ok = actual is not None and match_dialog_text(actual, expected)
                assertion = {"step": index + 1, "action": "expect_warning", "expected": expected_text,
                             "actual": actual, "ok": ok, "source": source}
                if isinstance(expected, dict):
                    assertion["match"] = match_mode
            elif "expect_question" in step:
                expectation = step["expect_question"]
                actual = observed.get("questionDialog")
                actual_answer = observed.get("questionAnswer")
                actual_action = observed.get("questionAction")
                buttons = observed.get("questionButtons")
                if (not _text(actual) or observed.get("dialogClosed") is not True
                        or not _text(actual_answer) or not actual_answer.strip()
                        or (actual_action is not None and actual_action not in ("button", "close"))
                        or (buttons is not None and not _message_list(buttons))
                        or not answer_matches_request(expectation["answer"], actual_answer, actual_action)):
                    raise DriverResultError("The test manager did not observe and answer the expected question dialog.")
                match_mode = "exact" if "text" in expectation else "contains"
                expected_text = expectation["text"] if match_mode == "exact" else expectation["contains"]
                assertion = {
                    "step": index + 1,
                    "action": "expect_question",
                    "expected": expected_text,
                    "match": match_mode,
                    "actual": actual,
                    "answer": actual_answer,
                    "ok": match_question_text(actual, expectation),
                }
                if buttons is not None:
                    assertion["buttons"] = buttons
                if actual_action == "close":
                    assertion["closedBy"] = "window"
            else:
                assertion = None
            if assertion is not None:
                assertions.append(assertion)
                if not assertion["ok"]:
                    status = "assertion_failed"
            continue
        actual = observed.get("actual")
        expected = step.get("equals")
        valid = False
        baseline = panel = None
        compare_mode = None
        msg_match_mode = None
        msg_target = None
        actual_messages = None
        if action == "assert_field":
            valid = _text(actual)
            compare_mode, expected = _resolve_assert_field_expectation(step)
        elif action == "assert_cell":
            valid = _text(actual)
        elif action == "assert_table":
            valid = _table(actual)
        elif action == "assert_table_size":
            valid = (isinstance(actual, dict) and set(actual) == {"rows", "columns"}
                     and _integer(actual["rows"], 999999) and _integer(actual["columns"], 99999))
            expected = {"rows": step["rows"], "columns": step["columns"]}
        elif action == "assert_messages":
            before = observed.get("before")
            valid = _message_list(actual) and _message_list(before)
            msg_match_mode = "contains" if "contains" in step else step.get("match", "exact")
            msg_target = step["contains"] if "contains" in step else step["text"]
            if valid:
                if msg_match_mode == "contains":
                    needle = _normalize_dialog_text(msg_target)
                    matcher = lambda m: needle in _normalize_dialog_text(m)
                else:
                    matcher = lambda m: m == msg_target
                baseline = sum(1 for m in before if matcher(m))
                panel, added = _new_messages(before, actual)
                actual = sum(1 for m in added if matcher(m))
                actual_messages = list(added)
            expected = step["count"]
        if not valid:
            raise DriverResultError(f"The test manager returned invalid data for step {index + 1}.")
        undecided = panel == "unchanged" and baseline > 0
        if action == "assert_field":
            passed = compare_field_value(actual, expected, compare_mode or "string")
        else:
            passed = actual == expected and not undecided
        assertion = {"step": index + 1, "action": action, "expected": expected, "actual": actual, "ok": passed}
        if action == "assert_field" and (compare_mode != "string" or "compareAs" in step):
            assertion["compareAs"] = compare_mode
        if action == "assert_table" and observed.get("columns") is not None:
            if not _columns(observed["columns"]):
                raise DriverResultError(f"The test manager returned invalid data for step {index + 1}.")
            assertion["columns"] = observed["columns"]
        if baseline is not None:
            assertion.update(baselineCount=baseline, panel=panel)
            if "contains" in step:
                assertion["contains"] = msg_target
                assertion["match"] = "contains"
            else:
                assertion["text"] = msg_target
                if "match" in step:
                    assertion["match"] = msg_match_mode
            if not passed:
                assertion["actualMessages"] = actual_messages
                if msg_match_mode == "exact":
                    assertion["hint"] = (
                        "Message text did not match exactly. For dynamically formatted messages "
                        "(e.g. via StrTemplate / СтрШаблон), use "
                        '{"action": "assert_messages", "contains": "...", "count": 1} '
                        'or add "match": "contains".'
                    )
        assertions.append(assertion)
        if undecided:
            status = "message_baseline_not_empty"
        elif not passed and status == "scenario_completed":
            status = "assertion_failed"
    if not assertions and not reads:
        raise DriverResultError("The scenario produced no assertions.")
    result = {"ok": status == "scenario_completed", "status": status, "assertions": assertions}
    if reads:
        result["reads"] = reads
    return result


_ALL_ZERO_REF_RE = re.compile(
    r"^e1cib/data/([A-Za-zА-Яа-яЁё0-9_]+\.[A-Za-zА-Яа-яЁё0-9_]+)"
    r"\?ref=(?:0{32}|0{8}-0{4}-0{4}-0{4}-0{12})(?:&|$)",
    re.IGNORECASE,
)


def form_not_found_hint(navigation_link):
    """Return an actionable hint when form_not_found occurs on an all-zero data ref navigationLink."""
    if not isinstance(navigation_link, str) or not navigation_link.strip():
        return None
    link = navigation_link.strip()
    match = _ALL_ZERO_REF_RE.match(link)
    if not match:
        return None
    target = match.group(1)
    return (
        f"All-zero ref ({link}) does not open a new-object form for every catalog or document in 1C "
        f"(some configurations reject an empty ref or open another form). "
        f"Use a real object ref from the infobase (e1cib/data/{target}?ref=<real-uuid>), "
        f"or open the creation command e1cib/command/{target}.StandardCommand.Create "
        f"(or the list form e1cib/list/{target})."
    )


def scenario_results(scenarios, parts, *, stopped=None):
    """The result of each named scenario, from the parts the test manager reported for them in order.

    A part the manager finished is judged like a single scenario, and one that cannot be judged fails
    alone, so it does not hide the others. A part the manager did not finish was running when the run
    stopped, and `stopped` says why; a scenario without a part never ran."""
    if not isinstance(parts, list) or len(parts) > len(scenarios):
        raise DriverResultError("The test manager returned invalid scenario results.")
    results = []
    for index, scenario in enumerate(scenarios):
        name = scenario["name"]
        if index >= len(parts):
            results.append({"name": name, "ok": False, "status": "not_run",
                            "error": stopped or "The run ended before this scenario."})
            continue
        part = parts[index]
        if not isinstance(part, dict) or part.get("name") != name or not isinstance(part.get("status"), str):
            raise DriverResultError("The test manager returned invalid scenario results.")
        if part["status"] == "scenario_observed":
            try:
                result = evaluate(scenario["steps"], part.get("observations"))
            except DriverResultError as error:
                result = {"ok": False, "status": "driver_failed", "error": str(error)}
        else:
            finished = part.get("finished") is True or stopped is None
            result = {"ok": False, "status": part["status"] if finished else "interrupted"}
            result.update({key: part[key] for key in _FAILURE_KEYS if key in part})
            if not finished:
                result["error"] = stopped
            if result["status"] == "form_not_found":
                nav_link = scenario.get("navigationLink")
                if isinstance(nav_link, str) and nav_link.strip():
                    result["navigationLink"] = nav_link
                hint = form_not_found_hint(nav_link)
                if hint:
                    result["hint"] = hint
                if "error" not in result:
                    expected_form = scenario.get("form")
                    observed = result.get("observedForms")
                    obs_note = (
                        f"observedForms: {', '.join(str(f) for f in observed)}"
                        if isinstance(observed, list) and observed
                        else "no matching form opened"
                    )
                    dlg = result.get("dialog") if isinstance(result.get("dialog"), dict) else None
                    dlg_text = dlg.get("text") if dlg and isinstance(dlg.get("text"), str) and dlg["text"].strip() else ""
                    dlg_note = f": {dlg_text.strip()!r}" if dlg_text else ""
                    if expected_form and nav_link:
                        result["error"] = f"Form {expected_form!r} did not open for {nav_link!r}{dlg_note} ({obs_note})."
                    elif expected_form:
                        result["error"] = f"Form {expected_form!r} did not open{dlg_note} ({obs_note})."
                    elif nav_link:
                        result["error"] = f"Target form did not open for {nav_link!r}{dlg_note} ({obs_note})."
            if part.get("observations"):
                # The steps before the one that failed: what the form showed up to there.
                result["observations"] = part["observations"]
        if _message_list(part.get("messages")):
            result["messages"] = list(part["messages"])
        raw_notifs = part.get("notifications")
        if isinstance(raw_notifs, list) and raw_notifs:
            valid_notifs = [
                {"title": item["title"], "text": item["text"]}
                for item in raw_notifs
                if isinstance(item, dict) and _text(item.get("title", "")) and _text(item.get("text", ""))
                and (item.get("title") or item.get("text"))
            ]
            if valid_notifs:
                result["notifications"] = valid_notifs
        results.append({"name": name, **result})
    return results


def scenarios_verdict(results):
    """The outcome of a run of named scenarios: ok only when every scenario passed, and the status of the
    first one that did not."""
    failed = [result["name"] for result in results if not result["ok"]]
    status = next((result["status"] for result in results if not result["ok"]), "scenario_completed")
    verdict = {"ok": not failed, "status": status, "scenarios": results,
               "summary": {"passed": len(results) - len(failed), "failed": failed}}
    return verdict
