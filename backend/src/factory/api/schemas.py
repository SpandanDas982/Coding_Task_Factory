"""Pydantic wire models for Coding Task Factory API (B13).

Strictly matches API.md Section 3 contract and TypeScript wire shapes.
"""

from __future__ import annotations

import re
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

TaskType = Literal["A", "B"]
TaskOutcome = Literal["accepted", "rejected", "errored", "unknown"]
GateId = Literal["G1", "G2", "G3", "G4", "G5", "G6", "G7"]
GateVerdict = Literal["pass", "fail", "skip", "error"]
ReplayParity = Literal["matched", "mismatch", "unavailable"]
EvidenceStatus = Literal["recorded", "no_candidates", "unavailable"]
DiversityMethod = Literal["embeddings", "tfidf_fallback"]


class ApiError(BaseModel):
    """Standard error response."""
    model_config = ConfigDict(extra="ignore")
    detail: str


class RunsResponse(BaseModel):
    """Response envelope for GET /runs."""
    model_config = ConfigDict(extra="ignore")
    runs: list[str]


class RunSummary(BaseModel):
    """Aggregated run counts, budgets, and error state."""
    model_config = ConfigDict(extra="ignore")
    run_id: str
    proposed: int = 0
    accepted: int = 0
    rejected: int = 0
    errored: int = 0
    blocked: bool = False
    sandbox_ops_used: int = 0
    tokens_used: int = 0
    errors: list[str] = Field(default_factory=list)


class RunManifest(BaseModel):
    """Immutable run-level provenance manifest."""
    model_config = ConfigDict(extra="ignore")
    run_id: str
    repo_sha: str
    provider_identity: str
    runtime_identity: str
    schema_version: str = "3.0"
    policy_version: str = "1.0"
    mode: Literal["live", "replay", "fixture"] | None = None
    source_run_id: str | None = None


RunJobStatus = Literal["queued", "running", "completed", "failed", "blocked"]

_GITHUB_REPO_RE = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
_FULL_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")


class CreateRunRequest(BaseModel):
    """Request payload for POST /runs."""
    model_config = ConfigDict(extra="forbid")
    repo_url: str
    repo_sha: str
    task_type: TaskType = "B"
    tasks: int = Field(default=1, ge=1, le=5)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("repo_url")
    @classmethod
    def _validate_repo_url(cls, value: str) -> str:
        v = value.strip()
        m = _GITHUB_REPO_RE.fullmatch(v)
        if not m:
            raise ValueError("repo_url must be a public https://github.com/<owner>/<repo> URL")
        owner, repo = m.group(1), m.group(2)
        if owner in (".", "..") or repo in (".", ".."):
            raise ValueError("repo_url contains invalid path segment")
        return v

    @field_validator("repo_sha")
    @classmethod
    def _validate_repo_sha(cls, value: str) -> str:
        v = value.strip().lower()
        if not _FULL_SHA_RE.fullmatch(v):
            raise ValueError("repo_sha must be a full 40-character hexadecimal commit SHA")
        return v


class RunJobState(BaseModel):
    """Persisted background job state for a dashboard-initiated run."""
    model_config = ConfigDict(extra="ignore")
    run_id: str
    status: RunJobStatus
    repo_url: str
    repo_sha: str
    task_type: TaskType
    tasks: int
    worker_pid: int | None = None
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    idempotency_key: str | None = None
    stage: str | None = None
    current_task_index: int | None = None
    total_tasks: int | None = None
    current_task_id: str | None = None
    model_role: str | None = None
    tokens_used: int = 0
    sandbox_ops: int = 0
    current_gate: str | None = None
    arena_status: str | None = None
    retry_attempt: int = 0
    elapsed_s: float = 0.0
    last_activity_at: str | None = None
    heartbeat_at: str | None = None
    current_operation: str | None = None
    completed_stages: list[str] = Field(default_factory=list)
    proposed: int = 0
    accepted: int = 0
    rejected: int = 0
    errored: int = 0
    blocked: bool = False
    events: list[str] = Field(default_factory=list)


class CreateRunResponse(BaseModel):
    """Response envelope for POST /runs."""
    model_config = ConfigDict(extra="ignore")
    run_id: str
    status: RunJobStatus
    deduplicated: bool = False


class RunResponse(BaseModel):
    """Response envelope for GET /runs/{run_id}."""
    model_config = ConfigDict(extra="ignore")
    summary: RunSummary
    manifest: RunManifest | None = None
    job: RunJobState | None = None


