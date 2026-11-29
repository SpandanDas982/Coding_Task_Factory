"""B6: SpecWriter and Stubber — frozen TaskSpec, AST stubbing, and sanitized Snapshot."""

import ast
import json
import textwrap
from pydantic import ValidationError

from factory.b0 import (
    LLMClient,
    Patch,
    RepoSpec,
    SchemaValidationError,
    Snapshot,
    TaskIdea,
    TaskSpec,
    sanitize_snapshot,
    validate_patch_paths,
    validate_relative_path,
)


def _parse_spec(raw_content: str, parsed: dict | None) -> TaskSpec:
    data = parsed
    if data is None:
        try:
            data = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            raise SchemaValidationError(f"Invalid JSON from WRITER: {exc}") from exc
    try:
        spec = TaskSpec.model_validate(data)
    except ValidationError as exc:
        raise SchemaValidationError(f"Invalid TaskSpec payload: {exc}") from exc

    if not spec.allowed_paths:
        raise SchemaValidationError("TaskSpec.allowed_paths must not be empty")
    normalized_allowed = [validate_relative_path(p) for p in spec.allowed_paths]
    for sig in spec.interface:
        validate_relative_path(sig.file, allowlist=normalized_allowed)
    return spec.model_copy(update={"allowed_paths": normalized_allowed})


class SpecWriter:
    """Produces a frozen TaskSpec from a TaskIdea."""

    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    def write(
        self,
        idea: TaskIdea,
        repo: RepoSpec,
        feedback: str | None = None,
    ) -> TaskSpec:
        """Generate a frozen TaskSpec with stable requirement IDs and validated allowed paths."""
        messages = [
            {
                "role": "system",
                "content": (
                    "Write a precise, frozen TaskSpec with numbered Requirement IDs (R1, R2, ...), "
                    "exact Signature items, edge_cases, out_of_scope, and allowed_paths. "
                    "Keep stub_body minimal (e.g. 'raise NotImplementedError') and descriptions concise."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "repo": repo.name,
                        "idea": idea.model_dump(),
                        "feedback": feedback,
                    }
                ),
            },
        ]
        result = self._llm.complete("WRITER", messages, schema=TaskSpec)
        return _parse_spec(result.content, result.parsed)


class Stubber:
    """Creates importable AST-rewritten stubs and sanitized snapshots."""

    def make_stub_patch(
        self,
        spec: TaskSpec,
        source_files: dict[str, str],
        *,
        allow_append_new_symbol: bool = False,
    ) -> Patch:
        """Replace target function/method bodies with `raise NotImplementedError`, or append new stubs."""
        if not spec.allowed_paths:
            raise SchemaValidationError("TaskSpec.allowed_paths must not be empty")

        patched: dict[str, str] = {}
        for sig in spec.interface:
            if sig.file in source_files:
                base_src = patched.get(sig.file, source_files[sig.file])
                try:
                    updated = _stub_symbol_in_source(base_src, sig.name)
                except ValueError:
                    if not allow_append_new_symbol:
                        raise
                    updated = _append_stub_to_source(
                        base_src, sig.name, sig.signature, sig.stub_body
                    )
            else:
                base_src = patched.get(sig.file, "")
                updated = _append_stub_to_source(
                    base_src, sig.name, sig.signature, sig.stub_body
                )

            try:
                ast.parse(updated)
            except SyntaxError as exc:
                raise SchemaValidationError(f"Generated stub for {sig.file} has invalid syntax: {exc}") from exc
            patched[sig.file] = updated

        patch = Patch(files=patched)
        validate_patch_paths(patch, allowlist=spec.allowed_paths)
        return patch

    def make_snapshot(
        self,
        snapshot_id: str,
        repo: RepoSpec,
        all_files: list[str],
        hidden_paths: set[str],
        stub_patch: Patch,
    ) -> Snapshot:
        """Return a solver-visible Snapshot with hidden tests and .git stripped."""
        return sanitize_snapshot(
            snapshot_id=snapshot_id,
            repo=repo,
            all_files=all_files,
            hidden_paths=hidden_paths,
            stub_patch=stub_patch,
        )


