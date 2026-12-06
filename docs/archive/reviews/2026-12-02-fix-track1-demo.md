# Review, fix/track1-demo, 2026-12-02

**Reviewed by**: Senior Reviewer subagent (author model unspecified)
**Scope**: 164 files, branch (`fix/track1-demo` vs `main`, merge base `bce05f7e1d0915cfe48e05379f8047d4b36e2530`, HEAD `caf9152`; includes 9 working-tree modified `artifacts/` files)
**Verdict**: Changes requested

## Summary
This branch implements the end-to-end Coding Task Factory pipeline, CLI (`demo`, `batch`, `reproduce`, `report`), pinned three-repo evaluation configs, FastAPI dashboard/submission API, and the React UI under `frontend/`. Commit `caf9152` resolved the prior merge blocker and two major security issues: `reproduce` now rejects invalid SHAs and skips policy-formatted `runtime_identity` strings (`net=1:...`), `dashboard.html` now builds `gateRows` and `evalRows` via DOM APIs with `.textContent`, and `FailPassGate._extract_safe_exception_summary` now uses an exception-class allowlist that excludes pytest assertion diffs and `AssertionError` lines. Five Major issues remain before merge: Type A coverage JSON truncation at the 4000-char `stdout_tail` cap, TinyDB hardcoding in `TaskProposer` and prompts, cross-repository `inputs.py` leakage and `st_mtime` ordering, missing `diversity.json` recording and multi-task `"no_candidates"` mislabeling, and untested ConTree/SSRF/`_AnalyzerAdapter`/Type A paths.

## Major

### 🟠 Type A coverage JSON truncated at 4000-char `stdout_tail` cap, `backend/src/factory/pipeline.py:237-242`
**Problem**: `_AnalyzerAdapter.rank_candidates` prints line-level `--cov-context=test` JSON to stdout and reads `res.stdout_tail` (lines 238–241), which `IsolatedSandboxRunner.run` (`backend/src/factory/b2/runner.py:21, 283`) slices to the last 4000 characters.
**Why it matters**: On real repositories (`itsdangerous`, `tinydb`, `more-itertools`), coverage JSON with test contexts exceeds 4000 characters, chopping off the opening `{`. `json_line` then resolves to `""` and `cov_map` becomes `{}`, causing `CodeAnalyzer.rank_candidates(..., task_type="A")` (`backend/src/factory/b4/analyzer.py:208-211`) to drop every symbol and emit zero Type A tasks.
**Suggested fix**: Retrieve coverage JSON via a dedicated sandbox output file (like `junit.xml` in `/ctf-out/`) or bounded per-file extraction instead of reading `stdout_tail[-4000:]`.

### 🟠 Repo-specific TinyDB hardcoding remains in proposer and prompts, `backend/src/factory/b5/__init__.py:121-183`
**Problem**: `TaskProposer._propose_type_b` hardcodes `tinydb/storages.py`, `tinydb/queries.py`, `MemoryStorage`, `JSONStorage`, and `QueryInstance` into `prio_candidates` and switches the system prompt to TinyDB-specific guidance (`"focusing on storage semantics in tinydb/storages.py"`, `"Do not propose table naming tasks"`). Additionally, `backend/src/factory/pipeline.py:393-395` injects TinyDB's `table_class(self.storage, name, **kwargs)` convention whenever any interface symbol contains `"table"`, and `pipeline.py:447-449` injects TinyDB `MemoryStorage`/`tables()` hints into `TEST_WRITER` for all repositories.
**Why it matters**: Generic repositories with `"table"` symbols receive false TinyDB constructor instructions, `TEST_WRITER` prompts across unrelated repos (`itsdangerous`, `more-itertools`) are polluted with TinyDB hints, and `tinydb` evaluation results are biased by hand-tuned task steering.
**Suggested fix**: Remove all repository-specific file paths, symbol allowlists, and TinyDB prompt hints from `b5/__init__.py` and `pipeline.py`.

