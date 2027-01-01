"""SQLite FTS5 index, incremental file refresh and calibrated hybrid RRF search.

Index files live under the semantic cache directory (never inside project trees).
Vectors live in a separate machine-wide content-hash cache (semantic_embed.VectorCache),
so multiple git worktrees or re-indexes reuse embeddings for unchanged methods.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from . import semantic_audit, semantic_embed, semantic_extract

VALID_SCOPES = ("export_no_forms", "export", "all")
VALID_MODES = ("auto", "hybrid", "vector", "keyword")
VALID_SOURCES = ("all", "bsl", "feature", "docs", "metadata")
VALID_VISIBILITIES = ("all", "publicApi", "internalApi", "exported")

_SKIP_DIRS = frozenset((
    ".git", ".hg", ".svn", ".metadata", ".venv", "venv", "node_modules",
    "build", "dist", "target", "__pycache__",
))
_WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9_]+")
_STOPWORDS = frozenset((
    "в", "и", "на", "по", "из", "к", "с", "у", "для", "от", "до", "ли", "что",
    "как", "все", "или", "при", "после", "перед", "через", "не", "без", "под",
    "the", "and", "for", "from", "with", "into", "that", "this", "are", "was",
))

# Calibrated on real 1C configuration + Gherkin benchmark:
# strong dense vector weight, meaningful boost for full-match AND FTS5, gentle OR tie-breaker.
_RRF_K = 40.0
_RRF_W_VEC = 3.0
_RRF_W_FTS_AND = 1.0
_RRF_W_FTS_OR = 0.25
_CANDIDATE_POOL = 80
_DENSE_CACHE_VERSION = 1
_DENSE_DOT_CHUNK = 16384


def _dense_tag(model_id: str, dims: int) -> str:
    return hashlib.sha256(f"{model_id}:{dims}".encode("utf-8")).hexdigest()[:12]


def _dense_paths(db_path: Path, model_id: str, dims: int) -> tuple[Path, Path, Path]:
    tag = _dense_tag(model_id, dims)
    stem = f"{db_path.stem}.vec.{tag}"
    return (
        db_path.parent / f"{stem}.meta.json",
        db_path.parent / f"{stem}.uniq.npy",
        db_path.parent / f"{stem}.items.npz",
    )


def _file_sig(path: Path) -> list[list[int]]:
    sig: list[list[int]] = []
    for suffix in ("", "-wal"):
        p = Path(str(path) + suffix)
        try:
            st = p.stat()
            sig.append([st.st_mtime_ns, st.st_size])
        except OSError:
            sig.append([0, 0])
    return sig


def _db_state_signature(conn: sqlite3.Connection) -> tuple[str, int, int]:
    row = conn.execute("SELECT value FROM meta WHERE key = 'updated_at'").fetchone()
    updated_at = str(row[0]) if row and row[0] is not None else ""
    cnt_row = conn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM items").fetchone()
    return updated_at, int(cnt_row[0]), int(cnt_row[1])


class _DenseVectorIndex:
    """Memory-mapped unique float16 vector matrix aligned with integer-coded item filter arrays."""

    def __init__(
        self,
        *,
        meta_path: Path,
        meta_sig: tuple[int, int],
        meta: dict,
        uniq_mat,
        item_ids,
        vec_idx,
        source_idx,
        vis_idx,
        proj_idx,
        kind_idx,
        deprecated,
    ):
        self.meta_path = meta_path
        self.meta_sig = meta_sig
        self.meta = meta
        self.uniq_mat = uniq_mat
        self.item_ids = item_ids
        self.vec_idx = vec_idx
        self.source_idx = source_idx
        self.vis_idx = vis_idx
        self.proj_idx = proj_idx
        self.kind_idx = kind_idx
        self.deprecated = deprecated
        self.source_map = {v: i for i, v in enumerate(meta.get("sources") or ())}
        self.vis_map = {v: i for i, v in enumerate(meta.get("visibilities") or ())}
        self.proj_map = {v: i for i, v in enumerate(meta.get("projects") or ())}
        self.kind_map = {v: i for i, v in enumerate(meta.get("moduleKinds") or ())}

    def close(self) -> None:
        mmap_obj = getattr(self.uniq_mat, "_mmap", None)
        if mmap_obj is not None:
            try:
                mmap_obj.close()
            except Exception:
                pass
        self.uniq_mat = None

    def matches_state(self, db_updated_at: str, total_items: int, max_item_id: int, vcache_sig: list[list[int]]) -> bool:
        m = self.meta
        if (
            m.get("version") != _DENSE_CACHE_VERSION
            or m.get("dbUpdatedAt") != db_updated_at
            or int(m.get("totalItems", -1)) != total_items
            or int(m.get("maxItemId", -1)) != max_item_id
        ):
            return False
        if int(m.get("embeddedItems", 0)) < total_items:
            return m.get("vcacheSig") == vcache_sig
        return True

    def search(
        self,
        query_vec: Sequence[float],
        *,
        source: str,
        visibility: str,
        projects: Sequence[str] | None,
        module_kinds: Sequence[str] | None,
        include_deprecated: bool,
        top_k: int = _CANDIDATE_POOL,
    ) -> tuple[list[tuple[int, float]], int]:
        import numpy as np

        n = len(self.item_ids)
        if n == 0 or self.uniq_mat is None:
            return [], 0

        mask: object = None

        def _and(cond):
            nonlocal mask
            mask = cond if mask is None else (mask & cond)

        if source != "all":
            code = self.source_map.get(source)
            if code is None:
                return [], 0
            _and(self.source_idx == code)

        if visibility == "publicApi":
            code = self.vis_map.get("publicApi")
            if code is None:
                return [], 0
            _and(self.vis_idx == code)
        elif visibility == "internalApi":
            codes = [self.vis_map[v] for v in ("publicApi", "internalApi") if v in self.vis_map]
            if not codes:
                return [], 0
            _and(np.isin(self.vis_idx, codes))
        elif visibility == "exported":
            priv = self.vis_map.get("private")
            if priv is not None:
                _and(self.vis_idx != priv)

        if projects:
            codes = [self.proj_map[p] for p in projects if p in self.proj_map]
            if not codes:
                return [], 0
            _and(np.isin(self.proj_idx, codes))

        if module_kinds:
            codes = [self.kind_map[k] for k in module_kinds if k in self.kind_map]
            if not codes:
                return [], 0
            _and(np.isin(self.kind_idx, codes))

        if not include_deprecated:
            _and(self.deprecated == 0)

        if mask is None:
            sel_item_ids = self.item_ids
            sel_vec_idx = self.vec_idx
            cand_embedded = n
        else:
            sel_item_ids = self.item_ids[mask]
            sel_vec_idx = self.vec_idx[mask]
            cand_embedded = len(sel_item_ids)

        if cand_embedded == 0:
            return [], 0

        q = np.asarray(query_vec, dtype=np.float32)
        u_count = self.uniq_mat.shape[0]
        if cand_embedded < u_count // 4:
            active_u, inv = np.unique(sel_vec_idx, return_inverse=True)
            active_scores = _dot_chunked_rows(self.uniq_mat, active_u, q)
            item_scores = active_scores[inv]
        else:
            uniq_scores = _dot_chunked(self.uniq_mat, q)
            item_scores = uniq_scores[sel_vec_idx]

        k = min(top_k, cand_embedded)
        if cand_embedded <= k:
            order = np.argsort(-item_scores, kind="mergesort")
        else:
            part = np.argpartition(-item_scores, k - 1)[:k]
            order = part[np.argsort(-item_scores[part], kind="mergesort")]

        ranked = [(int(sel_item_ids[idx]), float(item_scores[idx])) for idx in order]
        return ranked, cand_embedded


def _dot_chunked(mat, q):
    import numpy as np

    rows = mat.shape[0]
    out = np.empty(rows, dtype=np.float32)
    for start in range(0, rows, _DENSE_DOT_CHUNK):
        end = min(start + _DENSE_DOT_CHUNK, rows)
        out[start:end] = mat[start:end].astype(np.float32) @ q
    return out


def _dot_chunked_rows(mat, row_indices, q):
    import numpy as np

    count = len(row_indices)
    out = np.empty(count, dtype=np.float32)
    for start in range(0, count, _DENSE_DOT_CHUNK):
        end = min(start + _DENSE_DOT_CHUNK, count)
        out[start:end] = mat[row_indices[start:end]].astype(np.float32) @ q
    return out


_DENSE_CACHE_LOCK = threading.Lock()
_DENSE_CACHE: dict[tuple[str, str, int], _DenseVectorIndex] = {}


def _evict_dense_cache(db_path: Path) -> None:
    prefix = str(db_path.resolve())
    with _DENSE_CACHE_LOCK:
        for key in list(_DENSE_CACHE.keys()):
            if key[0] == prefix:
                entry = _DENSE_CACHE.pop(key)
                entry.close()


def _clear_dense_files(db_path: Path) -> None:
    _evict_dense_cache(db_path)
    if not db_path.parent.is_dir():
        return
    for p in db_path.parent.glob(f"{db_path.stem}.vec.*"):
        try:
            p.unlink()
        except OSError:
            pass


def _load_dense_index(
    db_path: Path,
    model_id: str,
    dims: int,
    db_updated_at: str,
    total_items: int,
    max_item_id: int,
    vcache_sig: list[list[int]],
) -> _DenseVectorIndex | None:
    try:
        import numpy as np
    except ImportError:
        return None

    meta_path, uniq_path, items_path = _dense_paths(db_path, model_id, dims)
    if not (meta_path.is_file() and uniq_path.is_file() and items_path.is_file()):
        return None
    try:
        st = meta_path.stat()
    except OSError:
        return None
    meta_sig = (st.st_mtime_ns, st.st_size)
    cache_key = (str(db_path.resolve()), model_id, dims)

    with _DENSE_CACHE_LOCK:
        cached = _DENSE_CACHE.get(cache_key)
        if cached is not None and cached.meta_sig == meta_sig:
            if cached.matches_state(db_updated_at, total_items, max_item_id, vcache_sig):
                return cached
            cached.close()
            _DENSE_CACHE.pop(cache_key, None)

    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(meta, dict):
        return None
    if (
        meta.get("version") != _DENSE_CACHE_VERSION
        or meta.get("modelId") != model_id
        or int(meta.get("dims", -1)) != dims
        or meta.get("dbUpdatedAt") != db_updated_at
        or int(meta.get("totalItems", -1)) != total_items
        or int(meta.get("maxItemId", -1)) != max_item_id
    ):
        return None
    if int(meta.get("embeddedItems", 0)) < total_items and meta.get("vcacheSig") != vcache_sig:
        return None

    try:
        uniq_mat = np.load(str(uniq_path), mmap_mode="r")
        if uniq_mat.ndim != 2 or uniq_mat.shape[1] != dims:
            return None
        with np.load(str(items_path)) as npz:
            item_ids = npz["item_ids"]
            vec_idx = npz["vec_idx"]
            source_idx = npz["source_idx"]
            vis_idx = npz["vis_idx"]
            proj_idx = npz["proj_idx"]
            kind_idx = npz["kind_idx"]
            deprecated = npz["deprecated"]
    except (OSError, ValueError, KeyError):
        return None

    loaded = _DenseVectorIndex(
        meta_path=meta_path,
        meta_sig=meta_sig,
        meta=meta,
        uniq_mat=uniq_mat,
        item_ids=item_ids,
        vec_idx=vec_idx,
        source_idx=source_idx,
        vis_idx=vis_idx,
        proj_idx=proj_idx,
        kind_idx=kind_idx,
        deprecated=deprecated,
    )
    with _DENSE_CACHE_LOCK:
        old = _DENSE_CACHE.get(cache_key)
        if old is not None:
            old.close()
        _DENSE_CACHE[cache_key] = loaded
    return loaded


def _materialize_dense_vectors(
    conn: sqlite3.Connection,
    db_path: Path,
    model_id: str,
    dims: int,
    *,
    environ=os.environ,
    force: bool = False,
    on_stage: Callable[[str], None] | None = None,
) -> _DenseVectorIndex | None:
    """Build or load the memory-mapped dense float16 vector matrix next to index.sqlite."""
    try:
        import numpy as np
    except ImportError:
        return None

    vcache_path = _vector_cache_path(environ)
    if not vcache_path.is_file():
        return None

    db_updated_at, total_items, max_item_id = _db_state_signature(conn)
    if total_items == 0:
        return None
    vcache_sig = _file_sig(vcache_path)

    if not force:
        existing = _load_dense_index(
            db_path, model_id, dims, db_updated_at, total_items, max_item_id, vcache_sig
        )
        if existing is not None:
            return existing

    if on_stage:
        on_stage("materializing_dense_vectors")

    rows = conn.execute(
        "SELECT id, content_hash, source, visibility, project, module_kind, deprecated "
        "FROM items ORDER BY id"
    ).fetchall()
    if not rows:
        return None

    unique_hashes = list(dict.fromkeys(r[1] for r in rows))
    with semantic_embed.VectorCache(vcache_path) as vcache:
        cached = vcache.get_many(model_id, dims, unique_hashes)
    if not cached:
        return None

    expected_bytes = dims * 2
    hash_to_u: dict[str, int] = {}
    uniq_blobs: list[bytes] = []
    for h, blob in cached.items():
        if len(blob) == expected_bytes:
            hash_to_u[h] = len(uniq_blobs)
            uniq_blobs.append(blob)
    if not uniq_blobs:
        return None

    sources: list[str] = []
    source_map: dict[str, int] = {}
    visibilities: list[str] = []
    vis_map: dict[str, int] = {}
    projects: list[str] = []
    proj_map: dict[str, int] = {}
    kinds: list[str] = []
    kind_map: dict[str, int] = {}

    def _code(val: str, items_list: list[str], mapping: dict[str, int]) -> int:
        idx = mapping.get(val)
        if idx is None:
            idx = len(items_list)
            items_list.append(val)
            mapping[val] = idx
        return idx

    item_ids_list: list[int] = []
    vec_idx_list: list[int] = []
    source_idx_list: list[int] = []
    vis_idx_list: list[int] = []
    proj_idx_list: list[int] = []
    kind_idx_list: list[int] = []
    deprecated_list: list[int] = []

    for item_id, chash, src, vis, proj, mkind, dep in rows:
        u = hash_to_u.get(chash)
        if u is None:
            continue
        item_ids_list.append(int(item_id))
        vec_idx_list.append(u)
        source_idx_list.append(_code(str(src), sources, source_map))
        vis_idx_list.append(_code(str(vis), visibilities, vis_map))
        proj_idx_list.append(_code(str(proj), projects, proj_map))
        kind_idx_list.append(_code(str(mkind), kinds, kind_map))
        deprecated_list.append(1 if dep else 0)

    if not item_ids_list:
        return None

    uniq_mat = np.frombuffer(b"".join(uniq_blobs), dtype=np.float16).reshape(len(uniq_blobs), dims)
    meta = {
        "version": _DENSE_CACHE_VERSION,
        "modelId": model_id,
        "dims": dims,
        "dbUpdatedAt": db_updated_at,
        "totalItems": total_items,
        "maxItemId": max_item_id,
        "embeddedItems": len(item_ids_list),
        "uniqueVectors": len(uniq_blobs),
        "vcacheSig": vcache_sig,
        "sources": sources,
        "visibilities": visibilities,
        "projects": projects,
        "moduleKinds": kinds,
    }

    meta_path, uniq_path, items_path = _dense_paths(db_path, model_id, dims)
    cache_key = (str(db_path.resolve()), model_id, dims)
    with _DENSE_CACHE_LOCK:
        old = _DENSE_CACHE.pop(cache_key, None)
        if old is not None:
            old.close()

    pid = os.getpid()
    tid = threading.get_ident()
    uniq_tmp = uniq_path.with_name(f"{uniq_path.name}.{pid}.{tid}.tmp")
    items_tmp = items_path.with_name(f"{items_path.name}.{pid}.{tid}.tmp")
    meta_tmp = meta_path.with_name(f"{meta_path.name}.{pid}.{tid}.tmp")
    try:
        with open(uniq_tmp, "wb") as fh:
            np.save(fh, uniq_mat)
        with open(items_tmp, "wb") as fh:
            np.savez(
                fh,
                item_ids=np.asarray(item_ids_list, dtype=np.int64),
                vec_idx=np.asarray(vec_idx_list, dtype=np.int32),
                source_idx=np.asarray(source_idx_list, dtype=np.uint8),
                vis_idx=np.asarray(vis_idx_list, dtype=np.uint8),
                proj_idx=np.asarray(proj_idx_list, dtype=np.uint16),
                kind_idx=np.asarray(kind_idx_list, dtype=np.uint16),
                deprecated=np.asarray(deprecated_list, dtype=np.uint8),
            )
        meta_tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8", newline="")
        os.replace(uniq_tmp, uniq_path)
        os.replace(items_tmp, items_path)
        os.replace(meta_tmp, meta_path)
    except OSError:
        for tmp in (uniq_tmp, items_tmp, meta_tmp):
            tmp.unlink(missing_ok=True)
        return None

    return _load_dense_index(
        db_path, model_id, dims, db_updated_at, total_items, max_item_id, vcache_sig
    )


@dataclass(frozen=True)
class IndexTarget:
    """Resolved directories that form one semantic search index."""

    project_paths: tuple[Path, ...]
    feature_paths: tuple[Path, ...] = ()
    doc_paths: tuple[Path, ...] = ()
    scope: str = "export_no_forms"

    @property
    def key(self) -> str:
        payload = "\n".join([
            f"scope={self.scope}",
            *(f"bsl={p.resolve()}" for p in self.project_paths),
            *(f"feature={p.resolve()}" for p in self.feature_paths),
            *(f"docs={p.resolve()}" for p in self.doc_paths),
        ])
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]

    def db_path(self, environ=os.environ) -> Path:
        return semantic_embed.cache_root(environ) / "indexes" / f"{self.key}.sqlite"


def discover_workspace_projects(workspace: str | Path) -> list[Path]:
    """Find EDT project directories inside an Eclipse workspace directory."""
    ws = Path(workspace).expanduser()
    if not ws.is_dir():
        return []
    found: list[Path] = []
    for child in sorted(ws.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if (child / "src").is_dir() or (child / ".project").is_file():
            found.append(child)
    return found


def resolve_target(
    *,
    project_paths: Sequence[str | Path] | None = None,
    feature_paths: Sequence[str | Path] | None = None,
    doc_paths: Sequence[str | Path] | None = None,
    scope: str = "export_no_forms",
    environ=os.environ,
) -> IndexTarget:
    """Validate and normalize paths for indexing or searching."""
    if scope not in VALID_SCOPES:
        raise ValueError(f"invalid scope '{scope}'; expected one of: {', '.join(VALID_SCOPES)}")

    projects = [Path(p).expanduser().resolve() for p in (project_paths or ()) if str(p).strip()]
    features = [Path(p).expanduser().resolve() for p in (feature_paths or ()) if str(p).strip()]
    docs = [Path(p).expanduser().resolve() for p in (doc_paths or ()) if str(p).strip()]

    if not projects and not features and not docs:
        ws = (environ.get("EDT_BRIDGE_WORKSPACE") or "").strip()
        if ws:
            projects = [p.resolve() for p in discover_workspace_projects(ws)]

    if not projects and not features and not docs:
        raise ValueError(
            "no projectPaths, featurePaths or docPaths provided and EDT_BRIDGE_WORKSPACE has no projects; "
            "pass projectPaths (e.g. [\"/path/to/MyConfig\"])"
        )

    for label, group in (("projectPaths", projects), ("featurePaths", features), ("docPaths", docs)):
        for folder in group:
            if not folder.is_dir():
                raise ValueError(f"{label} directory does not exist: {folder}")

    return IndexTarget(
        project_paths=tuple(projects),
        feature_paths=tuple(features),
        doc_paths=tuple(docs),
        scope=scope,
    )


def _init_db(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS files (
            file_key TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            project TEXT NOT NULL,
            mtime_ns INTEGER NOT NULL,
            size INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_key TEXT NOT NULL,
            source TEXT NOT NULL,
            project TEXT NOT NULL,
            path TEXT NOT NULL,
            line INTEGER NOT NULL,
            call_path TEXT NOT NULL,
            owner_fqn TEXT NOT NULL,
            module_kind TEXT NOT NULL,
            name TEXT NOT NULL,
            name_tokens TEXT NOT NULL,
            signature TEXT NOT NULL,
            directive TEXT NOT NULL,
            visibility TEXT NOT NULL,
            deprecated INTEGER NOT NULL,
            doc TEXT NOT NULL,
            first_doc TEXT NOT NULL,
            embed_text TEXT NOT NULL,
            content_hash TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
            call_path,
            name_tokens,
            signature,
            doc,
            content='items',
            content_rowid='id',
            tokenize='unicode61 remove_diacritics 0'
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_items_file ON items(file_key)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_items_filter ON items(source, visibility, module_kind, deprecated)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_items_hash ON items(content_hash)")
    conn.commit()


def _walk_files(root: Path, suffix: str) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for fname in filenames:
            if fname.lower().endswith(suffix):
                found.append(Path(dirpath) / fname)
    found.sort()
    return found


def _scan_sources(
    target: IndexTarget,
    *,
    include_audit: bool = False,
) -> list[tuple[str, str, str, Path, Path]]:
    """Collect (file_key, source, project, root, file_path) for every configured directory."""
    entries: list[tuple[str, str, str, Path, Path]] = []
    for root in target.project_paths:
        project = root.name
        for fpath in _walk_files(root, ".bsl"):
            rel = fpath.relative_to(root).as_posix()
            entries.append((f"bsl|{root}|{rel}", "bsl", project, root, fpath))
        if include_audit:
            for fpath in _walk_files(root, ".mdo"):
                rel = fpath.relative_to(root).as_posix()
                entries.append((f"mdo|{root}|{rel}", "mdo", project, root, fpath))
            for fpath in _walk_files(root, ".form"):
                rel = fpath.relative_to(root).as_posix()
                entries.append((f"form|{root}|{rel}", "form", project, root, fpath))
    for root in target.feature_paths:
        project = root.name
        for fpath in _walk_files(root, ".feature"):
            rel = fpath.relative_to(root).as_posix()
            entries.append((f"feature|{root}|{rel}", "feature", project, root, fpath))
    for root in target.doc_paths:
        project = root.name
        for fpath in _walk_files(root, ".md"):
            rel = fpath.relative_to(root).as_posix()
            entries.append((f"docs|{root}|{rel}", "docs", project, root, fpath))
    return entries


def _fts_delete_items(conn: sqlite3.Connection, file_key: str) -> None:
    conn.execute(
        """
        INSERT INTO items_fts(items_fts, rowid, call_path, name_tokens, signature, doc)
        SELECT 'delete', id, call_path, name_tokens, signature, doc
        FROM items WHERE file_key = ?
        """,
        (file_key,),
    )


def _fts_insert_items(conn: sqlite3.Connection, file_key: str) -> None:
    conn.execute(
        """
        INSERT INTO items_fts(rowid, call_path, name_tokens, signature, doc)
        SELECT id, call_path, name_tokens, signature, doc
        FROM items WHERE file_key = ?
        """,
        (file_key,),
    )


def _replace_file_items(
    conn: sqlite3.Connection,
    file_key: str,
    items: Sequence[semantic_extract.IndexedItem],
    *,
    update_fts: bool,
) -> None:
    if update_fts:
        _fts_delete_items(conn, file_key)
    conn.execute("DELETE FROM items WHERE file_key = ?", (file_key,))
    if items:
        conn.executemany(
            """
            INSERT INTO items (
                file_key, source, project, path, line, call_path, owner_fqn,
                module_kind, name, name_tokens, signature, directive, visibility,
                deprecated, doc, first_doc, embed_text, content_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    file_key, it.source, it.project, it.path, it.line, it.call_path,
                    it.owner_fqn, it.module_kind, it.name, it.name_tokens,
                    it.signature, it.directive, it.visibility, it.deprecated,
                    it.doc, it.first_doc, it.embed_text, it.content_hash,
                )
                for it in items
            ],
        )
        if update_fts:
            _fts_insert_items(conn, file_key)


