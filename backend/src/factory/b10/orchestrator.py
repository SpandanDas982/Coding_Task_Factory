"""B10 Orchestrator: state machine, retry routing, global budgets, and persistence."""

from __future__ import annotations

import hashlib
import inspect
import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Literal

from factory.b0.config import FactoryConfig
from factory.b0.contracts import Store
from factory.b0.errors import (
    BudgetExhaustedError,
    FactoryError,
    ReplayMismatchError,
    SandboxInfraError,
    SecurityPolicyError,
)
from factory.b0.schemas import (
    Candidate,
    EvalResult,
    GateResult,
    RunManifest,
    RunSummary,
    TaskBundle,
    TaskIdea,
)

RetryTarget = Literal["candidate", "idea", "spec", "reject"]

_BLOCKING_ERRORS = (
    BudgetExhaustedError,
    ReplayMismatchError,
    SecurityPolicyError,
)


_REQUIRED_GATES = ("G1", "G2", "G3", "G4", "G5", "G6", "G7")


_LOGGER = logging.getLogger(__name__)


def _all_gates_accepted(task_type: str, gate_results: list[GateResult]) -> bool:
    """Return True only when the full G1-G7 verdict set passes (G2 skip allowed for Type A)."""
    if not gate_results:
        return False
    if any(g.verdict in ("fail", "error") for g in gate_results):
        return False
    by_gate = {g.gate: g.verdict for g in gate_results}
    for gate in _REQUIRED_GATES:
        verdict = by_gate.get(gate)
        if verdict is None:
            return False
        if verdict == "skip" and not (gate == "G2" and task_type == "A"):
            return False
        if verdict not in ("pass", "skip"):
            return False
    return True


def route_retry_target(gate_results: list[GateResult]) -> RetryTarget:
    """Route a failed validation outcome to its permitted retry stage or 'reject'."""
    failed = [g for g in gate_results if g.verdict == "fail"]
    if not failed:
        return "reject"
    codes = {g.reason_code.upper() for g in failed if g.reason_code}
    if any(c in codes for c in ("DUPLICATE", "DEDUPE_FAIL", "G5_DUPLICATE_SPEC")):
        return "candidate"
    if any(
        c in codes
        for c in ("AMBIGUOUS_SPEC", "G6_UNSUPPORTED_ASSERTION", "G7_SECOND_SOLUTION_FAILED")
    ):
        return "idea"
    if any(
        c in codes
        for c in (
            "ARENA_SURVIVED",
            "G4_SURVIVING_ALTERNATIVE",
            "WEAK_TESTS",
            "ARTIFACT_FAIL",
            "G1_STUB_DID_NOT_FAIL_BEHAVIORALLY",
            "G1_REFERENCE_FAILED",
            "G2_REGRESSION_FAILED",
            "G3_NONDETERMINISTIC",
        )
    ):
        return "spec"
    return "reject"


def _build_safe_solver_feedback(gate_results: list[GateResult]) -> str | None:
    """Build spec-grounded retry feedback without leaking hidden test names or assertions."""
    failed = [g for g in gate_results if g.verdict == "fail"]
    if not failed:
        return None
    parts: list[str] = []
    for g in failed:
        detail = re.sub(r"\s*Failing tests:\s*\[[^\]]*\]\.?", "", g.detail or "").strip()
        lines = [
            ln for ln in detail.splitlines()
            if "test_" not in ln and "tests/" not in ln and "assert " not in ln.lower()
        ]
        cleaned = " ".join(ln.strip() for ln in lines if ln.strip())
        code = g.reason_code or g.gate
        if cleaned:
            parts.append(f"{code}: {cleaned}")
        else:
            parts.append(f"{code}: Previous reference solution failed gate {g.gate}; re-check the spec and base class signatures.")
    return " | ".join(parts) if parts else None


