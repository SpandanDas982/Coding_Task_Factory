# P5.1 Independent Verification, Git Synchronization, and P6 Readiness Report

- **Repository**: `SpandanDas982/Coding_Task_Factory` (`fix/track1-demo`)
- **Reviewed Implementation SHA**: `2f6d5330a6ed8e32cef04bb7586b50b457b5e506`
- **Previous P5 SHA**: `e7d22eb5f5a8572480f5db49075da46e30402199`
- **Last Verified Remote SHA (prior to push)**: `be0c7335e532975fe0d9854b5575e491dce001e6`
- **Target Repository**: `SGOD-pro/resume_ranker` (`fix/ctf-portable-baseline` at `2f374ed1edff79ac94c7630a8dd86e28ee61c185`)
- **Docker Images**: `ctf-repo-eval:a5c7f30f9070` (P5 Docker demonstrations), `ctf-repo-eval:3f40704a4c68` (Resume Ranker baseline)

---

## 1. Confirmed Findings & Fixed Regressions

1. **JUnit & FIFO Host Hang (`b2/runner.py:69-82`, `b2/junit.py:10-63`)**:
   - `_read_junit_safely` now checks `is_symlink()`, `lstat()` + `stat.S_ISREG()`, and opens with `O_RDONLY | O_NOFOLLOW` to prevent host FIFO hangs.
   - `parse_junit_xml` validates root tag (`testsuite`/`testsuites`), rejects unnamed testcases, enforces declared `tests`/`errors`/`failures` counts, and supports `strict=True` (enabled in `IsolatedSandboxRunner`) to reject duplicate testcase IDs.
2. **Docker Isolation & Env Hardening (`b2/runner.py:128-165`, `b2/policy.py:11-59`)**:
   - Added `--read-only`, bounded `--tmpfs=/workspace:rw,nosuid,nodev,size=512m`, `--tmpfs=/tmp:rw,nosuid,nodev,size=256m`, `--entrypoint=`, `--memory-swap={memory_mb}m`, pre-run `rm -f` of JUnit paths, and non-symlink directory checks on `/tmp/out`, `/out`, `/ctf-out`.
   - `qualify_policy` forbids `PYTEST_ADDOPTS`, `PYTHON*`, and `LD_*` overrides; `PYTEST_ADDOPTS=--junitxml=/ctf-out/junit.xml` is placed after `extra_flags`.
3. **Gate & Test-ID Integrity (`gates/base.py:80-199`, `gates/flakiness.py:47`, `gates/second_solution.py:57`)**:
   - Normalized test IDs in skip-tamper detection, prevented `[...]` stripping when `eid` is parameterized, rejected `exit_code == 0` with `failed`/`error` JUnit outcomes in `run_sandbox_tests`, `G3`, and `G7`, and prevented `is_collection_or_syntax_error` false positives on passing runs.
4. **Workflow, Override, & Durable State (`issue_pr/workflow.py`, `storage/store.py:39-43`, `api/github_routes.py:204-218`)**:
   - `pre_supplied` patches now reject `is_test_or_protected_path` and `acceptance_tests` collisions (`invalid_patch`).
   - `create_tested_commit` pins `refs/ctf/tested` and restores `repo_dir` to `base_sha` (`clean -fdx`) before Step 6/7 so new patch files cannot leak into `G1`/`G4`/`G7`.
   - `gate_results_override` forces `publish_eligible=False`; `sandbox_ops` (`op_count`), `llm_calls` (`call_count`), and `stage_timings_s` are persisted; `_write_json` and `EVIDENCE.md` writes use atomic `os.replace`; corrupt `issue_pr.json` returns HTTP 500 instead of 404.
5. **Commit Tree & Patch Hash Integrity (`issue_pr/publisher.py:24-112`)**:
   - `_verify_publish_integrity` fails closed on missing `.git`, missing `tested_patch_hash`, invalid 40-char SHAs, 2-parent merge commits (`git rev-list --parents -n 1`), non-regular modes (`120000` symlinks, `160000` gitlinks via `git diff --no-renames --raw -z`), and raw-byte framed `git cat-file -p` hash mismatches.

