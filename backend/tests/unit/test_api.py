"""Unit tests for B13 Read-Only FastAPI application."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from factory.api import create_app
from factory.b0.fakes import make_fixture_bundle
from factory.b0.schemas import GateResult, RunManifest, RunSummary
from factory.storage import FileStore


def _seed_store(tmp_path: Path) -> FileStore:
    store = FileStore(root=tmp_path)
    store.save_run(
        RunManifest(run_id="run-1", repo_sha="abc123", provider_identity="fake", runtime_identity="py313"),
        RunSummary(run_id="run-1", proposed=1, accepted=1),
    )
    store.save_run(
        RunManifest(run_id="run-2", repo_sha="def456", provider_identity="fake", runtime_identity="py313"),
        RunSummary(run_id="run-2", proposed=1, accepted=0),
    )
    b1 = make_fixture_bundle("task-1")
    b1.gate_results = [GateResult(gate="G1", verdict="pass")]
    store.save_task(b1, run_id="run-1")

    b2 = make_fixture_bundle("task-1")
    b2.difficulty = "hard"
    store.save_task(b2, run_id="run-2")
    return store


def test_list_runs_and_get_run(tmp_path: Path) -> None:
    client = TestClient(create_app(_seed_store(tmp_path)))

    res_dash = client.get("/")
    assert res_dash.status_code == 200
    assert "Coding Task Factory" in res_dash.text

    res = client.get("/runs")
    assert res.status_code == 200
    assert res.json() == {"runs": ["run-1", "run-2"]}

    res_run = client.get("/runs/run-1")
    assert res_run.status_code == 200
    assert res_run.json()["summary"]["accepted"] == 1
    assert res_run.json()["manifest"]["repo_sha"] == "abc123"


def test_list_tasks_and_get_task_redacts_hidden_by_default(tmp_path: Path) -> None:
    client = TestClient(create_app(_seed_store(tmp_path)))

    res_list = client.get("/runs/run-1/tasks")
    assert res_list.status_code == 200
    assert res_list.json()["tasks"][0]["task_id"] == "task-1"

    res_task = client.get("/runs/run-1/tasks/task-1")
    assert res_task.status_code == 200
    body = res_task.json()
    assert body["hidden_redacted"] is True
    assert body["task"]["tests"] is None
    assert body["task"]["reference_patch"] is None
    assert body["task"]["second_patch"] is None
    assert body["passport_verification"]["valid"] is True

    res_full = client.get("/runs/run-1/tasks/task-1?include_hidden=true")
    assert res_full.status_code == 200
    assert res_full.json()["hidden_redacted"] is True
    assert res_full.json()["task"]["tests"] is None
    assert res_full.json()["task"]["reference_patch"] is None
    assert res_full.json()["task"]["second_patch"] is None


def test_diff_runs_and_error_codes(tmp_path: Path) -> None:
    client = TestClient(create_app(_seed_store(tmp_path)))

    res_diff = client.get("/runs/run-1/diff/run-2")
    assert res_diff.status_code == 200
    assert res_diff.json()["details"]["changed_tasks"] == ["task-1"]

    res_missing = client.get("/runs/does-not-exist")
    assert res_missing.status_code == 404
    assert str(tmp_path) not in res_missing.text

    res_bad = client.get("/runs/..bad_id")
    assert res_bad.status_code == 400
    assert str(tmp_path) not in res_bad.text
