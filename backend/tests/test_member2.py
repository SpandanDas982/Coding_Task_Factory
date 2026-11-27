"""Acceptance and regression tests for Member 2 blocks: B5, B6, B7, B8, and B12."""

import json

import pytest

from factory.b0 import (
    Candidate,
    EvalResult,
    FakeLLMClient,
    FakeSandboxRunner,
    LLMResult,
    Patch,
    PathValidationError,
    SandboxInfraError,
    SandboxResult,
    SchemaValidationError,
    SecurityPolicyError,
    Signature,
    TaskBundle,
    TaskSpec,
    TestSuite,
    Witness,
    make_fixture_bundle,
)
from factory.b0.fakes import make_fixture_repo
from factory.b5 import TaskProposer
from factory.b6 import SpecWriter, Stubber
from factory.b7 import SolutionGenerator
from factory.b8 import TestGenerator
from factory.b12 import EvalHarness, classify_difficulty


# --- B5: TaskProposer ---


def test_b5_propose_validates_task_type_and_boundaries() -> None:
    proposer = TaskProposer(FakeLLMClient())
    with pytest.raises(ValueError):
        proposer.propose([], task_type="INVALID", quota=1)
    assert proposer.propose([], task_type="A", quota=1) == []
    assert proposer.propose([Candidate(file="a.py", symbol="f", start_line=1, end_line=2, loc=2)], "A", 0) == []


def test_b5_propose_type_a_diversity_and_backfill() -> None:
    c1 = Candidate(
        file="src/a.py", symbol="fn_1", start_line=1, end_line=3, loc=3,
        covered_by=["tests/test_a.py::test_1"], coverage_pct=100.0, score=0.95,
    )
    c2 = Candidate(
        file="src/a.py", symbol="fn_2", start_line=5, end_line=8, loc=4,
        covered_by=["tests/test_a.py::test_2"], coverage_pct=100.0, score=0.90,
    )
    c3 = Candidate(
        file="src/b.py", symbol="fn_3", start_line=1, end_line=3, loc=3,
        covered_by=["tests/test_b.py::test_3"], coverage_pct=100.0, score=0.85,
    )
    c_uncovered = Candidate(
        file="src/c.py", symbol="fn_4", start_line=1, end_line=3, loc=3,
        covered_by=[], coverage_pct=0.0, score=0.99,
    )
    proposer = TaskProposer(FakeLLMClient())
    ideas = proposer.propose([c1, c2, c3, c_uncovered], task_type="A", quota=3)
    assert [i.candidate.symbol for i in ideas if i.candidate] == ["fn_1", "fn_3", "fn_2"]

    # Duplicate title is skipped
    ideas_dup = proposer.propose([c1], task_type="A", quota=1, existing_titles=[ideas[0].title])
    assert ideas_dup == []


def test_b5_propose_type_b_filters_unsafe_paths_and_invalid_json() -> None:
    payload = {
        "ideas": [
            {"task_type": "B", "title": "  ", "rationale": "r", "target_files": ["src/cart.py"]},
            {"task_type": "B", "title": "Bad path", "rationale": "r", "target_files": ["../escape.py"]},
            {"task_type": "B", "title": "Add expiry", "rationale": "r", "target_files": ["src/cart.py"]},
        ]
    }
    llm = FakeLLMClient([LLMResult(role="PROPOSER", model="m1", content=json.dumps(payload))])
    c1 = Candidate(file="src/cart.py", symbol="apply", start_line=1, end_line=4, loc=4)
    ideas = TaskProposer(llm).propose([c1], task_type="B", quota=2)
    assert [i.title for i in ideas] == ["Add expiry"]

    bad_llm = FakeLLMClient([LLMResult(role="PROPOSER", model="m1", content="not json")])
    with pytest.raises(SchemaValidationError):
        TaskProposer(bad_llm).propose([c1], task_type="B", quota=1)


# --- B6: SpecWriter and Stubber ---


def test_b6_spec_writer_rejects_empty_or_unsafe_allowed_paths() -> None:
    bundle = make_fixture_bundle()
    assert bundle.spec is not None
    bad_spec = bundle.spec.model_copy(update={"allowed_paths": []})
    llm = FakeLLMClient([LLMResult(role="WRITER", model="m1", content=bad_spec.model_dump_json())])
    with pytest.raises(SchemaValidationError):
        SpecWriter(llm).write(bundle.idea, make_fixture_repo())


