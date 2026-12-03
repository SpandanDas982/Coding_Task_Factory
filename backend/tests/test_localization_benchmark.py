"""P3 localization benchmark: 24 independent cases across Resume Ranker and a second nested repo."""

from __future__ import annotations

import time
from pathlib import Path

from factory.issue_pr.localizer import localize_issue
from factory.issue_pr.models import AcceptanceCriterion


def _materialize(root: Path, files: dict[str, str]) -> dict[str, str]:
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return files


def _resume_ranker_fixture() -> dict[str, str]:
    return {
        "backend/src/api/routes/candidates.py": "def update_candidate_decision(job_id: str, doc_id: str, payload: dict):\n    return {'ok': True}\n",
        "backend/src/api/routes/documents.py": "def complete_document_upload(job_id: str, doc_id: str):\n    return {'status': 202}\n",
        "backend/src/api/routes/jobs.py": "def trigger_job_analysis(job_id: str, org_id: str):\n    return {'queued': True}\n",
        "backend/src/config/aws.py": "def _get_session_for_service(service: str):\n    return None\n",
        "backend/src/extraction/markdown_extraction_service.py": "class MarkdownExtractionService:\n    def extract(self, raw_text: str):\n        return {'fields': {}}\n",
        "backend/src/extraction/structural_parsing_service.py": "def pymupdf_layout_quality_signals(page):\n    return {'score': 1.0}\n",
        "backend/src/infrastructure/repositories/jobs_repository.py": "class JobsRepository:\n    def get(self, job_id: str):\n        return None\n",
        "backend/src/infrastructure/repositories/scoring_repository.py": "class ScoringRepository:\n    def save_candidate_decision(self, job_id: str, doc_id: str, payload: dict):\n        return payload\n",
        "backend/src/infrastructure/storage/s3_service.py": "class StorageService:\n    def generate_presigned_post(self, key: str, max_bytes: int):\n        return {}\n",
        "backend/src/lambda_handler.py": "def handler(event, context):\n    return {'statusCode': 200}\n",
        "backend/src/pipeline/final_rank_worker.py": "def process_final_rank_message(msg: dict):\n    return True\n",
        "backend/src/pipeline/stage1_worker.py": "def run_isolated_pdf_parse(pdf_bytes: bytes):\n    return {'pages': 1}\n",
        "backend/src/ranking/scorer.py": "class CandidateScorer:\n    def score_candidate(self, resume: dict, jd: dict) -> float:\n        return 0.5\n",
    }


def _commerce_fixture() -> dict[str, str]:
    return {
        "services/store/src/auth/sessions.py": "def verify_session_token(token: str) -> bool:\n    return bool(token)\n",
        "services/store/src/billing/invoices.py": "def render_invoice_pdf(invoice_id: str) -> bytes:\n    return b'%PDF'\n",
        "services/store/src/cart/totals.py": "def compute_cart_total(items: list[float]) -> float:\n    return sum(items)\n",
        "services/store/src/catalog/search.py": "def search_products(query: str) -> list[str]:\n    return []\n",
        "services/store/src/inventory/stock.py": "def reserve_stock(sku: str, qty: int) -> bool:\n    return qty > 0\n",
        "services/store/src/notifications/email.py": "def send_receipt_email(to: str, order_id: str) -> bool:\n    return '@' in to\n",
        "services/store/src/orders/refunds.py": "def process_partial_refund(order_id: str, cents: int) -> int:\n    return cents\n",
        "services/store/src/payments/stripe_adapter.py": "def charge_card(amount_cents: int, currency: str) -> str:\n    return 'ch_123'\n",
        "services/store/src/shipping/rates.py": "def estimate_shipping_fee(weight_kg: float, zone: str) -> float:\n    return 5.0\n",
        "services/store/src/taxes/vat.py": "def calculate_vat_amount(net: float, country: str) -> float:\n    return round(net * 0.2, 2)\n",
    }


