---
title: "Команды"
description: "Справочник команд обвязки edt-bridge-mcp: вызов инструмента из командной строки, список инструментов, состояние моста и самообновление."
sidebar:
  label: Команды
  order: 3
---

<!-- Собрано из вывода `edt-bridge-mcp --help` скриптом scripts/gen-cli-docs.py. Не редактировать вручную. -->

Обвязка `edt-bridge-mcp` работает как stdio MCP-сервер для клиента. Из командной строки можно проверить состояние моста, получить список инструментов и вызвать инструмент без запуска агента.

Без команды обвязка работает как MCP-сервер. Команды работы с мостом используют тот же экземпляр EDT. `check`, `run-update`, `test-form` и `unit-tests` запускают отдельные процессы платформы без старта EDT.

Для вызовов инструментов код возврата **1** означает, что мост не запустился или аргументы неверны. Код **2** означает, что инструмент выполнился и вернул ошибку.

## Без команды: запуск MCP-сервера

MCP-сервер stdio для плагина edt-bridge к 1С:EDT: передает запросы в запущенную EDT и запускает headless EDT при отсутствии работающей среды.

```bash
usage: edt-bridge-mcp [опции]                   (без команды: запуск MCP-сервера)
       edt-bridge-mcp <команда> [опции]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

**Команды**

| Команда | Описание |
|---|---|
| `call <инструмент>` | вызвать один инструмент моста и напечатать ответ |
| `tools` | перечислить инструменты запущенного моста |
| `start` | запустить headless EDT и дождаться готовности моста |
| `status` | состояние моста без его запуска |
| `doctor` | проверить, что мешает мосту работать, без моста |
| `wait-ready` | дождаться загрузки моделей проектов |
| `shutdown` | штатно завершить EDT, обслуживающую мост |
| `gui` | остановить headless и открыть клиентскую EDT |
| `plugins` | перечислить плагины обвязки и их инструменты |
| `workspace` | упаковать, восстановить и сверить рабочую область EDT |
| `validate` | проверить проекты через неинтерактивный запуск 1cedtcli |
| `export` | выгрузить проект в XML-файлы конфигурации через 1cedtcli |
| `change-platform-version перевести проект на другую версию платформы (EDT 2027.1+)` |  |
| `clean-refs` | очистить битые ссылки в проекте через 1cedtcli (EDT 2027.1+) |
| `fix-form-ids` | исправить идентификаторы элементов форм через 1cedtcli (EDT 2027.1+) |
| `check` | быстро проверить конфигурацию или расширение через ibcmd без EDT |
| `run-update` | запустить обработчики обновления ИБ через 1cv8 ENTERPRISE |
| `test-form` | проверить форму и результат сценария в тестовой базе |
| `unit-tests` | выполнить тесты YAXUnit расширений в копии тестовой базы |
| `semantic` | локальный семантический индекс и поиск по BSL и Gherkin без EDT |
| `self-update` | обновить jar плагина и саму обвязку |

Опции команды: edt-bridge-mcp &lt;команда&gt; `--help`. Опции подключения относятся к серверу MCP и командам работы с мостом.

## `edt-bridge-mcp call`

Вызвать один инструмент моста и напечатать результат.

```bash
usage: edt-bridge-mcp call [-h] [--json JSON | --json-file PATH | --stdin]
                           [--project-path PATH] [--ephemeral] [--raw] [--workspace
                           WORKSPACE] [--edt-dir EDT_DIR] [--port PORT] [--start-timeout
                           START_TIMEOUT] [--no-autostart] [--allow-empty-workspace]
                           [--heap HEAP] [--vmargs OPTIONS] [--version] tool
```

**Аргументы**

| Параметр | Описание |
|---|---|
| `tool` | имя инструмента, например edt_projects (перечень: edt-bridge-mcp tools) |

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--json JSON` | аргументы инструмента объектом JSON |
| `--json-file, --args-file PATH` | читать объект JSON из файла в UTF-8; этот способ подходит для аргументов с неанглийским текстом на Windows |
| `--stdin` | читать объект JSON из потока ввода |
| `--project-path PATH` | путь к каталогу проекта для разового вызова без `--workspace`: ищет запущенный мост с этим проектом или (при включенном автозапуске либо `--ephemeral`) поднимает временную рабочую область |
| `--ephemeral` | явно разрешить временную изолированную рабочую область и мост для `--project-path`, выполнить вызов, затем штатно остановить мост и удалить временный каталог |
| `--raw` | напечатать сырой JSON-результат вместо текста, который вернул инструмент |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

Аргументы инструмента принимаются из `--json`, файла (`--json-file` / `--args-file`) или потока ввода (`--stdin`). На Windows передавать кириллицу в файле: консольная кодировка может исказить аргументы командной строки.

