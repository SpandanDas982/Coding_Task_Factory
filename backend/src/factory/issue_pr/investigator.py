"""Pre-patch investigation for Issue-to-PR requests."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from factory.b0.contracts import LLMClient
from factory.b0.errors import BudgetExhaustedError, ReplayMismatchError, SecurityPolicyError

_LOGGER = logging.getLogger("factory.issue_pr")

_REACHABILITY_RE = re.compile(
    r"\b(not reachable|unreachable|not responding|cannot connect|connection refused|econnrefused|server is down|backend url)\b",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://[^\s'\"`<>]+", re.IGNORECASE)
_LOOPBACK_RE = re.compile(r"^https?://(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?(/|$)", re.IGNORECASE)


class InvestigationFinding(BaseModel):
    """Structured result of investigating a request against the pinned repo before patching."""

    model_config = ConfigDict(extra="ignore")
    classification: Literal[
        "code_defect",
        "needs_user_input",
        "config_or_service_issue",
        "external_verification_required",
    ] = "code_defect"
    summary: str = ""
    evidence_files: list[str] = Field(default_factory=list)
    missing_detail: str | None = None
    details: list[str] = Field(default_factory=list)


def _trace_api_url_evidence(repo_files: dict[str, str]) -> tuple[list[str], list[str], bool]:
    """Trace frontend API URL resolution and deployment env configs in repo_files."""
    evidence_files: list[str] = []
    details: list[str] = []
    has_non_loopback_url = False

    for path in sorted(repo_files.keys()):
        lower = path.lower()
        is_candidate = (
            lower.endswith((".ts", ".tsx", ".js", ".jsx", ".env", ".env.example", ".yaml", ".yml", ".sh"))
            and any(k in lower for k in ("api", "env", "config", "vite", "infra", "start", "header"))
        )
        if not is_candidate:
            continue
        content = repo_files[path]
        matched_lines: list[str] = []
        for idx, line in enumerate(content.splitlines(), start=1):
            if "VITE_API" in line or "API_BASE" in line or "BACKEND_URL" in line:
                matched_lines.append(f"{path}:{idx}: {line.strip()[:140]}")
                for url in _URL_RE.findall(line):
                    if not _LOOPBACK_RE.match(url):
                        has_non_loopback_url = True
        if matched_lines:
            evidence_files.append(path)
            details.extend(matched_lines[:3])

    return evidence_files[:10], details[:10], has_non_loopback_url


def investigate_request(
    repo_dir: Path,
    repo_files: dict[str, str],
    request_text: str,
    *,
    additional_context: str = "",
    llm: LLMClient | None = None,
) -> InvestigationFinding:
    """Investigate the pinned repo before generating code or running tests."""
    combined_request = f"{request_text}\n{additional_context}".strip()
    evidence_files, details, has_deployed_url = _trace_api_url_evidence(repo_files)
    user_supplied_url = bool(_URL_RE.search(combined_request))

    # Deterministic check: reachability/server-not-reachable report with frontend API evidence and no deployed URL
    if _REACHABILITY_RE.search(request_text) and evidence_files and not has_deployed_url and not user_supplied_url:
        from factory.issue_pr.ci_discovery import discover_ci_capabilities

        ci_report = discover_ci_capabilities(repo_dir, repo_files)
        if ci_report.workflow_files or ci_report.secret_names:
            merged_files = list(dict.fromkeys([*evidence_files, *ci_report.workflow_files]))
            merged_details = [*details, *ci_report.evidence_refs[:5]]
            return InvestigationFinding(
                classification="external_verification_required",
                summary=(
                    "Traced frontend API URL resolution to loopback defaults; discovered CI/CD workflows "
                    f"({', '.join(ci_report.workflow_files)}) and required config ({', '.join(ci_report.secret_names)})."
                ),
                evidence_files=merged_files[:15],
                missing_detail="Requires owner-authorized external CI verification against staging/deployed backend.",
                details=merged_details[:15],
            )
        return InvestigationFinding(
            classification="needs_user_input",
            summary="Traced frontend API URL resolution; only loopback defaults (localhost/127.0.0.1) are configured in the repository.",
            evidence_files=evidence_files,
            missing_detail="Backend URL not found. Please provide the deployed backend URL and rerun.",
            details=details,
        )

    if llm is not None:
        try:
            prompt = (
                "Investigate this user request against the repository evidence before writing code.\n"
                f"Request:\n{combined_request}\n\n"
                f"Traced config/API references:\n" + ("\n".join(details) if details else "None found") + "\n\n"
                "Classify as:\n"
                "- 'code_defect': fixable in repository source code.\n"
                "- 'needs_user_input': missing external URL, credential, or requirement the repo cannot provide.\n"
                "- 'config_or_service_issue': external deployment/service issue, not a code patch.\n"
                'Return JSON only: {"classification": "...", "summary": "...", "missing_detail": null}'
            )
            res = llm.complete(
                role="WRITER",
                messages=[
                    {"role": "system", "content": "You triage software issues from repo evidence before patching."},
                    {"role": "user", "content": prompt},
                ],
            )
            raw = res.content if hasattr(res, "content") else str(res)
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                data = json.loads(m.group(0))
                cls = str(data.get("classification", "code_defect"))
                if cls in ("code_defect", "needs_user_input", "config_or_service_issue"):
                    return InvestigationFinding(
                        classification=cls,  # type: ignore[arg-type]
                        summary=str(data.get("summary") or "Investigation completed."),
                        evidence_files=evidence_files,
                        missing_detail=data.get("missing_detail"),
                        details=details,
                    )
        except (BudgetExhaustedError, ReplayMismatchError, SecurityPolicyError):
            raise
        except Exception as exc:
            _LOGGER.warning("LLM investigation fell back to code_defect: %s", type(exc).__name__)

    return InvestigationFinding(
        classification="code_defect",
        summary="Proceeding with code change and focused sandbox verification.",
        evidence_files=evidence_files,
        details=details,
    )
