"""Tests for factory batch planning, collision protection, and failure handling."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from factory.b0.config import BudgetConfig
from factory.b0.schemas import RunSummary
from factory.cli import main


def test_batch_plan_cli_covers_18_subruns(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(
        [
            "batch",
            "--plan",
            "--batch-id",
            "test-batch-001",
            "--artifacts-dir",
            str(tmp_path / "artifacts"),
            "--workspace-root",
            str(tmp_path / "ws"),
        ]
    )
    assert rc == 0
    import json

    out = json.loads(capsys.readouterr().out)
    assert out["plan_size"] == 18
    subruns = out["subruns"]
    assert len(subruns) == 18

    run_ids = [s["run_id"] for s in subruns]
    assert len(set(run_ids)) == 18

    repos = {s["repo_url"] for s in subruns}
    assert repos == {
        "https://github.com/pallets/itsdangerous",
        "https://github.com/msiemens/tinydb",
        "https://github.com/more-itertools/more-itertools",
    }

    combos = {(s["repo_url"], s["task_type"], s["mode"]) for s in subruns}
    for url in repos:
        for ttype in ("A", "B"):
            assert (url, ttype, "fresh") in combos
            assert (url, ttype, "replay") in combos

    for s in subruns:
        assert "effective_budget" in s
        BudgetConfig.model_validate(s["effective_budget"])


def test_batch_collision_protection(tmp_path: Path) -> None:
    from factory.batch import build_batch_plan, check_run_id_collisions

    artifacts_dir = tmp_path / "artifacts"
    plan = build_batch_plan(batch_id="collide-001", artifacts_dir=artifacts_dir)
    existing = artifacts_dir / plan.subruns[0].run_id
    existing.mkdir(parents=True)

    with pytest.raises(ValueError, match="collision"):
        check_run_id_collisions(plan, artifacts_dir)


def test_batch_skips_replay_on_source_failure_and_keeps_all_visible(tmp_path: Path) -> None:
    from factory.batch import build_batch_plan, execute_batch

    artifacts_dir = tmp_path / "artifacts"
    plan = build_batch_plan(batch_id="fail-001", artifacts_dir=artifacts_dir)
    first_fresh_id = plan.subruns[0].run_id
    paired_replay_id = next(s.run_id for s in plan.subruns if s.source_run_id == first_fresh_id)

    executed: list[str] = []

    def fake_runner(**kwargs: Any) -> RunSummary:
        rid = kwargs["run_id"]
        executed.append(rid)
        if rid == first_fresh_id:
            return RunSummary(run_id=rid, blocked=True, errors=["simulated failure"])
        return RunSummary(run_id=rid, proposed=1, accepted=1)

    report = execute_batch(plan, runner=fake_runner)
    assert len(report["subruns"]) == 18
    by_id = {s["run_id"]: s for s in report["subruns"]}
    assert by_id[first_fresh_id]["status"] == "blocked"
    assert by_id[paired_replay_id]["status"] == "skipped"
    assert paired_replay_id not in executed
    # All other 16 subruns ran
    assert len(executed) == 17
