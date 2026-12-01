"""Regression tests for docs/SECURITY.md API submission controls."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from factory.api import jobs as api_jobs
from factory.api.app import create_app
from factory.b0.schemas import RunManifest, RunSummary
from factory.storage.store import FileStore


def _payload(key: str = "k1", sha: str = "096c8d42545d3b68ea21a4f890fb2b2d8979c0bd") -> dict:
    return {
        "repo_url": "https://github.com/pallets/itsdangerous.git",
        "repo_sha": sha,
        "task_type": "B",
        "tasks": 1,
        "idempotency_key": key,
    }


def test_run_submission_disabled_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CTF_ENABLE_RUN_SUBMISSION", raising=False)
    monkeypatch.delenv("CTF_RUN_TOKEN", raising=False)
    tc = TestClient(create_app(FileStore(tmp_path / "runs")))
    res = tc.post("/runs", json=_payload())
    assert res.status_code == 403


def test_run_submission_requires_bearer_token_when_enabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CTF_ENABLE_RUN_SUBMISSION", "1")
    monkeypatch.setenv("CTF_RUN_TOKEN", "secret-token-123")
    monkeypatch.setattr(api_jobs, "verify_github_destination", lambda _url: None)
    tc = TestClient(create_app(FileStore(tmp_path / "runs")))

    res_missing = tc.post("/runs", json=_payload())
    assert res_missing.status_code == 401

    res_wrong = tc.post("/runs", json=_payload(), headers={"Authorization": "Bearer wrong"})
    assert res_wrong.status_code == 401


def test_run_submission_enforces_one_active_run_429_and_keeps_dedup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CTF_ENABLE_RUN_SUBMISSION", "1")
    monkeypatch.setenv("CTF_RUN_TOKEN", "secret-token-123")
    monkeypatch.setattr(api_jobs, "verify_github_destination", lambda _url: None)

    store = FileStore(tmp_path / "runs")
    started = threading.Event()
    release = threading.Event()

    def _fake_run_pipeline(repo_url: str, repo_sha: str, run_id: str, workspace_root: Path, artifacts_dir: Path, **kwargs):
        started.set()
        release.wait(timeout=5)
        summary = RunSummary(run_id=run_id, proposed=1, accepted=1)
        store.save_run(RunManifest(run_id=run_id, repo_sha=repo_sha, mode="live"), summary)
        return summary

    monkeypatch.setattr(api_jobs, "run_pipeline", _fake_run_pipeline)
    tc = TestClient(create_app(store))
    headers = {"Authorization": "Bearer secret-token-123"}

    r1 = tc.post("/runs", json=_payload(key="job-1"), headers=headers)
    assert r1.status_code == 202
    assert started.wait(timeout=2)

    # Duplicate submission still returns 200 deduplicated
    r_dup = tc.post("/runs", json=_payload(key="job-1"), headers=headers)
    assert r_dup.status_code == 200
    assert r_dup.json()["deduplicated"] is True

    # Different job while busy returns 429
    r_busy = tc.post(
        "/runs",
        json=_payload(key="job-2", sha="811910ccf6eeb84a76bf5fdd8ce36800737edf22"),
        headers=headers,
    )
    assert r_busy.status_code == 429

    release.set()
