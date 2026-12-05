# SWYRITH — Evidence Report

> **By SWYRA** — *Intelligence, backed by proof.*

**Current Track 1 Harbor 0.25.x Submission (`pallets/click` @ `c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0`)**

---

## 0. Current Track 1 Submission (`pallets/click`, Harbor 0.25.x)

Five distinct Type B tasks targeting `pallets/click` are packaged in `samples/harbor_tasks/` with dashboard artifacts in `samples/runs/` and raw Harbor verifier evidence in `samples/evidence/harbor/`:

| Package | Target Symbol | Harbor NOP | Harbor Oracle | Raw Verifier Check |
|---|---|---|---|---|
| `click-h3-qualify-002-task-001` | `examples/aliases/aliases.py` (`Config.read_config`) | `0.0` (`err=0`) | `1.0` (`err=0`) | `verdict_verified(0/3)` → `(3/3)` |
| `click-h4-batch-004-task-001` | `src/click/globals.py` (`get_current_context`) | `0.0` (`err=0`) | `1.0` (`err=0`) | `verdict_verified(0/6)` → `(6/6)` |
| `click-h4-1796504874-62cf-task-001` | `src/click/decorators.py` (`pass_context`) | `0.0` (`err=0`) | `1.0` (`err=0`) | `verdict_verified(0/5)` → `(5/5)` |
| `click-h4-1796504874-62cf-task-002` | `src/click/decorators.py` (`pass_obj`) | `0.0` (`err=0`) | `1.0` (`err=0`) | `verdict_verified(0/6)` → `(6/6)` |
| `click-h4-1796508566-87a9-task-001` | `src/click/decorators.py` (`make_pass_decorator`) | `0.0` (`err=0`) | `1.0` (`err=0`) | `verdict_verified(0/10)` → `(10/10)` |

- **Passports**: `5/5` verified (`valid=True`, `missing_paths=[]`, `mismatches=[]`).
- **Provenance & Disclosures**: Core task ideas, specs, reference solutions, and hidden tests were generated autonomously with strict solver blindness (`WEAK`/`STRONG`/`SOLVER_A`/`SOLVER_B` never receive hidden tests or reference solutions; `TEST_WRITER` never receives reference solutions). Post-export Harbor packaging manually reclassified backward-compatibility tests from `fail_to_pass` to `pass_to_pass` (preserving all tests in `p2p_junit.xml`) and pruned the duplicate `Config.read_config` candidate (`click-h4-batch-001-task-001`).

---

## Historical TinyDB (`msiemens/tinydb`) Experiments (Archived)

> **Note:** The TinyDB sample runs below (`final-track1-*`) have been moved to the private local archive (`artifacts/archive/samples_runs/`) and are no longer part of `samples/runs/`. They are retained here strictly as historical benchmark records.

---

## 1. Organizer Requirements: Mandatory vs. Stretch Targets

| Category | Requirement | Status | Evidence |
|---|---|---|---|
| **Mandatory (Demo Minimum)** | At least 1 real accepted task (aim for both Type A & Type B) | **MET** | `final-track1-type-a-v9` (`2/2` accepted Type A), `final-track1-type-b-v2` (`1/1` accepted Type B) |
| **Mandatory** | Gate zoo + G1–G7 sequential validation with explicit Type A G2 skip | **MET** | `gates.json` in `final-track1-type-a-v9` & `final-track1-type-b-v2`; `pytest -q` |
| **Mandatory** | Adversarial witness & rejection / repair evidence | **MET** | Live `final-track1-type-a-v9/task-001` killed `2394b0c388799356`; fixture repair documented in Section 4 |
| **Mandatory** | Verified Task Passport (`factory verify-passport`) | **MET** | `valid: true, missing_paths: [], mismatches: [], unsupported_version: false` on all 6 sample passports |
| **Mandatory** | Zero-inference deterministic replay parity | **MET** | `final-track1-type-a-v9-replay` & `final-track1-type-b-v2-replay` (`provider_time_s: 0.0`, exact SHA-256 parity) |
| **Mandatory** | WEAK vs STRONG strict evaluation | **MET** | `Qwen/Qwen3-30B-A3B-Instruct-2507` vs `MiniMaxAI/MiniMax-M3.1-Flash` recorded in `eval.json` |
| **Mandatory** | Read-only FastAPI + React dashboard | **MET** | Verified on `127.0.0.1:5173` (0 console errors) and via `samples/runs/` without credentials/Docker |
| **Extension (Post-Track 1)** | Issue-to-Draft-PR workflow | **MET** | Draft PR `SGOD-pro/ctf-evaluation-lab#1` + CI run `47315999404` (`success`) |
| **Stretch Target (v2)** | 3 repos, 2 fresh runs + 1 replay each, 10+ accepted tasks/run | **DEFERRED** | Executed live on 1 pinned repo (`tinydb` @ `811910ccf6eeb84a76bf5fdd8ce36800737edf22`) |
| **Optional P1** | Counterfactual Task Twins & Skill Fingerprint | **DEFERRED** | Marked optional in `docs/PROJECT.MD` |

