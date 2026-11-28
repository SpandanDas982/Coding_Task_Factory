# 0002: Storage and Task Passport (B11)

**Status**: Accepted
**Date**: 2026-11-28
**Owner**: Member 3 (Validation)

## Summary

This spec defines the JSON run store and Task Passport verifier (`B11`) under `backend/src/factory/storage/`, implementing the `Store` protocol from `factory.b0.contracts`.

## Requirements

- `AC-1`: `hashing.py` computes deterministic SHA-256 content hashes using canonical JSON (`sort_keys=True`, compact separators, UTF-8), separating deterministic task content from volatile run metadata (timestamps, durations, operation IDs).
- `AC-2`: `store.py` implements `Store` (`save_task`, `save_run`, `list_runs`, `load_run`, `load_task`, `diff_runs`, `verify_passport`) using `with open(...)` for file reads and writes.
- `AC-3`: `store.py` validates `run_id`, `task_id`, and all artifact paths against path traversal (`..`, absolute paths, symlinks).
- `AC-4`: `passport.py` builds `TaskPassport` with repo SHA, environment identity, gate verdicts, witness hashes, and per-artifact SHA-256 hashes.
- `AC-5`: `verify_passport` detects missing files, modified files (hash mismatch), unsafe paths, and unsupported schema versions, returning `VerificationResult`.
- `AC-6`: `diff_runs(a, b)` compares two runs and returns `DiffReport` with canonical content hash comparison.

## Decision

1. **Canonical serialization**: Canonical JSON (`sort_keys=True`, `separators=(",", ":")`, UTF-8) with SHA-256 hex digest.
2. **File I/O**: Use `with open(...)` for reading and writing files.

## Design

### Module layout (`backend/src/factory/storage/`)

- `hashing.py`: `canonical_json(obj) -> str`, `sha256_bytes(data) -> str`, `hash_task_content(bundle: TaskBundle) -> str`.
- `passport.py`: `build_passport(bundle: TaskBundle, task_dir: Path, repo_sha: str, env_id: str) -> TaskPassport`, `verify_passport_file(path: str) -> VerificationResult`.
- `store.py`: `FileStore` implementing `factory.b0.contracts.Store` under `runs/<run_id>/`.

## Build plan

1. Implement `storage/hashing.py` (`AC-1`).
2. Implement `storage/passport.py` (`AC-4`, `AC-5`).
3. Implement `storage/store.py` (`AC-2`, `AC-3`, `AC-6`).
4. Add unit tests in `tests/unit/test_storage_passport.py` covering canonical hashing, save/load, tamper detection, missing files, unsafe paths, and `diff_runs`.

## Consequences

- Using `with open(...)` directly keeps file I/O simple and portable.
- Canonical JSON makes content hashes human inspectable and deterministic across platforms.

## Follow-up

- Run `/develop` to implement `storage/` from this spec.
