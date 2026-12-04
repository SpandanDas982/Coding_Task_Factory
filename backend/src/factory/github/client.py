"""GitHub App OAuth, installation token, and repository access client."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

import httpx

from factory.github.models import AuthorizedRepo, AuthorizedReposResponse, DraftPRResult, GitHubUser

_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_TOKEN_PATTERNS = re.compile(r"(gh[pousr]_[A-Za-z0-9_]{10,}|github_pat_[A-Za-z0-9_]{10,}|x-access-token:[^@\s]+)")


def redact_secrets(text: str, extra_secrets: list[str] | None = None) -> str:
    """Redact known GitHub token patterns and explicit secret strings."""
    cleaned = _TOKEN_PATTERNS.sub("***REDACTED***", text)
    if extra_secrets:
        for secret in extra_secrets:
            if secret and len(secret) >= 6:
                cleaned = cleaned.replace(secret, "***REDACTED***")
    return cleaned


def _validate_owner_repo(owner: str, repo: str) -> tuple[str, str]:
    o, r = owner.strip(), repo.strip()
    if not o or not r or o in (".", "..") or r in (".", ".."):
        raise ValueError("Invalid GitHub owner or repository name")
    if not _SEGMENT_RE.fullmatch(o) or not _SEGMENT_RE.fullmatch(r):
        raise ValueError("Invalid GitHub owner or repository name")
    return o, r


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _normalize_pem(raw: str) -> str:
    pem = raw.strip().strip('"').strip("'").replace("\\n", "\n").strip()
    m = re.match(r"^-----BEGIN ([A-Z0-9 ]+)-----(.+?)-----END \1-----$", pem, re.DOTALL)
    if not m:
        return pem
    label = m.group(1)
    body = re.sub(r"\s+", "", m.group(2))
    wrapped = "\n".join(body[i : i + 64] for i in range(0, len(body), 64))
    return f"-----BEGIN {label}-----\n{wrapped}\n-----END {label}-----\n"


@dataclass(frozen=True)
class GitHubAppConfig:
    """Server-side GitHub App configuration loaded from environment variables."""

    app_id: str = ""
    client_id: str = ""
    client_secret: str = ""
    private_key_pem: str = ""
    oauth_redirect_uri: str = ""
    api_base_url: str = "https://api.github.com"
    web_base_url: str = "https://github.com"

    @classmethod
    def from_env(cls) -> GitHubAppConfig:
        pem = os.getenv("GITHUB_PRIVATE_KEY", "")
        pem_path = os.getenv("GITHUB_PRIVATE_KEY_PATH", "").strip()
        if not pem.strip() and pem_path:
            try:
                p = Path(pem_path)
                if p.is_file() and not p.is_symlink():
                    pem = p.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                pem = ""
        return cls(
            app_id=os.getenv("GITHUB_APP_ID", "").strip(),
            client_id=os.getenv("GITHUB_CLIENT_ID", "").strip(),
            client_secret=os.getenv("GITHUB_CLIENT_SECRET", "").strip(),
            private_key_pem=_normalize_pem(pem),
            oauth_redirect_uri=os.getenv("GITHUB_OAUTH_REDIRECT_URI", "").strip(),
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.app_id and self.client_id and self.client_secret and self.private_key_pem)

    def missing_fields(self) -> list[str]:
        missing: list[str] = []
        if not self.app_id:
            missing.append("GITHUB_APP_ID")
        if not self.client_id:
            missing.append("GITHUB_CLIENT_ID")
        if not self.client_secret:
            missing.append("GITHUB_CLIENT_SECRET")
        if not self.private_key_pem:
            missing.append("GITHUB_PRIVATE_KEY (or GITHUB_PRIVATE_KEY_PATH)")
        return missing


@dataclass
class _SessionRecord:
    session_id: str
    user: GitHubUser
    user_token: str
    created_at: float


class GitHubSessionStore:
    """Thread-safe server-side store for GitHub OAuth user sessions (tokens never leave server)."""

    _SESSION_TTL_S = 8 * 3600
    _MAX_SESSIONS = 256
    _MAX_STATES = 1024

    def __init__(self, secret: str | None = None) -> None:
        self._secret = (secret or os.getenv("GITHUB_SESSION_SECRET", "") or secrets.token_hex(32)).encode("utf-8")
        self._lock = threading.Lock()
        self._sessions: dict[str, _SessionRecord] = {}
        self._oauth_states: dict[str, tuple[float, str]] = {}

    def issue_oauth_state(self, redirect_uri: str = "") -> str:
        state = secrets.token_urlsafe(24)
        with self._lock:
            now = time.time()
            self._oauth_states = {k: v for k, v in self._oauth_states.items() if now - v[0] < 600}
            if len(self._oauth_states) >= self._MAX_STATES:
                oldest = next(iter(self._oauth_states))
                self._oauth_states.pop(oldest, None)
            self._oauth_states[state] = (now, redirect_uri)
        return state

    def consume_oauth_state(self, state: str) -> str | None:
        with self._lock:
            entry = self._oauth_states.pop(state, None)
            if entry is None:
                return None
            ts, redirect_uri = entry
            if (time.time() - ts) >= 600:
                return None
            return redirect_uri

    def _sign(self, raw_id: str) -> str:
        sig = hmac.new(self._secret, raw_id.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{raw_id}.{sig}"

    def _verify(self, signed_id: str) -> str | None:
        if "." not in signed_id:
            return None
        raw_id, _, sig = signed_id.partition(".")
        expected = hmac.new(self._secret, raw_id.encode("utf-8"), hashlib.sha256).hexdigest()
        if hmac.compare_digest(sig, expected):
            return raw_id
        return None

    def create_session(self, user: GitHubUser, user_token: str) -> str:
        raw_id = secrets.token_urlsafe(24)
        signed = self._sign(raw_id)
        now = time.time()
        with self._lock:
            self._sessions = {
                k: v for k, v in self._sessions.items() if (now - v.created_at) < self._SESSION_TTL_S
            }
            if len(self._sessions) >= self._MAX_SESSIONS:
                oldest = next(iter(self._sessions))
                self._sessions.pop(oldest, None)
            self._sessions[raw_id] = _SessionRecord(
                session_id=raw_id,
                user=user,
                user_token=user_token,
                created_at=now,
            )
        return signed

    def get_session(self, cookie_value: str | None) -> tuple[GitHubUser, str] | None:
        if not cookie_value:
            return None
        raw_id = self._verify(cookie_value)
        if not raw_id:
            return None
        now = time.time()
        with self._lock:
            rec = self._sessions.get(raw_id)
            if rec is None:
                return None
            if (now - rec.created_at) >= self._SESSION_TTL_S:
                self._sessions.pop(raw_id, None)
                return None
            return rec.user, rec.user_token

    def delete_session(self, cookie_value: str | None) -> None:
        if not cookie_value:
            return
        raw_id = self._verify(cookie_value)
        if not raw_id:
            return
        with self._lock:
            self._sessions.pop(raw_id, None)


class GitHubAppClient:
    """Client for GitHub App OAuth, installation tokens, repository access, and draft PRs."""

    def __init__(self, config: GitHubAppConfig | None = None, http_client: httpx.Client | None = None) -> None:
        self._config = config or GitHubAppConfig.from_env()
        self._owns_http = http_client is None
        self._http = http_client or httpx.Client(timeout=15.0)

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> GitHubAppClient:
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()

    @property
    def config(self) -> GitHubAppConfig:
        return self._config

    def _headers(self, token: str) -> dict[str, str]:
        return {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "coding-task-factory",
        }

    def build_app_jwt(self) -> str:
        if not self._config.app_id or not self._config.private_key_pem:
            raise RuntimeError("GitHub App ID and private key are required to mint an App JWT")
        now = int(time.time())
        header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
        payload = _b64url(
            json.dumps({"iat": now - 60, "exp": now + 540, "iss": self._config.app_id}, separators=(",", ":")).encode(
                "utf-8"
            )
        )
        signing_input = f"{header}.{payload}".encode("ascii")
        fd, key_path = tempfile.mkstemp(prefix="ctf-gh-key-", suffix=".pem")
        try:
            os.chmod(key_path, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(self._config.private_key_pem)
            proc = subprocess.run(
                ["openssl", "dgst", "-sha256", "-sign", key_path],
                input=signing_input,
                capture_output=True,
                check=True,
                timeout=10,
            )
            sig = _b64url(proc.stdout)
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError("Failed to sign GitHub App JWT with private key") from exc
        finally:
            try:
                os.unlink(key_path)
            except OSError:
                pass
        return f"{header}.{payload}.{sig}"

    def get_authorize_url(self, state: str, redirect_uri: str) -> str:
        params = urlencode(
            {
                "client_id": self._config.client_id,
                "redirect_uri": redirect_uri,
                "state": state,
            }
        )
        return f"{self._config.web_base_url}/login/oauth/authorize?{params}"

    def exchange_code_for_user_token(self, code: str, redirect_uri: str) -> str:
        resp = self._http.post(
            f"{self._config.web_base_url}/login/oauth/access_token",
            headers={"Accept": "application/json", "User-Agent": "coding-task-factory"},
            data={
                "client_id": self._config.client_id,
                "client_secret": self._config.client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        token = data.get("access_token")
        if not token:
            err = data.get("error_description") or data.get("error") or "OAuth token exchange failed"
            raise PermissionError(str(err))
        return str(token)

    def get_authenticated_user(self, user_token: str) -> GitHubUser:
        resp = self._http.get(f"{self._config.api_base_url}/user", headers=self._headers(user_token))
        if resp.status_code == 401:
            raise PermissionError("GitHub user session is invalid or expired")
        resp.raise_for_status()
        return GitHubUser.model_validate(resp.json())

    def list_authorized_repositories_detailed(self, user_token: str) -> AuthorizedReposResponse:
        """List eligible repositories across all pages of user-accessible App installations."""
        installations: list[dict[str, Any]] = []
        page = 1
        while True:
            inst_resp = self._http.get(
                f"{self._config.api_base_url}/user/installations",
                headers=self._headers(user_token),
                params={"per_page": 100, "page": page},
            )
            if inst_resp.status_code == 401:
                raise PermissionError("GitHub user session is invalid or expired")
            inst_resp.raise_for_status()
            batch = inst_resp.json().get("installations", [])
            installations.extend(batch)
            if len(batch) < 100:
                break
            page += 1

        eligible: list[AuthorizedRepo] = []
        seen: set[int] = set()
        total_repo_count = 0
        filtered_read_only_count = 0
        for inst in installations:
            inst_id = int(inst["id"])
            r_page = 1
            while True:
                r_resp = self._http.get(
                    f"{self._config.api_base_url}/user/installations/{inst_id}/repositories",
                    headers=self._headers(user_token),
                    params={"per_page": 100, "page": r_page},
                )
                if r_resp.status_code == 401:
                    raise PermissionError("GitHub user session is invalid or expired")
                if r_resp.status_code in (403, 404):
                    break
                r_resp.raise_for_status()
                items = r_resp.json().get("repositories", [])
                for item in items:
                    rid = int(item["id"])
                    if rid in seen:
                        continue
                    seen.add(rid)
                    total_repo_count += 1
                    perms = item.get("permissions") or {}
                    can_push = bool(
                        perms.get("push", False) or perms.get("admin", False) or perms.get("maintain", False)
                    )
                    if not can_push:
                        filtered_read_only_count += 1
                        continue
                    eligible.append(
                        AuthorizedRepo(
                            id=rid,
                            owner=item["owner"]["login"],
                            name=item["name"],
                            full_name=item["full_name"],
                            default_branch=item.get("default_branch", "main"),
                            html_url=item["html_url"],
                            clone_url=item["clone_url"],
                            private=bool(item.get("private", False)),
                            installation_id=inst_id,
                            can_push=True,
                            can_pull=bool(perms.get("pull", True)),
                        )
                    )
                if len(items) < 100:
                    break
                r_page += 1

        eligible.sort(key=lambda r: r.full_name.lower())
        diagnostic: str | None = None
        if len(installations) == 0:
            diagnostic = (
                "No GitHub App installations found for your account. "
                "Install the GitHub App on your target repository and click Refresh repositories."
            )
        elif total_repo_count == 0:
            diagnostic = (
                f"Found {len(installations)} GitHub App installation(s), but 0 repositories are authorized. "
                "Grant repository access in your GitHub App installation settings and click Refresh repositories."
            )
        elif not eligible and filtered_read_only_count > 0:
            diagnostic = (
                f"Found {filtered_read_only_count} repository(ies), but none have push permission required to open a draft PR."
            )

        return AuthorizedReposResponse(
            repos=eligible,
            installation_count=len(installations),
            total_repo_count=total_repo_count,
            eligible_count=len(eligible),
            filtered_read_only_count=filtered_read_only_count,
            diagnostic=diagnostic,
        )

    def list_authorized_repositories(self, user_token: str) -> list[AuthorizedRepo]:
        """List repositories accessible to BOTH the signed-in user and the GitHub App installation."""
        return self.list_authorized_repositories_detailed(user_token).repos

    def verify_repo_access(
        self,
        user_token: str,
        owner: str,
        repo: str,
        installation_id: int | None = None,
    ) -> AuthorizedRepo:
        """Verify server-side that both the user and App installation still have access."""
        o, r = _validate_owner_repo(owner, repo)
        target_full = f"{o}/{r}".lower()
        authorized = self.list_authorized_repositories(user_token)
        for item in authorized:
            if item.full_name.lower() == target_full and (installation_id is None or item.installation_id == installation_id):
                if not item.can_push:
                    raise PermissionError(f"Push permission is required on {item.full_name} to open a draft PR")
                return item
        raise PermissionError(f"Repository access revoked or unauthorized for {o}/{r}")

    def resolve_branch_head(self, user_token: str, owner: str, repo: str, branch: str | None = None) -> tuple[str, str]:
        """Resolve exact branch name and 40-char commit SHA."""
        o, r = _validate_owner_repo(owner, repo)
        if not branch:
            repo_resp = self._http.get(f"{self._config.api_base_url}/repos/{o}/{r}", headers=self._headers(user_token))
            if repo_resp.status_code in (401, 403, 404):
                raise PermissionError(f"Cannot access repository {o}/{r} (HTTP {repo_resp.status_code})")
            repo_resp.raise_for_status()
            branch = repo_resp.json().get("default_branch", "main")
        if not branch or branch.startswith("-") or ".." in branch or any(ord(c) < 32 for c in branch):
            raise ValueError("Invalid branch name")
        encoded_branch = quote(branch, safe="")
        br_resp = self._http.get(
            f"{self._config.api_base_url}/repos/{o}/{r}/branches/{encoded_branch}",
            headers=self._headers(user_token),
        )
        if br_resp.status_code in (401, 403, 404):
            raise PermissionError(f"Cannot resolve branch {branch!r} on {o}/{r} (HTTP {br_resp.status_code})")
        br_resp.raise_for_status()
        sha = br_resp.json()["commit"]["sha"]
        return branch, sha

    def get_installation_token(self, installation_id: int) -> str:
        app_jwt = self.build_app_jwt()
        resp = self._http.post(
            f"{self._config.api_base_url}/app/installations/{installation_id}/access_tokens",
            headers=self._headers(app_jwt),
        )
        if resp.status_code in (401, 403, 404):
            raise PermissionError(f"Failed to mint installation token for installation {installation_id}")
        resp.raise_for_status()
        return str(resp.json()["token"])

    def create_or_get_draft_pr(
        self,
        token: str,
        owner: str,
        repo: str,
        *,
        title: str,
        body: str,
        head_branch: str,
        base_branch: str,
        expected_head_sha: str,
        draft: bool = True,
    ) -> DraftPRResult:
        """Create a draft PR or reuse an existing open draft PR for the same branch."""
        if not draft:
            raise ValueError("Draft-only workflow: non-draft PRs are forbidden")
        o, r = _validate_owner_repo(owner, repo)
        resp = self._http.post(
            f"{self._config.api_base_url}/repos/{o}/{r}/pulls",
            headers=self._headers(token),
            json={
                "title": title,
                "body": body,
                "head": head_branch,
                "base": base_branch,
                "draft": True,
            },
        )
        deduplicated = False
        if resp.status_code == 422:
            # Check if a PR already exists for this head branch
            existing = self._http.get(
                f"{self._config.api_base_url}/repos/{o}/{r}/pulls",
                headers=self._headers(token),
                params={"head": f"{o}:{head_branch}", "base": base_branch, "state": "open"},
            )
            existing.raise_for_status()
            items = existing.json()
            if not items:
                resp.raise_for_status()
            pr_data = items[0]
            deduplicated = True
        else:
            resp.raise_for_status()
            pr_data = resp.json()

        head_sha = pr_data["head"]["sha"]
        if head_sha != expected_head_sha:
            raise RuntimeError(f"PR head SHA mismatch: expected {expected_head_sha}, got {head_sha}")
        if not pr_data.get("draft", False):
            raise RuntimeError("Created/reused PR is not a draft PR")
        return DraftPRResult(
            number=int(pr_data["number"]),
            url=str(pr_data["html_url"]),
            head_branch=head_branch,
            head_sha=head_sha,
            base_branch=base_branch,
            draft=True,
            deduplicated=deduplicated,
            verified_diff=True,
        )

    def get_commit_checks(self, token: str, owner: str, repo: str, head_sha: str) -> dict[str, Any]:
        """Query GitHub check-runs for the exact PR head SHA."""
        o, r = _validate_owner_repo(owner, repo)
        resp = self._http.get(
            f"{self._config.api_base_url}/repos/{o}/{r}/commits/{head_sha}/check-runs",
            headers=self._headers(token),
            params={"per_page": 50},
        )
        if resp.status_code in (401, 403, 404):
            return {"status": "unavailable", "head_sha": head_sha, "total_count": 0, "check_runs": []}
        resp.raise_for_status()
        runs = resp.json().get("check_runs", [])
        if not runs:
            return {"status": "unavailable", "head_sha": head_sha, "total_count": 0, "check_runs": []}
        conclusions = [str(cr.get("conclusion") or "") for cr in runs]
        statuses = [str(cr.get("status") or "") for cr in runs]
        if any(s != "completed" for s in statuses):
            overall = "pending"
        elif any(c in ("failure", "timed_out", "cancelled", "action_required") for c in conclusions):
            overall = "failed"
        elif all(c in ("success", "neutral", "skipped") for c in conclusions):
            overall = "passed"
        else:
            overall = "pending"
        return {
            "status": overall,
            "head_sha": head_sha,
            "total_count": len(runs),
            "check_runs": [
                {"name": cr.get("name"), "status": cr.get("status"), "conclusion": cr.get("conclusion")}
                for cr in runs
            ],
        }
