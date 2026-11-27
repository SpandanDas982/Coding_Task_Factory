"""Acceptance tests for B0 shared foundation."""

from pathlib import Path

import pytest

from factory.b0 import (
    ArenaResult,
    DiffReport,
    EmbedResult,
    EvalResult,
    FactoryConfig,
    FakeLLMClient,
    FakeSandboxRunner,
    GateResult,
    LLMClient,
    LLMResult,
    Patch,
    PathValidationError,
    RunManifest,
    RunSummary,
    SandboxResult,
    SandboxRunner,
    TaskBundle,
    TaskPassport,
    VerificationResult,
    Witness,
    make_fixture_bundle,
    sanitize_snapshot,
    validate_patch_paths,
    validate_relative_path,
)
from factory.b0.fakes import make_fixture_repo


def test_json_round_trips() -> None:
    bundle = make_fixture_bundle()
    assert TaskBundle.model_validate_json(bundle.model_dump_json()) == bundle

    repo = make_fixture_repo()
    assert type(repo).model_validate_json(repo.model_dump_json()) == repo

    manifest = RunManifest(
        run_id="run-1",
        repo_sha=repo.sha,
        provider_identity="contree",
        runtime_identity="python-3.12",
    )
    assert RunManifest.model_validate_json(manifest.model_dump_json()) == manifest

    summary = RunSummary(run_id="run-1", proposed=1, accepted=1)
    assert RunSummary.model_validate_json(summary.model_dump_json()) == summary

    passport = TaskPassport(
        task_id=bundle.task_id,
        content_hash="abc123",
        source_sha=repo.sha,
        runtime_policy_identity="strict-v1",
    )
    assert TaskPassport.model_validate_json(passport.model_dump_json()) == passport

    verification = VerificationResult(valid=True)
    assert VerificationResult.model_validate_json(verification.model_dump_json()) == verification

    witness = Witness(
        requirement_id="R1",
        input={"total": 100, "coupon": {"expired": True}},
        expected="ValueError",
        observed=90,
        alternative_hash="alt1",
    )
    assert Witness.model_validate_json(witness.model_dump_json()) == witness

    arena = ArenaResult(outcomes={"alt1": "killed"}, witness_refs=["w1"])
    assert ArenaResult.model_validate_json(arena.model_dump_json()) == arena

    eval_res = EvalResult(model="m1", role="WEAK", resolved=False, attempts=1)
    assert EvalResult.model_validate_json(eval_res.model_dump_json()) == eval_res

    gate_res = GateResult(gate="G1", verdict="pass")
    assert GateResult.model_validate_json(gate_res.model_dump_json()) == gate_res

    sandbox_res = SandboxResult(exit_code=0)
    assert SandboxResult.model_validate_json(sandbox_res.model_dump_json()) == sandbox_res

    llm_res = LLMResult(role="PROPOSER", model="m1", content="{}")
    assert LLMResult.model_validate_json(llm_res.model_dump_json()) == llm_res

    embed_res = EmbedResult(role="EMBED", model="e1", vectors=[[0.1, 0.2]])
    assert EmbedResult.model_validate_json(embed_res.model_dump_json()) == embed_res

    diff = DiffReport(run_a="r1", run_b="r2")
    assert DiffReport.model_validate_json(diff.model_dump_json()) == diff


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "/etc/passwd",
        "../secret.py",
        "src/../../secret.py",
        "src/./cart.py",
        "src\\cart.py",
        "tests/test_cart.py",
        ".git/config",
        "pyproject.toml",
    ],
)
def test_validate_relative_path_rejects_unsafe_paths(bad_path: str) -> None:
    with pytest.raises(PathValidationError):
        validate_relative_path(bad_path)


def test_validate_relative_path_enforces_allowlist() -> None:
    assert validate_relative_path("src/cart.py", allowlist=["src/cart.py"]) == "src/cart.py"
    with pytest.raises(PathValidationError):
        validate_relative_path("src/other.py", allowlist=["src/cart.py"])


def test_validate_patch_paths_rejects_symlink(tmp_path: Path) -> None:
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    target = tmp_path / "outside.py"
    target.write_text("x = 1\n", encoding="utf-8")
    link = src_dir / "link.py"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this Windows host")

    patch = Patch(files={"src/link.py": "x = 2\n"})
    with pytest.raises(PathValidationError):
        validate_patch_paths(patch, root=tmp_path, allowlist=["src/link.py"])


def test_sanitize_snapshot_excludes_hidden_and_git() -> None:
    repo = make_fixture_repo()
    stub = Patch(files={"src/cart.py": "def apply_coupon(): pass\n"})
    snap = sanitize_snapshot(
        snapshot_id="snap-1",
        repo=repo,
        all_files=["src/cart.py", "tests/test_cart.py", ".git/HEAD", "README.md"],
        hidden_paths={"tests/test_cart.py"},
        stub_patch=stub,
    )
    assert snap.file_manifest == ["README.md", "src/cart.py"]
    assert snap.source_sha == repo.sha
    assert len(snap.stub_hash) == 64


def test_fakes_conform_to_protocols() -> None:
    llm = FakeLLMClient()
    sandbox = FakeSandboxRunner()
    assert isinstance(llm, LLMClient)
    assert isinstance(sandbox, SandboxRunner)

    res = llm.complete("PROPOSER", [{"role": "user", "content": "hi"}])
    assert res.role == "PROPOSER"
    sb_res = sandbox.run("img", Patch(), "pytest", 10)
    assert sb_res.exit_code == 0


def test_factory_config_defaults() -> None:
    cfg = FactoryConfig(repo_url="https://example.com/repo", repo_sha="abc")
    assert cfg.budgets.max_retries_per_task == 2
    assert cfg.models.api_key_env == "NEBIUS_API_KEY"
