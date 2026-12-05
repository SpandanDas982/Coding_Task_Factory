"""Export accepted Type B TaskBundles to official Harbor 0.25.x task packages."""

from __future__ import annotations

import json
import re
from pathlib import Path

from factory.b0.schemas import TaskBundle


def compute_harbor_reward(
    *,
    feature_passed: int,
    feature_total: int,
    regression_failed: int,
    infra_error: bool = False,
) -> float:
    """Compute official Harbor reward: 1.0 only when all feature & regression tests pass."""
    if infra_error:
        return 0.0
    if regression_failed > 0:
        return 0.0
    if feature_total <= 0 or feature_passed < feature_total:
        return 0.0
    return 1.0


def _extract_test_ids(test_files: dict[str, str]) -> list[str]:
    node_ids: list[str] = []
    fn_re = re.compile(r"^\s*def\s+(test_[a-zA-Z0-9_]+)\s*\(", re.MULTILINE)
    for rel_path, content in sorted(test_files.items()):
        for match in fn_re.finditer(content):
            node_ids.append(f"{rel_path}::{match.group(1)}")
    return node_ids


def _render_instruction(bundle: TaskBundle, base_commit: str, license_name: str) -> str:
    spec = bundle.spec
    title = spec.title if spec else bundle.idea.title
    description = spec.description if spec else bundle.idea.rationale
    lines = [
        f"# {title}",
        "",
        description.strip(),
        "",
        f"- **Base commit:** `{base_commit}`",
        f"- **Repository license:** `{license_name}`",
        "",
    ]
    if spec and spec.interface:
        lines.append("## Interface")
        lines.append("")
        for sig in spec.interface:
            lines.append(f"- `{sig.file}`: `{sig.signature}`")
        lines.append("")
    if spec and spec.requirements:
        lines.append("## Requirements")
        lines.append("")
        for req in spec.requirements:
            lines.append(f"- **{req.id}**: {req.text}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _render_task_toml(bundle: TaskBundle, base_commit: str, repo_url: str, license_name: str) -> str:
    return (
        'version = "1.0"\n\n'
        "[metadata]\n"
        f'task_id = "{bundle.task_id}"\n'
        f'run_id = "{bundle.run_id}"\n'
        f'base_commit = "{base_commit}"\n'
        f'repo_url = "{repo_url}"\n'
        f'license = "{license_name}"\n\n'
        "[verifier]\n"
        "timeout_sec = 300.0\n\n"
        "[agent]\n"
        "timeout_sec = 600.0\n\n"
        "[environment]\n"
        "build_timeout_sec = 600.0\n"
    )


def _render_dockerfile(repo_url: str, base_commit: str, base_image: str) -> str:
    return (
        f"FROM {base_image}\n\n"
        "RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*\n"
        "WORKDIR /app\n"
        f"RUN git clone {repo_url} /app && git checkout {base_commit}\n"
        "RUN pip install --no-cache-dir -e . 'pytest<9'\n"
    )


def _render_solve_sh(bundle: TaskBundle) -> str:
    patch_files = bundle.reference_patch.files if bundle.reference_patch else {}
    lines = ["#!/usr/bin/env bash", "set -euo pipefail", "cd /app", ""]
    for rel_path, content in sorted(patch_files.items()):
        lines.append(f"mkdir -p \"$(dirname {rel_path!r})\"")
        lines.append(f"cat <<'__CTF_EOF__' > {rel_path!r}")
        lines.append(content.rstrip("\n"))
        lines.append("__CTF_EOF__")
        lines.append("")
    return "\n".join(lines)


def _render_test_sh(bundle: TaskBundle, test_cmd: str) -> str:
    test_files = bundle.tests.files if bundle.tests else {}
    lines = [
        "#!/usr/bin/env bash",
        "set -uo pipefail",
        "mkdir -p /logs/verifier",
        "cd /app",
        "",
    ]
    for rel_path, content in sorted(test_files.items()):
        lines.append(f"mkdir -p \"$(dirname {rel_path!r})\"")
        lines.append(f"cat <<'__CTF_TEST_EOF__' > {rel_path!r}")
        lines.append(content.rstrip("\n"))
        lines.append("__CTF_TEST_EOF__")
        lines.append("")

    feature_files = " ".join(sorted(test_files.keys()))
    lines.extend(
        [
            "REGRESSION_RC=0",
            f"{test_cmd} > /logs/verifier/regression.log 2>&1 || REGRESSION_RC=$?",
            "FEATURE_RC=0",
            f"pytest -q {feature_files} > /logs/verifier/feature.log 2>&1 || FEATURE_RC=$?" if feature_files else "FEATURE_RC=1",
            "if [ \"$REGRESSION_RC\" -eq 0 ] && [ \"$FEATURE_RC\" -eq 0 ]; then",
            "  echo \"1.0\" > /logs/verifier/reward.txt",
            "else",
            "  echo \"0.0\" > /logs/verifier/reward.txt",
            "fi",
            "exit 0",
        ]
    )
    return "\n".join(lines) + "\n"


def export_harbor_task(
    bundle: TaskBundle,
    output_dir: Path,
    *,
    repo_url: str,
    base_commit: str,
    license_name: str = "BSD-3-Clause",
    existing_test_ids: list[str] | None = None,
    base_image: str = "python:3.12-slim",
    test_cmd: str = "pytest -q",
) -> Path:
    """Export an accepted Type B TaskBundle into an official Harbor 0.25.x task directory."""
    if bundle.idea.task_type != "B":
        raise ValueError("Harbor export only supports Type B feature tasks.")
    if not bundle.reference_patch or not bundle.reference_patch.files:
        raise ValueError("TaskBundle must include a non-empty reference_patch.")
    if not bundle.tests or not bundle.tests.files:
        raise ValueError("TaskBundle must include hidden tests.")

    task_dir = output_dir / f"{bundle.run_id}-{bundle.task_id}"
    env_dir = task_dir / "environment"
    sol_dir = task_dir / "solution"
    tests_dir = task_dir / "tests"
    for d in (env_dir, sol_dir, tests_dir):
        d.mkdir(parents=True, exist_ok=True)

    (task_dir / "instruction.md").write_text(
        _render_instruction(bundle, base_commit, license_name), encoding="utf-8"
    )
    (task_dir / "task.toml").write_text(
        _render_task_toml(bundle, base_commit, repo_url, license_name), encoding="utf-8"
    )
    (env_dir / "Dockerfile").write_text(
        _render_dockerfile(repo_url, base_commit, base_image), encoding="utf-8"
    )

    solve_path = sol_dir / "solve.sh"
    solve_path.write_text(_render_solve_sh(bundle), encoding="utf-8")
    solve_path.chmod(0o755)

    test_sh_path = tests_dir / "test.sh"
    test_sh_path.write_text(_render_test_sh(bundle, test_cmd), encoding="utf-8")
    test_sh_path.chmod(0o755)

    fail_to_pass = _extract_test_ids(bundle.tests.files)
    pass_to_pass = list(existing_test_ids or [])

    (tests_dir / "fail_to_pass.json").write_text(json.dumps(fail_to_pass, indent=2), encoding="utf-8")
    (tests_dir / "pass_to_pass.json").write_text(json.dumps(pass_to_pass, indent=2), encoding="utf-8")
    (task_dir / "metadata.json").write_text(
        json.dumps(
            {
                "run_id": bundle.run_id,
                "task_id": bundle.task_id,
                "repo_url": repo_url,
                "base_commit": base_commit,
                "license": license_name,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return task_dir
