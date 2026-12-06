# SWYRITH by SWYRA | Technical Report

**Team:** BroCode  
**Challenge:** Innodata AI Hackathon, Track 1: Coding Task Factory  
**Repository:** [SpandanDas982/Coding_Task_Factory](https://github.com/SpandanDas982/Coding_Task_Factory)  
**Evidence snapshot:** [ebd8e4830bb2498d899f5f7460008e5405c7912d](https://github.com/SpandanDas982/Coding_Task_Factory/commit/ebd8e4830bb2498d899f5f7460008e5405c7912d), 6 December 2026.

> Submission draft grounded in the repository and the four-page Innodata Participant Guide & Technical Specifications. The generation-model declaration in section 5 must be completed from the original local journals before submission. Recorded results are distinguished from fresh executions and intended capabilities.

## 1. Objective and scope

SWYRITH automates the creation of repository-grounded feature-development tasks. Instead of accepting generated specifications, solutions and tests on trust, it checks them through isolated execution and records inspectable evidence. Its output is a collection of executable benchmark packages, rather than only generated code or prompts.

The official submission uses Type B (new feature or changed behavior) tasks exclusively. Type A restoration, historical TinyDB experiments, replay and Issue-to-Draft-PR are additional capabilities, not substitutes for the five official tasks. Bug-fix tasks are outside the official Track 1 submission scope.

| Baseline property | Value |
|---|---|
| Repository | [pallets/click](https://github.com/pallets/click) |
| Starting commit | `c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0` |
| Upstream license | BSD-3-Clause |
| Task language / runner | Python / pytest |
| Harbor environment | Python 3.12 slim, Git, editable Click installation, `pytest<9` |
| Qualification interface | Harbor 0.25.x; NOP and Oracle |

The starting repository is unmodified in each Harbor environment. The submitted features are intended as new behavior relative to that revision. Upstream novelty must also be checked against current upstream functionality before submission; a passing NOP/Oracle pair alone does not prove upstream novelty. The recorded baseline evidence includes 1,436 passing tests, 23 skips, one expected failure and 30,000 deselected stress cases under the upstream default test configuration. Stress cases were not counted as executed passing tests.

## 2. Architecture and workflow

```mermaid
flowchart TD
    A[Pinned repository] --> B[Ingestion and baseline tests]
    B --> C[AST and coverage analysis]
    C --> D[LLM feature proposer]
    D --> E[Frozen specification and stub]
    E --> F[Reference solver]
    E --> G[Independent hidden test writer]
    F --> H[G1-G7 sandbox validation]
    G --> H
    H --> I{Gate outcome}
    I -->|Repairable| J[Bounded failure-aware repair]
    J --> H
    I -->|Reject| K[Failure evidence]
    I -->|Accept| L[Task Passport and blind evaluation]
    L --> M[Harbor package exporter]
    M --> N[Pristine NOP and Oracle trials]
    N --> O{Strict qualification}
    O -->|Pass| P[Qualified packages and evidence]
    O -->|Fail| K
    P --> Q[Read-only evidence dashboard]
```

The specification fixes the required behavior, allowed edit paths and target interface. Reference generation and hidden-test generation use separate roles. The evaluated solver is intended to receive the task requirements and repository context, not the reference solution or hidden grading suite. The organizer can inspect all artifacts, but evaluated agents must not be given unrestricted access to the submission tree. Independence is a property of the evaluation inputs, not simply of the dashboard's redaction.

### Module responsibilities

Paths in this table are relative to `backend/src/factory/`, unless otherwise stated.

| Module | Responsibility |
|---|---|
| `b0/` | Typed contracts, schemas, configuration, budgets, path validation and error types |
| `b1/` | Configurable Nebius model client, structured generation and recorded responses |
| `b2/` | ConTree / Docker execution adapters, runtime policy and JUnit parsing |
| `b3/` | Clone and pin repository, check license and baseline stability |
| `b4/` | Python AST symbol extraction and test coverage context |
| `b5/` | Repository-grounded candidate proposal, ranking and previous-candidate context |
| `b6/` | Task specification and implementation stub |
| `b7/` | Reference and independent second-solution generation, edit-path checks |
| `b8/` | Hidden-test generation, schema/syntax validation and bounded repair |
| `gates/` | G1-G7 verification, adversarial evaluation and diversity checks |
| `b10/orchestrator.py` | Pipeline execution, budget checks, rejection and failure-aware retries |
| `b12/` | Blind WEAK/STRONG evaluation using recorded task specifications |
| `storage/`, `inputs.py` | File-backed evidence, recorded inputs and Passport hashes |
| `harbor/exporter.py` | Export instructions, solution, environment, tests and metadata |
| `harbor/qualify.py` | Historical accepted-task recovery and bounded Harbor qualification |
| `pipeline.py`, `cli.py` | Runtime wiring and command-line entry points |
| `api/` | FastAPI run/task/evidence endpoints and authenticated submission controls |
| `github/`, `issue_pr/` | Optional authorized repository and draft-PR workflow |
| `frontend/` (repository root) | React/TypeScript dashboard and local read-only demo |

### Design decisions and trade-offs

- Use source-grounded Python analysis rather than asking a model to invent a task without repository context.
- Separate proposal, specification, solving, test writing and judging roles to reduce coupled generation errors.
- Freeze the specification and preserve valid intermediate artifacts during classified retries. Reject ambiguous failures rather than weakening tests to fit a solution.
- Pin source commits and preserve package/artifact hashes so reviewers can inspect the actual submitted versions.
- Prefer bounded, testable features. This improves generation feasibility but can concentrate proposals around similar interfaces.
- Store evidence as files and JSON to make the prototype inspectable without a database or model credentials.
- Support recorded-response replay as an additional capability. The current Click samples are recorded live runs, not demonstrated Click replay pairs.

## 3. Task variation and sample outputs

Candidate variation uses AST and coverage information, feature proposals, prior task titles/specifications/targets, G5 similarity with symbol overlap, and final review of the feature semantics. The saved Click G5 results use a TF-IDF fallback (the first task has no prior specification to compare). One duplicate configuration-fallback task was removed during final package selection.

Each package below starts from the same pinned Click revision. The table explains distinct intended behavior, not merely different names.

| Harbor package under `samples/harbor_tasks/` | Feature target | Behavioral distinction |
|---|---|---|
| `click-h3-qualify-002-task-001` | `examples/aliases/aliases.py`: `Config.read_config` | Read environment-variable fallback values when configuration values are missing or empty. |
| `click-h4-batch-004-task-001` | `src/click/globals.py`: `get_current_context` | Retrieve a context from custom storage while maintaining the original default and silent/missing-context behavior. |
| `click-h4-1796504874-62cf-task-001` | `src/click/decorators.py`: `pass_context` | Inject a context retrieved by a custom callable into a decorated command. |
| `click-h4-1796504874-62cf-task-002` | `src/click/decorators.py`: `pass_obj` | Select a context attribute using a configurable `storage_key`, rather than always using `obj`. |
| `click-h4-1796508566-87a9-task-001` | `src/click/decorators.py`: `make_pass_decorator` | Supply custom object retrieval in a typed decorator factory instead of default context object discovery/creation. |

Four features relate to context/object storage. Their public interfaces and effects differ, but their thematic similarity remains a material novelty/diversity risk under the organizer's substantive variation requirement. G5 passing does not establish organizer acceptance. No claim of complete semantic uniqueness is made.

Every task directory provides `instruction.md`, `task.toml`, `environment/Dockerfile`, `solution/` (executable reference application), and `tests/` (including `fail_to_pass.json`, `pass_to_pass.json` and the verifier script). In evaluated runs, the requirement document is the only task-specific material visible to the coding agent. Tests and reference material remain evaluator-side.

## 4. Validation and acceptance

| Gate | Internal check |
|---|---|
| G1 | Stub fails behavioral tests; reference passes. |
| G2 | Original regression suite remains green for Type B. |
| G3 | Three clean executions check repeatability and instability. |
| G4 | Adversarial Arena checks qualified incorrect alternatives and bounded test repair. |
| G5 | Compare prior specifications and target symbols for duplication. |
| G6 | Check specification-to-test alignment. |
| G7 | Verify an independent second solution. |

Internal acceptance and official Harbor qualification are different. Harbor NOP uses the untouched source; Oracle applies the reference implementation. A package qualifies only when the NOP reward is exactly 0.0, the Oracle reward is exactly 1.0, regression checks pass and execution evidence is complete without infrastructure errors. An environmental crash or a zero reward caused by regression failures is not a valid NOP result. Reward is proportional to feature-test success when regressions pass; all feature tests must fail under NOP for the required zero reward.

### Recorded Harbor results

| Target | NOP reward | NOP feature tests passed | Oracle reward | Oracle feature tests passed |
|---|---:|---:|---:|---:|
| `Config.read_config` | 0.0 | 0/3 | 1.0 | 3/3 |
| `get_current_context` | 0.0 | 0/6 | 1.0 | 6/6 |
| `pass_context` | 0.0 | 0/5 | 1.0 | 5/5 |
| `pass_obj` | 0.0 | 0/6 | 1.0 | 6/6 |
| `make_pass_decorator` | 0.0 | 0/10 | 1.0 | 10/10 |
| **Total** | **5/5 expected** | **0/30** | **5/5 expected** | **30/30** |

Ten recorded trials completed with zero reported exceptions and zero verifier-reported regression failures. Counts refer to the final scored feature suites, not all compatibility or upstream tests. Five Task Passports were reported verified. All five stored gate records report seven passes. Passport verification establishes consistency with stored hashes, not a formal correctness or authenticity guarantee.

**Arena limitations:** The five committed `arena.json` files record 12 invalid and one unresolved alternative, zero killed and zero survived alternatives. Although G4 recorded pass verdicts, these records do not establish successful rejection of qualified wrong alternatives on the submitted Click tasks. A historical TinyDB experiment reported one killed alternative; it is not Click evidence.

**Independent model evaluation:** All five stored WEAK and all five STRONG entries have `resolved=false`. One STRONG entry has zero recorded tokens and time; do not treat it as a fully evidenced completed inference. G7 second-solution passes are separate from WEAK/STRONG scores. These samples cannot establish general model rankings.

## 5. Model and tool declaration

### Verified model identities and role provenance

The public `eval.json` artifacts identify the following evaluation models. The other generation roles are evidenced by per-role usage in the run summaries, but those summaries do not identify the exact model for each role. The public run manifests also have empty `call_journal_hash` values. Therefore, the exact generation model IDs cannot be independently reconstructed from public samples alone.

| Actual role | Model ID / status | Purpose |
|---|---|---|
| WEAK | `Qwen/Qwen3-30B-A3B-Instruct-2507` | Independent evaluation attempt |
| STRONG | `MiniMaxAI/MiniMax-M3.1-Flash` | Independent evaluation attempt |
| PROPOSER | Verify from local journal | Candidate discovery |
| WRITER | Verify from local journal | Frozen specification |
| SOLVER_A | Verify from local journal | Reference implementation |
| TEST_WRITER | Verify from local journal | Hidden behavioral tests |
| SOLVER_B | Verify from local journal | Independent second solution |
| `arena_generator` | Verify from local journal | Adversarial alternatives |
| `arena_witness` | Verify from local journal | Requirement-linked counterexamples |
| `spec_judge` | Verify from local journal | Specification alignment |
| `dedupe_embed` / embedding role | Verify whether invoked, model ID if invoked | Semantic similarity; TF-IDF fallback recorded |

**Required finalization:** Replace the journal-verification entries with the actual provider model IDs per role and run, taken from the original `artifacts/runs/runs/<run_id>/llm.jsonl` records or the actual journal locations. List changes/fallbacks if model assignments differ between runs. Do not substitute `.env.example` placeholders or historical TinyDB model choices for the Click models. If records are missing, explicitly declare the missing provenance. A sanitized role/model inventory with evidence hashes and an explanation of redaction is appropriate; do not expose raw prompts, hidden tests, API keys or private journals in the public declaration.

### Tools and reused components

| Tool / component | Use |
|---|---|
| Nebius Token Factory / OpenAI-compatible client | Model inference for configurable specialist roles |
| ConTree Sandbox / `contree-sdk` | Recorded Click generation execution provider (run manifests identify `contree`) |
| Docker | Container-based Harbor execution; alternative sandbox implementation |
| Harbor 0.25.x | Official NOP/Oracle task qualification |
| Python, pytest, AST and coverage analysis | Pipeline implementation, test execution and target extraction |
| Git, GitHub API / App | Pinned source revisions, optional repository authorization and draft PR workflow |
| FastAPI, Pydantic, Uvicorn | Typed contracts and dashboard service |
| React, TypeScript, Vite, Tailwind CSS, pnpm | Local dashboard and build tooling |
| JSON, SHA-256, JUnit XML | Evidence persistence, integrity checks and test reports |
| uv / pip | Dependency installation |
| Click | Reused upstream target library; see `../THIRD_PARTY_NOTICES.md` |

The team must declare any additional coding assistants, AI development tools, model providers and reused components actually used during the hackathon. Confirm their exact product/model names locally; the submitted pipeline is not the same as the tools used to develop it. No provider costs are estimated without actual billing evidence.

## 6. Execution metrics, failures and manual interventions

Selected final run summaries in `samples/runs/` contain the following measurements.

| Run ID | Accepted / proposed | Tokens | Wall time (s) | Sandbox operations |
|---|---:|---:|---:|---:|
| `click-h3-qualify-002` | 1/1 | 118,936 | 1,807.42 | 17 |
| `click-h4-batch-004` | 1/1 | 68,976 | 1,533.84 | 14 |
| `click-h4-1796504874-62cf` | 2/2 | 310,676 | 1,821.43 | 22 |
| `click-h4-1796508566-87a9` | 1/1 | 104,081 | 681.77 | 9 |
| **Selected runs total** | **5/5** | **602,669** | **5,844.46** | **62** |

Combined generation wall time is approximately 97 minutes 24 seconds. These are sums over four selected successful runs, including their internal retries. They exclude discarded runs, previous failed attempts and separate Harbor qualification. They do not establish a 100% overall acceptance rate or the total project cost.

Recorded development failures included invalid patch paths, malformed model JSON, incorrect reference implementations, generated tests referencing nonexistent private APIs, missing shell-completion environment setup and invalid generated Python syntax. Repairs introduced path/schema validation, candidate ranking, failure-aware retries and historical accepted-task recovery.

**Manual interventions:** The team reports autonomous generation of candidate ideas, specifications, reference implementations and hidden tests. During post-export review, backward-compatibility tests were manually reclassified from scored `fail_to_pass` tests to `pass_to_pass`; those tests were retained and executed. A duplicate `Config.read_config` package was removed and a recovered accepted package selected instead. Harbor NOP and Oracle were rerun on the final packages. These interventions are disclosed, not represented as automatic qualification behavior. The local journal and package history should be audited to substantiate the claimed generation independence and record the exact affected tests.

**Additional rehearsal:** A team-reported Debian execution of the `Config.read_config` package on 6 December produced NOP 0.0 in 22 seconds and Oracle 1.0 in 27 seconds, both with zero exceptions and zero verifier-reported regression failures. The reported LiteLLM cost-map download warning did not prevent completion. The fresh run's raw logs should be retained separately if available; do not count it as part of the ten committed submission trials.

## 7. Reproduction and evidence access

Prerequisites: Git, Python >=3.12, an appropriate Node.js/pnpm environment and the installed backend dependencies. Install the backend with its declared dependencies (including any runtime dependencies required by the actual imports). Use the repository's tested setup instructions. Harbor reproduction additionally requires Docker running Linux containers and Harbor 0.25.x. Fresh generation requires a compatible sandbox image, declared model roles and credentials supplied via environment variables.

### A. Inspect recorded results without paid inference

From the repository root on Linux, after setup:

```bash
bash start_demo.sh
```

Open `http://127.0.0.1:5173/dashboard/runs`. The script points to `samples/runs/`, disables new run submission and enables local read-only demo mode. It does not need model or GitHub credentials to inspect the saved artifacts. See [DEMO_GUIDE.md](DEMO_GUIDE.md) for setup and Windows instructions when included by the maintainers.

### B. Re-run all five Harbor packages

From the repository root on a configured Linux host:

```bash
# Install Harbor into a suitable Python environment first.
python -m pip install 'harbor==0.25.*'
harbor --version
docker info >/dev/null
set -e
OUT=$(mktemp -d /tmp/swyrith-harbor-XXXXXX)
for task in samples/harbor_tasks/*; do
  [ -f "$task/task.toml" ] || continue
  name=$(basename "$task")
  harbor run -p "$task" -a nop -k 1 -o "$OUT/$name/nop" --no-delete -y
  harbor run -p "$task" -a oracle -k 1 -o "$OUT/$name/oracle" --no-delete -y
done
find "$OUT" -name verdict.json -print -exec cat {} \;
```

Inspect each actual `result.json`, verifier verdict and JUnit file. A completed CLI invocation by itself is not proof that the expected reward was achieved. This procedure validates existing packages without requesting LLM generation.

### C. Fresh autonomous qualification (paid, bounded)

After setting up `backend/.venv`, the configured sandbox, environment credentials and Harbor in the backend environment, the Click campaign entry point is:

```bash
PYTHONPATH=backend/src backend/.venv/bin/python -u \
  -m factory.harbor.qualify --target-count 5
```

It targets the pinned Click commit and writes under `artifacts/`, not the committed samples. Defaults include up to five generation attempts and a 5,400-second campaign budget; success is not guaranteed and underlying operations may have separate timeouts. `--recover-only` is intended to qualify existing eligible internal bundles without new inference. Do not run this during documentation cleanup. For a repeatability assessment, start a new isolated workspace and artifact store rather than deleting existing evidence. The current CLI uses fixed default campaign directories; the exact fresh-run isolation procedure must be documented and verified by the maintainers.

### Evidence index

- [Five Harbor packages](../samples/harbor_tasks/)
- [Recorded Harbor evidence manifest](../samples/evidence/harbor/manifest.json)
- [Raw Harbor trials and JUnit reports](../samples/evidence/harbor/)
- [Four saved generation runs, Passports, gate/arena/evaluation records](../samples/runs/)
- [Release evidence and disclosures](EVIDENCE.md)
- [Security scope](SECURITY.md)

## 8. Known limitations and final compliance boundaries

- The current pipeline targets compatible Python/pytest repositories. Unseen-repository tests reported missing `freezegun` and `hypothesis` in the default image and a changing JUnit test set. Automated dependency preparation is not fully connected to Task Factory. No universal language/repository support is claimed.
- The last reported offline suite after portability changes had 259 passing and four failing tests; a complete suite was not independently rerun for this report. Unchanged test files alone do not prove failures are pre-existing. Keep the exact failure IDs and comparison evidence in `EVIDENCE.md`.
- Generation is token-intensive. Failed attempts and retry cost are material; a curated sample set does not represent the campaign-wide yield.
- Adversarial testing on the five Click tasks is limited, as detailed in section 4. Stronger mutation evidence is recommended, not claimed.
- The four storage-related features carry a real diversity risk; final upstream novelty and semantic differentiation require review.
- Local read-only inspection is supported. Fresh Windows execution and broader public/multi-user deployment are not certified.
- The original private journals, full generation model mapping, detailed manual test-classification diff and development-tool declarations require final local verification. Keep credentials and hidden evaluation material outside evaluated agent contexts. Do not publish raw journals merely to fill an evidence gap.
- The upstream Click BSD-3-Clause notice is separate from the project's own licensing. A root project license requires the owners' approval; no license grant is inferred from repository visibility.

The official deliverables are the runnable code, inspectable task packages, validation evidence, technical explanation and end-to-end walkthrough. The final video should show genuine pipeline execution (time-compressed if necessary), clearly labeled saved results and actual Harbor validation. Do not portray a fixture, illustrative animation or saved dashboard as a newly executed generation run.