---

## 2. Historical Generation Attempt Audit

### A. Fixture Runs
| Run ID | Mode | Proposed | Accepted | Rejected | Errored | Blocked | Tokens | Wall (s) | Notes |
|---|---|---:|---:|---:|---:|---|---:|---:|---|
| `demo-type-b-001` | fixture / live | 2 | 2 | 0 | 0 | No | 4,800 | 0.045 | Local fixture run on disk |
| `demo-type-b-001-replay` | fixture / replay | 2 | 2 | 0 | 0 | No | 4,800 | 0.033 | Exact fixture replay on disk |

### B. Fresh Track 1 Live Generation Attempts (`tinydb` @ `811910ccf6eeb84a76bf5fdd8ce36800737edf22`)
| Run ID | Type | Proposed | Accepted | Rejected | Errored | Blocked | Tokens | Wall (s) | Failure / Outcome Reason |
|---|---|---:|---:|---:|---:|---|---:|---:|---|
| `final-track1-type-a` | A | 0 | 0 | 0 | 0 | No | 0 | 137.53 | Coverage `stdout_tail` truncated → 0 candidates |
| `final-track1-type-a-v2` | A | — | — | — | 1 | — | 0 | — | Aborted pre-summary: `NameError` in coverage error path |
| `final-track1-type-a-v3` | A | — | — | — | 1 | — | 0 | — | Aborted pre-summary: `RuntimeError` exposing `stdout_tail` truncation |
| `final-track1-type-a-v4` | A | 0 | 0 | 0 | 0 | No | 0 | 223.68 | Line `"1"` collapse caused 0 symbol matches |
| `final-track1-type-a-v5` | A | — | — | — | 1 | — | 0 | — | Aborted pre-summary: `COV_B64:` truncated at 4KB `stdout_tail` |
| `final-track1-type-a-v6` | A | — | — | — | 1 | — | 0 | — | Aborted pre-summary: `COV_B64:` exceeded 4KB `stdout_tail` |
| `final-track1-type-a-v7` | A | 1 | 0 | 1 | 0 | No | 36,192 | 818.52 | 1 proposed, rejected at gate |
| `final-track1-type-a-v8` | A | 2 | 1 | 1 | 0 | No | 91,577 | 1388.71 | `task-001` rejected (`G1_REFERENCE_FAILED`); `task-002` accepted (prior lossy `[:1]` coverage) |
| **`final-track1-type-a-v9`** | **A** | **2** | **2** | **0** | **0** | **No** | **161,725** | **1045.29** | **Lossless `T/S/F` coverage + 32KB `stdout_tail`; both accepted** |
| `final-track1-type-b` | B | 0 | 0 | 0 | 1 | Yes | 0 | 0.00 | `FactoryError: Repository license 'NONE'` (partial clone dir without `.git`) |
| **`final-track1-type-b-v2`** | **B** | **1** | **1** | **0** | **0** | **No** | **49,424** | **1003.65** | **Accepted (`G1`–`G7` pass)** |