def _extract_file(source: str, root: Path, fpath: Path, project: str, scope: str) -> list[semantic_extract.IndexedItem]:
    if source == "bsl":
        return semantic_extract.extract_bsl_methods(root, fpath, project, scope=scope)
    if source == "feature":
        return semantic_extract.extract_feature_scenarios(root, fpath, project)
    if source == "docs":
        return semantic_extract.extract_markdown_sections(root, fpath, project)
    return []


def _vector_cache_path(environ=os.environ) -> Path:
    return semantic_embed.cache_root(environ) / "vectors.sqlite"


def build_index(
    target: IndexTarget,
    *,
    reindex: bool = False,
    embed: bool = True,
    audit: bool = False,
    embed_metadata: bool = False,
    environ=os.environ,
    provider: semantic_embed.Embedder | None = None,
    provider_status: semantic_embed.ProviderStatus | None = None,
    on_stage: Callable[[str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    checkpoint_size: int = 256,
) -> dict:
    """Build or incrementally update the FTS5 index, optional offline audit tables, and vectors."""
    t0 = time.perf_counter()
    db_path = target.db_path(environ)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if reindex and db_path.exists():
        _clear_dense_files(db_path)
        db_path.unlink()

    if on_stage:
        on_stage("scanning_files")

    conn = sqlite3.connect(str(db_path), timeout=30.0)
    try:
        _init_db(conn)
        meta_before = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        prev_audit = meta_before.get("audit_enabled") == "1"
        prev_audit_ver = meta_before.get("audit_schema_version")
        prev_embed_md = meta_before.get("embed_metadata") == "1"

        effective_audit = bool(audit or embed_metadata or prev_audit)
        effective_embed_md = bool(embed_metadata or (effective_audit and prev_embed_md))
        force_audit_bsl = effective_audit and (
            not prev_audit or prev_audit_ver != semantic_audit.AUDIT_SCHEMA_VERSION
        )
        force_audit_mdo = effective_audit and (
            force_audit_bsl or (effective_embed_md != prev_embed_md)
        )

        if effective_audit:
            semantic_audit.init_audit_tables(conn)

        existing = {
            row[0]: (int(row[1]), int(row[2]))
            for row in conn.execute("SELECT file_key, mtime_ns, size FROM files").fetchall()
        }
        items_incremental_fts = bool(existing) and not reindex and not (
            effective_audit and force_audit_mdo and effective_embed_md != prev_embed_md
        )
        audit_incremental_fts = (
            bool(existing) and prev_audit and not reindex and not force_audit_bsl and not force_audit_mdo
        )
        scanned = _scan_sources(target, include_audit=effective_audit)
        seen_keys: set[str] = set()
        files_updated = 0
        files_unchanged = 0
        dirty = False
        audit_dirty = False
        scan_cancelled = False

        for file_key, source, project, root, fpath in scanned:
            if cancel_check and cancel_check():
                scan_cancelled = True
                break
            seen_keys.add(file_key)
            try:
                st = fpath.stat()
            except OSError:
                continue
            sig = (st.st_mtime_ns, st.st_size)
            unchanged = existing.get(file_key) == sig
            if unchanged:
                if source == "bsl" and force_audit_bsl:
                    methods, edges = semantic_audit.extract_audit_bsl(root, fpath, project)
                    semantic_audit.upsert_audit_bsl(
                        conn, file_key, methods, edges, update_fts=audit_incremental_fts,
                    )
                    audit_dirty = True
                elif source == "mdo" and force_audit_mdo:
                    obj, members, edges = semantic_audit.extract_mdo_metadata(root, fpath, project)
                    semantic_audit.upsert_audit_mdo(
                        conn, file_key, obj, members, edges, update_fts=audit_incremental_fts,
                    )
                    mdo_items = (
                        [semantic_audit.metadata_to_indexed_item(obj)]
                        if effective_embed_md and obj is not None
                        else []
                    )
                    _replace_file_items(conn, file_key, mdo_items, update_fts=items_incremental_fts)
                    if mdo_items or prev_embed_md:
                        dirty = True
                    audit_dirty = True
                files_unchanged += 1
                continue

            items: list[semantic_extract.IndexedItem] = []
            if effective_audit and source == "bsl":
                methods, edges = semantic_audit.extract_audit_bsl(root, fpath, project)
                semantic_audit.upsert_audit_bsl(
                    conn, file_key, methods, edges, update_fts=audit_incremental_fts,
                )
                items = semantic_audit.audit_methods_to_indexed_items(methods, scope=target.scope)
                audit_dirty = True
            else:
                if source in ("bsl", "feature", "docs"):
                    items = _extract_file(source, root, fpath, project, target.scope)
                if effective_audit:
                    if source == "mdo":
                        obj, members, edges = semantic_audit.extract_mdo_metadata(root, fpath, project)
                        semantic_audit.upsert_audit_mdo(
                            conn, file_key, obj, members, edges, update_fts=audit_incremental_fts,
                        )
                        if effective_embed_md and obj is not None:
                            items = [semantic_audit.metadata_to_indexed_item(obj)]
                        audit_dirty = True
                    elif source == "form":
                        edges = semantic_audit.extract_form_bindings(root, fpath, project)
                        semantic_audit.upsert_audit_form(conn, file_key, edges)
                        audit_dirty = True

            _replace_file_items(conn, file_key, items, update_fts=items_incremental_fts)
            conn.execute(
                "INSERT OR REPLACE INTO files (file_key, source, project, mtime_ns, size) VALUES (?, ?, ?, ?, ?)",
                (file_key, source, project, sig[0], sig[1]),
            )
            files_updated += 1
            dirty = True

        removed: list[str] = []
        if scan_cancelled:
            conn.rollback()
            files_updated = 0
            dirty = False
            audit_dirty = False
        else:
            removed = [k for k in existing if k not in seen_keys]
            if removed:
                for key in removed:
                    _replace_file_items(conn, key, (), update_fts=items_incremental_fts)
                    conn.execute("DELETE FROM files WHERE file_key = ?", (key,))
                    if effective_audit:
                        semantic_audit.delete_audit_file(conn, key, update_fts=audit_incremental_fts)
                        audit_dirty = True
                dirty = True

        if effective_audit and audit_dirty:
            if on_stage:
                on_stage("resolving_call_graph")
            semantic_audit.resolve_call_edges(conn)
            if not audit_incremental_fts:
                if on_stage:
                    on_stage("rebuilding_audit_fts")
                semantic_audit.rebuild_audit_fts(conn)
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('audit_enabled', '1')")
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('audit_schema_version', ?)",
                (semantic_audit.AUDIT_SCHEMA_VERSION,),
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('embed_metadata', ?)",
                ("1" if effective_embed_md else "0",),
            )

        if dirty or audit_dirty:
            if dirty and not items_incremental_fts:
                if on_stage:
                    on_stage("rebuilding_fts")
                conn.execute("INSERT INTO items_fts(items_fts) VALUES('rebuild')")
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('scope', ?)", (target.scope,))
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('updated_at', ?)", (str(int(time.time())),))
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('project_paths', ?)",
                (json.dumps([str(p) for p in target.project_paths], ensure_ascii=False),),
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('feature_paths', ?)",
                (json.dumps([str(p) for p in target.feature_paths], ensure_ascii=False),),
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('doc_paths', ?)",
                (json.dumps([str(p) for p in target.doc_paths], ensure_ascii=False),),
            )
            conn.commit()

        audit_summary = semantic_audit.audit_status(conn) if effective_audit else None

        total_items = int(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0])
        by_source = dict(conn.execute("SELECT source, COUNT(*) FROM items GROUP BY source").fetchall())

        # Optional vector population into the machine-wide VectorCache
        if provider is None and provider_status is None:
            provider, provider_status = semantic_embed.resolve_provider(environ)
        assert provider_status is not None

        embedded_total = 0
        newly_embedded = 0
        cache_hits = 0
        cancelled = scan_cancelled or bool(cancel_check and cancel_check())

        if embed and provider is not None and not cancelled and total_items > 0:
            rows = conn.execute(
                "SELECT DISTINCT content_hash, embed_text FROM items"
            ).fetchall()
            all_hashes = [r[0] for r in rows]
            with semantic_embed.VectorCache(_vector_cache_path(environ)) as vcache:
                cached = vcache.get_many(provider.model_id, provider.dims, all_hashes)
                cache_hits = len(cached)
                missing = [(h, txt) for h, txt in rows if h not in cached]
                embedded_total = cache_hits
                if missing:
                    total_missing = len(missing)
                    for start in range(0, total_missing, max(1, checkpoint_size)):
                        if cancel_check and cancel_check():
                            cancelled = True
                            break
                        chunk = missing[start : start + max(1, checkpoint_size)]
                        if on_stage:
                            on_stage(f"embedding {start}/{total_missing}")
                        blobs = provider.encode_documents(
                            [txt for _h, txt in chunk],
                            cancel_check=cancel_check,
                        )
                        pairs = [(chunk[i][0], blobs[i]) for i in range(len(blobs))]
                        newly_embedded += vcache.put_many(provider.model_id, provider.dims, pairs)
                        embedded_total += len(pairs)
                        if len(blobs) < len(chunk):
                            cancelled = True
                            break
        elif provider is not None and total_items > 0:
            all_hashes = [r[0] for r in conn.execute("SELECT DISTINCT content_hash FROM items").fetchall()]
            with semantic_embed.VectorCache(_vector_cache_path(environ)) as vcache:
                embedded_total = len(vcache.get_many(provider.model_id, provider.dims, all_hashes))

        if provider is not None and total_items > 0 and embedded_total > 0 and not cancelled:
            _materialize_dense_vectors(
                conn,
                db_path,
                provider.model_id,
                provider.dims,
                environ=environ,
                force=bool(dirty or newly_embedded > 0),
                on_stage=on_stage,
            )
    finally:
        conn.close()

    elapsed = round(time.perf_counter() - t0, 2)
    report = {
        "ok": True,
        "action": "reindex" if reindex else "build",
        "indexPath": str(db_path),
        "scope": target.scope,
        "projects": [p.name for p in target.project_paths],
        "filesScanned": len(scanned),
        "filesUpdated": files_updated,
        "filesUnchanged": files_unchanged,
        "filesRemoved": len(removed),
        "totalItems": total_items,
        "bySource": by_source,
        "provider": provider_status.provider,
        "modelId": provider_status.model_id,
        "vectorsAvailable": provider_status.available and embedded_total > 0,
        "vectorCoverage": f"{embedded_total}/{total_items}",
        "vectorsCached": cache_hits,
        "vectorsNewlyComputed": newly_embedded,
        "vectorUnavailableReason": provider_status.reason,
        "cancelled": cancelled,
        "elapsedSeconds": elapsed,
    }
    if audit_summary is not None:
        report["audit"] = audit_summary
    return report


