"""Server-side run submission, idempotency, and worker reconciliation for the dashboard API."""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from factory.api.schemas import CreateRunRequest, CreateRunResponse, RunJobState
from factory.b0.config import BudgetConfig
from factory.b0.schemas import RunManifest, RunSummary
from factory.pipeline import run_pipeline
from factory.storage.store import FileStore, _write_json

_DEFAULT_IMAGE = os.getenv("CONTREE_IMAGE", "9dd84764-88b4-46d6-aab1-4748125e9647")
_DEFAULT_TEST_CMD = os.getenv(
    "CTF_DEFAULT_TEST_CMD",
    'PYTHONPATH=src:. pytest -o addopts="" -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml',
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_repo_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    return cleaned.lower()


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class _GitHubScopeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        parsed = urlparse(newurl)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() != "github.com":
            raise ValueError("Repository redirect leaves supported GitHub scope")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def verify_github_destination(repo_url: str, timeout_s: float = 5.0) -> None:
    """Verify the repository URL and any HTTP redirects stay within https://github.com/."""
    parsed = urlparse(repo_url)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() != "github.com" or parsed.username or parsed.password:
        raise ValueError("Repository URL must be a public https://github.com/ destination")
    probe_url = f"{_canonical_repo_url(repo_url)}.git/info/refs?service=git-upload-pack"
    opener = urllib.request.build_opener(_GitHubScopeRedirectHandler())
    req = urllib.request.Request(probe_url, method="GET", headers={"User-Agent": "coding-task-factory"})
    try:
        with opener.open(req, timeout=timeout_s) as resp:
            final_host = (urlparse(resp.geturl()).hostname or "").lower()
            if final_host != "github.com":
                raise ValueError("Repository destination leaves supported GitHub scope")
    except ValueError:
        raise
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 404):
            raise ValueError(f"Repository is not publicly accessible on GitHub (HTTP {exc.code})") from exc
        raise ValueError(f"GitHub destination check failed (HTTP {exc.code})") from exc
    except Exception as exc:
        raise ValueError(f"Unable to verify GitHub repository destination: {type(exc).__name__}") from exc


class BusyRunError(Exception):
    """Raised when another run is already active in this process."""


