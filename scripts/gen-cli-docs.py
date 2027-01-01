#!/usr/bin/env python
"""Generate the wrapper's command reference (docs/cli.md and docs/ru/cli.md) from the CLI.

The source of truth is the output of `edt-bridge-mcp ... --help`, so the reference cannot
drift from the implementation: add a flag, regenerate the page. Run it after changing the
set of commands or their options:

    python scripts/gen-cli-docs.py

The --help output is not pasted onto the page as is: the usage line goes into a code block
(highlighting belongs there) while the flag and command lists are parsed into tables.

The result is committed to the repository: the site build needs no Python. The wrapper picks
its help language from EDT_BRIDGE_LANG, so that variable is what each language version of
the page is generated with.
"""
from __future__ import annotations

import io
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "python" / "src"
COMMANDS = ["call", "tools", "start", "status", "doctor", "wait-ready", "shutdown", "gui", "plugins", "workspace", "validate", "export", "change-platform-version", "clean-refs", "fix-form-ids", "check", "run-update", "test-form", "unit-tests", "semantic", "self-update"]

TEXT = {
    "ru": {
        "without_yo": True,
        "title": "Команды",
        "desc": "Справочник команд обвязки edt-bridge-mcp: вызов инструмента из командной строки, список инструментов, состояние моста и самообновление.",
        "label": "Команды",
        "order": 3,
        "intro": (
            "Обвязка `edt-bridge-mcp` работает как stdio MCP-сервер для клиента. Из командной "
            "строки можно проверить состояние моста, получить список инструментов и вызвать "
            "инструмент без запуска агента.\n\n"
            "Без команды обвязка работает как MCP-сервер. Команды работы с мостом используют тот же "
            "экземпляр EDT. `check`, `run-update`, `test-form` и `unit-tests` запускают отдельные "
            "процессы платформы без старта EDT.\n\n"
            "Для вызовов инструментов код возврата **1** означает, что мост не запустился или "
            "аргументы неверны. Код **2** означает, что инструмент выполнился и вернул ошибку."
        ),
        "common": "Без команды: запуск MCP-сервера",
        "col_opt": "Параметр",
        "col_desc": "Описание",
        "col_cmd": "Команда",
        "sections": {"options": "Параметры", "positional arguments": "Аргументы",
                     "commands": "Команды"},
        "note_args": (
            "Аргументы инструмента принимаются из `--json`, файла (`--json-file` / `--args-file`) "
            "или потока ввода (`--stdin`). На Windows передавать кириллицу в файле: консольная "
            "кодировка может исказить аргументы командной строки."
        ),
        "note_native": (
            "Запускайте проверку в изолированном Linux-окружении с `1cv8`, `ibcmd`, "
            "`Xvfb` и `libX11`. Укажите одноразовую файловую базу и одну цель: `--epf`, "
            "`--erf` или `--navigation-link`. Для EPF и ERF с назначенной формой укажите ее полное имя. "
            "Для ERF с основной СКД и без назначенной формы используйте `ExternalReport.<Имя>.Form`. "
            "Для объекта конфигурации обязателен `--scenario`. Повторяемый параметр `--extension NAME=PATH` "
            "загружает и применяет собранные расширения `.cfe` в свежую копию базы через `ibcmd` перед "
            "запуском клиента, не меняя исходную базу.\n\n"
            "JSON-сценарий проверяет фактические поля, ячейки табличного документа и число "
            "новых сообщений. Фаза `reopen` открывает ту же цель в новой сессии для чтения "
            "сохраненного состояния. Команда записывает `result.json`, снимок каждой фазы, "
            "когда доступен экран клиента, и отчеты для CI `junit.xml` и `allure-results/`. Настройка защиты от опасных действий остается "
            "за владельцем тестового окружения; CLI ее не меняет.\n\n"
            "Флаг `--button` (и `--expect-message`) устарел и на входе преобразуется в стандартный "
            "сценарий `steps` (`click` + `assert_messages` или `read_form`); для новых проверок используйте "
            "`--scenario`. Предел времени включает подготовку и "
            "все фазы; завершение процессов имеет отдельный короткий срок. Подготовка, "
            "формат сценария и примеры приведены в [руководстве по проверке форм](/ru/native-forms)."
        ),
        "note_unit": (
            "Запускайте команду в том же изолированном Linux-окружении, что и `test-form`. В тестовой "
            "базе заранее должен быть загружен YAXUnit (расширение `YAXUNIT`). Команда копирует `1Cv8.1CD` "
            "базы, загружает в копию расширения `--extension` и выполняет их тесты, сама база не меняется. "
            "`NAME` – имя расширения в его проекте.\n\n"
            "Команда записывает `result.json`, отчеты `junit.xml` и `allure-results/` и лог `yaxunit.log`. Успех – хотя бы один "
            "выполненный тест и ни одного упавшего; иначе код **2**. Подготовка базы и поля результата "
            "описаны на странице [тестов YAXUnit](/ru/native-forms/unit-tests)."
        ),
        "note_status": (
            "`edt-bridge-mcp status --all` опрашивает диапазон обнаружения мостов без запуска EDT. "
            "`--ports 8770,8771` задает порты явно. Для каждого моста возвращаются workspace, порт, "
            "версия jar, версия продукта EDT и готовность проектов. Недоступные порты и другие "
            "HTTP-сервисы отмечаются отдельно от работающего моста."
        ),
    },
    "en": {
        "title": "Commands",
        "desc": "Reference of the edt-bridge-mcp wrapper commands: call a tool from a shell, list tools, report the bridge, self-update.",
        "label": "Commands",
        "order": 3,
        "intro": (
            "The `edt-bridge-mcp` wrapper runs as a stdio MCP server for a client. From the "
            "command line, you can check bridge status, list tools, and call a tool without "
            "starting an agent.\n\n"
            "With no command, the wrapper runs as an MCP server. Bridge commands use the "
            "same EDT instance. `check`, `run-update`, `test-form` and `unit-tests` run separate "
            "platform processes without starting EDT.\n\n"
            "For tool calls, exit code **1** means the bridge did not start or "
            "the arguments were invalid. Exit code **2** means the tool ran and returned an error."
        ),
        "common": "No command: running as an MCP server",
        "col_opt": "Option",
        "col_desc": "Description",
        "col_cmd": "Command",
        "sections": {"options": "Options", "positional arguments": "Arguments",
                     "commands": "Commands"},
        "note_args": (
            "Tool arguments come from `--json`, a file (`--json-file` / `--args-file`) or standard "
            "input (`--stdin`). On Windows, pass non-ASCII arguments in a file because the console "
            "code page can corrupt them on the command line."
        ),
        "note_native": (
            "Run the check in an isolated Linux environment with `1cv8`, `ibcmd`, "
            "`Xvfb`, and `libX11`. Select a disposable file infobase and one target: `--epf`, "
            "`--erf`, or `--navigation-link`. For an EPF or ERF with an assigned form, specify its full name. "
            "For an ERF with a main data composition schema and no assigned form, use `ExternalReport.<Name>.Form`. "
            "A configuration object requires `--scenario`. Repeatable `--extension NAME=PATH` loads and applies "
            "built `.cfe` extensions into a fresh copy of the infobase via `ibcmd` before starting the client, "
            "leaving the source infobase unchanged.\n\n"
            "A JSON scenario checks actual fields, spreadsheet cells, and fresh message counts. "
            "The `reopen` phase opens the same target in a new session to read its saved state. "
            "The command writes `result.json`, a screenshot of each phase when the client "
            "display is available, and the CI reports `junit.xml` and `allure-results/`. Unsafe action protection is configured by the test environment "
            "owner; the CLI does not change it.\n\n"
            "The `--button` (and `--expect-message`) flags are deprecated shorthands desugared into a "
            "standard `steps` scenario (`click` + `assert_messages` or `read_form`); prefer `--scenario` "
            "for new checks. The time limit covers setup and all "
            "phases; process cleanup has a separate short deadline. See the "
            "[native form guide](/native-forms) for preparation, the scenario format, and examples."
        ),
        "note_unit": (
            "Run the command in the same isolated Linux environment as `test-form`. The test infobase "
            "needs YAXUnit loaded beforehand (the `YAXUNIT` extension). The command copies the infobase's "
            "`1Cv8.1CD`, loads the `--extension` files into the copy and runs their tests; the infobase "
            "itself is not changed. `NAME` is the name the extension has in its project.\n\n"
            "The command writes `result.json`, the `junit.xml` and `allure-results/` reports and the `yaxunit.log` log. Success "
            "means at least one test ran and none failed; otherwise the exit code is **2**. See the "
            "[YAXUnit tests](/native-forms/unit-tests) page for preparing the infobase and the result fields."
        ),
        "note_status": (
            "`edt-bridge-mcp status --all` checks the bridge discovery port range without starting "
            "EDT. Use `--ports 8770,8771` to select ports explicitly. Each detected bridge reports "
            "its workspace, port, bridge bundle version, EDT product version and project readiness. "
            "Unreachable ports and other HTTP services are distinguished from a running bridge."
        ),
    },
}


