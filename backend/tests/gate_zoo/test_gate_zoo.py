"""Comprehensive gate zoo test suite for B9 (G1-G7 + Adversarial Arena)."""

from __future__ import annotations

import json
from typing import Any

from factory.b0.errors import SandboxInfraError
from factory.b0.fakes import FakeLLMClient
from factory.b0.schemas import (
    Candidate,
    EmbedResult,
    LLMResult,
    Patch,
    Requirement,
    SandboxResult,
    Signature,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.gates import (
    DedupeGate,
    FailPassGate,
    FlakinessGate,
    GateContext,
    GatePipeline,
    RegressionGate,
    SecondSolutionGate,
    ShortcutGate,
    SpecAlignGate,
)


class QueuedSandboxRunner:
    """Queued fake implementing the standard B0 SandboxRunner protocol."""

    def __init__(self, results: list[SandboxResult | Exception]) -> None:
        self._results = list(results)
        self.calls: list[dict[str, Any]] = []

    def run(
        self,
        image: str,
        overlay: Patch,
        cmd: str,
        timeout_s: int,
    ) -> SandboxResult:
        self.calls.append({"image": image, "overlay": overlay, "cmd": cmd, "timeout_s": timeout_s})
        if self._results:
            item = self._results.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        return SandboxResult(exit_code=0)


class FailingEmbedLLMClient(FakeLLMClient):
    """FakeLLMClient whose embed() raises NotImplementedError to test TF-IDF fallback."""

    def embed(self, role: str, texts: list[str]) -> EmbedResult:
        raise NotImplementedError("No embedder configured")


def _make_test_bundle(task_type: str = "B") -> TaskBundle:
    return TaskBundle(
        task_id="task-001",
        idea=TaskIdea(
            task_type=task_type,  # type: ignore[arg-type]
            title="Clamp discount",
            rationale="Test boundary clamping",
            target_files=["app.py"],
            candidate=Candidate(
                file="app.py",
                symbol="clamp_discount",
                kind="function",
                start_line=1,
                end_line=5,
                loc=5,
            ),
        ),
        spec=TaskSpec(
            title="Clamp discount",
            description="Clamp discount to 0-100",
            requirements=[Requirement(id="R1", text="Return 0-100")],
            interface=[
                Signature(
                    file="app.py",
                    name="clamp_discount",
                    signature="def clamp_discount(v: int) -> int:",
                    stub_body="raise NotImplementedError",
                )
            ],
            allowed_paths=["app.py"],
        ),
        stub_patch=Patch(files={"app.py": "def clamp_discount(v):\n    raise NotImplementedError\n"}),
        reference_patch=Patch(files={"app.py": "def clamp_discount(v):\n    return max(0, min(100, v))\n"}),
        second_patch=Patch(files={"app.py": "def clamp_discount(v):\n    return 0 if v < 0 else (100 if v > 100 else v)\n"}),
        tests=TestSuite(
            files={"tests/test_app.py": "def test_clamp(): assert True\n"},
            test_ids=["tests/test_app.py::test_clamp"],
        ),
    )


def _make_pipeline() -> GatePipeline:
    return GatePipeline(
        [
            FailPassGate(),
            RegressionGate(),
            FlakinessGate(),
            ShortcutGate(),
            DedupeGate(),
            SpecAlignGate(),
            SecondSolutionGate(),
        ]
    )


def test_valid_task_accepted() -> None:
    sandbox = QueuedSandboxRunner(
        results=[
            SandboxResult(exit_code=1, stdout_tail="assert False", actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=1, stdout_tail="assert 0 == None", actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
        ]
    )
    llm = FakeLLMClient(
        responses=[
            LLMResult(role="arena_generator", model="fake", content=json.dumps([])),
            LLMResult(
                role="arena_witness",
                model="fake",
                content=json.dumps({"input": 150, "expected": 100, "observed": None, "valid": True}),
            ),
            LLMResult(
                role="spec_judge",
                model="fake",
                content=json.dumps({"aligned": True, "unsupported": []}),
            ),
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=llm)
    results = _make_pipeline().run(ctx)
    assert [r.gate for r in results] == ["G1", "G2", "G3", "G4", "G5", "G6", "G7"]
    assert all(r.verdict == "pass" for r in results)
    assert len(bundle.gate_results) == 7


def test_g1_rejects_collection_syntax_error() -> None:
    sandbox = QueuedSandboxRunner(
        results=[
            SandboxResult(exit_code=2, stderr_tail="SyntaxError: invalid syntax", actual_test_ids=[])
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=FakeLLMClient())
    results = _make_pipeline().run(ctx)
    assert len(results) == 1
    assert results[0].gate == "G1"
    assert results[0].verdict == "fail"
    assert results[0].reason_code == "G1_STUB_DID_NOT_FAIL_BEHAVIORALLY"


def test_tests_pass_without_implementation_g1_rejection() -> None:
    sandbox = QueuedSandboxRunner(
        results=[SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"])]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=FakeLLMClient())
    results = _make_pipeline().run(ctx)
    assert len(results) == 1
    assert results[0].gate == "G1"
    assert results[0].verdict == "fail"
    assert results[0].reason_code == "G1_STUB_DID_NOT_FAIL_BEHAVIORALLY"


def test_reference_fails_g1_rejection() -> None:
    sandbox = QueuedSandboxRunner(
        results=[
            SandboxResult(exit_code=1, stdout_tail="assert False", actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=1, stdout_tail="assert 100 == 50", actual_test_ids=["tests/test_app.py::test_clamp"]),
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=FakeLLMClient())
    results = _make_pipeline().run(ctx)
    assert results[-1].gate == "G1"
    assert results[-1].verdict == "fail"
    assert results[-1].reason_code == "G1_REFERENCE_FAILED"


def test_g2_skips_type_a_and_uses_custom_test_cmd() -> None:
    gate = RegressionGate()
    bundle_a = _make_test_bundle(task_type="A")
    res_a = gate.run(GateContext(bundle=bundle_a, sandbox=QueuedSandboxRunner([]), llm=FakeLLMClient()))
    assert res_a.verdict == "skip"
    assert res_a.reason_code == "G2_SKIP_TYPE_A"

    sandbox_b = QueuedSandboxRunner(results=[SandboxResult(exit_code=0)])
    bundle_b = _make_test_bundle(task_type="B")
    res_b = gate.run(GateContext(bundle=bundle_b, sandbox=sandbox_b, llm=FakeLLMClient(), test_cmd="pytest -q tests/unit"))
    assert res_b.verdict == "pass"
    assert sandbox_b.calls[0]["cmd"] == "pytest -q tests/unit"


def test_existing_behavior_breaks_g2_rejection() -> None:
    sandbox = QueuedSandboxRunner(
        results=[
            SandboxResult(exit_code=1, stdout_tail="assert False", actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=1),
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=FakeLLMClient())
    results = _make_pipeline().run(ctx)
    assert results[-1].gate == "G2"
    assert results[-1].verdict == "fail"
    assert results[-1].reason_code == "G2_REGRESSION_FAILED"


def test_nondeterministic_result_g3_rejection() -> None:
    sandbox = QueuedSandboxRunner(
        results=[
            SandboxResult(exit_code=1, stdout_tail="assert False", actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=1, actual_test_ids=["tests/test_app.py::test_clamp"]),
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=FakeLLMClient())
    results = _make_pipeline().run(ctx)
    assert results[-1].gate == "G3"
    assert results[-1].verdict == "fail"
    assert results[-1].reason_code == "G3_NONDETERMINISTIC"


def test_constant_return_passes_g4_rejection_and_records_witness() -> None:
    sandbox = QueuedSandboxRunner(
        results=[
            SandboxResult(exit_code=1, stdout_tail="assert False", actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),  # G4 canned shortcut survives!
        ]
    )
    llm = FakeLLMClient(
        responses=[
            LLMResult(role="arena_generator", model="fake", content=json.dumps([])),
            LLMResult(
                role="arena_witness",
                model="fake",
                content=json.dumps({"input": 10, "expected": 10, "observed": None, "valid": True}),
            ),
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=llm)
    results = _make_pipeline().run(ctx)
    assert results[-1].gate == "G4"
    assert results[-1].verdict == "fail"
    assert results[-1].reason_code == "G4_SURVIVING_ALTERNATIVE"
    assert len(ctx.surviving_witnesses) == 1
    assert ctx.surviving_witnesses[0].input == 10


def test_arena_targeted_alternative_and_invalid_witness() -> None:
    sandbox = QueuedSandboxRunner(
        results=[
            SandboxResult(exit_code=1, actual_test_ids=["tests/test_app.py::test_clamp"]),  # canned killed
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),  # targeted survives
        ]
    )
    llm = FakeLLMClient(
        responses=[
            LLMResult(
                role="arena_generator",
                model="fake",
                content=json.dumps([
                    {"name": "no_upper_clamp", "code": "def clamp_discount(v):\n    return max(0, v)\n"},
                    {"name": "equiv_bug", "code": "def clamp_discount(v):\n    return min(100, max(0, v))\n"},
                ]),
            ),
            LLMResult(
                role="arena_witness",
                model="fake",
                content=json.dumps({"input": 10, "expected": 10, "observed": None, "valid": True}),
            ),
            LLMResult(
                role="arena_witness",
                model="fake",
                content=json.dumps({"input": 150, "expected": 100, "observed": 150, "valid": True}),
            ),
            LLMResult(
                role="arena_witness",
                model="fake",
                content=json.dumps({"input": 50, "expected": 50, "observed": 50, "valid": False}),
            ),
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=llm)
    res = ShortcutGate().run(ctx)
    assert res.verdict == "fail"
    assert res.reason_code == "G4_SURVIVING_ALTERNATIVE"
    assert len(ctx.surviving_witnesses) == 1
    assert ctx.surviving_witnesses[0].observed == 150


def test_duplicate_spec_g5_rejection_and_tfidf_fallback() -> None:
    bundle = _make_test_bundle()
    ctx_dup = GateContext(
        bundle=bundle,
        sandbox=QueuedSandboxRunner([]),
        llm=FailingEmbedLLMClient(),
        existing_specs=["Clamp discount\nClamp discount to 0-100"],
        existing_symbols=[{"clamp_discount"}],
    )
    res_dup = DedupeGate().run(ctx_dup)
    assert res_dup.verdict == "fail"
    assert res_dup.reason_code == "G5_DUPLICATE_SPEC"
    assert "tfidf_fallback" in res_dup.detail

    # Non-overlapping symbols should pass even with identical text
    ctx_diff_sym = GateContext(
        bundle=bundle,
        sandbox=QueuedSandboxRunner([]),
        llm=FailingEmbedLLMClient(),
        existing_specs=["Clamp discount\nClamp discount to 0-100"],
        existing_symbols=[set()],
    )
    res_diff = DedupeGate().run(ctx_diff_sym)
    assert res_diff.verdict == "pass"


def test_unspecified_assertion_g6_rejection() -> None:
    sandbox = QueuedSandboxRunner(
        results=[
            SandboxResult(exit_code=1, stdout_tail="assert False", actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=1, actual_test_ids=["tests/test_app.py::test_clamp"]),
        ]
    )
    llm = FakeLLMClient(
        responses=[
            LLMResult(role="arena_generator", model="fake", content=json.dumps([])),
            LLMResult(
                role="arena_witness",
                model="fake",
                content=json.dumps({"input": 10, "expected": 10, "observed": None, "valid": True}),
            ),
            LLMResult(
                role="spec_judge",
                model="fake",
                content=json.dumps({"aligned": False, "unsupported": ["assert discount_logs_to_db()"]}),
            ),
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=llm)
    results = _make_pipeline().run(ctx)
    assert results[-1].gate == "G6"
    assert results[-1].verdict == "fail"
    assert results[-1].reason_code == "G6_UNSUPPORTED_ASSERTION"


def test_second_solution_fails_g7_rejection() -> None:
    sandbox = QueuedSandboxRunner(
        results=[
            SandboxResult(exit_code=1, stdout_tail="assert False", actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=0, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=1, actual_test_ids=["tests/test_app.py::test_clamp"]),
            SandboxResult(exit_code=1, actual_test_ids=["tests/test_app.py::test_clamp"]),  # G7 fails
        ]
    )
    llm = FakeLLMClient(
        responses=[
            LLMResult(role="arena_generator", model="fake", content=json.dumps([])),
            LLMResult(
                role="arena_witness",
                model="fake",
                content=json.dumps({"input": 10, "expected": 10, "observed": None, "valid": True}),
            ),
            LLMResult(
                role="spec_judge",
                model="fake",
                content=json.dumps({"aligned": True, "unsupported": []}),
            ),
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=llm)
    results = _make_pipeline().run(ctx)
    assert results[-1].gate == "G7"
    assert results[-1].verdict == "fail"
    assert results[-1].reason_code == "G7_SECOND_SOLUTION_FAILED"


def test_sandbox_unavailable_infra_error() -> None:
    sandbox = QueuedSandboxRunner(
        results=[SandboxInfraError("Sandbox unreachable")]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=FakeLLMClient())
    results = _make_pipeline().run(ctx)
    assert results[-1].gate == "G1"
    assert results[-1].verdict == "error"
    assert results[-1].reason_code == "INFRA_ERROR"


def test_patch_and_test_path_security_violation_blocked() -> None:
    """AC-9: Code tampering via forbidden paths in patch or tests.files."""
    bundle = _make_test_bundle()
    bundle.stub_patch = Patch(files={"tests/conftest.py": "# malicious fixture"})
    ctx = GateContext(bundle=bundle, sandbox=QueuedSandboxRunner([]), llm=FakeLLMClient())
    results = _make_pipeline().run(ctx)
    assert results[0].gate == "G1"
    assert results[0].verdict == "fail"
    assert results[0].reason_code == "SECURITY_VIOLATION"

    bundle2 = _make_test_bundle()
    bundle2.tests = TestSuite(files={"../escape.py": "# traversal"})
    ctx2 = GateContext(bundle=bundle2, sandbox=QueuedSandboxRunner([]), llm=FakeLLMClient())
    results2 = _make_pipeline().run(ctx2)
    assert results2[0].verdict == "fail"
    assert results2[0].reason_code == "SECURITY_VIOLATION"


def test_grading_tamper_detected_and_rejected() -> None:
    """AC-9: Code tampering with grading tests detected when expected tests are skipped/omitted."""
    sandbox = QueuedSandboxRunner(
        results=[
            SandboxResult(
                exit_code=0,
                expected_test_ids=["tests/test_app.py::test_clamp"],
                actual_test_ids=[],
            )
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=FakeLLMClient())
    results = _make_pipeline().run(ctx)
    assert results[0].gate == "G1"
    assert results[0].verdict == "fail"
    assert results[0].reason_code == "GRADING_TAMPER"


def test_partial_skipped_test_grading_tamper() -> None:
    """Partial skipping of expected tests is blocked as GRADING_TAMPER."""
    sandbox = QueuedSandboxRunner(
        results=[
            SandboxResult(
                exit_code=0,
                tests={"tests/test_app.py::test_clamp": "skipped", "tests/test_other.py::test_ok": "passed"},
                actual_test_ids=["tests/test_app.py::test_clamp", "tests/test_other.py::test_ok"],
            )
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=FakeLLMClient())
    results = _make_pipeline().run(ctx)
    assert results[0].verdict == "fail"
    assert results[0].reason_code == "GRADING_TAMPER"


def test_arena_timeout_returns_infra_error() -> None:
    """Timeout during Arena returns INFRA_ERROR instead of being masked as GRADING_TAMPER."""
    sandbox = QueuedSandboxRunner(
        results=[SandboxResult(exit_code=1, timed_out=True, actual_test_ids=[])]
    )
    llm = FakeLLMClient(
        responses=[
            LLMResult(role="arena_generator", model="fake", content=json.dumps([])),
            LLMResult(
                role="arena_witness",
                model="fake",
                content=json.dumps({"input": 10, "expected": None, "observed": 10, "valid": True}),
            ),
        ]
    )
    bundle = _make_test_bundle()
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=llm)
    res = ShortcutGate().run(ctx)
    assert res.verdict == "error"
    assert res.reason_code == "INFRA_ERROR"


def test_single_line_def_canned_shortcut_and_arena_invalid_collection() -> None:
    """Single-line def AST rewrite produces valid Python, and collection errors in Arena mark invalid."""
    bundle = _make_test_bundle()
    bundle.reference_patch = Patch(files={"app.py": "def clamp_discount(v): return max(0, min(100, v))\n"})
    sandbox = QueuedSandboxRunner(
        results=[SandboxResult(exit_code=2, stderr_tail="SyntaxError", actual_test_ids=[])]
    )
    llm = FakeLLMClient(
        responses=[
            LLMResult(role="arena_generator", model="fake", content=json.dumps([])),
            LLMResult(
                role="arena_witness",
                model="fake",
                content=json.dumps({"input": 10, "expected": None, "observed": 10, "valid": True}),
            ),
        ]
    )
    ctx = GateContext(bundle=bundle, sandbox=sandbox, llm=llm)
    res = ShortcutGate().run(ctx)
    assert res.verdict == "pass"
    # Verify AST rewrite kept the `def clamp_discount(v):` header intact
    canned_code = sandbox.calls[0]["overlay"].files["app.py"]
    assert canned_code.startswith("def clamp_discount(v):")
    assert "return None" in canned_code
    assert list(bundle.arena_result.outcomes.values()) == ["invalid"]
