"""Offline portability, error-path, and retry-propagation tests."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from factory.b0 import Candidate, GateResult, RepoSpec, Snapshot, TaskIdea, TaskSpec, TestSuite
from factory.b0.errors import FactoryError
from factory.b10.orchestrator import Orchestrator
from factory.issue_pr.profile import resolve_repo_profile
from factory.pipeline import _IngestorAdapter, _ProposerAdapter, _TestGenAdapter


def test_ingestor_rejects_unsupported_language_explicitly(tmp_path: Path) -> None:
    non_py = tmp_path / "js_repo"
    non_py.mkdir()
    (non_py / "package.json").write_text('{"name": "demo"}', encoding="utf-8")
    (non_py / "index.js").write_text("console.log(1);\n", encoding="utf-8")

    class FakeIngestor:
        def ingest(self, url, sha, **kwargs):
            return RepoSpec(
                name="js_repo",
                url=url,
                sha=sha,
                license="MIT",
                image_tag="python:3.13",
                image_digest="sha256:0",
                test_cmd="pytest -q",
                baseline_duration_s=0.1,
                local_path=str(non_py),
                baseline_ok=False,
            )

    adapter = _IngestorAdapter(FakeIngestor(), "python:3.13", "pytest -q", "docker")
    with pytest.raises(FactoryError, match="Unsupported repository language"):
        adapter.ingest("https://example.com/js.git", "a" * 40, workspace_root=tmp_path / "ws")


def test_ingestor_rejects_failing_baseline_explicitly(tmp_path: Path) -> None:
    py_repo = tmp_path / "py_repo"
    py_repo.mkdir()
    (py_repo / "app.py").write_text("x = 1\n", encoding="utf-8")

    class FakeIngestor:
        def ingest(self, url, sha, **kwargs):
            return RepoSpec(
                name="py_repo",
                url=url,
                sha=sha,
                license="MIT",
                image_tag="python:3.13",
                image_digest="sha256:0",
                test_cmd="pytest -q",
                baseline_duration_s=0.1,
                local_path=str(py_repo),
                baseline_ok=False,
            )

    adapter = _IngestorAdapter(FakeIngestor(), "python:3.13", "pytest -q", "docker")
    with pytest.raises(FactoryError, match="baseline test suite failed"):
        adapter.ingest("https://example.com/py.git", "a" * 40, workspace_root=tmp_path / "ws")


def test_resolve_repo_profile_rejects_non_python_and_empty_repos(tmp_path: Path) -> None:
    go_repo = tmp_path / "go_repo"
    go_repo.mkdir()
    (go_repo / "go.mod").write_text("module example.com/m\n", encoding="utf-8")
    with pytest.raises(FactoryError, match="Unsupported language/stack"):
        resolve_repo_profile(go_repo)

    empty_repo = tmp_path / "empty_repo"
    empty_repo.mkdir()
    with pytest.raises(FactoryError, match="No Python project"):
        resolve_repo_profile(empty_repo)


def test_proposer_adapter_propagates_rejected_targets(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "r1" / "tasks" / "task-001"
    run_dir.mkdir(parents=True)
    (run_dir / "task.json").write_text(
        json.dumps(
            {
                "idea": {"title": "Old failed", "target_files": ["src/bad.py"]},
                "gate_results": [{"gate": "G1", "verdict": "fail"}],
            }
        ),
        encoding="utf-8",
    )
    captured: dict = {}

    class FakeProposer:
        def propose(self, candidates, task_type, count, existing_titles=None, rejected_targets=None):
            captured["rejected_targets"] = set(rejected_targets or set())
            return []

    adapter = _ProposerAdapter(FakeProposer(), task_type="B", artifacts_dir=tmp_path / "runs")
    adapter.propose(
        RepoSpec(
            name="r",
            url="u",
            sha="s",
            license="MIT",
            image_tag="python:3.13",
            image_digest="sha256:0",
            test_cmd="pytest -q",
            baseline_duration_s=0.1,
            baseline_ok=True,
        ),
        [],
        1,
        rejected_targets={"src/extra.py"},
    )
    assert captured["rejected_targets"] == {"src/bad.py", "src/extra.py"}


def test_test_gen_adapter_forwards_retry_feedback() -> None:
    captured: dict = {}

    class FakeTestGen:
        def generate(self, idea, spec, snapshot, feedback=None):
            captured["feedback"] = feedback
            return TestSuite(files={"tests/t.py": "def test_x(): pass\n"}, test_ids=["tests.t::test_x"], requirement_map={"R1": ["tests.t::test_x"]})

    adapter = _TestGenAdapter(FakeTestGen())  # type: ignore[arg-type]
    adapter.generate(
        TaskIdea(task_type="B", title="t", rationale="r", target_files=["src/a.py"]),
        SimpleNamespace(),
        SimpleNamespace(),
        feedback="SyntaxError on line 4",
    )
    assert "Retry diagnostic: SyntaxError on line 4" in captured["feedback"]
