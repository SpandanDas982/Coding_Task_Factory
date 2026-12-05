"""Track 1 regression tests: G1 evidence, G1-G7 acceptance, Arena repair, lineage, replay, API redaction, CLI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from factory.api import create_app
from factory.b0.config import BudgetConfig, FactoryConfig, ModelConfig
from factory.b0.errors import BudgetExhaustedError, ReplayMismatchError
from factory.b0.fakes import FakeLLMClient, FakeSandboxRunner, make_fixture_bundle
from factory.b0.schemas import (
    ArenaResult,
    Candidate,
    EvalResult,
    GateResult,
    Patch,
    RepoSpec,
    Requirement,
    RunManifest,
    RunSummary,
    Signature,
    Snapshot,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.b1.client import NebiusLLMClient, canonical_request_hash
from factory.b2.runner import BackendExecution, IsolatedSandboxRunner
from factory.b10.orchestrator import Orchestrator, route_retry_target
from factory.gates.arena.alternatives import AlternativeCandidate
from factory.gates.arena.evaluator import evaluate_arena
from factory.gates.base import GateContext
from factory.gates.fail_pass import FailPassGate
from factory.gates.pipeline import GatePipeline
from factory.storage.store import FileStore


def _make_stats_bundle(expected_sum: float) -> TaskBundle:
    spec = TaskSpec(
        title="Implement compute_stats",
        description="Compute summary statistics.",
        requirements=[
            Requirement(id="R1", text="Return SummaryStats with total equal to sum of inputs."),
        ],
        interface=[
            Signature(
                file="src/calc.py",
                name="compute_stats",
                signature="def compute_stats(values: list[float]) -> dict[str, float]",
                stub_body="raise NotImplementedError",
            )
        ],
        allowed_paths=["src/calc.py"],
    )
    stub = Patch(files={"src/calc.py": "def compute_stats(values):\n    raise NotImplementedError\n"})
    ref = Patch(
        files={
            "src/calc.py": (
                "def compute_stats(values):\n"
                "    if not values:\n"
                "        raise ValueError('empty')\n"
                "    return {'total': float(sum(values)), 'count': len(values)}\n"
            )
        }
    )
    tests = TestSuite(
        files={
            "tests/test_calc.py": (
                "from calc import compute_stats\n\n"
                "def test_stats_sum():\n"
                f"    assert compute_stats([5, 6, 7, 8, 7])['total'] == {expected_sum}\n"
            )
        },
        test_ids=["tests.test_calc::test_stats_sum"],
        requirement_map={"R1": ["tests.test_calc::test_stats_sum"]},
    )
    return TaskBundle(
        run_id="r1",
        task_id="t1",
        idea=TaskIdea(task_type="B", title=spec.title, rationale="stats", target_files=["src/calc.py"]),
        spec=spec,
        stub_patch=stub,
        reference_patch=ref,
        tests=tests,
    )


def _make_rpn_bundle(ref_raises_value_error: bool) -> TaskBundle:
    spec = TaskSpec(
        title="Implement evaluate_rpn",
        description="Evaluate RPN expression.",
        requirements=[
            Requirement(id="R1", text="Raise ValueError('division by zero') on division by zero."),
        ],
        interface=[
            Signature(
                file="src/rpn.py",
                name="evaluate_rpn",
                signature="def evaluate_rpn(expr: str) -> float",
                stub_body="raise NotImplementedError",
            )
        ],
        allowed_paths=["src/rpn.py"],
    )
    stub = Patch(files={"src/rpn.py": "def evaluate_rpn(expr):\n    raise NotImplementedError\n"})
    div_stmt = "raise ValueError('division by zero')" if ref_raises_value_error else "pass"
    ref = Patch(
        files={
            "src/rpn.py": (
                "def evaluate_rpn(expr):\n"
                "    stack = []\n"
                "    for tok in expr.split():\n"
                "        if tok == '/':\n"
                "            b, a = stack.pop(), stack.pop()\n"
                f"            if b == 0: {div_stmt}\n"
                "            stack.append(a / b)\n"
                "        else:\n"
                "            stack.append(float(tok))\n"
                "    return stack[-1]\n"
            )
        }
    )
    tests = TestSuite(
        files={
            "tests/test_rpn.py": (
                "import pytest\nfrom rpn import evaluate_rpn\n\n"
                "def test_rpn_div_zero():\n"
                "    with pytest.raises(ValueError, match='division by zero'):\n"
                "        evaluate_rpn('1 0 /')\n"
            )
        },
        test_ids=["tests.test_rpn::test_rpn_div_zero"],
        requirement_map={"R1": ["tests.test_rpn::test_rpn_div_zero"]},
    )
    return TaskBundle(
        run_id="r1",
        task_id="t2",
        idea=TaskIdea(task_type="B", title=spec.title, rationale="rpn", target_files=["src/rpn.py"]),
        spec=spec,
        stub_patch=stub,
        reference_patch=ref,
        tests=tests,
    )


class _LocalExecSandbox:
    """In-process Python test runner for deterministic G1 regressions without Docker."""

    def run(
        self,
        image: str,
        overlay: Patch,
        cmd: str,
        timeout_s: int,
        trusted_tests: Patch | None = None,
    ):
        from factory.b0.schemas import SandboxResult

        ns: dict[str, Any] = {}
        # Load source files
        src_files = {k: v for k, v in overlay.files.items() if k.startswith("src/")}
        test_files = {k: v for k, v in overlay.files.items() if k.startswith("tests/")}
        for content in src_files.values():
            exec(compile(content, "src.py", "exec"), ns)

        outcomes: dict[str, str] = {}
        for tpath, tcontent in test_files.items():
            # Strip `from calc import ...` / `from rpn import ...` since functions are in ns
            lines = [
                ln for ln in tcontent.splitlines()
                if not ln.startswith("from calc import") and not ln.startswith("from rpn import")
            ]
            test_ns = {"pytest": pytest, **ns}
            exec(compile("\n".join(lines), tpath, "exec"), test_ns)
            mod = tpath[:-3].replace("/", ".")
            for name, obj in list(test_ns.items()):
                if name.startswith("test_") and callable(obj):
                    tid = f"{mod}::{name}"
                    try:
                        obj()
                        outcomes[tid] = "passed"
                    except Exception:
                        outcomes[tid] = "failed"
        failed = any(v != "passed" for v in outcomes.values())
        return SandboxResult(
            exit_code=1 if failed else 0,
            tests=outcomes,
            actual_test_ids=list(outcomes.keys()),
        )


def test_g1_statistics_sum_38_vs_33_regression() -> None:
    sb = _LocalExecSandbox()
    llm = FakeLLMClient([])
    bad_ctx = GateContext(bundle=_make_stats_bundle(38.0), sandbox=sb, llm=llm)
    bad_res = FailPassGate().run(bad_ctx)
    assert bad_res.verdict == "fail"
    assert bad_res.reason_code == "G1_REFERENCE_FAILED"

    good_ctx = GateContext(bundle=_make_stats_bundle(33.0), sandbox=sb, llm=llm)
    good_res = FailPassGate().run(good_ctx)
    assert good_res.verdict == "pass"


def test_g1_rpn_div_zero_value_error_vs_zero_division_regression() -> None:
    sb = _LocalExecSandbox()
    llm = FakeLLMClient([])
    bad_ctx = GateContext(bundle=_make_rpn_bundle(False), sandbox=sb, llm=llm)
    bad_res = FailPassGate().run(bad_ctx)
    assert bad_res.verdict == "fail"
    assert bad_res.reason_code == "G1_REFERENCE_FAILED"

    good_ctx = GateContext(bundle=_make_rpn_bundle(True), sandbox=sb, llm=llm)
    good_res = FailPassGate().run(good_ctx)
    assert good_res.verdict == "pass"


def test_route_retry_target_handles_g4_surviving_alternative() -> None:
    g4_fail = GateResult(gate="G4", verdict="fail", reason_code="G4_SURVIVING_ALTERNATIVE")
    assert route_retry_target([g4_fail]) == "spec"


def test_orchestrator_requires_full_g1_g7_and_persists_under_run_id(tmp_path: Path) -> None:
    store = FileStore(root=tmp_path)
    cfg = FactoryConfig(repo_url="https://github.com/example/repo", repo_sha="1234567", tasks=1)

    class _StubIngestor:
        def ingest(self, url: str, sha: str, workspace_root: Path) -> RepoSpec:
            return RepoSpec(
                name="repo",
                url=url,
                sha=sha,
                license="MIT",
                image_tag="img",
                image_digest="dig",
                test_cmd="pytest",
                baseline_ok=True,
                baseline_duration_s=0.5,
                immutable_runtime_id="rt-1",
            )

    class _StubAnalyzer:
        def rank_candidates(self, repo_spec: RepoSpec) -> list[Candidate]:
            return [Candidate(file="src/a.py", symbol="f", start_line=1, end_line=3, loc=3)]

    class _StubProposer:
        def propose(self, repo_spec: RepoSpec, candidates: list[Candidate], count: int) -> list[TaskIdea]:
            return [TaskIdea(task_type="B", title="Add f", rationale="new", target_files=["src/a.py"])]

    class _StubWriter:
        def write_spec(self, idea: TaskIdea, repo_spec: RepoSpec) -> TaskSpec:
            return TaskSpec(
                title=idea.title,
                description="desc",
                requirements=[Requirement(id="R1", text="r1")],
                allowed_paths=["src/a.py"],
            )

    class _StubStubber:
        def build_stub_and_snapshot(self, spec: TaskSpec, repo_spec: RepoSpec):
            return Patch(files={"src/a.py": "def f(): raise NotImplementedError"}), Snapshot(
                snapshot_id="s1", file_manifest=["src/a.py"], source_sha="1234567", stub_hash="h1"
            )

    class _StubSolver:
        def generate(self, idea: TaskIdea, spec: TaskSpec, snapshot: Snapshot, role: str) -> Patch:
            return Patch(files={"src/a.py": "def f(): return 1"})

    class _StubTestGen:
        def generate(self, idea: TaskIdea, spec: TaskSpec, snapshot: Snapshot) -> TestSuite:
            return TestSuite(files={"tests/test_a.py": "def test_f(): assert True"}, test_ids=["t1"])

        def repair(self, spec: TaskSpec, snapshot: Snapshot, tests: TestSuite, arena: ArenaResult) -> TestSuite:
            return tests

    class _PartialGates:
        def verify(self, bundle: TaskBundle):
            # Only G1 passed; G2..G7 missing!
            return [GateResult(gate="G1", verdict="pass")], None

    class _StubEval:
        def evaluate(self, bundle: TaskBundle, role: str) -> EvalResult:
            return EvalResult(model=role, role=role, resolved=True)

    orch = Orchestrator(
        config=cfg,
        ingestor=_StubIngestor(),
        analyzer=_StubAnalyzer(),
        proposer=_StubProposer(),
        writer=_StubWriter(),
        stubber=_StubStubber(),
        solver=_StubSolver(),
        test_gen=_StubTestGen(),
        gates=_PartialGates(),
        eval_harness=_StubEval(),
        store=store,
    )
    summary = orch.run("run-abc", tmp_path / "ws")
    # Partial gates (missing G2..G7) must NOT count as accepted!
    assert summary.accepted == 0
    # Task must be saved under run-abc, NOT default
    assert (tmp_path / "run-abc" / "tasks" / "task-001" / "task.json").is_file()
    assert not (tmp_path / "default" / "tasks" / "task-001").exists()


def test_sandbox_enforces_max_sandbox_ops_budget(tmp_path: Path) -> None:
    class _OkBackend:
        def execute(self, image: str, workdir: Path, cmd: str, timeout_s: int, policy):
            return BackendExecution(exit_code=0)

    runner = IsolatedSandboxRunner(backend=_OkBackend(), max_ops=1)
    runner.run("img", Patch(files={"src/a.py": "x = 1"}), "pytest", 10)
    with pytest.raises(BudgetExhaustedError):
        runner.run("img", Patch(files={"src/a.py": "x = 1"}), "pytest", 10)


def test_replay_rejects_unconsumed_journal_entries(tmp_path: Path) -> None:
    journal = tmp_path / "llm.jsonl"
    models = ModelConfig(roles={"PROPOSER": "m1"})
    client = NebiusLLMClient(models, journal_path=journal, replay_mode=False, sdk_client=None)
    # Write 2 journal entries manually
    req1 = canonical_request_hash(
        {"kind": "complete", "role": "PROPOSER", "model": "m1", "messages": [{"role": "user", "content": "hi"}], "schema": None}
    )
    entry = {
        "call_index": 0,
        "kind": "complete",
        "request_hash": req1,
        "result": {"role": "PROPOSER", "model": "m1", "content": "ok", "tokens_in": 5, "tokens_out": 5, "call_index": 0},
    }
    entry2 = {**entry, "call_index": 1}
    journal.write_text(json.dumps(entry) + "\n" + json.dumps(entry2) + "\n", encoding="utf-8")

    replay_client = NebiusLLMClient(models, journal_path=journal, replay_mode=True)
    replay_client.complete("PROPOSER", [{"role": "user", "content": "hi"}])
    with pytest.raises(ReplayMismatchError):
        replay_client.assert_fully_consumed()


def test_api_never_exposes_hidden_tests_or_reference(tmp_path: Path) -> None:
    store = FileStore(root=tmp_path)
    store.save_run(
        RunManifest(run_id="run-1", repo_sha="abc123", provider_identity="fake", runtime_identity="py312"),
        RunSummary(run_id="run-1", proposed=1, accepted=1),
    )
    b1 = make_fixture_bundle("task-1")
    store.save_task(b1, run_id="run-1")

    client = TestClient(create_app(store))
    res = client.get("/runs/run-1/tasks/task-1?include_hidden=true")
    assert res.status_code == 200
    body = res.json()
    assert body["hidden_redacted"] is True
    assert body["task"]["tests"] is None
    assert body["task"]["reference_patch"] is None
    assert body["task"]["second_patch"] is None


def test_cli_loads_example_config_and_verify_passport_detects_tampering(tmp_path: Path) -> None:
    from factory.cli import load_config_file, main as cli_main

    cfg_path = Path(__file__).resolve().parents[2] / "configs" / "example.yaml"
    cfg = load_config_file(cfg_path)
    assert cfg["task_type"] == "B"
    assert cfg["budgets"]["max_sandbox_ops"] == 200

    store = FileStore(root=tmp_path)
    store.save_run(
        RunManifest(run_id="r1", repo_sha="deadbeef", provider_identity="fake", runtime_identity="py312"),
        RunSummary(run_id="r1", proposed=1, accepted=1),
    )
    bundle = make_fixture_bundle("task-001")
    store.save_task(bundle, run_id="r1")
    passport_path = tmp_path / "r1" / "tasks" / "task-001" / "passport.json"

    assert cli_main(["verify-passport", str(passport_path)]) == 0

    # Tamper with reference file -> verify-passport must fail
    ref_file = next((tmp_path / "r1" / "tasks" / "task-001" / "reference_files").rglob("*.py"))
    ref_file.write_text("# tampered\n", encoding="utf-8")
    assert cli_main(["verify-passport", str(passport_path)]) == 1


def test_type_b_e2e_arena_repair_second_solution_and_replay(tmp_path: Path) -> None:
    """Full Type B E2E: 2 tasks, Arena before/after repair, G1-G7 pass, tokens reconciled, replay equal."""
    from factory.b0.schemas import LLMResult, SandboxResult
    from factory.b3.ingestor import RepoIngestor
    from factory.b4.analyzer import CodeAnalyzer
    from factory.b5 import TaskProposer
    from factory.b6 import SpecWriter, Stubber
    from factory.b7 import SolutionGenerator
    from factory.b8 import TestGenerator
    from factory.b12 import EvalHarness
    from factory.gates.dedupe import DedupeGate
    from factory.gates.flakiness import FlakinessGate
    from factory.gates.regression import RegressionGate
    from factory.gates.second_solution import SecondSolutionGate
    from factory.gates.shortcut import ShortcutGate
    from factory.gates.spec_align import SpecAlignGate
    from factory.pipeline import _AnalyzerAdapter, _EvalAdapter, _GatesAdapter, _ProposerAdapter, _RepoOverlaySandbox, _SolverAdapter, _StubberAdapter, _TestGenAdapter, _WriterAdapter

    # Build a minimal fixture git repo on disk
    repo_dir = tmp_path / "fixture_repo"
    (repo_dir / "src" / "cart").mkdir(parents=True)
    (repo_dir / "tests").mkdir(parents=True)
    (repo_dir / "LICENSE").write_text("MIT License\nPermission is hereby granted, free of charge", encoding="utf-8")
    (repo_dir / "pyproject.toml").write_text("[project]\nname='cart'\nversion='0.1.0'\n", encoding="utf-8")
    (repo_dir / "src" / "cart" / "__init__.py").write_text("", encoding="utf-8")
    (repo_dir / "src" / "cart" / "pricing.py").write_text(
        "def subtotal(prices: list[float]) -> float:\n    return float(sum(prices))\n",
        encoding="utf-8",
    )
    (repo_dir / "tests" / "test_pricing.py").write_text(
        "from cart.pricing import subtotal\n\ndef test_subtotal():\n    assert subtotal([10.0, 5.0]) == 15.0\n",
        encoding="utf-8",
    )

    class _FixtureSandbox:
        def __init__(self) -> None:
            self.op_count = 0

        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            self.op_count += 1
            files: dict[str, str] = {}
            if trusted_tests:
                files.update(trusted_tests.files)
            files.update(overlay.files)
            ns: dict[str, Any] = {}
            for path, content in sorted(files.items()):
                if path.startswith("src/") and path.endswith(".py"):
                    exec(compile(content, path, "exec"), ns)
            outcomes: dict[str, str] = {}
            for path, content in sorted(files.items()):
                if path.startswith("tests/") and path.endswith(".py"):
                    lines = [ln for ln in content.splitlines() if not ln.startswith("from cart.")]
                    tns = {"pytest": pytest, **ns}
                    try:
                        exec(compile("\n".join(lines), path, "exec"), tns)
                    except SyntaxError:
                        return SandboxResult(exit_code=2, stderr_tail="SyntaxError")
                    mod = path[:-3].replace("/", ".")
                    for fn_name, fn in list(tns.items()):
                        if fn_name.startswith("test_") and callable(fn):
                            tid = f"{mod}::{fn_name}"
                            try:
                                fn()
                                outcomes[tid] = "passed"
                            except (Exception, pytest.fail.Exception):
                                outcomes[tid] = "failed"
            failed = any(v != "passed" for v in outcomes.values())
            return SandboxResult(exit_code=1 if failed else 0, tests=outcomes, actual_test_ids=list(outcomes.keys()))

    # Scripted responses for 2 Type B tasks:
    # Task 1: apply_coupon (with Arena witness -> repair -> pass)
    # Task 2: format_receipt (passes first try)
    t1_idea = {"task_type": "B", "title": "Add apply_coupon", "rationale": "discount coupons", "target_files": ["src/cart/pricing.py"]}
    t2_idea = {"task_type": "B", "title": "Add tax_total", "rationale": "tax calculation", "target_files": ["src/cart/pricing.py"]}
    t1_spec = {
        "title": "Add apply_coupon",
        "description": "Apply percentage coupon; expired coupons raise ValueError.",
        "requirements": [{"id": "R1", "text": "Reject expired coupons with ValueError"}],
        "edge_cases": ["expired=True raises ValueError"],
        "out_of_scope": [],
        "interface": [{"file": "src/cart/pricing.py", "name": "apply_coupon", "signature": "def apply_coupon(total: float, pct: float, expired: bool = False) -> float", "stub_body": "raise NotImplementedError"}],
        "allowed_paths": ["src/cart/pricing.py"],
    }
    t2_spec = {
        "title": "Add tax_total",
        "description": "Compute total with non-negative tax rate.",
        "requirements": [{"id": "R1", "text": "Raise ValueError if rate < 0"}],
        "edge_cases": ["rate < 0 raises ValueError"],
        "out_of_scope": [],
        "interface": [{"file": "src/cart/pricing.py", "name": "tax_total", "signature": "def tax_total(total: float, rate: float) -> float", "stub_body": "raise NotImplementedError"}],
        "allowed_paths": ["src/cart/pricing.py"],
    }
    base_src = (repo_dir / "src" / "cart" / "pricing.py").read_text(encoding="utf-8")
    t1_ref = base_src + "\ndef apply_coupon(total: float, pct: float, expired: bool = False) -> float:\n    if expired:\n        raise ValueError('expired')\n    return total * (1.0 - pct)\n"
    t1_wrong = base_src + "\ndef apply_coupon(total: float, pct: float, expired: bool = False) -> float:\n    return total * (1.0 - pct)\n"
    t1_tests_initial = "from cart.pricing import apply_coupon\n\ndef test_coupon_valid():\n    assert apply_coupon(100.0, 0.1, False) == 90.0\n"
    t1_tests_repaired = t1_tests_initial + "\ndef test_coupon_expired():\n    import pytest\n    with pytest.raises(ValueError):\n        apply_coupon(100.0, 0.1, True)\n"
    t2_ref = base_src + "\ndef tax_total(total: float, rate: float) -> float:\n    if rate < 0:\n        raise ValueError('negative')\n    return total * (1.0 + rate)\n"
    t2_tests = "from cart.pricing import tax_total\n\ndef test_tax():\n    assert tax_total(100.0, 0.1) == pytest.approx(110.0)\n"

    # Build journaled Fake/Nebius replayable sequence
    def _res(role: str, content: Any, tokens: int = 100) -> dict[str, Any]:
        txt = content if isinstance(content, str) else json.dumps(content)
        return {"role": role, "model": f"m-{role}", "content": txt, "tokens_in": tokens, "tokens_out": tokens}

    # We use a recording wrapper around scripted responses so llm.jsonl is produced and replayable
    scripted = [
        _res("PROPOSER", {"ideas": [t1_idea, t2_idea]}),
        # Task 1 attempt 1
        _res("WRITER", t1_spec),
        _res("SOLVER_A", {"files": {"src/cart/pricing.py": t1_ref}}),
        _res("TEST_WRITER", {"files": {"tests/test_coupon.py": t1_tests_initial}, "test_ids": ["test_coupon_valid"], "requirement_map": {"R1": ["test_coupon_valid"]}}),
        # Arena attempt 1: targeted alt ignores expired -> witness qualified -> survives initial test!
        _res("arena_generator", [{"name": "ignore_expired", "code": t1_wrong}]),
        _res("arena_witness", {"requirement_id": "R1", "input": [100.0, 0.1, True], "expected": "ValueError", "observed": 90.0, "valid": True}),
        _res("arena_witness", {"requirement_id": "R1", "input": [100.0, 0.1, True], "expected": "ValueError", "observed": 90.0, "valid": True}),
        # Repair test
        _res("TEST_WRITER", {"files": {"tests/test_coupon.py": t1_tests_repaired}, "test_ids": ["test_coupon_valid", "test_coupon_expired"], "requirement_map": {"R1": ["test_coupon_valid", "test_coupon_expired"]}}),
        # Task 1 attempt 2 (G4 kills both canned & targeted, G6 passes, G7 passes lazily calling SOLVER_B, eval WEAK fails / STRONG passes)
        _res("arena_generator", [{"name": "ignore_expired", "code": t1_wrong}]),
        _res("arena_witness", {"requirement_id": "R1", "input": [100.0, 0.1, True], "expected": "ValueError", "observed": 90.0, "valid": True}),
        _res("arena_witness", {"requirement_id": "R1", "input": [100.0, 0.1, True], "expected": "ValueError", "observed": 90.0, "valid": True}),
        _res("spec_judge", {"aligned": True, "unsupported": []}),
        _res("SOLVER_B", {"files": {"src/cart/pricing.py": t1_ref}}),
        _res("WEAK", {"files": {"src/cart/pricing.py": t1_wrong}}),
        _res("STRONG", {"files": {"src/cart/pricing.py": t1_ref}}),
        # Task 2 attempt 1
        _res("WRITER", t2_spec),
        _res("SOLVER_A", {"files": {"src/cart/pricing.py": t2_ref}}),
        _res("TEST_WRITER", {"files": {"tests/test_tax.py": t2_tests}, "test_ids": ["test_tax"], "requirement_map": {"R1": ["test_tax"]}}),
        _res("arena_generator", []),
        _res("arena_witness", {"requirement_id": "R1", "input": [100.0, -0.1], "expected": "ValueError", "observed": None, "valid": True}),
        _res("spec_judge", {"aligned": True, "unsupported": []}),
        _res("SOLVER_B", {"files": {"src/cart/pricing.py": t2_ref}}),
        _res("WEAK", {"files": {"src/cart/pricing.py": t2_ref}}),
        _res("STRONG", {"files": {"src/cart/pricing.py": t2_ref}}),
    ]

    artifacts_dir = tmp_path / "artifacts"
    models_cfg = ModelConfig(roles={r: f"m-{r}" for r in ("PROPOSER", "WRITER", "SOLVER_A", "SOLVER_B", "TEST_WRITER", "JUDGE", "WEAK", "STRONG", "arena_generator", "arena_witness", "spec_judge")})

    class _RecordingScriptedLLM(NebiusLLMClient):
        def __init__(self, journal_path: Path, replay_mode: bool = False) -> None:
            super().__init__(models_cfg, BudgetConfig(), journal_path=journal_path, replay_mode=replay_mode)
            self._script = list(scripted)

        def complete(self, role: str, messages: list[dict[str, str]], schema: type[Any] | None = None) -> LLMResult:
            if self._replay_mode:
                return super().complete(role, messages, schema=schema)
            item = self._script.pop(0)
            model = self._resolve_model(role)
            schema_name = getattr(schema, "__name__", str(schema)) if schema is not None else None
            req_hash = canonical_request_hash(
                {"kind": "complete", "role": role, "model": model, "messages": messages, "schema": schema_name}
            )
            idx = self._call_index
            self._record_usage(item["tokens_in"], item["tokens_out"])
            res = LLMResult(
                role=role,
                model=model,
                content=item["content"],
                tokens_in=item["tokens_in"],
                tokens_out=item["tokens_out"],
                call_index=idx,
            )
            self._append_journal(
                {"call_index": idx, "kind": "complete", "request_hash": req_hash, "result": res.model_dump(mode="json")}
            )
            return res

    class _LocalIngestor:
        def ingest(self, url: str, sha: str, workspace_root: Path) -> RepoSpec:
            return RepoSpec(
                name="cart",
                url=url,
                sha=sha,
                license="MIT",
                local_path=str(repo_dir),
                image_tag="local-fixture",
                image_digest="local",
                test_cmd="pytest -q",
                baseline_ok=True,
                baseline_duration_s=0.1,
                runtime_provider="fixture",
                immutable_runtime_id="py312-fixture",
                dependency_hash="dep123",
            )

    def _run_once(run_id: str, replay: bool = False, src_run: str | None = None) -> RunSummary:
        j_run = src_run or run_id
        llm = _RecordingScriptedLLM(artifacts_dir / "runs" / j_run / "llm.jsonl", replay_mode=replay)
        sb = _FixtureSandbox()
        overlay_sb = _RepoOverlaySandbox(sb)
        stubber_ad = _StubberAdapter(Stubber(), overlay_sb, task_type="B")
        gp = GatePipeline([FailPassGate(), RegressionGate(), FlakinessGate(runs=3), ShortcutGate(), DedupeGate(), SpecAlignGate(), SecondSolutionGate()])
        solver_gen = SolutionGenerator(llm)
        orch = Orchestrator(
            config=FactoryConfig(repo_url="https://github.com/example/cart", repo_sha="1234567", task_type="B", tasks=2, replay_mode=replay),
            ingestor=_LocalIngestor(),
            analyzer=_AnalyzerAdapter(CodeAnalyzer(sb), sb, task_type="B"),
            proposer=_ProposerAdapter(TaskProposer(llm), task_type="B"),
            writer=_WriterAdapter(SpecWriter(llm)),
            stubber=stubber_ad,
            solver=_SolverAdapter(solver_gen, stubber_ad),
            test_gen=_TestGenAdapter(TestGenerator(llm)),
            gates=_GatesAdapter(gp, overlay_sb, llm, "local-fixture", "pytest -q", solver=solver_gen, stubber=stubber_ad),
            eval_harness=_EvalAdapter(EvalHarness(llm, overlay_sb), stubber_ad, "local-fixture", "pytest -q", models_cfg),
            store=FileStore(artifacts_dir),
            llm=llm,
            sandbox=sb,
        )
        return orch.run(run_id, tmp_path / "ws")

    live_sum = _run_once("live-001", replay=False)
    assert live_sum.accepted == 2
    assert live_sum.tokens_used == 24 * 200  # 24 calls * (100+100) tokens
    assert live_sum.sandbox_ops_used > 0

    store = FileStore(artifacts_dir)
    t1 = store.load_task("live-001", "task-001")
    assert t1.second_patch is not None
    assert t1.arena_result is not None
    assert t1.arena_result.repair_attempt == 1
    assert any(g.gate == "G2" and g.verdict == "pass" for g in t1.gate_results)
    assert [e.resolved for e in t1.eval_results] == [False, True]  # WEAK failed, STRONG passed

    rep_sum = _run_once("replay-001", replay=True, src_run="live-001")
    assert rep_sum.accepted == 2
    assert rep_sum.blocked is False
    diff = store.diff_runs("live-001", "replay-001")
    assert diff.details["added_tasks"] == []
    assert diff.details["removed_tasks"] == []
    assert diff.details["changed_tasks"] == []


def test_g1_rejects_empty_test_evidence_on_stub_and_reference() -> None:
    from factory.b0.schemas import SandboxResult

    class _SeqSandbox:
        def __init__(self, items: list[SandboxResult]) -> None:
            self._items = list(items)

        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int) -> SandboxResult:
            return self._items.pop(0)

    bundle = _make_stats_bundle(33.0).model_copy(
        update={
            "tests": TestSuite(
                files={"tests/test_calc.py": "def test_stats_sum(): assert True\n"},
                test_ids=[],
            )
        }
    )
    llm = FakeLLMClient([])

    # Stub exited 1 with NO test evidence at all -> must fail G1, not pass!
    sb_empty_stub = _SeqSandbox(
        [
            SandboxResult(exit_code=1, stdout_tail="failed", tests={}, actual_test_ids=[]),
            SandboxResult(exit_code=0, tests={"tests.test_calc::test_stats_sum": "passed"}, actual_test_ids=["tests.test_calc::test_stats_sum"]),
        ]
    )
    res_stub = FailPassGate().run(GateContext(bundle=bundle, sandbox=sb_empty_stub, llm=llm))
    assert res_stub.verdict == "fail"
    assert res_stub.reason_code == "G1_STUB_DID_NOT_FAIL_BEHAVIORALLY"

    # Stub failed genuinely, but reference exited 0 with NO test evidence -> must fail G1!
    sb_empty_ref = _SeqSandbox(
        [
            SandboxResult(exit_code=1, tests={"tests.test_calc::test_stats_sum": "failed"}, actual_test_ids=["tests.test_calc::test_stats_sum"]),
            SandboxResult(exit_code=0, tests={}, actual_test_ids=[]),
        ]
    )
    res_ref = FailPassGate().run(GateContext(bundle=bundle, sandbox=sb_empty_ref, llm=llm))
    assert res_ref.verdict == "fail"
    assert res_ref.reason_code in ("G1_REFERENCE_FAILED", "G1_MISSING_TEST_EVIDENCE")


def test_g1_rejects_setup_error_without_behavioral_failure_on_stub() -> None:
    from factory.b0.schemas import SandboxResult

    bundle = _make_stats_bundle(33.0)
    sb = FakeSandboxRunner(
        SandboxResult(
            exit_code=1,
            tests={"tests.test_calc::test_stats_sum": "error"},
            actual_test_ids=["tests.test_calc::test_stats_sum"],
        )
    )
    res = FailPassGate().run(GateContext(bundle=bundle, sandbox=sb, llm=FakeLLMClient([])))
    assert res.verdict == "fail"
    assert res.reason_code == "G1_STUB_DID_NOT_FAIL_BEHAVIORALLY"


def test_cli_config_image_tag_overrides_contree_image_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from factory import cli
    from factory.b0.schemas import RunSummary

    monkeypatch.setenv("CONTREE_IMAGE", "alpine:3.20")
    cfg_file = tmp_path / "run.yaml"
    cfg_file.write_text(
        "repo_url: https://github.com/msiemens/tinydb\n"
        "repo_sha: 10644a0e07ad180c5b756aba272ee6b0dbd12df8\n"
        "image_tag: 9dd84764-88b4-46d6-aab1-4748125e9647\n"
        "tasks: 1\n",
        encoding="utf-8",
    )
    captured: dict[str, Any] = {}

    def _fake_run_pipeline(**kwargs: Any) -> RunSummary:
        captured.update(kwargs)
        return RunSummary(run_id=kwargs["run_id"], proposed=1, accepted=1)

    monkeypatch.setattr(cli, "run_pipeline", _fake_run_pipeline)
    rc = cli.main(["run", "--config", str(cfg_file), "--run-id", "test-img-precedence"])
    assert rc == 0
    assert captured["image_tag"] == "9dd84764-88b4-46d6-aab1-4748125e9647"


def test_parameterized_test_names_not_flagged_as_grading_tamper() -> None:
    from factory.b0.schemas import SandboxResult, TestSuite
    from factory.gates.base import GateContext, run_sandbox_tests
    from factory.gates.fail_pass import _reference_passed_with_evidence

    # Verify that parameterized tests [param] match base expected_id
    tests = TestSuite(
        files={"tests/test_foo.py": "def test_bar(): pass"},
        test_ids=["tests.test_foo::test_param"],
    )

    class FakeCtx:
        image = "img"
        test_cmd = "pytest"
        timeout_s = 30.0

        class bundle:
            spec = None

        class sandbox:
            @staticmethod
            def run(image, overlay, cmd, timeout_s):
                return SandboxResult(
                    exit_code=0,
                    tests={"tests.test_foo::test_param[case1]": "passed"},
                    actual_test_ids=["tests.test_foo::test_param[case1]"],
                )

    sb_res = run_sandbox_tests(FakeCtx(), Patch(files={}), tests)
    assert sb_res.termination_status != "blocked"
    assert "GRADING_TAMPER_DETECTED" not in (sb_res.stderr_tail or "")
    assert _reference_passed_with_evidence(sb_res, tests.test_ids) is True


def test_proposer_type_b_is_repo_agnostic_for_non_tinydb_candidates():
    from factory.b0.schemas import Candidate, LLMResult
    from factory.b5 import TaskProposer

    captured_messages: list[list[dict[str, str]]] = []

    class _FakeLLM:
        def complete(self, role: str, messages: list[dict[str, str]], schema=None) -> LLMResult:
            captured_messages.append(messages)
            return LLMResult(
                role=role,
                model="fake-model",
                content=json.dumps(
                    {
                        "ideas": [
                            {
                                "task_type": "B",
                                "title": "Add max_age helper to TimestampSigner",
                                "rationale": "Expose remaining validity window helper.",
                                "target_files": ["src/itsdangerous/timed.py"],
                            }
                        ]
                    }
                ),
                tokens_in=100,
                tokens_out=50,
                call_index=0,
            )

    candidates = [
        Candidate(file="src/itsdangerous/__init__.py", symbol="__getattr__", kind="function", start_line=24, end_line=38, loc=14, score=1.0),
        Candidate(file="src/itsdangerous/timed.py", symbol="TimestampSigner", kind="class", start_line=40, end_line=150, loc=110, score=1.0),
    ]
    ideas = TaskProposer(_FakeLLM()).propose(candidates, task_type="B", quota=1)
    assert len(ideas) == 1
    assert ideas[0].target_files == ["src/itsdangerous/timed.py"]
    system_prompt = captured_messages[0][0]["content"]
    assert "tinydb/storages.py" not in system_prompt
    assert "MemoryStorage" not in system_prompt




