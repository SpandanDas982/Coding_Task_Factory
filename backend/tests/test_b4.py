"""Unit tests for B4 CodeAnalyzer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from factory.b0.errors import FactoryError, SandboxInfraError
from factory.b0.schemas import Patch, RepoSpec, SandboxResult
from factory.b4 import CodeAnalyzer, normalize_node_id
from factory.b4.analyzer import parse_coverage_json


def _repo_spec(local_path: str) -> RepoSpec:
    return RepoSpec(
        name="sample",
        url="https://github.com/example/sample",
        sha="abcdef1",
        license="MIT",
        local_path=local_path,
        image_tag="python:3.12-slim",
        image_digest="",
        test_cmd="pytest",
        baseline_ok=True,
        baseline_duration_s=1.0,
    )


class _FakeSandbox:
    def __init__(self, result: SandboxResult) -> None:
        self._result = result

    def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int) -> SandboxResult:
        return self._result


def test_b4_ranks_type_a_and_type_b_deterministically(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "cart.py").write_text(
        "class Cart:\n"
        "    async def calc(self, amount, rate):\n"
        "        return amount * (1 + rate / 100)\n\n"
        "def uncovered_helper(x):\n"
        "    y = x + 1\n"
        "    z = y * 2\n"
        "    w = z - 3\n"
        "    return w\n",
        encoding="utf-8",
    )
    (src / "test_nested.py").write_text("def test_skip_me(): pass\n", encoding="utf-8")

    # Includes unnormalized key, empty import-time context, and parametrized node ID
    coverage = {
        "./src\\cart.py": {
            2: ["", "tests\\test_cart.py::test_calc[a::b]"],
            3: ["./tests/test_cart.py::test_calc[a::b]"],
        }
    }

    analyzer = CodeAnalyzer()
    spec = _repo_spec(str(tmp_path))

    type_a_1 = analyzer.rank_candidates(spec, coverage=coverage, task_type="A")
    type_a_2 = analyzer.rank_candidates(spec, coverage=coverage, task_type="A")
    assert type_a_1 == type_a_2
    assert all(c.score > 0.0 for c in type_a_1)
    assert any(c.symbol == "Cart.calc" and c.kind == "method" for c in type_a_1)
    assert all("test_nested" not in c.file for c in type_a_1)
    assert type_a_1[0].covered_by == ["tests/test_cart.py::test_calc[a::b]"]

    type_b = analyzer.rank_candidates(spec, coverage=coverage, task_type="B")
    assert type_b[0].symbol == "uncovered_helper"
    assert type_b[0].coverage_pct == 0.0


def test_b4_collects_coverage_via_b2_and_handles_errors(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")

    cov_json = json.dumps(
        {"files": {"src/a.py": {"contexts": {"1": ["", "tests/test_a.py::test_f|run"], "2": ["tests/test_a.py::test_f|run"]}}}}
    )
    analyzer = CodeAnalyzer(sandbox=_FakeSandbox(SandboxResult(exit_code=0, stdout_tail=cov_json)))
    ranked = analyzer.rank_candidates(_repo_spec(str(tmp_path)), task_type="A")
    assert len(ranked) == 1
    assert ranked[0].symbol == "f"

    bad_analyzer = CodeAnalyzer(sandbox=_FakeSandbox(SandboxResult(exit_code=-1, infra_error="down")))
    with pytest.raises(SandboxInfraError):
        bad_analyzer.rank_candidates(_repo_spec(str(tmp_path)), task_type="A")

    assert normalize_node_id("./tests\\test_a.py::test_x[1::2]") == "tests/test_a.py::test_x[1::2]"
    assert parse_coverage_json("") == {}
    with pytest.raises(FactoryError):
        CodeAnalyzer().rank_candidates(_repo_spec(str(tmp_path)), task_type="C")  # type: ignore[arg-type]
    with pytest.raises(FactoryError):
        CodeAnalyzer().rank_candidates(_repo_spec(""))
    with pytest.raises(FactoryError):
        CodeAnalyzer().rank_candidates(_repo_spec(str(tmp_path / "missing")))
