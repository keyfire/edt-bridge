import json

import pytest

from edt_bridge_mcp import cli, native_form, native_scenario


def _scenario(*steps, **extra):
    return {"version": 1, "steps": list(steps), **extra}


@pytest.mark.parametrize("selector", [{"button": "Generate"}, {"button_name": "GenerateButton"}])
def test_table_results_are_compared_with_actual_cells_and_order(selector):
    steps = [{"action": "click", **selector},
             {"action": "assert_table", "field": "Result", "equals": [["Number", "Amount"], ["2", "10.00"]]}]
    native_scenario.validate(_scenario(*steps))
    observations = [{"action": "click", "completed": True},
                    {"action": "assert_table", "actual": [["Number", "Amount"], ["2", "10.00"]]}]
    assert native_scenario.evaluate(steps, observations)["status"] == "scenario_completed"
    observations[1]["actual"][1][1] = "20.00"
    result = native_scenario.evaluate(steps, observations)
    assert result["status"] == "assertion_failed"
    assert result["assertions"][0]["actual"][1][1] == "20.00"
    assert not result["ok"]


@pytest.mark.parametrize("before,after,count,status,actual,panel", [
    ([], ["Warning"], 1, "scenario_completed", 1, "appended"),
    ([], [], 0, "scenario_completed", 0, "unchanged"),
    ([], ["Warning", "Warning"], 1, "assertion_failed", 2, "appended"),
    ([], ["Other"], 1, "assertion_failed", 0, "appended"),
    # a repeated click: the earlier message stays and the new one is counted
    (["Warning"], ["Warning", "Warning"], 1, "scenario_completed", 1, "appended"),
    (["Warning", "Other"], ["Warning", "Other", "Other"], 0, "scenario_completed", 0, "appended"),
    (["Warning"], ["Warning", "Warning", "Warning"], 1, "assertion_failed", 2, "appended"),
    # the command cleared the panel: everything on it is new
    (["Warning"], [], 0, "scenario_completed", 0, "cleared"),
    (["Warning", "Other"], ["Warning"], 1, "scenario_completed", 1, "cleared"),
    (["Other"], ["Warning"], 1, "scenario_completed", 1, "cleared"),
    # unchanged with the text already there: nothing written, or cleared and written again
    (["Warning"], ["Warning"], 1, "message_baseline_not_empty", 0, "unchanged"),
    (["Warning"], ["Warning"], 0, "message_baseline_not_empty", 0, "unchanged"),
    (["Other"], ["Other"], 0, "scenario_completed", 0, "unchanged"),
])
def test_message_count_is_the_messages_the_click_added(before, after, count, status, actual, panel):
    steps = [{"action": "click", "button": "Save"},
             {"action": "assert_messages", "text": "Warning", "count": count}]
    observed = [{"action": "click", "completed": True},
                {"action": "assert_messages", "before": before, "actual": after}]
    result = native_scenario.evaluate(steps, observed)
    assert result["status"] == status
    assert result["ok"] == (status == "scenario_completed")
    assertion = result["assertions"][0]
    assert (assertion["actual"], assertion["panel"]) == (actual, panel)
    assert assertion["baselineCount"] == before.count("Warning")


def test_two_clicks_of_the_same_command_each_add_one_message():
    # EDT-TEST-10: the second click used to answer message_baseline_not_empty
    steps = [{"action": "click", "button": "Check"},
             {"action": "assert_messages", "text": "Done", "count": 1},
             {"action": "click", "button": "Check"},
             {"action": "assert_messages", "text": "Done", "count": 1}]
    native_scenario.validate(_scenario(*steps))
    observed = [{"action": "click", "completed": True},
                {"action": "assert_messages", "before": [], "actual": ["Done"]},
                {"action": "click", "completed": True},
                {"action": "assert_messages", "before": ["Done"], "actual": ["Done", "Done"]}]
    result = native_scenario.evaluate(steps, observed)
    assert result["status"] == "scenario_completed"
    assert [a["actual"] for a in result["assertions"]] == [1, 1]


def test_the_count_key_says_earlier_messages_are_not_counted():
    schema = next(s for s in native_scenario.step_schemas() if s["properties"]["action"]["const"] == "assert_messages")
    assert "before the click are not counted" in schema["properties"]["count"]["description"]


@pytest.mark.parametrize("value", [
    _scenario({"action": "click", "button": "Save"}),
    _scenario({"action": "click"}, {"action": "assert_field", "field": "Result", "equals": "Saved"}),
    _scenario({"action": "click", "button": "Save", "button_name": "SaveButton"},
              {"action": "assert_field", "field": "Result", "equals": "Saved"}),
    _scenario({"action": "click", "button_name": "Save*"},
              {"action": "assert_field", "field": "Result", "equals": "Saved"}),
    _scenario({"action": "click", "button_name": "Save button"},
              {"action": "assert_field", "field": "Result", "equals": "Saved"}),
    _scenario({"action": "assert_field", "field": "Date", "equals": "yesterday"}, {"action": "click", "button": "Save"}),
    _scenario({"action": "execute", "code": "Quit()"}),
    _scenario({"action": "assert_messages", "text": "Warning", "count": 0}),
    _scenario({"action": "assert_cell", "field": "Result", "cell": "R0C1", "equals": ""}),
    _scenario({"action": "assert_field", "field": "Date*", "equals": ""}),
    _scenario({"action": "assert_table", "field": "Result", "equals": [["a"], ["b", "c"]]}),
    _scenario({"action": "assert_field", "field": "Date", "equals": "", "predicate": "true"}),
    _scenario({"action": "assert_field", "field": "Date", "equals": ""}, reopen=[{"action": "click", "button": "Save"}]),
    {"version": True, "steps": []},
])
def test_invalid_or_unverifiable_scenarios_are_rejected(value):
    with pytest.raises(native_scenario.ScenarioError):
        native_scenario.validate(value)


def test_reopen_is_a_separate_read_only_observation():
    value = _scenario({"action": "input", "field": "Date", "text": "07.11.2026"},
                      {"action": "click", "button": "Save"},
                      {"action": "assert_field", "field": "Date", "equals": "07.11.2026"},
                      reopen=[{"action": "assert_field", "field": "Date", "equals": "07.11.2026"}])
    native_scenario.validate(value)
    result = native_scenario.evaluate(value["reopen"], [{"action": "assert_field", "actual": "06.11.2026"}])
    assert result["status"] == "assertion_failed"


@pytest.mark.parametrize("observations", [[], [{"action": "assert_field", "actual": "x"}, {}],
                                         [{"action": "assert_field", "actual": True}],
                                         [{"action": "assert_cell", "actual": "x"}]])
def test_missing_or_malformed_observations_cannot_pass(observations):
    with pytest.raises(native_scenario.DriverResultError):
        native_scenario.evaluate([{"action": "assert_field", "field": "Date", "equals": "x"}], observations)


def test_scenario_file_rejects_duplicate_keys_and_excessive_size(tmp_path):
    path = tmp_path / "scenario.json"
    path.write_text('{"version":1,"version":2,"steps":[]}', encoding="utf-8")
    with pytest.raises(native_scenario.ScenarioError):
        native_scenario.load(path)
    path.write_bytes(b" " * 1_048_577)
    with pytest.raises(native_scenario.ScenarioError):
        native_scenario.load(path)


def test_cli_accepts_erf_scenario_and_keeps_legacy_epf():
    parser = cli.build_parser("test-form")
    common = ["--platform-bin", "/platform", "--test-infobase", "/base", "--scope", "fixture",
              "--form", "ExternalReport.Report.Form.Main", "--form-title", "Report", "--output-dir", "/output"]
    args = parser.parse_args([*common, "--erf", "/report.erf", "--scenario", "/scenario.json"])
    assert args.erf.name == "report.erf"
    assert args.epf is None
    assert native_form._form_key(args.form) == ("ExternalReport", "report", "main")


@pytest.mark.parametrize("link, form", [
    ("e1c://server/production#e1cib/data/Document.Order?ref=" + "a" * 32, "Document.Order.Form.Main"),
    ("http://127.0.0.1/e1cib/list/Catalog.Items", "Catalog.Items.Form.ListForm"),
    ("e1ccs/data/conv?id=123", "CommonForm.Settings"),
    ("e1cib/tempstorage/abc123", "CommonForm.Settings"),
    ("e1cib/data/Document.Other?ref=" + "a" * 32, "Document.Order.Form.Main"),
    ("e1cib/data/Document.Bad-Name?ref=" + "a" * 32, "Document.Order.Form.Main"),
    ("e1cib/data/Document.Order?ref=" + "a" * 32 + "&other=1", "Document.Order.Form.Main"),
    ("e1cib/data/InformationRegister.Prices", "InformationRegister.Prices.Form.RecordForm"),
    ("e1cib/data/InformationRegister.Prices?bad-key=1", "InformationRegister.Prices.Form.RecordForm"),
    ("e1cib/data/InformationRegister.Other?Period=20260101", "InformationRegister.Prices.Form.RecordForm"),
    ("e1cib/list/Catalog.Other", "Catalog.Items.Form.ListForm"),
    ("e1cib/list/Catalog.Items?other=1", "Catalog.Items.Form.ListForm"),
    ("e1cib/app/DataProcessor.Other", "DataProcessor.Tool.Form.Main"),
    ("e1cib/app/CommonForm.Other", "CommonForm.Settings"),
    ("e1cib/app/DataProcessor.Tool?vrn=Default", "DataProcessor.Tool.Form.Main"),
    ("e1cib/app/Catalog.Items", "Catalog.Items.Form.ItemForm"),
    ("e1cib/command/Document.Order.Write", "Document.Order.Form.Main"),
    ("e1cib/command/Catalog.Other.Create", "Catalog.Items.Form.ItemForm"),
    ("e1cib/command/Catalog.Other.StandardCommand.Create", "Catalog.Items.Form.ItemForm"),
    ("e1cib/command/CommonCommand.Find?other=1", "CommonForm.Settings"),
    ("e1cib/command/CommonCommand.Find", "ExternalDataProcessor.Check.Form.Main"),
    ("e1cib/navigationpoint/../admin", "CommonForm.Settings"),
    ("e1cib/navigationpoint/Sales?x=1", "CommonForm.Settings"),
    ("e1cib/navigationpoint/Sales", "ExternalReport.Sales.Form"),
])
def test_configuration_link_cannot_change_base_or_metadata_object(link, form):
    with pytest.raises(native_form._CheckError):
        native_form._validate_navigation_link(link, form)


