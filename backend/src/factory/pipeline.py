"""E2E pipeline wiring for Coding Task Factory (B0-B12)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, Literal

from factory.b0.config import BudgetConfig, FactoryConfig, ModelConfig
from factory.b0.contracts import LLMClient, SandboxRunner
from factory.b0.errors import FactoryError, PathValidationError
from factory.b0.workspace import validate_relative_path
from factory.b0.schemas import (
    ArenaResult,
    Candidate,
    EvalResult,
    GateResult,
    Patch,
    RepoSpec,
    RunSummary,
    SandboxResult,
    Snapshot,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
    Witness,
)
from factory.b1 import NebiusLLMClient
from factory.b2 import ConTreeSandboxBackend, IsolatedSandboxRunner
from factory.b3 import RepoIngestor
from factory.b4 import CodeAnalyzer
from factory.b4.analyzer import parse_coverage_json
from factory.b5 import TaskProposer
from factory.b6 import SpecWriter, Stubber
from factory.b7 import SolutionGenerator
from factory.b8 import TestGenerator
from factory.b10 import Orchestrator
from factory.b12 import EvalHarness
from factory.gates import (
    DedupeGate,
    FailPassGate,
    FlakinessGate,
    GateContext,
    GatePipeline,
    RegressionGate,
    SecondSolutionGate,
    ShortcutGate,
    SpecAlignGate,
)
from factory.inputs import RunInputs, gather_run_inputs, load_run_inputs, record_run_inputs
from factory.storage import FileStore

_IGNORED_DIRS = {".git", "__pycache__", ".venv", "venv", ".pytest_cache"}


def load_env_file(env_path: Path) -> None:
    """Populate os.environ from a .env file without overwriting existing variables."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def build_factory_config(
    repo_url: str,
    repo_sha: str,
    task_type: Literal["A", "B"] = "B",
    tasks: int = 1,
    replay_mode: bool = False,
    source_run_id: str | None = None,
    budgets: BudgetConfig | None = None,
) -> FactoryConfig:
    """Build FactoryConfig from environment variables."""
    roles = {
        "PROPOSER": os.getenv("MODEL_PROPOSER", ""),
        "WRITER": os.getenv("MODEL_WRITER", ""),
        "SOLVER_A": os.getenv("MODEL_SOLVER_A", ""),
        "SOLVER_B": os.getenv("MODEL_SOLVER_B", ""),
        "TEST_WRITER": os.getenv("MODEL_TEST_WRITER", ""),
        "JUDGE": os.getenv("MODEL_JUDGE", ""),
        "WEAK": os.getenv("MODEL_WEAK", ""),
        "STRONG": os.getenv("MODEL_STRONG", ""),
        "EMBED": os.getenv("MODEL_EMBED", ""),
        "arena_generator": os.getenv("MODEL_SOLVER_B", os.getenv("MODEL_SOLVER_A", "")),
        "arena_witness": os.getenv("MODEL_JUDGE", ""),
        "spec_judge": os.getenv("MODEL_JUDGE", ""),
    }
    models = ModelConfig(
        base_url=os.getenv("NEBIUS_BASE_URL", ""),
        api_key_env="NEBIUS_API_KEY",
        roles={k: v for k, v in roles.items() if v},
    )
    return FactoryConfig(
        repo_url=repo_url,
        repo_sha=repo_sha,
        task_type=task_type,
        tasks=tasks,
        replay_mode=replay_mode,
        source_run_id=source_run_id,
        budgets=budgets or BudgetConfig(),
        models=models,
    )


def _read_repo_files(local_path: str, *, include_tests: bool = True) -> dict[str, str]:
    root = Path(local_path)
    files: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        parts = rel.split("/")
        if any(p in _IGNORED_DIRS for p in parts):
            continue
        if not include_tests and (parts[0] == "tests" or Path(rel).name.startswith("test_")):
            continue
        try:
            files[rel] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
    return files


