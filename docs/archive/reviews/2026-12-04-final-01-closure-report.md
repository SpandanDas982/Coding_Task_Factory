# FINAL-01 Closure Report — **SOLVED** (Recovery Case A)

- **Task Factory**: `SpandanDas982/Coding_Task_Factory` (`fix/track1-demo`)
- **Evaluation Lab**: `SGOD-pro/ctf-evaluation-lab` (`case/blind-order-validation` at `3fe8234942049eadd8645c6506c63d0128c4808b`)
- **Run ID**: `final01-closure-case-a`
- **Tested Commit SHA**: `96130d23a29537a97a1748268990f998d8ff55f7`

## 1. Root Cause & Solver Upgrade
- `final01-case-a-recovery` failed because `SOLVER_A` (`Qwen/Qwen3-30B-A3B-Instruct-2507`) repeatedly queried `SELECT total_cents FROM orders` before `CREATE TABLE IF NOT EXISTS orders` (`sqlite3.OperationalError: no such table: orders`).
- Upgraded `MODEL_SOLVER_A=MiniMaxAI/MiniMax-M3.1-Flash` and `MODEL_SOLVER_B=deepseek-ai/DeepSeek-V4.1-Flash-1017` in local `backend/.env`.

## 2. Live Recovery Result (`final01-closure-case-a`) — **SOLVED**
- **Status**: `passed` (`publish_eligible=True`)
- **Gates (`G1`–`G7`)**: All 7 passed (`G1`..`G7`: `pass`)
- **Telemetry**: `llm_calls=10`, `sandbox_ops=11`, `total_s=209.1526s`
- **Generated Multi-Module Patch**:
  - `src/store.py`: Replaced `INSERT OR REPLACE` with `INSERT INTO orders` + `sqlite3.IntegrityError` -> `DuplicateOrderError`.
  - `src/app.py`: Caught `DuplicateOrderError` -> `HTTPException(status_code=409)`.

## 3. Regression Suite
- `cd backend && .venv/bin/pytest -q`: **236 passed, 5 skipped** (Docker tests skipped in unprivileged sandbox), 14 warnings, `18.42s`.
