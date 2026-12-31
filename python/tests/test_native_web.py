import argparse
import base64
import re
import time

import pytest

from edt_bridge_mcp import form_run, native_web, pii


def test_test_port_wait_services_browser_callbacks(monkeypatch):
    checked = []
    monkeypatch.setattr(native_web, "_accepting", lambda port: bool(checked))

    class Apache:
        def poll(self):
            return None

    native_web._wait_port(Apache(), 1538, time.monotonic() + 1, pause=checked.append)
    assert len(checked) == 1


def test_web_address_preserves_internal_link_as_fragment():
    link = "e1cib/data/Catalog.Люди?ref=" + "a" * 32
    url = native_web.client_url(8080, "EdtClient23", link, "en", "Demo Admin")
    from urllib.parse import parse_qs, unquote, urlsplit

    parsed = urlsplit(url)
    assert parsed.netloc == "127.0.0.1:8080"
    assert parse_qs(parsed.query, keep_blank_values=True) == {
        "TestClient": [""], "TestClientID": ["EdtClient23"], "N": ["Demo Admin"]}
    assert unquote(parsed.fragment) == link


def test_web_address_keeps_ampersand_in_navigation_link_query():
    link = "e1cib/data/InformationRegister.Prices?Period=20260101000000&Item=" + "a" * 32
    url = native_web.client_url(8080, "EdtClient23", link, "ru", None)
    assert url.endswith("#" + link)
    assert "%26" not in url.split("#", 1)[1]


def test_masks_sensitive_names_and_values_and_unknown_input():
    rows = [
        ["form0_ФИО_i0", "Тестовый Пример", True],
        ["form0_Amount_i0", "sample@example.invalid", True],
        ["form0_INN_i0", "1234567894", True],
        ["form0_PublicCode_i0", "UNMASKED-TRACE", True],
        ["unknown", "unknown field's value", True],
        ["unknown", "contact: sample@example.invalid", False],
        ["unknown", "Label: quantity", False],
    ]
    assert native_web.mask_indexes(rows, pii.Filter("redact")) == [0, 1, 2, 4, 5]


def test_only_verified_screenshots_survive_text_redaction(tmp_path):
    verified = tmp_path / "safe.png"
    raw = tmp_path / "raw.png"
    for path in (verified, raw):
        path.touch()
    report = {"phases": [{"screenshot": str(verified)}, {"screenshot": str(raw)}]}
    pii.withhold_screenshots(report, preserved={str(verified)})
    assert report["phases"] == [{"screenshot": str(verified)}, {"screenshotWithheld": True}]
    assert verified.is_file() and not raw.exists()


def test_mcp_web_form_returns_the_masked_png_before_cleanup(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "1Cv8.1CD").write_bytes(b"fixture")
    png = b"\x89PNG\r\n\x1a\nproof"
    report_paths = []

    def run(args):
        assert args.test_infobase == source
        assert args.epf is args.erf is None
        assert args.web_client is True
        assert not args.output_dir.is_relative_to(source)
        path = args.output_dir / "steps" / "screenshot.png"
        path.parent.mkdir(parents=True)
        path.write_bytes(png)
        report_paths.append(path)
        return {"ok": True, "status": "scenario_completed",
                "screenshot": str(path), "screenshotMasked": True}

    answer = form_run.run_tool(
        {"form": "Catalog.People.Form.ItemForm", "navigationLink": "e1cib/data/Catalog.People?ref=" + "a" * 32,
         "webClient": True, "steps": [{"action": "read_form"}]},
        runner=run, environ={form_run.ENV_INFOBASE: str(source), form_run.ENV_PLATFORM: str(tmp_path)})
    assert base64.b64decode(answer["screenshotData"]) == png
    assert answer["screenshotMasked"] is True
    assert not report_paths[0].exists()


_RAW_FORM = {
    "title": "Order 7 dated 01.10.2026", "size": "1006x687",
    "items": [
        ["Number", "input", "Number:", "A-7", "576,39 192x25", [], []],
        ["ФИОКонтакта", "input", "Contact:", "Sample Person", "93,73 399x25", ["clipped"], []],
        ["Note", "text", "", "INN 1234567894", "12,120 300x20", [], []],
        ["Phone", "input", "", "+7 912 345-67-89", "12,150 200x25", ["cut"], []],
        ["Code", "input", "Телефон:", "Q-15", "12,180 200x25", [], []],
        ["Pages", "pages", "", "", "12,220 900x300", [], []],
        ["GoodsPage", "page", "Goods", "", "12,220 117x28", ["current"], []],
        ["Post", "button", "", "Post", "300,4 85x27", ["disabled"], []],
    ],
    "tables": [{"name": "Goods", "columns": ["N", "Product", "E-mail"], "current": 0, "more": True,
                "rows": [["1", "Tea", "sample@example.invalid"], ["2", "Milk", ""]]}],
    "messages": ["Filled for sample@example.invalid"], "others": ["Welcome!"], "hidden": ["Comment", "Extra"],
    "truncated": False,
}
_TABLE_COLUMNS = {
    "Goods": [{"name": "N", "title": "N"}, {"name": "Product", "title": "Product"},
              {"name": "Email", "title": "E-mail"}],
}


def test_form_text_writes_one_line_per_item_without_filter():
    text = native_web.form_text(_RAW_FORM, pii.Filter())
    assert text["title"] == "Order 7 dated 01.10.2026"
    assert text["legend"] == "name | kind | title | value | x,y wxh | flags"
    assert text["items"][0] == "Number | input | Number: | A-7 | 576,39 192x25"
    assert text["items"][1] == "ФИОКонтакта | input | Contact: | Sample Person | 93,73 399x25 | clipped"
    assert text["items"][6] == "GoodsPage | page | Goods |  | 12,220 117x28 | current"
    assert text["tables"] == [{"name": "Goods", "columns": "N | Product | E-mail",
                               "rows": ["1 | Tea | sample@example.invalid", "2 | Milk | "],
                               "currentRow": 1, "more": True}]
    assert text["messages"] == ["Filled for sample@example.invalid"]
    assert text["otherWindows"] == ["Welcome!"]
    assert text["hidden"] == "Comment, Extra"
    assert "truncated" not in text


def test_form_text_filters_values_by_name_title_and_shape():
    flt = pii.Filter("redact")
    items = native_web.form_text(_RAW_FORM, flt)["items"]
    # The name says personal data: the value goes whole.
    assert items[1] == "ФИОКонтакта | input | Contact: | [person] | 93,73 399x25 | clipped"
    # A number with the check digits of an INN, in any field.
    assert items[2] == "Note | text |  | INN [inn] | 12,120 300x20"
    assert items[3] == "Phone | input |  | [phone] | 12,150 200x25 | cut"
    # A field named neutrally under a personal title.
    assert items[4] == "Code | input | Телефон: | [phone] | 12,180 200x25"
    text = native_web.form_text(_RAW_FORM, flt, table_columns=_TABLE_COLUMNS)
    assert text["tables"][0]["rows"] == ["1 | Tea | [email]", "2 | Milk | "]
    assert text["messages"] == ["Filled for [email]"]
    # Names, kinds and places are not data.
    assert items[0] == "Number | input | Number: | A-7 | 576,39 192x25"


def test_form_text_survives_the_answer_filter_unchanged():
    flt = pii.Filter("pseudonym", salt="fixed")
    text = native_web.form_text(_RAW_FORM, flt)
    count = flt.count
    assert pii.mask({"webForm": text}, flt) == {"webForm": text}
    assert flt.count == count


def test_form_text_marks_a_cut_list():
    text = native_web.form_text(dict(_RAW_FORM, truncated=True, tables=[], messages=[], others=[], hidden=[]),
                                pii.Filter())
    assert text["truncated"] is True
    assert not {"tables", "messages", "otherWindows", "hidden"} & set(text)


def test_form_text_filters_option_labels_and_filters_values_before_shortening():
    email = "sample@example.invalid"
    comment = "X" * 193 + " " + email
    raw = {"items": [
        ["Channel", "choice", "", email, "0,0 12x12", [], [email, "Other"]],
        ["Comment", "input", "", comment, "0,0 12x12", [], []],
    ]}
    text = native_web.form_text(raw, pii.Filter("redact"))
    assert text["items"][0] == "Channel | choice |  | [email] | 0,0 12x12 | options=[email]/Other"
    assert "sample" not in text["items"][1]


def test_form_text_includes_filtered_spreadsheet_rows():
    sheets = [{"name": "Report", "title": "Report", "rows": [["Total", "100"], ["sample@example.invalid", ""]],
               "truncated": True}]
    text = native_web.form_text(_RAW_FORM, pii.Filter("redact"), sheets=sheets)
    assert text["spreadsheets"] == [
        {"name": "Report", "title": "Report", "rows": ["Total | 100", "[email] | "], "more": True}
    ]


def test_form_text_uses_the_table_column_name_to_filter_cells():
    raw = {"tables": [{"name": "Orders", "columns": ["Recipient"], "rows": [["Sample Person"]]}]}
    columns = {"Orders": [{"name": "ФИО", "title": "Recipient"}]}
    text = native_web.form_text(raw, pii.Filter("redact"), table_columns=columns)
    assert text["tables"][0]["rows"] == ["[person]"]
    unknown = native_web.form_text(raw, pii.Filter("redact"))
    assert unknown["tables"][0]["rows"] == ["[withheld]"]
    assert unknown["tables"][0]["withheld"]


def test_form_text_filters_multiline_values_before_normalizing_whitespace():
    raw = {"items": [["Notes", "input", "", "Header\nCustomerRef=Q5Z", "0,0 12x12", [], []]]}
    sheets = [{"name": "Report", "title": "", "rows": [["Header\nCustomerRef=Q5Z"]]}]
    flt = pii.Filter("redact", values=[("ref", re.compile(r"(?m)^CustomerRef=[A-Z0-9]+$"))])
    text = native_web.form_text(raw, flt, sheets=sheets)
    assert "Header [ref]" in text["items"][0]
    assert text["spreadsheets"][0]["rows"] == ["Header [ref]"]


def test_form_text_limits_large_tables_across_the_whole_form():
    columns = [f"Column {index}" for index in range(30)]
    rows = [["X" * 200] * 30] * 30
    text = native_web.form_text({"tables": [
        {"name": "Goods", "columns": columns, "rows": rows, "current": 29},
        {"name": "Archive", "columns": columns, "rows": rows},
    ]}, pii.Filter())
    assert 0 < len(text["tables"][0]["rows"]) < len(rows)
    assert text["tables"][0]["more"]
    assert "currentRow" not in text["tables"][0]
    assert text["truncated"]


class _Page:
    """The calls capture and read_form make on a Playwright page, recorded."""

    def __init__(self, rows=(), form=None):
        self.rows, self.form, self.calls = list(rows), form, []
        self.context = self

    def new_cdp_session(self, page):
        return self

    def send(self, method, params):
        self.calls.append((method, params))

    def evaluate(self, script, argument):
        self.calls.append(("evaluate", argument))
        return self.rows if argument == native_web._TAG else self.form

    def locator(self, selector):
        return selector

    def screenshot(self, **options):
        self.calls.append(("screenshot", options))
        return b"\x89PNG\r\n\x1a\nproof"


def test_capture_without_filter_takes_the_plain_screenshot(tmp_path):
    pytest.importorskip("playwright.sync_api")
    page = _Page()
    result = native_web.capture(page, tmp_path, pii.Filter(), time.monotonic() + 30)
    assert result == {"screenshot": str(tmp_path / "screenshot.png"), "screenshotMasked": False}
    options = page.calls[-1][1]
    assert not {"mask", "style"} & set(options)
    assert ("Emulation.setScriptExecutionDisabled", {"value": True}) in page.calls
    assert not any(call == ("evaluate", native_web._TAG) for call in page.calls)


def test_capture_with_filter_blurs_pii_and_keeps_icons(tmp_path):
    pytest.importorskip("playwright.sync_api")
    page = _Page(rows=[["form0_ФИО_i0", "Sample", True], ["form0_Count_i0", "3", True]])
    result = native_web.capture(page, tmp_path, pii.Filter("redact"), time.monotonic() + 30)
    assert result["screenshotMasked"] is True
    options = page.calls[-1][1]
    assert "mask" not in options and "mask_color" not in options
    assert options["style"] == native_web._build_mask_style([0])
    assert '[data-edt-bridge-mask~="0"]' in options["style"]
    assert "filter: blur(9px)" in options["style"]
    assert "color: transparent !important; text-shadow: 0 0 11px rgba(60, 60, 60, 0.85)" in options["style"]
    assert "filter: blur(10px)" in native_web._MASK_STYLE
    for forbidden in ("svg", "mask-image: none", "background-image: none", "content: none", "opacity: 0"):
        assert forbidden not in native_web._MASK_STYLE


