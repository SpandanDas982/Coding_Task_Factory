"""Offline regression tests for qualification observability, interruption, and recovery."""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from factory.harbor.qualify import (
    _compute_package_sha256,
    list_verified_harbor_tasks,
    reconcile_stale_status,
    run_qualification_loop,
    verify_raw_harbor_evidence,
)


def test_reconcile_stale_status_marks_dead_pid_interrupted(tmp_path: Path) -> None:
    status_path = tmp_path / "qualify_status.json"
    log_path = tmp_path / "qualify.log"
    status_path.write_text(
        json.dumps({"status": "running", "worker_pid": 99999999, "current_stage": "pipeline"}),
        encoding="utf-8",
    )
    reconcile_stale_status(status_path, log_path)
    updated = json.loads(status_path.read_text(encoding="utf-8"))
    assert updated["status"] == "interrupted"
    assert updated["exit_reason"] == "stale_worker_reconciled"
    assert "Reconciled stale running status" in log_path.read_text(encoding="utf-8")


def test_qualify_progress_callback_and_heartbeat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    artifacts_dir = tmp_path / "runs"
    harbor_dir = tmp_path / "harbor"

    def fake_run_pipeline(**kwargs):
        cb = kwargs["progress_callback"]
        cb({"stage": "proposing", "model_role": "PROPOSER", "tokens_used": 120, "call_duration_s": 0.4})
        time.sleep(0.12)
        cb({"stage": "gates", "gate": "G1", "verdict": "pass", "sandbox_ops": 1})
        return SimpleNamespace(proposed=1, accepted=0, rejected=1, errored=0, tokens_used=120)

    monkeypatch.setattr("factory.harbor.qualify.run_pipeline", fake_run_pipeline)

    res = run_qualification_loop(
        target_count=1,
        max_attempts=1,
        artifacts_dir=artifacts_dir,
        harbor_dir=harbor_dir,
        workspace_root=tmp_path / "ws",
        heartbeat_interval_s=0.05,
    )
    assert res == []
    log_text = (artifacts_dir / "qualify.log").read_text(encoding="utf-8")
    assert "[progress] stage=proposing model_role=PROPOSER" in log_text
    assert "[progress] stage=gates" in log_text
    assert "[heartbeat]" in log_text

    status = json.loads((artifacts_dir / "qualify_status.json").read_text(encoding="utf-8"))
    assert status["status"] == "exhausted"
    assert status["exit_reason"] == "max_attempts_reached"


def test_qualify_interruption_persists_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    artifacts_dir = tmp_path / "runs"
    harbor_dir = tmp_path / "harbor"

    def fake_run_pipeline(**kwargs):
        raise KeyboardInterrupt("Simulated Ctrl+C")

    monkeypatch.setattr("factory.harbor.qualify.run_pipeline", fake_run_pipeline)

    with pytest.raises(KeyboardInterrupt):
        run_qualification_loop(
            target_count=1,
            max_attempts=1,
            artifacts_dir=artifacts_dir,
            harbor_dir=harbor_dir,
            workspace_root=tmp_path / "ws",
            heartbeat_interval_s=5.0,
        )

    status = json.loads((artifacts_dir / "qualify_status.json").read_text(encoding="utf-8"))
    assert status["status"] == "interrupted"
    assert status["exit_reason"] == "exception:KeyboardInterrupt"
    assert status["traceback"] is not None


def test_verify_raw_harbor_evidence_ctrf(tmp_path: Path) -> None:
    out = tmp_path / "trial" / "verifier"
    out.mkdir(parents=True)
    (out / "ctrf.json").write_text(
        json.dumps({"results": {"summary": {"tests": 2, "passed": 2, "failed": 0}}}),
        encoding="utf-8",
    )
    ok_nop, reason_nop = verify_raw_harbor_evidence(tmp_path, "nop")
    assert not ok_nop
    assert reason_nop == "nop_no_failures_in_ctrf"

    ok_ora, _ = verify_raw_harbor_evidence(tmp_path, "oracle")
    assert ok_ora


def test_list_verified_harbor_tasks_checks_hash_and_diversity(tmp_path: Path) -> None:
    t1 = tmp_path / "task-a"
    t2 = tmp_path / "task-b"
    for d, title in [(t1, "# Feature Alpha"), (t2, "# Feature Alpha")]:
        d.mkdir(parents=True)
        (d / "instruction.md").write_text(f"{title}\n", encoding="utf-8")
        (d / "harbor_evidence.json").write_text(
            json.dumps(
                {
                    "package_sha256": _compute_package_sha256(d),
                    "nop_reward": 0.0,
                    "nop_exceptions": 0,
                    "nop_raw_check": "verdict_verified(0/3)",
                    "oracle_reward": 1.0,
                    "oracle_exceptions": 0,
                    "oracle_raw_check": "verdict_verified(3/3)",
                }
            ),
            encoding="utf-8",
        )
    # Duplicate feature title rejected
    assert list_verified_harbor_tasks(tmp_path) == ["task-a"]
    # Tampered file invalidates package_sha256
    (t1 / "instruction.md").write_text("# Tampered\n", encoding="utf-8")
    assert list_verified_harbor_tasks(tmp_path) == ["task-b"]