@pytest.mark.parametrize("link, form, expected", [
    # e1cib/data: reference objects (RU/EN + hyphenated UUID normalization)
    ("e1cib/data/Документ.Заказ?ref=" + "a" * 32, "Document.Заказ.Form.Main", "e1cib/data/Документ.Заказ?ref=" + "a" * 32),
    ("e1cib/data/Справочник.Номенклатура?ref=00000000-0000-0000-0000-000000000000",
     "Catalog.Номенклатура.Form.ItemForm", "e1cib/data/Справочник.Номенклатура?ref=" + "0" * 32),
    ("e1cib/data/ChartOfCharacteristicTypes.Properties?ref=" + "b" * 32,
     "ПланВидовХарактеристик.Properties.Форма.ФормаЭлемента",
     "e1cib/data/ChartOfCharacteristicTypes.Properties?ref=" + "b" * 32),
    ("e1cib/data/ПланСчетов.Хозрасчетный?ref=11111111-2222-3333-4444-555555555555",
     "ChartOfAccounts.Хозрасчетный.ObjectForm",
     "e1cib/data/ПланСчетов.Хозрасчетный?ref=11111111222233334444555555555555"),
    ("e1cib/data/ChartOfCalculationTypes.Accruals?ref=" + "c" * 32,
     "ПланВидовРасчета.Accruals.Форма.ФормаЭлемента",
     "e1cib/data/ChartOfCalculationTypes.Accruals?ref=" + "c" * 32),
    ("e1cib/data/ПланОбмена.Обмен?ref=" + "d" * 32, "ExchangePlan.Обмен.Form.NodeForm",
     "e1cib/data/ПланОбмена.Обмен?ref=" + "d" * 32),
    ("e1cib/data/БизнесПроцесс.Согласование?ref=" + "e" * 32, "BusinessProcess.Согласование.Form.Main",
     "e1cib/data/БизнесПроцесс.Согласование?ref=" + "e" * 32),
    ("e1cib/data/Задача.ЗадачаИсполнителя?ref=" + "f" * 32, "Task.ЗадачаИсполнителя.Form.Main",
     "e1cib/data/Задача.ЗадачаИсполнителя?ref=" + "f" * 32),
    # e1cib/data: register records with key=value query pairs
    ("e1cib/data/InformationRegister.Prices?Period=20260101000000&Item=11111111-2222-3333-4444-555555555555",
     "РегистрСведений.Prices.ФормаЗаписи",
     "e1cib/data/InformationRegister.Prices?Period=20260101000000&Item=11111111222233334444555555555555"),
    ("e1cib/data/РегистрНакопления.Остатки?Recorder=abc", "AccumulationRegister.Остатки.Form.RecordForm",
     "e1cib/data/РегистрНакопления.Остатки?Recorder=abc"),
    ("e1cib/data/РегистрБухгалтерии.Хозрасчетный?Recorder=abc", "AccountingRegister.Хозрасчетный.Form.RecordForm",
     "e1cib/data/РегистрБухгалтерии.Хозрасчетный?Recorder=abc"),
    ("e1cib/data/РегистрРасчета.Начисления?Recorder=abc", "CalculationRegister.Начисления.Form.RecordForm",
     "e1cib/data/РегистрРасчета.Начисления?Recorder=abc"),
    # e1cib/list: all supported metadata kinds (RU/EN)
    ("e1cib/list/Справочник.Номенклатура", "Catalog.Номенклатура.Form.ListForm", "e1cib/list/Справочник.Номенклатура"),
    ("e1cib/list/Document.Order?stngs=key1", "Документ.Order.ФормаСписка", "e1cib/list/Document.Order?stngs=key1"),
    ("e1cib/list/ЖурналДокументов.ВсеДокументы", "DocumentJournal.ВсеДокументы.ListForm",
     "e1cib/list/ЖурналДокументов.ВсеДокументы"),
    ("e1cib/list/ПланВидовХарактеристик.Свойства", "ChartOfCharacteristicTypes.Свойства.Form.ListForm",
     "e1cib/list/ПланВидовХарактеристик.Свойства"),
    ("e1cib/list/ПланСчетов.Основной", "ChartOfAccounts.Основной.Form.ListForm", "e1cib/list/ПланСчетов.Основной"),
    ("e1cib/list/ПланВидовРасчета.Виды", "ChartOfCalculationTypes.Виды.Form.ListForm",
     "e1cib/list/ПланВидовРасчета.Виды"),
    ("e1cib/list/ПланОбмена.Узлы", "ExchangePlan.Узлы.Form.ListForm", "e1cib/list/ПланОбмена.Узлы"),
    ("e1cib/list/БизнесПроцесс.Поток", "BusinessProcess.Поток.Form.ListForm", "e1cib/list/БизнесПроцесс.Поток"),
    ("e1cib/list/Задача.Задачи", "Task.Задачи.Form.ListForm", "e1cib/list/Задача.Задачи"),
    ("e1cib/list/РегистрСведений.Цены", "InformationRegister.Цены.Form.ListForm", "e1cib/list/РегистрСведений.Цены"),
    ("e1cib/list/РегистрНакопления.Остатки", "AccumulationRegister.Остатки.Form.ListForm",
     "e1cib/list/РегистрНакопления.Остатки"),
    ("e1cib/list/РегистрБухгалтерии.Движения", "AccountingRegister.Движения.Form.ListForm",
     "e1cib/list/РегистрБухгалтерии.Движения"),
    ("e1cib/list/РегистрРасчета.Начисления", "CalculationRegister.Начисления.Form.ListForm",
     "e1cib/list/РегистрРасчета.Начисления"),
    # e1cib/app: DataProcessor, Report, CommonForm, Constant (RU/EN)
    ("e1cib/app/Обработка.Загрузка", "DataProcessor.Загрузка.Form.Форма", "e1cib/app/Обработка.Загрузка"),
    ("e1cib/app/DataProcessor.Loader", "Обработка.Loader.Форма", "e1cib/app/DataProcessor.Loader"),
    ("e1cib/app/Отчет.Продажи", "Report.Продажи.Form", "e1cib/app/Отчет.Продажи"),
    ("e1cib/app/Report.Sales?vrn=Default&stngs=s1", "Отчет.Sales.Форма.ФормаОтчета",
     "e1cib/app/Report.Sales?vrn=Default&stngs=s1"),
    ("e1cib/app/ОбщаяФорма.Настройки", "CommonForm.Настройки", "e1cib/app/ОбщаяФорма.Настройки"),
    ("e1cib/app/CommonForm.Settings", "ОбщаяФорма.Settings", "e1cib/app/CommonForm.Settings"),
    ("e1cib/app/Константа.Организация", "Constant.Организация.Form", "e1cib/app/Константа.Организация"),
    ("e1cib/app/Constant.MainOrg", "Константа.MainOrg.Форма.ФормаКонстанты", "e1cib/app/Constant.MainOrg"),
    # e1cib/command and e1cib/navigationpoint
    ("e1cib/command/CommonCommand.FindObjects", "CommonForm.Search", "e1cib/command/CommonCommand.FindObjects"),
    ("e1cib/command/ОбщаяКоманда.Печать?cmdprm=a,b", "DataProcessor.Printer.Form.Main",
     "e1cib/command/ОбщаяКоманда.Печать?cmdprm=a,b"),
    ("e1cib/command/Справочник.Товары.Команда.Печать", "DataProcessor.Labels.Form.Main",
     "e1cib/command/Справочник.Товары.Команда.Печать"),
    ("e1cib/command/Catalog.Goods.Command.Print", "Catalog.Goods.Form.ItemForm",
     "e1cib/command/Catalog.Goods.Command.Print"),
    ("e1cib/command/Справочник.Товары.Создать", "Catalog.Товары.Form.ItemForm",
     "e1cib/command/Справочник.Товары.Создать"),
    ("e1cib/command/Catalog.Goods.StandardCommand.OpenList", "Catalog.Goods.Form.ListForm",
     "e1cib/command/Catalog.Goods.StandardCommand.OpenList"),
    ("e1cib/navigationpoint/Sales", "Catalog.Orders.Form.ListForm", "e1cib/navigationpoint/Sales"),
    ("e1cib/navigationpoint/startpage", "CommonForm.Home", "e1cib/navigationpoint/startpage"),
    ("e1cib/navigationpoint/Продажи/Справочник.Товары.ОткрытьСписок", "Catalog.Товары.Form.ListForm",
     "e1cib/navigationpoint/Продажи/Справочник.Товары.ОткрытьСписок"),
])
def test_configuration_link_is_normalized_to_the_matching_local_object(link, form, expected):
    assert native_form._validate_navigation_link(link, form) == expected


