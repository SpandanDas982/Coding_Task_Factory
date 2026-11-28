# Review, AIintellegence, 2026-11-28

**Reviewed by**: fresh reviewer subagent (round 4 post-fix re-review; author model unspecified)
**Scope**: 7 changed/untracked files (plus 9 modified `__pycache__/*.pyc` binaries), `AIintellegence` vs `main` (`30d753b388aec80b022f695de83ced6ba806a606`)
**Verdict**: Changes requested

## Summary
Round 4 adds `test_happy_paths_prompt_isolation_and_b12_failure_modes` in `backend/tests/test_member2.py`, resolving the prior gaps for happy paths in `SpecWriter.write`, `SolutionGenerator.generate`, and `TestGenerator.generate`, `repo.local_path` exclusion from `WRITER` prompts, `B5` Type B diversity/backfill, and `B12` non-timeout test failure (`exit_code=1`) and `expected_test_ids` subset mismatches. However, the remaining security-allowlist and error-handling branches in the prior Major finding—notably unsafe `allowed_paths` and out-of-allowlist `sig.file` rejection in `SpecWriter` and `Stubber`, empty `allowed_paths` rejection in `Stubber` and `SolutionGenerator.extract_type_a_reference`, empty `TestSuite.files` rejection in `TestGenerator`, and missing `EvalResult.tokens`/`model` assertions on `B12` validation-error tests—remain untested. No source code or spec edits were made in Round 4, so the previously identified Minor issues in `Stubber`, `SpecWriter`, `TestGenerator`, `EvalHarness`, `0001-member2-intelligence-blocks.md`, and `.gitignore` also remain open.

## Major

### 🟠 Untested allowlist security checks, error paths, and telemetry assertions across `B5`, `B6`, `B7`, `B8`, and `B12`, `backend/tests/test_member2.py:71-99,148-186,232-237,415-421`
**Problem**: Round 4 resolved the happy-path, `repo.local_path` exclusion, `B5` Type B diversity/backfill, and `B12` `exit_code=1` / subset-mismatch gaps, but security-relevant allowlist boundaries, error branches, and telemetry assertions remain uncovered:
- `B6` `SpecWriter.write` (`backend/src/factory/b6/__init__.py:36-38`): `test_b6_spec_writer_rejects_empty_or_unsafe_allowed_paths` (`backend/tests/test_member2.py:92-98`) only passes `allowed_paths=[]`; unsafe `allowed_paths` (e.g. `../secret.py`, `tests/test_x.py`) and `sig.file` outside `allowed_paths` are never tested.
- `B6` `Stubber.make_stub_patch` (`backend/src/factory/b6/__init__.py:89-90,117`): empty `allowed_paths` rejection (`SchemaValidationError`) and direct `validate_patch_paths` enforcement (`sig.file` outside `allowed_paths` or in protected paths) are never tested.
- `B7` `SolutionGenerator.extract_type_a_reference` (`backend/src/factory/b7/__init__.py:43-44,52`): empty `allowed_paths` rejection (`SchemaValidationError`) and `validate_patch_paths` enforcement are never tested (`backend/tests/test_member2.py:153-158` only tests `KeyError` and happy path).
- `B8` `TestGenerator` (`backend/src/factory/b8/__init__.py:32-33`): empty `TestSuite.files` (`{}`) rejection (`SchemaValidationError`) is never tested.
- `B5` `TaskProposer._propose_type_b` (`backend/src/factory/b5/__init__.py:152-153,174`): `existing_titles` deduplication and duplicate-title filtering within Type B are never tested.
- `B12` `EvalHarness.evaluate` (`backend/tests/test_member2.py:234-237,416-421`): both the `PathValidationError` and `SchemaValidationError` tests pass non-zero `tokens_in`/`tokens_out` and `model="qwen"` on `LLMResult`, yet do not assert `EvalResult.tokens` or `EvalResult.model` (masking the `B12` telemetry-loss bug below).
**Why it matters**: With `pytest` configured, untested allowlist and error-handling branches allow security-boundary regressions to go unnoticed, and unasserted telemetry fields conceal token/model accounting loss in `EvalHarness`.
**Suggested fix**: Add tests in `backend/tests/test_member2.py` for unsafe `allowed_paths` and out-of-allowlist `sig.file` in `SpecWriter` and `Stubber`, empty `allowed_paths` in `Stubber` and `extract_type_a_reference`, empty `files` in `TestGenerator`, Type B `existing_titles`/duplicate-title filtering in `TaskProposer`, and assert `tokens` and `model` on `B12` error-path `EvalResult` checks once `B12` preserves `LLMResult` metadata.