- **Cumulative Fresh Track 1 Totals**:
  - Across the 7 runs with `summary.json`: `6` proposed, `4` accepted, `2` rejected, `1` errored/blocked (`4/6 = 66.7%` acceptance rate on proposed tasks).
  - Including the 4 pre-summary aborted Type A runs (`v2`, `v3`, `v5`, `v6`): `11` total fresh attempts, `5` errored/blocked, `6` proposed, `4` accepted, `2` rejected.
  - Note: `final-track1-type-a-v8/task-001` was **rejected** at `G1` (`G1_REFERENCE_FAILED`) and is not counted as accepted despite a diagnostic `passport.json` on disk.

### C. Replay Attempts
| Run ID | Source Run | Proposed | Accepted | Rejected | Errored | Blocked | Provider (s) | Wall (s) | Notes |
|---|---|---:|---:|---:|---:|---|---:|---:|---|
| `final-track1-type-a-v8-revalidated-2` | `final-track1-type-a-v8` | 2 | 0 | 0 | 1 | Yes | 0.00 | 168.19 | `ReplayMismatchError` at call `0` due to `v8` lossy coverage vs lossless coverage |
| **`final-track1-type-a-v9-replay`** | `final-track1-type-a-v9` | **2** | **2** | **0** | **0** | **No** | **0.00** | **378.48** | Exact SHA-256 parity across all 7 non-timing artifacts |
| **`final-track1-type-b-v2-replay`** | `final-track1-type-b-v2` | **1** | **1** | **0** | **0** | **No** | **0.00** | **722.04** | Exact SHA-256 parity across all 7 non-timing artifacts |

### D. Disclosed Missing Historical Evidence
- No Track 1 `factory run` artifacts exist on disk for the 2 additional repositories in the v2 stretch target.
- The earlier `judge-fixture` / `judge-fixture-replay` directories referenced in prior drafts are not present on disk under `artifacts/` (the fixture runs on disk are `demo-type-b-001` and `demo-type-b-001-replay`).

---

## 3. Live TinyDB Arena Witness & Rejection vs. Fixture Repair

- **Live TinyDB Rejection (`final-track1-type-a-v9/task-001`, `QueryInstance.__init__`)**:
  - `arena.json` recorded `outcomes: {"2394b0c388799356": "killed", "816715d245618d76": "invalid", "a188750888790c12": "invalid"}` with `repair_attempt: 0`.
  - In `artifacts/runs/final-track1-type-a-v9/llm.jsonl`, `arena_generator` (`deepseek-ai/DeepSeek-V4.1-Flash-1017`, call `2`) produced spec-violating alternatives (`incorrect_stores_hash_instead_of_hashval` storing `hash(hashval)` instead of `hashval`, and `incorrect_leaves_unhashable_hashval` leaving unhashable `hashval` assigned). `arena_witness` (`nvidia/Nemotron-3.5-Super-VL`, call `4`) produced a valid `R3` witness (`QueryInstance(test=lambda doc: True, hashval=(numpy.array([1, 2]),))`). The test suite killed `2394b0c388799356` directly without requiring repair (`repair_attempt: 0`).
  - In `final-track1-type-a-v9/task-002` and `final-track1-type-b-v2/task-001`, all 3 Arena alternatives were `invalid` (`repair_attempt: 0`).
- **Fixture-Based Test Repair (Unretained Earlier Report, Distinct from Live Runs)**:
  - No live TinyDB run triggered a bounded test repair (`repair_attempt: 0` across all live runs). An earlier fixture report (`judge-fixture/task-001`, requirement `R1` expired-coupon witness `[100.0, 0.1, True]`) recorded **6 of 6** qualified alternatives killed after bounded test repair, but `judge-fixture` artifacts are not retained in committed `artifacts/` or `samples/runs/` (the retained fixture run on disk is `demo-type-b-001`).

---

## 4. Type A Evaluation Failure Analysis (`WEAK` / `STRONG` vs. `G7`)

