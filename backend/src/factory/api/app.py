"""Read-only FastAPI application for Coding Task Factory (B13)."""

from __future__ import annotations

import hmac
import json
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from factory.api.github_routes import attach_github_routes
from factory.api.jobs import BusyRunError, RunJobManager
from factory.api.schemas import (
    ApiError,
    CreateRunRequest,
    CreateRunResponse,
    DiffResponse,
    DiversityResponse,
    PassportVerification,
    PublicGateResult,
    PublicTaskDetail,
    PublicTaskIdea,
    PublicTaskInterface,
    PublicTaskRequirement,
    PublicTaskSpec,
    RunManifest,
    RunResponse,
    RunsResponse,
    RunSummary,
    TaskOutcome,
    TaskResponse,
    TaskRow,
    TasksResponse,
)
from factory.b0.errors import PathValidationError
from factory.b0.schemas import TaskBundle
from factory.pipeline import load_env_file
from factory.storage.store import FileStore


def _determine_task_outcome(bundle: TaskBundle) -> TaskOutcome:
    """Determine outcome for task bundle without inventing acceptance from one gate."""
    if bundle.error:
        return "errored"
    if not bundle.gate_results:
        return "unknown"
    if any(g.verdict == "error" for g in bundle.gate_results):
        return "errored"
    if any(g.verdict == "fail" for g in bundle.gate_results):
        return "rejected"
    allowed_verdicts = {"pass", "skip"} if bundle.idea.task_type == "A" else {"pass"}
    if (
        len(bundle.gate_results) >= 7
        and all(g.verdict in allowed_verdicts for g in bundle.gate_results)
        and any(g.verdict == "pass" for g in bundle.gate_results)
    ):
        return "accepted"
    return "unknown"


def _load_harbor_evidence(base_parent: Path, pkg_key: str) -> dict[str, Any] | None:
    """Load recorded harbor_evidence.json merged with raw nop/oracle verdict.json."""
    harbor_ev: dict[str, Any] | None = None
    ev_path = base_parent / "harbor_tasks" / pkg_key / "harbor_evidence.json"
    if ev_path.is_file() and not ev_path.is_symlink():
        try:
            harbor_ev = json.loads(ev_path.read_text(encoding="utf-8"))
        except Exception:
            harbor_ev = None
    raw_dir = base_parent / "evidence" / "harbor" / pkg_key
    if raw_dir.is_dir():
        merged = dict(harbor_ev or {})
        for mode in ("nop", "oracle"):
            vp = raw_dir / mode / "verdict.json"
            if vp.is_file() and not vp.is_symlink():
                try:
                    vd = json.loads(vp.read_text(encoding="utf-8"))
                    merged[f"{mode}_feature_passed"] = vd.get("feature_passed")
                    merged[f"{mode}_feature_total"] = vd.get("feature_total")
                    merged[f"{mode}_regression_failed"] = vd.get("regression_failed")
                    merged[f"{mode}_infra_error"] = vd.get("infra_error")
                    if f"{mode}_reward" not in merged and "reward" in vd:
                        merged[f"{mode}_reward"] = vd["reward"]
                except Exception:
                    pass
        if merged:
            harbor_ev = merged
    return harbor_ev


