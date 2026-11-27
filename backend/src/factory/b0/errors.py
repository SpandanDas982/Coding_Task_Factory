"""Shared domain and infrastructure exceptions for Coding Task Factory."""


class FactoryError(Exception):
    """Base exception for all factory errors."""


class PathValidationError(FactoryError):
    """Raised when a path violates traversal, symlink, protected, or allowlist rules."""


class SchemaValidationError(FactoryError):
    """Raised when an LLM or artifact payload fails schema validation."""


class BudgetExhaustedError(FactoryError):
    """Raised when call, token, wall-clock, or sandbox operation budgets are exceeded."""


class ReplayMismatchError(FactoryError):
    """Raised when replay sequence, request hash, or task hash does not match the journal."""


class SandboxInfraError(FactoryError):
    """Raised when sandbox execution fails due to infrastructure rather than test results."""


class SecurityPolicyError(FactoryError):
    """Raised when required sandbox security policies cannot be enforced."""
