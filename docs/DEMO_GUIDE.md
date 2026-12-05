# SWYRITH Demo & Recording Guide

> **Note:** The dashboard runs in **read-only local demo mode** (`CTF_ENABLE_RUN_SUBMISSION=0`) against historical execution artifacts stored in `samples/runs/` and Harbor evidence in `samples/evidence/harbor/`. No GitHub or LLM API credentials are required, and no live model inference is performed during playback.

## 1. Prerequisites (Clean Clone)

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -e .
cd ../frontend && pnpm install
```

## 2. Start the Local Demo

```bash
chmod +x start_demo.sh
./start_demo.sh
```

- Backend API (read-only): `http://127.0.0.1:8000`
- Frontend Dashboard: `http://127.0.0.1:5173`

## 3. Screen-Recording Sequence

1. **Runs Overview (`/runs`)**: Show the 4 historical `pallets/click` qualification runs (`click-h3-qualify-002`, `click-h4-1796504874-62cf`, `click-h4-1796508566-87a9`, `click-h4-batch-004`).
2. **Task Specifications & Gates (`/runs/click-h4-1796504874-62cf`)**: Open `task-001` (`pass_context`) and `task-002` (`pass_obj`) to show frozen specifications, `G1`–`G7` verdicts, Arena outcomes, blind model evaluations, and Task Passports.
3. **Additional Qualified Features**: Open `click-h3-qualify-002/task-001` (`Config.read_config`), `click-h4-batch-004/task-001` (`get_current_context`), and `click-h4-1796508566-87a9/task-001` (`make_pass_decorator`).
4. **Harbor 0.25.x Evidence**: Point to `samples/harbor_tasks/` (5 distinct Click task packages) and `samples/evidence/harbor/manifest.json` (`nop_reward=0.0`, `oracle_reward=1.0`, `err=0` across all 5 packages).
