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
    """Evaluate a whitespace-delimited Reverse Polish Notation expression."""
    tokens = expression.split()
    if not tokens:
        raise ValueError("expression must not be empty")

    stack: list[float] = []
    for token in tokens:
        if token in {"+", "-", "*", "/"}:
            if len(stack) < 2:
                raise ValueError(f"insufficient operands for operator {token!r}")
            right = stack.pop()
            left = stack.pop()
            if token == "+":
                stack.append(left + right)
            elif token == "-":
                stack.append(left - right)
            elif token == "*":
                stack.append(left * right)
            else:
                if right == 0.0:
                    raise ZeroDivisionError("division by zero")
                stack.append(left / right)
        else:
            try:
                stack.append(float(token))
            except ValueError as exc:
                raise ValueError(f"invalid token: {token!r}") from exc

    if len(stack) != 1:
        raise ValueError("malformed RPN expression: leftover operands")
    return stack[0]