---

## 2. G1–G7 Applicability Matrix (Verified from Source)

| Gate | Implementation | Issue-to-PR Execution | Enforced Invariants |
|---|---|---|---|
| `G1` | `gates/fail_pass.py` | Step 7 (`GatePipeline`) | Stub fails behaviorally; reference passes with JUnit evidence |
| `G2` | `issue_pr/workflow.py` Step 6 | Step 6 (`after_suite`) | Zero new regressions vs `before_suite`, zero dropped passes |
| `G3` | `gates/flakiness.py` | Step 7 (`GatePipeline`) | Repeated clean runs exit 0 with zero failed/error JUnit outcomes |
| `G4` | `gates/shortcut.py` + `arena/` | Step 7 (`GatePipeline`) | Canned/targeted wrong alternatives killed in sandbox |
| `G5` | `gates/dedupe.py` | Step 7 (`GatePipeline`) | Deduplication against existing task specs |
| `G6` | `gates/spec_align.py` | Step 7 (`GatePipeline`) | Test assertions aligned with `TaskSpec` |
| `G7` | `gates/second_solution.py` | Step 7 (`GatePipeline`) | Blind `SOLVER_B` patch passes frozen acceptance tests |

---

## 3. Acceptance Check Results (Observed After Final Implementation Edit)

1. **Full Backend Suite** (`cd backend && .venv/bin/pytest -q`): **221 passed, 5 skipped** (Docker tests skipped in unprivileged sandbox), 12 warnings, `17.93s`.
2. **P3 Localization** (`cd backend && .venv/bin/pytest tests/test_localization.py -q`): **6 passed**, `0.31s`.
3. **P4 Orchestration** (`cd backend && .venv/bin/pytest tests/test_p4_orchestration.py -q`): **5 passed**, `1.52s`.
4. **P5 + P5.1 Adversarial Suites** (`cd backend && .venv/bin/pytest tests/test_p5_hardening.py tests/test_p5_1_regressions.py -q`): **34 passed**, 2 warnings, `2.86s`.
5. **Real Docker Sandbox Demonstrations** (`cd backend && .venv/bin/pytest tests/test_p5_docker.py -q`, `ctf-repo-eval:a5c7f30f9070`): **5 passed**, `18.11s`.
6. **Original Type A/B Task Factory Tests** (`cd backend && .venv/bin/pytest tests/gate_zoo/test_gate_zoo.py tests/test_regressions_track1.py tests/test_api_contract.py -q`): **42 passed**, 3 warnings, `1.02s`.
7. **Publication & Sandbox Security Regressions** (`cd backend && .venv/bin/pytest tests/test_issue_pr_workflow.py tests/test_repo_profile.py tests/test_b2.py -q`): **48 passed**, `12.98s`.
8. **Resume Ranker Baseline (`baseline_only=True` at `2f374ed1edff79ac94c7630a8dd86e28ee61c185`, `ctf-repo-eval:3f40704a4c68`, `timeout_s=300`)**: **209 passed, 0 failed, 0 skipped, 0 errors**, `140.928s`, `status=passed`, `publish_eligible=False`.

---

## 4. Remaining Limitations & P6 Readiness Verdict

- **Remaining Limitations**: Inside Docker, `cp -r /ctf-overlay/. /workspace/` runs as UID `65534:65534`, so frozen test files in `/workspace` are not kernel-immutable against malicious runtime writes from untrusted code during `({cmd})` (mitigated by static `pre_supplied`/`SOLVER_A` path blocking and `trusted_tests` separation, but not `:ro` per-file bind-mounts yet).
- **P6 Readiness**: **PASS** — all P5.1 blockers are resolved, all 221 unit/integration tests + 5 real Docker tests + 209/209 Resume Ranker baseline tests pass, and `fix/track1-demo` is synchronized with `origin`.
