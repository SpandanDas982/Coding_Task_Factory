# PRD: SWYRITH

> **By SWYRA** — *Intelligence, backed by proof.*

**Revision:** v3 proposal | **Status:** proposed, not implemented | **Audience:** hackathon team

## 1. Goal and users

AI evaluation engineers need executable, fresh repository-level tasks whose tests distinguish correct behavior from shortcuts. The factory operator supplies a pinned repository and configuration. A reviewer inspects task evidence, rejection reasons and model comparisons. A model receives only a permitted snapshot and specification. It never receives hidden tests or reference solutions during strict evaluation.

## 2. Product journey

```mermaid
flowchart TD
    A[Configure repo and budget] --> B[Baseline and coverage]
    B --> C[Propose and specify]
    C --> D[Generate stub, tests and reference]
    D --> E[Validate]
    E -->|Accepted| F[Evaluate and publish passport]
    E -->|Retryable| G[Repair within budget]
    G --> E
    E -->|Rejected or errored| H[Persist reason]
```

## 3. Functional requirements

| ID | Priority | Requirement and acceptance criterion |
|---|---|---|
| FR01 | P0 | CLI `uv run factory run --config configs/tinydb.yaml --tasks 12`; validate config, model IDs, SHA and budget before starting; emit run ID and summary. |
| FR02 | P0 | Ingest licensed pure Python repo at exact SHA, record immutable runtime identity and dependency manifest; baseline passes three independent runs with expected tests collected. |
| FR03 | P0 | AST and pytest coverage contexts rank candidates deterministically; normalize pytest node IDs. Any heuristic fallback is labeled and cannot silently qualify Type A coverage. |
| FR04 | P0 | Type A hides covering tests and original implementation before solver access; stub imports and fails behavioral tests; original code provides reference. |
| FR05 | P0 | Type B pins signatures, allowed paths, requirement IDs and edge cases. Tests and reference are independently generated from the frozen spec and sanitized snapshot; reference never sees hidden tests. |
| FR06 | P0 | Full-file patches only; reject path traversal, symlinks, protected test/config paths and writes outside allowlist before execution. |
| FR07 | P0 | Execute G1–G7 in order, stop at first failure; persist reason codes and evidence for every attempt. Type A G2 skip is explicit, not a pass. |
| FR08 | P0 | Arena extends G4: bounded canned shortcuts plus at most two spec-directed wrong alternatives per task; qualify each with a concrete witness; distinguish survived, killed, invalid and unresolved. |
| FR09 | P0 | Repair a surviving qualified alternative by adding or regenerating tests from the unchanged spec and witness; do not change reference to fit tests; re-run all gates. Repairs consume the existing two-retry cap. |
| FR10 | P0 | Task Passport: manifest with canonical content hash, repo SHA, environment and policy identity, artifacts and SHA-256, gate results, attempt lineage, evaluation mode and replay result. `factory verify-passport` detects changed/missing files. |
| FR11 | P0 | Evaluate WEAK and STRONG on same frozen snapshot and budget policy; strict feedback does not expose hidden test names/assertions. Store unattempted or infra-failed evaluations separately from unresolved solutions. |
| FR12 | P0 | Record each actual inference/embedding attempt in ordered per-run journal; replay without LLM network calls; check call order, request identity and all task hashes; fail on mismatch. |
| FR13 | P0 | Separate rejected tasks from infrastructure/schema/budget errors; save atomic summaries and diagnostics; never claim an incomplete gate passed. |
| FR14 | P0 | Read-only FastAPI and minimal React dashboard: runs, funnel, task detail, gate evidence, Arena before/after, model comparison and replay status. Bind locally for hackathon; no public hidden-test access. |
| FR15 | P1 | Task Twins: one behavior change under same repo/interface; independently validate both; run opposite patches against distinguishing tests; report pair-level evidence. |
| FR16 | P1 | Skill fingerprint: per requirement-tag results with denominator, missing count and model/config identity; no extrapolation from small samples. |

## 4. Gate contract

