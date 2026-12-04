"""Issue-to-PR workflow models, evidence, and draft PR state."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

from factory.b0.schemas import GateResult
from factory.issue_pr.investigator import InvestigationFinding

IssuePRStatus = Literal[
    "queued",
    "running",
    "needs_user_input",
    "config_or_service_issue",
    "insufficient_context",
    "issue_not_reproduced",
    "invalid_generated_test",
    "invalid_patch",
    "budget_exhausted",
    "passed",
    "setup_failed",
    "timed_out",
    "missing_results",
    "original_did_not_fail",
    "patch_failed",
    "regression_failed",
    "gate_failed",
    "stale_base",
    "errored",
]


class AcceptanceCriterion(BaseModel):
    """Explicit acceptance criterion derived before running verification."""

    model_config = ConfigDict(extra="ignore")
    id: str
    text: str


class TestRunEvidence(BaseModel):
    """Structured sandbox test execution evidence for before/after comparison."""

    model_config = ConfigDict(extra="ignore")
    name: str
    command: str
    expected: Literal["pass", "fail"]
    actual: Literal["pass", "fail", "timed_out", "infra_error", "missing_results"]
    exit_code: int
    timed_out: bool = False
    infra_error: str | None = None
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0
    duration_s: float = 0.0
    test_ids: list[str] = Field(default_factory=list)
    diagnostic: str | None = None


class IssuePRPublishState(BaseModel):
    """Persisted state for draft PR push and creation recovery."""

    model_config = ConfigDict(extra="ignore")
    status: Literal["not_started", "pushed", "published", "failed"] = "not_started"
    branch_name: str = ""
    head_sha: str = ""
    base_sha: str = ""
    pr_number: int | None = None
    pr_url: str | None = None
    draft: bool = True
    push_succeeded: bool = False
    error: str | None = None
    pushed_at: str | None = None
    published_at: str | None = None


class IssuePRRunState(BaseModel):
    """Complete state and evidence for an issue-to-PR verification run."""

    model_config = ConfigDict(extra="ignore")
    run_id: str
    status: IssuePRStatus = "queued"
    publish_eligible: bool = False
    owner: str
    repo: str
    repo_url: str
    clone_url: str = ""
    base_branch: str
    base_sha: str
    tested_commit_sha: str | None = None
    tested_patch_hash: str | None = None
    installation_id: int | None = None
    request_text: str
    additional_context: str = ""
    title: str
    acceptance_criteria: list[AcceptanceCriterion] = Field(default_factory=list)
    investigation: InvestigationFinding | None = None
    localization: dict[str, Any] | None = None
    unrelated_baseline_failures: list[str] = Field(default_factory=list)
    repro_attempts: int = 0
    patch_attempts: int = 0
    context_expansions: int = 0
    frozen_test_hashes: dict[str, str] = Field(default_factory=dict)
    sandbox_ops: int = 0
    llm_calls: int = 0
    stage_history: list[str] = Field(default_factory=list)
    stage_timings_s: dict[str, float] = Field(default_factory=dict)
    test_cmd: str = ""
    sandbox_image: str = ""
    before_suite: TestRunEvidence | None = None
    before_acceptance: TestRunEvidence | None = None
    after_acceptance: TestRunEvidence | None = None
    after_suite: TestRunEvidence | None = None
    gate_results: list[GateResult] = Field(default_factory=list)
    diff_text: str = ""
    changed_files: list[str] = Field(default_factory=list)
    evidence_md_path: str | None = None
    error: str | None = None
    created_at: str | None = None
    finished_at: str | None = None
    publish_state: IssuePRPublishState = Field(default_factory=IssuePRPublishState)
    idempotency_key: str | None = None
