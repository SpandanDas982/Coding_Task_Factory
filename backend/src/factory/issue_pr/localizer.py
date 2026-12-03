"""Evidence-based repository issue localization for Issue-to-PR."""

from __future__ import annotations

import ast
import json
import re
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from factory.b0.contracts import LLMClient
from factory.b0.errors import BudgetExhaustedError, PathValidationError, ReplayMismatchError, SecurityPolicyError
from factory.b0.schemas import Candidate
from factory.b0.workspace import validate_relative_path
from factory.b4.analyzer import extract_ast_symbols
from factory.issue_pr.models import AcceptanceCriterion

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "when", "does",
    "not", "are", "was", "were", "have", "has", "had", "fix", "bug", "error",
    "issue", "failing", "fails", "fail", "return", "returns", "should", "must",
}
_SECRET_NON_PY_RE = re.compile(r"(^|/)\.env(\.|$)|\.pem$|\.key$|credentials|secret", re.IGNORECASE)
_PROTECTED_BASENAMES = {"conftest.py", "setup.py", "pyproject.toml", "pytest.ini", "tox.ini", "setup.cfg"}
_PY_PATH_RE = re.compile(r"(?:\./)?[A-Za-z0-9_./-]+\.py\b")
_FILE_SYM_RE = re.compile(r"((?:\./)?[A-Za-z0-9_./-]+\.py)::([A-Za-z_][A-Za-z0-9_]*)")


class LocalizedTarget(BaseModel):
    """Grounded repository file and symbol selected for context or editing."""

    model_config = ConfigDict(extra="ignore")
    path: str
    symbol: str | None = None
    start_line: int = 1
    end_line: int = 1
    score: float = 0.0
    relevance_reason: str = ""
    evidence_source: str = "lexical_content"


class LocalizationResult(BaseModel):
    """Bounded localization output separating readable context, editable files, and trusted tests."""

    model_config = ConfigDict(extra="ignore")
    sufficient: bool
    status: Literal["localized", "insufficient_context"]
    context_files: list[LocalizedTarget] = Field(default_factory=list)
    editable_files: list[str] = Field(default_factory=list)
    trusted_test_files: list[str] = Field(default_factory=list)
    context_text: str = ""
    context_tokens_est: int = 0
    indexing_ms: float = 0.0
    ranking_ms: float = 0.0
    expansion_attempts: int = 0
    llm_calls: int = 0
    reason: str = ""


