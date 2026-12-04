# Phase P5-A 安全加固与生产可靠性验收报告

- **基准 Commit**：`55cd2b96197bff08555ee76f2ddb918d086e37d7`
- **阶段交付范围**：A01（媒体 URL 跨域 Token 泄露修复）、A02（AI 会话数据与运营统计事实解耦）、A03（Watchdog 与服务健康治理）、A04（文件代理与生命周期加固）、A05（AI Agent 数据库最小权限）、A06（P4 遗留发布门禁补齐）
- **数据库 Schema 演进**：`047` → `049`（新增 `048_phase_p5_a_recommendation_fact.sql` 与 `049_phase_p5_a_db_roles_least_privilege.sql`，历史迁移 `001`–`047` 零修改）

---

## 1. 现状审计

在基准提交 `55cd2b96197bff08555ee76f2ddb918d086e37d7` 上对真实代码进行逐项审计，确认以下问题真实存在：
1. `南山小程序/南山/subpackages/tech-transfer/api/media-url.mjs` 中 `withMediaAccessToken()` 对任何非本地 URL 无条件拼接 `?access_token=`，外部 URL、相似恶意域名、带账密 URL、HTTP 降级 URL、协议相对 URL、公共图标路由均会附带用户 JWT。
2. `tech-transfer-service/routes/file.py` 中 `create_file_token` 签发 `file_token` 前未校验目标文件读权限；`get_uploaded` 使用 `file_token` 时未核验用户是否仍处于激活状态；上传白名单包含可携带主动脚本的 `image/svg+xml`。
3. `modules/ai/chat_runs.py`、`modules/ai/chat_store.py`、`core/recommendation_attribution.py` 与 `modules/recommendation_ops/ops_service.py` 直接以 `ai_chat_turn` 作为推荐漏斗与归因基准，普通清空聊天记录会连带删除 `ai_chat_turn`，导致归因与漏斗统计失真。
4. `watchdog.sh` 使用 `lsof -i :$port -t` + `kill` 按端口强杀未知进程、硬编码 `127.0.0.1:5432`、用 `/health` 代替 `/health/live` 导致 DB 抖动误触发重启，且缺少 PID 重用识别、启停锁、指数退避与重启频控；`nanshan-ai-agent/app/main.py` 缺少独立的 `/health/live` 与 `/health/ready` 探针。
5. `tech-transfer-service/modules/file/service.py` 的 `proxy_file()` 缺少 SSRF 内网校验、重定向目标校验、真实文件头魔数/MIME 白名单校验、单文件并发请求合并、原子写入、缓存 TTL/LRU 淘汰及库盘一致性巡检。
6. `nanshan-ai-agent/app/config.py` 在 `production`/`staging` 环境下仍允许 `AI_DB_USER` 静默回退到业务主账号 `DB_USER`，且缺少数据库最小权限角色体系与正反向权限验证脚本。

## 2. 问题清单与根因分析

| 编号 | 问题 | 根因 | 风险等级 |
|---|---|---|---|
| A01 | 媒体 URL 跨域 Token 泄露 & `file_token` 越权签发/停用后仍有效 | 未做严格 `URL` Origin/协议/路径白名单解析；签发前未调用 `get_uploaded_file` 校验读权限；核验时未查 `_user_is_active` | 高 |
| A02 | 清空聊天导致推荐运营漏斗与归因失真 | 运营 Cohort 与归因查询直接依赖可被用户清空的 `ai_chat_turn` | 高 |
| A03 | Watchdog 按端口误杀、重启风暴、探针语义混淆 | 依赖 `lsof` 端口反查进程而非受管 PID+命令行+启动时间；把包含 DB 检查的 `/health` 作为重启依据 | 高 |
| A04 | 文件代理 SSRF、虚假 MIME/HTML 响应、缓存无限增长 | 上游请求未校验解析 IP 与重定向跳转；仅按响应头猜扩展名；无并发去重、TTL 与 LRU 上限 | 高 |
| A05 | AI Agent 在生产环境回退主业务 DB 账号 | `DB_USER = os.getenv("AI_DB_USER") or os.getenv("DB_USER")` 未按 `APP_ENV` 收紧 | 高 |
| A06 | RBAC 正向允许、资源归属范围、撤权旧 Token 与 Redis 失联恢复门禁缺失 | 已有拒绝矩阵缺少同套正向+跨机构+撤权+Redis 故障恢复自动化门禁 | 中 |

## 3. 架构及实施方案