### 🟠 G5/proposer history leaks across repositories and uses `st_mtime`, `backend/src/factory/inputs.py:44-109`
**Problem**: `gather_run_inputs` accepts `repo_spec: RepoSpec | None = None` without reading it (and `backend/src/factory/pipeline.py:658, 660` never passes it), scanning `artifacts_dir.glob("**/task.json")` across every run regardless of repository; `_ProposerAdapter.propose` (`pipeline.py:263-272`) also falls back to scanning all `task.json` files without repo/acceptance filtering. Furthermore, `_is_replay_copy` (`inputs.py:23-28`) checks `"replay" in run_id.lower()` instead of `manifest.json` (`mode`/`source_run_id`), and `_recover_legacy_inputs` (`inputs.py:154-175`) orders runs by filesystem `st_mtime`.
**Why it matters**: In multi-repo artifact directories (such as `factory batch` across 3 repos or alongside `demo-type-b-001`), unrelated repositories' titles and specs contaminate `TaskProposer` and `DedupeGate`, violating `API.md:177` ("restricted to eligible accepted tasks for the same pinned source"), while `st_mtime` makes legacy recovery non-deterministic across copies/checkouts.
**Suggested fix**: Filter `gather_run_inputs` and `_ProposerAdapter` by matching `manifest.json` `repo_sha` (and normalized `repo_url`), ignore replays using `manifest.json` metadata rather than run ID substrings, and pass `repo_url`/`repo_sha` from `run_pipeline`.

### 🟠 Diversity endpoint lacks pipeline recording and mislabels multi-task seed runs, `backend/src/factory/api/app.py:255-295`
**Problem**: No backend module (`DedupeGate`, `_GatesAdapter`, `Orchestrator`, or `FileStore`) writes `diversity.json`, so `GET /runs/{run_id}/diversity` can never return `evidence_status="recorded"` for any real run. In addition, lines 270–288 return `evidence_status="no_candidates"` for the entire run if *any* task recorded `"No existing specs to compare against"` in `G5.detail` — even when subsequent tasks in the same run (such as `task-002` in `demo-type-b-001`) did compare against `task-001`.
**Why it matters**: Multi-task initial runs hide real G5 comparisons behind `"no_candidates"`, and structured diversity reporting described in `API.md` and `DiversityPage.tsx` does not work end-to-end.
**Suggested fix**: Record structured `DiversityComparison` entries from `DedupeGate` / `_GatesAdapter` and persist `diversity.json` per run, and in `get_diversity` report `"no_candidates"` only when *all* G5-evaluated tasks in the run had empty comparison sets.

### 🟠 New branching, error-handling, and SSRF security paths lack test coverage, `backend/src/factory/b2/contree.py:147-153`
**Problem**: `TESTS = configured`, yet several newly added branching, error-handling, and security-relevant paths remain untested: `ConTreeSandboxBackend.execute` and its `follow_events=False` polling fallback (`b2/contree.py:147-153`), `verify_github_destination` HTTP/redirect scope checks (`api/jobs.py:53-81` — `test_review_fixes.py:136-140` only checks the pre-request `gitlab.com` URL check while all API tests monkeypatch `verify_github_destination`), `_AnalyzerAdapter.rank_candidates` coverage parsing/truncation (`pipeline.py:225-243`), `Orchestrator` + `_GatesAdapter` Type A G2-skip / `DedupeGate` integration, and `_extract_safe_exception_summary` against the non-`assert` pytest diff lines fixed in `caf9152` (`test_review_fixes.py:66-80` was not updated with `At index 1 diff:`, `Right contains ...`, or `{...} != {...}` cases).
**Why it matters**: Missing tests leave SSRF redirect validation, ConTree's live polling fallback, Type A coverage ingestion, and the new exception-allowlist edge cases unverified against regressions.
**Suggested fix**: Add unit tests using a mocked `ContreeClient` (exercising the `"Events not yet available"` fallback), mocked `urllib` responses/redirects for `verify_github_destination`, mocked `_AnalyzerAdapter` tests on non-`src/` repos and large coverage JSON, an E2E Type A orchestrator test, and non-`assert` diff assertions in `test_extract_safe_exception_summary_strips_pytest_assertion_diffs`.

## Minor

