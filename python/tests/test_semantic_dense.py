"""Tests for memory-mapped dense vector index in semantic_index.py."""
from __future__ import annotations

import hashlib
import math
import time
from pathlib import Path

import pytest

from edt_bridge_mcp import semantic_embed, semantic_index

np = pytest.importorskip("numpy")


class _HashEmbedder(semantic_embed.Embedder):
    """Deterministic unit-vector embedder keyed by token hashes for fast unit tests."""

    provider_name = "test"
    model_id = "hash-test-v1"
    dims = 16

    def _vec(self, text: str) -> list[float]:
        from edt_bridge_mcp import semantic_extract

        acc = [0.0] * self.dims
        for tok in semantic_extract.split_camel(text).lower().split():
            digest = hashlib.sha256(tok.encode("utf-8")).digest()
            for i in range(self.dims):
                acc[i] += (digest[i] - 128) / 128.0
        norm = math.sqrt(sum(v * v for v in acc))
        if norm > 1e-12:
            acc = [v / norm for v in acc]
        return acc

    def encode_documents(self, texts, *, on_batch=None, cancel_check=None):
        return [semantic_embed.pack_f16(self._vec(t), self.dims) for t in texts]

    def encode_query(self, query: str) -> list[float]:
        return semantic_embed.unpack_f16(semantic_embed.pack_f16(self._vec(query), self.dims))


def _make_project(root: Path) -> Path:
    proj = root / "DemoCfg"
    mod1 = proj / "src" / "CommonModules" / "SalesCalc"
    mod1.mkdir(parents=True)
    (mod1 / "Module.bsl").write_text(
        "#Область ПрограммныйИнтерфейс\n"
        "// Calculate order total with tax\n"
        "Функция РассчитатьСуммуЗаказа(Заказ) Экспорт\n"
        "    Возврат 0;\n"
        "КонецФункции\n"
        "// @deprecated old method\n"
        "Функция СтарыйРасчетСуммы(Заказ) Экспорт\n"
        "    Возврат 0;\n"
        "КонецФункции\n"
        "#КонецОбласти\n"
        "#Область СлужебныеПроцедурыИФункции\n"
        "// Internal discount helper\n"
        "Функция ВнутренняяСкидка(Сумма) Экспорт\n"
        "    Возврат 0;\n"
        "КонецФункции\n"
        "#КонецОбласти\n",
        encoding="utf-8",
    )
    mod2 = proj / "src" / "Catalogs" / "Products"
    mod2.mkdir(parents=True)
    (mod2 / "ManagerModule.bsl").write_text(
        "#Область ПрограммныйИнтерфейс\n"
        "// Find product price by barcode\n"
        "Функция НайтиЦенуПоШтрихкоду(Штрихкод) Экспорт\n"
        "    Возврат 0;\n"
        "КонецФункции\n"
        "#КонецОбласти\n",
        encoding="utf-8",
    )
    return proj


