"""P4 tests for reproduction-first, frozen-test, bounded-repair Issue-to-PR orchestration."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from factory.b0.errors import BudgetExhaustedError
from factory.b0.schemas import LLMResult, Patch, SandboxResult
from factory.issue_pr.workflow import classify_and_run_verification


def _seed_repo(tmp_path: Path) -> tuple[Path, str]:
    bare = tmp_path / "bare.git"
    work = tmp_path / "work"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(work)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(work), "config", "user.name", "T"], check=True)
    subprocess.run(["git", "-C", str(work), "checkout", "-b", "main"], check=True, capture_output=True)
    (work / "src").mkdir()
    (work / "src" / "calc.py").write_text("def divide(a: int, b: int) -> float:\n    return a / b\n", encoding="utf-8")
    (work / "src" / "helper.py").write_text("def safe_zero() -> float:\n    return 0.0\n", encoding="utf-8")
    (work / "tests").mkdir()
    (work / "tests" / "test_calc.py").write_text(
        "from src.calc import divide\n\ndef test_div():\n    assert divide(6, 2) == 3.0\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(work), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "push", "-u", "origin", "main"], check=True, capture_output=True)
    sha = subprocess.check_output(["git", "-C", str(work), "rev-parse", "HEAD"], text=True).strip()
    return bare, sha


def test_p4_repro_passes_on_original_stops_before_solver(tmp_path: Path) -> None:
    bare, sha = _seed_repo(tmp_path)
    solver_called = False

    class _PassReproSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            return SandboxResult(
                exit_code=0,
                tests={"tests/test_repro.py::test_zero": "passed"},
                expected_test_ids=["tests/test_repro.py::test_zero"],
                actual_test_ids=["tests/test_repro.py::test_zero"],
            )

    class _LLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            nonlocal solver_called
            if role == "WRITER":
                return LLMResult(role=role, content='{"classification": "code_defect", "summary": "ok"}', model="m")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content='{"files": {"tests/test_repro.py": "def test_zero():\\n    assert True\\n"}, "test_ids": ["tests/test_repro.py::test_zero"]}',
                    model="m",
                )
            solver_called = True
            raise AssertionError("SolutionGenerator must not run when reproduction test passes on original")

    st = classify_and_run_verification(
        run_id="p4-not-repro",
        owner="acme",
        repo="calc",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="divide(1, 0) raises ZeroDivisionError instead of returning 0.0",
        title="Divide by zero",
        acceptance_criteria_raw=[{"id": "AC1", "text": "divide(1, 0) returns 0.0"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_PassReproSandbox(),
        llm=_LLM(),
    )
    assert solver_called is False
    assert st.status == "issue_not_reproduced"
    assert st.publish_eligible is False
    assert st.repro_attempts == 3  # 1 initial + 2 repairs


def test_p4_infra_error_during_repro_is_setup_failed_not_bug(tmp_path: Path) -> None:
    bare, sha = _seed_repo(tmp_path)

    class _InfraReproSandbox:
        def run(self, _img: str, _ov: Patch, cmd: str, _to: int, trusted_tests: Patch | None = None) -> SandboxResult:
            if "test_repro.py" in cmd:
                return SandboxResult(exit_code=-1, infra_error="docker daemon down", termination_status="infra_error")
            return SandboxResult(
                exit_code=0,
                tests={"tests/test_calc.py::test_div": "passed"},
                expected_test_ids=["tests/test_calc.py::test_div"],
                actual_test_ids=["tests/test_calc.py::test_div"],
            )

    class _LLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content='{"classification": "code_defect", "summary": "ok"}', model="m")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content='{"files": {"tests/test_repro.py": "def test_zero():\\n    assert False\\n"}, "test_ids": ["tests/test_repro.py::test_zero"]}',
                    model="m",
                )
            raise AssertionError("Solver must not run on infra error")

    st = classify_and_run_verification(
        run_id="p4-infra-repro",
        owner="acme",
        repo="calc",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="divide(1, 0) should return 0.0",
        title="Divide by zero",
        acceptance_criteria_raw=[{"id": "AC1", "text": "divide(1, 0) == 0.0"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_InfraReproSandbox(),
        llm=_LLM(),
    )
    assert st.status == "setup_failed"
    assert st.publish_eligible is False


def test_p4_patch_repair_succeeds_on_second_attempt_with_error_feedback(tmp_path: Path) -> None:
    bare, sha = _seed_repo(tmp_path)
    solver_prompts: list[str] = []

    class _RepairSandbox:
        def run(self, _img: str, overlay: Patch, cmd: str, _to: int, trusted_tests: Patch | None = None) -> SandboxResult:
            code = overlay.files.get("src/calc.py", "")
            if "test_repro.py" in cmd:
                if "b == 0" in code:
                    return SandboxResult(
                        exit_code=0,
                        tests={"tests/test_repro.py::test_zero": "passed"},
                        expected_test_ids=["tests/test_repro.py::test_zero"],
                        actual_test_ids=["tests/test_repro.py::test_zero"],
                    )
                return SandboxResult(
                    exit_code=1,
                    tests={"tests/test_repro.py::test_zero": "failed"},
                    expected_test_ids=["tests/test_repro.py::test_zero"],
                    actual_test_ids=["tests/test_repro.py::test_zero"],
                    stdout_tail="FAILED tests/test_repro.py::test_zero - ZeroDivisionError: division by zero",
                )
            if "bad_shortcut" in code:
                return SandboxResult(
                    exit_code=1,
                    tests={"tests/test_calc.py::test_div": "failed"},
                    expected_test_ids=["tests/test_calc.py::test_div"],
                    actual_test_ids=["tests/test_calc.py::test_div"],
                )
            return SandboxResult(
                exit_code=0,
                tests={"tests/test_calc.py::test_div": "passed"},
                expected_test_ids=["tests/test_calc.py::test_div"],
                actual_test_ids=["tests/test_calc.py::test_div"],
            )

    solver_calls = 0

    class _LLM:
        def complete(self, role: str, messages: list[dict[str, str]], *_a: Any, **_kw: Any) -> LLMResult:
            nonlocal solver_calls
            if role == "WRITER":
                return LLMResult(role=role, content='{"classification": "code_defect", "summary": "ok"}', model="m")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content='{"files": {"tests/test_repro.py": "from src.calc import divide\\ndef test_zero():\\n    assert divide(1, 0) == 0.0\\n"}, "test_ids": ["tests/test_repro.py::test_zero"]}',
                    model="m",
                )
            if role == "SOLVER_A":
                solver_calls += 1
                solver_prompts.append(messages[-1]["content"])
                if solver_calls == 1:
                    return LLMResult(
                        role=role,
                        content='{"files": {"src/calc.py": "def divide(a: int, b: int) -> float:\\n    return a / b\\n"}}',
                        model="m",
                    )
                return LLMResult(
                    role=role,
                    content='{"files": {"src/calc.py": "def divide(a: int, b: int) -> float:\\n    if b == 0:\\n        return 0.0\\n    return a / b\\n"}}',
                    model="m",
                )
            if role == "SOLVER_B":
                return LLMResult(
                    role=role,
                    content='{"files": {"src/calc.py": "def divide(a: int, b: int) -> float:\\n    return 0.0 if b == 0 else a / b\\n"}}',
                    model="m",
                )
            if role in ("JUDGE", "spec_judge"):
                return LLMResult(role=role, content='{"aligned": true, "unsupported": []}', model="m")
            if role == "arena_generator":
                return LLMResult(role=role, content="[]", model="m")
            return LLMResult(role=role, content="{}", model="m")

    st = classify_and_run_verification(
        run_id="p4-repair-ok",
        owner="acme",
        repo="calc",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="divide(1, 0) should return 0.0",
        title="Divide by zero",
        acceptance_criteria_raw=[{"id": "AC1", "text": "divide(1, 0) == 0.0"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_RepairSandbox(),
        llm=_LLM(),
    )
    assert st.status == "passed"
    assert st.publish_eligible is True
    assert st.patch_attempts == 2
    assert st.repro_attempts == 1
    assert len(st.frozen_test_hashes) == 1
    assert "ZeroDivisionError" in solver_prompts[1]
    assert "tests/test_repro.py::test_zero" in solver_prompts[1]


def test_p4_rejects_duplicate_patch_tampering_and_budget_exhaustion(tmp_path: Path) -> None:
    bare, sha = _seed_repo(tmp_path)

    class _FailACSandbox:
        def run(self, _img: str, _ov: Patch, cmd: str, _to: int, trusted_tests: Patch | None = None) -> SandboxResult:
            if "test_repro.py" in cmd:
                return SandboxResult(
                    exit_code=1,
                    tests={"tests/test_repro.py::test_zero": "failed"},
                    expected_test_ids=["tests/test_repro.py::test_zero"],
                    actual_test_ids=["tests/test_repro.py::test_zero"],
                )
            return SandboxResult(
                exit_code=0,
                tests={"tests/test_calc.py::test_div": "passed"},
                expected_test_ids=["tests/test_calc.py::test_div"],
                actual_test_ids=["tests/test_calc.py::test_div"],
            )

    # 1. Duplicate identical patch rejected
    class _DupLLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content='{"classification": "code_defect", "summary": "ok"}', model="m")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content='{"files": {"tests/test_repro.py": "def test_zero():\\n    assert False\\n"}, "test_ids": ["tests/test_repro.py::test_zero"]}',
                    model="m",
                )
            return LLMResult(
                role=role,
                content='{"files": {"src/calc.py": "def divide(a, b):\\n    return a / b\\n"}}',
                model="m",
            )

    st_dup = classify_and_run_verification(
        run_id="p4-dup-patch",
        owner="acme",
        repo="calc",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="divide(1, 0) should return 0.0",
        title="Divide by zero",
        acceptance_criteria_raw=[{"id": "AC1", "text": "divide(1, 0) == 0.0"}],
        artifacts_dir=tmp_path / "art1",
        workspace_root=tmp_path / "ws1",
        sandbox=_FailACSandbox(),
        llm=_DupLLM(),
    )
    assert st_dup.status == "patch_failed"
    assert "duplicate" in (st_dup.error or "").lower() or "repeated" in (st_dup.error or "").lower()

    # 2. Trusted-test tampering / unauthorized file -> invalid_patch
    class _TamperLLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content='{"classification": "code_defect", "summary": "ok"}', model="m")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content='{"files": {"tests/test_repro.py": "def test_zero():\\n    assert False\\n"}, "test_ids": ["tests/test_repro.py::test_zero"]}',
                    model="m",
                )
            return LLMResult(
                role=role,
                content='{"files": {"tests/test_repro.py": "def test_zero():\\n    assert True\\n"}}',
                model="m",
            )

    st_tamper = classify_and_run_verification(
        run_id="p4-tamper",
        owner="acme",
        repo="calc",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="divide(1, 0) should return 0.0",
        title="Divide by zero",
        acceptance_criteria_raw=[{"id": "AC1", "text": "divide(1, 0) == 0.0"}],
        artifacts_dir=tmp_path / "art2",
        workspace_root=tmp_path / "ws2",
        sandbox=_FailACSandbox(),
        llm=_TamperLLM(),
    )
    assert st_tamper.status == "invalid_patch"
    assert st_tamper.publish_eligible is False

    # 3. BudgetExhaustedError -> budget_exhausted
    class _BudgetLLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content='{"classification": "code_defect", "summary": "ok"}', model="m")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content='{"files": {"tests/test_repro.py": "def test_zero():\\n    assert False\\n"}, "test_ids": ["tests/test_repro.py::test_zero"]}',
                    model="m",
                )
            raise BudgetExhaustedError("token budget exhausted")

    st_budget = classify_and_run_verification(
        run_id="p4-budget",
        owner="acme",
        repo="calc",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="divide(1, 0) should return 0.0",
        title="Divide by zero",
        acceptance_criteria_raw=[{"id": "AC1", "text": "divide(1, 0) == 0.0"}],
        artifacts_dir=tmp_path / "art3",
        workspace_root=tmp_path / "ws3",
        sandbox=_FailACSandbox(),
        llm=_BudgetLLM(),
    )
    assert st_budget.status == "budget_exhausted"
    assert st_budget.publish_eligible is False


def test_p4_gate0_repro_recovery_fixture_error_step7_budget_and_stage_history(tmp_path: Path) -> None:
    bare, sha = _seed_repo(tmp_path)

    # 1. Fixture 'error' in before_ac_res -> invalid_generated_test (not issue_not_reproduced)
    class _FixtureErrSandbox:
        def run(self, _img: str, _ov: Patch, cmd: str, _to: int, trusted_tests: Patch | None = None) -> SandboxResult:
            if "test_repro.py" in cmd:
                return SandboxResult(
                    exit_code=1,
                    tests={"tests/test_repro.py::test_zero": "error"},
                    expected_test_ids=["tests/test_repro.py::test_zero"],
                    actual_test_ids=["tests/test_repro.py::test_zero"],
                )
            return SandboxResult(
                exit_code=0,
                tests={"tests/test_calc.py::test_div": "passed"},
                expected_test_ids=["tests/test_calc.py::test_div"],
                actual_test_ids=["tests/test_calc.py::test_div"],
            )

    class _ReproLLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content='{"classification": "code_defect", "summary": "ok"}', model="m")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content='{"files": {"tests/test_repro.py": "def test_zero():\\n    assert False\\n"}, "test_ids": ["tests/test_repro.py::test_zero"]}',
                    model="m",
                )
            raise AssertionError("Solver must not run on invalid fixture error")

    st_err = classify_and_run_verification(
        run_id="p4-fixture-err",
        owner="acme",
        repo="calc",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="divide(1, 0) should return 0.0",
        title="Divide by zero",
        acceptance_criteria_raw=[{"id": "AC1", "text": "divide(1, 0) == 0.0"}],
        artifacts_dir=tmp_path / "art1",
        workspace_root=tmp_path / "ws1",
        sandbox=_FixtureErrSandbox(),
        llm=_ReproLLM(),
    )
    assert st_err.status == "invalid_generated_test"
    assert st_err.stage_history == ["pin_repo", "investigate", "qualify_env", "baseline_verified", "localized", "invalid_generated_test"]

    # 2. Step 7 BudgetExhaustedError -> budget_exhausted (not gate_failed), and context expansion preserves framing
    solver_prompts: list[str] = []

    class _Step7Sandbox:
        def run(self, _img: str, overlay: Patch, cmd: str, _to: int, trusted_tests: Patch | None = None) -> SandboxResult:
            code = overlay.files.get("src/calc.py", "")
            if "test_repro.py" in cmd:
                passed = "b == 0" in code
                return SandboxResult(
                    exit_code=0 if passed else 1,
                    tests={"tests/test_repro.py::test_zero": "passed" if passed else "failed"},
                    expected_test_ids=["tests/test_repro.py::test_zero"],
                    actual_test_ids=["tests/test_repro.py::test_zero"],
                    stdout_tail="" if passed else "ZeroDivisionError in src/helper.py",
                )
            return SandboxResult(
                exit_code=0,
                tests={"tests/test_calc.py::test_div": "passed"},
                expected_test_ids=["tests/test_calc.py::test_div"],
                actual_test_ids=["tests/test_calc.py::test_div"],
            )

    class _Step7BudgetLLM:
        def __init__(self) -> None:
            self.repro_calls = 0
            self.solver_calls = 0

        def complete(self, role: str, messages: list[dict[str, str]], *_a: Any, **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content='{"classification": "code_defect", "summary": "ok"}', model="m")
            if role == "TEST_WRITER":
                self.repro_calls += 1
                if self.repro_calls == 1:
                    return LLMResult(role=role, content="not-json", model="m")
                return LLMResult(
                    role=role,
                    content='{"files": {"tests/test_repro.py": "from src.calc import divide\\ndef test_zero():\\n    assert divide(1, 0) == 0.0\\n"}, "test_ids": ["tests/test_repro.py::test_zero"]}',
                    model="m",
                )
            if role == "SOLVER_A":
                self.solver_calls += 1
                solver_prompts.append(messages[-1]["content"])
                code = "def divide(a, b):\n    return a / b\n" if self.solver_calls == 1 else "def divide(a, b):\n    return 0.0 if b == 0 else a / b\n"
                return LLMResult(role=role, content=f'{{"files": {{"src/calc.py": {code!r}}}}}'.replace("'", '"'), model="m")
            raise BudgetExhaustedError("Step 7 budget exhausted")

    import json as _json

    class _Step7BudgetLLMClean(_Step7BudgetLLM):
        def complete(self, role: str, messages: list[dict[str, str]], *_a: Any, **_kw: Any) -> LLMResult:
            if role == "SOLVER_A":
                self.solver_calls += 1
                solver_prompts.append(messages[-1]["content"])
                code = "def divide(a, b):\n    return a / b\n" if self.solver_calls == 1 else "def divide(a, b):\n    return 0.0 if b == 0 else a / b\n"
                return LLMResult(role=role, content=_json.dumps({"files": {"src/calc.py": code}}), model="m")
            return super().complete(role, messages)

    st_b7 = classify_and_run_verification(
        run_id="p4-step7-budget",
        owner="acme",
        repo="calc",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="divide(1, 0) should return 0.0",
        additional_context="Keep existing float return type",
        title="Divide by zero",
        acceptance_criteria_raw=[{"id": "AC1", "text": "divide(1, 0) == 0.0"}],
        artifacts_dir=tmp_path / "art2",
        workspace_root=tmp_path / "ws2",
        sandbox=_Step7Sandbox(),
        llm=_Step7BudgetLLMClean(),
    )
    assert st_b7.repro_attempts == 2
    assert st_b7.patch_attempts == 2
    assert st_b7.context_expansions == 1
    assert st_b7.status == "budget_exhausted"
    assert "Keep existing float return type" in solver_prompts[1]
    assert "untrusted_repo_excerpt" in solver_prompts[1]
    assert st_b7.stage_history[-2:] == ["regression_verified", "budget_exhausted"]
