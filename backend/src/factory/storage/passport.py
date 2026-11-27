"""Task Passport builder and offline integrity verifier."""

from __future__ import annotations

import json
from pathlib import Path

from factory.b0.errors import PathValidationError
from factory.b0.schemas import TaskBundle, TaskPassport, VerificationResult
from factory.b0.workspace import validate_relative_path
from factory.storage.hashing import hash_task_content, sha256_bytes

SUPPORTED_PASSPORT_VERSIONS = frozenset({"1.0", "3.0"})


def build_passport(
    bundle: TaskBundle,
    task_dir: Path,
    repo_sha: str = "",
    env_id: str = "",
) -> TaskPassport:
    """Build a TaskPassport recording content hash, gate evidence refs, and artifact hashes."""
    artifact_hashes: dict[str, str] = {}
    if task_dir.exists():
        for file_path in sorted(task_dir.rglob("*")):
            if file_path.is_symlink() or not file_path.is_file():
                continue
            rel = file_path.relative_to(task_dir).as_posix()
            if rel == "passport.json":
                continue
            with open(file_path, "rb") as f:
                artifact_hashes[rel] = sha256_bytes(f.read())

    gate_evidence_refs: list[str] = []
    for g in bundle.gate_results:
        gate_evidence_refs.extend(g.evidence_refs)
    if bundle.arena_result:
        gate_evidence_refs.extend(bundle.arena_result.witness_refs)

    return TaskPassport(
        schema_version=bundle.schema_version,
        task_id=bundle.task_id,
        source_sha=repo_sha,
        runtime_policy_identity=env_id,
        content_hash=hash_task_content(bundle),
        gate_evidence_refs=gate_evidence_refs,
        artifact_hashes=artifact_hashes,
    )


def verify_passport_file(path: str) -> VerificationResult:
    """Verify a passport.json file against its task directory artifacts."""
    passport_path = Path(path)
    if passport_path.is_symlink() or not passport_path.is_file():
        return VerificationResult(valid=False, missing_paths=[str(passport_path)])

    task_dir = passport_path.parent
    if task_dir.is_symlink():
        return VerificationResult(valid=False, mismatches=[f"unsafe_path:{task_dir}"])

    try:
        with open(passport_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        return VerificationResult(valid=False, mismatches=[f"Invalid passport: {exc}"])

    if not isinstance(raw, dict):
        return VerificationResult(valid=False, mismatches=["Invalid passport: not an object"])

    if raw.get("schema_version") not in SUPPORTED_PASSPORT_VERSIONS:
        return VerificationResult(valid=False, unsupported_version=True)

    try:
        passport = TaskPassport.model_validate(raw)
    except Exception as exc:
        return VerificationResult(valid=False, mismatches=[f"Invalid passport: {exc}"])

    missing: list[str] = []
    mismatches: list[str] = []

    for rel_path, expected_hash in passport.artifact_hashes.items():
        if ":" in rel_path:
            mismatches.append(f"unsafe_path:{rel_path}")
            continue
        try:
            validate_relative_path(
                rel_path,
                root=task_dir,
                protected_prefixes=(),
                protected_files=frozenset(),
            )
        except PathValidationError:
            mismatches.append(f"unsafe_path:{rel_path}")
            continue

        target = task_dir / rel_path
        if target.is_symlink():
            mismatches.append(f"unsafe_path:{rel_path}")
            continue
        if not target.is_file():
            missing.append(rel_path)
            continue

        try:
            with open(target, "rb") as f:
                actual_hash = sha256_bytes(f.read())
        except OSError:
            missing.append(rel_path)
            continue

        if actual_hash != expected_hash:
            mismatches.append(rel_path)

    valid = not (missing or mismatches)
    return VerificationResult(
        valid=valid,
        missing_paths=missing,
        mismatches=mismatches,
        unsupported_version=False,
    )
