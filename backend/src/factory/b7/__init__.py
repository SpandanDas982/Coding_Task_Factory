"""B7: SolutionGenerator — Type A reference extraction and Type B independent solution generation."""

import json
from pydantic import ValidationError

from factory.b0 import (
    LLMClient,
    LLMResult,
    Patch,
    PathValidationError,
    SchemaValidationError,
    Snapshot,
    TaskIdea,
    TaskSpec,
    validate_patch_paths,
)


def _parse_patch(raw_content: str, parsed: dict | None) -> Patch:
    data = parsed
    if data is None:
        try:
            data = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            raise SchemaValidationError(f"Invalid JSON from solver: {exc}") from exc
    try:
        return Patch.model_validate(data)
    except ValidationError as exc:
        raise SchemaValidationError(f"Invalid Patch payload: {exc}") from exc


class SolutionGenerator:
    """Generates full-file Patch solutions without seeing hidden tests."""

    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    def extract_type_a_reference(
        self,
        spec: TaskSpec,
        original_files: dict[str, str],
    ) -> Patch:
        """Trusted path for Type A: extract reference Patch from original repository files."""
        if not spec.allowed_paths:
            raise SchemaValidationError("TaskSpec.allowed_paths must not be empty")

        missing = [p for p in spec.allowed_paths if p not in original_files]
        if missing:
            raise KeyError(f"Missing original files for allowed_paths: {missing}")

        selected = {path: original_files[path] for path in spec.allowed_paths}
        patch = Patch(files=selected)
        validate_patch_paths(patch, allowlist=spec.allowed_paths)
        return patch

    def generate(
        self,
        idea: TaskIdea,
        spec: TaskSpec,
        snapshot: Snapshot,
        role: str = "SOLVER_A",
        feedback: str | None = None,
    ) -> Patch:
        """Generate an independent full-file Patch from the frozen spec and sanitized snapshot."""
        patch, _ = self.generate_with_usage(idea, spec, snapshot, role=role, feedback=feedback)
        return patch

    def generate_with_usage(
        self,
        idea: TaskIdea,
        spec: TaskSpec,
        snapshot: Snapshot,
        role: str = "SOLVER_A",
        feedback: str | None = None,
    ) -> tuple[Patch, LLMResult]:
        """Generate an independent full-file Patch and return it with the raw LLMResult metadata."""
        if not spec.allowed_paths:
            raise SchemaValidationError("TaskSpec.allowed_paths must not be empty")

        messages = [
            {
                "role": "system",
                "content": (
                    "Implement the TaskSpec using only the allowed_paths. "
                    "Return a JSON Patch object mapping file paths to complete file contents."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "idea": idea.model_dump(exclude={"candidate"}),
                        "spec": spec.model_dump(),
                        "snapshot": snapshot.model_dump(),
                        "feedback": feedback,
                    }
                ),
            },
        ]
        last_err: Exception | None = None
        patch = Patch(files={})
        result: LLMResult | None = None
        for attempt in range(2):
            result = self._llm.complete(role, messages, schema=Patch)
            try:
                patch = _parse_patch(result.content, result.parsed)
                if not patch.files:
                    raise SchemaValidationError("Generated Patch must not be empty")
                validate_patch_paths(patch, allowlist=spec.allowed_paths)
                return patch, result
            except (SchemaValidationError, PathValidationError) as exc:
                last_err = exc
                if attempt == 0:
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"Previous response was invalid ({type(exc).__name__}: {exc}). "
                                f"Return a valid JSON Patch with ONLY these allowed_paths keys: {spec.allowed_paths}."
                            ),
                        }
                    )
        assert last_err is not None
        raise last_err