## Minor

### 🟡 `Stubber` AST edge cases: UTF-8 `col_offset`, multiline headers with inline bodies, `ClassDef`/nested targets, and multiline signatures, `backend/src/factory/b6/__init__.py:146-222`
**Problem**: Five AST edge cases remain in `Stubber`:
1. `_stub_symbol_in_source` (lines 211, 218) and `_append_stub_to_source` (lines 153, 161) slice `str` lines with `ast` UTF-8 byte `col_offset`, causing `SyntaxError` (`SchemaValidationError`) on non-ASCII single-line definitions (e.g., `def f(x="café"): return x` or `class Café: pass`).
2. `_stub_symbol_in_source` checks `first_stmt.lineno == target_node.lineno` (line 209), so a multiline `def` header with an inline body (`def foo(\n    x: int\n): return x`) drops `):` and raises `SyntaxError` (`SchemaValidationError`).
3. `_append_stub_to_source` checks `node.body[0].lineno == node.lineno` (line 160), so a multiline class header with an inline body (`class Cart(\n    Base\n): pass`) inserts after `): pass` and raises `IndentationError` (`SchemaValidationError`), while `class Cart: count = 0` silently deletes `count = 0`.
4. `_find_target_node` (lines 179-192) ignores `ast.ClassDef` targets (`Candidate.kind == "class"` in `backend/src/factory/b0/schemas.py:30`) and uses `split(".", 1)` for dotted names, failing on nested classes (`Outer.Inner.method`).
5. `_append_stub_to_source` (lines 162, 166, 172, 176) only indents the first line of `sig_line`, producing `IndentationError` for multiline `sig.signature` values inside a class.
**Why it matters**: Valid Python targets containing Unicode strings/identifiers, multiline signatures with inline bodies, class-level candidates, or nested classes fail stubbing or yield invalid syntax.
**Suggested fix**: Slice lines via UTF-8 byte offsets (`.encode("utf-8")` / `.decode("utf-8")`), detect inline bodies by checking the token/colon position before `first_stmt`/`node.body[0]` (and check explicitly for `ast.Pass` before replacing inline class bodies), support recursive dotted traversal and `ClassDef` targets, and indent every line of multiline `sig.signature`.

### 🟡 `EvalHarness.evaluate` drops `tokens`/`model` on solver validation errors and misclassifies empty `allowed_paths`, `backend/src/factory/b12/__init__.py:61-97`
**Problem**: `EvalHarness.evaluate` only updates `tokens` and `used_model` after `self._solver.generate_with_usage` returns. When `generate_with_usage` calls `LLMClient.complete` and then raises `PathValidationError` or `SchemaValidationError` (`backend/src/factory/b7/__init__.py:24,28,100,102-103`), `EvalResult` records `tokens=0` and `model=model_name` (`""`). Additionally, when `bundle.spec.allowed_paths` is empty, `generate_with_usage` raises `SchemaValidationError` before calling the LLM and `evaluate` reports `status="completed", resolved=False, attempts=1` instead of `status="unattempted"`.
**Why it matters**: Token and model telemetry (`docs/PRD.MD` §7) is lost on blocked or schema-invalid solver runs, and malformed task bundles distort completed pass-rate denominators.
**Suggested fix**: Check `not bundle.spec.allowed_paths` in the `status="unattempted"` guard at `backend/src/factory/b12/__init__.py:61`, and surface `LLMResult` usage/model metadata on solver validation exceptions (or attach it to the raised exception / return path) so `EvalResult` preserves actual token and model values.

