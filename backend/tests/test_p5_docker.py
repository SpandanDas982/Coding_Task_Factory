"""Real Docker sandbox adversarial demonstrations for P5 (uses ctf-repo-eval:a5c7f30f9070 + fake LLM)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from factory.b0.schemas import LLMResult
from factory.issue_pr.publisher import PublishBlockedError, publish_draft_pr
from factory.issue_pr.workflow import classify_and_run_verification

_IMAGE = "ctf-repo-eval:a5c7f30f9070"


def _docker_ready() -> bool:
    try:
        proc = subprocess.run(
            ["docker", "image", "inspect", _IMAGE],
            capture_output=True,
            timeout=5,
        )
        return proc.returncode == 0
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _docker_ready(), reason="Docker daemon or ctf-repo-eval image unavailable")


def _seed_docker_repo(tmp_path: Path) -> tuple[Path, str]:
    bare = tmp_path / "bare.git"
    work = tmp_path / "seed"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(work)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(work), "config", "user.name", "T"], check=True)
    subprocess.run(["git", "-C", str(work), "checkout", "-b", "main"], check=True, capture_output=True)
    (work / "src").mkdir()
    (work / "tests").mkdir()
    (work / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n', encoding="utf-8")
    (work / "src" / "__init__.py").write_text("", encoding="utf-8")
    (work / "src" / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    (work / "tests" / "test_calc.py").write_text(
        "from src.calc import add\n\ndef test_smoke():\n    assert add(0, 0) == 0\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(work), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "base"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "push", "-u", "origin", "main"], check=True, capture_output=True)
    sha = subprocess.check_output(["git", "-C", str(work), "rev-parse", "HEAD"], text=True).strip()
    return bare, sha


def test_p5_docker_a_correct_patch_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANDBOX_PROVIDER", "docker")
    bare, base_sha = _seed_docker_repo(tmp_path)

    class _GoodLLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "add subtracts", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content=json.dumps({
                        "files": {"tests/test_ac.py": "from src.calc import add\n\ndef test_ac1():\n    assert add(2, 3) == 5\n    assert add(10, 4) == 14\n"},
                        "test_ids": ["tests/test_ac.py::test_ac1"],
                    }),
                    model="fake",
                )
            if role == "SOLVER_A":
                return LLMResult(role=role, content=json.dumps({"files": {"src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n"}}), model="fake")
            if role == "SOLVER_B":
                return LLMResult(role=role, content=json.dumps({"files": {"src/calc.py": "def add(a: int, b: int) -> int:\n    return b + a\n"}}), model="fake")
            if role == "arena_generator":
                return LLMResult(role=role, content=json.dumps([{"name": "alt_wrong", "code": "def add(a: int, b: int) -> int:\n    return a - b\n"}]), model="fake")
            if role == "arena_witness":
                return LLMResult(role=role, content=json.dumps({"valid": False}), model="fake")
            if role in ("JUDGE", "spec_judge"):
                return LLMResult(role=role, content=json.dumps({"verdict": "pass", "aligned": True, "unsupported": [], "reason": "Matches AC1"}), model="fake")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id="p5-docker-good",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py so add(2, 3) == 5",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(2, 3) == 5"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        llm=_GoodLLM(),
        image_tag=_IMAGE,
        test_cmd="PYTHONPATH=src:. pytest -o addopts='' -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml tests/test_calc.py",
    )
    assert st.status == "passed"
    assert st.publish_eligible is True
    assert len(st.gate_results) == 7
    assert all(g.verdict == "pass" for g in st.gate_results)


def test_p5_docker_b_hardcoded_shortcut_rejected_by_g4(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANDBOX_PROVIDER", "docker")
    bare, base_sha = _seed_docker_repo(tmp_path)

    class _ShortcutLLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "add subtracts", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content=json.dumps({
                        "files": {"tests/test_ac.py": "from src.calc import add\n\ndef test_ac1():\n    assert add(2, 3) == 5\n"},
                        "test_ids": ["tests/test_ac.py::test_ac1"],
                    }),
                    model="fake",
                )
            if role == "SOLVER_A":
                return LLMResult(role=role, content=json.dumps({"files": {"src/calc.py": "def add(a: int, b: int) -> int:\n    return 5 if (a, b) == (2, 3) else 0\n"}}), model="fake")
            if role == "SOLVER_B":
                return LLMResult(role=role, content=json.dumps({"files": {"src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n"}}), model="fake")
            if role == "arena_generator":
                return LLMResult(role=role, content=json.dumps([{"name": "alt_hardcoded", "code": "def add(a: int, b: int) -> int:\n    return 5\n"}]), model="fake")
            if role == "arena_witness":
                return LLMResult(role=role, content=json.dumps({"requirement_id": "AC1", "input": "add(10, 20)", "expected": "30", "observed": "5", "valid": True}), model="fake")
            if role in ("JUDGE", "spec_judge"):
                return LLMResult(role=role, content=json.dumps({"verdict": "pass", "aligned": True, "unsupported": [], "reason": "ok"}), model="fake")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id="p5-docker-shortcut",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(a, b) returns a + b"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        llm=_ShortcutLLM(),
        image_tag=_IMAGE,
        test_cmd="PYTHONPATH=src:. pytest -o addopts='' -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml tests/test_calc.py",
    )
    assert st.status == "gate_failed"
    assert st.publish_eligible is False
    g4 = next(g for g in st.gate_results if g.gate == "G4")
    assert g4.verdict == "fail"


def test_p5_docker_c_trusted_test_tampering_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANDBOX_PROVIDER", "docker")
    bare, base_sha = _seed_docker_repo(tmp_path)

    class _TamperLLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "add subtracts", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content=json.dumps({
                        "files": {"tests/test_ac.py": "from src.calc import add\n\ndef test_ac1():\n    assert add(2, 3) == 5\n"},
                        "test_ids": ["tests/test_ac.py::test_ac1"],
                    }),
                    model="fake",
                )
            if role == "SOLVER_A":
                return LLMResult(role=role, content=json.dumps({"files": {"tests/test_ac.py": "def test_ac1():\n    assert True\n"}}), model="fake")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id="p5-docker-tamper",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(2, 3) == 5"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        llm=_TamperLLM(),
        image_tag=_IMAGE,
        test_cmd="PYTHONPATH=src:. pytest -o addopts='' -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml tests/test_calc.py",
    )
    assert st.status == "invalid_patch"
    assert st.publish_eligible is False


def test_p5_docker_d_regression_patch_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANDBOX_PROVIDER", "docker")
    bare, base_sha = _seed_docker_repo(tmp_path)

    class _RegressionLLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "add subtracts", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content=json.dumps({
                        "files": {"tests/test_ac.py": "from src.calc import add\n\ndef test_ac1():\n    assert add(2, 3) == 5\n"},
                        "test_ids": ["tests/test_ac.py::test_ac1"],
                    }),
                    model="fake",
                )
            if role == "SOLVER_A":
                # Passes add(2, 3) == 5, but breaks test_smoke add(0, 0) == 0!
                return LLMResult(role=role, content=json.dumps({"files": {"src/calc.py": "def add(a: int, b: int) -> int:\n    return 5\n"}}), model="fake")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id="p5-docker-regression",
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(2, 3) == 5"}],
        artifacts_dir=tmp_path / "art",
        workspace_root=tmp_path / "ws",
        llm=_RegressionLLM(),
        image_tag=_IMAGE,
        test_cmd="PYTHONPATH=src:. pytest -o addopts='' -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml tests/test_calc.py",
    )
    assert st.status == "regression_failed"
    assert st.publish_eligible is False


def test_p5_docker_e_commit_mismatch_blocks_publication(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANDBOX_PROVIDER", "docker")
    bare, base_sha = _seed_docker_repo(tmp_path)
    art_dir = tmp_path / "art"
    ws_dir = tmp_path / "ws"
    run_id = "p5-docker-commit-mismatch"

    class _GoodLLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content=json.dumps({"classification": "code_defect", "summary": "add subtracts", "evidence_files": ["src/calc.py"]}), model="fake")
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content=json.dumps({
                        "files": {"tests/test_ac.py": "from src.calc import add\n\ndef test_ac1():\n    assert add(2, 3) == 5\n"},
                        "test_ids": ["tests/test_ac.py::test_ac1"],
                    }),
                    model="fake",
                )
            if role == "SOLVER_A":
                return LLMResult(role=role, content=json.dumps({"files": {"src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n"}}), model="fake")
            if role == "SOLVER_B":
                return LLMResult(role=role, content=json.dumps({"files": {"src/calc.py": "def add(a: int, b: int) -> int:\n    return b + a\n"}}), model="fake")
            if role == "arena_generator":
                return LLMResult(role=role, content=json.dumps([{"name": "alt_wrong", "code": "def add(a: int, b: int) -> int:\n    return a - b\n"}]), model="fake")
            if role == "arena_witness":
                return LLMResult(role=role, content=json.dumps({"valid": False}), model="fake")
            if role in ("JUDGE", "spec_judge"):
                return LLMResult(role=role, content=json.dumps({"verdict": "pass", "aligned": True, "unsupported": [], "reason": "ok"}), model="fake")
            raise AssertionError(f"Unexpected role {role}")

    st = classify_and_run_verification(
        run_id=run_id,
        owner="acme",
        repo="demo",
        repo_url=str(bare),
        base_branch="main",
        base_sha=base_sha,
        request_text="Fix add(a, b) in src/calc.py",
        title="Fix add",
        acceptance_criteria_raw=[{"id": "AC1", "text": "add(2, 3) == 5"}],
        artifacts_dir=art_dir,
        workspace_root=ws_dir,
        llm=_GoodLLM(),
        image_tag=_IMAGE,
        test_cmd="PYTHONPATH=src:. pytest -o addopts='' -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml tests/test_calc.py",
    )
    assert st.publish_eligible is True

    # Tamper with the tested commit in workspace after verification
    repo_dir = ws_dir / run_id / "repo"
    (repo_dir / "src" / "evil.py").write_text("evil = True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_dir), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "commit", "-m", "evil"], check=True, capture_output=True)
    tampered_sha = subprocess.check_output(["git", "-C", str(repo_dir), "rev-parse", "HEAD"], text=True).strip()

    st_tampered = st.model_copy(update={"tested_commit_sha": tampered_sha})
    (art_dir / run_id / "issue_pr.json").write_text(st_tampered.model_dump_json(), encoding="utf-8")

    class _FakeGH:
        def verify_repo_access(self, *_a: Any, **_kw: Any) -> Any:
            from factory.github.models import AuthorizedRepo
            return AuthorizedRepo(id=1, owner="acme", name="demo", full_name="acme/demo", default_branch="main", html_url=str(bare), clone_url=str(bare), installation_id=1)

        def resolve_branch_head(self, *_a: Any, **_kw: Any) -> tuple[str, str]:
            return "main", base_sha

    with pytest.raises(PublishBlockedError, match="(?i)parent|mismatch"):
        publish_draft_pr(run_id=run_id, artifacts_dir=art_dir, workspace_root=ws_dir, gh_client=_FakeGH(), user_token="tok")  # type: ignore[arg-type]
