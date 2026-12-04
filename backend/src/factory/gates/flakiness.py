"""G3: Three passing runs from clean checkpoints."""

from __future__ import annotations

from factory.b0.schemas import GateResult
from factory.gates.base import GateContext, check_sandbox_outcome, run_sandbox_tests


class FlakinessGate:
    """G3: Verify reference solution passes three consecutive clean runs."""

    name = "G3"

    def __init__(self, runs: int = 3) -> None:
        self._runs = runs

    def run(self, ctx: GateContext) -> GateResult:
        bundle = ctx.bundle
        if (
            not bundle.reference_patch
            or not bundle.reference_patch.files
            or not bundle.tests
            or not bundle.tests.files
        ):
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G3_MISSING_ARTIFACTS",
                detail="Non-empty reference patch and tests are required for G3.",
                attempt_number=ctx.attempt_number,
            )

        if self._runs <= 0:
            return GateResult(
                gate=self.name,
                verdict="error",
                reason_code="G3_INVALID_RUNS",
                detail="Runs count must be greater than zero.",
                attempt_number=ctx.attempt_number,
            )

        for i in range(1, self._runs + 1):
            res = run_sandbox_tests(ctx, bundle.reference_patch, bundle.tests)
            outcome = check_sandbox_outcome(self.name, res, ctx.attempt_number)
            if outcome:
                return outcome
            if res.exit_code != 0 or any(v in ("failed", "error") for v in (res.tests or {}).values()):
                return GateResult(
                    gate=self.name,
                    verdict="fail",
                    reason_code="G3_NONDETERMINISTIC",
                    detail=f"Run {i} of {self._runs} failed with exit code {res.exit_code}.",
                    attempt_number=ctx.attempt_number,
                )

        return GateResult(
            gate=self.name,
            verdict="pass",
            detail=f"All {self._runs} clean runs passed.",
            attempt_number=ctx.attempt_number,
        )
