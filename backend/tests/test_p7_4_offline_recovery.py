"""P7.4 offline recovery regressions: test extras/groups, token accounting, and gate completeness."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from factory.b0.config import BudgetConfig, ModelConfig
from factory.b1.client import NebiusLLMClient
from factory.issue_pr.profile import resolve_repo_profile


def test_p74_profile_recognizes_optional_dependencies_and_dependency_groups(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
        '[project.optional-dependencies]\ntests = ["pytest>=8.0", "freezegun"]\n'
        '[dependency-groups]\ntests = ["pytest-cov"]\n',
        encoding="utf-8",
    )
    prof = resolve_repo_profile(tmp_path)
    assert prof.has_external_deps is True


def test_p74_client_estimates_tokens_when_provider_usage_missing_and_caps_max_tokens(monkeypatch: Any) -> None:
    captured_kwargs: list[dict[str, Any]] = []

    class _FakeCompletions:
        def create(self, **kwargs: Any) -> Any:
            captured_kwargs.append(kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))],
                usage=None,
            )

    client = NebiusLLMClient(
        model_config=ModelConfig(base_url="https://api.example.com/v1", api_key_env="NEBIUS_API_KEY", roles={"WRITER": "m"}),
        budget_config=BudgetConfig(max_calls=5, max_tokens=1000),
    )
    monkeypatch.setenv("NEBIUS_API_KEY", "sk-test")
    monkeypatch.setattr("openai.OpenAI", lambda **_kw: SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions())))

    res = client.complete("WRITER", [{"role": "user", "content": "hello world " * 10}])
    assert captured_kwargs[0]["max_tokens"] <= 1000
    assert res.tokens_in > 0
    assert res.tokens_out > 0
    assert client.tokens_used == res.tokens_in + res.tokens_out