class TaskRow(BaseModel):
    """Task item in GET /runs/{run_id}/tasks list."""
    model_config = ConfigDict(extra="ignore")
    task_id: str
    title: str
    task_type: TaskType
    content_hash: str
    gate_verdicts: dict[str, str] = Field(default_factory=dict)
    outcome: TaskOutcome
    target_files: list[str] = Field(default_factory=list)
    target_symbols: list[str] = Field(default_factory=list)


class TasksResponse(BaseModel):
    """Response envelope for GET /runs/{run_id}/tasks."""
    model_config = ConfigDict(extra="ignore")
    run_id: str
    tasks: list[TaskRow]


class PublicTaskRequirement(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    text: str


class PublicTaskInterface(BaseModel):
    model_config = ConfigDict(extra="ignore")
    file: str
    name: str
    signature: str


class PublicTaskSpec(BaseModel):
    """Public task specification projection."""
    model_config = ConfigDict(extra="ignore")
    title: str
    description: str
    requirements: list[PublicTaskRequirement] = Field(default_factory=list)
    edge_cases: list[str] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)
    interface: list[PublicTaskInterface] = Field(default_factory=list)
    allowed_paths: list[str] = Field(default_factory=list)


class PublicGateResult(BaseModel):
    """Public projection of a single gate verification result."""
    model_config = ConfigDict(extra="ignore")
    gate: GateId
    verdict: GateVerdict
    score: float | None = None
    reason_code: str = ""
    detail: str = ""
    attempt_number: int = 1


class PassportVerification(BaseModel):
    """Task Passport verification outcome."""
    model_config = ConfigDict(extra="ignore")
    valid: bool
    missing_paths: list[str] = Field(default_factory=list)
    mismatches: list[str] = Field(default_factory=list)
    unsupported_version: bool = False


class PublicTaskIdea(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str
    task_type: TaskType
    target_files: list[str] = Field(default_factory=list)


class PublicTaskDetail(BaseModel):
    """Public task details with hidden tests and patches redacted."""
    model_config = ConfigDict(extra="ignore")
    run_id: str
    task_id: str
    idea: PublicTaskIdea
    outcome: TaskOutcome
    content_hash: str
    spec: PublicTaskSpec | None = None
    gate_results: list[PublicGateResult] = Field(default_factory=list)
    arena_result: Any | None = None
    eval_results: list[dict[str, Any]] | None = Field(default_factory=list)
    tests: None = None
    reference_patch: None = None
    second_patch: None = None


class TaskResponse(BaseModel):
    """Response envelope for GET /runs/{run_id}/tasks/{task_id}."""
    model_config = ConfigDict(extra="ignore")
    task: PublicTaskDetail
    passport_verification: PassportVerification
    hidden_redacted: Literal[True] = True
    harbor_evidence: dict[str, Any] | None = None


class TaskHashPair(BaseModel):
    """Content hash comparison for a task across two runs."""
    model_config = ConfigDict(extra="ignore")
    task_id: str
    hash_a: str
    hash_b: str


class DiffDetails(BaseModel):
    """Details object inside DiffResponse."""
    model_config = ConfigDict(extra="ignore")
    added_tasks: list[str] = Field(default_factory=list)
    removed_tasks: list[str] = Field(default_factory=list)
    changed_tasks: list[str] = Field(default_factory=list)
    summary_a: RunSummary
    summary_b: RunSummary
    task_hashes: list[TaskHashPair] = Field(default_factory=list)
    replay_parity: ReplayParity = "unavailable"


class DiffResponse(BaseModel):
    """Response envelope for GET /runs/{run_a}/diff/{run_b}."""
    model_config = ConfigDict(extra="ignore")
    run_a: str
    run_b: str
    details: DiffDetails


class DiversityComparison(BaseModel):
    """Single G5 diversity comparison record."""
    model_config = ConfigDict(extra="ignore")
    task_id: str
    attempt_number: int
    compared_run_id: str
    compared_task_id: str
    compared_symbols: list[str] = Field(default_factory=list)
    similarity: float
    method: DiversityMethod


class DiversityResponse(BaseModel):
    """Response envelope for GET /runs/{run_id}/diversity."""
    model_config = ConfigDict(extra="ignore")
    run_id: str
    evidence_status: EvidenceStatus
    comparisons: list[DiversityComparison] = Field(default_factory=list)
