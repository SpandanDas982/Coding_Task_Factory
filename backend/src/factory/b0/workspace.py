"""Workspace path validation and snapshot sanitization."""

import hashlib
from pathlib import Path, PurePosixPath

from .errors import PathValidationError
from .schemas import Patch, RepoSpec, Snapshot

DEFAULT_PROTECTED_PREFIXES = ("tests/", ".git/", ".github/")
DEFAULT_PROTECTED_FILES = frozenset(
    {"pyproject.toml", "setup.cfg", "setup.py", "pytest.ini", "tox.ini"}
)


def validate_relative_path(
    raw_path: str,
    *,
    root: Path | None = None,
    allowlist: list[str] | None = None,
    protected_prefixes: tuple[str, ...] = DEFAULT_PROTECTED_PREFIXES,
    protected_files: frozenset[str] = DEFAULT_PROTECTED_FILES,
) -> str:
    """Validate a repo-relative POSIX path against traversal, symlinks, protected paths, and allowlists."""
    if not raw_path or "\\" in raw_path or raw_path.startswith("/"):
        raise PathValidationError(f"Invalid relative path: {raw_path!r}")

    raw_parts = raw_path.split("/")
    if any(part in ("", ".", "..") for part in raw_parts):
        raise PathValidationError(f"Path traversal not allowed: {raw_path!r}")

    pure = PurePosixPath(raw_path)
    if pure.is_absolute():
        raise PathValidationError(f"Path traversal not allowed: {raw_path!r}")

    normalized = pure.as_posix()

    if any(normalized.startswith(prefix) for prefix in protected_prefixes) or normalized in protected_files:
        raise PathValidationError(f"Write to protected path is forbidden: {normalized!r}")

    if allowlist is not None and normalized not in allowlist:
        raise PathValidationError(f"Path outside allowlist: {normalized!r}")

    if root is not None:
        resolved_root = root.resolve()
        candidate = root / normalized
        # Check every existing parent/target for symlinks before resolving
        current = root
        for part in pure.parts:
            current = current / part
            if current.exists() and current.is_symlink():
                raise PathValidationError(f"Symlink not allowed: {normalized!r}")
        if not candidate.resolve().is_relative_to(resolved_root):
            raise PathValidationError(f"Path escapes workspace root: {normalized!r}")

    return normalized


def validate_patch_paths(
    patch: Patch,
    *,
    root: Path | None = None,
    allowlist: list[str] | None = None,
) -> list[str]:
    """Validate every file path in a Patch and return normalized paths."""
    return [
        validate_relative_path(path, root=root, allowlist=allowlist)
        for path in patch.files
    ]


def sanitize_snapshot(
    snapshot_id: str,
    repo: RepoSpec,
    all_files: list[str],
    hidden_paths: set[str],
    stub_patch: Patch,
) -> Snapshot:
    """Create a solver-visible Snapshot excluding hidden tests, .git history, and original target code."""
    visible_manifest = sorted(
        f
        for f in all_files
        if f not in hidden_paths and not f.startswith(".git/")
    )
    stub_payload = "|".join(f"{k}:{stub_patch.files[k]}" for k in sorted(stub_patch.files))
    stub_hash = hashlib.sha256(stub_payload.encode("utf-8")).hexdigest()
    return Snapshot(
        snapshot_id=snapshot_id,
        file_manifest=visible_manifest,
        source_sha=repo.sha,
        stub_hash=stub_hash,
    )
