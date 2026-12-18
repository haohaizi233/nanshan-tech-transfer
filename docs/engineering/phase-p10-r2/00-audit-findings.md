# P10-R2 Phase 0：现状审计结论

> 审计基线：`c978c32427220cc0a12a6e01e0dfa63c46d69161`（与任务参考提交一致）。
> 工作区仅有他人 12-17 的 7 张 phase-p9 截图 WIP，未触碰。
> 证据：`docs/engineering/phase-p10-r2/audit/computed-style.json` + `before-models-1920.png`（真实构建页面 + 测试数据 mock，Chromium 1920×1080）。

## 1. 真实页面根因（Computed Style 实证，非截图猜测）

| 现象 | 证据 | 根因 | 影响范围 |
| --- | --- | --- | --- |
| 按钮陈旧原生质感 | `primary-btn` 计算样式 `border: 2px outset rgb(24,120,253)`、`appearance: auto`、渐变背景、`box-shadow: 0 5px 12px`、`font-size: 16px`、高 27px | `admin-theme.css:88-105` 只改了颜色/圆角/阴影，**未重置 `appearance` 与 `border-style`**，浏览器原生 `button` 外观残留 | AI 管理全部按钮（16 个） |
| 状态标签泛滥 | 单页 15 个 `.status-chip`，模型卡片每张 3 个维度标签 + 生产注记 | `AiModelStatusBadges` 三维度等权展示 + 卡片头重复徽标 | 模型管理、服务连接 |
| 横向拉伸卡片 | 3 张 `ai-model-card` 用 `grid auto-fit minmax(280px,1fr)` 铺满 1920 宽度 | `AiModelGovernance.vue:357-363` 卡片布局 | 模型列表，随模型数量增长失控 |
| 信息架构混杂 | 单页 h2 = `模型管理`、`服务连接`，服务面板纵向堆在模型卡片下 | `AiModelGovernance.vue` 同时挂载模型/服务面板；路由仅 `models`/`service-policy` 两个 mode 复用同一组件 | 全局 |
| 服务区稀疏 | 服务连接区横跨整页，每行仅 2-3 个字段 | `AiProviderPanel.vue` 纵向列表布局 | 服务与密钥 |
| 顶部状态栏拥挤 | 生产版本 2 / 修订 3 / 待变更 3 项挤在左上 | `AiModelGovernance.vue:219-236` flex 状态条 | 全部两个 mode |
| 搜索缺服务名 | `shownModels` 只匹配 name/upstream_id/provider_id | `AiModelGovernance.vue:52-56` | 搜索体验 |
| Busy 全局锁 | 所有操作 `:disabled="actions.busy.value"` | `useAiActionState` 单一 busy ref | 操作并发体验 |
| 无运行概览 | 页面无真实指标 | 未消费 `health.rowFor`/`config.activeVersion` 做概览 | 管理员决策 |

## 2. 可复用的业务能力（禁止重写）

- 7 个 composable 全部可复用：`useAiRuntimeConfig`（revision 乐观锁）、`useAiModelRegistry`（三维状态/发现/检测）、`useAiCredentials`（明文只入保存体）、`useAiRouting`（4 候选上限）、`useAiRuntimePublish`（发布/回滚/实例）、`useAiRuntimeHealth`（实时/未采集）、`useAiActionState`（busy/message/error）。
- `utils/ai-runtime/modelStatus.js` 三维状态推导已完备，表现层只需新增 `resolveModelPresentationState()` 做映射，不改后端语义。
- `configDiff.js` 业务化 Diff（无密钥泄露）可直接驱动发布预览。
- `AiModelWizard.vue` 的四步业务逻辑（自动 ID、多密钥顺序、参数预设、检测）完整，需保留逻辑、重做容器为 Drawer。
- API mock 与 E2E：复用 `e2e/ai-model-governance.spec.js` 的 `setup()` 与 `scripts/audit-ai-ui.mjs` 的 state fixture。

## 3. 整改方案（Batch A-G）

- **A 基础视觉治理**：新增模块级 `ai-management.css`（作用域 `.ai-management`，不污染全局）：重置按钮 `appearance:none/border:1px solid`、统一 34px 高度/13px 字号/四态；卡片 10px 圆角无阴影；状态改「主状态+次级说明」。统一头部 + 四 Tab（路由驱动）。
- **B 模型管理**：`AiModelsView.vue` 表格替代卡片；工具栏搜索（补服务名）+ 服务来源/运行状态筛选；运行概览四指标（真实派生）；`resolveModelPresentationState()` 纯函数 + 单测；编辑改 Drawer（复用 Wizard 逻辑）。
- **C 服务与密钥**：`AiProvidersView.vue` 服务表格 + 详情 Drawer + 密钥紧凑表格；密钥只显示尾号；风险确认展示关联模型与生产引用。
- **D 业务策略**：`AiPoliciesView.vue` 场景列表 + 调用链可视化 + 候选排序（上移下移）+ 普通/高级参数。
- **E 发布管理**：`AiReleasesView.vue` 版本状态 + Diff 摘要 + 发布确认（真实 diff）+ 版本表格 + 回滚 + 实例同步三态。
- **F 体验性能**：操作级 loading（按 id key）、Skeleton、空/错误/权限态、Tab 切换不重复请求、请求取消、响应式 6 分辨率 + 125% 缩放、动效与 reduced-motion。
- **G 真实浏览器验收**：全量测试 + 20 张真实截图 + 视觉自审闭环 + 交付报告 + 逐项提交。

## 4. 约束

- 不覆盖他人 7 张截图 WIP；提交时只 add 本轮文件。
- 不改后端契约/RBAC/热加载/密钥语义；c978c32 的权限修复是基线，不回退。
- 截图必须真实运行页面 + 测试数据 mock，不含真实密钥。
- 任何 NOT TESTED/FAIL 如实标注，不以单测代替浏览器验证。
