"""Issue-to-PR verification workflow reusing B1-B10 sandbox, generators, and gates."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from factory.b0.config import BudgetConfig
from factory.b0.contracts import LLMClient, SandboxRunner
from factory.b0.errors import BudgetExhaustedError, FactoryError, PathValidationError
from factory.b0.schemas import (
    GateResult,
    Patch,
    Requirement,
    SandboxResult,
    Snapshot,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)
from factory.b0.workspace import validate_relative_path
from factory.b1 import NebiusLLMClient
from factory.b2 import ConTreeSandboxBackend, IsolatedSandboxRunner
from factory.b7 import SolutionGenerator
from factory.b8 import TestGenerator
from factory.gates import (
    DedupeGate,
    FailPassGate,
    FlakinessGate,
    GateContext,
    GatePipeline,
    RegressionGate,
    SecondSolutionGate,
    ShortcutGate,
    SpecAlignGate,
)
from factory.gates.fail_pass import _is_behavioral_failure, _reference_passed_with_evidence
from factory.github.client import redact_secrets
from factory.github.git_ops import clone_and_pin_repo, compute_unified_diff, create_tested_commit
from factory.issue_pr.evidence import render_evidence_md
from factory.issue_pr.models import AcceptanceCriterion, IssuePRRunState, TestRunEvidence
from factory.pipeline import _RepoOverlaySandbox, _read_repo_files, build_factory_config
from factory.storage.store import _write_json

_DEFAULT_TEST_CMD = os.getenv(
    "CTF_DEFAULT_TEST_CMD",
    'PYTHONPATH=src:. pytest -o addopts="" -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml',
)
_DEFAULT_IMAGE = os.getenv("CONTREE_IMAGE", "9dd84764-88b4-46d6-aab1-4748125e9647")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def check_repo_test_setup(repo_dir: Path) -> tuple[bool, str | None]:
    """Verify repository has Python source and pytest-compatible test files."""
    has_python = any(repo_dir.rglob("*.py"))
    if not has_python:
        return False, "No Python source files found in repository."
    has_tests = (repo_dir / "tests").is_dir() or any(repo_dir.rglob("test_*.py"))
    if not has_tests:
        return False, "No pytest test directory (tests/) or test_*.py files found in repository."
    return True, None


def derive_acceptance_criteria(
    request_text: str,
    *,
    title: str | None = None,
    llm: LLMClient | None = None,
    repo_files: list[str] | None = None,
) -> tuple[str, list[AcceptanceCriterion]]:
    """Derive explicit acceptance criteria from a bug report or feature request before running."""
    cleaned = request_text.strip()
    if not cleaned:
        raise ValueError("Bug report or feature request text is required.")
    derived_title = (title or "").strip() or cleaned.splitlines()[0].strip()[:80]

    if llm is not None:
        try:
            prompt = (
                "Derive 2 to 4 concise, testable acceptance criteria for this Python repository request.\n"
                f"Request:\n{cleaned}\n"
                f"Files sample: {', '.join((repo_files or [])[:25])}\n"
                'Return JSON only: {"title": "...", "criteria": [{"id": "AC1", "text": "..."}]}'
            )
            raw = llm.complete(
                role="WRITER",
                messages=[
                    {"role": "system", "content": "You derive verifiable software acceptance criteria as JSON."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.0,
            )
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                parsed = json.loads(m.group(0))
                items = [
                    AcceptanceCriterion(id=str(c.get("id") or f"AC{i}"), text=str(c["text"]).strip())
                    for i, c in enumerate(parsed.get("criteria", []), start=1)
                    if str(c.get("text", "")).strip()
                ]
                if items:
                    return str(parsed.get("title") or derived_title).strip(), items
        except Exception:
            pass

    sentences = [s.strip() for s in re.split(r"[\n.;]+", cleaned) if s.strip()]
    criteria = [
        AcceptanceCriterion(id=f"AC{i}", text=s)
        for i, s in enumerate(sentences[:4], start=1)
    ]
    if not criteria:
        criteria = [AcceptanceCriterion(id="AC1", text=cleaned)]
    return derived_title, criteria


def _to_evidence(
    name: str,
    command: str,
    expected: Literal["pass", "fail"],
    res: SandboxResult,
) -> TestRunEvidence:
    counts = {"passed": 0, "failed": 0, "skipped": 0, "error": 0}
    for v in res.tests.values():
        counts[v if v in counts else "error"] += 1

    if res.infra_error or res.termination_status == "infra_error":
        actual: Literal["pass", "fail", "timed_out", "infra_error", "missing_results"] = "infra_error"
    elif res.timed_out or res.termination_status == "timed_out":
        actual = "timed_out"
    elif not res.tests and not res.actual_test_ids:
        actual = "missing_results"
    elif res.exit_code == 0 and counts["failed"] == 0 and counts["error"] == 0:
        actual = "pass"
    else:
        actual = "fail"

    return TestRunEvidence(
        name=name,
        command=command,
        expected=expected,
        actual=actual,
        exit_code=res.exit_code,
        timed_out=res.timed_out,
        infra_error=res.infra_error,
        passed=counts["passed"],
        failed=counts["failed"],
        skipped=counts["skipped"],
        errors=counts["error"],
        duration_s=res.duration_s,
        test_ids=list(res.actual_test_ids),
    )


def _save_run_state(artifacts_dir: Path, state: IssuePRRunState, secrets: list[str] | None = None) -> IssuePRRunState:
    run_dir = artifacts_dir / state.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    md_path = run_dir / "EVIDENCE.md"
    md_path.write_text(render_evidence_md(state, secrets), encoding="utf-8")
    state = state.model_copy(update={"evidence_md_path": str(md_path)})
    _write_json(run_dir / "issue_pr.json", state.model_dump(mode="json"))
    return state


def _generate_patch_and_tests(
    repo_files: dict[str, str],
    title: str,
    request_text: str,
    criteria: list[AcceptanceCriterion],
    llm: LLMClient,
) -> tuple[TaskSpec, Patch, TestSuite]:
    target_files = [p for p in sorted(repo_files.keys()) if p.endswith(".py") and not p.startswith("tests/")][:5]
    idea = TaskIdea(title=title, task_type="B", target_files=target_files, description=request_text)
    spec = TaskSpec(
        title=title,
        description=request_text,
        requirements=[Requirement(id=c.id, text=c.text) for c in criteria],
        allowed_paths=target_files,
        interface=[],
    )
    snapshot = Snapshot(files={k: v for k, v in repo_files.items() if not k.startswith("tests/")})
    tests = TestGenerator(llm).generate(idea, spec, snapshot)
    patch = SolutionGenerator(llm).generate(idea, spec, snapshot, role="SOLVER_A")
    return spec, patch, tests


def classify_and_run_verification(
    *,
    run_id: str,
    owner: str,
    repo: str,
    repo_url: str,
    base_branch: str,
    base_sha: str,
    request_text: str,
    title: str,
    acceptance_criteria_raw: list[dict[str, str]],
    artifacts_dir: Path,
    workspace_root: Path,
    clone_url: str = "",
    installation_id: int | None = None,
    git_token: str | None = None,
    test_cmd: str = _DEFAULT_TEST_CMD,
    image_tag: str = _DEFAULT_IMAGE,
    timeout_s: int = 120,
    sandbox: SandboxRunner | None = None,
    llm: LLMClient | None = None,
    patch_files: dict[str, str] | None = None,
    acceptance_tests: dict[str, str] | None = None,
    gate_results_override: list[GateResult] | None = None,
    idempotency_key: str | None = None,
) -> IssuePRRunState:
    """Run pinned before/after verification, gates, and EVIDENCE.md generation."""
    criteria = [AcceptanceCriterion(**c) for c in acceptance_criteria_raw]
    state = IssuePRRunState(
        run_id=run_id,
        status="running",
        publish_eligible=False,
        owner=owner,
        repo=repo,
        repo_url=repo_url,
        clone_url=clone_url or repo_url,
        base_branch=base_branch,
        base_sha=base_sha,
        installation_id=installation_id,
        request_text=request_text,
        title=title,
        acceptance_criteria=criteria,
        test_cmd=test_cmd,
        created_at=_utc_now(),
        idempotency_key=idempotency_key,
    )
    secrets = [git_token] if git_token else []

    repo_dir = workspace_root / run_id / "repo"
    try:
        clone_and_pin_repo(state.clone_url, base_sha, repo_dir, token=git_token)
    except FactoryError as exc:
        state = state.model_copy(
            update={"status": "setup_failed", "error": redact_secrets(str(exc), secrets), "finished_at": _utc_now()}
        )
        return _save_run_state(artifacts_dir, state, secrets)

    setup_ok, setup_err = check_repo_test_setup(repo_dir)
    if not setup_ok:
        state = state.model_copy(update={"status": "setup_failed", "error": setup_err, "finished_at": _utc_now()})
        return _save_run_state(artifacts_dir, state, secrets)

    repo_files = _read_repo_files(str(repo_dir), include_tests=True)
    if sandbox is None:
        provider = os.getenv("SANDBOX_PROVIDER", "contree").strip().lower()
        backend = ConTreeSandboxBackend() if provider == "contree" else None
        sandbox = IsolatedSandboxRunner(backend=backend, max_ops=60)
    overlay_sandbox = _RepoOverlaySandbox(sandbox)
    overlay_sandbox._base_files = dict(repo_files)  # noqa: SLF001

    # 1. Existing test suite on original pinned checkout
    before_suite_res = overlay_sandbox.run(image_tag, Patch(files={}), test_cmd, timeout_s)
    before_suite_ev = _to_evidence("Existing suite (original)", test_cmd, "pass", before_suite_res)
    state = state.model_copy(update={"before_suite": before_suite_ev})
    if before_suite_ev.actual in ("infra_error", "timed_out", "missing_results") or before_suite_ev.actual == "fail":
        status_map = {
            "infra_error": "setup_failed",
            "timed_out": "timed_out",
            "missing_results": "missing_results",
            "fail": "setup_failed",
        }
        state = state.model_copy(
            update={
                "status": status_map[before_suite_ev.actual],
                "error": before_suite_res.infra_error or f"Baseline suite outcome: {before_suite_ev.actual}",
                "finished_at": _utc_now(),
            }
        )
        return _save_run_state(artifacts_dir, state, secrets)

    # 2. Generate or load patch and acceptance tests
    try:
        if patch_files is not None and acceptance_tests is not None:
            for p in patch_files:
                validate_relative_path(p)
            patch = Patch(files=dict(patch_files))
            tests = TestSuite(files=dict(acceptance_tests), test_ids=[])
            spec = TaskSpec(
                title=title,
                description=request_text,
                requirements=[Requirement(id=c.id, text=c.text) for c in criteria],
                allowed_paths=sorted(patch_files.keys()),
            )
        else:
            if llm is None:
                cfg = build_factory_config(repo_url, base_sha, task_type="B", tasks=1, budgets=BudgetConfig())
                llm = NebiusLLMClient(
                    model_config=cfg.models,
                    budget_config=cfg.budgets,
                    journal_path=artifacts_dir / "runs" / run_id / "llm.jsonl",
                )
            spec, patch, tests = _generate_patch_and_tests(repo_files, title, request_text, criteria, llm)
            for p in patch.files:
                validate_relative_path(p)
    except (FactoryError, PathValidationError, BudgetExhaustedError, ValueError) as exc:
        state = state.model_copy(
            update={"status": "errored", "error": redact_secrets(str(exc), secrets), "finished_at": _utc_now()}
        )
        return _save_run_state(artifacts_dir, state, secrets)

    # 3. Create exact tested commit on top of base_sha
    try:
        tested_sha = create_tested_commit(repo_dir, base_sha, patch.files, f"ctf: {title}")
    except FactoryError as exc:
        state = state.model_copy(
            update={"status": "errored", "error": redact_secrets(str(exc), secrets), "finished_at": _utc_now()}
        )
        return _save_run_state(artifacts_dir, state, secrets)

    diff_text = compute_unified_diff(repo_files, patch.files)
    state = state.model_copy(
        update={
            "tested_commit_sha": tested_sha,
            "diff_text": redact_secrets(diff_text, secrets),
            "changed_files": sorted(patch.files.keys()),
        }
    )

    # 4. Run acceptance tests on original checkout (must FAIL behaviorally)
    ac_cmd = 'PYTHONPATH=src:. pytest -o addopts="" -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml ' + " ".join(
        sorted(tests.files.keys())
    )
    before_ac_res = overlay_sandbox.run(image_tag, Patch(files={}), ac_cmd, timeout_s, trusted_tests=Patch(files=tests.files))
    before_ac_ev = _to_evidence("Acceptance tests (original)", ac_cmd, "fail", before_ac_res)
    state = state.model_copy(update={"before_acceptance": before_ac_ev})
    if before_ac_ev.actual in ("infra_error", "timed_out", "missing_results"):
        err_status = {"infra_error": "setup_failed", "timed_out": "timed_out", "missing_results": "missing_results"}[
            before_ac_ev.actual
        ]
        state = state.model_copy(update={"status": err_status, "error": f"Original acceptance check: {before_ac_ev.actual}", "finished_at": _utc_now()})
        return _save_run_state(artifacts_dir, state, secrets)
    if not _is_behavioral_failure(before_ac_res):
        state = state.model_copy(
            update={"status": "original_did_not_fail", "error": "Original checkout did not fail acceptance tests.", "finished_at": _utc_now()}
        )
        return _save_run_state(artifacts_dir, state, secrets)

    # 5. Run same acceptance tests on patched code (must PASS)
    after_ac_res = overlay_sandbox.run(image_tag, patch, ac_cmd, timeout_s, trusted_tests=Patch(files=tests.files))
    after_ac_ev = _to_evidence("Acceptance tests (patch)", ac_cmd, "pass", after_ac_res)
    state = state.model_copy(update={"after_acceptance": after_ac_ev})
    if after_ac_ev.actual in ("infra_error", "timed_out", "missing_results"):
        err_status = {"infra_error": "setup_failed", "timed_out": "timed_out", "missing_results": "missing_results"}[
            after_ac_ev.actual
        ]
        state = state.model_copy(update={"status": err_status, "error": f"Patched acceptance check: {after_ac_ev.actual}", "finished_at": _utc_now()})
        return _save_run_state(artifacts_dir, state, secrets)
    if not _reference_passed_with_evidence(after_ac_res, tests.test_ids):
        state = state.model_copy(
            update={"status": "patch_failed", "error": "Patch failed acceptance tests.", "finished_at": _utc_now()}
        )
        return _save_run_state(artifacts_dir, state, secrets)

    # 6. Rerun existing suite on patch (must PASS)
    after_suite_res = overlay_sandbox.run(image_tag, patch, test_cmd, timeout_s)
    after_suite_ev = _to_evidence("Existing suite (patch)", test_cmd, "pass", after_suite_res)
    state = state.model_copy(update={"after_suite": after_suite_ev})
    if after_suite_ev.actual in ("infra_error", "timed_out", "missing_results"):
        err_status = {"infra_error": "setup_failed", "timed_out": "timed_out", "missing_results": "missing_results"}[
            after_suite_ev.actual
        ]
        state = state.model_copy(update={"status": err_status, "error": f"Patched suite check: {after_suite_ev.actual}", "finished_at": _utc_now()})
        return _save_run_state(artifacts_dir, state, secrets)
    if after_suite_ev.actual != "pass":
        state = state.model_copy(
            update={"status": "regression_failed", "error": "Existing repository test suite failed on patch.", "finished_at": _utc_now()}
        )
        return _save_run_state(artifacts_dir, state, secrets)

    # 7. Run existing GatePipeline (G1-G7), never bypassing failed gates
    if gate_results_override is not None:
        gate_results = list(gate_results_override)
    else:
        assert llm is not None
        bundle = TaskBundle(
            run_id=run_id,
            task_id="issue-001",
            idea=TaskIdea(title=title, task_type="B", target_files=sorted(patch.files.keys()), description=request_text),
            spec=spec,
            stub_patch=Patch(files={k: repo_files.get(k, "") for k in patch.files}),
            reference_patch=patch,
            tests=tests,
        )
        gate_pipeline = GatePipeline(
            [FailPassGate(), RegressionGate(), FlakinessGate(), ShortcutGate(), DedupeGate(), SpecAlignGate(), SecondSolutionGate()]
        )
        ctx = GateContext(bundle=bundle, sandbox=overlay_sandbox, llm=llm, image=image_tag, timeout_s=timeout_s, test_cmd=test_cmd)
        gate_results = gate_pipeline.run(ctx)

    state = state.model_copy(update={"gate_results": gate_results})
    if any(g.verdict in ("fail", "error") for g in gate_results):
        failed_gates = [f"{g.gate}:{g.reason_code or g.verdict}" for g in gate_results if g.verdict in ("fail", "error")]
        state = state.model_copy(
            update={"status": "gate_failed", "error": f"Blocked by gates: {', '.join(failed_gates)}", "finished_at": _utc_now()}
        )
        return _save_run_state(artifacts_dir, state, secrets)

    state = state.model_copy(update={"status": "passed", "publish_eligible": True, "finished_at": _utc_now()})
    return _save_run_state(artifacts_dir, state, secrets)