### 🟡 `EvalHarness.evaluate` lets partial `sb_res.expected_test_ids` shadow `bundle.tests.test_ids` and accepts omitted keys in `sb_res.tests`, `backend/src/factory/b12/__init__.py:138-144`
**Problem**: `expected = set(sb_res.expected_test_ids or bundle.tests.test_ids)` drops tests from `bundle.tests.test_ids` whenever `sb_res.expected_test_ids` is a non-empty subset, and `sb_res.tests.get(tid) in (None, "passed")` treats an omitted status as passing even when `sb_res.tests` is populated for other tests.
**Why it matters**: Partial sandbox reporting can allow unexecuted or unreported tests to be graded as `resolved=True`.
**Suggested fix**: Compute `expected = set(bundle.tests.test_ids) | set(sb_res.expected_test_ids)`, and when `sb_res.tests` is non-empty, require `sb_res.tests.get(tid) == "passed"` for every `tid in expected`.

### 🟡 `SpecWriter` exposes `candidate.covered_by` to `WRITER`, and `B6` permits empty `requirements`/`interface`, `backend/src/factory/b6/__init__.py:30-39,68,89-90`
**Problem**: `SpecWriter.write` serializes `idea.model_dump()` verbatim into the `WRITER` prompt, exposing `candidate.covered_by` (hidden test node IDs) to `WRITER`, whose output (`TaskSpec`) is given to solvers. In addition, `_parse_spec` does not verify non-empty `requirements`/`interface` or unique requirement IDs, and `Stubber.make_stub_patch` accepts an empty `spec.interface` (`[]`), returning a no-op `Patch(files={})`.
**Why it matters**: Leaking hidden test IDs to `WRITER` risks leaking hidden test hints into `TaskSpec` fields seen by solvers, and an empty `interface` yields a no-op stub that cannot enforce behavioral failure.
**Suggested fix**: Strip `covered_by` when serializing `idea.candidate` for `WRITER`, enforce non-empty `requirements`/`interface` and unique requirement IDs in `_parse_spec`, and reject empty `spec.interface` in `Stubber.make_stub_patch`.

### 🟡 `TestGenerator` omits `test_ids` emptiness check and `repair` file/ID consistency checks, `backend/src/factory/b8/__init__.py:32-49,128-137`
**Problem**: `_parse_suite` rejects empty `suite.files` but accepts `suite.test_ids == []`. In `repair`, `missing_existing` checks `suite.test_ids` without verifying `set(suite.files) <= set(repaired.files)` or that `repaired.requirement_map[witness.requirement_id]` contains at least one ID present in `repaired.test_ids`.
**Why it matters**: A malformed repair response can drop an existing test file while echoing old `test_ids`, or pass the requirement-map check with a nonexistent test ID.
**Suggested fix**: Reject empty `test_ids` in `_parse_suite`, enforce `set(suite.files) <= set(repaired.files)` in `repair`, and require `bool(set(mapped_for_req) & set(repaired.test_ids))`.

### 🟡 Spec and implementation remain out of sync on `repair` return type, difficulty labels, AST matching, and module paths, `docs/specs/0001-member2-intelligence-blocks.md:16-17,23,28-32`
**Problem**: `docs/specs/0001-member2-intelligence-blocks.md` specifies `repair(...) -> TestSuite`, difficulty `"Unresolved"`, symbol-and-line-span AST matching, and submodule paths (`factory.b5.proposer`, `factory.b6.spec_writer`, `factory.b6.stubber`, `factory.b7.solution_generator`, `factory.b8.test_generator`, `factory.b12.eval_harness`), whereas the implementation returns `tuple[TestSuite, dict[str, str]]` from `repair`, classifies `"Noisy"`/`"Inconclusive"`, matches symbols by name without line spans, and exposes all classes from `factory.b*/__init__.py`.
**Why it matters**: Downstream blocks (such as `B9` and `B10`) built against the spec will hit `ModuleNotFoundError`, unpacking mismatches, and enum mismatches.
**Suggested fix**: Update `docs/specs/0001-member2-intelligence-blocks.md` to match the implemented package exports, `repair` return signature, `Stubber.make_stub_patch` options, and `Difficulty` values.