- **A01**：重构 `media-url.mjs`，新增 `parseUrlStrict`、`isTrustedInternalFileUrl`，仅对同 Origin 且路径严格匹配 `^/api/tech-transfer/v1/files/\d+$` 的私有文件附带凭据（优先 `file_token`），禁止向外部域名、恶意相似域名、含账密 URL、协议相对 URL、HTTP 降级 URL、公共静态路由及 Refresh Token 附加任何凭据（第三方地址凭据附加数 = 0）。后端移除 `image/svg+xml` 上传允许项，签发 `file_token` 前强制执行 `get_uploaded_file` 权限校验，消费 `file_token` 时校验 `_user_is_active`，新增 `ALLOW_LEGACY_QUERY_ACCESS_TOKEN` 弃用开关及 `X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer` 安全头。
- **A02**：新增 `048_phase_p5_a_recommendation_fact.sql` 与 `modules/ai/recommendation_facts.py` 建立最小化推荐事实表 `ai_recommendation_fact`（仅存 `recommendation_id`、`turn_id`、`user_id`、`scene`、策略/词库版本、状态、`valid_cards` 引用、时间窗口与生命周期时间戳，禁止存聊天原文/Prompt/PII）；`chat_runs.py` 与 `chat_store.py` 同步写入并在清空聊天时仅标记 `chat_cleared_at`；`resolve_recommendation` 与 `get_ai_funnel`/`get_ai_usage` 优先读取 `ai_recommendation_fact`；提供 `anonymize_user_recommendation_facts` 与幂等回填/差异核对工具。
- **A03**：新增 `tech-transfer-service/tools/process_guard.py` 封装 PID 启动时间/命令行校验、启停互斥锁、窗口期重启频控与指数退避、`SIGTERM→SIGKILL` 优雅关闭；加固 `watchdog.sh` 与 `start_services.sh` 移除全部按端口 `kill` 与硬编码 PG 端口，统一接入 `/health/live` 与 `/health/ready`；在 `nanshan-ai-agent/app/main.py` 新增 `/health/live` 与 `/health/ready`。
- **A04**：在 `config.py` 与 `modules/file/service.py` 中增加域名白名单、`socket.getaddrinfo` 内网/回环 IP 拦截、`_SafeRedirectHandler`（最多 3 跳且逐跳校验）、被动 MIME 白名单 + 魔数/Pillow 验证、单文件并发去重锁、临时文件原子落盘、TTL 过期与 LRU 上限淘汰（`evict_proxy_cache`），以及库盘一致性仅预览巡检（`audit_media_consistency`）。
- **A05**：收紧 `nanshan-ai-agent/app/config.py`，在 `production`/`staging` 下禁止回退 `DB_USER`、禁止与业务账号相同、禁止超级用户；新增 `049_phase_p5_a_db_roles_least_privilege.sql` 定义 5 个最小权限角色组（无硬编码密码）与敏感表 `REVOKE`；新增 `tools/verify_ai_db_privileges.py` 实库正反向权限验证脚本。
- **A06**：新增 `tests/test_a06_release_gate_matrix.py` 覆盖 RBAC 正向/非管理员拒绝、本人/同机构管理员/跨机构资源隔离、会话版本号升级后旧 Access Token 与停用用户 `file_token` 即时失效、生产环境 Redis 失联 Fail-Closed（503）及恢复后自动重连。

## 4. 文件变更清单与独立 Commit

| 任务 | Commit SHA | 主要变更文件 |
|---|---|---|
| A01 | `e5040cf` | `南山小程序/南山/subpackages/tech-transfer/api/media-url.mjs`, `南山小程序/南山/tests/media-url.test.mjs`, `tech-transfer-service/config.py`, `tech-transfer-service/core/file_token.py`, `tech-transfer-service/routes/file.py`, `tech-transfer-service/tests/test_routes_coverage.py`, `tech-transfer-service/tests/test_a01_media_security.py` |
| A02 | `33344db` | `tech-transfer-service/migrations/pg/048_phase_p5_a_recommendation_fact.sql`, `tech-transfer-service/modules/ai/recommendation_facts.py`, `tech-transfer-service/modules/ai/chat_runs.py`, `tech-transfer-service/modules/ai/chat_store.py`, `tech-transfer-service/core/recommendation_attribution.py`, `tech-transfer-service/modules/recommendation_ops/ops_service.py`, `tech-transfer-service/tests/test_a02_recommendation_facts.py` |
| A03 | `573c557` | `watchdog.sh`, `start_services.sh`, `nanshan-ai-agent/app/main.py`, `tech-transfer-service/tools/process_guard.py`, `tech-transfer-service/tests/test_a03_watchdog_health.py` |
| A04 | `2ac6383` | `tech-transfer-service/config.py`, `tech-transfer-service/modules/file/service.py`, `tech-transfer-service/routes/file.py`, `tech-transfer-service/tests/test_a04_file_proxy_lifecycle.py` |
| A05 | `f6d2ba4`, `56e5dab` | `nanshan-ai-agent/app/config.py`, `tech-transfer-service/migrations/pg/049_phase_p5_a_db_roles_least_privilege.sql`, `tech-transfer-service/tools/verify_ai_db_privileges.py`, `tech-transfer-service/tests/test_a05_ai_db_least_privilege.py` |
| A06 | `9f3ebc7` | `tech-transfer-service/tests/test_a06_release_gate_matrix.py` |

