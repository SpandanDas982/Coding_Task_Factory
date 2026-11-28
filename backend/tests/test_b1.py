"""Unit tests for B1 NebiusLLMClient: protocol, SDK init, retries, budgets, record & replay."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel

from factory.b0.config import BudgetConfig, ModelConfig
from factory.b0.contracts import LLMClient
from factory.b0.errors import (
    BudgetExhaustedError,
    FactoryError,
    ReplayMismatchError,
    SchemaValidationError,
)
from factory.b1 import NebiusLLMClient
from factory.b1.client import DEFAULT_NEBIUS_BASE_URL


class _IdeaPayload(BaseModel):
    title: str
    score: float
    created_at: datetime | None = None


class _ClientError(RuntimeError):
    def __init__(self, msg: str, status_code: int) -> None:
        super().__init__(msg)
        self.status_code = status_code


class _FakeSDK:
    def __init__(
        self,
        chat_contents: list[str | None],
        vectors: list[tuple[int, list[float]]] | None = None,
        fail_first_n: int = 0,
        exc_to_raise: Exception | None = None,
        empty_choices: bool = False,
        empty_data: bool = False,
    ) -> None:
        self._chat_contents = list(chat_contents)
        self._vectors = vectors if vectors is not None else [(0, [0.1, 0.2])]
        self._fail_first_n = fail_first_n
        self._exc_to_raise = exc_to_raise
        self._empty_choices = empty_choices
        self._empty_data = empty_data
        self.chat_calls = 0
        self.embed_calls = 0
        self.last_chat_kwargs: dict[str, Any] = {}
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create_chat))
        self.embeddings = SimpleNamespace(create=self._create_embed)

    def _create_chat(self, **kwargs: Any) -> Any:
        self.last_chat_kwargs = kwargs
        self.chat_calls += 1
        if self._exc_to_raise is not None:
            raise self._exc_to_raise
        if self.chat_calls <= self._fail_first_n:
            raise _ClientError("rate limited", status_code=429)
        if self._empty_choices:
            return SimpleNamespace(choices=[])
        content = self._chat_contents[(self.chat_calls - 1) % len(self._chat_contents)]
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
        )

    def _create_embed(self, **kwargs: Any) -> Any:
        self.embed_calls += 1
        if self._exc_to_raise is not None:
            raise self._exc_to_raise
        if self.embed_calls <= self._fail_first_n:
            raise RuntimeError("transient embed error")
        if self._empty_data:
            return SimpleNamespace(data=[])
        data = [SimpleNamespace(index=idx, embedding=v) for idx, v in self._vectors]
        return SimpleNamespace(data=data, usage=SimpleNamespace(total_tokens=8))


def _models(base_url: str = "https://api.tokenfactory.nebius.com/v1/") -> ModelConfig:
    return ModelConfig(
        base_url=base_url,
        roles={"PROPOSER": "meta-llama/Llama-3.3-70B-Instruct", "EMBED": "BAAI/bge-en-icl"},
    )


def test_b1_conforms_to_protocol_and_records_and_replays_duplicate_requests(tmp_path: Path) -> None:
    journal = tmp_path / "llm.jsonl"
    sdk = _FakeSDK(
        [
            '{"title": "Fix tax", "score": 0.9, "created_at": "2026-11-28T00:00:00Z"}',
            '{"title": "Fix tax 2", "score": 0.8}',
            "plain",
        ],
        vectors=[(1, [0.9, 0.1]), (0, [0.25, 0.75])],
    )
    client = NebiusLLMClient(_models(), journal_path=journal, sdk_client=sdk)
    assert isinstance(client, LLMClient)

    res1 = client.complete("PROPOSER", [{"role": "user", "content": "propose"}], schema=_IdeaPayload)
    assert sdk.last_chat_kwargs["response_format"] == {"type": "json_object"}
    res1_dup = client.complete("PROPOSER", [{"role": "user", "content": "propose"}], schema=_IdeaPayload)
    res2 = client.complete("PROPOSER", [{"role": "user", "content": "plain"}])
    assert "response_format" not in sdk.last_chat_kwargs
    emb1 = client.embed("EMBED", ["first", "second"])
    assert emb1.vectors == [[0.25, 0.75], [0.9, 0.1]]
    assert client.call_count == 4
    assert client.tokens_used == 53

    replay_sdk = _FakeSDK(["should-not-be-called"])
    replay = NebiusLLMClient(_models(), journal_path=journal, replay_mode=True, sdk_client=replay_sdk)
    assert replay.complete("PROPOSER", [{"role": "user", "content": "propose"}], schema=_IdeaPayload) == res1
    assert replay.complete("PROPOSER", [{"role": "user", "content": "propose"}], schema=_IdeaPayload) == res1_dup
    assert replay.complete("PROPOSER", [{"role": "user", "content": "plain"}]) == res2
    assert replay.embed("EMBED", ["first", "second"]) == emb1
    assert replay.call_count == 4
    assert replay.tokens_used == 53
    assert replay_sdk.chat_calls == 0
    assert replay_sdk.embed_calls == 0


def test_b1_replay_mismatches_schema_replay_and_replay_budgets(tmp_path: Path) -> None:
    with pytest.raises(ReplayMismatchError):
        NebiusLLMClient(_models(), journal_path=tmp_path / "missing.jsonl", replay_mode=True)

    journal = tmp_path / "llm.jsonl"
    sdk = _FakeSDK(["plain text"])
    client = NebiusLLMClient(_models(), journal_path=journal, sdk_client=sdk)
    client.complete("PROPOSER", [{"role": "user", "content": "a"}])

    # Request hash mismatch
    with pytest.raises(ReplayMismatchError):
        NebiusLLMClient(_models(), journal_path=journal, replay_mode=True).complete(
            "PROPOSER", [{"role": "user", "content": "DIFFERENT"}]
        )
    # Kind mismatch
    with pytest.raises(ReplayMismatchError):
        NebiusLLMClient(_models(), journal_path=journal, replay_mode=True).embed("EMBED", ["a"])

    # Sequence mismatch & corrupt result payload
    bad_seq = tmp_path / "bad_seq.jsonl"
    bad_seq.write_text(json.dumps({"call_index": 5, "kind": "complete", "request_hash": "x", "result": {}}) + "\n", encoding="utf-8")
    with pytest.raises(ReplayMismatchError):
        NebiusLLMClient(_models(), journal_path=bad_seq, replay_mode=True).complete("PROPOSER", [{"role": "user", "content": "a"}])

    bad_res = tmp_path / "bad_res.jsonl"
    entry = json.loads(journal.read_text(encoding="utf-8").splitlines()[0])
    entry["result"] = {"bad": "shape"}
    bad_res.write_text(json.dumps(entry) + "\n", encoding="utf-8")
    with pytest.raises(ReplayMismatchError):
        NebiusLLMClient(_models(), journal_path=bad_res, replay_mode=True).complete("PROPOSER", [{"role": "user", "content": "a"}])

    # Replay budget enforcement
    with pytest.raises(BudgetExhaustedError):
        NebiusLLMClient(
            _models(),
            budget_config=BudgetConfig(max_calls=10, max_tokens=5),
            journal_path=journal,
            replay_mode=True,
        ).complete("PROPOSER", [{"role": "user", "content": "a"}])

    # Schema error replay parity & past-end miss
    schema_journal = tmp_path / "schema_llm.jsonl"
    with pytest.raises(SchemaValidationError):
        NebiusLLMClient(_models(), journal_path=schema_journal, sdk_client=_FakeSDK(["not json"])).complete(
            "PROPOSER", [{"role": "user", "content": "a"}], schema=_IdeaPayload
        )
    replay_schema = NebiusLLMClient(_models(), journal_path=schema_journal, replay_mode=True)
    with pytest.raises(SchemaValidationError):
        replay_schema.complete("PROPOSER", [{"role": "user", "content": "a"}], schema=_IdeaPayload)
    with pytest.raises(ReplayMismatchError):
        replay_schema.complete("PROPOSER", [{"role": "user", "content": "extra"}])

    # Corrupt JSON / non-object line in journal
    bad_json = tmp_path / "bad_json.jsonl"
    bad_json.write_text("{bad\n", encoding="utf-8")
    with pytest.raises(ReplayMismatchError):
        NebiusLLMClient(_models(), journal_path=bad_json, replay_mode=True)

    bad_obj = tmp_path / "bad_obj.jsonl"
    bad_obj.write_text("[1, 2]\n", encoding="utf-8")
    with pytest.raises(ReplayMismatchError):
        NebiusLLMClient(_models(), journal_path=bad_obj, replay_mode=True)


def test_b1_retries_backoff_non_retryable_and_empty_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("factory.b1.client.time.sleep", lambda s: sleeps.append(s))

    sdk_429 = _FakeSDK(["ok"], fail_first_n=1)
    client_429 = NebiusLLMClient(_models(), max_retries=1, backoff_base_s=0.1, sdk_client=sdk_429)
    assert client_429.complete("PROPOSER", [{"role": "user", "content": "hi"}]).content == "ok"
    assert sdk_429.chat_calls == 2
    assert sleeps == [0.1]

    sdk_embed_retry = _FakeSDK(["ok"], fail_first_n=1)
    assert NebiusLLMClient(_models(), max_retries=1, backoff_base_s=0.0, sdk_client=sdk_embed_retry).embed("EMBED", ["hi"]).vectors == [[0.1, 0.2]]
    assert sdk_embed_retry.embed_calls == 2

    sdk_exhaust = _FakeSDK(["ok"], fail_first_n=5)
    with pytest.raises(FactoryError):
        NebiusLLMClient(_models(), max_retries=1, backoff_base_s=0.0, sdk_client=sdk_exhaust).complete("PROPOSER", [{"role": "user", "content": "hi"}])

    sdk_401 = _FakeSDK(["ok"], exc_to_raise=_ClientError("bad auth", status_code=401))
    with pytest.raises(FactoryError):
        NebiusLLMClient(_models(), max_retries=2, backoff_base_s=0.0, sdk_client=sdk_401).complete("PROPOSER", [{"role": "user", "content": "hi"}])
    assert sdk_401.chat_calls == 1

    sdk_val = _FakeSDK(["ok"], exc_to_raise=ValueError("bad arg"))
    with pytest.raises(FactoryError):
        NebiusLLMClient(_models(), max_retries=2, backoff_base_s=0.0, sdk_client=sdk_val).complete("PROPOSER", [{"role": "user", "content": "hi"}])
    assert sdk_val.chat_calls == 1

    with pytest.raises(FactoryError):
        NebiusLLMClient(_models(), sdk_client=_FakeSDK([None])).complete("PROPOSER", [{"role": "user", "content": "hi"}])
    with pytest.raises(FactoryError):
        NebiusLLMClient(_models(), sdk_client=_FakeSDK([], empty_choices=True)).complete("PROPOSER", [{"role": "user", "content": "hi"}])
    with pytest.raises(FactoryError):
        NebiusLLMClient(_models(), sdk_client=_FakeSDK([], empty_data=True)).embed("EMBED", ["hi"])
    with pytest.raises(FactoryError):
        NebiusLLMClient(_models(), sdk_client=_FakeSDK([])).embed("EMBED", [])
    with pytest.raises(FactoryError):
        NebiusLLMClient(_models(), sdk_client=_FakeSDK([], vectors=[(0, [0.1])])).embed("EMBED", ["a", "b"])
    with pytest.raises(SchemaValidationError):
        NebiusLLMClient(_models(), sdk_client=_FakeSDK(["[1, 2]"])).complete("PROPOSER", [{"role": "user", "content": "hi"}], schema=dict)
    with pytest.raises(FactoryError):
        NebiusLLMClient(_models()).complete("UNKNOWN_ROLE", [{"role": "user", "content": "hi"}])


def test_b1_sdk_client_init_and_budget_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NEBIUS_API_KEY", raising=False)
    with pytest.raises(FactoryError):
        NebiusLLMClient(_models())._get_sdk_client()

    captured: dict[str, Any] = {}

    class _FakeOpenAI:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

    monkeypatch.setenv("NEBIUS_API_KEY", "test-secret")
    monkeypatch.setattr("openai.OpenAI", _FakeOpenAI)
    NebiusLLMClient(_models(base_url=""), timeout_s=30.0)._get_sdk_client()
    assert captured["base_url"] == DEFAULT_NEBIUS_BASE_URL
    assert captured["timeout"] == 30.0
    assert captured["max_retries"] == 0

    sdk = _FakeSDK(["ok"])
    client_calls = NebiusLLMClient(_models(), budget_config=BudgetConfig(max_calls=1, max_tokens=100), sdk_client=sdk)
    client_calls.complete("PROPOSER", [{"role": "user", "content": "1"}])
    with pytest.raises(BudgetExhaustedError):
        client_calls.complete("PROPOSER", [{"role": "user", "content": "2"}])
    assert sdk.chat_calls == 1

    sdk_tok = _FakeSDK(["ok"])
    client_tok = NebiusLLMClient(_models(), budget_config=BudgetConfig(max_calls=10, max_tokens=5), sdk_client=sdk_tok)
    with pytest.raises(BudgetExhaustedError):
        client_tok.complete("PROPOSER", [{"role": "user", "content": "hi"}])
    with pytest.raises(BudgetExhaustedError):
        client_tok.embed("EMBED", ["hello"])
    assert sdk_tok.embed_calls == 0


def test_b1_retries_empty_or_missing_content() -> None:
    sdk = _FakeSDK(["", None, "recovered"])
    client = NebiusLLMClient(_models(), max_retries=2, backoff_base_s=0.0, sdk_client=sdk)
    res = client.complete("PROPOSER", [{"role": "user", "content": "hi"}])
    assert res.content == "recovered"
    assert sdk.chat_calls == 3
