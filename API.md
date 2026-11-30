# Coding Task Factory Dashboard API

**Status** Proposed implementation contract for the backend and React data layer. Existing behavior was checked on `fix/track1-demo` at `1410701310e264850a6bad5eab238ee01eb31415`. Recheck the working-branch HEAD before implementing. The newer smoke-24 evidence and regression changes were reported separately and were not present in that pushed revision.

**Demo path** Runs → `live-third-party-smoke-24` → `task-001` (`MemoryStorage.clear`) → G1–G7 → verified Passport → compare with `live-third-party-smoke-24-replay`.

## 1. Scope and source of truth

- Use the existing read-only FastAPI app, `FileStore`, Pydantic models, and `frontend/` React/Vite project. The carousel is an independent experiment. Leave its files, assets, and landing behavior alone. Future dashboard pages live under `/dashboard`.
- CLI runs continue to generate and verify artifacts. The dashboard reads them. Browser controls for starting generation, running replay, and uploading repositories are outside this handoff.
- Configure the API artifact root server-side, with the current default preserved. Use an explicit demo configuration pointing to the real smoke artifacts. Keep the existing backend HTML endpoint at `GET /`.
- Use same-origin browser requests under `/api`. Vite strips `/api` when proxying to FastAPI in development. A deployed demo needs the same mapping at its reverse proxy. Local loopback is the reference setup.
- Existing routes remain available. Preserve their response envelopes and the fields consumed by the existing HTML dashboard. Add typed fields needed by React. Use explicit public response models and verify compatibility. FastAPI OpenAPI and the TypeScript wire shapes must agree.

## 2. Route map

Paths below are FastAPI paths. The React client prepends `/api`.

| Method and path | Response | Screen | Status at reviewed commit |
|---|---|---|---|
| `GET /runs` | `RunsResponse` | Runs | Exists. Returns run IDs. |
| `GET /runs/{run_id}` | `RunResponse` | Run Detail | Exists. Type the manifest projection and expose provenance fields when recorded. |
| `GET /runs/{run_id}/tasks` | `TasksResponse` | Run Detail | Exists. Add task outcome and target metadata. |
| `GET /runs/{run_id}/tasks/{task_id}` | `TaskResponse` | Task Detail | Exists. Use a public projection for task and Passport evidence. |
| `GET /runs/{run_a}/diff/{run_b}` | `DiffResponse` | Compare Runs | Exists. Add per-task hash pairs and recorded replay provenance. |
| `GET /runs/{run_id}/diversity` | `DiversityResponse` | Diversity | New. Read recorded G5 evidence. |

For the demo, Runs can fetch the details of the displayed IDs with bounded concurrency. Add a summary collection endpoint only if request volume becomes a measured issue.

## 3. Wire types for React

Use snake_case response fields directly. Store the types under `frontend/src/features/task-factory/` or generate them from OpenAPI using the repository's established tooling. Existing artifacts may omit newer metadata. The API normalizes unavailable values to null where specified.

```ts
export type TaskType = 'A' | 'B'
export type TaskOutcome = 'accepted' | 'rejected' | 'errored' | 'unknown'
export type GateId = 'G1' | 'G2' | 'G3' | 'G4' | 'G5' | 'G6' | 'G7'
export type GateVerdict = 'pass' | 'fail' | 'skip' | 'error'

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

export interface RunResponse {
  summary: RunSummary
  manifest: RunManifest | null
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

export interface PublicTaskSpec {
  title: string
  description: string
  requirements: { id: string; text: string }[]
  edge_cases: string[]
  out_of_scope: string[]
  interface: { file: string; name: string; signature: string }[]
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

export interface TaskResponse {
  task: {
    run_id: string
    task_id: string
    idea: { title: string; task_type: TaskType; target_files: string[] }
    outcome: TaskOutcome
    content_hash: string
    spec: PublicTaskSpec | null
    gate_results: PublicGateResult[]
  }
  passport_verification: PassportVerification
  hidden_redacted: true
}

export interface TaskHashPair {
  task_id: string
  hash_a: string
  hash_b: string
}

export interface DiffResponse {
  run_a: string
  run_b: string
  details: {
    added_tasks: string[]
    removed_tasks: string[]
    changed_tasks: string[]
    summary_a: RunSummary
    summary_b: RunSummary
    task_hashes: TaskHashPair[]
    replay_parity: 'matched' | 'mismatch' | 'unavailable'
  }
}

export interface DiversityComparison {
  task_id: string
  attempt_number: number
  compared_run_id: string
  compared_task_id: string
  compared_symbols: string[]
  similarity: number
  method: 'embeddings' | 'tfidf_fallback'
}

export interface DiversityResponse {
  run_id: string
  evidence_status: 'recorded' | 'no_candidates' | 'unavailable'
  comparisons: DiversityComparison[]
}

export interface ApiError {
  detail: string
}
```

