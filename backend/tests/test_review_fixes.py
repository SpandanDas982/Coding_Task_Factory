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
