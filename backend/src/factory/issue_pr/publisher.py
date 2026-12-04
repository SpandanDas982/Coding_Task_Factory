"""Draft PR publisher with access re-check, stale-base guard, and push/PR recovery."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

from factory.github import git_ops
from factory.github.client import GitHubAppClient, redact_secrets
from factory.github.models import DraftPRResult
from factory.issue_pr.evidence import render_evidence_md
from factory.issue_pr.models import IssuePRPublishState, IssuePRRunState
from factory.storage.store import _write_json

_PUBLISH_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


_FULL_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")


def _hash_commit_files(repo_dir: Path, commit_sha: str, paths: list[str]) -> str:
    h = hashlib.sha256()
    for rel in sorted(paths):
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "cat-file", "-p", f"{commit_sha}:{rel}"],
            capture_output=True,
            timeout=15,
        )
        if proc.returncode != 0:
            raise PublishBlockedError(f"Failed to read {rel!r} at commit {commit_sha}.")
        h.update(f"{len(rel)}:{rel}\n".encode("utf-8"))
        h.update(f"{len(proc.stdout)}:".encode("utf-8"))
        h.update(proc.stdout)
        h.update(b"\n")
    return h.hexdigest()


def _verify_publish_integrity(state: IssuePRRunState, repo_dir: Path) -> None:
    """Fail closed unless all G1-G7 gates passed and the tested commit matches verified artifacts."""
    gate_map = {g.gate: g.verdict for g in state.gate_results}
    required_gates = [f"G{i}" for i in range(1, 8)]
    missing_or_failed = [g for g in required_gates if gate_map.get(g) != "pass"]
    if missing_or_failed or len(state.gate_results) != 7:
        raise PublishBlockedError(
            f"Run {state.run_id} missing passing verification gates: {missing_or_failed or 'duplicate gates'}"
        )
    if state.before_suite is None:
        raise PublishBlockedError(f"Run {state.run_id} missing original baseline evidence.")
    if state.before_acceptance is None or state.before_acceptance.actual != "fail":
        raise PublishBlockedError(
            f"Run {state.run_id} did not fail acceptance tests before patch."
        )
    if state.after_acceptance is None or state.after_acceptance.actual != "pass":
        raise PublishBlockedError(
            f"Run {state.run_id} did not pass acceptance tests after patch."
        )
    if state.after_suite is None:
        raise PublishBlockedError(f"Run {state.run_id} missing patched regression evidence.")
    if not state.frozen_test_hashes:
        raise PublishBlockedError(f"Run {state.run_id} missing frozen_test_hashes.")
    if "gates_passed" not in state.stage_history:
        raise PublishBlockedError(f"Run {state.run_id} missing gates_passed in stage_history.")
    if state.verification_plan is not None:
        pending_or_failed = [
            c.check_id for c in state.verification_plan.checks if c.mandatory and c.execution_mode == "deferred_ci" and c.actual != "passed"
        ]
        if pending_or_failed:
            raise PublishBlockedError(f"Run {state.run_id} has incomplete deferred CI checks: {pending_or_failed}")
    if not state.tested_patch_hash:
        raise PublishBlockedError(f"Run {state.run_id} missing tested_patch_hash.")
    if not _FULL_SHA_RE.fullmatch(state.base_sha or "") or not _FULL_SHA_RE.fullmatch(state.tested_commit_sha or ""):
        raise PublishBlockedError(f"Run {state.run_id} has invalid base or tested commit SHA.")
    if not (repo_dir / ".git").exists():
        raise PublishBlockedError(f"Verified repository checkout missing for run {state.run_id}.")

    parent_proc = subprocess.run(
        ["git", "-C", str(repo_dir), "rev-list", "--parents", "-n", "1", state.tested_commit_sha or ""],
        capture_output=True,
        text=True,
        timeout=15,
    )
    expected_parents = f"{state.tested_commit_sha} {state.base_sha}"
    if parent_proc.returncode != 0 or parent_proc.stdout.strip() != expected_parents:
        raise PublishBlockedError(
            f"Tested commit {state.tested_commit_sha} parent does not match base_sha {state.base_sha}."
        )
    diff_proc = subprocess.run(
        ["git", "-C", str(repo_dir), "diff", "--no-renames", "--raw", "-z", state.base_sha, state.tested_commit_sha or ""],
        capture_output=True,
        timeout=15,
    )
    if diff_proc.returncode != 0:
        raise PublishBlockedError(f"Failed to inspect commit diff for {state.tested_commit_sha}.")
    raw_tokens = diff_proc.stdout.split(b"\x00")
    actual_files: list[str] = []
    idx = 0
    while idx < len(raw_tokens) and raw_tokens[idx]:
        meta = raw_tokens[idx].decode("utf-8", errors="replace")
        idx += 1
        if idx >= len(raw_tokens):
            break
        rel = raw_tokens[idx].decode("utf-8", errors="replace")
        idx += 1
        parts = meta.lstrip(":").split()
        new_mode = parts[1] if len(parts) >= 2 else ""
        status_code = parts[4] if len(parts) >= 5 else ""
        if new_mode not in ("100644", "100755") or status_code not in ("A", "M"):
            raise PublishBlockedError(f"Disallowed git tree entry in tested commit: {rel!r} (mode={new_mode}, status={status_code}).")
        actual_files.append(rel)
    actual_files.sort()
    expected_files = sorted(state.changed_files)
    if actual_files != expected_files:
        raise PublishBlockedError(
            f"Commit tree mismatch: expected {expected_files}, got {actual_files}."
        )
    actual_hash = _hash_commit_files(repo_dir, state.tested_commit_sha or "", actual_files)
    if actual_hash != state.tested_patch_hash:
        raise PublishBlockedError(
            f"Tested patch hash mismatch for commit {state.tested_commit_sha}."
        )


class StaleBaseError(Exception):
    """Raised when the remote base branch moved since verification."""


class PublishBlockedError(Exception):
    """Raised when a run is not eligible for draft PR publication."""


class ExternalGitHubError(Exception):
    """Raised when pushing or creating the PR fails upstream."""


def _get_lock(run_id: str) -> threading.Lock:
    with _LOCKS_GUARD:
        if run_id not in _PUBLISH_LOCKS:
            _PUBLISH_LOCKS[run_id] = threading.Lock()
        return _PUBLISH_LOCKS[run_id]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_state(run_dir: Path) -> IssuePRRunState:
    path = run_dir / "issue_pr.json"
    if not path.is_file() or path.is_symlink():
        raise FileNotFoundError(f"Issue-PR run not found: {run_dir.name}")
    return IssuePRRunState.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _persist_state(run_dir: Path, state: IssuePRRunState, secrets: list[str]) -> IssuePRRunState:
    md_path = run_dir / "EVIDENCE.md"
    md_path.write_text(render_evidence_md(state, secrets), encoding="utf-8")
    state = state.model_copy(update={"evidence_md_path": str(md_path)})
    _write_json(run_dir / "issue_pr.json", state.model_dump(mode="json"))
    return state


def _build_pr_body(state: IssuePRRunState) -> str:
    lines = [
        "## Summary",
        "",
        state.request_text.strip(),
        "",
        f"- **Base Branch**: `{state.base_branch}` (`{state.base_sha}`)",
        f"- **Tested Commit**: `{state.tested_commit_sha}`",
        "",
        "## Before / After Test Evidence",
        "",
        "| Stage | Expected | Actual | Pass/Fail/Skip | Duration |",
        "|---|---|---|---|---:|",
    ]
    for label, ev in [
        ("Existing suite (original)", state.before_suite),
        ("Acceptance tests (original)", state.before_acceptance),
        ("Acceptance tests (patch)", state.after_acceptance),
        ("Existing suite (patch)", state.after_suite),
    ]:
        if ev is not None:
            lines.append(
                f"| {label} | {ev.expected} | {ev.actual} | {ev.passed}/{ev.failed}/{ev.skipped} | {ev.duration_s:.2f}s |"
            )
    if state.gate_results:
        lines.extend(["", "## Gate Outcomes", ""])
        lines.append(", ".join(f"`{g.gate}:{g.verdict}`" for g in state.gate_results))
    lines.extend(["", "_Generated by SWYRITH (SWYRA) — Intelligence, backed by proof. (draft-only workflow)._"])
    return "\n".join(lines)


def publish_draft_pr(
    *,
    run_id: str,
    artifacts_dir: Path,
    workspace_root: Path,
    gh_client: GitHubAppClient,
    user_token: str,
) -> DraftPRResult:
    """Verify access and base freshness, push tested commit, and open or reuse a draft PR."""
    from factory.storage.store import FileStore

    try:
        run_dir = FileStore(artifacts_dir)._run_dir(run_id)
    except Exception as exc:
        raise PublishBlockedError(f"Invalid run_id: {run_id!r}") from exc
    lock = _get_lock(run_id)
    with lock:
        state = _load_state(run_dir)
        # 1. Re-check server-side authorization (user + installation)
        authorized_repo = gh_client.verify_repo_access(
            user_token,
            state.owner,
            state.repo,
            installation_id=state.installation_id,
        )

        # 2. Idempotent return if already published
        ps = state.publish_state
        if ps.status == "published" and ps.pr_url and ps.pr_number:
            return DraftPRResult(
                number=ps.pr_number,
                url=ps.pr_url,
                head_branch=ps.branch_name,
                head_sha=ps.head_sha,
                base_branch=state.base_branch,
                draft=True,
                deduplicated=True,
                verified_diff=True,
            )

        # 3. Require passing verification and tested commit
        if not state.publish_eligible or state.status != "passed" or not state.tested_commit_sha:
            raise PublishBlockedError(
                f"Run {run_id} is not eligible for publication (status={state.status})."
            )

        # 4. Check that remote base branch still matches tested base SHA
        try:
            _, remote_base_sha = gh_client.resolve_branch_head(
                user_token, state.owner, state.repo, state.base_branch
            )
        except PermissionError:
            raise
        except Exception as exc:
            raise ExternalGitHubError(f"Failed to verify remote base branch: {redact_secrets(str(exc), [user_token])}") from exc
        if remote_base_sha != state.base_sha:
            state = state.model_copy(
                update={
                    "status": "stale_base",
                    "publish_eligible": False,
                    "error": f"Remote base {state.base_branch} moved from {state.base_sha} to {remote_base_sha}. Run fresh verification.",
                }
            )
            _persist_state(run_dir, state, [user_token])
            raise StaleBaseError(state.error)

        repo_dir = workspace_root / run_id / "repo"
        _verify_publish_integrity(state, repo_dir)

        # 5. Mint installation token (fallback to user_token only if installation_id absent)
        secrets = [user_token]
        inst_id = authorized_repo.installation_id or state.installation_id
        try:
            push_token = gh_client.get_installation_token(inst_id) if inst_id else user_token
        except PermissionError:
            raise
        except Exception as exc:
            raise ExternalGitHubError(f"Failed to obtain installation token: {redact_secrets(str(exc), secrets)}") from exc
        if push_token != user_token:
            secrets.append(push_token)

        branch_name = ps.branch_name or f"ctf/{run_id}"
        clone_url = authorized_repo.clone_url or state.clone_url or state.repo_url
        repo_dir = workspace_root / run_id / "repo"

        # 6. Push exact tested commit (skip if already pushed to tested_commit_sha)
        already_pushed = False
        if ps.push_succeeded:
            try:
                remote_head = git_ops.get_remote_branch_sha(clone_url, branch_name, token=push_token)
                already_pushed = remote_head == state.tested_commit_sha
            except Exception:
                already_pushed = False

        if not already_pushed:
            try:
                git_ops.push_branch_commit(
                    repo_dir,
                    clone_url,
                    state.tested_commit_sha,
                    branch_name,
                    token=push_token,
                )
            except Exception as exc:
                err_msg = redact_secrets(str(exc), secrets)
                ps = ps.model_copy(update={"status": "failed", "branch_name": branch_name, "error": err_msg})
                _persist_state(run_dir, state.model_copy(update={"publish_state": ps}), secrets)
                raise ExternalGitHubError(f"Failed to push tested branch: {err_msg}") from exc

            ps = ps.model_copy(
                update={
                    "status": "pushed",
                    "branch_name": branch_name,
                    "head_sha": state.tested_commit_sha,
                    "base_sha": state.base_sha,
                    "push_succeeded": True,
                    "pushed_at": _utc_now(),
                    "error": None,
                }
            )
            state = _persist_state(run_dir, state.model_copy(update={"publish_state": ps}), secrets)

        # 7. Create or reuse draft PR
        try:
            pr = gh_client.create_or_get_draft_pr(
                push_token,
                state.owner,
                state.repo,
                title=f"[Draft] {state.title}",
                body=redact_secrets(_build_pr_body(state), secrets),
                head_branch=branch_name,
                base_branch=state.base_branch,
                expected_head_sha=state.tested_commit_sha,
                draft=True,
            )
        except Exception as exc:
            err_msg = redact_secrets(str(exc), secrets)
            ps = ps.model_copy(update={"status": "failed", "error": err_msg})
            _persist_state(run_dir, state.model_copy(update={"publish_state": ps}), secrets)
            raise ExternalGitHubError(f"Branch pushed, but draft PR creation failed: {err_msg}") from exc

        ps = ps.model_copy(
            update={
                "status": "published",
                "branch_name": branch_name,
                "head_sha": pr.head_sha,
                "base_sha": state.base_sha,
                "pr_number": pr.number,
                "pr_url": pr.url,
                "draft": True,
                "push_succeeded": True,
                "published_at": _utc_now(),
                "error": None,
            }
        )
        _persist_state(run_dir, state.model_copy(update={"publish_state": ps}), secrets)
        return pr
