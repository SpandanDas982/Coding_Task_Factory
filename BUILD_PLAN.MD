# Coding Task Factory: Parallel Development Plan

**Team:** 3 developers | **Duration:** 5 days | **Status:** Proposed v3 implementation plan

**Approach:** Backend first, contract-driven development, independent blocks, test-first implementation.

## 1. Product goal

Automatically generate software engineering challenges from real Python repositories, create independent reference solutions and hidden tests, validate the challenges, attack weak tests, repair discovered loopholes, and evaluate AI models using reproducible evidence.

Type A restores existing functionality. Type B introduces a new feature. The hackathon differentiators are the Adversarial Arena, counterexample-driven repair, and Task Passport. These are product differentiators, not claims of worldwide novelty.

```mermaid
flowchart TD
    R[GitHub repository] --> I[Repository intelligence]
    I --> T[Task specification and stub]
    T --> S[Independent reference solution]
    T --> H[Independent hidden tests]
    S --> V[Seven validation gates]
    H --> V
    V -->|Counterexample| F[Bounded test repair]
    F --> V
    V -->|Accepted| E[Model evaluation]
    E --> P[Task Passport and evidence]
    P --> D[Dashboard]
```

## 2. Team ownership and runtime architecture

| Owner | Primary blocks | Deliverable |
|---|---|---|
| Member 1: Infrastructure | B1, B2, B3, B4, B10 | Inference, sandbox, repository analysis, orchestration |
| Member 2: AI intelligence | B5, B6, B7, B8, B12 | Task generation, stubs, solutions, tests, evaluation |
| Member 3: Validation | B9, B11, B13 | Gates, Arena, storage, Passport, API |
| Members 2 and 3 | B14 | Minimal React dashboard; Member 2 takes the UI after generators stabilize |
| All members | B0, final integration | Shared contracts, acceptance tests, demo |

```mermaid
flowchart TB
    CLI[CLI] --> O[B10 Orchestrator]
    subgraph M1[Member 1 - Infrastructure]
        L[B1 LLMClient]
        S[B2 SandboxRunner]
        R[B3 RepoIngestor]
        C[B4 CodeAnalyzer]
        R --> S
        C --> S
    end
    subgraph M2[Member 2 - Intelligence]
        P[B5 TaskProposer]
        W[B6 SpecWriter and Stubber]
        G[B7 SolutionGenerator]
        T[B8 TestGenerator and Repair]
        E[B12 EvalHarness]
    end
    subgraph M3[Member 3 - Validation]
        V[B9 Gates and Arena]
        ST[B11 Store and Passport]
        API[B13 FastAPI]
        UI[B14 React - shared with Member 2]
        UI --> API --> ST
    end
    O --> R & C & P & W & G & T & V & E & ST
    P --> L
    W --> L
    G --> L
    T --> L
    V --> L & S & G
    E --> L & S
    L --> NI[Nebius inference API]
    S --> NS[Nebius sandbox or qualified Docker]
```

This is a call graph. B0 is shared by all blocks and omitted for readability. Arena belongs inside G4; Passport belongs inside B11. B10 never calls the inference API or sandbox directly.

## 3. Step 0: Freeze B0 together (first three hours)

Create `schemas.py`, `workspace.py`, `contracts.py`, `config.py`, `errors.py`, fixture data and test fakes. Freeze the shared contracts before separate implementation begins.

```mermaid
flowchart TD
    B0[B0 Shared foundation] --> S[Shared schemas]
    B0 --> W[Workspace and path validation]
    B0 --> C[Protocols and configuration]
    B0 --> F[Fixtures and fakes]
    S & W & C & F --> A[Member 1]
    S & W & C & F --> B[Member 2]
    S & W & C & F --> D[Member 3]
```

Shared contracts: RepoSpec, Candidate, TaskIdea, TaskSpec, Signature, Patch, Snapshot, TestSuite, SandboxResult, GateResult, EvalResult, TaskBundle, RunManifest, RunSummary, Witness, ArenaResult, TaskPassport. GateContext remains internal to B9. Preserve the original architecture document's other contracts, including LLMResult, EmbedResult and DiffReport.

