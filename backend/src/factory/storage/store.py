"""File-backed JSON run store implementing factory.b0.contracts.Store."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from factory.b0.errors import PathValidationError
from factory.b0.schemas import (
    DiffReport,
    Patch,
    RunManifest,
    RunSummary,
    TaskBundle,
    VerificationResult,
)
from factory.b0.workspace import validate_relative_path
from factory.storage.hashing import canonical_json, hash_task_content
from factory.storage.passport import build_passport, verify_passport_file

_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}\Z")


def _validate_id(value: str, label: str) -> str:
    if not _SAFE_ID_RE.match(value) or ".." in value:
        raise PathValidationError(f"Invalid {label}: {value!r}")
    return value


def _ensure_safe_dir(path: Path, root: Path) -> None:
    if path.is_symlink():
        raise PathValidationError(f"Symlink directory not allowed: {path}")
    if not path.resolve().is_relative_to(root.resolve()):
        raise PathValidationError(f"Path escapes store root: {path}")


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(canonical_json(data))
    os.replace(tmp, path)


def _validate_patch_paths_for_dir(base_dir: Path, patch: Patch | None) -> None:
    if not patch or not patch.files:
        return
    for rel_path in patch.files:
        if ":" in rel_path:
            raise PathValidationError(f"Invalid relative path: {rel_path!r}")
        validate_relative_path(
            rel_path,
            root=base_dir,
            protected_prefixes=(),
            protected_files=frozenset(),
        )


def _write_patch_dir(base_dir: Path, patch: Patch | None) -> None:
    if not patch or not patch.files:
        return
    for rel_path, content in patch.files.items():
        target = base_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            f.write(content)


class FileStore:
    """JSON run store under `<root>/<run_id>/`."""

    def __init__(self, root: str | Path = "runs") -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _run_dir(self, run_id: str) -> Path:
        safe_id = _validate_id(run_id, "run_id")
        run_dir = self.root / safe_id
        _ensure_safe_dir(run_dir, self.root)
        return run_dir

    def _task_dir(self, run_id: str, task_id: str) -> Path:
        safe_task = _validate_id(task_id, "task_id")
        run_dir = self._run_dir(run_id)
        task_dir = run_dir / "tasks" / safe_task
        _ensure_safe_dir(task_dir, self.root)
        return task_dir

    def save_task(self, bundle: TaskBundle, run_id: str | None = None) -> None:
        effective_run_id = run_id if run_id is not None else (bundle.run_id or "default")
        run_dir = self._run_dir(effective_run_id)
        task_dir = self._task_dir(effective_run_id, bundle.task_id)

        # Validate all patch paths before mutating disk
        _validate_patch_paths_for_dir(task_dir / "stub_files", bundle.stub_patch)
        _validate_patch_paths_for_dir(task_dir / "reference_files", bundle.reference_patch)
        _validate_patch_paths_for_dir(task_dir / "second_files", bundle.second_patch)
        if bundle.tests and bundle.tests.files:
            _validate_patch_paths_for_dir(task_dir / "hidden_tests", Patch(files=bundle.tests.files))

        # Clean stale artifacts on overwrite
        if task_dir.exists():
            shutil.rmtree(task_dir)
        task_dir.mkdir(parents=True, exist_ok=True)

        bundle.content_hash = hash_task_content(bundle)

        _write_json(task_dir / "task.json", bundle.model_dump(mode="json"))
        _write_json(task_dir / "gates.json", [g.model_dump(mode="json") for g in bundle.gate_results])
        _write_json(task_dir / "eval.json", [e.model_dump(mode="json") for e in bundle.eval_results])
        if bundle.arena_result:
            _write_json(task_dir / "arena.json", bundle.arena_result.model_dump(mode="json"))
        if bundle.spec:
            with open(task_dir / "spec.md", "w", encoding="utf-8") as f:
                f.write(f"# {bundle.spec.title}\n\n{bundle.spec.description}\n")

        _write_patch_dir(task_dir / "stub_files", bundle.stub_patch)
        _write_patch_dir(task_dir / "reference_files", bundle.reference_patch)
        _write_patch_dir(task_dir / "second_files", bundle.second_patch)
        if bundle.tests and bundle.tests.files:
            _write_patch_dir(task_dir / "hidden_tests", Patch(files=bundle.tests.files))

        repo_sha = ""
        env_id = ""
        manifest_path = run_dir / "manifest.json"
        if manifest_path.is_file() and not manifest_path.is_symlink():
            with open(manifest_path, "r", encoding="utf-8") as f:
                m_data = json.load(f)
                repo_sha = str(m_data.get("repo_sha", ""))
                env_id = str(m_data.get("runtime_identity", ""))

        passport = build_passport(bundle, task_dir, repo_sha=repo_sha, env_id=env_id)
        _write_json(task_dir / "passport.json", passport.model_dump(mode="json"))

    def save_run(self, manifest: RunManifest, summary: RunSummary) -> None:
        if manifest.run_id != summary.run_id:
            raise ValueError(f"Mismatched run_id: {manifest.run_id!r} != {summary.run_id!r}")
        run_dir = self._run_dir(manifest.run_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        _write_json(run_dir / "manifest.json", manifest.model_dump(mode="json"))
        _write_json(run_dir / "summary.json", summary.model_dump(mode="json"))

    def list_runs(self) -> list[str]:
        if not self.root.exists():
            return []
        return sorted(
            p.name
            for p in self.root.iterdir()
            if not p.is_symlink() and p.is_dir() and (p / "summary.json").is_file()
        )

    def load_run(self, run_id: str) -> RunSummary:
        summary_path = self._run_dir(run_id) / "summary.json"
        if summary_path.is_symlink() or not summary_path.is_file():
            raise FileNotFoundError(f"Run summary not found: {run_id}")
        with open(summary_path, "r", encoding="utf-8") as f:
            return RunSummary.model_validate(json.load(f))

    def load_task(self, run_id: str, task_id: str) -> TaskBundle:
        task_path = self._task_dir(run_id, task_id) / "task.json"
        if task_path.is_symlink() or not task_path.is_file():
            raise FileNotFoundError(f"Task not found: {run_id}/{task_id}")
        with open(task_path, "r", encoding="utf-8") as f:
            return TaskBundle.model_validate(json.load(f))

    def diff_runs(self, a: str, b: str) -> DiffReport:
        sum_a = self.load_run(a)
        sum_b = self.load_run(b)

        tasks_a_dir = self._run_dir(a) / "tasks"
        tasks_b_dir = self._run_dir(b) / "tasks"
        ids_a = (
            {p.name for p in tasks_a_dir.iterdir() if p.is_dir() and not p.is_symlink()}
            if tasks_a_dir.is_dir()
            else set()
        )
        ids_b = (
            {p.name for p in tasks_b_dir.iterdir() if p.is_dir() and not p.is_symlink()}
            if tasks_b_dir.is_dir()
            else set()
        )

        task_hashes: list[dict[str, str]] = []
        changed_tasks: list[str] = []
        for tid in sorted(ids_a & ids_b):
            tb_a = self.load_task(a, tid)
            tb_b = self.load_task(b, tid)
            hash_a = tb_a.content_hash or hash_task_content(tb_a)
            hash_b = tb_b.content_hash or hash_task_content(tb_b)
            task_hashes.append({"task_id": tid, "hash_a": hash_a, "hash_b": hash_b})
            if hash_a != hash_b:
                changed_tasks.append(tid)

        added_tasks = sorted(ids_b - ids_a)
        removed_tasks = sorted(ids_a - ids_b)

        # Check replay lineage and verification evidence
        manifest_a_path = self._run_dir(a) / "manifest.json"
        manifest_b_path = self._run_dir(b) / "manifest.json"
        man_a: dict[str, Any] = {}
        man_b: dict[str, Any] = {}
        if manifest_a_path.is_file() and not manifest_a_path.is_symlink():
            try:
                man_a = json.loads(manifest_a_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        if manifest_b_path.is_file() and not manifest_b_path.is_symlink():
            try:
                man_b = json.loads(manifest_b_path.read_text(encoding="utf-8"))
            except Exception:
                pass

        replay_parity = "unavailable"
        if man_b.get("source_run_id") == a:
            is_replay_pair = True
            source_sum, replay_sum = sum_a, sum_b
        elif man_a.get("source_run_id") == b:
            is_replay_pair = True
            source_sum, replay_sum = sum_b, sum_a
        else:
            is_replay_pair = False

        if is_replay_pair:
            has_mismatch = (
                bool(replay_sum.blocked)
                or replay_sum.errored > 0
                or bool(replay_sum.errors)
                or bool(changed_tasks)
                or bool(added_tasks)
                or bool(removed_tasks)
                or any(p["hash_a"] != p["hash_b"] for p in task_hashes)
            )
            if has_mismatch:
                replay_parity = "mismatch"
            elif task_hashes and not source_sum.blocked and not replay_sum.blocked:
                replay_parity = "matched"
            else:
                replay_parity = "unavailable"

        return DiffReport(
            run_a=a,
            run_b=b,
            details={
                "added_tasks": added_tasks,
                "removed_tasks": removed_tasks,
                "changed_tasks": changed_tasks,
                "summary_a": sum_a.model_dump(mode="json"),
                "summary_b": sum_b.model_dump(mode="json"),
                "task_hashes": task_hashes,
                "replay_parity": replay_parity,
            },
        )

    def verify_passport(self, path: str) -> VerificationResult:
        return verify_passport_file(path)
