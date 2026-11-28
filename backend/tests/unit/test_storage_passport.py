"""Unit tests for B11 Storage and Task Passport."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from factory.b0.contracts import Store
from factory.b0.errors import PathValidationError
from factory.b0.fakes import make_fixture_bundle
from factory.b0.schemas import GateResult, RunManifest, RunSummary, TaskPassport
from factory.storage import FileStore, hash_task_content


def test_file_store_implements_store_protocol(tmp_path: Path) -> None:
    store = FileStore(root=tmp_path)
    assert isinstance(store, Store)


def test_canonical_content_hash_ignores_volatile_metadata() -> None:
    b1 = make_fixture_bundle("t-1")
    b2 = make_fixture_bundle("t-1")
    b1.gate_results = [GateResult(gate="G1", verdict="pass", attempt_number=1)]
    b2.gate_results = [GateResult(gate="G1", verdict="pass", attempt_number=2, detail="different")]
    assert hash_task_content(b1) == hash_task_content(b2)


def test_save_load_run_and_task_and_verify_passport(tmp_path: Path) -> None:
    store = FileStore(root=tmp_path)
    bundle = make_fixture_bundle("task-001")
    bundle.gate_results = [GateResult(gate="G1", verdict="pass", evidence_refs=["ev-1"])]
    manifest = RunManifest(
        run_id="run-1",
        repo_sha="abc123",
        provider_identity="fake",
        runtime_identity="python:3.13",
    )
    summary = RunSummary(run_id="run-1", proposed=1, accepted=1)

    store.save_run(manifest, summary)
    store.save_task(bundle, run_id="run-1")

    assert store.list_runs() == ["run-1"]
    assert store.load_run("run-1").accepted == 1
    loaded = store.load_task("run-1", "task-001")
    assert loaded.task_id == "task-001"
    assert loaded.content_hash == hash_task_content(bundle)

    passport_path = tmp_path / "run-1" / "tasks" / "task-001" / "passport.json"
    with open(passport_path, "r", encoding="utf-8") as f:
        passport = TaskPassport.model_validate(json.load(f))
    assert passport.source_sha == "abc123"
    assert passport.runtime_policy_identity == "python:3.13"
    assert "ev-1" in passport.gate_evidence_refs

    res = store.verify_passport(str(passport_path))
    assert res.valid is True


def test_passport_detects_modified_and_missing_files(tmp_path: Path) -> None:
    store = FileStore(root=tmp_path)
    bundle = make_fixture_bundle("task-001")
    store.save_task(bundle, run_id="run-1")

    task_dir = tmp_path / "run-1" / "tasks" / "task-001"
    passport_path = task_dir / "passport.json"

    # Modify an artifact
    with open(task_dir / "spec.md", "w", encoding="utf-8") as f:
        f.write("# Tampered\n")
    res_mod = store.verify_passport(str(passport_path))
    assert res_mod.valid is False
    assert "spec.md" in res_mod.mismatches

    # Delete an artifact
    (task_dir / "gates.json").unlink()
    res_miss = store.verify_passport(str(passport_path))
    assert res_miss.valid is False
    assert "gates.json" in res_miss.missing_paths


def test_passport_detects_unsafe_paths_and_unsupported_version(tmp_path: Path) -> None:
    store = FileStore(root=tmp_path)
    bundle = make_fixture_bundle("task-001")
    store.save_task(bundle, run_id="run-1")

    passport_path = tmp_path / "run-1" / "tasks" / "task-001" / "passport.json"
    with open(passport_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    data["artifact_hashes"]["../escape.txt"] = "deadbeef"
    with open(passport_path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    res_unsafe = store.verify_passport(str(passport_path))
    assert res_unsafe.valid is False
    assert "unsafe_path:../escape.txt" in res_unsafe.mismatches

    # Unsupported version with different payload shape still returns unsupported_version=True
    with open(passport_path, "w", encoding="utf-8") as f:
        json.dump({"schema_version": "99.0", "legacy_field": True}, f)
    res_ver = store.verify_passport(str(passport_path))
    assert res_ver.valid is False
    assert res_ver.unsupported_version is True


def test_diff_runs_and_invalid_ids(tmp_path: Path) -> None:
    store = FileStore(root=tmp_path)
    store.save_run(
        RunManifest(run_id="r1", repo_sha="s", provider_identity="fake", runtime_identity="py"),
        RunSummary(run_id="r1", proposed=1),
    )
    store.save_run(
        RunManifest(run_id="r2", repo_sha="s", provider_identity="fake", runtime_identity="py"),
        RunSummary(run_id="r2", proposed=1),
    )

    b1 = make_fixture_bundle("t1")
    b2 = make_fixture_bundle("t1")
    b2.difficulty = "hard"
    store.save_task(b1, run_id="r1")
    store.save_task(b2, run_id="r2")

    diff = store.diff_runs("r1", "r2")
    assert diff.details["changed_tasks"] == ["t1"]

    with pytest.raises(PathValidationError):
        store.load_run("../etc")
    with pytest.raises(PathValidationError):
        store.load_run("run-1\n")
