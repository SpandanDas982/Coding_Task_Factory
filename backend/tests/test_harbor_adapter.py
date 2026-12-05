"""Tests for Harbor 0.25.x task exporter and reward calculation."""

from __future__ import annotations

import json
from pathlib import Path

from factory.b0.schemas import Patch, Requirement, Signature, TaskBundle, TaskIdea, TaskSpec, TestSuite
from factory.harbor import compute_harbor_reward, export_harbor_task


def test_compute_harbor_reward_enforces_regressions_and_infra_errors() -> None:
    assert compute_harbor_reward(feature_passed=2, feature_total=2, regression_failed=0, infra_error=False) == 1.0
    assert compute_harbor_reward(feature_passed=1, feature_total=2, regression_failed=0, infra_error=False) == 0.0
    assert compute_harbor_reward(feature_passed=2, feature_total=2, regression_failed=1, infra_error=False) == 0.0
    assert compute_harbor_reward(feature_passed=2, feature_total=2, regression_failed=0, infra_error=True) == 0.0


def test_export_harbor_task_generates_required_package(tmp_path: Path) -> None:
    base_commit = "c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0"
    bundle = TaskBundle(
        run_id="click-run-001",
        task_id="task-001",
        idea=TaskIdea(
            task_type="B",
            title="Add envvar_prefix option",
            rationale="Allow prefixing envvars cleanly",
            target_files=["src/click/core.py"],
        ),
        spec=TaskSpec(
            task_type="B",
            title="Add envvar_prefix option",
            description="Support envvar_prefix on Command.",
            interface=[Signature(file="src/click/core.py", name="Command", signature="class Command", stub_body="pass")],
            requirements=[Requirement(id="R1", text="Prefix envvars when set")],
        ),
        reference_patch=Patch(files={"src/click/core.py": "class Command:\n    pass\n"}),
        tests=TestSuite(files={"tests/test_envvar_prefix.py": "def test_prefix_works():\n    assert True\n"}),
    )

    task_dir = export_harbor_task(
        bundle,
        tmp_path,
        repo_url="https://github.com/pallets/click.git",
        base_commit=base_commit,
        license_name="BSD-3-Clause",
        existing_test_ids=["tests/test_basic.py::test_hello"],
    )

    assert (task_dir / "instruction.md").is_file()
    assert (task_dir / "task.toml").is_file()
    assert (task_dir / "environment" / "Dockerfile").is_file()
    assert (task_dir / "solution" / "solve.sh").is_file()
    assert (task_dir / "tests" / "test.sh").is_file()
    assert (task_dir / "tests" / "fail_to_pass.json").is_file()
    assert (task_dir / "tests" / "pass_to_pass.json").is_file()

    dockerfile = (task_dir / "environment" / "Dockerfile").read_text(encoding="utf-8")
    assert base_commit in dockerfile
    # Baseline environment must not bake hidden tests or solution
    assert "solve.sh" not in dockerfile
    assert "test_envvar_prefix" not in dockerfile

    f2p = json.loads((task_dir / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
    p2p = json.loads((task_dir / "tests" / "pass_to_pass.json").read_text(encoding="utf-8"))
    assert f2p == ["tests/test_envvar_prefix.py::test_prefix_works"]
    assert p2p == ["tests/test_basic.py::test_hello"]
