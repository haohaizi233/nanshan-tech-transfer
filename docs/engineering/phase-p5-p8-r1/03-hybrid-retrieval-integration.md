# 混合检索引擎真实接线报告（Batch B / B01, B05, B06）

- **基准 Commit**：`2425785`
- **日期**：2026-12-04

## 1. 真实调用链

用户请求 → `nanshan-ai-agent/app/main.py::_search()` 读取 `strategySnapshot`（由推荐策略版本下发）：
- 当 `retrievalEngine == "legacy"`：保留原 `search_achievements` / `search_demands` 基准路径。
- 当 `retrievalEngine == "hybrid_v1"`：先通过数据库检索与 `pgvector_retrieval.query_pgvector_nearest()`（当 `enableVectorChannel=true` 且目标库支持 pgvector 时）召回候选池，再经 `HybridRetrievalEngine` 完成四路融合（Keyword + Trigram + Vector + Taxonomy）、RRF 排序、不可覆盖硬约束复核与可追溯证据链提取，最后送入 `rerank_results()` 精排（保留候选 ID 白名单与降级策略）。

## 2. 策略配置联动

`modules/recommendation_ops/ops_service.py` 的 `STRATEGY_PARAM_SPECS` 与 `nanshan-ai-agent/app/schemas.py`、`app/services/retrieval.py` 同步新增并校验：`retrievalEngine`、`embeddingModel`、`enableVectorChannel`、`enableTrigramChannel`、`enableGraphChannel`、`rrfK`。