Acceptance: JSON round trips, path traversal and symlink rejection, allowlist enforcement, sanitized snapshots without original code/history or hidden tests, fixture bundle loadable by every track.

Use dependency injection to work independently:

```python
class FakeSandboxRunner:
    def __init__(self, result):
        self.result = result

    def run(self, image, overlay, cmd, timeout_s):
        return self.result
```

Fake LLM responses and fake sandbox results prove module logic, not real infrastructure behavior. Replace fakes with real adapters during integration.

## 4. Member 1: Infrastructure and orchestration

### B1: LLMClient

```mermaid
flowchart LR
    A[Request] --> B{Mode}
    B -->|Record| C[Budget check]
    C --> D[Nebius API]
    D --> E[Validate schema]
    E --> F[Ordered journal]
    B -->|Replay| G[Read recorded entry]
    G --> H[Check sequence and request hash]
    H --> I[Return result]
    F --> I
```

Build order:
1. Configure OpenAI SDK against Nebius Token Factory; discover actual model IDs.
2. Implement `complete(role, messages, schema)` and `embed(role, texts)`.
3. Add schema validation, bounded retries and token/call budgets.
4. Record every call in per-run `llm.jsonl`, including repair and embedding calls.
5. Replay by sequence index and canonical request hash, without inference calls.

Roles: PROPOSER, WRITER, SOLVER_A, SOLVER_B, TEST_WRITER, JUDGE, EMBED, WEAK, STRONG. SOLVER_B uses a different model family.

Done: live inference succeeds; replay is identical; repeated requests, replay misses and exhausted budgets are tested.

### B2: SandboxRunner

```mermaid
flowchart TD
    A[Prepare pinned repo and dependencies] --> B[Immutable checkpoint]
    B --> C[Fresh execution environment]
    C --> D{Security policy enforced?}
    D -->|No| X[Block execution]
    D -->|Yes| E[Apply stubs and validated patch]
    E --> F[Overlay trusted tests]
    F --> G[Execute pytest]
    G --> H[Validate results and artifacts]
    H --> I[Cleanup or cancel]
    I --> J[SandboxResult]
```

Build authentication, session lifecycle, checkpoints, file transfer, remote execution, JUnit parsing, timeouts, cancellation and cleanup. Qualify network isolation, non-root execution, CPU/memory/PID limits, credential isolation and test integrity. Fail closed if policies cannot be enforced. Use qualified Docker as contingency; never silently downgrade isolation.

Existing reported Nebius functional tests passed, including Chromium, persistence, parallel sessions and rollback. Raw evidence has not been independently audited. Security qualification remains a blocker for untrusted code. Read-only test files alone cannot prevent in-process pytest manipulation; adversarial checks and a trusted grading boundary are required.

Done: real execution and security regressions pass on selected provider; infrastructure errors are distinct from test failures.

### B3: RepoIngestor

```mermaid
flowchart LR
    A[URL and SHA] --> B[Clone pinned revision]
    B --> C[Check license]
    C --> D[Prepare dependencies]
    D --> E[Baseline tests three times]
    E --> F{Stable?}
    F -->|Yes| G[RepoSpec]
    F -->|No| H[Reject repo]
```

Start with one small pure Python repository, such as a vetted TinyDB revision. Avoid external services, network-dependent tests and complex builds. Record immutable environment identity and baseline duration.

Done: baseline passes three independent executions.

### B4: CodeAnalyzer

```mermaid
flowchart TD
    R[RepoSpec] --> A[AST parse]
    R --> C[Coverage via B2]
    A --> F[Functions and line spans]
    C --> T[Test-to-function mapping]
    F & T --> S[Score and stable sort]
    S --> O[Candidate list]
```

Use AST, pytest coverage contexts and normalized relative pytest node IDs. Rank covered functions for Type A; rank coverage gaps and extension points for Type B.