`TaskResponse` declares the fields required in the first React pass. Keep any safe fields needed by the existing HTML dashboard in the backend response model. Retain null compatibility fields for previously redacted `tests`, `reference_patch`, and `second_patch` if a current consumer expects them.

## 4. Data rules

- **Runs.** Preserve the stored counts. `blocked` reports the pipeline result, independently of counts. Use a persisted mode and source run when available. A run ID, a zero inference count, or a refresh cannot establish replay provenance. Leave mode and source null for older manifests without evidence.
- **Outcome.** Reuse the orchestrator's acceptance decision or shared gate evaluator. Do not infer acceptance in React from one passing gate. If a legacy bundle lacks enough evidence, expose `unknown`. Show a missing gate as “Not reached”. A recorded skip remains a skip.
- **Task.** Display the frozen specification and ordered gate results. Emit only approved summaries for diagnostics and Passport mismatches. Exclude hidden test contents, solver patches, raw prompts and journals, credentials, and absolute server paths. Keep the actual Passport verification on the server.
- **Compare.** Added means present only in run B, removed means present only in A, and changed uses canonical task hashes in the existing store comparison. Generate hash pairs for common task IDs using the same canonical hashing logic. An empty diff only proves no observed task differences. Require one run to identify the other as its recorded replay source and require explicit replay verification evidence, including journal consumption and zero live inference, before showing `matched`. Handle reversed A/B selections. For unrelated or legacy runs use `unavailable`. Record a verified replay failure as `mismatch`.
- **Diversity.** Read structured G5 comparisons captured at validation time. Include the compared run/task IDs and method. G5 history is restricted to eligible accepted tasks for the same pinned source, including earlier accepted tasks in the current batch. Exclude replay copies. For legacy artifacts with only a score or a free-text reason, report `unavailable`. A recorded empty comparison set is `no_candidates`. Do not run embeddings or recompute scores on a dashboard request.
- **Performance.** Display measured timings when a typed source exists. Treat replay token counts as recorded usage. Report time separately from token savings. The smoke-19/24 comparison used different tasks, and smoke-24 has a longer observed wall time.

## 5. React client and UI handoff

- Add a typed API module with `listRuns`, `getRun`, `listTasks`, `getTask`, `compareRuns`, and `getDiversity`. Encode route parameters, check HTTP status, accept an `AbortSignal`, and map errors to a consistent UI state. The fetch wrapper should rely on OpenAPI-backed types or validate untrusted responses at the boundary.
- Use API responses for counters, badges, scores, and provenance. Render loading, empty, unavailable, error, and success states. The first browser workflow is Runs → Run Detail → Task Detail. Compare and Diversity follow.
- Map the Stitch Runs, Run Detail, Task Detail, Compare Runs, and Diversity screens when page work is authorized. The light Run Detail is a theme variant of the same screen.
- In this phase add only the React data interfaces and client, plus proxy configuration if needed. Leave page components, routing, carousel experiments, and styling for the UI phase.

## 6. Acceptance checks before component work

1. Run typed FastAPI endpoint tests using a temporary artifact store and the existing test harness. Cover empty store, accepted and errored tasks, invalid ID (400), missing run/task (404), missing Passport, and nested response redaction. Corrupt or unavailable artifacts should produce a controlled error with a safe response.
2. Test compare for matching verified replay, mismatching hashes, unrelated runs, legacy provenance, reversed ordering, and empty task sets. Test Diversity for recorded comparisons, a recorded empty set, and missing old evidence.
3. Verify named gate statuses, status codes, and envelopes in OpenAPI. Run backend tests and the existing frontend typecheck/build. Keep the static HTML dashboard working if its response fields overlap with changed shapes.
4. With real artifacts available, point the API at the smoke artifact directory and verify run list, `smoke-24` summary, `task-001` gates and Passport, then compare against `smoke-24-replay`. Use the full stored run IDs in requests. Mark real-artifact verification blocked when the files are unavailable and report fixture verification separately.

## Code references

- [FastAPI routes](https://github.com/SpandanDas982/Coding_Task_Factory/blob/1410701/backend/src/factory/api/app.py)
- [Shared artifact models](https://github.com/SpandanDas982/Coding_Task_Factory/blob/1410701/backend/src/factory/b0/schemas.py)
- [Artifact store and canonical run diff](https://github.com/SpandanDas982/Coding_Task_Factory/blob/1410701/backend/src/factory/storage/store.py)
