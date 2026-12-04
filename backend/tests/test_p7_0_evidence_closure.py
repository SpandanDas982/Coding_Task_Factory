"""P7.0 failing-first regressions for CI evidence integrity closure."""

from __future__ import annotations

from pathlib import Path

import pytest

from factory.issue_pr.ci_discovery import CICapabilityReport, build_deferred_verification_plan, ingest_ci_result
from factory.issue_pr.models import CIResultIngest, IssuePRRunState


def test_p70_deferred_plan_does_not_fabricate_local_baseline_pass() -> None:
    report = CICapabilityReport(workflow_files=[".github/workflows/test.yml"], secret_names=["VITE_API_BASE_URL"])
    plan = build_deferred_verification_plan(
        plan_type="diagnostic",
        base_sha="a" * 40,
        candidate_sha=None,
        ci_report=report,
    )
    local_chk = next(c for c in plan.checks if c.check_id == "local_backend_suite")
    assert local_chk.actual == "not_run"


def test_p70_diagnostic_ci_ingestion_succeeds_without_tested_commit_and_keeps_publish_blocked() -> None:
    report = CICapabilityReport(workflow_files=[".github/workflows/test.yml"], secret_names=["VITE_API_BASE_URL"])
    plan = build_deferred_verification_plan(
        plan_type="diagnostic",
        base_sha="a" * 40,
        candidate_sha=None,
        ci_report=report,
        local_baseline_status="passed",
    )
    st = IssuePRRunState(
        run_id="r-diag",
        status="external_verification_pending",
        publish_eligible=False,
        owner="acme",
        repo="demo",
        repo_url="https://github.com/acme/demo",
        base_branch="main",
        base_sha="a" * 40,
        tested_commit_sha=None,
        request_text="Server not responding",
        title="Server not responding",
        verification_plan=plan,
    )
    ci_res = CIResultIngest(
        owner="acme",
        repo="demo",
        workflow_id=".github/workflows/test.yml",
        workflow_run_id="555",
        workflow_revision="main",
        candidate_sha="a" * 40,
        job_conclusions={"health": "success"},
        test_outcomes={"test_health": "passed"},
    )
    updated = ingest_ci_result(st, ci_res)
    assert updated.publish_eligible is False
    assert updated.verification_plan is not None
    dep_chk = next(c for c in updated.verification_plan.checks if c.check_id == "deployed_api_health")
    assert dep_chk.actual == "passed"


def test_p70_ci_ingestion_validates_workflow_id_and_skips_unsafe_deploy_workflows(tmp_path: Path) -> None:
    from factory.issue_pr.ci_discovery import discover_ci_capabilities

    repo_files = {
        ".github/workflows/deploy-prod.yml": "name: Deploy\non: [push]\njobs:\n  deploy:\n    environment: production\n    steps:\n      - run: sam deploy\n",
    }
    report = discover_ci_capabilities(tmp_path, repo_files)
    plan = build_deferred_verification_plan(
        plan_type="diagnostic",
        base_sha="a" * 40,
        candidate_sha=None,
        ci_report=report,
    )
    assert plan.workflow_ref is None
