# Phase P3-R · R8 AI 隐私 + R9 业务事件与运营分析（CR-08/09/10）

## 第一部分：R8 AI 全链路隐私（CR-08）

> 详细取证见 `tech-transfer-service/docs/engineering/phase-p3-r/evidence/r8-ai-privacy.md`。

### R8.1 收敛真实主路径
- 修复：`chat_runs._messages` / `_finish_run` / `_fail_locked` 补齐与 `chat_store` 同策略清洗（assistant + 卡片递归清洗；用户原样保存=产品政策）；legacy turn 行写入旁路同步清洗。此前 durable 主路径无任何清洗直写。

### R8.2 递归清洗
- 新建 `modules/ai/privacy_sanitize.py`：受控递归（深度 6 / 文本 4000 / 条目 50 / 节点 500，超限标记截断）；修复 `provider.evaluate_achievement` 只洗顶层字符串；合法内容（专利号/型号/金额/公开链接）专项测试锁定保留。

### R8.3 七信任边界
- 用户输入原样 / 模型输入严格 / 模型输出与持久化清洗 / 回放复核 / 日志禁原文；Agent 侧 `sanitize_history_messages` 接线到 `_process_ai_chat` 历史上下文入口（此前定义未使用）。

### R8.4 历史卡片权限复核
- 新建 `modules/ai/replay_guard.py`：可见性 = `deleted_at IS NULL AND (published OR owner)`；下架降级 `contentUnavailable`、撤权剥离 contact 块（fail-closed）；`_list_messages`/`get_turn`/`load_context` 接线。

### 验证
`tests/test_p3_ai_privacy_r8.py` 10/10 绿（真实 PG 临时库）。

---

## 第二部分：R9 业务事件与运营分析（CR-09/10）—— 本轮新修复

### R9.0 缺口确认（测试先行）
全仓 AST/文本审计：`record_product_event()` 在生产代码**零调用**，仅存在于定义与 MagicMock 测试；`aiCtr` 把「点击数/请求数」冒充严格 CTR；元数据用黑名单过滤（自由文本可从 description/note/value 等键绕过）；统计事件 INSERT 失败会使业务事务 aborted。

### R9.1 真实业务埋点（10 个事件全部接线）
`tests/test_business_events_real.py` 的 AST 测试先红后绿（10/10 失败 → 10/10 通过），确保每个事件在真实业务函数中有 `record_product_event` 调用：

| 事件 | 真实业务函数 | 事务方式 |
|---|---|---|
| achievement_viewed | `modules/achievement/service.py:get_achievement_detail` | 复用已有 cur（Savepoint） |
| demand_viewed | `modules/demand/service.py:get_demand_detail` | 复用已有 cur（Savepoint） |
| search_executed | `routes/search.py:search_endpoint` | 独立事务（无 cur）；只记 resultCount/searchType，**不记搜索词原文** |
| ai_match_requested | `routes/ai.py:ai_match` | 独立事务；turnId=`match-{generation}` 用于归因 |
| ai_result_clicked | `routes/ai.py:ai_card_clicked`（新端点） | 独立事务；前端 `ai-match.vue:openCard` 经 `reportCardClick` 上报（失败静默） |
| cooperation_requested | `modules/cooperation/service.py:create_intent` | 复用已有 cur（Savepoint） |
| cooperation_accepted/confirmed/completed | `modules/cooperation/service.py:_transition` | 复用已有 cur（Savepoint） |
| organization_joined | `modules/membership/service.py:apply_membership` | 复用已有 cur（Savepoint） |

### R9.2 元数据按事件类型白名单
`modules/analytics/service.py` 从黑名单改为 `_EVENT_METADATA_ALLOWLIST`（每事件仅允许 source/position/resultCount/turnId/targetType/role 等结构化字段）；任意自由文本（q/description/note/value/prompt/message）不可能进入元数据。真实 PG 测试断言 `search_executed` 写入后 JSONB 精确等于白名单字段集。

### R9.3 事务失败隔离
`record_product_event(..., cur=cur)` 用 `SAVEPOINT sp_product_event` 包裹 INSERT：失败只回滚 Savepoint，业务事务不 aborted。真实 PG 测试：重命名 `product_event` 表模拟写失败 → 事件写返回 False，随后业务 INSERT/SELECT 仍成功。

### R9.4 点击率口径
`GET /health/... 运营指标`（`get_operational_metrics`）输出：
- `clicksPerRequest = ai_result_clicked / ai_match_requested`（非去重，非严格 CTR，兼容旧字段 `aiCtr`）；
- `requestClickRate = 至少一次点击的请求数 / 可归因请求数`（按 metadata turnId 去重归因）；
- `impressionClickRate = null`（当前未采集曝光事件，明确不虚构）；
- `definitions` 逐项声明口径。真实 PG 测试：3 请求 2 有点击（含重复点击）→ `clicksPerRequest=1.0`、`requestClickRate≈0.667`、`impressionClickRate=null`。

### R9.5 验证
`tests/test_business_events_real.py`：14/14 通过（`SMS_TEST_POSTGRES=1` 真实 PG 临时库全量迁移重放）；兼容测试 `test_business_analytics.py` 2/2 通过；前端 59/59 无回归。

### 待执行（BLOCKED）
真实生产流量下的事件采集量、运营指标数值需在具备生产数据访问权限的环境验证；本轮完成的是真实 PG 的功能正确性与口径测试，不虚构生产指标。