def test_configuration_link_refusal_includes_all_zero_and_list_hints():
    with pytest.raises(native_form._CheckError) as exc:
        native_form._validate_navigation_link("e1cib/data/Справочник.Номенклатура", "Catalog.Номенклатура.Form.ItemForm")
    assert "00000000000000000000000000000000" in str(exc.value)
    assert "e1cib/list/" in str(exc.value)
    assert "e1cib/app/" in str(exc.value)


def test_deeply_nested_scenario_is_an_input_error(tmp_path):
    path = tmp_path / "nested.json"
    path.write_text('[' * 3000 + ']' * 3000, encoding="utf-8")
    with pytest.raises(native_scenario.ScenarioError):
        native_scenario.load(path)


@pytest.mark.parametrize("selector", [{"button": "Save"}, {"button_name": "SaveButton"}])
def test_expected_native_error_dialog_requires_observed_text_and_closed_state(selector):
    steps = [{"action": "click", **selector, "expect_error_dialog": "Could not save Order."},
             {"action": "assert_messages", "text": "Native refusal", "count": 1}]
    native_scenario.validate(_scenario(*steps))
    observations = [{"action": "click", "completed": True, "errorDialog": "Could not save Order.",
                     "dialogClosed": True},
                    {"action": "assert_messages", "before": [], "actual": ["Native refusal"]}]
    assert native_scenario.evaluate(steps, observations)["ok"]
    observations[0]["errorDialog"] = "Unexpected error."
    assert native_scenario.evaluate(steps, observations)["status"] == "assertion_failed"
    observations[0].pop("errorDialog")
    with pytest.raises(native_scenario.DriverResultError):
        native_scenario.evaluate(steps, observations)
    observations[0]["errorDialog"] = "Could not save Order."
    observations[0]["dialogClosed"] = False
    with pytest.raises(native_scenario.DriverResultError):
        native_scenario.evaluate(steps, observations)


@pytest.mark.parametrize("steps", [
    [{"action": "click", "button": "Save", "expect_error_dialog": "Could not save."}],
    [{"action": "click", "button": "Save", "expect_error_dialog": ""},
     {"action": "assert_messages", "text": "Refusal", "count": 1}],
    [{"action": "click", "button": "Save", "expect_error_dialog": {"text": "A", "contains": "B"}},
     {"action": "assert_messages", "text": "Refusal", "count": 1}],
    [{"action": "click", "button": "Save", "expect_error_dialog": {"wrong": "Refusal"}},
     {"action": "assert_messages", "text": "Refusal", "count": 1}],
    [{"action": "assert_field", "field": "Date", "equals": "", "expect_error_dialog": "Refusal"}],
])
def test_error_dialog_cannot_replace_result_assertions_or_accept_invalid_expectations(steps):
    with pytest.raises(native_scenario.ScenarioError):
        native_scenario.validate(_scenario(*steps))


@pytest.mark.parametrize("selector", [{"button": "Save"}, {"button_name": "SaveButton"}])
def test_expected_warning_requires_observed_text_and_closed_window(selector):
    """A solution may answer with ShowMessageBox: the click takes the window, closes it and goes on."""
    steps = [{"action": "click", **selector, "expect_warning": "Check the shipment date"},
             {"action": "assert_field", "field": "Number", "equals": "T007"}]
    native_scenario.validate(_scenario(*steps))
    observations = [{"action": "click", "completed": True, "warningDialog": "Check the shipment date",
                     "dialogClosed": True},
                    {"action": "assert_field", "actual": "T007"}]
    result = native_scenario.evaluate(steps, observations)
    assert result["ok"]
    assert result["assertions"][0] == {"step": 1, "action": "expect_warning", "expected": "Check the shipment date",
                                       "actual": "Check the shipment date", "ok": True, "source": "dialog"}
    observations[0]["warningDialog"] = "Another text"
    assert native_scenario.evaluate(steps, observations)["status"] == "assertion_failed"
    observations[0].pop("warningDialog")
    with pytest.raises(native_scenario.DriverResultError, match="warning window"):
        native_scenario.evaluate(steps, observations)
    observations[0]["warningDialog"] = "Check the shipment date"
    observations[0]["dialogClosed"] = False
    with pytest.raises(native_scenario.DriverResultError):
        native_scenario.evaluate(steps, observations)


@pytest.mark.parametrize("before, after, passed", [
    ([], ["Check the shipment date"], True),
    (["Check the shipment date"], ["Check the shipment date", "Check the shipment date"], True),
    (["Old message"], ["Check the shipment date"], True),
    (["Check the shipment date"], ["Check the shipment date", "Unrelated message"], False),
    ([], ["Check the shipment date and try again"], False),
    ([], ["check the shipment date"], False),
    ([], [], False),
])
def test_expected_warning_in_message_panel_must_be_new_and_exact(before, after, passed):
    steps = [{"action": "click", "button_name": "SaveButton", "expect_warning": "Check the shipment date"},
             {"action": "assert_field", "field": "Number", "equals": "T007"}]
    native_scenario.validate(_scenario(*steps))
    result = native_scenario.evaluate(steps, [
        {"action": "click", "completed": True, "warningPanel": {"before": before, "actual": after}},
        {"action": "assert_field", "actual": "T007"},
    ])
    assert result["status"] == ("scenario_completed" if passed else "assertion_failed")
    assert result["assertions"][0]["source"] == "message_panel"
    assert result["assertions"][0]["ok"] is passed
    assert result["assertions"][1]["ok"]


def test_a_report_cannot_claim_warning_in_both_places():
    step = {"action": "click", "button_name": "SaveButton", "expect_warning": "Check the shipment date"}
    observed = {"action": "click", "completed": True, "warningDialog": step["expect_warning"],
                "dialogClosed": True, "warningPanel": {"before": [], "actual": [step["expect_warning"]]}}
    with pytest.raises(native_scenario.DriverResultError):
        native_scenario.evaluate([step], [observed])


@pytest.mark.parametrize("step, problem", [
    ({"action": "click", "button": "Save", "expect_warning": " "}, "expect_warning must be"),
    ({"action": "click", "button": "Save", "expect_warning": ["Check"]}, "expect_warning must be"),
    ({"action": "click", "button": "Save", "expect_warning": "Check", "expect_error_dialog": "Failed"},
     "expect_error_dialog or expect_warning, not both"),
    ({"action": "input", "field": "Date", "text": "1", "expect_warning": "Check"}, "unexpected expect_warning"),
])
def test_a_warning_expectation_is_one_nonempty_text_on_a_click(step, problem):
    with pytest.raises(native_scenario.ScenarioError, match=problem):
        native_scenario.validate(_scenario(step, {"action": "assert_field", "field": "Date", "equals": ""}))


def test_expect_warning_and_error_dialog_support_contains_and_nbsp_normalization():
    steps = [
        {"action": "click", "button_name": "SaveButton", "expect_warning": {"contains": "Превышен лимит: 12 500,00"}},
        {"action": "assert_field", "field": "Number", "equals": "T008"},
    ]
    native_scenario.validate(_scenario(*steps))
    dialog_obs = [
        {"action": "click", "completed": True,
         "warningDialog": "Внимание!\r\nПревышен лимит: 12\u00a0500,00 руб.", "dialogClosed": True},
        {"action": "assert_field", "actual": "T008"},
    ]
    res_dlg = native_scenario.evaluate(steps, dialog_obs)
    assert res_dlg["ok"]
    assert res_dlg["assertions"][0]["match"] == "contains"
    assert res_dlg["assertions"][0]["source"] == "dialog"

    panel_obs = [
        {"action": "click", "completed": True,
         "warningPanel": {"before": [], "actual": ["Превышен лимит: 12\u00a0500,00 руб."]}},
        {"action": "assert_field", "actual": "T008"},
    ]
    res_panel = native_scenario.evaluate(steps, panel_obs)
    assert res_panel["ok"]
    assert res_panel["assertions"][0]["source"] == "message_panel"

    # String expectation also normalizes NBSP from 1C Format().
    exact_steps = [
        {"action": "click", "button_name": "SaveButton", "expect_warning": "Лимит: 10 000,00"},
        {"action": "assert_field", "field": "Number", "equals": "T008"},
    ]
    res_exact = native_scenario.evaluate(exact_steps, [
        {"action": "click", "completed": True, "warningDialog": "Лимит: 10\u00a0000,00", "dialogClosed": True},
        {"action": "assert_field", "actual": "T008"},
    ])
    assert res_exact["ok"]

    err_steps = [
        {"action": "click", "button_name": "SaveButton", "expect_error_dialog": {"contains": "Сумма 1 000,00"}},
        {"action": "read_form"},
    ]
    native_scenario.validate(_scenario(*err_steps))
    res_err = native_scenario.evaluate(err_steps, [
        {"action": "click", "completed": True, "errorDialog": "Ошибка: Сумма 1\u00a0000,00 неверна", "dialogClosed": True},
        {"action": "read_form", "actual": {"fields": [], "tables": [], "spreadsheets": [], "truncated": False}},
    ])
    assert res_err["ok"]
    assert res_err["assertions"][0]["match"] == "contains"


def test_the_click_schema_offers_both_window_expectations():
    clicks = [schema for schema in native_scenario.step_schemas() if schema["properties"]["action"]["const"] == "click"]
    assert clicks and all({"expect_error_dialog", "expect_warning"} <= set(schema["properties"]) for schema in clicks)


