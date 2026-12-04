# Architecture: SWYRITH

> **By SWYRA** — *Intelligence, backed by proof.*

**Revision:** v3 proposal | **Status:** design for review | **Source:** Build Plan v2, sections 2–16

## 1. Decisions and boundaries

Retain B0–B14 and seven gate numbers. Use Nebius Token Factory inference through B1 only; Nebius ConTree execution through B2 only after qualification, otherwise qualified Docker. No Docker-in-Docker requirement. Use the CLI initially because user-reported functional tests exercised it; SDK integration is not yet verified. B10 never calls the sandbox or LLM directly. All blocks import B0, omitted from call graph. JSON store is the source of truth; API read-only. All additional features are proposals, not verified implementations.

## 2. HLD (call graph only)

```mermaid
flowchart TB
    CLI --> B10[Orchestrator B10]
    B10 --> B3[RepoIngestor B3]
    B10 --> B4[CodeAnalyzer B4]
    B10 --> B5[TaskProposer B5]
    B10 --> B6[SpecWriter and Stubber B6]
    B10 --> B7[SolutionGenerator B7]
    B10 --> B8[TestGenerator B8]
    B10 --> B9[GatePipeline B9]
    B10 --> B12[EvalHarness B12]
    B10 --> B11[Store B11]
    B5 --> B1[LLMClient B1]
    B6 --> B1
    B7 --> B1
    B8 --> B1
    B9 --> B1
    B9 --> B7
    B12 --> B1
    B3 --> B2[SandboxRunner B2]
    B4 --> B2
    B9 --> B2
    B12 --> B2
    B1 --> INF[Nebius inference]
    B2 --> EXEC[Qualified sandbox provider]
    B14[React B14] --> B13[FastAPI B13]
    B13 --> B11
```

Arena lives inside G4 (B9); repair routing in B10 calls B8; passport serialization in B11; optional twins reuse B5/B6/B10 rather than a new orchestrator. No new external dependency edges. B9 calls B1 for G5/G6 and optionally bounded G4 generation, and B7 for G7.

## 3. Service LLD

```mermaid
classDiagram
    direction TB
    class Orchestrator {
        +run(repo, config) RunSummary
        +process_task(candidate) TaskBundle
    }
    class LLMClient {
        +complete(role, messages, schema) LLMResult
        +embed(role, texts) EmbedResult
    }
    class SandboxRunner {
        +run(image, overlay, cmd, timeout_s) SandboxResult
    }
    class RepoIngestor {
        +ingest(url, sha) RepoSpec
    }
    class CodeAnalyzer {
        +rank_candidates(repo) List~Candidate~
    }
    class TaskProposer {
        +propose(candidates, task_type, quota, existing_titles) List~TaskIdea~
    }
    class SpecWriter {
        +write(idea, repo, feedback) TaskSpec
    }
    class Stubber {
        +make_stub_patch(spec, repo) Patch
    }
    class SolutionGenerator {
        +generate(idea, spec, snapshot, role, feedback) Patch
    }
    class TestGenerator {
        +generate(idea, spec, snapshot, feedback) TestSuite
    }
    class GatePipeline {
        +run(ctx) List~GateResult~
    }
    class Gate {
        <<interface>>
        +check(ctx) GateResult
    }
    class EvalHarness {
        +evaluate(bundle, role) EvalResult
    }
    class Store {
        +save_task(bundle)
        +save_run(manifest, summary)
        +list_runs() List~str~
        +load_run(run_id) RunSummary
        +load_task(run_id, task_id) TaskBundle
        +diff_runs(a, b) DiffReport
        +verify_passport(path) VerificationResult
    }
    class ApiServer
    Orchestrator --> RepoIngestor
    Orchestrator --> CodeAnalyzer
    Orchestrator --> TaskProposer
    Orchestrator --> SpecWriter
    Orchestrator --> Stubber
    Orchestrator --> SolutionGenerator
    Orchestrator --> TestGenerator
    Orchestrator --> GatePipeline
    Orchestrator --> EvalHarness
    Orchestrator --> Store
    TaskProposer --> LLMClient
    SpecWriter --> LLMClient
    SolutionGenerator --> LLMClient
    TestGenerator --> LLMClient
    EvalHarness --> LLMClient
    Gate --> LLMClient
    Gate --> SolutionGenerator
    RepoIngestor --> SandboxRunner
    CodeAnalyzer --> SandboxRunner
    Gate --> SandboxRunner
    EvalHarness --> SandboxRunner
    GatePipeline o-- Gate
    Gate <|.. FailPassGate
    Gate <|.. RegressionGate
    Gate <|.. FlakinessGate
    Gate <|.. ShortcutGate
    Gate <|.. DedupeGate
    Gate <|.. SpecAlignGate
    Gate <|.. SecondSolutionGate
    ApiServer --> Store
```

