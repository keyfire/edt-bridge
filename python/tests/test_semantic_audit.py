"""Tests for the offline audit layer (private/form methods with bodies, .mdo metadata, call graph)."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from edt_bridge_mcp import (
    cli,
    semantic_audit,
    semantic_embed,
    semantic_index,
    semantic_tools,
    server,
)


def _write_utf8(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class _CountingEmbedder(semantic_embed.Embedder):
    provider_name = "mock"
    model_id = "mock-audit-v1"
    dims = 4

    def __init__(self) -> None:
        self.encoded_texts: list[str] = []

    def encode_documents(self, texts, *, on_batch=None, cancel_check=None):
        out = []
        for idx, txt in enumerate(texts):
            self.encoded_texts.append(txt)
            out.append(semantic_embed.pack_f16([1.0, 0.2, 0.1, 0.0], self.dims))
            if on_batch:
                on_batch(idx + 1, len(texts))
        return out

    def encode_query(self, query: str) -> list[float]:
        return semantic_embed.unpack_f16(semantic_embed.pack_f16([1.0, 0.2, 0.1, 0.0], self.dims))


def _make_rich_project(root: Path) -> Path:
    proj = root / "AuditApp"

    # Global CommonModule
    _write_utf8(
        proj / "src" / "CommonModules" / "ГлобальныеУтилиты" / "ГлобальныеУтилиты.mdo",
        """<?xml version="1.0" encoding="UTF-8"?>
<mdclass:CommonModule xmlns:mdclass="http://g5.1c.ru/v8/dt/metadata/mdclass" uuid="11111111-1111-1111-1111-111111111111">
  <name>ГлобальныеУтилиты</name>
  <synonym><key>ru</key><value>Глобальные утилиты</value></synonym>
  <global>true</global>
  <server>true</server>
</mdclass:CommonModule>
""",
    )
    _write_utf8(
        proj / "src" / "CommonModules" / "ГлобальныеУтилиты" / "Module.bsl",
        """#Область ПрограммныйИнтерфейс
// Логирует аудит события.
Процедура ЗаписатьСобытиеАудита(Текст) Экспорт
    Сообщить(Текст);
КонецПроцедуры
#КонецОбласти
""",
    )

    # Regular CommonModule with public + private methods, comments/strings/New traps, dynamic exec
    _write_utf8(
        proj / "src" / "CommonModules" / "Ценообразование" / "Ценообразование.mdo",
        """<?xml version="1.0" encoding="UTF-8"?>
<mdclass:CommonModule xmlns:mdclass="http://g5.1c.ru/v8/dt/metadata/mdclass" uuid="22222222-2222-2222-2222-222222222222">
  <name>Ценообразование</name>
  <synonym><key>ru</key><value>Ценообразование</value></synonym>
  <comment>Расчет цен и скидок</comment>
  <server>true</server>
  <serverCall>true</serverCall>
</mdclass:CommonModule>
""",
    )
    _write_utf8(
        proj / "src" / "CommonModules" / "Ценообразование" / "Module.bsl",
        """#Область ПрограммныйИнтерфейс

// Рассчитывает итоговую цену товара.
Функция ПолучитьЦенуТовара(Товар, Дата) Экспорт
    // ФейковыйКомментарийВызов(123)
    СтрокаЗапроса = "ТекстСтрокаВызов(1)
        |МногострочныйВызов(2)";
    Парам = Новый Структура("Цена", 0);
    Базовая = ВнутреннийРасчетЦены(Товар, Дата);
    ЗаписатьСобытиеАудита("Расчет");
    Если СтрДлина(СтрокаЗапроса) > 0 Тогда
        Возврат Базовая;
    КонецЕсли;
    Возврат 0;
КонецФункции

#КонецОбласти

#Область СлужебныеПроцедурыИФункции