Example candidate (illustrative):

```json
{"file":"src/cart.py","symbol":"calculate_total","kind":"function","start_line":20,"end_line":35,"covered_by":["tests/test_cart.py::test_total"],"coverage_pct":100.0,"score":0.92}
```

Done: same repo and coverage input produce identical candidate ordering.

### B10: Orchestrator

```mermaid
stateDiagram-v2
    [*] --> Candidate
    Candidate --> Idea
    Idea --> Spec
    Spec --> Generated
    Generated --> Validating
    Validating --> Accepted: All gates pass
    Validating --> Retrying: Retryable failure
    Validating --> Rejected: Exhausted or nonretryable
    Validating --> Errored: Infrastructure failure
    Retrying --> Candidate: New idea
    Retrying --> Idea: Rewrite spec
    Retrying --> Spec: Regenerate artifacts
    Accepted --> Evaluated
    Evaluated --> Saved
    Rejected --> Saved
    Candidate --> Errored
    Idea --> Errored
    Spec --> Errored
    Generated --> Errored
    Saved --> [*]
    Errored --> [*]
```

Implement with fake dependencies first. Own task IDs, state transitions, retry routing, global budgets and integration. Maximum two retries per task, including Arena repairs. Process tasks in deterministic order. Infrastructure failures are not task rejections. Follow original reason-code routing; only ambiguity-based spec rewrites are permitted. An evaluation failure is recorded as inconclusive, not a retroactive task rejection.

Done: all retry routes, budget exhaustion, infrastructure errors and successful runs tested.

## 5. Member 2: AI task intelligence

### B5: TaskProposer

```mermaid
flowchart TD
    A[Ranked candidates] --> B{Task type}
    B -->|Type A| C[Select covered function]
    B -->|Type B| D[Grounded LLM feature proposal]
    C & D --> E[Diversity quotas]
    E --> F[TaskIdea]
```

Type A example: restore `calculate_tax(amount, rate)` from its behavior. Type B example: extend tax calculation with exemptions and negative-amount validation. Build Type A first.

Done: deterministic Type A selection and schema-valid grounded Type B proposals.

### B6: SpecWriter and Stubber

```mermaid
flowchart LR
    A[TaskIdea] --> B[Specification]
    B --> C[Exact signatures and allowed paths]
    C --> D[Deterministic stub]
    D --> E[Sanitized snapshot]
```

```python
def calculate_tax(amount, rate):
    raise NotImplementedError
```

Specify exact interfaces, edge cases, exception behavior and out-of-scope rules. Use AST-aware stubbing while preserving importability. Finalize Type A hidden paths before a solver receives any snapshot. Original code is available only to the trusted reference extraction path, not either evaluated solver.

Done: stub imports, fails behaviorally, and original implementation/history is absent from solver-visible data.

### B7/B8: Independent solution and test generation

```mermaid
flowchart TD
    A[Frozen spec and permitted context] --> B[Reference generation]
    A --> C[Hidden test generation]
    B --> D[Reference patch]
    C --> E[TestSuite]
    D & E --> F[Validation gates]
```

Contracts:

```python
# B7
generate(idea, spec, snapshot, role, feedback)  # -> Patch
# B8
generate(idea, spec, snapshot, feedback)       # -> TestSuite
```

Type A reference is extracted from original code; existing covering tests become hidden. Type B reference and tests are independently generated from the frozen spec and permitted context. Neither generator receives the other's output. Patches are path-to-full-file-content maps, not LLM-generated diffs.

Example hidden tests:

```python
def test_tax():
    assert calculate_tax(1000, 18) == 180


def test_zero_amount():
    assert calculate_tax(0, 18) == 0
```

Repair is a separate bounded B8 operation using validated counterexamples from G4, never reference code. All gates rerun after repair. Do not claim independent initial generation for repaired tests; record their provenance.

Done: isolation, allowlists, valid patches, independent generation and repair fixtures tested.

