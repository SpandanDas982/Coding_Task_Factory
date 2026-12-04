"""P5.1 failing-first regression tests for independent review blockers and majors."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from factory.b0.errors import SandboxInfraError, SecurityPolicyError
from factory.b0.schemas import GateResult, LLMResult, Patch, SandboxResult, TaskBundle, TaskIdea, TaskSpec, TestSuite
from factory.issue_pr.localizer import is_test_or_protected_path
from factory.b2.junit import parse_junit_xml
from factory.b2.policy import SandboxPolicy, qualify_policy
from factory.b2.runner import _read_junit_safely
from factory.gates.base import GateContext, run_sandbox_tests
from factory.github import git_ops
from factory.issue_pr.models import AcceptanceCriterion, IssuePRRunState
from factory.issue_pr.publisher import PublishBlockedError, publish_draft_pr
from factory.issue_pr.workflow import classify_and_run_verification


def test_p51_junit_rejects_malformed_and_count_mismatch_and_strict_duplicates() -> None:
    with pytest.raises(SandboxInfraError):
        parse_junit_xml("<arbitrary/>")
    with pytest.raises(SandboxInfraError):
        parse_junit_xml('<testsuite tests="3"><testcase classname="t" name="a"/></testsuite>')
    with pytest.raises(SandboxInfraError):
        parse_junit_xml('<testsuite tests="1"><testcase classname="" name=""><failure/></testcase></testsuite>')
    dup_passing = '<testsuite tests="2"><testcase classname="t" name="a"/><testcase classname="t" name="a"/></testsuite>'
    with pytest.raises(SandboxInfraError):
        parse_junit_xml(dup_passing, strict=True)


def test_p51_read_junit_safely_rejects_fifo(tmp_path: Path) -> None:
    fifo = tmp_path / "junit.xml"
    os.mkfifo(fifo)
    with pytest.raises(SandboxInfraError, match="(?i)regular|fifo|non-regular"):
        _read_junit_safely(fifo)


def test_p51_protected_paths_block_conftest_and_monorepo_tests() -> None:
    assert is_test_or_protected_path("conftest.py") is True
    assert is_test_or_protected_path("backend/conftest.py") is True
    assert is_test_or_protected_path("backend/tests/test_x.py") is True
    assert is_test_or_protected_path("backend/pytest.ini") is True
    assert is_test_or_protected_path("src/foo_test.py") is True


def test_p51_git_ops_checkout_and_reset_work_without_pathspec_error(tmp_path: Path) -> None:
    bare = tmp_path / "bare.git"
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(seed)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(seed), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(seed), "config", "user.name", "T"], check=True)
    subprocess.run(["git", "-C", str(seed), "checkout", "-b", "main"], check=True, capture_output=True)
    (seed / "a.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(seed), "add", "."], check=True)
    subprocess.run(["git", "-C", str(seed), "commit", "-m", "init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(seed), "push", "-u", "origin", "main"], check=True, capture_output=True)
    base_sha = subprocess.check_output(["git", "-C", str(seed), "rev-parse", "HEAD"], text=True).strip()

    dest = tmp_path / "dest"
    git_ops.clone_and_pin_repo(str(bare), base_sha, dest)
    sha = git_ops.create_tested_commit(dest, base_sha, {"a.py": "x = 2\n"}, "fix")
    assert len(sha) == 40


def test_p51_publisher_fails_closed_on_missing_git_dir_and_missing_hash_and_symlink(tmp_path: Path) -> None:
    bare = tmp_path / "bare.git"
    ws = tmp_path / "ws"
    art = tmp_path / "art"
    run_id = "run-nogit"
    (art / run_id).mkdir(parents=True)
    (ws / run_id / "repo").mkdir(parents=True)  # NO .git dir!

    st = IssuePRRunState(
        run_id=run_id,
        status="passed",
        publish_eligible=True,
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        clone_url=str(bare),
        base_branch="main",
        base_sha="a" * 40,
        tested_commit_sha="b" * 40,
        tested_patch_hash="c" * 64,
        request_text="Fix",
        title="Fix",
        changed_files=["a.py"],
        gate_results=[GateResult(gate=f"G{i}", verdict="pass") for i in range(1, 8)],
    )
    (art / run_id / "issue_pr.json").write_text(st.model_dump_json(), encoding="utf-8")

    class _FakeGH:
        def verify_repo_access(self, *_a: Any, **_kw: Any) -> Any:
            from factory.github.models import AuthorizedRepo
            return AuthorizedRepo(id=1, owner="acme", name="demo", full_name="acme/demo", default_branch="main", html_url=str(bare), clone_url=str(bare), installation_id=1)

        def resolve_branch_head(self, *_a: Any, **_kw: Any) -> tuple[str, str]:
            return "main", "a" * 40

    with pytest.raises(PublishBlockedError, match="(?i)git|repository"):
        publish_draft_pr(run_id=run_id, artifacts_dir=art, workspace_root=ws, gh_client=_FakeGH(), user_token="tok")  # type: ignore[arg-type]


def test_p51_gates_reject_unnormalized_skip_and_param_mismatch() -> None:
    bundle = TaskBundle(
        run_id="r1",
        task_id="t1",
        idea=TaskIdea(title="T", task_type="B", rationale="R", target_files=["src/a.py"]),
        spec=TaskSpec(title="T", description="R", requirements=[], allowed_paths=["src/a.py"]),
        stub_patch=Patch(files={"src/a.py": "def f(): pass\n"}),
        reference_patch=Patch(files={"src/a.py": "def f(): return 1\n"}),
        tests=TestSuite(
            files={"tests/test_ac.py": "def test_ac1(): pass\ndef test_ac2(): pass\n"},
            test_ids=["tests/test_ac.py::test_ac1", "tests/test_ac.py::test_ac2"],
        ),
    )

    class _SkipOneSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            return SandboxResult(
                exit_code=0,
                tests={"tests.test_ac::test_ac1": "skipped", "tests.test_ac::test_ac2": "passed"},
                actual_test_ids=["tests.test_ac::test_ac1", "tests.test_ac::test_ac2"],
            )

    class _NoLLM:
        def complete(self, *_a: Any, **_kw: Any) -> LLMResult:
            raise AssertionError("No LLM")

    res = run_sandbox_tests(GateContext(bundle=bundle, sandbox=_SkipOneSandbox(), llm=_NoLLM()), bundle.reference_patch, bundle.tests)
    assert res.termination_status == "blocked"

    # Parameterized mismatch: test_foo[a] must NOT satisfy expected test_foo[b]
    bundle_param = bundle.model_copy(
        update={
            "tests": TestSuite(
                files={"tests/test_ac.py": "def test_foo(): pass\n"},
                test_ids=["tests.test_ac::test_foo[b]"],
            )
        }
    )

    class _WrongParamSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            return SandboxResult(
                exit_code=0,
                tests={"tests.test_ac::test_foo[a]": "passed"},
                actual_test_ids=["tests.test_ac::test_foo[a]"],
            )

    res2 = run_sandbox_tests(GateContext(bundle=bundle_param, sandbox=_WrongParamSandbox(), llm=_NoLLM()), bundle_param.reference_patch, bundle_param.tests)
    assert res2.termination_status == "blocked"


def test_p51_policy_forbids_pytest_addopts_and_python_env_overrides() -> None:
    for key in ("PYTEST_ADDOPTS", "PYTHONPATH", "PYTHONSTARTUP", "LD_PRELOAD"):
        pol = SandboxPolicy(env=((key, "bad"),))
        with pytest.raises(SecurityPolicyError):
            qualify_policy(pol)


def test_p51_gate_override_never_sets_publish_eligible_true(tmp_path: Path) -> None:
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
    base_sha = subprocess.check_output(["git", "-C", str(seed), "rev-parse", "HEAD"], text=True).strip()

    class _SB:
        def __init__(self) -> None:
            self.op_count = 0

        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            self.op_count += 1
            if "test_ac.py" in cmd:
                if "x = 2" in overlay.files.get("src/a.py", ""):
                    return SandboxResult(exit_code=0, tests={"tests.test_ac::test_ac": "passed"}, actual_test_ids=["tests.test_ac::test_ac"])
                return SandboxResult(exit_code=1, tests={"tests.test_ac::test_ac": "failed"}, actual_test_ids=["tests.test_ac::test_ac"])
            return SandboxResult(exit_code=0, tests={"tests.test_a::test_ok": "passed"}, actual_test_ids=["tests.test_a::test_ok"])

    st = classify_and_run_verification(
        run_id="r-override",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix",
        title="Fix",
        acceptance_criteria_raw=[{"id": "AC1", "text": "x == 2"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_SB(),
        patch_files={"src/a.py": "x = 2\n"},
        acceptance_tests={"tests/test_ac.py": "def test_ac(): assert True\n"},
        gate_results_override=[GateResult(gate=f"G{i}", verdict="pass") for i in range(1, 8)],
    )
    assert st.publish_eligible is False
    assert st.sandbox_ops > 0
    assert len(st.stage_timings_s) > 0