def test_mcp_web_form_returns_unmasked_png_when_pii_is_off(tmp_path):
    from edt_bridge_mcp import server

    source = tmp_path / "source"
    source.mkdir()
    (source / "1Cv8.1CD").write_bytes(b"fixture")
    png = b"\x89PNG\r\n\x1a\nclean"
    report_paths = []

    def run(args):
        path = args.output_dir / "steps" / "screenshot.png"
        path.parent.mkdir(parents=True)
        path.write_bytes(png)
        report_paths.append(path)
        return {"ok": True, "status": "scenario_completed",
                "screenshot": str(path), "screenshotMasked": False}

    answer = form_run.run_tool(
        {"form": "Catalog.People.Form.ItemForm", "navigationLink": "e1cib/data/Catalog.People?ref=" + "a" * 32,
         "webClient": True, "steps": [{"action": "read_form"}]},
        runner=run, environ={form_run.ENV_INFOBASE: str(source), form_run.ENV_PLATFORM: str(tmp_path)})
    assert base64.b64decode(answer["screenshotData"]) == png
    assert answer["screenshotMasked"] is False
    assert not report_paths[0].exists()

    sent = []
    stdio = server.StdioServer(server.Backend())
    stdio._result = lambda req_id, payload: sent.append((req_id, payload))
    stdio._json_result(1, answer)
    content = sent[0][1]["content"]
    assert len(content) == 2
    assert "screenshotData" not in content[0]["text"]
    assert content[1] == {"type": "image", "mimeType": "image/png", "data": answer["screenshotData"]}


def test_mcp_web_form_fails_closed_when_pii_is_on_and_screenshot_unmasked(tmp_path):
    from edt_bridge_mcp import server

    source = tmp_path / "source"
    source.mkdir()
    (source / "1Cv8.1CD").write_bytes(b"fixture")
    png = b"\x89PNG\r\n\x1a\nunmasked"

    def run_with_marker(args):
        path = args.output_dir / "steps" / "screenshot.png"
        path.parent.mkdir(parents=True)
        path.write_bytes(png)
        return {"ok": True, "status": "scenario_completed", "piiFilter": {"mode": "redact", "masked": 1},
                "screenshot": str(path), "screenshotMasked": False}

    answer = form_run.run_tool(
        {"form": "Catalog.People.Form.ItemForm", "navigationLink": "e1cib/data/Catalog.People?ref=" + "a" * 32,
         "webClient": True, "steps": [{"action": "read_form"}]},
        runner=run_with_marker,
        environ={form_run.ENV_INFOBASE: str(source), form_run.ENV_PLATFORM: str(tmp_path), pii.ENV_MODE: "redact"})
    assert "screenshotData" not in answer

    def run_withheld(args):
        path = args.output_dir / "steps" / "screenshot.png"
        path.parent.mkdir(parents=True)
        path.write_bytes(png)
        return {"ok": True, "status": "scenario_completed",
                "screenshot": str(path), "screenshotWithheld": True, "screenshotMasked": False}

    withheld = form_run.run_tool(
        {"form": "Catalog.People.Form.ItemForm", "navigationLink": "e1cib/data/Catalog.People?ref=" + "a" * 32,
         "webClient": True, "steps": [{"action": "read_form"}]},
        runner=run_withheld, environ={form_run.ENV_INFOBASE: str(source), form_run.ENV_PLATFORM: str(tmp_path)})
    assert "screenshotData" not in withheld

    sent = []
    stdio = server.StdioServer(server.Backend())
    stdio._result = lambda req_id, payload: sent.append((req_id, payload))
    raw_b64 = base64.b64encode(png).decode("ascii")
    stdio._json_result(2, {"ok": True, "piiFilter": {"mode": "redact", "masked": 1},
                           "screenshotMasked": False, "screenshotData": raw_b64})
    content = sent[0][1]["content"]
    assert len(content) == 1
    assert "screenshotData" not in content[0]["text"]
    assert raw_b64 not in content[0]["text"]

    stdio._json_result(3, {"ok": True, "piiFilter": {"mode": "redact", "masked": 1},
                           "screenshotMasked": True, "screenshotData": raw_b64})
    content_masked = sent[1][1]["content"]
    assert len(content_masked) == 2
    assert content_masked[1] == {"type": "image", "mimeType": "image/png", "data": raw_b64}


def test_read_form_passes_the_title_and_limits_and_formats():
    pytest.importorskip("playwright.sync_api")
    page = _Page(form=_RAW_FORM)
    text = native_web.read_form(page, pii.Filter(), "Order 7 dated 01.10.2026")
    assert text["items"][0].startswith("Number | input")
    argument = next(call[1] for call in page.calls if call[0] == "evaluate")
    assert argument == dict(native_web.LAYOUT_LIMITS, title="Order 7 dated 01.10.2026", sheetNames=[])


def test_read_form_without_a_form_is_an_error():
    pytest.importorskip("playwright.sync_api")

    with pytest.raises(native_web.WebError, match="no form"):
        native_web.read_form(_Page(form=None), pii.Filter(), "")


def test_read_form_does_not_attach_spreadsheets_to_an_unmatched_window():
    pytest.importorskip("playwright.sync_api")
    raw = dict(_RAW_FORM, title="Warning", matchedTitle=False)
    sheets = [{"name": "Report", "title": "", "rows": [["Total"]]}]
    text = native_web.read_form(_Page(form=raw), pii.Filter(), "Report", sheets=sheets)
    assert text["title"] == "Warning"
    assert "spreadsheets" not in text


def test_read_form_uses_filtered_manager_messages_when_the_panel_is_not_in_the_dom():
    pytest.importorskip("playwright.sync_api")
    raw = dict(_RAW_FORM, matchedTitle=True, messages=[])
    text = native_web.read_form(_Page(form=raw), pii.Filter("redact"), "Order",
                                panel_messages=["Saved for sample@example.invalid"])
    assert text["messages"] == ["Saved for [email]"]


@pytest.mark.parametrize("read_failed", [False, True])
def test_mcp_web_form_text_without_image(tmp_path, read_failed):
    source = tmp_path / "source"
    source.mkdir()
    (source / "1Cv8.1CD").write_bytes(b"fixture")

    def run(args):
        if read_failed:
            return {"ok": True, "status": "scenario_completed", "webFormError": "The web client shows no form."}
        path = args.output_dir / "screenshot.png"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"\x89PNG\r\n\x1a\nproof")
        return {"ok": True, "status": "scenario_completed", "screenshot": str(path), "screenshotMasked": True,
                "webForm": {"title": "Item", "items": ["Code | input | Code: | 7 | 0,0 10x10"]},
                "phases": [{"name": "steps", "screenshot": str(path)}]}

    answer = form_run.run_tool(
        {"form": "Catalog.People.Form.ItemForm", "navigationLink": "e1cib/data/Catalog.People?ref=" + "a" * 32,
         "webClient": True, "screenshot": False, "steps": [{"action": "read_form"}]},
        runner=run, environ={form_run.ENV_INFOBASE: str(source), form_run.ENV_PLATFORM: str(tmp_path)})
    assert "screenshotData" not in answer
    if read_failed:
        assert answer["ok"] is False
        assert answer["status"] == "form_text_failed"
        assert answer["error"] == "The web client shows no form."
    else:
        assert answer["webForm"]["items"] == ["Code | input | Code: | 7 | 0,0 10x10"]


def test_web_client_runs_without_the_personal_data_filter(tmp_path, monkeypatch):
    from edt_bridge_mcp import native_form

    monkeypatch.delenv(pii.ENV_MODE, raising=False)
    seen = {}

    def check(args, base, external, output, report):
        seen["filter"] = args._web_filter
        report.update(ok=True, status="scenario_completed")

    monkeypatch.setattr(native_form, "_validated_paths", lambda args: (tmp_path, None, tmp_path / "out"))
    monkeypatch.setattr(native_form, "_native_check", check)
    args = argparse.Namespace(scope="application", web_client=True, scenario=None, form="Catalog.People.Form.Item",
                              form_title=None, navigation_link="e1cib/data/Catalog.People?ref=" + "a" * 32,
                              epf=None, erf=None, button="Save")
    report = native_form.run(args)
    assert report["status"] == "scenario_completed"
    assert seen["filter"].active is False
    assert "piiFilter" not in report


def test_observed_title_comes_from_the_result_or_the_progress():
    from edt_bridge_mcp import native_form

    assert native_form._observed_title({"interaction": {"observedTitle": "Order 7"}}) == "Order 7"
    assert native_form._observed_title({"lastInteraction": {"observedTitle": "Item"}}) == "Item"
    assert native_form._observed_title({"interaction": {"status": "form_not_found"}}) == ""


def test_web_external_upload_has_no_navigation_fragment():
    url = native_web.client_url(8080, "EdtClient23", None, "en", None)
    assert url == "http://127.0.0.1:8080/test/en_US/?TestClient&TestClientID=EdtClient23"


@pytest.mark.parametrize(("interface", "flag"), [("taxi", "iTaxi"), ("v85", "i85")])
def test_web_address_adds_interface_flag(interface, flag):
    from urllib.parse import parse_qs, urlsplit

    url = native_web.client_url(8080, "EdtClient23", None, "ru", "Admin", interface=interface)
    parsed = urlsplit(url)
    assert parsed.path == "/test/ru_RU/"
    assert parse_qs(parsed.query, keep_blank_values=True) == {
        "TestClient": [""], flag: [""], "TestClientID": ["EdtClient23"], "N": ["Admin"]}
    assert f"TestClient&{flag}&" in parsed.query


def test_mcp_web_external_form_uses_private_runner_copy(tmp_path):
    (tmp_path / "1Cv8.1CD").write_bytes(b"fixture")
    artifact = tmp_path / "Report.erf"
    artifact.touch()

    def run(args):
        assert args.scope == "fixture"
        assert args.test_infobase == tmp_path
        assert args.web_client is True and args.erf == artifact
        assert args.navigation_link is None
        return {"ok": True, "status": "scenario_completed"}

    answer = form_run.run_tool(
        {"path": str(artifact), "form": "ExternalReport.Report.Form",
         "webClient": True, "steps": [{"action": "read_form"}]},
        runner=run, environ={form_run.ENV_INFOBASE: str(tmp_path), form_run.ENV_PLATFORM: str(tmp_path)})
    assert answer["ok"] is True


class _Refused(Exception):
    """The Playwright error a fake page raises."""


class _StartPage:
    """A web client page with windows over the main window, as File - Open meets them.

    windows lists the windows from the top: each is a dict with the title and the answer caption it has. covered
    makes the first click on an answer fail, as when a list a navigation link opened lies over the window.
    """

    def __init__(self, windows=(), covered=False, refuse_menu=0, *, v85_modal=False, text_only_answers=False,
                 shortcut_opens=False, wait_for_ok_ready=False):
        self.windows, self.covered, self.refuse_menu = [dict(window) for window in windows], covered, refuse_menu
        self.v85_modal, self.text_only_answers = v85_modal, text_only_answers
        self.shortcut_opens, self.wait_for_ok_ready = shortcut_opens, wait_for_ok_ready
        self.dialog_open = False
        self.actions, self.timeouts, self.uploaded = [], [], None
        self.keyboard = self

    def press(self, key):
        self.actions.append(("press", key))
        if key == "Escape" and self.covered:
            self.covered = False
        if key == "Control+o" and self.shortcut_opens and not self.windows:
            self.dialog_open = True

    def wait_for_timeout(self, milliseconds):
        self.actions.append(("wait", milliseconds))

    def evaluate(self, script):
        assert script == native_web._WINDOWS
        return [window["title"] for window in self.windows]

    def get_by_title(self, caption, exact):
        assert exact is True
        return _Answer(self, caption, enabled=not self.text_only_answers)

    def get_by_text(self, caption, exact):
        assert exact is True
        return _Answer(self, caption, enabled=self.text_only_answers)

    def locator(self, selector):
        return _Element(self, selector)


