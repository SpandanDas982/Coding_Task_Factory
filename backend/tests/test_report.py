"""Tests for factory report generation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from factory.b0.schemas import (
    ArenaResult,
    EvalResult,
    GateResult,
    Patch,
    Requirement,
    RunManifest,
    RunSummary,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.cli import main
from factory.report import generate_evidence_report
from factory.storage.store import FileStore


def _seed_run(
    store: FileStore,
    run_id: str,
    *,
    provider_identity: str,
    mode: str = "live",
    source_run_id: str | None = None,
    proposed: int = 1,
    accepted: int = 1,
    rejected: int = 0,
    errored: int = 0,
    blocked: bool = False,
    errors: list[str] | None = None,
    wall_time_s: float = 1.5,
    with_task: bool = True,
) -> None:
    store.save_run(
        RunManifest(
            run_id=run_id,
            repo_sha="811910ccf6eeb84a76bf5fdd8ce36800737edf22",
            mode=mode,
            source_run_id=source_run_id,
            provider_identity=provider_identity,
            runtime_identity="py312-fixture" if provider_identity == "fixture" else "py312",
        ),
        RunSummary(
            run_id=run_id,
            proposed=proposed,
            accepted=accepted,
            rejected=rejected,
            errored=errored,
            blocked=blocked,
            errors=errors or [],
            wall_time_s=wall_time_s,
            tokens_used=100 if accepted else 0,
        ),
    )
    if with_task:
        bundle = TaskBundle(
            task_id="task-001",
            run_id=run_id,
            idea=TaskIdea(
                candidate_id="cand-1",
                task_type="B",
                title="Sample",
                rationale="Rationale",
                target_files=["src/mod.py"],
            ),
            spec=TaskSpec(
                task_id="task-001",
                title="Sample",
                description="Desc",
                requirements=[Requirement(id="R1", text="Must work")],
            ),
            stub_patch=Patch(files={"src/mod.py": "def f(): return 0\n"}),
            reference_patch=Patch(files={"src/mod.py": "def f(): return 1\n"}),
            tests=TestSuite(files={"tests/test_mod.py": "def test_f(): assert True\n"}, expected_node_ids=["tests/test_mod.py::test_f"]),
            gate_results=[
                GateResult(
                    gate="G1",
                    verdict="pass" if rejected == 0 else "fail",
                    reason_code="" if rejected == 0 else "G1_STUB_PASSED",
                    details="stub passed" if rejected else "ok",
                )
            ],
            eval_results=[
                EvalResult(role="WEAK", model="m-weak", resolved=False, status="completed", tokens=50),
                EvalResult(role="STRONG", model="m-strong", resolved=True, status="completed", tokens=50),
            ],
            arena_result=ArenaResult(outcomes={"alt-1": "killed"}, repair_attempt=1),
        )
        store.save_task(bundle, run_id=run_id)


def test_report_separates_fixtures_from_live_and_handles_missing_cost(tmp_path: Path) -> None:
    artifacts_dir = tmp_path / "artifacts"
    store = FileStore(artifacts_dir)

    # Fixture run + fixture replay (2 accepted tasks in fixture, should NOT count as live!)
    _seed_run(store, "demo-fix-1", provider_identity="fixture", proposed=1, accepted=1)
    _seed_run(store, "demo-fix-1-replay", provider_identity="fixture", mode="replay", source_run_id="demo-fix-1", proposed=1, accepted=1)

    # Live zero-proposal blocked run
    _seed_run(store, "live-blocked", provider_identity="nebius", proposed=0, accepted=0, blocked=True, errors=["quota exceeded"], wall_time_s=0.0, with_task=False)

    # Live rejected/errored run
    _seed_run(store, "live-rejected", provider_identity="nebius", proposed=2, accepted=0, rejected=1, errored=1, errors=["sandbox timeout"], wall_time_s=2.0)

    out_path = tmp_path / "reports" / "EVIDENCE.md"
    md = generate_evidence_report(artifacts_dir=artifacts_dir, output_path=out_path)

    assert out_path.is_file()
    assert "## Live runs" in md
    assert "## Replays" in md
    assert "## Fixtures" in md
    assert "live-blocked" in md
    assert "live-rejected" in md
    assert "G1_STUB_PASSED" in md
    assert "unavailable" in md.lower()
    # Live accepted total must be 0, not 1 or 2 from fixtures
    assert "Live accepted: 0" in md or "| Total | 2 | 0 | 1 | 1 |" in md


def test_report_cli_writes_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    artifacts_dir = tmp_path / "artifacts"
    store = FileStore(artifacts_dir)
    _seed_run(store, "demo-fix-1", provider_identity="fixture", proposed=1, accepted=1)

    out_path = tmp_path / "reports" / "EVIDENCE.md"
    rc = main(["report", "--artifacts-dir", str(artifacts_dir), "--output", str(out_path)])
    assert rc == 0
    assert out_path.is_file()
    payload = json.loads(capsys.readouterr().out)
    assert payload["output_path"] == str(out_path)
