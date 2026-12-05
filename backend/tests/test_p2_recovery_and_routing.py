"""Offline regression tests for recovery-only mode, failure-aware retry, b8 repair, G1 classification, and b5 ranking."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from factory.b0 import Candidate, GateResult, Requirement, SandboxResult, Snapshot, TaskIdea, TaskSpec
from factory.b0.contracts import LLMResult
from factory.b5 import TaskProposer
from factory.b8 import TestGenerator
from factory.b10.orchestrator import route_retry_target
from factory.gates.base import GateContext
from factory.gates.fail_pass import FailPassGate
from factory.harbor.qualify import run_qualification_loop


def test_recover_only_never_calls_run_pipeline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_if_called(**kwargs):
        raise AssertionError("run_pipeline must not be called in recover_only mode")

    monkeypatch.setattr("factory.harbor.qualify.run_pipeline", fail_if_called)

    res = run_qualification_loop(
        target_count=5,
        artifacts_dir=tmp_path / "runs",
        harbor_dir=tmp_path / "harbor",
        workspace_root=tmp_path / "ws",
        heartbeat_interval_s=5.0,
        recover_only=True,
    )
    assert res == []
    status = json.loads((tmp_path / "runs" / "qualify_status.json").read_text(encoding="utf-8"))
    assert status["exit_reason"] == "recover_only_complete"


def test_b8_bounded_test_writer_repair_on_syntax_error() -> None:
    class FakeLLM:
        def __init__(self) -> None:
            self.calls = 0

        def complete(self, role: str, messages: list[dict], schema=None) -> LLMResult:
            self.calls += 1
            assert role == "TEST_WRITER"
            if self.calls == 1:
                payload = {
                    "files": {"tests/test_bad.py": "def test_broken(:\n    pass\n"},
                    "test_ids": ["tests.test_bad::test_broken"],
                    "requirement_map": {"R1": ["tests.test_bad::test_broken"]},
                }
            else:
                payload = {
                    "files": {"tests/test_good.py": "def test_ok():\n    assert 1 == 1\n"},
                    "test_ids": ["tests.test_good::test_ok"],
                    "requirement_map": {"R1": ["tests.test_good::test_ok"]},
                }
            return LLMResult(
                role=role,
                model="fake",
                content=json.dumps(payload),
                parsed=payload,
                tokens_in=10,
                tokens_out=10,
                request_hash=f"h{self.calls}",
                call_index=self.calls,
            )

    llm = FakeLLM()
    gen = TestGenerator(llm)  # type: ignore[arg-type]
    idea = TaskIdea(task_type="B", title="Add feature", rationale="r", target_files=["src/a.py"])
    spec = TaskSpec(
        title="Add feature",
        description="desc",
        requirements=[Requirement(id="R1", text="Do the thing")],
        edge_cases=[],
        target_files=["src/a.py"],
    )
    snap = Snapshot(
        snapshot_id="snap1",
        file_manifest=["src/a.py"],
        files={"src/a.py": "def f():\n    return 1\n"},
        source_sha="s",
        stub_hash="sh",
    )
    suite = gen.generate(idea, spec, snap)
    assert llm.calls == 2
    assert "tests/test_good.py" in suite.files


def test_fail_pass_gate_distinguishes_test_defect_vs_ref_defect(monkeypatch: pytest.MonkeyPatch) -> None:
    gate = FailPassGate()
    bundle = SimpleNamespace(
        stub_patch=SimpleNamespace(files={"src/a.py": "x"}),
        reference_patch=SimpleNamespace(files={"src/a.py": "y"}),
        tests=SimpleNamespace(files={"tests/t.py": "z"}, test_ids=["tests.t::test_a"]),
    )
    ctx = GateContext(bundle=bundle, sandbox=SimpleNamespace(), llm=SimpleNamespace(), attempt_number=1)

    stub_res = SandboxResult(exit_code=1, tests={"tests.t::test_a": "failed"}, actual_test_ids=["tests.t::test_a"])
    ref_syntax_err = SandboxResult(exit_code=2, stderr_tail="SyntaxError: invalid syntax", tests={}, actual_test_ids=[])
    calls = iter([stub_res, ref_syntax_err])
    monkeypatch.setattr("factory.gates.fail_pass.run_sandbox_tests", lambda *a, **kw: next(calls))

    res = gate.run(ctx)
    assert res.verdict == "fail"
    assert res.reason_code == "G1_TEST_DEFECT"

    ref_logic_fail = SandboxResult(exit_code=1, tests={"tests.t::test_a": "failed"}, actual_test_ids=["tests.t::test_a"])
    calls2 = iter([stub_res, ref_logic_fail])
    monkeypatch.setattr("factory.gates.fail_pass.run_sandbox_tests", lambda *a, **kw: next(calls2))

    res2 = gate.run(ctx)
    assert res2.verdict == "fail"
    assert res2.reason_code == "G1_REFERENCE_FAILED"


def test_orchestrator_failure_aware_retry_routing() -> None:
    assert route_retry_target([GateResult(gate="G1", verdict="fail", reason_code="G1_TEST_DEFECT")]) == "tests_only"
    assert route_retry_target([GateResult(gate="G1", verdict="fail", reason_code="G1_MISSING_TEST_EVIDENCE")]) == "tests_only"
    assert route_retry_target([GateResult(gate="G1", verdict="fail", reason_code="G1_REFERENCE_FAILED")]) == "reference_only"
    assert route_retry_target([GateResult(gate="G1", verdict="error", reason_code="G1_INFRA_ERROR")]) == "infra_retry"
    assert route_retry_target([GateResult(gate="G1", verdict="fail", reason_code="UNKNOWN_CODE")]) == "reject"


def test_b5_ranks_bounded_unseen_candidates_higher() -> None:
    captured_payload: dict = {}

    class FakeLLM:
        def complete(self, role: str, messages: list[dict], schema=None) -> LLMResult:
            nonlocal captured_payload
            captured_payload = json.loads(messages[1]["content"])
            payload = {"ideas": [{"task_type": "B", "title": "Add helper", "rationale": "r", "target_files": ["src/small.py"]}]}
            return LLMResult(
                role=role,
                model="fake",
                content=json.dumps(payload),
                parsed=payload,
                tokens_in=1,
                tokens_out=1,
                request_hash="h",
                call_index=1,
            )

    proposer = TaskProposer(FakeLLM())  # type: ignore[arg-type]
    big = Candidate(file="src/big.py", symbol="BigClass", kind="class", start_line=1, end_line=700, loc=700, score=0.95, covered_by=[])
    small = Candidate(file="src/small.py", symbol="small_fn", kind="function", start_line=10, end_line=40, loc=30, score=0.70, covered_by=["tests/t.py"], coverage_pct=100.0)
    proposer.propose([big, small], "B", 1, rejected_targets={"src/big.py"})
    ranked_files = [c["file"] for c in captured_payload["candidates"]]
    assert ranked_files[0] == "src/small.py"
