"""Unit tests for B10 Orchestrator: state machine, retry routes, budgets, and error handling."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from factory.b0.config import BudgetConfig, FactoryConfig
from factory.b0.errors import (
    BudgetExhaustedError,
    FactoryError,
    ReplayMismatchError,
    SandboxInfraError,
    SecurityPolicyError,
)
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
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.b10 import Orchestrator


def _repo() -> RepoSpec:
    return RepoSpec(
        name="tinydb",
        url="https://github.com/msiemens/tinydb",
        sha="abcdef1",
        license="MIT",
        image_tag="python:3.12-slim",
        image_digest="",
        test_cmd="pytest",
        baseline_ok=True,
        baseline_duration_s=1.0,
    )


def _idea(title: str = "Fix tax") -> TaskIdea:
    return TaskIdea(
        task_type="A",
        title=title,
        rationale="covered",
        target_files=["src/a.py"],
        candidate=Candidate(file="src/a.py", symbol="f", start_line=1, end_line=3, loc=3),
    )


class _FakeIngestor:
    def __init__(self, fail: bool = False) -> None:
        self._fail = fail

    def ingest(self, url: str, sha: str, workspace_root: Path) -> RepoSpec:
        if self._fail:
            raise FactoryError("bad repo")
        return _repo()


class _FakeAnalyzer:
    def rank_candidates(self, repo_spec: RepoSpec) -> list[Candidate]:
        return [Candidate(file="src/a.py", symbol="f", start_line=1, end_line=3, loc=3)]


class _FakeProposer:
    def __init__(self) -> None:
        self.calls = 0

    def propose(self, repo_spec: RepoSpec, candidates: list[Candidate], count: int) -> list[TaskIdea]:
        self.calls += 1
        return [_idea(f"Idea {self.calls}-{i}") for i in range(count)]


class _FakeWriter:
    def write_spec(self, idea: TaskIdea, repo_spec: RepoSpec) -> TaskSpec:
        return TaskSpec(
            title=idea.title,
            description="Implement f",
            requirements=[],
            allowed_paths=["src/a.py"],
        )


class _FakeStubber:
    def build_stub_and_snapshot(self, spec: TaskSpec, repo_spec: RepoSpec) -> tuple[Patch, Snapshot]:
        return Patch(files={"src/a.py": "def f(): raise NotImplementedError"}), Snapshot(
            snapshot_id="s1", file_manifest=["src/a.py"], source_sha="abcdef1", stub_hash="h1"
        )


class _FakeSolver:
    def __init__(self) -> None:
        self.calls = 0

    def generate(self, idea: TaskIdea, spec: TaskSpec, snapshot: Snapshot, role: str) -> Patch:
        self.calls += 1
        return Patch(files={"src/a.py": "def f(): return 1"})


class _FakeTestGen:
    def __init__(self) -> None:
        self.repairs = 0

    def generate(self, idea: TaskIdea, spec: TaskSpec, snapshot: Snapshot) -> TestSuite:
        return TestSuite(files={"tests/test_a.py": "def test_f(): assert f() == 1"})

    def repair(self, spec: TaskSpec, snapshot: Snapshot, tests: TestSuite, arena: ArenaResult) -> TestSuite:
        self.repairs += 1
        return TestSuite(files={"tests/test_a.py": "def test_f(): assert f() == 1\n# repaired"})


class _FakeGates:
    def __init__(self, sequence: list[tuple[list[GateResult], ArenaResult | None]]) -> None:
        self._seq = list(sequence)
        self.calls = 0

    def verify(self, bundle: TaskBundle) -> tuple[list[GateResult], ArenaResult | None]:
        res = self._seq[min(self.calls, len(self._seq) - 1)]
        self.calls += 1
        return res


class _FakeEval:
    def __init__(self, exc: Exception | None = None) -> None:
        self._exc = exc

    def evaluate(self, bundle: TaskBundle, role: str) -> EvalResult:
        if self._exc is not None:
            raise self._exc
        return EvalResult(model=role, role=role, resolved=(role == "STRONG"))


class _FakeStore:
    def __init__(self) -> None:
        self.tasks: list[TaskBundle] = []
        self.manifest: RunManifest | None = None
        self.summary: RunSummary | None = None

    def save_task(self, bundle: TaskBundle) -> None:
        self.tasks.append(bundle)

    def save_run(self, manifest: RunManifest, summary: RunSummary) -> None:
        self.manifest = manifest
        self.summary = summary


def _orch(
    gates: Any,
    eval_harness: Any | None = None,
    ingestor: Any | None = None,
    tasks: int = 1,
    max_retries: int = 2,
) -> tuple[Orchestrator, _FakeStore, _FakeTestGen, _FakeSolver]:
    store = _FakeStore()
    test_gen = _FakeTestGen()
    solver = _FakeSolver()
    cfg = FactoryConfig(
        repo_url="https://github.com/msiemens/tinydb",
        repo_sha="abcdef1",
        tasks=tasks,
        budgets=BudgetConfig(max_retries_per_task=max_retries),
    )
    orch = Orchestrator(
        config=cfg,
        ingestor=ingestor or _FakeIngestor(),
        analyzer=_FakeAnalyzer(),
        proposer=_FakeProposer(),
        writer=_FakeWriter(),
        stubber=_FakeStubber(),
        solver=solver,
        test_gen=test_gen,
        gates=gates,
        eval_harness=eval_harness or _FakeEval(),
        store=store,
    )
    return orch, store, test_gen, solver


def _full_type_a_gates() -> list[GateResult]:
    return [
        GateResult(gate="G1", verdict="pass"),
        GateResult(gate="G2", verdict="skip", reason_code="G2_SKIP_TYPE_A"),
        GateResult(gate="G3", verdict="pass"),
        GateResult(gate="G4", verdict="pass"),
        GateResult(gate="G5", verdict="pass"),
        GateResult(gate="G6", verdict="pass"),
        GateResult(gate="G7", verdict="pass"),
    ]


def test_b10_successful_run_and_inconclusive_eval(tmp_path: Path) -> None:
    gates = _FakeGates([(_full_type_a_gates(), None)])
    orch, store, _, _ = _orch(gates, eval_harness=_FakeEval(exc=SandboxInfraError("eval down")))
    summary = orch.run("run-1", tmp_path)
    assert summary.accepted == 1
    assert summary.rejected == 0
    assert summary.errored == 0
    assert store.manifest is not None
    assert all(e.status == "infra_failed" and e.resolved is None for e in store.tasks[0].eval_results)


def test_b10_all_retry_routes_and_rejections(tmp_path: Path) -> None:
    # Arena repair -> pass
    arena_fail = ([GateResult(gate="G4", verdict="fail", reason_code="ARENA_SURVIVED")], ArenaResult(witness_refs=["w1"]))
    ok = (_full_type_a_gates(), None)
    orch, _, test_gen, _ = _orch(_FakeGates([arena_fail, ok]))
    assert orch.run("run-2", tmp_path).accepted == 1
    assert test_gen.repairs == 1

    # Non-witness spec retry (ARTIFACT_FAIL) -> regenerates ref_patch & tests
    art_fail = ([GateResult(gate="G1", verdict="fail", reason_code="ARTIFACT_FAIL")], None)
    orch_art, _, _, solver_art = _orch(_FakeGates([art_fail, ok]))
    assert orch_art.run("run-2b", tmp_path).accepted == 1
    assert solver_art.calls == 2

    # Candidate retry (DUPLICATE) -> picks new idea
    dup_fail = ([GateResult(gate="G5", verdict="fail", reason_code="DUPLICATE")], None)
    orch_dup, store_dup, _, _ = _orch(_FakeGates([dup_fail, ok]))
    assert orch_dup.run("run-2c", tmp_path).accepted == 1
    assert store_dup.tasks[0].idea.title != "Idea 1-0"

    # All-skip gate list must be rejected, not accepted
    all_skip = _FakeGates([([GateResult(gate="G2", verdict="skip")], None)])
    orch_skip, _, _, _ = _orch(all_skip)
    assert orch_skip.run("run-2d", tmp_path).rejected == 1

    # Non-retryable & exhausted retries -> rejected
    non_retry = _FakeGates([([GateResult(gate="G1", verdict="fail", reason_code="FATAL")], None)])
    assert _orch(non_retry)[0].run("run-3", tmp_path).rejected == 1

    always_ambig = _FakeGates([([GateResult(gate="G6", verdict="fail", reason_code="AMBIGUOUS_SPEC")], None)])
    assert _orch(always_ambig, max_retries=1)[0].run("run-4", tmp_path).rejected == 1


def test_b10_blocking_errors_pre_loop_error_and_validation(tmp_path: Path) -> None:
    class _BudgetGates:
        def verify(self, bundle: TaskBundle) -> tuple[list[GateResult], ArenaResult | None]:
            raise BudgetExhaustedError("out of tokens")

    orch, store, _, _ = _orch(_BudgetGates(), tasks=2)
    summary = orch.run("run-5", tmp_path)
    assert summary.errored == 1
    assert summary.blocked is True
    assert len(store.tasks) == 1

    # SecurityPolicyError in eval must block the run rather than swallow as infra_failed
    ok_gates = _FakeGates([(_full_type_a_gates(), None)])
    orch_sec, store_sec, _, _ = _orch(ok_gates, eval_harness=_FakeEval(exc=SecurityPolicyError("policy failed")))
    sec_summary = orch_sec.run("run-6", tmp_path)
    assert sec_summary.errored == 1
    assert sec_summary.blocked is True
    assert "SecurityPolicyError" in (store_sec.tasks[0].error or "")

    # Pre-loop ingest failure persists manifest and summary
    orch_pre, store_pre, _, _ = _orch(ok_gates, ingestor=_FakeIngestor(fail=True))
    pre_summary = orch_pre.run("run-7", tmp_path)
    assert pre_summary.errored == 1
    assert pre_summary.blocked is True
    assert store_pre.summary == pre_summary

    with pytest.raises(FactoryError):
        orch.run("", tmp_path)


def test_b10_propagates_run_id_and_usage_counters(tmp_path: Path) -> None:
    class _FakeLLM:
        tokens_used = 321

    class _FakeSandbox:
        op_count = 7

    ok_gates = _FakeGates([([GateResult(gate="G1", verdict="pass")], None)])
    orch, store, _, _ = _orch(ok_gates)
    orch._llm = _FakeLLM()
    orch._sandbox = _FakeSandbox()

    summary = orch.run("run-usage", tmp_path)
    assert summary.tokens_used == 321
    assert summary.sandbox_ops_used == 7
    assert store.tasks[0].run_id == "run-usage"
