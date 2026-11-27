"""Test fakes and fixture data for independent block development."""

from typing import Any

from .schemas import (
    Candidate,
    EmbedResult,
    LLMResult,
    Patch,
    RepoSpec,
    Requirement,
    SandboxResult,
    Signature,
    TaskBundle,
    TaskIdea,
    TaskSpec,
    TestSuite,
)


class FakeLLMClient:
    """Deterministic in-memory LLMClient fake for unit tests."""

    def __init__(self, responses: list[LLMResult] | None = None) -> None:
        self._responses = list(responses or [])
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        role: str,
        messages: list[dict[str, str]],
        schema: type[Any] | None = None,
    ) -> LLMResult:
        idx = len(self.calls)
        self.calls.append({"role": role, "messages": messages, "schema": schema})
        if idx < len(self._responses):
            return self._responses[idx]
        return LLMResult(role=role, model="fake-model", content="{}", call_index=idx)

    def embed(self, role: str, texts: list[str]) -> EmbedResult:
        idx = len(self.calls)
        self.calls.append({"role": role, "texts": texts})
        return EmbedResult(
            role=role,
            model="fake-embed",
            vectors=[[0.1, 0.2, 0.3] for _ in texts],
            call_index=idx,
        )


class FakeSandboxRunner:
    """Deterministic in-memory SandboxRunner fake for unit tests."""

    def __init__(self, result: SandboxResult | None = None) -> None:
        self.result = result or SandboxResult(exit_code=0, tests={"tests/test_sample.py::test_ok": "passed"})
        self.calls: list[dict[str, Any]] = []

    def run(
        self,
        image: str,
        overlay: Patch,
        cmd: str,
        timeout_s: int,
    ) -> SandboxResult:
        self.calls.append({"image": image, "overlay": overlay, "cmd": cmd, "timeout_s": timeout_s})
        return self.result


def make_fixture_bundle(task_id: str = "task-001") -> TaskBundle:
    """Return a minimal valid TaskBundle fixture loadable by any block."""
    candidate = Candidate(
        file="src/cart.py",
        symbol="apply_coupon",
        kind="function",
        start_line=10,
        end_line=25,
        loc=16,
        covered_by=["tests/test_cart.py::test_apply_coupon"],
        coverage_pct=100.0,
        score=0.95,
    )
    idea = TaskIdea(
        task_type="B",
        title="Add coupon expiration check",
        rationale="Reject expired coupons with ValueError",
        target_files=["src/cart.py"],
        candidate=candidate,
    )
    spec = TaskSpec(
        title=idea.title,
        description="Apply a coupon to a cart total and reject expired coupons.",
        requirements=[Requirement(id="R1", text="Raise ValueError when coupon is expired.")],
        edge_cases=["Empty coupon code"],
        out_of_scope=["Database persistence"],
        interface=[
            Signature(
                file="src/cart.py",
                name="apply_coupon",
                signature="def apply_coupon(total: float, coupon: dict) -> float:",
                stub_body="raise NotImplementedError",
            )
        ],
        allowed_paths=["src/cart.py"],
    )
    return TaskBundle(
        task_id=task_id,
        idea=idea,
        spec=spec,
        stub_patch=Patch(files={"src/cart.py": "def apply_coupon(total, coupon):\n    raise NotImplementedError\n"}),
        reference_patch=Patch(files={"src/cart.py": "def apply_coupon(total, coupon):\n    return total\n"}),
        tests=TestSuite(
            files={"tests/test_cart.py": "def test_apply_coupon():\n    assert True\n"},
            test_ids=["tests/test_cart.py::test_apply_coupon"],
            requirement_map={"R1": ["tests/test_cart.py::test_apply_coupon"]},
        ),
    )


def make_fixture_repo() -> RepoSpec:
    """Return a minimal valid RepoSpec fixture."""
    return RepoSpec(
        name="tinydb",
        url="https://github.com/msiemens/tinydb",
        sha="0000000000000000000000000000000000000000",
        license="MIT",
        image_tag="tinydb:baseline",
        image_digest="sha256:deadbeef",
        test_cmd="pytest -q",
        baseline_ok=True,
        baseline_duration_s=1.2,
    )
