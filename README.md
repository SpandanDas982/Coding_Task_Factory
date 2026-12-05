# SWYRITH

**By SWYRA | Intelligence, backed by proof.**

SWYRITH is an evidence-driven platform for generating and evaluating AI coding tasks from real Python repositories. It turns source code into executable challenges, checks whether their tests actually distinguish correct from incorrect solutions, and records the evidence needed to reproduce the evaluation.

Built for Hackathon Track 1. The current release is a working prototype, not a production-ready service.

## Results at a glance

- **Final fresh Track 1 runs (`tinydb` @ `811910c`)**: `3 / 3` accepted (`2` Type A, `1` Type B), `211,149` tokens, `34m 09s` combined wall time.
- **Zero-inference deterministic replay**: `0.0s` provider time and exact SHA-256 parity across all 7 non-timing artifacts on both Type A and Type B replays.
- **Task Passport integrity**: `6 / 6` packaged sample passports verified (`valid: true, missing_paths: [], mismatches: []`).
- **Cumulative fresh Track 1 audit**: `6` proposed, `4` accepted (`66.7%` of proposed), `2` rejected, `5` errored/blocked across all 11 historical fresh attempts (including early coverage-fix iterations).
- **Automated checks**: `239 passed, 5 skipped` in `pytest -q` (Docker tests skipped in sandbox); `5 passed` in `pytest tests/test_p5_docker.py -v` with Docker; `npm run build` passed.

![SWYRITH Runs Dashboard](docs/assets/dashboard-runs.png)

## The problem

AI-generated coding benchmarks can look convincing while measuring the wrong things:

- A generated test suite may accept an incorrect solution or miss an important edge case.
- A task specification may be ambiguous or inconsistent with its hidden tests.
- Static benchmarks may become familiar to models, reducing their usefulness for evaluation.
- A model's reported success may be difficult to reproduce without the original repository revision, environment and test artifacts.

Generating more tasks alone does not solve these problems. The tasks must be evaluated before they become evaluation data.

## What SWYRITH does

SWYRITH treats every generated task as an unverified candidate until it passes the applicable validation gates.

| Capability | Purpose |
| --- | --- |
| Type A: Restore | Remove existing functionality from a covered function and ask a model to reconstruct it. The original implementation is the reference. |
| Type B: Feature | Generate a bounded new feature, a specification, a stub, hidden tests and independent implementations. |
| Seven validation gates | Reject candidates with invalid tests, regressions, unstable behavior, shortcuts, duplicates or other detected quality issues. |
| Adversarial Task Arena | Challenge tests with intentionally incorrect solutions and use concrete counterexamples to guide bounded test repair. |
| Task Passport | Record the source revision, runtime identity, artifact hashes and validation evidence. |
| Record and replay | Reuse recorded model responses to reproduce task artifacts without new inference calls. |
| Model evaluation | Compare separate model attempts against the same validated task and hidden tests. |
| Issue to Draft PR | Convert a bug report into acceptance criteria, reproduce the failure, verify a candidate patch and support authorized draft PR publication. |

## How it works

```mermaid
flowchart TD
    A[Repository and pinned commit] --> B[Ingest and check baseline]
    B --> C[AST and test coverage analysis]
    C --> D{Task type}
    D -->|A: Restore| E[Stub existing functionality]
    D -->|B: Feature| F[Specify new behavior]
    E --> G[Frozen specification and hidden tests]
    F --> G
    G --> H[Reference implementation]
    H --> I[Isolated sandbox and G1-G7]
    I --> J{Validation result}
    J -->|Repairable| K[Bounded repair or retry]
    K --> I
    J -->|Rejected| L[Record failure evidence]
    J -->|Accepted| M[Task Passport]
    M --> N[Blind model evaluation]
    N --> O[Artifacts and dashboard]
    O --> P[Replay and hash comparison]
```

The Adversarial Task Arena extends gate G4. Model calls, retries, sandbox operations and execution time are bounded by the run configuration. Generated code is evaluated in the configured sandbox rather than directly on the host.

### Validation gates

| Gate | What is checked |
| --- | --- |
| G1 | The stub fails behavioral tests and the reference passes the expected tests. |
| G2 | Existing repository tests pass for Type B. Explicitly skipped for Type A. |
| G3 | Repeated clean executions detect unstable test results. |
| G4 | Tests reject qualified wrong solutions and shortcut implementations. |
| G5 | Duplicate or highly similar tasks are detected. |
| G6 | A judge checks alignment between the specification and tests. |
| G7 | An independently generated second solution passes the expected tests. |