class _TrustedRepoSandbox:
    """SandboxRunner wrapper for trusted repo baseline/coverage runs (routes protected repo files to trusted_tests)."""

    def __init__(self, inner: SandboxRunner) -> None:
        self._inner = inner

    def run(
        self,
        image: str,
        overlay: Patch,
        cmd: str,
        timeout_s: int,
        trusted_tests: Patch | None = None,
    ) -> SandboxResult:
        safe_overlay: dict[str, str] = {}
        trusted: dict[str, str] = dict(trusted_tests.files) if trusted_tests else {}
        for path, content in overlay.files.items():
            try:
                validate_relative_path(path)
                safe_overlay[path] = content
            except PathValidationError:
                trusted[path] = content
        return self._inner.run(
            image,
            Patch(files=safe_overlay),
            cmd,
            timeout_s,
            trusted_tests=Patch(files=trusted) if trusted else None,
        )


class _RepoOverlaySandbox:
    """SandboxRunner wrapper that provides base non-test repo files via trusted_tests beneath untrusted overlays."""

    def __init__(self, inner: SandboxRunner) -> None:
        self._inner = inner
        self.base_files: dict[str, str] = {}
        self.repo_test_files: dict[str, str] = {}

    def run(
        self,
        image: str,
        overlay: Patch,
        cmd: str,
        timeout_s: int,
        trusted_tests: Patch | None = None,
    ) -> SandboxResult:
        # GateContext/run_sandbox_tests already validated tests and merged them into overlay;
        # route tests/ paths to trusted_tests while keeping source paths in overlay for B2 validation.
        source_overlay: dict[str, str] = {}
        trusted = {k: v for k, v in self.base_files.items() if k not in overlay.files}
        has_overlay_tests = False
        for path, content in overlay.files.items():
            norm = path.replace("\\", "/")
            if norm.startswith("tests/") or norm.split("/")[-1].startswith("test_"):
                trusted[path] = content
                has_overlay_tests = True
            else:
                source_overlay[path] = content
        if not has_overlay_tests and (trusted_tests is None or not trusted_tests.files):
            trusted.update(self.repo_test_files)
        if trusted_tests is not None:
            trusted.update(trusted_tests.files)
        return self._inner.run(
            image,
            Patch(files=source_overlay),
            cmd,
            timeout_s,
            trusted_tests=Patch(files=trusted) if trusted else None,
        )


class _IngestorAdapter:
    def __init__(self, ingestor: RepoIngestor, image_tag: str, test_cmd: str, provider: str) -> None:
        self._ingestor = ingestor
        self._image_tag = image_tag
        self._test_cmd = test_cmd
        self._provider = provider

    def ingest(self, url: str, sha: str, workspace_root: Path) -> RepoSpec:
        import hashlib
        import json
        import subprocess

        cache_dir = workspace_root / ".ctf_cache"
        key = hashlib.sha256(
            f"{url}|{sha}|{self._image_tag}|{self._test_cmd}|{self._provider}".encode("utf-8")
        ).hexdigest()[:24]
        cache_path = cache_dir / f"ingest-{key}.json"
        if cache_path.is_file():
            try:
                cached = RepoSpec.model_validate(json.loads(cache_path.read_text(encoding="utf-8")))
                lp = Path(cached.local_path) if cached.local_path else None
                if (
                    cached.baseline_ok
                    and cached.sha == sha
                    and cached.image_tag == self._image_tag
                    and cached.test_cmd == self._test_cmd
                    and cached.runtime_provider == self._provider
                    and lp is not None
                    and lp.is_dir()
                ):
                    head_ok = True
                    if (lp / ".git").exists():
                        head = subprocess.run(
                            ["git", "-C", str(lp), "rev-parse", "HEAD"],
                            capture_output=True,
                            text=True,
                        )
                        dirty = subprocess.run(
                            ["git", "-C", str(lp), "status", "--porcelain"],
                            capture_output=True,
                            text=True,
                        )
                        head_ok = (
                            head.returncode == 0
                            and head.stdout.strip() == sha
                            and dirty.returncode == 0
                            and not dirty.stdout.strip()
                        )
                    if head_ok:
                        return cached
            except Exception:
                pass
        spec = self._ingestor.ingest(
            url,
            sha,
            workspace_root=workspace_root,
            image_tag=self._image_tag,
            test_cmd=self._test_cmd,
            runtime_provider=self._provider,
        )
        lp = Path(spec.local_path) if spec.local_path else None
        if lp is not None and lp.is_dir():
            has_py = any(
                True
                for p in lp.rglob("*.py")
                if ".git" not in p.parts and ".venv" not in p.parts
            )
            if not has_py:
                raise FactoryError(
                    f"Unsupported repository language for {url}@{sha}: no Python (.py) files found."
                )
        if not spec.baseline_ok:
            raise FactoryError(
                f"Repository baseline test suite failed for {url}@{sha} under test_cmd={self._test_cmd!r}."
            )
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(spec.model_dump_json(indent=2), encoding="utf-8")
        except Exception:
            pass
        return spec