class _Answer:
    def __init__(self, page, caption, *, enabled=True):
        self.page, self.caption, self.enabled = page, caption, enabled
        self.first = self

    def count(self):
        if not self.enabled:
            return 0
        return int(any(window.get("answer") == self.caption for window in self.page.windows[:1]))

    def click(self, timeout):
        self.page.actions.append(("answer", self.caption))
        if self.page.covered:
            raise _Refused("<div> from <div id=ps1win> subtree intercepts pointer events")
        self.page.windows.pop(0)


class _Element:
    def __init__(self, page, selector):
        self.page, self.selector = page, selector
        self.first = self

    def is_visible(self):
        if self.selector == "#modalSurface":
            return bool(self.page.windows) and not self.page.v85_modal
        if self.selector == "[id^=ps][id$=win].surfaceBlack":
            return bool(self.page.windows) and self.page.v85_modal
        if self.selector == "#fileSelectInput":
            return self.page.dialog_open
        return self.selector == "#fileSelectDialogOk"

    def wait_for(self, *, state, timeout):
        self.page.actions.append(("wait_for", self.selector, state))
        if self.selector == "#fileSelectInput":
            if not self.page.dialog_open:
                raise _Refused("waiting for #fileSelectInput timed out")
            return
        if self.selector == "#fileSelectDialogOk:not(.pressDisabled)":
            if not self.page.wait_for_ok_ready or self.page.uploaded is not None:
                return
            raise _Refused("confirm button is still disabled")

    def click(self, timeout):
        self.page.actions.append(("click", self.selector))
        self.page.timeouts.append((self.selector, timeout))
        if self.page.windows or (self.selector == "#captionbarMore" and self.page.refuse_menu):
            if self.selector == "#captionbarMore" and self.page.refuse_menu:
                self.page.refuse_menu -= 1
            raise _Refused("<div id=modalSurface> intercepts pointer events")

    def hover(self, timeout):
        self.page.actions.append(("hover", self.selector))

    def set_input_files(self, path, timeout):
        self.page.uploaded = path


def _clicks(page):
    return [action for action in page.actions if action[0] in ("answer", "click", "press")]


_MOVED = {"title": "Информационная база была перемещена или восстановлена из резервной копии",
          "answer": "Это копия информационной базы"}


def test_the_window_of_a_moved_infobase_is_answered_before_file_open(tmp_path):
    page = _StartPage([_MOVED])
    answered = native_web._open_external(page, tmp_path / "Sample.epf", time.monotonic() + 60, _Refused)
    assert answered == [_MOVED["title"]]
    assert _clicks(page) == [("answer", "Это копия информационной базы"), ("click", "#captionbarMore"),
                             ("click", "#fileOpen"), ("click", "#fileSelectDialogOk")]
    assert page.uploaded == str(tmp_path / "Sample.epf")


def test_a_window_over_the_answer_is_closed_with_escape_first(tmp_path):
    page = _StartPage([_MOVED], covered=True)
    answered = native_web._open_external(page, tmp_path / "Sample.epf", time.monotonic() + 60, _Refused)
    assert answered == [_MOVED["title"]]
    assert _clicks(page)[:3] == [("answer", "Это копия информационной базы"), ("press", "Escape"),
                                 ("answer", "Это копия информационной базы")]


def test_the_english_caption_answers_the_window_too(tmp_path):
    window = {"title": "The infobase was moved or restored from a backup", "answer": "This is a copy of the infobase"}
    page = _StartPage([window])
    assert native_web._open_external(page, tmp_path / "Sample.epf", time.monotonic() + 60, _Refused) == [
        window["title"]]


def test_a_window_without_an_answer_stops_the_run_with_its_title(tmp_path):
    page = _StartPage([{"title": "Unexpected question"}])
    with pytest.raises(native_web.WebError) as raised:
        native_web._open_external(page, tmp_path / "Sample.epf", time.monotonic() + 600, _Refused)
    assert raised.value.status == "web_start_window"
    assert "Unexpected question" in str(raised.value)
    assert raised.value.details == {"blockingWindows": ["Unexpected question"], "answeredWindows": []}
    # The run waits a few seconds for a short window, not until its time limit.
    waits = [action for action in page.actions if action[0] == "wait"]
    assert len(waits) == native_web.UNKNOWN_WINDOW_SECONDS
    assert not [action for action in page.actions if action == ("click", "#captionbarMore")]


def test_a_menu_refused_once_is_tried_again_after_escape(tmp_path):
    page = _StartPage(refuse_menu=1)
    assert native_web._open_external(page, tmp_path / "Sample.epf", time.monotonic() + 60, _Refused) == []
    assert _clicks(page)[:3] == [("click", "#captionbarMore"), ("press", "Escape"), ("click", "#captionbarMore")]
    assert page.uploaded == str(tmp_path / "Sample.epf")


def test_v85_modal_without_modal_surface_is_answered_and_opened_with_ctrl_o(tmp_path):
    page = _StartPage([_MOVED], v85_modal=True, text_only_answers=True, shortcut_opens=True, wait_for_ok_ready=True)
    answered = native_web._open_external(page, tmp_path / "Sample.epf", time.monotonic() + 60, _Refused,
                                         interface="v85")
    assert answered == [_MOVED["title"]]
    assert _clicks(page) == [("answer", "Это копия информационной базы"), ("press", "Control+o"),
                             ("click", "#fileSelectDialogOk")]
    assert ("wait_for", "#fileSelectDialogOk:not(.pressDisabled)", "visible") in page.actions
    assert page.uploaded == str(tmp_path / "Sample.epf")


def test_v85_falls_back_to_menu_when_ctrl_o_does_not_open_dialog(tmp_path):
    page = _StartPage(v85_modal=True, shortcut_opens=False)
    answered = native_web._open_external(page, tmp_path / "Sample.epf", time.monotonic() + 60, _Refused,
                                         interface="v85")
    assert answered == []
    assert _clicks(page) == [("press", "Control+o"), ("click", "#captionbarMore"),
                             ("click", "#fileOpen"), ("click", "#fileSelectDialogOk")]
    assert page.uploaded == str(tmp_path / "Sample.epf")


def test_the_details_of_a_web_error_reach_the_report():
    from edt_bridge_mcp import native_form

    report = {}
    native_form._record_error(report, native_web.WebError("web_start_window", "Blocked.",
                                                          {"blockingWindows": ["Question"]}), "driver_failed")
    assert report == {"ok": False, "status": "web_start_window", "error": "Blocked.", "blockingWindows": ["Question"]}


# A spreadsheet field as the web client 8.5 draws it (series probe of a label print form): cells in a same-origin
# frame, a narrow cell with a value next to it cuts its text, a long text runs on over empty neighbours.
_SHEET_FRAME = """
<style>
body { margin: 0; overflow: hidden; font-family: Arial; font-size: 9.7pt; }
div { position: absolute; padding-left: 2px; padding-right: 2px; box-sizing: content-box; line-height: 1.2em; }
.R0 { left: 0; right: 0; top: 0; height: 24px; }
.R0C0 { width: 50px; height: 22px; font-size: 13.5pt; font-weight: bold; border: 1px solid #000; }
.R1 { left: 0; right: 0; top: 23px; height: 17px; }
.R1C0 { width: 15px; height: 16px; border: 1px solid #000; overflow: hidden; }
.R1C1 { left: 21px; width: 30px; height: 16px; border: 1px solid #000; }
.R2 { left: 0; right: 0; top: 42px; height: 22px; }
.R2C0 { width: 100px; height: 20px; overflow: hidden; }
.R3 { left: 0; right: 0; top: 64px; height: 18px; visibility: hidden; }
.R4 { left: 0; right: 0; top: 83px; height: 19px; }
.R4C0 { width: 85px; height: 18px; border-right: 5px solid #000; overflow: hidden; }
</style>
<div class="fullSize" style="overflow: hidden;"><div style="width: 1399px; height: 953px;">
<div class="R0" y="0"><div class="R0C0" x="0" cs="2"><span style="left: 4px; right: -232px; position: absolute;">Sample product with a long name</span></div></div>
<div class="R1" y="1"><div class="R1C0" x="0"><span style="left: 3px; right: -43px; position: absolute;">Article:</span><span style="display: none;">Hidden note</span><span style="visibility: hidden;">Private memo</span></div>
<div class="R1C1" x="1"><span style="left: 3px; right: -55px; position: absolute;">AB-01-LONG-CODE</span></div></div>
<div class="R2" y="2"><div class="R2C0" x="0"><span style="top: 12px; position: absolute;">Lower edge</span></div></div>
<div class="R3" y="3"><div class="R1C0" x="0"><span style="position: absolute;">Hidden cell</span></div></div>
<div class="R4" y="4"><div class="R4C0" x="0"><span style="right: -3px; position: absolute;">Border</span></div></div>
</div></div>
"""


def test_read_form_finds_text_clipped_in_the_spreadsheet_frame():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page()
            page.set_content('''
                <section>
                    <div id="form6_headerTopLine_title">Preview</div>
                    <div id="form6_mainGroup">
                        <div id="form6_Labels" class="moxelContainer">
                            <iframe style="width: 600px; height: 200px;"></iframe>
                        </div>
                    </div>
                </section>
            ''')
            page.evaluate("html => { const doc = document.querySelector('iframe').contentDocument;"
                          " doc.open(); doc.write(html); doc.close(); }", _SHEET_FRAME)
            sheets = [{"name": "Labels", "title": "Labels", "rows": [["Article:", "AB-01-LONG-CODE"]]},
                      {"name": "Missing", "title": "Missing", "rows": []}]
            report = native_web.read_form(page, pii.Filter(), "Preview", sheets=sheets)
        finally:
            browser.close()
    sheet, missing = report["spreadsheets"]
    clipped = [cell.split(" | ") for cell in sheet["clipped"]]
    assert [fields[:2] for fields in clipped] == [["R2C1", "Article:"], ["R3C1", "Lower edge"], ["R5C1", "Border"]]
    width, cell_width = map(int, clipped[0][2].removesuffix(" px").split("/"))
    assert width > cell_width
    assert clipped[1][2].endswith(" px high")
    assert "clippedMore" not in sheet
    assert "clipped" not in missing


def test_form_text_lists_the_clipped_cells_of_a_spreadsheet():
    sheets = [{"name": "Labels", "title": "Labels", "rows": [["Article:", "AB-01"]]}]
    clips = {"Labels": {"cells": [[2, 1, "Article:", 52, 22, 16, 16, False],
                                  [5, 3, "Total:", 40, 30, 32, 16, True]], "more": True}}
    text = native_web.form_text({"items": []}, pii.Filter(), sheets=sheets, clips=clips)
    sheet = text["spreadsheets"][0]
    assert sheet["clipped"] == ["R2C1 | Article: | 52/22 px", "R5C3 | Total: | 40/30 px, 32/16 px high"]
    assert sheet["clippedMore"] is True
    plain = native_web.form_text({"items": []}, pii.Filter(), sheets=sheets)
    assert "clipped" not in plain["spreadsheets"][0]


def test_clipped_cells_use_the_budget_after_spreadsheet_rows(monkeypatch):
    monkeypatch.setattr(native_web, "MAX_FORM_TEXT", 65)
    last_row = "The second sheet keeps its full row"
    sheets = [
        {"name": "First", "title": "First", "rows": [["First row"]]},
        {"name": "Second", "title": "Second", "rows": [[last_row]]},
    ]
    clips = {"First": {"cells": [[1, 1, "Sample label", 300, 20, 16, 16, False]], "more": False}}
    report = native_web.form_text({"items": []}, pii.Filter(), sheets=sheets, clips=clips)
    first, second = report["spreadsheets"]
    assert second["rows"] == [last_row]
    assert first["clipped"] == []
    assert first["clippedMore"] is True


def test_read_form_asks_for_the_cut_cells_of_the_spreadsheets_of_its_form():
    pytest.importorskip("playwright.sync_api")

    class Page(_Page):
        def evaluate(self, script, argument):
            self.calls.append(("evaluate", argument))
            if script == native_web._SHEET_CLIPS:
                return {"Report": {"cells": [[1, 1, "Long title", 90, 40, 16, 16, False]], "more": False}}
            return dict(_RAW_FORM, matchedTitle=True, prefix="form3_")

    page = Page()
    sheets = [{"name": "Report", "title": "", "rows": [["Long title"]]}]
    text = native_web.read_form(page, pii.Filter(), "Order", sheets=sheets)
    assert text["spreadsheets"][0]["clipped"] == ["R1C1 | Long title | 90/40 px"]
    assert ("evaluate", {"prefix": "form3_", "names": ["Report"], "limit": native_web.MAX_CLIPPED}) in page.calls


