"""Embedding providers and shared content-hash vector cache for offline semantic search.

Two providers are supported without adding mandatory dependencies to edt-bridge-mcp:
- OpenAI-compatible HTTP /embeddings endpoint (stdlib urllib, configured via
  EDT_BRIDGE_SEMANTIC_API_URL);
- local ONNX int8 model (USER2-1C-code, 256 Matryoshka dims, float16 vectors) when the
  optional `edt-bridge-mcp[semantic]` dependencies and model files are present.

When neither provider is available, search degrades cleanly to SQLite FTS5 BM25.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import struct
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import queue
from typing import Callable, Iterable, Sequence

ENV_CACHE = "EDT_BRIDGE_SEMANTIC_CACHE"
ENV_MODEL_DIR = "EDT_BRIDGE_SEMANTIC_MODEL_DIR"
ENV_MODEL_URL = "EDT_BRIDGE_SEMANTIC_MODEL_URL"
ENV_API_URL = "EDT_BRIDGE_SEMANTIC_API_URL"
ENV_API_KEY = "EDT_BRIDGE_SEMANTIC_API_KEY"
ENV_API_MODEL = "EDT_BRIDGE_SEMANTIC_MODEL"

DEFAULT_DIMS = 256
# Tuned for BSL code chunks (matches scripts/export-semantic-model.py and existing VectorCache entries;
# documentation corpora in edt-bridge-plugin intentionally override max_len=256 when indexing prose).
DEFAULT_MAX_LEN = 128
DEFAULT_ONNX_MODEL_ID = "user2-1c-code-int8"
DEFAULT_API_MODEL = "user2-1c-code"
DOC_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "

MODEL_RELEASE_BASE = (
    "https://github.com/keyfire/edt-bridge/releases/download/"
    "semantic-model-user2-1c-code-int8-v1"
)
MODEL_FILES: dict[str, str] = {
    "model-int8.onnx": "31f8f821f692627d72523c883542bc82c04235f99a625ca3cff76362f332cb13",
    "tokenizer.json": "80d0433a2cfc55a4561b0e98b6f822decc48c9d457db498837223f9385ef3aff",
    "tokenizer_config.json": "32ec27720c82ffd7390633b9c5264bbe1ee16b548f5fa277f12f7d35cb92bd55",
    "export_manifest.json": "8f933bbac4edaf831bc764c4eceefe38b08cf1b033d2e771c5f8f279cbe39eef",
    "LICENSE": "c71283eb3591ac8bd0573b880e5d385a277d7d0a9be8e1c8bcb5063696ca3c4b",
}


def cache_root(environ=os.environ) -> Path:
    """Root directory holding indexes, the shared vector cache and downloaded models."""
    explicit = (environ.get(ENV_CACHE) or "").strip()
    if explicit:
        return Path(explicit).expanduser()
    base = environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "edt-bridge" / "semantic"


def default_model_dir(environ=os.environ) -> Path:
    """Directory where the local ONNX model is expected."""
    explicit = (environ.get(ENV_MODEL_DIR) or "").strip()
    if explicit:
        return Path(explicit).expanduser()
    return cache_root(environ) / "models" / DEFAULT_ONNX_MODEL_ID


def pack_f16(vector: Sequence[float], dims: int = DEFAULT_DIMS) -> bytes:
    """Truncate/normalize a float vector to `dims` and pack as little-endian float16 bytes."""
    clipped = [float(v) for v in vector[:dims]]
    norm = math.sqrt(sum(v * v for v in clipped))
    if norm > 1e-12:
        clipped = [v / norm for v in clipped]
    return struct.pack(f"<{len(clipped)}e", *clipped)


def unpack_f16(blob: bytes) -> list[float]:
    """Unpack little-endian float16 bytes into Python floats."""
    count = len(blob) // 2
    return list(struct.unpack(f"<{count}e", blob))


def dot_score_matrix(query_vec: Sequence[float], blobs: Sequence[bytes]) -> list[float]:
    """Compute dot products between a normalized query vector and float16 blobs.

    Uses numpy when installed for ~1 ms vectorized scoring, falling back to stdlib struct.
    """
    if not blobs:
        return []
    try:
        import numpy as np

        dims = len(query_vec)
        raw = b"".join(blobs)
        mat = np.frombuffer(raw, dtype=np.float16).reshape(len(blobs), dims).astype(np.float32)
        q = np.asarray(query_vec, dtype=np.float32)
        return (mat @ q).tolist()
    except ImportError:
        scores: list[float] = []
        for blob in blobs:
            vec = unpack_f16(blob)
            scores.append(sum(a * b for a, b in zip(query_vec, vec)))
        return scores


class VectorCache:
    """Machine-wide SQLite cache mapping (model_id, dims, content_hash) -> float16 bytes."""

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), timeout=30.0)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS vectors (
                model_id TEXT NOT NULL,
                dims INTEGER NOT NULL,
                content_hash TEXT NOT NULL,
                vec BLOB NOT NULL,
                PRIMARY KEY (model_id, dims, content_hash)
            )
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "VectorCache":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def get_many(self, model_id: str, dims: int, hashes: Sequence[str]) -> dict[str, bytes]:
        """Fetch cached vectors for the requested content hashes in chunked SQL queries."""
        found: dict[str, bytes] = {}
        unique = list(dict.fromkeys(hashes))
        chunk = 500
        for start in range(0, len(unique), chunk):
            part = unique[start : start + chunk]
            placeholders = ",".join("?" for _ in part)
            rows = self._conn.execute(
                f"SELECT content_hash, vec FROM vectors "
                f"WHERE model_id = ? AND dims = ? AND content_hash IN ({placeholders})",
                [model_id, dims, *part],
            ).fetchall()
            for h, blob in rows:
                found[h] = blob
        return found

    def put_many(self, model_id: str, dims: int, pairs: Iterable[tuple[str, bytes]]) -> int:
        """Persist new vectors and commit immediately (checkpoint)."""
        rows = [(model_id, dims, h, sqlite3.Binary(blob)) for h, blob in pairs]
        if not rows:
            return 0
        self._conn.executemany(
            "INSERT OR REPLACE INTO vectors (model_id, dims, content_hash, vec) VALUES (?, ?, ?, ?)",
            rows,
        )
        self._conn.commit()
        return len(rows)

    def count(self, model_id: str | None = None, dims: int | None = None) -> int:
        if model_id is not None and dims is not None:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM vectors WHERE model_id = ? AND dims = ?",
                (model_id, dims),
            ).fetchone()
        else:
            row = self._conn.execute("SELECT COUNT(*) FROM vectors").fetchone()
        return int(row[0]) if row else 0


class Embedder:
    """Common interface for embedding providers."""

    provider_name: str = "none"
    model_id: str = ""
    dims: int = DEFAULT_DIMS

    def encode_documents(
        self,
        texts: Sequence[str],
        *,
        on_batch: Callable[[int, int], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> list[bytes]:
        raise NotImplementedError

    def encode_query(self, query: str) -> list[float]:
        raise NotImplementedError


class HttpEmbedder(Embedder):
    """OpenAI-compatible /embeddings client using Python stdlib urllib."""

    provider_name = "http"

    def __init__(
        self,
        api_url: str,
        *,
        model: str = DEFAULT_API_MODEL,
        api_key: str = "",
        dims: int = DEFAULT_DIMS,
        timeout: float = 60.0,
        batch_size: int = 32,
    ):
        base = api_url.rstrip("/")
        self.endpoint = base if base.endswith("/embeddings") else f"{base}/embeddings"
        self.model_id = model
        self._api_key = api_key
        self.dims = dims
        self.timeout = timeout
        self.batch_size = max(1, batch_size)

    def _request(self, inputs: Sequence[str]) -> list[list[float]]:
        payload = json.dumps({"model": self.model_id, "input": list(inputs)}).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        req = urllib.request.Request(self.endpoint, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"embeddings API returned HTTP {exc.code}: {detail}") from None
        except urllib.error.URLError as exc:
            raise RuntimeError(f"embeddings API unreachable: {exc.reason}") from None
        items = data.get("data")
        if not isinstance(items, list) or len(items) != len(inputs):
            raise RuntimeError("embeddings API returned unexpected response shape")
        ordered = sorted(items, key=lambda entry: int(entry.get("index", 0)))
        return [entry["embedding"] for entry in ordered]

    def encode_documents(
        self,
        texts: Sequence[str],
        *,
        on_batch: Callable[[int, int], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> list[bytes]:
        out: list[bytes] = []
        total = len(texts)
        for start in range(0, total, self.batch_size):
            if cancel_check and cancel_check():
                break
            chunk = [DOC_PREFIX + t for t in texts[start : start + self.batch_size]]
            vecs = self._request(chunk)
            out.extend(pack_f16(v, self.dims) for v in vecs)
            if on_batch:
                on_batch(len(out), total)
        return out

    def encode_query(self, query: str) -> list[float]:
        vec = self._request([QUERY_PREFIX + query])[0]
        return unpack_f16(pack_f16(vec, self.dims))


class OnnxEmbedder(Embedder):
    """Local int8 ONNX embedder (USER2-1C-code) tuned for hybrid multi-core CPUs."""

    provider_name = "onnx"

    def __init__(
        self,
        model_dir: Path,
        *,
        model_id: str = DEFAULT_ONNX_MODEL_ID,
        dims: int = DEFAULT_DIMS,
        max_len: int = DEFAULT_MAX_LEN,
        workers: int | None = None,
        batch_size: int = 8,
    ):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.model_dir = model_dir
        self.model_path = model_dir / "model-int8.onnx"
        self.model_id = model_id
        self.dims = dims
        self.max_len = max_len
        self.batch_size = max(1, batch_size)
        cpus = os.cpu_count() or 4
        self.workers = workers or min(4, max(1, cpus // 2))
        self._intra_threads = max(1, min(4, cpus // self.workers))
        self._ort = ort
        self._tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self._tokenizer.enable_truncation(max_length=max_len)
        self._tokenizer.no_padding()
        self._session_pool: queue.LifoQueue = queue.LifoQueue()
        probe = self._create_session()
        self._input_names = [inp.name for inp in probe.get_inputs()]
        self._output_name = probe.get_outputs()[0].name
        self._session_pool.put(probe)

    def _create_session(self):
        opts = self._ort.SessionOptions()
        opts.intra_op_num_threads = self._intra_threads
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = self._ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        return self._ort.InferenceSession(
            str(self.model_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )

    @contextmanager
    def _borrow_session(self):
        try:
            sess = self._session_pool.get_nowait()
        except queue.Empty:
            sess = self._create_session()
        try:
            yield sess
        finally:
            self._session_pool.put(sess)

    def _run_batch(self, batch_encs):
        import numpy as np

        max_l = max(len(e.ids) for e in batch_encs)
        ids = np.zeros((len(batch_encs), max_l), dtype=np.int64)
        mask = np.zeros((len(batch_encs), max_l), dtype=np.int64)
        for row_i, enc in enumerate(batch_encs):
            length = len(enc.ids)
            ids[row_i, :length] = enc.ids
            mask[row_i, :length] = enc.attention_mask
        feeds = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self._input_names:
            feeds["token_type_ids"] = np.zeros_like(ids, dtype=np.int64)
        with self._borrow_session() as sess:
            hidden = sess.run([self._output_name], feeds)[0]
        weight = mask[:, :, None].astype(np.float32)
        pooled = (hidden * weight).sum(axis=1) / np.clip(weight.sum(axis=1), 1e-9, None)
        pooled = pooled[:, : self.dims]
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        return (pooled / np.clip(norms, 1e-12, None)).astype(np.float16)

    def encode_documents(
        self,
        texts: Sequence[str],
        *,
        on_batch: Callable[[int, int], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> list[bytes]:
        if not texts:
            return []
        encs = self._tokenizer.encode_batch([DOC_PREFIX + t for t in texts])
        total = len(encs)
        if total <= self.batch_size:
            mat = self._run_batch(encs)
            out = [mat[i].tobytes() for i in range(total)]
            if on_batch:
                on_batch(total, total)
            return out

        order = sorted(range(total), key=lambda i: len(encs[i].ids))
        batches = [order[s : s + self.batch_size] for s in range(0, total, self.batch_size)]
        results: list[bytes | None] = [None] * total
        done = 0

        def worker(idxs: list[int]):
            if cancel_check and cancel_check():
                return idxs, None
            return idxs, self._run_batch([encs[i] for i in idxs])

        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            for idxs, mat in pool.map(worker, batches):
                if mat is None:
                    break
                for row_i, orig_i in enumerate(idxs):
                    results[orig_i] = mat[row_i].tobytes()
                done += len(idxs)
                if on_batch:
                    on_batch(done, total)
        return [b for b in results if b is not None]

    def encode_query(self, query: str) -> list[float]:
        enc = self._tokenizer.encode(QUERY_PREFIX + query)
        vec = self._run_batch([enc])[0]
        return [float(x) for x in vec]


@dataclass(frozen=True)
class ProviderStatus:
    """What embedding provider is configured and why vectors are or are not available."""

    available: bool
    provider: str
    model_id: str
    dims: int
    reason: str | None = None


_ONNX_CACHE_LOCK = threading.Lock()
_ONNX_INSTANCES: dict[tuple[str, int], OnnxEmbedder] = {}


def _onnx_packages_available() -> tuple[bool, str | None]:
    missing = []
    for mod in ("onnxruntime", "tokenizers", "numpy"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        return False, f"optional packages not installed: {', '.join(missing)} (install edt-bridge-mcp[semantic])"
    return True, None


def inspect_provider(environ=os.environ) -> ProviderStatus:
    """Check embedding provider availability without loading ONNX Runtime sessions or downloading files."""
    api_url = (environ.get(ENV_API_URL) or "").strip()
    if api_url:
        model = (environ.get(ENV_API_MODEL) or "").strip() or DEFAULT_API_MODEL
        return ProviderStatus(True, "http", model, DEFAULT_DIMS, None)

    model_dir = default_model_dir(environ)
    model_file = model_dir / "model-int8.onnx"
    tok_file = model_dir / "tokenizer.json"
    if not (model_file.is_file() and tok_file.is_file()):
        return ProviderStatus(
            False,
            "none",
            DEFAULT_ONNX_MODEL_ID,
            DEFAULT_DIMS,
            f"local model not found in {model_dir}; run 'edt-bridge-mcp semantic download-model' "
            f"or set {ENV_API_URL} / {ENV_MODEL_DIR}",
        )

    pkgs_ok, pkgs_reason = _onnx_packages_available()
    if not pkgs_ok:
        return ProviderStatus(False, "none", DEFAULT_ONNX_MODEL_ID, DEFAULT_DIMS, pkgs_reason)

    return ProviderStatus(True, "onnx", DEFAULT_ONNX_MODEL_ID, DEFAULT_DIMS, None)


def resolve_provider(environ=os.environ) -> tuple[Embedder | None, ProviderStatus]:
    """Select an embedding provider from environment and local cache without downloading anything."""
    status = inspect_provider(environ)
    if not status.available:
        return None, status
    if status.provider == "http":
        api_url = (environ.get(ENV_API_URL) or "").strip()
        api_key = (environ.get(ENV_API_KEY) or "").strip()
        embedder = HttpEmbedder(api_url, model=status.model_id, api_key=api_key, dims=status.dims)
        return embedder, status

    model_dir = default_model_dir(environ)
    key = (str(model_dir.resolve()), DEFAULT_DIMS)
    with _ONNX_CACHE_LOCK:
        inst = _ONNX_INSTANCES.get(key)
        if inst is None:
            inst = OnnxEmbedder(model_dir, dims=DEFAULT_DIMS)
            _ONNX_INSTANCES[key] = inst
    return inst, ProviderStatus(True, "onnx", inst.model_id, inst.dims, None)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_default_model(
    target_dir: Path | None = None,
    *,
    environ=os.environ,
    base_url: str | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict:
    """Explicitly download and SHA-256 verify the pinned USER2-1C-code int8 ONNX model."""
    effective_base = (base_url or environ.get(ENV_MODEL_URL) or MODEL_RELEASE_BASE).strip()
    dest = (target_dir or default_model_dir(environ)).expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    downloaded: list[str] = []
    skipped: list[str] = []
    for filename, expected_sha in MODEL_FILES.items():
        final_path = dest / filename
        if final_path.is_file() and _sha256_file(final_path) == expected_sha:
            skipped.append(filename)
            if progress:
                progress(f"ok (cached): {filename}")
            continue
        url = f"{effective_base.rstrip('/')}/{filename}"
        tmp_path = dest / f"{filename}.part"
        if progress:
            progress(f"downloading {filename}...")
        req = urllib.request.Request(url, headers={"User-Agent": "edt-bridge-mcp"})
        try:
            with urllib.request.urlopen(req, timeout=300) as resp, open(tmp_path, "wb") as out:
                digest = hashlib.sha256()
                for chunk in iter(lambda: resp.read(1024 * 1024), b""):
                    out.write(chunk)
                    digest.update(chunk)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise
        actual_sha = digest.hexdigest()
        if actual_sha != expected_sha:
            tmp_path.unlink(missing_ok=True)
            raise RuntimeError(
                f"SHA-256 mismatch for {filename}: expected {expected_sha}, got {actual_sha}"
            )
        os.replace(tmp_path, final_path)
        downloaded.append(filename)
        if progress:
            progress(f"verified: {filename}")
    return {
        "ok": True,
        "modelId": DEFAULT_ONNX_MODEL_ID,
        "modelDir": str(dest),
        "downloaded": downloaded,
        "skipped": skipped,
    }
