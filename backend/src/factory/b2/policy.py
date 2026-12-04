"""Security policy qualification for B2 SandboxRunner (fail-closed)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from factory.b0.errors import SecurityPolicyError

_ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_FORBIDDEN_ENV_SUBSTRS = ("SECRET", "TOKEN", "PASSWORD", "PRIVATE_KEY", "API_KEY", "ACCESS_KEY")
_FORBIDDEN_ENV_KEYS = frozenset({"PYTEST_ADDOPTS"})
_FORBIDDEN_ENV_PREFIXES = ("PYTHON", "LD_")


@dataclass(frozen=True)
class SandboxPolicy:
    """Mandatory isolation and resource limits for untrusted code execution."""

    network_disabled: bool = True
    non_root: bool = True
    drop_capabilities: bool = True
    no_new_privileges: bool = True
    credential_isolated: bool = True
    cpus: float = 1.0
    memory_mb: int = 512
    pids_limit: int = 64
    env: tuple[tuple[str, str], ...] = ()
    ro_files: tuple[tuple[str, str], ...] = ()

    @property
    def identity(self) -> str:
        return (
            f"net={int(self.network_disabled)}:nonroot={int(self.non_root)}:"
            f"cpus={self.cpus}:mem={self.memory_mb}m:pids={self.pids_limit}"
        )


def qualify_policy(policy: SandboxPolicy) -> str:
    """Verify all mandatory security invariants; fail closed with SecurityPolicyError."""
    if not policy.network_disabled:
        raise SecurityPolicyError("Sandbox policy violation: network must be disabled")
    if not policy.non_root:
        raise SecurityPolicyError("Sandbox policy violation: non-root execution required")
    if not policy.drop_capabilities:
        raise SecurityPolicyError("Sandbox policy violation: capabilities must be dropped")
    if not policy.no_new_privileges:
        raise SecurityPolicyError("Sandbox policy violation: no-new-privileges required")
    if not policy.credential_isolated:
        raise SecurityPolicyError("Sandbox policy violation: credential isolation required")
    if policy.cpus <= 0 or policy.memory_mb <= 0 or policy.pids_limit <= 0:
        raise SecurityPolicyError("Sandbox policy violation: resource limits must be positive")
    for k, v in policy.env:
        if not _ENV_KEY_RE.fullmatch(k):
            raise SecurityPolicyError(f"Sandbox policy violation: invalid env key {k!r}")
        if any(sub in k for sub in _FORBIDDEN_ENV_SUBSTRS):
            raise SecurityPolicyError(f"Sandbox policy violation: credential env key {k!r} is forbidden")
        if k in _FORBIDDEN_ENV_KEYS or any(k.startswith(pfx) for pfx in _FORBIDDEN_ENV_PREFIXES):
            raise SecurityPolicyError(f"Sandbox policy violation: runtime override env key {k!r} is forbidden")
        if any(ch in v for ch in ("\n", "\r", "\x00")):
            raise SecurityPolicyError(f"Sandbox policy violation: invalid env value for {k!r}")
    for rel, _content in policy.ro_files:
        norm = rel.replace("\\", "/").strip()
        parts = [p for p in norm.split("/") if p]
        if not norm or norm.startswith("/") or "\x00" in norm or ".." in parts or ".git" in parts:
            raise SecurityPolicyError(f"Sandbox policy violation: invalid ro_files path {rel!r}")
    return policy.identity