def test_read_form_keeps_the_cells_when_the_check_of_the_cut_text_fails():
    sync_api = pytest.importorskip("playwright.sync_api")

    class Page(_Page):
        def evaluate(self, script, argument):
            if script == native_web._SHEET_CLIPS:
                raise sync_api.Error("Frame was detached")
            return dict(_RAW_FORM, matchedTitle=True, prefix="form3_")

    sheets = [{"name": "Report", "title": "", "rows": [["Long title"]]}]
    text = native_web.read_form(Page(), pii.Filter(), "Order", sheets=sheets)
    assert text["spreadsheets"][0]["name"] == "Report"
    assert "clipped" not in text["spreadsheets"][0]


def test_read_form_marks_target_unmatched_when_title_missing_or_not_found():
    pytest.importorskip("playwright.sync_api")
    unmatched_named = native_web.read_form(
        _Page(form=dict(_RAW_FORM, title="Первый запуск", matchedTitle=False)), pii.Filter(), "Сапер")
    assert unmatched_named["title"] == "Первый запуск"
    assert unmatched_named["targetMatched"] is False

    unmatched_empty = native_web.read_form(
        _Page(form=dict(_RAW_FORM, title="Первый запуск", matchedTitle=False)), pii.Filter(), "")
    assert unmatched_empty["title"] == "Первый запуск"
    assert unmatched_empty["targetMatched"] is False

    matched = native_web.read_form(
        _Page(form=dict(_RAW_FORM, title="Сапер", matchedTitle=True)), pii.Filter(), "Сапер")
    assert "targetMatched" not in matched


def test_copy_infobase_uses_fast_copyfile(monkeypatch, tmp_path):
    import contextlib

    source = tmp_path / "ib"
    source.mkdir()
    (source / "1Cv8.1CD").write_bytes(b"db-payload")
    copied = []
    real_copy = native_web.fast_copyfile

    def tracked_copy(src, dst):
        copied.append((src, dst))
        return real_copy(src, dst)

    monkeypatch.setattr(native_web, "fast_copyfile", tracked_copy)
    with contextlib.ExitStack() as stack:
        root, base = native_web.copy_infobase(stack, source)
        assert (base / "1Cv8.1CD").read_bytes() == b"db-payload"
        assert copied == [(source / "1Cv8.1CD", base / "1Cv8.1CD")]
        assert root.is_dir()


def test_v85_menu_fallback_uses_short_timeout(tmp_path):
    v85_page = _StartPage(v85_modal=True, shortcut_opens=False)
    native_web._open_external(v85_page, tmp_path / "Sample.epf", time.monotonic() + 60, _Refused, interface="v85")
    menu_timeout_v85 = next(timeout for selector, timeout in v85_page.timeouts if selector == "#captionbarMore")
    assert menu_timeout_v85 == native_web.V85_MENU_STEP_MS

    taxi_page = _StartPage()
    native_web._open_external(taxi_page, tmp_path / "Sample.epf", time.monotonic() + 60, _Refused, interface="taxi")
    menu_timeout_taxi = next(timeout for selector, timeout in taxi_page.timeouts if selector == "#captionbarMore")
    assert menu_timeout_taxi == native_web.OPEN_STEP_MS


def test_extension_install_prompt_is_dismissed_in_modal_and_direct_navigation(tmp_path):
    ext_prompt = {"title": "Установка расширения для работы с 1С:Предприятие", "answer": "Отмена"}
    page = _StartPage([ext_prompt], v85_modal=True, shortcut_opens=True, wait_for_ok_ready=True)
    answered = native_web._open_external(page, tmp_path / "Sample.epf", time.monotonic() + 60, _Refused,
                                         interface="v85")
    assert answered == [ext_prompt["title"]]
    assert ("answer", "Отмена") in _clicks(page)

    direct = _StartPage([ext_prompt], v85_modal=True)
    dismissed = native_web._dismiss_known_start_dialogs(direct, time.monotonic() + 60, _Refused)
    assert dismissed == [ext_prompt["title"]]
    assert direct.windows == []

    # An unrelated modal form (such as a target dialog) is left open when navigating directly.
    target_dialog = _StartPage([{"title": "Order form"}], v85_modal=True)
    assert native_web._dismiss_known_start_dialogs(target_dialog, time.monotonic() + 60, _Refused) == []
    assert len(target_dialog.windows) == 1


def test_late_extension_prompt_behind_target_window_is_dismissed():
    late_prompt = {
        "title": "Установка расширения для работы с 1С:Предприятием",
        "answer": "Создать рабочее место без установки компоненты",
    }
    assert native_web._is_extension_prompt(["Заказ покупателя 19", late_prompt["title"]]) is True
    assert native_web._extension_prompt_title(["Заказ покупателя 19", late_prompt["title"]]) == late_prompt["title"]

    page = _StartPage([late_prompt, {"title": "Заказ покупателя 19 от 10.03.2021"}], v85_modal=True)
    dismissed = native_web._dismiss_extension_prompt(
        page, ["Заказ покупателя 19 от 10.03.2021", late_prompt["title"]], time.monotonic() + 60, _Refused)
    assert dismissed == [late_prompt["title"]]
    assert ("answer", "Создать рабочее место без установки компоненты") in _clicks(page)
    assert len(page.windows) == 1


def test_native_form_manager_bsl_dismisses_extension_prompt_on_activate():
    from pathlib import Path
    bsl = (Path(native_web.__file__).parent / "native_form_manager.bsl").read_text(encoding="utf-8")
    assert "DismissExtensionInstallPrompt" in bsl
    assert "IsExtensionInstallPromptTitle" in bsl
    assert "создать рабочее место без установки компоненты" in bsl


