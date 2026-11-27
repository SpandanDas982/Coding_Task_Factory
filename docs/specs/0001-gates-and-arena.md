# 0001: Seven Gates and Adversarial Arena (B9)

**Status**: Accepted
**Date**: 2026-11-28
**Owner**: Member 3 (Validation)

## Summary

This spec defines the validation pipeline (B9) for the Coding Task Factory: the seven sequential gates (`G1` through `G7`) and the Adversarial Arena nested inside `G4`. Every generated task bundle must pass all seven gates before acceptance.

## Requirements

- `AC-1`: `G1` verifies that the stub fails behaviorally (pytest exit code `1` with no collection or syntax errors) and the reference solution passes.
- `AC-2`: `G2` runs the original repository test suite and rejects if existing behavior breaks, with an explicit skip for `Type A` tasks.
- `AC-3`: `G3` runs the task tests three times from clean checkpoints and rejects on any nondeterministic result.
- `AC-4`: `G4` runs applicable canned shortcuts plus up to two targeted incorrect alternatives, confirms spec violations with concrete witnesses, and rejects if any confirmed wrong alternative passes the test suite.
- `AC-5`: `G5` checks for duplicate specs using embedding cosine similarity (`>= 0.85`) combined with target symbol overlap, falling back to TF-IDF when no embedder is available.
- `AC-6`: `G6` uses an LLM judge to flag test assertions unsupported by `TaskSpec`.
- `AC-7`: `G7` runs a blind second solution from a different model family and rejects if it fails.
- `AC-8`: Infrastructure failures (such as sandbox unavailability) return an infrastructure error and are never counted as task rejections or killed alternatives.
- `AC-9`: The gate zoo test suite discriminates all fixture cases (valid task, G1 to G7 rejections, infrastructure error, and grading tamper) against both fakes and the real sandbox.

## Decision

1. **G1 behavioral failure detection**: Use pytest exit code `1` (test failure) versus `2` to `5` (collection, usage, or internal error) combined with stdout/stderr checks.
2. **G5 deduplication**: Use cosine similarity `>= 0.85` on embeddings (or TF-IDF fallback when the embedder is unavailable) combined with target symbol overlap.
3. **Arena alternative generation**: Use a single structured LLM call requesting 2 distinct subtle bug patches from `TaskSpec`, bounded to applicable canned shortcuts plus 2 targeted alternatives per task.

## Design

### Module layout (`backend/src/factory/gates/`)

- `base.py`: `Gate` protocol and internal `GateContext`.
- `pipeline.py`: Sequential runner executing `G1` through `G7`, stopping on first failure with a reason code.
- `fail_pass.py` (`G1`), `regression.py` (`G2`), `flakiness.py` (`G3`), `dedupe.py` (`G5`), `spec_align.py` (`G6`), `second_solution.py` (`G7`).
- `shortcut.py` (`G4` entry point) and `arena/` (`alternatives.py`, `witness.py`, `evaluator.py`).

### Adversarial Arena (`G4`)

1. Generate up to 2 targeted incorrect alternatives from `TaskSpec` in one LLM call, plus applicable canned shortcuts (such as constant return).
2. For each alternative, find a concrete counterexample (`Witness`) proving a spec violation. If none is found, record it as `unresolved` or `invalid`.
3. Run the task test suite against each confirmed wrong alternative. Record `killed` if it fails, or `surviving` with its `Witness` if it passes.
4. If any confirmed wrong alternative survives, `G4` fails and returns the surviving witnesses to the orchestrator (`B10`) for bounded `B8` repair (Type B tasks).

## Build plan

1. Create `gates/base.py` and `gates/pipeline.py` using `factory.b0` contracts (`AC-1` to `AC-8`).
2. Implement `G1`, `G2`, and `G3` (`AC-1`, `AC-2`, `AC-3`).
3. Implement `G4` and `gates/arena/` (`alternatives.py`, `witness.py`, `evaluator.py`) (`AC-4`).
4. Implement `G5`, `G6`, and `G7` (`AC-5`, `AC-6`, `AC-7`).
5. Build the gate zoo fixture suite in `tests/gate_zoo/` and verify all cases against fakes and the real sandbox (`AC-9`).

## Consequences

- Bounding Arena to 1 LLM call for 2 targeted alternatives keeps inference cost predictable and replayable.
- Using pytest exit codes avoids extra plugin dependencies in the sandbox.

## Follow-up

- Design `B11` (Storage and Task Passport), `B13` (Read only API), and the Dashboard UI in subsequent `/architect` runs.
- Run `/develop` to implement `gates/` and `arena/` from this spec.