SECTION_RE = re.compile(
    r"^(options|positional arguments|commands|параметры|аргументы|команды)\s*:\s*$", re.I)
ENTRY_RE = re.compile(r"^\s{2,4}(\S.*?)(?:\s{2,}(.*))?$")
CHOICES_RE = re.compile(r"^\{([\w,-]+)\}$")
SUBPARSERS_RE = re.compile(r"\{([\w,-]+)\}\s*\.\.\.")
FLAG_RE = re.compile(r"(?<![\w`-])(--?[a-zA-Z][\w-]*)")


def parse(help_text: str) -> dict:
    """Parse argparse output: the usage line, the description and the entry sections."""
    lines = help_text.split("\n")
    usage, i = [], 0
    while i < len(lines) and (not usage or lines[i].startswith(" ")) and lines[i].strip():
        usage.append(lines[i]); i += 1
    while i < len(lines) and not lines[i].strip():
        i += 1
    description = []
    while i < len(lines) and lines[i].strip() and not SECTION_RE.match(lines[i].strip()):
        description.append(lines[i].strip()); i += 1

    sections, current, entries, epilog = [], None, [], []
    while i < len(lines):
        line = lines[i]
        if SECTION_RE.match(line.strip()):
            if current:
                sections.append((current, entries))
            current, entries = line.strip().rstrip(":"), []
        elif not line.strip():
            # A blank line inside the epilog is a paragraph break; without it a line wrap
            # inside one paragraph would turn a single sentence into two.
            if epilog and epilog[-1]:
                epilog.append("")
        elif current:
            m = ENTRY_RE.match(line)
            if m and not line.startswith(" " * 6):
                # The indent tells a group metavar (2) from the nested commands themselves (4).
                indent = len(line) - len(line.lstrip(" "))
                entries.append([m.group(1).strip(), (m.group(2) or "").strip(), indent])
            elif not line.startswith(" "):
                # Text at zero indent is already the parser's epilog, not a wrapped description:
                # otherwise it gets glued onto the last row of the table.
                if epilog and epilog[-1]:
                    epilog[-1] += " " + line.strip()
                else:
                    epilog.append(line.strip())
            elif entries:                                  # wrapped description of the previous entry
                prev, tail = entries[-1][1], line.strip()
                # argparse wraps a long word on its hyphen (`--write-\nbaseline`); such a wrap
                # is joined without a space, otherwise a flag in the description is torn apart.
                glue = "" if prev.endswith("-") and tail[:1].isalnum() else " "
                entries[-1][1] = (prev + glue + tail).strip()
        i += 1
    if current:
        sections.append((current, entries))
    return {"usage": "\n".join(usage), "description": " ".join(description),
            "sections": sections, "epilog": epilog}


