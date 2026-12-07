# 08 — AI Evaluation Metrics & Sample Pool Governance

- **Evaluation Runner**: `nanshan-ai-agent/evaluation/runners/run_p6_eval_gate.py` computes and enforces `Recall@5`, `Recall@10`, `MRR`, `NDCG@10`, `zeroResultAccuracy`, `hardConstraintViolationRate`, `privateLeakCount`, `channelContributions`, and `P50/P95/P99` latency.
- **200-Sample Pool**: `v3_p6_200_pool.json` retains `pending_human_review` status for unreviewed samples; no artificial human annotations were fabricated.
- **Observed Run (`run_p6_eval_gate.py`)**: `P6_EVAL_GATE=PASS` (`totalQueries=9`, `recallAt10=1.0`, `mrr=1.0`, `ndcgAt10=1.0`, `hardConstraintViolationRate=0.0`, `privateLeakCount=0`).
- **Human Annotation Status**: **BLOCKED** (external domain expert labeling not available in this session).
