"""B12: EvalHarness — blind evaluation of WEAK and STRONG models and difficulty classification."""

from typing import Literal

from factory.b0 import (
    EvalResult,
    LLMClient,
    Patch,
    PathValidationError,
    SandboxInfraError,
    SandboxRunner,
    SchemaValidationError,
    SecurityPolicyError,
    Snapshot,
    TaskBundle,
)
from factory.b7 import SolutionGenerator


Difficulty = Literal["Easy", "Medium", "Hard", "Noisy", "Inconclusive"]


def classify_difficulty(weak: EvalResult, strong: EvalResult) -> Difficulty:
    """Classify task difficulty from completed WEAK and STRONG outcomes."""
    if (
        weak.status != "completed"
        or strong.status != "completed"
        or weak.resolved is None
        or strong.resolved is None
    ):
        return "Inconclusive"
    if weak.resolved and strong.resolved:
        return "Easy"
    if not weak.resolved and strong.resolved:
        return "Medium"
    if not weak.resolved and not strong.resolved:
        return "Hard"
    return "Noisy"


class EvalHarness:
    """Evaluates WEAK and STRONG solver roles on an accepted task and sanitized snapshot."""

    def __init__(self, llm: LLMClient, sandbox: SandboxRunner) -> None:
        self._llm = llm
        self._sandbox = sandbox
        self._solver = SolutionGenerator(llm)

    def evaluate(
        self,
        bundle: TaskBundle,
        snapshot: Snapshot,
        role: str,
        *,
        image: str = "python:3.12-slim",
        test_cmd: str = "pytest -q",
        timeout_s: int = 60,
        model_name: str = "",
    ) -> EvalResult:
        """Run blind evaluation for a single role (`WEAK` or `STRONG`)."""
        if bundle.spec is None or bundle.tests is None or not bundle.tests.files:
            return EvalResult(
                model=model_name,
                role=role,
                resolved=None,
                status="unattempted",
            )

        tokens = 0
        used_model = model_name
        try:
            patch, llm_res = self._solver.generate_with_usage(
                bundle.idea,
                bundle.spec,
                snapshot,
                role=role,
            )
            tokens = llm_res.tokens_in + llm_res.tokens_out
            used_model = llm_res.model or model_name
        except (PathValidationError, SecurityPolicyError):
            return EvalResult(
                model=used_model,
                role=role,
                resolved=None,
                attempts=1,
                tokens=tokens,
                status="blocked",
            )
        except SchemaValidationError:
            return EvalResult(
                model=used_model,
                role=role,
                resolved=False,
                attempts=1,
                tokens=tokens,
                status="completed",
            )

        merged_files: dict[str, str] = {}
        if bundle.stub_patch is not None:
            merged_files.update(bundle.stub_patch.files)
        merged_files.update(patch.files)
        merged_files.update(bundle.tests.files)
        overlay = Patch(files=merged_files)

        try:
            sb_res = self._sandbox.run(image, overlay, test_cmd, timeout_s)
        except SecurityPolicyError:
            return EvalResult(
                model=used_model,
                role=role,
                resolved=None,
                attempts=1,
                tokens=tokens,
                status="blocked",
            )
        except SandboxInfraError:
            return EvalResult(
                model=used_model,
                role=role,
                resolved=None,
                attempts=1,
                tokens=tokens,
                status="infra_failed",
            )

        if sb_res.infra_error is not None or sb_res.timed_out:
            return EvalResult(
                model=used_model,
                role=role,
                resolved=None,
                attempts=1,
                tokens=tokens,
                time_s=sb_res.duration_s,
                status="infra_failed",
            )

        expected = set(sb_res.expected_test_ids or bundle.tests.test_ids)
        actual = set(sb_res.actual_test_ids or sb_res.tests.keys())
        actual_bases = {tid.split("[", 1)[0] for tid in actual}
        all_expected_ran = bool(expected) and all(
            eid in actual or eid.split("[", 1)[0] in actual_bases for eid in expected
        )
        no_skipped_expected = all(
            sb_res.tests.get(tid) in (None, "passed")
            for tid in actual
            if any(tid == eid or tid.split("[", 1)[0] == eid for eid in expected)
        )
        resolved = sb_res.exit_code == 0 and all_expected_ran and no_skipped_expected

        return EvalResult(
            model=used_model,
            role=role,
            resolved=resolved,
            attempts=1,
            tokens=tokens,
            time_s=sb_res.duration_s,
            status="completed",
        )
