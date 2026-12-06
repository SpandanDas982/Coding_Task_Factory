/**
 * Wire types for Coding Task Factory Dashboard API.
 * Matches API.md Section 3 and FastAPI OpenAPI schemas.
 */

export type TaskType = 'A' | 'B'
export type TaskOutcome = 'accepted' | 'rejected' | 'errored' | 'unknown'
export type GateId = 'G1' | 'G2' | 'G3' | 'G4' | 'G5' | 'G6' | 'G7'
export type GateVerdict = 'pass' | 'fail' | 'skip' | 'error'
export type ReplayParity = 'matched' | 'mismatch' | 'unavailable'
export type EvidenceStatus = 'recorded' | 'no_candidates' | 'unavailable'
export type DiversityMethod = 'embeddings' | 'tfidf_fallback'

export interface ApiError {
  detail: string
}

export interface RunsResponse {
  runs: string[]
}

export interface RunSummary {
  run_id: string
  proposed: number
  accepted: number
  rejected: number
  errored: number
  blocked: boolean
  sandbox_ops_used: number
  tokens_used: number
  errors: string[]
}

export interface RunManifest {
  run_id: string
  repo_sha: string
  provider_identity: string
  runtime_identity: string
  schema_version: string
  policy_version: string
  mode: 'live' | 'replay' | 'fixture' | null
  source_run_id: string | null
}

export type RunJobStatus = 'queued' | 'running' | 'completed' | 'failed' | 'blocked'

export interface CreateRunRequest {
  repo_url: string
  repo_sha: string
  task_type: TaskType
  tasks: number
  idempotency_key?: string
}

export interface CreateRunResponse {
  run_id: string
  status: RunJobStatus
  deduplicated: boolean
}

export interface RunJobState {
  run_id: string
  status: RunJobStatus
  repo_url: string
  repo_sha: string
  task_type: TaskType
  tasks: number
  worker_pid?: number | null
  started_at?: string | null
  finished_at?: string | null
  error?: string | null
  stage?: string | null
  current_task_index?: number | null
  total_tasks?: number | null
  current_task_id?: string | null
  model_role?: string | null
  tokens_used?: number
  sandbox_ops?: number
  current_gate?: string | null
  arena_status?: string | null
  retry_attempt?: number
  elapsed_s?: number
  last_activity_at?: string | null
  heartbeat_at?: string | null
  current_operation?: string | null
  completed_stages?: string[]
  proposed?: number
  accepted?: number
  rejected?: number
  errored?: number
  blocked?: boolean
  events?: string[]
}

export interface RunResponse {
  summary: RunSummary
  manifest: RunManifest | null
  job?: RunJobState | null
}

export interface TaskRow {
  task_id: string
  title: string
  task_type: TaskType
  content_hash: string
  gate_verdicts: Partial<Record<GateId, GateVerdict>>
  outcome: TaskOutcome
  target_files: string[]
  target_symbols: string[]
}

export interface TasksResponse {
  run_id: string
  tasks: TaskRow[]
}

export interface PublicTaskRequirement {
  id: string
  text: string
}

export interface PublicTaskInterface {
  file: string
  name: string
  signature: string
}

export interface PublicTaskSpec {
  title: string
  description: string
  requirements: PublicTaskRequirement[]
  edge_cases: string[]
  out_of_scope: string[]
  interface: PublicTaskInterface[]
  allowed_paths: string[]
}

export interface PublicGateResult {
  gate: GateId
  verdict: GateVerdict
  score: number | null
  reason_code: string
  detail: string
  attempt_number: number
}

export interface PassportVerification {
  valid: boolean
  missing_paths: string[]
  mismatches: string[]
  unsupported_version: boolean
}

export interface PublicTaskIdea {
  title: string
  task_type: TaskType
  target_files: string[]
}

export interface PublicTaskDetail {
  run_id: string
  task_id: string
  idea: PublicTaskIdea
  outcome: TaskOutcome
  content_hash: string
  spec: PublicTaskSpec | null
  gate_results: PublicGateResult[]
  arena_result?: unknown
  eval_results?: Array<Record<string, unknown>>
  tests?: null
  reference_patch?: null
  second_patch?: null
}

