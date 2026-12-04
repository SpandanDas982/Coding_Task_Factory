"""B3 RepoIngestor implementation."""

from __future__ import annotations

import hashlib
import os
import re
import statistics
import subprocess
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse, urlunparse

from factory.b0.contracts import SandboxRunner
from factory.b0.errors import FactoryError, SandboxInfraError, SecurityPolicyError
from factory.b0.schemas import Patch, RepoSpec

_SHA_RE = re.compile(r"[0-9a-fA-F]{7,40}")
_ALLOWED_LICENSES = {"MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "ISC"}
_DEP_FILES = ("pyproject.toml", "uv.lock", "requirements.txt", "setup.py", "setup.cfg")


class GitClient(Protocol):
    """Minimal git client interface for cloning a pinned revision."""

    def clone_and_checkout(self, url: str, sha: str, dest: Path) -> None: ...


def _redact_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.username or parsed.password:
        host = parsed.hostname or ""
        port = f":{parsed.port}" if parsed.port else ""
        return urlunparse(parsed._replace(netloc=f"***@{host}{port}"))
    return url


class SubprocessGitClient:
    """Default git CLI client for pinned repository checkout."""

    def __init__(self, timeout_s: int = 120) -> None:
        self._timeout_s = timeout_s

    def clone_and_checkout(self, url: str, sha: str, dest: Path) -> None:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        safe_url = _redact_url(url)
        try:
            subprocess.run(
                ["git", "clone", "--no-checkout", "--", url, str(dest)],
                capture_output=True,
                text=True,
                env=env,
                timeout=self._timeout_s,
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(dest), "checkout", "--detach", sha],
                capture_output=True,
                text=True,
                env=env,
                timeout=self._timeout_s,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise FactoryError(f"Git clone/checkout failed for {safe_url}@{sha}: {type(exc).__name__}") from exc


def _validate_repo_inputs(url: str, sha: str) -> str:
    if not url or url.startswith("-"):
        raise FactoryError("Invalid repository URL")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise FactoryError(f"Only https:// repository URLs are allowed: {_redact_url(url)!r}")
    if not _SHA_RE.fullmatch(sha):
        raise FactoryError(f"Invalid pinned commit SHA: {sha!r}")
    raw_name = parsed.path.rstrip("/").split("/")[-1]
    if raw_name.endswith(".git"):
        raw_name = raw_name[:-4]
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name).strip(".")
    return safe_name or "repo"


def _detect_license(repo_dir: Path) -> str:
    for fname in ("LICENSE", "LICENSE.txt", "LICENSE.md"):
        lic_path = repo_dir / fname
        if lic_path.is_symlink():
            raise FactoryError(f"Symlinked license file rejected: {fname}")
        if lic_path.is_file():
            text = lic_path.read_text(encoding="utf-8", errors="replace")
            if "MIT License" in text or "Permission is hereby granted, free of charge" in text:
                return "MIT"
            if "Apache License" in text and "Version 2.0" in text:
                return "Apache-2.0"
            if "ISC License" in text or "Permission to use, copy, modify, and/or distribute" in text:
                return "ISC"
            if "Redistribution and use in source and binary forms" in text:
                if "Neither the name of" in text:
                    return "BSD-3-Clause"
                return "BSD-2-Clause"
            return "UNKNOWN"
    return "NONE"


def _compute_dependency_hash(repo_dir: Path) -> str:
    h = hashlib.sha256()
    for fname in _DEP_FILES:
        fpath = repo_dir / fname
        if fpath.is_symlink():
            raise FactoryError(f"Symlinked dependency file rejected: {fname}")
        if fpath.is_file():
            h.update(fname.encode("utf-8"))
            h.update(fpath.read_bytes())
    return h.hexdigest()[:16]


def _collect_repo_patch(repo_dir: Path) -> Patch:
    files: dict[str, str] = {}
    for path in sorted(repo_dir.rglob("*")):
        if path.is_symlink():
            continue
        if path.is_file():
            rel = path.relative_to(repo_dir).as_posix()
            if ".git" in rel.split("/"):
                continue
            try:
                files[rel] = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
    return Patch(files=files)


