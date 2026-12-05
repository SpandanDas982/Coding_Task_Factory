"""B1 LLMClient implementation: Nebius Token Factory, schema validation, budgets, record/replay."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from factory.b0.config import BudgetConfig, ModelConfig
from factory.b0.errors import (
    BudgetExhaustedError,
    FactoryError,
    ReplayMismatchError,
    SchemaValidationError,
)
from factory.b0.schemas import EmbedResult, LLMResult

DEFAULT_NEBIUS_BASE_URL = "https://api.tokenfactory.nebius.com/v1/"


def canonical_request_hash(payload: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash of a canonical JSON request payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _is_retryable_error(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int):
        return status_code in (408, 429) or status_code >= 500
    if isinstance(exc, (TypeError, ValueError, KeyError, AttributeError)):
        return False
    return True


class NebiusLLMClient:
    """B1 LLMClient supporting Nebius Token Factory, budgets, and llm.jsonl record/replay."""

    def __init__(
        self,
        model_config: ModelConfig,
        budget_config: BudgetConfig | None = None,
        journal_path: Path | None = None,
        replay_mode: bool = False,
        max_retries: int = 2,
        timeout_s: float = 360.0,
        backoff_base_s: float = 0.25,
        sdk_client: Any | None = None,
    ) -> None:
        self._models = model_config
        self._budgets = budget_config or BudgetConfig()
        self._journal_path = journal_path
        self._replay_mode = replay_mode
        self._max_retries = max(0, max_retries)
        self._timeout_s = timeout_s
        self._backoff_base_s = max(0.0, backoff_base_s)
        self._sdk_client = sdk_client
        self._deadline: float | None = None

        self._call_index = 0
        self._tokens_used = 0
        self._role_tokens: dict[str, int] = {}
        self._role_durations: dict[str, float] = {}
        self._provider_time_s = 0.0
        self._journal_initialized = False
        self._replay_entries: list[dict[str, Any]] = []
        if self._replay_mode:
            self._replay_entries = self._load_journal()

    @property
    def call_count(self) -> int:
        return self._call_index

    @property
    def tokens_used(self) -> int:
        return self._tokens_used

    @property
    def role_tokens(self) -> dict[str, int]:
        return dict(self._role_tokens)

    @property
    def role_durations(self) -> dict[str, float]:
        return dict(self._role_durations)

    @property
    def provider_time_s(self) -> float:
        return self._provider_time_s

    def assert_fully_consumed(self) -> None:
        """Verify replay consumed every recorded entry in order without trailing entries."""
        if not self._replay_mode:
            return
        if self._call_index != len(self._replay_entries):
            raise ReplayMismatchError(
                f"Replay journal not fully consumed: consumed {self._call_index} of {len(self._replay_entries)} entries"
            )

    def _resolve_model(self, role: str) -> str:
        model = self._models.roles.get(role)
        if not model:
            raise FactoryError(f"No model configured for role: {role!r}")
        return model

    def _get_sdk_client(self) -> Any:
        if self._sdk_client is not None:
            return self._sdk_client
        from openai import OpenAI

        api_key = os.getenv(self._models.api_key_env, "")
        if not api_key:
            raise FactoryError(f"Missing API key in env var {self._models.api_key_env!r}")
        base_url = self._models.base_url or DEFAULT_NEBIUS_BASE_URL
        self._sdk_client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=self._timeout_s,
            max_retries=0,
        )
        return self._sdk_client

    def _load_journal(self) -> list[dict[str, Any]]:
        if self._journal_path is None or not self._journal_path.exists():
            raise ReplayMismatchError(f"Replay journal not found: {self._journal_path}")
        entries: list[dict[str, Any]] = []
        for line_no, raw in enumerate(
            self._journal_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if not raw.strip():
                continue
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ReplayMismatchError(
                    f"Corrupt journal entry at line {line_no}: {exc}"
                ) from exc
            if not isinstance(parsed, dict):
                raise ReplayMismatchError(
                    f"Corrupt journal entry at line {line_no}: expected JSON object"
                )
            entries.append(parsed)
        return entries

    def _append_journal(self, entry: dict[str, Any]) -> None:
        if self._journal_path is None:
            return
        self._journal_path.parent.mkdir(parents=True, exist_ok=True)
        mode = "a" if self._journal_initialized else "w"
        self._journal_initialized = True
        line = json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n"
        with self._journal_path.open(mode, encoding="utf-8") as fh:
            fh.write(line)

    def _check_budget_before_call(self) -> None:
        if self._call_index >= self._budgets.max_calls:
            raise BudgetExhaustedError(
                f"LLM call budget exhausted ({self._call_index}/{self._budgets.max_calls})"
            )
        if self._tokens_used >= self._budgets.max_tokens:
            raise BudgetExhaustedError(
                f"LLM token budget exhausted ({self._tokens_used}/{self._budgets.max_tokens})"
            )

    def _record_usage(self, tokens_in: int, tokens_out: int) -> None:
        self._call_index += 1
        self._tokens_used += max(0, tokens_in) + max(0, tokens_out)

    def _enforce_post_call_budget(self) -> None:
        if self._tokens_used > self._budgets.max_tokens:
            raise BudgetExhaustedError(
                f"LLM token budget exceeded ({self._tokens_used}/{self._budgets.max_tokens})"
            )

    def set_deadline(self, deadline: float | None) -> None:
        """Set a monotonic wall-time deadline for subsequent LLM calls."""
        self._deadline = deadline

    def _call_with_retry(self, fn: Callable[[], Any]) -> Any:
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            if self._deadline is not None and time.monotonic() > self._deadline:
                raise FactoryError("LLM call aborted: wall-time budget exceeded")
            try:
                return fn()
            except Exception as exc:
                if not _is_retryable_error(exc):
                    raise FactoryError(f"Non-retryable LLM client error: {exc}") from exc
                last_error = exc
                if attempt < self._max_retries and self._backoff_base_s > 0:
                    delay = self._backoff_base_s * (2**attempt)
                    if self._deadline is not None:
                        remaining = self._deadline - time.monotonic()
                        if remaining <= 0:
                            raise FactoryError("LLM call aborted: wall-time budget exceeded") from exc
                        delay = min(delay, remaining)
                    time.sleep(delay)
        raise FactoryError(f"LLM SDK call failed after retries: {last_error}") from last_error

    def _next_replay_entry(self, kind: str, req_hash: str) -> dict[str, Any]:
        idx = self._call_index
        if idx >= len(self._replay_entries):
            raise ReplayMismatchError(
                f"Replay miss at call_index={idx} (journal has {len(self._replay_entries)} entries)"
            )
        entry = self._replay_entries[idx]
        if entry.get("call_index") != idx:
            raise ReplayMismatchError(
                f"Replay sequence mismatch: expected {idx}, got {entry.get('call_index')}"
            )
        if entry.get("kind") != kind:
            raise ReplayMismatchError(
                f"Replay kind mismatch at {idx}: expected {kind!r}, got {entry.get('kind')!r}"
            )
        if entry.get("request_hash") != req_hash:
            raise ReplayMismatchError(
                f"Replay request_hash mismatch at {idx}: expected {req_hash}, got {entry.get('request_hash')}"
            )
        return entry

    def complete(
        self,
        role: str,
        messages: list[dict[str, str]],
        schema: type[Any] | None = None,
    ) -> LLMResult:
        model = self._resolve_model(role)
        schema_name = getattr(schema, "__name__", str(schema)) if schema is not None else None
        req_hash = canonical_request_hash(
            {"kind": "complete", "role": role, "model": model, "messages": messages, "schema": schema_name}
        )

        if self._replay_mode:
            self._check_budget_before_call()
            entry = self._next_replay_entry("complete", req_hash)
            try:
                result = LLMResult.model_validate(entry["result"])
            except (KeyError, TypeError, ValidationError) as exc:
                raise ReplayMismatchError(f"Corrupt replay result at {self._call_index}: {exc}") from exc
            self._record_usage(result.tokens_in, result.tokens_out)
            self._role_tokens[role] = self._role_tokens.get(role, 0) + result.tokens_in + result.tokens_out
            parsed = _validate_schema_output(result.content, schema)
            result = result.model_copy(update={"parsed": parsed})
            self._enforce_post_call_budget()
            return result

        self._check_budget_before_call()
        client = self._get_sdk_client()
        api_messages = list(messages)
        if schema is not None and hasattr(schema, "model_json_schema"):
            schema_json = json.dumps(schema.model_json_schema(), separators=(",", ":"))
            api_messages = [
                *api_messages,
                {
                    "role": "system",
                    "content": f"Return ONLY valid JSON matching this JSON Schema: {schema_json}",
                },
            ]
        est_in = max(1, (sum(len(str(m.get("content", ""))) for m in api_messages) + (512 if schema is not None else 0)) // 3)
        if self._tokens_used + est_in >= self._budgets.max_tokens:
            raise BudgetExhaustedError(
                f"LLM token budget insufficient for request (used={self._tokens_used}, est_in={est_in}, max={self._budgets.max_tokens})"
            )
        remaining_out = max(1, self._budgets.max_tokens - self._tokens_used - est_in)
        kwargs: dict[str, Any] = {"model": model, "messages": api_messages, "max_tokens": min(32768, remaining_out)}
        if schema is not None:
            kwargs["response_format"] = {"type": "json_object"}

        def _invoke() -> tuple[Any, str]:
            response = client.chat.completions.create(**kwargs)
            choices = getattr(response, "choices", None)
            if not choices:
                raise RuntimeError("LLM response contained no choices")
            message = getattr(choices[0], "message", None)
            text = getattr(message, "content", None) if message is not None else None
            if not isinstance(text, str) or not text.strip():
                raise RuntimeError("LLM response message content is missing or empty")
            return response, text

        t0 = time.monotonic()
        resp, content = self._call_with_retry(_invoke)
        call_dur = time.monotonic() - t0
        self._provider_time_s += call_dur
        self._role_durations[role] = self._role_durations.get(role, 0.0) + call_dur

        usage = getattr(resp, "usage", None)
        raw_in = getattr(usage, "prompt_tokens", None) if usage is not None else None
        raw_out = getattr(usage, "completion_tokens", None) if usage is not None else None
        if isinstance(raw_in, int) and raw_in > 0 and isinstance(raw_out, int) and raw_out > 0:
            tokens_in, tokens_out = raw_in, raw_out
        else:
            tokens_in = est_in
            tokens_out = max(1, len(content) // 3)

        idx = self._call_index
        self._record_usage(tokens_in, tokens_out)
        self._role_tokens[role] = self._role_tokens.get(role, 0) + tokens_in + tokens_out

        result = LLMResult(
            role=role,
            model=model,
            content=content,
            parsed=None,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            call_index=idx,
            request_hash=req_hash,
        )
        try:
            parsed = _validate_schema_output(content, schema)
            result = result.model_copy(update={"parsed": parsed})
        finally:
            self._append_journal(
                {
                    "call_index": idx,
                    "kind": "complete",
                    "request_hash": req_hash,
                    "result": result.model_dump(mode="json"),
                }
            )

        self._enforce_post_call_budget()
        return result

    def embed(self, role: str, texts: list[str]) -> EmbedResult:
        if not texts:
            raise FactoryError("embed() requires at least one text")
        model = self._resolve_model(role)
        req_hash = canonical_request_hash(
            {"kind": "embed", "role": role, "model": model, "texts": texts}
        )

        if self._replay_mode:
            self._check_budget_before_call()
            entry = self._next_replay_entry("embed", req_hash)
            try:
                result = EmbedResult.model_validate(entry["result"])
            except (KeyError, TypeError, ValidationError) as exc:
                raise ReplayMismatchError(f"Corrupt replay result at {self._call_index}: {exc}") from exc
            self._record_usage(result.tokens_in, 0)
            self._enforce_post_call_budget()
            return result

        self._check_budget_before_call()
        client = self._get_sdk_client()
        resp = self._call_with_retry(lambda: client.embeddings.create(model=model, input=texts))
        data = getattr(resp, "data", None)
        if not data:
            raise FactoryError("LLM embedding response contained no data")
        ordered = sorted(data, key=lambda item: getattr(item, "index", 0))
        vectors = [list(item.embedding) for item in ordered]
        if len(vectors) != len(texts):
            raise FactoryError(
                f"LLM embedding count mismatch: expected {len(texts)}, got {len(vectors)}"
            )
        usage = getattr(resp, "usage", None)
        tokens_in = int(
            (getattr(usage, "prompt_tokens", None) or getattr(usage, "total_tokens", 0) or 0)
        )

        idx = self._call_index
        self._record_usage(tokens_in, 0)

        result = EmbedResult(
            role=role,
            model=model,
            vectors=vectors,
            tokens_in=tokens_in,
            call_index=idx,
            request_hash=req_hash,
        )
        self._append_journal(
            {
                "call_index": idx,
                "kind": "embed",
                "request_hash": req_hash,
                "result": result.model_dump(mode="json"),
            }
        )
        self._enforce_post_call_budget()
        return result


def _validate_schema_output(content: str, schema: type[Any] | None) -> dict[str, Any] | None:
    if schema is None:
        return None
    try:
        raw = json.loads(content)
    except json.JSONDecodeError as exc:
        raise SchemaValidationError(f"LLM output is not valid JSON: {exc}") from exc

    if isinstance(schema, type) and issubclass(schema, BaseModel):
        try:
            validated = schema.model_validate(raw)
        except ValidationError as exc:
            raise SchemaValidationError(f"LLM output failed {schema.__name__}: {exc}") from exc
        return validated.model_dump(mode="json")

    if not isinstance(raw, dict):
        raise SchemaValidationError("LLM JSON output must be an object")
    return raw
