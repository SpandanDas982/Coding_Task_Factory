# Review, fix/track1-demo (P4 commit 80e4761), 2026-12-04

**Reviewed by**: Fresh review subagent (author model unspecified)
**Scope**: 3 files (`models.py`, `workflow.py`, `test_p4_orchestration.py`), branch diff `968bf75..80e4761`
**Verdict**: Changes requested

## Summary
The P4 orchestration change reorders `classify_and_run_verification` into reproduction first test generation, behavioral failure confirmation, frozen test hashing, and bounded patch repair with duplicate patch rejection. No `SolutionGenerator` call can occur before `_is_behavioral_failure` passes, the test only override parameters are unreachable from production FastAPI routes and the CLI, and all 186 backend tests pass (`4 passed` in `test_p4_orchestration.py`). Five major issues remain before merge: sandbox and Step 7 `BudgetExhaustedError` handling and shared budget configuration are incomplete, `stage_history` drops early stages and terminal outcomes across nearly all exits, context expansion wipes prompt injection framing and `additional_context`, broad `FactoryError` catches misclassify config or SDK failures as bad tests or patches, and `test_p4_orchestration.py` misses most P4 negative paths.

## Major
- `workflow.py:410,474,483,490,571,652,717,758,841,901-907` & `investigator.py:120-121`: Incomplete global budget enforcement and `BudgetExhaustedError` handling.
- `workflow.py:403-933`: `stage_history` omits early stages and terminal outcomes across almost every path.
- `workflow.py:776-792,886`: Context expansion wipes security framing and `additional_context` while shrinking expansion depth.
- `workflow.py:642-649,663-689,740-744`: Broad `FactoryError` catches and pytest error handling misclassify failures.
- `test_p4_orchestration.py:1-349`: Missing negative path and invariant tests.