def _decode_coverage_idx(b64_line: str) -> str:
    import base64 as _b64
    import json as _json
    import zlib as _zlib

    payload = _json.loads(_zlib.decompress(_b64.b64decode(b64_line)).decode())
    tests = payload["T"]
    sets = payload["S"]
    return _json.dumps({
        "files": {
            k: {"contexts": {ln: [tests[i] for i in sets[si]] for ln, si in c.items()}}
            for k, c in payload["F"].items()
        }
    })


class _AnalyzerAdapter:
    def __init__(self, analyzer: CodeAnalyzer, sandbox: SandboxRunner, task_type: Literal["A", "B"] = "B") -> None:
        self._analyzer = analyzer
        self._sandbox = sandbox
        self._task_type = task_type

    def rank_candidates(self, repo_spec: RepoSpec) -> list[Candidate]:
        import hashlib
        import json

        cache_dir = (
            Path(repo_spec.local_path).parent / ".ctf_cache"
            if repo_spec.local_path
            else None
        )
        key = hashlib.sha256(
            f"{repo_spec.sha}|{self._task_type}|{repo_spec.image_tag}|{repo_spec.test_cmd}|{repo_spec.dependency_hash}|{repo_spec.immutable_runtime_id}".encode("utf-8")
        ).hexdigest()[:24]
        cache_path = cache_dir / f"analyze-{key}.json" if cache_dir is not None else None
        if cache_path is not None and cache_path.is_file():
            try:
                raw = json.loads(cache_path.read_text(encoding="utf-8"))
                return [Candidate.model_validate(item) for item in raw]
            except Exception:
                pass
        repo_files = _read_repo_files(repo_spec.local_path, include_tests=True)
        base_cmd = repo_spec.test_cmd.replace("--junitxml=/tmp/out/junit.xml", "").strip()
        cov_target = "src" if any(p.startswith("src/") for p in repo_files) else "."
        cmd = (
            f"COVERAGE_FILE=/tmp/.coverage {base_cmd} --cov={cov_target} --cov-context=test "
            f">/tmp/pytest_cov.log 2>&1 && "
            f"COVERAGE_FILE=/tmp/.coverage coverage json -o /tmp/cov.json --show-contexts >/dev/null 2>&1 && "
            f"python3 -c \"import base64,json,zlib; d=json.load(open('/tmp/cov.json')); "
            f"f={{k:{{ln:sorted({{t.split('|')[0] for t in ns if t and ('|run' in t or '|' not in t)}}) for ln,ns in v.get('contexts',{{}}).items() if ns and ns!=['']}} for k,v in d.get('files',{{}}).items() if not k.startswith('tests/')}}; "
            f"T=sorted({{t for c in f.values() for ns in c.values() for t in ns}}); idx={{t:i for i,t in enumerate(T)}}; "
            f"S=sorted({{tuple(idx[t] for t in ns) for c in f.values() for ns in c.values() if ns}}); s_idx={{s:i for i,s in enumerate(S)}}; "
            f"F={{k:{{ln:s_idx[tuple(idx[t] for t in ns)] for ln,ns in c.items() if ns}} for k,c in f.items()}}; "
            f"raw=json.dumps({{'T':T,'S':[list(s) for s in S],'F':F}},separators=(',',':')); "
            f"print('COV_IDX:'+base64.b64encode(zlib.compress(raw.encode(),9)).decode())\""
        )
        res = self._sandbox.run(repo_spec.image_tag, Patch(files=repo_files), cmd, 120)
        b64_line = next(
            (ln.strip()[8:] for ln in reversed(res.stdout_tail.splitlines()) if ln.strip().startswith("COV_IDX:")),
            "",
        )
        json_line = _decode_coverage_idx(b64_line) if b64_line else ""
        if self._task_type == "A" and (res.exit_code != 0 or not json_line):
            raise RuntimeError(
                f"Type A coverage collection failed (exit_code={res.exit_code}): "
                f"stdout_tail={res.stdout_tail[-400:]!r} stderr_tail={res.stderr_tail[-400:]!r}"
            )
        cov_map = parse_coverage_json(json_line) if res.exit_code == 0 and json_line else {}
        ranked = self._analyzer.rank_candidates(repo_spec, coverage=cov_map, task_type=self._task_type)
        if cache_path is not None and cache_dir is not None and ranked:
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(
                    json.dumps([c.model_dump(mode="json") for c in ranked], indent=2),
                    encoding="utf-8",
                )
            except Exception:
                pass
        return ranked


