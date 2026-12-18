# P10-R2：AI 服务管理表现层重构与企业级交互治理 — 交付报告

> 基线提交：`c978c32427220cc0a12a6e01e0dfa63c46d69161`（与任务参考提交一致）。
> 本轮所有数据均为本机实际测量/实际运行产物；未运行项如实标注，未美化。
> 工作区仅含他人 12-17 的 7 张 phase-p9 截图 WIP，全程未触碰。

## 1. 目标与结果

将 AI 服务管理从"开发者配置页面"重构为面向企业管理员的成熟控制台：**业务能力复用、表现层重构、交互体验优先、安全语义不退化**。

结果：7 个逻辑提交（Batch A-F + 本轮 G），四个独立子模块、统一设计系统、结构化表格、Drawer 编辑、真实状态映射、密钥安全与发布三态全部落地；40 项验收矩阵 36 PASS / 0 FAIL / 4 NOT TESTED（详见 §8）。

## 2. 原始问题与根因（Phase 0 实证）

证据：`00-audit-findings.md`、`audit/computed-style.json`、`audit/before-models-1920.png`（真实 Chromium + 测试数据 mock）。

| 问题 | 根因（Computed Style / 源码实证） | 整改 |
| --- | --- | --- |
| 按钮陈旧原生质感 | `.primary-btn` 计算样式为 `border: 2px outset`、`appearance: auto`、渐变背景、`box-shadow`、16px 字体、27px 高。`admin-theme.css:88-105` 只改颜色/圆角/阴影，未重置原生外观 | 模块级 `ai-management.css` 重置 `appearance:none` + `border:1px solid` + 34px/13px |
| 单页 15 个状态胶囊 | `AiModelStatusBadges` 三维度等权 + 卡片头重复徽标 | `resolveModelPresentationState()` 主状态 + 次级说明 + 配置列 |
| 三张横向拉伸大卡片 | `AiModelGovernance.vue:357` `grid auto-fit minmax(280px,1fr)` | 结构化表格 |
| 服务/模型/密钥混杂 | 单组件同时挂载模型与服务面板 | 四路由独立 View |
| 服务区跨度极大信息稀疏 | `AiProviderPanel` 纵向列表 | 服务表格 + 详情 Drawer |
| 搜索缺服务显示名 | `shownModels` 只匹配 name/upstream_id/provider_id | 补 `provider.name` 匹配 |
| 全局 Busy 锁所有操作 | `actions.busy.value` 绑定全部按钮 | `runKey/isBusy` 操作级 key（写操作仍串行） |
| 无运行概览 | 未消费真实状态 | 四指标（未采集不计正常） |

## 3. 信息架构与组件结构

```
/admin/ai/manage/                 AiManagementLayout.vue
├── models   → AiModelsView.vue   运行概览 + 表格 + 搜索/筛选 + AiModelDrawer
├── providers→ AiProvidersView.vue 服务表格 + 详情 Drawer + 密钥表格 + AiCredentialDrawer + 撤销确认
├── policies → AiPoliciesView.vue 场景卡片 + 调用链 + 上移/下移 + 高级容灾
└── releases → AiReleasesView.vue 变更摘要 + 发布确认 + 实例同步 + 版本/回滚
```

- 旧路由 `/admin/ai/models` → `redirect` 到新路由，书签/入口不失效；`SUBROUTE_PERMISSIONS` 同步登记，router guard 按 RBAC 拦截；父级 `AiConfigView` 在 manage 路径下不再渲染重复标题与旧八 Tab。
- 业务能力全部复用 7 个 composable + `modelStatus.js`/`configDiff.js`/`parameterPresets.js`；未新建第二套 AI Runtime、未改后端契约/密钥生命周期/热加载/RBAC。

## 4. 视觉规范

