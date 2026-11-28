"""G1: Stub fails behaviorally and reference solution passes."""

from __future__ import annotations

from factory.b0.schemas import GateResult, SandboxResult
from factory.gates.base import (
    GateContext,
    check_sandbox_outcome,
    is_collection_or_syntax_error,
    run_sandbox_tests,
)


def _is_behavioral_failure(res: SandboxResult) -> bool:
    """Return True when pytest failed behaviorally (exit code 1, no collection error)."""
    if res.infra_error or res.timed_out or res.termination_status == "blocked":
        return False
    if is_collection_or_syntax_error(res):
        return False
    return res.exit_code == 1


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
        outcome = check_sandbox_outcome(self.name, ref_res, ctx.attempt_number)
        if outcome:
            return outcome
        if ref_res.exit_code != 0:
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G1_REFERENCE_FAILED",
                detail=f"Reference exited with code {ref_res.exit_code}.",
                attempt_number=ctx.attempt_number,
            )

        return GateResult(
            gate=self.name,
            verdict="pass",
            detail="Stub failed behaviorally and reference passed.",
            attempt_number=ctx.attempt_number,
        )