def test_localization_benchmark_24_cases_beats_first_five_baseline(tmp_path: Path) -> None:
    rr_dir = tmp_path / "rr"
    rr_files = _materialize(rr_dir, _resume_ranker_fixture())
    cm_dir = tmp_path / "cm"
    cm_files = _materialize(cm_dir, _commerce_fixture())

    cases: list[tuple[Path, dict[str, str], str, str, str, str | None]] = [
        # (repo_dir, files, subdir, title, request, expected_path)
        (rr_dir, rr_files, "backend", "Scorer bug", "CandidateScorer.score_candidate returns 0.5 for exact skill match", "backend/src/ranking/scorer.py"),
        (rr_dir, rr_files, "backend", "Stage1 PDF crash", "run_isolated_pdf_parse fails on 2-page PDF", "backend/src/pipeline/stage1_worker.py"),
        (rr_dir, rr_files, "backend", "Final rank worker", "process_final_rank_message skips empty batch", "backend/src/pipeline/final_rank_worker.py"),
        (rr_dir, rr_files, "backend", "Lambda cold start", "handler in lambda_handler raises KeyError on SQS event", "backend/src/lambda_handler.py"),
        (rr_dir, rr_files, "backend", "S3 presigned post", "generate_presigned_post allows oversized upload", "backend/src/infrastructure/storage/s3_service.py"),
        (rr_dir, rr_files, "backend", "Decision save bug", "save_candidate_decision overwrites note field", "backend/src/infrastructure/repositories/scoring_repository.py"),
        (rr_dir, rr_files, "backend", "Layout quality", "pymupdf_layout_quality_signals returns 1.0 on scanned page", "backend/src/extraction/structural_parsing_service.py"),
        (rr_dir, rr_files, "backend", "Markdown extraction", "MarkdownExtractionService.extract drops phone number", "backend/src/extraction/markdown_extraction_service.py"),
        (rr_dir, rr_files, "backend", "Job analysis trigger", "trigger_job_analysis ignores org_id boundary", "backend/src/api/routes/jobs.py"),
        (rr_dir, rr_files, "backend", "Document upload 202", "complete_document_upload returns 202 on corrupt PDF", "backend/src/api/routes/documents.py"),
        (rr_dir, rr_files, "backend", "Candidate decision route", "update_candidate_decision returns 500 on missing note", "backend/src/api/routes/candidates.py"),
        (rr_dir, rr_files, "backend", "AWS profile lookup", "_get_session_for_service fails when profile missing", "backend/src/config/aws.py"),
        # Second repo (10 cases, mostly outside first 5 alphabetical)
        (cm_dir, cm_files, "services/store", "VAT calculation", "calculate_vat_amount uses wrong rate for DE", "services/store/src/taxes/vat.py"),
        (cm_dir, cm_files, "services/store", "Shipping fee", "estimate_shipping_fee ignores heavy weight_kg", "services/store/src/shipping/rates.py"),
        (cm_dir, cm_files, "services/store", "Card charge currency", "charge_card rejects EUR currency", "services/store/src/payments/stripe_adapter.py"),
        (cm_dir, cm_files, "services/store", "Partial refund", "process_partial_refund allows negative cents", "services/store/src/orders/refunds.py"),
        (cm_dir, cm_files, "services/store", "Receipt email", "send_receipt_email accepts invalid address without domain", "services/store/src/notifications/email.py"),
        (cm_dir, cm_files, "services/store", "Reserve stock", "reserve_stock returns True when qty is 0", "services/store/src/inventory/stock.py"),
        (cm_dir, cm_files, "services/store", "Product search", "search_products returns empty list for valid query", "services/store/src/catalog/search.py"),
        (cm_dir, cm_files, "services/store", "Cart total", "compute_cart_total rounds incorrectly", "services/store/src/cart/totals.py"),
        (cm_dir, cm_files, "services/store", "Invoice PDF", "render_invoice_pdf returns empty bytes", "services/store/src/billing/invoices.py"),
        (cm_dir, cm_files, "services/store", "Session token", "verify_session_token accepts whitespace token", "services/store/src/auth/sessions.py"),
        # 2 insufficient_context cases
        (rr_dir, rr_files, "backend", "Nonexistent file", "Fix backend/src/ghost_worker.py::run_ghost", None),
        (cm_dir, cm_files, "services/store", "Unrelated missing", "Quantum entanglement flux capacitor fails", None),
    ]

    pos_total = sum(1 for c in cases if c[5] is not None)
    base_r1 = base_r3 = base_r5 = 0
    base_mrr = 0.0
    loc_r1 = loc_r3 = loc_r5 = 0
    loc_mrr = 0.0
    invalid_paths = 0
    total_tokens = 0
    insuff_correct = 0
    insuff_total = 0

    t0 = time.monotonic()
    for repo_dir, files, subdir, title, req, expected in cases:
        sorted_src = [p for p in sorted(files.keys()) if p.startswith(subdir)][:5]
        res = localize_issue(
            repo_dir=repo_dir,
            repo_files=files,
            title=title,
            request_text=req,
            criteria=[AcceptanceCriterion(id="AC1", text=req)],
            project_subdir=subdir,
        )
        total_tokens += res.context_tokens_est
        for p in res.editable_files:
            if p not in files:
                invalid_paths += 1

        if expected is None:
            insuff_total += 1
            if not res.sufficient and res.status == "insufficient_context":
                insuff_correct += 1
            continue

        # Baseline first-5-alphabetical
        if expected in sorted_src:
            idx = sorted_src.index(expected) + 1
            base_mrr += 1.0 / idx
            if idx <= 1:
                base_r1 += 1
            if idx <= 3:
                base_r3 += 1
            if idx <= 5:
                base_r5 += 1

        # New localizer
        ranked = [c.path for c in res.context_files]
        if expected in ranked:
            idx = ranked.index(expected) + 1
            loc_mrr += 1.0 / idx
            if idx <= 1:
                loc_r1 += 1
            if idx <= 3:
                loc_r3 += 1
            if idx <= 5:
                loc_r5 += 1

    elapsed_s = time.monotonic() - t0
    print(
        f"\nBENCHMARK (22 positive, 2 insufficient): "
        f"Baseline R@1={base_r1/pos_total:.2f} R@3={base_r3/pos_total:.2f} R@5={base_r5/pos_total:.2f} MRR={base_mrr/pos_total:.2f} | "
        f"Localizer R@1={loc_r1/pos_total:.2f} R@3={loc_r3/pos_total:.2f} R@5={loc_r5/pos_total:.2f} MRR={loc_mrr/pos_total:.2f} | "
        f"AvgTokens={total_tokens/len(cases):.0f} Elapsed={elapsed_s:.3f}s InvalidPaths={invalid_paths} Insuff={insuff_correct}/{insuff_total}"
    )

    assert invalid_paths == 0
    assert insuff_correct == insuff_total
    assert loc_r1 / pos_total >= 0.90
    assert loc_r5 / pos_total == 1.0
    assert loc_mrr > base_mrr


