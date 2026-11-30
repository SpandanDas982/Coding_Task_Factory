"""Reproducible Type B fixture demo producing two accepted packages, Arena repair, passports, and replay."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest

from factory.b0.config import BudgetConfig, FactoryConfig, ModelConfig
from factory.b0.schemas import LLMResult, Patch, RepoSpec, RunSummary, SandboxResult
from factory.b1.client import NebiusLLMClient, canonical_request_hash
from factory.b4.analyzer import CodeAnalyzer
from factory.b5 import TaskProposer
from factory.b6 import SpecWriter, Stubber
from factory.b7 import SolutionGenerator
from factory.b8 import TestGenerator
from factory.b10 import Orchestrator
from factory.b12 import EvalHarness
from factory.gates import (
    DedupeGate,
    FailPassGate,
    FlakinessGate,
    GatePipeline,
    RegressionGate,
    SecondSolutionGate,
    ShortcutGate,
    SpecAlignGate,
)
from factory.pipeline import (
    _AnalyzerAdapter,
    _EvalAdapter,
    _GatesAdapter,
    _ProposerAdapter,
    _RepoOverlaySandbox,
    _SolverAdapter,
    _StubberAdapter,
    _TestGenAdapter,
    _WriterAdapter,
)
from factory.storage.passport import verify_passport_file
from factory.storage.store import FileStore


def _init_fixture_repo(repo_dir: Path) -> str:
    (repo_dir / "src" / "cart").mkdir(parents=True, exist_ok=True)
    (repo_dir / "tests").mkdir(parents=True, exist_ok=True)
    (repo_dir / "LICENSE").write_text(
        "MIT License\nPermission is hereby granted, free of charge", encoding="utf-8"
    )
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
    subprocess.run(["git", "init", "-q"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "demo@example.com"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.name", "Demo"], cwd=repo_dir, check=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo_dir, check=True)
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo_dir, text=True).strip()


class _DemoSandbox:
    def __init__(self) -> None:
        self.op_count = 0

    def run(
        self,
        image: str,
        overlay: Patch,
        cmd: str,
        timeout_s: int,
        trusted_tests: Patch | None = None,
    ) -> SandboxResult:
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
        return SandboxResult(
            exit_code=1 if failed else 0,
            tests=outcomes,
            actual_test_ids=list(outcomes.keys()),
        )


def run_fixture_demo(artifacts_dir: Path, run_id: str = "demo-type-b-001") -> dict[str, Any]:
    """Run a self-contained Type B fixture demo + replay and return verification summary."""
    with tempfile.TemporaryDirectory(prefix="ctf-demo-") as tmp:
        tmp_path = Path(tmp)
        repo_dir = tmp_path / "repo"
        sha = _init_fixture_repo(repo_dir)
        base_src = (repo_dir / "src" / "cart" / "pricing.py").read_text(encoding="utf-8")

        t1_idea = {
            "task_type": "B",
            "title": "Add apply_coupon",
            "rationale": "discount coupons",
            "target_files": ["src/cart/pricing.py"],
        }
        t2_idea = {
            "task_type": "B",
            "title": "Add tax_total",
            "rationale": "tax calculation",
            "target_files": ["src/cart/pricing.py"],
        }
        t1_spec = {
            "title": "Add apply_coupon",
            "description": "Apply percentage coupon; expired coupons raise ValueError.",
            "requirements": [{"id": "R1", "text": "Reject expired coupons with ValueError"}],
            "edge_cases": ["expired=True raises ValueError"],
            "out_of_scope": [],
            "interface": [
                {
                    "file": "src/cart/pricing.py",
                    "name": "apply_coupon",
                    "signature": "def apply_coupon(total: float, pct: float, expired: bool = False) -> float",
                    "stub_body": "raise NotImplementedError",
                }
            ],
            "allowed_paths": ["src/cart/pricing.py"],
        }
        t2_spec = {
            "title": "Add tax_total",
            "description": "Compute total with non-negative tax rate.",
            "requirements": [{"id": "R1", "text": "Raise ValueError if rate < 0"}],
            "edge_cases": ["rate < 0 raises ValueError"],
            "out_of_scope": [],
            "interface": [
                {
                    "file": "src/cart/pricing.py",
                    "name": "tax_total",
                    "signature": "def tax_total(total: float, rate: float) -> float",
                    "stub_body": "raise NotImplementedError",
                }
            ],
            "allowed_paths": ["src/cart/pricing.py"],
        }
        t1_ref = (
            base_src
            + "\ndef apply_coupon(total: float, pct: float, expired: bool = False) -> float:\n"
            "    if expired:\n        raise ValueError('expired')\n    return total * (1.0 - pct)\n"
        )
        t1_wrong = (
            base_src
            + "\ndef apply_coupon(total: float, pct: float, expired: bool = False) -> float:\n"
            "    return total * (1.0 - pct)\n"
        )
        t1_tests_init = (
            "from cart.pricing import apply_coupon\n\n"
            "def test_coupon_valid():\n    assert apply_coupon(100.0, 0.1, False) == 90.0\n"
        )
        t1_tests_rep = (
            t1_tests_init
            + "\ndef test_coupon_expired():\n    import pytest\n    with pytest.raises(ValueError):\n        apply_coupon(100.0, 0.1, True)\n"
        )
        t2_ref = (
            base_src
            + "\ndef tax_total(total: float, rate: float) -> float:\n"
            "    if rate < 0:\n        raise ValueError('negative')\n    return total * (1.0 + rate)\n"
        )
        t2_tests = (
            "from cart.pricing import tax_total\n\n"
            "def test_tax():\n    assert tax_total(100.0, 0.1) == pytest.approx(110.0)\n"
        )

        def _res(role: str, content: Any, tokens: int = 100) -> dict[str, Any]:
            txt = content if isinstance(content, str) else json.dumps(content)
            return {"role": role, "content": txt, "tokens_in": tokens, "tokens_out": tokens}

        scripted = [
            _res("PROPOSER", {"ideas": [t1_idea, t2_idea]}),
            _res("WRITER", t1_spec),
            _res("SOLVER_A", {"files": {"src/cart/pricing.py": t1_ref}}),
            _res("TEST_WRITER", {"files": {"tests/test_coupon.py": t1_tests_init}, "test_ids": ["test_coupon_valid"], "requirement_map": {"R1": ["test_coupon_valid"]}}),
            _res("arena_generator", [{"name": "ignore_expired", "code": t1_wrong}]),
            _res("arena_witness", {"requirement_id": "R1", "input": [100.0, 0.1, True], "expected": "ValueError", "observed": 90.0, "valid": True}),
            _res("arena_witness", {"requirement_id": "R1", "input": [100.0, 0.1, True], "expected": "ValueError", "observed": 90.0, "valid": True}),
            _res("TEST_WRITER", {"files": {"tests/test_coupon.py": t1_tests_rep}, "test_ids": ["test_coupon_valid", "test_coupon_expired"], "requirement_map": {"R1": ["test_coupon_valid", "test_coupon_expired"]}}),
            _res("arena_generator", [{"name": "ignore_expired", "code": t1_wrong}]),
            _res("arena_witness", {"requirement_id": "R1", "input": [100.0, 0.1, True], "expected": "ValueError", "observed": 90.0, "valid": True}),
            _res("arena_witness", {"requirement_id": "R1", "input": [100.0, 0.1, True], "expected": "ValueError", "observed": 90.0, "valid": True}),
            _res("spec_judge", {"aligned": True, "unsupported": []}),
            _res("SOLVER_B", {"files": {"src/cart/pricing.py": t1_ref}}),
            _res("WEAK", {"files": {"src/cart/pricing.py": t1_wrong}}),
            _res("STRONG", {"files": {"src/cart/pricing.py": t1_ref}}),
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

        models_cfg = ModelConfig(
            roles={
                r: f"fixture-{r.lower()}"
                for r in (
                    "PROPOSER", "WRITER", "SOLVER_A", "SOLVER_B", "TEST_WRITER",
                    "JUDGE", "WEAK", "STRONG", "arena_generator", "arena_witness", "spec_judge",
                )
            }
        )

        class _DemoLLM(NebiusLLMClient):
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
            def ingest(self, url: str, repo_sha: str, workspace_root: Path) -> RepoSpec:
                return RepoSpec(
                    name="cart",
                    url=url,
                    sha=repo_sha,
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

        def _exec(target_run_id: str, replay: bool = False, src_run: str | None = None) -> RunSummary:
            j_run = src_run or target_run_id
            llm = _DemoLLM(artifacts_dir / "runs" / j_run / "llm.jsonl", replay_mode=replay)
            sb = _DemoSandbox()
            overlay_sb = _RepoOverlaySandbox(sb)
            stubber_ad = _StubberAdapter(Stubber(), overlay_sb, task_type="B")
            gp = GatePipeline([
                FailPassGate(), RegressionGate(), FlakinessGate(runs=3),
                ShortcutGate(), DedupeGate(), SpecAlignGate(), SecondSolutionGate(),
            ])
            solver_gen = SolutionGenerator(llm)
            orch = Orchestrator(
                config=FactoryConfig(
                    repo_url="https://github.com/example/cart",
                    repo_sha=sha,
                    task_type="B",
                    tasks=2,
                    replay_mode=replay,
                    source_run_id=src_run if replay else None,
                ),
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
            return orch.run(target_run_id, tmp_path / "ws")

        live_summary = _exec(run_id, replay=False)
        replay_id = f"{run_id}-replay"
        replay_summary = _exec(replay_id, replay=True, src_run=run_id)
        store = FileStore(artifacts_dir)
        diff = store.diff_runs(run_id, replay_id)
        p1 = verify_passport_file(str(artifacts_dir / run_id / "tasks" / "task-001" / "passport.json"))
        p2 = verify_passport_file(str(artifacts_dir / run_id / "tasks" / "task-002" / "passport.json"))
        return {
            "mode": "fixture_demo",
            "source_sha": sha,
            "live_summary": live_summary.model_dump(mode="json"),
            "replay_summary": replay_summary.model_dump(mode="json"),
            "replay_diff": diff.details,
            "passports_valid": {"task-001": p1.valid, "task-002": p2.valid},
        }
