# 部署、恢复与回滚

## 部署前

1. 冻结待发布 commit 和管理端、H5、小程序构建产物，记录当前运行 commit、依赖版本、Schema、Caddy 配置版本和 Worker 状态。所有环境变量由部署环境注入。
2. 确认 API、Agent、Chat Worker、Evaluation Worker 独立由 `start_services.sh` 或目标环境对应的守护器管理。仓库有 `watchdog.sh` 和 macOS 的 LaunchAgent 模板。确认 API 和 Agent 的 Redis、PostgreSQL、内部路由和密钥配置，后端和 Agent 使用相匹配的内部密钥。
3. 为每个 Agent 实例配置固定且可写的 `AI_LLM_USAGE_SPOOL` 路径，使用持久化磁盘。挂载父目录，保留 SQLite 及同目录的事务辅助文件，升级或回滚都复用原路径。Agent 私有端点只允许来自信任网络的请求。
4. 一并检查 `deploy/Caddyfile`、`deploy/Caddyfile.h5`、`deploy/nanshan.caddy`。在目标主机按所选入口运行 `caddy validate --config <Caddyfile> --adapter caddyfile`，核对 API/H5 上游和 TLS 证书，确认网关和应用超时覆盖受支持的 AI 执行时限。
5. 数据库备份使用受保护的连接配置。通过 `pg_dump -Fc -f <backup> <source-db>` 取得快照，核对退出码和摘要。将快照用 `pg_restore --exit-on-error --dbname <isolated-db> <backup>` 恢复到隔离空库，核对迁移台账、抽样数据和应用 Schema 门禁。

## 启动与冒烟

1. 在 `tech-transfer-service` 执行 `python tools/apply_pg_migrations.py` 并执行 `python -c "from modules.security.schema_gate import assert_required_application_schema; assert_required_application_schema()"`。Schema 预期为 `047`。迁移错误、台账失败或校验和漂移时停止切换。
2. 启动 API 与 Agent，确认 API `/api/health/live`、`/api/health/ready`、`/api/health/version`，Agent `/health` 和 `/health/db`。启动 Chat 和 Evaluation Worker，检查私有依赖诊断、Worker 心跳与队列。
3. 经授权的内部请求检查 Agent `/internal/ai/usage-outbox/health` 和后台 AI 运行监控。用测试对话确认计量进入 PG，待同步队列能回落且最后成功 ACK 时间更新。若持久化失败，检查磁盘空间、目录权限、挂载和 SQLite 锁，同时保留原队列文件。
4. 使用测试组织和账号验证登录、推荐流、曝光、点击、合作、后台授权撤权、策略与词库发布回滚、配置发布回滚、AI 用量和漏斗。验证码发送仅用已获授权的环境与测试账户。证据仅保存脱敏请求号、结果、时间和目标版本。
5. 导入 `dist/build/mp-weixin` 到微信开发者工具，用项目 AppID 指向获批预发布环境。按 B01–B12 逐项验证普通可见、快速划过、切后台与返回、刷新、失败重试、切账号和历史恢复。在 iOS 和 Android 真实设备各走一次合作全链路，核对数据库归因与漏斗。

## 故障恢复与回滚

若就绪探针、计量、关键权限或归因异常，暂停流量切换，保存脱敏日志与守护进程状态。应用回滚先核对旧版本与当前 Schema 的兼容性，再恢复此前构建、配置与路由，顺序启动 API、Agent 和 Worker，复用持久化计量文件并检查重放。若必须执行数据恢复，先隔离写入，恢复到独立数据库，核验恢复时点、数据差异和台账，再由获授权负责人切换连接。恢复后重复全部就绪检查和业务冒烟。

隔离演练实际验证了 Schema 047 备份与异库恢复、API 从 R4 回退到基准、Agent 终止与原计量文件复用以及 PostgreSQL 暂不可达后的补传。真实入口切换、部署守护器及应用回滚演练仍待预发布执行。

## 本地浏览器复查

先构建管理端和 H5 并安装 Playwright Chromium。设置 `E2E_API_PORT=8025` 使本地 H5 使用同源 API，再从 `tech-transfer-service` 运行 `python tools/e2e_chat_chain.py --browser`。为测试提供独立的 PostgreSQL 和 Redis 连接。该脚本会重建专用 `tech_transfer_e2e` 数据库，并使用本地 Fake LLM。