// Приватный помощник с маркером для поиска по телу.
Функция ВнутреннийРасчетЦены(Товар, Дата)
    СекретныйКоэффициент = 1.18;
    ЦенаМенеджера = Справочники.Номенклатура.НайтиЦенуПоУмолчанию(Товар);
    Пустая = Справочники.Номенклатура.ПустаяСсылка();
    Динамика = Вычислить("1 + 1");
    ЛокальныйВызов = Товар.НеизвестныйМетодОбъекта();
    Возврат ЦенаМенеджера * СекретныйКоэффициент;
КонецФункции

#КонецОбласти
""",
    )

    # Catalog with attributes, tabular section, form, manager module
    _write_utf8(
        proj / "src" / "Catalogs" / "Номенклатура" / "Номенклатура.mdo",
        """<?xml version="1.0" encoding="UTF-8"?>
<mdclass:Catalog xmlns:mdclass="http://g5.1c.ru/v8/dt/metadata/mdclass" uuid="33333333-3333-3333-3333-333333333333">
  <name>Номенклатура</name>
  <synonym><key>ru</key><value>Номенклатура и услуги</value></synonym>
  <comment>Справочник товаров</comment>
  <hierarchical>true</hierarchical>
  <hierarchyType>HierarchyFoldersAndItems</hierarchyType>
  <codeLength>11</codeLength>
  <descriptionLength>150</descriptionLength>
  <attributes uuid="33333333-0001-0001-0001-000000000001">
    <name>Артикул</name>
    <synonym><key>ru</key><value>Артикул товара</value></synonym>
    <type>
      <types>String</types>
      <stringQualifiers><length>50</length></stringQualifiers>
    </type>
    <indexing>Index</indexing>
  </attributes>
  <attributes uuid="33333333-0001-0001-0001-000000000002">
    <name>БазоваяЦена</name>
    <synonym><key>ru</key><value>Базовая цена</value></synonym>
    <type>
      <types>Number</types>
      <numberQualifiers><precision>15</precision><scale>2</scale></numberQualifiers>
    </type>
  </attributes>
  <tabularSections uuid="33333333-0002-0002-0002-000000000001">
    <name>Штрихкоды</name>
    <synonym><key>ru</key><value>Штрихкоды</value></synonym>
    <attributes uuid="33333333-0002-0002-0002-000000000002">
      <name>КодШтрихкода</name>
      <synonym><key>ru</key><value>Штрихкод</value></synonym>
      <type>
        <types>String</types>
        <stringQualifiers><length>32</length></stringQualifiers>
      </type>
    </attributes>
  </tabularSections>
</mdclass:Catalog>
""",
    )
    _write_utf8(
        proj / "src" / "Catalogs" / "Номенклатура" / "ManagerModule.bsl",
        """#Область ПрограммныйИнтерфейс
Функция НайтиЦенуПоУмолчанию(Товар) Экспорт
    Возврат 100;
КонецФункции
#КонецОбласти
""",
    )
    _write_utf8(
        proj / "src" / "Catalogs" / "Номенклатура" / "Forms" / "ФормаЭлемента" / "Form.form",
        """<?xml version="1.0" encoding="UTF-8"?>
<form:Form xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:form="http://g5.1c.ru/v8/dt/form">
  <handlers>
    <event>OnCreateAtServer</event>
    <name>ПриСозданииНаСервере</name>
  </handlers>
  <items xsi:type="form:FormField">
    <name>Артикул</name>
    <handlers>
      <event>OnChange</event>
      <name>АртикулПриИзменении</name>
    </handlers>
  </items>
  <formCommands>
    <name>ПересчитатьЦену</name>
    <action>ПересчитатьЦенуВыполнить</action>
  </formCommands>
</form:Form>
""",
    )
    _write_utf8(
        proj / "src" / "Catalogs" / "Номенклатура" / "Forms" / "ФормаЭлемента" / "Module.bsl",
        """&НаСервере
Процедура ПриСозданииНаСервере(Отказ, СтандартнаяОбработка)
    Цена = Ценообразование.ПолучитьЦенуТовара(Объект.Ссылка, ТекущаяДатаСеанса());
