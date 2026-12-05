"""Bounded qualification runner for exporting and verifying Harbor 0.25.x tasks."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from factory.b0.config import BudgetConfig
from factory.harbor.exporter import export_harbor_task
from factory.pipeline import run_pipeline
from factory.storage.store import FileStore


def _log_qualify(log_path: Path, message: str) -> None:
    """Append a timestamped line to qualify.log and print to stdout."""
    ts = datetime.now(timezone.utc).isoformat()
    line = f"[{ts}] {message}"
    print(message, flush=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()


def _is_pid_alive(pid: int) -> bool:
    """Return True if a process with the given PID is currently alive."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def reconcile_stale_status(status_path: Path, log_path: Path) -> None:
    """Reconcile a stale 'running' qualify_status.json if its worker PID is no longer alive."""
    if not status_path.is_file():
        return
    try:
        data = json.loads(status_path.read_text(encoding="utf-8"))
    except Exception:
        return
    if data.get("status") != "running":
        return
    worker_pid = data.get("worker_pid")
    if isinstance(worker_pid, int) and _is_pid_alive(worker_pid):
        return
    data["status"] = "interrupted"
    data["exit_reason"] = "stale_worker_reconciled"
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    status_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    _log_qualify(log_path, f"Reconciled stale running status (worker_pid={worker_pid}).")