### B12: EvalHarness

```mermaid
flowchart TD
    A[Accepted task and sanitized snapshot] --> W[WEAK model]
    A --> S[STRONG model]
    W --> X[Independent sandbox grading]
    S --> Y[Independent sandbox grading]
    X & Y --> Z[Compare and classify]
```

| WEAK | STRONG | Difficulty |
|---|---|---|
| Pass | Pass | Easy |
| Fail | Pass | Medium |
| Fail | Fail | Hard |
| Pass | Fail | Noisy |
| Infrastructure error | Any | Inconclusive |

Strict evaluation never supplies hidden tests, reference solutions or hidden assertion feedback. Difficulty is empirical and coarse. No autonomous agent loops in this MVP.

Done: both models receive equivalent visible inputs and are graded independently; failures and costs are recorded.

## 6. Member 3: Validation and product

### B9: Seven gates

```mermaid
flowchart TD
    A[Generated bundle] --> G1[G1 Fail before and pass after]
    G1 --> G2[G2 Regression]
    G2 --> G3[G3 Flakiness]
    G3 --> G4[G4 Adversarial Arena]
    G4 --> G5[G5 Deduplication]
    G5 --> G6[G6 Spec alignment]
    G6 --> G7[G7 Second solution]
    G7 --> OK[Accepted]
    G1 & G2 & G3 & G4 & G5 & G6 & G7 -.-> F[Failure with reason code]
```

| Gate | Implementation |
|---|---|
| G1 | Stub fails behaviorally; reference passes; collection errors do not count as behavioral failure |
| G2 | Original repo suite passes; explicit skip for Type A |
| G3 | Three passing runs from clean checkpoints |
| G4 | Applicable canned shortcuts and targeted incorrect alternatives |
| G5 | Embeddings and target-symbol overlap; documented TF-IDF fallback |
| G6 | Judge flags assertions unsupported by the spec |
| G7 | Blind second solution from another model family passes |

Build the gate zoo first. Start with fakes, then test executable fixtures on the real qualified sandbox.

| Fixture | Expected outcome |
|---|---|
| Valid task | Accepted |
| Tests pass without implementation | G1 rejection |
| Reference fails | G1 rejection |
| Existing behavior breaks | G2 rejection |
| Nondeterministic result | G3 rejection |
| Constant return passes | G4 rejection |
| Duplicate spec | G5 rejection |
| Unspecified assertion | G6 rejection |
| Second solution fails | G7 rejection |
| Sandbox unavailable | Infrastructure error |
| Code tampers with grading | Blocked or rejected |

Done: every gate discriminates its fixture cases, including real sandbox runs. Calibrate the G6 judge and disclose observed errors.

### G4 extension: Adversarial Arena

```mermaid
flowchart TD
    A[Passing reference and tests] --> B[Generate incorrect alternative]
    B --> C[Find concrete counterexample]
    C --> D{Confirmed spec violation?}
    D -->|No| X[Unresolved or invalid alternative]
    D -->|Yes| E[Run original tests]
    E --> F{Incorrect solution passes?}
    F -->|No| G[Record killed alternative]
    F -->|Yes| H[Record surviving alternative and witness]
    H --> I[Return failure to orchestrator]
    I --> J{Retry budget available?}
    J -->|Yes| K[B8 repair tests]
    K --> L[Restart all seven gates]
    J -->|No| M[Reject task]
```

Example: specification requires clamping a discount to 0–100. The incorrect implementation `return value` passes a test checking input 10. A counterexample with input 150 exposes the missing upper-bound case. Repair adds the assertion `clamp_discount(150) == 100`. The same wrong patch must now fail, while both valid solutions pass.

Bound the Arena to applicable canned shortcuts plus two targeted alternatives per task. Preserve the original Type A drop policy unless explicitly revised; repair is initially scoped to Type B. Record invalid, unresolved, killed and surviving alternatives separately. Never count infrastructure failures as killed alternatives. Compare the same confirmed-wrong alternatives before and after repair.