def test_b6_stubber_single_line_class_method_and_type_b_append() -> None:
    src = (
        "def one_liner(x): return x + 1\n\n"
        "class Cart:\n"
        "    def total(self, price):\n"
        "        return price * 2\n"
    )
    spec = TaskSpec(
        title="Stub edge cases",
        description="Test single-line, class method, and Type B append",
        requirements=[],
        interface=[
            Signature(file="src/cart.py", name="one_liner", signature="def one_liner(x):", stub_body="raise NotImplementedError"),
            Signature(file="src/cart.py", name="Cart.total", signature="def total(self, price):", stub_body="raise NotImplementedError"),
            Signature(file="src/cart.py", name="apply_coupon", signature="def apply_coupon(total: float) -> float:", stub_body="raise NotImplementedError"),
        ],
        allowed_paths=["src/cart.py"],
    )
    patch = Stubber().make_stub_patch(
        spec, {"src/cart.py": src}, allow_append_new_symbol=True
    )
    code = patch.files["src/cart.py"]

    ns: dict = {}
    exec(compile(code, "src/cart.py", "exec"), ns)
    with pytest.raises(NotImplementedError):
        ns["one_liner"](1)
    with pytest.raises(NotImplementedError):
        ns["Cart"]().total(10)
    with pytest.raises(NotImplementedError):
        ns["apply_coupon"](10.0)


def test_b6_stubber_snapshot_excludes_hidden_and_git() -> None:
    snap = Stubber().make_snapshot(
        "snap-1",
        make_fixture_repo(),
        ["src/cart.py", "tests/test_cart.py", ".git/HEAD"],
        {"tests/test_cart.py"},
        Patch(files={"src/cart.py": "pass\n"}),
    )
    assert snap.file_manifest == ["src/cart.py"]


# --- B7: SolutionGenerator ---


def test_b7_extract_and_generate_isolation_and_errors() -> None:
    bundle = make_fixture_bundle()
    assert bundle.spec is not None
    snap = Stubber().make_snapshot("snap-1", make_fixture_repo(), ["src/cart.py"], set(), Patch())

    sol_gen = SolutionGenerator(FakeLLMClient())
    with pytest.raises(KeyError):
        sol_gen.extract_type_a_reference(bundle.spec, {})

    ref = sol_gen.extract_type_a_reference(bundle.spec, {"src/cart.py": "def apply_coupon(): return 1\n"})
    assert "src/cart.py" in ref.files

    # Empty patch rejected
    empty_llm = FakeLLMClient([LLMResult(role="SOLVER_A", model="m1", content=Patch(files={}).model_dump_json())])
    with pytest.raises(SchemaValidationError):
        SolutionGenerator(empty_llm).generate(bundle.idea, bundle.spec, snap)

    # Disallowed path rejected and candidate excluded from prompt
    bad_patch = Patch(files={"tests/test_cart.py": "hack"})
    llm_bad = FakeLLMClient([LLMResult(role="SOLVER_A", model="m1", content=bad_patch.model_dump_json())])
    with pytest.raises(PathValidationError):
        SolutionGenerator(llm_bad).generate(bundle.idea, bundle.spec, snap)
    user_payload = json.loads(llm_bad.calls[0]["messages"][1]["content"])
    assert "candidate" not in user_payload["idea"]


# --- B8: TestGenerator ---