HLD B6 groups SpecWriter/Stubber; B9 groups pipeline and gates. All internal call edges match the LLD after grouping; CLI/frontend and external providers are omitted from the service class diagram. B0 helpers are universal. `verify_passport` is the proposed B11 addition.

## 4. Contracts to freeze before coding

Retain v2 model fields except the explicit amendments below. All schema types are Pydantic except GateContext (internal dataclass). Use typed contracts rather than private dictionaries between blocks.

| Model | Core fields / proposed amendment |
|---|---|
| RepoSpec | name, url, sha, license, local_path (trusted only), image_tag, image_digest, test_cmd, baseline_ok, baseline_duration_s; add runtime provider, immutable runtime ID and dependency hash |
| Candidate | file, symbol, kind, start_line, end_line, loc, covered_by, coverage_pct, score |
| TaskIdea | task_type, title, rationale, target_files, optional candidate |
| Signature | file, name, signature, stub_body |
| TaskSpec | title, description, requirements, edge_cases, out_of_scope, interface, allowed_paths; add stable requirement IDs (parallel ordered mapping or typed Requirement list, freeze one representation) |
| Patch | files: dict[path, full file content] |
| Snapshot | **Replace solver-visible RepoSpec** with opaque snapshot ID, sanitized file manifest, source SHA, stub hash; trusted internal build retains hidden_paths and RepoSpec separately |
| TestSuite | files, test_ids; add requirement mapping for generated tests |
| SandboxResult | exit_code, timed_out, infra_error, duration_s, tests, stdout_tail, stderr_tail; add operation ID, termination status, runtime/policy identity, evidence refs, expected/actual test IDs |
| GateResult | gate, verdict, score, reason_code, detail; add evidence refs and attempt number |
| EvalResult | model, role, resolved (nullable on infra/blocked), attempts, tokens, time_s; add status and evaluation policy |
| TaskBundle | v2 fields including stub/reference/second patches, tests, gate/eval results, difficulty, content_hash; add attempt history, Arena evidence, schema_version; optional fields for partial rejected bundles; persist errors separately |
| RunManifest | v2 fields, replace docker_digest with provider/runtime identity, schema and policy versions, dependency hash, ordered call journal hash |
| RunSummary | v2 counts and errors; add blocked status and operation budget consumption |
| LLMResult / EmbedResult / DiffReport | retain v2 fields; add ordered call identity and replay diagnostics where appropriate |
| Witness | requirement_id, input (JSON), expected, observed, alternative_hash, evidence_ref, qualification_status |
| ArenaResult | alternatives with killed/survived/invalid/unresolved outcomes, witness refs, before/after suite hashes, repair attempt |
| TaskPassport | schema_version, task_id, content_hash, source SHA, runtime/policy identity, artifact hash map, gate/attempt evidence refs, evaluation policy, replay status |
| VerificationResult | valid, missing paths, mismatches, unsupported version; integrity only |

Optional Twin metadata: pair_id, changed_requirement_id, parent task ID, distinguishing input and cross-run results. Freeze all amended types in Day 1; use original v2 complete field declarations as baseline. No silent schema drift.

## 5. Pipeline and sequence