class _ProposerAdapter:
    def __init__(
        self,
        proposer: TaskProposer,
        task_type: Literal["A", "B"] = "B",
        artifacts_dir: Path | None = None,
        run_inputs: RunInputs | None = None,
    ) -> None:
        self._proposer = proposer
        self._task_type = task_type
        self._artifacts_dir = artifacts_dir
        self._run_inputs = run_inputs

    def propose(
        self,
        repo_spec: RepoSpec,
        candidates: list[Candidate],
        count: int,
        rejected_targets: set[str] | None = None,
    ) -> list[TaskIdea]:
        combined_rejected: set[str] = set(rejected_targets or set())
        if self._run_inputs is not None:
            existing_titles = list(self._run_inputs.existing_titles)
        else:
            existing_titles = []
            if self._artifacts_dir and self._artifacts_dir.is_dir():
                for p in sorted(self._artifacts_dir.glob("**/task.json")):
                    try:
                        data = json.loads(p.read_text(encoding="utf-8"))
                        t = data.get("idea", {}).get("title")
                        if t and t not in existing_titles:
                            existing_titles.append(t)
                        gates = data.get("gate_results") or []
                        if data.get("error") is not None or any(
                            g.get("verdict") in ("fail", "error") for g in gates if isinstance(g, dict)
                        ):
                            for tf in data.get("idea", {}).get("target_files") or []:
                                combined_rejected.add(tf)
                    except Exception:
                        pass
        return self._proposer.propose(
            candidates,
            self._task_type,
            count,
            existing_titles=existing_titles,
            rejected_targets=combined_rejected,
        )


class _WriterAdapter:
    def __init__(self, writer: SpecWriter) -> None:
        self._writer = writer

    def write_spec(self, idea: TaskIdea, repo_spec: RepoSpec) -> TaskSpec:
        snippets: list[str] = []
        if repo_spec.local_path:
            for rel in idea.target_files:
                p = Path(repo_spec.local_path) / rel
                if p.is_file():
                    content = p.read_text(encoding="utf-8")
                    if idea.candidate and idea.candidate.file == rel:
                        lines = content.splitlines()
                        s = max(0, idea.candidate.start_line - 15)
                        e = min(len(lines), idea.candidate.end_line + 25)
                        snippet = "\n".join(lines[s:e])
                        snippets.append(f"--- {rel} (target symbol {idea.candidate.symbol} lines {s+1}-{e}) ---\n{snippet}")
                    else:
                        snippets.append(f"--- {rel} ---\n{content[:8000]}")
        context_note = "\n".join(snippets)
        return self._writer.write(
            idea,
            repo_spec,
            feedback=(
                f"allowed_paths MUST only contain source files from target_files ({idea.target_files}). "
                "Never include tests/ or pyproject.toml in allowed_paths or interface. "
                "Preserve the exact existing function/class signatures, attribute names, and return types from the code. "
                "Never override or redefine __new__ on existing classes. Do not propose constructor overrides that break standard instantiation. "
                "If a requirement specifies an optional parameter or default value, the interface signature MUST include that default value (e.g. `name: str = ...`). "
                "Never let requirements contradict the interface signature. "
                "All requirements MUST be strictly implementable ONLY within allowed_paths and candidate symbol. "
                "Do NOT require modifying classes or methods in other files outside allowed_paths. "
                "Each edge_cases entry MUST explicitly state the exact input and expected outcome (e.g. 'X raises ValueError' or 'X is valid'). "
                "Do not invent non-existent default constant names or imports:\n"
                f"{context_note}"
            ),
        )