def _write_qualify_status(
    status_path: Path,
    *,
    status: str,
    current_stage: str,
    attempt: int,
    max_attempts: int,
    run_id: str | None,
    qualified: list[str],
    target_count: int,
    exit_reason: str | None = None,
    tb: str | None = None,
    last_progress: dict[str, Any] | None = None,
    elapsed_s: float | None = None,
    remaining_s: float | None = None,
) -> None:
    """Persist current qualification stage, terminal status, and exit reason."""
    payload: dict[str, Any] = {
        "status": status,
        "worker_pid": os.getpid(),
        "current_stage": current_stage,
        "attempt": attempt,
        "max_attempts": max_attempts,
        "run_id": run_id,
        "qualified_count": len(qualified),
        "target_count": target_count,
        "qualified": qualified,
        "exit_reason": exit_reason,
        "traceback": tb,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if last_progress is not None:
        payload["last_progress"] = last_progress
    if elapsed_s is not None:
        payload["elapsed_s"] = round(elapsed_s, 1)
    if remaining_s is not None:
        payload["remaining_s"] = round(remaining_s, 1)
    status_path.parent.mkdir(parents=True, exist_ok=True)
    status_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def verify_raw_harbor_evidence(out_dir: Path, expected_agent: str) -> tuple[bool, str]:
    """Verify raw Harbor verifier artifacts (verdict.json, ctrf.json, test-stdout.txt) beyond reward summary."""
    if not out_dir.is_dir():
        return False, "missing_out_dir"

    # Check verdict.json if present (emitted by exporter.py test.sh)
    verdict_files = sorted(out_dir.glob("**/verdict.json"))
    if verdict_files:
        try:
            verdict = json.loads(verdict_files[-1].read_text(encoding="utf-8"))
            if verdict.get("infra_error"):
                return False, "verdict_infra_error"
            if int(verdict.get("regression_failed", 0) or 0) != 0:
                return False, f"verdict_regression_failed({verdict.get('regression_failed')})"
            feat_total = int(verdict.get("feature_total", 0) or 0)
            feat_passed = int(verdict.get("feature_passed", 0) or 0)
            if feat_total <= 0:
                return False, "verdict_zero_feature_tests"
            if expected_agent == "nop" and feat_passed > 0:
                return False, f"nop_partial_or_full_pass({feat_passed}/{feat_total})"
            if expected_agent == "oracle" and feat_passed < feat_total:
                return False, f"oracle_incomplete({feat_passed}/{feat_total})"
            return True, f"verdict_verified({feat_passed}/{feat_total})"
        except Exception as exc:
            return False, f"verdict_parse_error:{exc}"

    # Check ctrf.json if present
    ctrf_files = sorted(out_dir.glob("**/ctrf.json"))
    if ctrf_files:
        try:
            ctrf = json.loads(ctrf_files[-1].read_text(encoding="utf-8"))
            summary = (ctrf.get("results") or {}).get("summary") or {}
            tests = int(summary.get("tests", 0) or 0)
            passed = int(summary.get("passed", 0) or 0)
            failed = int(summary.get("failed", 0) or 0)
            if tests <= 0:
                return False, "ctrf_zero_tests"
            if expected_agent == "nop" and failed <= 0:
                return False, "nop_no_failures_in_ctrf"
            if expected_agent == "oracle" and (passed <= 0 or failed > 0):
                return False, f"oracle_ctrf_mismatch(passed={passed},failed={failed})"
            return True, "ctrf_verified"
        except Exception as exc:
            return False, f"ctrf_parse_error:{exc}"

    # Fallback: check test-stdout.txt if present
    stdout_files = sorted(out_dir.glob("**/test-stdout.txt"))
    if stdout_files:
        text = stdout_files[-1].read_text(encoding="utf-8", errors="replace")
        if "no tests ran" in text.lower() or "collected 0 items" in text.lower():
            return False, "no_tests_ran"
        if expected_agent == "oracle" and ("failed" in text.lower() or "error" in text.lower()) and "passed" not in text.lower():
            return False, "oracle_stdout_error"
        return True, "stdout_verified"

    return False, "missing_raw_verifier_files"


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


def _compute_package_sha256(task_dir: Path) -> str:
    """Compute a deterministic SHA-256 digest over all files in a Harbor task directory."""
    h = hashlib.sha256()
    for f in sorted(task_dir.rglob("*")):
        if f.is_file() and f.name != "harbor_evidence.json":
            h.update(f.relative_to(task_dir).as_posix().encode("utf-8"))
            h.update(f.read_bytes())
    return h.hexdigest()


def list_verified_harbor_tasks(harbor_dir: Path) -> list[str]:
    """Return task names that have verified nop=0.0, oracle=1.0, valid package hash, and distinct features."""
    if not harbor_dir.is_dir():
        return []
    verified: list[str] = []
    seen_features: set[str] = set()
    for p in sorted(harbor_dir.iterdir()):
        ev_path = p / "harbor_evidence.json"
        if not p.is_dir() or not ev_path.is_file():
            continue
        try:
            ev = json.loads(ev_path.read_text(encoding="utf-8"))
            expected_sha = ev.get("package_sha256")
            if not expected_sha or expected_sha != _compute_package_sha256(p):
                continue
            if ev.get("nop_raw_check") == "missing_raw_verifier_files" or ev.get("oracle_raw_check") == "missing_raw_verifier_files":
                continue
            inst_path = p / "instruction.md"
            feat_key = inst_path.read_text(encoding="utf-8").splitlines()[0].strip().lower() if inst_path.is_file() else p.name
            if feat_key in seen_features:
                continue
            if (
                ev.get("nop_reward") == 0.0
                and ev.get("nop_exceptions") == 0
                and ev.get("oracle_reward") == 1.0
                and ev.get("oracle_exceptions") == 0
            ):
                seen_features.add(feat_key)
                verified.append(p.name)
        except Exception:
            continue
    return verified


_REQUIRED_GATES = {"G1", "G2", "G3", "G4", "G5", "G6", "G7"}


def discover_recoverable_bundles(
    artifacts_dir: Path,
    harbor_dir: Path,
    base_sha: str,
    store: FileStore,
) -> list[tuple[str, str, Any]]:
    """Discover eligible historical accepted Type B bundles not yet Harbor-verified."""
    verified_names = set(list_verified_harbor_tasks(harbor_dir))
    recoverable: list[tuple[str, str, Any]] = []
    if not artifacts_dir.is_dir():
        return recoverable
    for run_dir in sorted(artifacts_dir.iterdir()):
        tasks_dir = run_dir / "tasks"
        manifest_path = run_dir / "manifest.json"
        if not run_dir.is_dir() or not tasks_dir.is_dir() or not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if manifest.get("repo_sha") != base_sha:
            continue
        for task_path in sorted(tasks_dir.iterdir()):
            if not task_path.is_dir() or not (task_path / "task.json").is_file():
                continue
            target_name = f"{run_dir.name}-{task_path.name}"
            if target_name in verified_names:
                continue
            if not (task_path / "passport.json").is_file():
                continue
            try:
                bundle = store.load_task(run_dir.name, task_path.name)
            except Exception:
                continue
            if bundle.error is not None or bundle.idea.task_type != "B":
                continue
            passed_gates = {g.gate for g in bundle.gate_results if g.verdict == "pass"}
            if not _REQUIRED_GATES.issubset(passed_gates):
                continue
            if any(g.verdict in ("fail", "error") for g in bundle.gate_results):
                continue
            recoverable.append((run_dir.name, task_path.name, bundle))
    return recoverable


def _export_and_verify_bundle(
    *,
    run_id: str,
    task_id: str,
    bundle: Any,
    harbor_dir: Path,
    workspace_root: Path,
    repo_url: str,
    base_sha: str,
    license_name: str,
    harbor_bin: str,
    log_path: Path,
    set_stage: Any,
) -> bool:
    """Export a task bundle to Harbor and verify both NOP and Oracle runs."""
    ws_repo_path = workspace_root / run_id
    repo_path = ws_repo_path if ws_repo_path.is_dir() else None
    set_stage("export")
    htask = export_harbor_task(
        bundle,
        harbor_dir,
        repo_path=repo_path,
        repo_url=repo_url,
        base_commit=base_sha,
        license_name=license_name,
    )
    set_stage("harbor_nop")
    nop_out = Path(f"/tmp/harbor-{htask.name}-nop")
    nop_r, nop_err = run_harbor_agent(htask, "nop", nop_out, harbor_bin)
    nop_raw_ok, nop_raw_reason = verify_raw_harbor_evidence(nop_out, "nop")

    set_stage("harbor_oracle")
    ora_out = Path(f"/tmp/harbor-{htask.name}-oracle")
    ora_r, ora_err = run_harbor_agent(htask, "oracle", ora_out, harbor_bin)
    ora_raw_ok, ora_raw_reason = verify_raw_harbor_evidence(ora_out, "oracle")

    _log_qualify(
        log_path,
        f"Harbor {htask.name}: nop={nop_r} (err={nop_err}, raw={nop_raw_reason}), "
        f"oracle={ora_r} (err={ora_err}, raw={ora_raw_reason})",
    )
    if (
        nop_r == 0.0
        and nop_err == 0
        and nop_raw_ok
        and ora_r == 1.0
        and ora_err == 0
        and ora_raw_ok
    ):
        (htask / "harbor_evidence.json").write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "task_id": task_id,
                    "package_sha256": _compute_package_sha256(htask),
                    "nop_reward": nop_r,
                    "nop_exceptions": nop_err,
                    "nop_raw_check": nop_raw_reason,
                    "oracle_reward": ora_r,
                    "oracle_exceptions": ora_err,
                    "oracle_raw_check": ora_raw_reason,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return True
    return False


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
    heartbeat_interval_s: float = 10.0,
    recover_only: bool = False,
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
        log_path = artifacts_dir / "qualify.log"
        status_path = artifacts_dir / "qualify_status.json"
        reconcile_stale_status(status_path, log_path)
        qualified = list_verified_harbor_tasks(harbor_dir)
        _log_qualify(log_path, f"Verified Harbor tasks ({len(qualified)}/{target_count}): {qualified}")

        state_lock = threading.Lock()
        state: dict[str, Any] = {
            "stage": "init",
            "attempt": 0,
            "run_id": None,
            "last_progress": None,
            "op_start_t": start_t,
            "signal_reason": None,
        }

        def _persist_running(stage: str | None = None, progress: dict[str, Any] | None = None) -> None:
            now = time.monotonic()
            with state_lock:
                if stage is not None and stage != state["stage"]:
                    state["stage"] = stage
                    state["op_start_t"] = now
                if progress is not None:
                    state["last_progress"] = progress
                _write_qualify_status(
                    status_path,
                    status="running",
                    current_stage=state["stage"],
                    attempt=state["attempt"],
                    max_attempts=max_attempts,
                    run_id=state["run_id"],
                    qualified=qualified,
                    target_count=target_count,
                    last_progress=state["last_progress"],
                    elapsed_s=now - state["op_start_t"],
                    remaining_s=max(0.0, overall_wall_time_s - (now - start_t)),
                )

        def _on_progress(payload: dict[str, Any]) -> None:
            stage = payload.get("stage")
            parts = [f"stage={stage}" if stage else None]
            for key in ("model_role", "event", "gate", "verdict", "retry", "tokens_used", "sandbox_ops", "call_duration_s"):
                if payload.get(key) is not None:
                    parts.append(f"{key}={payload[key]}")
            _log_qualify(log_path, "[progress] " + " ".join(p for p in parts if p))
            _persist_running(stage=stage, progress=payload)

        stop_hb = threading.Event()

        def _heartbeat() -> None:
            while not stop_hb.wait(heartbeat_interval_s):
                now = time.monotonic()
                with state_lock:
                    op_elapsed = now - state["op_start_t"]
                    rem = max(0.0, overall_wall_time_s - (now - start_t))
                    cur_stage = state["stage"]
                _log_qualify(log_path, f"[heartbeat] stage={cur_stage} op_elapsed={op_elapsed:.1f}s remaining={rem:.1f}s")
                _persist_running()

        hb_thread = threading.Thread(target=_heartbeat, name="qualify-heartbeat", daemon=True)
        hb_thread.start()

        prev_sigint = signal.getsignal(signal.SIGINT)
        prev_sigterm = signal.getsignal(signal.SIGTERM)

        def _handle_signal(signum: int, _frame: Any) -> None:
            with state_lock:
                state["signal_reason"] = f"signal:{signum}"
            if signum == signal.SIGINT:
                raise KeyboardInterrupt(f"Received signal {signum}")
            raise SystemExit(128 + signum)

        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGINT, _handle_signal)
            signal.signal(signal.SIGTERM, _handle_signal)

        _persist_running(stage="init")

        current_attempt = 0
        current_run_id: str | None = None
        exit_reason = "max_attempts_reached"
        terminal_status = "exhausted"

        try:
            # Phase 0: Recover any eligible historical accepted bundles before calling run_pipeline().
            recoverable = discover_recoverable_bundles(artifacts_dir, harbor_dir, base_sha, store)
            if recoverable:
                _log_qualify(log_path, f"Discovered {len(recoverable)} recoverable accepted bundle(s).")
            for rec_run_id, rec_task_id, rec_bundle in recoverable:
                if len(qualified) >= target_count:
                    break
                with state_lock:
                    state["run_id"] = rec_run_id
                current_run_id = rec_run_id
                if _export_and_verify_bundle(
                    run_id=rec_run_id,
                    task_id=rec_task_id,
                    bundle=rec_bundle,
                    harbor_dir=harbor_dir,
                    workspace_root=workspace_root,
                    repo_url=repo_url,
                    base_sha=base_sha,
                    license_name=license_name,
                    harbor_bin=harbor_bin,
                    log_path=log_path,
                    set_stage=lambda s: _persist_running(stage=s),
                ):
                    qualified = list_verified_harbor_tasks(harbor_dir)

            if recover_only:
                exit_reason = "target_reached" if len(qualified) >= target_count else "recover_only_complete"
                terminal_status = "completed" if len(qualified) >= target_count else "exhausted"
            else:
                for attempt in range(1, max_attempts + 1):
                    current_attempt = attempt
                    if len(qualified) >= target_count:
                        exit_reason = "target_reached"
                        terminal_status = "completed"
                        break
                    remaining = overall_wall_time_s - (time.monotonic() - start_t)
                    if remaining <= 60:
                        _log_qualify(log_path, "Overall qualification wall-time budget exhausted.")
                        exit_reason = "wall_time_exhausted"
                        terminal_status = "exhausted"
                        break

                    deficit = target_count - len(qualified)
                    run_id = f"click-h4-{int(time.time())}-{os.urandom(2).hex()}"
                    current_run_id = run_id
                    with state_lock:
                        state["attempt"] = attempt
                        state["run_id"] = run_id
                    _log_qualify(log_path, f"\n--- Attempt {attempt}/{max_attempts}: {run_id} (deficit={deficit}) ---")
                    _persist_running(stage="pipeline")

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
                        progress_callback=_on_progress,
                    )
                    _log_qualify(
                        log_path,
                        f"Run {run_id}: proposed={summary.proposed} accepted={summary.accepted} "
                        f"rejected={summary.rejected} errored={summary.errored} tokens={summary.tokens_used}",
                    )

                    if summary.accepted > 0:
                        run_dir = store._run_dir(run_id)
                        for task_path in sorted((run_dir / "tasks").iterdir()):
                            if not task_path.is_dir():
                                continue
                            bundle = store.load_task(run_id, task_path.name)
                            if bundle.error is not None or any(g.verdict in ("fail", "error") for g in bundle.gate_results):
                                continue
                            if _export_and_verify_bundle(
                                run_id=run_id,
                                task_id=task_path.name,
                                bundle=bundle,
                                harbor_dir=harbor_dir,
                                workspace_root=workspace_root,
                                repo_url=repo_url,
                                base_sha=base_sha,
                                license_name=license_name,
                                harbor_bin=harbor_bin,
                                log_path=log_path,
                                set_stage=lambda s: _persist_running(stage=s),
                            ):
                                qualified = list_verified_harbor_tasks(harbor_dir)
                            if len(qualified) >= target_count:
                                exit_reason = "target_reached"
                                terminal_status = "completed"
                                break

            if len(qualified) >= target_count:
                exit_reason = "target_reached"
                terminal_status = "completed"
            _write_qualify_status(
                status_path,
                status=terminal_status,
                current_stage="done",
                attempt=current_attempt,
                max_attempts=max_attempts,
                run_id=current_run_id,
                qualified=qualified,
                target_count=target_count,
                exit_reason=exit_reason,
            )
            return qualified
        except BaseException as exc:
            tb_str = traceback.format_exc()
            is_interrupt = isinstance(exc, (KeyboardInterrupt, SystemExit))
            with state_lock:
                sig_reason = state.get("signal_reason")
            reason = sig_reason or f"exception:{type(exc).__name__}"
            _log_qualify(log_path, f"Qualification terminated ({reason}): {exc}\n{tb_str}")
            _write_qualify_status(
                status_path,
                status="interrupted" if is_interrupt else "failed",
                current_stage="terminated",
                attempt=current_attempt,
                max_attempts=max_attempts,
                run_id=current_run_id,
                qualified=qualified,
                target_count=target_count,
                exit_reason=reason,
                tb=tb_str,
            )
            raise
        finally:
            stop_hb.set()
            hb_thread.join(timeout=2.0)
            if threading.current_thread() is threading.main_thread():
                signal.signal(signal.SIGINT, prev_sigint)
                signal.signal(signal.SIGTERM, prev_sigterm)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Harbor qualification runner")
    parser.add_argument("--recover-only", action="store_true", help="Verify historical accepted bundles without LLM inference")
    parser.add_argument("--target-count", type=int, default=5)
    args = parser.parse_args()
    result = run_qualification_loop(target_count=args.target_count, recover_only=args.recover_only)
    print(f"FINAL VERIFIED ({len(result)}): {result}")
    sys.exit(0 if len(result) >= args.target_count else 1)
