# Coding Task Factory evidence

**Live judging status: HOLD.** The fixture demo passed. The three-repository
live batch has no recorded results.

## Fixture and replay

| Run | Proposed | Accepted | Rejected | Errored | Blocked |
|---|---:|---:|---:|---:|---|
| judge-fixture | 2 | 2 | 0 | 0 | No |
| judge-fixture-replay | 2 | 2 | 0 | 0 | No |

Replay matched. Zero tasks were added, removed, or changed. The dashboard
showed the task Passport as verified.

## Arena repair

For `judge-fixture/task-001`, requirement `R1` expects an expired coupon to
raise `ValueError`. The input `[100.0, 0.1, True]` produced `90.0` from a
wrong implementation that survived the first test suite. After the suite
changed, it rejected that same alternative.

Across the recorded fixture and replay final attempts, **6 of 6** qualified
alternatives were killed. There were **0 invalid** and **0 unresolved**
alternatives.

## Model comparison and diversity

The original fixture and its replay contained four accepted task bundles
between them. The scripted WEAK solver was resolved on two and unresolved on
two. The scripted STRONG solver resolved all four. The report recorded two
Easy and two Medium outcomes.

Accepted tasks covered `src/cart/pricing.py` and two symbols,
`apply_coupon` and `tax_total`. The recorded G5 similarity was `0.060`
across two comparisons.

## Live evidence still needed

- Three-repository yield by task type, with rejected, errored, and blocked
  runs retained.
- Strict live WEAK and STRONG results, with infrastructure errors reported
  separately from unresolved attempts.
- Live replay parity and fresh-run comparison.
- Measured live latency, token use, and cost. These remain unavailable.

Regenerate this report from the saved run artifacts with `factory report`
after importing the evaluation code and completing the live batch.


## Final Live Track 1 Acceptance (`tinydb` @ `811910ccf6eeb84a76bf5fdd8ce36800737edf22`)

### 1. Live Type A (`final-track1-type-a-v8`)
- Command: `cd backend && .venv/bin/factory run --config ../configs/tinydb-eval.yaml --task-type A --tasks 2 --run-id final-track1-type-a-v8 --env-file .env --artifacts-dir ../artifacts --workspace-root /tmp/ws-type-a-v8`
- Result: `proposed: 2, accepted: 1, rejected: 1, errored: 0, blocked: false`
- Usage: `sandbox_ops_used: 18, tokens_used: 91577, wall_time_s: 1388.709`
- Roles executed: `WRITER`, `TEST_WRITER`, `arena_generator`, `arena_witness`, `spec_judge`, `SOLVER_B`, `WEAK`, `STRONG`
- Passport verification (`task-001` & `task-002`): `{"valid": true, "missing_paths": [], "mismatches": [], "unsupported_version": false}`

### 2. Live Type B (`final-track1-type-b-v2`) & Replay (`final-track1-type-b-v2-replay`)
- Original run (`final-track1-type-b-v2`): `proposed: 1, accepted: 1, rejected: 0, errored: 0, blocked: false, sandbox_ops_used: 13, tokens_used: 49424, wall_time_s: 1003.654`
- Replay run (`final-track1-type-b-v2-replay`): `proposed: 1, accepted: 1, rejected: 0, errored: 0, blocked: false, sandbox_ops_used: 13, tokens_used: 49424, wall_time_s: 722.0431`
- Passport verification (`task-001`): `{"valid": true, "missing_paths": [], "mismatches": [], "unsupported_version": false}`

### 3. Backend Test Suite
- Command: `cd backend && .venv/bin/pytest -q`
- Result: `238 passed, 5 skipped, 15 warnings in 18.27s`
