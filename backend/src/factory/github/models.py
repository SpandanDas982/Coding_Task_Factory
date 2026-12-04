"""Pydantic models for GitHub App authentication and repository selection."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class GitHubUser(BaseModel):
    """Authenticated GitHub user profile."""

    model_config = ConfigDict(extra="ignore")
    id: int
    login: str
    avatar_url: str = ""


class AuthorizedRepo(BaseModel):
    """Repository authorized for both the signed-in user and the GitHub App installation."""

    model_config = ConfigDict(extra="ignore")
    id: int
    owner: str
    name: str
    full_name: str
    default_branch: str
    html_url: str
    clone_url: str
    private: bool = False
    installation_id: int
    can_push: bool = False
    can_pull: bool = True


class AuthorizedReposResponse(BaseModel):
    """Paginated repository discovery result with installation and filtering diagnostics."""

    model_config = ConfigDict(extra="ignore")
    repos: list[AuthorizedRepo] = Field(default_factory=list)
    installation_count: int = 0
    total_repo_count: int = 0
    eligible_count: int = 0
    filtered_read_only_count: int = 0
    diagnostic: str | None = None


class GitHubSessionInfo(BaseModel):
    """Public session status returned to the dashboard (never includes tokens)."""

    model_config = ConfigDict(extra="ignore")
    authenticated: bool
    configured: bool
    user: GitHubUser | None = None
    config_error: str | None = None


class SelectedRepoInfo(BaseModel):
    """Resolved base branch, commit SHA, and test setup readiness for a selected repo."""

    model_config = ConfigDict(extra="ignore")
    repo: AuthorizedRepo
    base_branch: str
    base_sha: str
    test_setup_ok: bool = False
    test_setup_status: Literal["unverified", "ready", "missing"] = "unverified"
    test_cmd: str = ""
    setup_error: str | None = None


class DraftPRResult(BaseModel):
    """Created or reused GitHub draft pull request."""

    model_config = ConfigDict(extra="ignore")
    number: int
    url: str
    head_branch: str
    head_sha: str
    base_branch: str
    draft: bool = True
    deduplicated: bool = False
    verified_diff: bool = False
