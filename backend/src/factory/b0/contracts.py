"""Protocol interfaces for dependency injection across blocks."""

from typing import Any, Protocol, runtime_checkable

from .schemas import (
    DiffReport,
    EmbedResult,
    LLMResult,
    Patch,
    RunManifest,
    RunSummary,
    SandboxResult,
    TaskBundle,
    VerificationResult,
)


@runtime_checkable
class LLMClient(Protocol):
    """Interface for inference and embedding calls (implemented by B1)."""

    def complete(
        self,
        role: str,
        messages: list[dict[str, str]],
        schema: type[Any] | None = None,
    ) -> LLMResult: ...

    def embed(self, role: str, texts: list[str]) -> EmbedResult: ...


@runtime_checkable
class SandboxRunner(Protocol):
    """Interface for isolated code execution (implemented by B2)."""

    def run(
        self,
        image: str,
        overlay: Patch,
        cmd: str,
        timeout_s: int,
    ) -> SandboxResult: ...


@runtime_checkable
class Store(Protocol):
    """Interface for JSON artifact persistence and passport verification (implemented by B11)."""

    def save_task(self, bundle: TaskBundle) -> None: ...

    def save_run(self, manifest: RunManifest, summary: RunSummary) -> None: ...

    def list_runs(self) -> list[str]: ...

    def load_run(self, run_id: str) -> RunSummary: ...

    def load_task(self, run_id: str, task_id: str) -> TaskBundle: ...

    def diff_runs(self, a: str, b: str) -> DiffReport: ...

    def verify_passport(self, path: str) -> VerificationResult: ...
