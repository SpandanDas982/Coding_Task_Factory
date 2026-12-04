# P7.4 Real-Model Acceptance — Case A Report

- **Task Factory**: `SpandanDas982/Coding_Task_Factory` (`fix/track1-demo`, implementation `e54550e504bfa5efae4127b2503d2b910e485d7b`)
- **Evaluation Lab**: `SGOD-pro/ctf-evaluation-lab` (`case/blind-order-validation` at `3fe8234942049eadd8645c6506c63d0128c4808b`)
- **Run ID**: `p74-case-a-blind-order`
- **Docker Image**: `ctf-repo-eval:a5c7f30f9070`

## Outcome: **NOT_SOLVED** (`status="patch_failed"`, `publish_eligible=False`)

- **Issue**: `"Submitting a new order with an order_id that already exists silently overwrites the previous order instead of rejecting the duplicate request with an HTTP 409 conflict."`
- **Generated Reproduction Tests** (`tests/test_duplicate_order.py`):
  - `test_create_order_with_new_order_id_returns_200`
  - `test_duplicate_order_id_returns_409_and_preserves_original`
  - `test_duplicate_order_id_with_same_payload_is_rejected`
- **Result**: Candidate patches failed acceptance tests after 3 bounded repair attempts; no tested commit was created and publication remained blocked.
- **Next Step**: Halted after Case A failure per P7.4 rules; Case B (`pallets/itsdangerous`) was not executed.