```mermaid
sequenceDiagram
    participant O as Orchestrator
    participant P as Proposer
    participant W as SpecWriter and Stubber
    participant S as SolutionGenerator
    participant T as TestGenerator
    participant G as Gates
    participant B as SandboxRunner
    participant L as LLMClient
    participant E as EvalHarness
    participant D as Store
    O->>P: Propose from candidates
    P->>L: Generate Type B idea
    O->>W: Freeze spec and stub
    W->>L: Write spec
    Note over O,T: Finalize sanitized snapshot and Type A hidden paths first
    O->>S: Generate reference without tests
    S->>L: SOLVER_A for Type B
    O->>T: Generate hidden tests without reference
    T->>L: TEST_WRITER for Type B
    O->>G: Validate G1 through G7
    G->>B: Fresh sandbox per execution
    G->>L: G5 embedding and G6 judge
    G->>S: G7 blind SOLVER_B
    G->>B: Validate second patch
    alt Retryable failure
        G-->>O: Reason and allowed feedback
        O->>T: Repair tests if G4 witness route
        Note over O,G: All routes restart G1, cap two retries
    else Accepted
        O->>E: WEAK and STRONG strict evaluation
        E->>L: Blind solve
        E->>B: Grade
        O->>D: Save bundle and passport
    else Rejected or infrastructure error
        O->>D: Save rejection or error evidence
    end
```

Sequential independent generation is intentional for replay simplicity; neither generator receives the other's outputs. Type A reference bypasses LLM and tests are selected by deterministic mapping before solver exposure. Other retry routes remain as in PRD and v2 section 5. The sequence shows only the new Arena retry path for readability.

## 6. Sandbox and trust boundaries

```mermaid
flowchart TB
    subgraph Trusted[Trusted control plane]
        B2[SandboxRunner]
        BASE[Repo and dependency preparation]
        SECRET[Credentials and journal]
        ORACLE[Trusted result checks]
        BASE --> B2
    end
    subgraph Solver[Solver-visible data]
        SPEC[Spec and sanitized source]
        PATCH[Validated patch]
        SPEC --> PATCH
    end
    subgraph Remote[Fresh qualified execution environment]
        RUN[Restricted candidate process]
        TEST[Protected test inputs]
        TEST --> RUN
    end
    PATCH --> B2
    B2 --> RUN
    RUN --> ORACLE
```

B2 keeps provider auth in control plane. Prepare with network on, pin image/checkpoint and dependency versions, then use fresh state and deny external network in grading. No git history, credentials, hidden test paths or original implementation in solver context. Overlay order: stub, validated solution, trusted tests last. Reject symlinks and path escape including archive extraction; canonicalize Windows and POSIX paths. Protect tests/config and runner; non-root, hard wall timeout, resource and PID limits, cancellation confirmation. Do not use arbitrary shell evaluation on CLI exports; pass argv and sanitized env. Capture remote operation IDs, artifacts, actual exit and cleanup status. Reject unsupported policy rather than downgrade silently.

Qualification gates: outbound egress blocked; non-root identity; CPU/memory/PID caps enforced with bounded probes; timeout and remote cancellation confirmed; secrets absent; fresh checkpoint and cross-session isolation; hidden test write and result tamper rejection; coverage context mapping; immutable checkpoint identity and retention. Custom OCI import may be replaced by verified immutable checkpoints; if neither is available, block replay claims. Functional CLI evidence alone is not sufficient. Current user-reported harness has not exercised these security policies; no claim of full provider trust.

A shared Python process with candidate code and pytest is not a tamper-proof oracle. For the narrow Arena demo, use independently controlled behavioral inputs and outputs, trusted external witness comparison, protected test artifacts and expected-node validation. This still does not prove arbitrary Python execution safe or outcomes unforgeable. Limit to qualified tasks and trusted fixtures if a genuinely isolated grader cannot be implemented. Do not claim cryptographic proof of correctness.

## 7. Arena algorithm (G4 extension)

```mermaid
flowchart TD
    A[Spec and passing reference] --> B[Bounded wrong alternatives]
    B --> C{Concrete spec violation confirmed}
    C -->|No| D[Invalid or unresolved]
    C -->|Yes| E[Run existing suite]
    E -->|Rejected| F[Record killed]
    E -->|Passes| G[Record surviving witness]
    G --> H[Return G4 failure to orchestrator]
    H --> I[Repair tests from spec and witness]
    I --> J[Restart G1 through G7]
```