# -- reading the whole form ------------------------------------------------------------------------

_FORM = {
    "fields": [{"name": "Article", "title": "Article", "presentation": "A-100"},
               {"name": "Picture", "title": "", "error": "The field has no data presentation"}],
    "tables": [{"name": "Goods", "title": "Goods", "columns": [{"name": "GoodsItem", "title": "Item"},
                                                               {"name": "GoodsQuantity", "title": "Quantity"}],
                "rows": [["Chair", "2"], ["Desk", "1"]], "truncated": False}],
    "spreadsheets": [{"name": "Result", "title": "", "rows": [["Total", "3"]], "truncated": False}],
    "truncated": False,
}


def test_read_steps_are_valid_scenario_endings_and_read_only_steps():
    scenario = {"version": 1, "steps": [{"action": "click", "button": "Fill"}, {"action": "read_form"}],
                "reopen": [{"action": "read_table", "field": "Goods"}]}
    assert native_scenario.validate(scenario) is scenario
    for bad in ({"action": "read_form", "field": "Goods"}, {"action": "read_table"},
                {"action": "read_table", "field": "Goods*"}):
        with pytest.raises(native_scenario.ScenarioError):
            native_scenario.validate({"version": 1, "steps": [bad]})


def test_read_form_returns_the_values_without_judging_them():
    steps = [{"action": "click", "button": "Fill"}, {"action": "read_form"},
             {"action": "read_table", "field": "Goods"}]
    observations = [{"action": "click", "completed": True}, {"action": "read_form", "actual": _FORM},
                    {"action": "read_table", "actual": [["Chair", "2"]],
                     "columns": [{"name": "GoodsItem", "title": "Item"}, {"name": "GoodsQuantity", "title": "Quantity"}]}]

    result = native_scenario.evaluate(steps, observations)

    assert (result["ok"], result["status"], result["assertions"]) == (True, "scenario_completed", [])
    assert result["reads"][0] == {"step": 2, "action": "read_form", "actual": _FORM}
    assert result["reads"][1]["field"] == "Goods" and result["reads"][1]["columns"][0]["title"] == "Item"
    assert result["reads"][1]["truncated"] is False


def test_a_read_cut_at_the_observation_limit_says_so():
    long_table = [[str(index)] for index in range(native_scenario.MAX_ROWS)]
    form = {**_FORM, "truncated": True,
            "tables": [{**_FORM["tables"][0], "columns": [_FORM["tables"][0]["columns"][0]],
                        "rows": long_table, "truncated": True}]}
    result = native_scenario.evaluate(
        [{"action": "read_form"}, {"action": "read_table", "field": "Goods"}],
        [{"action": "read_form", "actual": form},
         {"action": "read_table", "actual": long_table, "truncated": True}])
    assert result["ok"] and result["reads"][0]["actual"]["tables"][0]["truncated"] is True
    assert result["reads"][1]["truncated"] is True


def test_assert_table_on_a_form_table_compares_rows_and_returns_the_columns():
    columns = [{"name": "GoodsItem", "title": "Item"}]
    steps = [{"action": "assert_table", "field": "Goods", "equals": [["Chair"], ["Desk"]]}]

    same = native_scenario.evaluate(steps, [{"action": "assert_table", "actual": [["Chair"], ["Desk"]],
                                             "columns": columns}])
    other = native_scenario.evaluate(steps, [{"action": "assert_table", "actual": [["Chair"]],
                                              "columns": columns}])

    assert same["ok"] and same["assertions"][0]["columns"] == columns
    assert (other["ok"], other["status"]) == (False, "assertion_failed")
    assert other["assertions"][0]["actual"] == [["Chair"]]


@pytest.mark.parametrize("broken", [
    {"fields": [], "tables": []},
    {**_FORM, "truncated": "no"},
    {key: value for key, value in _FORM.items() if key != "truncated"},
    {**_FORM, "fields": [{"name": "Article", "title": "Article"}]},
    {**_FORM, "fields": [{"name": "Article", "title": "A", "presentation": "x", "error": "y"}]},
    {**_FORM, "tables": [{**_FORM["tables"][0], "rows": [["Chair"]]}]},
    {**_FORM, "fields": [{"name": "F", "title": "F", "presentation": "x"}] * (native_scenario.MAX_ITEMS + 1)},
])
def test_a_malformed_form_read_is_a_driver_failure(broken):
    with pytest.raises(native_scenario.DriverResultError):
        native_scenario.evaluate([{"action": "read_form"}], [{"action": "read_form", "actual": broken}])


@pytest.mark.parametrize("step, words", [
    ({"action": "input", "field": "Article", "value": "1"}, ["unexpected value", "missing text",
                                                             "input takes action, field, text"]),
    ({"action": "input", "item": "Article", "text": "1"}, ["unexpected item", "missing field"]),
    ({"action": "click"}, ["missing button or button_name"]),
    ({"action": "click", "button": "Fill", "button_name": "FillButton"}, ["both button and button_name"]),
    ({"action": "assert_table", "table": "Goods", "equals": []}, ["unexpected table", "missing field"]),
    ({"action": "assert_table", "field": "Goods", "equals": "x"}, ["equals must be a rectangular list"]),
    ({"action": "assert_cell", "field": "Result", "cell": "A1", "equals": "1"}, ["cell must be", "R3C6"]),
    ({"action": "fill"}, ["unknown action", "read_form"]),
    ({"action": "input", "field": "Article*", "text": "1"}, ["field must be the internal name"]),
])
def test_a_refused_step_names_the_keys_it_lacks_and_the_ones_it_should_not_have(step, words):
    with pytest.raises(native_scenario.ScenarioError) as refusal:
        native_scenario.validate(_scenario(step, {"action": "read_form"}))
    message = str(refusal.value)
    assert message.startswith(f"Invalid {step['action']!r} step 1 in steps: ")
    for word in words:
        assert word in message, message


def test_a_scenario_built_from_the_schema_passes_the_check():
    steps = []
    for schema in native_scenario.step_schemas():
        action = schema["properties"]["action"]["const"]
        sample = {"field": "Goods", "button": "Fill", "button_name": "FillButton",
                  "name": "PageMain", "title": "Main", "text": "Done", "contains": "Done",
                  "cell": "R1C1", "rows": 1, "columns": 1, "count": 0, "expect_error_dialog": "Error"}
        step = {"action": action}
        for key in schema["required"]:
            if key == "equals":
                step[key] = [["a"]] if action == "assert_table" else "a"
            elif key != "action":
                step[key] = sample[key]
        steps.append(step)
    assert native_scenario.validate(_scenario(*steps)) is not None


# EDT-TEST-20: named scenarios in one start of the client.
_READ_FORM = {"action": "read_form"}
_EMPTY_FORM = {"fields": [], "tables": [], "spreadsheets": [], "truncated": False}


def _named(*names):
    return {"version": 1, "scenarios": [{"name": name, "steps": [dict(_READ_FORM)]} for name in names]}


def test_named_scenarios_are_validated_one_by_one():
    native_scenario.validate(_named("Empty period", "Two companies"))
    bad = _named("Empty period", "Two companies")
    bad["scenarios"][1]["steps"] = [{"action": "click", "button": "Run"}]
    with pytest.raises(native_scenario.ScenarioError, match="scenario 'Two companies' must confirm"):
        native_scenario.validate(bad)
    bad["scenarios"][1]["steps"] = [{"action": "input", "field": "Period"}]
    with pytest.raises(native_scenario.ScenarioError, match="step 1 in scenario 'Two companies': missing text"):
        native_scenario.validate(bad)


@pytest.mark.parametrize("value, words", [
    (_named("A", "A"), "unique: 'A' repeats"),
    (_named(" "), "needs a name"),
    ({"version": 1, "scenarios": []}, "between 1 and 20"),
    ({"version": 1, "scenarios": [{"name": "A", "steps": [_READ_FORM], "extra": 1}]}, "unexpected extra"),
    ({"version": 1, "scenarios": [{"name": "A", "steps": [_READ_FORM], "screenshot": "yes"}]}, "screenshot must be a boolean"),
    ({"version": 1, "scenarios": [{"name": "A", "steps": [_READ_FORM], "navigationLink": ""}]}, "navigationLink must be"),
    ({"version": 1, "scenarios": [{"name": "A", "steps": [_READ_FORM]}], "steps": [_READ_FORM]}, "not both"),
    ({"version": 1, "scenarios": [{"name": "A", "steps": [_READ_FORM]}], "reopen": [_READ_FORM]}, "not both"),
    (_named(*[f"S{index}" for index in range(21)]), "between 1 and 20"),
])
def test_bad_named_scenarios_are_refused_with_the_reason(value, words):
    with pytest.raises(native_scenario.ScenarioError, match=words):
        native_scenario.validate(value)


def test_named_scenarios_accept_optional_navigation_overrides_and_preserve_messages():
    value = {"version": 1, "scenarios": [
        {"name": "First", "navigationLink": "e1cib/app/CommonForm.Settings",
         "form": "CommonForm.Settings", "formTitle": "Settings*", "screenshot": False,
         "steps": [dict(_READ_FORM)]},
    ]}
    assert native_scenario.validate(value) is value
    parts = [{"name": "First", "status": "scenario_observed", "finished": True,
              "messages": ["Saved"], "observations": [{"action": "read_form", "actual": _EMPTY_FORM}]}]
    results = native_scenario.scenario_results(value["scenarios"], parts)
    assert results[0]["messages"] == ["Saved"]