def create_app(store: FileStore | None = None) -> FastAPI:
    """Create the read-only FastAPI app backed by `FileStore`."""
    for env_candidate in (Path(".env"), Path(__file__).resolve().parents[3] / ".env"):
        load_env_file(env_candidate)
    artifacts_root = os.environ.get("CTF_ARTIFACTS_DIR", "runs")
    active_store = store or FileStore(artifacts_root)
    job_manager = RunJobManager(active_store)
    app = FastAPI(title="SWYRITH API", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://localhost:3000", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST"],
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

    @app.get("/runs", response_model=RunsResponse, responses={400: {"model": ApiError}, 404: {"model": ApiError}})
    def list_runs() -> RunsResponse:
        return RunsResponse(runs=active_store.list_runs())

    @app.get("/harbor-tasks")
    def list_harbor_tasks() -> dict[str, list[dict[str, Any]]]:
        store_root = getattr(active_store, "root", None)
        if store_root is None:
            return {"tasks": []}
        base_parent = Path(store_root).parent
        htasks_dir = base_parent / "harbor_tasks"
        if not htasks_dir.is_dir():
            return {"tasks": []}
        items: list[dict[str, Any]] = []
        for p in sorted(htasks_dir.iterdir()):
            if not p.is_dir() or p.is_symlink():
                continue
            ev = _load_harbor_evidence(base_parent, p.name)
            if not ev:
                continue
            inst = p / "instruction.md"
            title = inst.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip() if inst.is_file() else p.name
            items.append({"package": p.name, "title": title, **ev})
        return {"tasks": items}

    @app.post(
        "/runs",
        response_model=CreateRunResponse,
        responses={400: {"model": ApiError}, 401: {"model": ApiError}, 403: {"model": ApiError}, 422: {"model": ApiError}, 429: {"model": ApiError}},
    )
    def create_run(request: Request, payload: CreateRunRequest) -> JSONResponse:
        if os.getenv("CTF_ENABLE_RUN_SUBMISSION", "").strip() != "1":
            return JSONResponse(status_code=403, content={"detail": "Run submission is disabled."})
        expected_token = os.getenv("CTF_RUN_TOKEN", "").strip()
        if not expected_token:
            return JSONResponse(status_code=403, content={"detail": "Run submission token is not configured."})
        auth_header = request.headers.get("authorization", "")
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not token or not hmac.compare_digest(token, expected_token):
            return JSONResponse(status_code=401, content={"detail": "Unauthorized."})
        try:
            result = job_manager.submit_run(payload)
        except BusyRunError as exc:
            return JSONResponse(status_code=429, content={"detail": str(exc)})
        except ValueError as exc:
            return JSONResponse(status_code=400, content={"detail": str(exc)})
        status_code = 200 if result.deduplicated else 202
        return JSONResponse(status_code=status_code, content=result.model_dump(mode="json"))

    @app.get("/runs/{run_id}", response_model=RunResponse, responses={400: {"model": ApiError}, 404: {"model": ApiError}})
    def get_run(run_id: str) -> RunResponse:
        job_state = job_manager.load_and_reconcile_job(run_id)
        summary = active_store.load_run(run_id)
        run_dir = active_store._run_dir(run_id)
        manifest_obj: RunManifest | None = None
        manifest_path = run_dir / "manifest.json"
        if manifest_path.is_file() and not manifest_path.is_symlink():
            try:
                with open(manifest_path, "r", encoding="utf-8") as f:
                    manifest_data = json.load(f)
                manifest_obj = RunManifest.model_validate(manifest_data)
            except Exception:
                manifest_obj = None
        return RunResponse(
            summary=RunSummary.model_validate(summary.model_dump(mode="json")),
            manifest=manifest_obj,
            job=job_state,
        )

    @app.get("/runs/{run_id}/tasks", response_model=TasksResponse, responses={400: {"model": ApiError}, 404: {"model": ApiError}})
    def list_tasks(run_id: str) -> TasksResponse:
        active_store.load_run(run_id)
        tasks_dir = active_store._run_dir(run_id) / "tasks"
        tasks: list[TaskRow] = []
        if tasks_dir.is_dir() and not tasks_dir.is_symlink():
            for p in sorted(tasks_dir.iterdir()):
                if not p.is_dir() or p.is_symlink() or not (p / "task.json").is_file():
                    continue
                bundle = active_store.load_task(run_id, p.name)
                outcome = _determine_task_outcome(bundle)
                target_files = (
                    bundle.idea.target_files
                    if bundle.idea and bundle.idea.target_files
                    else (bundle.spec.allowed_paths if bundle.spec else [])
                )
                target_symbols: list[str] = []
                if bundle.spec and bundle.spec.interface:
                    target_symbols = [sig.name for sig in bundle.spec.interface]
                elif bundle.idea.candidate and getattr(bundle.idea.candidate, "symbol", None):
                    target_symbols = [bundle.idea.candidate.symbol]

                tasks.append(
                    TaskRow(
                        task_id=bundle.task_id,
                        title=bundle.idea.title,
                        task_type=bundle.idea.task_type,
                        content_hash=bundle.content_hash,
                        gate_verdicts={g.gate: g.verdict for g in bundle.gate_results},
                        outcome=outcome,
                        target_files=list(target_files),
                        target_symbols=target_symbols,
                    )
                )
        return TasksResponse(run_id=run_id, tasks=tasks)

    @app.get("/runs/{run_id}/tasks/{task_id}", response_model=TaskResponse, responses={400: {"model": ApiError}, 404: {"model": ApiError}})
    def get_task(run_id: str, task_id: str) -> TaskResponse:
        bundle = active_store.load_task(run_id, task_id)
        outcome = _determine_task_outcome(bundle)

        public_spec: PublicTaskSpec | None = None
        if bundle.spec:
            public_spec = PublicTaskSpec(
                title=bundle.spec.title,
                description=bundle.spec.description,
                requirements=[
                    PublicTaskRequirement(id=r.id, text=r.text)
                    for r in bundle.spec.requirements
                ],
                edge_cases=list(bundle.spec.edge_cases),
                out_of_scope=list(bundle.spec.out_of_scope),
                interface=[
                    PublicTaskInterface(file=s.file, name=s.name, signature=s.signature)
                    for s in bundle.spec.interface
                ],
                allowed_paths=list(bundle.spec.allowed_paths),
            )

        gate_results = [
            PublicGateResult(
                gate=g.gate,
                verdict=g.verdict,
                score=g.score,
                reason_code=g.reason_code or "",
                detail=g.detail or "",
                attempt_number=g.attempt_number,
            )
            for g in bundle.gate_results
        ]

        passport_path = active_store._task_dir(run_id, task_id) / "passport.json"
        if not passport_path.is_file() or passport_path.is_symlink():
            passport_verification = PassportVerification(
                valid=False,
                missing_paths=["passport.json"],
                mismatches=[],
                unsupported_version=False,
            )
        else:
            verification = active_store.verify_passport(str(passport_path))
            passport_verification = PassportVerification(
                valid=verification.valid,
                missing_paths=verification.missing_paths,
                mismatches=verification.mismatches,
                unsupported_version=verification.unsupported_version,
            )

        task_detail = PublicTaskDetail(
            run_id=bundle.run_id or run_id,
            task_id=bundle.task_id,
            idea=PublicTaskIdea(
                title=bundle.idea.title,
                task_type=bundle.idea.task_type,
                target_files=list(bundle.idea.target_files),
            ),
            outcome=outcome,
            content_hash=bundle.content_hash,
            spec=public_spec,
            gate_results=gate_results,
            arena_result=bundle.arena_result.model_dump(mode="json") if bundle.arena_result else None,
            eval_results=[e.model_dump(mode="json") for e in bundle.eval_results] if bundle.eval_results else [],
            tests=None,
            reference_patch=None,
            second_patch=None,
        )

        harbor_ev: dict[str, Any] | None = None
        store_root = getattr(active_store, "root", None)
        if store_root is not None:
            harbor_ev = _load_harbor_evidence(Path(store_root).parent, f"{run_id}-{task_id}")

        return TaskResponse(
            task=task_detail,
            passport_verification=passport_verification,
            hidden_redacted=True,
            harbor_evidence=harbor_ev,
        )

    @app.get("/runs/{run_a}/diff/{run_b}", response_model=DiffResponse, responses={400: {"model": ApiError}, 404: {"model": ApiError}})
    def diff_runs(run_a: str, run_b: str) -> DiffResponse:
        report = active_store.diff_runs(run_a, run_b)
        return DiffResponse.model_validate(report.model_dump(mode="json"))

    @app.get("/runs/{run_id}/diversity", response_model=DiversityResponse, responses={400: {"model": ApiError}, 404: {"model": ApiError}})
    def get_diversity(run_id: str) -> DiversityResponse:
        active_store.load_run(run_id)
        run_dir = active_store._run_dir(run_id)
        diversity_path = run_dir / "diversity.json"

        if diversity_path.is_file() and not diversity_path.is_symlink():
            try:
                data = json.loads(diversity_path.read_text(encoding="utf-8"))
                return DiversityResponse.model_validate(data)
            except Exception:
                pass

        # Check task gates for recorded empty candidate comparison set
        tasks_dir = run_dir / "tasks"
        g5_count = 0
        empty_g5_count = 0
        if tasks_dir.is_dir() and not tasks_dir.is_symlink():
            for p in sorted(tasks_dir.iterdir()):
                if not p.is_dir() or p.is_symlink() or not (p / "task.json").is_file():
                    continue
                try:
                    bundle = active_store.load_task(run_id, p.name)
                    for g in bundle.gate_results:
                        if g.gate == "G5":
                            g5_count += 1
                            if "No existing specs to compare against" in (g.detail or ""):
                                empty_g5_count += 1
                except Exception:
                    pass

        if g5_count > 0 and empty_g5_count == g5_count:
            return DiversityResponse(
                run_id=run_id,
                evidence_status="no_candidates",
                comparisons=[],
            )

        # Older/legacy runs with only a score or free-text reason report unavailable
        return DiversityResponse(
            run_id=run_id,
            evidence_status="unavailable",
            comparisons=[],
        )

    attach_github_routes(app, active_store)
    return app
