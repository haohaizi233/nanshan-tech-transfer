# P5-P8-R1 Batch E：部署、最小权限与可观测性（E02、E04–E06）

## 状态矩阵

| 项 | 状态 | 说明 |
|---|---|---|
| E02 AI 只读角色最小权限 | PASS（CI 验证） | 真实 PG 中 `SET ROLE ai_reader_role`：可 SELECT 业务表；读取 `user_credential`/`auth_session`/`auth_challenge`/`app_user`/`audit_log` 被拒；UPDATE/DELETE/CREATE TABLE 被拒。`tests/test_p5_least_privilege_pg.py` |
| E04/E05 Dockerfile 与 Compose | 构建验证交 CI | 新增非 root 的 `tech-transfer-service/Dockerfile`、`nanshan-ai-agent/Dockerfile` 与两个 `.dockerignore`；Compose 增加 `embedding-worker`、`match-worker` 与 Agent Outbox 持久卷 `agent_data`。本机无 Docker，镜像构建与 `compose config` 由 CI `docker-build` 作业验证，**本地 NOT_RUN** |
| E06 指标接线 | PASS | `record_db_slow_query`（`db.get_cursor` 超 500ms）、`record_worker_task`（chat/eval/embedding/match worker）、`record_ai_stage`（`agent_forward`，含降级与空结果）已接入真实执行路径；`X-Trace-Id` 经 contextvar 透传至 AI Agent。`tests/test_production_observability.py` |
| E01 媒体短期 file_token | **未完成（NOT_DONE）** | 后端已有 `POST /files/{id}/token` 与 `file_token` 校验，小程序 `media-url.mjs` 也支持 `fileToken`，但后端响应未下发 `fileToken`，小程序仍回退 `access_token` query。因此 `ALLOW_LEGACY_QUERY_ACCESS_TOKEN` 默认值**保持 True**，不得关闭 |
| E07/E08 SBOM、性能基线 | 未做 | 未执行 `EXPLAIN ANALYZE` 与 HTTP 压测，不声称通过 |

## 已知限制

- Worker 指标为进程内计数器；Worker 独立进程当前没有 `/metrics` 暴露端点，Prometheus 只能抓取 API 进程。Worker 指标的外部采集需后续补充。
- 本批次 Trace ID 仅从 API 透传至 AI Agent 请求头，Agent 侧尚未在日志中输出。
