"""Tests for Coding Task Factory FastAPI endpoints and schemas (API.md contract)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from factory.api.app import create_app
from factory.b0.schemas import (
    GateResult,
    Patch,
    RunManifest,
    RunSummary,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.storage.hashing import hash_task_content
from factory.storage.passport import build_passport
from factory.storage.store import FileStore


@pytest.fixture
def tmp_store(tmp_path: Path) -> FileStore:
    return FileStore(tmp_path / "runs")


@pytest.fixture
def client(tmp_store: FileStore) -> TestClient:
    return TestClient(create_app(tmp_store))


def _create_sample_task(
    run_id: str,
    task_id: str = "task-001",
    task_type: str = "B",
    all_pass: bool = True,
) -> TaskBundle:
    idea = TaskIdea(
        task_type=task_type,
        title=f"Sample task {task_id}",
        rationale="For testing",
        target_files=["src/sample.py"],
    )
    spec = TaskSpec(
        title=f"Sample task {task_id}",
        description="A sample description",
        requirements=[{"id": "REQ-1", "text": "Must do something"}],
        edge_cases=["None input raises ValueError"],
        out_of_scope=["Out of scope item"],
        interface=[{
            "file": "src/sample.py",
            "name": "sample_fn",
            "signature": "def sample_fn()",
            "stub_body": "raise NotImplementedError",
        }],
        allowed_paths=["src/sample.py"],
    )
    gates = [
        GateResult(gate=f"G{i}", verdict="pass" if all_pass else ("fail" if i == 1 else "pass"), attempt_number=1)
        for i in range(1, 8)
    ]
    bundle = TaskBundle(
        run_id=run_id,
        task_id=task_id,
        idea=idea,
        spec=spec,
        stub_patch=Patch(files={"src/sample.py": "def sample_fn(): raise NotImplementedError"}),
        reference_patch=Patch(files={"src/sample.py": "def sample_fn(): return 42"}),
        second_patch=Patch(files={"src/sample.py": "def sample_fn(): return 40 + 2"}),
        tests=TestSuite(files={"tests/test_sample.py": "def test_sample(): pass"}),
        gate_results=gates,
    )
    bundle.content_hash = hash_task_content(bundle)
    return bundle


def test_runs_endpoint_empty_and_populated(client: TestClient, tmp_store: FileStore):
    res = client.get("/runs")
    assert res.status_code == 200
    assert res.json() == {"runs": []}

    # Populate a run
    sum1 = RunSummary(run_id="run-001", proposed=1, accepted=1)
    man1 = RunManifest(
        run_id="run-001",
        repo_sha="abc1234",
        provider_identity="contree",
        runtime_identity="test-runtime",
        mode="live",
    )
    tmp_store.save_run(man1, sum1)

    res2 = client.get("/runs")
    assert res2.status_code == 200
    assert res2.json() == {"runs": ["run-001"]}


def test_run_detail_success_and_errors(client: TestClient, tmp_store: FileStore):
    # 404 on missing run
    res_404 = client.get("/runs/non-existent-run")
    assert res_404.status_code == 404
    assert res_404.json() == {"detail": "Requested resource not found."}

    # 400 on invalid run ID
    res_400 = client.get("/runs/foo..bar")
    assert res_400.status_code == 400
    assert res_400.json() == {"detail": "Invalid run or task identifier."}

    res_400_colon = client.get("/runs/invalid:id")
    assert res_400_colon.status_code == 400
    assert res_400_colon.json() == {"detail": "Invalid run or task identifier."}

    # 200 on valid run
    sum1 = RunSummary(run_id="run-001", proposed=2, accepted=1, rejected=1)
    man1 = RunManifest(
        run_id="run-001",
        repo_sha="abc1234",
        provider_identity="contree",
        runtime_identity="test-runtime",
        mode="live",
        source_run_id=None,
    )
    tmp_store.save_run(man1, sum1)

    res = client.get("/runs/run-001")
    assert res.status_code == 200
    data = res.json()
    assert data["summary"]["run_id"] == "run-001"
    assert data["summary"]["proposed"] == 2
    assert data["summary"]["accepted"] == 1
    assert data["manifest"]["mode"] == "live"
    assert data["manifest"]["repo_sha"] == "abc1234"


def test_tasks_list_and_detail_redaction(client: TestClient, tmp_store: FileStore):
    run_id = "run-002"
    sum2 = RunSummary(run_id=run_id, proposed=1, accepted=1)
    man2 = RunManifest(
        run_id=run_id,
        repo_sha="abc1234",
        provider_identity="contree",
        runtime_identity="test-runtime",
        mode="live",
    )
    tmp_store.save_run(man2, sum2)

    bundle = _create_sample_task(run_id, "task-001", all_pass=True)
    tmp_store.save_task(bundle, run_id)

    # Test /tasks
    res_tasks = client.get(f"/runs/{run_id}/tasks")
    assert res_tasks.status_code == 200
    tasks_data = res_tasks.json()["tasks"]
    assert len(tasks_data) == 1
    assert tasks_data[0]["task_id"] == "task-001"
    assert tasks_data[0]["outcome"] == "accepted"
    assert tasks_data[0]["target_files"] == ["src/sample.py"]
    assert tasks_data[0]["target_symbols"] == ["sample_fn"]
    assert tasks_data[0]["gate_verdicts"]["G1"] == "pass"

    # Test /tasks/{task_id}
    res_task = client.get(f"/runs/{run_id}/tasks/task-001")
    assert res_task.status_code == 200
    t_data = res_task.json()
    assert t_data["task"]["task_id"] == "task-001"
    assert t_data["task"]["outcome"] == "accepted"
    assert t_data["passport_verification"]["valid"] is True
    assert t_data["hidden_redacted"] is True
    # Verify strict redaction
    assert t_data["task"]["tests"] is None
    assert t_data["task"]["reference_patch"] is None
    assert t_data["task"]["second_patch"] is None


def test_task_detail_missing_passport(client: TestClient, tmp_store: FileStore):
    run_id = "run-no-passport"
    tmp_store.save_run(
        RunManifest(run_id=run_id, repo_sha="abc", provider_identity="c", runtime_identity="r"),
        RunSummary(run_id=run_id),
    )
    bundle = _create_sample_task(run_id, "task-001", all_pass=False)
    tmp_store.save_task(bundle, run_id)
    (tmp_store._task_dir(run_id, "task-001") / "passport.json").unlink()

    res = client.get(f"/runs/{run_id}/tasks/task-001")
    assert res.status_code == 200
    data = res.json()
    assert data["task"]["outcome"] == "rejected"
    assert data["passport_verification"]["valid"] is False
    assert "passport.json" in data["passport_verification"]["missing_paths"]


def test_diff_runs_matched_mismatch_and_unavailable(client: TestClient, tmp_store: FileStore):
    # Setup source run A
    run_a = "run-source"
    sum_a = RunSummary(run_id=run_a, proposed=1, accepted=1, tokens_used=5000)
    man_a = RunManifest(run_id=run_a, repo_sha="sha1", provider_identity="c", runtime_identity="r", mode="live")
    tmp_store.save_run(man_a, sum_a)
    b_a = _create_sample_task(run_a, "task-001", all_pass=True)
    tmp_store.save_task(b_a, run_a)

    # Setup replay run B (matching)
    run_b = "run-replay"
    sum_b = RunSummary(run_id=run_b, proposed=1, accepted=1, tokens_used=5000)
    man_b = RunManifest(
        run_id=run_b,
        repo_sha="sha1",
        provider_identity="c",
        runtime_identity="r",
        mode="replay",
        source_run_id=run_a,
    )
    tmp_store.save_run(man_b, sum_b)
    b_b = _create_sample_task(run_b, "task-001", all_pass=True)
    tmp_store.save_task(b_b, run_b)

    # Test matched replay
    res_diff = client.get(f"/runs/{run_a}/diff/{run_b}")
    assert res_diff.status_code == 200
    details = res_diff.json()["details"]
    assert details["replay_parity"] == "matched"
    assert len(details["task_hashes"]) == 1
    assert details["task_hashes"][0]["hash_a"] == details["task_hashes"][0]["hash_b"]

    # Test reversed selection (B diff A)
    res_diff_rev = client.get(f"/runs/{run_b}/diff/{run_a}")
    assert res_diff_rev.status_code == 200
    assert res_diff_rev.json()["details"]["replay_parity"] == "matched"

    # Setup unrelated run C
    run_c = "run-unrelated"
    tmp_store.save_run(
        RunManifest(run_id=run_c, repo_sha="sha2", provider_identity="c", runtime_identity="r", mode="live"),
        RunSummary(run_id=run_c, proposed=1, accepted=1),
    )
    tmp_store.save_task(_create_sample_task(run_c, "task-001", all_pass=True), run_c)

    # Unrelated runs must report unavailable
    res_unrelated = client.get(f"/runs/{run_a}/diff/{run_c}")
    assert res_unrelated.status_code == 200
    assert res_unrelated.json()["details"]["replay_parity"] == "unavailable"

    # Setup replay with mismatch (changed task)
    run_mismatch = "run-replay-mismatch"
    tmp_store.save_run(
        RunManifest(
            run_id=run_mismatch,
            repo_sha="sha1",
            provider_identity="c",
            runtime_identity="r",
            mode="replay",
            source_run_id=run_a,
        ),
        RunSummary(run_id=run_mismatch, proposed=1, accepted=1),
    )
    b_diff = _create_sample_task(run_mismatch, "task-001", all_pass=True)
    b_diff.spec.description = "Altered description causing different hash"
    tmp_store.save_task(b_diff, run_mismatch)

    res_mismatch = client.get(f"/runs/{run_a}/diff/{run_mismatch}")
    assert res_mismatch.status_code == 200
    assert res_mismatch.json()["details"]["replay_parity"] == "mismatch"


def test_diversity_endpoint_recorded_no_candidates_and_legacy(client: TestClient, tmp_store: FileStore):
    # 1. Run with recorded diversity
    run_rec = "run-div-recorded"
    tmp_store.save_run(
        RunManifest(run_id=run_rec, repo_sha="sha", provider_identity="c", runtime_identity="r"),
        RunSummary(run_id=run_rec),
    )
    div_file = tmp_store._run_dir(run_rec) / "diversity.json"
    div_data = {
        "run_id": run_rec,
        "evidence_status": "recorded",
        "comparisons": [
            {
                "task_id": "task-001",
                "attempt_number": 1,
                "compared_run_id": "run-prior",
                "compared_task_id": "task-001",
                "compared_symbols": ["prior_symbol"],
                "similarity": 0.25,
                "method": "tfidf_fallback",
            }
        ],
    }
    div_file.write_text(json.dumps(div_data), encoding="utf-8")

    res_rec = client.get(f"/runs/{run_rec}/diversity")
    assert res_rec.status_code == 200
    assert res_rec.json()["evidence_status"] == "recorded"
    assert len(res_rec.json()["comparisons"]) == 1
    assert res_rec.json()["comparisons"][0]["similarity"] == 0.25

    # 2. Run with recorded no_candidates (empty set)
    run_empty = "run-div-empty"
    tmp_store.save_run(
        RunManifest(run_id=run_empty, repo_sha="sha", provider_identity="c", runtime_identity="r"),
        RunSummary(run_id=run_empty),
    )
    b_empty = _create_sample_task(run_empty, "task-001")
    b_empty.gate_results = [
        GateResult(gate="G5", verdict="pass", detail="No existing specs to compare against.", attempt_number=1)
    ]
    tmp_store.save_task(b_empty, run_empty)

    res_empty = client.get(f"/runs/{run_empty}/diversity")
    assert res_empty.status_code == 200
    assert res_empty.json()["evidence_status"] == "no_candidates"
    assert res_empty.json()["comparisons"] == []

    # 3. Legacy run with only score/free-text
    run_legacy = "run-div-legacy"
    tmp_store.save_run(
        RunManifest(run_id=run_legacy, repo_sha="sha", provider_identity="c", runtime_identity="r"),
        RunSummary(run_id=run_legacy),
    )
    b_legacy = _create_sample_task(run_legacy, "task-001")
    b_legacy.gate_results = [
        GateResult(gate="G5", verdict="pass", score=0.21, detail="No duplicate spec found using tfidf_fallback (max_similarity=0.21).", attempt_number=1)
    ]
    tmp_store.save_task(b_legacy, run_legacy)

    res_legacy = client.get(f"/runs/{run_legacy}/diversity")
    assert res_legacy.status_code == 200
    assert res_legacy.json()["evidence_status"] == "unavailable"
    assert res_legacy.json()["comparisons"] == []


def test_legacy_errored_task_without_spec_or_passport(client: TestClient, tmp_store: FileStore):
    run_id = "live-third-party-smoke-11"
    tmp_store.save_run(
        RunManifest(run_id=run_id, repo_sha="10644a0e07ad180c5b756aba272ee6b0dbd12df8", provider_identity="contree", runtime_identity="r"),
        RunSummary(
            run_id=run_id,
            proposed=1,
            errored=1,
            blocked=True,
            errors=["task-001: FactoryError: LLM SDK call failed after retries"],
        ),
    )
    bundle = TaskBundle(
        run_id=run_id,
        task_id="task-001",
        idea=TaskIdea(task_type="B", title="Errored proposal", rationale="err", target_files=["src/a.py"]),
        spec=None,
        gate_results=[],
    )
    bundle.content_hash = hash_task_content(bundle)
    tmp_store.save_task(bundle, run_id)
    (tmp_store.root / run_id / "tasks" / "task-001" / "passport.json").unlink()

    res = client.get(f"/runs/{run_id}/tasks/task-001")
    assert res.status_code == 200
    body = res.json()
    assert body["task"]["spec"] is None
    assert body["task"]["gate_results"] == []
    assert body["task"]["outcome"] == "unknown"
    assert body["passport_verification"]["valid"] is False
    assert "passport.json" in body["passport_verification"]["missing_paths"]
    assert body["hidden_redacted"] is True

    run_res = client.get(f"/runs/{run_id}")
    assert run_res.status_code == 200
    assert run_res.json()["summary"]["errors"] == ["task-001: FactoryError: LLM SDK call failed after retries"]
    assert run_res.json().get("job") is None


def test_create_run_validation_rejects_invalid_inputs(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CTF_ENABLE_RUN_SUBMISSION", "1")
    monkeypatch.setenv("CTF_RUN_TOKEN", "contract-test-token")
    headers = {"Authorization": "Bearer contract-test-token"}
    valid_sha = "096c8d42545d3b68ea21a4f890fb2b2d8979c0bd"

    for bad_url in [
        "http://github.com/pallets/itsdangerous",
        "https://gitlab.com/pallets/itsdangerous",
        "https://user:secret@github.com/pallets/itsdangerous",
        "https://github.com/pallets/itsdangerous?foo=bar",
        "https://github.com/onlyowner",
        "https://github.com/pallets/../other",
        "-oProxyCommand=evil",
    ]:
        res = client.post("/runs", json={"repo_url": bad_url, "repo_sha": valid_sha, "task_type": "B", "tasks": 1}, headers=headers)
        assert res.status_code == 422, f"Expected 422 for {bad_url}, got {res.status_code}"

    for bad_sha in ["abc123", "z" * 40, "096c8d42545d3b68ea21a4f890fb2b2d8979c0bd1"]:
        res = client.post(
            "/runs",
            json={"repo_url": "https://github.com/pallets/itsdangerous.git", "repo_sha": bad_sha, "task_type": "B", "tasks": 1},
            headers=headers,
        )
        assert res.status_code == 422

    for bad_tasks in [0, -1, 6, 100]:
        res = client.post(
            "/runs",
            json={"repo_url": "https://github.com/pallets/itsdangerous.git", "repo_sha": valid_sha, "task_type": "B", "tasks": bad_tasks},
            headers=headers,
        )
        assert res.status_code == 422

    # Redirect outside GitHub must fail closed
    from factory.api import jobs as api_jobs

    def _bad_redirect(_url: str) -> None:
        raise ValueError("Repository redirect leaves supported GitHub scope")

    monkeypatch.setattr(api_jobs, "verify_github_destination", _bad_redirect)
    res = client.post(
        "/runs",
        json={"repo_url": "https://github.com/pallets/itsdangerous.git", "repo_sha": valid_sha, "task_type": "B", "tasks": 1},
        headers=headers,
    )
    assert res.status_code == 400
    assert "GitHub" in res.json()["detail"]


def test_create_run_idempotency_and_completion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import threading
    import time
    from factory.api import jobs as api_jobs

    monkeypatch.setenv("CTF_ENABLE_RUN_SUBMISSION", "1")
    monkeypatch.setenv("CTF_RUN_TOKEN", "contract-test-token")
    headers = {"Authorization": "Bearer contract-test-token"}

    store = FileStore(tmp_path / "runs")
    started = threading.Event()
    release = threading.Event()
    call_count = 0

    def _fake_run_pipeline(repo_url: str, repo_sha: str, run_id: str, workspace_root: Path, artifacts_dir: Path, **kwargs):
        nonlocal call_count
        call_count += 1
        started.set()
        release.wait(timeout=5)
        summary = RunSummary(run_id=run_id, proposed=1, accepted=0, rejected=1, errored=0, blocked=False)
        manifest = RunManifest(
            run_id=run_id,
            repo_sha=repo_sha,
            provider_identity="contree",
            runtime_identity="test",
            mode="live",
        )
        store.save_run(manifest, summary)
        return summary

    monkeypatch.setattr(api_jobs, "verify_github_destination", lambda _url: None)
    monkeypatch.setattr(api_jobs, "run_pipeline", _fake_run_pipeline)

    app = create_app(store)
    tc = TestClient(app)
    payload = {
        "repo_url": "https://github.com/pallets/itsdangerous.git",
        "repo_sha": "096c8d42545d3b68ea21a4f890fb2b2d8979c0bd",
        "task_type": "B",
        "tasks": 1,
        "idempotency_key": "submit-1",
    }

    r1 = tc.post("/runs", json=payload, headers=headers)
    assert r1.status_code == 202
    body1 = r1.json()
    run_id = body1["run_id"]
    assert body1["deduplicated"] is False
    assert started.wait(timeout=2)

    # Duplicate submit while active must return the same run_id and not spawn a second worker
    r2 = tc.post("/runs", json=payload, headers=headers)
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["run_id"] == run_id
    assert body2["deduplicated"] is True
    assert call_count == 1

    release.set()
    for _ in range(50):
        detail = tc.get(f"/runs/{run_id}").json()
        if detail.get("job", {}).get("status") == "completed":
            break
        time.sleep(0.05)

    assert detail["job"]["status"] == "completed"
    assert detail["summary"]["proposed"] == 1
    assert detail["summary"]["accepted"] == 0
    assert detail["summary"]["rejected"] == 1


def test_interrupted_worker_reconciled_to_failed(tmp_store: FileStore):
    run_id = "run-interrupted-001"
    tmp_store.save_run(
        RunManifest(run_id=run_id, repo_sha="096c8d42545d3b68ea21a4f890fb2b2d8979c0bd", provider_identity="contree", runtime_identity="r", mode="live"),
        RunSummary(run_id=run_id),
    )
    job_path = tmp_store.root / run_id / "job.json"
    job_path.write_text(
        json.dumps(
            {
                "run_id": run_id,
                "status": "running",
                "repo_url": "https://github.com/pallets/itsdangerous.git",
                "repo_sha": "096c8d42545d3b68ea21a4f890fb2b2d8979c0bd",
                "task_type": "B",
                "tasks": 1,
                "worker_pid": 99999999,
            }
        ),
        encoding="utf-8",
    )

    tc = TestClient(create_app(tmp_store))
    res = tc.get(f"/runs/{run_id}")
    assert res.status_code == 200
    body = res.json()
    assert body["job"]["status"] == "failed"
    assert "interrupted" in body["job"]["error"].lower()
    assert body["summary"]["blocked"] is True