КонецПроцедуры

&НаКлиенте
Процедура АртикулПриИзменении(Элемент)
    ЭтотОбъект.ПересчитатьЦенуВыполнить(Неопределено);
КонецПроцедуры

&НаКлиенте
Процедура ПересчитатьЦенуВыполнить(Команда)
    // Спецмаркер формы ФормаПересчетЦенМаркер
    ОбновитьОтображениеДанных();
КонецПроцедуры
""",
    )

    # EventSubscription, ScheduledJob, HTTPService, Nested Subsystem
    _write_utf8(
        proj / "src" / "EventSubscriptions" / "ПроверкаЦенПриЗаписи" / "ПроверкаЦенПриЗаписи.mdo",
        """<?xml version="1.0" encoding="UTF-8"?>
<mdclass:EventSubscription xmlns:mdclass="http://g5.1c.ru/v8/dt/metadata/mdclass" uuid="44444444-4444-4444-4444-444444444444">
  <name>ПроверкаЦенПриЗаписи</name>
  <synonym><key>ru</key><value>Проверка цен при записи</value></synonym>
  <source><types>CatalogObject.Номенклатура</types></source>
  <event>BeforeWrite</event>
  <handler>CommonModule.Ценообразование.ПолучитьЦенуТовара</handler>
</mdclass:EventSubscription>
""",
    )
    _write_utf8(
        proj / "src" / "ScheduledJobs" / "НочнойПересчетЦен" / "НочнойПересчетЦен.mdo",
        """<?xml version="1.0" encoding="UTF-8"?>
<mdclass:ScheduledJob xmlns:mdclass="http://g5.1c.ru/v8/dt/metadata/mdclass" uuid="55555555-5555-5555-5555-555555555555">
  <name>НочнойПересчетЦен</name>
  <synonym><key>ru</key><value>Ночной пересчет цен</value></synonym>
  <methodName>CommonModule.Ценообразование.ПолучитьЦенуТовара</methodName>
  <use>true</use>
</mdclass:ScheduledJob>
""",
    )
    _write_utf8(
        proj / "src" / "HTTPServices" / "PriceApi" / "PriceApi.mdo",
        """<?xml version="1.0" encoding="UTF-8"?>
<mdclass:HTTPService xmlns:mdclass="http://g5.1c.ru/v8/dt/metadata/mdclass" uuid="66666666-6666-6666-6666-666666666666">
  <name>PriceApi</name>
  <synonym><key>ru</key><value>API цен</value></synonym>
  <rootURL>prices</rootURL>
  <urlTemplates uuid="66666666-0001-0001-0001-000000000001">
    <name>item</name>
    <template>/item/{id}</template>
    <methods uuid="66666666-0001-0001-0001-000000000002">
      <name>GET</name>
      <httpMethod>GET</httpMethod>
      <handler>itemGET</handler>
    </methods>
  </urlTemplates>
</mdclass:HTTPService>
""",
    )
    _write_utf8(
        proj / "src" / "HTTPServices" / "PriceApi" / "Module.bsl",
        """Функция itemGET(Запрос)
    Возврат Ценообразование.ПолучитьЦенуТовара(Неопределено, ТекущаяДата());
КонецФункции
""",
    )
    _write_utf8(
        proj / "src" / "Subsystems" / "Продажи" / "Subsystems" / "Цены" / "Цены.mdo",
        """<?xml version="1.0" encoding="UTF-8"?>
<mdclass:Subsystem xmlns:mdclass="http://g5.1c.ru/v8/dt/metadata/mdclass" uuid="77777777-7777-7777-7777-777777777777">
  <name>Цены</name>
  <synonym><key>ru</key><value>Цены</value></synonym>