def index_status(
    target: IndexTarget,
    *,
    environ=os.environ,
    provider: semantic_embed.Embedder | None = None,
    provider_status: semantic_embed.ProviderStatus | None = None,
) -> dict:
    """Report current index readiness, item counts and vector coverage without rebuilding."""
    db_path = target.db_path(environ)
    if provider_status is None:
        if provider is not None:
            provider_status = semantic_embed.ProviderStatus(
                True, provider.provider_name, provider.model_id, provider.dims, None
            )
        else:
            provider_status = semantic_embed.inspect_provider(environ)
    assert provider_status is not None

    if not db_path.is_file():
        return {
            "ok": True,
            "ready": False,
            "indexPath": str(db_path),
            "scope": target.scope,
            "projects": [p.name for p in target.project_paths],
            "totalItems": 0,
            "provider": provider_status.provider,
            "modelId": provider_status.model_id,
            "vectorCoverage": "0/0",
            "vectorUnavailableReason": provider_status.reason,
        }

    conn = sqlite3.connect(str(db_path), timeout=15.0)
    try:
        total_items = int(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0])
        total_files = int(conn.execute("SELECT COUNT(*) FROM files").fetchone()[0])
        by_source = dict(conn.execute("SELECT source, COUNT(*) FROM items GROUP BY source").fetchall())
        by_vis = dict(conn.execute("SELECT visibility, COUNT(*) FROM items GROUP BY visibility").fetchall())
        unique_hashes = [r[0] for r in conn.execute("SELECT DISTINCT content_hash FROM items").fetchall()]
        audit_info = semantic_audit.audit_status(conn)
    finally:
        conn.close()

    embedded = 0
    vcache_path = _vector_cache_path(environ)
    if vcache_path.is_file() and unique_hashes:
        with semantic_embed.VectorCache(vcache_path) as vcache:
            embedded = len(vcache.get_many(provider_status.model_id, provider_status.dims, unique_hashes))

    status_out = {
        "ok": True,
        "ready": True,
        "indexPath": str(db_path),
        "scope": target.scope,
        "projects": [p.name for p in target.project_paths],
        "totalFiles": total_files,
        "totalItems": total_items,
        "uniqueItems": len(unique_hashes),
        "bySource": by_source,
        "byVisibility": by_vis,
        "provider": provider_status.provider,
        "modelId": provider_status.model_id,
        "vectorsAvailable": provider_status.available and embedded > 0,
        "vectorCoverage": f"{embedded}/{len(unique_hashes)}",
        "vectorUnavailableReason": provider_status.reason,
    }
    if audit_info.get("ready"):
        status_out["audit"] = audit_info
    return status_out


