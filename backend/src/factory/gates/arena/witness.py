"""Witness qualification for Adversarial Arena."""

from __future__ import annotations

import json

from factory.b0.contracts import LLMClient
from factory.b0.schemas import TaskSpec, Witness
from factory.gates.arena.alternatives import AlternativeCandidate
from factory.gates.base import clean_json_response


def find_witness(
    llm: LLMClient, spec: TaskSpec, candidate: AlternativeCandidate
) -> Witness:
    """Find a concrete counterexample proving `candidate` violates `spec`."""
    req_id = spec.requirements[0].id if spec.requirements else "REQ-1"
    prompt = (
        f"Find a concrete input where this code violates the spec:\n"
        f"Spec: {spec.description}\n"
        f"Requirements: {[(r.id, r.text) for r in spec.requirements]}\n"
        f"Code: {candidate.patch.files}\n\n"
        "Return JSON with keys 'requirement_id', 'input', 'expected', 'observed', 'valid' (boolean)."
    )
    res = llm.complete(
        role="arena_witness",
        messages=[{"role": "user", "content": prompt}],
    )
    raw = res if isinstance(res, str) else getattr(res, "content", "{}")
    cleaned = clean_json_response(raw)
    try:
        data = json.loads(cleaned)
    except (json.JSONDecodeError, TypeError):
        return Witness(
            requirement_id=req_id,
            input=None,
            expected=None,
            observed=None,
            alternative_hash=candidate.alt_hash,
            qualification_status="unresolved",
        )

    if not isinstance(data, dict):
        return Witness(
            requirement_id=req_id,
            input=None,
            expected=None,
            observed=None,
            alternative_hash=candidate.alt_hash,
            qualification_status="unresolved",
        )

    has_values = (
        data.get("valid") is True
        and "input" in data
        and "expected" in data
        and "observed" in data
        and data.get("expected") != data.get("observed")
    )
    status = "qualified" if has_values else "invalid"
    target_req_id = str(data.get("requirement_id") or req_id)

    return Witness(
        requirement_id=target_req_id,
        input=data.get("input"),
        expected=data.get("expected"),
        observed=data.get("observed"),
        alternative_hash=candidate.alt_hash,
        qualification_status=status,
    )