### 🟡 Hidden test node IDs exposed in `PublicGateResult.detail`, `backend/src/factory/gates/fail_pass.py:137-138`
**Problem**: While `caf9152` secured `_extract_safe_exception_summary` with an allowlist and `orchestrator.py:97` strips `Failing tests: [...]` before `SOLVER_A` retries, `FailPassGate` (`fail_pass.py:137-138`) still appends `Failing tests: {sorted(failed)}.` to `GateResult.detail`, which `backend/src/factory/api/app.py:202` exposes verbatim in `PublicGateResult.detail`.
**Why it matters**: Hidden grading test paths and function names are exposed on `GET /runs/{run_id}/tasks/{task_id}` (`API.md:175`).
**Suggested fix**: Omit or strip `Failing tests: [...]` from `PublicGateResult.detail` in `api/app.py` (or keep failing test IDs out of `GateResult.detail`).

### 🟡 Embedding role mismatch and silent threshold override in G5, `backend/src/factory/gates/dedupe.py:92-95`
**Problem**: `DedupeGate.run` requests `role="dedupe_embed"`, whereas `pipeline.py:88` maps `MODEL_EMBED` under `"EMBED"`. Because `DedupeGate` only re-raises `(BudgetExhaustedError, ReplayMismatchError, SecurityPolicyError, SandboxInfraError)` and swallows `FactoryError`, live runs always fail role lookup and fall back to TF-IDF without using configured embeddings. Line 121 also silently lowers `self._threshold` (`0.85` per `0001-gates-and-arena.md`) to `min(self._threshold, 0.60)` when `symbol_overlap` is True (including at lines 118–119 when both symbol sets are empty).
**Why it matters**: Configured embedding models are never invoked during live runs, and empty symbol sets silently lower the duplicate threshold to `0.60`.
**Suggested fix**: Align the role name to `"EMBED"` (or map `"dedupe_embed"` in `build_factory_config`), do not treat two empty symbol sets as overlapping, and honor the configured threshold.

### 🟡 Stale `solver_feedback` and incomplete summaries in Orchestrator, `backend/src/factory/b10/orchestrator.py:439-465`
**Problem**: `solver_feedback` is never reset to `None` in the `"candidate"` or `"idea"` retry branches, and pre-loop `except FactoryError` (lines 189–201) omits `role_tokens`, `role_durations`, `provider_time_s`, and `sandbox_duration_s`, while the in-loop error bundle (lines 479–491) omits `second_patch=second_patch`.
**Why it matters**: A retried candidate/idea inherits stale G1 diagnostics from a discarded task (and shifts replay prompt hashes), while early blocked summaries drop timing and role token metrics.
**Suggested fix**: Reset `solver_feedback = None` in the `"candidate"` and `"idea"` retry branches, populate full counters/timings in the pre-loop summary, and pass `second_patch=second_patch` in the in-loop error bundle.

### 🟡 Job completion status, idempotency validation, and PID reconciliation gaps, `backend/src/factory/api/jobs.py:230`
**Problem**: `RunJobManager._run_worker` marks `job.status = "completed"` whenever `accepted > 0` or `errored == 0` even if `summary.blocked` is `True`. `_find_duplicate_job` (lines 147–148) matches `idempotency_key` without verifying `repo_url`/`repo_sha`/`task_type`/`tasks`, and `load_and_reconcile_job` (lines 112–119) skips reconciling orphaned jobs if `job.worker_pid == os.getpid()`.
**Why it matters**: Blocked runs appear as `"completed"`, reused idempotency keys can return a mismatched repository's run, and same-PID manager recreations (e.g., container PID 1 restarts) leave orphaned jobs stuck in `"running"`.
**Suggested fix**: Set `job.status = "failed"` when `summary.blocked` is `True`, validate parameter equality on duplicate `idempotency_key` (returning `400`/`409` on mismatch), and reconcile any `queued`/`running` job absent from `self._active_runs` if `worker_pid == os.getpid()` or the PID is dead.