def stable_option(opt: str) -> str:
    """Normalize argparse option formatting across Python versions.

    Python 3.10-3.12 prints `--a METAVAR, --b METAVAR`, whereas Python 3.13+
    prints `--a, --b METAVAR`. Collapse repeated identical metavars so the
    generated reference matches on every supported Python version.
    """
    parts = [part.strip() for part in opt.split(",")]
    if len(parts) < 2:
        return opt
    tokens = [part.split(None, 1) for part in parts]
    if all(len(t) == 2 and t[1] == tokens[0][1] for t in tokens):
        return ", ".join(t[0] for t in tokens) + " " + tokens[0][1]
    return opt


def esc(s: str) -> str:
    """An option name - it goes inside backticks, so only the pipe needs escaping."""
    return stable_option(s).replace("|", "\\|")


def esc_text(s: str, *, without_yo: bool = False) -> str:
    """Ordinary text: Markdown reads angle brackets as a tag and swallows them along with
    what is inside (`edt-bridge-mcp <command>` becomes `edt-bridge-mcp`), and the theme's
    typography glues a double hyphen into a dash - a flag mentioned in a description,
    `--json-file`, turns into an unusable `-json-file`. Inside backticks neither happens."""
    s = s.replace("|", "\\|").replace("<", "&lt;").replace(">", "&gt;")
    s = FLAG_RE.sub(r"`\1`", s)
    if not without_yo:
        return s
    # The Russian reference uses е in prose; keep code, URLs and quoted values intact.
    pieces = re.split(r"(`[^`]*`|https?://[^\s]+|\"[^\"]*\"|'[^']*')", s)
    return "".join(part if i % 2 else part.replace("ё", "е").replace("Ё", "Е")
                   for i, part in enumerate(pieces))