def test_b8_validates_paths_syntax_witness_and_preserves_existing_tests() -> None:
    bundle = make_fixture_bundle()
    assert bundle.spec is not None and bundle.tests is not None
    snap = Stubber().make_snapshot("snap-1", make_fixture_repo(), ["src/cart.py"], set(), Patch())

    # Reject non-tests/ path
    unsafe_suite = TestSuite(files={"src/cart.py": "x = 1\n"}, test_ids=["t1"])
    llm_unsafe = FakeLLMClient([LLMResult(role="TEST_WRITER", model="m1", content=unsafe_suite.model_dump_json())])
    with pytest.raises(PathValidationError):
        TestGenerator(llm_unsafe).generate(bundle.idea, bundle.spec, snap)

    # Reject non-qualified witness
    tg = TestGenerator(FakeLLMClient())
    bad_witness = Witness(
        requirement_id="R1", input={}, expected=1, observed=2,
        alternative_hash="a1", qualification_status="invalid",
    )
    with pytest.raises(ValueError):
        tg.repair(bundle.spec, bundle.tests, bad_witness)

    # Reject repair that drops existing tests
    dropped_suite = TestSuite(
        files={"tests/test_cart.py": "def test_expired():\n    assert True\n"},
        test_ids=["tests/test_cart.py::test_expired"],
        requirement_map={"R1": ["tests/test_cart.py::test_expired"]},
    )
    llm_drop = FakeLLMClient([LLMResult(role="TEST_WRITER", model="m1", content=dropped_suite.model_dump_json())])
    qualified_witness = bad_witness.model_copy(update={"qualification_status": "qualified"})
    with pytest.raises(SchemaValidationError):
        TestGenerator(llm_drop).repair(bundle.spec, bundle.tests, qualified_witness)

    # Valid repair preserves existing test IDs and maps witness requirement
    good_repaired = TestSuite(
        files={"tests/test_cart.py": "def test_apply_coupon():\n    assert True\n\ndef test_expired():\n    assert True\n"},
        test_ids=["tests/test_cart.py::test_apply_coupon", "tests/test_cart.py::test_expired"],
        requirement_map={"R1": ["tests/test_cart.py::test_apply_coupon", "tests/test_cart.py::test_expired"]},
    )
    llm_ok = FakeLLMClient([LLMResult(role="TEST_WRITER", model="m1", content=good_repaired.model_dump_json())])
    repaired, prov = TestGenerator(llm_ok).repair(bundle.spec, bundle.tests, qualified_witness)
    assert len(repaired.test_ids) == 2
    assert prov["origin"] == "arena_repair"


# --- B12: EvalHarness ---


def test_b12_evaluate_merges_overlay_tracks_tokens_and_handles_failures() -> None:
    bundle = make_fixture_bundle()
    snap = Stubber().make_snapshot("snap-1", make_fixture_repo(), ["src/cart.py"], set(), Patch())
    valid_patch = Patch(files={"src/cart.py": "def apply_coupon(t, c): return t\n"})

    # Missing tests -> unattempted
    no_tests_bundle = bundle.model_copy(update={"tests": None})
    assert EvalHarness(FakeLLMClient(), FakeSandboxRunner()).evaluate(no_tests_bundle, snap, "WEAK").status == "unattempted"

    # Disallowed patch -> blocked
    bad_patch = Patch(files={"tests/test_cart.py": "cheat"})
    llm_blocked = FakeLLMClient([LLMResult(role="WEAK", model="qwen", content=bad_patch.model_dump_json(), tokens_in=10, tokens_out=5)])
    blocked_res = EvalHarness(llm_blocked, FakeSandboxRunner()).evaluate(bundle, snap, "WEAK")
    assert blocked_res.status == "blocked"
    assert blocked_res.resolved is None

    # SandboxInfraError -> infra_failed
    class _FailingSandbox(FakeSandboxRunner):
        def run(self, image, overlay, cmd, timeout_s):
            raise SandboxInfraError("container crashed")

    llm_ok = FakeLLMClient([LLMResult(role="STRONG", model="glm", content=valid_patch.model_dump_json(), tokens_in=20, tokens_out=30)])
    infra_res = EvalHarness(llm_ok, _FailingSandbox()).evaluate(bundle, snap, "STRONG")
    assert infra_res.status == "infra_failed"
    assert infra_res.tokens == 50

    # Valid run merges stub + solver + tests into overlay and checks expected_test_ids
    sb = FakeSandboxRunner(
        SandboxResult(
            exit_code=0,
            expected_test_ids=["tests/test_cart.py::test_apply_coupon"],
            actual_test_ids=["tests/test_cart.py::test_apply_coupon"],
        )
    )
    llm_ok2 = FakeLLMClient([LLMResult(role="STRONG", model="glm", content=valid_patch.model_dump_json(), tokens_in=20, tokens_out=30)])
    ok_res = EvalHarness(llm_ok2, sb).evaluate(bundle, snap, "STRONG")
    assert ok_res.status == "completed"
    assert ok_res.resolved is True
    assert ok_res.tokens == 50
    assert ok_res.model == "glm"
    overlay_files = sb.calls[0]["overlay"].files
    assert "src/cart.py" in overlay_files
    assert "tests/test_cart.py" in overlay_files


