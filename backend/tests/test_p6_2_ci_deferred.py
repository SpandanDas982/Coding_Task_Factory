"""P6.2 failing-first regressions for CI capability discovery, deferred verification, and trusted CI ingestion."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from factory.b0.schemas import GateResult, LLMResult, Patch, SandboxResult
from factory.issue_pr.models import AcceptanceCriterion, IssuePRRunState, TestRunEvidence
from factory.issue_pr.publisher import PublishBlockedError, publish_draft_pr
from factory.issue_pr.workflow import classify_and_run_verification


def _seed_ci_repo(tmp_path: Path, *, with_ci: bool = True) -> tuple[Path, str]:
    bare = tmp_path / "bare.git"
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(seed)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(seed), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(seed), "config", "user.name", "T"], check=True)
    subprocess.run(["git", "-C", str(seed), "checkout", "-b", "main"], check=True, capture_output=True)
    (seed / "src").mkdir()
    (seed / "tests").mkdir()
    (seed / "frontend" / "src" / "lib").mkdir(parents=True)
    (seed / "src" / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    (seed / "tests" / "test_calc.py").write_text("from src.calc import add\n\ndef test_smoke():\n    assert add(0, 0) == 0\n", encoding="utf-8")
    (seed / "frontend" / "src" / "lib" / "api.ts").write_text("export const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';\n", encoding="utf-8")
    if with_ci:
        (seed / ".github" / "workflows").mkdir(parents=True)
        (seed / ".github" / "workflows" / "ci-cd.yml").write_text(
            "name: CI\non: [push, workflow_dispatch]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: pytest -q\n      - run: curl -s http://localhost:8000/health\n        env:\n          VITE_API_BASE_URL: ${{ secrets.VITE_API_BASE_URL }}\n          AWS_ACCESS_KEY_ID: ${{ secrets.AWS_ACCESS_KEY_ID }}\n",
            encoding="utf-8",
        )
    subprocess.run(["git", "-C", str(seed), "add", "."], check=True)
    subprocess.run(["git", "-C", str(seed), "commit", "-m", "init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(seed), "push", "-u", "origin", "main"], check=True, capture_output=True)
    sha = subprocess.check_output(["git", "-C", str(seed), "rev-parse", "HEAD"], text=True).strip()
    return bare, sha


def test_p62_ci_discovery_extracts_secrets_and_workflows_without_values(tmp_path: Path) -> None:
    from factory.issue_pr.ci_discovery import discover_ci_capabilities

    _, _ = _seed_ci_repo(tmp_path, with_ci=True)
    repo_files = {
        ".github/workflows/ci-cd.yml": (tmp_path / "seed" / ".github" / "workflows" / "ci-cd.yml").read_text(),
        "frontend/src/lib/api.ts": (tmp_path / "seed" / "frontend" / "src" / "lib" / "api.ts").read_text(),
    }
    report = discover_ci_capabilities(tmp_path / "seed", repo_files)
    assert "VITE_API_BASE_URL" in report.secret_names
    assert "AWS_ACCESS_KEY_ID" in report.secret_names
    assert ".github/workflows/ci-cd.yml" in report.workflow_files
    assert any("/health" in ep for ep in report.health_endpoints)


def test_p62_investigator_returns_external_verification_required_when_ci_exists(tmp_path: Path) -> None:
    from factory.issue_pr.investigator import investigate_request

    _, _ = _seed_ci_repo(tmp_path, with_ci=True)
    repo_files = {
        ".github/workflows/ci-cd.yml": (tmp_path / "seed" / ".github" / "workflows" / "ci-cd.yml").read_text(),
        "frontend/src/lib/api.ts": (tmp_path / "seed" / "frontend" / "src" / "lib" / "api.ts").read_text(),
    }
    finding = investigate_request(
        tmp_path / "seed",
        repo_files,
        "The server is not responding after the last update in frontend",
    )
    assert finding.classification == "external_verification_required"
    assert ".github/workflows/ci-cd.yml" in finding.evidence_files


def test_p62_ci_result_ingestion_rejects_mismatch_skipped_stale_and_prod_health(tmp_path: Path) -> None:
    from factory.issue_pr.ci_discovery import ingest_ci_result
    from factory.issue_pr.models import CIResultIngest

    st = IssuePRRunState(
        run_id="r-ci",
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
    )

    # 1. Wrong candidate SHA
    bad_sha = CIResultIngest(
        owner="acme", repo="demo", workflow_id="ci-cd.yml", workflow_run_id="101",
        workflow_revision="main", candidate_sha="c" * 40,
        job_conclusions={"verify": "success"}, is_production_health_only=False,
    )
    with pytest.raises(ValueError, match="(?i)sha|mismatch"):
        ingest_ci_result(st, bad_sha)

    # 2. Skipped mandatory job
    skipped = bad_sha.model_copy(update={"candidate_sha": "b" * 40, "job_conclusions": {"verify": "skipped"}})
    res_skip = ingest_ci_result(st, skipped)
    assert res_skip.status == "ci_verification_failed"
    assert res_skip.publish_eligible is False

    # 3. Production health check only cannot validate candidate patch
    prod_only = bad_sha.model_copy(update={"candidate_sha": "b" * 40, "is_production_health_only": True})
    with pytest.raises(ValueError, match="(?i)production|candidate"):
        ingest_ci_result(st, prod_only)

    # 4. Failed CI job
    failed = bad_sha.model_copy(update={"candidate_sha": "b" * 40, "job_conclusions": {"verify": "failure"}})
    res_fail = ingest_ci_result(st, failed)
    assert res_fail.status == "ci_verification_failed"
    assert res_fail.publish_eligible is False


def test_p62_local_pass_with_pending_ci_keeps_publish_eligible_false(tmp_path: Path) -> None:
    bare, sha = _seed_ci_repo(tmp_path, with_ci=True)

    class _SB:
        op_count = 0

        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            self.op_count += 1
            return SandboxResult(exit_code=0, tests={"tests.test_calc::test_smoke": "passed"}, actual_test_ids=["tests.test_calc::test_smoke"])

    st = classify_and_run_verification(
        run_id="p62-diag",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="The server is not responding after the last update in frontend",
        title="Server not responding",
        acceptance_criteria_raw=[{"id": "AC1", "text": "Health check responds"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_SB(),
    )
    assert st.status == "external_verification_pending"
    assert st.publish_eligible is False
    assert st.verification_plan is not None
    assert st.verification_plan.plan_type == "diagnostic"