def children(entries: list, i: int) -> list[int]:
    """Indices of the entries nested under entry i: a larger indent, until the group ends.

    argparse prints a group of nested commands on two levels: the metavar itself
    (`{a,b}`, or whatever `metavar` sets) with no description and a smaller indent, and
    the subcommands under it.
    """
    out = []
    for j in range(i + 1, len(entries)):
        if entries[j][2] <= entries[i][2]:
            break
        out.append(j)
    return out


def stubs(entries: list) -> set[int]:
    """Indices of the housekeeping rows: a group metavar and the description-less rows under it.

    The first is an argparse stub, the second is continued prose (under a group heading the
    command names may run on as a comma-separated list broken across lines). A table needs
    neither.
    """
    skip = set()
    for i, e in enumerate(entries):
        kids = children(entries, i) if not e[1] else []
        if not kids:
            continue
        skip.add(i)
        skip.update(j for j in kids if not entries[j][1])
    return skip


def stable_usage(usage: str) -> str:
    """Reflow usage independently of argparse's Python-version-specific wrapping."""
    result = []
    # The top-level parser has two separate invocation forms. Keep that boundary;
    # the more deeply indented continuation lines are only presentation wrapping.
    for invocation in re.split(r"\n(?= {0,8}edt-bridge-mcp )", usage):
        first = invocation.split("\n", 1)[0]
        indent = first[:len(first) - len(first.lstrip())]
        prefix = re.match(r"(?:usage: )?edt-bridge-mcp(?: [a-z][a-z-]*)?", first.lstrip())
        continuation = len(prefix.group()) + 1 if prefix else 7
        result.append(textwrap.fill(
            " ".join(line.strip() for line in invocation.splitlines()), width=88,
            initial_indent=indent, subsequent_indent=indent + " " * continuation,
            break_long_words=False, break_on_hyphens=False,
        ))
    return "\n".join(result)