def _question_form_html(mode: str, *, with_close_button: bool = True,
                        question_text: str = "Оставить только первую строку из 3?",
                        buttons: tuple[tuple[str, str], ...] = (("yes", "Да"), ("no", "Нет"))) -> str:
    """Build a 1C web-client form fixture (Taxi or Version 8.5) with a 3-row table, counter and modal question."""
    button_html = "".join(
        f'<a class="press" data-code="{code}" href="#">{label}</a>'
        for code, label in buttons
    )
    if mode == "taxi":
        close_btn = (
            '<a id="ps2_headerTopLine_close" class="closeBtn" title="Закрыть" href="#">×</a>'
            if with_close_button else ""
        )
        modal_html = f"""
        <div id="modalSurface" style="display:none; position:fixed; inset:0; background:rgba(0,0,0,0.3); z-index:100;"></div>
        <div id="ps2win" class="messageBox" style="display:none; position:fixed; left:240px; top:160px; width:420px; z-index:200; background:#fff; border:1px solid #888; padding:12px;">
            <div id="ps2_headerTopLine" class="dialogHeader" style="display:flex; justify-content:space-between;">
                <span id="ps2_headerTopLine_title">1С:Предприятие</span>
                {close_btn}
            </div>
            <div id="ps2_formContent">
                <div id="form2_mainGroup">
                    <div id="form2_Message" class="staticText">{question_text}</div>
                    <div class="btnBar" style="margin-top:12px; display:flex; gap:8px;">{button_html}</div>
                </div>
            </div>
        </div>
        """
    else:
        close_btn = (
            '<button class="dialogClose" aria-label="Закрыть" type="button">×</button>'
            if with_close_button else ""
        )
        modal_html = f"""
        <div id="ps2win" class="surfaceBlack" style="display:none; position:fixed; inset:0; background:rgba(0,0,0,0.4); z-index:200; align-items:center; justify-content:center;">
            <div role="dialog" class="dialogCard" style="width:420px; background:#fff; border-radius:8px; padding:16px;">
                <div class="dialogHeader" style="display:flex; justify-content:space-between;">
                    <span id="ps2_captionText">Подтверждение</span>
                    {close_btn}
                </div>
                <div id="form2_mainGroup">
                    <div id="form2_Message" class="messageBoxText">{question_text}</div>
                    <div class="btnBar" style="margin-top:12px; display:flex; gap:8px;">{button_html}</div>
                </div>
            </div>
        </div>
        """
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
body {{ margin:0; font-family:Arial, sans-serif; }}
.gridLine {{ display:flex; gap:12px; padding:4px; }}
.press {{ display:inline-block; padding:6px 14px; border:1px solid #666; text-decoration:none; color:#000; background:#f2f2f2; }}
</style></head><body>
<div id="workAreaItem_1">
    <div id="form1_headerTopLine_title">Список позиций</div>
    <div id="form1_mainGroup" style="padding:16px; width:640px;">
        <div id="form1_RowCount" class="field">
            <span id="form1_RowCount#title_text">Строк:</span>
            <input id="form1_RowCount_i0" type="text" value="3" />
        </div>
        <div id="form1_TrimRows_div">
            <a id="form1_TrimRows" class="press" href="#">Оставить одну строку</a>
        </div>
        <div id="form1_Items" class="grid">
            <div id="grid_form1_Items">
                <div class="gridHead"><div class="gridLine">
                    <div class="gridBox" colindex="0">Номер</div>
                    <div class="gridBox" colindex="1">Наименование</div>
                </div></div>
                <div class="gridBody" id="itemsBody"></div>
            </div>
        </div>
    </div>
</div>
{modal_html}
<script>
window.__rows = [["1", "Позиция А"], ["2", "Позиция Б"], ["3", "Позиция В"]];
window.__answerLog = [];
function renderRows() {{
    const body = document.getElementById("itemsBody");
    body.innerHTML = "";
    for (const row of window.__rows) {{
        const line = document.createElement("div");
        line.className = "gridLine";
        row.forEach((cell, idx) => {{
            const box = document.createElement("div");
            box.className = "gridBox";
            box.setAttribute("colindex", String(idx));
            box.textContent = cell;
            line.appendChild(box);
        }});
        body.appendChild(line);
    }}
    document.getElementById("form1_RowCount_i0").value = String(window.__rows.length);
}}
function showModal() {{
    const surface = document.getElementById("modalSurface");
    if (surface) surface.style.display = "block";
    const win = document.getElementById("ps2win");
    win.style.display = "{ 'block' if mode == 'taxi' else 'flex' }";
}}
function hideModal() {{
    const surface = document.getElementById("modalSurface");
    if (surface) surface.style.display = "none";
    document.getElementById("ps2win").style.display = "none";
}}
function handleAnswer(code) {{
    window.__answerLog.push(code);
    if (code === "yes" || code === "custom") {{
        window.__rows = window.__rows.slice(0, 1);
        renderRows();
    }}
    hideModal();
}}
document.getElementById("form1_TrimRows").addEventListener("click", e => {{ e.preventDefault(); showModal(); }});
for (const btn of document.querySelectorAll("#ps2win a.press")) {{
    btn.addEventListener("click", e => {{ e.preventDefault(); handleAnswer(btn.dataset.code); }});
}}
const closeEl = document.querySelector("#ps2win .closeBtn, #ps2win .dialogClose");
if (closeEl) {{
    closeEl.addEventListener("click", e => {{ e.preventDefault(); handleAnswer("close"); }});
}}
document.addEventListener("keydown", e => {{
    if (e.key === "Escape" && getComputedStyle(document.getElementById("ps2win")).display !== "none") {{
        handleAnswer("close");
    }}
}});
renderRows();
</script>
</body></html>"""


@pytest.mark.parametrize("mode", ["taxi", "v85"])
def test_chromium_question_dialog_four_scenarios_taxi_and_v85(mode):
    """Real Chromium checks for Taxi and Version 8.5 question dialogs:
    1) Answer No -> 3 rows kept;
    2) Close dialog -> 3 rows kept;
    3) Answer Yes -> 1 row, counter = 1;
    4) Negative control (unexpected text) -> stops BEFORE answering, rows untouched, actual text in error.
    """
    from edt_bridge_mcp import native_scenario

    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            html = _question_form_html(mode)

            # 1. Answer "No" (EN alias matches RU "Нет") -> 3 rows preserved, counter = 3.
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            page.set_content(html)
            page.locator("#form1_TrimRows").click()
            res_no = native_web.answer_question_dialog(
                page, {"text": "Оставить только первую строку из 3?", "answer": "No"}, time.monotonic() + 10,
            )
            assert res_no["ok"] is True
            assert res_no["questionAnswer"] == "Нет"
            assert res_no["dialogClosed"] is True
            assert page.evaluate("() => window.__answerLog") == ["no"]
            form_after_no = native_web.read_form(page, pii.Filter(), "Список позиций")
            assert len(form_after_no["tables"][0]["rows"]) == 3
            assert any("RowCount | input | Строк: | 3 |" in line for line in form_after_no["items"])
            ev_no = native_scenario.evaluate(
                [{"action": "click", "button": "Оставить одну строку",
                  "expect_question": {"text": "Оставить только первую строку из 3?", "answer": "No"}},
                 {"action": "assert_field", "field": "RowCount", "equals": "3"}],
                [{"action": "click", "completed": True, **res_no}, {"action": "assert_field", "actual": "3"}],
            )
            assert ev_no["ok"] is True and ev_no["assertions"][0]["answer"] == "Нет"
            page.close()

            # 2. Close window ("answer": "close") -> 3 rows preserved, counter = 3.
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            page.set_content(html)
            page.locator("#form1_TrimRows").click()
            res_close = native_web.answer_question_dialog(
                page, {"text": "Оставить только первую строку из 3?", "answer": "close"}, time.monotonic() + 10,
            )
            assert res_close["ok"] is True
            assert res_close["questionAnswer"] == "close"
            assert res_close["questionAction"] == "close"
            assert res_close["dialogClosed"] is True
            assert page.evaluate("() => window.__answerLog") == ["close"]
            form_after_close = native_web.read_form(page, pii.Filter(), "Список позиций")
            assert len(form_after_close["tables"][0]["rows"]) == 3
            assert any("RowCount | input | Строк: | 3 |" in line for line in form_after_close["items"])
            page.close()

            # 3. Answer "Да" with contains -> rows reduced to 1, counter = 1.
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            page.set_content(html)
            page.locator("#form1_TrimRows").click()
            res_yes = native_web.answer_question_dialog(
                page, {"contains": "первую строку", "answer": "Да"}, time.monotonic() + 10,
            )
            assert res_yes["ok"] is True
            assert res_yes["questionAnswer"] == "Да"
            assert res_yes["dialogClosed"] is True
            assert page.evaluate("() => window.__answerLog") == ["yes"]
            form_after_yes = native_web.read_form(page, pii.Filter(), "Список позиций")
            assert form_after_yes["tables"][0]["rows"] == ["1 | Позиция А"]
            assert any("RowCount | input | Строк: | 1 |" in line for line in form_after_yes["items"])
            page.close()

            # 4. Negative control: unexpected question text -> stops BEFORE answering, rows untouched!
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            page.set_content(html)
            page.locator("#form1_TrimRows").click()
            res_mismatch = native_web.answer_question_dialog(
                page, {"text": "Удалить документ безвозвратно?", "answer": "Да"}, time.monotonic() + 10,
            )
            assert res_mismatch["ok"] is False
            assert res_mismatch["status"] == "assertion_failed"
            assert res_mismatch["dialogClosed"] is False
            assert res_mismatch["questionDialog"] == "Оставить только первую строку из 3?"
            assert res_mismatch["questionButtons"] == ["Да", "Нет"]
            assert "Оставить только первую строку из 3?" in res_mismatch["error"]
            assert "stopped before answering" in res_mismatch["error"]
            # Must NOT have pressed Да, Нет, or close; modal remains visible; 3 rows stay untouched.
            assert page.evaluate("() => window.__answerLog") == []
            assert native_web.find_question_dialog(page) is not None
            assert len(page.evaluate("() => window.__rows")) == 3
            assert page.locator("#form1_RowCount_i0").input_value() == "3"
            page.close()
        finally:
            browser.close()


def test_chromium_question_dialog_missing_custom_button_and_escape_close():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            # Missing question dialog (button never clicked).
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            page.set_content(_question_form_html("v85"))
            missing = native_web.answer_question_dialog(
                page, {"text": "Оставить только первую строку из 3?", "answer": "Да"},
                time.monotonic() + 5, wait_seconds=0.25,
            )
            assert missing["ok"] is False and missing["status"] == "assertion_failed"
            assert "did not appear" in missing["error"]
            page.close()

            # Custom button caption + Escape fallback when no X close button exists.
            custom_html = _question_form_html(
                "v85", with_close_button=False,
                question_text="Обновить цены из прайс-листа?",
                buttons=(("custom", "Продолжить без проверки"), ("cancel", "Отмена")),
            )
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            page.set_content(custom_html)
            page.locator("#form1_TrimRows").click()
            res_escape = native_web.answer_question_dialog(
                page, {"contains": "прайс-листа", "answer": "Закрыть"}, time.monotonic() + 10,
            )
            assert res_escape["ok"] is True and res_escape["questionAction"] == "close"
            assert page.evaluate("() => window.__answerLog") == ["close"]

            page.locator("#form1_TrimRows").click()
            res_custom = native_web.answer_question_dialog(
                page, {"text": "Обновить цены из прайс-листа?", "answer": "Продолжить без проверки"},
                time.monotonic() + 10,
            )
            assert res_custom["ok"] is True and res_custom["questionAnswer"] == "Продолжить без проверки"
            assert page.evaluate("() => window.__answerLog") == ["close", "custom"]
            assert len(page.evaluate("() => window.__rows")) == 1
            page.close()
        finally:
            browser.close()


def test_chromium_v85_warning_dialog_ignores_form_chrome_buttons():
    """Version 8.5 MessageBox windows expose FormCustomizeForm/FormHelp buttons alongside OK."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            page.set_content("""
                <style>
                    body { margin: 0; font-family: sans-serif; }
                    #ps2_win { position: fixed; inset: 0; z-index: 300; background: rgba(0,0,0,0.4); }
                    #ps2_formContent { position: fixed; left: 260px; top: 180px; width: 420px; height: 200px; background: #fff; padding: 16px; }
                </style>
                <div id="ps2_win" class="surfaceBlack">
                    <div id="ps2_formContent">
                        <div class="dialogBody">
                            <a id="form2_ФормаИзменитьФорму" class="press" role="button">ФормаИзменитьФорму</a>
                            <a id="form2_ФормаСправка" class="press" role="button">ФормаСправка</a>
                            <div id="form2_Message" class="messageBoxText">Плановая дата отгрузки раньше даты заказа.</div>
                            <a id="form2_OK" class="press" role="button">OK</a>
                        </div>
                    </div>
                </div>
            """)
            found = native_web.find_question_dialog(page)
            assert found is not None
            assert found["kind"] == "warning"
            assert [b["caption"] for b in found["buttons"]] == ["OK"]
            assert found["text"] == "Плановая дата отгрузки раньше даты заказа."
            page.close()
        finally:
            browser.close()


def test_navigate_uses_shift_f11_goto_url_dialog_and_fills_raw_link(monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")
    events = []
    dialog_open = {"value": False}

    class FakeLocator:
        def __init__(self, selector):
            self.selector = selector

        @property
        def last(self):
            return self

        @property
        def first(self):
            return self

        def count(self):
            if self.selector in (native_web._GOTO_URL_BUTTON_SEL, native_web._GOTO_URL_READY_BUTTON_SEL):
                return 1 if dialog_open["value"] else 0
            return 1

        def is_visible(self):
            return dialog_open["value"]

        def wait_for(self, *, state="visible", timeout=0):
            if state == "visible":
                if not dialog_open["value"]:
                    raise sync_api.Error("not visible")
            elif state == "hidden":
                dialog_open["value"] = False

        def fill(self, value, timeout=0):
            events.append(("fill", value))
            input_val["value"] = value

        def input_value(self, timeout=0):
            events.append(("input_value", input_val["value"]))
            return input_val["value"]

        def click(self, **kwargs):
            events.append(("click", self.selector))
            if self.selector == native_web._GOTO_URL_BUTTON_SEL:
                dialog_open["value"] = False

        def press(self, key, timeout=0):
            events.append(("input_press", key))

    input_val = {"value": ""}

    class FakeKeyboard:
        def press(self, key):
            events.append(("key", key))
            if key == "Shift+F11":
                dialog_open["value"] = True
            elif key == "Backspace":
                input_val["value"] = ""
            elif key == "Enter":
                dialog_open["value"] = False

        def type(self, text, delay=0):
            events.append(("type", text))
            input_val["value"] = text

    class FakePage:
        keyboard = FakeKeyboard()

        def locator(self, selector):
            return FakeLocator(selector)

        def evaluate(self, script, arg=None):
            events.append(("evaluate", arg))

        def wait_for_timeout(self, ms):
            events.append(("wait", ms))

    monkeypatch.setattr(native_web, "unfreeze", lambda page: events.append(("unfreeze",)))
    monkeypatch.setattr(native_web, "_dismiss_known_start_dialogs", lambda page, dl, err: [])

    link = "e1cib/data/Catalog.Номенклатура?ref=807374d02b7dfd8c11e547e1f8c9ef4c"
    native_web.navigate(FakePage(), link, time.monotonic() + 10)

    assert ("click", "#captionbar") in events
    assert ("key", "Shift+F11") in events
    assert ("click", native_web._GOTO_URL_INPUT_SEL) in events
    assert ("key", "Control+A") in events
    assert ("key", "Backspace") in events
    assert ("type", link) in events
    assert ("input_value", link) in events
    assert ("key", "Enter") in events
    assert events.index(("type", link)) < events.index(("key", "Enter"))
    assert ("input_press", "Tab") not in events
    assert ("click", native_web._GOTO_URL_BUTTON_SEL) not in events
    assert not any(ev[0] == "evaluate" for ev in events)


def test_navigate_falls_back_to_goto_url_button_when_enter_keeps_dialog_open(monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")
    events = []
    dialog_open = {"value": False}
    input_val = {"value": ""}

    class FakeLocator:
        def __init__(self, selector):
            self.selector = selector

        @property
        def last(self):
            return self

        @property
        def first(self):
            return self

        def count(self):
            if self.selector in (native_web._GOTO_URL_BUTTON_SEL, native_web._GOTO_URL_READY_BUTTON_SEL):
                return 1 if dialog_open["value"] else 0
            return 1

        def is_visible(self):
            return dialog_open["value"]

        def wait_for(self, *, state="visible", timeout=0):
            if state == "visible" and not dialog_open["value"]:
                raise sync_api.Error("not visible")
            if state == "hidden" and dialog_open["value"]:
                raise sync_api.Error("still open")

        def fill(self, value, timeout=0):
            events.append(("fill", value))
            input_val["value"] = value

        def input_value(self, timeout=0):
            return input_val["value"]

        def click(self, **kwargs):
            events.append(("click", self.selector))
            if self.selector == native_web._GOTO_URL_BUTTON_SEL:
                dialog_open["value"] = False

    class FakeKeyboard:
        def press(self, key):
            events.append(("key", key))
            if key == "Shift+F11":
                dialog_open["value"] = True

        def type(self, text, delay=0):
            events.append(("type", text))
            input_val["value"] = text

    class FakePage:
        keyboard = FakeKeyboard()

        def locator(self, selector):
            return FakeLocator(selector)

        def evaluate(self, script, arg=None):
            events.append(("evaluate", arg))

        def wait_for_timeout(self, ms):
            pass

    monkeypatch.setattr(native_web, "unfreeze", lambda page: None)
    monkeypatch.setattr(native_web, "_dismiss_known_start_dialogs", lambda page, dl, err: [])

    link = "e1cib/list/Document.SalesOrder"
    native_web.navigate(FakePage(), link, time.monotonic() + 10)

    assert ("type", link) in events
    assert ("key", "Enter") in events
    assert ("click", native_web._GOTO_URL_BUTTON_SEL) in events
    assert events.index(("key", "Enter")) < events.index(("click", native_web._GOTO_URL_BUTTON_SEL))


def test_unfreeze_is_noop_when_page_was_never_frozen(monkeypatch):
    cdp_calls = []

    class FakePage:
        pass

    monkeypatch.setattr(native_web, "_set_script_execution", lambda page, disabled: cdp_calls.append(disabled))

    page = FakePage()
    native_web.unfreeze(page)
    assert cdp_calls == []

    native_web._freeze(page)
    assert cdp_calls == [True]
    native_web.unfreeze(page)
    assert cdp_calls == [True, False]
    native_web.unfreeze(page)
    assert cdp_calls == [True, False]


def test_read_form_freeze_flag_avoids_suspending_live_test_client(monkeypatch):
    pytest.importorskip("playwright.sync_api")
    cdp_calls = []

    class FakePage:
        def evaluate(self, script, arg=None):
            return {
                "title": "Orders", "matchedTitle": True, "prefix": "form1_",
                "size": "800x600", "items": [], "tables": [], "hidden": [],
                "messages": [], "over": [], "others": [], "truncated": False,
            }

    monkeypatch.setattr(native_web, "_set_script_execution", lambda page, disabled: cdp_calls.append(disabled))

    page = FakePage()
    result = native_web.read_form(page, pii.Filter(), "Orders", freeze=False)
    assert result["title"] == "Orders"
    assert cdp_calls == []

    native_web.read_form(page, pii.Filter(), "Orders")
    assert cdp_calls == [True]
    native_web.unfreeze(page)
    assert cdp_calls == [True, False]


def test_navigate_falls_back_to_hash_when_shift_f11_dialog_absent(monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")
    events = []

    class ClosedLocator:
        @property
        def last(self):
            return self

        @property
        def first(self):
            return self

        def count(self):
            return 0

        def is_visible(self):
            return False

        def wait_for(self, **kwargs):
            raise sync_api.Error("timeout")

    class FakeKeyboard:
        def press(self, key):
            events.append(("key", key))

    class FakePage:
        keyboard = FakeKeyboard()

        def locator(self, selector):
            return ClosedLocator()

        def evaluate(self, script, arg=None):
            events.append(("evaluate", arg))

        def wait_for_timeout(self, ms):
            pass

    monkeypatch.setattr(native_web, "unfreeze", lambda page: None)
    monkeypatch.setattr(native_web, "_dismiss_known_start_dialogs", lambda page, dl, err: [])

    link = "e1cib/list/Catalog.Products"
    native_web.navigate(FakePage(), link, time.monotonic() + 10)

    assert events.count(("key", "Shift+F11")) == 2
    assert ("evaluate", link) in events


def test_use_infobase_in_place_skips_copy_and_keeps_source_after_cleanup(monkeypatch, tmp_path):
    import contextlib

    source = tmp_path / "disposable_ib"
    source.mkdir()
    data_file = source / "1Cv8.1CD"
    data_file.write_bytes(b"in-place-payload")
    copied = []
    monkeypatch.setattr(native_web, "fast_copyfile", lambda src, dst: copied.append((src, dst)))

    with contextlib.ExitStack() as stack:
        root, base = native_web.use_infobase_in_place(stack, source)
        assert copied == []
        assert base == source.resolve()
        assert root.is_dir() and root != base

    assert not root.exists()
    assert data_file.is_file() and data_file.read_bytes() == b"in-place-payload"


def test_bpo_workplace_dialog_is_dismissed_regardless_of_title(tmp_path):
    bpo_modal = {"title": "Создание рабочего места", "answer": "Создать рабочее место без установки компоненты"}
    page = _StartPage([bpo_modal], v85_modal=True, text_only_answers=True)
    dismissed = native_web._dismiss_known_start_dialogs(page, time.monotonic() + 60, _Refused)
    assert dismissed == ["Создание рабочего места"]
    assert ("answer", "Создать рабочее место без установки компоненты") in _clicks(page)
    assert page.windows == []

    # Also dismissed during File - Open start window loop even when the title is generic.
    bpo_generic = {"title": "Подключаемое оборудование", "answer": "Создать рабочее место без установки компоненты"}
    ext_page = _StartPage([bpo_generic], v85_modal=True, shortcut_opens=True, wait_for_ok_ready=True)
    answered = native_web._open_external(ext_page, tmp_path / "Sample.epf", time.monotonic() + 60, _Refused,
                                         interface="v85")
    assert answered == ["Подключаемое оборудование"]
    assert ("answer", "Создать рабочее место без установки компоненты") in _clicks(ext_page)


def test_moved_infobase_banner_and_titled_fallback_are_dismissed_safely():
    # Step 1 ("Это копия информационной базы") followed by step 2 ("ОК") inside a moved-infobase dialog.
    two_step = _StartPage(
        [
            {"title": "Информационная база была перемещена", "answer": "Это копия информационной базы"},
            {"title": "Работа с внешними ресурсами", "answer": "ОК"},
        ],
        v85_modal=True,
        text_only_answers=True,
    )
    dismissed = native_web._dismiss_known_start_dialogs(two_step, time.monotonic() + 60, _Refused)
    assert dismissed == ["Информационная база была перемещена"]
    assert _clicks(two_step) == [("answer", "Это копия информационной базы"), ("answer", "ОК")]
    assert two_step.windows == []

    # Titled moved-infobase window showing only "Продолжить" is dismissed, while an unrelated dialog with "ОК" is kept.
    titled_only = _StartPage(
        [{"title": "Информационная база была перемещена", "answer": "Продолжить"}],
        v85_modal=True,
    )
    assert native_web._dismiss_known_start_dialogs(titled_only, time.monotonic() + 60, _Refused) == [
        "Информационная база была перемещена"
    ]
    assert titled_only.windows == []

    unrelated = _StartPage([{"title": "Документ Заказ покупателя", "answer": "ОК"}], v85_modal=True)
    assert native_web._dismiss_known_start_dialogs(unrelated, time.monotonic() + 60, _Refused) == []
    assert len(unrelated.windows) == 1


def test_first_visible_match_skips_hidden_dom_clone():
    clicked = []

    class _Item:
        def __init__(self, visible, idx):
            self._visible = visible
            self._idx = idx

        def is_visible(self):
            return self._visible

        def click(self, timeout=None):
            clicked.append(self._idx)

    class _MultiLocator:
        def __init__(self, items):
            self._items = items
            self.first = items[0]

        def count(self):
            return len(self._items)

        def nth(self, idx):
            return self._items[idx]

    match = native_web._first_visible_match(_MultiLocator([_Item(False, 0), _Item(True, 1)]))
    assert match is not None
    match.click()
    assert clicked == [1]


def test_test_ports_default_when_no_testcfg(tmp_path):
    platform = tmp_path / "opt" / "1cv8" / "x86_64" / "8.5.1.1621"
    platform.mkdir(parents=True)
    assert native_web._test_ports(platform) == (1538, 1539)


def test_test_ports_reads_testcfg_range(tmp_path):
    platform = tmp_path / "opt" / "1cv8" / "x86_64" / "8.5.1.1621"
    conf = platform / "conf"
    conf.mkdir(parents=True)
    (conf / "testcfg.xml").write_text(
        '<config xmlns="http://v8.1c.ru/v8/testcfg"><testports range="1538:1541"/></config>',
        encoding="utf-8",
    )
    assert native_web._test_ports(platform) == (1538, 1539, 1540, 1541)


def test_wait_test_port_picks_port_owned_by_process(monkeypatch):
    checked = []

    class Apache:
        def poll(self):
            return None

    apache = Apache()
    monkeypatch.setattr(native_web, "_accepting", lambda port: port == 1538 or (port == 1539 and bool(checked)))

    def owns(proc, port):
        assert proc is apache
        return port == 1539 and bool(checked)

    port = native_web._wait_test_port(apache, (1538, 1539), time.monotonic() + 2, owns_listener=owns, pause=checked.append)
    assert port == 1539
    assert len(checked) == 1


def test_wait_slot_waits_for_free_port_and_errors_on_timeout(monkeypatch):
    waits = []
    monkeypatch.setattr(native_web, "_accepting", lambda port: not (port == 1539 and len(waits) >= 2))
    native_web._wait_slot((1538, 1539), time.monotonic() + 2, pause=waits.append)
    assert len(waits) == 2

    monkeypatch.setattr(native_web, "_accepting", lambda port: True)
    with pytest.raises(native_web.WebError) as exc_info:
        native_web._wait_slot((1538, 1539), time.monotonic() - 1, pause=lambda _s: None)
    assert exc_info.value.status == "web_publication_failed"


def test_apache_config_disables_scheduled_jobs_in_default_vrd(tmp_path, monkeypatch):
    class PosixLocalPath(type(tmp_path)):
        def __str__(self):
            return super().__str__().replace("\\", "/")

    monkeypatch.setattr(native_web.os, "geteuid", lambda: 1000, raising=False)
    root = PosixLocalPath(tmp_path)
    folder = root / "apache"
    folder.mkdir()
    base = root / "ib"
    base.mkdir()
    modules = root / "modules"
    modules.mkdir()
    wsap = root / "wsap24.so"
    wsap.write_text("", encoding="utf-8")

    native_web._apache_config(folder, base, 18080, modules, wsap)
    vrd_text = (folder / "publication" / "default.vrd").read_text(encoding="utf-8")
    assert 'allowexecutescheduledjobs="off"' in vrd_text


def _toast_form_html(mode: str) -> str:
    """1C Taxi and Version 8.5 DOM fixture with #notificationArea toasts, #messageCell and field error balloons."""
    if mode == "v85":
        toast_builder = """
            const card = document.createElement("div");
            card.className = "notification";
            card.style.opacity = "0";
            card.innerHTML = '<div class="notificationContent"><div class="notificationBox flex-column fsT3">'
                + (title ? '<div class="notificationTitle colorText-90 dots">' + title + '</div>' : '')
                + (body ? '<div class="notificationBody colorText-50">' + body + '</div>' : '')
                + '</div><div class="notificationClose"><svg></svg></div></div>';
        """
        field_balloon_html = """
            <div class="surface messagesSurface">
                <div class="balloon panelsBackRed"><div class="balloonMessage">Поле Количество обязательно</div></div>
            </div>
        """
    else:
        toast_builder = """
            const card = document.createElement("div");
            card.className = "notification flex";
            card.style.opacity = "0";
            card.innerHTML = '<div class="notificationBox flex-column flex-1-1-100 hidden">'
                + '<div class="notificationTitle dots">' + title + '</div>'
                + '<div class="notificationBody">' + body + '</div>'
                + '</div><div class="notificationClose"><svg></svg></div>';
        """
        field_balloon_html = """
            <div class="balloon" style="display:block;">
                <div class="dots balloonTitle">Ошибка поля</div>
                <i class="ico balloonJump balloonJumpBack"></i>
                <div class="balloonMessage">Не заполнено поле</div>
                <div class="balloonCorner"></div>
            </div>
        """
    return f"""<!doctype html>
<html><head><meta charset="utf-8"></head><body>
<div id="workAreaItem_1">
    <div id="form1_headerTopLine_title">Заказ клиента</div>
    <div id="form1_mainGroup" style="padding:16px; width:640px;">
        <div id="form1_Total" class="field">
            <span id="form1_Total#title_text">Сумма:</span>
            <input id="form1_Total_i0" type="text" value="13\u00a0724\u00a0516,74" />
        </div>
        <div id="form1_ShipmentDate" class="field">
            <span id="form1_ShipmentDate#title_text">Дата:</span>
            <input id="form1_ShipmentDate_i0" type="text" value="01.03.2024 0:00:00" />
        </div>
        <div id="form1_ФормаЗаписать_div">
            <a id="form1_ФормаЗаписать" class="press" href="#">Записать</a>
        </div>
    </div>
</div>
<div id="messageCell" style="display:block;">
    <div class="gridBody"><div class="gridLine">Сообщение панели Сообщить</div></div>
</div>
{field_balloon_html}
<div id="ps9win" class="surfaceBlack" style="display:none;"><div class="notification">Модальное окно</div></div>
<div id="notificationArea" class="flex-column flex-ai-end"></div>
<script>
function showTransientToast(title, body) {{
    const area = document.getElementById("notificationArea");
    {toast_builder}
    area.appendChild(card);
    setTimeout(() => {{ card.remove(); }}, 40);
}}
document.getElementById("form1_ФормаЗаписать").addEventListener("click", e => {{
    e.preventDefault();
    showTransientToast("Запись выполнена", "Документ сохранен для client@example.org");
    showTransientToast("Запись выполнена", "Документ сохранен для client@example.org");
    showTransientToast("Печать готова", "");
}});
</script>
</body></html>"""