Illustrative metric: 1/4 rejected before repair, 4/4 after repair. Actual dashboard values must come from evidence, never hardcoded scores.

Done: a real witness proves a test loophole, repair closes it, and all seven gates pass again within the shared retry budget.

### B11: Store and Task Passport

```mermaid
flowchart LR
    A[TaskBundle] --> B[Canonical serialization]
    B --> C[Content hash]
    A --> D[Atomic artifact storage]
    D --> E[Artifact hashes]
    C & E --> F[Task Passport]
    F --> G[Offline verifier]
```

```text
runs/<run_id>/
├── manifest.json
├── summary.json
├── llm.jsonl
├── embeddings.npy
├── embeddings_index.json
└── tasks/<task_id>/
    ├── task.json
    ├── spec.md
    ├── stub_files/
    ├── hidden_tests/
    ├── reference_files/
    ├── second_files/
    ├── gates.json
    ├── eval.json
    ├── arena.json
    ├── evidence/
    └── passport.json
```

Use atomic writes and canonical serialization. Separate deterministic content hashes from volatile run metadata. Store repo SHA, environment identity, gate verdicts, witness and artifact hashes. Detect missing or modified files, unsafe paths and unsupported versions. Passport verifies integrity against a manifest, not issuer authenticity or mathematical correctness. Keep hidden artifacts out of solver-visible exports.

Done: unchanged artifacts verify; tampered and missing artifacts fail; replay compares canonical content hashes.

### B13/B14: Read-only API and dashboard

```mermaid
flowchart LR
    A[JSON run store] --> B[FastAPI]
    B --> C[React dashboard]
    C --> D[Run overview]
    C --> E[Task detail]
    C --> F[Arena evidence]
    C --> G[Model comparison]
    C --> H[Replay and Passport]
```

API: `GET /runs`, `GET /runs/{id}`, `GET /runs/{id}/tasks`, `GET /runs/{id}/tasks/{tid}`, `GET /runs/{a}/diff/{b}`. Validate identifiers and path boundaries. The local dashboard is for trusted operators, not a solver tool.

Build on B0 fixture JSON first. Display generated/accepted/rejected/errored counts, G1–G7, before/after Arena evidence, model outcomes, repo SHA, content hash and replay status. Member 2 takes React once generation is stable. Skip authentication, databases, WebSockets and complex animations for the local MVP.

Done: dashboard displays actual run artifacts and clearly labels missing or inconclusive results.

## 7. Five-day schedule

```mermaid
gantt
    title Five-day implementation plan
    dateFormat YYYY-MM-DD
    axisFormat Day %d
    section Shared
    B0 contract freeze :b0, 2026-01-01, 3h
    section Member 1
    B1 and B2 :2026-01-01, 2d
    B3 and B4 :2026-01-01, 2d
    B10 integration :2026-01-02, 3d
    section Member 2
    B5 and B6 :2026-01-01, 2d
    B7 and B8 :2026-01-02, 2d
    B12 and UI :2026-01-03, 2d
    section Member 3
    Gate zoo and B9 :2026-01-01, 2d
    B11 and Arena :2026-01-01, 3d
    B13 and UI integration :2026-01-04, 1d
    section Shared
    Release and demo :2026-01-05, 1d
```

Dates in this Gantt are illustrative relative-day placeholders, not actual hackathon dates. Work starts after the B0 freeze.

| Day | Member 1 | Member 2 | Member 3 | Hard checkpoint |
|---|---|---|---|---|
| 1 | B1, B2 qualification, B3 | B5 Type A, B6, fake generator tests | Gate zoo, B11, G1–G2 | Contracts frozen, baseline running, inference replay, fixture storage |
| 2 | B4, B10 fake-first, real sandbox integration | B7 Type A, B8 hidden selection, start Type B | G1–G7, real gate tests | First accepted Type A via CLI |
| 3 | Integrate generators, retry routing, budgets | Type B, witness repair, B12 | Arena, Passport, complete gate zoo | Real loophole found and repaired; same wrong patch rejected |
| 4 | Full pipeline, replay, fixes | React and model evaluation | API, Arena evidence, adversarial regressions | Complete evidence-backed demo; feature freeze |
| 5 | Critical fixes and release | Critical fixes and demo | Critical fixes and demo | Final acceptance and rehearsal |

