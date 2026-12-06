# P7.4 Recovery & Real-Model Smoke Report

- **Repository**: `SpandanDas982/Coding_Task_Factory` (`fix/track1-demo`)
- **Docker Image**: `ctf-repo-eval:a5c7f30f9070`

---

## 1. Root Cause of Previous `TEST_WRITER` Error

- `backend/.env` already defined `MODEL_TEST_WRITER=deepseek-ai/DeepSeek-V4.1-Flash-1017`, `MODEL_WRITER=Qwen/Qwen3-30B-A3B-Instruct-2507`, `MODEL_SOLVER_A=Qwen/Qwen3-30B-A3B-Instruct-2507`, `MODEL_SOLVER_B=MiniMaxAI/MiniMax-M3.1-Flash`, and `MODEL_JUDGE=nvidia/Nemotron-3.5-Super-VL`.
- The previous inline invocation only loaded `NEBIUS_API_KEY` and `SANDBOX_PROVIDER` instead of calling `load_env_file(Path(".env"))`.
- Added workflow-level model role preflight and `effective_budget.max_sandbox_ops` enforcement in `issue_pr/workflow.py`.

---

## 2. Live Smoke Case 1 (`p74-blind-eval-lab-v2`) — **SOLVED**

- **Target**: `ctf-evaluation-lab` (`/tmp/ctf-eval-bare.git`, base SHA `f4e07f124fbb21cb63a15c242c745e5b4c938eba`)
- **Tested Commit SHA**: `5bf984615d10e031ec6aaded863888aa13b8b09b`
- **Status**: `passed` (`publish_eligible=True`)
- **Gates (`G1`–`G7`)**: All 7 passed (`G1`..`G7`: `pass`)
- **Telemetry**: `llm_calls=7`, `sandbox_ops=10`, `total_s=158.3378s`
- **Generated Patch**: Replaced `max(raw_discount, max_discount_cents)` with `min(raw_discount, max_discount_cents)` in `src/pricing.py`.
- **Hidden Oracle**: `calculate_total(10000, 10, 5000) == 9000`, `calculate_total(100000, 10, 5000) == 95000`, `calculate_total(2000, 0) == 2000` — all verified.

---

## 3. Regression Suite

- `cd backend && .venv/bin/pytest -q`: **231 passed, 5 skipped** (Docker tests skipped in unprivileged sandbox), 14 warnings, `17.25s`.
