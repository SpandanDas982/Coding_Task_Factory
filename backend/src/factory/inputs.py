"""Deterministic run inputs recording and replay loading for Track 1."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from factory.b0.schemas import RepoSpec


class RunInputs(BaseModel):
    """Canonical inputs for a run used to ensure deterministic replay and gate deduplication."""

    run_id: str = ""
    existing_titles: list[str] = Field(default_factory=list)
    existing_specs: list[str] = Field(default_factory=list)
    existing_symbols: list[list[str]] = Field(default_factory=list)
    existing_refs: list[tuple[str, str]] = Field(default_factory=list)


def _is_replay_copy(run_id: str, task_data: dict[str, Any]) -> bool:
    """Identify if a task is from a replay copy rather than an original run."""
    low = run_id.lower()
    if "-replay" in low or low.startswith("replay-") or "replay" in low:
        return True
    return False


def _is_accepted_task(task_data: dict[str, Any]) -> bool:
    """Return True if task bundle passed all validation gates."""
    if task_data.get("error"):
        return False
    gate_results = task_data.get("gate_results")
    if not isinstance(gate_results, list) or not gate_results:
        return False
    for g in gate_results:
        if isinstance(g, dict) and g.get("verdict") in ("fail", "error"):
            return False
    return True


def gather_run_inputs(
    artifacts_dir: Path | None,
    repo_spec: RepoSpec | None = None,
    exclude_run_id: str | None = None,
) -> RunInputs:
    """Gather accepted tasks from the repository in deterministic order (excluding rejected/replays)."""
    if artifacts_dir is None or not artifacts_dir.is_dir():
        return RunInputs()

    discovered: list[tuple[str, str, dict[str, Any]]] = []

    for task_path in sorted(artifacts_dir.glob("**/task.json")):
        try:
            raw = task_path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except Exception:
            continue

        run_id = str(data.get("run_id") or task_path.parent.parent.parent.name)
        task_id = str(data.get("task_id") or task_path.parent.name)

        if exclude_run_id and run_id == exclude_run_id:
            continue
        manifest_path = task_path.parent.parent.parent / "manifest.json"
        manifest_data: dict[str, Any] = {}
        if manifest_path.is_file():
            try:
                manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                manifest_data = {}
        if manifest_data.get("mode") == "replay" or manifest_data.get("source_run_id") or _is_replay_copy(run_id, data):
            continue
        if repo_spec is not None and manifest_data.get("repo_sha") and manifest_data.get("repo_sha") != repo_spec.sha:
            continue
        if not _is_accepted_task(data):
            continue

        discovered.append((run_id, task_id, data))

    # Sort deterministically by run_id, task_id
    discovered.sort(key=lambda item: (item[0], item[1]))

    titles: list[str] = []
    specs: list[str] = []
    symbols: list[list[str]] = []
    refs: list[tuple[str, str]] = []

    for run_id, task_id, data in discovered:
        idea = data.get("idea", {})
        spec = data.get("spec", {})

        title = idea.get("title") or spec.get("title")
        if title and title not in titles:
            titles.append(title)

        desc = spec.get("description", "")
        spec_text = f"{title}\n{desc}".strip() if title else desc.strip()
        if spec_text:
            specs.append(spec_text)
            refs.append((run_id, task_id))

        sym_set: set[str] = set()
        for sig in spec.get("interface", []):
            if isinstance(sig, dict) and sig.get("name"):
                sym_set.add(sig["name"])
        cand_sym = (idea.get("candidate") or {}).get("symbol")
        if cand_sym:
            sym_set.add(cand_sym)

        symbols.append(sorted(sym_set))

    return RunInputs(
        run_id=exclude_run_id or "",
        existing_titles=titles,
        existing_specs=specs,
        existing_symbols=symbols,
        existing_refs=refs,
    )


def record_run_inputs(artifacts_dir: Path, run_id: str, inputs: RunInputs) -> Path:
    """Persist run inputs to artifacts_dir/<run_id>/inputs.json and runs/<run_id>/inputs.json."""
    inputs.run_id = run_id
    content = inputs.model_dump_json(indent=2)

    primary_path = artifacts_dir / run_id / "inputs.json"
    primary_path.parent.mkdir(parents=True, exist_ok=True)
    primary_path.write_text(content, encoding="utf-8")

    runs_path = artifacts_dir / "runs" / run_id / "inputs.json"
    runs_path.parent.mkdir(parents=True, exist_ok=True)
    runs_path.write_text(content, encoding="utf-8")

    return primary_path


def load_run_inputs(artifacts_dir: Path, source_run_id: str) -> RunInputs | None:
    """Load persisted RunInputs for source_run_id, falling back to legacy recovery if absent."""
    candidate_paths = [
        artifacts_dir / source_run_id / "inputs.json",
        artifacts_dir / "runs" / source_run_id / "inputs.json",
    ]
    for path in candidate_paths:
        if path.is_file() and not path.is_symlink():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                return RunInputs.model_validate(data)
            except Exception:
                pass

    # Legacy recovery: check if source run predates inputs.json
    source_dir = artifacts_dir / source_run_id
    if source_dir.is_dir():
        source_mtime = source_dir.stat().st_mtime
        legacy = _recover_legacy_inputs(artifacts_dir, source_run_id, source_mtime)
        if legacy:
            record_run_inputs(artifacts_dir, source_run_id, legacy)
            return legacy

    return None


def _recover_legacy_inputs(artifacts_dir: Path, source_run_id: str, source_mtime: float) -> RunInputs | None:
    """Recover legacy inputs for runs created before inputs.json was persisted."""
    discovered: list[tuple[str, str, dict[str, Any]]] = []

    for task_path in sorted(artifacts_dir.glob("**/task.json")):
        try:
            data = json.loads(task_path.read_text(encoding="utf-8"))
        except Exception:
            continue

        run_id = str(data.get("run_id") or task_path.parent.parent.parent.name)
        task_id = str(data.get("task_id") or task_path.parent.name)

        if run_id == source_run_id or _is_replay_copy(run_id, data) or not _is_accepted_task(data):
            continue

        # Check if run directory was created before the source run
        run_dir = artifacts_dir / run_id
        if run_dir.exists() and run_dir.stat().st_mtime >= source_mtime:
            continue

        discovered.append((run_id, task_id, data))

    discovered.sort(key=lambda item: (item[0], item[1]))

    titles: list[str] = []
    specs: list[str] = []
    symbols: list[list[str]] = []
    refs: list[tuple[str, str]] = []

    for run_id, task_id, data in discovered:
        idea = data.get("idea", {})
        spec = data.get("spec", {})

        title = idea.get("title") or spec.get("title")
        if title and title not in titles:
            titles.append(title)

        desc = spec.get("description", "")
        spec_text = f"{title}\n{desc}".strip() if title else desc.strip()
        if spec_text:
            specs.append(spec_text)
            refs.append((run_id, task_id))

        sym_set: set[str] = set()
        for sig in spec.get("interface", []):
            if isinstance(sig, dict) and sig.get("name"):
                sym_set.add(sig["name"])
        cand_sym = (idea.get("candidate") or {}).get("symbol")
        if cand_sym:
            sym_set.add(cand_sym)

        symbols.append(sorted(sym_set))

    return RunInputs(
        run_id=source_run_id,
        existing_titles=titles,
        existing_specs=specs,
        existing_symbols=symbols,
        existing_refs=refs,
    )