If the schedule slips, reduce repo count and task count before removing safety or validation. Original target of three repos with two fresh runs plus replay each is a stretch target, not a guarantee.

## 8. Independent block build dependencies

```mermaid
flowchart TD
    B0[Freeze B0] --> M1[B1 and B2 real adapters]
    B0 --> M2[Fake LLM and generators]
    B0 --> M3[Fake sandbox and gate zoo]
    B0 --> ST[B11 store and fixtures]
    M1 --> B34[B3 and B4]
    M2 --> B58[B5 to B8]
    M3 --> B9[B9 gates]
    ST --> API[B13 API on fixtures]
    API --> UI[B14 dashboard]
    B34 & B58 & B9 & ST --> INT[B10 integration]
    INT --> A[Working Type A]
    A --> B[Working Type B]
    B --> AR[Arena and repair]
    AR --> EV[B12 evaluation]
    EV --> P[Passport and replay]
    P & UI --> DEMO[Final demo]
```

Each module must be unit-testable independently. Integration uses real providers, and every gate fixture must pass against the real grading path. This diagram represents completion dependencies, not runtime call edges.

## 9. Repository layout and ownership

```text
coding-task-factory/
├── AGENTS.md
├── PROJECT.MD
├── ARCHITECTURE.MD
├── PRD.MD
├── BUILD_PLAN.MD
├── pyproject.toml
├── uv.lock
├── .env.example
├── configs/tinydb.yaml
├── factory/
│   ├── schemas.py          # Shared
│   ├── contracts.py        # Shared
│   ├── workspace.py        # Shared
│   ├── config.py
│   ├── errors.py
│   ├── cli.py              # Member 1
│   ├── llm/                # Member 1
│   │   ├── client.py
│   │   ├── budget.py
│   │   └── journal.py
│   ├── sandbox/            # Member 1
│   │   ├── runner.py
│   │   ├── nebius.py
│   │   ├── policy.py
│   │   └── results.py
│   ├── ingestion/          # Member 1
│   ├── analysis/           # Member 1
│   ├── orchestration/      # Member 1
│   ├── generation/         # Member 2
│   │   ├── proposer.py
│   │   ├── spec_writer.py
│   │   ├── stubber.py
│   │   ├── solution.py
│   │   ├── test_generator.py
│   │   └── test_repair.py
│   ├── evaluation/         # Member 2
│   ├── gates/              # Member 3
│   │   ├── base.py
│   │   ├── pipeline.py
│   │   ├── fail_pass.py
│   │   ├── regression.py
│   │   ├── flakiness.py
│   │   ├── shortcut.py
│   │   ├── dedupe.py
│   │   ├── spec_align.py
│   │   ├── second_solution.py
│   │   └── arena/
│   │       ├── alternatives.py
│   │       ├── witness.py
│   │       └── evaluator.py
│   ├── storage/            # Member 3
│   │   ├── store.py
│   │   ├── hashing.py
│   │   └── passport.py
│   └── api/                # Member 3
├── tests/
│   ├── fakes/
│   ├── unit/
│   ├── integration/
│   ├── security/
│   ├── gate_zoo/
│   └── e2e/
├── fixtures/
├── runs/
└── frontend/               # Members 2 and 3
```

Proposed layout: create files when needed, not dozens of empty modules. Keep repo files in English. Never commit API keys, private artifacts or `.env`.

## 10. Git strategy

