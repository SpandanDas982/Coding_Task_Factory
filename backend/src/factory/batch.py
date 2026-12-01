"""Batch planning and execution for three-repository evaluation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from factory.b0.config import BudgetConfig
from factory.b0.schemas import RunSummary
from factory.pipeline import run_pipeline

_DEFAULT_EVAL_CONFIG_NAMES = (
    "itsdangerous-eval.yaml",
    "tinydb-eval.yaml",
    "more-itertools-eval.yaml",
)


def default_eval_configs() -> list[Path]:
    """Return the three pinned evaluation config paths."""
    repo_root = Path(__file__).resolve().parents[3]
    cwd_configs = Path("configs")
    base = cwd_configs if (cwd_configs / _DEFAULT_EVAL_CONFIG_NAMES[0]).is_file() else (repo_root / "configs")
    return [base / name for name in _DEFAULT_EVAL_CONFIG_NAMES]


@dataclass(frozen=True)
class PlannedSubrun:
    """Single subrun entry in a batch plan."""

    run_id: str
    repo_slug: str
    config_path: str
    repo_url: str
    repo_sha: str
    task_type: Literal["A", "B"]
    mode: Literal["fresh", "replay"]
    source_run_id: str | None
    tasks: int
    artifacts_dir: str
    workspace_root: str
    test_cmd: str
    image_tag: str | None
    effective_budget: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "repo_slug": self.repo_slug,
            "config_path": self.config_path,
            "repo_url": self.repo_url,
            "repo_sha": self.repo_sha,
            "task_type": self.task_type,
            "mode": self.mode,
            "source_run_id": self.source_run_id,
            "tasks": self.tasks,
            "artifacts_dir": self.artifacts_dir,
            "workspace_root": self.workspace_root,
            "test_cmd": self.test_cmd,
            "image_tag": self.image_tag,
            "effective_budget": self.effective_budget,
        }


@dataclass(frozen=True)
class BatchPlan:
    """Complete 18-subrun evaluation plan."""

    batch_id: str
    subruns: list[PlannedSubrun] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "plan_size": len(self.subruns),
            "subruns": [s.to_dict() for s in self.subruns],
        }


def _repo_slug(repo_url: str, config_path: Path) -> str:
    tail = repo_url.rstrip("/").split("/")[-1]
    return tail or config_path.stem.replace("-eval", "")


def build_batch_plan(
    config_paths: list[Path] | None = None,
    batch_id: str | None = None,
    artifacts_dir: Path | None = None,
    workspace_root: Path | None = None,
    tasks_override: int | None = None,
) -> BatchPlan:
    """Build the 3 repos x 2 task types x (2 fresh + 1 replay) = 18 subruns plan."""
    from factory.cli import load_config_file

    paths = config_paths if config_paths is not None else default_eval_configs()
    bid = batch_id or datetime.now(timezone.utc).strftime("batch-%Y%m%d-%H%M%S")
    subruns: list[PlannedSubrun] = []

    for cfg_path in paths:
        cfg = load_config_file(cfg_path)
        repo_url = str(cfg.get("repo_url", ""))
        repo_sha = str(cfg.get("repo_sha", ""))
        if not repo_url or not repo_sha:
            raise ValueError(f"Config missing repo_url or repo_sha: {cfg_path}")

        slug = _repo_slug(repo_url, cfg_path)
        raw_budget = cfg.get("budgets")
        budget = BudgetConfig.model_validate(raw_budget) if isinstance(raw_budget, dict) else BudgetConfig()
        tasks = tasks_override if tasks_override is not None else int(cfg.get("tasks", 12))
        art_dir = str(artifacts_dir or cfg.get("artifacts_dir") or "./artifacts")
        ws_root = str(workspace_root or cfg.get("workspace_root") or "./.workspaces")
        test_cmd = str(cfg.get("test_cmd") or "PYTHONPATH=src pytest -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml")
        image_tag = cfg.get("image_tag")

        for task_type in ("A", "B"):
            fresh_1_id = f"{bid}-{slug}-type-{task_type.lower()}-fresh-1"
            fresh_2_id = f"{bid}-{slug}-type-{task_type.lower()}-fresh-2"
            replay_1_id = f"{bid}-{slug}-type-{task_type.lower()}-replay-1"

            for rid, mode, src in (
                (fresh_1_id, "fresh", None),
                (fresh_2_id, "fresh", None),
                (replay_1_id, "replay", fresh_1_id),
            ):
                subruns.append(
                    PlannedSubrun(
                        run_id=rid,
                        repo_slug=slug,
                        config_path=str(cfg_path),
                        repo_url=repo_url,
                        repo_sha=repo_sha,
                        task_type=task_type,
                        mode=mode,
                        source_run_id=src,
                        tasks=tasks,
                        artifacts_dir=art_dir,
                        workspace_root=ws_root,
                        test_cmd=test_cmd,
                        image_tag=str(image_tag) if image_tag else None,
                        effective_budget=budget.model_dump(),
                    )
                )

    return BatchPlan(batch_id=bid, subruns=subruns)


def check_run_id_collisions(plan: BatchPlan, artifacts_dir: Path | None = None) -> None:
    """Fail if any planned run_id duplicates another or already exists on disk."""
    seen: set[str] = set()
    for sub in plan.subruns:
        if sub.run_id in seen:
            raise ValueError(f"Run ID collision within batch plan: {sub.run_id}")
        seen.add(sub.run_id)
        base = artifacts_dir or Path(sub.artifacts_dir)
        if (base / sub.run_id).exists() or (base / "runs" / sub.run_id).exists():
            raise ValueError(f"Run ID collision with existing artifacts: {sub.run_id}")


def execute_batch(
    plan: BatchPlan,
    runner: Callable[..., RunSummary] = run_pipeline,
) -> dict[str, Any]:
    """Execute planned subruns, skipping replays whose source failed while keeping all visible."""
    check_run_id_collisions(plan)
    outcomes: dict[str, str] = {}
    results: list[dict[str, Any]] = []

    for sub in plan.subruns:
        entry = sub.to_dict()
        if sub.mode == "replay" and sub.source_run_id and outcomes.get(sub.source_run_id) != "completed":
            outcomes[sub.run_id] = "skipped"
            entry["status"] = "skipped"
            entry["skip_reason"] = f"source run {sub.source_run_id} did not complete ({outcomes.get(sub.source_run_id, 'unknown')})"
            results.append(entry)
            continue

        try:
            summary = runner(
                repo_url=sub.repo_url,
                repo_sha=sub.repo_sha,
                run_id=sub.run_id,
                workspace_root=Path(sub.workspace_root),
                artifacts_dir=Path(sub.artifacts_dir),
                task_type=sub.task_type,
                tasks=sub.tasks,
                image_tag=sub.image_tag,
                test_cmd=sub.test_cmd,
                replay_mode=(sub.mode == "replay"),
                source_run_id=sub.source_run_id,
                budgets=BudgetConfig.model_validate(sub.effective_budget),
            )
            status = "blocked" if summary.blocked else ("failed" if summary.errored > 0 else "completed")
            outcomes[sub.run_id] = status
            entry["status"] = status
            entry["summary"] = summary.model_dump()
        except Exception as exc:
            outcomes[sub.run_id] = "failed"
            entry["status"] = "failed"
            entry["error"] = str(exc)

        results.append(entry)

    failed_or_blocked = sum(1 for r in results if r["status"] in ("failed", "blocked"))
    return {
        "batch_id": plan.batch_id,
        "plan_size": len(plan.subruns),
        "failed_or_blocked": failed_or_blocked,
        "subruns": results,
    }