def _json_str_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except ValueError:
        return []
    if isinstance(parsed, list):
        return [str(item) for item in parsed if isinstance(item, str)]
    return []


def list_cached_indexes(environ=os.environ) -> list[dict]:
    """List cached SQLite semantic indexes on disk without building or probing EDT."""
    indexes_dir = semantic_embed.cache_root(environ) / "indexes"
    if not indexes_dir.is_dir():
        return []
    entries: list[dict] = []
    for db_path in sorted(indexes_dir.glob("*.sqlite")):
        if not db_path.is_file():
            continue
        try:
            conn = sqlite3.connect(str(db_path), timeout=2.0)
        except sqlite3.Error:
            continue
        try:
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            total_items = int(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0])
            total_files = int(conn.execute("SELECT COUNT(*) FROM files").fetchone()[0])
            projects = [
                str(r[0])
                for r in conn.execute("SELECT DISTINCT project FROM items ORDER BY project").fetchall()
                if r[0]
            ]
        except sqlite3.Error:
            continue
        finally:
            conn.close()
        updated_raw = meta.get("updated_at")
        try:
            updated_at = int(updated_raw) if updated_raw is not None else None
        except ValueError:
            updated_at = None
        entry: dict = {
            "indexKey": db_path.stem,
            "indexPath": str(db_path),
            "scope": meta.get("scope") or "unknown",
            "projects": projects,
            "totalFiles": total_files,
            "totalItems": total_items,
            "updatedAt": updated_at,
        }
        if meta.get("audit_enabled") == "1":
            entry["auditReady"] = True
        project_paths = _json_str_list(meta.get("project_paths"))
        feature_paths = _json_str_list(meta.get("feature_paths"))
        doc_paths = _json_str_list(meta.get("doc_paths"))
        if project_paths:
            entry["projectPaths"] = project_paths
        if feature_paths:
            entry["featurePaths"] = feature_paths
        if doc_paths:
            entry["docPaths"] = doc_paths
        entries.append(entry)
    entries.sort(key=lambda item: (item.get("updatedAt") or 0, item["indexKey"]), reverse=True)
    return entries


