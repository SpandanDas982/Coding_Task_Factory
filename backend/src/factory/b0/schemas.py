"""Frozen Pydantic v2 contracts shared across all blocks (B0-B14)."""

from typing import Any, Literal
from pydantic import BaseModel, Field


class RepoSpec(BaseModel):
    """Pinned repository metadata and baseline verification state."""

    name: str
    url: str
    sha: str
    license: str
    local_path: str | None = None
    image_tag: str
    image_digest: str
    test_cmd: str
    baseline_ok: bool
    baseline_duration_s: float
    runtime_provider: str = "contree"
    immutable_runtime_id: str = ""
    dependency_hash: str = ""


class Candidate(BaseModel):
    """Ranked code target discovered by AST and coverage analysis."""

    file: str
    symbol: str
    kind: Literal["function", "method", "class"] = "function"
    start_line: int
    end_line: int
    loc: int
    covered_by: list[str] = Field(default_factory=list)
    coverage_pct: float = 0.0
    score: float = 0.0


class TaskIdea(BaseModel):
    """Proposed Type A or Type B task idea."""

    task_type: Literal["A", "B"]
    title: str
    rationale: str
    target_files: list[str]
    candidate: Candidate | None = None


class Signature(BaseModel):
    """Target symbol signature and importable stub body."""

    file: str
    name: str
    signature: str
    stub_body: str


class Requirement(BaseModel):
    """Single numbered requirement in a frozen TaskSpec."""

    id: str
    text: str


class TaskSpec(BaseModel):
    """Frozen task specification with explicit requirements and allowed paths."""

    title: str
    description: str
    requirements: list[Requirement]
    edge_cases: list[str] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)
    interface: list[Signature] = Field(default_factory=list)
    allowed_paths: list[str] = Field(default_factory=list)


class Patch(BaseModel):
    """Full-file patch mapping relative file paths to complete file contents."""

    files: dict[str, str] = Field(default_factory=dict)


class Snapshot(BaseModel):
    """Solver-visible sanitized repository snapshot (no hidden tests or original code)."""

    snapshot_id: str
    file_manifest: list[str]
    source_sha: str
    stub_hash: str


class TestSuite(BaseModel):
    """Generated or extracted test suite with requirement traceability."""

    files: dict[str, str] = Field(default_factory=dict)
    test_ids: list[str] = Field(default_factory=list)
    requirement_map: dict[str, list[str]] = Field(default_factory=dict)


class SandboxResult(BaseModel):
    """Normalized execution result from SandboxRunner."""

    exit_code: int
    timed_out: bool = False
    infra_error: str | None = None
    duration_s: float = 0.0
    tests: dict[str, str] = Field(default_factory=dict)
    stdout_tail: str = ""
    stderr_tail: str = ""
    operation_id: str = ""
    termination_status: str = "completed"
    runtime_policy_identity: str = ""
    evidence_refs: list[str] = Field(default_factory=list)
    expected_test_ids: list[str] = Field(default_factory=list)
    actual_test_ids: list[str] = Field(default_factory=list)


class GateResult(BaseModel):
    """Outcome of a single validation gate (G1-G7)."""

    gate: str
    verdict: Literal["pass", "fail", "skip", "error"]
    score: float | None = None
    reason_code: str = ""
    detail: str = ""
    evidence_refs: list[str] = Field(default_factory=list)
    attempt_number: int = 1


class EvalResult(BaseModel):
    """Blind evaluation outcome for a solver role (e.g. WEAK, STRONG)."""

    model: str
    role: str
    resolved: bool | None = None
    attempts: int = 0
    tokens: int = 0
    time_s: float = 0.0
    status: Literal["completed", "infra_failed", "blocked", "unattempted"] = "completed"
    evaluation_policy: str = "strict"


class Witness(BaseModel):
    """Concrete counterexample demonstrating a spec-violating alternative."""

    requirement_id: str
    input: Any
    expected: Any
    observed: Any
    alternative_hash: str
    evidence_ref: str = ""
    qualification_status: Literal["qualified", "invalid", "unresolved"] = "qualified"


class ArenaResult(BaseModel):
    """Adversarial Arena outcome extending G4."""

    outcomes: dict[str, Literal["killed", "survived", "invalid", "unresolved"]] = Field(default_factory=dict)
    witness_refs: list[str] = Field(default_factory=list)
    witnesses: list[Witness] = Field(default_factory=list)
    before_suite_hash: str = ""
    after_suite_hash: str = ""
    repair_attempt: int = 0


class TaskBundle(BaseModel):
    """Complete persisted bundle for a single task."""

    schema_version: str = "3.0"
    run_id: str = "default"
    task_id: str
    idea: TaskIdea
    spec: TaskSpec | None = None
    stub_patch: Patch | None = None
    reference_patch: Patch | None = None
    second_patch: Patch | None = None
    tests: TestSuite | None = None
    gate_results: list[GateResult] = Field(default_factory=list)
    eval_results: list[EvalResult] = Field(default_factory=list)
    arena_result: ArenaResult | None = None
    attempt_history: list[dict[str, Any]] = Field(default_factory=list)
    difficulty: str = ""
    content_hash: str = ""
    error: str | None = None


class LLMResult(BaseModel):
    """Structured response from LLMClient.complete."""

    role: str
    model: str
    content: str
    parsed: dict[str, Any] | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    call_index: int = 0
    request_hash: str = ""


class EmbedResult(BaseModel):
    """Embedding response from LLMClient.embed."""

    role: str
    model: str
    vectors: list[list[float]]
    tokens_in: int = 0
    call_index: int = 0
    request_hash: str = ""


class RunManifest(BaseModel):
    """Immutable run-level provenance manifest."""

    run_id: str
    repo_sha: str
    provider_identity: str
    runtime_identity: str
    schema_version: str = "3.0"
    policy_version: str = "1.0"
    dependency_hash: str = ""
    call_journal_hash: str = ""
    mode: str | None = None
    source_run_id: str | None = None


class RunSummary(BaseModel):
    """Aggregated run counts, budgets, and error state."""

    run_id: str
    proposed: int = 0
    accepted: int = 0
    rejected: int = 0
    errored: int = 0
    blocked: bool = False
    sandbox_ops_used: int = 0
    tokens_used: int = 0
    errors: list[str] = Field(default_factory=list)
    wall_time_s: float = 0.0
    stage_durations: dict[str, float] = Field(default_factory=dict)
    role_durations: dict[str, float] = Field(default_factory=dict)
    role_tokens: dict[str, int] = Field(default_factory=dict)
    sandbox_duration_s: float = 0.0
    provider_time_s: float = 0.0
    retry_time_s: float = 0.0


class DiffReport(BaseModel):
    """Comparison report between two runs."""

    run_a: str
    run_b: str
    details: dict[str, Any] = Field(default_factory=dict)


class TaskPassport(BaseModel):
    """Portable, verifiable provenance passport for an accepted task."""

    schema_version: str = "3.0"
    task_id: str
    content_hash: str
    source_sha: str
    runtime_policy_identity: str
    artifact_hashes: dict[str, str] = Field(default_factory=dict)
    gate_evidence_refs: list[str] = Field(default_factory=list)
    evaluation_policy: str = "strict"
    replay_status: str = "not_replayed"


class VerificationResult(BaseModel):
    """Integrity verification result for a TaskPassport."""

    valid: bool
    missing_paths: list[str] = Field(default_factory=list)
    mismatches: list[str] = Field(default_factory=list)
    unsupported_version: bool = False
