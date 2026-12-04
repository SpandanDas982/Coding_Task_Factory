"""FINAL-01 recovery regressions for adaptive repair escalation and context expansion."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from factory.b0.schemas import LLMResult, Patch, SandboxResult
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
    (seed / "src" / "a.py").write_text("def f(): return 0\n", encoding="utf-8")
    (seed / "tests" / "test_a.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(seed), "add", "."], check=True)
    subprocess.run(["git", "-C", str(seed), "commit", "-m", "init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(seed), "push", "-u", "origin", "main"], check=True, capture_output=True)
    sha = subprocess.check_output(["git", "-C", str(seed), "rev-parse", "HEAD"], text=True).strip()
    return bare, sha


def test_final01_adaptive_repair_escalates_to_solver_b_on_repeated_failure(tmp_path: Path) -> None:
    bare, sha = _seed_repo(tmp_path)
    seen_roles: list[str] = []

    class _SB:
        op_count = 0

        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            self.op_count += 1
            if "test_ac.py" in cmd:
                if "return 42" in overlay.files.get("src/a.py", ""):
                    return SandboxResult(exit_code=0, tests={"tests.test_ac::test_ac": "passed"}, actual_test_ids=["tests.test_ac::test_ac"])
                return SandboxResult(exit_code=1, tests={"tests.test_ac::test_ac": "failed"}, actual_test_ids=["tests.test_ac::test_ac"], stdout_tail="AssertionError: 1 != 42")
            return SandboxResult(exit_code=0, tests={"tests.test_a::test_ok": "passed"}, actual_test_ids=["tests.test_a::test_ok"])

    class _LLM:
        call_count = 0

        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            self.call_count += 1
            seen_roles.append(role)
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "f returns 0"}), model="m")
            if role == "TEST_WRITER":
                return LLMResult(role=role, content=json.dumps({"files": {"tests/test_ac.py": "from src.a import f\ndef test_ac(): assert f() == 42\n"}, "test_ids": ["tests/test_ac.py::test_ac"]}), model="m")
            if role == "SOLVER_A":
                n = seen_roles.count("SOLVER_A")
                return LLMResult(role=role, content=json.dumps({"files": {"src/a.py": f"def f(): return {n}\n"}}), model="m")
            if role == "SOLVER_B":
                return LLMResult(role=role, content=json.dumps({"files": {"src/a.py": "def f(): return 42\n"}}), model="m")
            if role == "arena_generator":
                return LLMResult(role=role, content=json.dumps([{"name": "alt", "code": "def f(): return 0\n"}]), model="m")
            if role == "arena_witness":
                return LLMResult(role=role, content=json.dumps({"valid": False}), model="m")
            if role in ("JUDGE", "spec_judge"):
                return LLMResult(role=role, content=json.dumps({"verdict": "pass", "aligned": True, "unsupported": []}), model="m")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id="final01-adaptive",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="Fix f() in src/a.py to return 42",
        title="Fix f()",
        acceptance_criteria_raw=[{"id": "AC1", "text": "f() == 42"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_SB(),
        llm=_LLM(),
        max_patch_attempts=3,
    )
    assert st.status == "passed"
    assert st.patch_attempts == 3
    assert seen_roles.count("SOLVER_A") == 2
    assert "SOLVER_B" in seen_roles
