# Review, fix/track1-demo, 2026-12-03

**Reviewed by**: Fresh reviewer subagent (author model unspecified)
**Scope**: 8 focus files, uncommitted over `be0c733` (23 modified + 11 untracked total; 177 committed files on `fix/track1-demo` vs `main` at `bce05f7e1d0915cfe48e05379f8047d4b36e2530`)
**Verdict**: Changes requested

## Summary
The recent P1 fixes resolved all three earlier blockers: `CriteriaRequest` now accepts `additional_context` (with 422 array formatting in `client.ts`), Step 7 derives `G2` from Step 6's `new_regressions` check instead of failing on `unrelated_baseline_failures`, and `_validate_requirements_txt` inspects every token across line continuations so flags after `--hash=` are rejected. Authorization now runs before orphaned run reconciliation (`_authorize_and_load_run`), `publish_draft_pr` validates `run_id`, `investigate_request` receives a live `NebiusLLMClient` and checks for frontend evidence and URLs in `request_text`, and the backend suite passes 167 tests. Five major issues remain before merge: `additional_context` is still dropped before criteria derivation and patch/test generation, Step 6/7 regression checks miss collection errors or dropped tests when baseline failures exist, monorepo `_generate_patch_and_tests` flattens nested test paths without updating `test_ids`, key branching and security paths still lack tests, and earlier branch level majors outside the Issue to PR diff remain open.

## Major

### 🟠 `additional_context` is dropped before criteria derivation and patch/test generation, `backend/src/factory/api/github_routes.py:479`, `backend/src/factory/issue_pr/workflow.py:465-474`
**Problem**: `CriteriaRequest` (`github_routes.py:79`) and `CreateIssuePRRequest` (`line 120`) accept `additional_context`, and `IssuePrPage.tsx:242, 277` sends it when the user answers a `needs_user_input` prompt (such as providing a deployed backend URL). However, `preview_criteria` (`github_routes.py:479`) calls `derive_acceptance_criteria(payload.request_text, title=payload.title, llm=llm)` without `additional_context`, and `classify_and_run_verification` (`workflow.py:465-474`) calls `_generate_patch_and_tests` without `additional_context`.
**Why it matters**: When you follow the `needs_user_input` guidance ("provide the deployed backend URL and rerun"), `investigate_request` lets the run continue, yet neither acceptance criteria derivation, `TEST_WRITER`, `SOLVER_A`, nor `SOLVER_B` ever sees the URL or context you supplied.
**Suggested fix**: Consider forwarding `additional_context` into `derive_acceptance_criteria` and `_generate_patch_and_tests` (for example, appending non empty context to the prompt input passed to criteria derivation, `TaskIdea`/`TaskSpec` or context feedback).

### 🟠 Step 6 and Step 7 miss collection errors and dropped tests when baseline failures exist, `backend/src/factory/issue_pr/workflow.py:555-561, 608`
**Problem**: On repositories with pre existing failures (`before_failed_ids` non empty), Step 6 (`line 557`) checks `if new_regressions or (after_suite_ev.actual != "pass" and not before_failed_ids):`, and Step 7 (`line 608`) computes `g2_passed = not new_regressions and (after_suite_ev.actual == "pass" or bool(before_failed_ids))`. Neither check verifies `is_collection_or_syntax_error(after_suite_res)` or that previously passing tests (`before_passed_ids`) still ran and passed.
**Why it matters**: If a generated patch introduces an import or syntax break in an existing test file that aborts collection (`exit_code` 2 to 5) or causes previously passing tests to go missing without adding a new key to `after_failed_ids`, `new_regressions` stays empty, Step 6 passes, and `G2` passes with `publish_eligible = True`.
**Suggested fix**: You could fail Step 6 and `G2` whenever `is_collection_or_syntax_error(after_suite_res)` is true, when `after_suite_ev.passed == 0` (given `before_suite_ev.passed > 0`), or when any test in `before_passed_ids` is missing from `after_suite_res.tests`.

### 🟠 Monorepo `_generate_patch_and_tests` flattens nested test paths and omits `test_ids` normalization, `backend/src/factory/issue_pr/workflow.py:263-270`
**Problem**: `TestGenerator.generate` (`b8/__init__.py:41`) requires `TEST_WRITER` to return paths under `tests/` (such as `tests/unit/test_ac.py`), while `_generate_patch_and_tests` (`workflow.py:265-270`) rewrites non prefixed paths to `f"{ac_test_dir}/{Path(raw_path).name}"` without preserving subpaths under `tests/` and without updating `tests.test_ids` (unlike `_TestGenAdapter._normalize_test_ids` in `pipeline.py:451-472`).
**Why it matters**: Nested test files under `tests/` are flattened (and collide if filenames match across directories), while unupdated `tests/unit/test_ac.py::...` or bare `test_ac1` IDs fail JUnit matching in Step 5 (`_reference_passed_with_evidence`) and Step 7 (`GRADING_TAMPER_DETECTED` in `gates/base.py:157`).
**Suggested fix**: Preserve relative subpaths after `tests/` when prefixing `ac_test_dir` (for example `backend/tests/unit/test_ac.py`), and normalize `tests.test_ids` to module qualified IDs aligned with the command working directory (`project_subdir`).