## `edt-bridge-mcp tools`

Перечислить инструменты запущенного моста.

```bash
usage: edt-bridge-mcp tools [-h] [--raw] [--workspace WORKSPACE] [--edt-dir EDT_DIR]
                            [--port PORT] [--start-timeout START_TIMEOUT]
                            [--no-autostart] [--allow-empty-workspace] [--heap HEAP]
                            [--vmargs OPTIONS] [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--raw` | напечатать сырой JSON-результат вместо текста, который вернул инструмент |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp start`

Запустить headless EDT (или подключиться к работающему мосту этой рабочей области) и вывести ответ /status. Поднимает headless EDT даже при EDT_BRIDGE_AUTOSTART=0, если не передан `--no-autostart`. С флагом `--allow-empty-workspace` команда завершается сразу после ответа /status даже в пустой рабочей области.

```bash
usage: edt-bridge-mcp start [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR] [--port
                            PORT] [--start-timeout START_TIMEOUT] [--no-autostart]
                            [--allow-empty-workspace] [--heap HEAP] [--vmargs OPTIONS]
                            [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp status`

Состояние запущенного моста и версия JAR в dropins. Команда сообщает в stderr о расхождении версий обвязки и плагина. С `--all` она проверяет каждый найденный мост.

```bash
usage: edt-bridge-mcp status [-h] [--all] [--ports PORTS] [--workspace WORKSPACE]
                             [--edt-dir EDT_DIR] [--port PORT] [--start-timeout
                             START_TIMEOUT] [--no-autostart] [--allow-empty-workspace]
                             [--heap HEAP] [--vmargs OPTIONS] [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--all` | проверить все порты диапазона без фильтра рабочей области и запуска EDT |
| `--ports PORTS` | порты для `--all`, через запятую или диапазон: 8770,8772-8774 (до 128 портов) |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

`edt-bridge-mcp status --all` опрашивает диапазон обнаружения мостов без запуска EDT. `--ports 8770,8771` задает порты явно. Для каждого моста возвращаются workspace, порт, версия jar, версия продукта EDT и готовность проектов. Недоступные порты и другие HTTP-сервисы отмечаются отдельно от работающего моста.

## `edt-bridge-mcp doctor`

Проверить, что мешает мосту работать: jar в dropins и права на него, какие версии моста регистрируют области конфигурации EDT, запущена ли EDT от администратора, ошибки загрузки плагина в журнале рабочей области. Мост и EDT для этого не нужны: команда ничего не запускает и не меняет. Найденные проблемы и способы их исправить выводятся в stderr, код выхода 1. То, что EDT исправит сама при следующем запуске, например запись прежнего jar сразу после self-update, выводится туда же с пометкой note и на код выхода не влияет.

```bash
usage: edt-bridge-mcp doctor [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR] [--port
                             PORT] [--start-timeout START_TIMEOUT] [--no-autostart]
                             [--allow-empty-workspace] [--heap HEAP] [--vmargs OPTIONS]
                             [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp wait-ready`

Дождаться загрузки моделей проектов EDT (modelReady). При необходимости запускает headless EDT. Код 0 - проекты готовы, 1 - EDT не запущена или завершилась, 2 - срок истек, а EDT еще загружается.

```bash
usage: edt-bridge-mcp wait-ready [-h] [--project NAME] [--timeout TIMEOUT] [--interval
                                 INTERVAL] [--workspace WORKSPACE] [--edt-dir EDT_DIR]
                                 [--port PORT] [--start-timeout START_TIMEOUT]
                                 [--no-autostart] [--allow-empty-workspace] [--heap
                                 HEAP] [--vmargs OPTIONS] [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--project NAME` | проект, которого нужно дождаться; можно повторять. Без флага ожидаются все открытые проекты EDT |
| `--timeout TIMEOUT` | сколько секунд ждать (по умолчанию 3600) |
| `--interval INTERVAL` | пауза между опросами в секундах (по умолчанию 5) |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp shutdown`

Штатно завершить EDT, обслуживающую мост, - вместо taskkill по процессам. Headless обвязка поднимет заново при следующем вызове; GUI без `--force` не трогается.

```bash
usage: edt-bridge-mcp shutdown [-h] [--force] [--no-wait] [--workspace WORKSPACE]
                               [--edt-dir EDT_DIR] [--port PORT] [--start-timeout
                               START_TIMEOUT] [--no-autostart] [--allow-empty-workspace]
                               [--heap HEAP] [--vmargs OPTIONS] [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--force` | разрешить завершение GUI EDT; без этого флага завершение GUI запрещено |
| `--no-wait` | не ждать остановки (по умолчанию ожидание закрытия порта составляет до 60 секунд) |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp gui`

Передать рабочую область клиентской EDT: остановить headless, дождаться, пока его процессы действительно исчезнут, и запустить окно EDT на той же рабочей области. Обвязка не запускает headless EDT при выполнении команды.

```bash
usage: edt-bridge-mcp gui [-h] [--force] [--timeout TIMEOUT] [--workspace WORKSPACE]
                          [--edt-dir EDT_DIR] [--port PORT] [--start-timeout
                          START_TIMEOUT] [--no-autostart] [--allow-empty-workspace]
                          [--heap HEAP] [--vmargs OPTIONS] [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--force` | завершить headless принудительно, если он не остановился за отведенное время |
| `--timeout TIMEOUT` | сколько секунд ждать завершения headless (по умолчанию 90) |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp plugins`

Перечислить плагины обвязки: пакеты, точки расширения и добавленные ими инструменты. Плагины установлены в окружении обвязки (pipx inject), мост для этой команды не нужен.

```bash
usage: edt-bridge-mcp plugins [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR] [--port
                              PORT] [--start-timeout START_TIMEOUT] [--no-autostart]
                              [--allow-empty-workspace] [--heap HEAP] [--vmargs OPTIONS]
                              [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp workspace`

Готовая рабочая область EDT: pack упаковывает рабочую область остановленной EDT в архив tar с временами изменения, restore восстанавливает ее по тому же пути, checks сохраняет замечания EDT по проектам в файл (`--output`) или сравнивает с ним (`--compare`). Журналы .metadata с командной строкой EDT в архив не попадают.

```bash
usage: edt-bridge-mcp workspace [-h] [--archive PATH] [--output PATH] [--compare PATH]
                                [--project NAME] [--object FQN] [--wait WAIT]
                                [--workspace WORKSPACE] [--edt-dir EDT_DIR] [--port
                                PORT] [--start-timeout START_TIMEOUT] [--no-autostart]
                                [--allow-empty-workspace] [--heap HEAP] [--vmargs
                                OPTIONS] [--version] {pack,restore,checks}
```

**Аргументы**

| Параметр | Описание |
|---|---|
| `{pack,restore,checks}` | действие: pack, restore или checks |

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--archive PATH` | архив рабочей области: .tar, .tar.gz или .tar.zst (Python 3.14 и новее) |
| `--output PATH` | checks: новый файл для сохранения замечаний |
| `--compare PATH` | checks: файл сохраненных замечаний для сравнения; код 2, если замечания различаются |
| `--project NAME` | checks: проект для проверки; можно повторять. Без флага проверяются все открытые проекты EDT |
| `--object FQN` | checks: объект метаданных, замечания которого сравниваются, например Document.Order; можно повторять. Без флага проверяется проект целиком, что на большой конфигурации упирается в предел числа замечаний |
| `--wait WAIT` | checks: сколько секунд ждать завершения проверки каждого проекта (по умолчанию 600) |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp validate`

Выполнить проверку проектов через неинтерактивный запуск 1cedtcli `-command` validate с закрытым потоком ввода, проверкой версии Java и ограничением времени выполнения.

```bash
usage: edt-bridge-mcp validate [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR]
                               [--output PATH] [--project NAME] [--project-path PATH]
                               [--timeout TIMEOUT] [--json] [--heap HEAP] [--vmargs
                               OPTIONS] [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--workspace WORKSPACE` | рабочая область EDT; обязательна для `--project`. При `--project-path` без флага и EDT_BRIDGE_WORKSPACE создается и удаляется временная рабочая область |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--output PATH` | файл отчета проверки, передаваемый в `--file` команды validate; без флага создается временный TSV-файл, его содержимое возвращается в ответе и файл удаляется |
| `--project NAME` | имя проекта в рабочей области для проверки (`--project-name-list`); можно повторять |
| `--project-path PATH` | путь к каталогу проекта для проверки (`--project-list`); можно повторять |
| `--timeout TIMEOUT` | предел времени выполнения 1cedtcli в секундах (по умолчанию 600) |
| `--json` | вывести результат в формате JSON (JSON используется по умолчанию; флаг принимается для совместимости) |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp export`

Выгрузить проект EDT в XML-файлы конфигурации через неинтерактивный запуск 1cedtcli `-command` export с закрытым потоком ввода, проверкой версии Java и ограничением времени выполнения.

```bash
usage: edt-bridge-mcp export [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR] [--out
                             PATH] [--project NAME] [--project-path PATH] [--timeout
                             TIMEOUT] [--json] [--heap HEAP] [--vmargs OPTIONS]
                             [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--workspace WORKSPACE` | рабочая область EDT; обязательна для `--project`. При `--project-path` без флага и EDT_BRIDGE_WORKSPACE создается и удаляется временная рабочая область |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--out, --output, --configuration-files PATH` | целевой каталог для выгрузки XML-файлов конфигурации (синонимы `--output`, `--configuration-files`); создается при необходимости |
| `--project NAME` | имя проекта в рабочей области для выгрузки (`--project-name`) |
| `--project-path PATH` | путь к каталогу проекта для выгрузки (`--project`) |
| `--timeout TIMEOUT` | предел времени выполнения 1cedtcli в секундах (по умолчанию 600) |
| `--json` | вывести результат в формате JSON (JSON используется по умолчанию; флаг принимается для совместимости) |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp change-platform-version`

Перевести проект конфигурации (и при необходимости его расширения) на другую версию платформы 1С:Предприятия через неинтерактивный запуск 1cedtcli `-command` changePlatformVersion (требуется 1C:EDT 2027.1+).

```bash
usage: edt-bridge-mcp change-platform-version [-h] [--workspace WORKSPACE] [--edt-dir
                                              EDT_DIR] [--project NAME]
                                              [--target-version VERSION] [--resume]
                                              [--discard] [--strict-conversion]
                                              [--change-compatibility-mode]
                                              [--use-fast-ibcmd] [--with-extensions]
                                              [--extension NAME] [--timeout TIMEOUT]
                                              [--json] [--heap HEAP] [--vmargs OPTIONS]
                                              [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--workspace WORKSPACE` | рабочая область EDT, содержащая проект (обязательна) |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--project NAME` | имя проекта конфигурации в рабочей области (`--project`) |
| `--target-version VERSION` | целевая версия платформы, например 8.5.1 или 8.3.27 (обязательна без `--resume`/`--discard`) |
| `--resume` | продолжить прерванный перевод версии платформы (`--resume` true) |
| `--discard` | отменить прерванный перевод и удалить его временные файлы (`--discard` true) |
| `--strict-conversion` | строгий перевод: удалять файлы, отсутствующие в новом дереве (`--strict-conversion` true) |
| `--change-compatibility-mode` | изменить режим совместимости конфигурации через временную ИБ (`--change-compatibility-mode` true) |
| `--use-fast-ibcmd` | ускорить операции с временной ИБ через ibcmd (`--use-fast-ibcmd` true) |
| `--with-extensions` | перевести вместе с конфигурацией все ее расширения той же версии (`--with-extensions` true) |
| `--extension NAME` | имя расширения для совместного перевода (можно указывать несколько раз) |
| `--timeout TIMEOUT` | предел времени выполнения 1cedtcli в секундах (по умолчанию 1800) |
| `--json` | вывести результат в формате JSON (JSON используется по умолчанию; флаг принимается для совместимости) |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp clean-refs`

Найти и очистить некорректные ссылки в проекте через 1cedtcli `-command` experimental:clean-refs (требуется 1C:EDT 2027.1+). По умолчанию выполняется пробный запуск (`--dry-run` true); для фактического удаления передайте `--apply`.

```bash
usage: edt-bridge-mcp clean-refs [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR]
                                 [--project NAME] [--apply] [--verbose]
                                 [--clean-spreadsheets] [--timeout TIMEOUT] [--json]
                                 [--heap HEAP] [--vmargs OPTIONS] [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--workspace WORKSPACE` | рабочая область EDT, содержащая проект (обязательна) |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--project NAME` | имя проекта в рабочей области |
| `--apply` | фактически удалить найденные битые ссылки (без флага передается `--dry-run` true) |
| `--verbose` | выводить список обрабатываемых ссылок в консоль (`--verbose` true) |
| `--clean-spreadsheets` | дополнительно очищать табличные документы (`--clean-spreadsheets` true; медленнее) |
| `--timeout TIMEOUT` | предел времени выполнения 1cedtcli в секундах (по умолчанию 600) |
| `--json` | вывести результат в формате JSON (JSON используется по умолчанию; флаг принимается для совместимости) |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp fix-form-ids`

Исправить дублирующиеся и отсутствующие идентификаторы элементов форм через неинтерактивный запуск 1cedtcli `-command` fix-form-element-ids (требуется 1C:EDT 2027.1+).

```bash
usage: edt-bridge-mcp fix-form-ids [-h] [--workspace WORKSPACE] [--edt-dir EDT_DIR]
                                   [--project NAME] [--project-path PATH] [--timeout
                                   TIMEOUT] [--json] [--heap HEAP] [--vmargs OPTIONS]
                                   [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--workspace WORKSPACE` | рабочая область EDT; обязательна для `--project`. При `--project-path` без флага и EDT_BRIDGE_WORKSPACE создается и удаляется временная рабочая область |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--project NAME` | имя проекта в рабочей области (`--project-name`) |
| `--project-path PATH` | путь к каталогу проекта (`--project`) |
| `--timeout TIMEOUT` | предел времени выполнения 1cedtcli в секундах (по умолчанию 600) |
| `--json` | вывести результат в формате JSON (JSON используется по умолчанию; флаг принимается для совместимости) |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp check`

Быстрая локальная проверка конфигурации или расширения через ibcmd config check без запуска EDT. Для XML-выгрузки, .cf или .cfe создается одноразовая файловая база, которая удаляется после проверки.

```bash
usage: edt-bridge-mcp check [-h] [--xml-dir PATH | --cf PATH | --cfe PATH |
                            --project-path PATH] [--infobase PATH] [--extension NAME]
                            [--platform-bin PATH] [--user USER] [--password-env VAR]
                            [--timeout TIMEOUT] [--json] [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--xml-dir PATH` | каталог XML-выгрузки конфигурации с файлом Configuration.xml |
| `--cf PATH` | файл конфигурации .cf для загрузки во временную базу и проверки |
| `--cfe PATH` | файл расширения .cfe для загрузки во временную базу (или копию `--infobase`) и проверки |
| `--project-path PATH` | каталог проекта с выгруженным Configuration.xml для проверки через ibcmd |
| `--infobase PATH` | каталог файловой информационной базы с 1Cv8.1CD (проверяется напрямую или копируется при загрузке .cfe/.cf/XML) |
| `--extension NAME` | имя расширения для проверки (для `--cfe` по умолчанию берется имя файла без расширения) |
| `--platform-bin PATH` | каталог платформы с ibcmd; без флага выбирается из EDT_BRIDGE_TEST_PLATFORM или установленных версий 1С |
| `--user USER` | имя пользователя информационной базы для ibcmd |
| `--password-env VAR` | имя переменной окружения с паролем пользователя ИБ; значение пароля не попадает в вывод и отчет |
| `--timeout TIMEOUT` | предел времени выполнения ibcmd в секундах (по умолчанию 300) |
| `--json` | вывести результат в формате JSON (JSON используется по умолчанию; флаг принимается для совместимости) |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp run-update`

Запустить обработчики обновления информационной базы (или произвольную команду /C) через 1cv8 ENTERPRISE с перехватом /Out и жестким ограничением времени без запуска EDT.

```bash
usage: edt-bridge-mcp run-update [-h] [--platform-bin PATH] [--ib-path PATH]
                                 [--ib-server HOST] [--ib-ref NAME] [--connection-string
                                 STR] [--user USER] [--password-env VAR] [--command
                                 TEXT] [--execute PATH] [--uc CODE] [--timeout TIMEOUT]
                                 [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--platform-bin PATH` | каталог платформы с 1cv8; без флага выбирается из EDT_BRIDGE_TEST_PLATFORM или установленных версий 1С |
| `--ib-path PATH` | каталог файловой информационной базы (/F) |
| `--ib-server HOST` | адрес сервера кластера 1С для клиент-серверной базы (вместе с `--ib-ref`, ключ /S) |
| `--ib-ref NAME` | имя информационной базы на сервере кластера (вместе с `--ib-server`, ключ /S) |
| `--connection-string STR` | произвольная строка соединения с информационной базой (/IBConnectionString) |
| `--user USER` | имя пользователя информационной базы (/N) |
| `--password-env VAR` | имя переменной окружения с паролем пользователя ИБ (/P); значение пароля маскируется в отчете |
| `--command TEXT` | строка параметра запуска /C (по умолчанию ЗапуститьОбновлениеИнформационнойБазы; ЗавершитьРаботуСистемы) |
| `--execute PATH` | путь к внешней обработке .epf для запуска при старте (/Execute) |
| `--uc CODE` | код разрешения начала работы заблокированной базы (/UC) |
| `--timeout TIMEOUT` | предел времени выполнения 1cv8 в секундах (по умолчанию 600) |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp test-form`

В изолированном Linux проверить форму EPF, ERF или объекта конфигурации в явно выбранной файловой тестовой базе.

```bash
usage: edt-bridge-mcp test-form [-h] [--platform-bin PLATFORM_BIN] [--test-infobase
                                TEST_INFOBASE] --scope {empty,fixture,application}
                                [--epf EPF | --erf ERF | --navigation-link
                                NAVIGATION_LINK] [--print-form PRINT_FORM]
                                [--assigned-command ASSIGNED_COMMAND] [--form-parameters
                                FORM_PARAMETERS] [--form FORM] [--form-title FORM_TITLE]
                                (--button BUTTON | --scenario SCENARIO)
                                [--expect-message EXPECT_MESSAGE] [--user USER]
                                [--password-env VAR] [--extension NAME=PATH]
                                [--web-client] [--web-url URL] [--allow-external-stand]
                                [--in-place] [--interface {taxi,v85}] [--screen SCREEN]
                                [--width WIDTH] [--height HEIGHT] [--crop-to-form]
                                [--collapse-empty] --output-dir OUTPUT_DIR [--timeout
                                TIMEOUT] [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--platform-bin PLATFORM_BIN` | каталог платформы с исполняемыми файлами 1cv8 и ibcmd |
| `--test-infobase TEST_INFOBASE` | каталог выделенной файловой тестовой базы с файлом 1Cv8.1CD |
| `--scope {empty,fixture,application}` | область проверки: пустая база (empty), контрольная конфигурация (fixture) или прикладное окружение (application) |
| `--epf EPF` | файл проверяемой внешней обработки |
| `--erf ERF` | файл проверяемого внешнего отчета |
| `--navigation-link NAVIGATION_LINK` | внутренняя навигационная ссылка e1cib/ (e1cib/data/, e1cib/list/, e1cib/app/, e1cib/command/, e1cib/navigationpoint/) в тестовой базе |
| `--print-form PRINT_FORM` | запустить внешнюю печатную форму БСП (Вид=ПечатнаяФорма) через Печать(...) и ОбщаяФорма.ПечатьДокументов: true либо JSON {"command"?: "...", "objects"?: ["e1cib/data/..."]} |
| `--assigned-command ASSIGNED_COMMAND` | запустить назначаемую команду БСП из СведенияОВнешнейОбработке().Команды с объектами назначения: true либо JSON {"command"?: "...", "objects"?: ["e1cib/data/..."]} |
| `--form-parameters FORM_PARAMETERS` | JSON-объект параметров для ОткрытьФорму (строки e1cib/data/... преобразуются в ссылки 1С) |
| `--form FORM` | полное имя управляемой формы (FQN), например Catalog.Items.Form.ItemForm, DataProcessor.Tool.Form.Form, CommonForm.Settings или ExternalReport.Sales.Form |
| `--form-title FORM_TITLE` | заголовок окна формы в клиенте; * и ? – знаки подстановки. Окно формы объекта дописывает к заголовку представление объекта, поэтому передавать шаблон вида "Заголовок*". Без флага форма ищется по имени из `--form` |
| `--button BUTTON` | устаревший сокращенный вариант: точный заголовок кнопки (преобразуется в сценарий steps с click) |
| `--scenario SCENARIO` | файл JSON со сценарием ввода, команд и проверок наблюдаемого результата |
| `--expect-message EXPECT_MESSAGE` | устаревший параметр для `--button`: точное новое сообщение (преобразуется в шаг assert_messages) |
| `--user USER` | имя пользователя тестовой базы или внешнего веб-стенда |
| `--password-env VAR` | имя переменной окружения с паролем для входа на внешний веб-стенд (`--web-url`); само значение не выводится |
| `--extension NAME=PATH` | расширение конфигурации (.cfe) для загрузки в копию тестовой базы перед запуском клиента: имя расширения в проекте и путь к .cfe; можно повторять |
| `--web-client` | открыть форму в веб-клиенте: описать ее текстом в webForm и сохранить снимок, с маской при EDT_BRIDGE_PII |
| `--web-url URL` | адрес уже опубликованного внешнего веб-стенда 1С (http:// или https:// без учетных данных в адресе); требует `--allow-external-stand` и `--scenario` |
| `--allow-external-stand` | явное согласие на подключение к внешнему веб-стенду по `--web-url` без копирования локальной базы и запуска Apache |
| `--in-place` | работать с `--test-infobase` напрямую без копирования 1Cv8.1CD (ТОЛЬКО для уже изолированной одноразовой копии базы; база меняется на месте и не удаляется) |
| `--interface {taxi,v85}` | вариант интерфейса клиента: taxi (Такси) или v85 (Версия 8.5); без флага используется настройка конфигурации |
| `--screen SCREEN` | разрешение экрана или профиль настольного экрана (desktop/fhd 1920x1080, laptop/hd 1366x768, wxga 1280x800, sxga 1280x1024, wxga+ 1440x900, hd+ 1600x900, wuxga 1920x1200, qhd/2k 2560x1440, uhd/4k 3840x2160 либо ШxВ, например 390x844) |
| `--width WIDTH` | ширина области просмотра веб-клиента или экрана Xvfb в пикселях, от 240 до 7680 (по умолчанию 1280; переопределяет ширину из `--screen`) |
| `--height HEIGHT` | высота области просмотра веб-клиента или экрана Xvfb в пикселях, от 240 до 4320 (по умолчанию 900; переопределяет высоту из `--screen`) |
| `--crop-to-form` | обрезать снимок до области активной формы без панелей клиента и пустых полей Xvfb |
| `--collapse-empty` | схлопывать высокие пустые вертикальные области снимка двойной волнистой линией разрыва |
| `--output-dir OUTPUT_DIR` | новый каталог для отчета JSON и снимка PNG; недостающие родительские каталоги создаются |
| `--timeout TIMEOUT` | предел времени проверки в секундах, по умолчанию 120 |
| `--version` | показать версию и выйти |

Запускайте проверку в изолированном Linux-окружении с `1cv8`, `ibcmd`, `Xvfb` и `libX11`. Укажите одноразовую файловую базу и одну цель: `--epf`, `--erf` или `--navigation-link`. Для EPF и ERF с назначенной формой укажите ее полное имя. Для ERF с основной СКД и без назначенной формы используйте `ExternalReport.<Имя>.Form`. Для объекта конфигурации обязателен `--scenario`. Повторяемый параметр `--extension NAME=PATH` загружает и применяет собранные расширения `.cfe` в свежую копию базы через `ibcmd` перед запуском клиента, не меняя исходную базу.

JSON-сценарий проверяет фактические поля, ячейки табличного документа и число новых сообщений. Фаза `reopen` открывает ту же цель в новой сессии для чтения сохраненного состояния. Команда записывает `result.json`, снимок каждой фазы, когда доступен экран клиента, и отчеты для CI `junit.xml` и `allure-results/`. Настройка защиты от опасных действий остается за владельцем тестового окружения; CLI ее не меняет.

Флаг `--button` (и `--expect-message`) устарел и на входе преобразуется в стандартный сценарий `steps` (`click` + `assert_messages` или `read_form`); для новых проверок используйте `--scenario`. Предел времени включает подготовку и все фазы; завершение процессов имеет отдельный короткий срок. Подготовка, формат сценария и примеры приведены в [руководстве по проверке форм](/ru/native-forms).

## `edt-bridge-mcp unit-tests`

В изолированном Linux загрузить собранные расширения в копию файловой тестовой базы и выполнить их тесты YAXUnit.

```bash
usage: edt-bridge-mcp unit-tests [-h] --platform-bin PLATFORM_BIN --test-infobase
                                 TEST_INFOBASE --extension NAME=PATH [--module MODULE]
                                 [--test MODULE.TEST[.CONTEXT]] [--user USER]
                                 --output-dir OUTPUT_DIR [--timeout TIMEOUT] [--version]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--platform-bin PLATFORM_BIN` | каталог платформы с исполняемыми файлами 1cv8 и ibcmd |
| `--test-infobase TEST_INFOBASE` | каталог файловой тестовой базы с расширением YAXUNIT; сама база не меняется, тесты идут в ее копии |
| `--extension NAME=PATH` | расширение для загрузки в копию: имя расширения в проекте и путь к .cfe; можно повторять |
| `--module MODULE` | выполнить только тесты этого модуля; можно повторять |
| `--test MODULE.TEST[.CONTEXT]` | выполнить только этот тест: Модуль.Тест или Модуль.Тест.Контекст; можно повторять |
| `--user USER` | пользователь тестовой базы для ibcmd и клиента |
| `--output-dir OUTPUT_DIR` | новый каталог для отчета JSON, отчета jUnit и лога YAXUnit; недостающие родительские каталоги создаются |
| `--timeout TIMEOUT` | предел времени запуска в секундах, по умолчанию 300 |
| `--version` | показать версию и выйти |

Запускайте команду в том же изолированном Linux-окружении, что и `test-form`. В тестовой базе заранее должен быть загружен YAXUnit (расширение `YAXUNIT`). Команда копирует `1Cv8.1CD` базы, загружает в копию расширения `--extension` и выполняет их тесты, сама база не меняется. `NAME` – имя расширения в его проекте.

Команда записывает `result.json`, отчеты `junit.xml` и `allure-results/` и лог `yaxunit.log`. Успех – хотя бы один выполненный тест и ни одного упавшего; иначе код **2**. Подготовка базы и поля результата описаны на странице [тестов YAXUnit](/ru/native-forms/unit-tests).

## `edt-bridge-mcp semantic`

Построение локального индекса, поиск по методам BSL и сценариям Gherkin и загрузка локальной модели эмбеддингов без запуска EDT.

```bash
usage: edt-bridge-mcp semantic [-h] [--project-path PATH] [--feature-path PATH]
                               [--doc-path PATH] [--scope {export_no_forms,export,all}]
                               [--query TEXT] [--mode {auto,hybrid,vector,keyword}]
                               [--source {all,bsl,feature,docs,metadata}] [--visibility
                               {all,publicApi,internalApi,exported}] [--limit LIMIT]
                               [--no-embed] [--audit] [--embed-metadata]
                               [--clear-vectors] [--model-dir PATH] [--base-url URL]
                               [--version]
                               {status,build,reindex,search,clear,download-model}
```

**Аргументы**

| Параметр | Описание |
|---|---|
| `{status,build,reindex,search,clear,download-model}` | действие: status, build, reindex, search, clear или download-model |

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--project-path PATH` | каталог проекта 1С (можно указывать несколько раз); без флага используются проекты из EDT_BRIDGE_WORKSPACE |
| `--feature-path PATH` | каталог со сценариями Gherkin .feature (можно указывать несколько раз) |
| `--doc-path PATH` | каталог с документацией Markdown .md (можно указывать несколько раз) |
| `--scope {export_no_forms,export,all}` | охват методов BSL: export_no_forms (по умолчанию), export или all |
| `--query TEXT` | текст поискового запроса для действия search |
| `--mode {auto,hybrid,vector,keyword}` | режим ранжирования для search: auto (по умолчанию), hybrid, vector или keyword |
| `--source {all,bsl,feature,docs,metadata}` | фильтр источника: all (по умолчанию), bsl, feature, docs или metadata |
| `--visibility {all,publicApi,internalApi,exported}` | фильтр видимости BSL: all (по умолчанию), publicApi, internalApi или exported |
| `--limit LIMIT` | максимум результатов для search, 1-50 (по умолчанию 10) |
| `--no-embed` | при build или reindex построить только ключевой индекс SQLite FTS5 без вычисления векторов |
| `--audit` | при build или reindex добавить в SQLite слой аудита: все методы (включая неэкспортные и формы) с телами, объекты и реквизиты из .mdo и статический граф вызовов без векторизации тел |
| `--embed-metadata` | при сборке с `--audit` также добавить краткие карточки объектов метаданных (source=metadata) в таблицу семантического поиска |
| `--clear-vectors` | при clear дополнительно удалить общий кэш векторов машины |
| `--model-dir PATH` | каталог назначения для download-model (по умолчанию каталог модели в кэше) |
| `--base-url URL` | базовый URL зеркала для download-model (переопределяет EDT_BRIDGE_SEMANTIC_MODEL_URL) |
| `--version` | показать версию и выйти |

## `edt-bridge-mcp self-update`

Обновить jar плагина в dropins EDT, обвязку в ее окружении и плагины обвязки.

```bash
usage: edt-bridge-mcp self-update [-h] [--jar-only | --pip-only | --plugins-only]
                                  [--from PATH | --version X.Y.Z] [--workspace
                                  WORKSPACE] [--edt-dir EDT_DIR] [--port PORT]
                                  [--start-timeout START_TIMEOUT] [--no-autostart]
                                  [--allow-empty-workspace] [--heap HEAP] [--vmargs
                                  OPTIONS]
```

**Параметры**

| Параметр | Описание |
|---|---|
| `-h, --help` | показать эту справку и выйти |
| `--jar-only` | обновить только jar плагина |
| `--pip-only` | обновить только обвязку |
| `--plugins-only` | обновить только плагины обвязки |
| `--from PATH` | установить обвязку из рабочей копии |
| `--version X.Y.Z` | установить указанную версию jar и обвязки или одного из них по выбранному режиму |
| `--workspace WORKSPACE` | рабочая область EDT для автозапуска headless |
| `--edt-dir EDT_DIR` | каталог установки EDT (папка с 1cedtcli и dropins); без флага определяется сам |
| `--port PORT` | порт моста (по умолчанию 8770, или auto для выбора свободного порта) |
| `--start-timeout START_TIMEOUT` | сколько секунд ждать поднимающийся мост |
| `--no-autostart` | не поднимать headless EDT ни при каких условиях |
| `--allow-empty-workspace` | считать мост готовым по ответу /status даже без открытых проектов в рабочей области |
| `--heap HEAP` | наибольший размер кучи JVM для автозапуска headless EDT, например 4096m или 6g |
| `--vmargs OPTIONS` | другие параметры JVM для автозапуска headless EDT через пробел; присоединять к флагу знаком =, потому что они начинаются с дефиса |

С параметром `--version` команда берет jar по тегу vX.Y.Z на GitHub и обвязку с PyPI. Параметры `--version` и `--from` нельзя сочетать с `--plugins-only`. Параметр `--from` также несовместим с `--jar-only`.

После обновления перезапустите EDT для загрузки jar и клиент MCP для загрузки обвязки.

Плагины обвязки обновляются через pip из своих источников установки. Для реестра пакетов можно указать адрес в переменной EDT_BRIDGE_PLUGIN_INDEX.

Код 0 означает, что все выбранные операции выполнены. Код 1 означает, что обновление jar или обвязки не удалось либо не удалась ни одна операция. Код 2 означает ошибку аргументов или сбой только при обновлении плагинов обвязки.