### 🟡 `.gitignore` omits `__pycache__/`, `*.py[cod]`, and `.pytest_cache/`, `.gitignore:1`
**Problem**: `.gitignore` only lists `.env`, causing 9 tracked `.pyc` files in `backend/` to appear modified in `git status`/`git diff` and new `.pyc`/`.pytest_cache/` artifacts to appear untracked after test runs.
**Why it matters**: Running `pytest` pollutes the working tree and diff with binary Python bytecode files.
**Suggested fix**: Add `__pycache__/`, `*.py[cod]`, and `.pytest_cache/` to `.gitignore` and untrack the committed `.pyc` files.

## Nits
- ⚪ `backend/src/factory/b5/__init__.py:159-161`: Normalize `title=idea.title.strip()` and clear `candidate=None` on Type B `TaskIdea` copies so LLM output cannot inject forged `Candidate` metadata.
- ⚪ `backend/src/factory/b6/__init__.py:214,221`: Preserve `\r\n` line endings on CRLF files when replacing function bodies.
- ⚪ `backend/tests/test_member2.py:22`: Importing `TestSuite` (`backend/src/factory/b0/schemas.py:92`) emits 1 `PytestCollectionWarning` during pytest collection; aliasing the import avoids the warning.

## Strengths
- **Round 4 happy-path, prompt-isolation, and `B12` failure coverage**: `test_happy_paths_prompt_isolation_and_b12_failure_modes` (`backend/tests/test_member2.py:442-507`) verifies `SpecWriter.write`, `SolutionGenerator.generate`, and `TestGenerator.generate` happy paths, `repo.local_path` exclusion from `WRITER` prompts, `B5` Type B file diversity/backfill, and `B12` `exit_code=1` failure and `expected_test_ids` subset mismatch grading.
- **Clean `B0`-protocol dependency injection and concise modules**: All five blocks (`b5` 180 lines, `b6` 222 lines, `b7` 104 lines, `b8` 144 lines, `b12` 154 lines) stay well under the 300-line target in `AGENTS.md`, depend only on `B0` contracts (`LLMClient`, `SandboxRunner`), and preserve Type A/B prompt isolation in `B7` and `B8` (`exclude={"candidate"}`).
- **Fail-closed stubbing and overlay grading**: `Stubber.make_stub_patch` defaults `allow_append_new_symbol=False` and validates syntax with `ast.parse`, while `EvalHarness.evaluate` overlays `stub_patch -> solver Patch -> tests` and rejects skipped or empty `expected_test_ids`.

## Test coverage
`backend\.venv\Scripts\python.exe -m pytest backend\tests -v` ran cleanly against the current tree and passed **29 passed, 1 skipped, 1 warning in 0.45s** (15 tests in `backend/tests/test_member2.py`; 14 passed + 1 skipped Windows symlink test in `backend/tests/test_b0.py:121-135`; 1 `PytestCollectionWarning` on `TestSuite`). Round 4 added `test_happy_paths_prompt_isolation_and_b12_failure_modes`, closing the happy-path, `repo.local_path` isolation, `B5` Type B diversity/backfill, and `B12` failure/subset-mismatch items; however, unsafe `allowed_paths` and out-of-allowlist `sig.file` rejection in `SpecWriter` and `Stubber`, empty `allowed_paths` in `Stubber` and `extract_type_a_reference`, empty `files` in `TestGenerator`, Type B `existing_titles`/duplicate-title filtering in `TaskProposer`, and `EvalResult.tokens`/`model` assertions on `B12` error paths remain uncovered as detailed in the Major finding.
