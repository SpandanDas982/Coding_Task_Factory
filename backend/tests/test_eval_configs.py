"""Tests for pinned three-repository evaluation configs."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from factory.b0.config import BudgetConfig, FactoryConfig
from factory.cli import load_config_file

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_CONFIGS = {
    "itsdangerous-eval.yaml": "https://github.com/pallets/itsdangerous",
    "tinydb-eval.yaml": "https://github.com/msiemens/tinydb",
    "more-itertools-eval.yaml": "https://github.com/more-itertools/more-itertools",
}
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


@pytest.mark.parametrize("filename,expected_url", sorted(EVAL_CONFIGS.items()))
def test_eval_config_exists_and_validates(filename: str, expected_url: str) -> None:
    path = REPO_ROOT / "configs" / filename
    assert path.is_file(), f"Missing evaluation config: {path}"
    raw_text = path.read_text(encoding="utf-8")
    assert "unqualified" in raw_text.lower(), f"{filename} must explicitly label unqualified runner status"
    assert "runtime" in raw_text.lower(), f"{filename} must record runtime requirements"

    data = load_config_file(path)
    cfg = FactoryConfig(
        repo_url=data["repo_url"],
        repo_sha=data["repo_sha"],
        task_type=data.get("task_type", "B"),
        tasks=int(data.get("tasks", 2)),
        budgets=BudgetConfig.model_validate(data["budgets"]),
    )
    assert cfg.repo_url == expected_url
    assert _SHA_RE.match(cfg.repo_sha), f"repo_sha must be 40-char hex SHA in {filename}"
    assert isinstance(data.get("test_cmd"), str) and "pytest" in data["test_cmd"]