export interface TaskResponse {
  task: PublicTaskDetail
  passport_verification: PassportVerification
  hidden_redacted: true
  harbor_evidence?: Record<string, unknown> | null
}

export interface TaskHashPair {
  task_id: string
  hash_a: string
  hash_b: string
}

export interface DiffDetails {
  added_tasks: string[]
  removed_tasks: string[]
  changed_tasks: string[]
  summary_a: RunSummary
  summary_b: RunSummary
  task_hashes: TaskHashPair[]
  replay_parity: ReplayParity
}

export interface DiffResponse {
  run_a: string
  run_b: string
  details: DiffDetails
}

export interface DiversityComparison {
  task_id: string
  attempt_number: number
  compared_run_id: string
  compared_task_id: string
  compared_symbols: string[]
  similarity: number
  method: DiversityMethod
}

export interface DiversityResponse {
  run_id: string
  evidence_status: EvidenceStatus
  comparisons: DiversityComparison[]
}

export interface GitHubUser {
  id: number
  login: string
  avatar_url: string
}

export interface GitHubSessionInfo {
  authenticated: boolean
  configured: boolean
  user: GitHubUser | null
  config_error?: string | null
}

export interface AuthorizedRepo {
  id: number
  owner: string
  name: string
  full_name: string
  default_branch: string
  html_url: string
  clone_url: string
  private: boolean
  installation_id: number
  can_push: boolean
  can_pull: boolean
}

export interface AuthorizedReposResponse {
  repos: AuthorizedRepo[]
  installation_count: number
  total_repo_count: number
  eligible_count: number
  filtered_read_only_count: number
  diagnostic?: string | null
}

export interface SelectedRepoInfo {
  repo: AuthorizedRepo
  base_branch: string
  base_sha: string
  test_setup_ok: boolean
  test_setup_status?: 'unverified' | 'ready' | 'missing'
  test_cmd: string
  setup_error?: string | null
}

export interface AcceptanceCriterion {
  id: string
  text: string
}

export interface TestRunEvidence {
  name: string
  command: string
  expected: 'pass' | 'fail'
  actual: 'pass' | 'fail' | 'timed_out' | 'infra_error' | 'missing_results'
  exit_code: number
  timed_out: boolean
  infra_error?: string | null
  passed: number
  failed: number
  skipped: number
  errors: number
  duration_s: number
  test_ids: string[]
  diagnostic?: string | null
}

export type IssuePRStatus =
  | 'queued'
  | 'running'
  | 'needs_user_input'
  | 'config_or_service_issue'
  | 'passed'
  | 'setup_failed'
  | 'timed_out'
  | 'missing_results'
  | 'original_did_not_fail'
  | 'patch_failed'
  | 'regression_failed'
  | 'gate_failed'
  | 'stale_base'
  | 'errored'

export interface IssuePRPublishState {
  status: 'not_started' | 'pushed' | 'published' | 'failed'
  branch_name: string
  head_sha: string
  base_sha: string
  pr_number?: number | null
  pr_url?: string | null
  draft: boolean
  push_succeeded: boolean
  error?: string | null
}

export interface InvestigationFinding {
  classification: 'code_defect' | 'needs_user_input' | 'config_or_service_issue'
  summary: string
  evidence_files: string[]
  missing_detail?: string | null
  details: string[]
}

export interface IssuePRRunState {
  run_id: string
  status: IssuePRStatus
  publish_eligible: boolean
  owner: string
  repo: string
  repo_url: string
  base_branch: string
  base_sha: string
  tested_commit_sha?: string | null
  installation_id?: number | null
  request_text: string
  additional_context?: string
  title: string
  acceptance_criteria: AcceptanceCriterion[]
  investigation?: InvestigationFinding | null
  unrelated_baseline_failures?: string[]
  test_cmd: string
  before_suite?: TestRunEvidence | null
  before_acceptance?: TestRunEvidence | null
  after_acceptance?: TestRunEvidence | null
  after_suite?: TestRunEvidence | null
  gate_results: PublicGateResult[]
  diff_text: string
  changed_files: string[]
  error?: string | null
  publish_state: IssuePRPublishState
}

export interface DraftPRResult {
  number: number
  url: string
  head_branch: string
  head_sha: string
  base_branch: string
  draft: boolean
  deduplicated: boolean
  verified_diff: boolean
}