### 🟡 Unnormalized skip tamper check and unconditional `[...]` stripping, `backend/src/factory/gates/base.py:174`
**Problem**: `run_sandbox_tests` normalizes path separators/`.py` in the missing-test check (lines 140–156) but compares raw `k == eid or k.split("[", 1)[0] == eid` in the skipped-test loop at line 174. Line 155, `gates/fail_pass.py:46`, and `b12/__init__.py:142` also strip `[...]` from `eid` unconditionally.
**Why it matters**: Skipped tests whose `expected_id` uses `tests/test_x.py::test_fn` bypass skip detection against JUnit's `tests.test_x::test_fn` keys, and `test_x[a]` can satisfy an expected `test_x[b]`.
**Suggested fix**: Extract a shared `normalize_test_id` helper and strip `[...]` on actual IDs only when the expected ID itself is unparameterized.

### 🟡 Report generator drifts on replay parity, corrupt JSON, and Type A skips, `backend/src/factory/report.py:138-139`
**Problem**: `_replay_parity_lines` ignores `diff.details["replay_parity"]` and can report `"matched"` when both runs blocked with zero tasks or when a replay blocked with identical task hashes. `_collect_runs` (lines 60–61, 74–80) calls `model_validate` outside `try/except`, and line 250 counts `verdict == "skip"` (`G2_SKIP_TYPE_A`) under `"Rejection reasons and errors"`.
**Why it matters**: `factory report` can misstate replay parity, abort on one corrupt JSON file, or report Type A skips as rejections.
**Suggested fix**: Read `d.get("replay_parity", "unavailable")` directly, wrap per-file `model_validate` calls in `try/except`, and filter rejection counts to `g.verdict in ("fail", "error")`.

### 🟡 Batch execution does not verify replay diff parity, `backend/src/factory/batch.py:179-203`
**Problem**: `execute_batch` marks replay subruns `"completed"` based only on `summary.blocked` and `summary.errored == 0` without calling `FileStore.diff_runs(sub.source_run_id, sub.run_id)`.
**Why it matters**: A batch run can report zero failures even if a replay subrun diverged in task content hashes.
**Suggested fix**: Run `FileStore(Path(sub.artifacts_dir)).diff_runs(sub.source_run_id, sub.run_id)` after completed replay subruns and mark `"failed"` if `replay_parity != "matched"`.

### 🟡 Default `test_cmd` uses `PYTHONPATH=src` and `reproduce` skips URL/test-ID checks, `backend/src/factory/cli.py:98, 198`
**Problem**: `cli.py:98, 198`, `reproduce.py:103`, `pipeline.py:628`, and `batch.py:114` default `test_cmd` to `PYTHONPATH=src ...` (while `api/jobs.py:26` uses `PYTHONPATH=src:.`), failing on root-package repos (`tinydb`, `more-itertools`) when `--config`/`--test-cmd` is omitted. In `reproduce.py`, `_default_runner_and_image` does not validate `eff_url` (`https://github.com/` check) before `git clone` (line 73, 83), treats `"py312-fixture"` as an image tag (line 94), uses `or` across `CTF_RUNNER_BACKEND`/`SANDBOX_PROVIDER` (lines 86–88) while falling back to `CONTREE_IMAGE` even for Docker (line 95), and `_summarize_sandbox_result` (`reproduce.py:24-30`) only checks `passed > 0` while `base_files` includes all original repo tests (line 85).
**Why it matters**: Ad-hoc CLI invocations fail imports on root-layout repos, unvalidated URLs in `job.json`/`--repo-url` reach `git clone`, Docker reproductions can receive a ConTree UUID image, and `reproduce_task` can mark a Type B task passed via existing repo tests even if the task's own tests were skipped.
**Suggested fix**: Standardize default `test_cmd` on `PYTHONPATH=src:.`, validate `eff_url` in `reproduce.py`, gate `CONTREE_IMAGE` fallback on ConTree selection and exclude `"py312-fixture"`, and verify `bundle.tests.test_ids` ran without skips in `reproduce_task`.

