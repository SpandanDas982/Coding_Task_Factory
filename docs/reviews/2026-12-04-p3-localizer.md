# Review, fix/track1-demo, 2026-12-04

**Reviewed by**: Fresh review subagent (author model unspecified)
**Scope**: 5 files, uncommitted (P3 localization changes over `e86d2ff5ce4546bab8be80cdc6f86bb64c01a660`)
**Verdict**: Blocked

## Summary
The P3 localization change replaces the old filename token ranker with AST and lexical scoring, import neighbor expansion, and an `insufficient_context` workflow stop. All 37 localization and workflow tests pass, and `SolutionGenerator` now receives grounded repository excerpts while `validate_patch_paths` keeps `tests/` and root config files outside `editable_files`. However, `TestGenerator` is still called without source excerpts (`feedback=None` and `interface=[]`), `max_context_tokens` is bypassed on the first excerpt and unenforced at model call boundaries, full file patch generation gets clipped excerpts on files over 120 lines, `conftest.py` and nested `setup.py` can still become editable, and all 22 positive benchmark cases leak exact target symbol names.

## Blockers
- `backend/src/factory/issue_pr/workflow.py:264`: `TestGenerator` is called without `feedback` or source excerpts, leaving `TEST_WRITER` with only file names and an empty interface list.

## Major
- `backend/src/factory/issue_pr/localizer.py:315-375`: `max_context_tokens` is bypassed on the first excerpt, `editable_files` diverges from `kept_context`, and `Snapshot` sends all repo paths.
- `backend/src/factory/issue_pr/localizer.py:118-130`: `_format_excerpt` clips editable files over 120 lines or 3200 chars even though `SolutionGenerator` must emit complete files.
- `backend/tests/test_localization_benchmark.py:20-87`: benchmark cases leak exact target symbol names and filenames on single-function stubs.
- `backend/src/factory/issue_pr/localizer.py:126-130, 316-322`: unescaped repo excerpts allow XML delimiter breakout and `conftest.py` or nested `setup.py` can enter `editable_files`.
- `backend/src/factory/issue_pr/localizer.py:288, 312-313`: LLM disambiguation swallows `BudgetExhaustedError` and `ReplayMismatchError`.
- `backend/tests/test_localization.py:80-131`: critical paths are untested or masked (non-editable import dependencies, missing symbol in existing file, token caps, disambiguation).
