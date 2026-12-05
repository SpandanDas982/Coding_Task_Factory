"""Bounded qualification runner for exporting and verifying Harbor 0.25.x tasks."""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from factory.b0.config import BudgetConfig
from factory.harbor.exporter import export_harbor_task
from factory.pipeline import run_pipeline
from factory.storage.store import FileStore


def parse_harbor_result(out_dir: Path) -> tuple[float | None, int]:
    """Parse Harbor structured result.json; returns (reward, exceptions_count)."""
    if not out_dir.is_dir():
        return None, 1
    results = sorted(out_dir.glob("*/result.json"))
    if not results:
        return None, 1
    data: dict[str, Any] = json.loads(results[-1].read_text(encoding="utf-8"))

    # Harbor 0.25.x stores stats.evals[*].reward_stats or n_errors / metrics
    n_errors = int(data.get("n_errors", 0) or 0)
    stats = data.get("stats") or {}
    if isinstance(stats, dict):
        n_errors = max(n_errors, int(stats.get("n_errors", 0) or 0))
        evals = stats.get("evals") or {}
        if isinstance(evals, dict):
            for ev in evals.values():
                if not isinstance(ev, dict):
                    continue
                n_errors = max(n_errors, int(ev.get("n_errors", 0) or 0))
                metrics = ev.get("metrics") or []
                for m in metrics:
                    if isinstance(m, dict) and "mean" in m:
                        return float(m["mean"]), n_errors
                rstats = ev.get("reward_stats") or {}
                if isinstance(rstats, dict) and "reward" in rstats and isinstance(rstats["reward"], dict):
                    for k in rstats["reward"]:
                        return float(k), n_errors

    if "mean_reward" in data:
        return float(data["mean_reward"]), n_errors
    if "reward" in data:
        return float(data["reward"]), n_errors
    return None, max(1, n_errors)


def run_harbor_agent(task_dir: Path, agent: str, out_dir: Path, harbor_bin: str = "harbor") -> tuple[float | None, int]:
    """Execute `harbor run` for nop or oracle and parse structured result.json."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        harbor_bin,
        "run",
        "-p",
        str(task_dir),
        "-a",
        agent,
        "-k",
        "1",
        "-o",
        str(out_dir),
        "--no-delete",
        "-y",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return None, 1
    return parse_harbor_result(out_dir)


def list_verified_harbor_tasks(harbor_dir: Path) -> list[str]:
    """Return task names that have verified nop=0.0 and oracle=1.0 in harbor_evidence.json."""
    if not harbor_dir.is_dir():
        return []
    verified: list[str] = []
    for p in sorted(harbor_dir.iterdir()):
        ev_path = p / "harbor_evidence.json"
        if not p.is_dir() or not ev_path.is_file():
            continue
        try:
            ev = json.loads(ev_path.read_text(encoding="utf-8"))
            if (
                ev.get("nop_reward") == 0.0
                and ev.get("nop_exceptions") == 0
                and ev.get("oracle_reward") == 1.0
                and ev.get("oracle_exceptions") == 0
            ):
                verified.append(p.name)
        except Exception:
            continue
    return verified


def run_qualification_loop(
    *,
    repo_url: str = "https://github.com/pallets/click.git",
    base_sha: str = "c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0",
    license_name: str = "BSD-3-Clause",
    target_count: int = 5,
    max_attempts: int = 5,
    overall_wall_time_s: float = 5400.0,
    artifacts_dir: Path = Path("artifacts/runs"),
    harbor_dir: Path = Path("artifacts/harbor_tasks"),
    workspace_root: Path = Path("/tmp/ctf-click-ws"),
    harbor_bin: str = "backend/.venv/bin/harbor",
) -> list[str]:
    """Run bounded Type B generation and Harbor verification until target_count tasks qualify."""
    load_dotenv("backend/.env")
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    harbor_dir.mkdir(parents=True, exist_ok=True)
    lock_path = artifacts_dir / ".qualify.lock"

    with open(lock_path, "w", encoding="utf-8") as lock_file:
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another qualification worker is already active.") from exc

        start_t = time.monotonic()
        store = FileStore(artifacts_dir)
        qualified = list_verified_harbor_tasks(harbor_dir)
        print(f"Verified Harbor tasks ({len(qualified)}/{target_count}): {qualified}", flush=True)

        for attempt in range(1, max_attempts + 1):
            if len(qualified) >= target_count:
                break
            remaining = overall_wall_time_s - (time.monotonic() - start_t)
            if remaining <= 60:
                print("Overall qualification wall-time budget exhausted.", flush=True)
                break

            deficit = target_count - len(qualified)
            run_id = f"click-h4-{int(time.time())}-{os.urandom(2).hex()}"
            print(f"\n--- Attempt {attempt}/{max_attempts}: {run_id} (deficit={deficit}) ---", flush=True)

            summary = run_pipeline(
                repo_url=repo_url,
                repo_sha=base_sha,
                run_id=run_id,
                workspace_root=workspace_root,
                artifacts_dir=artifacts_dir,
                task_type="B",
                tasks=min(deficit, 2),
                budgets=BudgetConfig(
                    max_calls=80,
                    max_tokens=400000,
                    max_wall_time_s=int(min(2400, remaining)),
                    max_sandbox_ops=80,
                    max_retries_per_task=2,
                ),
            )
            print(
                f"Run {run_id}: proposed={summary.proposed} accepted={summary.accepted} "
                f"rejected={summary.rejected} errored={summary.errored} tokens={summary.tokens_used}",
                flush=True,
            )

            if summary.accepted > 0:
                run_dir = store._run_dir(run_id)
                for task_path in sorted((run_dir / "tasks").iterdir()):
                    if not task_path.is_dir():
                        continue
                    bundle = store.load_task(run_id, task_path.name)
                    if bundle.error is not None or any(g.verdict in ("fail", "error") for g in bundle.gate_results):
                        continue
                    htask = export_harbor_task(
                        bundle,
                        harbor_dir,
                        repo_url=repo_url,
                        base_commit=base_sha,
                        license_name=license_name,
                    )
                    nop_r, nop_err = run_harbor_agent(htask, "nop", Path(f"/tmp/harbor-{htask.name}-nop"), harbor_bin)
                    ora_r, ora_err = run_harbor_agent(htask, "oracle", Path(f"/tmp/harbor-{htask.name}-oracle"), harbor_bin)
                    print(f"Harbor {htask.name}: nop={nop_r} (err={nop_err}), oracle={ora_r} (err={ora_err})", flush=True)
                    if nop_r == 0.0 and nop_err == 0 and ora_r == 1.0 and ora_err == 0:
                        (htask / "harbor_evidence.json").write_text(
                            json.dumps(
                                {
                                    "run_id": run_id,
                                    "task_id": task_path.name,
                                    "nop_reward": nop_r,
                                    "nop_exceptions": nop_err,
                                    "oracle_reward": ora_r,
                                    "oracle_exceptions": ora_err,
                                },
                                indent=2,
                            ),
                            encoding="utf-8",
                        )
                        qualified = list_verified_harbor_tasks(harbor_dir)
                    if len(qualified) >= target_count:
                        break

        return qualified


if __name__ == "__main__":
    result = run_qualification_loop()
    print(f"FINAL VERIFIED ({len(result)}): {result}")
    sys.exit(0 if len(result) >= 5 else 1)
