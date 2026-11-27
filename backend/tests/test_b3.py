"""Unit tests for B3 RepoIngestor."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from factory.b0.errors import FactoryError, SandboxInfraError, SecurityPolicyError
from factory.b0.schemas import Patch, SandboxResult
from factory.b3 import RepoIngestor, SubprocessGitClient


class _FakeGit:
    def __init__(self, license_text: str = "MIT License\n") -> None:
        self.license_text = license_text
        self.calls: list[tuple[str, str, Path]] = []

    def clone_and_checkout(self, url: str, sha: str, dest: Path) -> None:
        self.calls.append((url, sha, dest))
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "LICENSE").write_text(self.license_text, encoding="utf-8")
        (dest / "pyproject.toml").write_text("[project]\nname = 'tinydb'\n", encoding="utf-8")
        (dest / "src").mkdir(exist_ok=True)
        (dest / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")


class _SequenceSandbox:
    def __init__(self, results: list[SandboxResult]) -> None:
        self._results = list(results)
        self.calls = 0
        self.overlays: list[Patch] = []

    def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int) -> SandboxResult:
        self.overlays.append(overlay)
        res = self._results[min(self.calls, len(self._results) - 1)]
        self.calls += 1
        return res


def test_b3_ingests_pinned_repo_and_passes_3x_baseline(tmp_path: Path) -> None:
    sandbox = _SequenceSandbox(
        [
            SandboxResult(exit_code=0, duration_s=1.0, runtime_policy_identity="pol-v1", tests={"t1": "passed"}),
            SandboxResult(exit_code=0, duration_s=1.4, runtime_policy_identity="pol-v1", tests={"t1": "passed"}),
            SandboxResult(exit_code=0, duration_s=1.2, runtime_policy_identity="pol-v1", tests={"t1": "passed"}),
        ]
    )
    ingestor = RepoIngestor(sandbox=sandbox, git_client=_FakeGit())
    spec = ingestor.ingest(
        url="https://github.com/msiemens/tinydb",
        sha="abcdef1234567",
        workspace_root=tmp_path,
        image_digest="sha256:1234",
    )
    assert sandbox.calls == 3
    assert "src/app.py" in sandbox.overlays[0].files
    assert spec.name == "tinydb"
    assert spec.license == "MIT"
    assert spec.baseline_ok is True
    assert spec.baseline_duration_s == 1.2
    assert spec.immutable_runtime_id == "pol-v1"
    assert spec.image_digest == "sha256:1234"
    assert len(spec.dependency_hash) == 16


def test_b3_rejects_bad_url_sha_and_disallowed_or_empty_licenses(tmp_path: Path) -> None:
    sandbox = _SequenceSandbox([SandboxResult(exit_code=0, runtime_policy_identity="pol", tests={"t1": "passed"})])
    ingestor = RepoIngestor(sandbox=sandbox, git_client=_FakeGit(license_text="Proprietary"))
    with pytest.raises(FactoryError):
        ingestor.ingest("http://github.com/a/b", "abcdef1", tmp_path)
    with pytest.raises(FactoryError):
        ingestor.ingest("https://github.com/a/b", "abcdef1\n", tmp_path)
    with pytest.raises(FactoryError):
        ingestor.ingest("https://github.com/a/b", "abcdef1", tmp_path)

    # Explicit empty allowed_licenses must fail closed
    empty_allow = RepoIngestor(sandbox=sandbox, git_client=_FakeGit(), allowed_licenses=set())
    with pytest.raises(FactoryError):
        empty_allow.ingest("https://github.com/msiemens/tinydb", "abcdef1234567", tmp_path / "e")


def test_b3_rejects_flaky_baseline_missing_policy_and_infra_errors(tmp_path: Path) -> None:
    flaky = _SequenceSandbox(
        [
            SandboxResult(exit_code=0, runtime_policy_identity="pol", tests={"t1": "passed"}),
            SandboxResult(exit_code=1, runtime_policy_identity="pol", tests={"t1": "failed"}),
        ]
    )
    with pytest.raises(FactoryError):
        RepoIngestor(sandbox=flaky, git_client=_FakeGit()).ingest(
            "https://github.com/msiemens/tinydb", "abcdef1234567", tmp_path / "f"
        )

    no_policy = _SequenceSandbox([SandboxResult(exit_code=0, tests={"t1": "passed"})])
    with pytest.raises(SecurityPolicyError):
        RepoIngestor(sandbox=no_policy, git_client=_FakeGit()).ingest(
            "https://github.com/msiemens/tinydb", "abcdef1234567", tmp_path / "p"
        )

    infra = _SequenceSandbox([SandboxResult(exit_code=-1, infra_error="docker down")])
    with pytest.raises(SandboxInfraError):
        RepoIngestor(sandbox=infra, git_client=_FakeGit()).ingest(
            "https://github.com/msiemens/tinydb", "abcdef1234567", tmp_path / "i"
        )


def test_subprocess_git_client_flags_and_redaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[list[str], dict[str, Any]]] = []

    def _ok_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, kwargs))
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", _ok_run)
    git = SubprocessGitClient(timeout_s=30)
    git.clone_and_checkout("https://github.com/a/b", "abcdef1", tmp_path / "repo")
    assert "--no-checkout" in calls[0][0]
    assert "--" in calls[0][0]
    assert calls[0][1]["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert calls[0][1]["timeout"] == 30

    def _fail_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=30)

    monkeypatch.setattr(subprocess, "run", _fail_run)
    with pytest.raises(FactoryError) as exc_info:
        git.clone_and_checkout("https://user:secret@github.com/a/b", "abcdef1", tmp_path / "r2")
    assert "secret" not in str(exc_info.value)
