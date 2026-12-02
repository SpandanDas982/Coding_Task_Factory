"""Regression tests for /check review blockers and major findings."""

from __future__ import annotations

from typing import Any

import pytest

from factory.api.app import _determine_task_outcome
from factory.b0.errors import BudgetExhaustedError
from factory.b0.schemas import (
    GateResult,
    Patch,
    Requirement,
    SandboxResult,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.gates.base import GateContext
from factory.gates.dedupe import DedupeGate
from factory.gates.fail_pass import _extract_safe_exception_summary
from factory.gates.second_solution import SecondSolutionGate


def _sample_bundle(task_type: str = "A", error: str | None = None, gates: list[GateResult] | None = None) -> TaskBundle:
    return TaskBundle(
        task_id="task-001",
        run_id="run-1",
        idea=TaskIdea(
            candidate_id="c1",
            task_type=task_type,
            title="Test",
            rationale="Why",
            target_files=["src/mod.py"],
        ),
        spec=TaskSpec(
            task_id="task-001",
            title="Test",
            description="Desc",
            allowed_paths=["src/mod.py"],
            requirements=[Requirement(id="R1", text="Must work")],
        ),
        tests=TestSuite(files={"tests/test_a.py": "def test_a(): pass\n"}),
        gate_results=gates or [],
        error=error,
    )


def test_determine_task_outcome_handles_type_a_g2_skip_and_bundle_error() -> None:
    type_a_gates = [
        GateResult(gate="G1", verdict="pass"),
        GateResult(gate="G2", verdict="skip"),
        GateResult(gate="G3", verdict="pass"),
        GateResult(gate="G4", verdict="pass"),
        GateResult(gate="G5", verdict="pass"),
        GateResult(gate="G6", verdict="pass"),
        GateResult(gate="G7", verdict="pass"),
    ]
    assert _determine_task_outcome(_sample_bundle("A", gates=type_a_gates)) == "accepted"
    assert _determine_task_outcome(_sample_bundle("B", gates=type_a_gates)) == "unknown"
    assert _determine_task_outcome(_sample_bundle("A", error="RuntimeError: boom", gates=type_a_gates)) == "errored"


def test_extract_safe_exception_summary_strips_pytest_assertion_diffs() -> None:
    res = SandboxResult(
        exit_code=1,
        stdout_tail=(
            "E       AssertionError: assert 1 == 2\n"
            "E       - 2\n"
            "E       + 1\n"
            "E       TypeError: BadData.__init__() takes 2 positional arguments but 3 were given\n"
        ),
    )
    summary = _extract_safe_exception_summary(res)
    assert "BadData.__init__()" in summary
    assert "AssertionError" not in summary
    assert "- 2" not in summary
    assert "+ 1" not in summary


def test_gates_propagate_budget_exhausted_error() -> None:
    bundle = _sample_bundle("B")
    bundle = bundle.model_copy(update={"second_patch": None})

    def _raise_budget() -> Patch:
        raise BudgetExhaustedError("budget exhausted")

    ctx_g7 = GateContext(bundle=bundle, sandbox=None, llm=None, second_solution_fn=_raise_budget)
    with pytest.raises(BudgetExhaustedError):
        SecondSolutionGate().run(ctx_g7)

    class _BudgetEmbedLLM:
        def embed(self, *a: Any, **kw: Any) -> Any:
            raise BudgetExhaustedError("embed budget exhausted")

    ctx_g5 = GateContext(bundle=bundle, sandbox=None, llm=_BudgetEmbedLLM(), existing_specs=["prior spec"])
    with pytest.raises(BudgetExhaustedError):
        DedupeGate().run(ctx_g5)


def test_reproduce_rejects_invalid_sha_and_policy_runtime_identity(tmp_path: Any, monkeypatch: Any) -> None:
    from factory.b0.schemas import RunManifest, RunSummary
    from factory.reproduce import _default_runner_and_image
    from factory.storage.store import FileStore

    store = FileStore(tmp_path / "artifacts")
    store.save_run(
        RunManifest(run_id="run-pol", repo_sha="a" * 40, provider_identity="docker", runtime_identity="net=1:nonroot=1"),
        RunSummary(run_id="run-pol"),
    )
    bundle = _sample_bundle("B")
    ws = tmp_path / "ws"
    (ws / f"reproduce-{'a' * 12}" / "src").mkdir(parents=True)

    monkeypatch.delenv("CONTREE_IMAGE", raising=False)
    _, image = _default_runner_and_image(
        task_dir=tmp_path / "artifacts" / "run-pol" / "tasks" / "task-001",
        bundle=bundle,
        workspace_root=ws,
        repo_url="https://github.com/example/repo",
    )
    assert image == "python:3.12-slim"

    with pytest.raises(ValueError, match="Invalid repo_sha"):
        _default_runner_and_image(
            task_dir=tmp_path / "artifacts" / "run-pol" / "tasks" / "task-001",
            bundle=bundle,
            workspace_root=ws,
            repo_url="https://github.com/example/repo",
            repo_sha="../evil",
        )


def test_verify_github_destination_rejects_non_github_urls() -> None:
    from factory.api.jobs import verify_github_destination

    with pytest.raises(ValueError, match="github.com"):
        verify_github_destination("https://gitlab.com/org/repo")


def test_contree_polling_fallback_on_events_unavailable(tmp_path: Any) -> None:
    from types import SimpleNamespace
    from factory.b2.contree import ConTreeSandboxBackend
    from factory.b2.policy import SandboxPolicy

    calls: list[dict[str, Any]] = []

    class _FakeClient:
        def __enter__(self) -> "_FakeClient":
            return self

        def __exit__(self, *a: Any) -> None:
            return None

        def resolve_image(self, ref: str) -> str:
            return "00000000-0000-0000-0000-000000000001"

        def spawn_instance(self, *a: Any, **kw: Any) -> Any:
            return SimpleNamespace(uuid="op-1")

        def wait_operation(self, op_id: str, follow_events: bool = True) -> Any:
            calls.append({"op_id": op_id, "follow_events": follow_events})
            if follow_events:
                raise RuntimeError("Events not yet available")
            state = SimpleNamespace(exit_code=0, timed_out=False)
            res = SimpleNamespace(state=state, stdout=None, stderr=None)
            return SimpleNamespace(metadata=SimpleNamespace(result=res))

    backend = ConTreeSandboxBackend(client_factory=lambda: _FakeClient())
    out = backend.execute("python:3.12-slim", tmp_path, "pytest -q", 30, SandboxPolicy())
    assert out.exit_code == 0
    assert calls == [
        {"op_id": "op-1", "follow_events": True},
        {"op_id": "op-1", "follow_events": False},
    ]


def test_gather_run_inputs_filters_by_repo_sha(tmp_path: Any) -> None:
    from factory.b0.schemas import RepoSpec, RunManifest, RunSummary
    from factory.inputs import gather_run_inputs
    from factory.storage.store import FileStore

    store = FileStore(tmp_path / "artifacts")
    sha_a = "a" * 40
    sha_b = "b" * 40
    for rid, sha, title in (("run-a", sha_a, "Task A"), ("run-b", sha_b, "Task B")):
        store.save_run(
            RunManifest(run_id=rid, repo_sha=sha, provider_identity="docker", runtime_identity="img"),
            RunSummary(run_id=rid, proposed=1, accepted=1),
        )
        b = _sample_bundle("B").model_copy(
            update={
                "run_id": rid,
                "idea": TaskIdea(candidate_id="c1", task_type="B", title=title, rationale="Why", target_files=["src/m.py"]),
                "gate_results": [GateResult(gate=f"G{i}", verdict="pass") for i in range(1, 8)],
            }
        )
        store.save_task(b, run_id=rid)

    spec_a = RepoSpec(
        name="repo-a",
        url="https://github.com/org/repo-a",
        sha=sha_a,
        local_path=str(tmp_path),
        license="MIT",
        image_tag="img",
        image_digest="sha256:1",
        test_cmd="pytest -q",
        baseline_ok=True,
        baseline_duration_s=0.1,
    )
    inputs = gather_run_inputs(tmp_path / "artifacts", repo_spec=spec_a)
    assert inputs.existing_titles == ["Task A"]