| Gate | Acceptance |
|---|---|
| G1 | Legal patch; expected hidden tests collect; at least one genuine behavioral failure on stub; all expected tests pass with reference. Collection errors, no tests, skipped expected tests or fabricated output are not success. |
| G2 | Original suite passes for Type B; Type A skip documented because reference is original code. |
| G3 | Passing configuration passes three clean runs; no omitted expected tests. |
| G4 | All valid canned shortcuts rejected; Arena qualified wrong alternatives rejected, or route bounded test repair. Report invalid/unresolved alternatives separately. A witness must distinguish behavior on a specified requirement, not just a crash. |
| G5 | Embedding similarity plus file/symbol overlap against accepted tasks in run. Deterministic TF-IDF fallback disclosed. Thresholds configured and logged. |
| G6 | Judge reviews spec/tests only and flags unsupported assertions. Calibrate with gate zoo; not a proof of correctness. |
| G7 | Different model family generates a blind second solution; expected tests pass. Model failure may indicate ambiguity or capability limits, not necessarily a bad task. |

## 5. Retry policy

Maximum two retries per task, shared by Arena and existing gates; global call, token, wall-clock and sandbox-operation budgets. Type A drops candidates on deterministic validation failures; it does not rewrite original tests to fit its reference. Original v2 permits Type A ambiguity-only spec rewrite for G6/G7, retained if bounded and documented. Type B routes: collection/pass-without-patch/flakiness/shortcut -> regenerate tests; illegal patch/regression -> regenerate solution; reference failure -> regenerate both; duplicate -> new idea; alignment/second solution -> ambiguity-only spec rewrite and regenerate all downstream artifacts. Arena survivor -> repair tests from witness, unchanged spec. No hidden assertion leakage to solvers. Re-run gates from G1 after any change.

## 6. Nonfunctional requirements and security gates

- Provider must enforce network isolation for grading, non-root execution, CPU/memory/PID limits, cancellation and confirmed timeout termination. Qualify actual policy enforcement, not merely accepted configuration. Fail closed if unsupported; use a qualified Docker fallback or block untrusted evaluation.
- Dependency preparation may use network but is separate from grading. No API tokens, host mounts, Docker socket, git history, hidden tests or original target code in solver-visible material. Use immutable base checkpoints and fresh per-run state.
- Test source/config write protection is necessary but insufficient: arbitrary Python in a pytest process can manipulate its own process and results. Use external trusted checks for the supported bounded interface, validate expected node IDs and artifact integrity, and reject unsupported adversarial execution rather than claim a secure oracle. A fully hardened arbitrary-code grader is outside the five-day scope.
- Evidence may contain sensitive source, tests or responses. Keep private; redact credentials, restrict paths and downloads, do not publish without license review. Hashes are integrity checks, not confidentiality or proof of truthful execution.
- Capture actual durations, model tokens and cost only when reliable pricing/usage are available; do not invent costs. No unrestricted concurrency or unbounded repair.

## 7. Success metrics

| Metric | Definition / target |
|---|---|
| Demo minimum | At least one real accepted task, one concrete spec-linked adversarial witness and repair demonstration, one passport verified; aim for both task types |
| Validation | Gate zoo correctly handles every included good/bad fixture; report judge errors and all skipped checks |
| Acceptance yield | Accepted / proposed, with rejected and errored counts shown separately |
| Arena detection | Killed / qualified non-equivalent wrong alternatives; report invalid, unresolved and zero-denominator as N/A; show paired before/after on same alternatives |
| Regression | Expected original tests passing / expected collected; no hidden omissions |
| Replay | Matching task IDs, canonical content hashes and ordered LLM calls; report missing/mismatched entries |
| Model performance | Resolved / completed eligible attempts, show infra failures and coverage; WEAK/STRONG difficulty labels are coarse |
| Twin adaptation | Both tasks resolved / eligible pairs; cross-rejection check required; report N/A when unavailable |
| Efficiency | Tokens, calls, sandbox operations, wall time per run/task, actual or unavailable cost |

Stretch targets from v2: 3 repos, 2 fresh runs + 1 replay each, 10+ accepted tasks per run mixing both types. Fresh runs measure distribution stability, not byte equality. No guaranteed acceptance or model score.

## 8. UX and release criteria

Runs page -> task page -> specification, validation timeline, Arena witness, repair diff, passport and model comparison. Explicit badges for accepted/rejected/errored/blocked, actual vs recorded, strict vs assisted (assisted mode deferred). Minimal charting. Export public redacted passport separate from private evidence. No live websockets or write API in MVP.

Release only after B2 qualification or qualified fallback, baseline, gate zoo, real task, replay and artifact checks. If security remains blocked, demo trusted fixtures and label untrusted execution blocked. Real GitHub PR creation, automatic deployment, full agent loops, multi-language repos, external services and broad mutation framework are non-goals.