def test_b12_classify_difficulty_matrix() -> None:
    def _res(resolved: bool | None, status: str = "completed") -> EvalResult:
        return EvalResult(model="m", role="WEAK", resolved=resolved, status=status)  # type: ignore[arg-type]

    assert classify_difficulty(_res(True), _res(True)) == "Easy"
    assert classify_difficulty(_res(False), _res(True)) == "Medium"
    assert classify_difficulty(_res(False), _res(False)) == "Hard"
    assert classify_difficulty(_res(True), _res(False)) == "Noisy"
    assert classify_difficulty(_res(None, "infra_failed"), _res(True)) == "Inconclusive"
    assert classify_difficulty(_res(True), _res(None, "blocked")) == "Inconclusive"


def test_b6_multi_signature_new_file_and_class_method_append() -> None:
    # Multiple signatures in a new file must all be preserved
    new_file_spec = TaskSpec(
        title="Multi-sig new file",
        description="Two functions in a new file",
        requirements=[],
        interface=[
            Signature(file="src/new_mod.py", name="fn_one", signature="def fn_one(x):", stub_body="raise NotImplementedError"),
            Signature(file="src/new_mod.py", name="fn_two", signature="def fn_two(y):", stub_body="raise NotImplementedError"),
        ],
        allowed_paths=["src/new_mod.py"],
    )
    new_patch = Stubber().make_stub_patch(new_file_spec, {})
    assert "def fn_one(x):" in new_patch.files["src/new_mod.py"]
    assert "def fn_two(y):" in new_patch.files["src/new_mod.py"]

    # Class.method Type B extension appends inside the class
    cls_src = "class Cart:\n    def existing(self):\n        return 1\n"
    cls_spec = TaskSpec(
        title="Class method append",
        description="Add method to Cart",
        requirements=[],
        interface=[
            Signature(file="src/cart.py", name="Cart.apply_discount", signature="def apply_discount(self, pct):", stub_body="raise NotImplementedError"),
        ],
        allowed_paths=["src/cart.py"],
    )
    cls_patch = Stubber().make_stub_patch(
        cls_spec, {"src/cart.py": cls_src}, allow_append_new_symbol=True
    )
    ns: dict = {}
    exec(compile(cls_patch.files["src/cart.py"], "src/cart.py", "exec"), ns)
    assert ns["Cart"]().existing() == 1
    with pytest.raises(NotImplementedError):
        ns["Cart"]().apply_discount(10)

    # Default (allow_append_new_symbol=False) raises ValueError on missing Type A target
    with pytest.raises(ValueError):
        Stubber().make_stub_patch(cls_spec, {"src/cart.py": cls_src})

    # Single-line class append + Class.method in a new file
    one_line_cls_patch = Stubber().make_stub_patch(
        cls_spec, {"src/cart.py": "class Cart: pass\n"}, allow_append_new_symbol=True
    )
    ns2: dict = {}
    exec(compile(one_line_cls_patch.files["src/cart.py"], "src/cart.py", "exec"), ns2)
    with pytest.raises(NotImplementedError):
        ns2["Cart"]().apply_discount(5)

    new_cls_spec = TaskSpec(
        title="New class file",
        description="Class.method in new file",
        requirements=[],
        interface=[
            Signature(file="src/new_cls.py", name="Box.open", signature="def open(self):", stub_body="raise NotImplementedError"),
        ],
        allowed_paths=["src/new_cls.py"],
    )
    new_cls_patch = Stubber().make_stub_patch(new_cls_spec, {})
    assert "class Box:" in new_cls_patch.files["src/new_cls.py"]


def test_b8_syntax_error_and_prompt_isolation() -> None:
    bundle = make_fixture_bundle()
    assert bundle.spec is not None
    snap = Stubber().make_snapshot("snap-1", make_fixture_repo(), ["src/cart.py"], set(), Patch())

    bad_syntax_suite = TestSuite(files={"tests/test_bad.py": "def broken(:\n"}, test_ids=["t1"])
    llm = FakeLLMClient([LLMResult(role="TEST_WRITER", model="m1", content=bad_syntax_suite.model_dump_json())])
    with pytest.raises(SchemaValidationError):
        TestGenerator(llm).generate(bundle.idea, bundle.spec, snap)
    user_payload = json.loads(llm.calls[0]["messages"][1]["content"])
    assert "candidate" not in user_payload["idea"]


