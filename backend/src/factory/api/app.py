"""Read-only FastAPI application for Coding Task Factory (B13)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from factory.b0.errors import PathValidationError
from factory.storage.store import FileStore


def create_app(store: FileStore | None = None) -> FastAPI:
    """Create the read-only FastAPI app backed by `FileStore`."""
    active_store = store or FileStore()
    app = FastAPI(title="Coding Task Factory API", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://localhost:3000", "http://127.0.0.1:5173"],
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    @app.exception_handler(PathValidationError)
    async def _handle_path_error(_req: Request, _exc: PathValidationError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": "Invalid run or task identifier."})

    @app.exception_handler(FileNotFoundError)
    async def _handle_not_found(_req: Request, _exc: FileNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Requested resource not found."})

    @app.get("/", response_class=HTMLResponse)
    def dashboard() -> HTMLResponse:
        html_path = Path(__file__).with_name("dashboard.html")
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/runs")
    def list_runs() -> dict[str, list[str]]:
        return {"runs": active_store.list_runs()}

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        summary = active_store.load_run(run_id)
        run_dir = active_store._run_dir(run_id)
        manifest_data: dict[str, Any] | None = None
        manifest_path = run_dir / "manifest.json"
        if manifest_path.is_file() and not manifest_path.is_symlink():
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest_data = json.load(f)
        return {
            "summary": summary.model_dump(mode="json"),
            "manifest": manifest_data,
        }

    @app.get("/runs/{run_id}/tasks")
    def list_tasks(run_id: str) -> dict[str, Any]:
        active_store.load_run(run_id)
        tasks_dir = active_store._run_dir(run_id) / "tasks"
        tasks: list[dict[str, Any]] = []
        if tasks_dir.is_dir() and not tasks_dir.is_symlink():
            for p in sorted(tasks_dir.iterdir()):
                if not p.is_dir() or p.is_symlink() or not (p / "task.json").is_file():
                    continue
                bundle = active_store.load_task(run_id, p.name)
                tasks.append(
                    {
                        "task_id": bundle.task_id,
                        "title": bundle.idea.title,
                        "task_type": bundle.idea.task_type,
                        "content_hash": bundle.content_hash,
                        "gate_verdicts": {g.gate: g.verdict for g in bundle.gate_results},
                    }
                )
        return {"run_id": run_id, "tasks": tasks}

    @app.get("/runs/{run_id}/tasks/{task_id}")
    def get_task(
        run_id: str,
        task_id: str,
    ) -> dict[str, Any]:
        bundle = active_store.load_task(run_id, task_id)
        data = bundle.model_dump(mode="json")
        data["tests"] = None
        data["reference_patch"] = None
        data["second_patch"] = None

        passport_path = active_store._task_dir(run_id, task_id) / "passport.json"
        verification = active_store.verify_passport(str(passport_path))
        ver_dict = verification.model_dump(mode="json")
        if not passport_path.is_file():
            ver_dict["missing_paths"] = ["passport.json"]
        return {
            "task": data,
            "passport_verification": ver_dict,
            "hidden_redacted": True,
        }

    @app.get("/runs/{run_a}/diff/{run_b}")
    def diff_runs(run_a: str, run_b: str) -> dict[str, Any]:
        report = active_store.diff_runs(run_a, run_b)
        return report.model_dump(mode="json")

    return app
