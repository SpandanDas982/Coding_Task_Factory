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

export type RunJobStatus = 'queued' | 'running' | 'completed' | 'failed'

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
