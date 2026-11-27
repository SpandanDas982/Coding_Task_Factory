"""Security policy qualification for B2 SandboxRunner (fail-closed)."""

from __future__ import annotations

from dataclasses import dataclass

from factory.b0.errors import SecurityPolicyError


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
    return policy.identity
