# SWYRITH

> **By SWYRA** — *Intelligence, backed by proof.*

Turn a pinned Python repository into executable, adversarially validated coding tasks (Type A restore & Type B feature) with Task Passports, zero-inference deterministic replay, WEAK/STRONG model evaluation, and an Issue-to-Draft-PR workflow.

## Architecture Overview

- **Backend (`backend/src/factory/`)**: Python 3.12, Pydantic, FastAPI read-only dashboard + Issue-to-PR API, Docker sandbox runner (`b2`), repository ingestor (`b3`), AST/coverage analyzer (`b4`), G1–G7 validation gates, Adversarial Task Arena, Task Passport signer/verifier, and deterministic record/replay journal.
- **Frontend (`frontend/`)**: React + Vite dashboard (`/dashboard/runs`, `/dashboard/diversity`, `/dashboard/compare`, `/dashboard/issue-pr`).
- **Docs**:
  - [docs/PRD.MD](docs/PRD.MD) — Functional requirements, G1–G7 gate contract, retry policy, security gates.
  - [docs/PROJECT.MD](docs/PROJECT.MD) — Scope, demo script, mandatory vs. stretch targets.
  - [docs/ARCHITECTURE.MD](docs/ARCHITECTURE.MD) — Contracts, trust boundaries, HLD/LLD.
  - [docs/EVIDENCE.md](docs/EVIDENCE.md) — Verified live, replay, Docker, browser, and CI evidence.
  - [docs/evidence-summary.json](docs/evidence-summary.json) — Sanitized machine-readable evidence summary.

## Quickstart

### 1. Backend Setup
```bash
cd backend
uv sync
cp .env.example .env  # configure Nebius / GitHub App credentials if running live
```

### 2. Run Tests
```bash
# Unit & integration suite (Docker tests skip if daemon socket is unavailable)
cd backend && .venv/bin/pytest -q

# Real Docker adversarial suite (requires Docker daemon & ctf-repo-eval image)
cd backend && .venv/bin/pytest tests/test_p5_docker.py -v
```

### 3. Run Track 1 Pipeline (CLI)
```bash
# Live Type A generation on pinned TinyDB
cd backend && .venv/bin/factory run \
  --config ../configs/tinydb-eval.yaml \
  --task-type A --tasks 2 \
  --run-id final-track1-type-a-v9 \
  --env-file .env --artifacts-dir ../artifacts

# Deterministic zero-inference replay
cd backend && .venv/bin/factory run \
  --config ../configs/tinydb-eval.yaml \
  --task-type A --tasks 2 \
  --run-id final-track1-type-a-v9-replay \
  --replay-from final-track1-type-a-v9 \
  --env-file .env --artifacts-dir ../artifacts

# Verify a Task Passport
cd backend && .venv/bin/factory verify-passport \
  ../artifacts/final-track1-type-a-v9/tasks/task-001/passport.json
```

### 4. Run Dashboard (Backend + Frontend)
```bash
# Terminal 1: FastAPI backend
cd backend && CTF_ARTIFACTS_DIR=../artifacts .venv/bin/uvicorn factory.api.app:create_app --factory --host 127.0.0.1 --port 8000

# Terminal 2: React frontend
cd frontend && npm install && npm run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173/dashboard/runs` in your browser.
