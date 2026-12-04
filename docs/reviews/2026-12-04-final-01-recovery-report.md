# FINAL-01 Recovery Report

- **Task Factory**: `SpandanDas982/Coding_Task_Factory` (`fix/track1-demo`, implementation `2c2e6e5eabc6fde870c8e289b7ca695e62f67432`)
- **Evaluation Lab**: `SGOD-pro/ctf-evaluation-lab` (`case/blind-order-validation` at `3fe8234942049eadd8645c6506c63d0128c4808b`)

## 1. Root Cause of Original `p74-case-a-blind-order` Failures
- Localization found `src/app.py` and `src/store.py`.
- `TEST_WRITER` (`deepseek-ai/DeepSeek-V4.1-Flash-1017`) generated 3 valid reproduction tests (`tests/test_duplicate_order.py`).
- `SOLVER_A` (`Qwen/Qwen3-30B-A3B-Instruct-2507`) added `get_order(db_path, order_id)` querying `SELECT total_cents FROM orders` before `CREATE TABLE IF NOT EXISTS orders`, causing `sqlite3.OperationalError: no such table: orders` on all 3 attempts.

## 2. Implementation Changes (`2c2e6e5e`)
- `workflow.py`: Expanded `TaskSpec.allowed_paths`, `TaskIdea.target_files`, and `Snapshot` on context expansion; escalated repeated repair failures to `SOLVER_B` on the final attempt; increased diagnostic retention to 1800 chars.
- `tests/test_final_01_recovery.py`: Added adaptive `SOLVER_B` escalation regression (`1 passed in 0.93s`).
- Full backend suite: **`236 passed, 5 skipped, 14 warnings in 18.42s`**.

## 3. Live Recovery Outcome (`final01-case-a-recovery`)
- **Outcome**: **`NOT_SOLVED`** (`status="patch_failed"`, `publish_eligible=False`, `COMMIT: None`).
- **FINAL-01 Verdict**: **BLOCKED** (live Case A recovery did not pass acceptance tests).
