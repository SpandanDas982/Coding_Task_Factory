"""G2: Original repository test suite regression check."""

from __future__ import annotations

from factory.b0.schemas import GateResult
from factory.gates.base import GateContext, check_sandbox_outcome, run_sandbox_tests


class RegressionGate:
    """G2: Run original repo suite; explicitly skip for Type A tasks."""

    name = "G2"

    def run(self, ctx: GateContext) -> GateResult:
        bundle = ctx.bundle
        if bundle.idea.task_type == "A":
            return GateResult(
                gate=self.name,
                verdict="skip",
                reason_code="G2_SKIP_TYPE_A",
                detail="Type A tasks explicitly skip G2 regression.",
                attempt_number=ctx.attempt_number,
            )

        if not bundle.reference_patch or not bundle.reference_patch.files:
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G2_MISSING_REFERENCE",
                detail="Non-empty reference patch is required for G2.",
                attempt_number=ctx.attempt_number,
            )

        res = run_sandbox_tests(ctx, bundle.reference_patch, None, cmd=ctx.test_cmd)
        outcome = check_sandbox_outcome(self.name, res, ctx.attempt_number)
        if outcome:
            return outcome
        if res.exit_code != 0:
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G2_REGRESSION_FAILED",
                detail=f"Original repo suite exited with code {res.exit_code}.",
                attempt_number=ctx.attempt_number,
            )

        return GateResult(
            gate=self.name,
            verdict="pass",
            detail="Original repository test suite passed.",
            attempt_number=ctx.attempt_number,
        )
