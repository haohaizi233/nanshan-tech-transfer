# 算法备案：内容生态治理整改与取证说明

针对《算法安全自评估报告》审核意见第 8、9 条：

- **8**：内容生态治理部分建议补充后台审核记录、关键词过滤、举报入口等相关效果截图；
- **9**：请根据审核方式分别补充自动、人工审核截图等证明材料，建议附审核界面或审核记录。

本文说明代码侧补齐的能力、部署方式，以及截图取证时应当截取的界面与字段。

## 一、代码侧补齐内容

| 审核意见 | 原先状态 | 本次补齐 |
| --- | --- | --- |
| 后台审核记录 | 仅有 `audit_log` 操作审计，`/admin/content` 是占位页 | 管理后台新增「内容生态治理」控制台，自动审核记录、关键词库、举报复核三个页签；操作日志同步展示治理动作 |
| 关键词过滤 | 无词库、无过滤逻辑 | 新增 `content_sensitive_word` 词库 + NFKC/大小写归一的关键词匹配引擎，命中 `BLOCK` 拒绝写入、`REVIEW` 转人工，全部留痕 |
| 举报入口 | 无 | 小程序成果详情页、需求/成果详情页新增「举报」入口与原因弹窗；后端新增 `/reports`、`/me/reports` |
| 自动审核截图 | 无自动审核能力 | 成果/需求**创建、编辑、提交审核**三个真实写入点均执行自动审核并写入 `content_moderation_record` |
| 人工审核截图 | 人工审核状态机存在，但无治理侧界面 | 新增举报人工复核界面与 `/admin/reports/{id}/handle` 状态机（PENDING → ACCEPTED/REJECTED），处置与审计同事务 |

关键代码：

- 迁移：`tech-transfer-service/migrations/pg/044_content_governance.sql`
- 关键词引擎：`tech-transfer-service/modules/moderation/keywords.py`
- 审核/举报服务：`tech-transfer-service/modules/moderation/service.py`
- 路由：`tech-transfer-service/routes/moderation.py`
- 后台页面：`nanshan-frontend/src/views/admin/ContentView.vue`
- 小程序举报：`南山小程序/南山/subpackages/tech-transfer/api/content-governance.js`、`components/report-dialog.vue`、两个详情页

## 二、部署前置条件

新增三张表，须在目标环境按顺序执行迁移（工具会自动发现 `migrations/pg/*.sql`）：

```bash
cd tech-transfer-service
python tools/apply_pg_migrations.py --dsn <PostgreSQL DSN>
```

迁移会创建：

- `content_sensitive_word`：关键词库（含少量违法违规/垃圾信息基础词条，可在后台增删改）；
- `content_moderation_record`：自动审核记录（决策、命中词、引擎版本、耗时、requestId）；
- `content_report`：举报单（原因、说明、状态、复核人、复核结论）。

不执行迁移时，治理链路会**降级放行**，不会阻断成果/需求写入；但备案截图需在已迁移的环境采集。

## 三、API 清单

用户端：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| POST | `/api/tech-transfer/v1/reports` | 提交举报 |
| GET | `/api/tech-transfer/v1/me/reports` | 我的举报记录 |

