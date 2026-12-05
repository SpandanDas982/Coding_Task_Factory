"""Sequential G1-G7 validation pipeline."""

from __future__ import annotations

from factory.b0.schemas import GateResult
from factory.gates.base import Gate, GateContext


class GatePipeline:
    """Runs validation gates sequentially, stopping on first fail or error."""

    def __init__(self, gates: list[Gate]) -> None:
        self._gates = gates

    def run(self, ctx: GateContext) -> list[GateResult]:
        """Execute gates in order, append to bundle.gate_results, and return collected GateResults."""
        results: list[GateResult] = []
        for gate in self._gates:
            if ctx.on_gate is not None:
                ctx.on_gate(gate.name, None)
            result = gate.run(ctx)
            results.append(result)
            ctx.bundle.gate_results.append(result)
            if ctx.on_gate is not None:
                ctx.on_gate(gate.name, result)
            if result.verdict in ("fail", "error"):
                break
        return results