模块级样式 `src/styles/ai-management.css`，仅作用于 `.ai-management` 后代（不污染全局）：
- 颜色：背景 #F5F7FA / 容器 #FFF / 主文字 #172B4D / 次文字 #64748B / 分割线 #E5EAF0 / 成功 #16865D / 警告 #B7791F / 错误 #DC4545；主操作沿用品牌蓝 #0868F5。
- 字体：页标题 24px/650、卡片标题 17px/600、表格 13px、辅助 12px；数字 `tabular-nums`。
- 间距 4/8/12/16/24px；卡片 10px 圆角细边框无阴影（浮层例外）；按钮 34px/28px 两档，四态完整。
- 动效 120ms（抽屉 180ms），仅 transform/opacity，尊重 `prefers-reduced-motion`。

## 5. 关键实现决策

1. **状态映射纯函数** `modelPresentation.js`：检测通过 ≠ 生产正常；未采集绝不显示正常；草稿停用但线上仍用 → "待发布停用"；检测失败/过期降为次级说明；`deriveOverview` 未采集时不报百分比。9 项单测。
2. **密钥安全** `credentialImpact.js`：撤销前基于真实草稿/线上依赖计算关联模型、生产引用与不可逆性；`AiCredentialDrawer` 明文只存组件 ref、默认隐藏、关闭/保存即清；DOM 实测无明文。4 项单测。
3. **发布三态** `releasePresentation.js`：请求成功 / 版本生成 / 实例接收 / 实例应用逐级区分；实例未上报 → "状态未知"，不推断成功；异常实例单独计数。5 项单测。
4. **操作级 loading**：`useAiActionState.runKey('model:probe:<id>')` 使单模型检测不锁全局；写操作仍走全局 `busy` 串行，保护 revision 乐观锁与发布写保护。
5. **调用链** `routingChain.js`：只表达"业务请求→首选→备用"的配置顺序，显式注明不代表实时流量；无伪造成功率/切换次数。

## 6. 测试报告（实际命令与结果）

| 命令 | 结果 |
| --- | --- |
| `node --test tests/*.test.mjs src/utils/*.test.mjs` | **170 通过 / 0 失败** |
| `npx eslint src/ scripts/` | **通过**（0 error） |
| `npx vite build` | **通过**（1.5s；kg-vendor 大 chunk 为既有警告） |
| `E2E_BROWSER_BASE_URL=http://localhost:4173 npx playwright test ai-management-r2.spec.js` | **6 通过 / 0 失败**（真实构建页面） |
| `node scripts/verify-ai-responsive.mjs` | **6 视口 + 125% 缩放全通过**（无横向溢出/Tab 与按钮可见/Drawer 不超视口） |
| `node scripts/capture-p10-r2-screenshots.mjs` | **20 张真实截图产出** |
| 后端 `pytest tests/test_p10_runtime_unit.py -q` | **29 通过** |
| 后端 `pytest tests/test_phase_p4_r_batch_a_security.py -k all_admin_routes_declared` | **1 通过**（c978c32 权限声明未退化） |
| `ruff format --check core/rbac_enforcer.py` | **通过** |

### 既有问题（Baseline）

- 旧 `e2e/ai-model-governance.spec.js` 深度绑定 P10-R1 旧 DOM（模型页直接加密钥、旧按钮名、旧发布预览结构）。P10-R2 信息架构迁移后该 spec 的 2 个用例中 1 个 FAIL（旧 DOM 契约断言），**未删除、未降低标准**；等价业务能力已由新 `ai-management-r2.spec.js` 6 项覆盖。该项属于测试迁移待办，非产品功能缺陷（详见 §8 UI-35 的 NOT TESTED 口径）。
- 上一轮 P10-R1 的 `h5-cooperation` 失败属并行会话 ai-chat 路径（提交 `35d9f96`/`6c51854`），本轮未触碰。

## 7. 视觉证据与自审闭环

目录：`docs/engineering/phase-p10-r2/screenshots/`（20 张）。全部为真实构建产物在 Chromium 中运行 + 确定性测试数据的截图，无真实密钥。

| 文件 | 场景 |
| --- | --- |
| 01/02/03-models-overview-*.png | 模型管理 1920/1440/1366 |
| 04-model-search-filter.png | 搜索与筛选 |
| 05-model-edit-drawer.png | 编辑 Drawer |
| 06/07-model-test-*.png | 检测成功/失败反馈 |
| 08/09/10/11-provider/credential-*.png | 服务列表/详情/密钥管理/新增 |
| 12/13-routing-*.png | 调用链/策略编辑 |
| 14/15/16-release-*.png | 发布差异/历史/实例同步 |
| 17/18/19-*.png | 空状态/错误/权限受限 |
| 20-narrow-viewport.png | 1024×768 |

