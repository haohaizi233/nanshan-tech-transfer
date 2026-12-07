# 04 — Verified Funnel Attribution

- **Implementation**: `tech-transfer-service/modules/transfer_ops/service.py::get_transfer_funnel()`
- **Rule Change**: Removed naive `recommendation_id IS NOT NULL` attribution. AI attribution now counts only rows with `attribution_verified = TRUE AND attribution_channel = 'ai_recommendation'`.
- **Breakdown**: Exposes `attributionBreakdown` (`aiRecommendation`, `bidirectionalMatch`, `organic`, `manual`, `unverified`) so legacy or unverified records are never inflated into AI success metrics.
- **Verification Status**: **PASS** (`test_phase_p5_p8_r2_batch_b_transfer_authz.py`).