</mdclass:Subsystem>
""",
    )
    return proj


def test_audit_layer_builds_methods_bodies_metadata_and_call_graph_without_embedding_private(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("EDT_BRIDGE_SEMANTIC_CACHE", str(tmp_path / "cache"))
    proj = _make_rich_project(tmp_path)
    embedder = _CountingEmbedder()
    pstatus = semantic_embed.ProviderStatus(True, "mock", embedder.model_id, embedder.dims, None)

    target = semantic_index.resolve_target(project_paths=[proj], scope="export_no_forms")
    built = semantic_index.build_index(
        target, audit=True, provider=embedder, provider_status=pstatus
    )
    assert built["ok"] is True
    # Only the 3 exported non-form methods are vectorized! Private + form methods stay out of vectors.
    assert built["totalItems"] == 3
    assert built["vectorsNewlyComputed"] == 3
    assert all("ВнутреннийРасчетЦены" not in t for t in embedder.encoded_texts)
    assert all("ПриСозданииНаСервере" not in t for t in embedder.encoded_texts)

    audit = built["audit"]
    assert audit["ready"] is True
    assert audit["methods"] == 8  # 1 global + 2 Ценообразование + 1 Manager + 3 Form + 1 HTTPService
    assert audit["privateMethods"] == 5
    assert audit["formMethods"] == 3
    assert audit["metadataObjects"] == 7  # 2 CM + Catalog + EventSub + SchedJob + HTTPService + Subsystem
    assert audit["metadataMembers"] >= 5  # Артикул, БазоваяЦена, Штрихкоды, КодШтрихкода, item, GET
    assert audit["resolvedCallEdges"] >= 10

    db_path = target.db_path(os.environ)

    # 1. Method lookup: private method with body + outgoing + incoming calls
    priv = semantic_audit.get_method(db_path, call_path="Ценообразование.ВнутреннийРасчетЦены")
    assert priv["ok"] is True and priv["total"] == 1
    m = priv["methods"][0]
    assert m["export"] is False and m["visibility"] == "private"
    assert "СекретныйКоэффициент = 1.18" in m["body"]
    assert m["startLine"] < m["endLine"]
    out_kinds = {e["callee"]: e["edgeKind"] for e in m["outgoingCalls"]}
    assert out_kinds["Catalog.Номенклатура.ManagerModule.НайтиЦенуПоУмолчанию"] == "manager"
    assert out_kinds["Catalog.Номенклатура.ПустаяСсылка"] == "manager_platform"
    assert out_kinds["Вычислить"] == "dynamic_exec"
    # Unresolved variable call hidden unless includeUnresolved=True
    assert "Товар.НеизвестныйМетодОбъекта" not in out_kinds
    priv_unres = semantic_audit.get_method(
        db_path, call_path="Ценообразование.ВнутреннийРасчетЦены", include_unresolved=True
    )
    assert any(
        e["raw"] == "Товар.НеизвестныйМетодОбъекта" and e["edgeKind"] == "unresolved"
        for e in priv_unres["methods"][0]["outgoingCalls"]
    )
    # Incoming caller of private helper is ПолучитьЦенуТовара (local)
    assert any(
        c["caller"] == "Ценообразование.ПолучитьЦенуТовара" and c["edgeKind"] == "local"
        for c in m["incomingCallers"]
    )

    # 2. Verify comments, string literals, multiline strings, New TypeName(), and platform builtins are NOT calls
    pub = semantic_audit.get_method(
        db_path, call_path="Ценообразование.ПолучитьЦенуТовара", include_unresolved=True
    )
    pub_out = {e["callee"]: e["edgeKind"] for e in pub["methods"][0]["outgoingCalls"]}
    assert pub_out == {
        "Ценообразование.ВнутреннийРасчетЦены": "local",
        "ГлобальныеУтилиты.ЗаписатьСобытиеАудита": "global_module",
    }

    # 3. Declarative callers of ПолучитьЦенуТовара (EventSubscription, ScheduledJob, Form, HTTPService)
    in_map = {c["caller"]: c["edgeKind"] for c in pub["methods"][0]["incomingCallers"]}
    assert in_map["EventSubscription.ПроверкаЦенПриЗаписи"] == "event_subscription"
    assert in_map["ScheduledJob.НочнойПересчетЦен"] == "scheduled_job"
    assert in_map["Catalog.Номенклатура.Form.ФормаЭлемента.ПриСозданииНаСервере"] == "common_module"
    assert in_map["HTTPService.PriceApi.Module.itemGET"] == "common_module"

    # 4. Multi-hop call graph traversal: Form handler -> ПолучитьЦенуТовара -> ВнутреннийРасчетЦены -> Manager
    graph = semantic_audit.query_calls(
        db_path,
        call_path="Catalog.Номенклатура.Form.ФормаЭлемента.ПриСозданииНаСервере",
        direction="outgoing",
        depth=3,
    )
    assert graph["ok"] is True
    callees_by_hop = {(e["hop"], e["callee"]) for e in graph["outgoing"]}
    assert (1, "Ценообразование.ПолучитьЦенуТовара") in callees_by_hop
    assert (2, "Ценообразование.ВнутреннийРасчетЦены") in callees_by_hop
    assert (2, "ГлобальныеУтилиты.ЗаписатьСобытиеАудита") in callees_by_hop
    assert (3, "Catalog.Номенклатура.ManagerModule.НайтиЦенуПоУмолчанию") in callees_by_hop

    # 5. Form.form bindings + ThisObject call
    form_in = semantic_audit.query_calls(
        db_path,
        call_path="Catalog.Номенклатура.Form.ФормаЭлемента.ПересчитатьЦенуВыполнить",
        direction="incoming",
        depth=1,
    )
    in_kinds = {e["edgeKind"] for e in form_in["incoming"]}
    assert "form_handler" in in_kinds
    assert "this_object" in in_kinds

    # 6. FTS5 search over method bodies (private method + form module)
    s_priv = semantic_audit.search_methods(db_path, "СекретныйКоэффициент", visibility="private")
    assert s_priv["ok"] is True
    assert [it["callPath"] for it in s_priv["items"]] == ["Ценообразование.ВнутреннийРасчетЦены"]

    s_form = semantic_audit.search_methods(
        db_path, "ФормаПересчетЦенМаркер", module_kinds=["FormModule"], include_body=True
    )
    assert s_form["ok"] is True and s_form["returned"] == 1
    assert s_form["items"][0]["callPath"] == "Catalog.Номенклатура.Form.ФормаЭлемента.ПересчитатьЦенуВыполнить"
    assert "ОбновитьОтображениеДанных" in s_form["items"][0]["body"]

    # 7. Metadata objects and attributes (exact FQN + FTS search + nested Subsystem)
    md_cat = semantic_audit.query_metadata(db_path, fqn="Catalog.Номенклатура")
    assert md_cat["ok"] is True and md_cat["returned"] == 1
    cat_obj = md_cat["objects"][0]
    assert cat_obj["synonymRu"] == "Номенклатура и услуги"
    assert cat_obj["properties"]["hierarchical"] is True
    mem_by_name = {(m["kind"], m["name"]): m for m in cat_obj["members"]}
    assert mem_by_name[("attribute", "Артикул")]["valueType"] == "String(50)"
    assert mem_by_name[("attribute", "Артикул")]["indexing"] == "Index"
    assert mem_by_name[("attribute", "БазоваяЦена")]["valueType"] == "Number(15,2)"
    assert mem_by_name[("tabularAttribute", "КодШтрихкода")]["parent"] == "Штрихкоды"

    md_search = semantic_audit.query_metadata(db_path, query="Штрихкод")
    assert any(o["fqn"] == "Catalog.Номенклатура" for o in md_search["objects"])

    md_sub = semantic_audit.query_metadata(db_path, kind="Subsystem")
    assert [o["fqn"] for o in md_sub["objects"]] == ["Subsystem.Продажи.Subsystem.Цены"]


def test_audit_upgrade_in_place_embed_metadata_and_incremental_delete(tmp_path, monkeypatch):
    monkeypatch.setenv("EDT_BRIDGE_SEMANTIC_CACHE", str(tmp_path / "cache"))
    proj = _make_rich_project(tmp_path)
    embedder = _CountingEmbedder()
    pstatus = semantic_embed.ProviderStatus(True, "mock", embedder.model_id, embedder.dims, None)
    target = semantic_index.resolve_target(project_paths=[proj], scope="export_no_forms")

    # Build classic index first (no audit)
    r1 = semantic_index.build_index(target, audit=False, provider=embedder, provider_status=pstatus)
    assert "audit" not in r1
    assert semantic_audit.get_method(target.db_path(), call_path="Ценообразование.ВнутреннийРасчетЦены")["ok"] is False

    # Upgrade in place with audit=True -> populates audit tables without recomputing BSL vectors
    before_calls = len(embedder.encoded_texts)
    r2 = semantic_index.build_index(target, audit=True, provider=embedder, provider_status=pstatus)
    assert r2["audit"]["ready"] is True
    assert r2["audit"]["methods"] == 8
    assert len(embedder.encoded_texts) == before_calls

    # Opt-in embed_metadata=True adds source='metadata' cards searchable via edt_semantic_search
    r3 = semantic_index.build_index(
        target, audit=True, embed_metadata=True, provider=embedder, provider_status=pstatus
    )
    assert r3["bySource"].get("metadata") == 7
    s_md = semantic_index.search_index(
        target, "Штрихкод", source="metadata", provider=embedder, provider_status=pstatus
    )
    assert s_md["ok"] is True
    assert any(it["callPath"] == "Catalog.Номенклатура" for it in s_md["items"])

    # Delete a file -> incremental build removes its audit rows cleanly
    time.sleep(0.02)
    (proj / "src" / "ScheduledJobs" / "НочнойПересчетЦен" / "НочнойПересчетЦен.mdo").unlink()
    r4 = semantic_index.build_index(target, provider=embedder, provider_status=pstatus)
    assert r4["audit"]["metadataObjects"] == 6
    pub = semantic_audit.get_method(target.db_path(), call_path="Ценообразование.ПолучитьЦенуТовара")
    assert not any(c["edgeKind"] == "scheduled_job" for c in pub["methods"][0]["incomingCallers"])


def test_audit_cli_and_mcp_local_tool_work_offline(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("EDT_BRIDGE_SEMANTIC_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")
    monkeypatch.delenv("EDT_BRIDGE_SEMANTIC_API_URL", raising=False)

    proj = _make_rich_project(tmp_path)
    assert semantic_tools.AUDIT_NAME in server.LOCAL_TOOL_NAMES
    assert server.unknown_arguments(semantic_tools.AUDIT_NAME, {"action": "method", "bogus": 1})

    # CLI `semantic build --audit --no-embed`
    assert cli.run("semantic", ["build", "--project-path", str(proj), "--audit", "--no-embed"]) == 0
    built = json.loads(capsys.readouterr().out)
    assert built["ok"] is True
    assert built["audit"]["ready"] is True

    # CLI `semantic status` reports audit section
    assert cli.run("semantic", ["status", "--project-path", str(proj)]) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["audit"]["methods"] == 8

    # CLI `call edt_semantic_audit` runs completely offline without EDT
    args_file = tmp_path / "audit_args.json"
    args_file.write_text(
        json.dumps(
            {
                "action": "calls",
                "projectPaths": [str(proj)],
                "callPath": "Ценообразование.ПолучитьЦенуТовара",
                "direction": "incoming",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert cli.run("call", ["edt_semantic_audit", "--json-file", str(args_file)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert any(e["edgeKind"] == "event_subscription" for e in out["incoming"])


def test_audit_single_pass_bsl_and_incremental_fts_integrity(tmp_path, monkeypatch):
    import sqlite3

    from edt_bridge_mcp import semantic_extract

    monkeypatch.setenv("EDT_BRIDGE_SEMANTIC_CACHE", str(tmp_path / "cache"))
    proj = _make_rich_project(tmp_path)
    pstatus = semantic_embed.ProviderStatus(False, "none", None, 0, "disabled")
    target = semantic_index.resolve_target(project_paths=[proj], scope="export_no_forms")

    # Single-pass guard: extract_bsl_methods must not be called when audit=True
    def _fail_double_parse(*_args, **_kwargs):
        raise AssertionError("extract_bsl_methods should not be called when audit=True")

    monkeypatch.setattr(semantic_extract, "extract_bsl_methods", _fail_double_parse)

    initial_stages: list[str] = []
    r1 = semantic_index.build_index(
        target,
        audit=True,
        embed=False,
        provider_status=pstatus,
        on_stage=initial_stages.append,
    )
    assert r1["ok"] is True
    assert "rebuilding_fts" in initial_stages
    assert "rebuilding_audit_fts" in initial_stages

    # Modify one BSL file and delete another: incremental update must skip full FTS rebuilds
    time.sleep(0.02)
    mod_file = proj / "src" / "CommonModules" / "Ценообразование" / "Module.bsl"
    mod_text = mod_file.read_text(encoding="utf-8")
    mod_file.write_text(
        mod_text.replace("СекретныйКоэффициент", "ОбновленныйКоэффициент")
        + "\n// Новая экспортная функция для инкрементального FTS\n"
        + "Функция СвежаяФункцияРасчета() Экспорт\n\tВозврат 42;\nКонецФункции\n",
        encoding="utf-8",
    )
    (proj / "src" / "ScheduledJobs" / "НочнойПересчетЦен" / "НочнойПересчетЦен.mdo").unlink()

    inc_stages: list[str] = []
    r2 = semantic_index.build_index(
        target,
        audit=True,
        embed=False,
        provider_status=pstatus,
        on_stage=inc_stages.append,
    )
    assert r2["ok"] is True
    assert "rebuilding_fts" not in inc_stages
    assert "rebuilding_audit_fts" not in inc_stages

    # Verify SQLite FTS5 integrity-check passes on all three FTS5 tables
    db_path = target.db_path()
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("INSERT INTO items_fts(items_fts) VALUES('integrity-check')")
        conn.execute("INSERT INTO audit_methods_fts(audit_methods_fts) VALUES('integrity-check')")
        conn.execute("INSERT INTO metadata_objects_fts(metadata_objects_fts) VALUES('integrity-check')")
    finally:
        conn.close()

    # Search reflects new tokens and drops removed ones
    s_new = semantic_index.search_index(target, "СвежаяФункцияРасчета", mode="keyword", provider_status=pstatus)
    assert any(it["callPath"] == "Ценообразование.СвежаяФункцияРасчета" for it in s_new["items"])
    assert not semantic_audit.search_methods(db_path, "СекретныйКоэффициент")["items"]
    assert [
        it["callPath"]
        for it in semantic_audit.search_methods(db_path, "ОбновленныйКоэффициент")["items"]
    ] == ["Ценообразование.ВнутреннийРасчетЦены"]

    # Cancelling mid-scan must roll back atomically without wiping unvisited files or corrupting FTS5
    calls = 0

    def _cancel_after_one() -> bool:
        nonlocal calls
        calls += 1
        return calls >= 2

    r_cancel = semantic_index.build_index(
        target,
        audit=True,
        embed=False,
        provider_status=pstatus,
        cancel_check=_cancel_after_one,
    )
    assert r_cancel["cancelled"] is True
    assert r_cancel["totalItems"] == r2["totalItems"]
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("INSERT INTO items_fts(items_fts) VALUES('integrity-check')")
        conn.execute("INSERT INTO audit_methods_fts(audit_methods_fts) VALUES('integrity-check')")
        conn.execute("INSERT INTO metadata_objects_fts(metadata_objects_fts) VALUES('integrity-check')")
    finally:
        conn.close()
