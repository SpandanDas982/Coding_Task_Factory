"""G4: Adversarial Arena and canned shortcut gate."""

from __future__ import annotations

from factory.b0.schemas import GateResult
from factory.gates.arena.evaluator import evaluate_arena
from factory.gates.base import GateContext


class ShortcutGate:
    """G4: Run Adversarial Arena to ensure weak tests do not pass wrong code."""

    name = "G4"

    def run(self, ctx: GateContext) -> GateResult:
        bundle = ctx.bundle
        if (
            not bundle.spec
            or not bundle.tests
            or not bundle.tests.files
            or not bundle.reference_patch
            or not bundle.reference_patch.files
        ):
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G4_MISSING_ARTIFACTS",
                detail="TaskSpec, non-empty tests, and reference patch are required for G4.",
                attempt_number=ctx.attempt_number,
            )

        arena_result, surviving, infra_error = evaluate_arena(
            ctx=ctx,
            repair_attempt=max(0, ctx.attempt_number - 1),
        )
        ctx.bundle.arena_result = arena_result
        ctx.surviving_witnesses = surviving

        if infra_error:
            return GateResult(
                gate=self.name,
                verdict="error",
                reason_code="INFRA_ERROR",
                detail=infra_error,
                attempt_number=ctx.attempt_number,
            )

        if surviving:
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G4_SURVIVING_ALTERNATIVE",
                detail=f"{len(surviving)} confirmed wrong alternative(s) passed tests.",
                evidence_refs=[w.alternative_hash for w in surviving],
                attempt_number=ctx.attempt_number,
            )

        return GateResult(
            gate=self.name,
            verdict="pass",
            detail="All confirmed wrong alternatives were killed.",
            attempt_number=ctx.attempt_number,
        )