def test_b12_skipped_or_empty_expected_tests_not_resolved() -> None:
    bundle = make_fixture_bundle()
    snap = Stubber().make_snapshot("snap-1", make_fixture_repo(), ["src/cart.py"], set(), Patch())
    valid_patch = Patch(files={"src/cart.py": "def apply_coupon(t, c): return t\n"})

    # Skipped expected test -> resolved=False even with exit_code=0
    llm_skip = FakeLLMClient([LLMResult(role="STRONG", model="glm", content=valid_patch.model_dump_json())])
    sb_skip = FakeSandboxRunner(
        SandboxResult(
            exit_code=0,
            tests={"tests/test_cart.py::test_apply_coupon": "skipped"},
            expected_test_ids=["tests/test_cart.py::test_apply_coupon"],
            actual_test_ids=["tests/test_cart.py::test_apply_coupon"],
        )
    )
    skip_res = EvalHarness(llm_skip, sb_skip).evaluate(bundle, snap, "STRONG")
    assert skip_res.status == "completed"
    assert skip_res.resolved is False

    # Empty expected_test_ids -> resolved=False
    no_id_tests = TestSuite(files={"tests/test_cart.py": "def test_x(): pass\n"}, test_ids=[])
    no_id_bundle = bundle.model_copy(update={"tests": no_id_tests})
    llm_empty = FakeLLMClient([LLMResult(role="STRONG", model="glm", content=valid_patch.model_dump_json())])
    sb_empty = FakeSandboxRunner(SandboxResult(exit_code=0, expected_test_ids=[], actual_test_ids=[]))
    empty_res = EvalHarness(llm_empty, sb_empty).evaluate(no_id_bundle, snap, "STRONG")
    assert empty_res.resolved is False


def test_remaining_error_and_branch_paths() -> None:
    bundle = make_fixture_bundle()
    assert bundle.spec is not None and bundle.tests is not None
    snap = Stubber().make_snapshot("snap-1", make_fixture_repo(), ["src/cart.py"], set(), Patch())

    # SpecWriter invalid JSON -> SchemaValidationError
    with pytest.raises(SchemaValidationError):
        SpecWriter(FakeLLMClient([LLMResult(role="WRITER", model="m1", content="{bad")])).write(
            bundle.idea, make_fixture_repo(), feedback="fix it"
        )

    # SolutionGenerator invalid JSON -> SchemaValidationError
    with pytest.raises(SchemaValidationError):
        SolutionGenerator(FakeLLMClient([LLMResult(role="SOLVER_A", model="m1", content="{bad")])).generate(
            bundle.idea, bundle.spec, snap
        )

    # TestGenerator.repair unmapped witness.requirement_id -> SchemaValidationError
    unmapped = TestSuite(
        files={"tests/test_cart.py": "def test_apply_coupon():\n    assert True\n"},
        test_ids=["tests/test_cart.py::test_apply_coupon"],
        requirement_map={},
    )
    witness = Witness(
        requirement_id="R1", input={}, expected=1, observed=2,
        alternative_hash="a1", qualification_status="qualified",
    )
    with pytest.raises(SchemaValidationError):
        TestGenerator(FakeLLMClient([LLMResult(role="TEST_WRITER", model="m1", content=unmapped.model_dump_json())])).repair(
            bundle.spec, bundle.tests, witness
        )

    # EvalHarness SchemaValidationError -> completed, resolved=False
    bad_json_res = EvalHarness(
        FakeLLMClient([LLMResult(role="WEAK", model="qwen", content="not-json", tokens_in=5, tokens_out=2)]),
        FakeSandboxRunner(),
    ).evaluate(bundle, snap, "WEAK")
    assert bad_json_res.status == "completed"
    assert bad_json_res.resolved is False

    # EvalHarness SecurityPolicyError -> blocked; timed_out -> infra_failed
    class _PolicySandbox(FakeSandboxRunner):
        def run(self, image, overlay, cmd, timeout_s):
            raise SecurityPolicyError("policy failed")

    valid_patch = Patch(files={"src/cart.py": "def apply_coupon(t, c): return t\n"})
    pol_res = EvalHarness(
        FakeLLMClient([LLMResult(role="STRONG", model="glm", content=valid_patch.model_dump_json())]),
        _PolicySandbox(),
    ).evaluate(bundle, snap, "STRONG")
    assert pol_res.status == "blocked"

    to_res = EvalHarness(
        FakeLLMClient([LLMResult(role="STRONG", model="glm", content=valid_patch.model_dump_json())]),
        FakeSandboxRunner(SandboxResult(exit_code=1, timed_out=True)),
    ).evaluate(bundle, snap, "STRONG")
    assert to_res.status == "infra_failed"


