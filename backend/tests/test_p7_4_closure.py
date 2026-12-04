"""P7.4 closure regressions for model preflight, missing credentials, and gate completeness."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from factory.b0.config import BudgetConfig, ModelConfig
from factory.b0.schemas import LLMResult, Patch, SandboxResult
from factory.b1.client import NebiusLLMClient
from factory.issue_pr.workflow import classify_and_run_verification


def _seed_repo(tmp_path: Path) -> tuple[Path, str]:
    bare = tmp_path / "bare.git"
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(seed)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(seed), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(seed), "config", "user.name", "T"], check=True)
    subprocess.run(["git", "-C", str(seed), "checkout", "-b", "main"], check=True, capture_output=True)
    (seed / "src").mkdir()
    (seed / "tests").mkdir()
    (seed / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (seed / "tests" / "test_a.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(seed), "add", "."], check=True)
    subprocess.run(["git", "-C", str(seed), "commit", "-m", "init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(seed), "push", "-u", "origin", "main"], check=True, capture_output=True)
    sha = subprocess.check_output(["git", "-C", str(seed), "rev-parse", "HEAD"], text=True).strip()
    return bare, sha


def test_p74_missing_model_roles_fails_setup_before_paid_calls(tmp_path: Path) -> None:
    bare, sha = _seed_repo(tmp_path)
    llm = NebiusLLMClient(
        model_config=ModelConfig(base_url="https://api.example.com/v1", api_key_env="NEBIUS_API_KEY", roles={"WRITER": "m"}),
        budget_config=BudgetConfig(),
    )
    st = classify_and_run_verification(
        run_id="p74-missing-roles",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="Fix a.py",
        title="Fix",
        acceptance_criteria_raw=[{"id": "AC1", "text": "ok"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        llm=llm,
    )
    assert st.status == "setup_failed"
    assert st.publish_eligible is False
    assert "TEST_WRITER" in (st.error or "")


def test_p74_baseline_only_succeeds_without_model_roles(tmp_path: Path) -> None:
    bare, sha = _seed_repo(tmp_path)

    class _SB:
        op_count = 0

        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            self.op_count += 1
            return SandboxResult(exit_code=0, tests={"tests.test_a::test_ok": "passed"}, actual_test_ids=["tests.test_a::test_ok"])

    st = classify_and_run_verification(
        run_id="p74-baseline-nomodel",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="Baseline",
        title="Baseline",
        acceptance_criteria_raw=[{"id": "AC1", "text": "ok"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_SB(),
        baseline_only=True,
    )
    assert st.status == "passed"
    assert st.publish_eligible is False
    assert st.llm_calls == 0
