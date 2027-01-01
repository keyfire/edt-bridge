"""Language of the wrapper's --help text: the catalog and the lookup.

The wrapper is small, so every help string lives right here in MESSAGES rather than in
per-module catalogs. A key is `<command>.<flag>`; the values carry every language of LANGS.

The language is chosen by: env EDT_BRIDGE_LANG > system locale > ru. There is no --lang
flag: argparse would learn it only when it parses, which is too late to pick the help
language, and the wrapper's own flag set is deliberately minimal.

What the tools themselves say to an agent stays English - that is the plugin's protocol
surface, not text a person reads. Localized here is only what a person sees in a shell.
"""

from __future__ import annotations

import argparse as _argparse
import locale as _locale
import os

LANGS = ("ru", "en")
DEFAULT_LANG = "ru"
ENV_LANG = "EDT_BRIDGE_LANG"

MESSAGES = {
    "group.positional": {
        "ru": "аргументы",
        "en": "positional arguments",
    },
    "group.options": {
        "ru": "параметры",
        "en": "options",
    },
    "help": {
        "ru": "показать эту справку и выйти",
        "en": "show this help message and exit",
    },
    "version": {
        "ru": "показать версию и выйти",
        "en": "show the version and exit",
    },
    # -- the no-command server (server.py) --
    "test-form.description": {
        "ru": "В изолированном Linux проверить форму EPF, ERF или объекта конфигурации в явно выбранной файловой тестовой базе.",
        "en": "Check an EPF, ERF or configuration object form in an explicitly selected file test infobase on isolated Linux.",
    },
    "test-form.platform-bin": {
        "ru": "каталог платформы с исполняемыми файлами 1cv8 и ibcmd",
        "en": "platform directory containing the 1cv8 and ibcmd executables",
    },
    "test-form.test-infobase": {
        "ru": "каталог выделенной файловой тестовой базы с файлом 1Cv8.1CD",
        "en": "dedicated file test infobase directory containing 1Cv8.1CD",
    },
    "test-form.scope": {
        "ru": "область проверки: пустая база (empty), контрольная конфигурация (fixture) или прикладное окружение (application)",
        "en": "declared test scope: empty infobase, fixture configuration, or application environment",
    },
    "test-form.epf": {
        "ru": "файл проверяемой внешней обработки",
        "en": "external data processor file to check",
    },
    "test-form.print-form": {
        "ru": "запустить внешнюю печатную форму БСП (Вид=ПечатнаяФорма) через Печать(...) и ОбщаяФорма.ПечатьДокументов: true либо JSON {\"command\"?: \"...\", \"objects\"?: [\"e1cib/data/...\"]}",
        "en": "run a BSP external print form (.epf, Вид=ПечатнаяФорма) via Печать(...) and CommonForm.ПечатьДокументов: true or JSON {\"command\"?: \"...\", \"objects\"?: [\"e1cib/data/...\"]}",
    },
    "test-form.assigned-command": {
        "ru": "запустить назначаемую команду БСП из СведенияОВнешнейОбработке().Команды с объектами назначения: true либо JSON {\"command\"?: \"...\", \"objects\"?: [\"e1cib/data/...\"]}",
        "en": "run a BSP assigned external object command from СведенияОВнешнейОбработке().Команды: true or JSON {\"command\"?: \"...\", \"objects\"?: [\"e1cib/data/...\"]}",
    },
    "test-form.form-parameters": {
        "ru": "JSON-объект параметров для ОткрытьФорму (строки e1cib/data/... преобразуются в ссылки 1С)",
        "en": "JSON object of OpenForm parameters (e1cib/data/... strings are resolved to 1C references)",
    },
    "test-form.erf": {
        "ru": "файл проверяемого внешнего отчета",
        "en": "external report file to check",
    },
    "test-form.navigation-link": {
        "ru": "внутренняя навигационная ссылка e1cib/ (e1cib/data/, e1cib/list/, e1cib/app/, e1cib/command/, e1cib/navigationpoint/) в тестовой базе",
        "en": "internal e1cib/ navigation link (e1cib/data/, e1cib/list/, e1cib/app/, e1cib/command/, e1cib/navigationpoint/) in the test infobase",
    },
    "test-form.scenario": {
        "ru": "файл JSON со сценарием ввода, команд и проверок наблюдаемого результата",
        "en": "JSON scenario containing inputs, commands and assertions of observed results",
    },
    "test-form.form": {
        "ru": "полное имя управляемой формы (FQN), например Catalog.Items.Form.ItemForm, DataProcessor.Tool.Form.Form, CommonForm.Settings или ExternalReport.Sales.Form",
        "en": "fully qualified managed form name (FQN), e.g. Catalog.Items.Form.ItemForm, DataProcessor.Tool.Form.Form, CommonForm.Settings or ExternalReport.Sales.Form",
    },
    "test-form.form-title": {
        "ru": "заголовок окна формы в клиенте; * и ? – знаки подстановки. Окно формы объекта дописывает к "
              "заголовку представление объекта, поэтому передавать шаблон вида \"Заголовок*\". Без флага форма "
              "ищется по имени из --form",
        "en": "window title of the form in the client; * and ? are wildcards. The window of an object form "
              "adds the object presentation to the title, so pass a pattern such as \"Title*\". Without it the "
              "form is found by its --form name",
    },
    "test-form.button": {
        "ru": "устаревший сокращенный вариант: точный заголовок кнопки (преобразуется в сценарий steps с click)",
        "en": "deprecated shorthand: exact title of the button to press (desugared into a steps scenario with click)",
    },
    "test-form.expect-message": {
        "ru": "устаревший параметр для --button: точное новое сообщение (преобразуется в шаг assert_messages)",
        "en": "deprecated companion to --button: exact new user message (desugared into an assert_messages step)",
    },
    "test-form.user": {
        "ru": "имя пользователя тестовой базы или внешнего веб-стенда",
        "en": "user name for the test infobase or external web stand",
    },
    "test-form.password-env": {
        "ru": "имя переменной окружения с паролем для входа на внешний веб-стенд (--web-url); само значение не выводится",
        "en": "environment variable name holding the password for an external web stand (--web-url); the value is never printed",
    },
    "test-form.extension": {
        "ru": "расширение конфигурации (.cfe) для загрузки в копию тестовой базы перед запуском клиента: имя расширения в проекте и путь к .cfe; можно повторять",
        "en": "configuration extension (.cfe) to load into a copy of the test infobase before starting the client: its name in the project and the path of its .cfe; repeatable",
    },
    "test-form.web-client": {
        "ru": "открыть форму в веб-клиенте: описать ее текстом в webForm и сохранить снимок, с маской при "
              "EDT_BRIDGE_PII",
        "en": "open the form in the web client: describe it as text in webForm and save a screenshot, masked "
              "with EDT_BRIDGE_PII",
    },
    "test-form.web-url": {
        "ru": "адрес уже опубликованного внешнего веб-стенда 1С (http:// или https:// без учетных данных в адресе); требует --allow-external-stand и --scenario",
        "en": "URL of an already published external 1C web stand (http:// or https:// without embedded credentials); requires --allow-external-stand and --scenario",
    },
    "test-form.allow-external-stand": {
        "ru": "явное согласие на подключение к внешнему веб-стенду по --web-url без копирования локальной базы и запуска Apache",
        "en": "explicit opt-in to connect to an external web stand via --web-url without copying a local infobase or starting Apache",
    },
    "test-form.in-place": {
        "ru": "работать с --test-infobase напрямую без копирования 1Cv8.1CD (ТОЛЬКО для уже изолированной одноразовой копии базы; база меняется на месте и не удаляется)",
        "en": "use --test-infobase directly without copying 1Cv8.1CD (ONLY for an already isolated throwaway copy of an infobase; modified in place and not deleted)",
    },
    "test-form.interface": {
        "ru": "вариант интерфейса клиента: taxi (Такси) или v85 (Версия 8.5); без флага используется настройка конфигурации",
        "en": "client interface mode: taxi (Taxi) or v85 (Version 8.5); omit to use the configuration default",
    },
    "test-form.screen": {
        "ru": "разрешение экрана или профиль настольного экрана (desktop/fhd 1920x1080, laptop/hd 1366x768, wxga 1280x800, sxga 1280x1024, wxga+ 1440x900, hd+ 1600x900, wuxga 1920x1200, qhd/2k 2560x1440, uhd/4k 3840x2160 либо ШxВ, например 390x844)",
        "en": "display resolution or desktop preset (desktop/fhd 1920x1080, laptop/hd 1366x768, wxga 1280x800, sxga 1280x1024, wxga+ 1440x900, hd+ 1600x900, wuxga 1920x1200, qhd/2k 2560x1440, uhd/4k 3840x2160, or WxH such as 390x844)",
    },
    "test-form.width": {
        "ru": "ширина области просмотра веб-клиента или экрана Xvfb в пикселях, от 240 до 7680 (по умолчанию 1280; переопределяет ширину из --screen)",
        "en": "web client viewport or Xvfb display width in pixels, 240 to 7680 (default 1280; overrides --screen width)",
    },
    "test-form.height": {
        "ru": "высота области просмотра веб-клиента или экрана Xvfb в пикселях, от 240 до 4320 (по умолчанию 900; переопределяет высоту из --screen)",
        "en": "web client viewport or Xvfb display height in pixels, 240 to 4320 (default 900; overrides --screen height)",
    },
    "test-form.crop-to-form": {
        "ru": "обрезать снимок до области активной формы без панелей клиента и пустых полей Xvfb",
        "en": "crop the screenshot to the active form area without client panels and empty Xvfb margins",
    },
    "test-form.collapse-empty": {
        "ru": "схлопывать высокие пустые вертикальные области снимка двойной волнистой линией разрыва",
        "en": "collapse tall empty vertical areas of the screenshot into a double wavy break line",
    },
    "test-form.output-dir": {
        "ru": "новый каталог для отчета JSON и снимка PNG; недостающие родительские каталоги создаются",
        "en": "new directory for the JSON report and PNG screenshot; missing parent directories are created",
    },
    "test-form.timeout": {
        "ru": "предел времени проверки в секундах, по умолчанию 120",
        "en": "check time limit in seconds, default 120",
    },
    "unit-tests.description": {
        "ru": "В изолированном Linux загрузить собранные расширения в копию файловой тестовой базы и выполнить их тесты YAXUnit.",
        "en": "Load built extensions into a copy of a file test infobase on isolated Linux and run their YAXUnit tests.",
    },
    "unit-tests.platform-bin": {
        "ru": "каталог платформы с исполняемыми файлами 1cv8 и ibcmd",
        "en": "platform directory containing the 1cv8 and ibcmd executables",
    },
    "unit-tests.test-infobase": {
        "ru": "каталог файловой тестовой базы с расширением YAXUNIT; сама база не меняется, тесты идут в ее копии",
        "en": "directory of the file test infobase that has the YAXUNIT extension; the infobase is not changed, the tests run in a copy",
    },
    "unit-tests.extension": {
        "ru": "расширение для загрузки в копию: имя расширения в проекте и путь к .cfe; можно повторять",
        "en": "an extension to load into the copy: its name in the project and the path of its .cfe; repeatable",
    },
    "unit-tests.module": {
        "ru": "выполнить только тесты этого модуля; можно повторять",
        "en": "run only the tests of this module; repeatable",
    },
    "unit-tests.test": {
        "ru": "выполнить только этот тест: Модуль.Тест или Модуль.Тест.Контекст; можно повторять",
        "en": "run only this test: Module.Test or Module.Test.Context; repeatable",
    },
    "unit-tests.user": {
        "ru": "пользователь тестовой базы для ibcmd и клиента",
        "en": "test infobase user for ibcmd and the client",
    },
    "unit-tests.output-dir": {
        "ru": "новый каталог для отчета JSON, отчета jUnit и лога YAXUnit; недостающие родительские каталоги создаются",
        "en": "new directory for the JSON report, the jUnit report and the YAXUnit log; missing parent directories are created",
    },
    "unit-tests.timeout": {
        "ru": "предел времени запуска в секундах, по умолчанию 300",
        "en": "run time limit in seconds, default 300",
    },
    "server.usage": {
        "ru": "%(prog)s [опции]                   (без команды: запуск MCP-сервера)\n"
              "       %(prog)s <команда> [опции]",
        "en": "%(prog)s [options]           (no command: run as an MCP server)\n"
              "       %(prog)s <command> [options]",
    },
    "server.description": {
        "ru": "MCP-сервер stdio для плагина edt-bridge к 1С:EDT: передает запросы в\n"
              "запущенную EDT и запускает headless EDT при отсутствии работающей среды.\n\n"
              "Без команды обвязка использует JSON-RPC через stdin/stdout. Ее запускает\n"
              "MCP-клиент. Команды работы с мостом адресуют его из командной строки.",
        "en": "stdio MCP front-end for the edt-bridge 1C:EDT plugin: proxies to a running\n"
              "EDT, or auto-starts a headless one.\n\n"
              "With no command it speaks JSON-RPC over stdin/stdout - that is how an MCP\n"
              "client launches it. The bridge commands drive the same bridge from a shell.",
    },
    "server.epilog": {
        "ru": "команды:\n"
              "  call <инструмент>   вызвать один инструмент моста и напечатать ответ\n"
              "  tools               перечислить инструменты запущенного моста\n"
              "  start               запустить headless EDT и дождаться готовности моста\n"
              "  status              состояние моста без его запуска\n"
              "  doctor              проверить, что мешает мосту работать, без моста\n"
              "  wait-ready          дождаться загрузки моделей проектов\n"
              "  shutdown            штатно завершить EDT, обслуживающую мост\n"
              "  gui                 остановить headless и открыть клиентскую EDT\n"
              "  plugins             перечислить плагины обвязки и их инструменты\n"
              "  workspace           упаковать, восстановить и сверить рабочую область EDT\n"
              "  validate            проверить проекты через неинтерактивный запуск 1cedtcli\n"
              "  export              выгрузить проект в XML-файлы конфигурации через 1cedtcli\n"
              "  change-platform-version перевести проект на другую версию платформы (EDT 2027.1+)\n"
              "  clean-refs          очистить битые ссылки в проекте через 1cedtcli (EDT 2027.1+)\n"
              "  fix-form-ids        исправить идентификаторы элементов форм через 1cedtcli (EDT 2027.1+)\n"
              "  check               быстро проверить конфигурацию или расширение через ibcmd без EDT\n"
              "  run-update          запустить обработчики обновления ИБ через 1cv8 ENTERPRISE\n"
              "  test-form           проверить форму и результат сценария в тестовой базе\n"
              "  unit-tests          выполнить тесты YAXUnit расширений в копии тестовой базы\n"
              "  semantic            локальный семантический индекс и поиск по BSL и Gherkin без EDT\n"
              "  self-update         обновить jar плагина и саму обвязку\n"
              "\n"
              "Опции команды: edt-bridge-mcp <команда> --help.\n"
              "Опции подключения относятся к серверу MCP и командам работы с мостом.",
        "en": "commands:\n"
              "  call <tool>   call one bridge tool and print what it returned\n"
              "  tools         list the tools the running bridge serves\n"
              "  start         start headless EDT and wait until the bridge is ready\n"
              "  status        report the running bridge (never starts one)\n"
              "  doctor        check what keeps the bridge from working, without a bridge\n"
              "  wait-ready    wait until the project models are loaded\n"
              "  shutdown      shut down the EDT behind the bridge\n"
              "  gui           stop the headless EDT and open the GUI one\n"
              "  plugins       list the wrapper's plugins and their tools\n"
              "  workspace     pack, restore and compare an EDT workspace\n"
              "  validate      validate projects via non-interactive 1cedtcli\n"
              "  export        export a project to configuration XML files via non-interactive 1cedtcli\n"
              "  change-platform-version convert a project to another platform version via 1cedtcli (EDT 2027.1+)\n"
              "  clean-refs    clean stale references in a project via 1cedtcli (EDT 2027.1+)\n"
              "  fix-form-ids  fix duplicate and missing form element IDs via 1cedtcli (EDT 2027.1+)\n"
              "  check         check a configuration or extension via ibcmd without starting EDT\n"
              "  run-update    run infobase update handlers via 1cv8 ENTERPRISE\n"
              "  test-form     check a form and scenario results in a test infobase\n"
              "  unit-tests    run the YAXUnit tests of extensions in a copy of a test infobase\n"
              "  semantic      offline semantic index and search over BSL methods and Gherkin tests\n"
              "  self-update   refresh the plugin jar and this wrapper\n"
              "\n"
              "Run 'edt-bridge-mcp <command> --help' for a command's own options.\n"
              "Connection options apply to the MCP server mode and the bridge commands.",
    },
    # -- connection flags, shared by the server and the bridge commands (cli.py) --
    "conn.workspace": {
        "ru": "рабочая область EDT для автозапуска headless",
        "en": "EDT workspace path for the headless auto-start",
    },
    "conn.edt-dir": {
        "ru": "каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам",
        "en": "EDT install dir (the folder with 1cedtcli and dropins); auto-detected when omitted",
    },
    "conn.port": {
        "ru": "порт моста (по умолчанию 8770, или auto для выбора свободного порта)",
        "en": "bridge port (default 8770, or auto to select a free port)",
    },
    "conn.start-timeout": {
        "ru": "сколько секунд ждать поднимающийся мост",
        "en": "seconds to wait for a starting backend",
    },
    "conn.no-autostart": {
        "ru": "не поднимать headless EDT ни при каких условиях",
        "en": "never launch a headless EDT",
    },
    "conn.allow-empty-workspace": {
        "ru": "считать мост готовым по ответу /status даже без открытых проектов в рабочей области",
        "en": "treat a live /status response as ready even when the workspace has no open projects",
    },
    "conn.heap": {
        "ru": "наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g",
        "en": "maximum JVM heap of an auto-started headless EDT, e.g. 4096m or 6g",
    },
    "conn.vmargs": {
        "ru": "другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу "
              "знаком =, потому что они начинаются с дефиса",
        "en": "further JVM options of an auto-started headless EDT, separated by spaces; join them "
              "to the flag with = because they start with a dash",
    },
    "wait-ready.description": {
        "ru": "Дождаться загрузки моделей проектов EDT (modelReady). При необходимости запускает "
              "headless EDT. Код 0 - проекты готовы, 1 - EDT не запущена или завершилась, "
              "2 - срок истек, а EDT еще загружается.",
        "en": "Wait until the EDT models of the projects are loaded (modelReady), starting a "
              "headless EDT if needed. Exit code 0 the projects are ready, 1 EDT is not running or "
              "has exited, 2 the time ran out while EDT is still loading.",
    },
    "workspace.description": {
        "ru": "Готовая рабочая область EDT: pack упаковывает рабочую область остановленной EDT в "
              "архив tar с временами изменения, restore восстанавливает ее по тому же пути, checks "
              "сохраняет замечания EDT по проектам в файл (--output) или сравнивает с ним (--compare). "
              "Журналы .metadata с командной строкой EDT в архив не попадают.",
        "en": "A ready EDT workspace: pack archives the workspace of a stopped EDT as a tar with its "
              "modification times, restore unpacks it under the same path, checks saves the EDT "
              "checks of the projects to a file (--output) or compares them with one (--compare). "
              "The .metadata logs, which carry the EDT command line, stay out of the archive.",
    },
    "workspace.action": {
        "ru": "действие: pack, restore или checks",
        "en": "action: pack, restore or checks",
    },
    "workspace.archive": {
        "ru": "архив рабочей области: .tar, .tar.gz или .tar.zst (Python 3.14 и новее)",
        "en": "workspace archive: .tar, .tar.gz or .tar.zst (Python 3.14 or newer)",
    },
    "workspace.output": {
        "ru": "checks: новый файл для сохранения замечаний",
        "en": "checks: a new file to save the checks to",
    },
    "workspace.compare": {
        "ru": "checks: файл сохраненных замечаний для сравнения; код 2, если замечания различаются",
        "en": "checks: a saved checks file to compare with; exit code 2 when they differ",
    },
    "workspace.project": {
        "ru": "checks: проект для проверки; можно повторять. Без флага проверяются все открытые проекты EDT",
        "en": "checks: a project to check; repeat for several. Without it every open EDT project counts",
    },
    "workspace.object": {
        "ru": "checks: объект метаданных, замечания которого сравниваются, например Document.Order; "
              "можно повторять. Без флага проверяется проект целиком, что на большой конфигурации "
              "упирается в предел числа замечаний",
        "en": "checks: a metadata object whose problems are compared, e.g. Document.Order; repeat for "
              "several. Without it the whole project is checked, which on a large configuration runs into "
              "the problem limit",
    },
    "workspace.wait": {
        "ru": "checks: сколько секунд ждать завершения проверки каждого проекта (по умолчанию 600)",
        "en": "checks: seconds to wait for the validation of each project (default 600)",
    },
    "wait-ready.project": {
        "ru": "проект, которого нужно дождаться; можно повторять. Без флага ожидаются все открытые "
              "проекты EDT",
        "en": "a project to wait for; repeat for several. Without it every open EDT project counts",
    },
    "wait-ready.timeout": {
        "ru": "сколько секунд ждать (по умолчанию 3600)",
        "en": "seconds to wait (default 3600)",
    },
    "wait-ready.interval": {
        "ru": "пауза между опросами в секундах (по умолчанию 5)",
        "en": "seconds between polls (default 5)",
    },
    # -- the call / tools / status commands (cli.py) --
    "call.description": {
        "ru": "Вызвать один инструмент моста и напечатать результат.",
        "en": "Call one bridge tool and print its result.",
    },
    "tools.description": {
        "ru": "Перечислить инструменты запущенного моста.",
        "en": "List the tools the running bridge serves.",
    },
    "start.description": {
        "ru": "Запустить headless EDT (или подключиться к работающему мосту этой рабочей области) и "
              "вывести ответ /status. Поднимает headless EDT даже при EDT_BRIDGE_AUTOSTART=0, если "
              "не передан --no-autostart. С флагом --allow-empty-workspace команда завершается "
              "сразу после ответа /status даже в пустой рабочей области.",
        "en": "Start a headless EDT (or connect to a running bridge for the workspace) and print its "
              "/status payload. Ignores EDT_BRIDGE_AUTOSTART=0 unless the --no-autostart flag is "
              "passed. With --allow-empty-workspace, readiness requires only a live /status response "
              "even when no project is open.",
    },
    "validate.description": {
        "ru": "Выполнить проверку проектов через неинтерактивный запуск 1cedtcli -command validate "
              "с закрытым потоком ввода, проверкой версии Java и ограничением времени выполнения.",
        "en": "Run non-interactive 1cedtcli -command validate with closed stdin, automatic JDK "
              "selection and a hard timeout that terminates the process tree.",
    },
    "validate.workspace": {
        "ru": "рабочая область EDT; обязательна для --project. При --project-path без флага "
              "и EDT_BRIDGE_WORKSPACE создается и удаляется временная рабочая область",
        "en": "EDT workspace path; required for --project. With --project-path and no "
              "EDT_BRIDGE_WORKSPACE, a temporary workspace is created and removed automatically",
    },
    "validate.output": {
        "ru": "файл отчета проверки, передаваемый в --file команды validate; без флага создается "
              "временный TSV-файл, его содержимое возвращается в ответе и файл удаляется",
        "en": "validation report file passed to validate --file; when omitted, a temporary TSV file "
              "is created, its contents are returned in the JSON output and the file is removed",
    },
    "validate.project": {
        "ru": "имя проекта в рабочей области для проверки (--project-name-list); можно повторять",
        "en": "project name in the workspace to validate (--project-name-list); repeatable",
    },
    "validate.project-path": {
        "ru": "путь к каталогу проекта для проверки (--project-list); можно повторять",
        "en": "project directory path to validate (--project-list); repeatable",
    },
    "validate.timeout": {
        "ru": "предел времени выполнения 1cedtcli в секундах (по умолчанию 600)",
        "en": "hard time limit for 1cedtcli in seconds (default 600)",
    },
    "output.json": {
        "ru": "вывести результат в формате JSON (JSON используется по умолчанию; флаг принимается для совместимости)",
        "en": "print the result as JSON (JSON is already the default output; accepted as a no-op for compatibility)",
    },
    "validate.timeout-heap-hint": {
        "ru": "Проверка не уложилась в отведенное время, а размер кучи JVM (--heap) не был задан. "
              "Для крупных проектов памяти по умолчанию из 1cedt.ini часто не хватает: повторите "
              "запуск с --heap 6g (или больше) и при необходимости увеличьте --timeout.",
        "en": "Validation timed out without an explicit JVM heap limit (--heap). Large projects "
              "often exhaust the default heap in 1cedt.ini; retry with --heap 6g (or higher) and "
              "increase --timeout if needed.",
    },
    "export.description": {
        "ru": "Выгрузить проект EDT в XML-файлы конфигурации через неинтерактивный запуск "
              "1cedtcli -command export с закрытым потоком ввода, проверкой версии Java и "
              "ограничением времени выполнения.",
        "en": "Export an EDT project to configuration XML files via non-interactive "
              "1cedtcli -command export with closed stdin, automatic JDK selection and a hard "
              "timeout that terminates the process tree.",
    },
    "export.workspace": {
        "ru": "рабочая область EDT; обязательна для --project. При --project-path без флага "
              "и EDT_BRIDGE_WORKSPACE создается и удаляется временная рабочая область",
        "en": "EDT workspace path; required for --project. With --project-path and no "
              "EDT_BRIDGE_WORKSPACE, a temporary workspace is created and removed automatically",
    },
    "export.out": {
        "ru": "целевой каталог для выгрузки XML-файлов конфигурации (синонимы --output, "
              "--configuration-files); создается при необходимости",
        "en": "target directory for exported configuration XML files (aliases --output, "
              "--configuration-files); created if missing",
    },
    "export.project": {
        "ru": "имя проекта в рабочей области для выгрузки (--project-name)",
        "en": "project name in the workspace to export (--project-name)",
    },
    "export.project-path": {
        "ru": "путь к каталогу проекта для выгрузки (--project)",
        "en": "project directory path to export (--project)",
    },
    "export.timeout": {
        "ru": "предел времени выполнения 1cedtcli в секундах (по умолчанию 600)",
        "en": "hard time limit for 1cedtcli in seconds (default 600)",
    },
    "change-platform-version.description": {
        "ru": "Перевести проект конфигурации (и при необходимости его расширения) на другую версию "
              "платформы 1С:Предприятия через неинтерактивный запуск 1cedtcli -command "
              "changePlatformVersion (требуется 1C:EDT 2027.1+).",
        "en": "Convert an EDT configuration project (and optionally its extensions) to another "
              "1C:Enterprise platform version via non-interactive 1cedtcli -command "
              "changePlatformVersion (requires 1C:EDT 2027.1+).",
    },
    "change-platform-version.workspace": {
        "ru": "рабочая область EDT, содержащая проект (обязательна)",
        "en": "EDT workspace containing the project (required)",
    },
    "change-platform-version.project": {
        "ru": "имя проекта конфигурации в рабочей области (--project)",
        "en": "configuration project name in the workspace (--project)",
    },
    "change-platform-version.target-version": {
        "ru": "целевая версия платформы, например 8.5.1 или 8.3.27 (обязательна без --resume/--discard)",
        "en": "target platform version, e.g. 8.5.1 or 8.3.27 (required unless --resume or --discard)",
    },
    "change-platform-version.resume": {
        "ru": "продолжить прерванный перевод версии платформы (--resume true)",
        "en": "resume an interrupted platform version conversion task (--resume true)",
    },
    "change-platform-version.discard": {
        "ru": "отменить прерванный перевод и удалить его временные файлы (--discard true)",
        "en": "discard an interrupted conversion task and remove temporary files (--discard true)",
    },
    "change-platform-version.strict-conversion": {
        "ru": "строгий перевод: удалять файлы, отсутствующие в новом дереве (--strict-conversion true)",
        "en": "strict conversion: remove files absent from the converted tree (--strict-conversion true)",
    },
    "change-platform-version.change-compatibility-mode": {
        "ru": "изменить режим совместимости конфигурации через временную ИБ (--change-compatibility-mode true)",
        "en": "update configuration compatibility mode via temporary infobase (--change-compatibility-mode true)",
    },
    "change-platform-version.use-fast-ibcmd": {
        "ru": "ускорить операции с временной ИБ через ibcmd (--use-fast-ibcmd true)",
        "en": "use native ibcmd for eligible temporary infobase operations (--use-fast-ibcmd true)",
    },
    "change-platform-version.with-extensions": {
        "ru": "перевести вместе с конфигурацией все ее расширения той же версии (--with-extensions true)",
        "en": "convert all matching extension projects together with the configuration (--with-extensions true)",
    },
    "change-platform-version.extension": {
        "ru": "имя расширения для совместного перевода (можно указывать несколько раз)",
        "en": "extension project name to convert together with the configuration (repeatable)",
    },
    "change-platform-version.timeout": {
        "ru": "предел времени выполнения 1cedtcli в секундах (по умолчанию 1800)",
        "en": "hard time limit for 1cedtcli in seconds (default 1800)",
    },
    "clean-refs.description": {
        "ru": "Найти и очистить некорректные ссылки в проекте через 1cedtcli -command "
              "experimental:clean-refs (требуется 1C:EDT 2027.1+). По умолчанию выполняется "
              "пробный запуск (--dry-run true); для фактического удаления передайте --apply.",
        "en": "Find and clean stale references in a project via 1cedtcli -command "
              "experimental:clean-refs (requires 1C:EDT 2027.1+). Runs in dry-run mode by "
              "default; pass --apply to delete stale references.",
    },
    "clean-refs.workspace": {
        "ru": "рабочая область EDT, содержащая проект (обязательна)",
        "en": "EDT workspace containing the project (required)",
    },
    "clean-refs.project": {
        "ru": "имя проекта в рабочей области",
        "en": "project name in the workspace",
    },
    "clean-refs.apply": {
        "ru": "фактически удалить найденные битые ссылки (без флага передается --dry-run true)",
        "en": "actually remove stale references (without this flag --dry-run true is passed)",
    },
    "clean-refs.verbose": {
        "ru": "выводить список обрабатываемых ссылок в консоль (--verbose true)",
        "en": "print references being removed to stdout (--verbose true)",
    },
    "clean-refs.clean-spreadsheets": {
        "ru": "дополнительно очищать табличные документы (--clean-spreadsheets true; медленнее)",
        "en": "also clean spreadsheet documents (--clean-spreadsheets true; slower)",
    },
    "clean-refs.timeout": {
        "ru": "предел времени выполнения 1cedtcli в секундах (по умолчанию 600)",
        "en": "hard time limit for 1cedtcli in seconds (default 600)",
    },
    "fix-form-ids.description": {
        "ru": "Исправить дублирующиеся и отсутствующие идентификаторы элементов форм через "
              "неинтерактивный запуск 1cedtcli -command fix-form-element-ids (требуется 1C:EDT 2027.1+).",
        "en": "Fix duplicate and missing form element identifiers via non-interactive "
              "1cedtcli -command fix-form-element-ids (requires 1C:EDT 2027.1+).",
    },
    "fix-form-ids.workspace": {
        "ru": "рабочая область EDT; обязательна для --project. При --project-path без флага "
              "и EDT_BRIDGE_WORKSPACE создается и удаляется временная рабочая область",
        "en": "EDT workspace path; required for --project. With --project-path and no "
              "EDT_BRIDGE_WORKSPACE, a temporary workspace is created and removed automatically",
    },
    "fix-form-ids.project": {
        "ru": "имя проекта в рабочей области (--project-name)",
        "en": "project name in the workspace (--project-name)",
    },
    "fix-form-ids.project-path": {
        "ru": "путь к каталогу проекта (--project)",
        "en": "project directory path (--project)",
    },
    "fix-form-ids.timeout": {
        "ru": "предел времени выполнения 1cedtcli в секундах (по умолчанию 600)",
        "en": "hard time limit for 1cedtcli in seconds (default 600)",
    },
    "check.description": {
        "ru": "Быстрая локальная проверка конфигурации или расширения через ibcmd config check без запуска EDT. "
              "Для XML-выгрузки, .cf или .cfe создается одноразовая файловая база, которая удаляется после проверки.",
        "en": "Fast local configuration or extension check via ibcmd config check without starting EDT. "
              "Creates a disposable file infobase for an XML dump, .cf or .cfe and removes it afterwards.",
    },
    "check.xml-dir": {
        "ru": "каталог XML-выгрузки конфигурации с файлом Configuration.xml",
        "en": "exported configuration XML directory containing Configuration.xml",
    },
    "check.cf": {
        "ru": "файл конфигурации .cf для загрузки во временную базу и проверки",
        "en": "configuration .cf file to load into a temporary infobase and check",
    },
    "check.cfe": {
        "ru": "файл расширения .cfe для загрузки во временную базу (или копию --infobase) и проверки",
        "en": "extension .cfe file to load into a temporary infobase (or a copy of --infobase) and check",
    },
    "check.project-path": {
        "ru": "каталог проекта с выгруженным Configuration.xml для проверки через ibcmd",
        "en": "project directory containing Configuration.xml to check via ibcmd",
    },
    "check.infobase": {
        "ru": "каталог файловой информационной базы с 1Cv8.1CD (проверяется напрямую или копируется при загрузке .cfe/.cf/XML)",
        "en": "file infobase directory containing 1Cv8.1CD (checked directly, or copied when loading .cfe/.cf/XML)",
    },
    "check.extension": {
        "ru": "имя расширения для проверки (для --cfe по умолчанию берется имя файла без расширения)",
        "en": "extension name to check (defaults to the .cfe file stem when --cfe is passed)",
    },
    "check.platform-bin": {
        "ru": "каталог платформы с ibcmd; без флага выбирается из EDT_BRIDGE_TEST_PLATFORM или установленных версий 1С",
        "en": "platform directory containing ibcmd; auto-detected from EDT_BRIDGE_TEST_PLATFORM or installed 1C versions when omitted",
    },
    "check.user": {
        "ru": "имя пользователя информационной базы для ibcmd",
        "en": "infobase user name for ibcmd",
    },
    "check.password-env": {
        "ru": "имя переменной окружения с паролем пользователя ИБ; значение пароля не попадает в вывод и отчет",
        "en": "environment variable name holding the infobase password; the secret value is never printed or returned",
    },
    "check.timeout": {
        "ru": "предел времени выполнения ibcmd в секундах (по умолчанию 300)",
        "en": "hard time limit for ibcmd in seconds (default 300)",
    },
    "run-update.description": {
        "ru": "Запустить обработчики обновления информационной базы (или произвольную команду /C) через "
              "1cv8 ENTERPRISE с перехватом /Out и жестким ограничением времени без запуска EDT.",
        "en": "Run infobase update handlers (or a custom /C command) through 1cv8 ENTERPRISE with /Out capture "
              "and a hard timeout without starting EDT.",
    },
    "run-update.platform-bin": {
        "ru": "каталог платформы с 1cv8; без флага выбирается из EDT_BRIDGE_TEST_PLATFORM или установленных версий 1С",
        "en": "platform directory containing 1cv8; auto-detected from EDT_BRIDGE_TEST_PLATFORM or installed 1C versions when omitted",
    },
    "run-update.ib-path": {
        "ru": "каталог файловой информационной базы (/F)",
        "en": "file infobase directory (/F)",
    },
    "run-update.ib-server": {
        "ru": "адрес сервера кластера 1С для клиент-серверной базы (вместе с --ib-ref, ключ /S)",
        "en": "1C cluster server address for a server infobase (with --ib-ref, /S)",
    },
    "run-update.ib-ref": {
        "ru": "имя информационной базы на сервере кластера (вместе с --ib-server, ключ /S)",
        "en": "infobase name on the cluster server (with --ib-server, /S)",
    },
    "run-update.connection-string": {
        "ru": "произвольная строка соединения с информационной базой (/IBConnectionString)",
        "en": "arbitrary infobase connection string (/IBConnectionString)",
    },
    "run-update.user": {
        "ru": "имя пользователя информационной базы (/N)",
        "en": "infobase user name (/N)",
    },
    "run-update.password-env": {
        "ru": "имя переменной окружения с паролем пользователя ИБ (/P); значение пароля маскируется в отчете",
        "en": "environment variable name holding the infobase password (/P); the secret value is redacted from output",
    },
    "run-update.command": {
        "ru": "строка параметра запуска /C (по умолчанию ЗапуститьОбновлениеИнформационнойБазы; ЗавершитьРаботуСистемы)",
        "en": "startup command string passed to /C (defaults to ЗапуститьОбновлениеИнформационнойБазы; ЗавершитьРаботуСистемы)",
    },
    "run-update.execute": {
        "ru": "путь к внешней обработке .epf для запуска при старте (/Execute)",
        "en": "path to an external data processor .epf to run on startup (/Execute)",
    },
    "run-update.uc": {
        "ru": "код разрешения начала работы заблокированной базы (/UC)",
        "en": "unlock code for a locked infobase (/UC)",
    },
    "run-update.timeout": {
        "ru": "предел времени выполнения 1cv8 в секундах (по умолчанию 600)",
        "en": "hard time limit for 1cv8 in seconds (default 600)",
    },
    "status.all": {
        "ru": "проверить все порты диапазона без фильтра рабочей области и запуска EDT",
        "en": "inspect every port in the scan range without filtering workspaces or starting EDT",
    },
    "status.ports": {
        "ru": "порты для --all, через запятую или диапазон: 8770,8772-8774 (до 128 портов)",
        "en": "ports for --all, comma-separated or ranges: 8770,8772-8774 (up to 128 ports)",
    },
    "status.description": {
        "ru": "Состояние запущенного моста и версия JAR в dropins. Команда сообщает в stderr "
              "о расхождении версий обвязки и плагина. С --all она проверяет каждый найденный мост.",
        "en": "Report the running bridge and the version of the JAR in dropins. Version mismatches "
              "between the wrapper and the plugin are reported on stderr. With --all, check each "
              "bridge found.",
    },
    "doctor.description": {
        "ru": "Проверить, что мешает мосту работать: jar в dropins и права на него, какие версии "
              "моста регистрируют области конфигурации EDT, запущена ли EDT от администратора, "
              "ошибки загрузки плагина в журнале рабочей области. Мост и EDT для этого не нужны: "
              "команда ничего не запускает и не меняет. Найденные проблемы и способы их "
              "исправить выводятся в stderr, код выхода 1. То, что EDT исправит сама при "
              "следующем запуске, например запись прежнего jar сразу после self-update, "
              "выводится туда же с пометкой note и на код выхода не влияет.",
        "en": "Check what keeps the bridge from working: the jar in dropins and its permissions, "
              "the bridge versions the EDT configurations register, whether EDT runs as "
              "administrator, and plugin load errors in the workspace log. Needs no bridge and no "
              "EDT: the command starts and changes nothing. Problems and their fixes go to "
              "stderr, with exit code 1. What EDT puts right by itself on its next start, such "
              "as the entry of the replaced jar right after self-update, goes there as a note "
              "and leaves the exit code alone.",
    },
    "shutdown.description": {
        "ru": "Штатно завершить EDT, обслуживающую мост, - вместо taskkill по процессам. "
              "Headless обвязка поднимет заново при следующем вызове; GUI без --force не трогается.",
        "en": "Shut down the EDT behind the bridge - instead of killing its processes. "
              "A headless one is relaunched on the next call; a GUI is left alone without --force.",
    },
    "shutdown.force": {
        "ru": "разрешить завершение GUI EDT; без этого флага завершение GUI запрещено",
        "en": "shut a GUI EDT down too: without this flag the bridge refuses rather than close "
              "somebody's window",
    },
    "shutdown.no-wait": {
        "ru": "не ждать остановки (по умолчанию ожидание закрытия порта составляет до 60 секунд)",
        "en": "do not wait for the bridge to go down (the default waits up to 60 seconds)",
    },
    "gui.description": {
        "ru": "Передать рабочую область клиентской EDT: остановить headless, дождаться, пока его "
              "процессы действительно исчезнут, и запустить окно EDT на той же рабочей области. "
              "Обвязка не запускает headless EDT при выполнении команды.",
        "en": "Hand the workspace over to the GUI EDT: stop the headless one, wait until its "
              "processes are really gone, and open the EDT window on the same workspace. "
              "Never starts a headless EDT on the way.",
    },
    "gui.force": {
        "ru": "завершить headless принудительно, если он не остановился за отведенное время",
        "en": "kill the headless session when it does not stop within the timeout",
    },
    "gui.timeout": {
        "ru": "сколько секунд ждать завершения headless (по умолчанию 90)",
        "en": "seconds to wait for the headless EDT to stop (default 90)",
    },
    "plugins.description": {
        "ru": "Перечислить плагины обвязки: пакеты, точки расширения и добавленные ими "
              "инструменты. Плагины установлены в окружении обвязки (pipx inject), мост "
              "для этой команды не нужен.",
        "en": "List the wrapper's plugins: packages, entry points and the tools they add. "
              "Plugins are installed in the wrapper's environment (pipx inject); no bridge is "
              "needed for this command.",
    },
    "call.tool": {
        "ru": "имя инструмента, например edt_projects (перечень: edt-bridge-mcp tools)",
        "en": "tool name, e.g. edt_projects (see: edt-bridge-mcp tools)",
    },
    "call.json": {
        "ru": "аргументы инструмента объектом JSON",
        "en": "tool arguments as a JSON object",
    },
    "call.json-file": {
        "ru": "читать объект JSON из файла в UTF-8; этот способ подходит для аргументов "
              "с неанглийским текстом на Windows",
        "en": "read the JSON object from a UTF-8 file - the reliable route for "
              "arguments with non-ASCII text on Windows",
    },
    "call.stdin": {
        "ru": "читать объект JSON из потока ввода",
        "en": "read the JSON object from standard input",
    },
    "call.project-path": {
        "ru": "путь к каталогу проекта для разового вызова без --workspace: ищет запущенный мост с этим проектом "
              "или (при включенном автозапуске либо --ephemeral) поднимает временную рабочую область",
        "en": "project directory path for a one-off call without --workspace: attaches to a running bridge "
              "that already knows this project, or launches a temporary workspace when autostart or --ephemeral is enabled",
    },
    "call.ephemeral": {
        "ru": "явно разрешить временную изолированную рабочую область и мост для --project-path, выполнить "
              "вызов, затем штатно остановить мост и удалить временный каталог",
        "en": "explicitly start an isolated temporary workspace and bridge for --project-path, run the call, "
              "then gracefully shut down the bridge and remove the temporary directory",
    },
    "call.raw": {
        "ru": "напечатать сырой JSON-результат вместо текста, который вернул инструмент",
        "en": "print the raw JSON result instead of the text the tool returned",
    },
    "call.unknown-flags-hint": {
        "ru": "Аргументы инструмента передаются объектом JSON, а не флагами командной строки: "
              "используйте --json '{\"key\": \"value\"}', --json-file <path> (или --args-file <path>) "
              "либо --stdin (например: edt-bridge-mcp call {tool} --json '{\"key\": \"value\"}').",
        "en": "Tool arguments are passed as a JSON object, not as CLI flags: "
              "use --json '{\"key\": \"value\"}', --json-file <path> (or --args-file <path>), "
              "or --stdin (for example: edt-bridge-mcp call {tool} --json '{\"key\": \"value\"}').",
    },
    "call.json-file-inline-hint": {
        "ru": "Значение --json-file / --args-file похоже на встроенный JSON, а не на путь к файлу: "
              "передайте его через --json '{...}' или сохраните в файл и укажите путь к нему.",
        "en": "The value passed to --json-file / --args-file looks like inline JSON rather than a file path: "
              "use --json '{...}' instead, or save the JSON to a file and pass its path.",
    },
    # -- self-update (update.py) --
    "update.description": {
        "ru": "Обновить jar плагина в dropins EDT, обвязку в ее окружении и плагины обвязки.",
        "en": "Update the plugin jar in EDT's dropins, the wrapper and its plugins.",
    },
    "update.jar-only": {"ru": "обновить только jar плагина", "en": "update only the plugin jar"},
    "update.pip-only": {"ru": "обновить только обвязку", "en": "update only the wrapper"},
    "update.plugins-only": {
        "ru": "обновить только плагины обвязки",
        "en": "update only the wrapper plugins",
    },
    "update.from": {
        "ru": "установить обвязку из рабочей копии",
        "en": "install the wrapper from a checkout",
    },
    "update.version": {
        "ru": "установить указанную версию jar и обвязки или одного из них по выбранному режиму",
        "en": "install this release of the jar and wrapper, or just the selected component",
    },
    "update.empty-source": {"ru": "--from требует путь", "en": "--from requires a path"},
    "update.source-mode": {
        "ru": "--from несовместим с --jar-only и --plugins-only",
        "en": "--from cannot be combined with --jar-only or --plugins-only",
    },
    "update.invalid-version": {
        "ru": "для --version укажите номер релиза в формате X.Y.Z",
        "en": "--version requires a release number in X.Y.Z format",
    },
    "update.version-mode": {
        "ru": "--version несовместим с --plugins-only",
        "en": "--version cannot be combined with --plugins-only",
    },
    "semantic.description": {
        "ru": "Построение локального индекса, поиск по методам BSL и сценариям Gherkin и загрузка локальной модели эмбеддингов без запуска EDT.",
        "en": "Build the offline index, search BSL methods and Gherkin scenarios, and download the local embeddings model without starting EDT.",
    },
    "semantic.action": {
        "ru": "действие: status, build, reindex, search, clear или download-model",
        "en": "action: status, build, reindex, search, clear, or download-model",
    },
    "semantic.project-path": {
        "ru": "каталог проекта 1С (можно указывать несколько раз); без флага используются проекты из EDT_BRIDGE_WORKSPACE",
        "en": "1C project directory (repeatable); defaults to projects discovered in EDT_BRIDGE_WORKSPACE",
    },
    "semantic.feature-path": {
        "ru": "каталог со сценариями Gherkin .feature (можно указывать несколько раз)",
        "en": "directory with Gherkin .feature files (repeatable)",
    },
    "semantic.doc-path": {
        "ru": "каталог с документацией Markdown .md (можно указывать несколько раз)",
        "en": "directory with Markdown .md files (repeatable)",
    },
    "semantic.scope": {
        "ru": "охват методов BSL: export_no_forms (по умолчанию), export или all",
        "en": "BSL indexing scope: export_no_forms (default), export, or all",
    },
    "semantic.query": {
        "ru": "текст поискового запроса для действия search",
        "en": "search query text for the search action",
    },
    "semantic.mode": {
        "ru": "режим ранжирования для search: auto (по умолчанию), hybrid, vector или keyword",
        "en": "ranking mode for search: auto (default), hybrid, vector, or keyword",
    },
    "semantic.source": {
        "ru": "фильтр источника: all (по умолчанию), bsl, feature, docs или metadata",
        "en": "source filter: all (default), bsl, feature, docs, or metadata",
    },
    "semantic.visibility": {
        "ru": "фильтр видимости BSL: all (по умолчанию), publicApi, internalApi или exported",
        "en": "BSL visibility filter: all (default), publicApi, internalApi, or exported",
    },
    "semantic.limit": {
        "ru": "максимум результатов для search, 1-50 (по умолчанию 10)",
        "en": "maximum results for search, 1-50 (default 10)",
    },
    "semantic.no-embed": {
        "ru": "при build или reindex построить только ключевой индекс SQLite FTS5 без вычисления векторов",
        "en": "for build or reindex, build only the SQLite FTS5 keyword index without computing vectors",
    },
    "semantic.audit": {
        "ru": "при build или reindex добавить в SQLite слой аудита: все методы (включая неэкспортные и формы) с телами, объекты и реквизиты из .mdo и статический граф вызовов без векторизации тел",
        "en": "for build or reindex, populate the offline SQLite audit layer (all methods including private and forms with bodies, .mdo metadata objects and attributes, and static call graph) without embedding bodies",
    },
    "semantic.embed-metadata": {
        "ru": "при сборке с --audit также добавить краткие карточки объектов метаданных (source=metadata) в таблицу семантического поиска",
        "en": "when building with --audit, also index compact metadata object cards (source=metadata) into the semantic search table",
    },
    "semantic.clear-vectors": {
        "ru": "при clear дополнительно удалить общий кэш векторов машины",
        "en": "for clear, also remove the machine-wide vector cache",
    },
    "semantic.model-dir": {
        "ru": "каталог назначения для download-model (по умолчанию каталог модели в кэше)",
        "en": "destination directory for download-model (defaults to the model directory in the cache)",
    },
    "semantic.base-url": {
        "ru": "базовый URL зеркала для download-model (переопределяет EDT_BRIDGE_SEMANTIC_MODEL_URL)",
        "en": "mirror base URL for download-model (overrides EDT_BRIDGE_SEMANTIC_MODEL_URL)",
    },
    "update.epilog": {
        "ru": """С параметром --version команда берет jar по тегу vX.Y.Z на GitHub и обвязку с PyPI.
Параметры --version и --from нельзя сочетать с --plugins-only.
Параметр --from также несовместим с --jar-only.

После обновления перезапустите EDT для загрузки jar и клиент MCP для загрузки обвязки.

Плагины обвязки обновляются через pip из своих источников установки. Для реестра
пакетов можно указать адрес в переменной EDT_BRIDGE_PLUGIN_INDEX.

Код 0 означает, что все выбранные операции выполнены. Код 1 означает, что
обновление jar или обвязки не удалось либо не удалась ни одна операция.
Код 2 означает ошибку аргументов или сбой только при обновлении плагинов обвязки.""",
        "en": """With --version, the command gets the jar from the vX.Y.Z tag on GitHub and the wrapper from PyPI.
Both --version and --from require a mode other than --plugins-only.
The --from option also requires a mode other than --jar-only.

Restart EDT to load the updated jar and restart the MCP client to load the wrapper.

Wrapper plugins are updated through pip from their installation sources. Use
EDT_BRIDGE_PLUGIN_INDEX to set the package index URL.

Exit code 0 means all selected steps succeeded. Code 1 means the jar or wrapper
update failed, or none of the selected steps succeeded. Code 2 means the arguments
are invalid or only the wrapper plugin step failed.""",
    },
}


