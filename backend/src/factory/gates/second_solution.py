"""G7: Blind second solution from another model family must pass."""

from __future__ import annotations

from factory.b0.errors import (
    BudgetExhaustedError,
    ReplayMismatchError,
    SandboxInfraError,
    SecurityPolicyError,
)
from factory.b0.schemas import GateResult
from factory.gates.base import GateContext, check_sandbox_outcome, run_sandbox_tests


class SecondSolutionGate:
    """G7: Verify a blind second solution passes the test suite."""

    name = "G7"

    def run(self, ctx: GateContext) -> GateResult:
        bundle = ctx.bundle
        if (not bundle.second_patch or not bundle.second_patch.files) and ctx.second_solution_fn is not None:
            try:
                patch = ctx.second_solution_fn()
                if patch and patch.files:
                    ctx.bundle = ctx.bundle.model_copy(update={"second_patch": patch})
                    bundle = ctx.bundle
            except (BudgetExhaustedError, ReplayMismatchError, SecurityPolicyError, SandboxInfraError):
                raise
            except Exception as exc:
                return GateResult(
                    gate=self.name,
                    verdict="fail",
                    reason_code="G7_SECOND_SOLUTION_ERROR",
                    detail=f"Second solution generation failed: {exc}",
                    attempt_number=ctx.attempt_number,
                )

        if (
            not bundle.second_patch
            or not bundle.second_patch.files
            or not bundle.tests
            or not bundle.tests.files
        ):
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G7_MISSING_SECOND_SOLUTION",
                detail="Second solution patch and non-empty tests are required for G7.",
                attempt_number=ctx.attempt_number,
            )

        res = run_sandbox_tests(ctx, bundle.second_patch, bundle.tests)
        outcome = check_sandbox_outcome(self.name, res, ctx.attempt_number)
        if outcome:
            return outcome
        if res.exit_code != 0 or any(v in ("failed", "error") for v in (res.tests or {}).values()):
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G7_SECOND_SOLUTION_FAILED",
                detail=f"Second solution exited with code {res.exit_code}.",
                attempt_number=ctx.attempt_number,
            )

        return GateResult(
            gate=self.name,
            verdict="pass",
            detail="Blind second solution passed.",
            attempt_number=ctx.attempt_number,
        )