In `final-track1-type-a-v9`:
- `G7` (`SOLVER_B`, `deepseek-ai/DeepSeek-V4.1-Flash-1017`) **passed** on both `task-001` and `task-002`.
- Both `WEAK` (`Qwen/Qwen3-30B-A3B-Instruct-2507`) and `STRONG` (`MiniMaxAI/MiniMax-M3.1-Flash`) scored `resolved: false` on both tasks.
- **Observed root cause from `llm.jsonl` outputs**:
  - On `task-001` (`tinydb/queries.py`), both `WEAK` (call `8`) and `STRONG` (call `9`) replaced the entire `tinydb/queries.py` module with a minimal `QueryInstance`-only file (dropping `Query`, `where`, `QueryLike`, etc.). Additionally, `WEAK` assigned `self._hash = hashval` without calling `hash(hashval)` and omitted `is_cacheable()`, while `STRONG` stored `hash(hashval)` (an `int`) instead of `hashval` and renamed `is_cacheable` to `is_hashable`.
  - On `task-002` (`tinydb/utils.py`, reference `5,090` chars), `WEAK` (call `18`, `4,259` chars) rewrote `LRUCache` from scratch omitting sibling module helpers (`with_type`, `freeze`), and `STRONG` (call `19`, `1,604` chars) emitted a truncated module using `Generic[K, V]` without importing `Generic`.
- **Unknowns**: `eval.json` persists `resolved`, `status`, `tokens`, and `time_s`, but does not persist per-test pytest stdout/stderr failure tracebacks for `WEAK`/`STRONG` runs.

---

## 5. Per-Stage Timings & Time-Compressed Demo Plan

| Run ID | Ingest (s) | Analyze (s) | Propose (s) | Task 1 (s) | Task 2 (s) | Provider (s) | Sandbox (s) | Wall (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `final-track1-type-a-v9` | 66.97 | 22.05 | 0.00 | 586.77 | 369.49 | 658.93 | 384.32 | 1045.29 |
| `final-track1-type-a-v9-replay` | 60.04 | 23.65 | 0.00 | 156.78 | 138.00 | 0.00 | 376.30 | 378.48 |
| `final-track1-type-b-v2` | 207.67 | 53.75 | 15.40 | 726.84 | — | 308.01 | 664.04 | 1003.65 |
| `final-track1-type-b-v2-replay` | 209.59 | 115.21 | 0.00 | 397.24 | — | 0.00 | 694.93 | 722.04 |

- **3-Minute Time-Compressed Live Demo Plan**: Because live Type A/B generation takes ~17 minutes (`1003s`–`1045s`) due to Docker container setup and multi-role LLM inference, live judging uses:
  1. **Pre-recorded sample inspection (0:00–1:30)**: Launch dashboard backed by `samples/runs/` (`final-track1-type-a-v9`, `final-track1-type-b-v2`, and replays) to walk through `/dashboard/runs`, task spec, G1–G7 gates, Arena, Passport, WEAK/STRONG comparison, and `/dashboard/compare` replay parity.
  2. **Live integrity & regression proof (1:30–2:30)**: Run `factory verify-passport` on `samples/runs/` and `pytest tests/test_p5_docker.py -v` (16.74s).
  3. **Issue-to-PR extension (2:30–3:00)**: Show `/dashboard/issue-pr` and draft PR `SGOD-pro/ctf-evaluation-lab#1` + CI run `47315999404`.

---

## 6. Automated Tests, Docker & Browser Verification

- `cd backend && .venv/bin/pytest -q` → `239 passed, 5 skipped, 15 warnings` (Docker tests skipped when daemon socket unavailable).
- `cd backend && .venv/bin/pytest tests/test_pipeline_coverage.py -v` → `1 passed`.
- `cd backend && .venv/bin/pytest tests/test_p5_docker.py -v` (Docker daemon active) → `5 passed in 16.74s`.
- `cd frontend && npm run build` → `✓ built in 2.02s`.
- Browser acceptance on `127.0.0.1:5173` (Brave via Playwright MCP): `0` console errors across `/dashboard/runs`, `/dashboard/runs/final-track1-type-a-v9`, `/dashboard/runs/final-track1-type-a-v9/tasks/task-001`, `/dashboard/compare`, and `/dashboard/issue-pr`.
