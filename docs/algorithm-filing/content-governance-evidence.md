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

## 四、截图取证清单（按审核意见编号）

在已迁移环境用**管理员账号**登录 H5 后台，进入「内容生态治理」（`/admin/content`）：

1. **自动审核截图（意见 9）**
   - 页签「自动审核记录」：截取列表，保留「处置结果 = 放行 / 转人工 / 拦截」三类记录、命中关键词、耗时、时间、Request ID 列；
   - 建议先提交一条含命中词的测试成果/需求，再刷新页面截取 `REVIEW` 或 `BLOCK` 记录，证明自动审核真实执行；
   - 概览卡片（自动审核 30 天总量、放行/转人工/拦截分布）同屏截取。

2. **关键词过滤截图（意见 8）**
   - 页签「关键词过滤」：截取词库列表（词条、分类、处置级别、生效状态）；
   - 在「过滤效果自测」输入一段含命中词的文本并点击「立即检测」，截取检测结果 `拦截/转人工` 与命中词条；
   - 再切回「自动审核记录」，截取该次自测产生的审核记录（`source = admin_probe`）。

3. **举报入口截图（意见 8）**
   - 小程序打开任一成果详情页，截取底部「举报」按钮；
   - 点击后截取原因选择弹窗（垃圾广告/违法违规/侵犯权益/虚假信息/骚扰辱骂/其他）与说明输入框；
   - 提交后在我的举报记录或后台「举报与人工复核」页签截取新记录。

4. **人工审核截图（意见 9）**
   - 后台「举报与人工复核」页签：截取 `PENDING` 记录；
   - 点击「人工复核」，选择「举报成立/举报不成立」并填写结论，截取复核表单；
   - 提交后截取状态变为「举报成立/举报不成立」、复核结论与处理时间；
   - 进入「系统管理 → 操作日志」，按目标类型 `举报单` / `过滤关键词` 筛选，截取 `content.report.accept`、`content.word.created` 等审计记录，证明人工处置可追溯。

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
```

## 七、尚未完成

截图本身需要在**已执行 044 迁移的部署环境**、且有管理员/小程序账号的环境下采集；本次代码改动没有在报告中插入占位图或伪造截图。
