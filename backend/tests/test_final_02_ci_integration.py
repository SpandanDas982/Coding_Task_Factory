"""FINAL-02 regressions for authoritative CI result ingestion and publish blocking."""

from __future__ import annotations

from pathlib import Path

import pytest

from factory.b0.schemas import GateResult
from factory.issue_pr.ci_discovery import CICapabilityReport, build_deferred_verification_plan, ingest_ci_result
from factory.issue_pr.models import CIResultIngest, IssuePRRunState, TestRunEvidence
from factory.issue_pr.publisher import PublishBlockedError, publish_draft_pr


def test_final02_empty_test_outcomes_rejected_by_ingest_ci_result() -> None:
    report = CICapabilityReport(workflow_files=[".github/workflows/ci-test.yml"], safe_verification_workflows=[".github/workflows/ci-test.yml"])
    plan = build_deferred_verification_plan(
        plan_type="patch_verification",
        base_sha="a" * 40,
        candidate_sha="b" * 40,
        ci_report=report,
        local_baseline_status="passed",
    )
    st = IssuePRRunState(
        run_id="r-empty-ci",
        status="external_verification_pending",
        publish_eligible=False,
        owner="acme",
        repo="demo",
        repo_url="https://github.com/acme/demo",
        base_branch="main",
        base_sha="a" * 40,
        tested_commit_sha="b" * 40,
        request_text="Fix",
        title="Fix",
        verification_plan=plan,
    )
    ci_res = CIResultIngest(
        owner="acme",
        repo="demo",
        workflow_id=".github/workflows/ci-test.yml",
        workflow_run_id="123",
        workflow_revision="main",
        candidate_sha="b" * 40,
        job_conclusions={"test": "success"},
        test_outcomes={},
    )
    updated = ingest_ci_result(st, ci_res)
    assert updated.status == "ci_verification_failed"
    assert updated.publish_eligible is False


def test_final02_publisher_blocks_pending_deferred_ci_checks(tmp_path: Path) -> None:
    report = CICapabilityReport(workflow_files=[".github/workflows/ci-test.yml"], safe_verification_workflows=[".github/workflows/ci-test.yml"])
    plan = build_deferred_verification_plan(
        plan_type="patch_verification",
        base_sha="a" * 40,
        candidate_sha="b" * 40,
        ci_report=report,
        local_baseline_status="passed",
    )
    ev_p = TestRunEvidence(name="s", command="pytest", expected="pass", actual="pass", exit_code=0, passed=1, duration_s=0.1)
    ev_f = TestRunEvidence(name="s", command="pytest", expected="fail", actual="fail", exit_code=1, failed=1, duration_s=0.1)
    run_id = "r-pending-ci"
    art = tmp_path / "art"
    (art / run_id).mkdir(parents=True)
    st = IssuePRRunState(
        run_id=run_id,
        status="passed",
        publish_eligible=True,
        owner="acme",
        repo="demo",
        repo_url="https://github.com/acme/demo",
        base_branch="main",
        base_sha="a" * 40,
        tested_commit_sha="b" * 40,
        tested_patch_hash="c" * 64,
        request_text="Fix",
        title="Fix",
        before_suite=ev_p,
        before_acceptance=ev_f,
        after_acceptance=ev_p,
        after_suite=ev_p,
        frozen_test_hashes={"tests/test_ac.py": "d" * 64},
        stage_history=["gates_passed"],
        gate_results=[GateResult(gate=f"G{i}", verdict="pass") for i in range(1, 8)],
        verification_plan=plan,
    )
    (art / run_id / "issue_pr.json").write_text(st.model_dump_json(), encoding="utf-8")

    class _FakeGH:
        def verify_repo_access(self, *_a: object, **_kw: object) -> object:
            from factory.github.models import AuthorizedRepo
            return AuthorizedRepo(id=1, owner="acme", name="demo", full_name="acme/demo", default_branch="main", html_url="https://github.com/acme/demo", clone_url="https://github.com/acme/demo", installation_id=1)

        def resolve_branch_head(self, *_a: object, **_kw: object) -> tuple[str, str]:
            return "main", "a" * 40

    with pytest.raises(PublishBlockedError, match="incomplete deferred CI checks"):
        publish_draft_pr(run_id=run_id, artifacts_dir=art, workspace_root=tmp_path / "ws", gh_client=_FakeGH(), user_token="tok")  # type: ignore[arg-type]
