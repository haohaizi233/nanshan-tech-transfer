# R7 数据库 Schema/版本/健康检查 — 修复与验收证据（2026-11-30，CR-05/CR-06/CR-07）

工作区 git HEAD：`b6081484ea5343f81e69c1d3e6535b9e229ebed9`（2026-11-27，R5~R7 修复为工作区变更，R11 统一提交）。
全部测试真实运行（`SMS_TEST_POSTGRES=1` + 本地 PostgreSQL `127.0.0.1:5432`，临时库重放，用后即删）。

## R7.1 最新迁移门禁（真实结构校验，禁令 #13 不修改历史迁移）

**基线问题**：Schema 门禁仅做名称匹配（表/列名存在即过），约束定义被弱化、索引失效、
约束类型不符均无法发现；`REQUIRED_APPLICATION_SCHEMA_VERSION` 停留在 042。

**修复**（测试先行，`tests/test_migrations_fresh_replay.py` 先红后绿）：

- 版本常量校准 `REQUIRED_APPLICATION_SCHEMA_VERSION = "043"`；
- 列检查扩展至 product_event 全列 / ai_chat_turn 11 列 / ai_chat_worker 4 列 / ai_chat_execution_slot 3 列；
- 新增 `REQUIRED_APPLICATION_CONSTRAINTS`（约束名 + contype p/u/c + 定义词元三元组）：
  `pg_constraint + pg_index` 联查 contype / indisvalid / indisunique / `pg_get_constraintdef` 词元匹配，
  弱化 CHECK（如把 `status IN ('running','succeeded','failed')` 改成 `status IS NOT NULL`）会被拒；
- 新增 `REQUIRED_APPLICATION_INDEXES`：`pg_index.indisvalid` 真实有效性校验。

**测试**（5 个新增，临时库）：门禁通过（全量迁移后）/ 缺列拒绝 / 约束定义不符拒绝（definition_mismatch）/
索引失效拒绝（`UPDATE pg_index SET indisvalid=false`，非超管 skip）/ `read_actual_schema_version`
无台账绝不伪造（重放前 None → 重放后 "043"）。

**历史迁移语义保持最小 bugfix**（CR-05 处方优先于禁令 #13，全程留痕，不改语义）：

| 迁移 | bugfix | 原因 |
|---|---|---|
| 011 | `'public.xxx'::regclass` → `to_regclass` | regclass 字面量在对象不存在时硬失败，重放中断 |
| 005 | admin 种子加 `WHERE EXISTS` | 硬编码 user_no 依赖上游种子顺序 |
| 014 | DO 块加 `registration_status` 列存在性守卫 | 该列由 040 提供，前置条件假设错误 |

**真实重放证据**（2026-11-30，临时库 `r74_evidence_cf4a4e1e`，用后即删）：

```text
before_replay_actual: None          # 无台账绝不伪造
applied_count: 44                   # 001..043 全链（004_* 双文件 → name 主键）
after_replay_actual: 043
application_gate_ok: True
security_gate_ok: True
ledger_top3: ['043', '042', '041']
```

## R7.2 真实版本证明（/health/version）

**契约**（`app._read_build_info`，`tests/test_migrations_fresh_replay.py` 3 测试 + `test_p3_async_security_and_schema.py` 对齐）：

```json
{
  "buildCommit": "GIT_COMMIT 或 unknown（绝不编造）",
  "requiredSchemaVersion": "043",
  "actualSchemaVersion": "迁移台账 MAX(version) WHERE ok；无台账/不可读一律 \"unverified\"",
  "schemaCompatible": "真实结构门禁实测；校验失败或 DB 不可用 → false，不虚报",
  "buildTime": "BUILD_TIME 或 unknown"
}
```

- `read_actual_schema_version` 两步查询（`to_regclass` 探测先行）：单条 SQL 标量子查询引用
  不存在的表会在规划期 UndefinedTable 中止事务（InFailedSqlTransaction 传染），实测踩坑后拆分；
- 迁移台账 `schema_migrations`（name 主键 + checksum CHAR(64) 防历史迁移篡改，
  checksum 漂移 → RuntimeError「历史迁移禁止修改」）。

## R7.3 分层健康检查（16 项诊断 + 5 级就绪隔离 + FRP 鉴权收紧）

**实现**：`modules/ops/health_diagnostics.py`（依赖全部可注入，DB 探测整体兜底绝不 500）；
`tests/test_health_diagnostics.py` 7 测试（4 实库 + 3 鉴权/端点）。

**16 项证据化清单**（禁令 #10 不伪造 Worker 健康）：

- Chat Worker 以 `ai_chat_worker` 心跳为唯一证据，无证据一律 not alive；
- Evaluation Worker 无心跳机制，由 `ai_task` 时间线证据三态推断：
  近期活动（≤60s）→ alive / 排队积压（>120s）且无活动 → stale / 无证据 → unknown；
