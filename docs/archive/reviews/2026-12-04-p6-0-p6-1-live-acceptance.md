# P6.0 Preflight & P6.1 Live Acceptance Report

- **Repository**: `SpandanDas982/Coding_Task_Factory` (`fix/track1-demo`)
- **P6.0 Implementation SHA**: `7248ed9`
- **Target Repository**: `SGOD-pro/resume_ranker` (`fix/ctf-portable-baseline` at `2f374ed1edff79ac94c7630a8dd86e28ee61c185`)
- **Docker Image**: `ctf-repo-eval:3f40704a4c68`

---

## P6.0 Preflight Corrections

1. **Authoritative Timeout Resolution (`profile.py:53,279`, `workflow.py:370-380,507-513`)**:
   - `timeout_s: int | None = None` resolves from explicit override (1–1800s), else `profile.sandbox_timeout_s` (300s default), capped by remaining `max_wall_time_s`.
2. **Complete Publication Evidence (`publisher.py:46-68`)**:
   - Requires non-`None` `before_suite`, `before_acceptance` (`fail`), `after_acceptance` (`pass`), `after_suite`, non-empty `frozen_test_hashes`, `"gates_passed"` in `stage_history`, and all 7 distinct `G1`–`G7` passing gates.
3. **Model-Free `baseline_only` (`workflow.py:453-495,595-625`)**:
   - `baseline_only=True` skips `investigate_request`, makes 0 LLM calls, consumes 0 tokens, creates no commit, and sets `publish_eligible=False`.
4. **Stage Telemetry (`workflow.py`)**:
   - Records `stage_timings_s` (`investigate`, `baseline`, `total_s`), `sandbox_ops` (`op_count`), and `llm_calls` (`call_count`).

- **P6.0 Regression Suite**: `cd backend && .venv/bin/pytest tests/test_p6_0_preflight.py -q` -> **3 passed, 1 warning in 0.74s**.

---

## P6.1 Original Resume Ranker Live Acceptance

- **Run ID**: `p61-resume-ranker-live-1`
- **Original Issue**: `"There is a error after the last update in fronted it says the server is did not responding..! Fix that"`
- **Outcome**: **NOT_SOLVED** (`status="needs_user_input"`, `publish_eligible=False`)
- **Diagnostic**: `Backend URL not found. Please provide the deployed backend URL and rerun.`
- **Traced Evidence Files**: `frontend/.env`, `frontend/src/components/detail/CandidateHeader.tsx`, `frontend/src/components/layout/AppHeader.tsx`, `frontend/src/lib/api.ts`
- **Telemetry**: `llm_calls=0`, `sandbox_ops=0`, `stage_timings_s={'investigate': 0.0006, 'total_s': 0.1024}`
