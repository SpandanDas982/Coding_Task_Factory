"""Canonical JSON serialization and deterministic SHA-256 content hashing."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from factory.b0.schemas import TaskBundle


def canonical_json(obj: Any) -> str:
    """Serialize an object to canonical JSON (sorted keys, compact separators, UTF-8)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_bytes(data: bytes) -> str:
    """Return lowercase hex SHA-256 digest for raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    """Return lowercase hex SHA-256 digest for UTF-8 text."""
    return sha256_bytes(text.encode("utf-8"))


def hash_task_content(bundle: TaskBundle) -> str:
    """Compute deterministic content hash for a TaskBundle, excluding volatile run metadata."""
    payload = {
        "schema_version": bundle.schema_version,
        "task_id": bundle.task_id,
        "idea": bundle.idea.model_dump(mode="json"),
        "spec": bundle.spec.model_dump(mode="json") if bundle.spec else None,
        "stub_patch": bundle.stub_patch.model_dump(mode="json") if bundle.stub_patch else None,
        "reference_patch": bundle.reference_patch.model_dump(mode="json") if bundle.reference_patch else None,
        "second_patch": bundle.second_patch.model_dump(mode="json") if bundle.second_patch else None,
        "tests": bundle.tests.model_dump(mode="json") if bundle.tests else None,
        "difficulty": bundle.difficulty,
    }
    return sha256_text(canonical_json(payload))
