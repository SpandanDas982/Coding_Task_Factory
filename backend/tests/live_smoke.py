"""
Live smoke tests — require real env vars from backend/.env.
Run with: ..\.venv\Scripts\python.exe live_smoke.py  (from backend/)
Covers: B1 (Nebius real API), B3 (real git clone), B4 (real analysis via fake sandbox).
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

# ── Load backend/.env ──────────────────────────────────────────────────────────
_env_file = Path(__file__).parent.parent / ".env"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if not _line or _line.startswith("#") or "=" not in _line:
            continue
        _k, _, _v = _line.partition("=")
        os.environ.setdefault(_k.strip(), _v.strip())

# ── Add src to path ────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from factory.b0.config import BudgetConfig, ModelConfig
from factory.b1 import NebiusLLMClient

PASS = "\033[92m✓\033[0m"
FAIL = "\033[91m✗\033[0m"
SKIP = "\033[93m~\033[0m"

results: list[tuple[str, str, str]] = []


def check(name: str, fn) -> None:
    try:
        fn()
        results.append((PASS, name, ""))
        print(f"  {PASS}  {name}")
    except Exception as exc:
        results.append((FAIL, name, str(exc)))
        print(f"  {FAIL}  {name}")
        print(f"      {type(exc).__name__}: {exc}")


# ═══════════════════════════════════════════════════════════════════════════════
# B1 — Live Nebius inference
# ═══════════════════════════════════════════════════════════════════════════════
print("\n── B1: NebiusLLMClient (live API) ──────────────────────────────────────")

NEBIUS_KEY = os.getenv("NEBIUS_API_KEY", "")
MODEL_PROPOSER = os.getenv("MODEL_PROPOSER", "GLM-5.3-Flash")
MODEL_STRONG = os.getenv("MODEL_STRONG", "GLM-5.3-Flash")
NEBIUS_BASE_URL = os.getenv("NEBIUS_BASE_URL", "https://api.tokenfactory.nebius.com/v1/")

if not NEBIUS_KEY:
    print(f"  {SKIP}  B1 skipped — NEBIUS_API_KEY not set")
else:
    model_cfg = ModelConfig(
        base_url=NEBIUS_BASE_URL,
        api_key_env="NEBIUS_API_KEY",
        roles={
            "PROPOSER": MODEL_PROPOSER,
            "STRONG": MODEL_STRONG,
        },
    )
    budget_cfg = BudgetConfig(max_calls=5, max_tokens=2000)

    _client: NebiusLLMClient | None = None

    def _b1_client_init():
        global _client
        _client = NebiusLLMClient(model_cfg, budget_config=budget_cfg, max_retries=1)

    check("B1-01: client init with real key", _b1_client_init)

    def _b1_simple_completion():
        assert _client is not None
        res = _client.complete(
            "PROPOSER",
            [{"role": "user", "content": "Reply with exactly the word: PONG"}],
        )
        assert res.content.strip(), f"Empty response content: {res.content!r}"
        assert res.tokens_in > 0, f"tokens_in should be > 0, got {res.tokens_in}"
        assert res.tokens_out > 0, f"tokens_out should be > 0, got {res.tokens_out}"
        assert res.call_index == 0
        print(f"      → model={res.model!r}  tokens_in={res.tokens_in}  tokens_out={res.tokens_out}")
        print(f"      → content={res.content.strip()!r}")

    check("B1-02: simple chat completion (no schema)", _b1_simple_completion)

    def _b1_json_schema_completion():
        from pydantic import BaseModel as _BM

        class _Pong(_BM):
            message: str
            status: str

        assert _client is not None
        res = _client.complete(
            "STRONG",
            [
                {
                    "role": "user",
                    "content": (
                        'Reply with a JSON object with keys "message" and "status". '
                        'Set message to "pong" and status to "ok".'
                    ),
                }
            ],
            schema=_Pong,
        )
        assert res.parsed is not None, "parsed should not be None when schema given"
        assert isinstance(res.parsed, dict)
        print(f"      → parsed={res.parsed}")

    check("B1-03: JSON schema completion (Pydantic model)", _b1_json_schema_completion)

    def _b1_journal_record_replay():
        with tempfile.TemporaryDirectory() as td:
            journal = Path(td) / "llm.jsonl"
            rec = NebiusLLMClient(model_cfg, journal_path=journal, max_retries=1)
            msg = [{"role": "user", "content": "Say: HELLO"}]
            live_res = rec.complete("PROPOSER", msg)
            assert journal.exists(), "journal not written"
            assert journal.stat().st_size > 0

            rep = NebiusLLMClient(model_cfg, journal_path=journal, replay_mode=True)
            replay_res = rep.complete("PROPOSER", msg)
            assert replay_res == live_res, f"Replay mismatch: {replay_res} != {live_res}"
            print(f"      → journal={journal.stat().st_size} bytes, replay matched")

    check("B1-04: record live call then replay from journal", _b1_journal_record_replay)

    def _b1_call_count():
        assert _client is not None
        # We made 2 or 3 calls so far (init + completions above)
        assert _client.call_count >= 2, f"call_count={_client.call_count}"
        assert _client.tokens_used > 0
        print(f"      → call_count={_client.call_count}  tokens_used={_client.tokens_used}")

    check("B1-05: call_count and tokens_used accumulate", _b1_call_count)


# ═══════════════════════════════════════════════════════════════════════════════
# B3 — Live git clone (small public repo)
# ═══════════════════════════════════════════════════════════════════════════════
print("\n── B3: SubprocessGitClient (live git clone) ─────────────────────────────")

from factory.b3.ingestor import SubprocessGitClient

_TEST_REPO_URL = "https://github.com/pallets/click.git"
_TEST_REPO_SHA = "8.1.7"  # a tag that resolves as a detached checkout

def _b3_clone_public_repo():
    with tempfile.TemporaryDirectory() as td:
        dest = Path(td) / "click-repo"
        client = SubprocessGitClient(timeout_s=120)
        client.clone_and_checkout(_TEST_REPO_URL, _TEST_REPO_SHA, dest)
        assert dest.is_dir(), "clone destination does not exist"
        readme = dest / "README.rst"
        assert readme.exists(), "README.rst not found in cloned repo"
        print(f"      → cloned to {dest}, README.rst found ({readme.stat().st_size} bytes)")

check("B3-01: clone public GitHub repo at pinned tag", _b3_clone_public_repo)


# ═══════════════════════════════════════════════════════════════════════════════
# Summary
# ═══════════════════════════════════════════════════════════════════════════════
print("\n── Results ──────────────────────────────────────────────────────────────")
passed = sum(1 for s, _, _ in results if s == PASS)
failed = sum(1 for s, _, _ in results if s == FAIL)
print(f"  {passed} passed  {failed} failed  ({len(results)} total)")

if failed:
    sys.exit(1)