def _old_filename_rank(files: dict[str, str], subdir: str, query: str, limit: int = 5) -> list[str]:
    import re
    tokens = {t.lower() for t in re.findall(r"[A-Za-z0-9_]{3,}", query)}
    scored = []
    for p in sorted(files.keys()):
        if not p.startswith(subdir):
            continue
        scored.append((-sum(1 for tok in tokens if tok in p.lower()), p))
    scored.sort()
    return [p for _, p in scored[:limit]]


def test_localization_held_out_12_behavioral_and_ambiguous_cases(tmp_path: Path) -> None:
    """12 fresh held-out cases with behavioral descriptions, misleading filenames, and ambiguous symbols."""
    files = _materialize(
        tmp_path / "heldout",
        {
            "backend/src/a_admin.py": "def reset_password(user_id: str):\n    return True\n",
            "backend/src/b_billing.py": "def process(order_id: str, amount: float):\n    return amount * 1.0\n",
            "backend/src/c_cache.py": "def evict_stale_entries(ttl_seconds: int):\n    return 0\n",
            "backend/src/d_discounts.py": (
                "def apply_seasonal_promo(subtotal: float, promo_code: str) -> float:\n"
                "    # Decoy file: seasonal promos only\n"
                "    return subtotal\n"
            ),
            "backend/src/e_exports.py": "def stream_csv_rows(rows: list):\n    return ''\n",
            "backend/src/ledger_reconciler.py": (
                "def reconcile_payout_cents(gross_cents: int, fee_bps: int) -> int:\n"
                "    # Misleading filename vs 'invoice payout' query\n"
                "    fee = (gross_cents * fee_bps) // 10000\n"
                "    return gross_cents - fee\n"
            ),
            "backend/src/loyalty_points.py": (
                "def redeem_reward_balance(points: int, cart_cents: int) -> int:\n"
                "    if points < 0:\n"
                "        return cart_cents\n"
                "    return max(0, cart_cents - points)\n"
            ),
            "backend/src/rate_limiter.py": (
                "def allow_sliding_window(timestamps: list[float], now: float, limit: int) -> bool:\n"
                "    recent = [t for t in timestamps if now - t <= 60.0]\n"
                "    return len(recent) < limit\n"
            ),
            "backend/src/pdf_sanitizer.py": (
                "def strip_malformed_xref(raw_bytes: bytes) -> bytes:\n"
                "    return raw_bytes.replace(b'xref', b'')\n"
            ),
            "backend/src/webhook_verifier.py": (
                "import hmac, hashlib\n"
                "def verify_hmac_signature(secret: str, body: bytes, header: str) -> bool:\n"
                "    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()\n"
                "    return hmac.compare_digest(digest, header)\n"
            ),
            "backend/src/worker_backoff.py": (
                "def compute_retry_delay_ms(attempt: int, base_ms: int = 100) -> int:\n"
                "    return base_ms * (2 ** attempt)\n"
            ),
            "backend/src/tenant_guard.py": (
                "def assert_org_isolation(session_org: str, resource_org: str) -> None:\n"
                "    if session_org != resource_org:\n"
                "        raise PermissionError('cross-tenant')\n"
            ),
            "backend/src/upload_quota.py": (
                "def check_active_sessions(active_count: int, max_sessions: int = 5) -> bool:\n"
                "    return active_count <= max_sessions\n"
            ),
        },
    )

    # None of these 12 behavioral queries mention the target filename or function name
    held_out = [
        ("Payout fee rounding", "Gross cents minus basis-point fee calculation is off by one", "backend/src/ledger_reconciler.py"),
        ("Reward points underflow", "Negative points balance should not increase cart cents", "backend/src/loyalty_points.py"),
        ("Burst traffic allowed", "Requests older than 60 seconds still count toward per-minute limit", "backend/src/rate_limiter.py"),
        ("Corrupt PDF header", "Malformed xref bytes remain in sanitized document output", "backend/src/pdf_sanitizer.py"),
        ("Webhook digest mismatch", "Incoming sha256 header fails hmac comparison", "backend/src/webhook_verifier.py"),
        ("Queue retry storm", "Exponential delay grows without cap on high attempt numbers", "backend/src/worker_backoff.py"),
        ("Cross organization leak", "Resource org mismatch does not raise PermissionError", "backend/src/tenant_guard.py"),
        ("Too many uploads", "Sixth concurrent session is allowed when max_sessions is 5", "backend/src/upload_quota.py"),
        ("Password reset", "Admin cannot trigger user password reset", "backend/src/a_admin.py"),
        ("Order billing", "Order amount multiplier drops tax", "backend/src/b_billing.py"),
        ("Stale cache entries", "TTL eviction never removes expired items", "backend/src/c_cache.py"),
        ("CSV export", "Streaming rows returns empty string", "backend/src/e_exports.py"),
    ]

    old_mrr = new_mrr = 0.0
    total_index_ms = total_rank_ms = 0.0
    for title, req, expected in held_out:
        old_top = _old_filename_rank(files, "backend", f"{title} {req}", limit=5)
        if expected in old_top:
            old_mrr += 1.0 / (old_top.index(expected) + 1)

        res = localize_issue(
            repo_dir=tmp_path / "heldout",
            repo_files=files,
            title=title,
            request_text=req,
            criteria=[AcceptanceCriterion(id="AC1", text=req)],
            project_subdir="backend",
        )
        total_index_ms += res.indexing_ms
        total_rank_ms += res.ranking_ms
        ranked = [c.path for c in res.context_files]
        if expected in ranked:
            new_mrr += 1.0 / (ranked.index(expected) + 1)

    n = len(held_out)
    print(
        f"\nHELD-OUT (12 behavioral cases): OldFilenameRank MRR={old_mrr/n:.2f} | "
        f"P3 Localizer MRR={new_mrr/n:.2f} | AvgIndexMs={total_index_ms/n:.2f}ms AvgRankMs={total_rank_ms/n:.2f}ms"
    )
    assert new_mrr / n >= 0.90
    assert new_mrr > old_mrr