class _StubberAdapter:
    def __init__(
        self,
        stubber: Stubber,
        overlay_sandbox: _RepoOverlaySandbox,
        task_type: Literal["A", "B"] = "B",
    ) -> None:
        self._stubber = stubber
        self._overlay_sandbox = overlay_sandbox
        self._task_type = task_type
        self.last_snapshot: Snapshot | None = None
        self.last_source_files: dict[str, str] = {}
        self.last_stub_patch: Patch | None = None

    def build_stub_and_snapshot(self, spec: TaskSpec, repo_spec: RepoSpec) -> tuple[Patch, Snapshot]:
        source_files = _read_repo_files(repo_spec.local_path, include_tests=False)
        self.last_source_files = source_files
        all_repo_files = _read_repo_files(repo_spec.local_path, include_tests=True)
        all_files = sorted(all_repo_files.keys())
        repo_test_files = {
            p: c for p, c in all_repo_files.items()
            if p.startswith("tests/") or Path(p).name.startswith("test_")
        }
        hidden_paths = set(repo_test_files.keys())
        if self._task_type == "A":
            hidden_paths.update(spec.allowed_paths)
        self._overlay_sandbox.base_files = source_files
        self._overlay_sandbox.repo_test_files = repo_test_files

        stub_patch = self._stubber.make_stub_patch(
            spec,
            source_files,
            allow_append_new_symbol=(self._task_type == "B"),
        )
        snapshot = self._stubber.make_snapshot(
            snapshot_id=f"snap-{repo_spec.sha[:8]}",
            repo=repo_spec,
            all_files=all_files,
            hidden_paths=hidden_paths,
            stub_patch=stub_patch,
        )
        self.last_snapshot = snapshot
        self.last_stub_patch = stub_patch
        return stub_patch, snapshot


def _extract_symbol_reference_snippet(content: str, symbol: str) -> str:
    """Extract definition, signature, and call conventions for symbol without dumping whole file."""
    base_name = symbol.split(".")[-1]
    lines = content.splitlines()
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if (
            stripped.startswith(f"def {base_name}(")
            or stripped.startswith(f"async def {base_name}(")
            or stripped.startswith(f"class {base_name}")
        ):
            start = max(0, idx - 2)
            end = min(len(lines), idx + 80)
            return "\n".join(lines[start:end])
    return ""


def _build_solver_feedback(
    spec: TaskSpec,
    stub_files: dict[str, str] | None,
) -> str:
    symbols = ", ".join(s.name for s in spec.interface) or "the target symbol"
    req_text = "; ".join(f"{r.id}: {r.text}" for r in spec.requirements)
    edge_text = "; ".join(spec.edge_cases) if spec.edge_cases else "none"

    stub_parts: list[str] = []
    if stub_files:
        for p in spec.allowed_paths:
            if p in stub_files:
                stub_parts.append(f"--- {p} ---\n{stub_files[p]}")
    stub_note = ("\n" + "\n".join(stub_parts)) if stub_parts else ""

    return (
        f"Return the COMPLETE file preserving all existing imports, classes, and other functions "
        f"while implementing {symbols}. Strictly adhere to all requirements ({req_text}) "
        f"and edge cases ({edge_text}). "
        f"Never redefine or override __new__. "
        f"Ensure methods return the expected object (e.g. methods returning self must return self, not None). "
        f"If any requirement specifies an optional parameter or default behavior when an argument is omitted, "
        f"ensure the signature in your implementation provides that default value. "
        f"Ensure valid Python syntax with properly enclosed docstrings."
        f"{stub_note}"
    )


class _SolverAdapter:
    def __init__(self, solver: SolutionGenerator, stubber_adapter: _StubberAdapter) -> None:
        self._solver = solver
        self._stubber = stubber_adapter

    def generate(
        self,
        idea: TaskIdea,
        spec: TaskSpec,
        snapshot: Snapshot,
        role: str = "SOLVER_A",
        feedback: str | None = None,
    ) -> Patch:
        if idea.task_type == "A" and role == "SOLVER_A" and self._stubber.last_source_files:
            return self._solver.extract_type_a_reference(spec, self._stubber.last_source_files)
        stub_files = self._stubber.last_stub_patch.files if self._stubber.last_stub_patch else {}
        base_guidance = _build_solver_feedback(spec, stub_files)
        combined_feedback = f"{base_guidance}\nRetry diagnostic: {feedback}" if feedback else base_guidance
        return self._solver.generate(idea, spec, snapshot, role=role, feedback=combined_feedback)


