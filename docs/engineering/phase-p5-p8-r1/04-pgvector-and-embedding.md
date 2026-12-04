# PostgreSQL pgvector 落地与 Embedding Worker 报告（Batch B / B02, B03, B04）

- **基准 Commit**：`2425785`
- **日期**：2026-12-04

## 1. Schema 与索引（迁移 `055`）

- 迁移 `055_phase_p5_p8_r1_pgvector_and_embedding_jobs.sql` 安全启用 `vector` 扩展，并在支持 pgvector 的实例上为 `ai_embedding_record` 增加 `embedding_vec vector(64)` 与 HNSW 余弦索引 `idx_ai_embedding_vec_hnsw (embedding_vec vector_cosine_ops)`。
- 若目标库未安装 `pgvector`，`pgvector_available(cur)` 返回 `False` 并诚实回退，绝不将内存 JSONB 相似度伪报为 pgvector 已上线。

## 2. 异步 Embedding 生命周期

- 新增持久任务表 `ai_embedding_job` 与 Worker 模块 `modules/ai/embedding_worker.py`、进程入口 `tools/run_embedding_worker.py`。
- **触发接入**：`modules/admin/service.py` 中 `review_achievement` / `review_demand` 审核通过发布时自动调用 `enqueue_embedding_job`。
- **关键保障**：`FOR UPDATE SKIP LOCKED` 原子领取、租约过期崩溃恢复、SHA-256 `content_hash` 幂等跳过、下架/删除停用向量（`status='inactive'`）、指数退避重试与最大重试失败态。
