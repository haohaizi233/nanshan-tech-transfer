# Phase P6 智能检索与推荐引擎验收报告

- **阶段**：P6（D01–D08 混合多路召回、向量生命周期与评测门禁）
- **基准 Commit**：`9848b77`
- **日期**：2026-12-04

## 1. 交付清单与验收状态

| 编号 | 目标 | 核心改动 | 验收状态 |
|---|---|---|---|
| D01 | 冻结评测基准集 v2 | 新增 `nanshan-ai-agent/evaluation/datasets/v2_p6_benchmark.json`（覆盖精确关键词、同义缩写、硬约束、否定词、零结果与提示注入样本） | **PASS** |
| D02/D03 | 向量索引 Schema 与生命周期服务 | 新增迁移 `051_phase_p6_ai_hybrid_retrieval.sql`（`ai_embedding_record`、`ai_retrieval_eval_snapshot`）与 `embedding_service.py`（SHA-256 幂等跳过、维度校验、HTTP 客户端超时/重试、失败态记录） | **PASS** |
| D04/D05 | 四路混合召回与 RRF 融合 | 新增 `hybrid_retrieval.py`：`keyword` + `trigram` + `semantic_vector` + `taxonomy` 四路召回与 RRF 融合，完整保留召回通道与排名来源 | **PASS** |
| D06 | 硬约束不可覆盖与可追溯证据链 | `verify_hard_constraints` 强制拦截未发布/删除/低成熟度/价格预算不符/地区与合作方式不符/否定词，向量高分绝不可覆盖；`build_grounded_evidence_chain` 仅引用允许 factual 字段原文 | **PASS** |
| D07/D08 | 离线评测门禁与回归测试 | 新增 `run_p6_eval_gate.py`、`test_p6_hybrid_retrieval.py`、`test_p6_migration_contract.py`，生成 `p6_hybrid_eval_report.json` | **PASS** |
| 实库/实模型 | 真实 PostgreSQL pgvector 与远端 Embedding 模型端到端压测 | 本地环境无真实生产数据库及远程 Embedding API 凭据 | **BLOCKED** |

## 2. 离线评测门禁结果（`DETERMINISTIC_OFFLINE_HYBRID_EVALUATION`）

- `Recall@5 / Recall@10 / Recall@20`：`1.0 / 1.0 / 1.0`
- `Precision@5`：`0.881`
- `MRR / NDCG@5 / NDCG@10`：`1.0 / 1.0 / 1.0`
- `hardConstraintViolationRate`：`0.0`（硬约束违例率为 0）
- `zeroResultAccuracy`：`1.0`
- `groundedEvidenceAccuracy`：`1.0`
- `P50 / P95 / P99 Latency`：`1.46ms / 2.38ms / 2.76ms`（内存语料库确定性评测耗时，不代表真实 PG/远程向量模型耗时）

## 3. 自动化验证结果

- `ruff check`（全部 P6 文件）：**PASS**（0 errors）
- `python nanshan-ai-agent/evaluation/runners/run_p6_eval_gate.py`：**PASS**
- `nanshan-ai-agent` 全量 `pytest`：**185 passed, 67 subtests passed**
- `tech-transfer-service/tests/test_p6_migration_contract.py`：**PASS**
- `python tech-transfer-service/tools/ci_quality_gates.py`：**PASS**（Schema `051`）
