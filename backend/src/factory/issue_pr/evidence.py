"""EVIDENCE.md renderer with secret and private test content redaction."""

from __future__ import annotations

from factory.github.client import redact_secrets
from factory.issue_pr.models import IssuePRRunState, TestRunEvidence


def _format_evidence_row(label: str, ev: TestRunEvidence | None) -> str:
    if ev is None:
        return f"| {label} | - | - | not_run | - | 0/0/0/0 | 0.00s |"
    counts = f"{ev.passed}/{ev.failed}/{ev.skipped}/{ev.errors}"
    return (
        f"| {label} | `{ev.command}` | {ev.expected} | {ev.actual} "
        f"| {ev.exit_code} | {counts} | {ev.duration_s:.2f}s |"
    )


def render_evidence_md(run: IssuePRRunState, extra_secrets: list[str] | None = None) -> str:
    """Render a redacted EVIDENCE.md report for a verified issue-to-PR run."""
    lines: list[str] = [
        f"# Verification Evidence: {run.title}",
        "",
        f"- **Run ID**: `{run.run_id}`",
        f"- **Repository**: `{run.owner}/{run.repo}`",
        f"- **Base Branch**: `{run.base_branch}`",
        f"- **Base Commit**: `{run.base_sha}`",
        f"- **Tested Commit**: `{run.tested_commit_sha or 'none'}`",
        f"- **Outcome**: `{run.status}` (Publish eligible: `{run.publish_eligible}`)",
        "",
        "## Request",
        "",
        run.request_text.strip(),
        "",
        "## Acceptance Criteria",
        "",
    ]
    for ac in run.acceptance_criteria:
        lines.append(f"- **{ac.id}**: {ac.text}")

    lines.extend(
        [
            "",
            "## Before and After Test Evidence",
            "",
            "| Stage | Command | Expected | Actual | Exit | Pass/Fail/Skip/Err | Duration |",
            "|---|---|---|---|---:|---|---:|",
            _format_evidence_row("Existing suite (original)", run.before_suite),
            _format_evidence_row("Acceptance tests (original)", run.before_acceptance),
            _format_evidence_row("Acceptance tests (patch)", run.after_acceptance),
            _format_evidence_row("Existing suite (patch)", run.after_suite),
            "",
            "## Gate Outcomes",
            "",
            "| Gate | Verdict | Reason Code | Detail |",
            "|---|---|---|---|",
        ]
    )
    if run.gate_results:
        for g in run.gate_results:
            detail = (g.detail or "").replace("\n", " ")[:200]
            lines.append(f"| {g.gate} | {g.verdict} | `{g.reason_code or '-'}` | {detail} |")
    else:
        lines.append("| - | - | - | No gates executed |")

    if run.changed_files:
        lines.extend(["", "## Changed Files", ""])
        for f in run.changed_files:
            lines.append(f"- `{f}`")

    if run.publish_state.pr_url:
        lines.extend(
            [
                "",
                "## Draft Pull Request",
                "",
                f"- **PR**: #{run.publish_state.pr_number} ({run.publish_state.pr_url})",
                f"- **Head Branch**: `{run.publish_state.branch_name}`",
                f"- **Head Commit**: `{run.publish_state.head_sha}`",
                f"- **Draft**: `{run.publish_state.draft}`",
            ]
        )

    if run.error:
        lines.extend(["", "## Blocking Error", "", f"`{run.error}`"])

    raw_md = "\n".join(lines) + "\n"
    return redact_secrets(raw_md, extra_secrets)
