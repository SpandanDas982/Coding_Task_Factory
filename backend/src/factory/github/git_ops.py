"""Secure git operations for pinned checkouts, tested commits, diffs, and branch pushes."""

from __future__ import annotations

import difflib
import os
import re
import subprocess
import tempfile
from pathlib import Path

from factory.b0.errors import FactoryError
from factory.b0.workspace import validate_relative_path
from factory.github.client import redact_secrets

_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


def _git_env_with_askpass(token: str | None) -> tuple[dict[str, str], Path | None]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    if not token:
        return env, None
    fd, askpass_raw = tempfile.mkstemp(prefix="ctf-askpass-", suffix=".sh")
    askpass_path = Path(askpass_raw)
    os.chmod(askpass_path, 0o700)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(
            "#!/bin/sh\n"
            'case "$1" in\n'
            '  *Username*) printf "%s\\n" "x-access-token" ;;\n'
            '  *Password*) printf "%s\\n" "$CTF_GIT_TOKEN" ;;\n'
            '  *) printf "\\n" ;;\n'
            "esac\n"
        )
    env["GIT_ASKPASS"] = str(askpass_path)
    env["CTF_GIT_TOKEN"] = token
    return env, askpass_path


def _run_git(args: list[str], *, cwd: Path | None = None, token: str | None = None, timeout_s: int = 120) -> str:
    env, askpass_path = _git_env_with_askpass(token)
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd) if cwd else None,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=True,
        )
        return proc.stdout.strip()
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        detail = ""
        if isinstance(exc, subprocess.CalledProcessError):
            detail = redact_secrets((exc.stderr or exc.stdout or "").strip(), [token or ""])
        raise FactoryError(f"Git operation failed ({args[0]}): {detail or type(exc).__name__}") from exc
    finally:
        if askpass_path is not None:
            try:
                askpass_path.unlink()
            except OSError:
                pass


def clone_and_pin_repo(clone_url: str, base_sha: str, dest: Path, token: str | None = None) -> None:
    """Clone repository and checkout the exact pinned base_sha."""
    if not _SHA_RE.fullmatch(base_sha.strip()):
        raise FactoryError(f"Invalid base commit SHA: {base_sha!r}")
    if clone_url.startswith("-"):
        raise FactoryError("Invalid clone URL")
    if dest.exists():
        _run_git(["fetch", "--all", "--prune"], cwd=dest, token=token)
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        _run_git(["clone", "--no-checkout", "--", clone_url, str(dest)], token=token)
    _run_git(["checkout", "--detach", base_sha, "--"], cwd=dest, token=token)


def create_tested_commit(
    repo_dir: Path,
    base_sha: str,
    patch_files: dict[str, str],
    commit_message: str,
    *,
    author_name: str = "Coding Task Factory",
    author_email: str = "factory@coding-task-factory.local",
) -> str:
    """Create a deterministic local git commit on top of base_sha containing patch_files."""
    if not _SHA_RE.fullmatch(base_sha.strip()):
        raise FactoryError(f"Invalid base commit SHA: {base_sha!r}")
    _run_git(["checkout", "--detach", base_sha, "--"], cwd=repo_dir)
    _run_git(["reset", "--hard", base_sha, "--"], cwd=repo_dir)
    _run_git(["clean", "-fd"], cwd=repo_dir)

    for raw_path, content in sorted(patch_files.items()):
        rel = validate_relative_path(raw_path, root=repo_dir)
        target = repo_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    _run_git(["add", "--", *sorted(patch_files.keys())], cwd=repo_dir)
    _run_git(
        [
            "-c",
            f"user.name={author_name}",
            "-c",
            f"user.email={author_email}",
            "commit",
            "-m",
            commit_message,
        ],
        cwd=repo_dir,
    )
    return _run_git(["rev-parse", "HEAD"], cwd=repo_dir)


def compute_unified_diff(original_files: dict[str, str], patch_files: dict[str, str]) -> str:
    """Compute a unified diff for all modified or added files."""
    chunks: list[str] = []
    for rel in sorted(patch_files.keys()):
        before = original_files.get(rel, "").splitlines(keepends=True)
        after = patch_files[rel].splitlines(keepends=True)
        diff = difflib.unified_diff(before, after, fromfile=f"a/{rel}", tofile=f"b/{rel}")
        chunks.extend(diff)
    return "".join(chunks)


def get_remote_branch_sha(clone_url: str, branch: str, token: str | None = None) -> str | None:
    """Return remote branch HEAD SHA via git ls-remote, or None if branch does not exist."""
    out = _run_git(["ls-remote", "--heads", "--", clone_url, f"refs/heads/{branch}"], token=token, timeout_s=30)
    if not out:
        return None
    first_line = out.splitlines()[0].strip()
    return first_line.split()[0] if first_line else None


def push_branch_commit(
    repo_dir: Path,
    clone_url: str,
    commit_sha: str,
    branch_name: str,
    token: str | None = None,
) -> str:
    """Push exact commit_sha to remote refs/heads/{branch_name}."""
    _run_git(["push", "--", clone_url, f"{commit_sha}:refs/heads/{branch_name}"], cwd=repo_dir, token=token)
    return branch_name
