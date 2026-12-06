# 0003: Read Only API (B13)

**Status**: Accepted
**Date**: 2026-11-28
**Owner**: Member 3 (Validation)

## Summary

This spec defines the read only FastAPI service (`B13`) under `backend/src/factory/api/`, exposing run summaries, task bundles, passport verification status, and run diffs from `FileStore` (`B11`).

## Requirements

- `AC-1`: `GET /runs` returns the list of available run IDs from `FileStore.list_runs()`.
- `AC-2`: `GET /runs/{run_id}` returns the `RunSummary` (and `RunManifest` metadata if present) for `run_id`, or `404` if missing.
- `AC-3`: `GET /runs/{run_id}/tasks` returns the list of task IDs and summary statuses for `run_id`, or `404` if missing.
- `AC-4`: `GET /runs/{run_id}/tasks/{task_id}` returns the operator task view (idea, spec, gate results, eval results, arena result, content hash, and passport verification status), redacting `tests` and `reference_patch` unless `?include_hidden=true` is passed.
- `AC-5`: `GET /runs/{run_a}/diff/{run_b}` returns `DiffReport` comparing two runs, or `404` if either run is missing.
- `AC-6`: Invalid `run_id` or `task_id` values (path traversal, symlinks, unsafe characters) return `400 Bad Request` (`PathValidationError`), never `500` or filesystem leaks.
- `AC-7`: CORS middleware allows local React dashboard development (`localhost`).

## Decision

1. **Framework**: FastAPI (`fastapi` added to `backend/pyproject.toml`, with `httpx` in `dev` for `TestClient`).
2. **Hidden artifact redaction**: `GET /runs/{run_id}/tasks/{task_id}` redacts `tests` and `reference_patch` by default, returning them only when `?include_hidden=true` is explicitly passed.

## Design

### Module layout (`backend/src/factory/api/`)

- `__init__.py`: Exports `create_app`.
- `app.py`: `create_app(store: FileStore | None = None) -> FastAPI` factory with CORS, exception handlers (`PathValidationError` -> `400`, `FileNotFoundError` -> `404`), and the 5 read only routes.

## Build plan

1. Add `fastapi` and `httpx` to `backend/pyproject.toml`.
2. Implement `backend/src/factory/api/app.py` and `__init__.py` (`AC-1` through `AC-7`).
3. Add API tests in `backend/tests/unit/test_api.py` covering all 5 endpoints, redaction vs `?include_hidden=true`, `400` on path traversal, and `404` on missing runs/tasks.

## Consequences

- Using `create_app(store=...)` makes testing with `tmp_path` `FileStore` trivial without global state.
- Redacting `tests` and `reference_patch` by default prevents accidental leakage while keeping `?include_hidden=true` available for trusted operators.

## Follow-up

- Run `/develop` to implement `backend/src/factory/api/`.
- Design the React dashboard (`frontend/`) once `B13` is complete.
