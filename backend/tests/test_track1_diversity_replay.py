"""Regression tests for Track 1: Replay determinism, G5 diversity, and lazy SOLVER_B generation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from factory.b0.config import FactoryConfig, ModelConfig
from factory.b0.contracts import LLMClient, LLMResult, SandboxRunner
from factory.b0.schemas import (
    Candidate,
    GateResult,
    Patch,
    RepoSpec,
    RunManifest,
    RunSummary,
    SandboxResult,
    Snapshot,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.b1.client import canonical_request_hash
from factory.b5 import TaskProposer
from factory.b7 import SolutionGenerator
from factory.gates.base import GateContext
from factory.gates.dedupe import DedupeGate
from factory.gates.fail_pass import FailPassGate
from factory.gates.pipeline import GatePipeline
from factory.gates.second_solution import SecondSolutionGate
from factory.pipeline import (
    _GatesAdapter,
    _ProposerAdapter,
    _RepoOverlaySandbox,
    _SolverAdapter,
    _StubberAdapter,
    _WriterAdapter,
    build_factory_config,
)
from factory.storage.store import FileStore


class _MemoryJournalLLM(LLMClient):
    def __init__(self, journal_path: Path, replay_mode: bool = False) -> None:
        self.journal_path = journal_path
        self.replay_mode = replay_mode
        self.call_count = 0
        self.tokens_used = 0
        self.calls: list[dict[str, Any]] = []
        self.role_calls: dict[str, int] = {}
        if replay_mode and journal_path.exists():
            self.recorded = [json.loads(line) for line in journal_path.read_text().splitlines() if line.strip()]
        else:
            self.recorded = []

    def complete(
        self,
        role: str,
        messages: list[dict[str, str]],
        schema: type[BaseModel] | None = None,
    ) -> LLMResult:
        schema_name = getattr(schema, "__name__", str(schema)) if schema else None
        req_hash = canonical_request_hash(
            {"kind": "complete", "role": role, "model": "mock", "messages": messages, "schema": schema_name}
        )
        self.call_count += 1
        self.role_calls[role] = self.role_calls.get(role, 0) + 1

        if self.replay_mode:
            if not self.recorded:
                raise RuntimeError(f"Replay journal exhausted on call {self.call_count} for {role}")
            entry = self.recorded.pop(0)
            if entry["request_hash"] != req_hash:
                raise RuntimeError(
                    f"ReplayMismatchError: expected {entry['request_hash']} but got {req_hash} for role {role}"
                )
            res = LLMResult.model_validate(entry["result"])
            return res

        # Generate mock response
        parsed: Any = None
        content = "{}"
        if role == "PROPOSER":
            parsed = {
                "ideas": [
                    {
                        "task_type": "B",
                        "title": f"Idea based on {len(self.calls)}",
                        "rationale": "Test rationale",
                        "target_files": ["pkg/mod.py"],
                    }
                ]
            }
            content = json.dumps(parsed)
        elif role == "WRITER":
            parsed = {
                "task_id": "task-001",
                "title": "Spec title",
                "description": "Spec description",
                "interface": [{"name": "foo", "signature": "def foo()"}],
                "allowed_paths": ["pkg/mod.py"],
                "requirements": [{"id": "REQ-1", "text": "Must do foo"}],
                "edge_cases": ["None"],
            }
            content = json.dumps(parsed)
        elif role in ("SOLVER_A", "SOLVER_B"):
            parsed = {"files": {"pkg/mod.py": "def foo(): return 42\n"}}
            content = json.dumps(parsed)
        elif role == "TEST_GEN":
            parsed = {
                "files": {"tests/test_foo.py": "def test_foo(): assert foo() == 42\n"},
                "test_ids": ["tests.test_foo::test_foo"],
                "requirement_map": {"REQ-1": ["tests.test_foo::test_foo"]},
            }
            content = json.dumps(parsed)

        result = LLMResult(
            role=role,
            model="mock",
            content=content,
            parsed=parsed,
            tokens_in=10,
            tokens_out=20,
            call_index=self.call_count,
            request_hash=req_hash,
        )
        self.calls.append({"request_hash": req_hash, "result": result.model_dump(mode="json")})
        self.journal_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.journal_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"call_index": self.call_count, "kind": "complete", "request_hash": req_hash, "result": result.model_dump(mode="json")}) + "\n")
        return result

    def embed(self, role: str, texts: list[str]) -> Any:
        raise NotImplementedError


def test_replay_determinism_across_runs_with_new_artifacts(tmp_path: Path) -> None:
    """Run A records proposal inputs; Run B adds new task; replaying Run A must load recorded inputs."""
    from factory.b10.orchestrator import Orchestrator
    from factory.inputs import RunInputs, gather_run_inputs, load_run_inputs, record_run_inputs

    artifacts_dir = tmp_path / "artifacts"
    artifacts_dir.mkdir(parents=True)
    repo_dir = tmp_path / "repo"
    (repo_dir / "pkg").mkdir(parents=True)
    (repo_dir / "pkg" / "mod.py").write_text("def foo(): return 0\n", encoding="utf-8")

    repo_spec = RepoSpec(
        name="testrepo",
        url="https://github.com/example/testrepo",
        sha="abcdef123456",
        license="MIT",
        image_tag="test-image",
        image_digest="sha256:test",
        test_cmd="pytest",
        baseline_ok=True,
        baseline_duration_s=0.5,
        local_path=str(repo_dir),
    )
    candidates = [
        Candidate(
            file="pkg/mod.py",
            symbol="foo",
            kind="function",
            start_line=1,
            end_line=2,
            loc=2,
            score=1.0,
            coverage_pct=100.0,
            covered_by=["test_foo"],
        )
    ]

    # Run A
    journal_a = artifacts_dir / "runs" / "run_A" / "llm.jsonl"
    llm_a = _MemoryJournalLLM(journal_a, replay_mode=False)

    inputs_a = gather_run_inputs(artifacts_dir, repo_spec)
    record_run_inputs(artifacts_dir, "run_A", inputs_a)

    proposer_a = _ProposerAdapter(TaskProposer(llm_a), task_type="B", run_inputs=inputs_a)
    ideas_a = proposer_a.propose(repo_spec, candidates, count=1)
    assert len(ideas_a) == 1

    # Fake saving an accepted task from Run A
    store = FileStore(artifacts_dir)
    bundle_a = TaskBundle(
        run_id="run_A",
        task_id="task-001",
        idea=ideas_a[0],
        spec=TaskSpec(
            title="Feature A",
            description="Description A",
            interface=[{"name": "foo", "signature": "def foo()", "file": "pkg/mod.py", "stub_body": "pass"}],
            allowed_paths=["pkg/mod.py"],
            requirements=[{"id": "REQ-1", "text": "Do foo"}],
        ),
        gate_results=[GateResult(gate=f"G{i}", verdict="pass", attempt_number=1) for i in range(1, 8)],
    )
    store.save_task(bundle_a)

    # Run B runs later and adds another accepted task
    bundle_b = TaskBundle(
        run_id="run_B",
        task_id="task-001",
        idea=TaskIdea(
            task_type="B",
            title="Feature B which is brand new",
            rationale="Rationale B",
            target_files=["pkg/mod.py"],
        ),
        spec=TaskSpec(
            title="Feature B which is brand new",
            description="Description B",
            interface=[{"name": "bar", "signature": "def bar()", "file": "pkg/mod.py", "stub_body": "pass"}],
            allowed_paths=["pkg/mod.py"],
            requirements=[{"id": "REQ-1", "text": "Do bar"}],
        ),
        gate_results=[GateResult(gate=f"G{i}", verdict="pass", attempt_number=1) for i in range(1, 8)],
    )
    store.save_task(bundle_b)

    # Now replay Run A with Run B present in artifacts_dir!
    journal_a_replay = artifacts_dir / "runs" / "run_A" / "llm.jsonl"
    llm_replay = _MemoryJournalLLM(journal_a_replay, replay_mode=True)

    loaded_inputs = load_run_inputs(artifacts_dir, source_run_id="run_A")
    assert loaded_inputs is not None
    # Verify loaded inputs only have Run A's original inputs, not Feature B
    assert "Feature B which is brand new" not in loaded_inputs.existing_titles

    proposer_replay = _ProposerAdapter(TaskProposer(llm_replay), task_type="B", run_inputs=loaded_inputs)
    ideas_replay = proposer_replay.propose(repo_spec, candidates, count=1)
    assert len(ideas_replay) == 1
    assert ideas_replay[0].title == ideas_a[0].title
    # Replay journal consumed with 0 mismatch!
    assert len(llm_replay.recorded) == 0


def test_g5_diversity_rejects_renamed_task_and_accepts_different_task() -> None:
    """G5 rejects renamed duplicate of existing spec and accepts genuinely different behavior."""
    existing_specs = [
        "Add custom table name validation in TinyDB.table method\nValidate that table names are non-empty strings and reject invalid names."
    ]
    existing_symbols = [{"TinyDB.table"}]

    renamed_spec = TaskSpec(
        title="Implement table name validation for TinyDB tables",
        description="Validate table names in TinyDB.table to reject empty names or bad strings.",
        interface=[{"name": "TinyDB.table", "signature": "def table(name: str)", "file": "tinydb/database.py", "stub_body": "pass"}],
        allowed_paths=["tinydb/database.py"],
        requirements=[{"id": "REQ-1", "text": "Reject empty or non-string table names."}],
    )
    bundle_dup = TaskBundle(
        task_id="task-002",
        idea=TaskIdea(
            task_type="B",
            title="Implement table name validation for TinyDB tables",
            rationale="Same",
            target_files=["tinydb/database.py"],
            candidate=Candidate(file="tinydb/database.py", symbol="TinyDB.table", kind="method", start_line=1, end_line=10, loc=10, score=1.0),
        ),
        spec=renamed_spec,
    )

    different_spec = TaskSpec(
        title="Add query composition support in QueryInstance",
        description="Allow logical inversion and chaining of query instances with custom predicate evaluation.",
        interface=[{"name": "QueryInstance.__invert__", "signature": "def __invert__(self)", "file": "tinydb/queries.py", "stub_body": "pass"}],
        allowed_paths=["tinydb/queries.py"],
        requirements=[{"id": "REQ-1", "text": "Invert truth value of query match."}],
    )
    bundle_diff = TaskBundle(
        task_id="task-003",
        idea=TaskIdea(
            task_type="B",
            title="Add query composition support in QueryInstance",
            rationale="Different",
            target_files=["tinydb/queries.py"],
            candidate=Candidate(file="tinydb/queries.py", symbol="QueryInstance.__invert__", kind="method", start_line=1, end_line=10, loc=10, score=1.0),
        ),
        spec=different_spec,
    )

    gate = DedupeGate(threshold=0.80)

    ctx_dup = GateContext(
        bundle=bundle_dup,
        sandbox=None,  # type: ignore
        llm=None,  # type: ignore
        existing_specs=existing_specs,
        existing_symbols=existing_symbols,
    )
    res_dup = gate.run(ctx_dup)
    assert res_dup.verdict == "fail", f"Expected duplicate to fail G5, got: {res_dup}"
    assert res_dup.reason_code == "G5_DUPLICATE_SPEC"

    ctx_diff = GateContext(
        bundle=bundle_diff,
        sandbox=None,  # type: ignore
        llm=None,  # type: ignore
        existing_specs=existing_specs,
        existing_symbols=existing_symbols,
    )
    res_diff = gate.run(ctx_diff)
    assert res_diff.verdict == "pass", f"Expected different task to pass G5, got: {res_diff}"


def test_solver_b_called_lazily_at_g7_not_for_earlier_failures() -> None:
    """Candidates rejected at G1-G6 must never call SOLVER_B; only G7 generates it."""
    bundle = TaskBundle(
        task_id="task-001",
        idea=TaskIdea(task_type="B", title="Test Idea", rationale="R", target_files=["src/mod.py"]),
        spec=TaskSpec(
            title="Spec",
            description="Desc",
            interface=[{"name": "func", "signature": "def func()", "file": "src/mod.py", "stub_body": "pass"}],
            allowed_paths=["src/mod.py"],
            requirements=[{"id": "REQ-1", "text": "Req"}],
        ),
        stub_patch=Patch(files={"src/mod.py": "def func(): pass\n"}),
        reference_patch=Patch(files={"src/mod.py": "def func(): return 1\n"}),
        tests=TestSuite(files={"tests/test_mod.py": "def test_func(): assert func() == 1\n"}, test_ids=["test_func"]),
    )

    class MockSandbox:
        def run(self, image, overlay, cmd, timeout_s, trusted_tests=None):
            # Simulate G1 failure: stub passed tests instead of failing
            return SandboxResult(exit_code=0, tests={"test_func": "passed"})

    class MockLLM(LLMClient):
        def __init__(self) -> None:
            self.solver_b_calls = 0

        def complete(self, role, messages, schema=None):
            if role == "SOLVER_B":
                self.solver_b_calls += 1
            return LLMResult(role=role, model="mock", content='{"files":{"src/mod.py":"def func(): return 1"}}', parsed={"files":{"src/mod.py":"def func(): return 1"}})

        def embed(self, role, texts):
            raise NotImplementedError

    mock_llm = MockLLM()
    solver_gen = SolutionGenerator(mock_llm)
    sb = MockSandbox()

    class MockStubber:
        last_snapshot = Snapshot(
            snapshot_id="snap",
            file_manifest=["src/mod.py"],
            source_sha="123",
            stub_hash="abc",
        )
        last_source_files = {}

    gp = GatePipeline([FailPassGate(), SecondSolutionGate()])
    adapter = _GatesAdapter(
        pipeline=gp,
        sandbox=sb,  # type: ignore
        llm=mock_llm,
        image="test",
        test_cmd="pytest",
        solver=solver_gen,
        stubber=MockStubber(),  # type: ignore
    )

    results, _ = adapter.verify(bundle)
    assert any(r.gate == "G1" and r.verdict == "fail" for r in results)
    # G1 failed, so G7 was not reached: SOLVER_B MUST NOT HAVE BEEN CALLED!
    assert mock_llm.solver_b_calls == 0
