"""B4 CodeAnalyzer: AST symbol extraction, coverage context mapping, and deterministic ranking."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Literal

from factory.b0.contracts import SandboxRunner
from factory.b0.errors import FactoryError, SandboxInfraError
from factory.b0.schemas import Candidate, Patch, RepoSpec

# Mapping: relative_file -> {line_no: [pytest_node_id, ...]}
CoverageMap = dict[str, dict[int, list[str]]]

_EXCLUDED_DIRS = {".git", "tests", ".venv", "venv", "__pycache__", "node_modules"}


def _normalize_rel_path(raw: str) -> str:
    cleaned = raw.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def normalize_node_id(node_id: str) -> str:
    """Normalize only the file path prefix of a pytest node ID."""
    stripped = node_id.strip()
    if not stripped:
        return ""
    if "::" in stripped:
        file_part, rest = stripped.split("::", 1)
        return f"{_normalize_rel_path(file_part)}::{rest}"
    return _normalize_rel_path(stripped)


def parse_coverage_json(raw_json: str) -> CoverageMap:
    """Parse `coverage json` output (with contexts) into CoverageMap."""
    if not raw_json.strip():
        return {}
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise FactoryError(f"Invalid coverage JSON: {exc}") from exc

    files_obj = data.get("files", {}) if isinstance(data, dict) else {}
    cov_map: CoverageMap = {}
    for raw_file, info in files_obj.items():
        rel_file = _normalize_rel_path(str(raw_file))
        contexts = info.get("contexts", {}) if isinstance(info, dict) else {}
        line_map: dict[int, list[str]] = {}
        for line_str, ctx_list in contexts.items():
            try:
                line_no = int(line_str)
            except ValueError:
                continue
            nodes = [
                normalize_node_id(ctx.split("|", 1)[0])
                for ctx in ctx_list
                if isinstance(ctx, str) and ctx.split("|", 1)[0].strip()
            ]
            if nodes:
                line_map[line_no] = nodes
        if line_map:
            cov_map[rel_file] = line_map
    return cov_map


def extract_ast_symbols(repo_dir: Path) -> list[Candidate]:
    """Extract functions, methods, and classes from non-test Python files."""
    if not repo_dir.is_dir():
        raise FactoryError(f"Repository directory not found: {repo_dir}")

    repo_root = repo_dir.resolve()
    symbols: list[Candidate] = []
    for path in sorted(repo_dir.rglob("*.py")):
        if path.is_symlink():
            continue
        try:
            resolved = path.resolve()
            resolved.relative_to(repo_root)
        except (OSError, ValueError):
            continue

        rel = path.relative_to(repo_dir).as_posix()
        parts = rel.split("/")
        if any(p in _EXCLUDED_DIRS for p in parts):
            continue
        if parts[-1].startswith("test_") or parts[-1].endswith("_test.py"):
            continue

        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise FactoryError(f"Failed to read Python source {rel}: {exc}") from exc

        try:
            tree = ast.parse(source, filename=rel)
        except SyntaxError:
            continue

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end = node.end_lineno or node.lineno
                symbols.append(
                    Candidate(
                        file=rel,
                        symbol=node.name,
                        kind="function",
                        start_line=node.lineno,
                        end_line=end,
                        loc=max(1, end - node.lineno + 1),
                    )
                )
            elif isinstance(node, ast.ClassDef):
                c_end = node.end_lineno or node.lineno
                symbols.append(
                    Candidate(
                        file=rel,
                        symbol=node.name,
                        kind="class",
                        start_line=node.lineno,
                        end_line=c_end,
                        loc=max(1, c_end - node.lineno + 1),
                    )
                )
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        m_end = item.end_lineno or item.lineno
                        symbols.append(
                            Candidate(
                                file=rel,
                                symbol=f"{node.name}.{item.name}",
                                kind="method",
                                start_line=item.lineno,
                                end_line=m_end,
                                loc=max(1, m_end - item.lineno + 1),
                            )
                        )
    return symbols


def _score_type_a(coverage_pct: float, test_count: int, loc: int) -> float:
    if coverage_pct <= 0.0 or test_count == 0:
        return 0.0
    loc_bonus = 1.0 if 5 <= loc <= 80 else 0.6
    test_bonus = min(1.0, test_count / 3.0)
    return round((0.6 * (coverage_pct / 100.0)) + (0.25 * test_bonus) + (0.15 * loc_bonus), 4)


def _score_type_b(coverage_pct: float, loc: int) -> float:
    gap = max(0.0, 100.0 - coverage_pct) / 100.0
    loc_bonus = 1.0 if 5 <= loc <= 120 else 0.5
    return round((0.75 * gap) + (0.25 * loc_bonus), 4)


class CodeAnalyzer:
    """Deterministic AST + coverage candidate ranker for Type A and Type B tasks."""

    def __init__(self, sandbox: SandboxRunner | None = None) -> None:
        self._sandbox = sandbox

    def collect_coverage(self, repo_spec: RepoSpec, timeout_s: int = 120) -> CoverageMap:
        """Run pytest with coverage contexts in B2 SandboxRunner."""
        if self._sandbox is None:
            raise FactoryError("SandboxRunner is required to collect coverage")
        cmd = f"{repo_spec.test_cmd} --cov=. --cov-context=test && coverage json -o - --show-contexts"
        res = self._sandbox.run(repo_spec.image_tag, Patch(files={}), cmd, timeout_s)
        if res.infra_error is not None or res.timed_out:
            raise SandboxInfraError(f"Coverage collection failed: {res.infra_error or 'timeout'}")
        return parse_coverage_json(res.stdout_tail)

    def rank_candidates(
        self,
        repo_spec: RepoSpec,
        coverage: CoverageMap | None = None,
        task_type: Literal["A", "B"] = "A",
    ) -> list[Candidate]:
        if task_type not in ("A", "B"):
            raise FactoryError(f"Invalid task_type: {task_type!r}")
        if not repo_spec.local_path:
            raise FactoryError("RepoSpec.local_path is required for CodeAnalyzer")

        repo_dir = Path(repo_spec.local_path)
        raw_symbols = extract_ast_symbols(repo_dir)
        raw_cov = coverage if coverage is not None else (
            self.collect_coverage(repo_spec) if self._sandbox is not None else {}
        )
        cov_map: CoverageMap = {_normalize_rel_path(k): v for k, v in raw_cov.items()}

        scored: list[Candidate] = []
        for sym in raw_symbols:
            file_cov = cov_map.get(sym.file, {})
            covered_lines = 0
            covering_tests: set[str] = set()
            for line_no in range(sym.start_line, sym.end_line + 1):
                nodes = file_cov.get(line_no)
                if nodes:
                    valid_nodes = [normalize_node_id(n) for n in nodes if n and n.strip()]
                    if valid_nodes:
                        covered_lines += 1
                        covering_tests.update(valid_nodes)

            coverage_pct = round((covered_lines / sym.loc) * 100.0, 2) if sym.loc > 0 else 0.0
            sorted_tests = sorted(covering_tests)

            if task_type == "A":
                score = _score_type_a(coverage_pct, len(sorted_tests), sym.loc)
                if score == 0.0:
                    continue
            else:
                score = _score_type_b(coverage_pct, sym.loc)

            scored.append(
                sym.model_copy(
                    update={
                        "covered_by": sorted_tests,
                        "coverage_pct": coverage_pct,
                        "score": score,
                    }
                )
            )

        return sorted(
            scored,
            key=lambda c: (-c.score, c.file, c.start_line, c.symbol),
        )