class _TestGenAdapter:
    def __init__(self, test_gen: TestGenerator) -> None:
        self._test_gen = test_gen

    def generate(
        self,
        idea: TaskIdea,
        spec: TaskSpec,
        snapshot: Snapshot,
        feedback: str | None = None,
    ) -> TestSuite:
        base_feedback = (
            "TestSuite.files MUST only contain pytest test files under 'tests/' "
            "(for example 'tests/test_generated.py'). Never include source files under 'src/'. "
            "Every test file MUST be valid standalone Python with all required imports "
            "(e.g., `import pytest` and importing the target symbol from the package under `src`). "
            "Never test or call __new__ directly. Test only public methods and standard instantiation. "
            "Do not import non-existent constants or symbols not present in the package. "
            "Test ONLY the public behaviors defined in the spec requirements. "
            "Do NOT use @pytest.mark.parametrize; write explicit individual test functions so each test has an exact 1:1 test_id. "
            "Use `pytest.approx` for float comparisons."
        )
        combined = f"{base_feedback}\nRetry diagnostic: {feedback}" if feedback else base_feedback
        suite = self._test_gen.generate(
            idea,
            spec,
            snapshot,
            feedback=combined,
        )
        return self._normalize_test_ids(suite)

    @staticmethod
    def _normalize_test_ids(suite: TestSuite) -> TestSuite:
        if not suite.files:
            return suite
        first_file = sorted(suite.files.keys())[0].replace("\\", "/")
        module_prefix = first_file[:-3].replace("/", ".") if first_file.endswith(".py") else first_file.replace("/", ".")

        def _clean_tid(tid: str) -> str:
            if "::" in tid:
                pfx, name = tid.split("::", 1)
                pfx = pfx.replace("\\", "/")
                if pfx.endswith(".py"):
                    pfx = pfx[:-3]
                pfx = pfx.replace("/", ".")
                return f"{pfx}::{name}"
            return f"{module_prefix}::{tid}"

        normalized_ids = [_clean_tid(tid) for tid in suite.test_ids]
        normalized_map = {
            req: [_clean_tid(tid) for tid in tids]
            for req, tids in suite.requirement_map.items()
        }
        return suite.model_copy(update={"test_ids": normalized_ids, "requirement_map": normalized_map})

    def repair(
        self,
        spec: TaskSpec,
        snapshot: Snapshot,
        suite: TestSuite,
        arena_result: ArenaResult,
    ) -> TestSuite:
        if not arena_result.witnesses and not arena_result.witness_refs:
            return suite
        if arena_result.witnesses:
            witness = arena_result.witnesses[0]
        else:
            req_id = spec.requirements[0].id if spec.requirements else "R1"
            witness = Witness(
                requirement_id=req_id,
                input=None,
                expected=None,
                observed=None,
                alternative_hash=arena_result.witness_refs[0],
                qualification_status="qualified",
            )
        repaired, _ = self._test_gen.repair(spec, suite, witness)
        return self._normalize_test_ids(repaired)


