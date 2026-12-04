# AI 评测体系与 200 样本基准池报告（Batch B / B07, B08, B09）

- **基准 Commit**：`2425785`
- **日期**：2026-12-04

## 1. 200 样本领域基准池（`v3_p6_200_pool.json`）

- 样本分布：`dev`（40）/ `val`（40）/ `frozen_test`（120），共 200 条。
- 覆盖场景：精确成果/需求查询、中英文技术术语、行业缩写、同义词、长尾技术、预算/成熟度/地域约束、否定词、多轮筛选、跨行业匹配、零结果、Prompt Injection 与越权草稿拦截。
- **诚实标注声明**：全部 200 条样本当前均明确标记 `reviewStatus: "pending_human_review"`、`generationSource: "rule_generated"`，未将待审核规则样本虚报为人工审核完成。

## 2. 三层评测门禁

1. **Layer 1（Deterministic Regression）**：`nanshan-ai-agent/evaluation/runners/run_p6_eval_gate.py --dataset evaluation/datasets/v3_p6_200_pool.json --split frozen_test`。
2. **Layer 2（真实 PostgreSQL + pgvector 集成门禁）**：CI Job `test` 中基于 `pgvector/pgvector:pg16` 执行 `tests/test_p6_hybrid_retrieval_pgvector.py` 与 `tests/test_p6_embedding_worker_recovery.py`（0 skip / 0 failure）。
3. **Layer 3（受控真实模型 E2E）**：受本地无付费外网 LLM 凭据限制，真实远端收费模型 E2E 保持 `BLOCKED`，隔离 CI 中使用确定性哈希/Fake LLM 验证全链路。
