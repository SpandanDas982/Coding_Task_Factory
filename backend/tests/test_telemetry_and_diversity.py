"""Regression tests for live execution telemetry and G5 diversity persistence."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from factory.api import jobs as api_jobs
from factory.api.app import create_app
from factory.api.schemas import CreateRunRequest
from factory.b0.config import BudgetConfig, FactoryConfig
from factory.b0.schemas import (
    ArenaResult,
    Candidate,
    EvalResult,
    GateResult,
    Patch,
    RepoSpec,
    RunManifest,
    RunSummary,
    Snapshot,
    Signature,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.b10.orchestrator import Orchestrator
from factory.gates.base import GateContext
from factory.gates.dedupe import DedupeGate
from factory.storage.store import FileStore


class _FakeSandbox:
    def __init__(self, op_count: int = 7) -> None:
        self.op_count = op_count
        self.total_duration_s = 1.25


class _FakeLLM:
    def __init__(self, tokens_used: int = 321) -> None:
        self.tokens_used = tokens_used
        self.role_tokens = {"PROPOSER": tokens_used}
        self.role_durations = {"PROPOSER": 0.5}
        self.provider_time_s = 0.5

    def embed(self, role: str, texts: list[str]) -> SimpleNamespace:
        # Return distinct unit vectors for each text
        vectors = []
        for idx, _ in enumerate(texts):
            vec = [0.0] * len(texts)
            vec[idx] = 1.0
            vectors.append(vec)
        return SimpleNamespace(vectors=vectors)


def _make_orchestrator(tmp_path: Path, events: list[dict[str, object]]) -> Orchestrator:
    repo_spec = RepoSpec(
        name="example-repo",
        url="https://github.com/example/repo.git",
        sha="0" * 40,
        license="MIT",
        image_tag="py312:latest",
        image_digest="sha256:abc",
        test_cmd="pytest -q",
        baseline_ok=True,
        baseline_duration_s=0.5,
        runtime_provider="contree",
        immutable_runtime_id="py312",
        dependency_hash="abc",
    )
    cand = Candidate(file="pkg/mod.py", symbol="fn", kind="function", start_line=1, end_line=10, loc=10)
    idea = TaskIdea(task_type="B", title="Add helper", rationale="Helpful", target_files=["pkg/mod.py"], candidate=cand)
    spec = TaskSpec(
        task_type="B",
        title="Add helper",
        description="Add helper function",
        interface=[Signature(file="pkg/mod.py", name="fn", signature="def fn() -> int", stub_body="raise NotImplementedError")],
        requirements=[],
    )
    snap = Snapshot(snapshot_id="snap-1", file_manifest=[], source_sha="0" * 40, stub_hash="abc")
    patch = Patch(files={"pkg/mod.py": "def fn() -> int:\n    return 1\n"})
    tests = TestSuite(files={"tests/test_fn.py": "def test_fn():\n    assert True\n"})

    return Orchestrator(
        config=FactoryConfig(
            repo_url=repo_spec.url,
            repo_sha=repo_spec.sha,
            task_type="B",
            tasks=1,
            budgets=BudgetConfig(),
        ),
        ingestor=SimpleNamespace(ingest=lambda *a, **kw: repo_spec),
        analyzer=SimpleNamespace(rank_candidates=lambda *a, **kw: [cand]),
        proposer=SimpleNamespace(propose=lambda *a, **kw: [idea]),
        writer=SimpleNamespace(write_spec=lambda *a, **kw: spec),
        stubber=SimpleNamespace(build_stub_and_snapshot=lambda *a, **kw: (patch, snap)),
        solver=SimpleNamespace(generate=lambda *a, **kw: patch),
        test_gen=SimpleNamespace(generate=lambda *a, **kw: tests),
        gates=SimpleNamespace(
            verify=lambda bundle: (
                [
                    GateResult(gate="G1", verdict="pass"),
                    GateResult(gate="G2", verdict="pass"),
                    GateResult(gate="G3", verdict="pass"),
                    GateResult(gate="G4", verdict="pass"),
                    GateResult(gate="G5", verdict="pass"),
                    GateResult(gate="G6", verdict="pass"),
                    GateResult(gate="G7", verdict="pass"),
                ],
                ArenaResult(
                    outcomes={
                        "alt_1": "killed",
                        "alt_2": "survived",
                        "alt_3": "invalid",
                    }
                ),
            )
        ),
        eval_harness=SimpleNamespace(
            evaluate=lambda bundle, role: EvalResult(
                model=role,
                role=role,
                resolved=True,
                status="completed",
                tokens_used=10,
                time_s=0.1,
            )
        ),
        store=FileStore(tmp_path / "runs"),
        llm=_FakeLLM(tokens_used=321),
        sandbox=_FakeSandbox(op_count=7),
        progress_callback=events.append,
    )


def test_orchestrator_emits_full_stage_telemetry_and_op_count(tmp_path: Path) -> None:
    events: list[dict[str, object]] = []
    orch = _make_orchestrator(tmp_path, events)
    summary = orch.run("run-telemetry-001", tmp_path / "ws")

    assert summary.accepted == 1
    stages = [e.get("stage") for e in events if e.get("stage")]
    for expected in (
        "ingesting",
        "analyzing",
        "proposing",
        "generating",
        "spec_writing",
        "stubbing",
        "reference_solving",
        "test_generation",
        "validating",
        "evaluating",
        "persisting",
    ):
        assert expected in stages, f"Missing stage {expected} in {stages}"

    # Verify op_count (not ops_used) is reported and ArenaResult outcomes are formatted
    assert any(e.get("sandbox_ops") == 7 for e in events)
    assert any(e.get("tokens_used") == 321 for e in events)
    assert any(e.get("arena_status") == "1 killed / 1 survived" for e in events)


def test_job_worker_persists_heartbeat_and_terminal_state(tmp_path: Path, monkeypatch) -> None:
    store = FileStore(tmp_path / "runs")
    mgr = api_jobs.RunJobManager(store, workspace_root=tmp_path / "ws")

    def _fake_pipeline(repo_url, repo_sha, run_id, workspace_root, artifacts_dir, **kwargs):
        cb = kwargs["progress_callback"]
        cb({"stage": "analyzing", "current_operation": "Analyzing AST", "sandbox_ops": 3, "tokens_used": 100, "event": "Analyzing AST"})
        cb({"stage": "validating", "current_gate": "G4", "sandbox_ops": 5, "tokens_used": 250, "event": "Running G4"})
        manifest = RunManifest(run_id=run_id, repo_sha=repo_sha, provider_identity="contree", runtime_identity="py312", mode="live")
        summary = RunSummary(run_id=run_id, proposed=1, accepted=1, sandbox_ops_used=5, tokens_used=250)
        store.save_run(manifest, summary)
        return summary

    monkeypatch.setattr(api_jobs, "verify_github_destination", lambda _url: None)
    monkeypatch.setattr(api_jobs, "run_pipeline", _fake_pipeline)

    resp = mgr.submit_run(
        CreateRunRequest(
            repo_url="https://github.com/example/repo.git",
            repo_sha="0" * 40,
            task_type="B",
            tasks=1,
        )
    )
    # Wait for worker completion
    for _ in range(50):
        job = mgr.load_and_reconcile_job(resp.run_id)
        if job and job.status == "completed":
            break
        import time
        time.sleep(0.05)

    assert job is not None
    assert job.status == "completed"
    assert job.heartbeat_at is not None
    assert job.last_activity_at is not None
    assert job.sandbox_ops == 5
    assert job.tokens_used == 250
    assert "analyzing" in job.completed_stages
    assert "validating" in job.completed_stages
    assert "Running G4" in job.events


def test_dedupe_preserves_genuine_refs_and_diversity_api(tmp_path: Path) -> None:
    store = FileStore(tmp_path / "runs")
    run_id = "run-div-001"
    manifest = RunManifest(run_id=run_id, repo_sha="deadbeef1234", provider_identity="contree", runtime_identity="py312", mode="live")
    summary = RunSummary(run_id=run_id, proposed=1, accepted=1)
    store.save_run(manifest, summary)

    gate = DedupeGate()
    bundle = TaskBundle(
        run_id=run_id,
        task_id="task-001",
        idea=TaskIdea(task_type="B", title="New feature", rationale="r", target_files=["pkg/mod.py"]),
        spec=TaskSpec(task_type="B", title="New feature", description="desc", interface=[Signature(file="pkg/mod.py", name="bar", signature="def bar()", stub_body="raise NotImplementedError")], requirements=[]),
    )
    ctx = GateContext(
        bundle=bundle,
        sandbox=_FakeSandbox(),
        llm=_FakeLLM(),
        existing_specs=["Old feature\nold desc"],
        existing_symbols=[{"foo"}],
        existing_refs=[("prior-run-99", "task-002")],
    )
    res = gate.run(ctx)
    assert res.verdict == "pass"
    assert len(gate.last_comparisons) == 1
    comp = gate.last_comparisons[0]
    assert comp["compared_run_id"] == "prior-run-99"
    assert comp["compared_task_id"] == "task-002"

    # Persist to canonical FileStore run_dir and verify via GET /runs/{run_id}/diversity
    div_path = store._run_dir(run_id) / "diversity.json"
    div_path.write_text(
        json.dumps({"run_id": run_id, "evidence_status": "recorded", "comparisons": gate.last_comparisons}),
        encoding="utf-8",
    )

    tc = TestClient(create_app(store))
    api_res = tc.get(f"/runs/{run_id}/diversity")
    assert api_res.status_code == 200
    body = api_res.json()
    assert body["evidence_status"] == "recorded"
    assert len(body["comparisons"]) == 1
    assert body["comparisons"][0]["compared_run_id"] == "prior-run-99"
    assert body["comparisons"][0]["compared_task_id"] == "task-002"


def test_proposer_excludes_examples_and_diversifies_src_candidates() -> None:
    from factory.b5 import TaskProposer

    captured_candidates: list[dict] = []

    class _FakeProposerLLM:
        def complete(self, role: str, messages: list[dict], schema=None):
            payload = json.loads(messages[-1]["content"])
            captured_candidates.extend(payload["candidates"])
            return SimpleNamespace(
                content=json.dumps(
                    {
                        "ideas": [
                            {
                                "task_type": "B",
                                "title": "Add formatter option",
                                "rationale": "Helpful",
                                "target_files": ["src/click/formatting.py"],
                            }
                        ]
                    }
                ),
                parsed=None,
            )

    proposer = TaskProposer(_FakeProposerLLM())
    cands = [
        Candidate(file="examples/aliases/aliases.py", symbol="Config.read_config", kind="method", start_line=1, end_line=10, loc=10, score=1.0),
        Candidate(file="src/click/formatting.py", symbol="HelpFormatter", kind="class", start_line=1, end_line=50, loc=50, score=0.7),
        Candidate(file="src/click/types.py", symbol="ParamType", kind="class", start_line=1, end_line=50, loc=50, score=0.6),
    ]
    ideas = proposer.propose(cands, "B", quota=1, existing_titles=["Old Config.read_config"])
    assert len(ideas) == 1
    assert all(not c["file"].startswith("examples/") for c in captured_candidates)
    assert captured_candidates[0]["file"].startswith("src/")

