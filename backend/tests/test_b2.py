"""Unit and security regression tests for B2 IsolatedSandboxRunner."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from factory.b0.contracts import SandboxRunner
from factory.b0.errors import PathValidationError, SandboxInfraError, SecurityPolicyError
from factory.b0.schemas import Patch
from factory.b2 import (
    DockerSandboxBackend,
    IsolatedSandboxRunner,
    SandboxPolicy,
    parse_junit_xml,
)
from factory.b2.runner import BackendExecution, _read_junit_safely


class _FakeBackend:
    def __init__(self, execution: BackendExecution | None = None, raise_infra: bool = False) -> None:
        self._execution = execution or BackendExecution(exit_code=0, stdout="ok")
        self._raise_infra = raise_infra
        self.last_workdir_files: list[str] = []

    def execute(
        self,
        image: str,
        workdir: Path,
        cmd: str,
        timeout_s: int,
        policy: SandboxPolicy,
    ) -> BackendExecution:
        self.last_workdir_files = sorted(
            p.relative_to(workdir).as_posix() for p in workdir.rglob("*") if p.is_file()
        )
        if self._raise_infra:
            raise SandboxInfraError("daemon unreachable")
        return self._execution


def test_b2_conforms_to_protocol_and_parses_junit() -> None:
    junit = (
        '<testsuite tests="4">'
        '<testcase classname="tests.test_cart" name="test_ok"/>'
        '<testcase classname="tests.test_cart" name="test_fail"><failure message="bad"/></testcase>'
        '<testcase classname="tests.test_cart" name="test_err"><error message="err"/></testcase>'
        '<testcase classname="tests.test_cart" name="test_skip"><skipped message="skip"/></testcase>'
        "</testsuite>"
    )
    backend = _FakeBackend(BackendExecution(exit_code=1, stdout="1 failed", junit_xml=junit))
    runner = IsolatedSandboxRunner(backend=backend)
    assert isinstance(runner, SandboxRunner)

    res = runner.run(
        "python:3.12-slim",
        Patch(files={"src/cart.py": "x = 1"}),
        "pytest",
        timeout_s=30,
        trusted_tests=Patch(files={"tests/test_cart.py": "def test_ok(): pass"}),
    )
    assert res.exit_code == 1
    assert res.infra_error is None
    assert res.termination_status == "completed"
    assert res.tests == {
        "tests.test_cart::test_ok": "passed",
        "tests.test_cart::test_fail": "failed",
        "tests.test_cart::test_err": "error",
        "tests.test_cart::test_skip": "skipped",
    }
    assert backend.last_workdir_files == ["src/cart.py", "tests/test_cart.py"]


def test_b2_security_policy_fails_closed() -> None:
    for bad_policy in [
        SandboxPolicy(network_disabled=False),
        SandboxPolicy(non_root=False),
        SandboxPolicy(drop_capabilities=False),
        SandboxPolicy(no_new_privileges=False),
        SandboxPolicy(credential_isolated=False),
        SandboxPolicy(cpus=0),
        SandboxPolicy(memory_mb=0),
        SandboxPolicy(pids_limit=0),
    ]:
        with pytest.raises(SecurityPolicyError):
            IsolatedSandboxRunner(backend=_FakeBackend(), policy=bad_policy)


def test_b2_rejects_path_traversal_and_invalid_timeout() -> None:
    runner = IsolatedSandboxRunner(backend=_FakeBackend())
    with pytest.raises(PathValidationError):
        runner.run("python:3.12-slim", Patch(files={"../escape.py": "evil"}), "pytest", timeout_s=10)
    with pytest.raises(SandboxInfraError):
        runner.run("python:3.12-slim", Patch(files={}), "pytest", timeout_s=0)


def test_b2_separates_infra_errors_malformed_junit_and_timeouts() -> None:
    infra_runner = IsolatedSandboxRunner(backend=_FakeBackend(raise_infra=True))
    res_infra = infra_runner.run("python:3.12-slim", Patch(files={}), "pytest", timeout_s=10)
    assert res_infra.infra_error == "daemon unreachable"
    assert res_infra.termination_status == "infra_error"
    assert res_infra.exit_code == -1

    bad_junit_runner = IsolatedSandboxRunner(backend=_FakeBackend(BackendExecution(exit_code=0, junit_xml="<broken")))
    res_bad_junit = bad_junit_runner.run("python:3.12-slim", Patch(files={}), "pytest", timeout_s=10)
    assert res_bad_junit.termination_status == "infra_error"
    assert "Malformed JUnit XML" in (res_bad_junit.infra_error or "")

    timeout_runner = IsolatedSandboxRunner(backend=_FakeBackend(BackendExecution(exit_code=124, timed_out=True)))
    res_to = timeout_runner.run("python:3.12-slim", Patch(files={}), "pytest", timeout_s=10)
    assert res_to.timed_out is True
    assert res_to.termination_status == "timed_out"


def test_docker_backend_flags_validation_125_cleanup_and_junit_safety(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = DockerSandboxBackend()
    with pytest.raises(SecurityPolicyError):
        backend.execute("img", tmp_path, "pytest", 10, SandboxPolicy(network_disabled=False))
    with pytest.raises(SandboxInfraError):
        backend.execute("--privileged", tmp_path, "pytest", 10, SandboxPolicy())
    with pytest.raises(SandboxInfraError):
        backend.execute("python:3.12-slim", tmp_path, "   ", 10, SandboxPolicy())

    calls: list[list[str]] = []

    def _fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_run)
    res = backend.execute("python:3.12-slim", tmp_path, "pytest", 15, SandboxPolicy())
    assert res.exit_code == 0
    assert "--network=none" in calls[0]
    assert "--user=65534:65534" in calls[0]
    assert "--cap-drop=ALL" in calls[0]
    assert "--security-opt=no-new-privileges:true" in calls[0]
    assert "PYTEST_ADDOPTS=--junitxml=/ctf-out/junit.xml" in calls[0]

    # Docker CLI/daemon exit 125 raises SandboxInfraError
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(args=cmd, returncode=125, stdout="", stderr="bad flag"),
    )
    with pytest.raises(SandboxInfraError):
        backend.execute("python:3.12-slim", tmp_path, "pytest", 15, SandboxPolicy())

    # Timeout triggers docker rm -f cleanup and decodes bytes stdout
    cleanup_calls: list[list[str]] = []

    def _timeout_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        cleanup_calls.append(cmd)
        if cmd[1] == "run":
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=5, output=b"partial")
        raise OSError("cleanup failed")

    monkeypatch.setattr(subprocess, "run", _timeout_run)
    timed_out = backend.execute("python:3.12-slim", tmp_path, "pytest", 5, SandboxPolicy())
    assert timed_out.timed_out is True
    assert timed_out.stdout == "partial"
    assert cleanup_calls[1][:3] == ["docker", "rm", "-f"]

    # Symlinked & non-UTF8 junit.xml are rejected
    fake_junit = tmp_path / "junit.xml"
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == fake_junit)
    with pytest.raises(SandboxInfraError):
        _read_junit_safely(fake_junit)

    monkeypatch.setattr(Path, "is_symlink", lambda self: False)
    bad_utf8 = tmp_path / "bad_junit.xml"
    bad_utf8.write_bytes(b"\xff\xfe")
    with pytest.raises(SandboxInfraError):
        _read_junit_safely(bad_utf8)

    # OSError on docker launch raises SandboxInfraError
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: (_ for _ in ()).throw(OSError("no docker")))
    with pytest.raises(SandboxInfraError):
        backend.execute("python:3.12-slim", tmp_path, "pytest", 5, SandboxPolicy())


def test_parse_junit_xml_handles_empty_and_malformed() -> None:
    assert parse_junit_xml("") == {}
    with pytest.raises(SandboxInfraError):
        parse_junit_xml("<bad")


def test_docker_junit_path_mismatch_and_contree_compat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = DockerSandboxBackend()
    sample_xml = '<testsuite tests="1"><testcase classname="tests.test_ok" name="test_a"/></testsuite>'

    def _fake_docker_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        # Locate mounted /ctf-out dir and inner sh -c script
        out_mount = next(arg for arg in cmd if ":/ctf-out:rw" in arg)
        host_out_dir = Path(out_mount.split(":/ctf-out:rw", 1)[0])
        inner_cmd = cmd[-1]
        # Verify inner_cmd copies /tmp/out/junit.xml into /ctf-out/junit.xml when present
        assert "/tmp/out/junit.xml" in inner_cmd
        assert "/ctf-out/junit.xml" in inner_cmd
        # Simulate pytest writing to /tmp/out/junit.xml and inner_cmd copying it
        (host_out_dir / "junit.xml").write_text(sample_xml, encoding="utf-8")
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="1 passed", stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_docker_run)
    res = backend.execute(
        "python:3.12-slim",
        tmp_path,
        "PYTHONPATH=src pytest -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml",
        15,
        SandboxPolicy(),
    )
    assert res.exit_code == 0
    assert parse_junit_xml(res.junit_xml) == {"tests.test_ok::test_a": "passed"}

    # ConTree's existing /tmp/out/junit.xml and /out/junit.xml extraction still works
    from factory.b2.contree import _extract_junit

    stdout, extracted = _extract_junit(f"ok\n__CTF_JUNIT_XML_START__\n{sample_xml}\n__CTF_JUNIT_XML_END__")
    assert stdout == "ok"
    assert parse_junit_xml(extracted) == {"tests.test_ok::test_a": "passed"}
