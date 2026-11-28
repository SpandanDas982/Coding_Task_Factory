# Coding Task Factory

Automated repository-level coding task generation, adversarial validation (G1–G7 + Arena), Task Passport provenance, deterministic replay, and read-only inspection.

## Clean-Checkout Setup

```bash
cp .env.example backend/.env
# Fill NEBIUS_API_KEY, NEBIUS_AI_PROJECT, and model IDs in backend/.env for live runs.
uv --directory backend sync --locked --extra dev --python 3.12
```

Run the test suite:

```bash
uv --directory backend run --locked --extra dev --python 3.12 pytest -q
```

## Exact CLI Commands

### 1. Generate Tasks (Type B or Type A)

```bash
uv --directory backend run factory run \
  --config ../configs/example.yaml \
  --task-type B \
  --repo-sha 1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b \
  --tasks 2 \
  --run-id live-type-b-001
```

### 2. Verify a Task Passport

```bash
uv --directory backend run factory verify-passport \
  backend/artifacts/live-type-b-001/tasks/task-001/passport.json
```

### 3. Deterministic Replay (No Live Inference)

```bash
uv --directory backend run factory replay \
  --config ../configs/example.yaml \
  --source-run live-type-b-001 \
  --run-id live-type-b-001-replay
```

### 4. Self-Contained Fixture Demo (No External Credentials Required)

Produces two accepted Type B packages (`apply_coupon` with Arena witness/repair and `tax_total`), verifies both Task Passports, and replays into a separate run ID:

```bash
uv --directory backend run factory demo --run-id demo-type-b-001
```

### 5. Read-Only Dashboard & API

```bash
PYTHONPATH=backend/src backend/.venv/bin/python -c \
  "import uvicorn; from factory.api import create_app; from factory.storage import FileStore; uvicorn.run(create_app(FileStore('backend/artifacts')), host='127.0.0.1', port=8000)"
```
Then open `http://127.0.0.1:8000/` in your browser.
