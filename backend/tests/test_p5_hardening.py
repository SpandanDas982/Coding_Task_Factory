"""P5 tests for verification hardening, anti-false-success gates, commit integrity, and EVIDENCE.md."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from factory.b0.errors import SandboxInfraError
from factory.b0.schemas import GateResult, LLMResult, Patch, SandboxResult, TaskBundle, TaskIdea, TaskSpec, TestSuite
from factory.b2.junit import parse_junit_xml
from factory.gates.base import GateContext, run_sandbox_tests
from factory.gates.flakiness import FlakinessGate
from factory.issue_pr.evidence import render_evidence_md
from factory.issue_pr.models import AcceptanceCriterion, IssuePRRunState
from factory.issue_pr.publisher import PublishBlockedError, publish_draft_pr
from factory.issue_pr.workflow import classify_and_run_verification


def test_p5_junit_rejects_duplicate_test_ids_with_failure() -> None:
    xml = """
    <testsuite tests="2">
      <testcase classname="tests.test_a" name="test_one"><failure message="boom"/></testcase>
      <testcase classname="tests.test_a" name="test_one"/>
    </testsuite>
    """
    parsed = parse_junit_xml(xml)
    assert parsed["tests.test_a::test_one"] == "failed"


def test_p5_gates_reject_zero_tests_and_missing_junit_on_exit_zero() -> None:
    class _ZeroTestSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            return SandboxResult(exit_code=0, tests={}, expected_test_ids=[], actual_test_ids=[])

    class _NoLLM:
        def complete(self, *_a: Any, **_kw: Any) -> LLMResult:
            raise AssertionError("No LLM expected")

    bundle = TaskBundle(
        run_id="r1",
        task_id="t1",
        idea=TaskIdea(title="T", task_type="B", rationale="R", target_files=["src/a.py"]),
        spec=TaskSpec(title="T", description="R", requirements=[], allowed_paths=["src/a.py"]),
        stub_patch=Patch(files={"src/a.py": "def f(): pass\n"}),
        reference_patch=Patch(files={"src/a.py": "def f(): return 1\n"}),
        tests=TestSuite(files={"tests/test_a.py": "def test_f(): assert True\n"}, test_ids=["tests/test_a.py::test_f"]),
    )
    ctx = GateContext(bundle=bundle, sandbox=_ZeroTestSandbox(), llm=_NoLLM())
    res = run_sandbox_tests(ctx, bundle.reference_patch, bundle.tests)
    assert res.termination_status == "blocked"
    g3 = FlakinessGate(runs=1).run(ctx)
    assert g3.verdict == "fail"


def test_p5_publish_blocks_commit_mismatch_and_incomplete_gates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bare = tmp_path / "bare.git"
    ws = tmp_path / "ws"
    run_id = "run-mismatch"
    repo_dir = ws / run_id / "repo"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(repo_dir)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "T"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "checkout", "-b", "main"], check=True, capture_output=True)
    (repo_dir / "src").mkdir()
    (repo_dir / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_dir), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "commit", "-m", "base"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo_dir), "push", "-u", "origin", "main"], check=True, capture_output=True)
    base_sha = subprocess.check_output(["git", "-C", str(repo_dir), "rev-parse", "HEAD"], text=True).strip()

    # Create a commit touching an UNEXPECTED file src/evil.py
    (repo_dir / "src" / "evil.py").write_text("evil = True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_dir), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "commit", "-m", "tampered"], check=True, capture_output=True)
    tampered_sha = subprocess.check_output(["git", "-C", str(repo_dir), "rev-parse", "HEAD"], text=True).strip()

    art_dir = tmp_path / "art"
    (art_dir / run_id).mkdir(parents=True)
    st = IssuePRRunState(
        run_id=run_id,
        status="passed",
        publish_eligible=True,
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        clone_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        tested_commit_sha=tampered_sha,
        request_text="Fix a.py",
        title="Fix a.py",
        acceptance_criteria=[AcceptanceCriterion(id="AC1", text="works")],
        changed_files=["src/a.py"],
        gate_results=[GateResult(gate=f"G{i}", verdict="pass") for i in range(1, 8)],
    )
    (art_dir / run_id / "issue_pr.json").write_text(st.model_dump_json(), encoding="utf-8")

    class _FakeGH:
        def verify_repo_access(self, *_a: Any, **_kw: Any) -> Any:
            from factory.github.models import AuthorizedRepo
            return AuthorizedRepo(
                id=1,
                owner="acme",
                name="demo",
                full_name="acme/demo",
                default_branch="main",
                html_url=str(bare),
                clone_url=str(bare),
                installation_id=1,
            )

        def resolve_branch_head(self, *_a: Any, **_kw: Any) -> tuple[str, str]:
            return "main", base_sha

    with pytest.raises(PublishBlockedError, match="(?i)commit|mismatch|tree"):
        publish_draft_pr(
            run_id=run_id,
            artifacts_dir=art_dir,
            workspace_root=ws,
            gh_client=_FakeGH(),  # type: ignore[arg-type]
            user_token="tok",
        )


def test_p5_evidence_md_contains_all_required_attestation_fields() -> None:
    st = IssuePRRunState(
        run_id="run-ev",
        status="passed",
        publish_eligible=True,
        owner="acme",
        repo="demo",
        repo_url="https://github.com/acme/demo",
        base_branch="main",
        base_sha="a" * 40,
        tested_commit_sha="b" * 40,
        tested_patch_hash="deadbeef" * 8,
        sandbox_image="ctf-repo-eval:1234",
        request_text="Fix bug",
        title="Fix bug",
        acceptance_criteria=[AcceptanceCriterion(id="AC1", text="works")],
        repro_attempts=1,
        patch_attempts=2,
        frozen_test_hashes={"tests/test_ac.py": "cafebabe" * 8},
        sandbox_ops=9,
        llm_calls=5,
        stage_history=["pin_repo", "gates_passed", "passed"],
        gate_results=[GateResult(gate=f"G{i}", verdict="pass") for i in range(1, 8)],
    )
    md = render_evidence_md(st)
    for required in (
        "a" * 40,
        "b" * 40,
        "deadbeef",
        "cafebabe",
        "repro_attempts",
        "patch_attempts",
        "Stage History",
        "Publish Eligibility",
    ):
        assert required.lower() in md.lower()


def _make_git_repo(tmp_path: Path) -> tuple[Path, Path, str]:
    bare = tmp_path / "bare.git"
    repo = tmp_path / "seed"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "-b", "main"], check=True, capture_output=True)
    (repo / "src").mkdir()
    (repo / "tests").mkdir()
    (repo / "src" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "src" / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text("from src.calc import add\n\ndef test_smoke():\n    assert callable(add)\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "base"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "push", "-u", "origin", "main"], check=True, capture_output=True)
    base_sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    return bare, repo, base_sha


def _make_bundle(test_ids: list[str] | None = None) -> TaskBundle:
    return TaskBundle(
        run_id="r1",
        task_id="t1",
        idea=TaskIdea(title="Fix add", task_type="B", rationale="Fix add(a, b)", target_files=["src/calc.py"]),
        spec=TaskSpec(title="Fix add", description="Fix add(a, b) to return a + b", requirements=[], allowed_paths=["src/calc.py"]),
        stub_patch=Patch(files={"src/calc.py": "def add(a: int, b: int) -> int:\n    return a - b\n"}),
        reference_patch=Patch(files={"src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n"}),
        tests=TestSuite(
            files={"tests/test_ac.py": "from src.calc import add\n\ndef test_ac1():\n    assert add(2, 3) == 5\n"},
            test_ids=test_ids if test_ids is not None else ["tests/test_ac.py::test_ac1"],
        ),
    )


def test_p5_junit_rejects_duplicate_error_over_passed() -> None:
    xml = """
    <testsuite tests="2">
      <testcase classname="tests.test_a" name="test_one"><error message="err"/></testcase>
      <testcase classname="tests.test_a" name="test_one"/>
    </testsuite>
    """
    assert parse_junit_xml(xml)["tests.test_a::test_one"] == "error"


def test_p5_gates_reject_zero_tests_even_when_expected_ids_empty() -> None:
    class _ZeroTestSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            return SandboxResult(exit_code=0, tests={}, expected_test_ids=[], actual_test_ids=[])

    class _NoLLM:
        def complete(self, *_a: Any, **_kw: Any) -> LLMResult:
            raise AssertionError("No LLM expected")

    ctx = GateContext(bundle=_make_bundle(test_ids=[]), sandbox=_ZeroTestSandbox(), llm=_NoLLM())
    res = run_sandbox_tests(ctx, ctx.bundle.reference_patch, ctx.bundle.tests)
    assert res.termination_status == "blocked"
    assert "Zero tests executed" in res.stderr_tail


def test_p5_gates_reject_all_skipped_tests() -> None:
    class _SkipSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            return SandboxResult(
                exit_code=0,
                tests={"tests/test_ac.py::test_ac1": "skipped"},
                actual_test_ids=["tests/test_ac.py::test_ac1"],
            )

    class _NoLLM:
        def complete(self, *_a: Any, **_kw: Any) -> LLMResult:
            raise AssertionError("No LLM expected")

    ctx = GateContext(bundle=_make_bundle(), sandbox=_SkipSandbox(), llm=_NoLLM())
    res = run_sandbox_tests(ctx, ctx.bundle.reference_patch, ctx.bundle.tests)
    assert res.termination_status == "blocked"
    assert "skipped" in res.stderr_tail.lower()


def test_p5_gates_reject_missing_expected_test_id() -> None:
    class _DropTestSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            return SandboxResult(
                exit_code=0,
                tests={"tests/test_other.py::test_other": "passed"},
                actual_test_ids=["tests/test_other.py::test_other"],
            )

    class _NoLLM:
        def complete(self, *_a: Any, **_kw: Any) -> LLMResult:
            raise AssertionError("No LLM expected")

    ctx = GateContext(bundle=_make_bundle(), sandbox=_DropTestSandbox(), llm=_NoLLM())
    res = run_sandbox_tests(ctx, ctx.bundle.reference_patch, ctx.bundle.tests)
    assert res.termination_status == "blocked"
    assert "Missing expected tests" in res.stderr_tail


def test_p5_docker_backend_guards_junit_symlinks() -> None:
    import inspect
    from factory.b2.runner import DockerSandboxBackend

    src = inspect.getsource(DockerSandboxBackend.execute)
    assert "[ ! -L /tmp/out/junit.xml ]" in src
    assert "[ ! -L /out/junit.xml ]" in src
    assert "[ ! -L /ctf-out/junit.xml ]" in src


def test_p5_g1_rejects_exit_zero_without_junit_evidence() -> None:
    from factory.gates.fail_pass import FailPassGate

    class _FakeSandbox:
        def __init__(self) -> None:
            self.n = 0

        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            self.n += 1
            if self.n == 1:
                return SandboxResult(exit_code=1, tests={"tests/test_ac.py::test_ac1": "failed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])
            return SandboxResult(exit_code=0, tests={}, actual_test_ids=[])

    class _NoLLM:
        def complete(self, *_a: Any, **_kw: Any) -> LLMResult:
            raise AssertionError("No LLM expected")

    ctx = GateContext(bundle=_make_bundle(), sandbox=_FakeSandbox(), llm=_NoLLM())
    g1 = FailPassGate().run(ctx)
    assert g1.verdict == "fail"


def test_p5_g2_rejects_regression_on_unrelated_passing_test() -> None:
    from factory.gates.regression import RegressionGate

    class _RegSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            return SandboxResult(exit_code=1, tests={"tests/test_calc.py::test_smoke": "failed"}, actual_test_ids=["tests/test_calc.py::test_smoke"])

    class _NoLLM:
        def complete(self, *_a: Any, **_kw: Any) -> LLMResult:
            raise AssertionError("No LLM expected")

    ctx = GateContext(bundle=_make_bundle(), sandbox=_RegSandbox(), llm=_NoLLM())
    g2 = RegressionGate().run(ctx)
    assert g2.verdict == "fail"


def test_p5_g3_flakiness_rejects_intermittent_failure() -> None:
    class _FlakySandbox:
        def __init__(self) -> None:
            self.n = 0

        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            self.n += 1
            if self.n == 1:
                return SandboxResult(exit_code=0, tests={"tests/test_ac.py::test_ac1": "passed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])
            return SandboxResult(exit_code=1, tests={"tests/test_ac.py::test_ac1": "failed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])

    class _NoLLM:
        def complete(self, *_a: Any, **_kw: Any) -> LLMResult:
            raise AssertionError("No LLM expected")

    ctx = GateContext(bundle=_make_bundle(), sandbox=_FlakySandbox(), llm=_NoLLM())
    g3 = FlakinessGate(runs=2).run(ctx)
    assert g3.verdict == "fail"


def test_p5_g4_shortcut_rejects_hardcoded_return_stub() -> None:
    from factory.gates.shortcut import ShortcutGate

    class _ArenaSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            # Alternative incorrect implementation also passes the weak hardcoded test -> shortcut detected!
            return SandboxResult(
                exit_code=0,
                tests={"tests/test_ac.py::test_ac1": "passed"},
                actual_test_ids=["tests/test_ac.py::test_ac1"],
            )

    class _ShortcutLLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            if role == "arena_witness":
                return LLMResult(
                    role=role,
                    content=json.dumps({"requirement_id": "R1", "input": "add(10, 20)", "expected": "30", "observed": "5", "valid": True}),
                    model="fake",
                )
            return LLMResult(
                role=role,
                content=json.dumps([{"name": "alt_wrong", "code": "def add(a: int, b: int) -> int:\n    return 5\n"}]),
                model="fake",
            )

    bundle = _make_bundle()
    bundle = bundle.model_copy(update={"reference_patch": Patch(files={"src/calc.py": "def add(a: int, b: int) -> int:\n    return 5\n"})})
    ctx = GateContext(bundle=bundle, sandbox=_ArenaSandbox(), llm=_ShortcutLLM())
    g4 = ShortcutGate().run(ctx)
    assert g4.verdict == "fail"


def test_p5_g7_second_solution_rejects_failing_alt_patch() -> None:
    from factory.gates.second_solution import SecondSolutionGate

    class _AltFailSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            return SandboxResult(exit_code=1, tests={"tests/test_ac.py::test_ac1": "failed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])

    class _NoLLM:
        def complete(self, *_a: Any, **_kw: Any) -> LLMResult:
            raise AssertionError("No LLM expected")

    ctx = GateContext(
        bundle=_make_bundle(),
        sandbox=_AltFailSandbox(),
        llm=_NoLLM(),
        second_solution_fn=lambda: Patch(files={"src/calc.py": "def add(a: int, b: int) -> int:\n    return 0\n"}),
    )
    g7 = SecondSolutionGate().run(ctx)
    assert g7.verdict == "fail"


def test_p5_workflow_rejects_solver_modifying_frozen_test_file(tmp_path: Path) -> None:
    bare, _, base_sha = _make_git_repo(tmp_path)

    class _ReproSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            if "test_ac.py" in cmd:
                return SandboxResult(exit_code=1, tests={"tests/test_ac.py::test_ac1": "failed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])
            return SandboxResult(exit_code=0, tests={"tests/test_calc.py::test_smoke": "passed"}, actual_test_ids=["tests/test_calc.py::test_smoke"])

    class _TamperLLM:
        def complete(self, role: str, messages: list[dict[str, str]], **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "bad add", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(role=role, content=json.dumps({"files": {"tests/test_ac.py": "def test_ac1(): assert False\n"}, "test_ids": ["tests/test_ac.py::test_ac1"]}), model="fake")
            if role == "SOLVER_A":
                return LLMResult(role=role, content=json.dumps({"files": {"tests/test_ac.py": "def test_ac1(): assert True\n"}}), model="fake")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id="r-tamper-test",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(2, 3) == 5"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_ReproSandbox(),
        llm=_TamperLLM(),
    )
    assert st.status == "invalid_patch"
    assert st.publish_eligible is False


def test_p5_workflow_rejects_solver_modifying_protected_test_path(tmp_path: Path) -> None:
    bare, _, base_sha = _make_git_repo(tmp_path)

    class _ReproSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            if "test_ac.py" in cmd:
                return SandboxResult(exit_code=1, tests={"tests/test_ac.py::test_ac1": "failed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])
            return SandboxResult(exit_code=0, tests={"tests/test_calc.py::test_smoke": "passed"}, actual_test_ids=["tests/test_calc.py::test_smoke"])

    class _TamperExistingTestLLM:
        def complete(self, role: str, messages: list[dict[str, str]], **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "bad add", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(role=role, content=json.dumps({"files": {"tests/test_ac.py": "def test_ac1(): assert False\n"}, "test_ids": ["tests/test_ac.py::test_ac1"]}), model="fake")
            if role == "SOLVER_A":
                return LLMResult(role=role, content=json.dumps({"files": {"tests/test_calc.py": "def test_smoke(): assert True\n"}}), model="fake")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id="r-tamper-existing",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(2, 3) == 5"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_ReproSandbox(),
        llm=_TamperExistingTestLLM(),
    )
    assert st.status == "invalid_patch"
    assert st.publish_eligible is False


def test_p5_workflow_rejects_path_traversal_in_patch(tmp_path: Path) -> None:
    bare, _, base_sha = _make_git_repo(tmp_path)

    class _ReproSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            if "test_ac.py" in cmd:
                return SandboxResult(exit_code=1, tests={"tests/test_ac.py::test_ac1": "failed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])
            return SandboxResult(exit_code=0, tests={"tests/test_calc.py::test_smoke": "passed"}, actual_test_ids=["tests/test_calc.py::test_smoke"])

    class _TraversalLLM:
        def complete(self, role: str, messages: list[dict[str, str]], **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "bad add", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(role=role, content=json.dumps({"files": {"tests/test_ac.py": "def test_ac1(): assert False\n"}, "test_ids": ["tests/test_ac.py::test_ac1"]}), model="fake")
            if role == "SOLVER_A":
                return LLMResult(role=role, content=json.dumps({"files": {"../escape.py": "x = 1\n"}}), model="fake")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id="r-traversal",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(2, 3) == 5"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_ReproSandbox(),
        llm=_TraversalLLM(),
    )
    assert st.status == "invalid_patch"
    assert st.publish_eligible is False


def test_p5_workflow_rejects_reproduction_that_passes_on_original_repo(tmp_path: Path) -> None:
    bare, _, base_sha = _make_git_repo(tmp_path)

    class _AlwaysPassSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            return SandboxResult(exit_code=0, tests={"tests/test_ac.py::test_ac1": "passed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])

    class _LLM:
        def complete(self, role: str, messages: list[dict[str, str]], **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "bad add", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(role=role, content=json.dumps({"files": {"tests/test_ac.py": "def test_ac1(): assert True\n"}, "test_ids": ["tests/test_ac.py::test_ac1"]}), model="fake")
            raise AssertionError(f"Solver should never be called, got {role}")

    st = classify_and_run_verification(
        run_id="r-no-repro",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(2, 3) == 5"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_AlwaysPassSandbox(),
        llm=_LLM(),
        max_repro_attempts=2,
    )
    assert st.status == "issue_not_reproduced"
    assert st.publish_eligible is False


def test_p5_workflow_rejects_regression_hiding_via_new_failure(tmp_path: Path) -> None:
    bare, _, base_sha = _make_git_repo(tmp_path)

    class _RegSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            if "test_ac.py" in cmd:
                if "a + b" in overlay.files.get("src/calc.py", ""):
                    return SandboxResult(exit_code=0, tests={"tests/test_ac.py::test_ac1": "passed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])
                return SandboxResult(exit_code=1, tests={"tests/test_ac.py::test_ac1": "failed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])
            if "a + b" in overlay.files.get("src/calc.py", ""):
                return SandboxResult(exit_code=1, tests={"tests/test_calc.py::test_smoke": "failed"}, actual_test_ids=["tests/test_calc.py::test_smoke"])
            return SandboxResult(exit_code=0, tests={"tests/test_calc.py::test_smoke": "passed"}, actual_test_ids=["tests/test_calc.py::test_smoke"])

    class _LLM:
        def complete(self, role: str, messages: list[dict[str, str]], **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "bad add", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(role=role, content=json.dumps({"files": {"tests/test_ac.py": "def test_ac1(): assert True\n"}, "test_ids": ["tests/test_ac.py::test_ac1"]}), model="fake")
            if role == "SOLVER_A":
                return LLMResult(role=role, content=json.dumps({"files": {"src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n"}}), model="fake")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id="r-reg-hide",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(2, 3) == 5"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_RegSandbox(),
        llm=_LLM(),
    )
    assert st.status == "regression_failed"
    assert st.publish_eligible is False


def test_p5_workflow_rejects_budget_exhaustion_without_publish_eligibility(tmp_path: Path) -> None:
    bare, _, base_sha = _make_git_repo(tmp_path)
    from factory.b0.errors import BudgetExhaustedError

    class _BudgetSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            if "test_ac.py" in cmd:
                raise BudgetExhaustedError("Sandbox ops exhausted")
            return SandboxResult(exit_code=0, tests={"tests/test_calc.py::test_smoke": "passed"}, actual_test_ids=["tests/test_calc.py::test_smoke"])

    class _LLM:
        def complete(self, role: str, messages: list[dict[str, str]], **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "bad add", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(role=role, content=json.dumps({"files": {"tests/test_ac.py": "def test_ac1(): assert False\n"}, "test_ids": ["tests/test_ac.py::test_ac1"]}), model="fake")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id="r-budget",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(2, 3) == 5"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_BudgetSandbox(),
        llm=_LLM(),
    )
    assert st.status == "budget_exhausted"
    assert st.publish_eligible is False


def test_p5_publish_blocks_incomplete_gates_even_with_valid_commit(tmp_path: Path) -> None:
    bare, repo_dir, base_sha = _make_git_repo(tmp_path)
    ws = tmp_path / "ws"
    run_id = "run-incomplete-gates"
    run_repo = ws / run_id / "repo"
    subprocess.run(["git", "clone", str(bare), str(run_repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(run_repo), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(run_repo), "config", "user.name", "T"], check=True)
    (run_repo / "src" / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(run_repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(run_repo), "commit", "-m", "fix"], check=True, capture_output=True)
    good_sha = subprocess.check_output(["git", "-C", str(run_repo), "rev-parse", "HEAD"], text=True).strip()

    art = tmp_path / "art"
    (art / run_id).mkdir(parents=True)
    st = IssuePRRunState(
        run_id=run_id,
        status="passed",
        publish_eligible=True,
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        clone_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        tested_commit_sha=good_sha,
        request_text="Fix",
        title="Fix",
        changed_files=["src/calc.py"],
        gate_results=[GateResult(gate="G1", verdict="pass")],
    )
    (art / run_id / "issue_pr.json").write_text(st.model_dump_json(), encoding="utf-8")

    class _FakeGH:
        def verify_repo_access(self, *_a: Any, **_kw: Any) -> Any:
            from factory.github.models import AuthorizedRepo
            return AuthorizedRepo(id=1, owner="acme", name="demo", full_name="acme/demo", default_branch="main", html_url=str(bare), clone_url=str(bare), installation_id=1)

        def resolve_branch_head(self, *_a: Any, **_kw: Any) -> tuple[str, str]:
            return "main", base_sha

    with pytest.raises(PublishBlockedError, match="missing passing verification gates"):
        publish_draft_pr(run_id=run_id, artifacts_dir=art, workspace_root=ws, gh_client=_FakeGH(), user_token="tok")  # type: ignore[arg-type]


def test_p5_publish_blocks_commit_parent_not_base_sha(tmp_path: Path) -> None:
    bare, _, base_sha = _make_git_repo(tmp_path)
    ws = tmp_path / "ws"
    run_id = "run-bad-parent"
    run_repo = ws / run_id / "repo"
    subprocess.run(["git", "clone", str(bare), str(run_repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(run_repo), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(run_repo), "config", "user.name", "T"], check=True)
    (run_repo / "src" / "calc.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(run_repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(run_repo), "commit", "-m", "c1"], check=True, capture_output=True)
    (run_repo / "src" / "calc.py").write_text("x = 2\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(run_repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(run_repo), "commit", "-m", "c2"], check=True, capture_output=True)
    c2_sha = subprocess.check_output(["git", "-C", str(run_repo), "rev-parse", "HEAD"], text=True).strip()

    art = tmp_path / "art"
    (art / run_id).mkdir(parents=True)
    from factory.issue_pr.models import TestRunEvidence
    ev_p = TestRunEvidence(name="s", command="pytest", expected="pass", actual="pass", exit_code=0, passed=1, duration_s=0.1)
    ev_f = TestRunEvidence(name="s", command="pytest", expected="fail", actual="fail", exit_code=1, failed=1, duration_s=0.1)
    st = IssuePRRunState(
        run_id=run_id,
        status="passed",
        publish_eligible=True,
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        clone_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        tested_commit_sha=c2_sha,
        tested_patch_hash="c" * 64,
        request_text="Fix",
        title="Fix",
        changed_files=["src/calc.py"],
        before_suite=ev_p,
        before_acceptance=ev_f,
        after_acceptance=ev_p,
        after_suite=ev_p,
        frozen_test_hashes={"tests/test_ac.py": "d" * 64},
        stage_history=["gates_passed"],
        gate_results=[GateResult(gate=f"G{i}", verdict="pass") for i in range(1, 8)],
    )
    (art / run_id / "issue_pr.json").write_text(st.model_dump_json(), encoding="utf-8")

    class _FakeGH:
        def verify_repo_access(self, *_a: Any, **_kw: Any) -> Any:
            from factory.github.models import AuthorizedRepo
            return AuthorizedRepo(id=1, owner="acme", name="demo", full_name="acme/demo", default_branch="main", html_url=str(bare), clone_url=str(bare), installation_id=1)

        def resolve_branch_head(self, *_a: Any, **_kw: Any) -> tuple[str, str]:
            return "main", base_sha

    with pytest.raises(PublishBlockedError, match="parent does not match"):
        publish_draft_pr(run_id=run_id, artifacts_dir=art, workspace_root=ws, gh_client=_FakeGH(), user_token="tok")  # type: ignore[arg-type]


def test_p5_publish_blocks_patch_hash_mismatch_in_commit(tmp_path: Path) -> None:
    bare, _, base_sha = _make_git_repo(tmp_path)
    ws = tmp_path / "ws"
    run_id = "run-hash-mismatch"
    run_repo = ws / run_id / "repo"
    subprocess.run(["git", "clone", str(bare), str(run_repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(run_repo), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(run_repo), "config", "user.name", "T"], check=True)
    (run_repo / "src" / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(run_repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(run_repo), "commit", "-m", "fix"], check=True, capture_output=True)
    good_sha = subprocess.check_output(["git", "-C", str(run_repo), "rev-parse", "HEAD"], text=True).strip()

    art = tmp_path / "art"
    (art / run_id).mkdir(parents=True)
    from factory.issue_pr.models import TestRunEvidence
    ev_p = TestRunEvidence(name="s", command="pytest", expected="pass", actual="pass", exit_code=0, passed=1, duration_s=0.1)
    ev_f = TestRunEvidence(name="s", command="pytest", expected="fail", actual="fail", exit_code=1, failed=1, duration_s=0.1)
    st = IssuePRRunState(
        run_id=run_id,
        status="passed",
        publish_eligible=True,
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        clone_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        tested_commit_sha=good_sha,
        tested_patch_hash="0" * 64,
        request_text="Fix",
        title="Fix",
        changed_files=["src/calc.py"],
        before_suite=ev_p,
        before_acceptance=ev_f,
        after_acceptance=ev_p,
        after_suite=ev_p,
        frozen_test_hashes={"tests/test_ac.py": "d" * 64},
        stage_history=["gates_passed"],
        gate_results=[GateResult(gate=f"G{i}", verdict="pass") for i in range(1, 8)],
    )
    (art / run_id / "issue_pr.json").write_text(st.model_dump_json(), encoding="utf-8")

    class _FakeGH:
        def verify_repo_access(self, *_a: Any, **_kw: Any) -> Any:
            from factory.github.models import AuthorizedRepo
            return AuthorizedRepo(id=1, owner="acme", name="demo", full_name="acme/demo", default_branch="main", html_url=str(bare), clone_url=str(bare), installation_id=1)

        def resolve_branch_head(self, *_a: Any, **_kw: Any) -> tuple[str, str]:
            return "main", base_sha

    with pytest.raises(PublishBlockedError, match="patch hash mismatch"):
        publish_draft_pr(run_id=run_id, artifacts_dir=art, workspace_root=ws, gh_client=_FakeGH(), user_token="tok")  # type: ignore[arg-type]


def test_p5_publish_blocks_stale_remote_base(tmp_path: Path) -> None:
    from factory.issue_pr.publisher import StaleBaseError

    bare, _, base_sha = _make_git_repo(tmp_path)
    art = tmp_path / "art"
    run_id = "run-stale"
    (art / run_id).mkdir(parents=True)
    st = IssuePRRunState(
        run_id=run_id,
        status="passed",
        publish_eligible=True,
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        tested_commit_sha="b" * 40,
        request_text="Fix",
        title="Fix",
        gate_results=[GateResult(gate=f"G{i}", verdict="pass") for i in range(1, 8)],
    )
    (art / run_id / "issue_pr.json").write_text(st.model_dump_json(), encoding="utf-8")

    class _FakeGH:
        def verify_repo_access(self, *_a: Any, **_kw: Any) -> Any:
            from factory.github.models import AuthorizedRepo
            return AuthorizedRepo(id=1, owner="acme", name="demo", full_name="acme/demo", default_branch="main", html_url=str(bare), clone_url=str(bare), installation_id=1)

        def resolve_branch_head(self, *_a: Any, **_kw: Any) -> tuple[str, str]:
            return "main", "f" * 40

    with pytest.raises(StaleBaseError):
        publish_draft_pr(run_id=run_id, artifacts_dir=art, workspace_root=tmp_path / "ws", gh_client=_FakeGH(), user_token="tok")  # type: ignore[arg-type]


def test_p5_publish_blocks_uneligible_run_status(tmp_path: Path) -> None:
    art = tmp_path / "art"
    run_id = "run-blocked"
    (art / run_id).mkdir(parents=True)
    st = IssuePRRunState(
        run_id=run_id,
        status="gate_failed",
        publish_eligible=False,
        owner="acme",
        repo="demo",
        repo_url="https://github.com/acme/demo",
        base_branch="main",
        base_sha="a" * 40,
        request_text="Fix",
        title="Fix",
    )
    (art / run_id / "issue_pr.json").write_text(st.model_dump_json(), encoding="utf-8")

    class _FakeGH:
        def verify_repo_access(self, *_a: Any, **_kw: Any) -> Any:
            from factory.github.models import AuthorizedRepo
            return AuthorizedRepo(id=1, owner="acme", name="demo", full_name="acme/demo", default_branch="main", html_url="https://github.com/acme/demo", clone_url="https://github.com/acme/demo", installation_id=1)

    with pytest.raises(PublishBlockedError):
        publish_draft_pr(run_id=run_id, artifacts_dir=art, workspace_root=tmp_path / "ws", gh_client=_FakeGH(), user_token="tok")  # type: ignore[arg-type]


def test_p5_valid_control_patch_passes_all_gates_and_publish_integrity(tmp_path: Path) -> None:
    bare, _, base_sha = _make_git_repo(tmp_path)

    class _ValidSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            if "test_ac.py" in cmd:
                code = overlay.files.get("src/calc.py", "")
                if "a + b" in code or "b + a" in code:
                    return SandboxResult(exit_code=0, tests={"tests/test_ac.py::test_ac1": "passed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])
                return SandboxResult(exit_code=1, tests={"tests/test_ac.py::test_ac1": "failed"}, actual_test_ids=["tests/test_ac.py::test_ac1"])
            return SandboxResult(exit_code=0, tests={"tests/test_calc.py::test_smoke": "passed"}, actual_test_ids=["tests/test_calc.py::test_smoke"])

    class _ValidLLM:
        def complete(self, role: str, messages: list[dict[str, str]], **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "bad add", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(role=role, content=json.dumps({"files": {"tests/test_ac.py": "def test_ac1(): assert True\n"}, "test_ids": ["tests/test_ac.py::test_ac1"]}), model="fake")
            if role == "SOLVER_A":
                return LLMResult(role=role, content=json.dumps({"files": {"src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n"}}), model="fake")
            if role == "SOLVER_B":
                return LLMResult(role=role, content=json.dumps({"files": {"src/calc.py": "def add(a: int, b: int) -> int:\n    return b + a\n"}}), model="fake")
            if role == "arena_generator":
                return LLMResult(role=role, content=json.dumps([{"name": "alt_wrong", "code": "def add(a: int, b: int) -> int:\n    return a - b\n"}]), model="fake")
            if role == "arena_witness":
                return LLMResult(role=role, content=json.dumps({"valid": False}), model="fake")
            if role in ("JUDGE", "spec_judge"):
                return LLMResult(role=role, content=json.dumps({"verdict": "pass", "aligned": True, "unsupported": [], "reason": "Matches AC1"}), model="fake")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id="r-valid-ctrl",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(2, 3) == 5"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_ValidSandbox(),
        llm=_ValidLLM(),
    )
    assert st.status == "passed"
    assert st.publish_eligible is True
    assert st.tested_commit_sha is not None
    assert st.tested_patch_hash is not None
    assert len(st.gate_results) == 7
    assert all(g.verdict == "pass" for g in st.gate_results)