def test_each_named_scenario_gets_its_own_result_and_a_failure_hides_none():
    scenarios = [
        {"name": "Passes", "steps": [{"action": "assert_field", "field": "Total", "equals": "10"}]},
        {"name": "Fails", "steps": [{"action": "assert_field", "field": "Total", "equals": "10"}]},
        {"name": "Stops", "steps": [_READ_FORM, {"action": "input", "field": "Period", "text": "x"}, _READ_FORM]},
        {"name": "Broken", "steps": [_READ_FORM]},
        {"name": "Last", "steps": [_READ_FORM]},
    ]
    parts = [
        {"name": "Passes", "status": "scenario_observed", "finished": True,
         "observations": [{"action": "assert_field", "actual": "10"}]},
        {"name": "Fails", "status": "scenario_observed", "finished": True,
         "observations": [{"action": "assert_field", "actual": "12"}]},
        {"name": "Stops", "status": "scenario_error", "stage": "input", "step": 2, "finished": True,
         "error": "The field selector must match exactly one field.", "observedFields": {"total": 0, "fields": []},
         "observations": [{"action": "read_form", "actual": _EMPTY_FORM}]},
        # Data the driver could not have produced: this scenario fails alone.
        {"name": "Broken", "status": "scenario_observed", "finished": True, "observations": []},
        {"name": "Last", "status": "scenario_observed", "finished": True,
         "observations": [{"action": "read_form", "actual": _EMPTY_FORM}]},
    ]

    results = native_scenario.scenario_results(scenarios, parts)
    verdict = native_scenario.scenarios_verdict(results)

    assert [(result["name"], result["status"]) for result in results] == [
        ("Passes", "scenario_completed"), ("Fails", "assertion_failed"), ("Stops", "scenario_error"),
        ("Broken", "driver_failed"), ("Last", "scenario_completed")]
    assert results[1]["assertions"][0]["actual"] == "12"
    assert results[2]["step"] == 2 and results[2]["observedFields"] == {"total": 0, "fields": []}
    assert results[2]["observations"][0]["action"] == "read_form"
    assert results[4]["reads"][0]["actual"] == _EMPTY_FORM
    assert verdict["ok"] is False
    assert verdict["status"] == "assertion_failed"
    assert verdict["summary"] == {"passed": 2, "failed": ["Fails", "Stops", "Broken"]}


def test_a_stopped_run_keeps_the_finished_scenarios_and_names_the_rest():
    scenarios = [{"name": name, "steps": [dict(_READ_FORM)]} for name in ("First", "Second", "Third")]
    parts = [{"name": "First", "status": "scenario_observed", "finished": True,
              "observations": [{"action": "read_form", "actual": _EMPTY_FORM}]},
             {"name": "Second", "status": "scenario_error", "stage": "read_form", "step": 1}]

    results = native_scenario.scenario_results(scenarios, parts, stopped="A native session exited.")

    assert [(result["name"], result["ok"], result["status"]) for result in results] == [
        ("First", True, "scenario_completed"), ("Second", False, "interrupted"), ("Third", False, "not_run")]
    assert results[1]["error"] == results[2]["error"] == "A native session exited."


def test_scenarios_the_driver_reports_as_not_run_keep_their_reason():
    scenarios = [{"name": name, "steps": [dict(_READ_FORM)]} for name in ("First", "Second", "Third")]
    parts = [{"name": "First", "status": "scenario_observed", "finished": True,
              "observations": [{"action": "read_form", "actual": _EMPTY_FORM}]},
             {"name": "Second", "status": "reopen_failed", "stage": "reopen", "finished": True,
              "error": "A window the previous scenario left did not close: MessageBox"},
             {"name": "Third", "status": "not_run", "finished": True, "error": "The form could not be opened again."}]

    verdict = native_scenario.scenarios_verdict(native_scenario.scenario_results(scenarios, parts))

    assert verdict["status"] == "reopen_failed"
    assert [result["status"] for result in verdict["scenarios"]] == ["scenario_completed", "reopen_failed", "not_run"]
    assert verdict["scenarios"][2]["error"] == "The form could not be opened again."


@pytest.mark.parametrize("parts", [
    [{"name": "Other", "status": "scenario_observed"}],
    [{"name": "Only", "status": "scenario_observed"}, {"name": "Extra", "status": "scenario_observed"}],
    "not a list",
])
def test_scenario_results_the_driver_cannot_have_written_are_refused(parts):
    with pytest.raises(native_scenario.DriverResultError):
        native_scenario.scenario_results([{"name": "Only", "steps": [_READ_FORM]}], parts)


# -- EDT-TEST-23: question dialog (ShowQueryBox) ---------------------------------------------------

def test_click_schema_offers_expect_question():
    clicks = [schema for schema in native_scenario.step_schemas() if schema["properties"]["action"]["const"] == "click"]
    assert clicks
    for schema in clicks:
        q_schema = schema["properties"]["expect_question"]
        assert q_schema["type"] == "object"
        assert q_schema["required"] == ["answer"]
        assert {"text", "contains", "answer"} == set(q_schema["properties"])
        assert q_schema["additionalProperties"] is False


@pytest.mark.parametrize("raw, expected_kind, expected_canonical", [
    ("Yes", "button", "yes"),
    ("Да", "button", "yes"),
    ("да", "button", "yes"),
    ("No", "button", "no"),
    ("Нет", "button", "no"),
    ("OK", "button", "ok"),
    ("ОК", "button", "ok"),
    ("Cancel", "button", "cancel"),
    ("Отмена", "button", "cancel"),
    ("Abort", "button", "abort"),
    ("Прервать", "button", "abort"),
    ("Retry", "button", "retry"),
    ("Повторить", "button", "retry"),
    ("Ignore", "button", "ignore"),
    ("Пропустить", "button", "ignore"),
    ("close", "close", "close"),
    ("Close", "close", "close"),
    ("Закрыть", "close", "close"),
    ("Продолжить без проверки", "button", "Продолжить без проверки"),
])
def test_question_answer_normalization_supports_ru_en_custom_and_close(raw, expected_kind, expected_canonical):
    info = native_scenario.normalize_question_answer(raw)
    assert info["kind"] == expected_kind
    assert info["canonical"] == expected_canonical


@pytest.mark.parametrize("caption, requested, expected", [
    ("Да", "Yes", True),
    ("Yes", "Да", True),
    ("Нет", "No", True),
    ("ОК", "OK", True),
    ("OK", "ОК", True),
    ("Отмена", "Cancel", True),
    ("Продолжить без проверки", "Продолжить без проверки", True),
    ("Да", "Нет", False),
    ("Отмена", "Yes", False),
])
def test_question_button_matching_handles_localization_pairs(caption, requested, expected):
    assert native_scenario.match_question_button(caption, requested) is expected


@pytest.mark.parametrize("expect_question, observed_extra, expected_assertion", [
    (
        {"text": "Удалить все строки?", "answer": "Да"},
        {"questionDialog": "Удалить все строки?", "questionButtons": ["Да", "Нет"],
         "questionAnswer": "Да", "questionAction": "button", "dialogClosed": True},
        {"step": 1, "action": "expect_question", "expected": "Удалить все строки?", "match": "exact",
         "actual": "Удалить все строки?", "answer": "Да", "buttons": ["Да", "Нет"], "ok": True},
    ),
    (
        {"contains": "все строки", "answer": "No"},
        {"questionDialog": "Удалить все строки?", "questionButtons": ["Да", "Нет"],
         "questionAnswer": "Нет", "questionAction": "button", "dialogClosed": True},
        {"step": 1, "action": "expect_question", "expected": "все строки", "match": "contains",
         "actual": "Удалить все строки?", "answer": "Нет", "buttons": ["Да", "Нет"], "ok": True},
    ),
    (
        {"text": "Удалить все строки?", "answer": "close"},
        {"questionDialog": "Удалить все строки?", "questionButtons": ["Да", "Нет"],
         "questionAnswer": "close", "questionAction": "close", "dialogClosed": True},
        {"step": 1, "action": "expect_question", "expected": "Удалить все строки?", "match": "exact",
         "actual": "Удалить все строки?", "answer": "close", "buttons": ["Да", "Нет"],
         "closedBy": "window", "ok": True},
    ),
    (
        {"text": "Выберите режим", "answer": "Оставить 1 строку"},
        {"questionDialog": "Выберите режим", "questionButtons": ["Оставить 1 строку", "Отмена"],
         "questionAnswer": "Оставить 1 строку", "questionAction": "button", "dialogClosed": True},
        {"step": 1, "action": "expect_question", "expected": "Выберите режим", "match": "exact",
         "actual": "Выберите режим", "answer": "Оставить 1 строку",
         "buttons": ["Оставить 1 строку", "Отмена"], "ok": True},
    ),
])
def test_expected_question_evaluates_exact_contains_custom_and_close(expect_question, observed_extra, expected_assertion):
    steps = [
        {"action": "click", "button": "Очистить", "expect_question": expect_question},
        {"action": "assert_field", "field": "RowCount", "equals": "3"},
    ]
    native_scenario.validate(_scenario(*steps))
    observations = [
        {"action": "click", "completed": True, **observed_extra},
        {"action": "assert_field", "actual": "3"},
    ]
    result = native_scenario.evaluate(steps, observations)
    assert result["ok"] is True
    assert result["status"] == "scenario_completed"
    assert result["assertions"][0] == expected_assertion