class _GatesAdapter:
    def __init__(
        self,
        pipeline: GatePipeline,
        sandbox: SandboxRunner,
        llm: LLMClient,
        image: str,
        test_cmd: str,
        solver: SolutionGenerator | None = None,
        stubber: _StubberAdapter | None = None,
        run_inputs: RunInputs | None = None,
        timeout_s: int = 60,
    ) -> None:
        self._pipeline = pipeline
        self._sandbox = sandbox
        self._llm = llm
        self._image = image
        self._test_cmd = test_cmd
        self._solver = solver
        self._stubber = stubber
        self._timeout_s = timeout_s
        self._existing_specs: list[str] = list(run_inputs.existing_specs) if run_inputs else []
        self._existing_symbols: list[set[str]] = (
            [set(s) for s in run_inputs.existing_symbols] if run_inputs else []
        )
        self._existing_refs: list[tuple[str, str]] = (
            list(run_inputs.existing_refs) if run_inputs else []
        )
        self.all_comparisons: list[dict[str, object]] = []
        self.g5_ran: bool = False
        self.g5_no_candidates: bool = False
        self._progress_callback: Callable[[dict[str, Any]], None] | None = None
        self.last_second_patch: Patch | None = None

    def add_accepted_bundle(self, bundle: TaskBundle) -> None:
        """Dynamically add newly accepted bundle to dedupe gate context."""
        if bundle.spec:
            t = bundle.spec.title
            d = bundle.spec.description
            txt = f"{t}\n{d}".strip() if t else d.strip()
            if txt and txt not in self._existing_specs:
                self._existing_specs.append(txt)
                syms = {s.name for s in bundle.spec.interface}
                if bundle.idea.candidate and getattr(bundle.idea.candidate, "symbol", None):
                    syms.add(bundle.idea.candidate.symbol)
                self._existing_symbols.append(syms)
                self._existing_refs.append((bundle.run_id, bundle.task_id))

    def verify(self, bundle: TaskBundle) -> tuple[list[GateResult], ArenaResult | None]:
        active_bundle = bundle
        self.last_second_patch = bundle.second_patch

        def _generate_second_patch() -> Patch:
            if (
                self._solver is None
                or self._stubber is None
                or self._stubber.last_snapshot is None
                or active_bundle.spec is None
            ):
                return Patch(files={})
            stub_files = active_bundle.stub_patch.files if active_bundle.stub_patch else {}
            feedback = _build_solver_feedback(
                active_bundle.spec,
                stub_files,
            )
            sec = self._solver.generate(
                active_bundle.idea,
                active_bundle.spec,
                self._stubber.last_snapshot,
                role="SOLVER_B",
                feedback=feedback,
            )
            self.last_second_patch = sec
            return sec

        def _on_gate(gate_name: str, gate_res: GateResult | None) -> None:
            if self._progress_callback is None:
                return
            try:
                if gate_res is None:
                    self._progress_callback(
                        {
                            "stage": "validating",
                            "current_task_id": active_bundle.task_id,
                            "current_gate": gate_name,
                            "current_operation": f"Running gate {gate_name} for {active_bundle.task_id}",
                        }
                    )
                else:
                    self._progress_callback(
                        {
                            "stage": "validating",
                            "current_task_id": active_bundle.task_id,
                            "current_gate": f"{gate_name}:{gate_res.verdict}",
                            "event": f"{active_bundle.task_id}: {gate_name} -> {gate_res.verdict}",
                        }
                    )
            except Exception:
                pass

        ctx = GateContext(
            bundle=active_bundle.model_copy(update={"gate_results": []}),
            sandbox=self._sandbox,
            llm=self._llm,
            image=self._image,
            timeout_s=self._timeout_s,
            test_cmd=self._test_cmd,
            attempt_number=len(active_bundle.attempt_history) + 1,
            existing_specs=list(self._existing_specs),
            existing_symbols=[set(s) for s in self._existing_symbols],
            existing_refs=list(self._existing_refs),
            second_solution_fn=_generate_second_patch,
            on_gate=_on_gate if self._progress_callback is not None else None,
        )
        results = self._pipeline.run(ctx)
        for g in results:
            if g.gate == "G5":
                self.g5_ran = True
                if "No existing specs to compare against" in (g.detail or ""):
                    self.g5_no_candidates = True
        for g in self._pipeline._gates:
            if hasattr(g, "last_comparisons") and g.last_comparisons:
                self.all_comparisons.extend(g.last_comparisons)
                g.last_comparisons = []
        if ctx.bundle.second_patch is not None:
            self.last_second_patch = ctx.bundle.second_patch
        return results, ctx.bundle.arena_result


class _EvalAdapter:
    def __init__(
        self,
        harness: EvalHarness,
        stubber_adapter: _StubberAdapter,
        image: str,
        test_cmd: str,
        models: ModelConfig,
    ) -> None:
        self._harness = harness
        self._stubber = stubber_adapter
        self._image = image
        self._test_cmd = test_cmd
        self._models = models

    def evaluate(self, bundle: TaskBundle, role: str) -> EvalResult:
        if self._stubber.last_snapshot is None:
            raise RuntimeError("Snapshot not available for evaluation")
        return self._harness.evaluate(
            bundle,
            self._stubber.last_snapshot,
            role=role,
            image=self._image,
            test_cmd=self._test_cmd,
            model_name=self._models.roles.get(role, role),
        )


