"""edt_test_form: run a form of a built .epf/.erf in a copy of a test infobase, as a tool.

A static check passes code that fails the moment a person presses the button - a server method
that calls a method of the object module on the form data, for instance. The native check behind
`edt-bridge-mcp test-form` catches exactly that, and this tool lets a model run it on its own file:
open the form, press a command or play a short scenario, and read back the messages, the error
dialog and the exception text.

The test infobase is configured by whoever runs the wrapper, not by the caller: every call works on
a fresh copy of its data file, so a run can neither damage the infobase nor see an earlier run.
"""
from __future__ import annotations

import argparse
import base64
import datetime
import difflib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

from . import (event_log, form_view, highlights as form_highlights, jobs, native_extensions,
               native_form, native_reports, native_scenario, native_web, pii)
from ._file_copy import fast_copyfile

ENV_INFOBASE = "EDT_BRIDGE_TEST_INFOBASE"
ENV_PLATFORM = "EDT_BRIDGE_TEST_PLATFORM"
ENV_USER = "EDT_BRIDGE_TEST_USER"
ENV_INTERFACE = form_view.ENV_INTERFACE
DATA_FILE = "1Cv8.1CD"

DESCRIPTOR = {
    "name": "edt_test_form",
    "description": (
        "Run the main form of a built .epf or .erf in a fresh copy of the configured test infobase "
        "(EDT_BRIDGE_TEST_INFOBASE, platform EDT_BRIDGE_TEST_PLATFORM) through the platform's native "
        "test client, on Linux with Xvfb. Either press one command (button) and get the messages and "
        "any error, or play a scenario (steps: input, click, assert_messages, assert_field, "
        "assert_cell, assert_table, assert_table_size, read_form, read_table; the last action must "
        "be followed by an assertion or a read). A click step may also include expect_error_dialog, "
        "expect_warning, or expect_question ({text or contains, answer: Yes/No/OK/Cancel/custom caption "
        "or close}; verifies the question text before answering and stops without clicking on mismatch). "
        "read_form returns every visible field, form table "
        "and spreadsheet of the form in reads; assert_table and read_table take a form table too. "
        "assert_messages counts the messages with its text that the preceding click added, so a "
        "repeated click is checked with count 1 again. A field selector that matches no field or "
        "several answers with observedFields, the fields of the open form by name and title. The "
        "answer carries status, the observed messages, the error dialog and the "
        "exception text - what a static check cannot see, e.g. a method of the object module called "
        "on form data. eventLog.errors adds the errors the platform logged during the run with "
        "message, module and line, which the client only shows as an error window. scenarios plays "
        "several named scenarios in one start of the client, which takes most of a call: the form is "
        "opened again before each next one, and the answer has the result of each scenario apart, so "
        "one that fails does not hide the others. The scenarios of one call share one copy of the "
        "infobase: what one writes the next sees; a scenario that needs a clean copy goes to a call "
        "of its own. The configured infobase itself is never changed. Served by the wrapper; no EDT "
        "needed. webClient=true runs the form in the web client and adds webForm, the form after the last "
        "step as text for a model without vision: one line per visible item (name | kind | title | value | "
        "x,y wxh | flags, e.g. clipped for cut text, cut or offscreen for an item out of the window, "
        "current for the open page), the rows of form tables, the panel messages and the names of hidden "
        "items. The answer adds a screenshot as image content (with EDT_BRIDGE_PII set, personal data "
        "values are filtered and sensitive DOM regions are blurred on the screenshot); screenshot=false "
        "leaves the image out. cropToForm=true crops the screenshot to the active form area "
        "without client panels (and without empty Xvfb margins in the desktop client), keeping EDT_BRIDGE_PII "
        "masking and recalculating highlights bounds relative to the cropped image (default false). "
        "highlights draws non-shifting rectangular frames, optional numbered callouts and connector arrows "
        "around named items, item groups (items, with optional separateFrames=true), visible text of "
        "tabs/buttons/section switches (text) or table rows (row) on the web client screenshot (use "
        "autoNumber=true for sequential 1..N badges, calloutStyle=\"guide\", calloutArrow=\"curved\"/"
        "\"orthogonal\"/\"straight\", calloutPalette=\"distinct\", cropToItems to crop around elements "
        "with surrounding context) and returns matched bounds, numbers and missing items. "
        "collapseEmpty=true (or a threshold object) collapses "
        "tall empty vertical areas into a double wavy break line and recalculates highlight coordinates "
        "before drawing. In that mode use "
        "path and button, steps or scenarios for an external file (or path to a BSP external print form .epf "
        "with printForm={command?, objects?} and form=CommonForm.ПечатьДокументов to invoke Печать(...) in "
        "safe mode and open the standard BSP print form), or navigationLink (e1cib/data/, "
        "e1cib/list/, e1cib/app/, e1cib/command/, e1cib/navigationpoint/) with form (FQN) and steps or "
        "scenarios for configuration objects and forms. With webClient=true and scenarios, all named "
        "scenarios run in one Apache and browser start without a launcher wrapper (individual scenarios "
        "may override navigationLink, form, formTitle and screenshot and return their own status, reads, "
        "messages, webForm and screenshot). Pass extensions ([{name, path}]) to load and apply one or more "
        "built .cfe extensions into the fresh copy of the test infobase before starting the client (with "
        "safe mode and unsafe action protection disabled in the copy). To test a borrowed or added form of "
        "an extension, pass webClient=true, extensions=[{name, path}], navigationLink (e.g. "
        "e1cib/data/Catalog.Items?ref=00000000000000000000000000000000, e1cib/list/Catalog.Items, "
        "e1cib/app/DataProcessor.MyTool, or e1cib/app/CommonForm.Settings), form (e.g. "
        "Catalog.Items.Form.ItemForm or CommonForm.Settings) and steps or scenarios; "
        "extensions can also be combined with path (.epf/.erf). Pass interface (taxi or v85) to request Taxi "
        "or Version 8.5 instead of the configuration default. Pass screen (a desktop preset such as "
        "desktop/fhd 1920x1080, laptop/hd 1366x768, sxga 1280x1024, qhd/2k 2560x1440, uhd/4k 3840x2160, or "
        "any WxH string) and/or custom width and height (240..7680 x 240..4320 px, default 1280x900) to size "
        "the web client viewport or Xvfb display for desktop, tablet or mobile screens. "
        "To run a web scenario directly against an already published external stand instead of copying a "
        "local file infobase and starting Apache, pass webUrl together with explicit opt-in "
        "allowExternalStand=true (plus optional user, passwordEnv and navigationLink, with steps or "
        "scenarios); EDT_BRIDGE_PII masking, highlights and cropToForm apply in the same way. "
        "Pass inPlace=true ONLY when EDT_BRIDGE_TEST_INFOBASE already points to an isolated throwaway "
        "copy (e.g. a per-job work copy in CI) to skip copying 1Cv8.1CD and modify it directly without "
        "deleting it afterward (default false)."
    ),
    "descriptionRu": (
        "Запустить основную форму собранного .epf или .erf в свежей копии тестовой базы "
        "(EDT_BRIDGE_TEST_INFOBASE, платформа EDT_BRIDGE_TEST_PLATFORM) штатным тестовым клиентом "
        "платформы, на Linux с Xvfb. Либо нажать одну команду (button) и получить сообщения и ошибку, "
        "либо проиграть сценарий (steps: input, click, assert_messages, assert_field, assert_cell, "
        "assert_table, assert_table_size, read_form, read_table; после последнего действия нужна "
        "проверка или чтение). Шаг click принимает необязательные expect_error_dialog, expect_warning "
        "или expect_question ({text или contains, answer: Да/Нет/ОК/Отмена/произвольный заголовок "
        "кнопки или close для закрытия окна}; текст вопроса сверяется до выбора ответа, при "
        "несовпадении сценарий останавливается без нажатия). read_form возвращает в reads все видимые поля, таблицы формы и "
        "табличные документы формы; assert_table и read_table принимают и таблицу формы. "
        "assert_messages считает сообщения со своим текстом, которые добавило предыдущее нажатие, "
        "поэтому повторное нажатие снова проверяется с count 1. Селектор поля, не нашедший ровно "
        "одно поле, отвечает с observedFields: поля открытой формы с именем и заголовком. Ответ "
        "содержит статус, сообщения, окно ошибки и текст исключения - то, чего не видит статическая проверка, "
        "например вызов метода модуля объекта у данных формы. eventLog.errors добавляет ошибки, "
        "записанные платформой в журнал регистрации за время запуска, с текстом, модулем и строкой: "
        "клиент показывает их только окном ошибки. scenarios проигрывает несколько именованных "
        "сценариев за один старт клиента, который занимает большую часть вызова: перед каждым "
        "следующим форма открывается заново, а ответ несет итог каждого сценария отдельно, так что "
        "отказ одного не скрывает остальные. Сценарии одного вызова работают в одной копии базы: "
        "записанное одним видит следующий; сценарий, которому нужна чистая копия, запускается "
        "отдельным вызовом. Настроенная база не меняется. Обслуживает обвязка, EDT не нужна. "
        "webClient=true запускает форму в веб-клиенте и добавляет webForm - форму после последнего шага "
        "текстом для модели без зрения: строка на каждый видимый элемент (name | kind | title | value | "
        "x,y wxh | flags, например clipped для обрезанного текста, cut или offscreen для элемента за "
        "краем окна, current для открытой страницы), строки таблиц формы, сообщения панели и имена "
        "скрытых элементов. Ответ добавляет снимок экрана как изображение (при включенной EDT_BRIDGE_PII "
        "значения проходят фильтр, а поля с персональными данными на снимке размываются); screenshot=false "
        "убирает изображение. Параметр cropToForm=true обрезает снимок до области "
        "активной формы без панелей клиента (и без пустых полей Xvfb в тонком клиенте), сохраняя маскирование "
        "EDT_BRIDGE_PII и пересчитывая координаты highlights относительно обрезанного кадра (по умолчанию false). "
        "Параметр highlights в режиме веб-клиента рисует прямоугольные рамки вокруг указанных элементов, "
        "групп элементов (items, с опцией separateFrames=true), вкладок, кнопок или переключателей по "
        "видимому тексту (text) и строк таблиц (row), поддерживает нумерованные выноски (number или "
        "autoNumber=true), инструкторский стиль карточек (calloutStyle=\"guide\"), стрелки-выноски "
        "(calloutArrow: curved, orthogonal, straight), разноцветную палитру (calloutPalette=\"distinct\"), "
        "обрезку до отдельных элементов с окружением (cropToItems) и раскладку плашек "
        "с обходом наложений (labelPosition), возвращая координаты, номера и список ненайденных целей. "
        "Параметр collapseEmpty схлопывает высокие пустые вертикальные области двойной волнистой линией "
        "разрыва и пересчитывает координаты выносок до отрисовки. Для внешнего файла укажите path, form (FQN) и button, steps или "
        "scenarios; для внешней печатной формы БСП (.epf без собственной формы) передайте path, "
        "printForm={command?, objects?} (или true), form=CommonForm.ПечатьДокументов и steps или scenarios "
        "(запускает Печать(...) в безопасном режиме и открывает штатную ОбщаяФорма.ПечатьДокументов). "
        "Для объектов и форм конфигурации укажите webClient=true, navigationLink (e1cib/data/, "
        "e1cib/list/, e1cib/app/, e1cib/command/, e1cib/navigationpoint/), form (FQN) и steps или scenarios. "
        "При webClient=true и scenarios все именованные сценарии выполняются за один старт Apache и "
        "веб-клиента без обертки загрузчика (отдельный сценарий может переопределить navigationLink, form, "
        "formTitle и screenshot и вернуть собственные status, reads, messages, webForm и снимок). "
        "Параметр extensions ([{name, path}]) загружает и применяет одно или несколько собранных расширений "
        ".cfe в свежую копию тестовой базы перед запуском клиента (с отключенными в копии безопасным режимом "
        "и защитой от опасных действий). Чтобы проверить заимствованную или добавленную форму расширения, "
        "передайте webClient=true, extensions=[{name, path}], navigationLink (например, "
        "e1cib/data/Catalog.Items?ref=00000000000000000000000000000000, e1cib/list/Catalog.Items, "
        "e1cib/app/DataProcessor.MyTool или e1cib/app/CommonForm.Settings), form (например, "
        "Catalog.Items.Form.ItemForm или CommonForm.Settings) и steps или scenarios; параметр extensions "
        "также можно сочетать с path (.epf/.erf). "
        "Параметр interface (taxi или v85) запрашивает интерфейс Такси или Версия 8.5 вместо "
        "настройки конфигурации. Параметр screen (настольный профиль desktop/fhd 1920x1080, laptop/hd 1366x768, "
        "sxga 1280x1024, qhd/2k 2560x1440, uhd/4k 3840x2160 либо строка ШxВ) и произвольные width и height "
        "(240..7680 x 240..4320 пкс, по умолчанию 1280x900) задают размер области просмотра веб-клиента или "
        "экрана Xvfb для настольных, планшетных и мобильных разрешений. "
        "Для запуска веб-сценария на уже опубликованном внешнем стенде без копирования локальной файловой "
        "базы и запуска Apache передайте webUrl вместе с явным согласием allowExternalStand=true (и при "
        "необходимости user, passwordEnv и navigationLink со steps или scenarios); фильтрация "
        "EDT_BRIDGE_PII, highlights и cropToForm работают так же. "
        "Параметр inPlace=true используйте ТОЛЬКО если EDT_BRIDGE_TEST_INFOBASE уже указывает на "
        "изолированную одноразовую копию базы (например, рабочий каталог задачи в CI), чтобы не "
        "копировать 1Cv8.1CD и работать с базой напрямую без ее удаления после проверки (по умолчанию false)."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "path": {"type": "string",
                     "description": "Absolute path of the built .epf or .erf"},
            "printForm": {
                "description": (
                    "Run a BSP external print form (.epf with Вид=ПечатнаяФорма and exported "
                    "Печать(МассивОбъектов, КоллекцияПечатныхФорм, ОбъектыПечати, ПараметрыВывода)) in safe mode "
                    "and open the standard BSP CommonForm.ПечатьДокументов. Pass true (auto command and first "
                    "object from СведенияОВнешнейОбработке().Назначение) or an object {\"command\"?: \"<id>\", "
                    "\"objects\"?: [\"e1cib/data/<Kind>.<Name>?ref=<uuid>\"]} (pass objects=[] to test empty_base). "
                    "Requires path (.epf), form=CommonForm.ПечатьДокументов, and steps or scenarios."
                ),
            },
            "assignedCommand": {
                "description": (
                    "Run a BSP assigned external data processor / report command from СведенияОВнешнейОбработке().Команды "
                    "(ВызовКлиентскогоМетода, ОткрытиеФормы, or ВызовСерверногоМетода) with resolved object references "
                    "(ОбъектыНазначения). Pass true (first command + auto-picked object from Назначение) or "
                    "{\"command\"?: \"<id>\", \"objects\"?: [\"e1cib/data/<Kind>.<Name>?ref=<uuid>\"]}. "
                    "With path (.epf/.erf); form may name either the external object's form or the configuration form "
                    "opened by the command (e.g. Document.<Name>.Form.<FormName>)."
                ),
            },
            "formParameters": {
                "type": "object",
                "description": (
                    "Parameters passed to OpenForm() when opening an external .epf/.erf form (e.g. "
                    "{\"ОбъектыНазначения\": [\"e1cib/data/Document.Order?ref=...\"]}). Any string starting with "
                    "e1cib/data/ (including inside arrays or nested objects) is resolved to a live 1C reference."
                ),
            },
            "extensions": native_extensions.extension_schema(
                "Configuration extensions (.cfe from edt_build_extension) to load and apply into the fresh "
                "copy of the test infobase in this order before starting the client. Combine with "
                "webClient=true, navigationLink, form (FQN, e.g. Catalog.<Name>.Form.<FormName> or "
                "DataProcessor.<Name>.Form.<FormName>) and steps or scenarios to test a borrowed or added "
                "form of an extension, or with path (.epf/.erf) and form to test an external object against "
                "the extensions.",
                example="MyExtension",
            ),
            "webClient": {"type": "boolean",
                          "description": "Use the web client: the answer adds webForm (the form as text) and a "
                                         "screenshot (blurred when EDT_BRIDGE_PII is enabled). Pass button, steps "
                                         "or scenarios (with path or navigationLink)"},
            "webUrl": {"type": "string",
                       "description": "URL of an already published external 1C web client stand (http:// or "
                                      "https://, no embedded credentials). Requires allowExternalStand=true "
                                      "and steps or scenarios; skips local infobase copying and Apache"},
            "allowExternalStand": {"type": "boolean",
                                   "description": "Explicit opt-in required to connect to an external published "
                                                  "web stand via webUrl (default false)"},
            "inPlace": {"type": "boolean",
                        "description": "Use the configured test infobase directly without copying 1Cv8.1CD into a "
                                       "temporary directory (default false). Use ONLY for an already isolated "
                                       "throwaway copy of an infobase (e.g. a per-job CI copy): extensions are "
                                       "installed directly into it and the infobase is NOT deleted afterward"},
            "user": {"type": "string",
                     "description": "Optional user name for authentication on an external web stand (webUrl)"},
            "passwordEnv": {"type": "string",
                            "description": "Optional environment variable name holding the password for an "
                                           "external web stand (webUrl); the secret value is never returned"},
            "interface": {"type": "string", "enum": list(native_form.INTERFACE_FLAGS),
                          "description": "Client interface mode: taxi (\"Taxi\") or v85 (\"Version 8.5\"). "
                                         "Optional: omit to use EDT_BRIDGE_INTERFACE or the configuration default"},
            "screen": {"type": "string",
                       "description": "Display resolution or standard desktop preset: desktop/fhd (1920x1080), "
                                      "laptop/hd (1366x768), wxga (1280x800), sxga (1280x1024), wxga+ (1440x900), "
                                      "hd+ (1600x900), wuxga (1920x1200), qhd/2k (2560x1440), uhd/4k (3840x2160), "
                                      "or any \"WxH\" string (e.g. \"1280x768\" or \"390x844\"). Explicit width "
                                      "or height overrides that axis"},
            "width": {"type": "integer",
                      "minimum": native_form.MIN_DISPLAY_SIZE,
                      "maximum": native_form.MAX_DISPLAY_WIDTH,
                      "default": native_form.DISPLAY_WIDTH,
                      "description": "Custom web client viewport or Xvfb display width in pixels "
                                     f"({native_form.MIN_DISPLAY_SIZE}..{native_form.MAX_DISPLAY_WIDTH}, default "
                                     f"{native_form.DISPLAY_WIDTH}). Use arbitrary width and height for mobile "
                                     "phones, tablets and custom viewports"},
            "height": {"type": "integer",
                       "minimum": native_form.MIN_DISPLAY_SIZE,
                       "maximum": native_form.MAX_DISPLAY_HEIGHT,
                       "default": native_form.DISPLAY_HEIGHT,
                       "description": "Custom web client viewport or Xvfb display height in pixels "
                                      f"({native_form.MIN_DISPLAY_SIZE}..{native_form.MAX_DISPLAY_HEIGHT}, default "
                                      f"{native_form.DISPLAY_HEIGHT})"},
            "screenshot": {"type": "boolean",
                           "description": "With webClient: return the screenshot as an image (default true; "
                                          "blurred when EDT_BRIDGE_PII is enabled). Pass false for a model "
                                          "without vision"},
            "cropToForm": {"type": "boolean",
                           "description": "Crop the screenshot to the active form area without client chrome "
                                          "and Xvfb margins (default false). Keeps EDT_BRIDGE_PII masking and "
                                          "recalculates highlights coordinates relative to the cropped frame"},
            "cropToItems": form_highlights.crop_to_items_schema(allow_web_selectors=True),
            "highlights": form_highlights.schema(
                "With webClient=true and screenshot enabled: highlight form elements on the screenshot with "
                "non-shifting rectangular frames, optional numbered callouts and connector arrows. Each entry is "
                "an item name (\"ItemName\") or an object {\"item\"?: name, \"items\"?: [...], "
                "\"separateFrames\"?: false, \"text\"?: caption, \"row\"?: index|text, \"color\"?: \"#E53935\", "
                "\"label\"?: text, \"number\"?: 1, \"labelPosition\"?: \"auto\", \"arrow\"?: \"auto\", "
                "\"calloutOffset\"?: [dx, dy], \"padding\"?: 4}.",
                allow_web_selectors=True,
            ),
            "autoNumber": form_highlights.auto_number_schema(),
            "calloutStyle": form_highlights.callout_style_schema(),
            "calloutArrow": form_highlights.callout_arrow_schema(),
            "calloutPalette": form_highlights.callout_palette_schema(),
            "collapseEmpty": form_highlights.collapse_empty_schema(),
            "navigationLink": {"type": "string",
                               "description": "Internal e1cib/ navigation link in the test infobase: "
                                              "e1cib/data/<Kind>.<Name>?ref=<uuid> (use a real object ref from the "
                                              "infobase; an all-zero ref opens a new item only when supported by the "
                                              "object/form - otherwise use "
                                              "e1cib/command/<Kind>.<Name>.StandardCommand.Create; hyphenated UUIDs "
                                              "are normalized; register records use key=value query pairs), "
                                              "e1cib/list/<Kind>.<Name>, "
                                              "e1cib/app/<DataProcessor|Report|CommonForm|Constant>.<Name>, "
                                              "e1cib/command/<CommonCommand.<Name>|<Kind>.<Name>.Command.<Name>|"
                                              "<Kind>.<Name>.StandardCommand.Create>, "
                                              "or e1cib/navigationpoint/<Section> (RU/EN metadata kinds accepted). "
                                              "Pass with webClient=true, form (FQN, e.g. "
                                              "Catalog.<Name>.Form.<FormName>) and steps or scenarios"},
            "form": {"type": "string",
                     "description": "Required fully qualified managed form name (FQN; RU/EN kinds accepted): "
                                    "for path use ExternalDataProcessor.<Name>.Form.<FormName>, "
                                    "ExternalReport.<Name>.Form.<FormName>, ExternalReport.<Name>.Form, or "
                                    "CommonForm.ПечатьДокументов (with printForm for a BSP external print form .epf); "
                                    "for navigationLink use Catalog.<Name>.Form.<FormName>, "
                                    "Document.<Name>.Form.<FormName>, DataProcessor.<Name>.Form.<FormName>, "
                                    "Report.<Name>.Form, CommonForm.<FormName>, Constant.<Name>.Form, or "
                                    "register/chart/plan/journal/business-process/task form FQN"},
            "formTitle": {"type": "string",
                          "description": "Window title of the opened form. Optional: without it the form is "
                                         "found by its name when one form of that name is open. The window of "
                                         "an object form adds the object presentation to the form title, e.g. "
                                         "\"Check: Products\" for a form titled \"Check\", so pass a pattern such as "
                                         "\"Check*\". * (any run of characters) and ? (one character) are wildcards, "
                                         "e.g. \"Order 7 dated *\" for a title that carries a date"},
            "button": {"type": "string",
                       "description": "Caption of the command to press. Pass one of button, steps and "
                                      "scenarios"},
            "expectMessage": {"type": "string",
                              "description": "Optional message text the button must produce"},
            "steps": {"type": "array", "items": native_scenario.flat_step_schema(),
                      "description": "Scenario steps. Each step is an object with action and the keys of its kind, "
                                     "e.g. " + native_scenario.EXAMPLE + ". A refused step is "
                                     "named with its unexpected and missing keys. In webClient responses webForm is "
                                     "an object {title, items, tables, spreadsheets} (not a string)."},
            "scenarios": {"type": "array", "minItems": 1, "maxItems": native_scenario.MAX_SCENARIOS,
                          "items": {"type": "object",
                                    "properties": {"name": {"type": "string",
                                                            "description": "Unique name of the scenario"},
                                                   "steps": {"type": "array", "items": native_scenario.flat_step_schema(),
                                                             "description": "Its steps, of the same kinds "
                                                                            "as in steps"},
                                                   "navigationLink": {"type": "string",
                                                                      "description": "Optional e1cib/ link override "
                                                                                     "for this scenario (webClient "
                                                                                     "without path)"},
                                                   "form": {"type": "string",
                                                            "description": "Optional form FQN override for this "
                                                                           "scenario (webClient without path)"},
                                                   "formTitle": {"type": "string",
                                                                 "description": "Optional window title override for "
                                                                                "this scenario (webClient without path)"},
                                                   "screenshot": {"type": "boolean",
                                                                  "description": "Optional per-scenario screenshot "
                                                                                 "toggle (webClient without path)"},
                                                   "printForm": {"description": "Optional per-scenario printForm "
                                                                                "override ({command?, objects?} or true) "
                                                                                "when testing a BSP external print form .epf"},
                                                   "assignedCommand": {"description": "Optional per-scenario assignedCommand "
                                                                                      "override ({command?, objects?} or true) "
                                                                                      "when testing a BSP assignable command "
                                                                                      "external data processor .epf"}},
                                    "required": ["name", "steps"], "additionalProperties": False},
                          "description": "Named scenarios played one after another in one start of the "
                                         "client, the form opened again before each next one, e.g. "
                                         '[{"name": "Empty period", "steps": [...]}, '
                                         '{"name": "Two companies", "steps": [...]}]. Works with path '
                                         "(.epf/.erf) or with webClient=true and navigationLink (shared "
                                         "and/or per-scenario navigationLink and form, with optional "
                                         "extensions; between navigation scenarios the client closes left "
                                         "windows and opens the next link via Shift+F11, including consecutive "
                                         "records on the same form FQN). They share one copy of the infobase. "
                                         "The answer has scenarios[] with the result of each (status, reads, "
                                         "messages, and webForm/screenshot in webClient navigation mode) and summary"},
            "timeoutSeconds": {"type": "integer",
                               "description": "Whole run limit, 60-900 seconds (default 300)"},
            "details": {"type": "boolean",
                        "description": "Add the diagnostics of the run: the seconds of each stage, the client "
                                       "environment, the platform logs and the echo of the scenario. Without it "
                                       "they come only when the run did not reach a verdict (default false)"},
            "async": {"type": "boolean", "description": jobs.ASYNC_DESCRIPTION},
        },
        "required": ["form"],
    },
    # The tool sets that carry it (EDT_BRIDGE_TOOLSET): the jobs that build an .epf, .erf or .cfe.
    "toolsets": ["processor", "report", "extension"],
}