class Orchestrator:
    """Deterministic pipeline orchestrator for B10."""

    def __init__(
        self,
        config: FactoryConfig,
        ingestor: Any,
        analyzer: Any,
        proposer: Any,
        writer: Any,
        stubber: Any,
        solver: Any,
        test_gen: Any,
        gates: Any,
        eval_harness: Any,
        store: Store,
        llm: Any | None = None,
        sandbox: Any | None = None,
        progress_callback: Any | None = None,
    ) -> None:
        self._config = config
        self._ingestor = ingestor
        self._analyzer = analyzer
        self._proposer = proposer
        self._writer = writer
        self._stubber = stubber
        self._solver = solver
        self._test_gen = test_gen
        self._gates = gates
        self._eval = eval_harness
        self._store = store
        self._llm = llm
        self._sandbox = sandbox
        self._progress_callback = progress_callback

    def _emit_progress(self, **kwargs: Any) -> None:
        if self._progress_callback is None:
            return
        try:
            tokens_used = getattr(self._llm, "tokens_used", 0) if self._llm is not None else 0
            sandbox_ops = getattr(self._sandbox, "op_count", 0) if self._sandbox is not None else 0
            payload = {
                "tokens_used": int(tokens_used or 0),
                "sandbox_ops": int(sandbox_ops or 0),
                **kwargs,
            }
            self._progress_callback(payload)
        except Exception as exc:
            _LOGGER.warning("Progress callback error: %s", exc)

    def run(self, run_id: str, workspace_root: Path) -> RunSummary:
        if not run_id or not run_id.strip():
            raise FactoryError("run_id must not be empty")
        if self._config.tasks < 0:
            raise FactoryError("tasks must be >= 0")
        if self._config.budgets.max_retries_per_task < 0:
            raise FactoryError("max_retries_per_task must be >= 0")
        if self._config.budgets.max_wall_time_s <= 0:
            raise FactoryError("max_wall_time_s must be > 0")

        deadline = time.monotonic() + self._config.budgets.max_wall_time_s
        if hasattr(self._llm, "set_deadline"):
            self._llm.set_deadline(deadline)
        start_time = time.monotonic()
        stage_durations: dict[str, float] = {}
        total_retry_time_s = 0.0

        repo_spec = None
        candidates: list[Candidate] = []
        ideas: list[TaskIdea] = []

        try:
            cache_file: Path | None = None
            store_dir = getattr(self._store, "base_dir", None) or getattr(self._store, "root", None)
            if not self._config.replay_mode and store_dir is not None and workspace_root is not None:
                cache_root = Path(store_dir).parent / ".cache"
                cache_key = hashlib.sha256(
                    f"{self._config.repo_url}|{self._config.repo_sha}".encode("utf-8")
                ).hexdigest()[:16]
                cache_file = cache_root / f"ingest_analyze_{cache_key}.json"

            loaded_from_cache = False
            if cache_file is not None and cache_file.exists():
                try:
                    cached = json.loads(cache_file.read_text(encoding="utf-8"))
                    cached_spec = RepoSpec.model_validate(cached["repo_spec"])
                    cached_candidates = [Candidate.model_validate(c) for c in cached["candidates"]]
                    local_path = getattr(cached_spec, "local_path", "")
                    if not local_path or Path(local_path).exists():
                        repo_spec = cached_spec
                        candidates = cached_candidates
                        stage_durations["ingest"] = 0.0
                        stage_durations["analyze"] = 0.0
                        loaded_from_cache = True
                        self._emit_progress(
                            stage="analyzing",
                            event="Loaded cached repository baseline and AST/coverage analysis",
                        )
                except Exception:
                    loaded_from_cache = False

            if not loaded_from_cache:
                self._emit_progress(stage="ingesting", event="Ingesting repository and checking baseline")
                t0 = time.monotonic()
                repo_spec = self._ingestor.ingest(
                    self._config.repo_url,
                    self._config.repo_sha,
                    workspace_root=workspace_root,
                )
                stage_durations["ingest"] = round(time.monotonic() - t0, 4)

                self._emit_progress(stage="analyzing", event="Analyzing AST and test coverage")
                t0 = time.monotonic()
                candidates = self._analyzer.rank_candidates(repo_spec)
                stage_durations["analyze"] = round(time.monotonic() - t0, 4)

                if cache_file is not None and hasattr(repo_spec, "model_dump"):
                    try:
                        cache_file.parent.mkdir(parents=True, exist_ok=True)
                        cache_file.write_text(
                            json.dumps(
                                {
                                    "repo_spec": repo_spec.model_dump(mode="json"),
                                    "candidates": [c.model_dump(mode="json") for c in candidates],
                                }
                            ),
                            encoding="utf-8",
                        )
                    except Exception:
                        pass

            self._emit_progress(
                stage="proposing",
                model_role="proposer",
                event=f"Proposing up to {self._config.tasks} task(s)",
            )
            t0 = time.monotonic()
            ideas = self._proposer.propose(repo_spec, candidates, self._config.tasks)
            stage_durations["propose"] = round(time.monotonic() - t0, 4)
        except FactoryError as exc:
            manifest = RunManifest(
                run_id=run_id,
                repo_sha=self._config.repo_sha,
                provider_identity=repo_spec.runtime_provider if repo_spec else "",
                runtime_identity=repo_spec.immutable_runtime_id if repo_spec else "",
                dependency_hash=repo_spec.dependency_hash if repo_spec else "",
                mode="replay" if self._config.replay_mode else "live",
                source_run_id=self._config.source_run_id,
            )
            summary = RunSummary(
                run_id=run_id,
                proposed=0,
                accepted=0,
                rejected=0,
                errored=1,
                blocked=True,
                sandbox_ops_used=int(getattr(self._sandbox, "op_count", 0) or 0),
                tokens_used=int(getattr(self._llm, "tokens_used", 0) or 0),
                errors=[f"{type(exc).__name__}: {exc}"],
                wall_time_s=round(time.monotonic() - start_time, 4),
                stage_durations=stage_durations,
            )
            self._store.save_run(manifest, summary)
            return summary

        sliced_ideas = ideas[: self._config.tasks]
        proposed = len(sliced_ideas)
        accepted = 0
        rejected = 0
        errored = 0
        blocked = False
        run_errors: list[str] = []
        seen_titles = {idea.title for idea in sliced_ideas}

        manifest = RunManifest(
            run_id=run_id,
            repo_sha=repo_spec.sha,
            provider_identity=repo_spec.runtime_provider,
            runtime_identity=repo_spec.immutable_runtime_id,
            dependency_hash=repo_spec.dependency_hash,
            mode="replay" if self._config.replay_mode else "live",
            source_run_id=self._config.source_run_id,
        )
        # Persist manifest before tasks so TaskPassports capture repo_sha and runtime_identity.
        self._store.save_run(
            manifest,
            RunSummary(
                run_id=run_id,
                proposed=proposed,
                accepted=0,
                rejected=0,
                errored=0,
                blocked=False,
                sandbox_ops_used=int(getattr(self._sandbox, "op_count", 0) or 0),
                tokens_used=int(getattr(self._llm, "tokens_used", 0) or 0),
            ),
        )

        for idx, initial_idea in enumerate(sliced_ideas, start=1):
            if time.monotonic() > deadline:
                blocked = True
                break

            task_id = f"task-{idx:03d}"
            self._emit_progress(
                stage="generating",
                current_task_index=idx,
                total_tasks=proposed,
                current_task_id=task_id,
                proposed=proposed,
                accepted=accepted,
                rejected=rejected,
                errored=errored,
                blocked=blocked,
                current_operation=f"Processing {task_id} ({idx}/{proposed})",
                event=f"Starting {task_id} ({idx}/{proposed})",
            )
            t_task_start = time.monotonic()
            try:
                bundle, retry_dur = self._process_task_with_timing(
                    run_id, task_id, repo_spec, initial_idea, candidates, seen_titles, deadline=deadline
                )
            except (BudgetExhaustedError, FactoryError) as exc:
                errored += 1
                blocked = True
                run_errors.append(f"{task_id}: {type(exc).__name__}: {exc}")
                self._emit_progress(
                    accepted=accepted,
                    rejected=rejected,
                    errored=errored,
                    blocked=blocked,
                    event=f"{task_id} blocked: {type(exc).__name__}",
                )
                break
            total_retry_time_s += retry_dur
            stage_durations[f"task_{idx}"] = round(time.monotonic() - t_task_start, 4)
            self._emit_progress(
                stage="persisting",
                current_task_index=idx,
                total_tasks=proposed,
                current_task_id=task_id,
                current_operation=f"Persisting artifacts for {task_id}",
            )
            self._store.save_task(bundle)

            if bundle.error is not None:
                errored += 1
                run_errors.append(f"{task_id}: {bundle.error}")
                if any(cls.__name__ in bundle.error for cls in _BLOCKING_ERRORS):
                    blocked = True
                    self._emit_progress(
                        accepted=accepted,
                        rejected=rejected,
                        errored=errored,
                        blocked=blocked,
                        event=f"{task_id} blocked: {bundle.error[:120]}",
                    )
                    break
                self._emit_progress(
                    accepted=accepted,
                    rejected=rejected,
                    errored=errored,
                    event=f"{task_id} errored",
                )
            elif _all_gates_accepted(bundle.idea.task_type, bundle.gate_results):
                accepted += 1
                if hasattr(self._gates, "add_accepted_bundle"):
                    self._gates.add_accepted_bundle(bundle)
                self._emit_progress(
                    accepted=accepted,
                    rejected=rejected,
                    errored=errored,
                    event=f"{task_id} accepted",
                )
            else:
                rejected += 1
                self._emit_progress(
                    accepted=accepted,
                    rejected=rejected,
                    errored=errored,
                    event=f"{task_id} rejected by validation gates",
                )

        if self._config.replay_mode and not blocked and hasattr(self._llm, "assert_fully_consumed"):
            try:
                self._llm.assert_fully_consumed()
            except ReplayMismatchError as exc:
                blocked = True
                errored += 1
                run_errors.append(f"{type(exc).__name__}: {exc}")

        wall_time_s = round(time.monotonic() - start_time, 4)
        role_tokens = getattr(self._llm, "role_tokens", {})
        role_durations = {k: round(v, 4) for k, v in getattr(self._llm, "role_durations", {}).items()}
        provider_time_s = round(getattr(self._llm, "provider_time_s", 0.0), 4)
        sandbox_duration_s = round(getattr(self._sandbox, "total_duration_s", 0.0), 4)

        summary = RunSummary(
            run_id=run_id,
            proposed=proposed,
            accepted=accepted,
            rejected=rejected,
            errored=errored,
            blocked=blocked,
            sandbox_ops_used=int(getattr(self._sandbox, "op_count", 0) or 0),
            tokens_used=int(getattr(self._llm, "tokens_used", 0) or 0),
            errors=run_errors,
            wall_time_s=wall_time_s,
            stage_durations=stage_durations,
            role_durations=role_durations,
            role_tokens=role_tokens,
            sandbox_duration_s=sandbox_duration_s,
            provider_time_s=provider_time_s,
            retry_time_s=round(total_retry_time_s, 4),
        )
        self._store.save_run(manifest, summary)
        return summary

    def _process_task(
        self,
        run_id: str,
        task_id: str,
        repo_spec: Any,
        idea: TaskIdea,
        candidates: list[Candidate],
        seen_titles: set[str],
    ) -> TaskBundle:
        bundle, _ = self._process_task_with_timing(
            run_id, task_id, repo_spec, idea, candidates, seen_titles
        )
        return bundle

    def _process_task_with_timing(
        self,
        run_id: str,
        task_id: str,
        repo_spec: Any,
        idea: TaskIdea,
        candidates: list[Candidate],
        seen_titles: set[str],
        *,
        deadline: float | None = None,
    ) -> tuple[TaskBundle, float]:
        max_retries = self._config.budgets.max_retries_per_task
        attempt = 0
        current_idea = idea
        spec = None
        stub_patch = None
        ref_patch = None
        second_patch = None
        tests = None
        gate_results: list[GateResult] = []
        arena_result = None
        history: list[dict[str, Any]] = []
        solver_feedback: str | None = None
        retry_time_s = 0.0

        while True:
            if deadline is not None and time.monotonic() > deadline:
                raise BudgetExhaustedError("Wall-time budget exhausted")
            attempt += 1
            t_attempt_start = time.monotonic()
            try:
                if spec is None:
                    self._emit_progress(
                        stage="spec_writing",
                        model_role="SPEC_WRITER",
                        current_task_id=task_id,
                        retry_attempt=attempt - 1,
                        current_operation=f"Writing specification for {task_id}",
                        event=f"{task_id}: writing specification",
                    )
                    spec = self._writer.write_spec(current_idea, repo_spec)
                if stub_patch is None:
                    self._emit_progress(
                        stage="stubbing",
                        current_task_id=task_id,
                        current_operation=f"Building stub and snapshot for {task_id}",
                        event=f"{task_id}: building stub and snapshot",
                    )
                    stub_patch, snapshot = self._stubber.build_stub_and_snapshot(spec, repo_spec)
                else:
                    _, snapshot = self._stubber.build_stub_and_snapshot(spec, repo_spec)
                if ref_patch is None:
                    self._emit_progress(
                        stage="reference_solving",
                        model_role="SOLVER_A",
                        current_task_id=task_id,
                        current_operation=f"Generating reference solution for {task_id}",
                        event=f"{task_id}: generating reference solution",
                    )
                    sig = inspect.signature(self._solver.generate)
                    if "feedback" in sig.parameters or any(
                        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                    ):
                        ref_patch = self._solver.generate(
                            current_idea, spec, snapshot, role="SOLVER_A", feedback=solver_feedback
                        )
                    else:
                        ref_patch = self._solver.generate(current_idea, spec, snapshot, role="SOLVER_A")
                if tests is None:
                    self._emit_progress(
                        stage="test_generation",
                        model_role="TEST_GEN",
                        current_task_id=task_id,
                        current_operation=f"Generating hidden tests for {task_id}",
                        event=f"{task_id}: generating hidden tests",
                    )
                    tests = self._test_gen.generate(current_idea, spec, snapshot)

                bundle = TaskBundle(
                    run_id=run_id,
                    task_id=task_id,
                    idea=current_idea,
                    spec=spec,
                    stub_patch=stub_patch,
                    reference_patch=ref_patch,
                    second_patch=second_patch,
                    tests=tests,
                    attempt_history=history,
                )
                self._emit_progress(
                    stage="validating",
                    current_task_id=task_id,
                    current_operation=f"Running G1–G7 validation gates for {task_id}",
                    event=f"{task_id}: running G1–G7 validation gates (attempt {attempt})",
                )
                gate_results, arena_result = self._gates.verify(bundle)
                last_gate = gate_results[-1].gate if gate_results else None
                if arena_result is not None:
                    killed_count = sum(1 for v in arena_result.outcomes.values() if v == "killed")
                    survived_count = sum(1 for v in arena_result.outcomes.values() if v == "survived")
                    arena_st = f"{killed_count} killed / {survived_count} survived"
                else:
                    arena_st = None
                self._emit_progress(
                    stage="validating",
                    current_task_id=task_id,
                    current_gate=last_gate,
                    arena_status=arena_st,
                    retry_attempt=attempt - 1,
                )
                gates_second = getattr(self._gates, "last_second_patch", None)
                if gates_second is not None and bundle.second_patch is None:
                    second_patch = gates_second
                    bundle = bundle.model_copy(update={"second_patch": second_patch})

                if attempt > 1:
                    retry_time_s += time.monotonic() - t_attempt_start

                if any(g.verdict == "error" for g in gate_results):
                    return (
                        bundle.model_copy(
                            update={
                                "gate_results": gate_results,
                                "arena_result": arena_result,
                                "attempt_history": history,
                                "error": "Gate infrastructure error",
                            }
                        ),
                        retry_time_s,
                    )

                if _all_gates_accepted(bundle.idea.task_type, gate_results):
                    if deadline is not None and time.monotonic() > deadline:
                        raise BudgetExhaustedError("Wall-time budget exhausted before evaluation")
                    self._emit_progress(
                        stage="evaluating",
                        model_role="EVALUATOR",
                        current_task_id=task_id,
                        current_operation=f"Running blind model evaluation for {task_id}",
                        event=f"{task_id}: running blind model evaluation",
                    )
                    eval_results = self._run_evaluations(bundle)
                    return (
                        bundle.model_copy(
                            update={
                                "gate_results": gate_results,
                                "arena_result": arena_result,
                                "eval_results": eval_results,
                                "attempt_history": history,
                            }
                        ),
                        retry_time_s,
                    )

                if not any(g.verdict == "fail" for g in gate_results):
                    return (
                        bundle.model_copy(
                            update={
                                "gate_results": gate_results,
                                "arena_result": arena_result,
                                "attempt_history": history,
                            }
                        ),
                        retry_time_s,
                    )

                target = route_retry_target(gate_results)
                history.append(
                    {
                        "attempt": attempt,
                        "target": target,
                        "gates": [g.model_dump(mode="json") for g in gate_results],
                    }
                )
                if target == "reject" or attempt > max_retries:
                    return (
                        bundle.model_copy(
                            update={
                                "gate_results": gate_results,
                                "arena_result": arena_result,
                                "attempt_history": history,
                            }
                        ),
                        retry_time_s,
                    )

                if target == "candidate":
                    next_ideas = self._proposer.propose(repo_spec, candidates, 3)
                    fresh = [i for i in next_ideas if i.title not in seen_titles]
                    if not fresh:
                        return (
                            bundle.model_copy(
                                update={
                                    "gate_results": gate_results,
                                    "arena_result": arena_result,
                                    "attempt_history": history,
                                }
                            ),
                            retry_time_s,
                        )
                    current_idea = fresh[0]
                    seen_titles.add(current_idea.title)
                    spec = None
                    stub_patch = None
                    ref_patch = None
                    second_patch = None
                    tests = None
                elif target == "idea":
                    spec = None
                    stub_patch = None
                    ref_patch = None
                    second_patch = None
                    tests = None
                elif target == "spec":
                    if arena_result is not None and arena_result.witness_refs:
                        tests = self._test_gen.repair(spec, snapshot, tests, arena_result)
                    else:
                        solver_feedback = _build_safe_solver_feedback(gate_results)
                        ref_patch = None
                        second_patch = None
                        tests = None

            except FactoryError as exc:
                if attempt > 1:
                    retry_time_s += time.monotonic() - t_attempt_start
                return (
                    TaskBundle(
                        run_id=run_id,
                        task_id=task_id,
                        idea=current_idea,
                        spec=spec,
                        stub_patch=stub_patch,
                        reference_patch=ref_patch,
                        tests=tests,
                        gate_results=gate_results,
                        arena_result=arena_result,
                        attempt_history=history,
                        error=f"{type(exc).__name__}: {exc}",
                    ),
                    retry_time_s,
                )

    def _run_evaluations(self, bundle: TaskBundle) -> list[EvalResult]:
        results: list[EvalResult] = []
        for role in ("WEAK", "STRONG"):
            try:
                results.append(self._eval.evaluate(bundle, role=role))
            except SandboxInfraError:
                results.append(
                    EvalResult(
                        model=role,
                        role=role,
                        resolved=None,
                        status="infra_failed",
                    )
                )
        return results
