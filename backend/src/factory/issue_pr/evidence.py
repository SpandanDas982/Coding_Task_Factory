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
        f"- **Tested Patch Hash**: `{run.tested_patch_hash or 'none'}`",
        f"- **Sandbox Image**: `{run.sandbox_image or 'default'}`",
        f"- **Outcome**: `{run.status}` (Publish eligible: `{run.publish_eligible}`)",
        "",
        "## Publish Eligibility & Execution Attestation",
        "",
        f"- **Publish Eligibility**: `{run.publish_eligible}` — status=`{run.status}`, "
        f"gates_passed=`{all({g.gate: g.verdict for g in run.gate_results}.get(f'G{i}') == 'pass' for i in range(1, 8))}`",
        f"- **repro_attempts**: `{run.repro_attempts}`",
        f"- **patch_attempts**: `{run.patch_attempts}`",
        f"- **context_expansions**: `{run.context_expansions}`",
        f"- **sandbox_ops**: `{run.sandbox_ops}`",
        f"- **llm_calls**: `{run.llm_calls}`",
        f"- **Stage History**: `{' -> '.join(run.stage_history) if run.stage_history else 'none'}`",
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

    if run.investigation is not None:
        inv = run.investigation
        lines.extend(
            [
                "",
                "## Investigation",
                "",
                f"- **Classification**: `{inv.classification}`",
                f"- **Summary**: {inv.summary}",
            ]
        )
        if inv.missing_detail:
            lines.append(f"- **Missing Detail**: {inv.missing_detail}")
        if inv.evidence_files:
            lines.append(f"- **Traced Files**: {', '.join(f'`{f}`' for f in inv.evidence_files)}")
        if inv.details:
            lines.extend(["", "```text", *inv.details, "```"])

    if run.unrelated_baseline_failures:
        lines.extend(["", "## Unrelated Baseline Failures (Pre-Existing)", ""])
        for tid in run.unrelated_baseline_failures[:50]:
            lines.append(f"- `{tid}`")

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

    if run.frozen_test_hashes:
        lines.extend(["", "## Frozen Test Hashes (SHA-256)", ""])
        for path, digest in sorted(run.frozen_test_hashes.items()):
            lines.append(f"- `{path}`: `{digest}`")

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

    diagnostics = [
        (label, ev)
        for label, ev in [
            ("Existing suite (original)", run.before_suite),
            ("Acceptance tests (original)", run.before_acceptance),
            ("Acceptance tests (patch)", run.after_acceptance),
            ("Existing suite (patch)", run.after_suite),
        ]
        if ev is not None and ev.diagnostic
    ]
    if diagnostics:
        lines.extend(["", "## Stage Diagnostics", ""])
        for label, ev in diagnostics:
            lines.extend(
                [
                    f"### {label} (exit={ev.exit_code})",
                    f"- Command: `{ev.command}`",
                    "```text",
                    ev.diagnostic or "",
                    "```",
                ]
            )

    raw_md = "\n".join(lines) + "\n"
    return redact_secrets(raw_md, extra_secrets)