Canned shortcuts remain mandatory when applicable. Add at most two targeted alternatives for demo. Use literal, JSON-serializable witnesses with explicit requirement and expected outcome; reference and independently specified behavior must agree, otherwise unresolved. An equivalent mutant or syntax failure is not evidence of discriminating tests. Record same alternative hashes before and after repair. Do not count unresolved alternatives as killed. Never weaken requirements, remove valid original assertions to hide a failure, or send witnesses from hidden grading to the evaluated solver. New G4 reason `G4_ARENA_SURVIVOR` routes Type B test repair; Type A drops candidate. All repairs consume existing retry cap. If no qualified alternative exists, report N/A, not 100%.

## 8. Replay, hashing and storage

Record actual requests and responses, including repair retries and embedding calls, in per-run `llm.jsonl` with monotonic sequence, role, attempt, model, endpoint identity, full normalized parameters and canonical request hash. Same request can occur multiple times: replay consumes ordered entries, validates identity, refuses missing/extra calls; no shared cache or provider network during replay inference. Sandbox replay may still need provider control-plane calls; pin environment and test commands. Replay equality is checked, never guaranteed by seed.

Canonical content hash v3: SHA-256 of versioned canonical JSON over v2 canonical task fields plus requirement mappings, stable attempt/gate reason sequence and stable Arena outcomes/witness values; exclude run ID, timestamps, durations, tokens, operation IDs, file locations and diagnostic prose. Difficulty nullable on incomplete evaluation; record explicit evaluation status. Canonical JSON uses sorted keys, UTF-8, fixed separators and disallows non-finite numbers. Do not compare v2 and v3 hashes as equal. Artifact hashes are over raw bytes; passport excludes itself from its artifact list, no recursive hash. Verification confirms byte integrity relative to manifest, not issuer authenticity. A signature/trust anchor is future work.

```text
runs/<run_id>/
  manifest.json
  summary.json
  llm.jsonl
  embeddings.npy
  embeddings_index.json
  errors/
  tasks/<task_id>/
    task.json
    spec.md
    stub_files/
    reference_files/
    second_files/
    hidden_tests/
    gates.json
    eval.json
    arena.json
    evidence/
    passport.json
```

Atomic temp-write + rename; task.json is source of truth, exported views derived from it. Keep journal private; redact logs and review exported artifacts. Reject paths outside run root, symlinks, duplicate manifest entries and missing artifacts. Publish only redacted passport summary and permitted files. Record final task status and partial errors separately. For replay comparison check complete task ID sets, all canonical hashes, acceptance/error states and journal consumption.

## 9. API and CLI

- `uv run factory run --config configs/tinydb.yaml --tasks 12`
- `uv run factory run --config configs/tinydb.yaml --tasks 12 --mode replay --replay-of <run_id>`
- Proposed: `uv run factory verify-passport <path>`
- GET `/runs`, `/runs/{id}`, `/runs/{id}/tasks`, `/runs/{id}/tasks/{tid}`, `/runs/{a}/diff/{b}`. Task view returns allowed/redacted fields by default; private local operator evidence stays on disk. No POST or public deployment in MVP.

## 10. Repository layout and testing

```text
factory/
  schemas.py  workspace.py  cli.py
  llm/  sandbox/  ingestion/  analysis/
  generation/  gates/  orchestration/  evaluation/
  storage/  api/
configs/  fixtures/  runs/  frontend/
tests/unit/  tests/integration/  tests/security/  tests/gate_zoo/  tests/e2e/
```

Write tests first. Unit tests: schema round-trip, allowlist/path traversal, hidden snapshot sanitization, canonical hash, ordered replay duplicate requests, budget caps. Integration: real qualified B2 baseline, coverage, expected node IDs, cancellation, artifact verification. Gate zoo: good task, collection error, weak tests, regression, flaky tests, duplicate, ambiguous spec, illegal patch, second-solver failure, tamper attempts, Arena survivor and repaired suite. End-to-end: fake pipeline first, then pinned real repo, real LLM, fresh run/replay, passport corruption check. Tests must distinguish infra errors from semantic failures and report skips.

## 11. Open decisions and known constraints

Team size, exact hackathon rubric, model IDs, provider quota/pricing, repo licenses/SHAs, verified B2 policy support and exact schema amendment representation remain open. No real PR agent in the scoped v2 MVP. The proposal changes v2 by adding bounded G4 adversarial probes, explicit witnesses, Task Passport, strict feedback, sanitized snapshot, ordered replay, optional twins and stronger result checks. Review these before freeze. No unsupported security, novelty or reproducibility claim.