管理端（以下路径同样带 `/api/tech-transfer/v1` 公共前缀，需要管理员鉴权）：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/tech-transfer/v1/admin/moderation/summary` | 审核概览（放行/转人工/拦截/待复核/生效词） |
| GET | `/api/tech-transfer/v1/admin/moderation/records` | 自动审核记录，支持决策与对象类型筛选 |
| POST | `/api/tech-transfer/v1/admin/moderation/check` | 关键词过滤效果自测（同时留痕） |
| GET/POST | `/api/tech-transfer/v1/admin/moderation/sensitive-words` | 关键词库查询/新增 |
| PATCH/DELETE | `/api/tech-transfer/v1/admin/moderation/sensitive-words/{id}` | 关键词启停、修改、删除 |
| GET | `/api/tech-transfer/v1/admin/reports` | 举报列表（人工复核队列） |
| POST | `/api/tech-transfer/v1/admin/reports/{id}/handle` | 人工复核：accept / reject + 结论 |

## 四、效果截图与取证索引

以下截图均于**本地预览环境**（已执行 044 迁移的 `tech_transfer_preview` 库）用管理员账号真实登录后台/小程序 H5 后采集，非示意图、非伪造。原始 PNG 见 `docs/algorithm-filing/screenshots/`。

### 意见 8：后台审核记录、关键词过滤、举报入口

| 截图 | 文件 | 证明内容 |
| --- | --- | --- |
| 后台审核记录 | `screenshots/01-automoderation-records.png` | 概览卡片（自动审核 30 天 5 条、放行 1 / 转人工 2 / 拦截 2、待复核 2、生效词 8）+ 审核记录表格，含处置结果、命中关键词、耗时、Request ID；三类决策同屏可见 |
| 关键词库 | `screenshots/02-sensitive-words.png` | 8 条关键词，字段含词条、分类、处置级别、生效状态、更新时间；页面底部为「过滤效果自测」 |
| 关键词过滤效果 | `screenshots/03-keyword-filter-probe.png` | 自测输入「稳赚不赔…赌博投资…虚假宣传」，检测结果 **拦截**，命中「虚假宣传(REVIEW)、赌博(BLOCK)」；概览拦截数由 2→3，证明检测真实执行并写入审核记录 |
| 举报入口 | `screenshots/06-h5-report-entry.png` | 小程序 H5 成果详情页底部「举报该内容」入口 |
| 举报弹窗 | `screenshots/07-h5-report-dialog.png` | 六类举报原因（垃圾广告/违法违规/侵犯权益/虚假信息/骚扰辱骂/其他）+ 说明输入 + 提交按钮，居中手机宽度 |

### 意见 9：按审核方式分别补充自动、人工审核截图

| 截图 | 文件 | 证明内容 |
| --- | --- | --- |
| 自动审核记录（三类决策） | `screenshots/01-automoderation-records.png` | 放行/转人工/拦截三类真实记录，含触发来源（`content_submit` / `admin_probe`）、命中词、耗时、Request ID |
| 举报待复核队列 | `screenshots/04-reports-pending.png` | 4 条举报，状态含待复核/举报成立/举报不成立，原因、说明、复核结论齐全 |
| 人工复核表单 | `screenshots/05-manual-review-form.png` | 待复核行内展开「举报成立/举报不成立」选择、复核结论输入、提交/取消 |
| 人工复核结果 | `screenshots/09-manual-review-accepted.png` | 真实提交后需求 #201 状态变为「举报成立」、结论「经人工核查，举报内容属实…」，待复核数 2→1，顶部「复核完成」 |
| 审计追溯 | `screenshots/08-audit-log.png` | 操作日志两条真实记录：`举报复核成立`（举报单 #2）与 `新增过滤关键词`（词 #9），含操作人、详情、RequestId、时间，证明人工处置可追溯 |

### 截图采集方式

- 管理后台：`http://127.0.0.1:5273/admin/content`（Chrome CDP 驱动，注入管理员会话后逐页签截图）；
- 小程序 H5：`http://127.0.0.1:5173/h5/#/subpackages/tech-transfer/pages/dock-detail/dock-detail?type=result&id=102`；
- 人工复核/新增关键词为**真实提交操作**（非仅打开表单），因此审核记录数、举报状态、审计日志均发生了对应变化，截图保留变化后的状态。

## 五、自动与人工审核的边界说明

- **自动审核**：基于管理员维护的关键词规则，命中 `BLOCK` 直接拒绝成果/需求写入，命中 `REVIEW` 放行但标记转人工，无命中记 `PASS`；每次执行都写 `content_moderation_record`，包含规则版本 `keyword-rule-v1` 与耗时。
- **人工审核**：平台管理员在治理后台对举报单做 accept/reject 复核，结论入 `content_report.handle_note`，同时写 `audit_log`；原成果/需求的发布审核状态机（approve/reject）保持不变，两者共同构成人工审核证据链。
- 自动审核只保存命中词事实，**不保存用户提交原文**，符合最小必要原则。

## 六、验证记录

```bash
# 后端内容治理门禁
cd tech-transfer-service
../.venv/Scripts/python.exe -m pytest tests/test_content_governance.py -q
# 13 passed

# 小程序举报入口与后台页面断言
cd 南山小程序/南山
node --test tests/content-governance.test.mjs
# 5 pass, 0 fail

# 管理后台构建
cd nanshan-frontend
npx vite build --outDir <临时目录>
# built successfully

# 效果截图采集（Chrome CDP，真实登录 + 真实 UI 操作）
python outputs/capture_governance_evidence.py
python outputs/capture_governance_supplement.py
python outputs/capture_governance_audit.py
# 9 张 PNG 输出至 docs/algorithm-filing/screenshots/
```

## 七、取证结论

- **代码能力**：意见 8、9 所要求的后台审核记录、关键词过滤、举报入口、自动/人工审核均已实现并接入真实业务链路（非 Mock），见第一节。
- **效果截图**：9 张真实截图已按意见编号归档于 `docs/algorithm-filing/screenshots/`，并在第四节建立索引。截图覆盖三类自动审核决策、关键词自测拦截、举报入口与弹窗、人工复核前后状态、审计追溯。
- **可追溯性**：审核记录含 requestId 与规则版本；人工处置写入 `audit_log`；截图可见操作人、目标、详情与 RequestId。
- **边界说明**：截图取自本地预览库 `tech_transfer_preview`（已执行 044 迁移）。生产/备案正式提交时，应在部署环境用生产管理员账号按第四节索引重新采集，并补充生产环境标识；本文截图用于证明功能真实可用与界面取证点，不替代生产环境验收。

## 八、截图采集脚本（可复现）

采集脚本位于 `outputs/capture_governance_evidence.py`、`outputs/capture_governance_supplement.py`、`outputs/capture_governance_audit.py`，通过 Chrome CDP 驱动，依赖本地三服务（后端 8787 / 管理后台 5273 / H5 5173）与预览账号 `admin / Admin@12345`。脚本仅做真实 UI 操作与截图，不修改截图内容。