def _append_stub_to_source(
    existing: str, symbol_name: str, signature: str, stub_body: str
) -> str:
    sig_line = signature.strip()
    if not sig_line.endswith(":"):
        sig_line = f"{sig_line}:"
    body_text = textwrap.dedent(stub_body).strip() or "raise NotImplementedError"

    if "." in symbol_name:
        cls_name, _ = symbol_name.split(".", 1)
        if existing.strip():
            tree = ast.parse(existing)
            for node in getattr(tree, "body", []):
                if isinstance(node, ast.ClassDef) and node.name == cls_name:
                    lines = existing.splitlines(keepends=True)
                    cls_indent = lines[node.lineno - 1][: node.col_offset]
                    method_indent = f"{cls_indent}    "
                    body_indent = f"{method_indent}    "
                    indented_body = "\n".join(
                        f"{body_indent}{line}" if line else "" for line in body_text.splitlines()
                    )
                    # Single-line class (e.g. `class Cart: pass`)
                    if node.body and node.body[0].lineno == node.lineno:
                        header_prefix = lines[node.lineno - 1][: node.body[0].col_offset].rstrip()
                        block = f"{header_prefix}\n{method_indent}{sig_line}\n{indented_body}\n"
                        return "".join(lines[: node.lineno - 1]) + block + "".join(lines[node.lineno:])

                    insert_idx = node.end_lineno or node.lineno
                    block = f"\n{method_indent}{sig_line}\n{indented_body}\n"
                    return "".join(lines[:insert_idx]) + block + "".join(lines[insert_idx:])

        # New file or class not yet present: emit class wrapper
        indented_body = "\n".join(f"        {line}" if line else "" for line in body_text.splitlines())
        prefix = f"{existing.rstrip()}\n\n" if existing.strip() else ""
        return f"{prefix}class {cls_name}:\n    {sig_line}\n{indented_body}\n"

    indented = "\n".join(f"    {line}" if line else "" for line in body_text.splitlines())
    prefix = f"{existing.rstrip()}\n\n" if existing.strip() else ""
    return f"{prefix}{sig_line}\n{indented}\n"


def _find_target_node(tree: ast.AST, symbol_name: str) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    if "." in symbol_name:
        cls_name, method_name = symbol_name.split(".", 1)
        for node in getattr(tree, "body", []):
            if isinstance(node, ast.ClassDef) and node.name == cls_name:
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == method_name:
                        return child
        return None

    for node in getattr(tree, "body", []):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == symbol_name:
            return node
    return None


def _stub_symbol_in_source(source: str, symbol_name: str) -> str:
    """Replace the body of `symbol_name` (or `Class.method`) with `raise NotImplementedError`."""
    tree = ast.parse(source)
    target_node = _find_target_node(tree, symbol_name)
    if target_node is None or not target_node.body:
        raise ValueError(f"Symbol {symbol_name!r} not found in source")

    lines = source.splitlines(keepends=True)
    first_stmt = target_node.body[0]
    last_stmt = target_node.body[-1]
    start_idx = first_stmt.lineno - 1
    end_idx = last_stmt.end_lineno or last_stmt.lineno

    # Single-line def (e.g. `def f(x): return x`): keep header up to body col_offset
    if first_stmt.lineno == target_node.lineno:
        header_line = lines[start_idx]
        header_prefix = header_line[: first_stmt.col_offset].rstrip()
        def_indent = header_line[: len(header_line) - len(header_line.lstrip())]
        body_indent = f"{def_indent}    "
        replacement = [f"{header_prefix}\n", f"{body_indent}raise NotImplementedError\n"]
        return "".join(lines[:start_idx] + replacement + lines[end_idx:])

    stmt_line = lines[start_idx]
    indent = stmt_line[: first_stmt.col_offset]
    if not indent:
        indent = " " * first_stmt.col_offset
    replacement = [f"{indent}raise NotImplementedError\n"]
    return "".join(lines[:start_idx] + replacement + lines[end_idx:])
