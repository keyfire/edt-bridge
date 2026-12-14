"""Tests for offline hybrid semantic search over BSL APIs, Gherkin scenarios and Markdown docs."""
from __future__ import annotations

import hashlib
import http.server
import json
import os
import threading
import time
from pathlib import Path

import pytest

from edt_bridge_mcp import (
    cli,
    jobs,
    semantic_embed,
    semantic_extract,
    semantic_index,
    semantic_tools,
    server,
)


def _write_utf8(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _make_sample_project(root: Path) -> Path:
    """Create a neutral sample 1C EDT project with multiple module kinds and visibilities."""
    proj = root / "SampleConfig"
    _write_utf8(
        proj / "src" / "CommonModules" / "OrderProcessing" / "Module.bsl",
        """#Область ПрограммныйИнтерфейс

// Вычисляет итоговую сумму заказа с учетом скидок.
//
// Параметры:
//  Заказ - ДокументСсылка.Заказ - ссылка на документ заказа.
&НаСервере
Функция РассчитатьСуммуЗаказа(
    Заказ, // основной документ
    УчитыватьНДС = Истина
) Экспорт
    Возврат 0;
КонецФункции

// Устарела. Используйте РассчитатьСуммуЗаказа.
Функция СтарыйРасчетСуммы(Заказ) Экспорт
    Возврат 0;
КонецФункции

#КонецОбласти

#Область СлужебныйПрограммныйИнтерфейс

// Формирует таблицу строк для печати накладной.
Функция СтрокиДляПечати(Заказ) Экспорт
    Возврат Неопределено;
КонецФункции

#КонецОбласти

#Область СлужебныеПроцедурыИФункции

// Внутренний расчет налога.
Функция ВнутреннийНалог(Сумма)
    Возврат Сумма * 0.2;
КонецФункции

#КонецОбласти
""",
    )
    _write_utf8(
        proj / "src" / "Catalogs" / "Products" / "ManagerModule.bsl",
        """#Region Public

// Returns product price by reference and date.
Function GetProductPrice(ProductRef, PriceDate) Export
    Return 0;
EndFunction

#EndRegion
""",
    )
    _write_utf8(
        proj / "src" / "Catalogs" / "Products" / "Forms" / "ItemForm" / "Module.bsl",
        """// Form button handler.
&AtClient
Procedure RefreshPrice(Command) Export
EndProcedure
""",
    )
    return proj


def _make_sample_features(root: Path) -> Path:
    fdir = root / "Features"
    _write_utf8(
        fdir / "orders.feature",
        """#language: ru
@ExportScenarios
@orders

Функционал: Работа с заказами покупателей

// Создает заказ и проверяет расчет скидки
Сценарий: Оформление заказа со скидкой
    Когда я открываю форму заказа
    И я ввожу секретный_токен_шага_не_в_индексе
""",
    )
    return fdir


def _make_sample_docs(root: Path) -> Path:
    ddir = root / "Docs"
    _write_utf8(
        ddir / "architecture.md",
        """# Architecture Overview

General introduction.

## Pricing Pipeline

Calculates discounts and VAT for orders.

```bsl
# Not a heading inside code fence
```

## Caching Notes

Stores precomputed totals.
""",
    )
    return ddir


class _FakeEmbedder(semantic_embed.Embedder):
    """Deterministic lightweight embedder mapping domain concepts to orthogonal basis slots."""

    provider_name = "mock"
    model_id = "mock-v1"
    dims = 8

    _CONCEPTS = (
        ("скидк", "сумм", "discount", "total", "итог", "стоимост", "цена", "price"),
        ("печат", "накладн", "print", "invoice"),
        ("налог", "ндс", "tax", "vat"),
        ("форм", "кнопк", "form", "button"),
        ("кэш", "cache", "хранен"),
        ("заказ", "order"),
    )

    def __init__(self) -> None:
        self.doc_calls = 0
        self.query_calls = 0

    def _vec(self, text: str) -> list[float]:
        low = text.lower()
        v = [0.05] * self.dims
        for idx, keywords in enumerate(self._CONCEPTS):
            if any(kw in low for kw in keywords):
                v[idx] += 2.0
        return v

    def encode_documents(self, texts, *, on_batch=None, cancel_check=None):
        out = []
        total = len(texts)
        for i, txt in enumerate(texts):
            if cancel_check and cancel_check():
                break
            self.doc_calls += 1
            out.append(semantic_embed.pack_f16(self._vec(txt), self.dims))
            if on_batch:
                on_batch(i + 1, total)
        return out

    def encode_query(self, query: str) -> list[float]:
        self.query_calls += 1
        return semantic_embed.unpack_f16(semantic_embed.pack_f16(self._vec(query), self.dims))


def test_bsl_extractor_scopes_regions_signatures_and_deprecation(tmp_path):
    proj = _make_sample_project(tmp_path)
    mod = proj / "src" / "CommonModules" / "OrderProcessing" / "Module.bsl"
    form_mod = proj / "src" / "Catalogs" / "Products" / "Forms" / "ItemForm" / "Module.bsl"

    items = semantic_extract.extract_bsl_methods(proj, mod, "SampleConfig", scope="all")
    by_name = {it.name: it for it in items}
    assert set(by_name) == {"РассчитатьСуммуЗаказа", "СтарыйРасчетСуммы", "СтрокиДляПечати", "ВнутреннийНалог"}

    calc = by_name["РассчитатьСуммуЗаказа"]
    assert calc.call_path == "OrderProcessing.РассчитатьСуммуЗаказа"
    assert calc.visibility == "publicApi"
    assert calc.deprecated == 0
    assert "&НаСервере" in calc.directive
    assert "УчитыватьНДС = Истина" in calc.signature
    assert "основной документ" not in calc.signature
    assert "Рассчитать Сумму Заказа" in calc.name_tokens

    assert by_name["СтарыйРасчетСуммы"].deprecated == 1
    assert by_name["СтрокиДляПечати"].visibility == "internalApi"
    assert by_name["ВнутреннийНалог"].visibility == "private"

    # export_no_forms skips private methods and form modules
    exported_only = semantic_extract.extract_bsl_methods(proj, mod, "SampleConfig", scope="export_no_forms")
    assert "ВнутреннийНалог" not in {it.name for it in exported_only}
    assert semantic_extract.extract_bsl_methods(proj, form_mod, "SampleConfig", scope="export_no_forms") == []
    assert len(semantic_extract.extract_bsl_methods(proj, form_mod, "SampleConfig", scope="export")) == 1


def test_feature_and_markdown_extractors_skip_steps_and_fenced_headings(tmp_path):
    fdir = _make_sample_features(tmp_path)
    f_items = semantic_extract.extract_feature_scenarios(fdir, fdir / "orders.feature", "Features")
    assert len(f_items) == 1
    assert f_items[0].visibility == "publicApi"
    assert "@ExportScenarios" in f_items[0].directive
    assert "секретный_токен_шага_не_в_индексе" not in f_items[0].embed_text

    ddir = _make_sample_docs(tmp_path)
    d_items = semantic_extract.extract_markdown_sections(ddir, ddir / "architecture.md", "Docs")
    headings = [it.name for it in d_items]
    assert headings == ["Architecture Overview", "Pricing Pipeline", "Caching Notes"]


def test_incremental_build_filters_and_keyword_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("EDT_BRIDGE_SEMANTIC_CACHE", str(tmp_path / "cache"))
    monkeypatch.delenv("EDT_BRIDGE_SEMANTIC_API_URL", raising=False)
    monkeypatch.delenv("EDT_BRIDGE_SEMANTIC_MODEL_DIR", raising=False)

    proj = _make_sample_project(tmp_path)
    fdir = _make_sample_features(tmp_path)
    ddir = _make_sample_docs(tmp_path)
    target = semantic_index.resolve_target(
        project_paths=[proj], feature_paths=[fdir], doc_paths=[ddir], scope="export_no_forms"
    )

    # First build without vectors (no model installed): 3 bsl + 1 feature + 1 md = 5 files
    r1 = semantic_index.build_index(target)
    assert r1["ok"] is True
    assert r1["filesUpdated"] == 5
    assert r1["vectorsAvailable"] is False
    assert r1["vectorUnavailableReason"]

    # Second build is a no-op
    r2 = semantic_index.build_index(target)
    assert r2["filesUpdated"] == 0
    assert r2["filesUnchanged"] == 5

    # Keyword search degrades cleanly and hides deprecated methods by default
    s1 = semantic_index.search_index(target, "сумму заказа", source="bsl", visibility="publicApi")
    assert s1["ok"] is True
    assert s1["actualMode"] == "keyword"
    assert s1["vectorUnavailableReason"]
    names = [it["callPath"] for it in s1["items"]]
    assert "OrderProcessing.РассчитатьСуммуЗаказа" in names
    assert "OrderProcessing.СтарыйРасчетСуммы" not in names

    # includeDeprecated=True reveals the deprecated method
    s_dep = semantic_index.search_index(target, "СтарыйРасчетСуммы", include_deprecated=True)
    assert any(it["callPath"] == "OrderProcessing.СтарыйРасчетСуммы" and it.get("deprecated") for it in s_dep["items"])

    # Negative control: explicit mode="vector" refuses when vectors are unavailable
    s_vec_fail = semantic_index.search_index(target, "сумму заказа", mode="vector")
    assert s_vec_fail["ok"] is False

    # Edit one BSL file -> incremental update picks up the new method and removes the old one
    new_mod = proj / "src" / "CommonModules" / "OrderProcessing" / "Module.bsl"
    time.sleep(0.02)
    _write_utf8(
        new_mod,
        """#Область ПрограммныйИнтерфейс
// Отправляет квитанцию клиенту.
Функция ОтправитьКвитанцию(Заказ) Экспорт
    Возврат Истина;
КонецФункции
#КонецОбласти
""",
    )
    r3 = semantic_index.build_index(target)
    assert r3["filesUpdated"] == 1
    assert r3["filesUnchanged"] == 4
    s_new = semantic_index.search_index(target, "квитанцию", source="bsl")
    assert [it["callPath"] for it in s_new["items"]] == ["OrderProcessing.ОтправитьКвитанцию"]

    # Delete a file -> removed from index
    (ddir / "architecture.md").unlink()
    r4 = semantic_index.build_index(target)
    assert r4["filesRemoved"] == 1


def test_hybrid_search_vector_cache_reuse_and_checkpoint_cancel(tmp_path, monkeypatch):
    monkeypatch.setenv("EDT_BRIDGE_SEMANTIC_CACHE", str(tmp_path / "cache"))
    proj1 = _make_sample_project(tmp_path / "wt1")
    proj2 = _make_sample_project(tmp_path / "wt2")
    embedder = _FakeEmbedder()
    pstatus = semantic_embed.ProviderStatus(True, "mock", embedder.model_id, embedder.dims, None)

    t1 = semantic_index.resolve_target(project_paths=[proj1], scope="all")
    # Cancel right after the first embedding checkpoint (2 vectors persisted)
    def cancel_after_first_chunk() -> bool:
        return embedder.doc_calls >= 2

    part = semantic_index.build_index(
        t1, provider=embedder, provider_status=pstatus, checkpoint_size=2, cancel_check=cancel_after_first_chunk
    )
    assert part["cancelled"] is True
    assert part["vectorsNewlyComputed"] >= 2

    # Resume build -> finishes remaining items without recomputing cached ones
    full = semantic_index.build_index(t1, provider=embedder, provider_status=pstatus, checkpoint_size=2)
    assert full["cancelled"] is False
    assert full["vectorsCached"] >= 2

    # Second worktree with identical methods gets 100% vector cache hit
    t2 = semantic_index.resolve_target(project_paths=[proj2], scope="all")
    before = embedder.doc_calls
    wt2_res = semantic_index.build_index(t2, provider=embedder, provider_status=pstatus)
    assert wt2_res["vectorsNewlyComputed"] == 0
    assert wt2_res["vectorsCached"] == wt2_res["totalItems"]
    assert embedder.doc_calls == before

    # Hybrid search finds a synonym query ("invoice print") that shares no literal words with Russian method
    hyb = semantic_index.search_index(
        t1, "invoice print", mode="auto", source="bsl", provider=embedder, provider_status=pstatus
    )
    assert hyb["ok"] is True
    assert hyb["actualMode"] == "hybrid"
    assert hyb["items"][0]["callPath"] == "OrderProcessing.СтрокиДляПечати"


def test_http_embedder_and_explicit_model_download_sha_check(tmp_path, monkeypatch):
    # 1. OpenAI-compatible HTTP embedder
    captured: dict = {}

    class _EmbedHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            captured["auth"] = self.headers.get("Authorization")
            captured["inputs"] = body["input"]
            resp = {
                "data": [
                    {"index": i, "embedding": [1.0, 0.0, 0.0, 0.0]}
                    for i in range(len(body["input"]))
                ]
            }
            raw = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _EmbedHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/v1"
        emb = semantic_embed.HttpEmbedder(url, model="test-model", api_key="secret-tok", dims=4)
        blobs = emb.encode_documents(["Doc A"])
        assert len(blobs) == 1
        assert captured["auth"] == "Bearer secret-tok"
        assert captured["inputs"] == [semantic_embed.DOC_PREFIX + "Doc A"]
        qvec = emb.encode_query("Find A")
        assert len(qvec) == 4 and abs(qvec[0] - 1.0) < 1e-3
    finally:
        srv.shutdown()
        srv.server_close()

    # 2. Explicit download with SHA-256 verification (positive + negative control)
    good_bytes = b"fake-onnx-payload"
    good_sha = hashlib.sha256(good_bytes).hexdigest()
    monkeypatch.setattr(semantic_embed, "MODEL_FILES", {"model-int8.onnx": good_sha})

    payload_box = {"data": good_bytes}

    class _FileHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            raw = payload_box["data"]
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_args):
            pass

    fsrv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FileHandler)
    fth = threading.Thread(target=fsrv.serve_forever, daemon=True)
    fth.start()
    try:
        base = f"http://127.0.0.1:{fsrv.server_address[1]}"
        dest = tmp_path / "model-ok"
        res1 = semantic_embed.download_default_model(dest, base_url=base)
        assert res1["downloaded"] == ["model-int8.onnx"]
        res2 = semantic_embed.download_default_model(dest, base_url=base)
        assert res2["skipped"] == ["model-int8.onnx"]

        # Mirror override via EDT_BRIDGE_SEMANTIC_MODEL_URL environment variable
        env_dest = tmp_path / "model-env"
        res_env = semantic_embed.download_default_model(
            env_dest, environ={semantic_embed.ENV_MODEL_URL: base}
        )
        assert res_env["downloaded"] == ["model-int8.onnx"]
        assert "github.com/keyfire/edt-bridge/" in semantic_embed.MODEL_RELEASE_BASE
        assert "DitriXNew" not in semantic_embed.MODEL_RELEASE_BASE

        # Negative control: corrupted payload must fail SHA-256 and leave no file behind
        payload_box["data"] = b"corrupted"
        bad_dest = tmp_path / "model-bad"
        with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
            semantic_embed.download_default_model(bad_dest, base_url=base)
        assert not (bad_dest / "model-int8.onnx").exists()
    finally:
        fsrv.shutdown()
        fsrv.server_close()


