"""Nebius ConTree sandbox backend for B2 IsolatedSandboxRunner."""

from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Any, Callable

from factory.b0.errors import SandboxInfraError
from factory.b2.policy import SandboxPolicy, qualify_policy
from factory.b2.runner import BackendExecution

DEFAULT_CONTREE_URL = "https://api.tokenfactory.nebius.com/sandboxes"
_JUNIT_START = "__CTF_JUNIT_XML_START__"
_JUNIT_END = "__CTF_JUNIT_XML_END__"
_UUID_LEN = 36


def _extract_junit(stdout: str) -> tuple[str, str]:
    start_idx = stdout.find(_JUNIT_START)
    if start_idx == -1:
        return stdout, ""
    end_idx = stdout.find(_JUNIT_END, start_idx)
    if end_idx == -1:
        return stdout, ""
    xml_start = start_idx + len(_JUNIT_START)
    junit_xml = stdout[xml_start:end_idx].strip()
    cleaned_stdout = (stdout[:start_idx] + stdout[end_idx + len(_JUNIT_END) :]).strip("\r\n")
    return cleaned_stdout, junit_xml


def _decode_stream(stream: Any) -> str:
    if stream is None:
        return ""
    val = getattr(stream, "value", "") or ""
    if getattr(stream, "encoding", "ascii") == "base64":
        try:
            return base64.b64decode(val).decode("utf-8", errors="replace")
        except Exception:
            return val
    return val


def _is_uuid(value: str) -> bool:
    return len(value) == _UUID_LEN and value.count("-") == 4


class ConTreeSandboxBackend:
    """Live Nebius ConTree sandbox backend using contree-client."""

    def __init__(
        self,
        url: str | None = None,
        token: str | None = None,
        project: str | None = None,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._url = url
        self._token = token
        self._project = project
        self._client_factory = client_factory
        self._image_cache: dict[str, str] = {}

    def _open_client(self) -> Any:
        if self._client_factory is not None:
            return self._client_factory()
        url = (self._url or os.getenv("CONTREE_URL") or DEFAULT_CONTREE_URL).strip()
        token = (self._token or os.getenv("NEBIUS_API_KEY") or "").strip()
        project = (self._project or os.getenv("NEBIUS_AI_PROJECT") or "").strip()
        if not token:
            raise SandboxInfraError("Missing NEBIUS_API_KEY for ConTree sandbox")
        if not project:
            raise SandboxInfraError("Missing NEBIUS_AI_PROJECT for ConTree sandbox")

        from contree_client.httpx import ContreeClient
        from contree_sdk.connection import profile_from_args

        profile = profile_from_args(token=token, url=url, project=project, auth_type="iam")
        return ContreeClient.from_profile(profile)

    def _resolve_image_uuid(self, client: Any, image: str) -> str:
        if _is_uuid(image):
            return image
        if image in self._image_cache:
            return self._image_cache[image]
        ref = image if image.startswith("tag:") else f"tag:{image}"
        resolved = client.resolve_image(ref)
        self._image_cache[image] = resolved
        return resolved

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

        from contree_client.models import InstanceNetworking, InstanceResourcesLimits

        wrapped_cmd = (
            f"mkdir -p /tmp/work /tmp/out && cd /tmp/work && ({cmd}); _rc=$?; "
            f"if [ -f /out/junit.xml ]; then echo '{_JUNIT_START}'; cat /out/junit.xml; echo '{_JUNIT_END}'; "
            f"elif [ -f /tmp/out/junit.xml ]; then echo '{_JUNIT_START}'; cat /tmp/out/junit.xml; echo '{_JUNIT_END}'; fi; "
            f"exit $_rc"
        )

        try:
            with self._open_client() as client:
                image_uuid = self._resolve_image_uuid(client, image)
                files_payload: dict[str, dict[str, Any]] = {}
                for path in sorted(workdir.rglob("*")):
                    if path.is_symlink() or not path.is_file():
                        continue
                    rel = path.relative_to(workdir).as_posix()
                    uploaded = client.upload_file(path.read_bytes())
                    files_payload[f"/tmp/work/{rel}"] = {
                        "uuid": uploaded.uuid,
                        "uid": 65534,
                        "gid": 65534,
                        "mode": "0644",
                    }

                spawn = client.spawn_instance(
                    image_uuid,
                    command=wrapped_cmd,
                    shell=True,
                    disposable=True,
                    cwd="/",
                    uid=65534,
                    gid=65534,
                    networking=InstanceNetworking(enabled=False),
                    resources_limits=InstanceResourcesLimits(
                        cpu=max(1, int(policy.cpus)),
                        memory_mib=policy.memory_mb,
                    ),
                    files=files_payload,
                    timeout=timeout_s,
                )
                try:
                    op = client.wait_operation(spawn.uuid)
                except Exception as wait_exc:
                    if "Events not yet available" in str(wait_exc) or "event log could not be read" in str(wait_exc):
                        op = client.wait_operation(spawn.uuid, follow_events=False)
                    else:
                        raise
        except SandboxInfraError:
            raise
        except Exception as exc:
            raise SandboxInfraError(f"ConTree execution failed: {exc}") from exc

        meta = getattr(op, "metadata", None)
        res = getattr(meta, "result", None) if meta is not None else None
        if res is None:
            err = getattr(op, "error", None) or getattr(op, "status", "unknown error")
            raise SandboxInfraError(f"ConTree operation returned no result: {err}")

        state = res.state
        raw_stdout = _decode_stream(getattr(res, "stdout", None))
        raw_stderr = _decode_stream(getattr(res, "stderr", None))
        stdout, junit_xml = _extract_junit(raw_stdout)
        return BackendExecution(
            exit_code=int(state.exit_code),
            stdout=stdout,
            stderr=raw_stderr,
            timed_out=bool(state.timed_out),
            junit_xml=junit_xml,
        )