- 任务龄（oldestQueued/RunningTaskAgeSeconds）、槽位（空闲或租约过期可回收）实测 SQL。

**5 级就绪隔离**：serviceAlive / businessReady（仅 DB+Schema）/ aiChatReady / aiEvalReady /
securityDeliveryReady——Agent/Redis/评测 Worker 故障只降级所属层级，`/health/ready` 返回 200
不停用普通业务，仅核心（DB/Schema）故障 503（实测：Agent 故障 → 200+aiChatReady=false；
DB 故障 → 503）。

**FRP 鉴权收紧**（任务书：APP_ENV=local 但 FRP 公网暴露不得无条件公开）：

- `_internal_diagnostics_authorized`：配置 `INTERNAL_HEALTH_KEY` 后必须 `X-Internal-Health-Key`
  常量时间匹配（本机直连也不例外）；未配置密钥仅「本机直连」免密 = 私网/回环来源
  （显式白名单 127.0.0.0/8、10/8、172.16/12、192.168/16、169.254/16、::1、fc00::/7、fe80::/10——
  Python 3.13 `is_private` 把文档保留段 203.0.113.0/24 也判 private，实测踩坑后改白名单）
  **且**不带 X-Forwarded-For / X-Real-IP / Forwarded 任一转发头；
- 实测断言：local + 转发头（FRP 场景）`/health/ai-chat` 与 `/health/deps` 必须 401（复现旧行为
  无条件公开缺陷）；密钥匹配 200 返回 16 项清单。

## R7.4 版本一致性验收（相互兼容证明）

**原则**（任务书）：不要求所有独立服务使用相同版本号，但必须具备明确协议兼容关系。
`tests/test_r7_version_consistency.py` 5 测试全绿（0.82s，含真实子进程探测 0.59s）。

| 组件 | 版本标识 | 协议兼容关系 | 真实证据 |
|---|---|---|---|
| 后端代码 | git `b6081484` / `buildCommit` | API 前缀 `/api/tech-transfer/v1` + 统一信封 `{code,message,data,requestId}` | `/health/version` 契约测试 |
| AI Agent | 独立版本号，协议 `schemaVersion: 1` | 后端 `EXPECTED_AGENT_PROTOCOL_VERSION = 1` ↔ Agent `/internal/ai/ready` 实答（子进程真实起应用探测） | 实测：`{"schemaVersion": 1, "capacity": 4, "executionBudgetSeconds": 55.0, "modelConfigured": true}`；错误密钥 401（鉴权真实生效） |
| Chat Worker | 与后端同仓同树同 commit（`modules/ai/chat_runs.py`） | `ai_chat_worker` 心跳协议由 Schema 门禁钉死（029 迁移） | 源码落库锚点 + 门禁约束测试 |
| Evaluation Worker | 与后端同仓同树同 commit（`modules/ai/worker.py`，`tools/run_ai_worker.py` 独立进程启动同一模块） | `ai_task` 队列协议由 Schema 门禁钉死（004 迁移） | 启动入口 import 锚点测试 |
| H5 构建 | `nanshan-frontend` package.json `0.0.0` + vite dist（版本身份=git commit） | `const BASE = '/api/tech-transfer/v1'` == 后端 `API_PREFIX`；消费 `code/message/data/requestId` | 契约测试（正则提取 BASE 对比 settings.API_PREFIX） |
| 小程序发布 | `manifest.json` versionName `1.0.0` / versionCode `100` | `res.code === 0` 信封解析 + `LOCAL_API_PORT '8787'` == 后端 `PORT` | 契约测试（manifest 版本号 + 端口/信封锚点） |
| 数据库实际结构 | 台账 `actualSchemaVersion = 043` | `requiredSchemaVersion = 043` + 真实结构门禁（列/约束定义/索引有效性） | 临时库全链重放：44 迁移 → 043，双门禁 True |

**跨组件协议锚点汇总**：

```text
后端 ↔ Agent    schemaVersion=1（/internal/ai/ready，X-AI-Service-Key 鉴权）
后端 ↔ Worker   同代码树 + ai_chat_worker/ai_task 表结构（Schema 门禁）
H5/小程序 ↔ 后端 API_PREFIX=/api/tech-transfer/v1 + 信封 {code,message,data,requestId}
后端 ↔ DB       requiredSchemaVersion=043 ↔ actualSchemaVersion=043 + 结构门禁
```

**测试基线**（2026-11-30 全量回归，junitxml 机读）：
`{'tests': 2603, 'failures': 0, 'errors': 0, 'skipped': 61}`（不含两个实库重文件），
加 `test_migrations_fresh_replay.py`（10）+ `test_health_diagnostics.py`（7）+
`test_r7_version_consistency.py`（5）全绿。R7 期间顺手修复 4 个存量测试基线债务
（`_fail` 签名加 execution_id 后 mock 未同步 ×3 + `AI_CHAT_REAP_SECONDS` MagicMock 比较 ×1）。
