"""P6.0 failing-first preflight regressions for timeout, publication evidence, baseline_only, and telemetry."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from factory.b0.schemas import GateResult, LLMResult, Patch, SandboxResult
from factory.issue_pr.models import AcceptanceCriterion, IssuePRRunState, TestRunEvidence
from factory.issue_pr.publisher import PublishBlockedError, publish_draft_pr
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


def test_p60_baseline_only_is_strictly_model_free(tmp_path: Path) -> None:
    bare, sha = _seed_repo(tmp_path)

    class _FailIfCalledLLM:
        call_count = 0

        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            self.call_count += 1
            raise AssertionError(f"LLM must NOT be called in baseline_only mode (role={role})")

    class _PassSB:
        op_count = 0

        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            self.op_count += 1
            return SandboxResult(exit_code=0, tests={"tests.test_a::test_ok": "passed"}, actual_test_ids=["tests.test_a::test_ok"])

    llm = _FailIfCalledLLM()
    st = classify_and_run_verification(
        run_id="p60-baseline",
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
        sandbox=_PassSB(),
        llm=llm,
        baseline_only=True,
    )
    assert st.status == "passed"
    assert st.publish_eligible is False
    assert llm.call_count == 0
    assert st.llm_calls == 0
    assert st.tested_commit_sha is None
    assert "baseline" in st.stage_timings_s
    assert "total_s" in st.stage_timings_s


def test_p60_timeout_resolution_precedence_and_invalid_limits(tmp_path: Path) -> None:
    bare, sha = _seed_repo(tmp_path)
    seen_timeouts: list[int] = []

    class _SB:
        op_count = 0

        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            self.op_count += 1
            seen_timeouts.append(timeout_s)
            return SandboxResult(exit_code=0, tests={"tests.test_a::test_ok": "passed"}, actual_test_ids=["tests.test_a::test_ok"])

    # Default (None) -> 300s from profile default
    classify_and_run_verification(
        run_id="p60-to-default",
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
    assert seen_timeouts[-1] == 300

    # Invalid timeout_s <= 0 -> setup_failed
    st_bad = classify_and_run_verification(
        run_id="p60-to-bad",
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
        timeout_s=0,
        baseline_only=True,
    )
    assert st_bad.status == "setup_failed"
    assert st_bad.publish_eligible is False


def test_p60_publisher_rejects_missing_or_duplicate_evidence(tmp_path: Path) -> None:
    bare, sha = _seed_repo(tmp_path)
    ws = tmp_path / "ws"
    art = tmp_path / "art"
    run_id = "p60-pub-ev"
    (art / run_id).mkdir(parents=True)
    run_repo = ws / run_id / "repo"
    subprocess.run(["git", "clone", str(bare), str(run_repo)], check=True, capture_output=True)

    ev_pass = TestRunEvidence(name="s", command="pytest", expected="pass", actual="pass", exit_code=0, passed=1, duration_s=0.1)
    ev_fail = TestRunEvidence(name="s", command="pytest", expected="fail", actual="fail", exit_code=1, failed=1, duration_s=0.1)

    base_state = IssuePRRunState(
        run_id=run_id,
        status="passed",
        publish_eligible=True,
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        clone_url=str(bare),
        base_branch="main",
        base_sha=sha,
        tested_commit_sha=sha,
        tested_patch_hash="c" * 64,
        request_text="Fix",
        title="Fix",
        changed_files=["src/a.py"],
        before_suite=ev_pass,
        before_acceptance=ev_fail,
        after_acceptance=ev_pass,
        after_suite=ev_pass,
        frozen_test_hashes={"tests/test_ac.py": "d" * 64},
        stage_history=["pin_repo", "gates_passed", "passed"],
        gate_results=[GateResult(gate=f"G{i}", verdict="pass") for i in range(1, 8)],
    )

    class _FakeGH:
        def verify_repo_access(self, *_a: Any, **_kw: Any) -> Any:
            from factory.github.models import AuthorizedRepo
            return AuthorizedRepo(id=1, owner="acme", name="demo", full_name="acme/demo", default_branch="main", html_url=str(bare), clone_url=str(bare), installation_id=1)

        def resolve_branch_head(self, *_a: Any, **_kw: Any) -> tuple[str, str]:
            return "main", sha

    for update in (
        {"before_suite": None},
        {"before_acceptance": None},
        {"after_acceptance": None},
        {"after_suite": None},
        {"frozen_test_hashes": {}},
        {"gate_results": [GateResult(gate="G1", verdict="pass")] * 7},
    ):
        bad = base_state.model_copy(update=update)
        (art / run_id / "issue_pr.json").write_text(bad.model_dump_json(), encoding="utf-8")
        with pytest.raises(PublishBlockedError):
            publish_draft_pr(run_id=run_id, artifacts_dir=art, workspace_root=ws, gh_client=_FakeGH(), user_token="tok")  # type: ignore[arg-type]
