"""Adversarial Arena evaluator: run tests against confirmed-wrong alternatives."""

from __future__ import annotations

from typing import Literal

from factory.b0.schemas import ArenaResult, Witness
from factory.gates.arena.alternatives import (
    AlternativeCandidate,
    build_canned_shortcuts,
    generate_targeted_alternatives,
)
from factory.gates.arena.witness import find_witness
from factory.gates.base import GateContext, is_collection_or_syntax_error, run_sandbox_tests

OutcomeStatus = Literal["killed", "survived", "invalid", "unresolved"]


def evaluate_arena(
    ctx: GateContext,
    repair_attempt: int = 0,
) -> tuple[ArenaResult, list[Witness], str | None]:
    """Run Arena against canned shortcuts and up to 2 targeted alternatives.

    Returns (ArenaResult, surviving_witnesses, infra_error).
    """
    bundle = ctx.bundle
    if (
        not bundle.spec
        or not bundle.tests
        or not bundle.tests.files
        or not bundle.reference_patch
        or not bundle.reference_patch.files
    ):
        return ArenaResult(repair_attempt=max(0, repair_attempt)), [], "Missing required artifacts for Arena."

    candidates: list[AlternativeCandidate] = []
    candidates.extend(build_canned_shortcuts(bundle.spec, bundle.reference_patch))
    candidates.extend(
        generate_targeted_alternatives(ctx.llm, bundle.spec, bundle.reference_patch, limit=2)
    )

    outcomes: dict[str, OutcomeStatus] = {}
    surviving_witnesses: list[Witness] = []
    witness_refs: list[str] = []
    seen_hashes: set[str] = set()

    for cand in candidates:
        if cand.alt_hash in seen_hashes:
            continue
        seen_hashes.add(cand.alt_hash)

        witness = find_witness(ctx.llm, bundle.spec, cand)
        if witness.qualification_status != "qualified":
            outcomes[cand.alt_hash] = witness.qualification_status
            continue

        res = run_sandbox_tests(ctx, cand.patch, bundle.tests)
        if res.termination_status == "blocked":
            outcomes[cand.alt_hash] = "invalid"
            continue
        if res.infra_error or res.timed_out:
            return (
                ArenaResult(
                    outcomes=outcomes,
                    witness_refs=witness_refs,
                    witnesses=surviving_witnesses,
                    repair_attempt=max(0, repair_attempt),
                ),
                surviving_witnesses,
                res.infra_error or "Sandbox timed out during Arena.",
            )

        if res.exit_code == 0:
            outcomes[cand.alt_hash] = "survived"
            surviving_witnesses.append(witness)
            witness_refs.append(witness.alternative_hash)
        elif is_collection_or_syntax_error(res):
            outcomes[cand.alt_hash] = "invalid"
        else:
            outcomes[cand.alt_hash] = "killed"

    return (
        ArenaResult(
            outcomes=outcomes,
            witness_refs=witness_refs,
            witnesses=surviving_witnesses,
            repair_attempt=max(0, repair_attempt),
        ),
        surviving_witnesses,
        None,
    )