#: The statuses of a run that reached its verdict: the form ran, and the solution passed or did not.
#: Any other status is the run's own failure, and its answer keeps the diagnostics.
VERDICTS = frozenset({"scenario_completed", "command_completed"}) | native_reports.FAILURES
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
    "observedForms", "observedTitles", "defaultForm", "piiFilter", "clientType",
    "externalStand", "webUrl", "display", "interfaceRequested", "loadedExtensions",
    "highlights", "screenshotMasked", "screenshotWithheld",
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


def _refusal(status: str, message: str) -> dict:
    return {"ok": False, "status": status, "error": message}


def _collect_visible_controls(report: dict, interaction: dict | None) -> list[tuple[str, str]]:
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


def _find_similar_controls(target: str, controls: list[tuple[str, str]]) -> list[str]:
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


def _extract_failure_diagnostics(report: dict, steps: list | None = None) -> dict:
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
            for key in ("field", "button", "button_name", "expect_warning", "expect_error_dialog"):
                if key in step_spec and step_spec[key] is not None:
                    failed_step[key] = step_spec[key]
        elif interaction:
            for key in ("field", "button", "button_name"):
                if key in interaction and interaction[key] is not None:
                    failed_step[key] = interaction[key]
        diag["failedStep"] = failed_step

    # 2. Dialog / warning diagnostics (unexpected_dialog, expect_warning, expect_question, expect_error_dialog).
    dialog = report.get("dialog") if isinstance(report.get("dialog"), dict) else None
    if dialog is None and interaction and isinstance(interaction.get("dialog"), dict):
        dialog = interaction["dialog"]
    question_dialog = report.get("questionDialog")
    if question_dialog is None and interaction and "questionDialog" in interaction:
        question_dialog = interaction["questionDialog"]

    if dialog is not None:
        diag["actualDialog"] = dialog
        dtext = dialog.get("text") or dialog.get("title")
        if isinstance(dtext, str) and dtext:
            diag["dialogText"] = dtext
            if "warning" in str(dialog.get("kind") or "").lower():
                diag["warningText"] = dtext
    elif question_dialog is not None:
        if isinstance(question_dialog, dict):
            diag["actualDialog"] = question_dialog
            qtext = question_dialog.get("text") or question_dialog.get("title")
            if isinstance(qtext, str) and qtext:
                diag["dialogText"] = qtext
        elif isinstance(question_dialog, str) and question_dialog:
            diag["dialogText"] = question_dialog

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
            diag["error"] = (
                f"Step {a_step} ({a_act}) failed: expected {failed_assertion.get('expected')!r}, "
                f"actual {failed_assertion.get('actual')!r}"
            )
        elif isinstance(report.get("scenarios"), list):
            failed_scen = next((s for s in report["scenarios"] if isinstance(s, dict) and not s.get("ok")), None)
            if failed_scen:
                scen_err = failed_scen.get("error") or failed_scen.get("status")
                if scen_err:
                    diag["error"] = f"Scenario {failed_scen.get('name')!r} failed: {scen_err}"
                if isinstance(failed_scen.get("hint"), str) and failed_scen["hint"].strip():
                    diag.setdefault("hint", failed_scen["hint"].strip())
                scen_dlg = failed_scen.get("dialog")
                if isinstance(scen_dlg, dict):
                    diag.setdefault("actualDialog", scen_dlg)
                    sd_text = scen_dlg.get("text") or scen_dlg.get("title")
                    if isinstance(sd_text, str) and sd_text.strip():
                        diag.setdefault("dialogText", sd_text.strip())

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
    )
    if looks_like_lookup_failure and status not in ("assertion_failed", "unexpected_dialog", "command_error"):
        controls = _collect_visible_controls(report, interaction)
        if controls:
            if isinstance(target_name, str) and target_name.strip():
                similar = _find_similar_controls(target_name, controls)
                if similar:
                    diag["similarFields"] = similar
            diag["visibleFields"] = [name for name, _ in controls[:_MAX_VISIBLE_FIELDS]]

    # 3c. Progress diagnostics on timeout/interrupted runs (from manager-progress.json).
    last_inter = report.get("lastInteraction")
    if isinstance(last_inter, dict) and status in ("timeout", "driver_failed", "client_exited"):
        obs = last_inter.get("observations")
        completed_n = len(obs) if isinstance(obs, list) else 0
        diag["completedSteps"] = completed_n
        src_steps = steps if isinstance(steps, list) else (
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


def _promote_web_messages(target: dict) -> None:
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


def _order_dict_keys(payload: dict, *, leading: tuple[str, ...] = (), extra_trailing: tuple[str, ...] = ()) -> dict:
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


def _order_report_keys(payload: dict) -> dict:
    """Return a copy of `payload` with diagnostic keys first and large trees/reads/logs last."""
    ordered = _order_dict_keys(payload)
    if isinstance(ordered.get("scenarios"), list):
        ordered["scenarios"] = [
            _order_dict_keys(item, leading=("name",), extra_trailing=("observations",))
            if isinstance(item, dict) else item
            for item in ordered["scenarios"]
        ]
    if isinstance(ordered.get("phases"), list):
        ordered["phases"] = [
            _order_dict_keys(item, leading=("name", "phase"), extra_trailing=("observations",))
            if isinstance(item, dict) else item
            for item in ordered["phases"]
        ]
    return ordered


def answer(report: dict, details: bool = False, *, steps: list | None = None) -> dict:
    """The answer of the tool. A run that reached its verdict answers with the verdict, the assertions, the
    reads, the messages, the window and the errors the platform logged; the stages, the client environment,
    the logs and the echo of the scenario come with details or when the run itself failed.

    Diagnostic fields (ok, status, stage, error, failedStep, actualDialog/dialogText/warningText,
    messages/notifications/answeredWindows, similarFields/visibleFields) always precede large payloads
    (observedFields, reads, scenarios, webForm, logs, screenshotData).
    """
    diag = _extract_failure_diagnostics(report, steps=steps)
    if details or report.get("status") not in VERDICTS:
        merged = dict(report)
        if isinstance(merged.get("scenarios"), list):
            merged["scenarios"] = [dict(item) if isinstance(item, dict) else item for item in merged["scenarios"]]
        _promote_web_messages(merged)
        for key, value in diag.items():
            if key in ("error", "eventLogErrors"):
                merged[key] = value
            else:
                merged.setdefault(key, value)
        return _order_report_keys(merged)
    short = {key: report[key] for key in _ANSWER_KEYS if key in report}
    if isinstance(short.get("scenarios"), list):
        short["scenarios"] = [dict(item) if isinstance(item, dict) else item for item in short["scenarios"]]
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
            # A button check: the messages the click left on the panel.
            short["messages"] = interaction["messages"]
        if "notifications" not in short and isinstance(interaction.get("notifications"), list):
            notifs = native_web.deduplicate_notifications(interaction["notifications"])
            if notifs:
                short["notifications"] = notifs
        if not report.get("ok"):
            # What the client said: the exception of a failed command, the observations up to a failed step.
            kept = {key: value for key, value in interaction.items()
                    if key not in ("observedForm", "observedTitle", "timingMarks", "scenarios")}
            if kept:
                short["interaction"] = kept
    _promote_web_messages(short)
    log = report.get("eventLog")
    if isinstance(log, dict) and (log.get("errors") or log.get("read") is False):
        short["eventLog"] = log
    short["omitted"] = "the stages, the client environment and the logs: pass details=true"
    return _order_report_keys(short)


def run_tool(arguments: dict, *, runner=native_form.run, environ=os.environ, on_stage=None) -> dict:
    """Validate the call, copy the test infobase (or connect to webUrl) and run the check."""
    raw_web_url = arguments.get("webUrl")
    raw_allow_external = arguments.get("allowExternalStand")
    if raw_allow_external is not None and not isinstance(raw_allow_external, bool):
        return _refusal("invalid_input", "allowExternalStand must be a boolean")
    allow_external = raw_allow_external is True
    raw_in_place = arguments.get("inPlace")
    if raw_in_place is not None and not isinstance(raw_in_place, bool):
        return _refusal("invalid_input", "inPlace must be a boolean")
    in_place = raw_in_place is True
    external_stand = raw_web_url is not None
    raw_user = arguments.get("user")
    raw_password_env = arguments.get("passwordEnv")

    source = None
    platform = None
    web_url = None
    if external_stand:
        if not allow_external:
            return _refusal(
                "invalid_input",
                "webUrl requires explicit opt-in allowExternalStand=true to connect to an external web stand",
            )
        try:
            web_url = native_web.validate_external_url(raw_web_url)
        except ValueError as error:
            return _refusal("invalid_input", str(error))
        if arguments.get("webClient") is False:
            return _refusal("invalid_input", "webUrl requires the web client (do not pass webClient=false)")
        if arguments.get("path") is not None:
            return _refusal("invalid_input", "path cannot be combined with webUrl")
        if arguments.get("printForm") is not None:
            return _refusal("invalid_input", "printForm cannot be combined with webUrl")
        if arguments.get("extensions") is not None:
            return _refusal("invalid_input", "extensions cannot be combined with webUrl")
        if in_place:
            return _refusal("invalid_input", "inPlace cannot be combined with webUrl")
        if raw_user is not None and (not isinstance(raw_user, str) or not raw_user.strip()):
            return _refusal("invalid_input", "user must be a nonempty string")
        if raw_password_env is not None:
            if not isinstance(raw_password_env, str) or not raw_password_env.strip():
                return _refusal("invalid_input", "passwordEnv must be an environment variable name")
            if raw_password_env.strip() not in environ:
                return _refusal(
                    "not_configured",
                    f"environment variable {raw_password_env.strip()} (from passwordEnv) is not set",
                )
    else:
        if allow_external:
            return _refusal("invalid_input", "allowExternalStand requires webUrl")
        if raw_password_env is not None:
            return _refusal("invalid_input", "passwordEnv requires webUrl")
        if raw_user is not None:
            return _refusal("invalid_input", "user is only supported with webUrl (local mode uses EDT_BRIDGE_TEST_USER)")
        infobase, platform = environ.get(ENV_INFOBASE), environ.get(ENV_PLATFORM)
        if not infobase or not platform:
            return _refusal("not_configured", f"{ENV_INFOBASE} and {ENV_PLATFORM} must name the test "
                            "infobase directory and the platform bin directory of this host")
        source = Path(infobase)
        if not (source / DATA_FILE).is_file():
            return _refusal("not_configured", f"{ENV_INFOBASE} points to {source}, which has no {DATA_FILE}")

    raw_path = arguments.get("path")
    has_path = raw_path is not None
    path = Path(str(raw_path or ""))
    web_client = True if external_stand else (arguments.get("webClient") is True)
    interface = arguments.get("interface")
    if interface is None:
        env_interface = (environ.get(ENV_INTERFACE) or "").strip()
        if env_interface:
            try:
                interface = native_form.validate_interface(env_interface.lower())
            except ValueError as error:
                return _refusal("not_configured", f"{ENV_INTERFACE}: {error}")
    else:
        try:
            native_form.validate_interface(interface)
        except ValueError as error:
            return _refusal("invalid_input", str(error))
    raw_width, raw_height, raw_screen = (
        arguments.get("width"), arguments.get("height"), arguments.get("screen"),
    )
    try:
        disp_w, disp_h, disp_screen = native_form.resolve_display_size(raw_width, raw_height, raw_screen)
    except ValueError as error:
        return _refusal("invalid_input", str(error))
    navigation_link = arguments.get("navigationLink")
    suffix = path.suffix.lower() if has_path else ""
    button, steps, scenarios = arguments.get("button"), arguments.get("steps"), arguments.get("scenarios")
    if external_stand and button is not None:
        return _refusal("invalid_input", "webUrl requires steps or scenarios (button is not supported)")
    navigation_mode = (
        external_stand
        or navigation_link is not None
        or (not has_path and web_client and scenarios is not None)
    )
    if navigation_link is not None:
        if (not web_client or has_path or not isinstance(navigation_link, str)
                or (steps is None and scenarios is None)):
            return _refusal(
                "invalid_input",
                "navigationLink requires webClient=true, form (e.g. Catalog.<Name>.Form.<FormName>), "
                "and steps or scenarios (without path).",
            )
    elif not navigation_mode:
        if suffix not in (".epf", ".erf") or not path.is_file():
            return _refusal("invalid_input", "path must name an existing .epf or .erf file")
    if sum(value is not None for value in (button, steps, scenarios)) != 1:
        return _refusal("invalid_input", "pass one of button, steps and scenarios")
    raw_print_form = arguments.get("printForm")
    scenario_has_print_form = isinstance(scenarios, list) and any(
        isinstance(item, dict) and "printForm" in item for item in scenarios
    )
    has_print_form = raw_print_form is not None or scenario_has_print_form
    raw_assigned_cmd = arguments.get("assignedCommand")
    scenario_has_assigned_cmd = isinstance(scenarios, list) and any(
        isinstance(item, dict) and "assignedCommand" in item for item in scenarios
    )
    has_assigned_cmd = raw_assigned_cmd is not None or scenario_has_assigned_cmd
    raw_form_params = arguments.get("formParameters")
    if has_print_form and has_assigned_cmd:
        return _refusal("invalid_input", "printForm and assignedCommand cannot be combined")
    if has_print_form:
        if not has_path or suffix != ".epf":
            return _refusal("invalid_input", "printForm requires path to an existing .epf file")
        if button is not None:
            return _refusal("invalid_input", "printForm requires steps or scenarios (button is not supported)")
    if has_assigned_cmd:
        if not has_path or suffix not in (".epf", ".erf"):
            return _refusal("invalid_input", "assignedCommand requires path to an existing .epf or .erf file")
        if button is not None:
            return _refusal("invalid_input", "assignedCommand requires steps or scenarios (button is not supported)")
    if raw_form_params is not None and (not has_path or suffix not in (".epf", ".erf")):
        return _refusal("invalid_input", "formParameters requires path to an existing .epf or .erf file")
    try:
        normalized_print_form = native_form.normalize_print_form_spec(raw_print_form)
        normalized_assigned_cmd = native_form.normalize_assigned_command_spec(raw_assigned_cmd)
        native_form.normalize_form_parameters(raw_form_params)
    except ValueError as error:
        return _refusal("invalid_input", str(error))
    raw_form = arguments.get("form")
    if has_print_form and (raw_form is None or (isinstance(raw_form, str) and not raw_form.strip())):
        raw_form = native_form.PRINT_FORM_CANONICAL_FQN
    try:
        native_form.validate_form_fqn(
            raw_form,
            external_suffix=suffix if has_path else None,
            print_form=has_print_form,
            assigned_command=has_assigned_cmd,
        )
    except ValueError as error:
        return _refusal("invalid_input", str(error))
    form_fqn = raw_form.strip() if isinstance(raw_form, str) and raw_form.strip() else None
    if navigation_link is not None:
        try:
            navigation_link = native_form._validate_navigation_link(navigation_link, form_fqn)
        except native_form._CheckError as error:
            return _refusal("invalid_input", str(error))
    if steps is not None and not isinstance(steps, list):
        return _refusal("invalid_input", "steps must be a list of step objects")
    content = None
    if steps is not None or scenarios is not None:
        content = {"version": 1, "steps": steps} if steps is not None else {"version": 1, "scenarios": scenarios}
        try:
            # The steps are checked before the copy of the infobase and the start of the client: a refused
            # step costs a call, not a minute.
            native_scenario.validate(content)
        except native_scenario.ScenarioError as error:
            return _refusal("invalid_input", str(error))
    if scenarios is not None:
        if has_path:
            for item in scenarios:
                for forbidden in ("navigationLink", "form", "formTitle"):
                    if forbidden in item:
                        return _refusal(
                            "invalid_input",
                            f"Scenario {item['name']!r}: {forbidden} is only supported with webClient=true "
                            "and navigationLink (without path).",
                        )
            if has_print_form:
                try:
                    native_form.resolve_print_form_scenarios(normalized_print_form, scenarios)
                except ValueError as error:
                    return _refusal("invalid_input", str(error))
            if has_assigned_cmd:
                try:
                    native_form.resolve_assigned_command_scenarios(normalized_assigned_cmd, scenarios)
                except ValueError as error:
                    return _refusal("invalid_input", str(error))
        else:
            for item in scenarios:
                if "printForm" in item:
                    return _refusal(
                        "invalid_input",
                        f"Scenario {item['name']!r}: printForm is only supported with path to a .epf file.",
                    )
            check_ns = argparse.Namespace(
                form=form_fqn,
                navigation_link=navigation_link,
                form_title=None if arguments.get("formTitle") is None else str(arguments["formTitle"]),
            )
            try:
                resolved_scenarios = native_form._prepare_web_navigation_scenarios(
                    check_ns, scenarios, require_navigation_link=not external_stand,
                )
            except native_form._CheckError as error:
                return _refusal("invalid_input", str(error))
            content = {"version": 1, "scenarios": resolved_scenarios}
            if navigation_link is None:
                navigation_link = resolved_scenarios[0].get("navigationLink")
    try:
        timeout = int(arguments.get("timeoutSeconds") or 300)
    except (TypeError, ValueError):
        return _refusal("invalid_input", "timeoutSeconds must be an integer")
    if not 60 <= timeout <= 900:
        return _refusal("invalid_input", "timeoutSeconds must be between 60 and 900")
    try:
        extension_specs = native_extensions.parse_extension_arguments(
            arguments.get("extensions"), required=False, is_regular_file=native_form._is_regular_file)
    except ValueError as error:
        return _refusal("invalid_input", str(error))
    raw_screenshot = arguments.get("screenshot")
    if raw_screenshot is not None and not isinstance(raw_screenshot, bool):
        return _refusal("invalid_input", "screenshot must be a boolean")
    raw_crop = arguments.get("cropToForm")
    if raw_crop is not None and not isinstance(raw_crop, bool):
        return _refusal("invalid_input", "cropToForm must be a boolean")
    crop_to_form = raw_crop is True
    if crop_to_form and raw_screenshot is False:
        return _refusal("invalid_input", "cropToForm requires screenshot (do not pass screenshot=false)")
    try:
        callout_style = form_highlights.normalize_callout_style(arguments.get("calloutStyle"))
        callout_arrow = form_highlights.normalize_callout_arrow(arguments.get("calloutArrow"))
        callout_palette = form_highlights.normalize_callout_palette(arguments.get("calloutPalette"))
        highlight_specs = form_highlights.normalize(
            arguments.get("highlights"),
            allow_web_selectors=True,
            palette=callout_palette,
        )
        auto_number = form_highlights.normalize_auto_number(arguments.get("autoNumber"))
        crop_to_items = form_highlights.normalize_crop_to_items(
            arguments.get("cropToItems"), allow_web_selectors=True
        )
        collapse_empty = form_highlights.normalize_collapse_empty(arguments.get("collapseEmpty"))
    except form_highlights.HighlightError as error:
        return _refusal("invalid_input", str(error))
    if crop_to_items is not None:
        if not web_client:
            return _refusal("invalid_input", "cropToItems requires webClient=true")
        if raw_screenshot is False:
            return _refusal("invalid_input", "cropToItems requires screenshot (do not pass screenshot=false)")
        if crop_to_items["items"] is None and not highlight_specs:
            return _refusal("invalid_input", "cropToItems=true requires highlights (or pass an explicit item list)")
    if highlight_specs is not None:
        if not web_client:
            return _refusal("invalid_input", "highlights requires webClient=true")
        if raw_screenshot is False:
            return _refusal("invalid_input", "highlights requires screenshot (do not pass screenshot=false)")
    if auto_number:
        if not web_client:
            return _refusal("invalid_input", "autoNumber requires webClient=true")
        if raw_screenshot is False:
            return _refusal("invalid_input", "autoNumber requires screenshot (do not pass screenshot=false)")
    if callout_style != "compact" or callout_arrow != "auto" or callout_palette != "single":
        if not web_client:
            return _refusal("invalid_input", "calloutStyle, calloutArrow and calloutPalette require webClient=true")
        if raw_screenshot is False:
            return _refusal("invalid_input", "calloutStyle, calloutArrow and calloutPalette require screenshot (do not pass screenshot=false)")
    if collapse_empty is not None and raw_screenshot is False:
        return _refusal("invalid_input", "collapseEmpty requires screenshot (do not pass screenshot=false)")
    with tempfile.TemporaryDirectory(prefix="edt-bridge-form-run-") as temporary:
        root = Path(temporary)
        copy = root / "infobase"
        copy_seconds = 0.0
        if not external_stand and not in_place:
            if on_stage is not None:
                on_stage("infobaseCopy")
            copy_started = time.monotonic()
            if not web_client:
                copy.mkdir()
                fast_copyfile(source / DATA_FILE, copy / DATA_FILE)
            copy_seconds = time.monotonic() - copy_started
        scenario = None
        if content is not None:
            scenario = root / "scenario.json"
            # The scenario check of the native run requires the format version.
            scenario.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8", newline="")
        args = argparse.Namespace(
            platform_bin=None if external_stand else Path(platform),
            test_infobase=None if external_stand else (source if (web_client or in_place) else copy),
            scope="application" if not has_path else "fixture",
            epf=path if suffix == ".epf" else None, erf=path if suffix == ".erf" else None,
            print_form=raw_print_form,
            assigned_command=raw_assigned_cmd,
            form_parameters=raw_form_params,
            web_client=web_client,
            web_url=web_url,
            allow_external_stand=external_stand,
            in_place=in_place,
            password_env=None if raw_password_env is None else raw_password_env.strip(),
            _environ=environ,
            interface=interface,
            screen=raw_screen, width=raw_width, height=raw_height,
            _display_size=(disp_w, disp_h), _display_screen=disp_screen,
            navigation_link=navigation_link,
            form=form_fqn,
            form_title=None if arguments.get("formTitle") is None else str(arguments["formTitle"]),
            button=button, scenario=scenario,
            expect_message=arguments.get("expectMessage"),
            user=raw_user.strip() if external_stand and isinstance(raw_user, str) else environ.get(ENV_USER),
            extension=extension_specs, _infobase_is_copy=(not web_client) or in_place,
            output_dir=root / "output", timeout=timeout, _on_stage=on_stage,
            web_screenshot=arguments.get("screenshot") is not False,
            web_highlights=highlight_specs,
            web_auto_number=auto_number,
            web_callout_style=callout_style,
            web_callout_arrow=callout_arrow,
            web_callout_palette=callout_palette,
            crop_to_form=crop_to_form,
            crop_to_items=crop_to_items,
            collapse_empty=collapse_empty)
        run_started = datetime.datetime.now()
        report = runner(args)
        if not report.get("ok") and "eventLog" not in report and not external_stand:
            for cand_ib in (
                Path(report["testInfobase"]) if isinstance(report.get("testInfobase"), str) else None,
                copy if (not web_client and not in_place) else None,
            ):
                if cand_ib is not None and (cand_ib / "1Cv8Log").is_dir():
                    report["eventLog"] = native_form._read_event_log(cand_ib, run_started)
                    native_form._apply_event_log_diagnostics(report)
                    flt = pii.Filter.from_env(environ)
                    if flt.active:
                        report = pii.mask(report, flt)
                    break
        pii_active = bool(report.get("piiFilter")) or (
            str(environ.get(pii.ENV_MODE) or "").strip().lower() not in ("", "off")
        )
        output_root = args.output_dir.resolve()

        allow_client_shot = web_client or (raw_screenshot is True)

        def _attach_screenshot_data(target_dict, allow_shot):
            if (allow_client_shot and allow_shot and not target_dict.get("screenshotWithheld")
                    and (not pii_active or target_dict.get("screenshotMasked") is True)
                    and isinstance(target_dict.get("screenshot"), str)):
                screenshot = Path(target_dict["screenshot"]).resolve()
                if screenshot.is_relative_to(output_root):
                    try:
                        target_dict["screenshotData"] = base64.b64encode(screenshot.read_bytes()).decode("ascii")
                    except OSError:
                        target_dict["screenshotWithheld"] = True

        _attach_screenshot_data(report, arguments.get("screenshot") is not False)
        if web_client and isinstance(report.get("scenarios"), list):
            input_by_name = {
                item["name"]: item for item in (content or {}).get("scenarios", [])
                if isinstance(item, dict) and isinstance(item.get("name"), str)
            }
            for entry in report["scenarios"]:
                if isinstance(entry, dict):
                    src_item = input_by_name.get(entry.get("name"), {})
                    allow_item_shot = src_item.get("screenshot", arguments.get("screenshot") is not False)
                    _attach_screenshot_data(entry, allow_item_shot)
                    entry.pop("screenshot", None)
        if web_client:
            for phase in report.get("phases", []):
                phase.pop("screenshot", None)
            if report.get("ok") and report.get("webFormError") and "screenshotData" not in report:
                report.update(ok=False, status="form_text_failed", error=report["webFormError"])
    # The paths point into the copy that is gone now; the caller has no use for them.
    for key in ("testInfobase", "outputDir", "reports"):
        report.pop(key, None)
    # The screenshot lay in the output of the run, which is gone with the copy as well.
    report.pop("screenshot", None)
    timings = report.get("timings")
    if not web_client and not in_place and isinstance(timings, dict) and isinstance(timings.get("stages"), dict):
        # The copy of a large infobase is part of the run the caller waits for.
        timings["stages"] = {"infobaseCopy": round(copy_seconds, 2), **timings["stages"]}
        timings["totalSeconds"] = round(timings.get("totalSeconds", 0) + copy_seconds, 2)
    return answer(report, arguments.get("details") is True, steps=arguments.get("steps"))
