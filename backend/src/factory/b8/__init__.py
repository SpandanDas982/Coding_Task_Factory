"""B8: TestGenerator and Repair — independent hidden test generation and witness-driven repair."""

import ast
import json
from pydantic import ValidationError

from factory.b0 import (
    LLMClient,
    PathValidationError,
    SchemaValidationError,
    Snapshot,
    TaskIdea,
    TaskSpec,
    TestSuite,
    Witness,
    validate_relative_path,
)


def _parse_suite(raw_content: str, parsed: dict | None) -> TestSuite:
    data = parsed
    if data is None:
        try:
            data = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            raise SchemaValidationError(f"Invalid JSON from TEST_WRITER: {exc}") from exc
    try:
        suite = TestSuite.model_validate(data)
    except ValidationError as exc:
        raise SchemaValidationError(f"Invalid TestSuite payload: {exc}") from exc

    if not suite.files:
        raise SchemaValidationError("TestSuite.files must not be empty")

    validated_files: dict[str, str] = {}
    for raw_path, content in suite.files.items():
        norm = validate_relative_path(
            raw_path,
            protected_prefixes=(".git/", ".github/"),
        )
        if not norm.startswith("tests/"):
            raise PathValidationError(f"Test files must live under 'tests/': {norm!r}")
        try:
            ast.parse(content)
        except SyntaxError as exc:
            raise SchemaValidationError(f"Generated test file {norm!r} has invalid syntax: {exc}") from exc
        validated_files[norm] = content

    return suite.model_copy(update={"files": validated_files})


class TestGenerator:
    """Generates hidden pytest suites independently from frozen specs and repairs them from witnesses."""

    __test__ = False

    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    def generate(
        self,
        idea: TaskIdea,
        spec: TaskSpec,
        snapshot: Snapshot,
        feedback: str | None = None,
    ) -> TestSuite:
        """Generate a TestSuite from the frozen spec and sanitized snapshot (never sees reference)."""
        messages = [
            {
                "role": "system",
                "content": (
                    "Write independent pytest tests covering all requirements and edge_cases in TaskSpec. "
                    "Return a JSON TestSuite with files, test_ids, and requirement_map."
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
        result = self._llm.complete("TEST_WRITER", messages, schema=TestSuite)
        try:
            return _parse_suite(result.content, result.parsed)
        except SchemaValidationError as exc:
            repair_messages = [
                *messages,
                {"role": "assistant", "content": result.content or "{}"},
                {
                    "role": "user",
                    "content": (
                        f"Your previous TestSuite output failed validation: {exc}. "
                        "Fix ONLY the syntax or JSON schema issue and return a valid JSON TestSuite "
                        "with files under 'tests/', test_ids, and requirement_map."
                    ),
                },
            ]
            repaired = self._llm.complete("TEST_WRITER", repair_messages, schema=TestSuite)
            return _parse_suite(repaired.content, repaired.parsed)

    def repair(
        self,
        spec: TaskSpec,
        suite: TestSuite,
        witness: Witness,
        feedback: str | None = None,
    ) -> tuple[TestSuite, dict[str, str]]:
        """Repair a TestSuite using a qualified G4 Witness without changing reference code."""
        if witness.qualification_status != "qualified":
            raise ValueError(
                f"Cannot repair from non-qualified witness: {witness.qualification_status!r}"
            )

        messages = [
            {
                "role": "system",
                "content": (
                    "Add or update tests in TestSuite so the spec-violating Witness fails. "
                    "Preserve all existing tests. Do not invent requirements outside TaskSpec. "
                    "Return a JSON TestSuite."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "spec": spec.model_dump(),
                        "existing_suite": suite.model_dump(),
                        "witness": witness.model_dump(),
                        "feedback": feedback,
                    }
                ),
            },
        ]
        result = self._llm.complete("TEST_WRITER", messages, schema=TestSuite)
        repaired = _parse_suite(result.content, result.parsed)

        repaired_short = {tid.split("::")[-1] for tid in repaired.test_ids}
        missing_existing = [
            tid for tid in suite.test_ids if tid not in repaired.test_ids and tid.split("::")[-1] not in repaired_short
        ]
        if missing_existing:
            raise SchemaValidationError(
                f"Repaired TestSuite dropped existing tests: {sorted(missing_existing)}"
            )
        mapped_for_req = repaired.requirement_map.get(witness.requirement_id, [])
        if not mapped_for_req:
            raise SchemaValidationError(
                f"Repaired TestSuite must map witness requirement {witness.requirement_id!r}"
            )

        provenance = {
            "origin": "arena_repair",
            "witness_requirement_id": witness.requirement_id,
            "alternative_hash": witness.alternative_hash,
        }
        return repaired, provenance
