# Phase P5-P8-R1 全链路集成、安全修复与生产级验收范围说明

## 1. 迭代目标

针对上一轮独立验收（基准 `3a4c25a`）发现的约 65% 综合完成度缺口，严格按 **Batch A → Batch B → Batch C → Batch D → Batch E → Batch F → Batch G** 顺序拆分提交并逐批通过远端 GitHub Actions CI，将已有能力连接为可观测、可授权、可闭环运行的生产级平台。

## 2. 批次与数据库迁移演进（`053` → `056`）

| 批次 | 主题 | 新增迁移 | 核心交付 |
|---|---|---|---|
| Batch A | 新增业务安全阻断修复 | `054_phase_p5_p8_r1_transfer_security.sql` | `transfer_ops/authz.py` 资源级授权、`transfer_ops_identity` 范围对齐、作用域幂等键 |
| Batch B | P6 AI 混合检索与 pgvector 落地 | `055_phase_p5_p8_r1_pgvector_and_embedding_jobs.sql` | `HybridRetrievalEngine` + `pgvector` HNSW 接线 Agent、`ai_embedding_job` Worker、200 样本池 |
| Batch C | P7 技术转移闭环与经理工作台 | `056_phase_p5_p8_r1_match_worker_and_ops.sql` | `match_worker.py`、通知门控、真实漏斗查询、工作台前后端全链路 |
| Batch D | P8 知识图谱真实集成 | — | `build_knowledge_graph_from_db()`、防环 CTE、AI 图谱召回开关、前端治理 |
| Batch E | 生产可靠性、Docker 与可观测性 | — | 非 root Dockerfile、Compose Worker/卷、`ai_reader_role` PG 门禁、指标与 Trace ID 接线 |
| Batch F | P5-C 前后端架构收口 | — | `useAdminListPage` 接线 `LogView.vue`、`ai-match-helpers` 接线、OpenAPI/TS 防漂移门禁 |
| Batch G | 全链路浏览器 E2E 与最终验收部署 | — | 工作台/知识图谱 Chromium E2E、零孤岛检验、最终验收报告与服务器部署 |