def clear_index(target: IndexTarget, *, clear_vectors: bool = False, environ=os.environ) -> dict:
    """Remove the index SQLite file and optionally the shared vector cache."""
    db_path = target.db_path(environ)
    _clear_dense_files(db_path)
    removed_index = False
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(db_path) + suffix)
        if p.exists():
            p.unlink()
            if suffix == "":
                removed_index = True
    removed_vectors = False
    if clear_vectors:
        vpath = _vector_cache_path(environ)
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(vpath) + suffix)
            if p.exists():
                p.unlink()
                if suffix == "":
                    removed_vectors = True
    return {
        "ok": True,
        "action": "clear",
        "removedIndex": removed_index,
        "removedVectors": removed_vectors,
        "indexPath": str(db_path),
    }


def _query_terms(query: str) -> list[str]:
    expanded = semantic_extract.split_camel(query)
    words = [w.lower() for w in _WORD_RE.findall(expanded)]
    deduped = list(dict.fromkeys(words))
    filtered = [w for w in deduped if len(w) >= 2 and w not in _STOPWORDS]
    return filtered or deduped


def _fts_tokens(terms: Sequence[str]) -> list[str]:
    tokens: list[str] = []
    for term in terms:
        if len(term) >= 6:
            tokens.append(f'"{term[:-2]}"*')
        elif len(term) >= 4:
            tokens.append(f'"{term[:-1]}"*')
        else:
            tokens.append(f'"{term}"*')
    return tokens