## 5. 数据库迁移说明

- `tech-transfer-service/migrations/pg/048_phase_p5_a_recommendation_fact.sql`：幂等建表 `ai_recommendation_fact`（含 4 个索引）并执行 `ON CONFLICT (recommendation_id) DO NOTHING` 历史回填。
- `tech-transfer-service/migrations/pg/049_phase_p5_a_db_roles_least_privilege.sql`：幂等创建 `migration_role`、`application_role`、`ai_reader_role`、`monitoring_role`、`backup_role`（均为 `NOLOGIN`，无硬编码密码），回收敏感认证表权限并对检索域表授予只读权限。
- 历史迁移 `001`–`047` 未做任何修改。

## 6. API 契约变化

- `POST /api/tech-transfer/v1/files/{file_id}/token`：签发前新增目标文件读取权限校验，无权/不存在分别返回 `403` / `404`。
- `POST /api/tech-transfer/v1/files`：上传白名单移除 `image/svg+xml`（返回 `400`）。
- `GET /api/tech-transfer/v1/files/{file_id}`：增加 `X-Content-Type-Options: nosniff`、`Referrer-Policy` 及停用用户 `file_token` 拒绝；支持 `ALLOW_LEGACY_QUERY_ACCESS_TOKEN` 逐步废弃旧版 query `access_token`。
- `GET /api/file/{file_id}`：增加 `X-Content-Type-Options: nosniff`、`Content-Security-Policy: default-src 'none'; sandbox` 与 `413` 错误码映射。
- `nanshan-ai-agent`：新增 `GET /health/live` 与 `GET /health/ready`。

## 7. 测试报告与安全验证

| 检查项 | 状态 | 量化结果 |
|---|---|---|
| 小程序前端单测（`南山小程序/南山/tests/*.test.mjs`） | PASS | **474 passed**, 0 failed, 0 skipped |
| 后端 P5-A + 核心/路由/AI 回归（`pytest` 12 个测试文件） | PASS | **127 passed**, 0 failed, 0 skipped |
| AI Agent 单元测试（`nanshan-ai-agent/tests/`） | PASS | **174 passed**, 67 subtests passed, 0 failed |
| Ruff 静态检查（A01–A06 新增及修改 Python 文件） | PASS | 0 remaining errors |
| 第三方媒体 URL 凭据附加验证（虚拟凭据回归） | PASS | 第三方/相似域名/账密/协议相对/降级 URL 凭据附加数 = **0** |
| 真实 PostgreSQL `ai_reader_role` 权限实库探针（`verify_ai_db_privileges.py`） | BLOCKED | 当前执行环境无实时 PG 凭据（`DB_HOST`/`DB_NAME`/`AI_DB_USER`/`AI_DB_PASSWORD` 未配置） |
| 远端 CI / 预发布真机（iOS/Android）与 SMS/Email 实渠道演练 | BLOCKED | 本机离线执行且尚未推送远端触发 CI，真机/外部通道需部署环境人工执行 |

## 8. 部署及回滚方案

- **部署步骤**：
  1. 按现有迁移管理器依次执行 `048_phase_p5_a_recommendation_fact.sql` 与 `049_phase_p5_a_db_roles_least_privilege.sql`。
  2. 为 `nanshan-ai-agent` 配置独立只读数据库账号 `AI_DB_USER` / `AI_DB_PASSWORD`，并执行 `GRANT ai_reader_role TO <AI_DB_USER>;`。
  3. 部署新版本代码，运行 `tech-transfer-service/tools/verify_ai_db_privileges.py` 验证实库权限。
  4. 使用 `./watchdog.sh restart` 或 `./start_services.sh restart` 平滑重启，通过 `/health/live` 与 `/health/ready` 确认就绪。
- **回滚方案**：
  - 所有改动均按 A01–A06 拆分为独立可逆 Commit；代码回滚可直接 `git revert` 对应 Commit。
  - `048` 仅新增独立表 `ai_recommendation_fact`，`049` 仅新增 `NOLOGIN` 角色组与授权，均不影响现有业务表结构与历史迁移。

## 9. 阶段验收结论

- **代码与本机自动化门禁结论**：**PASS**（A01–A06 核心修复、迁移脚本与 775 条自动化用例全部通过）。
- **外部环境实库与真机项**：标记为 **BLOCKED**（待推送远端运行 CI 并接入测试库/真机环境复核）。
- **是否可进入下一阶段（P5-B）**：**是（代码侧无未解决阻断缺陷）**；建议先推送本阶段提交验证远端 CI 绿色通过后，正式推进 P5-B。
