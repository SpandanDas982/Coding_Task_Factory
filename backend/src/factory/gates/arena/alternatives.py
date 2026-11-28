"""Canned shortcuts and targeted incorrect alternatives for Adversarial Arena."""

from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import dataclass

from factory.b0.contracts import LLMClient
from factory.b0.schemas import Patch, TaskSpec
from factory.gates.base import clean_json_response


@dataclass(frozen=True)
class AlternativeCandidate:
    """A candidate incorrect implementation patch."""

    name: str
    patch: Patch
    kind: str  # "canned" or "targeted"

    @property
    def alt_hash(self) -> str:
        payload = json.dumps(self.patch.files, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _replace_function_body_ast(source: str, fn_name: str) -> str | None:
    """Replace `fn_name` body with `return None` using AST line/col spans."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    short_name = fn_name.split(".")[-1]
    target_node: ast.FunctionDef | ast.AsyncFunctionDef | None = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == short_name:
            target_node = node
            break

    if target_node is None or not target_node.body:
        return None

    lines = source.splitlines(keepends=True)
    first_stmt = target_node.body[0]
    last_stmt = target_node.body[-1]
    start_line = first_stmt.lineno - 1
    end_line = (last_stmt.end_lineno or last_stmt.lineno) - 1

    if first_stmt.lineno == target_node.lineno:
        # Single-line def such as `def f(x): return x`
        prefix = lines[start_line][: first_stmt.col_offset]
        new_lines = lines[:start_line] + [f"{prefix}return None\n"] + lines[end_line + 1 :]
    else:
        indent = " " * first_stmt.col_offset
        new_lines = lines[:start_line] + [f"{indent}return None\n"] + lines[end_line + 1 :]
    return "".join(new_lines)


def build_canned_shortcuts(
    spec: TaskSpec, reference_patch: Patch
) -> list[AlternativeCandidate]:
    """Build applicable canned shortcut patches (e.g. constant return None) preserving file structure."""
    if not reference_patch.files:
        return []
    sig = spec.interface[0] if spec.interface else None
    target = sig.file if (sig and sig.file in reference_patch.files) else list(reference_patch.files.keys())[0]
    original_code = reference_patch.files[target]
    fn_name = sig.name if sig else "solve"
    short_name = fn_name.split(".")[-1]

    new_code = _replace_function_body_ast(original_code, fn_name)
    if new_code is None:
        new_code = f"def {short_name}(*args, **kwargs):\n    return None\n"

    files = dict(reference_patch.files)
    files[target] = new_code
    return [
        AlternativeCandidate(
            name="canned_constant_return",
            patch=Patch(files=files),
            kind="canned",
        )
    ]


def generate_targeted_alternatives(
    llm: LLMClient, spec: TaskSpec, reference_patch: Patch, limit: int = 2
) -> list[AlternativeCandidate]:
    """Generate up to `limit` targeted incorrect alternatives in one LLM call."""
    if not reference_patch.files:
        return []
    sig = spec.interface[0] if spec.interface else None
    target = sig.file if (sig and sig.file in reference_patch.files) else list(reference_patch.files.keys())[0]
    prompt = (
        f"Generate {limit} distinct subtle incorrect Python implementations for:\n"
        f"Task: {spec.title}\n"
        f"Goal: {spec.description}\n"
        f"Requirements: {[r.text for r in spec.requirements]}\n"
        f"Edge cases: {spec.edge_cases}\n"
        f"Reference file content:\n{reference_patch.files[target]}\n\n"
        "Return a JSON list of objects with keys 'name' and 'code', where 'code' is the entire modified file content."
    )
    res = llm.complete(
        role="arena_generator",
        messages=[{"role": "user", "content": prompt}],
    )
    raw = res if isinstance(res, str) else getattr(res, "content", "[]")
    cleaned = clean_json_response(raw)
    try:
        items = json.loads(cleaned)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(items, list):
        return []

    candidates: list[AlternativeCandidate] = []
    for idx, item in enumerate(items[:limit]):
        if not isinstance(item, dict) or "code" not in item:
            continue
        code = str(item["code"])
        if code == reference_patch.files[target]:
            continue
        files = dict(reference_patch.files)
        files[target] = code
        name = str(item.get("name") or f"targeted_{idx + 1}")
        candidates.append(
            AlternativeCandidate(
                name=name,
                patch=Patch(files=files),
                kind="targeted",
            )
        )
    return candidates