def _build_where(
    *,
    source: str,
    visibility: str,
    projects: Sequence[str] | None,
    module_kinds: Sequence[str] | None,
    include_deprecated: bool,
) -> tuple[str, list]:
    clauses: list[str] = []
    params: list = []
    if source != "all":
        clauses.append("i.source = ?")
        params.append(source)
    if visibility == "publicApi":
        clauses.append("i.visibility = 'publicApi'")
    elif visibility == "internalApi":
        clauses.append("i.visibility IN ('publicApi', 'internalApi')")
    elif visibility == "exported":
        clauses.append("i.visibility != 'private'")
    if projects:
        placeholders = ",".join("?" for _ in projects)
        clauses.append(f"i.project IN ({placeholders})")
        params.extend(projects)
    if module_kinds:
        placeholders = ",".join("?" for _ in module_kinds)
        clauses.append(f"i.module_kind IN ({placeholders})")
        params.extend(module_kinds)
    if not include_deprecated:
        clauses.append("i.deprecated = 0")
    return (" AND ".join(clauses) if clauses else "1=1"), params


def search_index(
    target: IndexTarget,
    query: str,
    *,
    mode: str = "auto",
    source: str = "all",
    visibility: str = "all",
    projects: Sequence[str] | None = None,
    module_kinds: Sequence[str] | None = None,
    include_deprecated: bool = False,
    limit: int = 10,
    offset: int = 0,
    auto_build: bool = True,
    environ=os.environ,
    provider: semantic_embed.Embedder | None = None,
    provider_status: semantic_embed.ProviderStatus | None = None,
) -> dict:
    """Search the indexed BSL methods, Gherkin scenarios and Markdown docs."""
    query_clean = (query or "").strip()
    if not query_clean:
        raise ValueError("query must be a non-empty string")
    if mode not in VALID_MODES:
        raise ValueError(f"invalid mode '{mode}'; expected one of: {', '.join(VALID_MODES)}")
    if source not in VALID_SOURCES:
        raise ValueError(f"invalid source '{source}'; expected one of: {', '.join(VALID_SOURCES)}")
    if visibility not in VALID_VISIBILITIES:
        raise ValueError(f"invalid visibility '{visibility}'; expected one of: {', '.join(VALID_VISIBILITIES)}")
    limit = max(1, min(int(limit), 50))
    offset = max(0, int(offset))

    if provider is None and provider_status is None:
        provider, provider_status = semantic_embed.resolve_provider(environ)
    assert provider_status is not None

    db_path = target.db_path(environ)
    if not db_path.is_file():
        if not auto_build:
            return {
                "ok": False,
                "error": "index has not been built yet; call edt_semantic_index with action='build'",
                "indexPath": str(db_path),
            }
        # Fast keyword-only build on first search so the call returns promptly
        build_index(
            target,
            reindex=False,
            embed=False,
            environ=environ,
            provider=provider,
            provider_status=provider_status,
        )

    where_sql, where_params = _build_where(
        source=source,
        visibility=visibility,
        projects=projects,
        module_kinds=module_kinds,
        include_deprecated=include_deprecated,
    )

    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        total_indexed = int(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0])

        # 1. Keyword (FTS5 BM25): strict AND and soft OR separately for calibrated fusion
        terms = _query_terms(query_clean)
        toks = _fts_tokens(terms)
        fts_and: list[tuple[int, float]] = []
        fts_or: list[tuple[int, float]] = []
        if toks:
            base_fts = (
                f"SELECT i.id, bm25(items_fts, 3.0, 2.5, 1.5, 1.0) AS score "
                f"FROM items_fts f JOIN items i ON i.id = f.rowid "
                f"WHERE items_fts MATCH ? AND {where_sql} ORDER BY score LIMIT ?"
            )
            fts_and = [
                (int(r["id"]), float(r["score"]))
                for r in conn.execute(base_fts, [" AND ".join(toks), *where_params, _CANDIDATE_POOL]).fetchall()
            ]
            if len(fts_and) < _CANDIDATE_POOL:
                fts_or = [
                    (int(r["id"]), float(r["score"]))
                    for r in conn.execute(base_fts, [" OR ".join(toks), *where_params, _CANDIDATE_POOL]).fetchall()
                ]

        # 2. Vector ranking if requested and available
        vec_ranked: list[tuple[int, float]] = []
        vector_reason = provider_status.reason
        cand_total = 0
        cand_embedded = 0

        want_vectors = mode in ("auto", "hybrid", "vector")
        if want_vectors and provider is not None:
            vcache_path = _vector_cache_path(environ)
            dense = (
                _materialize_dense_vectors(
                    conn,
                    db_path,
                    provider.model_id,
                    provider.dims,
                    environ=environ,
                )
                if vcache_path.is_file()
                else None
            )
            if dense is not None:
                qvec = provider.encode_query(query_clean)
                vec_ranked, cand_embedded = dense.search(
                    qvec,
                    source=source,
                    visibility=visibility,
                    projects=projects,
                    module_kinds=module_kinds,
                    include_deprecated=include_deprecated,
                    top_k=_CANDIDATE_POOL,
                )
                if int(dense.meta.get("embeddedItems", 0)) == int(dense.meta.get("totalItems", -1)):
                    cand_total = cand_embedded
                else:
                    cand_total = int(
                        conn.execute(f"SELECT COUNT(*) FROM items i WHERE {where_sql}", where_params).fetchone()[0]
                    )
                if not vec_ranked and cand_total > 0 and cand_embedded == 0:
                    vector_reason = (
                        "no cached embeddings for indexed items yet; run edt_semantic_index "
                        "with action='build' to compute vectors"
                    )
            else:
                cand_rows = conn.execute(
                    f"SELECT i.id, i.content_hash FROM items i WHERE {where_sql}",
                    where_params,
                ).fetchall()
                cand_total = len(cand_rows)
                if cand_rows and vcache_path.is_file():
                    with semantic_embed.VectorCache(vcache_path) as vcache:
                        cached = vcache.get_many(
                            provider.model_id,
                            provider.dims,
                            [r["content_hash"] for r in cand_rows],
                        )
                    matched_ids: list[int] = []
                    matched_blobs: list[bytes] = []
                    for r in cand_rows:
                        blob = cached.get(r["content_hash"])
                        if blob is not None:
                            matched_ids.append(int(r["id"]))
                            matched_blobs.append(blob)
                    cand_embedded = len(matched_ids)
                    if matched_ids:
                        qvec = provider.encode_query(query_clean)
                        sims = semantic_embed.dot_score_matrix(qvec, matched_blobs)
                        paired = sorted(zip(matched_ids, sims), key=lambda x: x[1], reverse=True)
                        vec_ranked = paired[:_CANDIDATE_POOL]
                    else:
                        vector_reason = (
                            "no cached embeddings for indexed items yet; run edt_semantic_index "
                            "with action='build' to compute vectors"
                        )
                elif cand_rows:
                    vector_reason = (
                        "vector cache is empty; run edt_semantic_index with action='build' to compute vectors"
                    )

        if mode == "vector" and not vec_ranked:
            return {
                "ok": False,
                "error": f"vector search unavailable: {vector_reason or 'no matching embedded items'}",
                "requestedMode": mode,
                "vectorCoverage": f"{cand_embedded}/{cand_total}",
            }

        # 3. Combine scores according to actual mode
        if mode == "keyword" or not vec_ranked:
            actual_mode = "keyword"
            seen: dict[int, float] = {}
            ordered_ids: list[int] = []
            for rank_list in (fts_and, fts_or):
                for item_id, bm25_score in rank_list:
                    if item_id not in seen:
                        seen[item_id] = round(-bm25_score, 4)
                        ordered_ids.append(item_id)
            score_map = seen
        elif mode == "vector":
            actual_mode = "vector"
            ordered_ids = [item_id for item_id, _s in vec_ranked]
            score_map = {item_id: round(sim, 4) for item_id, sim in vec_ranked}
        else:
            actual_mode = "hybrid"
            rrf: dict[int, float] = {}
            for rank, (item_id, _s) in enumerate(vec_ranked, start=1):
                rrf[item_id] = rrf.get(item_id, 0.0) + _RRF_W_VEC / (_RRF_K + rank)
            if fts_and:
                for rank, (item_id, _s) in enumerate(fts_and, start=1):
                    rrf[item_id] = rrf.get(item_id, 0.0) + _RRF_W_FTS_AND / (_RRF_K + rank)
            else:
                for rank, (item_id, _s) in enumerate(fts_or, start=1):
                    rrf[item_id] = rrf.get(item_id, 0.0) + _RRF_W_FTS_OR / (_RRF_K + rank)
            ordered_ids = sorted(rrf.keys(), key=lambda x: rrf[x], reverse=True)
            score_map = {item_id: round(rrf[item_id], 5) for item_id in ordered_ids}

        total_matches = len(ordered_ids)
        page_ids = ordered_ids[offset : offset + limit]
        items_out: list[dict] = []
        if page_ids:
            placeholders = ",".join("?" for _ in page_ids)
            by_id = {
                int(r["id"]): r
                for r in conn.execute(
                    f"SELECT * FROM items WHERE id IN ({placeholders})", page_ids
                ).fetchall()
            }
            for item_id in page_ids:
                row = by_id.get(item_id)
                if row is None:
                    continue
                entry = {
                    "callPath": row["call_path"],
                    "source": row["source"],
                    "project": row["project"],
                    "moduleKind": row["module_kind"],
                    "visibility": row["visibility"],
                    "signature": row["signature"],
                    "path": row["path"],
                    "line": int(row["line"]),
                    "score": score_map.get(item_id, 0.0),
                }
                if row["first_doc"]:
                    entry["summary"] = row["first_doc"]
                if row["directive"]:
                    entry["directive"] = row["directive"]
                if row["deprecated"]:
                    entry["deprecated"] = True
                items_out.append(entry)
    finally:
        conn.close()

    result = {
        "ok": True,
        "query": query_clean,
        "requestedMode": mode,
        "actualMode": actual_mode,
        "indexScope": target.scope,
        "indexedItems": total_indexed,
        "vectorCoverage": f"{cand_embedded}/{cand_total}" if want_vectors else "skipped",
        "totalMatches": total_matches,
        "offset": offset,
        "limit": limit,
        "items": items_out,
    }
    if actual_mode == "keyword" and want_vectors and vector_reason:
        result["vectorUnavailableReason"] = vector_reason
    return result
