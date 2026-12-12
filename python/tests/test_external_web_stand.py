"""Tests for external published web stand mode in edt_test_form / test-form."""
from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from edt_bridge_mcp import form_run, native_form, native_web, pii


_MOCK_1C_HTML = r"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>Mock 1C Web Stand</title>
<style>
  body { margin: 0; font-family: sans-serif; background: #f2f2f2; }
  #loginBox { padding: 24px; background: #fff; width: 320px; margin: 40px auto; border: 1px solid #ccc; }
  #appShell { display: none; }
  #captionbar { height: 36px; background: #ffe100; padding: 6px 12px; }
  #workAreaItem_1 { margin: 16px; background: #fff; padding: 16px; border: 1px solid #ddd; width: 640px; }
  .field { margin: 8px 0; }
  .press { display: inline-block; padding: 6px 12px; background: #278bf9; color: #fff; cursor: pointer; text-decoration: none; }
  .grid { margin-top: 12px; border: 1px solid #ccc; }
  .gridHead, .gridLine { display: flex; }
  .gridBox { padding: 4px 8px; border-right: 1px solid #eee; min-width: 120px; }
  #messageCell { margin-top: 12px; border-top: 1px solid #ddd; padding-top: 8px; }
</style>
</head>
<body>
  <div id="loginBox">
    <h3>1C Login</h3>
    <input id="userName" name="user" type="text" placeholder="User">
    <input id="userPassword" name="password" type="password" placeholder="Password">
    <button id="okButton" type="button">Войти</button>
    <div id="loginErr" style="color:red;display:none;">Bad credentials</div>
  </div>
  <div id="appShell">
    <div id="captionbar">1C:Enterprise Web Client</div>
    <div id="workAreaItem_1">
      <div id="workAreaItem_1_headerTopLine_title" title="Настройки">Настройки</div>
      <div id="form1_mainGroup">
        <div id="form1_CustomerName" class="field">
          <span id="form1_CustomerName#title_text">Клиент</span>
          <input id="form1_CustomerName_i0" type="text" value="Иван Петров">
        </div>
        <div id="form1_Email" class="field">
          <span id="form1_Email#title_text">Почта</span>
          <input id="form1_Email_i0" type="text" value="ivan.petrov@example.org">
        </div>
        <div id="form1_Status" class="staticText">Готово</div>
        <div id="form1_ApplyBtn">
          <a id="form1_ApplyBtn_btn" class="press" href="javascript:void(0)" title="Применить">Применить</a>
        </div>
        <div id="form1_Items" class="grid">
          <div id="grid_form1_Items">
            <div class="gridHead">
              <div class="gridBox" colindex="0">Код</div>
              <div class="gridBox" colindex="1">Наименование</div>
            </div>
            <div class="gridBody">
              <div class="gridLine">
                <div class="gridBox" colindex="0">A-1</div>
                <div class="gridBox" colindex="1">Первый товар</div>
              </div>
              <div class="gridLine">
                <div class="gridBox" colindex="0">A-2</div>
                <div class="gridBox" colindex="1">Второй товар</div>
              </div>
            </div>
          </div>
        </div>
      </div>
      <div id="messageCell">
        <div class="gridBody" id="msgList"></div>
      </div>
    </div>
  </div>
<script>
  const expectedUser = "stand-user";
  const expectedPass = "StandSecret!99";
  function applyHash() {
    const h = decodeURIComponent(window.location.hash || "");
    const titleEl = document.getElementById("workAreaItem_1_headerTopLine_title");
    const statusEl = document.getElementById("form1_Status");
    if (h.includes("Catalog.Items")) {
      titleEl.textContent = "Товары";
      titleEl.setAttribute("title", "Товары");
      statusEl.textContent = "Список товаров";
    } else {
      titleEl.textContent = "Настройки";
      titleEl.setAttribute("title", "Настройки");
      statusEl.textContent = "Готово";
    }
  }
  document.getElementById("okButton").addEventListener("click", () => {
    const u = document.getElementById("userName").value;
    const p = document.getElementById("userPassword").value;
    if (u === expectedUser && p === expectedPass) {
      document.getElementById("loginBox").style.display = "none";
      document.getElementById("appShell").style.display = "block";
      applyHash();
    } else {
      document.getElementById("loginErr").style.display = "block";
    }
  });
  document.getElementById("form1_ApplyBtn_btn").addEventListener("click", () => {
    const nameVal = document.getElementById("form1_CustomerName_i0").value;
    document.getElementById("form1_Status").textContent = "Сохранено: " + nameVal;
    const line = document.createElement("div");
    line.className = "gridLine";
    line.textContent = "Изменения сохранены";
    document.getElementById("msgList").appendChild(line);
  });
  window.addEventListener("hashchange", applyHash);
</script>
</body>
</html>
"""


@pytest.fixture()
def mock_stand_url():
    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = _MOCK_1C_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}/app/"
    finally:
        server.shutdown()
        server.server_close()


def test_external_url_validation_and_builder():
    assert native_web.validate_external_url("https://stand.example.test/app/") == "https://stand.example.test/app/"
    url = native_web.external_stand_url(
        "https://stand.example.test/app/",
        "e1cib/app/CommonForm.Settings",
        interface="v85",
    )
    assert url == "https://stand.example.test/app/?i85#e1cib/app/CommonForm.Settings"

    with pytest.raises(ValueError, match="http://"):
        native_web.validate_external_url("file:///etc/passwd")
    with pytest.raises(ValueError, match="credentials"):
        native_web.validate_external_url("https://admin:secret@stand.example.test/app/")


def test_external_origin_normalization_handles_mixed_case_and_default_ports():
    http_origin, ws_origin = native_web._external_origins("HTTPS://Stand.Example.TEST:443/app/")
    assert http_origin == ("https", "stand.example.test", 443)
    assert ws_origin == ("wss", "stand.example.test", 443)
    assert native_web._normalized_origin("https://stand.example.test/app/static/app.js") == http_origin
    assert native_web._normalized_origin("https://STAND.EXAMPLE.TEST:443/api") == http_origin
    assert native_web._normalized_origin("wss://stand.example.test/ws") == ws_origin
    assert native_web._normalized_origin("https://other.example.test/app/") != http_origin

    plain_http, plain_ws = native_web._external_origins("http://LocalHost:80/app/")
    assert native_web._normalized_origin("http://localhost/app/a.css") == plain_http
    assert native_web._normalized_origin("ws://LOCALHOST/app/ws") == plain_ws


def test_native_form_rejects_empty_password_env_on_external_stand(tmp_path):
    scenario_file = tmp_path / "scenario.json"
    scenario_file.write_text(json.dumps({"version": 1, "steps": [{"action": "read_form"}]}), encoding="utf-8", newline="")
    from edt_bridge_mcp import cli
    args = cli.build_parser("test-form").parse_args([
        "--web-url", "http://127.0.0.1:9999/app/",
        "--allow-external-stand",
        "--password-env", "",
        "--scope", "application",
        "--form", "CommonForm.Settings",
        "--scenario", str(scenario_file),
        "--output-dir", str(tmp_path / "out"),
    ])
    report = native_form.run(args)
    assert report["ok"] is False
    assert report["status"] == "invalid_input"
    assert "--password-env" in report["error"]


def test_form_run_refuses_web_url_without_allow_external_stand_opt_in():
    # Even without EDT_BRIDGE_TEST_INFOBASE/PLATFORM configured, refusal must fire before any launch
    res = form_run.run_tool(
        {
            "webUrl": "http://127.0.0.1:9999/app/",
            "form": "CommonForm.Settings",
            "steps": [{"action": "read_form"}],
        },
        runner=lambda args: pytest.fail("runner must not start without allowExternalStand=true"),
        environ={},
    )
    assert res["ok"] is False
    assert res["status"] == "invalid_input"
    assert "allowExternalStand" in res["error"]


def test_form_run_external_stand_validates_conflicts_and_missing_password_env():
    res_pwd = form_run.run_tool(
        {
            "webUrl": "http://127.0.0.1:9999/app/",
            "allowExternalStand": True,
            "user": "tester",
            "passwordEnv": "MISSING_STAND_PWD",
            "form": "CommonForm.Settings",
            "steps": [{"action": "read_form"}],
        },
        runner=lambda args: pytest.fail("runner must not start when passwordEnv is unset"),
        environ={},
    )
    assert res_pwd["ok"] is False
    assert res_pwd["status"] == "not_configured"
    assert "MISSING_STAND_PWD" in res_pwd["error"]

    res_btn = form_run.run_tool(
        {
            "webUrl": "http://127.0.0.1:9999/app/",
            "allowExternalStand": True,
            "form": "CommonForm.Settings",
            "button": "OK",
        },
        runner=lambda args: pytest.fail("runner must not start with button on webUrl"),
        environ={},
    )
    assert res_btn["ok"] is False
    assert res_btn["status"] == "invalid_input"


def test_native_form_cli_refuses_web_url_without_allow_external_stand(tmp_path):
    scenario_file = tmp_path / "scenario.json"
    scenario_file.write_text(json.dumps({"version": 1, "steps": [{"action": "read_form"}]}), encoding="utf-8", newline="")
    from edt_bridge_mcp import cli
    args = cli.build_parser("test-form").parse_args([
        "--web-url", "http://127.0.0.1:9999/app/",
        "--scope", "application",
        "--form", "CommonForm.Settings",
        "--scenario", str(scenario_file),
        "--output-dir", str(tmp_path / "out"),
    ])
    report = native_form.run(args)
    assert report["ok"] is False
    assert report["status"] == "invalid_input"
    assert "--allow-external-stand" in report["error"]


def test_external_web_stand_end_to_end_login_steps_highlights_crop_and_pii(mock_stand_url, monkeypatch):
    pytest.importorskip("playwright.sync_api")
    monkeypatch.setenv(pii.ENV_MODE, "redact")
    env = {
        "STAND_PASS": "StandSecret!99",
        pii.ENV_MODE: "redact",
    }
    answer = form_run.run_tool(
        {
            "webUrl": mock_stand_url,
            "allowExternalStand": True,
            "user": "stand-user",
            "passwordEnv": "STAND_PASS",
            "navigationLink": "e1cib/app/CommonForm.Settings",
            "form": "CommonForm.Settings",
            "formTitle": "Настройки",
            "cropToForm": True,
            "highlights": ["CustomerName", "ApplyBtn"],
            "steps": [
                {"action": "input", "field": "CustomerName", "text": "Тестовый Клиент"},
                {"action": "click", "button": "Применить"},
                {"action": "assert_field", "field": "Status", "equals": "Сохранено: Тестовый Клиент"},
                {"action": "assert_messages", "text": "Изменения сохранены", "count": 1},
                {"action": "assert_table_size", "field": "Items", "rows": 2, "columns": 2},
                {"action": "assert_table", "field": "Items", "equals": [["A-1", "Первый товар"], ["A-2", "Второй товар"]]},
                {"action": "read_form"},
            ],
        },
        environ=env,
    )
    assert answer["ok"] is True, answer
    assert answer["status"] == "scenario_completed"
    assert answer["externalStand"] is True
    assert answer["clientType"] == "web"
    assert answer["screenshotMasked"] is True
    assert answer["screenshotCropped"] is True
    assert answer["piiFilter"]["mode"] == "redact"
    assert isinstance(answer.get("screenshotData"), str)
    assert base64.b64decode(answer["screenshotData"]).startswith(b"\x89PNG\r\n\x1a\n")
    assert len(answer["highlights"]["matched"]) == 2
    # PII email must be redacted from webForm and reads, and password must never appear anywhere!
    dumped = json.dumps(answer, ensure_ascii=False)
    assert "ivan.petrov@example.org" not in dumped
    assert "StandSecret!99" not in dumped


def test_external_web_stand_named_scenarios_with_navigation(mock_stand_url, monkeypatch):
    pytest.importorskip("playwright.sync_api")
    monkeypatch.delenv(pii.ENV_MODE, raising=False)
    env = {"STAND_PASS": "StandSecret!99"}
    answer = form_run.run_tool(
        {
            "webUrl": mock_stand_url,
            "allowExternalStand": True,
            "user": "stand-user",
            "passwordEnv": "STAND_PASS",
            "form": "CommonForm.Settings",
            "scenarios": [
                {
                    "name": "Settings view",
                    "navigationLink": "e1cib/app/CommonForm.Settings",
                    "form": "CommonForm.Settings",
                    "formTitle": "Настройки",
                    "steps": [{"action": "assert_field", "field": "Status", "equals": "Готово"}],
                },
                {
                    "name": "Items list view",
                    "navigationLink": "e1cib/list/Catalog.Items",
                    "form": "Catalog.Items.Form.ListForm",
                    "formTitle": "Товары",
                    "steps": [{"action": "assert_field", "field": "Status", "equals": "Список товаров"}],
                },
            ],
        },
        environ=env,
    )
    assert answer["ok"] is True, answer
    assert answer["summary"] == {"passed": 2, "failed": []}
    assert len(answer["scenarios"]) == 2
    assert answer["scenarios"][0]["webForm"]["title"] == "Настройки"
    assert answer["scenarios"][1]["webForm"]["title"] == "Товары"
    assert "StandSecret!99" not in json.dumps(answer, ensure_ascii=False)


def test_form_run_external_stand_forwards_auto_number_and_collapse_empty():
    captured = {}

    def fake_runner(args):
        captured["web_auto_number"] = args.web_auto_number
        captured["collapse_empty"] = args.collapse_empty
        captured["web_client"] = args.web_client
        captured["web_url"] = args.web_url
        return {"ok": True, "status": "scenario_completed", "clientType": "web", "externalStand": True}

    res = form_run.run_tool(
        {
            "webUrl": "http://127.0.0.1:9999/app/",
            "allowExternalStand": True,
            "form": "CommonForm.Settings",
            "steps": [{"action": "read_form"}],
            "autoNumber": True,
            "collapseEmpty": True,
        },
        runner=fake_runner,
        environ={},
    )
    assert res["ok"] is True
    assert captured["web_client"] is True
    assert captured["web_url"] == "http://127.0.0.1:9999/app/"
    assert captured["web_auto_number"] is True
    assert captured["collapse_empty"] is not None