def run_pipeline(
    repo_url: str,
    repo_sha: str,
    run_id: str,
    workspace_root: Path,
    artifacts_dir: Path,
    *,
    task_type: Literal["A", "B"] = "B",
    tasks: int = 1,
    image_tag: str | None = None,
    test_cmd: str = "PYTHONPATH=src pytest -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml",
    replay_mode: bool = False,
    source_run_id: str | None = None,
    budgets: BudgetConfig | None = None,
    llm_override: LLMClient | None = None,
    sandbox_override: SandboxRunner | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> RunSummary:
    """Wire all blocks B1-B12 and execute an E2E Coding Task Factory run."""
    resolved_image = image_tag or os.getenv("CONTREE_IMAGE", "ctf-alpine320-pytest:latest")
    config = build_factory_config(
        repo_url,
        repo_sha,
        task_type=task_type,
        tasks=tasks,
        replay_mode=replay_mode,
        source_run_id=source_run_id,
        budgets=budgets,
    )
    journal_run_id = (source_run_id or run_id) if replay_mode else run_id
    journal_path = artifacts_dir / "runs" / journal_run_id / "llm.jsonl"
    llm = llm_override or NebiusLLMClient(
        model_config=config.models,
        budget_config=config.budgets,
        journal_path=journal_path,
        replay_mode=replay_mode,
    )

    if replay_mode:
        run_inputs = load_run_inputs(artifacts_dir, source_run_id=journal_run_id)
        if run_inputs is None:
            run_inputs = gather_run_inputs(artifacts_dir, exclude_run_id=journal_run_id)
    else:
        run_inputs = gather_run_inputs(artifacts_dir, exclude_run_id=run_id)
        record_run_inputs(artifacts_dir, run_id, run_inputs)

    provider = os.getenv("SANDBOX_PROVIDER", "contree").strip().lower()
    if sandbox_override is not None:
        raw_sandbox = sandbox_override
    else:
        backend = ConTreeSandboxBackend() if provider == "contree" else None
        raw_sandbox = IsolatedSandboxRunner(
            backend=backend,
            max_ops=config.budgets.max_sandbox_ops,
        )
    trusted_sandbox = _TrustedRepoSandbox(raw_sandbox)
    overlay_sandbox = _RepoOverlaySandbox(raw_sandbox)

    stubber_adapter = _StubberAdapter(Stubber(), overlay_sandbox, task_type=config.task_type)
    dedupe_gate = DedupeGate()
    gate_pipeline = GatePipeline(
        [
            FailPassGate(),
            RegressionGate(),
            FlakinessGate(),
            ShortcutGate(),
            dedupe_gate,
            SpecAlignGate(),
            SecondSolutionGate(),
        ]
    )

    solver_gen = SolutionGenerator(llm)
    gates_adapter = _GatesAdapter(
        gate_pipeline,
        overlay_sandbox,
        llm,
        resolved_image,
        test_cmd,
        solver=solver_gen,
        stubber=stubber_adapter,
        run_inputs=run_inputs,
    )
    gates_adapter._progress_callback = progress_callback
    store = FileStore(artifacts_dir)
    orchestrator = Orchestrator(
        config=config,
        ingestor=_IngestorAdapter(RepoIngestor(trusted_sandbox), resolved_image, test_cmd, provider),
        analyzer=_AnalyzerAdapter(CodeAnalyzer(trusted_sandbox), trusted_sandbox, task_type=config.task_type),
        proposer=_ProposerAdapter(TaskProposer(llm), task_type=config.task_type, artifacts_dir=artifacts_dir, run_inputs=run_inputs),
        writer=_WriterAdapter(SpecWriter(llm)),
        stubber=stubber_adapter,
        solver=_SolverAdapter(solver_gen, stubber_adapter),
        test_gen=_TestGenAdapter(TestGenerator(llm)),
        gates=gates_adapter,
        eval_harness=_EvalAdapter(
            EvalHarness(llm, overlay_sandbox), stubber_adapter, resolved_image, test_cmd, config.models
        ),
        store=store,
        llm=llm,
        sandbox=raw_sandbox,
        progress_callback=progress_callback,
    )
    summary = orchestrator.run(run_id, workspace_root)
    from factory.storage.store import _write_json

    run_dir = store._run_dir(run_id)
    comparisons = list(gates_adapter.all_comparisons)
    if comparisons:
        evidence_status = "recorded"
    elif gates_adapter.g5_no_candidates:
        evidence_status = "no_candidates"
    else:
        evidence_status = "unavailable"
    _write_json(
        run_dir / "diversity.json",
        {
            "run_id": run_id,
            "evidence_status": evidence_status,
            "comparisons": comparisons,
        },
    )
    return summary
