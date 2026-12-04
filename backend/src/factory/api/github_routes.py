"""FastAPI router for GitHub App authentication, repo selection, and Issue-to-PR workflow."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from factory.b0.config import BudgetConfig
from factory.b1 import NebiusLLMClient
from factory.github.client import GitHubAppClient, GitHubSessionStore, redact_secrets
from factory.github.models import AuthorizedRepo, AuthorizedReposResponse, DraftPRResult, GitHubSessionInfo, SelectedRepoInfo
from factory.issue_pr.evidence import render_evidence_md
from factory.issue_pr.models import AcceptanceCriterion, IssuePRRunState
from factory.issue_pr.publisher import (
    ExternalGitHubError,
    PublishBlockedError,
    StaleBaseError,
    publish_draft_pr,
)
from factory.issue_pr.workflow import classify_and_run_verification, derive_acceptance_criteria
from factory.pipeline import build_factory_config
from factory.storage.store import FileStore, _write_json

_SESSION_COOKIE = "ctf_gh_session"
_LOGGER = logging.getLogger("factory.github")
_DEFAULT_OAUTH_CALLBACK = "http://127.0.0.1:5173/api/github/callback"
_ALLOWED_OAUTH_CALLBACKS = {
    "http://127.0.0.1:5173/api/github/callback",
    "http://localhost:5173/api/github/callback",
    "http://127.0.0.1:8000/github/callback",
    "http://localhost:8000/github/callback",
}


_FULL_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")


def _validate_branch_name(value: str | None) -> str | None:
    if value is None:
        return None
    v = value.strip()
    if not v or v.startswith("-") or ".." in v or any(ord(c) < 32 for c in v):
        raise ValueError("Invalid branch name")
    return v


class SelectRepoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner: str
    repo: str
    branch: str | None = None
    installation_id: int | None = None

    @field_validator("branch")
    @classmethod
    def _check_branch(cls, value: str | None) -> str | None:
        return _validate_branch_name(value)


class CriteriaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner: str
    repo: str
    base_branch: str
    base_sha: str
    request_text: str = Field(min_length=3, max_length=8000)
    additional_context: str = Field(default="", max_length=4000)
    title: str | None = Field(default=None, max_length=200)

    @field_validator("request_text")
    @classmethod
    def _check_request_text(cls, value: str) -> str:
        v = value.strip()
        if len(v) < 3:
            raise ValueError("request_text must contain at least 3 non-whitespace characters")
        return v

    @field_validator("base_branch")
    @classmethod
    def _check_branch(cls, value: str) -> str:
        checked = _validate_branch_name(value)
        assert checked is not None
        return checked

    @field_validator("base_sha")
    @classmethod
    def _check_sha(cls, value: str) -> str:
        v = value.strip().lower()
        if not _FULL_SHA_RE.fullmatch(v):
            raise ValueError("base_sha must be a 40-character hexadecimal SHA")
        return v


class CriteriaResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str
    acceptance_criteria: list[AcceptanceCriterion]


class CreateIssuePRRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner: str
    repo: str
    base_branch: str
    base_sha: str
    installation_id: int | None = None
    request_text: str = Field(min_length=3, max_length=8000)
    additional_context: str = Field(default="", max_length=4000)
    title: str | None = Field(default=None, max_length=200)
    acceptance_criteria: list[AcceptanceCriterion] = Field(min_length=1)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("request_text")
    @classmethod
    def _check_request_text(cls, value: str) -> str:
        v = value.strip()
        if len(v) < 3:
            raise ValueError("request_text must contain at least 3 non-whitespace characters")
        return v

    @field_validator("base_branch")
    @classmethod
    def _check_branch(cls, value: str) -> str:
        checked = _validate_branch_name(value)
        assert checked is not None
        return checked

    @field_validator("base_sha")
    @classmethod
    def _check_sha(cls, value: str) -> str:
        v = value.strip().lower()
        if not _FULL_SHA_RE.fullmatch(v):
            raise ValueError("base_sha must be a 40-character hexadecimal SHA")
        return v


class BusyIssuePRRunError(Exception):
    """Raised when another Issue-to-PR verification run is already active."""


class IdempotencyConflictError(Exception):
    """Raised when an idempotency_key is reused with mismatched parameters."""


class IssuePRJobManager:
    """In-process background runner with idempotency for Issue-to-PR verification."""

    def __init__(self, store: FileStore, workspace_root: Path | None = None) -> None:
        self._store = store
        self._workspace_root = workspace_root or Path(os.getenv("CTF_WORKSPACE_ROOT", "/tmp/ctf-api-ws"))
        self._lock = threading.Lock()
        self._active_runs: set[str] = set()

    def _find_duplicate(self, req: CreateIssuePRRequest) -> IssuePRRunState | None:
        if not req.idempotency_key or not self._store.root.exists():
            return None
        for p in sorted(self._store.root.iterdir()):
            if p.is_symlink() or not p.is_dir():
                continue
            jp = p / "issue_pr.json"
            if not jp.is_file() or jp.is_symlink():
                continue
            try:
                st = IssuePRRunState.model_validate(json.loads(jp.read_text(encoding="utf-8")))
                if st.idempotency_key == req.idempotency_key:
                    same_target = (
                        st.owner.lower() == req.owner.lower()
                        and st.repo.lower() == req.repo.lower()
                        and st.base_branch == req.base_branch
                        and st.base_sha.lower() == req.base_sha.lower()
                        and st.request_text == req.request_text
                        and st.additional_context == req.additional_context
                        and [c.model_dump() for c in st.acceptance_criteria]
                        == [c.model_dump() for c in req.acceptance_criteria]
                    )
                    if not same_target:
                        raise IdempotencyConflictError(
                            "Idempotency key already used for a different repository or request."
                        )
                    return st
            except IdempotencyConflictError:
                raise
            except Exception:
                continue
        return None

    def load_run_readonly(self, run_id: str) -> IssuePRRunState | None:
        run_dir = self._store._run_dir(run_id)
        jp = run_dir / "issue_pr.json"
        if not jp.is_file() or jp.is_symlink():
            return None
        try:
            return IssuePRRunState.model_validate(json.loads(jp.read_text(encoding="utf-8")))
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Corrupted run state for {run_id}.") from exc

    def load_and_reconcile_run(self, run_id: str) -> IssuePRRunState | None:
        run_dir = self._store._run_dir(run_id)
        jp = run_dir / "issue_pr.json"
        if not jp.is_file() or jp.is_symlink():
            return None
        with self._lock:
            try:
                st = IssuePRRunState.model_validate(json.loads(jp.read_text(encoding="utf-8")))
            except Exception as exc:
                raise HTTPException(status_code=500, detail=f"Corrupted run state for {run_id}.") from exc
            if st.status in ("queued", "running") and run_id not in self._active_runs:
                st = st.model_copy(
                    update={
                        "status": "errored",
                        "publish_eligible": False,
                        "error": st.error or "Worker interrupted before completion.",
                        "finished_at": datetime.now(timezone.utc).isoformat(),
                    }
                )
                md_path = run_dir / "EVIDENCE.md"
                md_path.write_text(render_evidence_md(st), encoding="utf-8")
                st = st.model_copy(update={"evidence_md_path": str(md_path)})
                _write_json(jp, st.model_dump(mode="json"))
            return st

    def submit(self, req: CreateIssuePRRequest, repo_info: AuthorizedRepo, git_token: str) -> tuple[IssuePRRunState, bool]:
        with self._lock:
            existing = self._find_duplicate(req)
            if existing is not None:
                return existing, True
            if self._active_runs:
                raise BusyIssuePRRunError("Another Issue-to-PR verification run is currently active.")

            safe_repo = re.sub(r"[^a-zA-Z0-9_-]", "-", req.repo).strip("-") or "repo"
            run_id = f"issue-{safe_repo[:18]}-{req.base_sha[:7]}-{int(time.time())}-{os.urandom(2).hex()}"
            title = ((req.title or "").strip() or req.request_text.strip().splitlines()[0].strip())[:120]
            initial = IssuePRRunState(
                run_id=run_id,
                status="queued",
                publish_eligible=False,
                owner=req.owner,
                repo=req.repo,
                repo_url=repo_info.html_url,
                clone_url=repo_info.clone_url,
                base_branch=req.base_branch,
                base_sha=req.base_sha,
                installation_id=repo_info.installation_id,
                request_text=req.request_text,
                additional_context=req.additional_context,
                title=title,
                acceptance_criteria=req.acceptance_criteria,
                idempotency_key=req.idempotency_key,
            )
            run_dir = self._store._run_dir(run_id)
            run_dir.mkdir(parents=True, exist_ok=True)
            _write_json(run_dir / "issue_pr.json", initial.model_dump(mode="json"))
            self._active_runs.add(run_id)

        t = threading.Thread(
            target=self._run_worker,
            args=(initial, git_token),
            daemon=True,
            name=f"ctf-issue-pr-{run_id}",
        )
        t.start()
        return initial, False

    def _run_worker(self, initial: IssuePRRunState, git_token: str) -> None:
        try:
            classify_and_run_verification(
                run_id=initial.run_id,
                owner=initial.owner,
                repo=initial.repo,
                repo_url=initial.repo_url,
                clone_url=initial.clone_url,
                base_branch=initial.base_branch,
                base_sha=initial.base_sha,
                installation_id=initial.installation_id,
                git_token=git_token,
                request_text=initial.request_text,
                additional_context=initial.additional_context,
                title=initial.title,
                acceptance_criteria_raw=[c.model_dump() for c in initial.acceptance_criteria],
                artifacts_dir=self._store.root,
                workspace_root=self._workspace_root,
                idempotency_key=initial.idempotency_key,
            )
        except Exception as exc:
            run_dir = self._store._run_dir(initial.run_id)
            jp = run_dir / "issue_pr.json"
            base_state = initial
            if jp.is_file() and not jp.is_symlink():
                try:
                    base_state = IssuePRRunState.model_validate(json.loads(jp.read_text(encoding="utf-8")))
                except Exception:
                    base_state = initial
            errored = base_state.model_copy(
                update={
                    "status": "errored",
                    "publish_eligible": False,
                    "error": redact_secrets(str(exc), [git_token]),
                    "finished_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            md_path = run_dir / "EVIDENCE.md"
            md_path.write_text(render_evidence_md(errored, [git_token]), encoding="utf-8")
            errored = errored.model_copy(update={"evidence_md_path": str(md_path)})
            _write_json(jp, errored.model_dump(mode="json"))
        finally:
            with self._lock:
                self._active_runs.discard(initial.run_id)


def attach_github_routes(app: FastAPI, store: FileStore) -> None:
    """Attach GitHub App auth and Issue-to-PR routes to the FastAPI app."""
    gh_client = GitHubAppClient()
    gh_sessions = GitHubSessionStore()
    issue_manager = IssuePRJobManager(store)
    app.state.github_client = gh_client
    app.state.github_sessions = gh_sessions
    app.state.issue_pr_manager = issue_manager

    router = APIRouter()

    def _client(request: Request) -> GitHubAppClient:
        return request.app.state.github_client

    def _sessions(request: Request) -> GitHubSessionStore:
        return request.app.state.github_sessions

    def _redirect_uri(request: Request) -> str:
        cfg_client = _client(request)
        if cfg_client.config.oauth_redirect_uri:
            return cfg_client.config.oauth_redirect_uri
        extra = {
            u.strip()
            for u in os.getenv("GITHUB_OAUTH_ALLOWED_REDIRECT_URIS", "").split(",")
            if u.strip()
        }
        allowed = _ALLOWED_OAUTH_CALLBACKS | extra
        for header_val in (request.headers.get("origin"), request.headers.get("referer")):
            if not header_val:
                continue
            parsed = urlparse(header_val)
            if parsed.scheme in ("http", "https") and parsed.netloc:
                candidate = f"{parsed.scheme}://{parsed.netloc}/api/github/callback"
                if candidate in allowed:
                    return candidate
        return _DEFAULT_OAUTH_CALLBACK

    @router.get("/github/session", response_model=GitHubSessionInfo)
    def github_session(request: Request) -> GitHubSessionInfo:
        sess = _sessions(request).get_session(request.cookies.get(_SESSION_COOKIE))
        cfg = _client(request).config
        missing = cfg.missing_fields()
        return GitHubSessionInfo(
            authenticated=sess is not None,
            configured=cfg.is_configured,
            user=sess[0] if sess else None,
            config_error=f"Missing GitHub App env vars: {', '.join(missing)}" if missing else None,
        )

    @router.get("/github/login")
    def github_login(request: Request) -> RedirectResponse:
        client = _client(request)
        if not client.config.is_configured:
            missing = client.config.missing_fields()
            return RedirectResponse(url=f"/dashboard/issue-pr?gh_error={quote(','.join(missing), safe='')}", status_code=302)
        redirect_uri = _redirect_uri(request)
        state = _sessions(request).issue_oauth_state(redirect_uri)
        url = client.get_authorize_url(state=state, redirect_uri=redirect_uri)
        return RedirectResponse(url=url, status_code=302)

    @router.get("/github/callback", name="github_callback")
    def github_callback(request: Request, code: str = "", state: str = "") -> RedirectResponse:
        sessions = _sessions(request)
        client = _client(request)
        bound_redirect_uri = sessions.consume_oauth_state(state) if (code and state) else None
        if bound_redirect_uri is None:
            _LOGGER.warning("GitHub OAuth callback rejected: invalid_oauth_state")
            return RedirectResponse(url="/dashboard/issue-pr?gh_error=invalid_oauth_state", status_code=302)
        try:
            user_token = client.exchange_code_for_user_token(code, bound_redirect_uri or _redirect_uri(request))
            user = client.get_authenticated_user(user_token)
        except Exception as exc:
            _LOGGER.warning("GitHub OAuth exchange failed: %s", type(exc).__name__)
            return RedirectResponse(url="/dashboard/issue-pr?gh_error=oauth_exchange_failed", status_code=302)
        cookie_val = sessions.create_session(user, user_token)
        _LOGGER.info("GitHub OAuth callback succeeded for user=%s", user.login)
        resp = RedirectResponse(url="/dashboard/issue-pr", status_code=302)
        resp.set_cookie(
            key=_SESSION_COOKIE,
            value=cookie_val,
            httponly=True,
            samesite="lax",
            path="/",
        )
        return resp

    @router.post("/github/logout")
    def github_logout(request: Request) -> JSONResponse:
        _sessions(request).delete_session(request.cookies.get(_SESSION_COOKIE))
        resp = JSONResponse(content={"ok": True})
        resp.delete_cookie(_SESSION_COOKIE, path="/")
        return resp

    @router.get("/github/repos", response_model=AuthorizedReposResponse)
    def list_github_repos(request: Request) -> JSONResponse | AuthorizedReposResponse:
        sess = _sessions(request).get_session(request.cookies.get(_SESSION_COOKIE))
        if sess is None:
            _LOGGER.info("GET /github/repos status=401 reason=missing_session")
            return JSONResponse(status_code=401, content={"detail": "GitHub sign-in required."})
        try:
            result = _client(request).list_authorized_repositories_detailed(sess[1])
            _LOGGER.info(
                "GET /github/repos status=200 installations=%d total_repos=%d eligible=%d filtered_ro=%d",
                result.installation_count,
                result.total_repo_count,
                result.eligible_count,
                result.filtered_read_only_count,
            )
            return result
        except PermissionError as exc:
            _LOGGER.info("GET /github/repos status=401 reason=expired_token")
            return JSONResponse(status_code=401, content={"detail": str(exc)})
        except Exception as exc:
            _LOGGER.warning("GET /github/repos status=502 error=%s", type(exc).__name__)
            return JSONResponse(status_code=502, content={"detail": f"GitHub repository lookup failed: {type(exc).__name__}"})

    @router.post("/github/repos/select", response_model=SelectedRepoInfo)
    def select_github_repo(request: Request, payload: SelectRepoRequest) -> JSONResponse | SelectedRepoInfo:
        sess = _sessions(request).get_session(request.cookies.get(_SESSION_COOKIE))
        if sess is None:
            return JSONResponse(status_code=401, content={"detail": "GitHub sign-in required."})
        client = _client(request)
        try:
            repo_info = client.verify_repo_access(
                sess[1], payload.owner, payload.repo, installation_id=payload.installation_id
            )
            branch, sha = client.resolve_branch_head(
                sess[1], payload.owner, payload.repo, payload.branch or repo_info.default_branch
            )
            return SelectedRepoInfo(
                repo=repo_info,
                base_branch=branch,
                base_sha=sha,
                test_setup_ok=False,
                test_setup_status="unverified",
                test_cmd="auto-detected on run",
            )
        except PermissionError as exc:
            return JSONResponse(status_code=403, content={"detail": str(exc)})
        except ValueError as exc:
            return JSONResponse(status_code=400, content={"detail": str(exc)})
        except httpx.HTTPError as exc:
            return JSONResponse(status_code=502, content={"detail": f"GitHub API error: {type(exc).__name__}"})

    @router.post("/issue-pr/criteria", response_model=CriteriaResponse)
    def preview_criteria(request: Request, payload: CriteriaRequest) -> JSONResponse | CriteriaResponse:
        sess = _sessions(request).get_session(request.cookies.get(_SESSION_COOKIE))
        if sess is None:
            return JSONResponse(status_code=401, content={"detail": "GitHub sign-in required."})
        llm = None
        if os.getenv("NEBIUS_API_KEY", "").strip():
            cfg = build_factory_config(
                f"https://github.com/{payload.owner}/{payload.repo}",
                payload.base_sha,
                budgets=BudgetConfig(max_calls=5, max_tokens=20000),
            )
            llm = NebiusLLMClient(model_config=cfg.models, budget_config=cfg.budgets)
        title, criteria = derive_acceptance_criteria(
            payload.request_text,
            title=payload.title,
            additional_context=payload.additional_context,
            llm=llm,
        )
        return CriteriaResponse(title=title, acceptance_criteria=criteria)

    def _public_run_state(st: IssuePRRunState) -> IssuePRRunState:
        return st.model_copy(update={"evidence_md_path": None, "clone_url": ""})

    @router.post("/issue-pr/runs", status_code=202)
    def create_issue_pr_run(request: Request, payload: CreateIssuePRRequest) -> JSONResponse:
        sess = _sessions(request).get_session(request.cookies.get(_SESSION_COOKIE))
        if sess is None:
            return JSONResponse(status_code=401, content={"detail": "GitHub sign-in required."})
        client = _client(request)
        try:
            repo_info = client.verify_repo_access(
                sess[1], payload.owner, payload.repo, installation_id=payload.installation_id
            )
            inst_token = client.get_installation_token(repo_info.installation_id) if repo_info.installation_id else sess[1]
            state, deduplicated = issue_manager.submit(payload, repo_info, inst_token)
            return JSONResponse(
                status_code=200 if deduplicated else 202,
                content={"run": _public_run_state(state).model_dump(mode="json"), "deduplicated": deduplicated},
            )
        except PermissionError as exc:
            return JSONResponse(status_code=403, content={"detail": str(exc)})
        except ValueError as exc:
            return JSONResponse(status_code=400, content={"detail": str(exc)})
        except IdempotencyConflictError as exc:
            return JSONResponse(status_code=409, content={"detail": str(exc)})
        except BusyIssuePRRunError as exc:
            return JSONResponse(status_code=429, content={"detail": str(exc)})
        except httpx.HTTPError as exc:
            return JSONResponse(status_code=502, content={"detail": f"GitHub API error: {type(exc).__name__}"})
        except RuntimeError as exc:
            return JSONResponse(status_code=500, content={"detail": str(exc)})

    def _authorize_and_load_run(request: Request, run_id: str) -> tuple[IssuePRRunState | None, JSONResponse | None]:
        sess = _sessions(request).get_session(request.cookies.get(_SESSION_COOKIE))
        if sess is None:
            return None, JSONResponse(status_code=401, content={"detail": "GitHub sign-in required."})
        st = issue_manager.load_run_readonly(run_id)
        if st is None:
            return None, JSONResponse(status_code=404, content={"detail": "Issue-to-PR run not found."})
        try:
            _client(request).verify_repo_access(sess[1], st.owner, st.repo, installation_id=st.installation_id)
        except PermissionError as exc:
            return None, JSONResponse(status_code=403, content={"detail": str(exc)})
        except httpx.HTTPError as exc:
            return None, JSONResponse(status_code=502, content={"detail": f"GitHub API error: {type(exc).__name__}"})
        return issue_manager.load_and_reconcile_run(run_id) or st, None

    @router.get("/issue-pr/runs/{run_id}", response_model=IssuePRRunState)
    def get_issue_pr_run(request: Request, run_id: str) -> JSONResponse | IssuePRRunState:
        st, err = _authorize_and_load_run(request, run_id)
        if err is not None:
            return err
        assert st is not None
        return _public_run_state(st)

    @router.get("/issue-pr/runs/{run_id}/evidence.md", response_class=PlainTextResponse, response_model=None)
    def download_evidence_md(request: Request, run_id: str) -> JSONResponse | PlainTextResponse:
        st, err = _authorize_and_load_run(request, run_id)
        if err is not None:
            return err
        assert st is not None
        run_dir = store._run_dir(run_id)
        md_path = run_dir / "EVIDENCE.md"
        if not md_path.is_file() or md_path.is_symlink():
            raise FileNotFoundError("EVIDENCE.md not found.")
        return PlainTextResponse(
            content=md_path.read_text(encoding="utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="EVIDENCE.md"'},
        )

    @router.post("/issue-pr/runs/{run_id}/publish", response_model=DraftPRResult)
    def publish_issue_pr(request: Request, run_id: str) -> JSONResponse | DraftPRResult:
        sess = _sessions(request).get_session(request.cookies.get(_SESSION_COOKIE))
        if sess is None:
            return JSONResponse(status_code=401, content={"detail": "GitHub sign-in required."})
        try:
            return publish_draft_pr(
                run_id=run_id,
                artifacts_dir=store.root,
                workspace_root=issue_manager._workspace_root,
                gh_client=_client(request),
                user_token=sess[1],
            )
        except PermissionError as exc:
            return JSONResponse(status_code=403, content={"detail": str(exc)})
        except StaleBaseError as exc:
            return JSONResponse(status_code=409, content={"detail": str(exc)})
        except PublishBlockedError as exc:
            return JSONResponse(status_code=400, content={"detail": str(exc)})
        except ExternalGitHubError as exc:
            return JSONResponse(status_code=502, content={"detail": str(exc)})

    @router.get("/issue-pr/runs/{run_id}/checks")
    def get_issue_pr_checks(request: Request, run_id: str) -> JSONResponse:
        st, err = _authorize_and_load_run(request, run_id)
        if err is not None:
            return err
        assert st is not None
        sess = _sessions(request).get_session(request.cookies.get(_SESSION_COOKIE))
        assert sess is not None
        client = _client(request)
        head_sha = st.publish_state.head_sha or st.tested_commit_sha
        if not head_sha:
            return JSONResponse(status_code=200, content={"status": "unavailable", "total_count": 0, "check_runs": []})
        try:
            return JSONResponse(status_code=200, content=client.get_commit_checks(sess[1], st.owner, st.repo, head_sha))
        except httpx.HTTPError:
            return JSONResponse(status_code=200, content={"status": "unavailable", "head_sha": head_sha, "total_count": 0, "check_runs": []})

    app.include_router(router)
