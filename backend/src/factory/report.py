"""Evidence report generator (`reports/EVIDENCE.md`) from saved run artifacts."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from factory.b0.schemas import ArenaResult, EvalResult, GateResult, RunManifest, RunSummary
from factory.storage.store import FileStore


@dataclass
class _RunRecord:
    run_id: str
    category: str  # "live" | "replay" | "fixture"
    mode: str
    source_run_id: str | None
    manifest: RunManifest | None
    summary: RunSummary | None
    gates: list[GateResult]
    evals: list[EvalResult]
    arenas: list[ArenaResult]


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _classify_run(manifest: RunManifest | None, run_id: str) -> tuple[str, str, str | None]:
    if manifest is None:
        category = "fixture" if run_id.startswith("demo-") else "live"
        return category, "live", None
    is_fixture = manifest.provider_identity == "fixture" or manifest.runtime_identity == "py312-fixture"
    mode = manifest.mode or "live"
    src = manifest.source_run_id
    if is_fixture:
        return "fixture", mode, src
    if mode == "replay" or src:
        return "replay", "replay", src
    return "live", mode, src


def _collect_runs(artifacts_dir: Path) -> list[_RunRecord]:
    if not artifacts_dir.is_dir():
        return []
    records: list[_RunRecord] = []
    for entry in sorted(artifacts_dir.iterdir()):
        if not entry.is_dir() or entry.name in ("runs", "bundles", "inputs"):
            continue
        manifest_raw = _load_json(entry / "manifest.json")
        summary_raw = _load_json(entry / "summary.json")
        if manifest_raw is None and summary_raw is None:
            continue
        manifest = RunManifest.model_validate(manifest_raw) if isinstance(manifest_raw, dict) else None
        summary = RunSummary.model_validate(summary_raw) if isinstance(summary_raw, dict) else None
        category, mode, src = _classify_run(manifest, entry.name)

        gates: list[GateResult] = []
        evals: list[EvalResult] = []
        arenas: list[ArenaResult] = []
        tasks_dir = entry / "tasks"
        if tasks_dir.is_dir():
            for tdir in sorted(tasks_dir.iterdir()):
                if not tdir.is_dir():
                    continue
                g_raw = _load_json(tdir / "gates.json")
                if isinstance(g_raw, list):
                    gates.extend(GateResult.model_validate(g) for g in g_raw)
                e_raw = _load_json(tdir / "eval.json")
                if isinstance(e_raw, list):
                    evals.extend(EvalResult.model_validate(e) for e in e_raw)
                a_raw = _load_json(tdir / "arena.json")
                if isinstance(a_raw, dict):
                    arenas.append(ArenaResult.model_validate(a_raw))

        records.append(
            _RunRecord(
                run_id=entry.name,
                category=category,
                mode=mode,
                source_run_id=src,
                manifest=manifest,
                summary=summary,
                gates=gates,
                evals=evals,
                arenas=arenas,
            )
        )
    return records


def _funnel_table(records: list[_RunRecord], include_total: bool = True) -> list[str]:
    if not records:
        return ["No runs recorded."]
    lines = [
        "| Run ID | Mode | Proposed | Accepted | Rejected | Errored | Blocked | Zero-proposal |",
        "|---|---|---:|---:|---:|---:|---|---|",
    ]
    tot_p = tot_a = tot_r = tot_e = 0
    for rec in records:
        s = rec.summary
        if s is None:
            lines.append(f"| `{rec.run_id}` | {rec.mode} | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |")
            continue
        tot_p += s.proposed
        tot_a += s.accepted
        tot_r += s.rejected
        tot_e += s.errored
        zero = "Yes" if s.proposed == 0 else "No"
        blocked = "Yes" if s.blocked else "No"
        lines.append(f"| `{rec.run_id}` | {rec.mode} | {s.proposed} | {s.accepted} | {s.rejected} | {s.errored} | {blocked} | {zero} |")
    if include_total:
        lines.append(f"| Total | - | {tot_p} | {tot_a} | {tot_r} | {tot_e} | - | - |")
    return lines


def _replay_parity_lines(records: list[_RunRecord], store: FileStore) -> list[str]:
    replays = [r for r in records if r.mode == "replay" or r.source_run_id]
    if not replays:
        return ["No replay runs recorded."]
    lines = [
        "| Replay Run | Source Run | Category | Parity | Details |",
        "|---|---|---|---|---|",
    ]
    for rec in replays:
        if not rec.source_run_id:
            lines.append(f"| `{rec.run_id}` | unavailable | {rec.category} | unavailable | missing source_run_id |")
            continue
        try:
            diff = store.diff_runs(rec.source_run_id, rec.run_id)
            d = diff.details
            matched = not (d.get("added_tasks") or d.get("removed_tasks") or d.get("changed_tasks"))
            status = "matched" if matched else "mismatched"
            detail = f"added={len(d.get('added_tasks', []))}, removed={len(d.get('removed_tasks', []))}, changed={len(d.get('changed_tasks', []))}"
            lines.append(f"| `{rec.run_id}` | `{rec.source_run_id}` | {rec.category} | {status} | {detail} |")
        except Exception as exc:
            lines.append(f"| `{rec.run_id}` | `{rec.source_run_id}` | {rec.category} | unavailable | {exc} |")
    return lines


def _eval_lines(records: list[_RunRecord], label: str) -> list[str]:
    counts: dict[str, Counter[str]] = {"WEAK": Counter(), "STRONG": Counter()}
    for rec in records:
        for ev in rec.evals:
            role = ev.role if ev.role in counts else "OTHER"
            counts.setdefault(role, Counter())
            if ev.status != "completed":
                counts[role]["infra_error"] += 1
            elif ev.resolved:
                counts[role]["resolved"] += 1
            else:
                counts[role]["unresolved"] += 1
            counts[role]["total"] += 1
    if not any(c["total"] > 0 for c in counts.values()):
        return [f"- {label}: unavailable (no evaluation records)"]
    lines = [f"- **{label}:**"]
    for role in ("WEAK", "STRONG"):
        c = counts[role]
        lines.append(
            f"  - `{role}`: resolved={c['resolved']}, unresolved={c['unresolved']}, infra_error={c['infra_error']}, total={c['total']}"
        )
    return lines


def _arena_lines(records: list[_RunRecord], label: str) -> list[str]:
    counts: Counter[str] = Counter()
    repairs = 0
    for rec in records:
        for arena in rec.arenas:
            for outcome in arena.outcomes.values():
                counts[outcome] += 1
            if arena.repair_attempt > 0:
                repairs += 1
    total = sum(counts.values())
    if total == 0:
        return [f"- {label}: unavailable (no Arena records)"]
    return [
        f"- **{label}:** killed={counts['killed']}, survived={counts['survived']}, invalid={counts['invalid']}, unresolved={counts['unresolved']}, total={total}, tasks_with_repair={repairs}"
    ]


def _timing_lines(records: list[_RunRecord], label: str) -> list[str]:
    summaries = [r.summary for r in records if r.summary is not None]
    if not summaries:
        return [f"- **{label}:** wall_time=unavailable (n=0), provider_time=unavailable (n=0), sandbox_duration=unavailable (n=0), tokens=unavailable (n=0), cost=unavailable"]
    n = len(summaries)
    wall = sum(s.wall_time_s for s in summaries)
    prov = sum(s.provider_time_s for s in summaries)
    sbx = sum(s.sandbox_duration_s for s in summaries)
    retry = sum(s.retry_time_s for s in summaries)
    toks = sum(s.tokens_used for s in summaries)
    ops = sum(s.sandbox_ops_used for s in summaries)
    return [
        f"- **{label} (n={n}):** wall_time_s={wall:.4f}, provider_time_s={prov:.4f}, sandbox_duration_s={sbx:.4f}, retry_time_s={retry:.4f}, tokens_used={toks}, sandbox_ops_used={ops}, cost=unavailable"
    ]


def generate_evidence_report(
    artifacts_dir: Path = Path("./artifacts"),
    output_path: Path = Path("reports/EVIDENCE.md"),
) -> str:
    """Generate reports/EVIDENCE.md from saved artifacts, keeping fixtures separate from live runs."""
    records = _collect_runs(artifacts_dir)
    store = FileStore(artifacts_dir)

    live = [r for r in records if r.category == "live"]
    replays = [r for r in records if r.category == "replay"]
    fixtures = [r for r in records if r.category == "fixture"]

    live_accepted = sum(r.summary.accepted for r in live if r.summary is not None)
    live_status = "RECORDED" if live_accepted > 0 else "HOLD"

    lines: list[str] = [
        "# Coding Task Factory Evidence Report",
        "",
        f"**Live judging status: {live_status}.** Live accepted: {live_accepted}.",
        "Fixture runs are reported separately and are never counted as live evidence.",
        "",
        "## Live runs",
        "",
        *_funnel_table(live, include_total=True),
        "",
        "## Replays",
        "",
        *_funnel_table(replays, include_total=True),
        "",
        "### Replay parity",
        "",
        *_replay_parity_lines(records, store),
        "",
        "## Fixtures",
        "",
        *_funnel_table(fixtures, include_total=True),
        "",
        "## Rejection reasons and errors",
        "",
    ]

    for label, group in (("Live and replay", live + replays), ("Fixtures", fixtures)):
        reasons: Counter[str] = Counter()
        errs: list[str] = []
        for rec in group:
            for g in rec.gates:
                if g.verdict != "pass" and g.reason_code:
                    reasons[g.reason_code] += 1
            if rec.summary and rec.summary.errors:
                for e in rec.summary.errors:
                    errs.append(f"`{rec.run_id}`: {e}")
        lines.append(f"### {label}")
        if not reasons and not errs:
            lines.append("- None recorded.")
        else:
            for code, cnt in sorted(reasons.items()):
                lines.append(f"- Gate `{code}`: {cnt}")
            for e in errs:
                lines.append(f"- Error {e}")
        lines.append("")

    lines.extend([
        "## WEAK and STRONG outcomes",
        "",
        *_eval_lines(live + replays, "Live and replay"),
        *_eval_lines(fixtures, "Fixtures"),
        "",
        "## Arena evidence",
        "",
        *_arena_lines(live + replays, "Live and replay"),
        *_arena_lines(fixtures, "Fixtures"),
        "",
        "## Timing and cost metrics",
        "",
        *_timing_lines(live, "Live runs"),
        *_timing_lines(replays, "Replays"),
        *_timing_lines(fixtures, "Fixtures"),
        "",
    ])

    content = "\n".join(lines)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")
    return content