@pytest.mark.parametrize("mode", ["taxi", "v85"])
def test_chromium_transient_user_notifications_captured_and_isolated_from_messages(mode):
    """Transient ShowUserNotification toasts that vanish before read_form are captured, deduplicated,
    redacted by PII filter, and never confused with messageCell or field-error balloons."""
    from edt_bridge_mcp import native_scenario

    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            native_web.install_notification_observer(page)
            page.set_content(_toast_form_html(mode))

            steps = [
                {"action": "click", "button_name": "ФормаЗаписать"},
                {"action": "assert_field", "field": "Total", "numberEquals": 13724516.74},
                {"action": "assert_field", "field": "ShipmentDate", "dateEquals": "01.03.2024"},
                {"action": "read_form"},
            ]
            # execute_web_steps waits ~250ms after click; the toast auto-removes after 40ms!
            data = native_web.execute_web_steps(page, steps, "Заказ клиента", time.monotonic() + 30)
            assert data["status"] == "scenario_observed"
            assert page.locator("#notificationArea .notification").count() == 0
            assert data["notifications"] == [
                {"title": "Запись выполнена", "text": "Документ сохранен для client@example.org"},
                {"title": "Печать готова", "text": ""},
            ]
            verdict = native_scenario.evaluate(steps, data["observations"])
            assert verdict["ok"] is True

            redacted = native_web.read_notifications(page, pii.Filter("redact"), clear=True)
            assert redacted == [
                {"title": "Запись выполнена", "text": "Документ сохранен для [email]"},
                {"title": "Печать готова", "text": ""},
            ]
            # Drained buffer is now empty until new notifications appear.
            assert native_web.read_notifications(page, clear=False) == []
        finally:
            browser.close()


