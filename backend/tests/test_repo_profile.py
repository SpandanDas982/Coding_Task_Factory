"""P1 tests for repository-aware execution profile, overrides, unsupported stacks, and install failures."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from factory.b0.errors import FactoryError
from factory.issue_pr.profile import ensure_qualified_docker_image, resolve_repo_profile


def test_nested_backend_repository_detection(tmp_path: Path) -> None:
    nested = tmp_path / "services" / "api"
    (nested / "tests").mkdir(parents=True)
    (nested / "pyproject.toml").write_text(
        '[project]\nname = "api"\nrequires-python = ">=3.11"\ndependencies = ["fastapi>=0.115"]\n',
        encoding="utf-8",
    )
    (nested / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    (nested / "tests" / "test_health.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("DATABASE_URL=\nREDIS_URL=redis://localhost:6379\n", encoding="utf-8")
    (tmp_path / "docker-compose.yml").write_text("services:\n  redis:\n    image: redis:7\n", encoding="utf-8")

    profile = resolve_repo_profile(tmp_path)
    assert profile.language == "python"
    assert profile.project_subdir == "services/api"
    assert profile.test_workdir == "services/api"
    assert profile.requires_python == "3.11"
    assert profile.dependency_manager == "uv"
    assert profile.lockfile == "services/api/uv.lock"
    assert profile.install_strategy == "pyproject_deps"
    assert profile.test_framework == "pytest"
    assert profile.test_result_format == "junit_xml"
    assert "cd services/api &&" in profile.test_cmd
    assert "DATABASE_URL" in profile.required_env_vars
    assert "redis" in profile.required_services
    assert profile.sandbox_cpus >= 1
    assert profile.sandbox_memory_mb >= 512


def test_unsupported_languages_are_explicitly_rejected(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text('{"name": "web", "scripts": {"test": "vitest"}}\n', encoding="utf-8")
    with pytest.raises(FactoryError, match="(?i)unsupported.*node|javascript"):
        resolve_repo_profile(tmp_path)

    go_dir = tmp_path / "go_repo"
    go_dir.mkdir()
    (go_dir / "go.mod").write_text("module example.com/app\n\ngo 1.22\n", encoding="utf-8")
    with pytest.raises(FactoryError, match="(?i)unsupported.*go"):
        resolve_repo_profile(go_dir)


def test_invalid_profile_overrides_and_manifests_rejected(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ok.py").write_text("def test_ok(): pass\n", encoding="utf-8")

    with pytest.raises(FactoryError, match="(?i)subdir|path"):
        resolve_repo_profile(tmp_path, project_subdir="../outside")

    with pytest.raises(FactoryError, match="(?i)python"):
        resolve_repo_profile(tmp_path, requires_python="3.12; rm -rf /")

    with pytest.raises(FactoryError, match="(?i)test_cmd"):
        resolve_repo_profile(tmp_path, test_cmd="   ")

    (tmp_path / "pyproject.toml").write_text("[project\nbroken", encoding="utf-8")
    with pytest.raises(FactoryError, match="Invalid pyproject.toml"):
        resolve_repo_profile(tmp_path)


def test_explicit_user_overrides_are_honored(tmp_path: Path) -> None:
    sub = tmp_path / "apps" / "worker"
    (sub / "tests").mkdir(parents=True)
    (sub / "tests" / "test_worker.py").write_text("def test_w(): pass\n", encoding="utf-8")

    profile = resolve_repo_profile(
        tmp_path,
        project_subdir="apps/worker",
        requires_python="3.11",
        test_cmd="cd apps/worker && pytest -q --junitxml=/tmp/out/junit.xml",
    )
    assert profile.project_subdir == "apps/worker"
    assert profile.requires_python == "3.11"
    assert profile.test_cmd == "cd apps/worker && pytest -q --junitxml=/tmp/out/junit.xml"


def test_missing_installable_dependencies_and_docker_build_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ok.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    # Poetry-only manifest without PEP 621 dependencies or requirements.txt
    (tmp_path / "poetry.lock").write_text("[[package]]\nname = 'httpx'\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[tool.poetry]\nname = "app"\n', encoding="utf-8")

    with pytest.raises(FactoryError, match="(?i)poetry|dependency|dependencies"):
        resolve_repo_profile(tmp_path)

    # Valid requirements.txt where docker build fails -> FactoryError
    req_dir = tmp_path / "pip_app"
    (req_dir / "tests").mkdir(parents=True)
    (req_dir / "tests" / "test_ok.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    (req_dir / "requirements.txt").write_text("nonexistent-pkg-xyz==99.0.0\n", encoding="utf-8")
    profile = resolve_repo_profile(req_dir)
    assert profile.dependency_manager == "pip"
    assert profile.install_strategy == "pip_requirements"

    def _fake_run(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["docker", "image", "inspect"]:
            return subprocess.CompletedProcess(cmd, 1, "", "No such image")
        if cmd[:2] == ["docker", "build"]:
            return subprocess.CompletedProcess(cmd, 1, "", "ERROR: No matching distribution found")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(subprocess, "run", _fake_run)
    with pytest.raises(FactoryError, match="Failed to build qualified runtime image"):
        ensure_qualified_docker_image(req_dir, profile)


def test_sandbox_policy_env_and_ro_files_validation() -> None:
    from factory.b0.errors import SecurityPolicyError
    from factory.b2.policy import SandboxPolicy, qualify_policy

    # Valid safe env and ro_files
    ok = SandboxPolicy(env=(("APP_MODE", "test"),), ro_files=(("aws/config", "[default]\nregion=us-east-1\n"),))
    assert "net=1" in qualify_policy(ok)

    # Reject production credential forwarding
    with pytest.raises(SecurityPolicyError, match="credential"):
        qualify_policy(SandboxPolicy(env=(("AWS_SECRET_ACCESS_KEY", "real-secret"),)))

    with pytest.raises(SecurityPolicyError, match="credential"):
        qualify_policy(SandboxPolicy(env=(("NEBIUS_API_KEY", "secret"),)))

    # Reject path traversal in ro_files
    with pytest.raises(SecurityPolicyError, match="ro_files"):
        qualify_policy(SandboxPolicy(ro_files=(("../escape", "x"),)))


def test_docker_sandbox_backend_passes_metadata_disable_env_and_ro_mount(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from factory.b2.policy import SandboxPolicy
    from factory.b2.runner import DockerSandboxBackend

    seen_cmds: list[list[str]] = []

    def _fake_run(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        seen_cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "ok", "")

    monkeypatch.setattr(subprocess, "run", _fake_run)
    policy = SandboxPolicy(
        env=(("CUSTOM_FLAG", "1"),),
        ro_files=(("app.conf", "debug=true\n"),),
    )
    res = DockerSandboxBackend().execute("img:latest", tmp_path, "pytest -q", 30, policy)
    assert res.exit_code == 0
    cmd = seen_cmds[0]
    assert "--network=none" in cmd
    assert "--user=65534:65534" in cmd
    assert "AWS_EC2_METADATA_DISABLED=true" in cmd
    assert "CUSTOM_FLAG=1" in cmd
    assert any(arg.endswith(":/ctf-cfg:ro") for arg in cmd)
    assert not any(".aws" in arg or "docker.sock" in arg for arg in cmd)


def test_repo_profile_loads_ctf_profile_json_and_rejects_secrets(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ok.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    (tmp_path / ".ctf").mkdir()
    (tmp_path / ".ctf" / "profile.json").write_text(
        '{"env": {"APP_ENV": "test"}, "sandbox_memory_mb": 2048, "sandbox_pids_limit": 128}\n',
        encoding="utf-8",
    )
    prof = resolve_repo_profile(tmp_path)
    assert ("APP_ENV", "test") in prof.sandbox_env
    assert prof.sandbox_memory_mb == 2048
    assert prof.sandbox_pids_limit == 128

    (tmp_path / ".ctf" / "profile.json").write_text('{"env": {"GITHUB_TOKEN": "ghp_123"}}\n', encoding="utf-8")
    with pytest.raises(FactoryError, match="(?i)credential|env"):
        resolve_repo_profile(tmp_path)


def test_isolated_sandbox_runner_preserves_binary_fixtures_and_skips_git(tmp_path: Path) -> None:
    from factory.b0.schemas import Patch
    from factory.b2.runner import BackendExecution, IsolatedSandboxRunner

    repo_dir = tmp_path / "repo"
    (repo_dir / ".git").mkdir(parents=True)
    (repo_dir / ".git" / "config").write_text("secret", encoding="utf-8")
    (repo_dir / "data").mkdir()
    (repo_dir / "data" / "sample.pdf").write_bytes(b"%PDF-1.4\n\xff\x00\n")

    seen: dict[str, Any] = {}

    class _FakeBackend:
        def execute(self, image: str, workdir: Path, cmd: str, timeout_s: int, policy: Any) -> BackendExecution:
            seen["has_pdf"] = (workdir / "data" / "sample.pdf").is_file()
            seen["has_git"] = (workdir / ".git").exists()
            seen["test_content"] = (workdir / "tests" / "test_a.py").read_text(encoding="utf-8")
            return BackendExecution(exit_code=0, stdout="", stderr="", junit_xml="")

    runner = IsolatedSandboxRunner(backend=_FakeBackend(), base_dir=repo_dir)
    runner.run("img", Patch(files={}), "pytest", 10, trusted_tests=Patch(files={"tests/test_a.py": "assert True\n"}))
    assert seen["has_pdf"] is True
    assert seen["has_git"] is False
    assert seen["test_content"] == "assert True\n"


def test_gate0_baseline_only_and_security_bounds(tmp_path: Path) -> None:
    from factory.b0.schemas import Patch, SandboxResult
    from factory.b2.runner import BackendExecution, IsolatedSandboxRunner
    from factory.issue_pr.workflow import classify_and_run_verification

    # 1. .ctf/profile.json rejects excessive resource bounds
    (tmp_path / "r1" / "tests").mkdir(parents=True)
    (tmp_path / "r1" / "tests" / "test_ok.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    (tmp_path / "r1" / ".ctf").mkdir()
    (tmp_path / "r1" / ".ctf" / "profile.json").write_text('{"sandbox_memory_mb": 999999}\n', encoding="utf-8")
    with pytest.raises(FactoryError, match="bounds"):
        resolve_repo_profile(tmp_path / "r1")

    # 2. IsolatedSandboxRunner skips symlinks/oversized files and never lets base_dir overwrite trusted_tests
    repo_dir = tmp_path / "r2"
    repo_dir.mkdir()
    (repo_dir / "tests").mkdir()
    (repo_dir / "tests" / "test_a.py").write_text("assert False\n", encoding="utf-8")
    (repo_dir / "big.bin").write_bytes(b"0" * (10 * 1024 * 1024 + 1))

    seen: dict[str, Any] = {}

    class _FakeBackend:
        def execute(self, image: str, workdir: Path, cmd: str, timeout_s: int, policy: Any) -> BackendExecution:
            seen["test_a"] = (workdir / "tests" / "test_a.py").read_text(encoding="utf-8")
            seen["has_big"] = (workdir / "big.bin").exists()
            return BackendExecution(exit_code=0, stdout="", stderr="", junit_xml="")

    IsolatedSandboxRunner(backend=_FakeBackend(), base_dir=repo_dir).run(
        "img", Patch(files={}), "pytest", 10, trusted_tests=Patch(files={"tests/test_a.py": "assert True\n"})
    )
    assert seen["test_a"] == "assert True\n"
    assert seen["has_big"] is False

    # 3. baseline_only=True never sets publish_eligible=True and fails on partial failures
    bare = tmp_path / "r3" / "bare.git"
    work = tmp_path / "r3" / "work"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(work)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(work), "config", "user.name", "T"], check=True)
    subprocess.run(["git", "-C", str(work), "checkout", "-b", "main"], check=True, capture_output=True)
    (work / "tests").mkdir()
    (work / "tests" / "test_a.py").write_text("def test_a(): assert True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "push", "-u", "origin", "main"], check=True, capture_output=True)
    sha = subprocess.check_output(["git", "-C", str(work), "rev-parse", "HEAD"], text=True).strip()

    class _PartialSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            return SandboxResult(
                exit_code=1,
                tests={"a": "passed", "b": "failed"},
                expected_test_ids=["a", "b"],
                actual_test_ids=["a", "b"],
            )

    st = classify_and_run_verification(
        run_id="run-bo",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=sha,
        request_text="Qualify",
        title="Qualify",
        acceptance_criteria_raw=[{"id": "AC1", "text": "passes"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        sandbox=_PartialSandbox(),
        baseline_only=True,
    )
    assert st.status == "setup_failed"
    assert st.publish_eligible is False
