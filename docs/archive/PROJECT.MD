# SWYRITH

> **By SWYRA** — *Intelligence, backed by proof.*

**Status:** Proposed hackathon baseline | **Revision:** v3 proposal | **Date:** 2026-11-28

## Product in one sentence

Turn a pinned Python repository into executable coding challenges, challenge the tests with demonstrably wrong solutions, and publish evidence-backed benchmark tasks for comparing AI coding models.

## Why build it?

A passing test suite is not necessarily a trustworthy measure of correctness. Static benchmarks may also become familiar to models. Developers and evaluation teams need fresh, reproducible tasks with explicit requirements, independent solutions, hidden tests and inspectable evidence. Fresh generation reduces some exposure risks but cannot prove absence of training contamination.

## Example

A shopping cart has no coupon feature. The factory proposes `apply_coupon(total, coupon)`, specifies that expired coupons raise `ValueError`, generates an importable stub, and independently creates a reference implementation and hidden tests. The initial tests may miss expiration. A bounded adversarial probe demonstrates that a wrong implementation accepts an expired coupon. A test writer adds a spec-supported test, and the factory reruns validation. A second independent implementation must pass. The accepted task receives a Task Passport, then WEAK and STRONG models attempt it blindly.

```mermaid
flowchart LR
    A[Pinned repository] --> B[Discover task]
    B --> C[Frozen spec and stub]
    C --> D[Independent solution and tests]
    D --> E[Seven gates and Arena]
    E --> F[Task Passport]
    F --> G[Model evaluation]
    E -->|Bounded retry| D
```

## Scope and differentiators

| Priority | Feature | Deliverable |
|---|---|---|
| P0 | Type A restore | Stub a covered function; hide original covering tests; original implementation is reference |
| P0 | Type B feature | Generate exact specification, importable stub, independent tests and solutions; small batch |
| P0 | Seven gates | Fail/pass, regression, flakiness, shortcut rejection, dedupe, alignment, second solution |
| P0 | Task Passport | Versioned artifact hashes, source SHA, immutable runtime identity, gate evidence and replay status |
| P0 | Adversarial Task Arena | Extend G4 with a bounded set of spec-violating alternatives; record witnesses; repair tests only when justified |
| P1 | Counterfactual Task Twins | One pair with one explicit behavior difference, two valid references and cross-rejection evidence |
| P1 | Model skill fingerprint | Descriptive per-tag results, sample counts and paired adaptation; no unsupported broad capability claims |

The Arena is a deliberate, narrow change to v2, which excluded mutation testing. It is not a general mutation framework. Task Twins and skill fingerprints are optional after the core is working.

## Competitive positioning

Automated benchmark generation, adversarial strengthening, independent audits, and provenance already have precedents. Do not claim a world first. Our demo focuses on integrating task generation, concrete failure witnesses, bounded repair, counterfactual adaptation and portable audit evidence in one small workflow.

- SWE-smith: https://arxiv.org/abs/2504.21798
- SWE-rebench V2: https://arxiv.org/abs/2602.23866
- SWE-bench Pro: https://labs.scale.com/leaderboard/swe_bench_pro_public_v2
- SEBGen: https://www.mdpi.com/2079-9292/15/20/4663
- SWE-ABS: https://proceedings.mlr.press/v306/yu26b.html
- SWE-Mutation: https://aclanthology.org/2026.findings-acl.1976/
- BenchProofer: https://www.amazon.science/blog/benchproofer-formally-verified-coding-benchmarks-on-demand

Research snapshot: November 2026. This is not an exhaustive prior-art search or defensibility guarantee. Long-term advantage would come from curated, licensed task data, verified witnesses and repeatable evaluation histories, not secret prompts.

## Stack and infrastructure

Python 3.12, uv, Pydantic, pytest, pytest-cov, NumPy, OpenAI SDK against Nebius Token Factory; ConTree CLI initially behind B2; Docker as fallback if qualified; FastAPI read-only; React + Vite; JSON artifacts on disk. Model IDs are discovered and configured, never invented or hardcoded.

Nebius execution is conditionally selected. The user-reported CLI harness passed functional execution, installs, Chromium, scripted red/green workflow, artifact retrieval, rollback, isolation and exit propagation. Raw evidence has not been independently audited. Security qualification is still mandatory. No generated code may run on the host. Docker-in-Docker, Compose, MCP and real PR creation are not MVP prerequisites.

## Five-day execution plan

| Day | Deliverable | Exit gate |
|---|---|---|
| 1 | Freeze B0, B1 record/replay, qualify B2, ingest first repo, fixtures | Real security and timeout checks; baseline 3x; replay toy call |
| 2 | AST/coverage, Type A, B10/B11, G1-G4 | One accepted Type A with replay equality |
| 3 | Type B, G5-G7, Arena witness/repair, eval | Gate zoo and one real Type B candidate evaluated; report actual yield |
| 4 | Fresh runs, passports, replay, dashboard integration | Demonstrate a real loophole and repaired task; no false passes |
| 5 | Demo, evidence report, bug fixes | Repeatable demo; disclose failed/skipped checks |

Assumes a team of roughly three, as in v2. For one developer, cut the second repo, large batches, twins and dashboard polish first; if necessary cut Type B breadth, retaining one tightly scoped demo. Original targets of three repos, two fresh runs and one replay each, 10+ accepted tasks per run are stretch targets, not guarantees.

## Demo script (target 3 minutes)

1. Select a pinned public Python repository and show one generated specification.
2. Show stub failing and reference passing. Show a valid wrong implementation surviving the first suite.
3. Display a concrete requirement-linked witness; repair the test suite and rerun all gates.
4. Show independent second solution passing and wrong implementation rejected.
5. Compare model attempts and verify the Task Passport locally. If twins are ready, show cross-rejection and paired results.

Use a precomputed real run as a backup; label it recorded. Never simulate evidence as live. No actual production deployment, autonomous PR agent, multi-language support, database or vector DB, or unrestricted agent loops in this MVP.

## Document map

- `PRD.MD`: requirements, acceptance criteria and metrics.
- `ARCHITECTURE.MD`: contracts, trust boundaries, HLD/LLD, gates and replay.
- Source: `Coding_Task_Factory_Build_Plan_v2.md` sections 1–16. The present documents are a proposed amendment, not a claim that implementation is complete. Resolve changes with the team before freezing B0.