def test_wait_test_port_timeout_reports_budget_diagnostics(monkeypatch):
    class Apache:
        def poll(self):
            return None

    apache = Apache()
    monkeypatch.setattr(native_web, "_accepting", lambda _port: False)

    # Low remaining budget (< 90s): hint explicitly tells caller to increase timeoutSeconds.
    clock = [100.0]
    monkeypatch.setattr(native_web.time, "monotonic", lambda: clock[0])

    def advance_low(seconds):
        clock[0] += max(seconds, 5.0)

    with pytest.raises(native_web.WebError) as low_exc:
        native_web._wait_test_port(apache, (1538, 1545), 160.0, pause=advance_low)
    assert low_exc.value.status == "web_publication_failed"
    assert "increase timeoutSeconds" in str(low_exc.value)
    assert low_exc.value.details["remainingBudgetAtStartSeconds"] == 60.0
    assert low_exc.value.details["waitedSeconds"] >= 60.0

    # Ample remaining budget (>= 90s): reports waited time without blaming timeoutSeconds.
    clock[0] = 200.0

    def advance_high(seconds):
        clock[0] += max(seconds, 20.0)

    with pytest.raises(native_web.WebError) as high_exc:
        native_web._wait_test_port(apache, (1538, 1545), 320.0, pause=advance_high)
    assert high_exc.value.status == "web_publication_failed"
    assert "increase timeoutSeconds" not in str(high_exc.value)
    assert high_exc.value.details["remainingBudgetAtStartSeconds"] == 120.0
    assert high_exc.value.details["waitedSeconds"] >= 120.0


def test_find_error_dialog_inspects_error_window_and_hidden_details():
    assert native_web.find_error_dialog(None) is None
    assert native_web.find_error_dialog(object()) is None

    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            page.set_content(
                "<html><body>"
                "<div id='ps1_win' class='errorWindow' style='position:fixed;z-index:50;width:534px;height:295px;'>"
                "  <div id='form0_ErrorInfo'>К сожалению, возникла непредвиденная ошибка</div>"
                "  <div id='form0_AdditionalInfo' style='display:none;'>Ошибка запроса: Таблица не найдена</div>"
                "  <button id='form0_OK' class='press'>OK</button>"
                "  <a id='form0_OpenReport' class='press'>Сообщить об ошибке</a>"
                "</div>"
                "</body></html>"
            )
            found = native_web.find_error_dialog(page)
            assert found is not None
            assert found["kind"] == "error"
            assert "непредвиденная ошибка" in found["text"]
            assert "Таблица не найдена" in found["detail"]
            assert found["buttons"] == ["OK", "Сообщить об ошибке"]
        finally:
            browser.close()


def test_close_open_forms_closes_v85_dialog_and_docked_form_and_discards_changes():
    """close_open_forms closes v85 workAreaDialog and docked workAreaItem forms, answers discard prompts, and preserves kept/home forms."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1200, "height": 800})
            page.set_content(
                "<html><body>"
                "<div id='captionbar' style='height:32px;'><button id='appClose' title='Close'>×</button></div>"
                "<div id='mainWorkArea' style='position:relative;width:1100px;height:700px;'>"
                "  <div id='workAreaItem_home' style='position:absolute;top:0;left:0;width:900px;height:500px;'>"
                "    <div id='home_headerTopLine'><span id='home_headerTopLine_title'>Start Page</span>"
                "      <button id='home_headerTopLine_close'>×</button></div>"
                "  </div>"
                "  <div id='workAreaItem_kept' style='position:absolute;top:0;left:0;width:900px;height:500px;'>"
                "    <div id='kept_headerTopLine'><span id='kept_headerTopLine_title'>Pinned Dashboard</span>"
                "      <button id='kept_headerTopLine_close'>×</button></div>"
                "  </div>"
                "  <div id='workAreaItem_doc' style='position:absolute;top:0;left:0;width:900px;height:500px;'>"
                "    <div id='doc_headerTopLine'><span id='doc_headerTopLine_title'>Order #1 *</span>"
                "      <button id='doc_headerTopLine_close'>×</button></div>"
                "  </div>"
                "  <div id='workAreaDialog_hist' style='position:fixed;top:40px;left:40px;z-index:20;width:600px;height:400px;'>"
                "    <div id='hist_headerTopLine'><span id='hist_headerTopLine_title'>Order History</span>"
                "      <button id='hist_headerTopLine_close'>×</button></div>"
                "  </div>"
                "</div>"
                "<script>"
                "document.getElementById('hist_headerTopLine_close').addEventListener('click', () => {"
                "  document.getElementById('workAreaDialog_hist').remove();"
                "});"
                "document.getElementById('doc_headerTopLine_close').addEventListener('click', () => {"
                "  const box = document.createElement('div');"
                "  box.id = 'ps9_win'; box.className = 'surfaceBlack';"
                "  box.style.cssText = 'position:fixed;z-index:90;width:360px;height:140px;left:100px;top:100px;';"
                "  box.innerHTML = '<div>Save changes?</div>"
                "    <button id=\"bYes\" class=\"press\">Yes</button>"
                "    <button id=\"bNo\" class=\"press\">No</button>"
                "    <button id=\"bCancel\" class=\"press\">Cancel</button>';"
                "  document.body.appendChild(box);"
                "  document.getElementById('bNo').addEventListener('click', () => {"
                "    box.remove();"
                "    const doc = document.getElementById('workAreaItem_doc');"
                "    if (doc) doc.remove();"
                "  });"
                "});"
                "</script></body></html>"
            )
            closed = native_web.close_open_forms(
                page,
                time.monotonic() + 15,
                kept_titles=["Pinned Dashboard"],
                discard_changes=True,
            )
            assert closed == ["Order History", "Order #1 *"]
            assert page.locator("#workAreaDialog_hist").count() == 0
            assert page.locator("#workAreaItem_doc").count() == 0
            assert page.locator("#ps9_win").count() == 0
            assert page.locator("#workAreaItem_home").count() == 1
            assert page.locator("#workAreaItem_kept").count() == 1
            assert page.locator("#appClose").count() == 1
        finally:
            browser.close()


def test_close_open_forms_skips_unclosable_container_without_looping():
    """A dialog that stays open after its close attempt is skipped instead of hanging."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            page.set_content(
                "<html><body>"
                "<div id='workAreaDialog_stuck' style='position:fixed;z-index:20;width:500px;height:300px;'>"
                "  <div id='stuck_headerTopLine'><span id='stuck_headerTopLine_title'>Sticky Dialog</span>"
                "    <button id='stuck_headerTopLine_close'>×</button></div>"
                "</div>"
                "</body></html>"
            )
            closed = native_web.close_open_forms(page, time.monotonic() + 10)
            assert closed == ["Sticky Dialog"]
            assert page.locator("#workAreaDialog_stuck").count() == 1
        finally:
            browser.close()


