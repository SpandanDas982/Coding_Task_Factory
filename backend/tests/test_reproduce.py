"""Tests for factory reproduce command."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from factory.b0.schemas import (
    Patch,
    Requirement,
    SandboxResult,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.cli import main
from factory.reproduce import reproduce_task
from factory.storage.store import FileStore


class _FakeRunner:
    def __init__(self, handler=None) -> None:
        self._handler = handler
        self.calls: list[dict] = []

    def run(
        self,
        image: str,
        overlay: Patch,
        cmd: str,
        timeout_s: int,
        trusted_tests: Patch | None = None,
    ) -> SandboxResult:
        self.calls.append({"image": image, "overlay": overlay, "cmd": cmd, "trusted_tests": trusted_tests})
        if self._handler is not None:
            return self._handler(image, overlay, cmd, timeout_s, trusted_tests)
        return SandboxResult(exit_code=0, tests={"tests/test_secret_check.py::test_secret": "passed"})


def _save_fixture_task(
    artifacts_dir: Path,
    run_id: str,
    task_id: str,
    task_type: str,
) -> Path:
    store = FileStore(artifacts_dir)
    bundle = TaskBundle(
        task_id=task_id,
        run_id=run_id,
        task_type=task_type,
        idea=TaskIdea(
            candidate_id="cand-1",
            task_type=task_type,
            title="Fixture task",
            rationale="Fixture rationale",
            target_files=["src/mod.py"],
        ),
        spec=TaskSpec(
            task_id=task_id,
            title="Fixture task",
            description="Check coupon behavior",
            requirements=[Requirement(id="R1", text="expired coupon raises ValueError")],
        ),
        stub_patch=Patch(files={"src/mod.py": "def f():\n    return 0\n"}),
        reference_patch=Patch(files={"src/mod.py": "def f():\n    return 1\n"}),
        tests=TestSuite(
            files={"tests/test_secret_check.py": "def test_secret():\n    assert f() == 1  # SECRET_BODY_MARKER\n"},
            expected_node_ids=["tests/test_secret_check.py::test_secret"],
        ),
    )
    store.save_task(bundle, run_id=run_id)
    return artifacts_dir / run_id / "tasks" / task_id / "passport.json"


def test_reproduce_type_b_fixture_success_and_privacy(tmp_path: Path) -> None:
    artifacts_dir = tmp_path / "artifacts"
    passport_path = _save_fixture_task(artifacts_dir, "run-b", "task-001", "B")

    def fake_handler(image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None) -> SandboxResult:
        if "src/mod.py" in overlay.files and "return 1" in overlay.files["src/mod.py"]:
            return SandboxResult(
                exit_code=0,
                tests={"t1": "passed", "t2": "passed"},
                actual_test_ids=["t1", "t2"],
            )
        return SandboxResult(
            exit_code=1,
            tests={"t1": "passed", "t2": "failed"},
            actual_test_ids=["t1", "t2"],
        )

    runner = _FakeRunner(handler=fake_handler)
    result = reproduce_task(
        passport_path=passport_path,
        runner=runner,
        image="py312-fixture",
        test_cmd="pytest -q",
    )
    assert result["ok"] is True
    assert result["task_type"] == "B"
    assert result["upstream"]["failed"] == 1
    assert result["reference"]["passed"] == 2
    assert "SECRET_BODY_MARKER" not in json.dumps(result)


def test_reproduce_type_a_fixture_success(tmp_path: Path) -> None:
    artifacts_dir = tmp_path / "artifacts"
    passport_path = _save_fixture_task(artifacts_dir, "run-a", "task-001", "A")

    def fake_handler(image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None) -> SandboxResult:
        return SandboxResult(
            exit_code=0,
            tests={"t1": "passed", "t2": "passed", "t3": "passed"},
            actual_test_ids=["t1", "t2", "t3"],
        )

    runner = _FakeRunner(handler=fake_handler)
    result = reproduce_task(
        passport_path=passport_path,
        runner=runner,
        image="py312-fixture",
        test_cmd="pytest -q",
    )
    assert result["ok"] is True
    assert result["task_type"] == "A"
    assert result["upstream"]["passed"] == 3
    assert result["reference"]["passed"] == 3


def test_reproduce_tampered_passport_fails(tmp_path: Path) -> None:
    artifacts_dir = tmp_path / "artifacts"
    passport_path = _save_fixture_task(artifacts_dir, "run-tamper", "task-001", "B")
    # Tamper with saved hidden test file
    test_file = passport_path.parent / "hidden_tests" / "tests" / "test_secret_check.py"
    test_file.write_text("def test_secret():\n    assert True\n", encoding="utf-8")

    runner = _FakeRunner()
    result = reproduce_task(
        passport_path=passport_path,
        runner=runner,
        image="py312-fixture",
        test_cmd="pytest -q",
    )
    assert result["ok"] is False
    assert result["passport_valid"] is False
    assert len(runner.calls) == 0


def test_reproduce_type_b_mismatch_returns_nonzero(tmp_path: Path) -> None:
    artifacts_dir = tmp_path / "artifacts"
    passport_path = _save_fixture_task(artifacts_dir, "run-mismatch", "task-001", "B")

    # Upstream unexpectedly passes all tests for Type B
    def fake_handler(image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None) -> SandboxResult:
        return SandboxResult(exit_code=0, tests={"t1": "passed"}, actual_test_ids=["t1"])

    runner = _FakeRunner(handler=fake_handler)
    result = reproduce_task(
        passport_path=passport_path,
        runner=runner,
        image="py312-fixture",
        test_cmd="pytest -q",
    )
    assert result["ok"] is False


def test_reproduce_cli_tampered_exits_nonzero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    artifacts_dir = tmp_path / "artifacts"
    passport_path = _save_fixture_task(artifacts_dir, "run-cli", "task-001", "B")
    test_file = passport_path.parent / "hidden_tests" / "tests" / "test_secret_check.py"
    test_file.write_text("tampered", encoding="utf-8")

    rc = main(["reproduce", str(passport_path)])
    assert rc != 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False
    assert out["passport_valid"] is False


def test_default_runner_and_image_constructs_overlay_runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from factory.b0.schemas import RunManifest, RunSummary
    from factory.reproduce import _default_runner_and_image

    artifacts_dir = tmp_path / "artifacts"
    store = FileStore(artifacts_dir)
    store.save_run(
        RunManifest(run_id="run-def", repo_sha="a" * 40, provider_identity="docker", runtime_identity="ctf-img:1"),
        RunSummary(run_id="run-def"),
    )
    passport_path = _save_fixture_task(artifacts_dir, "run-def", "task-001", "B")
    bundle = store.load_task("run-def", "task-001")

    ws = tmp_path / "ws"
    checkout = ws / f"reproduce-{'a' * 12}"
    (checkout / "src").mkdir(parents=True)
    (checkout / "src" / "mod.py").write_text("def f(): return 0\n", encoding="utf-8")

    monkeypatch.setenv("SANDBOX_PROVIDER", "docker")
    runner, image = _default_runner_and_image(
        task_dir=passport_path.parent,
        bundle=bundle,
        workspace_root=ws,
        repo_url="https://github.com/example/repo",
    )
    assert image == "ctf-img:1"
    assert runner.base_files["src/mod.py"] == "def f(): return 0\n"