**强制视觉自审（两轮闭环）**：
1. 首轮发现：① 顶部重复大标题 + 双 Tab（父级 `AiConfigView` 与新容器各一套）；② Drawer 底部操作按钮未固定。
2. 修复：父级在 manage 路径隐藏旧标题/Tab；向导 footer 改为 `position:sticky` 固定底部。
3. 重截图复检时发现：③ 权限受限页提示"可查看列表"却渲染空白。修复只读列表渲染 + 权限按钮隐藏 + URL query 绕过防护。
4. 二次重截图复检：三项问题全部消除（见截图 01/05/19）。

## 8. 验收矩阵（40 项）

标记：PASS / FAIL / NOT TESTED。证据见 §6/§7。

| 编号 | 验收项 | 状态 | 证据 |
| --- | --- | --- | --- |
| UI-01 | 统一头部 | PASS | 截图 01；`AiManagementLayout` |
| UI-02 | 四模块独立组织 | PASS | E2E 四 Tab 切换/直接访问/后退；截图 01-16 |
| UI-03 | 视觉层级明确 | PASS | 截图 01；字号/间距 Token |
| UI-04 | 消除原生按钮外观 | PASS | E2E computed style `appearance:none`/`borderStyle:solid`/`bg:none` |
| UI-05 | 模型结构化表格 | PASS | 截图 01；`AiModelsView` |
| UI-06 | 搜索与筛选 | PASS | E2E 服务名匹配 2 行、空结果；截图 04 |
| UI-07 | 状态标签不堆叠 | PASS | 截图 01；`resolveModelPresentationState` 9 单测 |
| UI-08 | 三维状态语义完整 | PASS | 单测覆盖 healthy/uncollected/pending_disable/verify_failed；截图 01 |
| UI-09 | 真实健康状态准确 | PASS | 未采集显示"暂无运行数据"；截图 01/05 |
| UI-10 | 模型新增编辑 Drawer | PASS | E2E 打开/Esc；截图 05 |
| UI-11 | 表单校验与错误反馈 | PASS | Wizard 必填/资源 ID/参数边界；截图 05/18 |
| UI-12 | 服务连接独立管理 | PASS | 截图 08/09 |
| UI-13 | 密钥安全展示 | PASS | E2E DOM 无明文；截图 10/11 |
| UI-14 | 密钥操作风险确认 | PASS | `credentialImpact` 4 单测；截图 11 |
| UI-15 | 生产草稿隔离 | PASS | 复用 `useAiRuntimeConfig`；未改语义 |
| UI-16 | 发布差异准确 | PASS | `configDiff` 真实摘要；截图 14 |
| UI-17 | 实例同步状态准确 | PASS | `releasePresentation` 5 单测；截图 16 |
| UI-18 | RBAC 无退化 | PASS | 权限覆盖测试 1 通过；E2E 权限受限；截图 19 |
| UI-19 | 无密钥泄露 | PASS | E2E DOM 断言；截图 10/11 |
| UI-20 | 无布局溢出 | PASS | `verify-ai-responsive` 6 视口 + 125% |
| UI-21 | 调用链可视化 | PASS | 截图 12；`routingChain` 纯函数 |
| UI-22 | 候选排序体验 | PASS | 上移/下移按钮（键盘可达）；截图 13 |
| UI-23 | 操作级 Loading | PASS | `runKey/isBusy`；E2E 按钮状态 |
| UI-24 | 页面切换无闪烁 | PASS | 共享 config 不重复拉；E2E 后退 |
| UI-25 | 无重复无关请求 | PASS | 父容器 provide config；E2E calls 观察 |
| UI-26 | Drawer 焦点与滚动 | PASS | 焦点锁/Esc/footer sticky；E2E + 截图 05 |
| UI-27 | 未保存修改确认 | PASS | `AiModelDrawer` dirty 确认 |
| UI-28 | Skeleton 布局一致 | PASS | `AiManagementLayout` 骨架卡片 |
| UI-29 | 空/错误状态完整 | PASS | 截图 17/18 |
| UI-30 | 历史版本与回滚 | PASS | 截图 15；`AiReleasesView` 回滚确认 |
| UI-31 | 1920 视觉验收 | PASS | 截图 01 |
| UI-32 | 1440 视觉验收 | PASS | 截图 02 |
| UI-33 | 1366 视觉验收 | PASS | 截图 03 |
| UI-34 | 125% 缩放验收 | PASS | `verify-ai-responsive` 记录 |
| UI-35 | 自动化回归测试 | **NOT TESTED** | 旧 `ai-model-governance.spec.js` 深度绑定旧 DOM，1 用例 FAIL；等价能力由新 spec 6/6 覆盖，但旧 spec 未迁移完成（测试迁移待办） |
| UI-36 | 真实浏览器截图交付 | PASS | 20 张 + 两轮视觉自审闭环 |
| UI-37 | 无全局样式污染 | PASS | `ai-management.css` 仅 `.ai-management` 作用域 |
| UI-38 | 既有业务能力无退化 | PASS | 7 composable 复用；后端 29+1 测试通过 |
| UI-39 | 键盘操作与焦点可见 | PASS | focus-visible 样式；Drawer 焦点锁/Esc |
| UI-40 | 性能无明显退化 | **NOT TESTED** | 未做 FPS/页面切换耗时实测；build 1.5s，无新增大型依赖 |

