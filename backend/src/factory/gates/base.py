"""Shared gate protocol, helpers, and internal GateContext for B9."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from factory.b0.contracts import LLMClient, SandboxRunner
from factory.b0.errors import PathValidationError, SandboxInfraError, SecurityPolicyError
from factory.b0.schemas import GateResult, Patch, SandboxResult, TaskBundle, TestSuite, Witness
from factory.b0.workspace import (
    DEFAULT_PROTECTED_FILES,
    validate_patch_paths,
    validate_relative_path,
)


@dataclass
class GateContext:
    """Internal execution context passed through G1-G7 (not part of B0)."""

    bundle: TaskBundle
    sandbox: SandboxRunner
    llm: LLMClient
    image: str = "python:3.13"
    timeout_s: int = 30
    test_cmd: str = "pytest -q"
    attempt_number: int = 1
    existing_specs: list[str] = field(default_factory=list)
    existing_symbols: list[set[str]] = field(default_factory=list)
    existing_refs: list[tuple[str, str]] = field(default_factory=list)
    surviving_witnesses: list[Witness] = field(default_factory=list)
    second_solution_fn: Any | None = None
    on_gate: Any | None = None


def clean_json_response(text: str) -> str:
    """Strip optional markdown code fences from an LLM JSON response."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\n", "", cleaned)
        cleaned = re.sub(r"\n```$", "", cleaned)
    return cleaned.strip()


def check_sandbox_outcome(
    gate_name: str, res: SandboxResult, attempt_number: int
) -> GateResult | None:
    """Return a failure/error GateResult if sandbox was blocked or had infra error, else None."""
    if res.termination_status == "blocked":
        detail = res.stderr_tail or res.infra_error or "Blocked by security or tamper policy."
        reason = "GRADING_TAMPER" if "GRADING_TAMPER" in detail else "SECURITY_VIOLATION"
        return GateResult(
            gate=gate_name,
            verdict="fail",
            reason_code=reason,
            detail=detail,
            attempt_number=attempt_number,
        )
    if res.infra_error or res.timed_out:
        return GateResult(
            gate=gate_name,
            verdict="error",
            reason_code="INFRA_ERROR",
            detail=res.infra_error or "Sandbox timed out.",
            attempt_number=attempt_number,
        )
    return None


_COLLECTION_EXIT_CODES = {2, 3, 4, 5}
_NON_BEHAVIORAL_ERRORS = (
    "syntaxerror",
    "importerror",
    "modulenotfounderror",
    "indentationerror",
    "collectionerror",
)


def is_collection_or_syntax_error(res: SandboxResult) -> bool:
    """Return True when pytest failed during collection/import/syntax rather than behaviorally."""
    if res.exit_code == 0 and res.tests and all(v == "passed" for v in res.tests.values()):
        return False
    if res.exit_code in _COLLECTION_EXIT_CODES:
        return True
    combined_output = f"{res.stdout_tail}\n{res.stderr_tail}".lower()
    return any(err in combined_output for err in _NON_BEHAVIORAL_ERRORS)


def run_sandbox_tests(
    ctx: GateContext,
    patch: Patch,
    tests: TestSuite | None = None,
    cmd: str | None = None,
) -> SandboxResult:
    """Validate patch and test paths, then execute test command via SandboxRunner."""
    allowlist = ctx.bundle.spec.allowed_paths if (ctx.bundle.spec and ctx.bundle.spec.allowed_paths) else None
    try:
        validate_patch_paths(patch, allowlist=allowlist)
        if tests and tests.files:
            for test_path in tests.files:
                validate_relative_path(
                    test_path,
                    protected_prefixes=(".git/", ".github/"),
                    protected_files=DEFAULT_PROTECTED_FILES,
                )
                if test_path in patch.files:
                    raise PathValidationError(f"Test path collides with patch path: {test_path!r}")
    except PathValidationError as exc:
        return SandboxResult(
            exit_code=1,
            termination_status="blocked",
            stderr_tail=f"PATCH_SECURITY_VIOLATION: {exc}",
        )

    overlay_files = dict(patch.files)
    if tests and tests.files:
        overlay_files.update(tests.files)

    try:
        res = ctx.sandbox.run(
            image=ctx.image,
            overlay=Patch(files=overlay_files),
            cmd=cmd or ctx.test_cmd,
            timeout_s=ctx.timeout_s,
        )
    except SecurityPolicyError as exc:
        return SandboxResult(
            exit_code=1,
            termination_status="blocked",
            stderr_tail=f"PATCH_SECURITY_VIOLATION: {exc}",
        )
    except SandboxInfraError as exc:
        return SandboxResult(exit_code=1, infra_error=str(exc))

    if res.termination_status == "blocked" or res.infra_error or res.timed_out:
        return res

    expected_ids = res.expected_test_ids or (tests.test_ids if tests else [])
    if res.exit_code in (0, 1) and not is_collection_or_syntax_error(res):
        def _norm(tid: str) -> str:
            if "::" in tid:
                p, n = tid.split("::", 1)
                p = p.replace("\\", "/")
                if p.endswith(".py"):
                    p = p[:-3]
                p = p.replace("/", ".")
                return f"{p}::{n}"
            return tid

        if expected_ids and res.actual_test_ids:
            actual_set = {_norm(tid) for tid in res.actual_test_ids}
            actual_bases = {_norm(tid).split("[", 1)[0] for tid in res.actual_test_ids}
            missing = [
                eid
                for eid in expected_ids
                if _norm(eid) not in actual_set and ("[" in eid or _norm(eid) not in actual_bases)
            ]
            if missing:
                return SandboxResult(
                    exit_code=1,
                    termination_status="blocked",
                    stderr_tail=f"GRADING_TAMPER_DETECTED: Missing expected tests: {sorted(missing)}",
                )

        if tests is not None and res.exit_code == 0 and not res.tests and not res.actual_test_ids:
            return SandboxResult(
                exit_code=1,
                termination_status="blocked",
                stderr_tail="GRADING_TAMPER_DETECTED: Zero tests executed or missing JUnit results.",
            )

        if res.exit_code == 0 and res.tests:
            actual_tests = res.tests
            if any(v in ("failed", "error") for v in actual_tests.values()):
                return SandboxResult(
                    exit_code=1,
                    termination_status="blocked",
                    stderr_tail="GRADING_TAMPER_DETECTED: JUnit reported failed/error tests despite exit_code=0.",
                )
            if all(v == "skipped" for v in actual_tests.values()):
                return SandboxResult(
                    exit_code=1,
                    termination_status="blocked",
                    stderr_tail="GRADING_TAMPER_DETECTED: Expected tests were skipped.",
                )
            if expected_ids:
                norm_actual = {_norm(k): v for k, v in actual_tests.items()}
                for eid in expected_ids:
                    neid = _norm(eid)
                    matching = [
                        v
                        for nk, v in norm_actual.items()
                        if nk == neid or ("[" not in neid and nk.split("[", 1)[0] == neid)
                    ]
                    if matching and any(v == "skipped" for v in matching):
                        return SandboxResult(
                            exit_code=1,
                            termination_status="blocked",
                            stderr_tail="GRADING_TAMPER_DETECTED: Expected tests were skipped.",
                        )

    return res


class Gate(Protocol):
    """Protocol implemented by each validation gate (G1-G7)."""

    name: str

    def run(self, ctx: GateContext) -> GateResult:
        """Execute this gate against the given GateContext."""
        ...
