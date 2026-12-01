"""CLI entry point for Coding Task Factory (`factory`)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from factory.b0.config import BudgetConfig
from factory.pipeline import load_env_file, run_pipeline
from factory.storage.passport import verify_passport_file
from factory.storage.store import FileStore


def _parse_scalar(raw: str) -> Any:
    val = raw.strip()
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    low = val.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "none", "~"):
        return None
    try:
        return int(val)
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        pass
    return val


def load_config_file(path: Path) -> dict[str, Any]:
    """Load a JSON or simple YAML config file without requiring external YAML deps."""
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError(f"Config must be a JSON object: {path}")
        return data

    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]
    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        line = raw_line.strip()
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        key = key.strip()
        rest = rest.strip()
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if not rest:
            child: dict[str, Any] = {}
            parent[key] = child
            stack.append((indent, child))
        else:
            parent[key] = _parse_scalar(rest)
    return root


def _build_budgets(cfg: dict[str, Any]) -> BudgetConfig:
    raw = cfg.get("budgets")
    if isinstance(raw, dict):
        return BudgetConfig.model_validate(raw)
    return BudgetConfig()


def _cmd_run(args: argparse.Namespace) -> int:
    if args.env_file:
        load_env_file(Path(args.env_file))
    else:
        for candidate in (Path(".env"), Path("backend/.env")):
            load_env_file(candidate)

    cfg = load_config_file(Path(args.config)) if args.config else {}
    repo_url = args.repo_url or cfg.get("repo_url") or ""
    repo_sha = args.repo_sha or cfg.get("repo_sha") or ""
    task_type = args.task_type or cfg.get("task_type") or "B"
    tasks = args.tasks if args.tasks is not None else int(cfg.get("tasks", 2))
    run_id = args.run_id or cfg.get("run_id") or datetime.now(timezone.utc).strftime("run-%Y%m%d-%H%M%S")
    source_run = args.replay_from or cfg.get("source_run_id")
    replay_mode = bool(source_run)
    artifacts_dir = Path(args.artifacts_dir or cfg.get("artifacts_dir") or os.getenv("FACTORY_ARTIFACTS_DIR", "./artifacts"))
    workspace_root = Path(args.workspace_root or cfg.get("workspace_root") or "./.workspaces")
    test_cmd = cfg.get("test_cmd") or "PYTHONPATH=src pytest -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml"
    image_tag = cfg.get("image_tag")

    if not repo_url or not repo_sha:
        print("Error: repo_url and repo_sha are required (via --config or --repo-url/--repo-sha).", file=sys.stderr)
        return 2
    if replay_mode and source_run == run_id:
        print("Error: --run-id for replay must differ from --replay-from source run.", file=sys.stderr)
        return 2

    summary = run_pipeline(
        repo_url=repo_url,
        repo_sha=repo_sha,
        run_id=run_id,
        workspace_root=workspace_root,
        artifacts_dir=artifacts_dir,
        task_type=task_type,
        tasks=tasks,
        image_tag=image_tag,
        test_cmd=test_cmd,
        replay_mode=replay_mode,
        source_run_id=source_run,
        budgets=_build_budgets(cfg),
    )
    print(summary.model_dump_json(indent=2))
    if replay_mode and not summary.blocked:
        store = FileStore(artifacts_dir)
        diff = store.diff_runs(source_run, run_id)
        details = diff.details
        if details.get("added_tasks") or details.get("removed_tasks") or details.get("changed_tasks"):
            print(json.dumps({"replay_diff_error": details}, indent=2), file=sys.stderr)
            return 1
    return 1 if summary.blocked else 0


def _cmd_replay(args: argparse.Namespace) -> int:
    args.replay_from = args.source_run
    return _cmd_run(args)


def _cmd_verify_passport(args: argparse.Namespace) -> int:
    res = verify_passport_file(args.path)
    print(res.model_dump_json(indent=2))
    return 0 if res.valid else 1


def _cmd_demo(args: argparse.Namespace) -> int:
    from factory.demo import run_fixture_demo

    artifacts_dir = Path(args.artifacts_dir or os.getenv("FACTORY_ARTIFACTS_DIR", "./artifacts"))
    report = run_fixture_demo(artifacts_dir=artifacts_dir, run_id=args.run_id)
    print(json.dumps(report, indent=2))
    valid = all(report["passports_valid"].values())
    return 0 if (report["live_summary"]["accepted"] == 2 and valid) else 1


def _cmd_batch(args: argparse.Namespace) -> int:
    from factory.batch import build_batch_plan, check_run_id_collisions, execute_batch

    if args.env_file:
        load_env_file(Path(args.env_file))
    else:
        for candidate in (Path(".env"), Path("backend/.env")):
            load_env_file(candidate)

    config_paths = [Path(p) for p in args.configs] if args.configs else None
    artifacts_dir = Path(args.artifacts_dir) if args.artifacts_dir else None
    workspace_root = Path(args.workspace_root) if args.workspace_root else None
    plan = build_batch_plan(
        config_paths=config_paths,
        batch_id=args.batch_id,
        artifacts_dir=artifacts_dir,
        workspace_root=workspace_root,
        tasks_override=args.tasks,
    )
    try:
        check_run_id_collisions(plan, artifacts_dir=artifacts_dir)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.plan:
        print(json.dumps(plan.to_dict(), indent=2))
        return 0

    report = execute_batch(plan)
    print(json.dumps(report, indent=2))
    return 1 if report["failed_or_blocked"] > 0 else 0


def _cmd_reproduce(args: argparse.Namespace) -> int:
    from factory.reproduce import reproduce_task

    if args.env_file:
        load_env_file(Path(args.env_file))
    else:
        for candidate in (Path(".env"), Path("backend/.env")):
            load_env_file(candidate)

    cfg = load_config_file(Path(args.config)) if args.config else {}
    test_cmd = args.test_cmd or cfg.get("test_cmd") or "PYTHONPATH=src pytest -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml"
    image = args.image or cfg.get("image_tag")
    workspace_root = Path(args.workspace_root or cfg.get("workspace_root") or "./.workspaces")
    repo_url = args.repo_url or cfg.get("repo_url")
    repo_sha = args.repo_sha or cfg.get("repo_sha")

    result = reproduce_task(
        passport_path=Path(args.path),
        image=image,
        test_cmd=test_cmd,
        workspace_root=workspace_root,
        repo_url=repo_url,
        repo_sha=repo_sha,
    )
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


def _cmd_report(args: argparse.Namespace) -> int:
    from factory.report import generate_evidence_report

    artifacts_dir = Path(args.artifacts_dir or os.getenv("FACTORY_ARTIFACTS_DIR", "./artifacts"))
    output_path = Path(args.output)
    generate_evidence_report(artifacts_dir=artifacts_dir, output_path=output_path)
    print(json.dumps({"output_path": str(output_path), "artifacts_dir": str(artifacts_dir)}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="factory", description="Coding Task Factory CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    def _add_run_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--config", help="Path to YAML or JSON run configuration file")
        p.add_argument("--task-type", choices=("A", "B"), help="Task type (A or B)")
        p.add_argument("--repo-url", help="Pinned HTTPS repository URL")
        p.add_argument("--repo-sha", help="Pinned commit SHA")
        p.add_argument("--tasks", type=int, help="Number of tasks to propose")
        p.add_argument("--run-id", help="Run ID for artifact storage")
        p.add_argument("--artifacts-dir", help="Artifacts output directory")
        p.add_argument("--workspace-root", help="Workspace checkout directory")
        p.add_argument("--env-file", help="Optional .env file path")

    p_run = sub.add_parser("run", help="Run the task generation & validation pipeline")
    _add_run_args(p_run)
    p_run.add_argument("--replay-from", help="Replay LLM journal from an existing source run ID")
    p_run.set_defaults(func=_cmd_run)

    p_rep = sub.add_parser("replay", help="Replay a recorded run into a separate run ID")
    _add_run_args(p_rep)
    p_rep.add_argument("--source-run", required=True, help="Recorded source run ID")
    p_rep.set_defaults(func=_cmd_replay)

    p_ver = sub.add_parser("verify-passport", help="Verify a Task Passport against its artifacts")
    p_ver.add_argument("path", help="Path to passport.json")
    p_ver.set_defaults(func=_cmd_verify_passport)

    p_demo = sub.add_parser("demo", help="Run the self-contained Type B fixture demo and replay")
    p_demo.add_argument("--run-id", default="demo-type-b-001", help="Run ID for demo artifacts")
    p_demo.add_argument("--artifacts-dir", help="Artifacts output directory")
    p_demo.set_defaults(func=_cmd_demo)

    p_batch = sub.add_parser("batch", help="Plan or execute the three-repo evaluation batch")
    p_batch.add_argument("--configs", nargs="+", help="Evaluation config paths (defaults to 3 pinned eval configs)")
    p_batch.add_argument("--batch-id", help="Unique batch prefix for subrun IDs")
    p_batch.add_argument("--tasks", type=int, help="Override tasks per subrun")
    p_batch.add_argument("--artifacts-dir", help="Artifacts output directory")
    p_batch.add_argument("--workspace-root", help="Workspace checkout directory")
    p_batch.add_argument("--env-file", help="Optional .env file path")
    p_batch.add_argument("--plan", action="store_true", help="Print the 18-subrun plan without executing")
    p_batch.set_defaults(func=_cmd_batch)

    p_repr = sub.add_parser("reproduce", help="Verify a Task Passport and reproduce tests against upstream and reference")
    p_repr.add_argument("path", help="Path to passport.json")
    p_repr.add_argument("--config", help="Optional config YAML/JSON for test_cmd, image_tag, and repo_url")
    p_repr.add_argument("--repo-url", help="Override pinned repository URL")
    p_repr.add_argument("--repo-sha", help="Override pinned commit SHA")
    p_repr.add_argument("--test-cmd", help="Override pytest command")
    p_repr.add_argument("--image", help="Override sandbox image tag")
    p_repr.add_argument("--workspace-root", help="Workspace checkout directory")
    p_repr.add_argument("--env-file", help="Optional .env file path")
    p_repr.set_defaults(func=_cmd_reproduce)

    p_rep_md = sub.add_parser("report", help="Generate reports/EVIDENCE.md from saved artifacts")
    p_rep_md.add_argument("--artifacts-dir", help="Artifacts input directory")
    p_rep_md.add_argument("--output", default="reports/EVIDENCE.md", help="Output markdown report path")
    p_rep_md.set_defaults(func=_cmd_report)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
