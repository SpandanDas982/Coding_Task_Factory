"""Focused regression tests for the GitHub Issue-to-PR workflow (test-first)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from factory.b0.schemas import GateResult, Patch, SandboxResult
from factory.storage.store import FileStore


def _init_local_bare_and_seed_repo(tmp_path: Path) -> tuple[Path, str, str]:
    """Create a local bare git repo with a minimal Python project and pytest suite."""
    bare_dir = tmp_path / "remote.git"
    work_dir = tmp_path / "seed"
    subprocess.run(["git", "init", "--bare", str(bare_dir)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare_dir), str(work_dir)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work_dir), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(work_dir), "config", "user.name", "Test User"], check=True)
    subprocess.run(["git", "-C", str(work_dir), "checkout", "-b", "main"], check=True, capture_output=True)

    (work_dir / "pyproject.toml").write_text('[project]\nname = "sample"\nversion = "0.1.0"\n', encoding="utf-8")
    (work_dir / "src" / "sample").mkdir(parents=True)
    (work_dir / "src" / "sample" / "__init__.py").write_text("", encoding="utf-8")
    (work_dir / "src" / "sample" / "math_ops.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n",
        encoding="utf-8",
    )
    (work_dir / "tests").mkdir()
    (work_dir / "tests" / "test_math.py").write_text(
        "from sample.math_ops import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )

    subprocess.run(["git", "-C", str(work_dir), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work_dir), "commit", "-m", "initial"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work_dir), "push", "-u", "origin", "main"], check=True, capture_output=True)
    sha = subprocess.check_output(["git", "-C", str(work_dir), "rev-parse", "HEAD"], text=True).strip()
    return bare_dir, "main", sha


def test_missing_authorization_blocks_github_and_issue_pr_endpoints(tmp_path: Path) -> None:
    from factory.api.app import create_app

    app = create_app(store=FileStore(tmp_path / "artifacts"))
    client = TestClient(app)

    assert client.get("/github/repos").status_code == 401
    assert client.post("/github/repos/select", json={"owner": "acme", "repo": "demo"}).status_code == 401
    assert client.post(
        "/issue-pr/criteria",
        json={"owner": "acme", "repo": "demo", "base_branch": "main", "base_sha": "a" * 40, "request_text": "Fix bug"},
    ).status_code == 401
    assert client.post(
        "/issue-pr/runs",
        json={
            "owner": "acme",
            "repo": "demo",
            "base_branch": "main",
            "base_sha": "a" * 40,
            "request_text": "Fix bug",
            "acceptance_criteria": [{"id": "AC1", "text": "Must fix bug"}],
        },
    ).status_code == 401
    assert client.post("/issue-pr/runs/run-1/publish").status_code == 401


def test_access_revoked_before_publish_returns_403(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from factory.api.app import create_app
    from factory.github.models import AuthorizedRepo, GitHubUser
    from factory.issue_pr.models import AcceptanceCriterion, IssuePRRunState, TestRunEvidence

    bare_dir, branch, base_sha = _init_local_bare_and_seed_repo(tmp_path)
    store = FileStore(tmp_path / "artifacts")
    app = create_app(store=store)
    gh_store = app.state.github_sessions
    gh_client = app.state.github_client

    session_id = gh_store.create_session(
        user=GitHubUser(id=1, login="judge", avatar_url=""),
        user_token="ghu_secret_token_123",
    )

    revoked = {"value": False}

    def _fake_verify(user_token: str, owner: str, repo: str, installation_id: int | None = None) -> AuthorizedRepo:
        if revoked["value"]:
            raise PermissionError("Repository access revoked for user or installation")
        return AuthorizedRepo(
            id=10,
            owner=owner,
            name=repo,
            full_name=f"{owner}/{repo}",
            default_branch=branch,
            html_url=f"https://github.com/{owner}/{repo}",
            clone_url=str(bare_dir),
            private=False,
            installation_id=99,
            can_push=True,
        )

    monkeypatch.setattr(gh_client, "verify_repo_access", _fake_verify)

    # Seed a passing, publish-eligible run
    run_id = "issue-pr-revoked"
    run_dir = store._run_dir(run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    ev = TestRunEvidence(
        name="suite",
        command="pytest",
        expected="pass",
        actual="pass",
        exit_code=0,
        passed=1,
        duration_s=0.1,
    )
    run_state = IssuePRRunState(
        run_id=run_id,
        status="passed",
        publish_eligible=True,
        owner="acme",
        repo="demo",
        repo_url=f"https://github.com/acme/demo",
        base_branch=branch,
        base_sha=base_sha,
        tested_commit_sha="b" * 40,
        installation_id=99,
        request_text="Fix add",
        title="Fix add",
        acceptance_criteria=[AcceptanceCriterion(id="AC1", text="add works")],
        test_cmd="pytest",
        before_suite=ev,
        before_acceptance=ev.model_copy(update={"expected": "fail", "actual": "fail", "exit_code": 1, "passed": 0, "failed": 1}),
        after_acceptance=ev,
        after_suite=ev,
        gate_results=[GateResult(gate="G1", verdict="pass")],
        diff_text="--- a/x.py\n+++ b/x.py\n",
    )
    (run_dir / "issue_pr.json").write_text(run_state.model_dump_json(indent=2), encoding="utf-8")

    revoked["value"] = True
    client = TestClient(app)
    client.cookies.set("ctf_gh_session", session_id)
    resp = client.post(f"/issue-pr/runs/{run_id}/publish")
    assert resp.status_code == 403
    assert "revoked" in resp.json()["detail"].lower()


@pytest.mark.parametrize(
    "scenario,expected_status",
    [
        ("setup_failed", "setup_failed"),
        ("timed_out", "timed_out"),
        ("missing_results", "missing_results"),
        ("original_did_not_fail", "original_did_not_fail"),
        ("patch_failed", "patch_failed"),
        ("regression_failed", "regression_failed"),
        ("gate_failed", "gate_failed"),
    ],
)
def test_failed_tests_and_blocking_outcomes_prevent_publication(
    tmp_path: Path, scenario: str, expected_status: str
) -> None:
    from factory.issue_pr.workflow import classify_and_run_verification

    bare_dir, branch, base_sha = _init_local_bare_and_seed_repo(tmp_path)

    class _FakeSandbox:
        def __init__(self) -> None:
            self.calls = 0

        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            self.calls += 1
            if scenario == "setup_failed" and self.calls == 1:
                return SandboxResult(exit_code=-1, infra_error="Missing pytest", termination_status="infra_error")
            if scenario == "timed_out" and self.calls == 1:
                return SandboxResult(exit_code=124, timed_out=True, termination_status="timed_out")
            if scenario == "missing_results" and self.calls == 1:
                return SandboxResult(exit_code=0, tests={}, actual_test_ids=[], termination_status="completed")
            # Call 1: before_suite (existing tests on original) -> pass
            if self.calls == 1:
                return SandboxResult(exit_code=0, tests={"tests.test_math::test_add": "passed"}, actual_test_ids=["tests.test_math::test_add"])
            # Call 2: before_acceptance (acceptance tests on original)
            if self.calls == 2:
                if scenario == "original_did_not_fail":
                    return SandboxResult(exit_code=0, tests={"tests.test_ac::test_ac1": "passed"}, actual_test_ids=["tests.test_ac::test_ac1"])
                return SandboxResult(exit_code=1, tests={"tests.test_ac::test_ac1": "failed"}, actual_test_ids=["tests.test_ac::test_ac1"])
            # Call 3: after_acceptance (acceptance tests on patch)
            if self.calls == 3:
                if scenario == "patch_failed":
                    return SandboxResult(exit_code=1, tests={"tests.test_ac::test_ac1": "failed"}, actual_test_ids=["tests.test_ac::test_ac1"])
                return SandboxResult(exit_code=0, tests={"tests.test_ac::test_ac1": "passed"}, actual_test_ids=["tests.test_ac::test_ac1"])
            # Call 4: after_suite (existing tests on patch)
            if self.calls == 4:
                if scenario == "regression_failed":
                    return SandboxResult(exit_code=1, tests={"tests.test_math::test_add": "failed"}, actual_test_ids=["tests.test_math::test_add"])
                return SandboxResult(exit_code=0, tests={"tests.test_math::test_add": "passed"}, actual_test_ids=["tests.test_math::test_add"])
            return SandboxResult(exit_code=0, tests={"tests.test_ac::test_ac1": "passed"}, actual_test_ids=["tests.test_ac::test_ac1"])

    gate_override = None
    if scenario == "gate_failed":
        gate_override = [GateResult(gate="G1", verdict="pass"), GateResult(gate="G4", verdict="fail", reason_code="G4_SHORTCUT_SURVIVED")]

    state = classify_and_run_verification(
        run_id=f"run-{scenario}",
        owner="acme",
        repo="demo",
        repo_url=str(bare_dir),
        base_branch=branch,
        base_sha=base_sha,
        request_text="Support subtracting numbers",
        title="Add subtract",
        acceptance_criteria_raw=[{"id": "AC1", "text": "subtract(5, 2) == 3"}],
        artifacts_dir=tmp_path / "artifacts",
        workspace_root=tmp_path / "ws",
        sandbox=_FakeSandbox(),
        patch_files={"src/sample/math_ops.py": "def add(a: int, b: int) -> int:\n    return a + b\n\ndef subtract(a: int, b: int) -> int:\n    return a - b\n"},
        acceptance_tests={"tests/test_ac.py": "from sample.math_ops import subtract\n\ndef test_ac1():\n    assert subtract(5, 2) == 3\n"},
        gate_results_override=gate_override,
    )

    assert state.status == expected_status
    assert state.publish_eligible is False


def test_stale_base_blocks_publish_and_requires_fresh_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from factory.api.app import create_app
    from factory.github.models import AuthorizedRepo, GitHubUser
    from factory.issue_pr.models import AcceptanceCriterion, IssuePRRunState, TestRunEvidence

    bare_dir, branch, base_sha = _init_local_bare_and_seed_repo(tmp_path)
    store = FileStore(tmp_path / "artifacts")
    app = create_app(store=store)
    app.state.issue_pr_manager._workspace_root = tmp_path / "ws"
    session_id = app.state.github_sessions.create_session(
        user=GitHubUser(id=1, login="judge", avatar_url=""),
        user_token="ghu_secret_token_123",
    )

    monkeypatch.setattr(
        app.state.github_client,
        "verify_repo_access",
        lambda *_a, **_kw: AuthorizedRepo(
            id=10, owner="acme", name="demo", full_name="acme/demo", default_branch=branch,
            html_url="https://github.com/acme/demo", clone_url=str(bare_dir), private=False, installation_id=99, can_push=True,
        ),
    )
    # Remote moved to a different SHA!
    monkeypatch.setattr(
        app.state.github_client,
        "resolve_branch_head",
        lambda *_a, **_kw: (branch, "f" * 40),
    )

    run_id = "issue-pr-stale"
    run_dir = store._run_dir(run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    ev = TestRunEvidence(name="suite", command="pytest", expected="pass", actual="pass", exit_code=0, passed=1, duration_s=0.1)
    run_state = IssuePRRunState(
        run_id=run_id,
        status="passed",
        publish_eligible=True,
        owner="acme",
        repo="demo",
        repo_url="https://github.com/acme/demo",
        base_branch=branch,
        base_sha=base_sha,
        tested_commit_sha="b" * 40,
        installation_id=99,
        request_text="Fix add",
        title="Fix add",
        acceptance_criteria=[AcceptanceCriterion(id="AC1", text="add works")],
        test_cmd="pytest",
        before_suite=ev,
        before_acceptance=ev.model_copy(update={"expected": "fail", "actual": "fail", "exit_code": 1, "passed": 0, "failed": 1}),
        after_acceptance=ev,
        after_suite=ev,
        gate_results=[GateResult(gate="G1", verdict="pass")],
        diff_text="--- a/x.py\n+++ b/x.py\n",
    )
    (run_dir / "issue_pr.json").write_text(run_state.model_dump_json(indent=2), encoding="utf-8")

    client = TestClient(app)
    client.cookies.set("ctf_gh_session", session_id)
    resp = client.post(f"/issue-pr/runs/{run_id}/publish")
    assert resp.status_code == 409
    assert "stale" in resp.json()["detail"].lower() or "moved" in resp.json()["detail"].lower()


def test_double_submission_and_push_success_pr_failure_recovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from factory.api.app import create_app
    from factory.github.models import AuthorizedRepo, DraftPRResult, GitHubUser
    from factory.issue_pr.workflow import classify_and_run_verification

    bare_dir, branch, base_sha = _init_local_bare_and_seed_repo(tmp_path)
    store = FileStore(tmp_path / "artifacts")
    app = create_app(store=store)
    app.state.issue_pr_manager._workspace_root = tmp_path / "ws"
    session_id = app.state.github_sessions.create_session(
        user=GitHubUser(id=1, login="judge", avatar_url=""),
        user_token="ghu_secret_token_123",
    )

    class _PassingSandbox:
        def __init__(self) -> None:
            self.calls = 0

        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            self.calls += 1
            if "test_ac.py" in cmd:
                code = overlay.files.get("src/sample/math_ops.py", "")
                if "def subtract" in code and "a - b" in code:
                    return SandboxResult(exit_code=0, tests={"tests.test_ac::test_ac1": "passed"}, actual_test_ids=["tests.test_ac::test_ac1"])
                return SandboxResult(exit_code=1, tests={"tests.test_ac::test_ac1": "failed"}, actual_test_ids=["tests.test_ac::test_ac1"])
            return SandboxResult(exit_code=0, tests={"tests.test_math::test_add": "passed"}, actual_test_ids=["tests.test_math::test_add"])

    class _GateLLM:
        def complete(self, role: str, *_a: Any, **_kw: Any) -> Any:
            from factory.b0.schemas import LLMResult
            if role == "WRITER":
                return LLMResult(role=role, content='{"classification": "code_defect", "summary": "missing subtract"}', model="fake")
            if role == "SOLVER_B":
                return LLMResult(role=role, content='{"files": {"src/sample/math_ops.py": "def add(a: int, b: int) -> int:\\n    return a + b\\n\\ndef subtract(a: int, b: int) -> int:\\n    return a - b\\n"}}', model="fake")
            if role == "arena_generator":
                return LLMResult(role=role, content='[{"name": "alt_wrong", "code": "def subtract(a, b):\\n    return 0\\n"}]', model="fake")
            if role == "arena_witness":
                return LLMResult(role=role, content='{"valid": false}', model="fake")
            if role in ("JUDGE", "spec_judge"):
                return LLMResult(role=role, content='{"verdict": "pass", "aligned": true, "unsupported": []}', model="fake")
            raise AssertionError(f"Unexpected role {role}")

    run_id = "issue-pr-recover"
    state = classify_and_run_verification(
        run_id=run_id,
        owner="acme",
        repo="demo",
        repo_url=str(bare_dir),
        base_branch=branch,
        base_sha=base_sha,
        request_text="Add subtract",
        title="Add subtract",
        acceptance_criteria_raw=[{"id": "AC1", "text": "subtract(5, 2) == 3"}],
        artifacts_dir=store.root,
        workspace_root=tmp_path / "ws",
        sandbox=_PassingSandbox(),
        llm=_GateLLM(),
        patch_files={"src/sample/math_ops.py": "def add(a: int, b: int) -> int:\n    return a + b\n\ndef subtract(a: int, b: int) -> int:\n    return a - b\n"},
        acceptance_tests={"tests/test_ac.py": "from sample.math_ops import subtract\n\ndef test_ac1():\n    assert subtract(5, 2) == 3\n"},
    )
    assert state.publish_eligible is True
    assert state.tested_commit_sha is not None

    monkeypatch.setattr(
        app.state.github_client,
        "verify_repo_access",
        lambda *_a, **_kw: AuthorizedRepo(
            id=10, owner="acme", name="demo", full_name="acme/demo", default_branch=branch,
            html_url="https://github.com/acme/demo", clone_url=str(bare_dir), private=False, installation_id=99, can_push=True,
        ),
    )
    monkeypatch.setattr(app.state.github_client, "resolve_branch_head", lambda *_a, **_kw: (branch, base_sha))
    monkeypatch.setattr(app.state.github_client, "get_installation_token", lambda *_a, **_kw: "ghs_install_secret_456")

    pr_calls = {"count": 0}
    push_calls = {"count": 0}
    from factory.github import git_ops

    orig_push = git_ops.push_branch_commit

    def _counting_push(*args: Any, **kwargs: Any) -> str:
        push_calls["count"] += 1
        return orig_push(*args, **kwargs)

    monkeypatch.setattr(git_ops, "push_branch_commit", _counting_push)

    def _flaky_create_pr(*args: Any, **kwargs: Any) -> DraftPRResult:
        pr_calls["count"] += 1
        if pr_calls["count"] == 1:
            raise RuntimeError("GitHub API 502 Bad Gateway")
        assert kwargs.get("draft", True) is True
        return DraftPRResult(
            number=42,
            url="https://github.com/acme/demo/pull/42",
            head_branch=kwargs["head_branch"],
            head_sha=state.tested_commit_sha or "",
            base_branch=branch,
            draft=True,
        )

    monkeypatch.setattr(app.state.github_client, "create_or_get_draft_pr", _flaky_create_pr)

    client = TestClient(app)
    client.cookies.set("ctf_gh_session", session_id)

    # First publish: push succeeds, PR creation fails
    r1 = client.post(f"/issue-pr/runs/{run_id}/publish")
    assert r1.status_code == 502
    assert "draft PR creation failed" in r1.json()["detail"]
    assert push_calls["count"] == 1

    # Second publish: reuses pushed branch (no second push!) and creates draft PR
    r2 = client.post(f"/issue-pr/runs/{run_id}/publish")
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["number"] == 42
    assert body2["url"] == "https://github.com/acme/demo/pull/42"
    assert body2["draft"] is True
    assert push_calls["count"] == 1

    # Third publish (double-click): deduplicates without calling PR API again
    r3 = client.post(f"/issue-pr/runs/{run_id}/publish")
    assert r3.status_code == 200
    assert r3.json()["deduplicated"] is True
    assert pr_calls["count"] == 2

    # Check EVIDENCE.md exists and redacts tokens
    ev_resp = client.get(f"/issue-pr/runs/{run_id}/evidence.md")
    assert ev_resp.status_code == 200
    assert "ghu_secret_token_123" not in ev_resp.text
    assert "ghs_install_secret_456" not in ev_resp.text
    assert state.tested_commit_sha in ev_resp.text


def test_repo_select_and_double_run_submission_idempotency(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from factory.api.app import create_app
    from factory.github.models import AuthorizedRepo, GitHubUser

    bare_dir, branch, base_sha = _init_local_bare_and_seed_repo(tmp_path)
    store = FileStore(tmp_path / "artifacts")
    app = create_app(store=store)
    session_id = app.state.github_sessions.create_session(
        user=GitHubUser(id=2, login="judge2", avatar_url=""),
        user_token="ghu_secret_token_xyz",
    )

    monkeypatch.setattr(
        app.state.github_client,
        "verify_repo_access",
        lambda *_a, **_kw: AuthorizedRepo(
            id=11, owner="acme", name="demo", full_name="acme/demo", default_branch=branch,
            html_url="https://github.com/acme/demo", clone_url=str(bare_dir), private=False, installation_id=77, can_push=True,
        ),
    )
    monkeypatch.setattr(app.state.github_client, "resolve_branch_head", lambda *_a, **_kw: (branch, base_sha))
    monkeypatch.setattr(app.state.github_client, "get_installation_token", lambda *_a, **_kw: "ghs_inst_xyz")
    monkeypatch.setattr(app.state.issue_pr_manager, "_run_worker", lambda *_a, **_kw: None)

    client = TestClient(app)
    client.cookies.set("ctf_gh_session", session_id)

    sel = client.post("/github/repos/select", json={"owner": "acme", "repo": "demo", "installation_id": 77})
    assert sel.status_code == 200
    assert sel.json()["base_branch"] == branch
    assert sel.json()["base_sha"] == base_sha

    payload = {
        "owner": "acme",
        "repo": "demo",
        "base_branch": branch,
        "base_sha": base_sha,
        "installation_id": 77,
        "request_text": "Fix edge case",
        "acceptance_criteria": [{"id": "AC1", "text": "Handles zero"}],
        "idempotency_key": "idem-123",
    }
    first = client.post("/issue-pr/runs", json=payload)
    assert first.status_code == 202
    assert first.json()["deduplicated"] is False
    run_id = first.json()["run"]["run_id"]

    second = client.post("/issue-pr/runs", json=payload)
    assert second.status_code == 200
    assert second.json()["deduplicated"] is True
    assert second.json()["run"]["run_id"] == run_id


def test_oauth_callback_allowlist_and_invalid_state_rejection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from urllib.parse import parse_qs, urlparse
    from factory.api.app import create_app
    from factory.github.client import GitHubAppConfig

    monkeypatch.delenv("GITHUB_OAUTH_REDIRECT_URI", raising=False)
    app = create_app(store=FileStore(tmp_path / "artifacts"))
    app.state.github_client._config = GitHubAppConfig(
        app_id="123",
        client_id="Iv_test_client",
        client_secret="sec",
        private_key_pem="-----BEGIN RSA PRIVATE KEY-----\nMIIE\n-----END RSA PRIVATE KEY-----",
    )
    client = TestClient(app, follow_redirects=False)

    # Arbitrary Origin / Referer cannot change the callback URL
    resp = client.get(
        "/github/login",
        headers={
            "Origin": "https://evil.example",
            "Referer": "https://attacker.example/steal",
        },
    )
    assert resp.status_code == 302
    loc = resp.headers["location"]
    qs = parse_qs(urlparse(loc).query)
    assert qs["redirect_uri"] == ["http://127.0.0.1:5173/api/github/callback"]

    # Invalid / missing OAuth state is rejected without setting a session cookie
    cb_bad = client.get("/github/callback?code=abc&state=forged_state")
    assert cb_bad.status_code == 302
    assert cb_bad.headers["location"] == "/dashboard/issue-pr?gh_error=invalid_oauth_state"
    assert "ctf_gh_session" not in cb_bad.cookies


def test_github_repos_pagination_diagnostics_and_reload_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx
    from factory.api.app import create_app
    from factory.github.client import GitHubAppClient, GitHubAppConfig

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/login/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "ghu_live_secret_tok"})
        if url.endswith("/user"):
            return httpx.Response(200, json={"id": 7, "login": "demo-judge", "avatar_url": ""})
        if "/user/installations?" in url or url.endswith("/user/installations"):
            page = int(request.url.params.get("page", "1"))
            if page == 1:
                return httpx.Response(200, json={"installations": [{"id": 101}, {"id": 102}]})
            return httpx.Response(200, json={"installations": []})
        if "/user/installations/101/repositories" in url:
            page = int(request.url.params.get("page", "1"))
            if page == 1:
                # 100 items on page 1 to trigger page 2 fetch, plus 1 read-only repo
                items = [
                    {
                        "id": 1000 + i,
                        "owner": {"login": "judge"},
                        "name": f"repo-{i:03d}",
                        "full_name": f"judge/repo-{i:03d}",
                        "default_branch": "main",
                        "html_url": f"https://github.com/judge/repo-{i:03d}",
                        "clone_url": f"https://github.com/judge/repo-{i:03d}.git",
                        "private": False,
                        "permissions": {"pull": True, "push": i != 0},
                    }
                    for i in range(100)
                ]
                return httpx.Response(200, json={"repositories": items})
            return httpx.Response(
                200,
                json={
                    "repositories": [
                        {
                            "id": 2001,
                            "owner": {"login": "judge"},
                            "name": "repo-page2",
                            "full_name": "judge/repo-page2",
                            "default_branch": "main",
                            "html_url": "https://github.com/judge/repo-page2",
                            "clone_url": "https://github.com/judge/repo-page2.git",
                            "private": False,
                            "permissions": {"pull": True, "push": True},
                        }
                    ]
                },
            )
        if "/user/installations/102/repositories" in url:
            return httpx.Response(200, json={"repositories": []})
        return httpx.Response(404)

    app = create_app(store=FileStore(tmp_path / "artifacts"))
    app.state.github_client = GitHubAppClient(
        config=GitHubAppConfig(
            app_id="123",
            client_id="Iv_test",
            client_secret="sec",
            private_key_pem="-----BEGIN RSA PRIVATE KEY-----\nMIIE\n-----END RSA PRIVATE KEY-----",
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(_handler)),
    )

    client = TestClient(app, follow_redirects=False)
    # 1. Start OAuth login -> get state
    login_resp = client.get("/github/login")
    assert login_resp.status_code == 302
    from urllib.parse import parse_qs, urlparse
    state = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]

    # 2. Callback sets HttpOnly cookie
    cb_resp = client.get(f"/github/callback?code=good_code&state={state}")
    assert cb_resp.status_code == 302
    assert cb_resp.headers["location"] == "/dashboard/issue-pr"
    assert "ctf_gh_session" in cb_resp.cookies

    # 3. Initial load + hard reload with cookie both work and paginate all 101 repos (100 eligible, 1 read-only filtered)
    for _ in range(2):
        sess_resp = client.get("/github/session")
        assert sess_resp.status_code == 200
        assert sess_resp.json()["authenticated"] is True
        assert sess_resp.json()["user"]["login"] == "demo-judge"

        repos_resp = client.get("/github/repos")
        assert repos_resp.status_code == 200
        body = repos_resp.json()
        assert body["installation_count"] == 2
        assert body["total_repo_count"] == 101
        assert body["eligible_count"] == 100
        assert body["filtered_read_only_count"] == 1
        assert any(r["full_name"] == "judge/repo-page2" for r in body["repos"])
        assert not any(r["full_name"] == "judge/repo-000" for r in body["repos"])


def test_github_repos_zero_installations_diagnostic(tmp_path: Path) -> None:
    import httpx
    from factory.api.app import create_app
    from factory.github.client import GitHubAppClient, GitHubAppConfig
    from factory.github.models import GitHubUser

    def _empty_handler(request: httpx.Request) -> httpx.Response:
        if "/user/installations" in str(request.url):
            return httpx.Response(200, json={"installations": []})
        return httpx.Response(404)

    app = create_app(store=FileStore(tmp_path / "artifacts"))
    app.state.github_client = GitHubAppClient(
        config=GitHubAppConfig(app_id="123", client_id="Iv_test", client_secret="sec", private_key_pem="key"),
        http_client=httpx.Client(transport=httpx.MockTransport(_empty_handler)),
    )
    sid = app.state.github_sessions.create_session(GitHubUser(id=1, login="judge", avatar_url=""), "ghu_tok")
    client = TestClient(app)
    client.cookies.set("ctf_gh_session", sid)

    resp = client.get("/github/repos")
    assert resp.status_code == 200
    body = resp.json()
    assert body["installation_count"] == 0
    assert body["eligible_count"] == 0
    assert "installation" in body["diagnostic"].lower()


def test_workflow_populates_base_files_and_detects_backend_subdir_profile(tmp_path: Path) -> None:
    from factory.issue_pr.profile import resolve_repo_profile
    from factory.issue_pr.workflow import classify_and_run_verification

    bare_dir = tmp_path / "mono.git"
    work_dir = tmp_path / "seed_mono"
    subprocess.run(["git", "init", "--bare", str(bare_dir)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare_dir), str(work_dir)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work_dir), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(work_dir), "config", "user.name", "Test User"], check=True)
    subprocess.run(["git", "-C", str(work_dir), "checkout", "-b", "main"], check=True, capture_output=True)

    (work_dir / "backend" / "src" / "app").mkdir(parents=True)
    (work_dir / "backend" / "pyproject.toml").write_text(
        '[project]\nname = "mono-be"\nversion = "0.1.0"\nrequires-python = ">=3.13"\ndependencies = ["pytest>=8.0"]\n',
        encoding="utf-8",
    )
    (work_dir / "backend" / "src" / "app" / "__init__.py").write_text("", encoding="utf-8")
    (work_dir / "backend" / "src" / "app" / "calc.py").write_text("def val() -> int:\n    return 1\n", encoding="utf-8")
    (work_dir / "backend" / "tests").mkdir(parents=True)
    (work_dir / "backend" / "tests" / "test_calc.py").write_text(
        "from app.calc import val\n\ndef test_val():\n    assert val() == 1\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(work_dir), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work_dir), "commit", "-m", "mono init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work_dir), "push", "-u", "origin", "main"], check=True, capture_output=True)
    sha = subprocess.check_output(["git", "-C", str(work_dir), "rev-parse", "HEAD"], text=True).strip()

    profile = resolve_repo_profile(work_dir)
    assert profile.project_subdir == "backend"
    assert profile.requires_python == "3.13"
    assert profile.test_cmd.startswith("cd backend && ")

    seen_trusted_keys: list[set[str]] = []

    class _CapturingSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            seen_trusted_keys.append(set(trusted_tests.files.keys()) if trusted_tests else set())
            return SandboxResult(exit_code=5, tests={}, actual_test_ids=[], stdout_tail="no tests ran")

    state = classify_and_run_verification(
        run_id="run-mono-capture",
        owner="acme",
        repo="mono",
        repo_url=str(bare_dir),
        base_branch="main",
        base_sha=sha,
        request_text="Fix val",
        title="Fix val",
        acceptance_criteria_raw=[{"id": "AC1", "text": "val returns 2"}],
        artifacts_dir=tmp_path / "artifacts",
        workspace_root=tmp_path / "ws",
        sandbox=_CapturingSandbox(),
    )
    assert state.status == "missing_results"
    assert seen_trusted_keys and "backend/src/app/calc.py" in seen_trusted_keys[0]
    assert "backend/tests/test_calc.py" in seen_trusted_keys[0]
    md = Path(state.evidence_md_path or "").read_text(encoding="utf-8")
    assert "Exit" in md and "no tests ran" in md


def test_read_endpoints_authz_and_idempotency_conflict(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from factory.api.app import create_app
    from factory.github.models import AuthorizedRepo, GitHubUser
    from factory.issue_pr.models import AcceptanceCriterion, IssuePRRunState

    store = FileStore(tmp_path / "artifacts")
    app = create_app(store=store)
    sid_a = app.state.github_sessions.create_session(GitHubUser(id=1, login="alice", avatar_url=""), "ghu_a")
    sid_b = app.state.github_sessions.create_session(GitHubUser(id=2, login="bob", avatar_url=""), "ghu_b")

    run_id = "issue-private-run"
    run_dir = store._run_dir(run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    st = IssuePRRunState(
        run_id=run_id,
        status="passed",
        publish_eligible=True,
        owner="alice",
        repo="secret-repo",
        repo_url="https://github.com/alice/secret-repo",
        clone_url="https://github.com/alice/secret-repo.git",
        base_branch="main",
        base_sha="a" * 40,
        tested_commit_sha="b" * 40,
        installation_id=10,
        request_text="Fix secret bug",
        title="Fix secret bug",
        acceptance_criteria=[AcceptanceCriterion(id="AC1", text="Works")],
        diff_text="--- a/x.py\n+++ b/x.py\n",
        evidence_md_path="/secret/path/EVIDENCE.md",
        idempotency_key="shared-idem-key",
    )
    (run_dir / "issue_pr.json").write_text(st.model_dump_json(), encoding="utf-8")
    (run_dir / "EVIDENCE.md").write_text("# Evidence\n", encoding="utf-8")

    def _verify(token: str, owner: str, repo: str, installation_id: int | None = None) -> AuthorizedRepo:
        if token == "ghu_a" and owner == "alice":
            return AuthorizedRepo(
                id=1, owner=owner, name=repo, full_name=f"{owner}/{repo}", default_branch="main",
                html_url=f"https://github.com/{owner}/{repo}", clone_url=f"https://github.com/{owner}/{repo}.git",
                installation_id=10, can_push=True,
            )
        if token == "ghu_b" and owner == "bob":
            return AuthorizedRepo(
                id=2, owner=owner, name=repo, full_name=f"{owner}/{repo}", default_branch="main",
                html_url=f"https://github.com/{owner}/{repo}", clone_url=f"https://github.com/{owner}/{repo}.git",
                installation_id=20, can_push=True,
            )
        raise PermissionError("Unauthorized repository")

    monkeypatch.setattr(app.state.github_client, "verify_repo_access", _verify)
    monkeypatch.setattr(app.state.github_client, "get_installation_token", lambda *_a, **_kw: "ghs_tok")
    client = TestClient(app)

    # Unauthenticated read blocked
    assert client.get(f"/issue-pr/runs/{run_id}").status_code == 401
    assert client.get(f"/issue-pr/runs/{run_id}/evidence.md").status_code == 401

    # Bob cannot read Alice's run or reuse Alice's idempotency key
    client.cookies.set("ctf_gh_session", sid_b)
    assert client.get(f"/issue-pr/runs/{run_id}").status_code == 403
    assert client.get(f"/issue-pr/runs/{run_id}/evidence.md").status_code == 403
    conflict = client.post(
        "/issue-pr/runs",
        json={
            "owner": "bob",
            "repo": "other",
            "base_branch": "main",
            "base_sha": "c" * 40,
            "request_text": "Other",
            "acceptance_criteria": [{"id": "AC1", "text": "Other"}],
            "idempotency_key": "shared-idem-key",
        },
    )
    assert conflict.status_code == 409

    # Alice can read and internal paths are stripped
    client.cookies.set("ctf_gh_session", sid_a)
    ok = client.get(f"/issue-pr/runs/{run_id}")
    assert ok.status_code == 200
    assert ok.json()["evidence_md_path"] is None
    assert ok.json()["clone_url"] == ""
    assert client.get(f"/issue-pr/runs/{run_id}/evidence.md").status_code == 200


def test_oauth_state_binds_redirect_uri_across_localhost(tmp_path: Path) -> None:
    import httpx
    from urllib.parse import parse_qs, urlparse
    from factory.api.app import create_app
    from factory.github.client import GitHubAppClient, GitHubAppConfig

    seen_redirect_uris: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/login/oauth/access_token"):
            body = parse_qs(request.content.decode("utf-8"))
            seen_redirect_uris.append(body["redirect_uri"][0])
            return httpx.Response(200, json={"access_token": "ghu_tok"})
        if url.endswith("/user"):
            return httpx.Response(200, json={"id": 9, "login": "loc", "avatar_url": ""})
        return httpx.Response(404)

    app = create_app(store=FileStore(tmp_path / "artifacts"))
    app.state.github_client = GitHubAppClient(
        config=GitHubAppConfig(app_id="1", client_id="Iv", client_secret="sec", private_key_pem="key"),
        http_client=httpx.Client(transport=httpx.MockTransport(_handler)),
    )
    client = TestClient(app, follow_redirects=False)
    login_resp = client.get("/github/login", headers={"Origin": "http://localhost:5173"})
    state = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]

    # Callback arrives with Referer: https://github.com/ (no Origin)
    cb_resp = client.get(f"/github/callback?code=good&state={state}", headers={"Referer": "https://github.com/"})
    assert cb_resp.status_code == 302
    assert seen_redirect_uris == ["http://localhost:5173/api/github/callback"]


def test_live_llm_criteria_patch_and_gate_pipeline_wiring(tmp_path: Path) -> None:
    from factory.b0.schemas import LLMResult
    from factory.issue_pr.workflow import classify_and_run_verification, derive_acceptance_criteria

    bare_dir, branch, base_sha = _init_local_bare_and_seed_repo(tmp_path)

    class _FakeLLM:
        def complete(self, role: str, messages: list[dict[str, str]], schema: Any = None, **kwargs: Any) -> LLMResult:
            if role == "WRITER":
                return LLMResult(
                    role=role,
                    model="fake",
                    content='{"title": "Add subtract", "criteria": [{"id": "AC1", "text": "subtract(5, 2) == 3"}]}',
                )
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    model="fake",
                    content='{"files": {"tests/test_ac.py": "from sample.math_ops import subtract\\n\\ndef test_ac1():\\n    assert subtract(5, 2) == 3\\n"}, "test_ids": ["tests/test_ac.py::test_ac1"]}',
                )
            if role in ("SOLVER_A", "SOLVER_B"):
                return LLMResult(
                    role=role,
                    model="fake",
                    content='{"files": {"src/sample/math_ops.py": "def add(a: int, b: int) -> int:\\n    return a + b\\n\\ndef subtract(a: int, b: int) -> int:\\n    return a - b\\n"}}',
                )
            if role in ("JUDGE", "spec_judge"):
                return LLMResult(role=role, model="fake", content='{"aligned": true, "unsupported": []}')
            return LLMResult(role=role, model="fake", content="{}")

        def embed(self, text: str) -> list[float]:
            return [1.0, 0.0]

    llm = _FakeLLM()
    title, criteria = derive_acceptance_criteria("Add subtract", llm=llm)
    assert title == "Add subtract" and len(criteria) == 1

    class _GateSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            all_files = {**overlay.files, **(trusted_tests.files if trusted_tests else {})}
            code = all_files.get("src/sample/math_ops.py", "")
            has_sub = "def subtract" in code
            if "test_ac.py" in cmd:
                if has_sub:
                    return SandboxResult(exit_code=0, tests={"tests.test_ac::test_ac1": "passed"}, actual_test_ids=["tests.test_ac::test_ac1"])
                return SandboxResult(exit_code=1, tests={"tests.test_ac::test_ac1": "failed"}, actual_test_ids=["tests.test_ac::test_ac1"])
            return SandboxResult(exit_code=0, tests={"tests.test_math::test_add": "passed"}, actual_test_ids=["tests.test_math::test_add"])

    state = classify_and_run_verification(
        run_id="run-live-llm-gates",
        owner="acme",
        repo="demo",
        repo_url=str(bare_dir),
        base_branch=branch,
        base_sha=base_sha,
        request_text="Add subtract function",
        title=title,
        acceptance_criteria_raw=[c.model_dump() for c in criteria],
        artifacts_dir=tmp_path / "artifacts",
        workspace_root=tmp_path / "ws",
        sandbox=_GateSandbox(),
        llm=llm,
    )
    assert state.status == "passed", f"error={state.error}"
    assert state.publish_eligible is True
    assert [g.gate for g in state.gate_results] == ["G1", "G2", "G3", "G4", "G5", "G6", "G7"]
    assert all(g.verdict == "pass" for g in state.gate_results)


def test_profile_rejects_unsafe_pip_flags_and_malformed_toml(tmp_path: Path) -> None:
    from factory.b0.errors import FactoryError
    from factory.issue_pr.profile import _validate_pip_requirement, resolve_repo_profile

    with pytest.raises(FactoryError):
        _validate_pip_requirement("--extra-index-url https://evil.example/simple")
    with pytest.raises(FactoryError):
        _validate_pip_requirement("git+https://github.com/evil/pkg.git")

    bad_repo = tmp_path / "bad_toml"
    (bad_repo / "tests").mkdir(parents=True)
    (bad_repo / "pyproject.toml").write_text("[project\nbroken", encoding="utf-8")
    with pytest.raises(FactoryError):
        resolve_repo_profile(bad_repo)


def test_github_client_draft_pr_and_reconcile(tmp_path: Path) -> None:
    import httpx
    from factory.api.app import create_app
    from factory.github.client import GitHubAppClient, GitHubAppConfig
    from factory.issue_pr.models import AcceptanceCriterion, IssuePRRunState

    def _pr_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/repos/acme/demo/pulls":
            return httpx.Response(422, json={"message": "Already exists"})
        if request.method == "GET" and request.url.path == "/repos/acme/demo/pulls":
            return httpx.Response(
                200,
                json=[{"number": 7, "html_url": "https://github.com/acme/demo/pull/7", "head": {"sha": "a" * 40}, "draft": True}],
            )
        return httpx.Response(404)

    gh = GitHubAppClient(
        config=GitHubAppConfig(app_id="1", client_id="c", client_secret="s", private_key_pem="k"),
        http_client=httpx.Client(transport=httpx.MockTransport(_pr_handler)),
    )
    pr = gh.create_or_get_draft_pr(
        "tok", "acme", "demo", title="T", body="B", head_branch="b", base_branch="main", expected_head_sha="a" * 40, draft=True
    )
    assert pr.deduplicated is True and pr.number == 7 and pr.draft is True

    # Reconcile orphaned running job
    store = FileStore(tmp_path / "artifacts")
    app = create_app(store=store)
    rd = store._run_dir("orphan-run")
    rd.mkdir(parents=True)
    (rd / "issue_pr.json").write_text(
        IssuePRRunState(
            run_id="orphan-run", status="running", owner="acme", repo="demo", repo_url="https://github.com/acme/demo",
            base_branch="main", base_sha="a" * 40, request_text="Fix", title="Fix",
            acceptance_criteria=[AcceptanceCriterion(id="AC1", text="Fix")],
        ).model_dump_json(),
        encoding="utf-8",
    )
    reconciled = app.state.issue_pr_manager.load_and_reconcile_run("orphan-run")
    assert reconciled is not None and reconciled.status == "errored"
    assert (rd / "EVIDENCE.md").is_file()


def test_docker_profile_validation_and_provider_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from factory.b0.errors import FactoryError
    from factory.issue_pr.profile import RepoTestProfile, ensure_qualified_docker_image
    from factory.issue_pr.workflow import classify_and_run_verification

    repo_dir = tmp_path / "repo_req"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("--extra-index-url https://evil.example/simple\n", encoding="utf-8")
    prof = RepoTestProfile(
        project_subdir=".", requires_python="3.13", has_external_deps=True,
        test_cmd="pytest", ac_test_dir="tests", dep_hash="abc123",
    )
    monkeypatch.setattr(
        subprocess, "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 1, "", ""),
    )
    with pytest.raises(FactoryError, match="Unsafe"):
        ensure_qualified_docker_image(repo_dir, prof)

    def _raise_oserror(*_a: Any, **_kw: Any) -> Any:
        raise FileNotFoundError("docker not found")

    monkeypatch.setattr(subprocess, "run", _raise_oserror)
    with pytest.raises(FactoryError, match="Docker CLI unavailable"):
        ensure_qualified_docker_image(repo_dir, prof)
    monkeypatch.undo()

    # Unsupported SANDBOX_PROVIDER -> setup_failed
    bare_dir, branch, base_sha = _init_local_bare_and_seed_repo(tmp_path)
    monkeypatch.setenv("SANDBOX_PROVIDER", "invalid_provider")
    st = classify_and_run_verification(
        run_id="run-bad-prov", owner="a", repo="d", repo_url=str(bare_dir),
        base_branch=branch, base_sha=base_sha, request_text="Fix", title="Fix",
        acceptance_criteria_raw=[{"id": "AC1", "text": "Fix"}],
        artifacts_dir=tmp_path / "art", workspace_root=tmp_path / "ws",
    )
    assert st.status == "setup_failed"


def test_worker_error_busy_429_logout_and_github_client_methods(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx
    from factory.api.app import create_app
    from factory.github.client import GitHubAppClient, GitHubAppConfig
    from factory.github.models import AuthorizedRepo, GitHubUser

    store = FileStore(tmp_path / "artifacts")
    app = create_app(store=store)
    sid = app.state.github_sessions.create_session(GitHubUser(id=1, login="u", avatar_url=""), "ghu_tok")
    monkeypatch.setattr(
        app.state.github_client, "verify_repo_access",
        lambda *_a, **_kw: AuthorizedRepo(
            id=1, owner="u", name="r", full_name="u/r", default_branch="main",
            html_url="https://github.com/u/r", clone_url="https://github.com/u/r.git",
            installation_id=9, can_push=True,
        ),
    )
    monkeypatch.setattr(app.state.github_client, "get_installation_token", lambda *_a, **_kw: "ghs_tok")

    # 429 busy-run rejection
    app.state.issue_pr_manager._active_runs.add("active-1")
    client = TestClient(app)
    client.cookies.set("ctf_gh_session", sid)
    busy = client.post(
        "/issue-pr/runs",
        json={
            "owner": "u", "repo": "r", "base_branch": "main", "base_sha": "a" * 40,
            "request_text": "Fix", "acceptance_criteria": [{"id": "AC1", "text": "Fix"}],
        },
    )
    assert busy.status_code == 429
    app.state.issue_pr_manager._active_runs.clear()

    # Logout invalidates session
    assert client.post("/github/logout").status_code == 200
    assert client.get("/github/session").json()["authenticated"] is False

    # GitHubAppClient build_app_jwt OSError + get_installation_token + resolve_branch_head
    def _gh_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/app/installations/9/access_tokens":
            return httpx.Response(201, json={"token": "ghs_minted"})
        if request.url.path == "/repos/u/r/branches/main":
            return httpx.Response(200, json={"commit": {"sha": "e" * 40}})
        return httpx.Response(404)

    gh = GitHubAppClient(
        config=GitHubAppConfig(app_id="1", client_id="c", client_secret="s", private_key_pem="k"),
        http_client=httpx.Client(transport=httpx.MockTransport(_gh_handler)),
    )
    monkeypatch.setattr(gh, "build_app_jwt", lambda: "jwt.tok.sig")
    assert gh.get_installation_token(9) == "ghs_minted"
    assert gh.resolve_branch_head("tok", "u", "r", "main") == ("main", "e" * 40)

    gh2 = GitHubAppClient(config=GitHubAppConfig(app_id="1", client_id="c", client_secret="s", private_key_pem="k"))
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: (_ for _ in ()).throw(FileNotFoundError("no openssl")))
    with pytest.raises(RuntimeError, match="Failed to sign"):
        gh2.build_app_jwt()


def test_investigation_stops_on_missing_backend_url_before_tests_or_patch(tmp_path: Path) -> None:
    from factory.issue_pr.workflow import classify_and_run_verification

    bare_dir = tmp_path / "fe_repo.git"
    work_dir = tmp_path / "seed_fe"
    subprocess.run(["git", "init", "--bare", str(bare_dir)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare_dir), str(work_dir)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work_dir), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(work_dir), "config", "user.name", "Test User"], check=True)
    subprocess.run(["git", "-C", str(work_dir), "checkout", "-b", "main"], check=True, capture_output=True)

    (work_dir / "frontend" / "src" / "lib").mkdir(parents=True)
    (work_dir / "frontend" / ".env").write_text("VITE_API_BASE_URL=http://127.0.0.1:8000\n", encoding="utf-8")
    (work_dir / "frontend" / "src" / "lib" / "api.ts").write_text(
        "export const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(work_dir), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work_dir), "commit", "-m", "fe init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work_dir), "push", "-u", "origin", "main"], check=True, capture_output=True)
    sha = subprocess.check_output(["git", "-C", str(work_dir), "rev-parse", "HEAD"], text=True).strip()

    class _NoCallSandbox:
        def run(self, *_a: Any, **_kw: Any) -> SandboxResult:
            raise AssertionError("Sandbox should not run when investigation requires missing URL")

    state = classify_and_run_verification(
        run_id="run-missing-url",
        owner="acme",
        repo="fe_repo",
        repo_url=str(bare_dir),
        base_branch="main",
        base_sha=sha,
        request_text="After the latest update, the frontend says the server is not reachable.",
        title="Server not reachable",
        acceptance_criteria_raw=[{"id": "AC1", "text": "Frontend reaches backend"}],
        artifacts_dir=tmp_path / "artifacts",
        workspace_root=tmp_path / "ws",
        sandbox=_NoCallSandbox(),
    )
    assert state.status == "needs_user_input"
    assert state.publish_eligible is False
    assert state.error == "Backend URL not found. Please provide the deployed backend URL and rerun."
    assert state.before_suite is None
    assert state.tested_commit_sha is None
    assert state.investigation is not None
    assert "frontend/src/lib/api.ts" in state.investigation.evidence_files
    md = Path(state.evidence_md_path or "").read_text(encoding="utf-8")
    assert "Backend URL not found. Please provide the deployed backend URL and rerun." in md


def test_criteria_accepts_additional_context_and_rejects_blank_request(tmp_path: Path) -> None:
    import time
    from fastapi.testclient import TestClient
    from factory.api.app import create_app
    from factory.storage.store import FileStore

    from factory.github.models import GitHubUser

    app = create_app(store=FileStore(tmp_path / "artifacts"))
    sid = app.state.github_sessions.create_session(GitHubUser(id=1, login="tester"), "ghu_tok")
    client = TestClient(app)
    client.cookies.set("ctf_gh_session", sid)

    ok = client.post(
        "/issue-pr/criteria",
        json={
            "owner": "acme",
            "repo": "demo",
            "base_branch": "main",
            "base_sha": "a" * 40,
            "request_text": "Fix health endpoint returning 500",
            "additional_context": "Deployed backend URL: https://api.example.com",
        },
    )
    assert ok.status_code == 200
    assert len(ok.json()["acceptance_criteria"]) >= 1

    blank = client.post(
        "/issue-pr/criteria",
        json={
            "owner": "acme",
            "repo": "demo",
            "base_branch": "main",
            "base_sha": "a" * 40,
            "request_text": "   ",
        },
    )
    assert blank.status_code == 422


def test_partial_baseline_failures_pass_g2_when_no_new_regressions(tmp_path: Path) -> None:
    from factory.b0.schemas import LLMResult
    from factory.issue_pr.workflow import classify_and_run_verification

    bare_dir, _, sha = _init_local_bare_and_seed_repo(tmp_path)

    class _BaselineFailSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            if "test_ac.py" in cmd:
                if "def subtract(" not in overlay.files.get("src/sample/math_ops.py", ""):
                    return SandboxResult(
                        exit_code=1,
                        tests={"tests/test_ac.py::test_ac1": "failed"},
                        expected_test_ids=["tests/test_ac.py::test_ac1"],
                        actual_test_ids=["tests/test_ac.py::test_ac1"],
                        duration_s=0.1,
                    )
                return SandboxResult(
                    exit_code=0,
                    tests={"tests/test_ac.py::test_ac1": "passed"},
                    expected_test_ids=["tests/test_ac.py::test_ac1"],
                    actual_test_ids=["tests/test_ac.py::test_ac1"],
                    duration_s=0.1,
                )
            return SandboxResult(
                exit_code=1,
                tests={"tests/test_math.py::test_add": "passed", "tests/test_unrelated.py::test_old": "failed"},
                expected_test_ids=["tests/test_math.py::test_add", "tests/test_unrelated.py::test_old"],
                actual_test_ids=["tests/test_math.py::test_add", "tests/test_unrelated.py::test_old"],
                duration_s=0.1,
            )

    class _FakeLLM:
        def complete(self, role: str, messages: list[dict[str, str]], schema: Any = None) -> LLMResult:
            if role == "WRITER":
                return LLMResult(role=role, content='{"classification": "code_defect", "summary": "ok", "missing_detail": null}', model="m")
            if role in ("JUDGE", "spec_judge"):
                return LLMResult(role=role, content='{"aligned": true, "unsupported": []}', model="m")
            if role == "SOLVER_B":
                return LLMResult(
                    role=role,
                    content='{"files": {"src/sample/math_ops.py": "def add(a: int, b: int) -> int:\\n    return a + b\\n\\ndef subtract(a: int, b: int) -> int:\\n    return a - b\\n"}}',
                    model="m",
                )
            if role == "arena_generator":
                return LLMResult(role=role, content="[]", model="m")
            return LLMResult(role=role, content="{}", model="m")

    state = classify_and_run_verification(
        run_id="run-partial-baseline",
        owner="acme",
        repo="demo",
        repo_url=str(bare_dir),
        base_branch="main",
        base_sha=sha,
        request_text="Add subtract helper",
        title="Add subtract",
        acceptance_criteria_raw=[{"id": "AC1", "text": "subtract(5, 2) == 3"}],
        artifacts_dir=tmp_path / "artifacts",
        workspace_root=tmp_path / "ws",
        sandbox=_BaselineFailSandbox(),
        llm=_FakeLLM(),
        patch_files={"src/sample/math_ops.py": "def add(a: int, b: int) -> int:\n    return a + b\n\ndef subtract(a: int, b: int) -> int:\n    return a - b\n"},
        acceptance_tests={"tests/test_ac.py": "from sample.math_ops import subtract\n\ndef test_ac1():\n    assert subtract(5, 2) == 3\n"},
    )
    assert state.status == "passed", f"error={state.error}"
    assert state.publish_eligible is True
    assert state.unrelated_baseline_failures == ["tests/test_unrelated.py::test_old"]
    g2 = next(g for g in state.gate_results if g.gate == "G2")
    assert g2.verdict == "pass"


def test_validate_requirements_txt_rejects_trailing_flags_after_hash() -> None:
    from factory.b0.errors import FactoryError
    from factory.issue_pr.profile import _validate_requirements_txt

    with pytest.raises(FactoryError):
        _validate_requirements_txt("requests==2.32.3 --hash=sha256:abcd --extra-index-url https://evil.example/simple\n")

    with pytest.raises(FactoryError):
        _validate_requirements_txt("requests==2.32.3 \\\n  --hash=sha256:abcd -f /tmp/wheels\n")

    with pytest.raises(FactoryError):
        _validate_requirements_txt("./local_pkg.whl\n")

    _validate_requirements_txt("requests==2.32.3 --hash=sha256:0123456789abcdef\n")


def test_investigate_request_requires_frontend_evidence_and_checks_request_url(tmp_path: Path) -> None:
    from factory.issue_pr.investigator import investigate_request

    backend_only = investigate_request(
        tmp_path,
        {"backend/src/db.py": "def connect(): pass\n"},
        "Worker fails with connection refused to local queue.",
    )
    assert backend_only.classification == "code_defect"

    fe_with_url_in_request = investigate_request(
        tmp_path,
        {"frontend/src/lib/api.ts": "export const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';\n"},
        "Frontend cannot connect to https://api.example.com/health",
    )
    assert fe_with_url_in_request.classification == "code_defect"


def test_run_worker_error_persistence_checks_502_and_publish_invalid_run_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time
    import httpx
    from fastapi.testclient import TestClient
    from factory.api.app import create_app
    from factory.issue_pr.models import AcceptanceCriterion, IssuePRRunState
    from factory.issue_pr.publisher import PublishBlockedError, publish_draft_pr
    from factory.storage.store import FileStore

    from factory.github.models import GitHubUser

    app = create_app(store=FileStore(tmp_path / "artifacts"))
    sid = app.state.github_sessions.create_session(GitHubUser(id=1, login="tester"), "ghu_tok")
    manager = app.state.issue_pr_manager

    # 1. _run_worker crash persists errored state + EVIDENCE.md with redacted secret
    initial = IssuePRRunState(
        run_id="run-worker-crash",
        status="queued",
        owner="acme",
        repo="demo",
        repo_url="https://github.com/acme/demo",
        base_branch="main",
        base_sha="a" * 40,
        request_text="Fix bug",
        title="Fix bug",
        acceptance_criteria=[AcceptanceCriterion(id="AC1", text="works")],
    )
    run_dir = manager._store._run_dir(initial.run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "issue_pr.json").write_text(initial.model_dump_json(), encoding="utf-8")

    monkeypatch.setattr(
        "factory.api.github_routes.classify_and_run_verification",
        lambda **_kw: (_ for _ in ()).throw(RuntimeError("boom with ghp_secret123")),
    )
    manager._run_worker(initial, "ghp_secret123")
    saved = IssuePRRunState.model_validate_json((run_dir / "issue_pr.json").read_text(encoding="utf-8"))
    assert saved.status == "errored"
    assert "ghp_secret123" not in (saved.error or "")
    assert (run_dir / "EVIDENCE.md").is_file()

    # 2. /checks maps httpx.HTTPError to 502
    client = TestClient(app)
    client.cookies.set("ctf_gh_session", sid)
    monkeypatch.setattr(
        app.state.github_client,
        "verify_repo_access",
        lambda *_a, **_kw: (_ for _ in ()).throw(httpx.ConnectError("gh down")),
    )
    checks_resp = client.get(f"/issue-pr/runs/{initial.run_id}/checks")
    assert checks_resp.status_code == 502

    # 3. publish_draft_pr rejects path-traversal run_id
    with pytest.raises(PublishBlockedError):
        publish_draft_pr(
            run_id="..",
            artifacts_dir=tmp_path / "artifacts",
            workspace_root=tmp_path / "ws",
            gh_client=app.state.github_client,
            user_token="ghu_tok",
        )


def test_dropped_passing_test_with_baseline_failures_is_regression_failed(tmp_path: Path) -> None:
    from factory.b0.schemas import LLMResult
    from factory.issue_pr.workflow import classify_and_run_verification

    bare_dir, _, sha = _init_local_bare_and_seed_repo(tmp_path)

    class _DroppingSandbox:
        def run(self, image: str, overlay: Patch, cmd: str, timeout_s: int, trusted_tests: Patch | None = None) -> SandboxResult:
            if "test_ac.py" in cmd:
                passed = "def subtract(" in overlay.files.get("src/sample/math_ops.py", "")
                return SandboxResult(
                    exit_code=0 if passed else 1,
                    tests={"tests/test_ac.py::test_ac1": "passed" if passed else "failed"},
                    expected_test_ids=["tests/test_ac.py::test_ac1"],
                    actual_test_ids=["tests/test_ac.py::test_ac1"],
                )
            if "def subtract(" not in overlay.files.get("src/sample/math_ops.py", ""):
                return SandboxResult(
                    exit_code=1,
                    tests={"tests/test_math.py::test_add": "passed", "tests/test_old.py::test_fail": "failed"},
                    expected_test_ids=["tests/test_math.py::test_add", "tests/test_old.py::test_fail"],
                    actual_test_ids=["tests/test_math.py::test_add", "tests/test_old.py::test_fail"],
                )
            # Patch drops tests/test_math.py::test_add without adding a new failed ID
            return SandboxResult(
                exit_code=1,
                tests={"tests/test_old.py::test_fail": "failed"},
                expected_test_ids=["tests/test_old.py::test_fail"],
                actual_test_ids=["tests/test_old.py::test_fail"],
            )

    class _FakeLLM:
        def complete(self, role: str, messages: list[dict[str, str]], schema: Any = None) -> LLMResult:
            return LLMResult(role=role, content='{"classification": "code_defect", "summary": "ok", "missing_detail": null}', model="m")

    state = classify_and_run_verification(
        run_id="run-dropped-pass",
        owner="acme",
        repo="demo",
        repo_url=str(bare_dir),
        base_branch="main",
        base_sha=sha,
        request_text="Add subtract helper",
        title="Add subtract",
        acceptance_criteria_raw=[{"id": "AC1", "text": "subtract(5, 2) == 3"}],
        artifacts_dir=tmp_path / "artifacts",
        workspace_root=tmp_path / "ws",
        sandbox=_DroppingSandbox(),
        llm=_FakeLLM(),
        patch_files={"src/sample/math_ops.py": "def add(a: int, b: int) -> int:\n    return a + b\n\ndef subtract(a: int, b: int) -> int:\n    return a - b\n"},
        acceptance_tests={"tests/test_ac.py": "from sample.math_ops import subtract\n\ndef test_ac1():\n    assert subtract(5, 2) == 3\n"},
    )
    assert state.status == "regression_failed"
    assert state.publish_eligible is False


def test_monorepo_generate_patch_and_tests_preserves_subpath_and_additional_context() -> None:
    from factory.b0.schemas import LLMResult
    from factory.issue_pr.models import AcceptanceCriterion
    from factory.issue_pr.workflow import _generate_patch_and_tests

    seen_prompts: list[str] = []

    class _FakeLLM:
        def complete(self, role: str, messages: list[dict[str, str]], schema: Any = None) -> LLMResult:
            seen_prompts.append(messages[-1]["content"])
            if role == "TEST_WRITER":
                return LLMResult(
                    role=role,
                    content='{"files": {"tests/unit/test_ac.py": "def test_ac1():\\n    assert True\\n"}, "test_ids": ["test_ac1"]}',
                    model="m",
                )
            return LLMResult(
                role=role,
                content='{"files": {"backend/src/app.py": "def ok():\\n    return True\\n"}}',
                model="m",
            )

    idea, _spec, _snap, _fb, _patch, tests = _generate_patch_and_tests(
        {"backend/src/app.py": "def ok():\n    return False\n"},
        "a" * 40,
        "Fix ok",
        "Fix ok endpoint",
        [AcceptanceCriterion(id="AC1", text="ok returns True")],
        _FakeLLM(),
        additional_context="Deployed at https://api.example.com",
        project_subdir="backend",
        ac_test_dir="backend/tests",
    )
    assert "https://api.example.com" in idea.rationale
    assert any("https://api.example.com" in p for p in seen_prompts)
    assert "backend/tests/unit/test_ac.py" in tests.files
    assert tests.test_ids == ["tests/unit/test_ac.py::test_ac1"]