### 🟠 Key branching, error handling, and security paths remain untested (`TESTS = configured`), `backend/tests/test_repo_profile.py`, `backend/tests/test_issue_pr_workflow.py`
**Problem**: Recent tests covered `POST /issue-pr/criteria`, partial baseline `G2` pass, `--hash=` pip flag rejection, `investigate_request` backend/URL heuristics, `_run_worker` crash persistence, `/checks` 502, `publish_draft_pr("..")`, and `resolve_repo_profile` basics, yet important branching and error paths remain uncovered:
- `workflow.py:555-561, 608`: new regressions, collection errors, or dropped passing tests in `after_suite` when `before_failed_ids` is non empty (which hid the Step 6/7 bug above).
- `workflow.py:263-270`: monorepo `_generate_patch_and_tests` path rewriting and `test_ids` matching (which hid the flattening bug above).
- `profile.py:344-413`: `ensure_qualified_docker_image` cache hit (`docker image inspect` returning 0), valid `requirements.txt` (`--hash=`) and `pyproject.toml` `[project.dependencies]` builds, build timeouts (`TimeoutExpired`), and symlink or non UTF 8 `requirements.txt` handling.
- `investigator.py:88-121`: LLM triage returning `needs_user_input` or `config_or_service_issue` and invalid JSON / exception fallback, plus `additional_context` clearing a missing URL check.
- `github_routes.py:503-504, 514-527, 558-590` and `github/client.py:410-426, 475-476, 508-511, 523-555`: `POST /issue-pr/runs` `ValueError` (400), `_authorize_and_load_run` not mutating an orphaned run on 403, `GET /issue-pr/runs/{run_id}/checks` 200 path and `GitHubAppClient.get_commit_checks`, `GitHubAppClient.verify_repo_access` (currently monkeypatched in every API test), and `create_or_get_draft_pr` draft/SHA guards.
**Why it matters**: Untested branching and validation paths in the verification and GitHub integration layers make regressions easy to reintroduce.
**Suggested fix**: Expand `test_repo_profile.py` and `test_issue_pr_workflow.py` to exercise these branches with fake sandboxes, `MockTransport`, and subprocess mocks.

### 🟠 Open branch level majors remain outside the Issue to PR focus files, `backend/src/factory/pipeline.py:237-242, 652-654`, `backend/src/factory/b5/__init__.py:121-183`
**Problem**: Against `main` (`bce05f7e1d0915cfe48e05379f8047d4b36e2530`), the branch level majors reported earlier remain unresolved: `_AnalyzerAdapter.rank_candidates` (`pipeline.py:237-242`) still parses coverage JSON from `res.stdout_tail` (4000 char cap in `b2/runner.py:21, 283`); `TaskProposer._propose_type_b` (`b5/__init__.py:121-183`) still hardcodes TinyDB file paths, symbols, and prompt steering; `run_pipeline` (`pipeline.py:652, 654`) omits `repo_spec` when calling `gather_run_inputs` while `inputs.py:23-28, 180-182` checks `"replay"` substrings and `st_mtime`; nothing in `backend/src/` writes `diversity.json` for `api/app.py:263`; `frontend/` ESLint still fails with 13 errors (`HeroCarousel.tsx`: 6, `NewCarousel.tsx`: 2, `hooks/use-mobile.ts`: 1, `components/ui/{badge,button,sidebar,tabs}.tsx`: 4); and `verify_github_destination` HTTP/redirect checks (`api/jobs.py:53-81`), `_AnalyzerAdapter`, and Type A orchestrator paths lack tests.
**Why it matters**: These issues affect Type A coverage ingestion, cross repo task purity, `/diversity` completeness, and repo wide lint gates before merging `fix/track1-demo` into `main`.
**Suggested fix**: Address the open branch level majors listed in `docs/reviews/2026-12-02-fix-track1-demo.md` before merging to `main`.

## Minor
- Inline comments and `pyproject.toml` dependency validation edge cases (`profile.py:257, 297-341, 373-388`)
- Missing `httpx.HTTPError` handling on `/publish` access check (`publisher.py:109-114`, `github_routes.py:558-573`)
- Workflow symlink gap, ignored `image_tag`, and unguarded Step 7 direct caller path (`workflow.py:69-80, 391, 567`)
- Loopback URL bypass and swallowed blocking LLM errors in `investigator.py` (`investigator.py:76, 120-121`)
- Fetch error body stream reuse and empty loc formatting in `client.ts` (`client.ts:74-96`)
- Stale `ciChecks`, out of order repo selection, and hidden non baseline diagnostics in `IssuePrPage.tsx`
- Callback allowlist mismatch and unbounded `_PUBLISH_LOCKS`
- Remaining branch level minors and `DashboardLayout.tsx` label mismatch
- `AGENTS.md` file size targets, tracked build outputs, dirty artifacts, and spec drift

## Test coverage
- `cd backend && .venv/bin/pytest -q`: **167 passed, 10 warnings**
- `cd frontend && ./node_modules/.bin/tsc --noEmit -p tsconfig.app.json && ./node_modules/.bin/eslint src/features/task-factory/`: **passed**
