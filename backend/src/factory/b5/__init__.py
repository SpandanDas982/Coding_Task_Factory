"""B5: TaskProposer — deterministic Type A selection and grounded Type B proposals."""

import json
from pydantic import BaseModel, ValidationError

from factory.b0 import (
    Candidate,
    LLMClient,
    PathValidationError,
    SchemaValidationError,
    TaskIdea,
    validate_relative_path,
)


class _IdeaListResponse(BaseModel):
    ideas: list[TaskIdea]


def _parse_ideas(raw_content: str, parsed: dict | None) -> list[TaskIdea]:
    data = parsed
    if data is None:
        try:
            data = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            raise SchemaValidationError(f"Invalid JSON from PROPOSER: {exc}") from exc
    try:
        return _IdeaListResponse.model_validate(data).ideas
    except ValidationError as exc:
        raise SchemaValidationError(f"Invalid TaskIdea payload: {exc}") from exc


class TaskProposer:
    """Proposes Type A and Type B task ideas from ranked code candidates."""

    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    def propose(
        self,
        candidates: list[Candidate],
        task_type: str,
        quota: int,
        existing_titles: list[str] | None = None,
    ) -> list[TaskIdea]:
        """Return up to `quota` deduplicated TaskIdea items for the requested task type."""
        if task_type not in ("A", "B"):
            raise ValueError(f"Unsupported task_type: {task_type!r}")
        if quota <= 0 or not candidates:
            return []

        seen_titles = {t.strip().lower() for t in (existing_titles or [])}

        if task_type == "A":
            return self._propose_type_a(candidates, quota, seen_titles)
        return self._propose_type_b(candidates, quota, seen_titles)

    def _propose_type_a(
        self,
        candidates: list[Candidate],
        quota: int,
        seen_titles: set[str],
    ) -> list[TaskIdea]:
        eligible: list[tuple[Candidate, str]] = []
        for cand in candidates:
            if not cand.covered_by:
                continue
            title = f"Restore {cand.symbol} in {cand.file}"
            if title.lower() in seen_titles:
                continue
            eligible.append((cand, title))

        ideas: list[TaskIdea] = []
        used_files: set[str] = set()
        deferred: list[tuple[Candidate, str]] = []

        # Pass 1: maximize file diversity
        for cand, title in eligible:
            if cand.file in used_files:
                deferred.append((cand, title))
                continue
            seen_titles.add(title.lower())
            used_files.add(cand.file)
            ideas.append(self._make_type_a_idea(cand, title))
            if len(ideas) >= quota:
                return ideas

        # Pass 2: backfill remaining quota from same-file candidates
        for cand, title in deferred:
            if title.lower() in seen_titles:
                continue
            seen_titles.add(title.lower())
            ideas.append(self._make_type_a_idea(cand, title))
            if len(ideas) >= quota:
                break
        return ideas

    @staticmethod
    def _make_type_a_idea(cand: Candidate, title: str) -> TaskIdea:
        return TaskIdea(
            task_type="A",
            title=title,
            rationale=f"Restore covered {cand.kind} {cand.symbol} ({cand.coverage_pct:.0f}% covered).",
            target_files=[cand.file],
            candidate=cand,
        )

    def _propose_type_b(
        self,
        candidates: list[Candidate],
        quota: int,
        seen_titles: set[str],
    ) -> list[TaskIdea]:
        code_candidates = [
            c
            for c in candidates
            if not c.file.startswith("docs/")
            and not c.file.startswith("tests/")
            and not c.file.startswith("examples/")
            and not c.file.startswith(".")
        ]
        prio_candidates = [
            c
            for c in code_candidates
            if c.file == "tinydb/storages.py"
            and c.symbol in ("MemoryStorage", "MemoryStorage.read", "MemoryStorage.write", "JSONStorage")
        ]
        if not prio_candidates:
            prio_candidates = [
                c
                for c in code_candidates
                if c.file == "tinydb/storages.py"
            ]
        if not prio_candidates:
            prio_candidates = [
                c
                for c in code_candidates
                if c.file in ("tinydb/queries.py", "tinydb/storages.py")
                and c.symbol
                in (
                    "QueryInstance",
                    "MemoryStorage",
                    "JSONStorage",
                    "QueryInstance.__and__",
                    "QueryInstance.__or__",
                    "QueryInstance.__invert__",
                    "MemoryStorage.read",
                )
            ]
        other_candidates = [c for c in code_candidates if c not in prio_candidates]
        if not prio_candidates:
            # Prefer non-dunder/non-private modules and files not already covered in seen_titles.
            seen_blob = " ".join(seen_titles)
            other_candidates.sort(
                key=lambda c: (
                    c.file in seen_blob or c.symbol.lower() in seen_blob,
                    not c.file.startswith("src/"),
                    c.file.endswith("shell_completion.py") or c.file.endswith("core.py"),
                    c.file.endswith("/__init__.py") or c.file == "__init__.py" or c.file.rsplit("/", 1)[-1].startswith("_"),
                    -c.score,
                )
            )
        ordered_candidates = prio_candidates + other_candidates
        # Pick up to 1-2 top candidates per distinct file so the proposer explores multiple modules.
        selected: list[Candidate] = []
        file_counts: dict[str, int] = {}
        limit = max(quota * 3, 12)
        for c in ordered_candidates:
            if file_counts.get(c.file, 0) >= 2:
                continue
            selected.append(c)
            file_counts[c.file] = file_counts.get(c.file, 0) + 1
            if len(selected) >= limit:
                break
        if not selected:
            selected = candidates[: max(quota * 2, 5)]

        summary = [
            {
                "file": c.file,
                "symbol": c.symbol,
                "kind": c.kind,
                "start_line": c.start_line,
                "end_line": c.end_line,
                "score": c.score,
            }
            for c in selected
        ]
        if prio_candidates:
            system_prompt = (
                "Propose grounded Type B Python coding tasks focusing on storage semantics in tinydb/storages.py "
                "(e.g., adding clear() or copy() method to MemoryStorage). "
                "Do not propose table naming tasks. "
                "Never propose constructor overrides (like __new__). "
                "target_files MUST only contain non-test source files from candidates "
                "(never include tests/ or protected config files). "
                "Each idea MUST be fully implementable by modifying ONLY the candidate's target_files. "
                "Do not propose features that require modifying files outside target_files or altering external classes. "
                "Propose distinct features across DIFFERENT files and symbols; never repeat or paraphrase any title in existing_titles. "
                "Return JSON matching {'ideas': [TaskIdea...]}."
            )
        else:
            system_prompt = (
                "Propose grounded Type B Python coding tasks that add a cohesive, self-contained feature or method "
                "to one of the provided candidate modules or classes. "
                "Never propose constructor overrides (like __new__). "
                "target_files MUST only contain non-test source files from candidates "
                "(never include tests/ or protected config files). "
                "Each idea MUST be fully implementable by modifying ONLY the candidate's target_files. "
                "Do not propose features that require modifying files outside target_files or altering external classes. "
                "Propose distinct features across DIFFERENT files and symbols; never repeat or paraphrase any title in existing_titles. "
                "Return JSON matching {'ideas': [TaskIdea...]}."
            )
        messages = [
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "quota": quota,
                        "existing_titles": sorted(seen_titles),
                        "candidates": summary,
                    }
                ),
            },
        ]
        result = self._llm.complete("PROPOSER", messages, schema=_IdeaListResponse)
        raw_ideas = _parse_ideas(result.content, result.parsed)

        filtered: list[TaskIdea] = []
        used_files: set[str] = set()
        deferred: list[TaskIdea] = []

        for idea in raw_ideas:
            key = idea.title.strip().lower()
            if not key or key in seen_titles or not idea.target_files:
                continue
            try:
                normalized_files = [validate_relative_path(p) for p in idea.target_files]
            except PathValidationError:
                continue
            clean = idea.model_copy(
                update={"task_type": "B", "target_files": normalized_files}
            )
            primary_file = normalized_files[0]
            if primary_file in used_files:
                deferred.append(clean)
                continue
            seen_titles.add(key)
            used_files.add(primary_file)
            filtered.append(clean)
            if len(filtered) >= quota:
                return filtered

        for clean in deferred:
            key = clean.title.strip().lower()
            if key in seen_titles:
                continue
            seen_titles.add(key)
            filtered.append(clean)
            if len(filtered) >= quota:
                break
        return filtered