class RunJobManager:
    """Thread-safe, file-backed manager for dashboard-triggered factory runs."""

    def __init__(self, store: FileStore, workspace_root: Path | None = None) -> None:
        self._store = store
        self._workspace_root = workspace_root or Path(os.getenv("CTF_WORKSPACE_ROOT", "/tmp/ctf-api-ws"))
        self._lock = threading.Lock()
        self._active_runs: set[str] = set()

    def _job_path(self, run_id: str) -> Path:
        return self._store._run_dir(run_id) / "job.json"

    def _write_job(self, job: RunJobState) -> None:
        _write_json(self._job_path(job.run_id), job.model_dump(mode="json"))

    def load_and_reconcile_job(self, run_id: str) -> RunJobState | None:
        job_path = self._job_path(run_id)
        if not job_path.is_file() or job_path.is_symlink():
            return None
        with self._lock:
            try:
                job = RunJobState.model_validate(json.loads(job_path.read_text(encoding="utf-8")))
            except Exception:
                return None
            if job.status in ("queued", "running") and job.run_id not in self._active_runs:
                pid_alive = job.worker_pid is not None and _is_pid_alive(job.worker_pid)
                if not pid_alive or job.worker_pid != os.getpid():
                    job.status = "failed"
                    job.finished_at = _utc_now()
                    job.error = job.error or "Worker interrupted before completion."
                    self._write_job(job)
                    self._mark_summary_interrupted(job.run_id, job.error)
            return job

    def _mark_summary_interrupted(self, run_id: str, error_msg: str) -> None:
        try:
            summary = self._store.load_run(run_id)
        except Exception:
            summary = RunSummary(run_id=run_id)
        summary.blocked = True
        if error_msg not in summary.errors:
            summary.errors.append(error_msg)
        run_dir = self._store._run_dir(run_id)
        _write_json(run_dir / "summary.json", summary.model_dump(mode="json"))

    def _find_duplicate_job(self, req: CreateRunRequest) -> RunJobState | None:
        if not self._store.root.exists():
            return None
        canon_url = _canonical_repo_url(req.repo_url)
        for p in sorted(self._store.root.iterdir()):
            if p.is_symlink() or not p.is_dir():
                continue
            job_path = p / "job.json"
            if not job_path.is_file() or job_path.is_symlink():
                continue
            try:
                job = RunJobState.model_validate(json.loads(job_path.read_text(encoding="utf-8")))
            except Exception:
                continue
            if req.idempotency_key and job.idempotency_key == req.idempotency_key:
                return job
            if (
                job.status in ("queued", "running")
                and _canonical_repo_url(job.repo_url) == canon_url
                and job.repo_sha == req.repo_sha
                and job.task_type == req.task_type
                and job.tasks == req.tasks
            ):
                return job
        return None

    def _make_run_id(self, req: CreateRunRequest) -> str:
        repo_part = _canonical_repo_url(req.repo_url).split("/")[-1]
        safe_repo = re.sub(r"[^a-zA-Z0-9_-]", "-", repo_part).strip("-") or "repo"
        stamp = f"{int(time.time())}-{os.urandom(2).hex()}"
        return f"run-{safe_repo[:24]}-{req.repo_sha[:7]}-{stamp}"

    def submit_run(self, req: CreateRunRequest) -> CreateRunResponse:
        verify_github_destination(req.repo_url)
        with self._lock:
            existing = self._find_duplicate_job(req)
            if existing is not None:
                return CreateRunResponse(run_id=existing.run_id, status=existing.status, deduplicated=True)
            if self._active_runs:
                raise BusyRunError("Another run is currently active.")

            run_id = self._make_run_id(req)
            manifest = RunManifest(
                run_id=run_id,
                repo_sha=req.repo_sha,
                provider_identity=os.getenv("SANDBOX_PROVIDER", "contree"),
                runtime_identity=os.getenv("CONTREE_IMAGE", _DEFAULT_IMAGE),
                mode="live",
            )
            summary = RunSummary(run_id=run_id)
            self._store.save_run(manifest, summary)

            job = RunJobState(
                run_id=run_id,
                status="queued",
                repo_url=req.repo_url,
                repo_sha=req.repo_sha,
                task_type=req.task_type,
                tasks=req.tasks,
                worker_pid=os.getpid(),
                started_at=_utc_now(),
                idempotency_key=req.idempotency_key,
            )
            self._write_job(job)
            self._active_runs.add(run_id)

        worker = threading.Thread(target=self._run_worker, args=(job,), daemon=True, name=f"ctf-run-{run_id}")
        worker.start()
        return CreateRunResponse(run_id=run_id, status="queued", deduplicated=False)

    def _run_worker(self, job: RunJobState) -> None:
        start_monotonic = time.monotonic()

        def _on_progress(update: dict[str, Any]) -> None:
            with self._lock:
                if "stage" in update and update["stage"] is not None:
                    job.stage = str(update["stage"])
                if "current_task_index" in update:
                    job.current_task_index = update["current_task_index"]
                if "total_tasks" in update:
                    job.total_tasks = update["total_tasks"]
                if "current_task_id" in update:
                    job.current_task_id = update["current_task_id"]
                if "model_role" in update:
                    job.model_role = update["model_role"]
                if "tokens_used" in update and update["tokens_used"] is not None:
                    job.tokens_used = int(update["tokens_used"])
                if "sandbox_ops" in update and update["sandbox_ops"] is not None:
                    job.sandbox_ops = int(update["sandbox_ops"])
                if "current_gate" in update:
                    job.current_gate = update["current_gate"]
                if "arena_status" in update:
                    job.arena_status = update["arena_status"]
                if "retry_attempt" in update and update["retry_attempt"] is not None:
                    job.retry_attempt = int(update["retry_attempt"])
                job.elapsed_s = round(time.monotonic() - start_monotonic, 2)
                event_msg = update.get("event")
                if isinstance(event_msg, str) and event_msg.strip():
                    clean_msg = event_msg.strip()[:200]
                    if not job.events or job.events[-1] != clean_msg:
                        job.events = [*job.events[-24:], clean_msg]
                self._write_job(job)

        try:
            with self._lock:
                job.status = "running"
                job.stage = "ingesting"
                job.total_tasks = job.tasks
                job.worker_pid = os.getpid()
                job.events = [*job.events[-24:], "Worker started; ingesting repository"]
                self._write_job(job)

            budgets = BudgetConfig(
                max_calls=int(os.getenv("CTF_MAX_CALLS", "40")),
                max_tokens=int(os.getenv("CTF_MAX_TOKENS", "250000")),
                max_wall_time_s=int(os.getenv("CTF_MAX_WALL_TIME_S", "1800")),
                max_sandbox_ops=int(os.getenv("CTF_MAX_SANDBOX_OPS", "60")),
                max_retries_per_task=int(os.getenv("CTF_MAX_RETRIES_PER_TASK", "2")),
            )
            summary = run_pipeline(
                repo_url=job.repo_url,
                repo_sha=job.repo_sha,
                run_id=job.run_id,
                workspace_root=self._workspace_root,
                artifacts_dir=self._store.root,
                task_type=job.task_type,
                tasks=job.tasks,
                image_tag=os.getenv("CONTREE_IMAGE", _DEFAULT_IMAGE),
                test_cmd=_DEFAULT_TEST_CMD,
                budgets=budgets,
                progress_callback=_on_progress,
            )
            with self._lock:
                job.status = "failed" if summary.blocked and summary.accepted == 0 and summary.errored > 0 else "completed"
                job.stage = "failed" if job.status == "failed" else "completed"
                job.tokens_used = summary.tokens_used
                job.elapsed_s = round(time.monotonic() - start_monotonic, 2)
                job.finished_at = _utc_now()
                if summary.errors and job.status == "failed":
                    job.error = summary.errors[0]
                self._write_job(job)
        except Exception as exc:
            err_msg = f"Pipeline execution failed: {type(exc).__name__}: {exc}"
            with self._lock:
                job.status = "failed"
                job.stage = "failed"
                job.elapsed_s = round(time.monotonic() - start_monotonic, 2)
                job.finished_at = _utc_now()
                job.error = err_msg
                job.events = [*job.events[-24:], err_msg[:200]]
                self._write_job(job)
                self._mark_summary_interrupted(job.run_id, err_msg)
        finally:
            with self._lock:
                self._active_runs.discard(job.run_id)