def test_mcp_local_tools_async_job_and_cli_without_edt(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("EDT_BRIDGE_SEMANTIC_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")
    monkeypatch.delenv("EDT_BRIDGE_SEMANTIC_API_URL", raising=False)

    proj = _make_sample_project(tmp_path)

    # Registered in LOCAL_TOOLS and validates unknown arguments
    assert semantic_tools.SEARCH_NAME in server.LOCAL_TOOL_NAMES
    assert semantic_tools.INDEX_NAME in server.LOCAL_TOOL_NAMES
    assert server.unknown_arguments(semantic_tools.SEARCH_NAME, {"query": "x", "bogus": 1})

    # CLI subcommand `semantic build` + `semantic search` + `call edt_semantic_search` work without EDT
    assert cli.run("semantic", ["build", "--project-path", str(proj), "--no-embed"]) == 0
    built = json.loads(capsys.readouterr().out)
    assert built["ok"] is True and built["totalItems"] >= 3

    assert cli.run("semantic", ["search", "--project-path", str(proj), "--query", "ProductPrice"]) == 0
    searched = json.loads(capsys.readouterr().out)
    assert searched["ok"] is True
    assert searched["items"][0]["callPath"] == "Catalog.Products.ManagerModule.GetProductPrice"

    args_file = tmp_path / "call_args.json"
    args_file.write_text(
        json.dumps({"projectPaths": [str(proj)], "query": "РассчитатьСуммуЗаказа"}, ensure_ascii=False),
        encoding="utf-8",
    )
    assert cli.run("call", ["edt_semantic_search", "--json-file", str(args_file)]) == 0
    called = json.loads(capsys.readouterr().out)
    assert called["ok"] is True and called["items"][0]["callPath"] == "OrderProcessing.РассчитатьСуммуЗаказа"

    # Background job runner supports edt_semantic_index
    class _Proc:
        def __init__(self, pid):
            self.pid = pid

    def _spawn_in_thread(folder: Path):
        threading.Thread(target=jobs.run, args=(folder,), daemon=True).start()
        return _Proc(os.getpid())

    job_id = jobs.start(
        semantic_tools.INDEX_NAME,
        {"action": "build", "projectPaths": [str(proj)], "embed": False},
        spawn=_spawn_in_thread,
    )
    status, failed = jobs.status(job_id, 10)
    assert not failed
    assert status["status"] == "succeeded"
    assert status["result"]["ok"] is True


def test_onnx_embedder_reuses_sessions_across_checkpoints(tmp_path, monkeypatch):
    import sys
    import types

    created_sessions = []
    lock = threading.Lock()

    class _FakeArray:
        def __init__(self, shape):
            self.shape = shape

        def __setitem__(self, _key, _val):
            return None

        def __getitem__(self, _key):
            return self

        def __mul__(self, _other):
            return self

        def __truediv__(self, _other):
            return self

        def astype(self, _dtype):
            return self

        def sum(self, axis=None):
            return self

        def tobytes(self):
            return b"\x00\x3c" * 4

    class _FakeNp(types.ModuleType):
        int64 = int
        float32 = float
        float16 = float

        class linalg:
            @staticmethod
            def norm(arr, axis=None, keepdims=False):
                return arr

        @staticmethod
        def zeros(shape, dtype=None):
            return _FakeArray(shape)

        @staticmethod
        def zeros_like(arr, dtype=None):
            return _FakeArray(arr.shape)

        @staticmethod
        def clip(arr, _lo, _hi):
            return arr

    class _FakeEnc:
        def __init__(self, n):
            self.ids = list(range(1, n + 1))
            self.attention_mask = [1] * n

    class _FakeTokenizer:
        @classmethod
        def from_file(cls, _path):
            return cls()

        def enable_truncation(self, max_length=128):
            pass

        def no_padding(self):
            pass

        def encode_batch(self, texts):
            return [_FakeEnc(4 + (i % 5)) for i, _t in enumerate(texts)]

        def encode(self, _text):
            return _FakeEnc(5)

    class _FakePort:
        def __init__(self, name):
            self.name = name

    class _FakeSession:
        def __init__(self, _path, sess_options=None, providers=None):
            with lock:
                created_sessions.append(sess_options.intra_op_num_threads)

        def get_inputs(self):
            return [_FakePort("input_ids"), _FakePort("attention_mask")]

        def get_outputs(self):
            return [_FakePort("last_hidden_state")]

        def run(self, _outs, feeds):
            batch = feeds["input_ids"].shape[0]
            time.sleep(0.005)
            return [_FakeArray((batch, 4))]

    fake_ort = types.ModuleType("onnxruntime")
    fake_ort.SessionOptions = lambda: types.SimpleNamespace(
        intra_op_num_threads=1, inter_op_num_threads=1, graph_optimization_level=None
    )
    fake_ort.GraphOptimizationLevel = types.SimpleNamespace(ORT_ENABLE_ALL="all")
    fake_ort.InferenceSession = _FakeSession

    fake_tok = types.ModuleType("tokenizers")
    fake_tok.Tokenizer = _FakeTokenizer

    monkeypatch.setitem(sys.modules, "onnxruntime", fake_ort)
    monkeypatch.setitem(sys.modules, "tokenizers", fake_tok)
    monkeypatch.setitem(sys.modules, "numpy", _FakeNp("numpy"))

    model_dir = tmp_path / "model"
    model_dir.mkdir()
    (model_dir / "model-int8.onnx").write_bytes(b"fake")
    (model_dir / "tokenizer.json").write_text("{}", encoding="utf-8", newline="\n")

    embedder = semantic_embed.OnnxEmbedder(model_dir, dims=4, workers=3, batch_size=2)
    # Simulate 5 consecutive build_index checkpoints: sessions must be reused, never recreated per chunk.
    for _ in range(5):
        out = embedder.encode_documents([f"method_{i}" for i in range(10)])
        assert len(out) == 10
    assert len(created_sessions) <= 3
    assert len(created_sessions) >= 1


def test_semantic_index_status_without_paths_fast_when_autostart_disabled(tmp_path, monkeypatch):
    monkeypatch.setenv("EDT_BRIDGE_SEMANTIC_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "0")
    monkeypatch.delenv("EDT_BRIDGE_WORKSPACE", raising=False)
    monkeypatch.delenv("EDT_BRIDGE_SEMANTIC_API_URL", raising=False)
    monkeypatch.delenv("EDT_BRIDGE_SEMANTIC_MODEL_DIR", raising=False)

    # 1. Empty cache, no paths, autostart disabled -> immediate hint (< 1 s)
    t0 = time.monotonic()
    res = semantic_tools.run_index({"action": "status"})
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0
    assert res["ok"] is True
    assert res["targetResolved"] is False
    assert res["ready"] is False
    assert res["cachedIndexes"] == []
    assert "projectPaths" in res["hint"]

    # 2. Build one index explicitly -> subsequent no-args status lists it fast
    proj = _make_sample_project(tmp_path)
    built = semantic_tools.run_index({"action": "build", "projectPaths": [str(proj)], "embed": False})
    assert built["ok"] is True

    t1 = time.monotonic()
    res2 = semantic_tools.run_index({"action": "status"})
    assert time.monotonic() - t1 < 1.0
    assert res2["ok"] is True
    assert res2["targetResolved"] is False
    assert res2["ready"] is True
    assert len(res2["cachedIndexes"]) == 1
    assert res2["cachedIndexes"][0]["projects"] == ["SampleConfig"]
    assert str(proj.resolve()) in res2["cachedIndexes"][0]["projectPaths"]

    # 3. build/search without paths also fail fast with hint
    fail_build = semantic_tools.run_index({"action": "build"})
    assert fail_build["ok"] is False
    assert "projectPaths" in fail_build["hint"]
    fail_search = semantic_tools.run_search({"query": "order"})
    assert fail_search["ok"] is False
    assert "projectPaths" in fail_search["hint"]


def test_semantic_index_live_probe_uses_live_workspace_and_bounds_tarpit(tmp_path, monkeypatch):
    import socket

    monkeypatch.setenv("EDT_BRIDGE_SEMANTIC_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("EDT_BRIDGE_AUTOSTART", "1")
    monkeypatch.delenv("EDT_BRIDGE_WORKSPACE", raising=False)
    monkeypatch.delenv("EDT_BRIDGE_SEMANTIC_API_URL", raising=False)
    monkeypatch.delenv("EDT_BRIDGE_SEMANTIC_MODEL_DIR", raising=False)

    # 1. Live bridge on EDT_BRIDGE_PORT supplies workspace path
    ws = tmp_path / "ws"
    _make_sample_project(ws)

    class _StatusHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            raw = json.dumps({"name": "edt-bridge", "version": "0.73.0", "workspace": str(ws)}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _StatusHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setenv("EDT_BRIDGE_PORT", str(srv.server_address[1]))
        status = semantic_tools.run_index({"action": "status"})
        assert status["ok"] is True
        assert status["projects"] == ["SampleConfig"]
    finally:
        srv.shutdown()
        srv.server_close()

    # 2. Hung TCP tarpit on EDT_BRIDGE_PORT must not hang semantic status
    monkeypatch.setattr(semantic_tools, "LIVE_PROBE_TIMEOUT", 0.3)
    stop_event = threading.Event()
    tarpit = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tarpit.bind(("127.0.0.1", 0))
    tarpit.listen(5)
    tarpit.settimeout(0.2)
    accepted: list[socket.socket] = []

    def _accept_loop():
        while not stop_event.is_set():
            try:
                conn, _ = tarpit.accept()
                accepted.append(conn)
            except OSError:
                continue

    ath = threading.Thread(target=_accept_loop, daemon=True)
    ath.start()
    try:
        monkeypatch.setenv("EDT_BRIDGE_PORT", str(tarpit.getsockname()[1]))
        t0 = time.monotonic()
        res = semantic_tools.run_index({"action": "status"})
        elapsed = time.monotonic() - t0
        assert elapsed < 1.5
        assert res["ok"] is True
        assert res["targetResolved"] is False
        assert "projectPaths" in res["hint"]
    finally:
        stop_event.set()
        for c in accepted:
            try:
                c.close()
            except OSError:
                pass
        tarpit.close()


def test_index_status_does_not_load_onnx_sessions(tmp_path, monkeypatch):
    monkeypatch.setenv("EDT_BRIDGE_SEMANTIC_CACHE", str(tmp_path / "cache"))
    monkeypatch.delenv("EDT_BRIDGE_SEMANTIC_API_URL", raising=False)
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    (model_dir / "model-int8.onnx").write_bytes(b"fake")
    (model_dir / "tokenizer.json").write_text("{}", encoding="utf-8", newline="\n")
    monkeypatch.setenv("EDT_BRIDGE_SEMANTIC_MODEL_DIR", str(model_dir))
    monkeypatch.setattr(semantic_embed, "_onnx_packages_available", lambda: (True, None))
    monkeypatch.setattr(
        semantic_embed,
        "OnnxEmbedder",
        lambda *a, **k: pytest.fail("index_status must not instantiate OnnxEmbedder"),
    )

    proj = _make_sample_project(tmp_path)
    target = semantic_index.resolve_target(project_paths=[proj])
    status = semantic_index.index_status(target)
    assert status["ok"] is True
    assert status["provider"] == "onnx"