### 🟡 React UI provenance heuristic, polling cleanup, navigation reset, and G1/G2 labels, `frontend/src/features/task-factory/pages/RunDetailPage.tsx:75-115`
**Problem**: `RunsPage.tsx:415` and `RunDetailPage.tsx:115` infer `'replay'` from `runId.includes('replay')` when `manifest.mode` is null (violating `API.md:173`); `RunsPage.tsx:154` counts unblocked 0-proposal/errored runs as `"passed pipeline"`; `RunDetailPage.tsx:75-90` creates per-tick `AbortController`s inside `setInterval` that are never aborted on unmount/param change and lack an `ignore` guard; `RunDetailPage`, `TaskDetailPage`, `CompareRunsPage`, and `DiversityPage` do not reset `error` when route parameters change; `RunDetailPage.tsx:318-327` omits `unknown` from the status filter; `TaskDetailPage.tsx:22-23` labels G2 `'Reference patch pass'` instead of regression check; and `router.tsx:17` compares `to !== window.location.pathname` rather than `pathname + search` (breaking navigation from `/dashboard/compare?runA=x` to `/dashboard/compare`).
**Why it matters**: Legacy runs are mislabeled as replays, in-flight polling/navigation leaves stale state or errors on screen, and G1/G2 labels mislead operators.
**Suggested fix**: Display `manifest?.mode ?? 'unknown'` without ID heuristics, abort and guard polling requests on cleanup, reset `error`/`isLoading` when route parameters change, add `unknown` to the status filter, align `GATE_NAMES` with `FailPassGate` / `RegressionGate`, and compare `window.location.pathname + window.location.search` in `router.tsx`.

### 🟡 Frontend ESLint fails with 13 errors, `frontend/src/components/HeroCarousel.tsx:421`
**Problem**: Running `cd frontend && pnpm run lint` fails with 13 ESLint errors across newly added frontend files (`HeroCarousel.tsx`: 6, `NewCarousel.tsx`: 2, `hooks/use-mobile.ts`: 1, `components/ui/{badge,button,sidebar,tabs}.tsx`: 4), though `src/App.tsx` and `src/features/task-factory/` pass cleanly.
**Why it matters**: `AGENTS.md` requires lint checks to pass, and CI lint gates will fail on `frontend/`.
**Suggested fix**: Resolve the hook/ref/export lint violations or scope ESLint rules appropriately so `pnpm run lint` passes.

### 🟡 Vite dev server binds off-loopback by default, `frontend/vite.config.ts:23-24`
**Problem**: `vite.config.ts` sets `host: true` and `allowedHosts: ['.trycloudflare.com', ""]`, exposing the dev server beyond loopback and contradicting `docs/SECURITY.md:3` ("The Vite dev server defaults to loopback as well").
**Why it matters**: Running `pnpm run dev` exposes local API proxy access (`POST /api/runs`) on non-loopback interfaces.
**Suggested fix**: Default `host` to `'127.0.0.1'` and drop wildcard `allowedHosts` unless explicitly opted in via environment variable.

### 🟡 Repo hygiene, file sizes, duplication, and spec drift, `backend/src/coding_task_factory.egg-info/PKG-INFO`
**Problem**: Six generated setuptools files under `backend/src/coding_task_factory.egg-info/` are committed to git. Several modified source files exceed the `AGENTS.md` `<=300`-line target (`pipeline.py`: 715, `orchestrator.py`: 509, `b1/client.py`: 381, `demo.py`: 336, React pages: 367–510), `inputs.py:77-103` duplicates lines `179-205`, `api/app.py:120, 146, 175` lets corrupt `summary.json`/`task.json` raise unhandled 500s instead of controlled error responses (`API.md:189`), and `docs/specs/0003-read-only-api.md` (still documenting `?include_hidden=true` and 5 read-only endpoints) and `API.md:10` have drifted from `api/app.py` and `RunsPage.tsx`.
**Why it matters**: Committed build outputs add diff noise, oversized modules hinder maintainability, and stale specs mislead contributors.
**Suggested fix**: Remove `coding_task_factory.egg-info/` from git and ignore `*.egg-info/` in `.gitignore`, deduplicate `inputs.py`, split oversized files by responsibility, handle corrupt run/task JSON cleanly in `api/app.py`, and update `0003-read-only-api.md` and `API.md`.