def test_expected_question_rejects_mismatched_text_or_broken_driver_observations():
    step = {"action": "click", "button": "Clear", "expect_question": {"text": "Delete all?", "answer": "Yes"}}
    follow = {"action": "assert_field", "field": "Count", "equals": "1"}
    # Mismatched text fails the assertion.
    mismatch = native_scenario.evaluate(
        [step, follow],
        [{"action": "click", "completed": True, "questionDialog": "Other question?", "questionButtons": ["Yes", "No"],
          "questionAnswer": "Yes", "questionAction": "button", "dialogClosed": True},
         {"action": "assert_field", "actual": "1"}],
    )
    assert mismatch["ok"] is False and mismatch["status"] == "assertion_failed"
    assert mismatch["assertions"][0]["ok"] is False

    # Driver claiming a wrong answer button or unclosed dialog is refused as DriverResultError.
    for broken in (
        {"action": "click", "completed": True, "questionDialog": "Delete all?",
         "questionAnswer": "No", "questionAction": "button", "dialogClosed": True},
        {"action": "click", "completed": True, "questionDialog": "Delete all?",
         "questionAnswer": "Yes", "questionAction": "button", "dialogClosed": False},
        {"action": "click", "completed": True, "questionAnswer": "Yes", "dialogClosed": True},
        {"action": "click", "completed": True, "questionDialog": "Delete all?", "dialogClosed": True},
    ):
        with pytest.raises(native_scenario.DriverResultError, match="question dialog"):
            native_scenario.evaluate([step, follow], [broken, {"action": "assert_field", "actual": "1"}])


@pytest.mark.parametrize("step, pattern", [
    ({"action": "click", "button": "Clear", "expect_question": "Delete?"}, "expect_question must be"),
    ({"action": "click", "button": "Clear", "expect_question": {"answer": "Yes"}}, "missing text or contains"),
    ({"action": "click", "button": "Clear", "expect_question": {"text": "Delete?"}}, "missing answer"),
    ({"action": "click", "button": "Clear", "expect_question": {"text": "A", "contains": "A", "answer": "Yes"}},
     "both text and contains"),
    ({"action": "click", "button": "Clear", "expect_question": {"text": "A", "answer": "Yes", "extra": 1}},
     "unexpected extra"),
    ({"action": "click", "button": "Clear", "expect_question": {"text": " ", "answer": "Yes"}},
     "expect_question.text must be"),
    ({"action": "click", "button": "Clear", "expect_question": {"contains": "", "answer": "Yes"}},
     "expect_question.contains must be"),
    ({"action": "click", "button": "Clear", "expect_question": {"text": "A", "answer": " "}},
     "expect_question.answer must be"),
    ({"action": "click", "button": "Clear", "expect_warning": "W",
      "expect_question": {"text": "A", "answer": "Yes"}}, "expect_warning or expect_question, not both"),
    ({"action": "click", "button": "Clear", "expect_error_dialog": "E",
      "expect_question": {"text": "A", "answer": "Yes"}}, "expect_error_dialog or expect_question, not both"),
    ({"action": "input", "field": "F", "text": "1",
      "expect_question": {"text": "A", "answer": "Yes"}}, "unexpected expect_question"),
])
def test_invalid_expect_question_steps_are_rejected(step, pattern):
    with pytest.raises(native_scenario.ScenarioError, match=pattern):
        native_scenario.validate(_scenario(step, {"action": "read_form"}))


def test_expect_question_cannot_replace_trailing_assertion_or_read():
    with pytest.raises(native_scenario.ScenarioError, match="must confirm the result"):
        native_scenario.validate(_scenario(
            {"action": "click", "button": "Clear", "expect_question": {"text": "Delete?", "answer": "Yes"}}
        ))


def test_named_scenario_failure_preserves_question_diagnostics():
    scenarios = [{"name": "Negative control", "steps": [
        {"action": "click", "button": "Clear", "expect_question": {"text": "Expected?", "answer": "Yes"}},
        {"action": "read_form"},
    ]}]
    parts = [{
        "name": "Negative control", "status": "assertion_failed", "stage": "expected_question", "step": 1,
        "finished": True, "error": "Question dialog text did not match.",
        "questionDialog": "Actual question?", "questionButtons": ["Да", "Нет"],
        "expectedQuestion": {"text": "Expected?", "answer": "Yes"},
        "dialog": {"kind": "question", "formName": "MessageBox", "text": "Actual question?", "buttons": ["Да", "Нет"]},
    }]
    results = native_scenario.scenario_results(scenarios, parts)
    assert results[0]["status"] == "assertion_failed"
    assert results[0]["questionDialog"] == "Actual question?"
    assert results[0]["questionButtons"] == ["Да", "Нет"]
    assert results[0]["expectedQuestion"] == {"text": "Expected?", "answer": "Yes"}
    assert results[0]["dialog"]["text"] == "Actual question?"


def test_read_table_preserves_total_rows_and_tail_rows():
    steps = [{"action": "read_table", "field": "ОтчетТабличныйДокумент"}]
    observations = [{
        "action": "read_table",
        "actual": [["Товар", "Сумма"], ["Яблоко", "100,00"]],
        "truncated": True,
        "totalRows": 250,
        "tailRows": [["Итого", "12345,67"]],
    }]
    verdict = native_scenario.evaluate(steps, observations)
    assert verdict["ok"] is True
    read = verdict["reads"][0]
    assert read["truncated"] is True
    assert read["totalRows"] == 250
    assert read["tailRows"] == [["Итого", "12345,67"]]


def test_read_form_accepts_tables_and_sheets_with_or_without_tail_rows():
    steps = [{"action": "read_form"}]
    observations = [{
        "action": "read_form",
        "actual": {
            "fields": [{"name": "Наименование", "title": "Наименование", "presentation": "ТехноСтрой"}],
            "tables": [{
                "name": "КонтактныеЛица",
                "title": "Контактные лица",
                "columns": [{"name": "ФИО", "title": "ФИО"}],
                "rows": [["Иванов"]],
                "truncated": False,
                "tailRows": [],
            }],
            "spreadsheets": [{
                "name": "Отчет",
                "title": "Отчет",
                "rows": [["Итого", "100"]],
                "truncated": False,
                "totalRows": 1,
                "tailRows": [],
            }],
            "truncated": False,
        },
    }]
    verdict = native_scenario.evaluate(steps, observations)
    assert verdict["ok"] is True
    assert verdict["status"] == "scenario_completed"


def test_assert_field_default_remains_strict_string_while_number_and_date_modes_normalize():
    # Default string comparison stays strict (no silent coercion of numbers or date tails).
    strict_steps = [
        {"action": "assert_field", "field": "TotalAmount", "equals": "13724516.74"},
        {"action": "assert_field", "field": "DocDate", "equals": "01.03.2024"},
    ]
    native_scenario.validate(_scenario(*strict_steps))
    strict_res = native_scenario.evaluate(strict_steps, [
        {"action": "assert_field", "actual": "13\u00a0724\u00a0516,74"},
        {"action": "assert_field", "actual": "01.03.2024 0:00:00"},
    ])
    assert strict_res["ok"] is False
    assert strict_res["status"] == "assertion_failed"
    assert [a["ok"] for a in strict_res["assertions"]] == [False, False]
    assert "compareAs" not in strict_res["assertions"][0]

    # Explicit compareAs="number" and numberEquals handle space/NBSP/narrow-NBSP grouping and comma/dot decimals.
    num_steps = [
        {"action": "assert_field", "field": "AmountNbsp", "equals": "13724516.74", "compareAs": "number"},
        {"action": "assert_field", "field": "AmountFloat", "numberEquals": 13724516.74},
        {"action": "assert_field", "field": "AmountNarrow", "numberEquals": "13 724 516,740"},
        {"action": "assert_field", "field": "NegativeSum", "equals": -1250.5, "compareAs": "number"},
    ]
    native_scenario.validate(_scenario(*num_steps))
    num_res = native_scenario.evaluate(num_steps, [
        {"action": "assert_field", "actual": "13\u00a0724\u00a0516,74"},
        {"action": "assert_field", "actual": "13\u202f724\u202f516,74"},
        {"action": "assert_field", "actual": "13724516.74"},
        {"action": "assert_field", "actual": "\u22121\u00a0250,50"},
    ])
    assert num_res["ok"] is True
    assert all(a["ok"] and a["compareAs"] == "number" for a in num_res["assertions"])

    # Any distinct number or unparseable presentation strictly fails numeric comparison.
    num_mismatch = native_scenario.evaluate(
        [{"action": "assert_field", "field": "AmountNbsp", "numberEquals": 13724516.75}],
        [{"action": "assert_field", "actual": "13\u00a0724\u00a0516,74"}],
    )
    assert num_mismatch["ok"] is False and num_mismatch["status"] == "assertion_failed"
    num_non_numeric = native_scenario.evaluate(
        [{"action": "assert_field", "field": "AmountNbsp", "numberEquals": 1020}],
        [{"action": "assert_field", "actual": "10 20"}],
    )
    assert num_non_numeric["ok"] is False

    # Explicit compareAs="date" and dateEquals match calendar dates across DD.MM.YYYY and YYYY-MM-DD ignoring time tails.
    date_steps = [
        {"action": "assert_field", "field": "StartDate", "equals": "01.03.2024", "compareAs": "date"},
        {"action": "assert_field", "field": "EndDate", "dateEquals": "2024-03-01"},
        {"action": "assert_field", "field": "IsoField", "dateEquals": "01.03.2024"},
    ]
    native_scenario.validate(_scenario(*date_steps))
    date_res = native_scenario.evaluate(date_steps, [
        {"action": "assert_field", "actual": "01.03.2024 0:00:00"},
        {"action": "assert_field", "actual": "01.03.2024 00:00"},
        {"action": "assert_field", "actual": "2024-03-01T14:25:00"},
    ])
    assert date_res["ok"] is True
    assert all(a["ok"] and a["compareAs"] == "date" for a in date_res["assertions"])

    date_mismatch = native_scenario.evaluate(
        [{"action": "assert_field", "field": "StartDate", "dateEquals": "01.03.2024"}],
        [{"action": "assert_field", "actual": "02.03.2024 0:00:00"}],
    )
    assert date_mismatch["ok"] is False and date_mismatch["status"] == "assertion_failed"


