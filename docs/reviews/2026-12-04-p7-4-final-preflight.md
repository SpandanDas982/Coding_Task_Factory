# P7.4 Final Execution Preflight Report

- **Task Factory**: `SpandanDas982/Coding_Task_Factory` (`fix/track1-demo`)
- **Evaluation Lab**: `SGOD-pro/ctf-evaluation-lab` (`main`: `f4e07f12`, `eval/p74-blind-eval-lab-v2`: `5bf98461`)

## 1. Public Repository Qualification (`baseline_only=True`, automatic image build)
- **`pallets/itsdangerous`** (`672971d66a2ef9f85151e53283113f33d642dabd`):
  - **Status**: `passed`
  - **Image**: `ctf-repo-eval:6af6f1daa7f0`
  - **JUnit**: **297 passed, 0 failed, 0 skipped** (`1.0396s`)
- **`python-humanize/humanize`** (`8faaddc54607624e0acf3bce59f85b400969db24`):
  - **Status**: `setup_failed` (`exit=2`, `ctf-repo-eval:f7f4ecc904f2`) — requires `hatch-vcs` build-time `_version.py` generation.

## 2. Token Accounting & Gate Completeness Fixes
- `factory/b1/client.py`: Reserves conservative input tokens (`est_in`) before provider call, caps `max_tokens` to `min(32768, remaining_out)`, and uses conservative fallback estimation when provider `usage` is missing/zero.
- `factory/issue_pr/workflow.py`: Sets `status="gate_failed"` and `publish_eligible=False` if any mandatory `G1`–`G7` gate is missing or non-passing.
- `factory/issue_pr/profile.py`: Includes `v2-test-deps` and resolved `test_deps` in `dep_hash` cache fingerprint.

## 3. Readiness Verdict
- **READY** for the next two-case live benchmark (`pallets/itsdangerous` qualified at `297/297` + `SGOD-pro/ctf-evaluation-lab`). Stopped before paid execution.
