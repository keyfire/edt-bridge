"""edt_semantic_search and edt_semantic_index: offline hybrid search over BSL APIs and Gherkin tests.

Both tools run inside the Python wrapper directly over saved EDT/XML project files on disk
and never require a running EDT instance.
"""
from __future__ import annotations

import http.client
import json
import os
import socket
import time
import urllib.error
import urllib.request
from typing import Callable

from . import jobs, semantic_embed, semantic_index

SEARCH_NAME = "edt_semantic_search"
INDEX_NAME = "edt_semantic_index"

#: Short timeouts for optional live-bridge workspace discovery when no paths are passed.
LIVE_PROBE_CONNECT_TIMEOUT = 0.4
LIVE_PROBE_TIMEOUT = 1.5

_PATHS_SCHEMA = {
    "type": "array",
    "items": {"type": "string"},
    "description": (
        "Directories of 1C projects (EDT or XML export) to index/search. "
        "When omitted, projects are discovered inside EDT_BRIDGE_WORKSPACE."
    ),
}
_FEATURE_PATHS_SCHEMA = {
    "type": "array",
    "items": {"type": "string"},
    "description": "Optional directories with Gherkin .feature test files (titles, tags and comments).",
}
_DOC_PATHS_SCHEMA = {
    "type": "array",
    "items": {"type": "string"},
    "description": "Optional directories with Markdown .md documentation files.",
}
_SCOPE_SCHEMA = {
    "type": "string",
    "enum": list(semantic_index.VALID_SCOPES),
    "description": (
        "Which BSL procedures/functions to index: export_no_forms (default, exported methods outside "
        "form modules), export (all exported methods), or all (including private methods)."
    ),
}

SEARCH_DESCRIPTOR = {
    "name": "edt_semantic_search",
    "description": (
        "Search BSL methods, Gherkin .feature scenarios and Markdown docs by meaning and keywords, "
        "offline without starting EDT. Indexes only the API surface of BSL modules (call path, "
        "split CamelCase name, signature, leading comment, region visibility and deprecation) - "
        "use edt_search_modules for literal text inside method bodies. Uses calibrated hybrid "
        "ranking (dense vectors + SQLite FTS5 BM25) when an embedding provider and cached vectors "
        "are available, and degrades cleanly to keyword search otherwise, reporting actualMode, "
        "vectorCoverage and vectorUnavailableReason in the header. On the first search of a target "
        "whose index does not exist yet, builds a fast keyword index automatically."
    ),
    "descriptionRu": (
        "Поиск методов BSL, сценариев Gherkin (.feature) и разделов документации Markdown по смыслу "
        "и ключевым словам без запуска EDT. Для модулей BSL индексируется программный интерфейс "
        "(путь вызова, имя с разбивкой CamelCase, сигнатура, комментарий-описание, область видимости "
        "и признак устаревания); для поиска точного текста внутри тела метода нужен edt_search_modules. "
        "При наличии провайдера эмбеддингов и вычисленных векторов выполняется гибридное ранжирование "
        "(векторы + SQLite FTS5 BM25), иначе – поиск по ключевым словам с указанием actualMode, "
        "vectorCoverage и vectorUnavailableReason в ответе. При первом поиске автоматически строится "
        "быстрый ключевой индекс."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": (
                    "Natural-language description or keywords of the method or scenario to find, "
                    "preferably in the project's code language."
                ),
            },
            "projectPaths": _PATHS_SCHEMA,
            "featurePaths": _FEATURE_PATHS_SCHEMA,
            "docPaths": _DOC_PATHS_SCHEMA,
            "scope": _SCOPE_SCHEMA,
            "mode": {
                "type": "string",
                "enum": list(semantic_index.VALID_MODES),
                "description": (
                    "Ranking mode: auto (default, hybrid when vectors are ready, else keyword), "
                    "hybrid, vector, or keyword."
                ),
            },
            "source": {
                "type": "string",
                "enum": list(semantic_index.VALID_SOURCES),
                "description": "Filter by source kind: all (default), bsl, feature, or docs.",
            },
            "visibility": {
                "type": "string",
                "enum": list(semantic_index.VALID_VISIBILITIES),
                "description": (
                    "Filter BSL visibility: all (default), publicApi (#Region Public / "
                    "ПрограммныйИнтерфейс), internalApi (publicApi + internal), or exported."
                ),
            },
            "projects": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Limit results to specific project folder names.",
            },
            "moduleKinds": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Limit results to module kinds, e.g. [\"CommonModule\", \"ManagerModule\"].",
            },
            "includeDeprecated": {
                "type": "boolean",
                "description": "Include methods marked @deprecated / Устарела (default false).",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum results to return, 1-50 (default 10).",
            },
            "offset": {
                "type": "integer",
                "description": "Zero-based pagination offset (default 0).",
            },
        },
        "required": ["query"],
    },
    "toolsets": ["processor", "report", "extension"],
}