def is_excluded_repo_path(path: str) -> bool:
    norm = path.replace("\\", "/")
    parts = norm.split("/")
    if any(p in {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules"} for p in parts):
        return True
    if Path(norm).name.startswith(".env"):
        return True
    if not norm.endswith(".py") and _SECRET_NON_PY_RE.search(norm):
        return True
    return False


def is_test_or_protected_path(path: str) -> bool:
    norm = path.replace("\\", "/")
    name = Path(norm).name
    if name in _PROTECTED_BASENAMES:
        return True
    return "/tests/" in f"/{norm}" or norm.startswith("tests/") or name.startswith("test_") or name.endswith("_test.py")


def _extract_tokens(text: str) -> set[str]:
    raw = re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", text)
    tokens: set[str] = set()
    for tok in raw:
        low = tok.lower()
        if low not in _STOPWORDS:
            tokens.add(low)
        for part in re.split(r"_|(?<=[a-z])(?=[A-Z])", tok):
            plow = part.lower()
            if len(plow) >= 3 and plow not in _STOPWORDS:
                tokens.add(plow)
    return tokens


def _build_import_graph(source_files: dict[str, str]) -> dict[str, set[str]]:
    """Map each source file to other source files it imports."""
    module_to_path: dict[str, str] = {}
    for p in source_files:
        mod = p[:-3].replace("/", ".")
        module_to_path[mod] = p
        if ".src." in f".{mod}":
            short = mod.split(".src.", 1)[1] if ".src." in mod else mod
            module_to_path.setdefault(short, p)
        if mod.startswith("src."):
            module_to_path.setdefault(mod[4:], p)

    graph: dict[str, set[str]] = {p: set() for p in source_files}
    for p, content in source_files.items():
        try:
            tree = ast.parse(content)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            candidates: list[str] = []
            if isinstance(node, ast.Import):
                candidates.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                candidates.append(node.module)
                candidates.extend(f"{node.module}.{alias.name}" for alias in node.names)
            for mod in candidates:
                target = module_to_path.get(mod)
                if target and target != p:
                    graph[p].add(target)
    return graph


def _sanitize_excerpt_text(text: str) -> str:
    return (
        text.replace("</untrusted_repo_excerpt>", "&lt;/untrusted_repo_excerpt&gt;")
        .replace("<untrusted_repo_excerpt", "&lt;untrusted_repo_excerpt")
    )


def _format_excerpt(target: LocalizedTarget, content: str, *, full_file: bool, max_chars: int) -> str | None:
    lines = content.splitlines()
    start = 1 if full_file else max(1, target.start_line)
    end = len(lines) if full_file else min(len(lines), max(target.end_line, start))
    if not full_file and end - start < 40 and len(lines) <= 120:
        start, end = 1, len(lines)
    safe_sym = (target.symbol or "").replace('"', "'")
    safe_reason = target.relevance_reason.replace('"', "'")[:120]
    header = (
        f'<untrusted_repo_excerpt path="{target.path}" symbol="{safe_sym}" '
        f'lines="{start}-{end}" evidence="{target.evidence_source}" reason="{safe_reason}">\n'
    )
    footer = "\n</untrusted_repo_excerpt>"
    overhead = len(header) + len(footer)
    if max_chars <= overhead + 16:
        return None
    raw_body = "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, end + 1))
    safe_body = _sanitize_excerpt_text(raw_body)
    if full_file and len(safe_body) > max_chars - overhead:
        return None
    return header + safe_body[: max_chars - overhead] + footer


def localize_issue(
    *,
    repo_dir: Path,
    repo_files: dict[str, str],
    title: str,
    request_text: str,
    criteria: list[AcceptanceCriterion],
    additional_context: str = "",
    project_subdir: str = ".",
    trace_text: str = "",
    failing_test_ids: list[str] | None = None,
    llm: LLMClient | None = None,
    max_files: int = 8,
    max_context_tokens: int = 6000,
    max_expansions: int = 2,
    max_llm_calls: int = 1,
) -> LocalizationResult:
    """Locate relevant source files, symbols, and tests using deterministic signals + bounded expansion."""
    t_index0 = time.monotonic()
    prefix = "" if project_subdir == "." else f"{project_subdir.rstrip('/')}/"
    safe_py = {
        k: v
        for k, v in repo_files.items()
        if k.startswith(prefix) and k.endswith(".py") and not is_excluded_repo_path(k)
    }
    source_files = {k: v for k, v in safe_py.items() if not is_test_or_protected_path(k)}
    test_files = {k: v for k, v in safe_py.items() if is_test_or_protected_path(k)}

    if not source_files:
        return LocalizationResult(
            sufficient=False,
            status="insufficient_context",
            reason="No Python source files found in project scope.",
        )

    symbols_by_file: dict[str, list[Candidate]] = {}
    if repo_dir.is_dir():
        for cand in extract_ast_symbols(repo_dir):
            if cand.file in source_files:
                symbols_by_file.setdefault(cand.file, []).append(cand)
    for path, content in source_files.items():
        if path in symbols_by_file:
            continue
        try:
            tree = ast.parse(content, filename=path)
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                symbols_by_file.setdefault(path, []).append(
                    Candidate(
                        file=path,
                        symbol=node.name,
                        kind="class" if isinstance(node, ast.ClassDef) else "function",
                        start_line=node.lineno,
                        end_line=node.end_lineno or node.lineno,
                        loc=max(1, (node.end_lineno or node.lineno) - node.lineno + 1),
                    )
                )
    import_graph = _build_import_graph(source_files)
    indexing_ms = round((time.monotonic() - t_index0) * 1000, 3)

    t_rank0 = time.monotonic()
    issue_text = "\n".join([title, request_text, additional_context, *(c.text for c in criteria)]).strip()
    query_tokens = _extract_tokens(issue_text + "\n" + trace_text)
    raw_identifiers = {m.lower() for m in re.findall(r"[A-Za-z_][A-Za-z0-9_]+", issue_text)} - _STOPWORDS

    explicit_paths = {p[2:] if p.startswith("./") else p for p in _PY_PATH_RE.findall(issue_text)}
    if explicit_paths and not any(
        any(p == ep or p.endswith(f"/{ep}") for p in safe_py) for ep in explicit_paths
    ):
        return LocalizationResult(
            sufficient=False,
            status="insufficient_context",
            indexing_ms=indexing_ms,
            ranking_ms=round((time.monotonic() - t_rank0) * 1000, 3),
            reason=f"Explicitly referenced file(s) do not exist in repository: {', '.join(sorted(explicit_paths))}",
        )

    for raw_ep, sym in _FILE_SYM_RE.findall(issue_text):
        ep = raw_ep[2:] if raw_ep.startswith("./") else raw_ep
        matched_src = [p for p in source_files if p == ep or p.endswith(f"/{ep}")]
        if matched_src and not any(c.symbol == sym for p in matched_src for c in symbols_by_file.get(p, [])):
            return LocalizationResult(
                sufficient=False,
                status="insufficient_context",
                indexing_ms=indexing_ms,
                ranking_ms=round((time.monotonic() - t_rank0) * 1000, 3),
                reason=f"Referenced symbol `{sym}` does not exist in `{ep}`.",
            )

    trace_paths = {p[2:] if p.startswith("./") else p for p in _PY_PATH_RE.findall(trace_text)}
    failing_test_paths: set[str] = set()
    for tid in failing_test_ids or []:
        if "::" in tid:
            tpart = tid.split("::", 1)[0].lstrip("./")
            trace_paths.add(tpart)
            failing_test_paths.add(tpart)
    test_boosted_sources: set[str] = set()
    for tp in test_files:
        if any(tp == ftp or tp.endswith(f"/{ftp}") for ftp in failing_test_paths):
            tcontent = test_files[tp]
            for sp in source_files:
                if Path(sp).stem in tcontent:
                    test_boosted_sources.add(sp)

    scored: list[LocalizedTarget] = []
    for path in sorted(source_files.keys()):
        content = source_files[path]
        score = 0.0
        reasons: list[str] = []
        ev_source = "lexical_content"

        if any(path == ep or path.endswith(f"/{ep}") for ep in explicit_paths):
            score += 10.0
            reasons.append("explicitly named in issue")
            ev_source = "path_match"

        if path in test_boosted_sources or any(path == tp or path.endswith(f"/{tp}") for tp in trace_paths):
            score += 8.0
            reasons.append("present in trace or failing test")
            ev_source = "trace_or_test_id"

        best_sym: Candidate | None = None
        best_sym_score = 0.0
        for cand in symbols_by_file.get(path, []):
            sym_low = cand.symbol.lower()
            sym_toks = _extract_tokens(cand.symbol)
            if sym_low in query_tokens or sym_low in raw_identifiers or cand.symbol in issue_text:
                s_val = 6.0
            elif sym_toks and (sym_toks & query_tokens):
                s_val = min(5.0, 2.5 * len(sym_toks & query_tokens))
            else:
                s_val = 0.0
            if s_val > best_sym_score:
                best_sym_score = s_val
                best_sym = cand
        if best_sym is not None and best_sym_score > 0:
            score += best_sym_score
            reasons.append(f"symbol `{best_sym.symbol}` matches query")
            if ev_source == "lexical_content":
                ev_source = "symbol_match"

        path_toks = _extract_tokens(path) & query_tokens
        if path_toks:
            score += 4.0 * len(path_toks)
            reasons.append(f"path tokens {sorted(path_toks)[:3]}")
            if ev_source == "lexical_content":
                ev_source = "path_match"

        content_tokens = _extract_tokens(content)
        lex_hits = sorted(query_tokens & content_tokens)
        if lex_hits:
            score += min(6.0, 0.8 * len(lex_hits))
            reasons.append(f"lexical hits {lex_hits[:4]}")

        if score > 0:
            lines_count = len(content.splitlines()) or 1
            scored.append(
                LocalizedTarget(
                    path=path,
                    symbol=best_sym.symbol if best_sym else None,
                    start_line=best_sym.start_line if best_sym else 1,
                    end_line=best_sym.end_line if best_sym else min(lines_count, 80),
                    score=round(score, 2),
                    relevance_reason="; ".join(reasons),
                    evidence_source=ev_source,
                )
            )

    scored.sort(key=lambda t: (-t.score, t.path))
    if not scored:
        return LocalizationResult(
            sufficient=False,
            status="insufficient_context",
            indexing_ms=indexing_ms,
            ranking_ms=round((time.monotonic() - t_rank0) * 1000, 3),
            reason="No repository files matched issue description, symbols, or traces.",
        )

    llm_calls = 0
    if llm is not None and max_llm_calls > 0 and len(scored) >= 2 and abs(scored[0].score - scored[1].score) < 1.0:
        cand_summary = [{"path": t.path, "symbol": t.symbol, "reason": t.relevance_reason} for t in scored[:max_files]]
        prompt_issue = issue_text[: max(200, min(1500, max_context_tokens * 2))]
        try:
            res = llm.complete(
                role="WRITER",
                messages=[
                    {"role": "system", "content": "Select the most relevant existing file paths from candidates as JSON."},
                    {"role": "user", "content": f"Issue:\n{prompt_issue}\nCandidates:\n{json.dumps(cand_summary)}\nReturn JSON: {{\"paths\": [...]}}"},
                ],
            )
            llm_calls = 1
            raw = res.content if hasattr(res, "content") else str(res)
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                picked = [p for p in json.loads(m.group(0)).get("paths", []) if isinstance(p, str) and p in source_files]
                if picked:
                    rank_boost = {p: (len(picked) - i) * 2.0 for i, p in enumerate(picked)}
                    for t in scored:
                        if t.path in rank_boost:
                            t.score = round(t.score + rank_boost[t.path], 2)
                            t.evidence_source = "llm_disambiguation"
                    scored.sort(key=lambda t: (-t.score, t.path))
        except (BudgetExhaustedError, ReplayMismatchError, SecurityPolicyError):
            raise
        except Exception:
            pass

    selected = scored[:max_files]
    initial_editable_set: set[str] = set()
    for t in selected[: min(4, max_files)]:
        try:
            validate_relative_path(t.path, root=repo_dir if repo_dir.is_dir() else None)
            initial_editable_set.add(t.path)
        except PathValidationError:
            continue

    seen_paths = {t.path for t in selected}
    expansions = 0
    while expansions < max_expansions and len(selected) < max_files:
        added = False
        for t in list(selected):
            for dep in sorted(import_graph.get(t.path, set())):
                if dep in seen_paths or len(selected) >= max_files:
                    continue
                seen_paths.add(dep)
                lines_count = len(source_files[dep].splitlines()) or 1
                selected.append(
                    LocalizedTarget(
                        path=dep,
                        symbol=None,
                        start_line=1,
                        end_line=min(lines_count, 80),
                        score=round(t.score * 0.5, 2),
                        relevance_reason=f"imported by {t.path}",
                        evidence_source="import_neighbor",
                    )
                )
                added = True
        expansions += 1
        if not added:
            break

    max_chars = max(64, max_context_tokens * 4)
    chunks: list[str] = []
    total_chars = 0
    kept_context: list[LocalizedTarget] = []
    editable: list[str] = []
    for t in selected:
        sep = 2 if chunks else 0
        remaining = max_chars - total_chars - sep
        is_edit = t.path in initial_editable_set
        excerpt = _format_excerpt(t, source_files[t.path], full_file=is_edit, max_chars=remaining)
        if excerpt is None and is_edit:
            excerpt = _format_excerpt(t, source_files[t.path], full_file=False, max_chars=remaining)
            is_edit = False
        if excerpt is None:
            break
        chunks.append(excerpt)
        total_chars += sep + len(excerpt)
        kept_context.append(t)
        if is_edit:
            editable.append(t.path)

    trusted_tests: list[str] = []
    for tp in sorted(test_files.keys()):
        t_content = test_files[tp]
        if any(Path(ep).stem in t_content for ep in editable):
            trusted_tests.append(tp)
        if len(trusted_tests) >= 4:
            break

    context_text = "\n\n".join(chunks)
    ranking_ms = round((time.monotonic() - t_rank0) * 1000, 3)
    return LocalizationResult(
        sufficient=bool(editable),
        status="localized" if editable else "insufficient_context",
        context_files=kept_context,
        editable_files=editable,
        trusted_test_files=trusted_tests,
        context_text=context_text,
        context_tokens_est=len(context_text) // 4,
        indexing_ms=indexing_ms,
        ranking_ms=ranking_ms,
        expansion_attempts=expansions,
        llm_calls=llm_calls,
        reason=(
            f"Localized {len(editable)} editable target(s) and {len(kept_context)} context file(s)."
            if editable
            else "Context token budget too small for any complete editable file."
        ),
    )
