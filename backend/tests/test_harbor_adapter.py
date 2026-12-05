"""Tests for Harbor 0.25.x task exporter, reward calculation, and qualification regressions."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from factory.b0.config import BudgetConfig, FactoryConfig
from factory.b0.errors import BudgetExhaustedError, PathValidationError
from factory.b0.schemas import (
    Candidate,
    Patch,
    RepoSpec,
    Requirement,
    Signature,
    Snapshot,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.b7 import SolutionGenerator
from factory.b10.orchestrator import Orchestrator
from factory.harbor import compute_harbor_reward, export_harbor_task
from factory.harbor.qualify import _compute_package_sha256, list_verified_harbor_tasks, parse_harbor_result
from factory.storage.store import FileStore


def test_compute_harbor_reward_partial_and_regressions() -> None:
    assert compute_harbor_reward(feature_passed=2, feature_total=2, regression_failed=0, infra_error=False) == 1.0
    assert compute_harbor_reward(feature_passed=1, feature_total=2, regression_failed=0, infra_error=False) == 0.5
    assert compute_harbor_reward(feature_passed=0, feature_total=2, regression_failed=0, infra_error=False) == 0.0
    assert compute_harbor_reward(feature_passed=2, feature_total=2, regression_failed=1, infra_error=False) == 0.0
    assert compute_harbor_reward(feature_passed=2, feature_total=2, regression_failed=0, infra_error=True) == 0.0


def test_export_harbor_task_generates_required_package_and_discovers_tests(tmp_path: Path) -> None:
    base_commit = "c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0"
    repo_dir = tmp_path / "repo"
    (repo_dir / "tests").mkdir(parents=True)
    (repo_dir / "tests" / "test_basic.py").write_text("def test_hello():\n    assert True\n", encoding="utf-8")

    bundle = TaskBundle(
        run_id="click-run-001",
        task_id="task-001",
        idea=TaskIdea(
            task_type="B",
            title="Add envvar_prefix option",
            rationale="Allow prefixing envvars cleanly",
            target_files=["src/click/core.py"],
        ),
        spec=TaskSpec(
            task_type="B",
            title="Add envvar_prefix option",
            description="Support envvar_prefix on Command.",
            interface=[Signature(file="src/click/core.py", name="Command", signature="class Command", stub_body="pass")],
            requirements=[Requirement(id="R1", text="Prefix envvars when set")],
        ),
        reference_patch=Patch(files={"src/click/core.py": "class Command:\n    pass\n"}),
        tests=TestSuite(files={"tests/test_envvar_prefix.py": "def test_prefix_works():\n    assert True\n"}),
    )

    task_dir = export_harbor_task(
        bundle,
        tmp_path / "out",
        repo_url="https://github.com/pallets/click.git",
        base_commit=base_commit,
        license_name="BSD-3-Clause",
        repo_path=repo_dir,
    )

    test_sh = (task_dir / "tests" / "test.sh").read_text(encoding="utf-8")
    assert "--ignore='tests/test_envvar_prefix.py'" in test_sh
    assert "feature_junit.xml" in test_sh
    assert "regression_junit.xml" in test_sh

    f2p = json.loads((task_dir / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
    p2p = json.loads((task_dir / "tests" / "pass_to_pass.json").read_text(encoding="utf-8"))
    assert f2p == ["tests/test_envvar_prefix.py::test_prefix_works"]
    assert p2p == ["tests/test_basic.py::test_hello"]


def test_parse_harbor_result_and_verified_listing(tmp_path: Path) -> None:
    out_dir = tmp_path / "harbor_out" / "2026-12-06__01-00-00"
    out_dir.mkdir(parents=True)
    (out_dir / "result.json").write_text(
        json.dumps(
            {
                "stats": {
                    "n_errors": 0,
                    "evals": {
                        "adhoc__oracle": {
                            "n_errors": 0,
                            "metrics": [{"mean": 1.0}],
                        }
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    reward, errs = parse_harbor_result(tmp_path / "harbor_out")
    assert reward == 1.0
    assert errs == 0

    hdir = tmp_path / "harbor_tasks"
    t1 = hdir / "task-verified"
    t1.mkdir(parents=True)
    (t1 / "task.toml").write_text('version = "1.0"\n', encoding="utf-8")
    (t1 / "harbor_evidence.json").write_text(
        json.dumps(
            {
                "package_sha256": _compute_package_sha256(t1),
                "nop_reward": 0.0,
                "nop_exceptions": 0,
                "oracle_reward": 1.0,
                "oracle_exceptions": 0,
            }
        ),
        encoding="utf-8",
    )
    t2 = hdir / "task-unverified"
    t2.mkdir(parents=True)
    (t2 / "task.toml").write_text('version = "1.0"\n', encoding="utf-8")

    assert list_verified_harbor_tasks(hdir) == ["task-verified"]


def test_solver_retries_malformed_path_and_preserves_security() -> None:
    calls = 0

    class _BadThenGoodLLM:
        def complete(self, role, messages, schema=None):
            nonlocal calls
            calls += 1
            if calls == 1:
                return SimpleNamespace(content=json.dumps({"files": {'_"), flags=re.ASCII)': "bad"}}), parsed=None)
            return SimpleNamespace(content=json.dumps({"files": {"src/click/utils.py": "ok = 1\n"}}), parsed=None)

    gen = SolutionGenerator(_BadThenGoodLLM())
    idea = TaskIdea(task_type="B", title="t", rationale="r", target_files=["src/click/utils.py"])
    spec = TaskSpec(
        task_type="B",
        title="t",
        description="d",
        allowed_paths=["src/click/utils.py"],
        interface=[Signature(file="src/click/utils.py", name="f", signature="def f()", stub_body="pass")],
        requirements=[Requirement(id="R1", text="r1")],
    )
    patch = gen.generate(idea, spec, Snapshot(snapshot_id="s", file_manifest=[], source_sha="0" * 40, stub_hash="a"))
    assert calls == 2
    assert list(patch.files.keys()) == ["src/click/utils.py"]

    class _AlwaysBadLLM:
        def complete(self, role, messages, schema=None):
            return SimpleNamespace(content=json.dumps({"files": {"../etc/passwd": "bad"}}), parsed=None)

    with pytest.raises(PathValidationError):
        SolutionGenerator(_AlwaysBadLLM()).generate(
            idea, spec, Snapshot(snapshot_id="s", file_manifest=[], source_sha="0" * 40, stub_hash="a")
        )


def test_orchestrator_persists_summary_on_budget_exhausted(tmp_path: Path) -> None:
    repo_spec = RepoSpec(
        name="r",
        url="https://github.com/example/r.git",
        sha="0" * 40,
        license="MIT",
        image_tag="py312",
        image_digest="sha256:abc",
        test_cmd="pytest -q",
        baseline_ok=True,
        baseline_duration_s=0.1,
        runtime_provider="contree",
        immutable_runtime_id="py312",
        dependency_hash="abc",
    )
    cand = Candidate(file="src/mod.py", symbol="fn", kind="function", start_line=1, end_line=5, loc=5)
    idea = TaskIdea(task_type="B", title="t", rationale="r", target_files=["src/mod.py"], candidate=cand)
    store = FileStore(tmp_path / "runs")

    def _raise_budget(*args, **kwargs):
        raise BudgetExhaustedError("Wall-time budget exhausted")

    orch = Orchestrator(
        config=FactoryConfig(repo_url=repo_spec.url, repo_sha=repo_spec.sha, task_type="B", tasks=1, budgets=BudgetConfig()),
        ingestor=SimpleNamespace(ingest=lambda *a, **kw: repo_spec),
        analyzer=SimpleNamespace(rank_candidates=lambda *a, **kw: [cand]),
        proposer=SimpleNamespace(propose=lambda *a, **kw: [idea]),
        writer=SimpleNamespace(write_spec=_raise_budget),
        stubber=SimpleNamespace(build_stub_and_snapshot=lambda *a, **kw: (Patch(files={}), Snapshot(snapshot_id="s", file_manifest=[], source_sha="0" * 40, stub_hash="a"))),
        solver=SimpleNamespace(generate=lambda *a, **kw: Patch(files={})),
        test_gen=SimpleNamespace(generate=lambda *a, **kw: TestSuite(files={})),
        gates=SimpleNamespace(verify=lambda b: ([], None)),
        eval_harness=SimpleNamespace(evaluate=lambda *a, **kw: None),
        store=store,
    )
    summary = orch.run("run-budget-001", tmp_path / "ws")
    assert summary.blocked is True
    assert summary.errored == 1
    loaded = store.load_run("run-budget-001")
    assert loaded.blocked is True
    assert loaded.errored == 1