def render(help_text: str, t: dict) -> str:
    p = parse(help_text)
    out = io.StringIO()
    if p["description"]:
        out.write(esc_text(p["description"], without_yo=t.get("without_yo", False)) + "\n\n")
    out.write("```bash\n" + stable_usage(p["usage"]) + "\n```\n\n")
    for title, entries in p["sections"]:
        if not entries:
            continue
        is_cmds = title.lower() in ("команды", "commands")
        head = t["col_cmd"] if is_cmds else t["col_opt"]
        name = t["sections"].get(title.lower(), title.capitalize())
        out.write(f"**{name}**\n\n")
        out.write(f"| {head} | {t['col_desc']} |\n|---|---|\n")
        skip = stubs(entries)
        for k, (opt, desc, _) in enumerate(entries):
            if k in skip:
                continue
            out.write(f"| `{esc(opt)}` | {esc_text(desc, without_yo=t.get('without_yo', False))} |\n")
        out.write("\n")
    for paragraph in p["epilog"]:
        if paragraph:
            out.write(esc_text(paragraph, without_yo=t.get("without_yo", False)) + "\n\n")
    return out.getvalue()


def subcommands(help_text: str) -> list[str]:
    """Names of the nested commands: from a named group, or from nesting under a metavar."""
    p = parse(help_text)
    named = [e for title, entries in p["sections"] if title.lower() in ("команды", "commands")
             for e in entries]
    if named:
        return [e[0].split()[0] for e in named if re.match(r"^[a-z][\w-]*$", e[0].split()[0])]
    # A group without its own heading: the subcommands sit under the metavar at a larger
    # indent. The ellipsis in usage tells nested parsers from a positional with a choice list.
    if "..." not in p["usage"]:
        return []
    for _, entries in p["sections"]:
        for i, e in enumerate(entries):
            kids = [entries[j][0].split()[0] for j in children(entries, i)] if not e[1] else []
            named = [n for n in kids if re.match(r"^[a-z][\w-]*$", n)]
            if named:
                return named
    return []


def run(args: list[str], lang: str) -> str:
    env = dict(os.environ, PYTHONPATH=str(SRC), EDT_BRIDGE_LANG=lang, COLUMNS="88")
    # The timeout is mandatory: a command that does not parse --help starts the MCP server
    # and waits on stdin - without the limit the generation hangs instead of failing.
    try:
        out = subprocess.run(
            [sys.executable, "-m", "edt_bridge_mcp.server", *args, "--help"],
            capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL,
            env=env, cwd=ROOT, timeout=30,
        )
    except subprocess.TimeoutExpired:
        return ""          # no help - the command's section simply does not appear
    return (out.stdout or out.stderr).rstrip()


def page(lang: str) -> str:
    t = TEXT[lang]
    out = io.StringIO()
    out.write(
        f'---\ntitle: "{t["title"]}"\ndescription: "{t["desc"]}"\n'
        f'sidebar:\n  label: {t["label"]}\n  order: {t["order"]}\n---\n\n'
    )
    out.write("<!-- Собрано из вывода `edt-bridge-mcp --help` скриптом scripts/gen-cli-docs.py. "
              "Не редактировать вручную. -->\n\n")
    out.write(t["intro"] + "\n\n")
    out.write(f"## {t['common']}\n\n" + render(run([], lang), t))
    for cmd in COMMANDS:
        out.write(f"## `edt-bridge-mcp {cmd}`\n\n" + render(run([cmd], lang), t))
        if cmd == "call":
            out.write(t["note_args"] + "\n\n")
        if cmd == "status":
            out.write(t["note_status"] + "\n\n")
        if cmd == "test-form":
            out.write(t["note_native"] + "\n\n")
        if cmd == "unit-tests":
            out.write(t["note_unit"] + "\n\n")
    return out.getvalue().rstrip() + "\n"


def generate() -> dict[str, str]:
    """Page path under docs/ -> page text; assembly without writing to disk (tests need this)."""
    return {fname: page(lang) for lang, fname in (("en", "cli.md"), ("ru", "ru/cli.md"))}


def main() -> None:
    for fname, text in generate().items():
        (ROOT / "docs" / fname).write_text(text, encoding="utf-8", newline="")
        print(f"{fname}: {len(text.splitlines())} строк")


if __name__ == "__main__":
    main()