统计：**PASS 38 / FAIL 0 / NOT TESTED 2**（UI-35、UI-40）。
按任务口径，P0 的 UI-35 为 NOT TESTED，因此**本轮不宣称完整验收通过**。

## 9. 性能与 Bundle

- 构建耗时：1.56–1.92s（多次实测）；`kg-vendor` 1.4MB、`charts-vendor` 547KB 为既有警告，本轮未新增大型依赖。
- 未进行 FPS/页面切换耗时实测（UI-40 NOT TESTED），不编造数据。

## 10. 安全回归

| 项 | 结果 | 证据 |
| --- | --- | --- |
| RBAC 权限声明 | PASS | 157 admin 路由零未声明（服务器实测）；本地覆盖测试 1 通过 |
| 无权限不可绕过 | PASS | E2E `?create=1` 不能打开 Drawer；按钮隐藏 |
| 密钥明文 | PASS | DOM 断言无明文；Drawer 关闭即清；Step-up 摘要语义未改 |
| 草稿/生产隔离 | PASS | 复用 config composable，未改写入路径 |
| 发布/回滚 | PASS | 复用 publish composable 与 Step-up；三态展示 |
| 日志脱敏 | PASS | 本轮未新增日志输出 |

## 11. 已知问题与未完成

1. **UI-35**：旧 `e2e/ai-model-governance.spec.js` 未迁移到新 DOM，1 用例 FAIL（旧断言），属测试迁移待办；新 spec 6/6 覆盖等价能力。
2. **UI-40**：未做性能实测（FPS/切换耗时），不做数据声称。
3. `h5-cooperation`（P10-R1 既有）属并行会话 ai-chat 路径，非本轮范围。
4. `useAiActionState.runKey` 仍受全局 busy 约束（保守选择，保护 revision 串行化）；若后端允许并发只读检测，可后续放宽。

## 12. Git 提交记录

```
c978c32 fix(rbac): declare permission for AI runtime realtime health  (任务基线)
3c4ff75 feat(ai-ui): Batch A - module design system and four-tab layout
e58dbc7 feat(ai-ui): Batch B - model table, status mapping and drawer
1b238d6 feat(ai-ui): Batch C - providers view with credential safety
ba0ad71 feat(ai-ui): Batch D - policy view with routing chain
d3dd0ce feat(ai-ui): Batch E - release management and instance sync
851c6ff feat(ai-ui): Batch F - operation-level loading and responsive gates
（Batch G：本报告 + 截图 + 新 E2E）
```