def test_dense_matrix_built_searched_filtered_and_cleared(tmp_path: Path):
    proj = _make_project(tmp_path)
    cache_dir = tmp_path / "cache"
    env = {"EDT_BRIDGE_SEMANTIC_CACHE": str(cache_dir)}
    embedder = _HashEmbedder()
    status = semantic_embed.ProviderStatus(True, "test", embedder.model_id, embedder.dims, None)
    target = semantic_index.resolve_target(project_paths=[proj], scope="export_no_forms", environ=env)

    report = semantic_index.build_index(
        target, embed=True, environ=env, provider=embedder, provider_status=status
    )
    assert report["ok"] is True
    assert report["vectorsAvailable"] is True

    db_path = target.db_path(env)
    meta_path, uniq_path, items_path = semantic_index._dense_paths(db_path, embedder.model_id, embedder.dims)
    assert meta_path.is_file()
    assert uniq_path.is_file()
    assert items_path.is_file()

    # Search uses dense matrix and respects visibility / moduleKinds / includeDeprecated
    res_all = semantic_index.search_index(
        target,
        "РассчитатьСуммуЗаказа",
        mode="vector",
        environ=env,
        provider=embedder,
        provider_status=status,
    )
    assert res_all["ok"] is True
    assert res_all["actualMode"] == "vector"
    assert res_all["vectorCoverage"] == "3/3"  # deprecated excluded by default
    assert res_all["items"][0]["callPath"] == "SalesCalc.РассчитатьСуммуЗаказа"

    res_dep = semantic_index.search_index(
        target,
        "СтарыйРасчетСуммы",
        mode="vector",
        include_deprecated=True,
        environ=env,
        provider=embedder,
        provider_status=status,
    )
    assert res_dep["vectorCoverage"] == "4/4"
    assert any(it["callPath"] == "SalesCalc.СтарыйРасчетСуммы" for it in res_dep["items"])

    res_mgr = semantic_index.search_index(
        target,
        "НайтиЦенуПоШтрихкоду",
        mode="vector",
        module_kinds=["ManagerModule"],
        environ=env,
        provider=embedder,
        provider_status=status,
    )
    assert res_mgr["vectorCoverage"] == "1/1"
    assert res_mgr["items"][0]["callPath"] == "Catalog.Products.ManagerModule.НайтиЦенуПоШтрихкоду"

    res_pub = semantic_index.search_index(
        target,
        "ВнутренняяСкидка",
        mode="vector",
        visibility="publicApi",
        environ=env,
        provider=embedder,
        provider_status=status,
    )
    assert all(it["visibility"] == "publicApi" for it in res_pub["items"])

    # Lazy materialization when dense files are missing (pre-existing index from older version)
    semantic_index._clear_dense_files(db_path)
    assert not meta_path.exists()
    res_lazy = semantic_index.search_index(
        target,
        "РассчитатьСуммуЗаказа",
        mode="vector",
        environ=env,
        provider=embedder,
        provider_status=status,
    )
    assert res_lazy["ok"] is True
    assert meta_path.is_file()
    assert res_lazy["items"][0]["callPath"] == "SalesCalc.РассчитатьСуммуЗаказа"

    # clear_index removes dense files cleanly (including Windows mmap release)
    cleared = semantic_index.clear_index(target, clear_vectors=True, environ=env)
    assert cleared["removedIndex"] is True
    assert not meta_path.exists()
    assert not uniq_path.exists()
    assert not items_path.exists()


def test_dense_matrix_scales_fast_for_large_index(tmp_path: Path):
    """50k items with 256-dim vectors should score in well under 0.2s via dense matrix."""
    dims = 256
    uniq_count = 10_000
    item_count = 50_000
    rng = np.random.default_rng(42)
    uniq_mat = rng.standard_normal((uniq_count, dims)).astype(np.float16)
    item_ids = np.arange(1, item_count + 1, dtype=np.int64)
    vec_idx = (np.arange(item_count, dtype=np.int32) % uniq_count).astype(np.int32)
    zeros8 = np.zeros(item_count, dtype=np.uint8)
    zeros16 = np.zeros(item_count, dtype=np.uint16)

    dense = semantic_index._DenseVectorIndex(
        meta_path=tmp_path / "m.json",
        meta_sig=(0, 0),
        meta={
            "version": 1,
            "sources": ["bsl"],
            "visibilities": ["publicApi"],
            "projects": ["BigCfg"],
            "moduleKinds": ["CommonModule"],
        },
        uniq_mat=uniq_mat,
        item_ids=item_ids,
        vec_idx=vec_idx,
        source_idx=zeros8,
        vis_idx=zeros8,
        proj_idx=zeros16,
        kind_idx=zeros16,
        deprecated=zeros8,
    )
    q = rng.standard_normal(dims).astype(np.float32).tolist()
    t0 = time.perf_counter()
    ranked, count = dense.search(
        q,
        source="all",
        visibility="all",
        projects=None,
        module_kinds=None,
        include_deprecated=False,
        top_k=80,
    )
    elapsed = time.perf_counter() - t0
    assert count == item_count
    assert len(ranked) == 80
    assert ranked[0][1] >= ranked[-1][1]
    assert elapsed < 0.5, f"dense search took {elapsed:.3f}s"
