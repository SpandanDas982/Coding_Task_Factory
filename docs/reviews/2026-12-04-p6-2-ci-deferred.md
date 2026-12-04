# P6.2 CI-Aware Investigation & Deferred Private-Environment Verification Report

- **Repository**: `SpandanDas982/Coding_Task_Factory` (`fix/track1-demo`)
- **Target Repository**: `SGOD-pro/resume_ranker` (`fix/ctf-portable-baseline` at `2f374ed1edff79ac94c7630a8dd86e28ee61c185`)
- **Original Issue**: `"There is a error after the last update in fronted it says the server is did not responding..! Fix that"`

---

## 1. Source-Backed CI/CD & Frontend Findings (Resume Ranker)

- `.github/workflows/ci-cd.yml:112-133`: Backend `/health` check with AWS secret references (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `S3_BUCKET_NAME`, `DYNAMODB_TABLE_NAME`).
- `.github/workflows/ci-cd.yml:173-175`: Frontend build using `VITE_API_BASE_URL` secret with placeholder fallback.
- `.github/workflows/ci-cd.yml:385-410`: CloudFormation `ApiUrl` output discovery with `VITE_API_BASE_URL` secret fallback.
- `frontend/src/lib/api.ts:24,96-99`: `API_BASE` from `import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'` and `checkHealth()` calling `/health` with 15s timeout.
- `frontend/playwright.config.ts:14-34`: Existing Chromium Playwright suite with local backend (`8000`) and frontend (`5173`) `webServer` configuration.

---

## 2. P6.2 Architecture & Implementation

- **CI Capability Discovery (`issue_pr/ci_discovery.py`)**: `discover_ci_capabilities` inspects `.github/workflows/*.yml` and `frontend` API/Playwright files for triggers, secret/var names (`secrets.*`, `vars.*`), health endpoints, and Playwright presence — recording names and `file:line` references only (never secret values).
- **Investigation (`issue_pr/investigator.py`)**: Returns `external_verification_required` instead of premature `needs_user_input` when CI workflows/secrets exist for reachability issues.
- **Deferred Verification Plan (`issue_pr/models.py`, `issue_pr/workflow.py`)**: Produces `DeferredVerificationPlan(plan_type="diagnostic" | "patch_verification")` and sets `status="external_verification_pending"`, `publish_eligible=False` until all mandatory deferred CI checks complete.
- **Trusted CI Result Ingestion (`issue_pr/ci_discovery.py`)**: `ingest_ci_result` validates repo identity, candidate SHA (`== tested_commit_sha`), non-production-health-only scope, and job conclusions (rejecting `skipped`/`failure`/`cancelled`).

---

## 3. Verification Results

- **Full Backend Suite** (`cd backend && .venv/bin/pytest -q`): **228 passed, 5 skipped** (Docker tests skipped in unprivileged sandbox), 14 warnings, `17.97s`.
- **P6.2 CI Deferred Suite** (`cd backend && .venv/bin/pytest tests/test_p6_2_ci_deferred.py -q`): **4 passed, 1 warning in 0.52s**.
- **Required User Actions**: Authorize external CI verification workflow or configure staging `VITE_API_BASE_URL` for `SGOD-pro/resume_ranker`.
