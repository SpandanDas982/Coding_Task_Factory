"""G1: Stub fails behaviorally and reference solution passes."""

from __future__ import annotations

import re

from factory.b0.schemas import GateResult, SandboxResult
from factory.gates.base import (
    GateContext,
    check_sandbox_outcome,
    is_collection_or_syntax_error,
    run_sandbox_tests,
)


def _is_test_defect(res: SandboxResult) -> tuple[bool, str]:
    """Classify confirmed test-side defects from structured sandbox execution evidence."""
    if is_collection_or_syntax_error(res):
        return True, "Test suite failed pytest collection or syntax validation."
    if res.exit_code == 2 and not res.tests:
        return True, "Pytest exited with collection/usage error (exit code 2) before running tests."
    if res.tests:
        outcomes = list(res.tests.values())
        if any(v == "error" for v in outcomes) and not any(v == "failed" for v in outcomes):
            return True, "Test suite errored during fixture/setup before assertions could run."
    return False, ""


def _is_behavioral_failure(res: SandboxResult) -> bool:
    """Return True when pytest failed behaviorally with collected test evidence."""
    if res.infra_error or res.timed_out or res.termination_status == "blocked":
        return False
    if is_collection_or_syntax_error(res):
        return False
    if res.exit_code != 1:
        return False
    if not res.tests and not res.actual_test_ids:
        return False
    if res.tests and not any(v == "failed" for v in res.tests.values()):
        return False
    return True


def _test_outcome(tests_dict: dict[str, str], expected_id: str) -> str | None:
    def _norm(tid: str) -> str:
        if "::" in tid:
            p, n = tid.split("::", 1)
            p = p.replace("\\", "/")
            if p.endswith(".py"):
                p = p[:-3]
            p = p.replace("/", ".")
            return f"{p}::{n}"
        return tid

    norm_eid = _norm(expected_id)
    norm_dict = {_norm(k): v for k, v in tests_dict.items()}
    if norm_eid in norm_dict:
        return norm_dict[norm_eid]
    matches = [v for k, v in norm_dict.items() if k.split("[", 1)[0] == norm_eid]
    if matches:
        if any(v == "failed" for v in matches):
            return "failed"
        if any(v == "error" for v in matches):
            return "error"
        if all(v == "passed" for v in matches):
            return "passed"
        return matches[0]
    return None


_SAFE_EXC_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Warning)):\s+(.+)$")


def _extract_safe_exception_summary(res: SandboxResult) -> str:
    """Extract sanitized exception lines from sandbox output without leaking test assertions."""
    combined = "\n".join(part for part in (res.stdout_tail, res.stderr_tail) if part)
    lines: list[str] = []
    for raw in combined.splitlines():
        stripped = raw.strip()
        if not stripped or not stripped.startswith("E "):
            continue
        msg = stripped[2:].strip()
        m = _SAFE_EXC_LINE_RE.match(msg)
        if not m or m.group(1).endswith("AssertionError"):
            continue
        if "assert " in msg.lower():
            continue
        if msg not in lines:
            lines.append(msg)
    return "; ".join(lines[:3])


def _reference_passed_with_evidence(res: SandboxResult, expected_ids: list[str]) -> bool:
    """Return True when reference exited 0 and collected passing test evidence."""
    if res.exit_code != 0:
        return False
    if not res.tests and not res.actual_test_ids:
        return False
    if res.tests:
        if any(v != "passed" for v in res.tests.values()):
            return False
        if expected_ids and not all(_test_outcome(res.tests, tid) == "passed" for tid in expected_ids):
            return False
    return True


class FailPassGate:
    """G1: Verify stub fails behaviorally and reference passes."""

    name = "G1"

    def run(self, ctx: GateContext) -> GateResult:
        bundle = ctx.bundle
        if (
            not bundle.stub_patch
            or not bundle.stub_patch.files
            or not bundle.reference_patch
            or not bundle.reference_patch.files
            or not bundle.tests
            or not bundle.tests.files
        ):
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G1_MISSING_ARTIFACTS",
                detail="Stub patch, reference patch, and non-empty tests are required.",
                attempt_number=ctx.attempt_number,
            )

        stub_res = run_sandbox_tests(ctx, bundle.stub_patch, bundle.tests)
        outcome = check_sandbox_outcome(self.name, stub_res, ctx.attempt_number)
        if outcome:
            return outcome
        if not _is_behavioral_failure(stub_res):
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G1_STUB_DID_NOT_FAIL_BEHAVIORALLY",
                detail=f"Stub exited with code {stub_res.exit_code} (not a behavioral failure).",
                attempt_number=ctx.attempt_number,
            )

        ref_res = run_sandbox_tests(ctx, bundle.reference_patch, bundle.tests)
        if ref_res.termination_status == "blocked" and "Zero tests executed" in ref_res.stderr_tail:
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G1_MISSING_TEST_EVIDENCE",
                detail="Reference exited with code 0. No test evidence collected.",
                attempt_number=ctx.attempt_number,
            )
        outcome = check_sandbox_outcome(self.name, ref_res, ctx.attempt_number)
        if outcome:
            return outcome
        if not _reference_passed_with_evidence(ref_res, bundle.tests.test_ids):
            is_t_def, t_reason = _is_test_defect(ref_res)
            failed = [k for k, v in (ref_res.tests or {}).items() if v != "passed"]
            detail_msg = f"Reference exited with code {ref_res.exit_code}."
            if is_t_def:
                detail_msg = f"{t_reason} {detail_msg}"
            if failed:
                detail_msg += f" Failing tests: {sorted(failed)}."
            elif not ref_res.tests and not ref_res.actual_test_ids:
                detail_msg += " No test evidence collected."
            err_summary = _extract_safe_exception_summary(ref_res)
            if err_summary:
                detail_msg += f" Error: {err_summary}."
            if is_t_def:
                reason_code = "G1_TEST_DEFECT"
            elif not ref_res.tests and not ref_res.actual_test_ids:
                reason_code = "G1_MISSING_TEST_EVIDENCE"
            else:
                reason_code = "G1_REFERENCE_FAILED"
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code=reason_code,
                detail=detail_msg,
                attempt_number=ctx.attempt_number,
            )

        return GateResult(
            gate=self.name,
            verdict="pass",
            detail="Stub failed behaviorally and reference passed.",
            attempt_number=ctx.attempt_number,
        )