@pytest.mark.parametrize("bad_step", [
    {"action": "assert_field", "field": "Total", "equals": 10},
    {"action": "assert_field", "field": "Total", "equals": "10", "compareAs": "approx"},
    {"action": "assert_field", "field": "Total", "equals": "not-a-number", "compareAs": "number"},
    {"action": "assert_field", "field": "Total", "numberEquals": "not-a-number"},
    {"action": "assert_field", "field": "Total", "numberEquals": True},
    {"action": "assert_field", "field": "DocDate", "equals": "31.02.2024", "compareAs": "date"},
    {"action": "assert_field", "field": "DocDate", "dateEquals": "yesterday"},
    {"action": "assert_field", "field": "Total", "equals": "10", "numberEquals": 10},
    {"action": "assert_field", "field": "Total", "numberEquals": 10, "compareAs": "date"},
    {"action": "assert_field", "field": "DocDate", "dateEquals": "01.03.2024", "compareAs": "number"},
])
def test_assert_field_rejects_invalid_compare_modes_and_malformed_expectations(bad_step):
    with pytest.raises(native_scenario.ScenarioError):
        native_scenario.validate(_scenario(bad_step))


def test_native_form_manager_bsl_falls_back_to_active_child_form_on_click_and_fields():
    """RunScenario switches Target to an opened child/modal form when a button or field is not on the parent."""
    from pathlib import Path

    bsl = (Path(native_form.__file__).parent / "native_form_manager.bsl").read_text(encoding="utf-8")
    assert "Function ActiveWindowForms(Application)" in bsl
    assert "Application.GetActiveWindow()" in bsl
    assert 'TypeOf(Candidate) = Type("TestedForm")' in bsl
    assert "Function FindButtonsInActiveChildForm(Application, Target, Step, WaitSeconds = 0)" in bsl
    assert "Target = ChildHit.target;" in bsl
    assert "Buttons = ChildHit.buttons;" in bsl
    # Field/table steps also follow an active child form when not found on the original Target.
    assert "If Tables.Count() = 0 And Fields.Count() = 0 Then" in bsl
    assert "For Each Candidate In ActiveWindowForms(Application) Do" in bsl


def test_native_form_manager_bsl_rebinds_closed_target_after_child_form_closes():
    """Closed child-form Target is detected via GetChildObjects probe and rebound before steps, after click, and before webLayout."""
    from pathlib import Path

    bsl = (Path(native_form.__file__).parent / "native_form_manager.bsl").read_text(encoding="utf-8")

    # Helper definitions: probe GetChildObjects safely, skip system dialogs, and fall back to active / original / open forms.
    assert "Function IsLiveTarget(FormTarget)" in bsl
    assert "FormTarget.GetChildObjects();" in bsl
    assert "Function IsSystemDialogForm(FormTarget)" in bsl
    assert "Function EnsureLiveTarget(Application, Target, OriginalTarget = Undefined)" in bsl
    assert "For Each Candidate In ActiveWindowForms(Application) Do" in bsl
    assert "If OriginalTarget <> Undefined And IsLiveTarget(OriginalTarget) Then" in bsl
    assert 'For Each Candidate In Application.FindObjects(Type("TestedForm")) Do' in bsl

    # RunScenario preserves OriginalTarget (Target passed by ref) and refreshes before every step and after click.
    run_scenario_start = bsl.index("Procedure RunScenario(")
    run_scenario_end = bsl.index("EndProcedure", run_scenario_start)
    run_scenario = bsl[run_scenario_start:run_scenario_end]
    assert "Val Target" not in run_scenario.splitlines()[0]
    assert "OriginalTarget = Target;" in run_scenario
    assert run_scenario.count("Target = EnsureLiveTarget(Application, Target, OriginalTarget);") >= 5

    # Refresh happens BEFORE step dispatch (including read_form -> ReadForm -> GetChildObjects)
    # and AFTER click handling completes.
    loop_pos = run_scenario.index("For Each Step In Steps Do")
    ensure_before_step = run_scenario.index("Target = EnsureLiveTarget(Application, Target, OriginalTarget);", loop_pos)
    click_pos = run_scenario.index('If Step.action = "click" Then', loop_pos)
    read_form_pos = run_scenario.index('ElsIf Step.action = "read_form" Then', loop_pos)
    assert loop_pos < ensure_before_step < click_pos < read_form_pos

    unexpected_pos = run_scenario.index("ElsIf UnexpectedDialog(Application, Target, Report) Then", click_pos)
    ensure_after_click = run_scenario.index("Target = EnsureLiveTarget(Application, Target, OriginalTarget);", unexpected_pos)
    assert unexpected_pos < ensure_after_click < read_form_pos

    # RunCheck and RunNavigationScenarios also rebind before reading webLayout via GetChildObjects.
    run_check = bsl[bsl.index("Procedure RunCheck("):bsl.index("EndProcedure", bsl.index("Procedure RunCheck("))]
    assert "OriginalTarget = Target;" in run_check
    assert run_check.index("Target = EnsureLiveTarget(Application, Target, OriginalTarget);") < run_check.index(
        "CollectItems(Target.GetChildObjects()"
    )

    run_nav = bsl[
        bsl.index("Procedure RunNavigationScenarios("):bsl.index("EndProcedure", bsl.index("Procedure RunNavigationScenarios("))
    ]
    assert "OriginalTarget = Target;" in run_nav
    assert run_nav.index("Target = EnsureLiveTarget(Application, Target, OriginalTarget);") < run_nav.index(
        "CollectItems(Target.GetChildObjects()"
    )

    # RaisedDialog tolerates an already-closed Target handle without throwing on Target.FormName.
    raised = bsl[bsl.index("Function RaisedDialog("):bsl.index("EndFunction", bsl.index("Function RaisedDialog("))]
    assert "Try" in raised and "Target.FormName" in raised


def test_native_form_manager_bsl_closes_main_window_forms_and_guards_navigation_scenarios():
    """CloseLeftWindows closes floating windows then main-window forms, bounds action timeout, and forwards host cleanup."""
    from pathlib import Path

    bsl = (Path(native_form.__file__).parent / "native_form_manager.bsl").read_text(encoding="utf-8")

    # TestedForm does not expose Close() in 1C:Enterprise; closing goes through Window.Close() or FormClose button.
    assert "OpenForm.Close()" not in bsl

    # Action timeout helpers guard Window.Close() and Target.Activate() against infinite client stalls.
    assert "Function SetActionTimeout(Application, Seconds)" in bsl
    assert "Application.GetMaxActionExecutionTime()" in bsl
    assert "Application.SetMaxActionExecutionTime(Seconds)" in bsl
    assert "Procedure RestoreActionTimeout(Application, Previous)" in bsl

    close_left = bsl[bsl.index("Procedure CloseLeftWindows("):bsl.index("EndProcedure", bsl.index("Procedure CloseLeftWindows("))]
    assert "LeftWindow(Application, Kept)" in close_left
    assert "SetActionTimeout(Application, ActionLimit)" in close_left
    assert "RestoreActionTimeout(Application, PreviousLimit)" in close_left
    assert "CloseMainWindowForms(Application, Request, Kept, DiscardChanges, ActionLimit);" in close_left
    assert close_left.index("LeftWindow(Application, Kept)") < close_left.index("CloseMainWindowForms(")

    close_main = bsl[bsl.index("Procedure CloseMainWindowForms("):bsl.index("EndProcedure", bsl.index("Procedure CloseMainWindowForms("))]
    assert "If Not Window.IsMain Or Window.HomePage Then" in close_main
    assert "Kept.Find(NormalizeFormName(OpenForm.FormName)) <> Undefined" in close_main
    assert "TryCloseFormByButton(Application, OpenForm, Request, DiscardChanges, ActionLimit)" in close_main

    try_close = bsl[bsl.index("Function TryCloseFormByButton("):bsl.index("EndFunction", bsl.index("Function TryCloseFormByButton("))]
    assert '"ФормаЗакрыть"' in try_close and '"FormClose"' in try_close
    assert "OpenForm.WaitForClosing(CloseWait)" in try_close
    assert "DismissDiscardDialog(Application, OpenForm, Request.waitSeconds)" in try_close

    # ScenarioTargetRequest falls back from Scenario.navigationLink to top-level Request.navigationLink.
    target_req = bsl[bsl.index("Function ScenarioTargetRequest("):bsl.index("EndFunction", bsl.index("Function ScenarioTargetRequest("))]
    assert 'If Request.Property("navigationLink") And Not IsBlankString(Request.navigationLink) Then' in target_req
    assert 'If Scenario.Property("navigationLink") And Not IsBlankString(Scenario.navigationLink) Then' in target_req
    assert 'Copy.Insert("navigationLink", TargetLink);' in target_req

    # RunNavigationScenarios passes closeOpenForms + keptTitles to host navigate checkpoint and activates Target.
    run_nav = bsl[
        bsl.index("Procedure RunNavigationScenarios("):bsl.index("EndProcedure", bsl.index("Procedure RunNavigationScenarios("))
    ]
    assert "KeptTitles = KeptFormTitles(Application, Kept);" in run_nav
    assert '"index,navigationLink,form,closeOpenForms,keptTitles"' in run_nav
    assert "ScenarioReq.navigationLink" in run_nav
    assert "Target.Activate();" in run_nav
    assert run_nav.index("Target.Activate();") < run_nav.index("MessageWindow = TargetWindow(Application, Target, ScenarioReq);")

    # OpenedTarget also bounds Target.Activate() with SetActionTimeout/RestoreActionTimeout.
    opened = bsl[bsl.index("Function OpenedTarget("):bsl.index("EndFunction", bsl.index("Function OpenedTarget("))]
    assert "PreviousLimit = SetActionTimeout(Application, ActionLimit);" in opened
    assert "RestoreActionTimeout(Application, PreviousLimit);" in opened