def test_happy_paths_prompt_isolation_and_b12_failure_modes() -> None:
    bundle = make_fixture_bundle()
    assert bundle.spec is not None and bundle.tests is not None
    repo = make_fixture_repo().model_copy(update={"local_path": "/secret/host/path"})
    snap = Stubber().make_snapshot("snap-1", repo, ["src/cart.py"], set(), Patch())

    # SpecWriter happy path + excludes repo.local_path
    spec_llm = FakeLLMClient([LLMResult(role="WRITER", model="m1", content=bundle.spec.model_dump_json())])
    written_spec = SpecWriter(spec_llm).write(bundle.idea, repo)
    assert written_spec.title == bundle.spec.title
    assert "/secret/host/path" not in spec_llm.calls[0]["messages"][1]["content"]

    # SolutionGenerator.generate happy path
    valid_patch = Patch(files={"src/cart.py": "def apply_coupon(t, c): return t\n"})
    sol_llm = FakeLLMClient([LLMResult(role="SOLVER_A", model="m1", content=valid_patch.model_dump_json())])
    generated_patch = SolutionGenerator(sol_llm).generate(bundle.idea, bundle.spec, snap)
    assert generated_patch.files == valid_patch.files

    # TestGenerator.generate happy path
    tg_llm = FakeLLMClient([LLMResult(role="TEST_WRITER", model="m1", content=bundle.tests.model_dump_json())])
    generated_suite = TestGenerator(tg_llm).generate(bundle.idea, bundle.spec, snap)
    assert generated_suite.test_ids == bundle.tests.test_ids

    # B5 Type B diversity + backfill
    b5_payload = {
        "ideas": [
            {"task_type": "B", "title": "Idea A1", "rationale": "r", "target_files": ["src/a.py"]},
            {"task_type": "B", "title": "Idea A2", "rationale": "r", "target_files": ["src/a.py"]},
            {"task_type": "B", "title": "Idea B1", "rationale": "r", "target_files": ["src/b.py"]},
        ]
    }
    b5_llm = FakeLLMClient([LLMResult(role="PROPOSER", model="m1", content=json.dumps(b5_payload))])
    b5_ideas = TaskProposer(b5_llm).propose(
        [Candidate(file="src/a.py", symbol="f", start_line=1, end_line=2, loc=2)],
        task_type="B",
        quota=3,
    )
    assert [i.title for i in b5_ideas] == ["Idea A1", "Idea B1", "Idea A2"]

    # B12 normal exit_code != 0 failure
    fail_res = EvalHarness(
        FakeLLMClient([LLMResult(role="WEAK", model="qwen", content=valid_patch.model_dump_json())]),
        FakeSandboxRunner(
            SandboxResult(
                exit_code=1,
                expected_test_ids=["tests/test_cart.py::test_apply_coupon"],
                actual_test_ids=["tests/test_cart.py::test_apply_coupon"],
            )
        ),
    ).evaluate(bundle, snap, "WEAK")
    assert fail_res.status == "completed"
    assert fail_res.resolved is False

    # B12 expected_test_ids subset mismatch -> resolved=False even with exit_code=0
    missing_res = EvalHarness(
        FakeLLMClient([LLMResult(role="STRONG", model="glm", content=valid_patch.model_dump_json())]),
        FakeSandboxRunner(
            SandboxResult(
                exit_code=0,
                expected_test_ids=["tests/test_cart.py::test_apply_coupon", "tests/test_cart.py::test_other"],
                actual_test_ids=["tests/test_cart.py::test_apply_coupon"],
            )
        ),
    ).evaluate(bundle, snap, "STRONG")
    assert missing_res.status == "completed"
    assert missing_res.resolved is False


