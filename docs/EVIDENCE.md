# SWYRITH — Evidence Report

> **By SWYRA** — *Intelligence, backed by proof.*

**Final Verdict: HACKATHON_READY (Demo Minimum & Track 1 Core Met; Multi-Repo Stretch Target Deferred)**

This report supersedes the earlier fixture-only `HOLD` draft and records the verified live, replay, Docker, browser, and Issue-to-PR evidence on branch `fix/track1-demo`.

---

## 1. Organizer Requirements: Mandatory vs. Stretch Targets

Per `docs/PROJECT.MD` and `docs/PRD.MD`:

| Category | Requirement | Status | Evidence |
|---|---|---|---|
| **Mandatory (Demo Minimum)** | At least 1 real accepted task (aim for both Type A & Type B) | **MET** | `final-track1-type-a-v9` (2/2 accepted Type A), `final-track1-type-b-v2` (1/1 accepted Type B) |
| **Mandatory** | Gate zoo + G1–G7 sequential validation with explicit Type A G2 skip | **MET** | Verified in `gates.json` across `task-001`, `task-002` (Type A) and `task-001` (Type B); `pytest -q` |
| **Mandatory** | Adversarial witness & bounded repair / killing demonstration | **MET** | Fixture `judge-fixture/task-001` (6/6 killed after repair); live `final-track1-type-a-v9/task-001` killed `2394b0c388799356` |
| **Mandatory** | Verified Task Passport (`factory verify-passport`) | **MET** | `valid: true, missing_paths: [], mismatches: [], unsupported_version: false` on all accepted tasks |
| **Mandatory** | Zero-inference deterministic replay parity | **MET** | `final-track1-type-a-v9-replay` and `final-track1-type-b-v2-replay` (`provider_time_s: 0.0`, exact SHA-256 artifact parity) |
| **Mandatory** | WEAK vs STRONG strict evaluation | **MET** | `Qwen/Qwen3-30B-A3B-Instruct-2507` vs `MiniMaxAI/MiniMax-M3.1-Flash` recorded in `eval.json` |
| **Mandatory** | Read-only FastAPI + React dashboard & Issue-to-PR draft PR | **MET** | Browser verified on `127.0.0.1:5173` (0 console errors); draft PR `SGOD-pro/ctf-evaluation-lab#1` + CI run `47315999404` |
| **Stretch Target (v2)** | 3 repos, 2 fresh runs + 1 replay each, 10+ accepted tasks/run | **DEFERRED** | Executed live on 1 pinned repo (`tinydb` @ `811910ccf6eeb84a76bf5fdd8ce36800737edf22`); single-developer hackathon scope |
| **Optional P1** | Counterfactual Task Twins & Skill Fingerprint | **DEFERRED** | Marked optional in `docs/PROJECT.MD` after core P0 |

---

## 2. Live Runs, Revalidation & Replay (`tinydb` @ `811910ccf6eeb84a76bf5fdd8ce36800737edf22`)

Machine-readable summary: [docs/evidence-summary.json](docs/evidence-summary.json).

| Run ID | Type / Mode | Proposed | Accepted | Rejected | Errored | Blocked | Tokens | Provider Time (s) | Wall Time (s) |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|
| `final-track1-type-a-v8` | A / live (prior lossy cov) | 2 | 1 | 1 | 0 | No | 91,577 | 647.24 | 1388.71 |
| `final-track1-type-a-v8-revalidated-2` | A / replay (post-fix) | 2 | 0 | 0 | 1 | Yes | 0 | 0.00 | 168.19 |
| `final-track1-type-a-v9` | A / live (lossless cov) | 2 | 2 | 0 | 0 | No | 161,725 | 658.93 | 1045.29 |
| `final-track1-type-a-v9-replay` | A / replay | 2 | 2 | 0 | 0 | No | 161,725 | 0.00 | 378.48 |
| `final-track1-type-b-v2` | B / live | 1 | 1 | 0 | 0 | No | 49,424 | 308.01 | 1003.65 |
| `final-track1-type-b-v2-replay` | B / replay | 1 | 1 | 0 | 0 | No | 49,424 | 0.00 | 722.04 |

### Notes on Revalidation & Rejected Tasks
- `final-track1-type-a-v8/task-001` was **rejected** at `G1` (`G1_REFERENCE_FAILED`) and is not counted as accepted (even though a diagnostic `passport.json` exists on disk).
- `final-track1-type-a-v8-revalidated-2` failed at `ReplayMismatchError` (`task-001` request hash mismatch at index 0) because `v8` used lossy `[:1]` coverage truncation; `final-track1-type-a-v9` was executed as the bounded replacement using lossless `T/S/F` coverage encoding.
- Both `final-track1-type-a-v9-replay` and `final-track1-type-b-v2-replay` executed with `provider_time_s: 0.0`, `role_durations: {}`, and exact SHA-256 parity across `arena.json`, `gates.json`, `hidden_tests`, `reference_files`, `second_files`, `spec.md`, and `stub_files`.

---

## 3. Fixture & Arena Repair Evidence

- `judge-fixture` and `judge-fixture-replay`: `2 / 2` accepted, `0` rejected, `0` errored, exact replay parity.
- `judge-fixture/task-001`: Arena witness `[100.0, 0.1, True]` exposed a missing expiration check; after bounded test repair, **6 of 6** qualified alternatives were killed (`0` invalid, `0` unresolved).
- In live `final-track1-type-a-v9/task-001`, Arena killed `2394b0c388799356` (`2` invalid, `repair_attempt: 0`); in `final-track1-type-a-v9/task-002` and `final-track1-type-b-v2/task-001`, Arena generated 3 alternatives that were `invalid` (`repair_attempt: 0`).

---

## 4. Automated Test & Real Docker Verification

- **Unit & integration suite** (sandboxed, Docker tests skipped when daemon socket unavailable):
  - `cd backend && .venv/bin/pytest -q` → `239 passed, 5 skipped, 15 warnings`
- **Lossless coverage round-trip regression**:
  - `cd backend && .venv/bin/pytest tests/test_pipeline_coverage.py -v` → `1 passed`
- **Real Docker adversarial suite** (`BypassSandbox` / Docker daemon active):
  - `cd backend && .venv/bin/pytest tests/test_p5_docker.py -v` → `5 passed in 16.74s`

---

## 5. Browser Acceptance & Issue-to-PR Draft PR

- Verified live FastAPI (`127.0.0.1:8000` with `CTF_ARTIFACTS_DIR=../artifacts`) + React Vite (`127.0.0.1:5173`) in Brave (`/usr/bin/brave-browser`) via Playwright MCP:
  - `/dashboard/runs` (11 runs listed)
  - `/dashboard/runs/final-track1-type-a-v9` (accepted Type A tasks)
  - `/dashboard/runs/final-track1-type-a-v9/tasks/task-001` (specification, G1–G7 gates, Arena, Passport, WEAK/STRONG eval)
  - `/dashboard/compare` (replay comparison)
  - `/dashboard/issue-pr` (signed in as `@SGOD-pro`, 69 eligible repositories)
  - Console errors: `0`
- Authorized draft PR (not merged): https://github.com/SGOD-pro/ctf-evaluation-lab/pull/1 (`96130d23a29537a97a1748268990f998d8ff55f7`)
- Authenticated GitHub Actions CI run: https://github.com/SGOD-pro/ctf-evaluation-lab/actions/runs/47315999404 (`success`)
