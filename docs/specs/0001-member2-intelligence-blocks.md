# 0001 · Member 2 AI Intelligence Blocks (B5, B6, B7, B8, B12)

**Status**: In Progress
**Date**: 2026-11-28
**Owner**: Member 2 (AI intelligence)

## Summary

This spec defines the design and build plan for Member 2's five AI intelligence blocks: `B5` (TaskProposer), `B6` (SpecWriter and Stubber), `B7` (SolutionGenerator), `B8` (TestGenerator and Repair), and `B12` (EvalHarness). All five blocks depend only on `B0` shared contracts (`schemas.py`, `contracts.py`, `workspace.py`, `errors.py`, `fakes.py`) and call `B1` (`LLMClient`) and `B2` (`SandboxRunner`) through dependency injection. They never call external APIs directly and never touch Member 1 (`B1` to `B4`, `B10`) or Member 3 (`B9`, `B11`, `B13`) implementations.

## Requirements

- **AC-1 (B5 TaskProposer):** Given ranked `Candidate` items, deterministically select covered functions for Type A and generate schema valid, grounded `TaskIdea` proposals for Type B while respecting diversity quotas and avoiding duplicate titles.
- **AC-2 (B6 SpecWriter and Stubber):** Given a `TaskIdea`, produce a frozen `TaskSpec` (with stable `Requirement` IDs, `Signature` list, edge cases, out of scope rules, and `allowed_paths`), generate an importable stub `Patch` using Python's `ast` module to replace target bodies with `raise NotImplementedError`, and produce a sanitized `Snapshot` via `B0` (`sanitize_snapshot`) with no hidden tests or original target code.
- **AC-3 (B7 SolutionGenerator):** Implement `generate(idea, spec, snapshot, role, feedback) -> Patch`. For Type A, extract the reference `Patch` from original code on the trusted path. For Type B, generate an independent reference `Patch` from the frozen `TaskSpec` and sanitized `Snapshot` without seeing hidden tests. Validate all output paths with `validate_patch_paths`.
- **AC-4 (B8 TestGenerator and Repair):** Implement `generate(idea, spec, snapshot, feedback) -> TestSuite` for Type B without seeing reference code, and a separate bounded `repair(spec, suite, witness, feedback) -> TestSuite` operation that adds or updates tests from a validated G4 `Witness` without modifying the reference. Record provenance for repaired suites.
- **AC-5 (B12 EvalHarness):** Evaluate `WEAK` and `STRONG` models on an accepted `TaskBundle` and sanitized `Snapshot` using `LLMClient` and `SandboxRunner`, returning `EvalResult` with `status` (`completed`, `infra_failed`, `blocked`, `unattempted`) and classifying difficulty (`Easy`, `Medium`, `Hard`, `Unresolved`).
- **AC-6 (Isolation and testability):** Every block accepts `LLMClient` and/or `SandboxRunner` protocols from `B0` so all unit and acceptance tests run deterministically with `FakeLLMClient` and `FakeSandboxRunner`.

## Decision

1. **Build order:** Implement Type A end to end first (`B5` -> `B6` -> `B7`/`B8` -> `B12`), then add Type B generation and Arena repair.
2. **Stubbing (`B6`):** Use Python's `ast` module to locate the target function or method by symbol name and line span, replace its body with `raise NotImplementedError`, and preserve module imports, decorators, and signatures.
3. **Structured LLM output (`B5` to `B8`, `B12`):** Pass Pydantic response schemas to `LLMClient.complete(role, messages, schema)` with JSON fallback parsing and `SchemaValidationError` on invalid payloads.

## Build plan

1. **B5 (`factory.b5.proposer`):** Deterministic Type A candidate selection + Type B LLM proposal with diversity/dedupe filtering. Verify with `FakeLLMClient` unit tests.
2. **B6 (`factory.b6.spec_writer`, `factory.b6.stubber`):** `SpecWriter` (frozen `TaskSpec` with `Requirement` IDs) + `Stubber` (AST body replacement + `sanitize_snapshot`). Verify stub importability and snapshot sanitization in tests.
3. **B7 (`factory.b7.solution_generator`):** Type A trusted reference extraction + Type B independent `generate(...) -> Patch` with `validate_patch_paths` enforcement. Verify allowlist and isolation in tests.
4. **B8 (`factory.b8.test_generator`):** Type B independent `generate(...) -> TestSuite` + bounded `repair(...)` from `Witness` with provenance tracking. Verify isolation and repair tests.
5. **B12 (`factory.b12.eval_harness`):** `WEAK` and `STRONG` evaluation runner + difficulty classification. Verify with `FakeLLMClient` and `FakeSandboxRunner`.

## Consequences

- Member 2 can build and verify all five blocks independently using `B0` protocols and fakes, with zero coupling to Member 1 or Member 3 internals.
- AST based stubbing guarantees valid Python syntax and importability without relying on LLM formatting.

## Follow-up

- Run `/develop` to implement `B5` through `B12` following the build plan above.