def test_close_open_forms_uses_ctrl_f4_fallback_and_tab_tooltip_for_v85_docked_forms():
    """close_open_forms falls back to Control+F4 for docked v85 forms without a close button and matches Ctrl+F4 tab tooltips."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1200, "height": 800})
            page.set_content(
                "<html><body>"
                "<div id='openbar' style='height:32px;'>"
                "  <div class='openItem select' title='History List'>"
                "    <span>History List</span>"
                "    <a id='tab_hist_close' class='openedClose' title='Закрыть (Ctrl+F4)'>×</a>"
                "  </div>"
                "</div>"
                "<div id='mainWorkArea' style='position:relative;width:1100px;height:700px;'>"
                "  <div id='workAreaItem_home' style='position:absolute;top:0;left:0;width:900px;height:500px;'>"
                "    <div id='home_headerTopLine'><span id='home_headerTopLine_title'>Start Page</span></div>"
                "  </div>"
                "  <div id='workAreaItem_doc' tabindex='-1' style='position:absolute;top:0;left:0;width:900px;height:500px;'>"
                "    <div id='doc_headerTopLine'><span id='doc_headerTopLine_title'>Sales Order 19</span></div>"
                "  </div>"
                "  <div id='workAreaItem_hist' style='position:absolute;top:0;left:0;width:900px;height:500px;'>"
                "    <div id='hist_headerTopLine'><span id='hist_headerTopLine_title'>History List</span></div>"
                "  </div>"
                "  <div id='workAreaItem_stuck' tabindex='-1' style='position:absolute;top:0;left:0;width:900px;height:500px;'>"
                "    <div id='stuck_headerTopLine'><span id='stuck_headerTopLine_title'>Unclosable Tab</span></div>"
                "  </div>"
                "</div>"
                "<script>"
                "document.getElementById('tab_hist_close').addEventListener('click', () => {"
                "  const h = document.getElementById('workAreaItem_hist');"
                "  if (h) h.remove();"
                "});"
                "document.addEventListener('keydown', e => {"
                "  if (e.ctrlKey && e.key === 'F4') {"
                "    e.preventDefault();"
                "    const active = document.querySelector(\"[data-edt-bridge-factive='1']\");"
                "    if (active && active.id === 'workAreaItem_doc') active.remove();"
                "  }"
                "});"
                "</script></body></html>"
            )
            closed = native_web.close_open_forms(page, time.monotonic() + 15)
            # History List closes via tab close button ('Закрыть (Ctrl+F4)'), Sales Order 19 closes via Control+F4,
            # Unclosable Tab ignores Control+F4 and is skipped without recording a bogus close, Start Page stays.
            assert closed == ["History List", "Sales Order 19"]
            assert page.locator("#workAreaItem_hist").count() == 0
            assert page.locator("#workAreaItem_doc").count() == 0
            assert page.locator("#workAreaItem_stuck").count() == 1
            assert page.locator("#workAreaItem_home").count() == 1
        finally:
            browser.close()


def test_visible_share_does_not_mark_pages_content_or_out_of_flow_offscreen():
    """Pages tab headers (height ~26px, overflow-x hidden / overflow-y visible) and non-containing-block
    wrappers must not falsely flag visible items inside tabs as offscreen, while real scrolled overflow still does."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.set_content("""
                <style>
                    body { margin: 0; font: 14px sans-serif; }
                    #mainWorkArea { position: fixed; left: 0; top: 0; width: 1200px; height: 760px; }
                    #workAreaItem_0 { width: 1200px; height: 760px; position: relative; }
                    #workAreaItem_0headerTopLine { height: 32px; }
                    #workAreaItem_0formContent { height: 700px; position: relative; overflow: auto; }
                    .frameTabs { height: 26px; overflow-x: hidden; overflow-y: visible; }
                    .frameTabsStrict { height: 26px; overflow: hidden; }
                    .field { width: 220px; height: 28px; }
                </style>
                <div id="mainWorkArea">
                    <div id="workAreaItem_0">
                        <div id="workAreaItem_0headerTopLine">
                            <span id="workAreaItem_0headerTopLine_title">Tabbed Form</span>
                        </div>
                        <div id="workAreaItem_0formContent">
                            <div id="form1_mainGroup" style="position: relative; height: 600px;">
                                <div id="form1_Pages" class="frameTabs">
                                    <div id="form1_PageMain#title" class="tab select"><span data-content="Main">Main</span></div>
                                    <div id="form1_PageMain_div" style="margin-top: 8px; height: 200px;">
                                        <div id="form1_Customer" class="field">
                                            <span id="form1_Customer#title_text">Customer</span>
                                            <input id="form1_Customer_i0" value="Acme">
                                        </div>
                                        <div id="form1_Amount" class="field" style="margin-top: 40px;">
                                            <span id="form1_Amount#title_text">Amount</span>
                                            <input id="form1_Amount_i0" value="100">
                                        </div>
                                    </div>
                                </div>
                                <div id="form1_StaticClip" style="position: static; overflow: hidden; height: 10px; margin-top: 220px;">
                                    <div id="form1_FloatingNote" class="field" style="position: absolute; top: 320px; left: 20px;">
                                        <span id="form1_FloatingNote#title_text">Note</span>
                                        <input id="form1_FloatingNote_i0" value="Visible">
                                    </div>
                                </div>
                                <div id="form1_ScrolledPanel" style="overflow-y: auto; height: 40px; margin-top: 80px;">
                                    <div style="height: 200px;"></div>
                                    <div id="form1_HiddenBelowScroll" class="field">
                                        <span id="form1_HiddenBelowScroll#title_text">Below</span>
                                        <input id="form1_HiddenBelowScroll_i0" value="Far">
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            """)
            raw = page.evaluate(
                native_web._LAYOUT,
                dict(native_web.LAYOUT_LIMITS, title="Tabbed Form", sheetNames=[]),
            )
            assert raw is not None
            by_name = {row[0]: row for row in raw["items"]}
            assert "Customer" in by_name
            assert "Amount" in by_name
            assert "FloatingNote" in by_name
            assert "HiddenBelowScroll" in by_name
            assert "offscreen" not in by_name["Customer"][5]
            assert "cut" not in by_name["Customer"][5]
            assert "offscreen" not in by_name["Amount"][5]
            assert "offscreen" not in by_name["FloatingNote"][5]
            assert "offscreen" in by_name["HiddenBelowScroll"][5]
        finally:
            browser.close()


def test_expand_error_dialog_details_clicks_details_and_collects_console():
    """expand_error_dialog_details clicks 'Подробно' / 'Техническая информация' and appends browser console errors."""
    assert native_web.expand_error_dialog_details(None) is None
    assert native_web.recent_console_errors(None) == []

    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            native_web.install_console_observer(page)
            page.set_content(
                "<html><body>"
                "<div id='ps1_win' class='errorWindow' style='position:fixed;z-index:50;width:540px;height:320px;'>"
                "  <div id='form0_ErrorInfo'>К сожалению, возникла непредвиденная ошибка</div>"
                "  <button id='form0_OK' class='press'>OK</button>"
                "  <a id='form0_DetailsBtn' class='press' href='#'>Подробно</a>"
                "  <a id='form0_TechBtn' class='press' href='#' style='display:none;'>Техническая информация</a>"
                "  <textarea id='form0_ReportText' style='display:none;'></textarea>"
                "</div>"
                "<script>"
                "console.error('Unhandled runtime exception in form module');"
                "document.getElementById('form0_DetailsBtn').addEventListener('click', () => {"
                "  document.getElementById('form0_TechBtn').style.display = 'inline-block';"
                "});"
                "document.getElementById('form0_TechBtn').addEventListener('click', () => {"
                "  const ta = document.getElementById('form0_ReportText');"
                "  ta.style.display = 'block';"
                "  ta.value = 'Stack trace: Form.Module(42): Field not found (MissingField)';"
                "});"
                "</script></body></html>"
            )
            before = native_web.find_error_dialog(page)
            assert before is not None
            assert before["detail"] == ""

            expanded = native_web.expand_error_dialog_details(page, time.monotonic() + 10)
            assert expanded is not None
            assert expanded.get("expanded") is True
            assert "Form.Module(42): Field not found (MissingField)" in expanded["detail"]
            assert "[browser console]" in expanded["detail"]
            assert "Unhandled runtime exception in form module" in expanded["detail"]
        finally:
            browser.close()


def test_format_console_errors_deduplicates_repeats_preserving_order():
    raw = [
        "console.error: Failed to load resource: the server responded with a status of 400 (Bad Request)",
        "console.error: Failed to load resource: the server responded with a status of 400 (Bad Request)",
        "console.error: Script error in form",
        "console.error: Failed to load resource: the server responded with a status of 400 (Bad Request)",
    ]
    assert native_web.format_console_errors(raw) == [
        "console.error: Failed to load resource: the server responded with a status of 400 (Bad Request) (x3)",
        "console.error: Script error in form",
    ]

    class FakePage:
        def __init__(self):
            self.handlers = {}

        def on(self, event, fn):
            self.handlers[event] = fn

    from types import SimpleNamespace

    page = FakePage()
    native_web.install_console_observer(page)
    for _ in range(10):
        page.handlers["console"](SimpleNamespace(type="error", text="Failed to load resource: 400 (Bad Request)"))
    page.handlers["pageerror"]("TypeError: Cannot read properties of null")

    recent = native_web.recent_console_errors(page)
    assert recent == [
        "console.error: Failed to load resource: 400 (Bad Request) (x10)",
        "pageerror: TypeError: Cannot read properties of null",
    ]


def test_apache_error_log_stash_consume_and_filter(tmp_path):
    apache_dir = tmp_path / "apache-123"
    apache_dir.mkdir()
    err_log = apache_dir / "httpd-error.log"
    err_log.write_text(
        "[Thu Dec 31 10:00:00 2026] [mpm_event:notice] [pid 1] AH00489: Apache/2.4 configured -- resuming normal operations\n"
        "[Thu Dec 31 10:00:01 2026] [core:notice] [pid 1] AH00094: Command line: '/usr/sbin/httpd'\n"
        "[Thu Dec 31 10:00:05 2026] [1cws:error] [pid 1] Failed to process request /test/e1cib/data: HTTP 400\n"
        "[Thu Dec 31 10:00:09 2026] [mpm_event:notice] [pid 1] AH00491: caught SIGTERM, shutting down\n",
        encoding="utf-8",
    )

    native_web._stash_apache_error_log(tmp_path, err_log)
    err_log.unlink()
    stashed = native_web.consume_apache_error_log(tmp_path)
    assert "Failed to process request" in stashed
    # Consumed once; second call returns empty since disk file was removed.
    assert native_web.consume_apache_error_log(tmp_path) == ""

    filtered = native_web.extract_relevant_apache_errors(stashed)
    assert "Failed to process request /test/e1cib/data: HTTP 400" in filtered
    assert "AH00489" not in filtered
    assert "caught SIGTERM" not in filtered


def test_expand_error_dialog_details_clicks_open_report_and_extracts_report_window():
    """expand_error_dialog_details clicks 'OpenReport' / 'Открыть отчет' and extracts text from the opened report modal."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            page.set_content(
                "<html><body>"
                "<div id='ps1_win' class='errorWindow' style='position:fixed;z-index:50;width:540px;height:260px;'>"
                "  <div id='form0_ErrorInfo'>К сожалению, возникла непредвиденная ошибка</div>"
                "  <button id='form0_OK' class='press'>OK</button>"
                "  <button id='form0_OpenReport' class='press'><span>Открыть отчет</span></button>"
                "</div>"
                "<div id='ps2_win' role='dialog' style='display:none;position:fixed;z-index:80;width:600px;height:360px;'>"
                "  <div class='dialogHeader'><span class='dialogTitle'>Отчет об ошибке</span></div>"
                "  <textarea id='form1_ReportText' style='width:500px;height:200px;'></textarea>"
                "</div>"
                "<script>"
                "document.getElementById('form0_OpenReport').addEventListener('click', () => {"
                "  const rep = document.getElementById('ps2_win');"
                "  rep.style.display = 'block';"
                "  document.getElementById('form1_ReportText').value = 'CommonModule.PriceCalc(88): Division by zero';"
                "});"
                "</script></body></html>"
            )
            expanded = native_web.expand_error_dialog_details(page, time.monotonic() + 10)
            assert expanded is not None
            assert expanded.get("expanded") is True
            assert "CommonModule.PriceCalc(88): Division by zero" in expanded["detail"]
        finally:
            browser.close()


def test_read_panel_messages_and_top_dialog_detects_error_window_and_message_box():
    """read_panel_messages reads #messageCell while an error modal is open; top_dialog sees .errorWindow and .messageBox."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("no Chromium for Playwright")
        try:
            page = browser.new_page(viewport={"width": 1000, "height": 700})
            page.set_content(
                "<html><body>"
                "<div id='form0_mainGroup' style='position:relative;width:800px;height:500px;'>"
                "  <div id='form0_headerTopLine_title'>Документ Реализация</div>"
                "</div>"
                "<div id='messageCell' style='width:800px;height:80px;'>"
                "  <div class='gridBody'>"
                "    <div class='gridLine'>Не заполнено поле Контрагент</div>"
                "    <div class='gridLine'>Проведение отменено пользователем</div>"
                "  </div>"
                "</div>"
                "<div id='ps1_win' class='errorWindow' style='position:fixed;z-index:50;width:460px;height:180px;'>"
                "  <div id='form1_ErrorInfo'>Не удалось провести документ Реализация 00001</div>"
                "  <button id='form1_OK' class='press'>OK</button>"
                "</div>"
                "</body></html>"
            )
            msgs = native_web.read_panel_messages(page)
            assert msgs == [
                "Не заполнено поле Контрагент",
                "Проведение отменено пользователем",
            ]

            res = page.evaluate(
                native_web._WEB_FORM_ACTION_JS,
                {"title": "Документ Реализация", "op": "top_dialog", "maxRows": 20, "maxColumns": 20, "maxItems": 100},
            )
            assert res["ok"] is True
            assert res["dialog"] is not None
            assert res["dialog"]["kind"] == "error"
            assert "Не удалось провести документ Реализация 00001" in res["dialog"]["text"]

            # Replace errorWindow with a .messageBox modal and verify top_dialog still detects it.
            page.evaluate(
                "() => {"
                "  document.getElementById('ps1_win').remove();"
                "  const box = document.createElement('div');"
                "  box.className = 'messageBox';"
                "  box.style.cssText = 'position:fixed;z-index:60;width:420px;height:150px;';"
                "  box.innerHTML = \"<div class='messageBoxText'>Не удалось провести: остаток отрицательный</div>\";"
                "  document.body.appendChild(box);"
                "}"
            )
            res2 = page.evaluate(
                native_web._WEB_FORM_ACTION_JS,
                {"title": "Документ Реализация", "op": "top_dialog", "maxRows": 20, "maxColumns": 20, "maxItems": 100},
            )
            assert res2["ok"] is True
            assert res2["dialog"] is not None
            assert "Не удалось провести: остаток отрицательный" in res2["dialog"]["text"]
        finally:
            browser.close()


def test_dismiss_error_dialog_uses_mouse_and_keyboard_fallback() -> None:
    """When JS click() leaves a modal open, dismiss_error_dialog falls back to mouse.click and Enter/Escape."""
    mouse_clicks: list[tuple[float, float]] = []
    keys_pressed: list[str] = []
    state = {"open": True}

    class _Mouse:
        def click(self, x: float, y: float) -> None:
            mouse_clicks.append((x, y))

    class _Keyboard:
        def press(self, key: str) -> None:
            keys_pressed.append(key)
            if key == "Enter":
                state["open"] = False

    class _Page:
        mouse = _Mouse()
        keyboard = _Keyboard()

        def evaluate(self, script: str, *_args):
            if "OK_RE" in script:
                return {"closed": True, "found": True, "x": 120.5, "y": 84.0}
            return {"text": "Не удалось провести!"} if state["open"] else None

        def wait_for_timeout(self, _ms: int) -> None:
            return None

    assert native_web.dismiss_error_dialog(_Page()) is True
    assert mouse_clicks == [(120.5, 84.0)]
    assert keys_pressed == ["Enter"]








