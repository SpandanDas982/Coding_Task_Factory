"""Bounded, deterministic CI capability discovery and trusted CI result ingestion."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from factory.issue_pr.models import CIResultIngest, DeferredVerificationPlan, IssuePRRunState, VerificationCheck

_SECRET_REF_RE = re.compile(r"\$\{\{\s*secrets\.([A-Z0-9_]+)\s*\}\}")
_VAR_REF_RE = re.compile(r"\$\{\{\s*vars\.([A-Z0-9_]+)\s*\}\}")
_HEALTH_RE = re.compile(r"(https?://[^\s'\"]+/health[^\s'\"]*|/health\b)")
_TRIGGER_RE = re.compile(r"\b(push|pull_request|workflow_dispatch|schedule)\b")


_UNSAFE_WORKFLOW_RE = re.compile(r"(environment:\s*production|\bsam\s+deploy\b|pull_request_target)", re.IGNORECASE)


class CICapabilityReport(BaseModel):
    """Sanitized summary of repository CI/CD capabilities (names and file:line refs only)."""

    model_config = ConfigDict(extra="ignore")
    workflow_files: list[str] = Field(default_factory=list)
    safe_verification_workflows: list[str] = Field(default_factory=list)
    triggers: list[str] = Field(default_factory=list)
    secret_names: list[str] = Field(default_factory=list)
    var_names: list[str] = Field(default_factory=list)
    health_endpoints: list[str] = Field(default_factory=list)
    has_playwright: bool = False
    evidence_refs: list[str] = Field(default_factory=list)


def discover_ci_capabilities(repo_dir: Path, repo_files: dict[str, str]) -> CICapabilityReport:
    """Inspect .github/workflows and frontend configs for CI capabilities without reading secrets."""
    workflows: list[str] = []
    safe_workflows: list[str] = []
    triggers: set[str] = set()
    secrets: set[str] = set()
    vars_found: set[str] = set()
    health_eps: set[str] = set()
    refs: list[str] = []
    has_playwright = any("playwright.config" in p for p in repo_files)

    for path in sorted(repo_files.keys()):
        if path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")):
            workflows.append(path)
            content = repo_files[path]
            if not _UNSAFE_WORKFLOW_RE.search(content) and "deploy-prod" not in path.lower():
                safe_workflows.append(path)
            for idx, line in enumerate(content.splitlines(), start=1):
                for m in _SECRET_REF_RE.finditer(line):
                    secrets.add(m.group(1))
                    refs.append(f"{path}:{idx}: secrets.{m.group(1)}")
                for m in _VAR_REF_RE.finditer(line):
                    vars_found.add(m.group(1))
                    refs.append(f"{path}:{idx}: vars.{m.group(1)}")
                for m in _HEALTH_RE.finditer(line):
                    health_eps.add(m.group(1))
                for m in _TRIGGER_RE.finditer(line):
                    triggers.add(m.group(1))
        elif path.endswith(("api.ts", "api.js", "playwright.config.ts")):
            for idx, line in enumerate(repo_files[path].splitlines(), start=1):
                for m in _HEALTH_RE.finditer(line):
                    health_eps.add(m.group(1))
                    refs.append(f"{path}:{idx}: {m.group(1)}")

    return CICapabilityReport(
        workflow_files=workflows,
        safe_verification_workflows=safe_workflows,
        triggers=sorted(triggers),
        secret_names=sorted(secrets),
        var_names=sorted(vars_found),
        health_endpoints=sorted(health_eps),
        has_playwright=has_playwright,
        evidence_refs=refs[:25],
    )


def build_deferred_verification_plan(
    *,
    plan_type: Literal["diagnostic", "patch_verification"],
    base_sha: str,
    candidate_sha: str | None,
    ci_report: CICapabilityReport,
    local_baseline_status: Literal["not_run", "pending", "passed", "failed", "blocked"] = "not_run",
) -> DeferredVerificationPlan:
    """Build a structured diagnostic or patch-verification CI plan."""
    wf = ci_report.safe_verification_workflows[0] if ci_report.safe_verification_workflows else None
    checks: list[VerificationCheck] = [
        VerificationCheck(
            check_id="local_backend_suite",
            environment="local_docker",
            command_or_workflow="pytest",
            execution_mode="local",
            mandatory=True,
            expected="pass",
            actual=local_baseline_status,
        ),
        VerificationCheck(
            check_id="deployed_api_health",
            evidence=ci_report.evidence_refs[:5],
            environment="authorized_external_ci",
            command_or_workflow=wf or "proposed_ci_health_check",
            required_config=ci_report.secret_names or ["VITE_API_BASE_URL"],
            execution_mode="deferred_ci",
            mandatory=True,
            expected="pass",
            actual="pending",
            blocking_reason="Requires owner-authorized CI environment with staging URL/secrets.",
        ),
    ]
    return DeferredVerificationPlan(
        plan_type=plan_type,
        base_sha=base_sha,
        candidate_sha=candidate_sha,
        workflow_ref=wf,
        required_config=ci_report.secret_names or ["VITE_API_BASE_URL"],
        checks=checks,
        owner_action_required=(
            "Authorize the external CI verification workflow or configure staging VITE_API_BASE_URL."
        ),
    )


def ingest_ci_result(state: IssuePRRunState, ci_result: CIResultIngest) -> IssuePRRunState:
    """Validate and ingest a trusted CI result for a diagnostic or candidate commit SHA."""
    if ci_result.owner != state.owner or ci_result.repo != state.repo:
        raise ValueError("CI result repository mismatch.")
    plan = state.verification_plan
    is_diagnostic = plan is not None and plan.plan_type == "diagnostic" and state.tested_commit_sha is None
    if not is_diagnostic and ci_result.is_production_health_only:
        raise ValueError("Production health check alone cannot validate a candidate patch.")
    expected_sha = state.base_sha if is_diagnostic else state.tested_commit_sha
    if not expected_sha or ci_result.candidate_sha != expected_sha:
        raise ValueError(
            f"CI result candidate_sha {ci_result.candidate_sha} does not match expected SHA {expected_sha}."
        )
    if plan is not None and plan.workflow_ref and ci_result.workflow_id != plan.workflow_ref:
        raise ValueError(f"CI workflow_id {ci_result.workflow_id!r} does not match {plan.workflow_ref!r}.")
    if not ci_result.job_conclusions:
        return state.model_copy(
            update={"status": "ci_verification_failed", "publish_eligible": False, "ci_result": ci_result}
        )
    bad_jobs = [k for k, v in ci_result.job_conclusions.items() if v != "success"]
    all_ok = not bad_jobs and bool(ci_result.test_outcomes) and all(v == "passed" for v in ci_result.test_outcomes.values())
    updated_plan = plan
    if plan is not None:
        new_checks = [
            c.model_copy(update={"actual": "passed" if all_ok else "failed"})
            if c.execution_mode == "deferred_ci"
            else c
            for c in plan.checks
        ]
        updated_plan = plan.model_copy(update={"checks": new_checks})
    if not all_ok:
        return state.model_copy(
            update={
                "status": "ci_verification_failed",
                "publish_eligible": False,
                "ci_result": ci_result,
                "verification_plan": updated_plan,
                "error": f"Deferred CI jobs did not succeed: {bad_jobs}",
            }
        )
    return state.model_copy(
        update={
            "status": "config_or_service_issue" if is_diagnostic else state.status,
            "publish_eligible": False if is_diagnostic else state.publish_eligible,
            "ci_result": ci_result,
            "verification_plan": updated_plan,
        }
    )