INDEX_DESCRIPTOR = {
    "name": "edt_semantic_index",
    "description": (
        "Build, incrementally refresh, inspect or clear the offline semantic search index for "
        "1C project directories, Gherkin .feature tests and Markdown docs without starting EDT. "
        "Action 'build' updates only changed files in SQLite FTS5 and computes missing embeddings "
        "into the machine-wide content-hash cache (reused across git worktrees and branches), "
        "checkpointing every 256 items. Pass async=true when computing vectors for a large "
        "configuration so edt_job_status can follow progress. Never downloads model weights "
        "implicitly - run 'edt-bridge-mcp semantic download-model' or configure "
        "EDT_BRIDGE_SEMANTIC_API_URL."
    ),
    "descriptionRu": (
        "Построение, инкрементальное обновление, проверка состояния или очистка локального индекса "
        "семантического поиска по проектам 1С, тестам Gherkin (.feature) и документации Markdown "
        "без запуска EDT. Действие build обновляет в SQLite FTS5 только измененные файлы и "
        "вычисляет недостающие векторы в общий кэш машины по хэшу содержимого (переиспользуется "
        "между рабочими копиями git) с сохранением контрольных точек каждые 256 элементов. Для "
        "первичной векторизации крупной конфигурации передавайте async=true и отслеживайте ход "
        "через edt_job_status. Модель никогда не скачивается скрытно – используйте команду "
        "'edt-bridge-mcp semantic download-model' или задайте EDT_BRIDGE_SEMANTIC_API_URL."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["status", "build", "reindex", "clear"],
                "description": "Operation to perform: status (default), build, reindex, or clear.",
            },
            "projectPaths": _PATHS_SCHEMA,
            "featurePaths": _FEATURE_PATHS_SCHEMA,
            "docPaths": _DOC_PATHS_SCHEMA,
            "scope": _SCOPE_SCHEMA,
            "embed": {
                "type": "boolean",
                "description": (
                    "When action is build or reindex, compute missing vectors if a provider is "
                    "configured (default true). Set false for a fast keyword-only index."
                ),
            },
            "clearVectors": {
                "type": "boolean",
                "description": "When action is clear, also delete the machine-wide vector cache (default false).",
            },
            "async": {"type": "boolean", "description": jobs.ASYNC_DESCRIPTION},
        },
    },
    "toolsets": ["processor", "report", "extension"],
}


def _as_str_list(value, field: str) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value
    raise ValueError(f"{field} must be a list of strings")


def _autostart_disabled(environ) -> bool:
    raw = (environ.get("EDT_BRIDGE_AUTOSTART") or "1").strip().lower()
    return raw in ("0", "false", "no")


def _discover_live_workspace(environ, *, timeout: float | None = None) -> str | None:
    """Fast, bounded probe of an already-running bridge /status for its workspace path.

    Never starts EDT and never runs when EDT_BRIDGE_AUTOSTART is disabled (0/false/no).
    """
    if _autostart_disabled(environ):
        return None
    raw_port = (environ.get("EDT_BRIDGE_PORT") or "").strip()
    if not raw_port or raw_port.lower() == "auto":
        port = 8770
    else:
        try:
            port = int(raw_port)
        except ValueError:
            return None
        if not 1 <= port <= 65535:
            return None
    effective_timeout = LIVE_PROBE_TIMEOUT if timeout is None else float(timeout)
    deadline = time.monotonic() + max(0.1, effective_timeout)
    connect_timeout = min(LIVE_PROBE_CONNECT_TIMEOUT, max(0.05, deadline - time.monotonic()))
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=connect_timeout):
            pass
    except OSError:
        return None
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    url = f"http://127.0.0.1:{port}/status"
    token = (environ.get("EDT_BRIDGE_TOKEN") or "").strip()
    req: str | urllib.request.Request = (
        urllib.request.Request(url, headers={"Authorization": "Bearer " + token}) if token else url
    )
    try:
        with urllib.request.urlopen(req, timeout=remaining) as resp:
            data = json.loads(resp.read(1 << 20).decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError, http.client.HTTPException):
        return None
    if isinstance(data, dict) and data.get("name") == "edt-bridge":
        workspace = data.get("workspace")
        if isinstance(workspace, str) and workspace.strip():
            return workspace.strip()
    return None


def _target_from_args(arguments: dict, environ) -> semantic_index.IndexTarget:
    project_paths = _as_str_list(arguments.get("projectPaths"), "projectPaths")
    feature_paths = _as_str_list(arguments.get("featurePaths"), "featurePaths")
    doc_paths = _as_str_list(arguments.get("docPaths"), "docPaths")
    scope = str(arguments.get("scope") or "export_no_forms")

    effective_env = environ
    has_explicit = bool(
        (project_paths and any(p.strip() for p in project_paths))
        or (feature_paths and any(p.strip() for p in feature_paths))
        or (doc_paths and any(p.strip() for p in doc_paths))
    )
    if not has_explicit:
        ws = (environ.get("EDT_BRIDGE_WORKSPACE") or "").strip()
        ws_projects = semantic_index.discover_workspace_projects(ws) if ws else []
        if not ws_projects:
            live_ws = _discover_live_workspace(environ)
            if live_ws and semantic_index.discover_workspace_projects(live_ws):
                effective_env = dict(environ)
                effective_env["EDT_BRIDGE_WORKSPACE"] = live_ws

    return semantic_index.resolve_target(
        project_paths=project_paths,
        feature_paths=feature_paths,
        doc_paths=doc_paths,
        scope=scope,
        environ=effective_env,
    )


