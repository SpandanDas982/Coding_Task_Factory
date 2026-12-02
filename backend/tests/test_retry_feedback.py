"""Regression tests for actionable, sanitized solver feedback on Type B retries."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from factory.b0.config import BudgetConfig, FactoryConfig
from factory.b0.schemas import (
    EvalResult,
    GateResult,
    Patch,
    RepoSpec,
    Requirement,
    SandboxResult,
    Snapshot,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.b10.orchestrator import Orchestrator
from factory.gates.base import GateContext
from factory.gates.fail_pass import FailPassGate
from factory.storage.store import FileStore


def test_g1_retry_passes_sanitized_diagnostic_to_scripted_solver(tmp_path: Path) -> None:
    store = FileStore(tmp_path / "artifacts")
    cfg = FactoryConfig(
        repo_url="https://github.com/pallets/itsdangerous",
        repo_sha="672971d66a2ef9f85151e53283113f33d642dabd",
        task_type="B",
        tasks=1,
        budgets=BudgetConfig(max_retries_per_task=2),
    )

    class _FakeIngestor:
        def ingest(self, *a: Any, **kw: Any) -> RepoSpec:
            return RepoSpec(
                name="itsdangerous",
                url=cfg.repo_url,
                sha=cfg.repo_sha,
                local_path=str(tmp_path),
                license="BSD-3-Clause",
                image_tag="py312",
                image_digest="sha256:test",
                test_cmd="pytest -q",
                baseline_ok=True,
                baseline_duration_s=0.1,
            )

    class _FakeAnalyzer:
        def rank_candidates(self, *a: Any, **kw: Any) -> list[Any]:
            return []

    class _FakeProposer:
        def propose(self, *a: Any, **kw: Any) -> list[TaskIdea]:
            return [
                TaskIdea(
                    candidate_id="cand-1",
                    task_type="B",
                    title="Add error context",
                    rationale="Debugging context",
                    target_files=["src/itsdangerous/exc.py"],
                )
            ]

    class _FakeWriter:
        def write_spec(self, idea: TaskIdea, repo_spec: Any) -> TaskSpec:
            return TaskSpec(
                task_id="task-001",
                title=idea.title,
                description="Add context to BadSignature",
                allowed_paths=["src/itsdangerous/exc.py"],
                requirements=[Requirement(id="R1", text="Add optional context dict to BadSignature.__init__")],
            )

    class _FakeStubber:
        def build_stub_and_snapshot(self, spec: TaskSpec, repo_spec: Any) -> tuple[Patch, Snapshot]:
            return (
                Patch(files={"src/itsdangerous/exc.py": "raise NotImplementedError\n"}),
                Snapshot(
                    snapshot_id="snap-1",
                    file_manifest=["src/itsdangerous/exc.py"],
                    source_sha=cfg.repo_sha,
                    stub_hash="def",
                ),
            )

    seen_feedback: list[str | None] = []

    class _ScriptedSolver:
        def generate(
            self,
            idea: TaskIdea,
            spec: TaskSpec,
            snapshot: Snapshot,
            role: str = "SOLVER_A",
            feedback: str | None = None,
        ) -> Patch:
            seen_feedback.append(feedback)
            if feedback and "BadData.__init__()" in feedback:
                return Patch(files={"src/itsdangerous/exc.py": "GOOD_REF"})
            return Patch(files={"src/itsdangerous/exc.py": "BAD_REF"})

    class _FakeTestGen:
        def generate(self, idea: TaskIdea, spec: TaskSpec, snapshot: Snapshot) -> TestSuite:
            return TestSuite(
                files={"tests/test_secret_hidden.py": "def test_ctx():\n    assert SECRET_ASSERTION == 1\n"},
                expected_node_ids=["tests/test_secret_hidden.py::test_ctx"],
            )

    class _ScriptedSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            content = overlay.files.get("src/itsdangerous/exc.py", "")
            if "GOOD_REF" in content:
                return SandboxResult(
                    exit_code=0,
                    tests={"tests.test_secret_hidden::test_ctx": "passed"},
                    actual_test_ids=["tests.test_secret_hidden::test_ctx"],
                )
            if "BAD_REF" in content:
                return SandboxResult(
                    exit_code=1,
                    tests={"tests.test_secret_hidden::test_ctx": "failed"},
                    actual_test_ids=["tests.test_secret_hidden::test_ctx"],
                    stdout_tail=(
                        "tests/test_secret_hidden.py:2: in test_ctx\n"
                        "    assert SECRET_ASSERTION == 1\n"
                        "src/itsdangerous/exc.py:26: TypeError\n"
                        "E       TypeError: BadData.__init__() takes 2 positional arguments but 3 were given\n"
                    ),
                )
            return SandboxResult(
                exit_code=1,
                tests={"tests.test_secret_hidden::test_ctx": "failed"},
                actual_test_ids=["tests.test_secret_hidden::test_ctx"],
            )

    sandbox = _ScriptedSandbox()

    class _G1OnlyPipeline:
        def verify(self, bundle: TaskBundle) -> tuple[list[GateResult], None]:
            ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=None)
            g1 = FailPassGate().run(ctx)
            if g1.verdict != "pass":
                return [g1], None
            return [
                g1,
                GateResult(gate="G2", verdict="pass"),
                GateResult(gate="G3", verdict="pass"),
                GateResult(gate="G4", verdict="pass"),
                GateResult(gate="G5", verdict="pass"),
                GateResult(gate="G6", verdict="pass"),
                GateResult(gate="G7", verdict="pass"),
            ], None

    class _FakeEval:
        def evaluate(self, bundle: Any, role: str, *a: Any, **kw: Any) -> EvalResult:
            return EvalResult(role=role, model="scripted", resolved=True, status="completed")

    orch = Orchestrator(
        config=cfg,
        ingestor=_FakeIngestor(),
        analyzer=_FakeAnalyzer(),
        proposer=_FakeProposer(),
        writer=_FakeWriter(),
        stubber=_FakeStubber(),
        solver=_ScriptedSolver(),
        test_gen=_FakeTestGen(),
        gates=_G1OnlyPipeline(),
        eval_harness=_FakeEval(),
        store=store,
    )
    summary = orch.run(run_id="retry-fb-001", workspace_root=tmp_path / "ws")
    assert summary.accepted == 1
    assert len(seen_feedback) == 2
    assert seen_feedback[0] is None
    fb = seen_feedback[1]
    assert fb is not None
    assert "G1_REFERENCE_FAILED" in fb
    assert "BadData.__init__() takes 2 positional arguments but 3 were given" in fb
    assert "test_secret_hidden" not in fb
    assert "SECRET_ASSERTION" not in fb


def test_production_solver_adapter_forwards_retry_diagnostic(tmp_path: Path) -> None:
    import json
    from factory.b0.schemas import LLMResult
    from factory.b7 import SolutionGenerator
    from factory.pipeline import _SolverAdapter

    store = FileStore(tmp_path / "artifacts")
    cfg = FactoryConfig(
        repo_url="https://github.com/pallets/itsdangerous",
        repo_sha="672971d66a2ef9f85151e53283113f33d642dabd",
        task_type="B",
        tasks=1,
        budgets=BudgetConfig(max_retries_per_task=2),
    )

    class _FakeIngestor:
        def ingest(self, *a: Any, **kw: Any) -> RepoSpec:
            return RepoSpec(
                name="itsdangerous",
                url=cfg.repo_url,
                sha=cfg.repo_sha,
                local_path=str(tmp_path),
                license="BSD-3-Clause",
                image_tag="py312",
                image_digest="sha256:test",
                test_cmd="pytest -q",
                baseline_ok=True,
                baseline_duration_s=0.1,
            )

    class _FakeAnalyzer:
        def rank_candidates(self, *a: Any, **kw: Any) -> list[Any]:
            return []

    class _FakeProposer:
        def propose(self, *a: Any, **kw: Any) -> list[TaskIdea]:
            return [
                TaskIdea(
                    candidate_id="cand-1",
                    task_type="B",
                    title="Add error context",
                    rationale="Debugging context",
                    target_files=["src/itsdangerous/exc.py"],
                )
            ]

    class _FakeWriter:
        def write_spec(self, idea: TaskIdea, repo_spec: Any) -> TaskSpec:
            return TaskSpec(
                task_id="task-001",
                title=idea.title,
                description="Add context to BadSignature",
                allowed_paths=["src/itsdangerous/exc.py"],
                requirements=[Requirement(id="R1", text="Add optional context dict to BadSignature.__init__")],
            )

    class _StubStubber:
        def __init__(self) -> None:
            self.last_source_files: dict[str, str] = {}
            self.last_stub_patch = Patch(
                files={
                    "src/itsdangerous/exc.py": (
                        "class BadData(Exception):\n"
                        "    def __init__(self, message: str): pass\n"
                        "class BadSignature(BadData):\n"
                        "    def __init__(self, message: str, payload=None): raise NotImplementedError\n"
                    )
                }
            )

        def build_stub_and_snapshot(self, spec: TaskSpec, repo_spec: Any) -> tuple[Patch, Snapshot]:
            return (
                self.last_stub_patch,
                Snapshot(
                    snapshot_id="snap-1",
                    file_manifest=["src/itsdangerous/exc.py"],
                    source_sha=cfg.repo_sha,
                    stub_hash="def",
                ),
            )

    stubber_adapter = _StubStubber()

    solver_requests: list[dict[str, Any]] = []

    class _StubLLM:
        def complete(self, role: str, messages: list[dict[str, str]], schema: Any = None) -> LLMResult:
            payload = json.loads(messages[1]["content"])
            solver_requests.append(payload)
            fb = payload.get("feedback") or ""
            if "BadData.__init__()" in fb:
                patch = {"files": {"src/itsdangerous/exc.py": "GOOD_REF"}}
            else:
                patch = {"files": {"src/itsdangerous/exc.py": "BAD_REF"}}
            return LLMResult(role=role, model="stub", content=json.dumps(patch), parsed=patch, tokens_used=10)

    solver_adapter = _SolverAdapter(SolutionGenerator(_StubLLM()), stubber_adapter)

    class _FakeTestGen:
        def generate(self, idea: TaskIdea, spec: TaskSpec, snapshot: Snapshot) -> TestSuite:
            return TestSuite(
                files={"tests/test_secret_hidden.py": "def test_ctx():\n    assert SECRET_ASSERTION == 1\n"},
                expected_node_ids=["tests/test_secret_hidden.py::test_ctx"],
            )

    class _ScriptedSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            content = overlay.files.get("src/itsdangerous/exc.py", "")
            if "GOOD_REF" in content:
                return SandboxResult(
                    exit_code=0,
                    tests={"tests.test_secret_hidden::test_ctx": "passed"},
                    actual_test_ids=["tests.test_secret_hidden::test_ctx"],
                )
            return SandboxResult(
                exit_code=1,
                tests={"tests.test_secret_hidden::test_ctx": "failed"},
                actual_test_ids=["tests.test_secret_hidden::test_ctx"],
                stdout_tail=(
                    "tests/test_secret_hidden.py:2: in test_ctx\n"
                    "    assert SECRET_ASSERTION == 1\n"
                    "src/itsdangerous/exc.py:26: TypeError\n"
                    "E       TypeError: BadData.__init__() takes 2 positional arguments but 3 were given\n"
                ),
            )

    sandbox = _ScriptedSandbox()

    class _G1OnlyPipeline:
        def verify(self, bundle: TaskBundle) -> tuple[list[GateResult], None]:
            ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=None)
            g1 = FailPassGate().run(ctx)
            if g1.verdict != "pass":
                return [g1], None
            return [GateResult(gate=f"G{i}", verdict="pass") for i in range(1, 8)], None

    class _FakeEval:
        def evaluate(self, bundle: Any, role: str, *a: Any, **kw: Any) -> EvalResult:
            return EvalResult(role=role, model="scripted", resolved=True, status="completed")

    orch = Orchestrator(
        config=cfg,
        ingestor=_FakeIngestor(),
        analyzer=_FakeAnalyzer(),
        proposer=_FakeProposer(),
        writer=_FakeWriter(),
        stubber=stubber_adapter,
        solver=solver_adapter,
        test_gen=_FakeTestGen(),
        gates=_G1OnlyPipeline(),
        eval_harness=_FakeEval(),
        store=store,
    )
    summary = orch.run(run_id="prod-adapter-fb-001", workspace_root=tmp_path / "ws")
    assert summary.accepted == 1
    assert len(solver_requests) == 2
    fb1 = solver_requests[0]["feedback"]
    fb2 = solver_requests[1]["feedback"]
    assert "Return the COMPLETE file" in fb1
    assert "Retry diagnostic:" not in fb1
    assert "Return the COMPLETE file" in fb2
    assert "Retry diagnostic:" in fb2
    assert "G1_REFERENCE_FAILED" in fb2
    assert "BadData.__init__() takes 2 positional arguments but 3 were given" in fb2
    assert "test_secret_hidden" not in fb2
    assert "SECRET_ASSERTION" not in fb2