## Nits
- ⚪ `backend/src/factory/storage/store.py:200-201` and `backend/src/factory/gates/base.py:33`, `Any` is used in type annotations without importing `Any` (masked at runtime by `from __future__ import annotations`).
- ⚪ `backend/src/factory/api/dashboard.html:299`, `runMetrics` still builds its grid via `.innerHTML` interpolation (currently safe because `RunSummary` validates those counts as `int`, though `document.createElement` would make the entire file `.innerHTML`-template-free).
- ⚪ `backend/src/factory/demo.py:245-268`, `_DemoLLM.complete` bypasses `super().complete` in live mode and omits `self._role_tokens` accounting, leaving `role_tokens` empty in `artifacts/demo-type-b-001/summary.json` while populated in replay.
- ⚪ `backend/src/factory/cli.py:41-71`, `load_config_file` silently ignores non-colon lines (such as YAML lists) and does not strip inline `#` comments.
- ⚪ `backend/src/factory/storage/store.py:188-189`, `diff_runs` trusts cached `tb_a.content_hash` when non-empty instead of always recomputing `hash_task_content`.
- ⚪ `frontend/src/features/task-factory/pages/DiversityPage.tsx:240`, `< 0.80 Cap` badge text is hardcoded despite `DedupeGate` defaulting to `0.85` (or `0.60` on overlap).
- ⚪ `frontend/src/features/task-factory/components/DashboardLayout.tsx:44, 154`, `contains('dark') || true` makes the `contains('dark')` check dead code, and the sidebar footer still displays `"Mode: Read Only"` despite the New Run submission form.
- ⚪ `backend/tests/test_report.py:70-90`, `backend/tests/test_reproduce.py:53-72`, `backend/tests/test_retry_feedback.py:61-111`, and `backend/tests/test_review_fixes.py:32-40`, fixture constructors pass unknown kwargs (`candidate_id`, `task_id`, `task_type`, `expected_node_ids`, `details`) silently ignored by Pydantic, leaving `test_ids` empty in those tests.

## Strengths
- **Resolved blockers & security fixes (`caf9152` + `40942d2`)**: `reproduce.py` now validates 7–40 hex SHAs and ignores `net=1:...` policy strings when selecting container images, `dashboard.html` builds `gateRows` and `evalRows` cleanly via `.textContent`, `fail_pass.py` uses a strict `_SAFE_EXC_LINE_RE` allowlist that blocks pytest assertion diffs and `AssertionError`s, and `api/app.py` + `jobs.py` enforce disabled-by-default submission, constant-time bearer auth, 429 single-active-run limits, and strict redaction of `tests`, `reference_patch`, and `second_patch`.
- **Replay verification & blocking error propagation**: `NebiusLLMClient.assert_fully_consumed` (`b1/client.py:94-101`), `FileStore.diff_runs` (`storage/store.py:166-252`), lazy `SOLVER_B` execution inside `SecondSolutionGate`, and re-raising `BudgetExhaustedError`/`ReplayMismatchError`/`SecurityPolicyError`/`SandboxInfraError` in `G5`/`G7` protect replay integrity and fail-closed budget enforcement.
- **Targeted regression suite**: `backend/tests/` covers API contracts/security, Type A outcome classification, `reproduce` SHA/policy-image rejection, Docker JUnit `/tmp/out/junit.xml` bridging, batch planning/collisions, E2E Arena repair + replay parity, and G1 retry feedback sanitization, with all 131 backend tests passing and `frontend` building cleanly.

## Test coverage
- **Observed test runs**: `cd backend && .venv/bin/pytest -q` passed **131 passed, 10 warnings** (`PytestCollectionWarning` on `TestSuite`) in 1.87s. `cd frontend && pnpm run build` (`tsc -b && vite build`) **passed** in 2.75s. `cd frontend && pnpm run lint` (`eslint .`) **failed with 13 ESLint errors** (`npx eslint src/App.tsx src/features/task-factory/` exited 0).
- **Untested new logic**: `ConTreeSandboxBackend.execute` and its `follow_events=False` fallback (`b2/contree.py:147-153`), `verify_github_destination` HTTP/redirect validation (`api/jobs.py:53-81`), `_AnalyzerAdapter.rank_candidates` coverage parsing (`pipeline.py:225-243`), `_extract_safe_exception_summary` on non-`assert` pytest diff lines (`test_review_fixes.py:66-80`), `reproduce._default_runner_and_image` cloning via `SubprocessGitClient` (`reproduce.py:80-83`), and E2E Type A orchestrator execution remain uncovered by tests.
