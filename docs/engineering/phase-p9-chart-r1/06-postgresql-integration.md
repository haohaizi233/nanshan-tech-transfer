# 06. 真实 PostgreSQL 集成测试与 SQL 性能评估（Batch H）

## 1. 专项测试套件

在 `tech-transfer-service/tests/` 新增 3 个真实 PostgreSQL 集成测试文件，全部复用 `migrated_db` 与 `authenticated_admin`：

1. `test_p9_chart_r1_statistics_pg.py`
   - `test_p9_chart_r1_20_scenarios_full_pg_contract`：覆盖 H2 20 类场景与 H3 全字段断言；
   - `test_p9_chart_r1_p95_latency_semantics_pg`：验证 `percentile_disc(0.95)` 与 Python nearest-rank P95 在空集、重复值、0ms、负耗时排除、NULL `completed_at`、非完成状态及长尾样本下的一致性；
   - `test_p9_chart_r1_table_missing_returns_null_not_zero`：验证缺表返回 `requestCount=None` 与 `unavailable`。
2. `test_p9_chart_r1_cohort_consistency_pg.py`
   - `test_overview_and_funnel_share_exact_cohort_and_card_semantics_pg`：验证 7/30/90 天窗口下 `get_ai_overview()` 与 `get_ai_funnel()` 的基准群体、完成数、有效结果数、日期范围与时区完全一致，且 `VALID_CARD_SQL_PREDICATE` 与 `extract_valid_card_refs()` 100% 等价；
   - `test_chat_clear_and_user_anonymization_preserve_cohort_counts_pg`：验证清空聊天与账号匿名化后统计事实完整保留。
3. `test_p9_chart_r1_time_window_pg.py`
   - `test_cross_midnight_and_year_boundary_half_open_window_pg`：验证跨业务午夜与跨年（`2026-12-31T16:00:00Z` → `2027-01-01 00:00:00+08:00`）及半开区间 `[start_at_utc, end_at_utc)` 边界；
   - `test_funnel_attribution_window_capped_at_observed_at_pg`：验证群体窗口与归因窗口分离及 `observed_at` 截断。

执行结果（PostgreSQL 18.6）：**7/7 PASSED**（另 `test_phase_p4_r4_attribution.py` **3/3 PASSED**）。

## 2. CI 强制门禁

`.github/workflows/ci.yml` 新增 `PostgreSQL Statistics & Cohort Gate (P9-Chart-R1)` 步骤，输出 `p9chart-r1-pg-junit.xml`，并纳入 `Verify release integration tests ran without skips` 非跳过门禁校验。

## 3. SQL 性能评估（`EXPLAIN (ANALYZE, BUFFERS)`，100,000 行 90 天窗口）

在隔离本地 PostgreSQL 18.6 测试库构造 100,000 条 `ai_recommendation_fact`（90 天分布）执行 `ANALYZE` 后实测：

| 查询 | 规划时间 | 执行时间 | 缓冲区 / 扫描特征 | 临时文件 |
|---|---:|---:|---|---|
| `overview_trend` | 0.560 ms | 256.616 ms | `shared hit=2285`，`ai_chat_turn` 反连接走 `ai_recommendation_fact_pkey` | 无 |
| `overview_p95` | 0.677 ms | 129.090 ms | `Parallel Seq Scan`（2 workers），`shared hit=2285` | 无 |
| `funnel_core` | 0.612 ms | 532.519 ms | `valid_cards_all` 90 天 8 万行去重排序（默认 `work_mem=4MB`） | `external merge Disk: 5648kB` |

结论：现有 `ai_recommendation_fact_pkey` 与 `idx_ai_rec_fact_recommended_at` 已满足 10 万行 90 天窗口亚秒级聚合需求，无需新增冗余索引。