def _no_target_hint() -> str:
    return (
        "No projectPaths, featurePaths, docPaths or EDT_BRIDGE_WORKSPACE specified "
        "(and no live EDT bridge workspace available). Pass projectPaths "
        "(e.g. [\"/path/to/MyConfig\"]) to inspect or build a specific index."
    )


def _has_explicit_paths(arguments: dict) -> bool:
    for field in ("projectPaths", "featurePaths", "docPaths"):
        vals = _as_str_list(arguments.get(field), field)
        if vals and any(v.strip() for v in vals):
            return True
    return False


def run_search(
    arguments: dict,
    *,
    environ=os.environ,
    provider: semantic_embed.Embedder | None = None,
    provider_status: semantic_embed.ProviderStatus | None = None,
) -> dict:
    """Execute edt_semantic_search."""
    if not isinstance(arguments, dict):
        return {"ok": False, "error": "arguments must be an object"}
    try:
        target = _target_from_args(arguments, environ)
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query is required and must be a non-empty string")
        return semantic_index.search_index(
            target,
            query,
            mode=str(arguments.get("mode") or "auto"),
            source=str(arguments.get("source") or "all"),
            visibility=str(arguments.get("visibility") or "all"),
            projects=_as_str_list(arguments.get("projects"), "projects"),
            module_kinds=_as_str_list(arguments.get("moduleKinds"), "moduleKinds"),
            include_deprecated=bool(arguments.get("includeDeprecated", False)),
            limit=int(arguments.get("limit", 10)),
            offset=int(arguments.get("offset", 0)),
            environ=environ,
            provider=provider,
            provider_status=provider_status,
        )
    except (ValueError, OSError, RuntimeError) as exc:
        msg = str(exc)
        out = {"ok": False, "error": msg}
        if "no projectPaths" in msg:
            out["hint"] = _no_target_hint()
        return out


def run_index(
    arguments: dict,
    *,
    environ=os.environ,
    provider: semantic_embed.Embedder | None = None,
    provider_status: semantic_embed.ProviderStatus | None = None,
    on_stage: Callable[[str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> dict:
    """Execute edt_semantic_index (status, build, reindex, or clear)."""
    if not isinstance(arguments, dict):
        return {"ok": False, "error": "arguments must be an object"}
    action = str(arguments.get("action") or "status").strip().lower()
    if action not in ("status", "build", "reindex", "clear"):
        return {
            "ok": False,
            "error": f"invalid action '{action}'; expected one of: status, build, reindex, clear",
        }
    try:
        if action == "status" and not _has_explicit_paths(arguments):
            try:
                target = _target_from_args(arguments, environ)
            except ValueError as exc:
                if "no projectPaths" not in str(exc):
                    raise
                pstatus = provider_status
                if pstatus is None:
                    pstatus = (
                        semantic_embed.ProviderStatus(
                            True, provider.provider_name, provider.model_id, provider.dims, None
                        )
                        if provider is not None
                        else semantic_embed.inspect_provider(environ)
                    )
                cached = semantic_index.list_cached_indexes(environ)
                return {
                    "ok": True,
                    "ready": bool(cached),
                    "targetResolved": False,
                    "cachedIndexes": cached,
                    "provider": pstatus.provider,
                    "modelId": pstatus.model_id,
                    "vectorUnavailableReason": pstatus.reason,
                    "hint": _no_target_hint(),
                }
            return semantic_index.index_status(
                target, environ=environ, provider=provider, provider_status=provider_status
            )
        target = _target_from_args(arguments, environ)
        if action == "status":
            return semantic_index.index_status(
                target, environ=environ, provider=provider, provider_status=provider_status
            )
        if action == "clear":
            return semantic_index.clear_index(
                target, clear_vectors=bool(arguments.get("clearVectors", False)), environ=environ
            )
        embed_flag = arguments.get("embed")
        embed = True if embed_flag is None else bool(embed_flag)
        return semantic_index.build_index(
            target,
            reindex=(action == "reindex"),
            embed=embed,
            environ=environ,
            provider=provider,
            provider_status=provider_status,
            on_stage=on_stage,
            cancel_check=cancel_check,
        )
    except (ValueError, OSError, RuntimeError) as exc:
        msg = str(exc)
        out = {"ok": False, "error": msg}
        if "no projectPaths" in msg:
            out["hint"] = _no_target_hint()
        return out
