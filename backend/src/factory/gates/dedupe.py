"""G5: Deduplication using embeddings + symbol overlap, with TF-IDF fallback."""

from __future__ import annotations

import math
import re
from collections import Counter

from factory.b0.errors import (
    BudgetExhaustedError,
    ReplayMismatchError,
    SandboxInfraError,
    SecurityPolicyError,
)
from factory.b0.schemas import GateResult
from factory.gates.base import GateContext

_TOKEN_RE = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    val = dot / (na * nb)
    return 0.0 if (math.isnan(val) or math.isinf(val)) else val


def _tfidf_similarity(text_a: str, text_b: str, corpus: list[str]) -> float:
    tokens_a = Counter(_TOKEN_RE.findall(text_a.lower()))
    tokens_b = Counter(_TOKEN_RE.findall(text_b.lower()))
    if not tokens_a or not tokens_b:
        return 0.0
    vocab = set(tokens_a) | set(tokens_b)

    all_docs = corpus + [text_a]
    n_docs = len(all_docs)
    df: Counter[str] = Counter()
    for doc in all_docs:
        doc_tokens = set(_TOKEN_RE.findall(doc.lower()))
        for t in vocab:
            if t in doc_tokens:
                df[t] += 1

    vec_a = [tokens_a[t] * (math.log((n_docs + 1) / (df[t] + 1)) + 1.0) for t in vocab]
    vec_b = [tokens_b[t] * (math.log((n_docs + 1) / (df[t] + 1)) + 1.0) for t in vocab]
    return _cosine(vec_a, vec_b)


class DedupeGate:
    """G5: Reject duplicate specs using embeddings (or TF-IDF fallback) + symbol overlap."""

    name = "G5"

    def __init__(self, threshold: float = 0.85) -> None:
        self._threshold = threshold
        self.last_comparisons: list[dict[str, object]] = []

    def run(self, ctx: GateContext) -> GateResult:
        self.last_comparisons = []
        bundle = ctx.bundle
        if not bundle.spec:
            return GateResult(
                gate=self.name,
                verdict="fail",
                reason_code="G5_MISSING_SPEC",
                detail="TaskSpec is required for G5 deduplication.",
                attempt_number=ctx.attempt_number,
            )

        if not ctx.existing_specs:
            return GateResult(
                gate=self.name,
                verdict="pass",
                score=0.0,
                detail="No existing specs to compare against.",
                attempt_number=ctx.attempt_number,
            )

        current_text = f"{bundle.spec.title}\n{bundle.spec.description}"
        current_symbols = {sig.name for sig in bundle.spec.interface}
        if bundle.idea.candidate and getattr(bundle.idea.candidate, "symbol", None):
            current_symbols.add(bundle.idea.candidate.symbol)

        max_sim = 0.0
        used_method = "embeddings"
        vectors: list[list[float]] = []

        try:
            emb_res = ctx.llm.embed(
                role="dedupe_embed",
                texts=[current_text, *ctx.existing_specs],
            )
            vectors = emb_res.vectors
            if len(vectors) != len(ctx.existing_specs) + 1:
                used_method = "tfidf_fallback"
        except (BudgetExhaustedError, ReplayMismatchError, SecurityPolicyError, SandboxInfraError):
            raise
        except Exception:
            used_method = "tfidf_fallback"

        for idx, existing_text in enumerate(ctx.existing_specs):
            if used_method == "embeddings":
                sim = _cosine(vectors[0], vectors[idx + 1])
            else:
                sim = _tfidf_similarity(current_text, existing_text, ctx.existing_specs)

            if sim > max_sim:
                max_sim = sim

            other_symbols = (
                ctx.existing_symbols[idx] if idx < len(ctx.existing_symbols) else set()
            )
            comp_run_id, comp_task_id = (
                ctx.existing_refs[idx]
                if idx < len(ctx.existing_refs)
                else (bundle.run_id, f"existing-{idx + 1}")
            )
            self.last_comparisons.append(
                {
                    "task_id": bundle.task_id,
                    "attempt_number": ctx.attempt_number,
                    "compared_run_id": comp_run_id,
                    "compared_task_id": comp_task_id,
                    "compared_symbols": sorted(other_symbols),
                    "similarity": round(float(sim), 4),
                    "method": used_method,
                }
            )
            if current_symbols or other_symbols:
                symbol_overlap = bool(current_symbols & other_symbols)
            else:
                symbol_overlap = True

            effective_threshold = min(self._threshold, 0.60) if symbol_overlap else self._threshold

            if sim >= effective_threshold and symbol_overlap:
                return GateResult(
                    gate=self.name,
                    verdict="fail",
                    score=sim,
                    reason_code="G5_DUPLICATE_SPEC",
                    detail=f"Duplicate spec detected using {used_method} (similarity={sim:.2f}, overlap={symbol_overlap}).",
                    attempt_number=ctx.attempt_number,
                )

        return GateResult(
            gate=self.name,
            verdict="pass",
            score=max_sim,
            detail=f"No duplicate spec found using {used_method} (max_similarity={max_sim:.2f}).",
            attempt_number=ctx.attempt_number,
        )