class RepoIngestor:
    """Ingests a pinned Python repository and verifies 3x baseline test stability."""

    def __init__(
        self,
        sandbox: SandboxRunner,
        git_client: GitClient | None = None,
        allowed_licenses: set[str] | None = None,
    ) -> None:
        self._sandbox = sandbox
        self._git = git_client or SubprocessGitClient()
        self._allowed_licenses = _ALLOWED_LICENSES if allowed_licenses is None else set(allowed_licenses)

    def ingest(
        self,
        url: str,
        sha: str,
        workspace_root: Path,
        image_tag: str = "python:3.12-slim",
        image_digest: str = "",
        test_cmd: str = "pytest",
        timeout_s: int = 60,
        runtime_provider: str = "docker",
    ) -> RepoSpec:
        if timeout_s <= 0:
            raise FactoryError(f"timeout_s must be positive, got {timeout_s}")
        if not test_cmd.strip():
            raise FactoryError("test_cmd must not be empty")

        name = _validate_repo_inputs(url, sha)
        root_resolved = workspace_root.resolve()
        repo_dir = (root_resolved / f"{name}-{sha[:12]}").resolve()
        try:
            repo_dir.relative_to(root_resolved)
        except ValueError as exc:
            raise FactoryError("Resolved repository path escapes workspace_root") from exc

        if not (repo_dir / ".git").exists():
            if repo_dir.exists():
                import shutil
                shutil.rmtree(repo_dir, ignore_errors=True)
            repo_dir.parent.mkdir(parents=True, exist_ok=True)
            self._git.clone_and_checkout(url, sha, repo_dir)

        license_id = _detect_license(repo_dir)
        if license_id not in self._allowed_licenses:
            raise FactoryError(f"Repository license {license_id!r} is not in allowed licenses")

        dep_hash = _compute_dependency_hash(repo_dir)
        repo_patch = _collect_repo_patch(repo_dir)

        durations: list[float] = []
        policy_id = ""
        baseline_tests: set[str] | None = None
        for run_idx in range(1, 4):
            res = self._sandbox.run(image_tag, repo_patch, test_cmd, timeout_s)
            if res.infra_error is not None or res.timed_out:
                raise SandboxInfraError(
                    f"Baseline run {run_idx}/3 failed with infra error: {res.infra_error or 'timeout'}"
                )
            if not res.runtime_policy_identity:
                raise SecurityPolicyError(
                    f"Baseline run {run_idx}/3 missing runtime_policy_identity"
                )
            if policy_id and res.runtime_policy_identity != policy_id:
                raise SecurityPolicyError(
                    f"Inconsistent runtime_policy_identity across baseline runs"
                )
            policy_id = res.runtime_policy_identity

            if res.exit_code != 0:
                detail = (res.stderr_tail or res.stdout_tail or "").strip()[:300]
                raise FactoryError(
                    f"Repository rejected: baseline run {run_idx}/3 failed (exit_code={res.exit_code}): {detail}"
                )
            if not res.tests:
                raise FactoryError(f"Baseline run {run_idx}/3 collected zero tests")
            test_keys = set(res.tests.keys())
            if baseline_tests is not None and test_keys != baseline_tests:
                raise FactoryError(f"Baseline run {run_idx}/3 test set changed across runs")
            baseline_tests = test_keys
            durations.append(res.duration_s)

        resolved_digest = image_digest or (image_tag.split("@", 1)[1] if "@" in image_tag else "")
        return RepoSpec(
            name=name,
            url=_redact_url(url),
            sha=sha,
            license=license_id,
            local_path=str(repo_dir),
            image_tag=image_tag,
            image_digest=resolved_digest,
            test_cmd=test_cmd,
            baseline_ok=True,
            baseline_duration_s=round(statistics.median(durations), 4),
            runtime_provider=runtime_provider,
            immutable_runtime_id=policy_id,
            dependency_hash=dep_hash,
        )
