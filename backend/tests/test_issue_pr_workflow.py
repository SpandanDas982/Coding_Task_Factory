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
            if self.calls == 2:
                return SandboxResult(exit_code=1, tests={"tests.test_ac::test_ac1": "failed"}, actual_test_ids=["tests.test_ac::test_ac1"])
            return SandboxResult(exit_code=0, tests={"tests.test_math::test_add": "passed"}, actual_test_ids=["tests.test_math::test_add"])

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
        patch_files={"src/sample/math_ops.py": "def add(a: int, b: int) -> int:\n    return a + b\n\ndef subtract(a: int, b: int) -> int:\n    return a - b\n"},
        acceptance_tests={"tests/test_ac.py": "from sample.math_ops import subtract\n\ndef test_ac1():\n    assert subtract(5, 2) == 3\n"},
        gate_results_override=[GateResult(gate="G1", verdict="pass"), GateResult(gate="G2", verdict="pass")],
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
