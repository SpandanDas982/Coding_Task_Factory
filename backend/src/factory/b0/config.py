"""Configuration models for runs, budgets, and model roles."""

from typing import Literal

from pydantic import BaseModel, Field


class BudgetConfig(BaseModel):
    """Hard limits for a factory run."""

    max_calls: int = 100
    max_tokens: int = 500_000
    max_wall_time_s: int = 1800
    max_sandbox_ops: int = 200
    max_retries_per_task: int = 2


class ModelConfig(BaseModel):
    """Model IDs mapped by role; discovered/configured, never hardcoded."""

    base_url: str = ""
    api_key_env: str = "NEBIUS_API_KEY"
    roles: dict[str, str] = Field(default_factory=dict)


class FactoryConfig(BaseModel):
    """Top-level configuration for a Coding Task Factory run."""

    repo_url: str
    repo_sha: str
    task_type: Literal["A", "B"] = "B"
    tasks: int = 12
    replay_mode: bool = False
    source_run_id: str | None = None
    budgets: BudgetConfig = Field(default_factory=BudgetConfig)
    models: ModelConfig = Field(default_factory=ModelConfig)