```mermaid
gitGraph
    commit id: "Initialize"
    branch foundation
    checkout foundation
    commit id: "Freeze B0"
    checkout main
    merge foundation
    branch infrastructure
    checkout infrastructure
    commit id: "LLM and sandbox"
    checkout main
    branch generation
    checkout generation
    commit id: "Generators"
    checkout main
    branch validation
    checkout validation
    commit id: "Gates and Arena"
    checkout main
    merge infrastructure
    merge generation
    merge validation
    commit id: "Integration and release"
```

Use `main` for stable integration, `foundation` for shared contracts, and `feat/infrastructure`, `feat/generation`, `feat/validation` for track work. Small PRs and daily merges are preferred over a single late merge. Shared contract changes require team review and compatibility tests. Write failing regression tests before implementing behavior. Review malicious inputs, duplicate requests, cancellation, path escapes, secret exposure and forged grading results.

## 11. Team acceptance checklist

### Shared foundation
- [ ] Pydantic contracts frozen.
- [ ] Shared fakes and fixture bundle ready.
- [ ] Path traversal, symlink and allowlist tests pass.

### Member 1
- [ ] Live inference and ordered record/replay verified.
- [ ] Sandbox security qualified or safe fallback selected.
- [ ] Pinned repo baseline passes three times.
- [ ] AST and coverage mapping verified.
- [ ] Retry routes, budgets and infrastructure errors tested.

### Member 2
- [ ] Type A generation working.
- [ ] Type B generation working.
- [ ] Hidden tests and original code inaccessible to solvers.
- [ ] Independent initial test and reference generation verified.
- [ ] Witness-driven repair working.
- [ ] WEAK and STRONG evaluation working.

### Member 3
- [ ] All seven gates implemented.
- [ ] Gate zoo passes against real sandbox.
- [ ] Arena finds a confirmed surviving incorrect alternative.
- [ ] Same alternative rejected after repair.
- [ ] Passport detects artifact modification.
- [ ] Read-only API working.
- [ ] Dashboard shows actual evidence.

### Final integration
- [ ] Real accepted Type A task.
- [ ] Real accepted Type B task.
- [ ] Canonical replay hashes match.
- [ ] End-to-end demo passes.
- [ ] Unsupported capabilities and security limitations disclosed.

## 12. Scope and priorities

| Priority | Feature | Decision |
|---|---|---|
| P0 | Type A and B pipeline | Build |
| P0 | Independent tests and solutions | Build |
| P0 | Nebius sandbox | Conditional on security qualification |
| P0 | Seven gates | Build |
| P0 | Arena and counterexample repair | Build |
| P0 | Passport and record/replay | Build |
| P0 | Model comparison and minimal dashboard | Build |
| P1 | Counterfactual Task Twins | Stretch only |
| P1 | Model skill fingerprint | Stretch only |
| P2 | Autonomous GitHub PR agent | Outside MVP |
| P2 | Multi-language support | Outside MVP |

## 13. Demo and release gate

Run the CLI, generate a task from a pinned repo, show the original passing-but-weak test suite, demonstrate a confirmed wrong solution that survives, repair the missing test, rerun all seven gates, compare two evaluated models and verify the Task Passport. Show actual logs, not simulated success. Replay the run and compare canonical hashes.

**Pitch:** We do not just test AI-generated code. We test whether the tests themselves deserve to be trusted.

## 14. Assumptions and unresolved decisions

- Three full-time contributors and five development days are assumed. The schedule is aggressive; the team should agree to ownership before work starts.
- Nebius functional verification is based on the reported harness results. Production-grade security, resource enforcement, trusted grading and cancellation remain unqualified. Docker is a contingency only if qualified; it also requires test-integrity controls.
- Arena is nested in G4, Passport in B11, and repair orchestration in B10 with B8 responsible for test generation. These preserve B0–B14 boundaries.
- Strict evaluation replaces the original optional assertion-feedback behavior for the MVP. Any assisted evaluation must be separately labeled.
- This document consolidates the previous parallel-development proposal, clarifies its ownership overlaps and retains the original build-plan constraints where compatible. It does not establish that the proposed features are market-first or implemented.