def test_native_form_manager_bsl_switches_target_to_opened_child_form_after_click():
    """After click opens a new non-system child form, RunScenario switches Target to it before read_form and webLayout."""
    from pathlib import Path

    bsl = (Path(native_form.__file__).parent / "native_form_manager.bsl").read_text(encoding="utf-8")

    assert "Function FormIdentityKey(FormTarget)" in bsl
    assert "Function OpenFormKeys(Application)" in bsl
    assert "Function ActiveOpenedForm(Application, Target, BeforeKeys)" in bsl

    active_fn = bsl[
        bsl.index("Function ActiveOpenedForm("):bsl.index("EndFunction", bsl.index("Function ActiveOpenedForm("))
    ]
    assert "ActiveWindowForms(Application)" in active_fn
    assert "Not IsSystemDialogForm(Candidate) And IsLiveTarget(Candidate)" in active_fn
    assert "BeforeKeys.Find(FormKey) = Undefined" in active_fn
    assert "Not FormListContainsTarget(ActiveForms, Target)" in active_fn

    run_scenario = bsl[
        bsl.index("Procedure RunScenario("):bsl.index("EndProcedure", bsl.index("Procedure RunScenario("))
    ]
    before_pos = run_scenario.index("BeforeForms = OpenFormKeys(Application);")
    click_pos = run_scenario.index("Button.Click();")
    unexpected_pos = run_scenario.index("ElsIf UnexpectedDialog(Application, Target, Report) Then")
    ensure_pos = run_scenario.index("Target = EnsureLiveTarget(Application, Target, OriginalTarget);", unexpected_pos)
    switch_pos = run_scenario.index("ActiveChild = ActiveOpenedForm(Application, Target, BeforeForms);", ensure_pos)
    read_form_pos = run_scenario.index('ElsIf Step.action = "read_form" Then')
    assert before_pos < click_pos < unexpected_pos < ensure_pos < switch_pos < read_form_pos
    assert "If ActiveChild <> Undefined Then" in run_scenario[switch_pos:read_form_pos]
    assert "Target = ActiveChild;" in run_scenario[switch_pos:read_form_pos]


def test_native_form_manager_bsl_caps_read_form_table_cells_under_web_layout():
    """CollectItems passes a cell budget to ReadFormTable under webLayout while explicit read_table remains uncapped."""
    from pathlib import Path

    bsl = (Path(native_form.__file__).parent / "native_form_manager.bsl").read_text(encoding="utf-8")

    collect = bsl[
        bsl.index("Procedure CollectItems("):bsl.index("EndProcedure", bsl.index("Procedure CollectItems("))
    ]
    assert 'MaxCells = ?(Request.Property("webLayout"), 80, Undefined);' in collect
    assert "FormTable = ReadFormTable(Item, Request, True, 50, MaxCells);" in collect

    read_table = bsl[
        bsl.index("Function ReadFormTable("):bsl.index("EndFunction", bsl.index("Function ReadFormTable("))
    ]
    assert "MaxCells = Undefined" in read_table.splitlines()[0]
    assert "If MaxCells <> Undefined And Columns.Count() > 0 Then" in read_table
    assert "CellRowLimit = Int(MaxCells / Columns.Count());" in read_table
    assert "If State.truncated And MaxCells = Undefined Then" in read_table

    # Explicit read_table / assert_table / assert_table_size stays uncapped (no MaxCells argument).
    run_scenario = bsl[
        bsl.index("Procedure RunScenario("):bsl.index("EndProcedure", bsl.index("Procedure RunScenario("))
    ]
    assert 'FormTable = ReadFormTable(Tables[0], Request, Step.action = "read_table");' in run_scenario


def test_embedded_bsl_modules_do_not_shadow_platform_global_properties():
    """Local variables, loop targets, and parameters in embedded BSL must not collide with 1C read-only globals."""
    import re
    from pathlib import Path

    # Read-only 1C:Enterprise global-context properties, system enums/value sets, and BSL keywords.
    # Assigning to e.g. `Key = ...` fails at runtime with "Поле объекта недоступно для записи (Клавиша)".
    forbidden = {name.lower() for name in (
        # System enums and system value sets
        "Key", "Keys", "Chars", "Colors", "WebColors", "WindowsColors", "StyleColors",
        "PaletteColors", "Fonts", "WindowsFonts", "StyleFonts", "Styles", "StyleBorders",
        "Pictures", "PictureLib", "StyleLib", "FormType", "FormFieldType", "DialogReturnCode",
        "QuestionDialogMode", "TextEncoding", "StandardBeginningDateVariant",
        "StandardPeriodVariant", "AllowedLength", "AllowedSign", "DateFractions",
        "SortDirection", "ComparisonType", "FillCheckErrorStatus", "DataLockMode",
        "TransactionIsolationLevel", "MessageStatus", "EventLogLevel", "SearchDirection",
        "UseMode", "ViewStatusLocation", "ChildFormItemsGroup", "CommandBarLocation",
        "FormWindowOpeningMode", "WindowOpeningMode", "AutoSaveFormDataInSettings",
        "ApplicationRunMode", "PlatformType",
        # Global context read-only properties
        "Metadata", "Constants", "Catalogs", "Documents", "DocumentJournals", "Enums",
        "Reports", "DataProcessors", "ChartsOfCharacteristicTypes", "ChartsOfAccounts",
        "ChartsOfCalculationTypes", "ExchangePlans", "BusinessProcesses", "Tasks",
        "InformationRegisters", "AccumulationRegisters", "AccountingRegisters",
        "CalculationRegisters", "FilterCriteria", "Sequences", "ExternalDataSources",
        "ExternalDataProcessors", "ExternalReports", "SessionParameters",
        "CommonSettingsStorage", "SystemSettingsStorage", "FormDataSettingsStorage",
        "ReportsVariantsStorage", "ReportsUserSettingsStorage",
        "DynamicListsUserSettingsStorage", "SettingsStorages", "WorkingDate",
        "WorkingDateUse", "StandardBeginningDate", "Files", "FileStreams", "Users",
        "InfoBaseUsers", "BackgroundJobs", "ScheduledJobs", "FullTextSearch",
        "GlobalSearch", "ErrorProcessing", "ClientApplication", "MainInterface",
        "MainStyle", "LaunchParameter", "LaunchURL", "XDTOFactory", "XDTOSerializer",
        "WSReferences", "ConfigurationExtensions", "BinaryDataStorage", "DataHistory",
        "CollaborationSystem", "CryptoTools", "ClipboardTools", "MailTools",
        "MultimediaTools", "DeviceTools", "LocationTools", "TelephonyTools",
        "ClientNotifications", "OSTaskbar",
        # BSL reserved keywords
        "If", "Then", "ElsIf", "Else", "EndIf", "For", "Each", "In", "To", "Do",
        "While", "EndDo", "Procedure", "EndProcedure", "Function", "EndFunction",
        "Var", "Val", "Export", "Return", "Continue", "Break", "Goto", "Try",
        "Except", "EndTry", "Raise", "New", "Execute", "AddHandler", "RemoveHandler",
        "And", "Or", "Not", "True", "False", "Undefined", "Null", "Async", "Await",
    )}

    pkg_dir = Path(native_form.__file__).parent
    clashes: list[str] = []
    for filename in ("native_form_manager.bsl", "native_report_loader.bsl"):
        text = (pkg_dir / filename).read_text(encoding="utf-8")
        for lineno, raw in enumerate(text.splitlines(), 1):
            line = re.sub(r"//.*$", "", raw).strip()
            if not line:
                continue
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)", line)
            if m and m.group(1).lower() in forbidden:
                clashes.append(f"{filename}:{lineno}: assignment to {m.group(1)}")
            m = re.match(r"^For\s+(?:Each\s+)?([A-Za-z_][A-Za-z0-9_]*)\s+(?:In|=)", line, re.IGNORECASE)
            if m and m.group(1).lower() in forbidden:
                clashes.append(f"{filename}:{lineno}: loop variable {m.group(1)}")
            m = re.match(r"^(?:Procedure|Function)\s+\w+\s*\(([^)]*)\)", line, re.IGNORECASE)
            if m:
                for param in m.group(1).split(","):
                    name = re.sub(r"^Val\s+", "", param.strip(), flags=re.IGNORECASE).split("=")[0].strip()
                    if name and name.lower() in forbidden:
                        clashes.append(f"{filename}:{lineno}: parameter {name}")

    assert not clashes, "BSL identifiers shadow 1C global properties/keywords:\n" + "\n".join(clashes)