def _system_lang() -> str | None:
    code = ""
    try:
        code = _locale.getlocale()[0] or ""
    except (ValueError, TypeError):
        pass
    code = (code or os.environ.get("LC_ALL") or os.environ.get("LANG") or "").lower()
    # "ru_RU.UTF-8" and Windows' "Russian_Russia" both start with the language code.
    for lang in LANGS:
        if code.startswith(lang):
            return lang
    return None


def current_lang() -> str:
    env = os.environ.get(ENV_LANG, "").strip().lower()
    if env in LANGS:
        return env
    return _system_lang() or DEFAULT_LANG


def t(key: str) -> str:
    """The message for the key in the current language. An unknown key is returned as is."""
    entry = MESSAGES.get(key)
    if entry is None:
        return key
    return entry.get(current_lang()) or entry[DEFAULT_LANG]


class ArgumentParser(_argparse.ArgumentParser):
    """An ArgumentParser whose own `-h/--help` and group titles are translated.

    argparse takes those strings from its gettext catalog, i.e. always in English: in a
    Russian help screen the `-h, --help` line and the group headings stayed in the wrong
    language.
    """

    def __init__(self, *args, add_help: bool = True, **kwargs) -> None:
        super().__init__(*args, add_help=False, **kwargs)
        self._positionals.title = t("group.positional")
        self._optionals.title = t("group.options")
        if add_help:
            self.add_argument("-h", "--help", action="help", help=t("help"))
