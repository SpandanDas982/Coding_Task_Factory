"""Core calculation and statistics utilities."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable


@dataclass(frozen=True)
class SummaryStats:
    """Basic descriptive statistics for a non-empty numeric sequence."""

    count: int
    total: float
    mean: float
    minimum: float
    maximum: float
    stddev: float


def compute_stats(values: Iterable[float]) -> SummaryStats:
    """Compute descriptive statistics for a non-empty iterable of numbers."""
    items = [float(v) for v in values]
    if not items:
        raise ValueError("values must not be empty")

    count = len(items)
    total = sum(items)
    mean = total / count
    variance = sum((x - mean) ** 2 for x in items) / count
    return SummaryStats(
        count=count,
        total=total,
        mean=mean,
        minimum=min(items),
        maximum=max(items),
        stddev=math.sqrt(variance),
    )


def normalize_series(values: Iterable[float]) -> list[float]:
    """Scale values to [0.0, 1.0] using min-max normalization."""
    items = [float(v) for v in values]
    if not items:
        return []
    low = min(items)
    high = max(items)
    span = high - low
    if span == 0.0:
        return [0.0 for _ in items]
    return [(x - low) / span for x in items]


def evaluate_rpn(expression: str) -> float:
    raise NotImplementedError