def test_negative_allowlist_empty_files_and_b12_error_metadata() -> None:
    bundle = make_fixture_bundle()
    assert bundle.spec is not None and bundle.tests is not None
    repo = make_fixture_repo()
    snap = Stubber().make_snapshot("snap-1", repo, ["src/cart.py"], set(), Patch())

    # SpecWriter unsafe allowed_paths and out-of-allowlist sig.file -> PathValidationError
    unsafe_spec = bundle.spec.model_copy(update={"allowed_paths": ["../escape.py"]})
    with pytest.raises(PathValidationError):
        SpecWriter(FakeLLMClient([LLMResult(role="WRITER", model="m1", content=unsafe_spec.model_dump_json())])).write(
            bundle.idea, repo
        )
    out_of_allowlist_spec = bundle.spec.model_copy(
        update={
            "allowed_paths": ["src/other.py"],
            "interface": [
                Signature(file="src/cart.py", name="f", signature="def f():", stub_body="pass")
            ],
        }
    )
    with pytest.raises(PathValidationError):
        SpecWriter(FakeLLMClient([LLMResult(role="WRITER", model="m1", content=out_of_allowlist_spec.model_dump_json())])).write(
            bundle.idea, repo
        )

    # Empty allowed_paths in Stubber and SolutionGenerator.extract_type_a_reference -> SchemaValidationError
    empty_allowed = bundle.spec.model_copy(update={"allowed_paths": []})
    with pytest.raises(SchemaValidationError):
        Stubber().make_stub_patch(empty_allowed, {"src/cart.py": "def f(): pass\n"})
    with pytest.raises(SchemaValidationError):
        SolutionGenerator(FakeLLMClient()).extract_type_a_reference(empty_allowed, {"src/cart.py": "x=1\n"})

    # Empty files in TestGenerator -> SchemaValidationError
    empty_suite = TestSuite(files={}, test_ids=[])
    with pytest.raises(SchemaValidationError):
        TestGenerator(FakeLLMClient([LLMResult(role="TEST_WRITER", model="m1", content=empty_suite.model_dump_json())])).generate(
            bundle.idea, bundle.spec, snap
        )

    # B5 Type B duplicate title filtering
    dup_payload = {
        "ideas": [
            {"task_type": "B", "title": "Existing Idea", "rationale": "r", "target_files": ["src/a.py"]},
            {"task_type": "B", "title": "Fresh Idea", "rationale": "r", "target_files": ["src/a.py"]},
        ]
    }
    dup_ideas = TaskProposer(
        FakeLLMClient([LLMResult(role="PROPOSER", model="m1", content=json.dumps(dup_payload))])
    ).propose(
        [Candidate(file="src/a.py", symbol="f", start_line=1, end_line=2, loc=2)],
        task_type="B",
        quota=2,
        existing_titles=["existing idea"],
    )
    assert [i.title for i in dup_ideas] == ["Fresh Idea"]

    # B12 EvalResult tokens & model assertions on error paths (SecurityPolicyError / timed_out)
    class _PolicySandbox(FakeSandboxRunner):
        def run(self, image, overlay, cmd, timeout_s):
            raise SecurityPolicyError("policy failed")

    valid_patch = Patch(files={"src/cart.py": "def apply_coupon(t, c): return t\n"})
    pol_res = EvalHarness(
        FakeLLMClient([LLMResult(role="STRONG", model="glm-5.3", content=valid_patch.model_dump_json(), tokens_in=11, tokens_out=9)]),
        _PolicySandbox(),
    ).evaluate(bundle, snap, "STRONG")
    assert pol_res.status == "blocked"
    assert pol_res.tokens == 20
    assert pol_res.model == "glm-5.3"

    to_res = EvalHarness(
        FakeLLMClient([LLMResult(role="WEAK", model="qwen-30b", content=valid_patch.model_dump_json(), tokens_in=7, tokens_out=3)]),
        FakeSandboxRunner(SandboxResult(exit_code=1, timed_out=True)),
    ).evaluate(bundle, snap, "WEAK")
    assert to_res.status == "infra_failed"
    assert to_res.tokens == 10
    assert to_res.model == "qwen-30b"
