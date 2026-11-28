"""G6: Spec alignment judge flagging assertions unsupported by TaskSpec."""

from __future__ import annotations

import json

from factory.b0.schemas import GateResult
from factory.gates.base import GateContext, clean_json_response


class SpecAlignGate:
    """G6: Judge flags test assertions unsupported by the specification."""

    name = "G6"

    def run(self, ctx: GateContext) -> GateResult:
        bundle = ctx.bundle
        if not bundle.spec or not bundle.tests or not bundle.tests.files:
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G6_MISSING_ARTIFACTS",
                detail="TaskSpec and non-empty TestSuite are required for G6.",
                attempt_number=ctx.attempt_number,
            )

        prompt = (
            f"Check if all assertions in these tests are supported by the spec.\n"
            f"Title: {bundle.spec.title}\n"
            f"Description: {bundle.spec.description}\n"
            f"Requirements: {[(r.id, r.text) for r in bundle.spec.requirements]}\n"
            f"Edge Cases: {bundle.spec.edge_cases}\n"
            f"Out of Scope: {bundle.spec.out_of_scope}\n"
            f"Interface: {[sig.signature for sig in bundle.spec.interface]}\n"
            f"Tests:\n{bundle.tests.files}\n\n"
            "Return JSON with keys 'aligned' (boolean) and 'unsupported' (list of strings)."
        )
        res = ctx.llm.complete(
            role="spec_judge",
            messages=[{"role": "user", "content": prompt}],
        )
        raw = res if isinstance(res, str) else getattr(res, "content", "{}")
        cleaned = clean_json_response(raw)
        try:
            data = json.loads(cleaned)
        except (json.JSONDecodeError, TypeError):
            return GateResult(
                gate=self.name,
                verdict="error",
                reason_code="G6_JUDGE_PARSE_ERROR",
                detail="Spec alignment judge returned unparseable output.",
                attempt_number=ctx.attempt_number,
            )

        if not isinstance(data, dict) or "aligned" not in data:
            return GateResult(
                gate=self.name,
                verdict="error",
                reason_code="G6_JUDGE_PARSE_ERROR",
                detail="Spec alignment judge returned missing 'aligned' field.",
                attempt_number=ctx.attempt_number,
            )

        aligned = bool(data.get("aligned") is True)
        unsupported = data.get("unsupported", [])
        if not isinstance(unsupported, list):
            unsupported = [str(unsupported)] if unsupported else []

        if not aligned or unsupported:
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G6_UNSUPPORTED_ASSERTION",
                detail=f"Unsupported assertions: {unsupported}",
                attempt_number=ctx.attempt_number,
            )

        return GateResult(
            gate=self.name,
            verdict="pass",
            detail="All test assertions are supported by the spec.",
            attempt_number=ctx.attempt_number,
        )
