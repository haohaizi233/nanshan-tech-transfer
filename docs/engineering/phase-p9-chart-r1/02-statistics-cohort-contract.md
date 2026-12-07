# 02. 统一推荐统计数据层与 Cohort 契约

## 1. 模块架构

新增 `tech-transfer-service/modules/recommendation_ops/statistics/`：

- `time_window.py`：统一业务自然日半开区间构造器与时区解析；
- `cohort.py`：统一 `ai_recommendation_fact` 优先 + `ai_chat_turn` 历史补充与去重 CTE；
- `data_quality.py`：概览单日/窗口不变量与漏斗单调包含关系校验；
- `aggregation.py`：统一概览趋势、KPI、P95 耗时、合作归因率与转化漏斗聚合。

## 2. 去重与兼容规则（A4）

1. **同 `recommendation_id` 并存**：优先读取 `ai_recommendation_fact`，`ai_chat_turn` 通过 `NOT EXISTS (SELECT 1 FROM ai_recommendation_fact f2 WHERE f2.recommendation_id = t.recommendation_id)` 排除；
2. **仅事实表（聊天已清空）**：`chat_cleared_at` 非空记录仍完整保留在趋势、KPI 与漏斗基准群体中；
3. **仅历史聊天记录**：由 `UNION ALL` 分支补充；
4. **`recommendation_id` 缺失**：生成 `legacy-turn:<id>` 作为 `cohort_key` 计入请求与完成数，不参与下游归因关联；
5. **用户匿名化**：`user_id IS NULL` 仍计入请求/完成/有效结果，但剥离个人身份；
6. **状态归一化**：`completed / done / succeeded / success` 统一归为已完成；`failed / error` 归为失败；`timeout` 归为超时。

## 3. 有效推荐卡片判定（A5）

SQL 谓词 `VALID_CARD_SQL_PREDICATE`：

```sql
jsonb_typeof(card) = 'object'
AND card->>'card_type' IN ('achievement', 'demand')
AND jsonb_typeof(card->'id') = 'number'
AND card->>'id' ~ '^[1-9][0-9]*$'
```

与 Python `core.recommendation_facts.extract_valid_card_refs()` 语义 100% 等价，并已由 `test_p9_chart_r1_cohort_consistency_pg.py` 在真实 PostgreSQL 上验证。

## 4. 指标语义与口径隔离（A3）

- 推荐运营概览、趋势与转化漏斗统一采用 `metricBasis = "recommendation_created_date"`；
- 合作归因指标明确校验 `ai_cooperation_attribution` / `cooperation_intent` / `ai_recommendation_impression` / `product_event` 表可用性，返回 `cooperationCollected: true/false`；
- 独立行为事件量（`rawCounts`）与同口径漏斗严格分离展示，不混算转化率。
