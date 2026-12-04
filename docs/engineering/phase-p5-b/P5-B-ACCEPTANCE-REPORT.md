# Phase P5-B 工程化、可观测性与容量治理验收报告

- **基准 Commit**：`3a1e292`（P5-A 收口）
- **阶段交付范围**：B01（依赖锁定与 SBOM）、B02（CI 质量门禁与 Release Manifest）、B03（标准化部署与回滚演练）、B04（Prometheus + Trace ID 可观测性）、B05（并发基准压测）、B06（PostgreSQL 索引与慢查询审计）
- **数据库 Schema**：`049` → `050`（新增 `050_phase_p5_b_pg_perf_indexes.sql`，未修改历史迁移）

---

## 1. 现状审计与问题清单

| 编号 | 审计发现 | 治理方案 |
|---|---|---|
| **B01** | Python 依赖仅用范围声明（`requirements.txt`），缺少精确锁文件与 SBOM | 生成 `requirements.lock.txt`（58 个锁定组件），新增 `tools/generate_sbom.py` 输出 CycloneDX 1.5 `deploy/sbom.json` |
| **B02** | CI 缺少迁移编号连续性校验、密钥静态扫描及 Release Manifest 产物关联 | 新增 `tools/ci_quality_gates.py` 与 `.github/workflows/ci.yml` `p5b-quality-gates` 门禁 |
| **B03** | 缺少 systemd 最小权限单元、全栈 Docker Compose、回滚脚本及备份恢复演练脚本 | 新增 `deploy/systemd/*.service`、`deploy/docker-compose.yml`、`deploy/rollback.sh`、`deploy/backup_restore_drill.sh` |
| **B04** | 缺少统一 Prometheus 指标暴露、Trace ID 传播及高基数/敏感标签防呆 | 新增 `core/observability.py`、中间件 `X-Trace-Id`、受保护 `GET /metrics`、`deploy/prometheus.yml` 与 `deploy/grafana-dashboard.json` |
| **B05** | 缺少受控并发容量基准脚本（易误压真实大模型） | 新增 `tools/load_benchmark.py`（默认禁止未授权 `/ai/` 真实大模型压测，输出 QPS/P50/P95/P99/错误率） |
| **B06** | 缺少热点列表部分复合索引与 `EXPLAIN (ANALYZE, BUFFERS)` 审计脚本 | 新增 `050_phase_p5_b_pg_perf_indexes.sql` 与 `tools/pg_perf_audit.py` |

## 2. 文件变更清单与独立 Commit

| Commit SHA | 内容 |
|---|---|
| `a4ca080` | B01–B03：依赖锁文件、`generate_sbom.py`、`ci_quality_gates.py`、`deploy/sbom.json`、`deploy/release-manifest.json`、`deploy/systemd/*`、`deploy/docker-compose.yml`、`deploy/rollback.sh`、`deploy/backup_restore_drill.sh`、`.github/workflows/ci.yml` |
| *(B04–B06 提交见最新主干)* | B04–B06：`core/observability.py`、`app.py`、`deploy/prometheus.yml`、`deploy/grafana-dashboard.json`、`tools/load_benchmark.py`、`050_phase_p5_b_pg_perf_indexes.sql`、`tools/pg_perf_audit.py`、`tests/test_p5_b_observability_and_ops.py` |

## 3. 数据库迁移说明

- `tech-transfer-service/migrations/pg/050_phase_p5_b_pg_perf_indexes.sql`：为 `achievement`、`demand`（`status = 'published' AND deleted_at IS NULL`）、`cooperation_intent`、`product_event` 建立幂等部分/复合索引，不改动历史迁移 `001`–`049`。

## 4. API 契约变更

- 新增 `GET /metrics`（`text/plain; version=0.0.4; charset=utf-8`）：复用 `_require_internal_diagnostics(request)` 鉴权，未授权返回 `401`。
- 全站 HTTP 响应新增并透传 `X-Trace-Id`（兼容上游 `X-Trace-Id` 与 W3C `traceparent`）。

## 5. 测试报告与指标验证

| 检查项 | 状态 | 量化结果 |
|---|---|---|
| P5-B 可观测性与门禁 + 路由/健康回归（`pytest` 3 个文件） | PASS | **47 passed**, 0 failed, 0 skipped |
| `ci_quality_gates.py`（迁移连续性 + 密钥扫描 + Release Manifest） | PASS | `CI_QUALITY_GATES=PASS`（58 个锁定组件，0 密钥泄露） |
| `generate_sbom.py`（CycloneDX 1.5） | PASS | 生成 `deploy/sbom.json`（58 components） |
| `load_benchmark.py` TestClient 并发基准（4 并发 / 20 请求） | PASS | `errors=0`, `errorRate=0.0`, `qps > 0` |
| Ruff 静态检查 | PASS | 0 remaining errors |
| 真实 PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)` 与 10–200 并发预发布压测 | BLOCKED | 当前执行环境无实时 PG/预发布集群凭据 |

## 6. 部署及回滚方案

- 使用 `deploy/systemd/`（`User=nanshan`）或 `deploy/docker-compose.yml` 启动全栈；回滚可执行 `deploy/rollback.sh <commit>`；库级演练可执行 `deploy/backup_restore_drill.sh`（独立演练库，不覆盖生产库）。

## 7. 阶段验收结论

- **代码与本机门禁结论**：**PASS**；实库慢查询计划与预发布集群压测标记为 **BLOCKED**。
- **是否可进入下一阶段（P5-C）**：**是**。
