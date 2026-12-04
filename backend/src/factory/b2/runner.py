"""B2 IsolatedSandboxRunner and Docker contingency backend."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from factory.b0.errors import BudgetExhaustedError, SandboxInfraError
from factory.b0.schemas import Patch, SandboxResult
from factory.b0.workspace import validate_relative_path
from factory.b2.junit import parse_junit_xml
from factory.b2.policy import SandboxPolicy, qualify_policy

_TAIL_CHARS = 32768
_MAX_JUNIT_BYTES = 10 * 1024 * 1024
_MAX_BASE_FILE_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class BackendExecution:
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    junit_xml: str = ""


class SandboxBackend(Protocol):
    """Low-level execution backend for IsolatedSandboxRunner."""

    def execute(
        self,
        image: str,
        workdir: Path,
        cmd: str,
        timeout_s: int,
        policy: SandboxPolicy,
    ) -> BackendExecution: ...


def _ensure_world_readable(root: Path) -> None:
    try:
        if not root.is_symlink():
            os.chmod(root, 0o755)
        for path in root.rglob("*"):
            if path.is_symlink():
                continue
            os.chmod(path, 0o755 if path.is_dir() else 0o644)
    except OSError:
        pass


def _decode_output(raw: str | bytes | None) -> str:
    if raw is None:
        return ""
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    return raw


def _read_junit_safely(junit_path: Path) -> str:
    if junit_path.is_symlink():
        raise SandboxInfraError("Refusing to read symlinked junit.xml from sandbox")
    try:
        st = junit_path.lstat()
    except FileNotFoundError:
        return ""
    if stat.S_ISLNK(st.st_mode):
        raise SandboxInfraError("Refusing to read symlinked junit.xml from sandbox")
    if not stat.S_ISREG(st.st_mode):
        raise SandboxInfraError("Refusing to read non-regular junit.xml from sandbox")
    if st.st_size > _MAX_JUNIT_BYTES:
        raise SandboxInfraError("junit.xml exceeds maximum allowed size")
    try:
        fd = os.open(junit_path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            return f.read(_MAX_JUNIT_BYTES + 1)
    except (OSError, UnicodeDecodeError) as exc:
        raise SandboxInfraError(f"Failed to read junit.xml: {exc}") from exc


class DockerSandboxBackend:
    """Qualified Docker contingency backend with strict isolation flags."""

    def execute(
        self,
        image: str,
        workdir: Path,
        cmd: str,
        timeout_s: int,
        policy: SandboxPolicy,
    ) -> BackendExecution:
        qualify_policy(policy)
        if not image or image.startswith("-"):
            raise SandboxInfraError(f"Invalid sandbox image: {image!r}")
        if not cmd.strip():
            raise SandboxInfraError("Sandbox command must not be empty")

        _ensure_world_readable(workdir)
        container_name = f"ctf-sbx-{uuid.uuid4().hex[:12]}"
        out_dir = Path(tempfile.mkdtemp(prefix=f"{container_name}-out-"))
        cfg_dir: Path | None = None
        try:
            os.chmod(out_dir, 0o777)
        except OSError:
            pass

        extra_flags: list[str] = ["-e", "AWS_EC2_METADATA_DISABLED=true"]
        for k, v in policy.env:
            extra_flags.extend(["-e", f"{k}={v}"])
        if policy.ro_files:
            cfg_dir = Path(tempfile.mkdtemp(prefix=f"{container_name}-cfg-"))
            for rel, content in policy.ro_files:
                dest = (cfg_dir / rel.lstrip("/")).resolve()
                if not dest.is_relative_to(cfg_dir.resolve()):
                    raise SandboxInfraError(f"Invalid ro_files path: {rel!r}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")
            _ensure_world_readable(cfg_dir)
            extra_flags.extend(["-v", f"{cfg_dir}:/ctf-cfg:ro"])

        inner_cmd = (
            'mkdir -p /tmp/out /ctf-out && '
            'rm -f /ctf-out/junit.xml /tmp/out/junit.xml /out/junit.xml && '
            'if [ -n "$(ls -A /ctf-overlay)" ]; then cp -r /ctf-overlay/. /workspace/ || exit 125; fi; '
            f'({cmd}); _rc=$?; '
            'if [ ! -f /ctf-out/junit.xml ] && [ ! -L /ctf-out/junit.xml ]; then '
            'if [ -d /tmp/out ] && [ ! -L /tmp/out ] && [ -f /tmp/out/junit.xml ] && [ ! -L /tmp/out/junit.xml ]; then cp /tmp/out/junit.xml /ctf-out/junit.xml; '
            'elif [ -d /out ] && [ ! -L /out ] && [ -f /out/junit.xml ] && [ ! -L /out/junit.xml ]; then cp /out/junit.xml /ctf-out/junit.xml; fi; fi; '
            'exit $_rc'
        )
        docker_cmd = [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "--network=none",
            "--user=65534:65534",
            "--read-only",
            "--tmpfs=/workspace:rw,nosuid,nodev,size=512m",
            "--tmpfs=/tmp:rw,nosuid,nodev,size=256m",
            "--entrypoint=",
            f"--cpus={policy.cpus}",
            f"--memory={policy.memory_mb}m",
            f"--memory-swap={policy.memory_mb}m",
            f"--pids-limit={policy.pids_limit}",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            *extra_flags,
            "-e",
            "PYTEST_ADDOPTS=--junitxml=/ctf-out/junit.xml",
            "-v",
            f"{workdir}:/ctf-overlay:ro",
            "-v",
            f"{out_dir}:/ctf-out:rw",
            "-w",
            "/workspace",
            image,
            "sh",
            "-c",
            inner_cmd,
        ]
        try:
            proc = subprocess.run(
                docker_cmd,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
            if proc.returncode == 125:
                raise SandboxInfraError(
                    f"Docker daemon/CLI failure (exit 125): {(proc.stderr or '').strip()}"
                )
            junit_xml = _read_junit_safely(out_dir / "junit.xml")
            return BackendExecution(
                exit_code=proc.returncode,
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
                timed_out=False,
                junit_xml=junit_xml,
            )
        except subprocess.TimeoutExpired as exc:
            try:
                subprocess.run(
                    ["docker", "rm", "-f", container_name],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
            return BackendExecution(
                exit_code=124,
                stdout=_decode_output(exc.stdout),
                stderr=_decode_output(exc.stderr),
                timed_out=True,
            )
        except OSError as exc:
            raise SandboxInfraError(f"Docker execution failed: {exc}") from exc
        finally:
            shutil.rmtree(out_dir, ignore_errors=True)
            if cfg_dir is not None:
                shutil.rmtree(cfg_dir, ignore_errors=True)


class IsolatedSandboxRunner:
    """B2 SandboxRunner enforcing security policies, patch validation, and normalized results."""

    def __init__(
        self,
        backend: SandboxBackend | None = None,
        policy: SandboxPolicy | None = None,
        max_ops: int | None = None,
        base_dir: Path | None = None,
    ) -> None:
        self._policy = policy or SandboxPolicy()
        self._policy_identity = qualify_policy(self._policy)
        self._op_count = 0
        self._total_duration_s = 0.0
        self._max_ops = max_ops
        self._base_dir = base_dir
        if backend is not None:
            self._backend = backend
        elif os.getenv("SANDBOX_PROVIDER", "").strip().lower() == "contree":
            from factory.b2.contree import ConTreeSandboxBackend

            self._backend = ConTreeSandboxBackend()
        else:
            self._backend = DockerSandboxBackend()

    @property
    def op_count(self) -> int:
        return self._op_count

    @property
    def total_duration_s(self) -> float:
        return round(self._total_duration_s, 4)

    def run(
        self,
        image: str,
        overlay: Patch,
        cmd: str,
        timeout_s: int,
        trusted_tests: Patch | None = None,
    ) -> SandboxResult:
        if timeout_s <= 0:
            raise SandboxInfraError(f"timeout_s must be positive, got {timeout_s}")

        if self._max_ops is not None and self._op_count >= self._max_ops:
            raise BudgetExhaustedError(
                f"Sandbox operation budget exhausted ({self._op_count}/{self._max_ops})"
            )
        self._op_count += 1
        policy_id = qualify_policy(self._policy)
        op_id = uuid.uuid4().hex[:12]

        validated_files: dict[str, str] = {}
        for raw_path, content in overlay.files.items():
            rel = validate_relative_path(raw_path)
            validated_files[rel] = content
        if trusted_tests is not None:
            for raw_path, content in trusted_tests.files.items():
                rel = raw_path.replace("\\", "/")
                if not rel or rel.startswith("/") or ".." in rel.split("/") or ".git" in rel.split("/") or "\x00" in rel:
                    raise SandboxInfraError(f"Invalid trusted test path: {raw_path!r}")
                validated_files[rel] = content

        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix=f"ctf-sbx-{op_id}-") as tmp_dir:
            workdir = Path(tmp_dir)
            try:
                if self._base_dir is not None and self._base_dir.is_dir():
                    skip_parts = {".git", "node_modules", ".venv", "venv", "__pycache__"}
                    resolved_workdir = workdir.resolve()
                    for src_path in sorted(self._base_dir.rglob("*")):
                        if src_path.is_symlink() or not src_path.is_file():
                            continue
                        rel = src_path.relative_to(self._base_dir).as_posix()
                        if any(p in skip_parts for p in rel.split("/")) or rel in validated_files:
                            continue
                        if src_path.stat().st_size > _MAX_BASE_FILE_BYTES:
                            continue
                        dest = (workdir / rel).resolve()
                        if not dest.is_relative_to(resolved_workdir):
                            continue
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src_path, dest)

                for rel, content in validated_files.items():
                    dest = workdir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(content, encoding="utf-8")

                exec_res = self._backend.execute(
                    image=image,
                    workdir=workdir,
                    cmd=cmd,
                    timeout_s=timeout_s,
                    policy=self._policy,
                )
                tests = parse_junit_xml(exec_res.junit_xml, strict=True)
            except (SandboxInfraError, OSError) as exc:
                dur = round(time.monotonic() - start, 4)
                self._total_duration_s += dur
                return SandboxResult(
                    exit_code=-1,
                    timed_out=False,
                    infra_error=str(exc),
                    duration_s=dur,
                    operation_id=op_id,
                    termination_status="infra_error",
                    runtime_policy_identity=policy_id,
                )

        duration_s = round(time.monotonic() - start, 4)
        self._total_duration_s += duration_s
        termination = "timed_out" if exec_res.timed_out else "completed"
        return SandboxResult(
            exit_code=exec_res.exit_code,
            timed_out=exec_res.timed_out,
            infra_error=None,
            duration_s=duration_s,
            tests=tests,
            stdout_tail=exec_res.stdout[-_TAIL_CHARS:],
            stderr_tail=exec_res.stderr[-_TAIL_CHARS:],
            operation_id=op_id,
            termination_status=termination,
            runtime_policy_identity=policy_id,
            actual_test_ids=sorted(tests.keys()),
        )
