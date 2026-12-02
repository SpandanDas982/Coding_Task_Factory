"""Task Passport reproduction against pinned upstream and reference solution."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from factory.b0.contracts import SandboxRunner
from factory.b0.schemas import Patch, RunManifest, SandboxResult, TaskBundle
from factory.storage.passport import verify_passport_file


def _summarize_sandbox_result(res: SandboxResult, expected: str) -> dict[str, Any]:
    statuses = list(res.tests.values())
    passed = sum(1 for v in statuses if v == "passed")
    failed = sum(1 for v in statuses if v == "failed")
    errors = sum(1 for v in statuses if v == "error")
    skipped = sum(1 for v in statuses if v == "skipped")
    total = len(statuses)
    blocked = bool(res.infra_error or res.timed_out or res.termination_status == "blocked")
    did_pass = (
        not blocked
        and res.exit_code == 0
        and failed == 0
        and errors == 0
        and passed > 0
    )
    did_fail = not blocked and (failed > 0 or errors > 0 or res.exit_code != 0)
    matched = did_pass if expected == "pass" else did_fail
    return {
        "expected": expected,
        "matched": matched,
        "exit_code": res.exit_code,
        "timed_out": res.timed_out,
        "infra_error": res.infra_error,
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "skipped": skipped,
        "total": total,
    }


def _default_runner_and_image(
    task_dir: Path,
    bundle: TaskBundle,
    workspace_root: Path,
    repo_url: str | None = None,
    repo_sha: str | None = None,
    image_override: str | None = None,
) -> tuple[SandboxRunner, str]:
    from factory.b2 import ConTreeSandboxBackend, DockerSandboxBackend, IsolatedSandboxRunner
    from factory.b3.ingestor import SubprocessGitClient
    from factory.pipeline import _RepoOverlaySandbox, _read_repo_files

    run_dir = task_dir.parent.parent
    manifest_path = run_dir / "manifest.json"
    manifest: RunManifest | None = None
    if manifest_path.is_file():
        manifest = RunManifest.model_validate(json.loads(manifest_path.read_text(encoding="utf-8")))

    job_repo_url = ""
    job_path = run_dir / "job.json"
    if job_path.is_file():
        try:
            job_repo_url = str(json.loads(job_path.read_text(encoding="utf-8")).get("repo_url", ""))
        except Exception:
            job_repo_url = ""

    eff_url = repo_url or job_repo_url
    eff_sha = repo_sha or (manifest.repo_sha if manifest else "")
    if not eff_url or not eff_sha:
        raise ValueError("Missing repo_url or repo_sha for live runner reproduction")
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", eff_sha):
        raise ValueError(f"Invalid repo_sha for live runner reproduction: {eff_sha!r}")

    checkout_dir = workspace_root / f"reproduce-{eff_sha[:12]}"
    if not checkout_dir.exists():
        checkout_dir.parent.mkdir(parents=True, exist_ok=True)
        SubprocessGitClient().clone_and_checkout(eff_url, eff_sha, checkout_dir)

    base_files = _read_repo_files(str(checkout_dir), include_tests=True)
    use_contree = (
        os.getenv("CTF_RUNNER_BACKEND", "").strip().lower() == "contree"
        or os.getenv("SANDBOX_PROVIDER", "").strip().lower() == "contree"
    )
    backend = ConTreeSandboxBackend() if use_contree else DockerSandboxBackend()
    overlay_runner = _RepoOverlaySandbox(IsolatedSandboxRunner(backend=backend))
    overlay_runner.base_files = base_files
    runtime_id = (manifest.runtime_identity or "").strip() if manifest else ""
    looks_like_image = bool(runtime_id) and "=" not in runtime_id and not runtime_id.startswith("-") and " " not in runtime_id
    image = image_override or (runtime_id if looks_like_image else "") or os.getenv("CONTREE_IMAGE", "").strip() or "python:3.12-slim"
    return overlay_runner, image


def reproduce_task(
    passport_path: Path,
    runner: SandboxRunner | None = None,
    image: str | None = None,
    test_cmd: str = "PYTHONPATH=src pytest -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml",
    timeout_s: int = 120,
    workspace_root: Path = Path("./.workspaces"),
    repo_url: str | None = None,
    repo_sha: str | None = None,
) -> dict[str, Any]:
    """Verify a Task Passport and reproduce its saved tests against upstream and reference."""
    ver = verify_passport_file(str(passport_path))
    if not ver.valid:
        return {
            "ok": False,
            "passport_valid": False,
            "verification": ver.model_dump(mode="json"),
            "error": "Passport verification failed",
        }

    task_dir = passport_path.parent
    task_json_path = task_dir / "task.json"
    if not task_json_path.is_file():
        return {
            "ok": False,
            "passport_valid": True,
            "error": f"Missing evidence: {task_json_path}",
        }

    try:
        bundle = TaskBundle.model_validate(json.loads(task_json_path.read_text(encoding="utf-8")))
    except Exception as exc:
        return {
            "ok": False,
            "passport_valid": True,
            "error": f"Invalid task.json: {exc}",
        }

    if not bundle.tests or not bundle.tests.files:
        return {
            "ok": False,
            "passport_valid": True,
            "task_id": bundle.task_id,
            "error": "Missing evidence: saved tests are empty",
        }

    task_type = bundle.idea.task_type
    if task_type == "B" and (not bundle.reference_patch or not bundle.reference_patch.files):
        return {
            "ok": False,
            "passport_valid": True,
            "task_id": bundle.task_id,
            "error": "Missing evidence: Type B reference_patch is empty",
        }

    try:
        active_runner = runner
        active_image = image or "python:3.12-slim"
        if active_runner is None:
            active_runner, active_image = _default_runner_and_image(
                task_dir=task_dir,
                bundle=bundle,
                workspace_root=workspace_root,
                repo_url=repo_url,
                repo_sha=repo_sha,
                image_override=image,
            )

        trusted_tests = Patch(files=dict(bundle.tests.files))
        upstream_res = active_runner.run(
            active_image,
            Patch(files={}),
            test_cmd,
            timeout_s,
            trusted_tests=trusted_tests,
        )
        ref_patch = bundle.reference_patch if (bundle.reference_patch and bundle.reference_patch.files) else Patch(files={})
        ref_res = active_runner.run(
            active_image,
            ref_patch,
            test_cmd,
            timeout_s,
            trusted_tests=trusted_tests,
        )
    except Exception as exc:
        return {
            "ok": False,
            "passport_valid": True,
            "task_id": bundle.task_id,
            "task_type": task_type,
            "error": f"Runner failure: {exc}",
        }

    expected_upstream = "pass" if task_type == "A" else "fail"
    upstream_summary = _summarize_sandbox_result(upstream_res, expected=expected_upstream)
    ref_summary = _summarize_sandbox_result(ref_res, expected="pass")
    ok = upstream_summary["matched"] and ref_summary["matched"]

    return {
        "ok": ok,
        "passport_valid": True,
        "task_id": bundle.task_id,
        "task_type": task_type,
        "upstream": upstream_summary,
        "reference": ref_summary,
    }