These are practical quality checks, not a formal proof of correctness. Invalid adversarial alternatives and skipped gates are reported separately from successful checks.

### Example: exposing a weak test suite

A task requires expired coupons to raise an error. An incorrect implementation accepts expired coupons, but the initial tests do not catch it.

SWYRITH's Arena identifies a requirement-linked counterexample, repairs the test suite within its retry budget and reruns validation. An earlier fixture report (`judge-fixture`, not retained in committed artifacts) recorded 6 of 6 qualified wrong alternatives rejected after repair; in the committed live TinyDB runs (`final-track1-type-a-v9/task-001`), the Arena killed 1 qualified wrong implementation (`2394b0c388799356`) directly without needing repair (`repair_attempt: 0`).

## Measured results

The final recorded Track 1 runs used [TinyDB](https://github.com/msiemens/tinydb), pinned to commit `811910ccf6eeb84a76bf5fdd8ce36800737edf22`.

| Run | Proposed | Accepted | Tokens | Wall time |
| --- | ---: | ---: | ---: | ---: |
| Type A: `final-track1-type-a-v9` | 2 | 2 | 161,725 | 17m 25s |
| Type B: `final-track1-type-b-v2` | 1 | 1 | 49,424 | 16m 44s |
| **Final fresh runs combined** | **3** | **3** | **211,149** | **34m 09s** |

The combined figures exclude earlier failed/superseded runs and replay executions. They are a small demonstration, not an estimate of acceptance rates on arbitrary repositories.

- Both final runs were replayed with zero recorded provider inference time and matching SHA-256 hashes for the reported non-timing artifacts. Replay token totals describe the recorded responses, not fresh inference usage.
- The accepted tasks and their replays passed Task Passport verification, as reported in the release evidence.
- The live Type A tasks were not solved by either evaluation model. On the live Type B task, MiniMax M3.1 Flash solved the task while Qwen3-30B-A3B-Instruct-2507 did not. This is a task-level observation, not a general model ranking.
- The recorded backend suite reports 239 passed, 5 skipped and 15 warnings. The five Docker-dependent tests were separately executed with a Docker daemon and passed.
- The Issue-to-PR evaluation produced a draft PR for duplicate-order handling, with a successful associated CI run. Full automated CI evidence ingestion and publisher provenance are not established by that result alone.

See [the evidence report](docs/EVIDENCE.md) and [machine-readable summary](docs/evidence-summary.json) for run IDs, hashes, prior failures and test details. The underlying live artifacts and journals must be retained separately to audit those summaries.

- **Issue-to-PR Extension (Post-Track 1):** Builds on the same sandbox and gate evidence pattern to turn bug reports into verified patches and authorized draft PRs: [Example draft PR](https://github.com/SGOD-pro/ctf-evaluation-lab/pull/1) | [Associated CI run](https://github.com/SGOD-pro/ctf-evaluation-lab/actions/runs/47315999404)

## Architecture and stack

| Layer | Technology and responsibility |
| --- | --- |
| Frontend | React, TypeScript, Vite; run history, task details, model comparisons, replay comparison and Issue-to-PR workflow |
| Backend | Python, FastAPI, Pydantic; orchestration, evidence and job APIs |
| Repository analysis | Git, Python AST, pytest and coverage contexts |
| Execution | Configured sandbox provider; qualified Docker fallback, bounded execution |
| Model inference | Nebius Token Factory; configurable model roles and recorded responses |
| Evidence | File-backed run artifacts, JSON, SHA-256 hashes and Task Passports |
| GitHub integration | Authorized repository access, patch review and draft PR publication |

## Judge-accessible sample workflow (no API keys or Docker required)

Sanitized samples of the final Track 1 Type A, Type B, and replay runs are packaged in `samples/runs/` so judges can inspect every artifact, gate verdict, Arena outcome, WEAK/STRONG evaluation, and Task Passport on a fresh clone without Nebius credentials or Docker:

```bash
# 1. Verify all packaged Task Passports locally
cd backend && uv sync
for p in ../samples/runs/*/tasks/*/passport.json; do
  .venv/bin/factory verify-passport "$p"
done

# 2. Start the read-only backend against samples/runs/
CTF_ARTIFACTS_DIR=../samples/runs .venv/bin/uvicorn \
  factory.api.app:create_app --factory --host 127.0.0.1 --port 8000

# 3. In a second terminal, start the frontend
cd frontend && npm install && npm run dev -- --host 127.0.0.1 --port 5173
```

Open <http://127.0.0.1:5173/dashboard/runs> to inspect `final-track1-type-a-v9`, `final-track1-type-a-v9-replay`, `final-track1-type-b-v2`, and `final-track1-type-b-v2-replay`.

> **Sandbox requirement for actual execution replay:** Inspecting `samples/runs/` and running `factory verify-passport` require only Python 3.12. Re-executing `factory replay` (which re-runs all sandboxed tests against recorded `llm.jsonl` responses without new inference calls) requires a running Docker daemon, the repository's evaluation image, and the original run's `artifacts/runs/<run_id>/llm.jsonl` journal.

## 3-minute time-compressed demo plan

Live Type A/B generation takes ~17 minutes per run (`1045.29s` for Type A, `1003.65s` for Type B; see per-stage timings in [docs/EVIDENCE.md](docs/EVIDENCE.md)). For live judging, use this time-compressed walkthrough:

1. **0:00–1:30 (Sampled Live & Replay Runs)**: Open `/dashboard/runs` backed by `samples/runs/`. Walk through `final-track1-type-a-v9` (`task-001` spec, G1–G7 gates with explicit Type A G2 skip, Arena killing `2394b0c388799356`, Passport, WEAK/STRONG failure analysis) and `/dashboard/compare` showing `0.0s` provider time and exact SHA-256 replay parity.
2. **1:30–2:30 (Local Verification & Docker Proof)**: Run `factory verify-passport` on `samples/runs/` and `pytest tests/test_p5_docker.py -v` (`5 passed in 16.74s` against real Docker).
3. **2:30–3:00 (Issue-to-PR Extension)**: Show `/dashboard/issue-pr` and the authorized draft PR `SGOD-pro/ctf-evaluation-lab#1` with its passing CI run `47315999404`.

## Run locally

### Prerequisites

- Python 3.12, `uv`, Git, Node.js and npm.
- Docker or the configured supported sandbox provider, with the appropriate repository evaluation image and dependencies.
- Model provider credentials and configured model roles for fresh live generation.
- GitHub App credentials for Issue-to-PR functionality.

### 1. Backend setup

From the repository root:

```bash
cd backend
uv sync
cp ../.env.example .env
```

Configure `backend/.env` using the example and your chosen sandbox and model settings. Keep credentials out of Git. Review the selected repository configuration before starting a paid live run.

### 2. Run a real benchmark

From `backend/`, with a configured sandbox and model provider:

```bash
.venv/bin/factory run \
  --config ../configs/tinydb-eval.yaml \
  --task-type A \
  --tasks 1 \
  --run-id demo-live-a-001 \
  --env-file .env \
  --artifacts-dir ../artifacts \
  --workspace-root /tmp/swyrith-demo-a-001
```

Use a new run ID and workspace for each fresh execution. Change `--task-type A` to `B` for feature generation, with a different run ID. The requested task count is the proposal count, not a guarantee of acceptance. Live runs may take several minutes and incur inference costs.

### 3. Replay and verify

After a successful run, use the same pinned configuration and task count:

```bash
.venv/bin/factory replay \
  --config ../configs/tinydb-eval.yaml \
  --task-type A \
  --tasks 1 \
  --source-run demo-live-a-001 \
  --run-id demo-replay-a-001 \
  --env-file .env \
  --artifacts-dir ../artifacts \
  --workspace-root /tmp/swyrith-replay-a-001
```

For an accepted `task-001`, verify its passport:

```bash
.venv/bin/factory verify-passport \
  ../artifacts/demo-live-a-001/tasks/task-001/passport.json
```

Passport verification checks recorded artifact integrity. A valid passport alone does not imply that a task was accepted; inspect the gate verdicts as well.

### 4. Start the dashboard

Run the following in two separate terminals, each starting at the repository root.

**Backend:**

```bash
cd backend
CTF_ARTIFACTS_DIR=../artifacts .venv/bin/uvicorn \
  factory.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

**Frontend:**

```bash
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

Open <http://127.0.0.1:5173/dashboard/runs>.

| Page | Purpose |
| --- | --- |
| `/dashboard/runs` | Inspect completed runs and task acceptance. |
| Run and task details | Review specifications, gate results, Arena outcomes, passports and model evaluations. |
| `/dashboard/compare` | Compare original and replay runs. |
| `/dashboard/diversity` | Inspect task diversity. |
| `/dashboard/issue-pr` | Connect GitHub, select an authorized repository, derive acceptance criteria and run patch verification. |

Use the CLI for fresh benchmark generation in the current frontend. The backend also has an opt-in authenticated run submission API. Issue-to-PR is a separate frontend-triggered workflow. Historical live runs appear only when their artifacts are available in the configured storage directory.

### 5. Tests

From `backend/`:

```bash
.venv/bin/pytest -q
# Requires a working Docker daemon and the test image:
.venv/bin/pytest tests/test_p5_docker.py -v
```

From `frontend/`:

```bash
npm run build
```

## Why it is useful

- **AI evaluation teams:** Generate new repository-grounded challenges with auditable acceptance evidence.
- **Developers:** Find missing behavioral checks and reproduce bugs before proposing patches.
- **Model researchers:** Compare model attempts on the same task, with recorded artifacts and explicit limitations.

SWYRITH aims to reduce manual benchmark preparation and false confidence in generated tests. The current release does not quantify time savings against alternative systems or prove that generated tasks are absent from model training data.

## Current limitations and next steps

- Final fresh benchmark evidence covers one public repository and three accepted tasks. Broader multi-repository validation remains unfinished.
- Live Arena coverage is limited: one qualified wrong alternative was rejected in the final Type A runs; several generated alternatives were invalid. The successful six-alternative repair demonstration is a controlled fixture.
- Generation is relatively slow and token-intensive. Further optimization requires measurement.
- The dashboard is intended for trusted local use. Public deployment requires additional authentication, access controls, quotas, secret handling and execution-isolation review.
- Counterfactual task twins, skill fingerprinting and learning from verified historical failures are future work, not current capabilities.

## Licensing & repository metadata (for owner approval)

- **Recommended License**: **MIT License** — permissive, standard for Python evaluation tooling, and compatible with the pinned evaluation target (`tinydb`, MIT). `samples/runs/` redistributes modified and derived full-file Python source snapshots (`reference_files/`, `stub_files/`, `second_files/`) from `tinydb` (MIT), documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Add a root `LICENSE` file after owner sign-off.
- **Recommended Repository Description**: `SWYRITH by SWYRA — Adversarial coding-task generation, G1–G7 validation, Task Passports, and deterministic replay for AI coding benchmarks.`
- **Recommended Topics**: `ai-evaluation`, `coding-benchmarks`, `llm-eval`, `adversarial-testing`, `python`, `fastapi`, `react`, `docker`

## Documentation

- [Project scope and demo](docs/PROJECT.MD)
- [Product requirements and validation contract](docs/PRD.MD)
- [Architecture](docs/ARCHITECTURE.MD)
- [Release evidence](docs/EVIDENCE.md)
- [Machine-readable run summaries](docs/evidence-summary.json)

## Track 1 Harbor 0.25.x Submission (`pallets/click`)

Five distinct Type B tasks targeting `pallets/click` (`c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0`) are packaged in `samples/harbor_tasks/` with verified Harbor `nop=0.0` (`err=0`) and `oracle=1.0` (`err=0`) evidence in `samples/evidence/harbor/`:
- `click-h3-qualify-002-task-001` (`examples/aliases/aliases.py`: `Config.read_config` env var fallback)
- `click-h4-batch-004-task-001` (`src/click/globals.py`: `get_current_context` custom context storage)
- `click-h4-1796504874-62cf-task-001` (`src/click/decorators.py`: `pass_context` custom context storage)
- `click-h4-1796504874-62cf-task-002` (`src/click/decorators.py`: `pass_obj` custom `storage_key`)
- `click-h4-1796508566-87a9-task-001` (`src/click/decorators.py`: `make_pass_decorator` custom context storage)

To launch the local read-only demo dashboard against `samples/runs/` (no GitHub or LLM credentials required):
```bash
./start_demo.sh
```
See [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) for the recording sequence.

---

**SWYRITH by SWYRA.** Generate tasks, challenge their tests, and preserve the evidence.
