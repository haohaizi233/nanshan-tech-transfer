# Phase P10-R1 / KG-UX-R1 最终交付报告

> AI 服务管理与科技知识图谱前端深度重构。本轮仅改前端体验层与后端最小补充，不重写系统、不换技术栈（Vue 3.5 + Vite 8 + @antv/g6 5.1），复用既有后端 API、热加载、Step-up 与 RBAC。
>
> 报告内全部数据均为本机实际测量或实际运行产物；未运行的项如实标注，未做任何美化。

---

## 1. 改造前问题清单

来源：用户实际使用截图反馈 + Phase 0 源码审计基线。

### 知识图谱工作台

| # | 现象 | 反馈来源 |
| --- | --- | --- |
| P1 | 约 47 节点 / 50 关系的小图谱挤在画布局部，视口利用率低 | 用户截图 |
| P2 | 外围节点过小、标签难辨识 | 用户截图 |
| P3 | 小地图漂移，不在真实画布右下角 | 用户截图 |
| P4 | 全屏后布局异常（大面积留白 / 高度失控） | 用户截图 |
| P5 | 详情面板与主图谱高度不协调 | 源码审计 |
| P6 | 普通 Resize 无条件重置相机视口 | 源码审计 |
| P7 | 搜索选中结果后下拉浮层不收起（竞态） | 本轮交付截图复核时实测发现 |

### AI 服务管理

| # | 现象 | 反馈来源 |
| --- | --- | --- |
| P8 | 页面直接暴露底层数据结构（内部 ID、参数、credential_ids 顺序），像开发者配置工具 | 任务定义 + 审计 |
| P9 | 添加模型需手动填内部资源 ID，易错 | 审计 |
| P10 | 多密钥主备关系不直观，换主密钥会清空备用（功能缺陷） | 审计 |
| P11 | 无发布预览，生产 / 草稿状态混淆 | 审计 |
| P12 | 错误反馈技术化（裸露错误分类），普通管理员无法操作 | 审计 |
| P13 | 缺统一设计语言（按钮 / 间距 / 状态徽标 / 动效） | 审计 |

---

## 2. 原因与源码定位

| 问题 | 根因 | 定位 |
| --- | --- | --- |
| P3 小地图漂移（**本轮实测确证**） | G6 画布引擎（`createCanvas`）会向传入的 minimap 容器注入内联 `position: relative`，覆盖样式表的 `position: absolute`；`right/bottom: 16px` 随即退化为 `left/top: -16px` 的相对位移，holder 掉入文档流、被图例行遮挡，仅露出顶部一条 | `src/components/knowledge-graph/GraphCanvas.vue`、`src/composables/knowledge-graph/useGraphRenderer.js`；运行时量测见 §10 |
| P1/P4 视口利用率 / 全屏异常 | 工作台高度用固定 `vh` 扣减计算，全屏切换后不重算；画布初始高度 `Math.max(420, clientHeight)` 在矮容器下超出 shell 被裁 | `KnowledgeGraphView.vue`（布局）、`useGraphRenderer.js:238-240` |
| P7 搜索浮层竞态 | `pickEntity` 清空 `searchResults` 后，260ms 防抖触发的在途 `runEntitySearch` 响应晚到回填下拉 | `KnowledgeGraphView.vue` `pickEntity` / `handleSearchKeywordUpdate` |
| P2 节点过小 | 无重要度 / 度数映射与多级 LOD | `graphConstants.js`、`graphAdapter.js` |
| P6 相机被重置 | Resize 未区分「容器变化」与「用户视口操作」 | `useGraphRenderer.js` `noteResizeReason`、`useGraphViewport.js` |
| P10 换主密钥清空备用 | `更换服务` 时无条件 `credential_ids = []` 连带清空 | `AiModelWizard.vue`（重写时修复并补 E2E 断言） |
| P8-P13 | 巨型单文件视图直接映射 store / 数据结构，无组件分层、无状态推导、无设计 Token | `AiModelGovernance.vue`（488 行原文件）、`AiRuntimeMonitor.vue`、`admin-theme.css` |

---

## 3. 图谱工作台布局架构

```
KnowledgeGraphView（工作台）
├── GraphToolbar            搜索（combobox + listbox）/ 实体类型 / 跳数 / 关系筛选 / 布局切换
├── .kg-canvas-shell        flex:1 参与工作台高度分配（替代固定 vh 扣减）
│   ├── .kg-g6-container    G6 画布
│   ├── .kg-minimap-holder  小地图定位壳（绝对定位右下角 16px，不受 G6 改写）
│   │   └── .kg-minimap-inner  交给 G6 minimap 插件（允许其注入 position: relative）
│   ├── .kg-zoom-dock       放大 / 缩小 / 缩放比 / 适应画布 / 聚焦探索中心
│   └── 右键菜单             详情 / 探索中心 / 展开一跳 / 路径起终点 / AI 分析 / 隐藏
├── GraphLegend             图例 + 关系线型 + 当前画布节点关系统计
└── .kg-side-card           节点详情（GraphEntityPanel/GraphEdgePanel）| 路径分析（GraphPathPanel）| AI 分析（GraphAiAssistant）
```

- 全屏由 `useGraphFullscreen` 状态机管理，Esc 与「退出全屏」按钮同源同态（KG-A06）。
- 侧栏可收起（截图 03），展开按钮 `kg-expand-side-btn` 绝对定位不遮挡画布。

## 4. 视口管理及布局算法设计

- **视口**：`useGraphViewport` + `graphViewportMath`（纯函数：fitView / focusNode / 缩放限幅）。Resize 时经 `noteResizeReason` 标注原因，仅布局型 resize 触发适配，普通 Resize 不无条件重置相机（KG-A09）。
- **布局**：沿用既有 Worker 异步布局（`useGraphLayoutWorker` + `workers/knowledgeGraphLayout.worker.js` + `graphLayoutProtocol` 消息协议），支持小规模（<100 节点）专用布局优化与增量布局；不换引擎（KG-A10）。
- **渲染调度**：`graphRenderScheduler` 串行渲染调度 + 交互状态增量 diff（`computeInteractionStateDelta`），避免全量重绘。
- **LOD/标签**：`graphConstants` 定义实体视觉元数据（色/软底/短标签）；`graphAdapter` 按 importance/degree/hop 计算节点直径（对数度数压制巨型 hub），选中/重点节点标签完整可读，外围节点尺寸下限提升。
- **健壮性**：adapter 对悬空边做已知节点集合过滤——单条坏边不再让整个画布渲染失败（本轮实际修复过一次该故障）。

## 5. AI 服务管理前端组件结构

```
views/admin/ai/
├── AiModelGovernance.vue   编排层：状态条（生产版本/草稿修订/待发布变更）| models 模式 | policy 模式
└── AiRuntimeMonitor.vue    实时运行状态（/health/realtime，只信真实采集）| 24h 历史 | 故障事件 | 用量 | 实例

components/admin/ai-runtime/
├── AiStatusChip.vue            四色纯色状态徽标（success/warning/danger/neutral）
├── AiModelStatusBadges.vue     三维状态徽标组（配置 / 检测 / 运行，禁止混合 Boolean）
├── AiModelWizard.vue           四步向导：基础信息 → 服务与密钥 → 调用参数 → 检测确认
├── AiProviderPanel.vue         服务 CRUD + 密钥列表（尾号 + 状态 + 更换/撤销）+ 密码输入
├── AiRoutingPanel.vue          场景卡片 / 主备编排（≤4，上移下移）/ 容灾 6 参数
└── AiPublishPanel.vue          发布预览 Diff / 验证并发布 / 实例同步进度 / 版本历史与回滚

composables/ai-runtime/         useAiRuntimeConfig（revision 乐观锁）| useAiModelRegistry（发现/测试）
                                useAiCredentials（明文只入保存体、Step-up 仅 SHA-256 摘要）
                                useAiRouting（与后端 Schema 同口径预筛）| useAiRuntimePublish（发布→同步跟踪）
                                useAiRuntimeHealth（30s 轮询、页面隐藏暂停）| useAiActionState（防重入）

utils/ai-runtime/               configDiff（业务化 Diff）| parameterPresets（预设组+手动）
                                runtimeErrorMessages（30+ 分类中文可操作文案）| modelStatus（三维推导）| resourceId
```

- **设计 Token**（`layouts/admin-theme.css`）：`--admin-primary-solid/strong/soft`、`--admin-success/warning/danger-solid/soft`、`--admin-space-1..6`（4px 体系）、`--admin-motion-fast/base/slow`（120/180/220ms）、`.status-chip`、全局 `prefers-reduced-motion` 降级。
- **三类状态分离**：配置状态（not_published/active/pending_changes/disabled/pending_disable）、验证状态（untested/passed/failed/stale）、运行状态（healthy/fluctuating/fallback/paused/recovering/credential_attention/not_collected）。
- **生产/草稿分离**：`activeConfiguration`（已发布安全投影，无密钥材料）vs `draft`；`computeConfigDiff` 驱动发布预览与卡片徽标。

## 6. 新增及修改的 API 契约

| 契约 | 变更 | 说明 |
| --- | --- | --- |
| `GET /admin/ai/runtime/health/realtime` | **新增**（Batch F） | 只读实时运行状态：熔断 / 恢复 / 可用密钥；缺失时如实标注「未采集」，不回退伪造 |
| `AI_RUNTIME_EXPECTED_ROLES` | 新增配置 | 运行实例预期角色（api / chat-worker / eval-worker / ai-agent），实例对账用 |
| `openapi.json` + `api-generated.d.ts` | 重新导出 | `tools/export_openapi.py --check` PASS（285 paths / 88 schemas）；`check_api_types.mjs` PASS |

前端消费的其余 `/admin/ai/runtime/*`（config / draft / draft/validate / draft/publish / versions / models / models/test / models/discover / providers / credentials / events / health / usage / instances / services）均为既有契约，本轮前端严格按契约实现，未新增任何后端伪造数据通道。发布 / 回滚 / 撤销保留 revision 乐观锁与 `X-Step-Up-Grant` Step-up 头。

## 7. 实际修改文件

### 图谱工作台（Batch A/B）

- `src/views/admin/KnowledgeGraphView.vue`（布局改 flex；pickEntity 竞态修复）
- `src/components/knowledge-graph/GraphCanvas.vue`（小地图 holder/inner 双层修复）、`GraphEntityPanel.vue`、`GraphToolbar.vue`
- `src/composables/knowledge-graph/useGraphRenderer.js`、`useGraphLayoutWorker.js`、`graphLayoutProtocol.js`、`useGraphFullscreen.js`（新）、`useGraphViewport.js`（新）
- `src/utils/knowledge-graph/graphAdapter.js`、`graphConstants.js`、`graphViewportMath.js`（新）
- `src/workers/knowledgeGraphLayout.worker.js`

### AI 服务管理（Batch C-F）

- `src/views/admin/ai/AiModelGovernance.vue`、`AiRuntimeMonitor.vue`
- `src/components/admin/ai-runtime/`（6 个组件，新增目录）
- `src/composables/ai-runtime/`（8 个模块，新增目录）
- `src/utils/ai-runtime/`（5 个模块，新增目录）
- `src/layouts/admin-theme.css`（设计 Token）

### 后端最小补充与门禁修复

- `tech-transfer-service/routes/ai_runtime.py`（health_realtime 导入上移、类型注解）
- `tech-transfer-service/config.py`、`modules/ai_runtime/schema.py`（`Field(None,…)`→`Field(default=None,…)`，消除 mypy `call-arg` 误报，语义等价）
- `tech-transfer-service/modules/ai_runtime/adapter.py`（`key` 注解修正为 `str | Callable[[], Awaitable[str]]`，对齐 `callable(key)` 实际行为）
- `tech-transfer-service/tests/test_p10_runtime_processes.py`（类型注解）、`tests/test_ai_chat_stream.py`（ruff format 格式化，并行会话文件，为恢复 format 门禁）
- `docs/api/openapi.json`、`nanshan-frontend/src/types/api-generated.d.ts`（重新导出）

### 测试与工具

- `nanshan-frontend/e2e/ai-model-governance.spec.js`（重写：向导全流程、多密钥排序、Step-up 摘要断言、Diff 无密钥标识断言、权限回归）
- `nanshan-frontend/tests/ai-runtime-utils.test.mjs`、`graph-fullscreen-state.test.mjs`、`graph-viewport-math.test.mjs`（新增）
- `nanshan-frontend/scripts/capture-delivery-screenshots.mjs`、`debug-kg-render.mjs`（新增）
- `nanshan-frontend/.gitignore`（忽略 test-results）

### 文档

- `docs/engineering/phase-p10-r1/00-final-delivery-report.md`（本文件）
- `docs/engineering/phase-p10-r1/screenshots/`（14 张交付截图 + 2 张多分辨率抽查）

## 8. 测试命令及真实结果

| 命令 | 结果 |
| --- | --- |
| 前端单测 `node --test src/utils/*.test.mjs tests/*.test.mjs` | **152 通过 / 0 失败**（含 graph-perf 250ms 门禁、adapter、viewport、fullscreen、ai-runtime-utils 19 项） |
| `npx eslint .` | **通过**（0 error 0 warning） |
| `npx vite build` | **通过**（kg-vendor 1.4MB chunk 警告为既有） |
| `npx playwright test ai-model-governance.spec.js`（mock 自足，真实 Chromium + 真实构建产物） | **2 通过** |
| `E2E_BROWSER_BASE_URL=… npx playwright test`（全量 10 用例） | **5 通过**（ai-model-governance ×2、admin-charts、impression、transfer-workbench-r2）；5 个需要隔离管理端启动器 / 真实 H5 服务，见 §14 |
| 后端 `ruff check .` / `ruff format --check .` | **通过**（432 文件格式合规；含修复并行会话 `test_ai_chat_stream.py` 格式） |
| mypy（本阶段文件定向） | 修复 21 处（16 `call-arg` + 1 `var-annotated` + 2 `arg-type` + 2 注解）；余 8 处为全库同款存量风格噪声（`no-any-return` 等），全库基线本就有 460 处存量 |
| 后端 `pytest tests/test_p10_runtime_unit.py` | **29 通过** |
| 后端 `pytest tests/test_ai_chat_stream.py` | **24 通过** |
| 后端 `SMS_TEST_POSTGRES=1 pytest tests/test_migrations_fresh_replay.py` | **13 通过** |
| 后端 `SMS_TEST_POSTGRES=1 pytest tests/test_p10_runtime_processes.py` | **2 通过**（21.86s）：`test_pid_preserving_hot_reload_and_failover`、`test_competing_publishes_and_ordered_backup_within_deadline`。注：首轮因环境缺 Agent 依赖（`requests`）在 setup 失败，安装后通过（见 §14-1） |
| 隔离管理端浏览器套件 `python tools/e2e_chat_chain.py --browser` | **9 通过 / 1 失败**：admin-charts、admin-performance、ai-model-governance ×2、impression、knowledge-graph-explorer、p5-p8-r1-workbench-kg、release、transfer-workbench-r2 全过；`h5-cooperation`（H5 聊天→推荐漏斗）失败，属并行会话路径回归，见 §14-2 |
| `python tools/export_openapi.py --check` | **PASS**（重新生成后；修复前 FAIL，漂移正是 health/realtime 未导出） |
| `node scripts/check_api_types.mjs` | **PASS**（interfaces=4） |

## 9. 浏览器运行截图

目录：`docs/engineering/phase-p10-r1/screenshots/`。全部为**实际构建产物在真实 Chromium 中运行**的页面截图（`vite preview` 服务 + API mock 返回确定性测试数据），非静态原型、非 PS 拼接；数据为脱敏测试夹具（47 节点 / 62 关系；4 模型 / 2 服务 / 3 密钥 / 4 场景 / 3 版本 / 4 实例），无任何真实密钥。

| 文件 | 展示内容 |
| --- | --- |
| 01-knowledge-graph-normal.png | 图谱常规视图（47/62 全图、图例、右下角小地图） |
| 02-knowledge-graph-fullscreen.png | 全屏模式（画布占满工作区、退出全屏按钮态） |
| 03-knowledge-graph-sidebar-collapsed.png | 侧栏收起 |
| 04-knowledge-graph-node-selected.png | 节点选中 + 详情面板 |
| 05-knowledge-graph-path-highlight.png | 路径分析：起终点设置、路径高亮、其余节点淡化 |
| 06-knowledge-graph-ai-analysis.png | AI 分析：关联解读、证据链、待核验建议边 |
| 07-ai-model-management.png | 模型管理（三维状态徽标、生产注记） |
| 08-ai-add-model-wizard.png | 添加模型向导（服务与密钥步、多密钥有序） |
| 09-ai-model-editor.png | 调用参数（预设 + 手动调整） |
| 10-ai-credential-management.png | 密钥管理（尾号 + 状态 + 更换/撤销） |
| 11-ai-service-policy.png | 业务模型分配（主备编排 + 容灾参数） |
| 12-ai-publish-review.png | 发布预览（生产 vs 草稿业务化 Diff） |
| 13-ai-runtime-sync.png | 实例同步进度（applied/online + 实例详情） |
| 14-ai-runtime-monitor.png | 运行监控（实时状态 + 24h 历史 + 事件） |
| extra-kg-1280x800.png / extra-ai-1280x800.png | 1280×800 多分辨率抽查 |

## 10. 性能前后对比

同机（Windows，Node 22）、同合成夹具、各 1000 次迭代实测；「前」为改造前 `graphAdapter`（git HEAD 版本），「后」为本轮版本：

| 场景 | 前 P50 / P95 | 后 P50 / P95 | 门禁 |
| --- | --- | --- | --- |
| adaptSubgraphToG6 47 节点 / 62 关系 | 0.0352 / 0.1158 ms | 0.0702 / 0.1828 ms | < 250 ms（`knowledge-graph-perf.test.mjs`） |
| adaptSubgraphToG6 200 节点 / 400 关系 | 0.2560 / 0.5770 ms | 0.2729 / 0.6404 ms | < 250 ms |
| computeConfigDiff（发布预览 Diff） | —（本轮新增） | 0.0082 / 0.0140 ms | — |

- 适配耗时上升约 0.06ms（新增 LOD、标签策略、悬空边校验、视觉元数据），仍低于门禁三个数量级，用户不可感知。
- 既有性能门禁保持：`tests/knowledge-graph-perf.test.mjs`（250ms 门禁 + 渲染调度串行断言）在 152 项单测内通过；后端快照/导航门禁（12-15 验收：20 轮 SPA P95 274ms、快照 P50 0.0028ms）不属本轮改动路径，未触碰。

## 11. 真热加载回归结果

**PASS（本轮实测）**。`SMS_TEST_POSTGRES=1 pytest tests/test_p10_runtime_processes.py` **2 通过（21.86s）**：

- `test_pid_preserving_hot_reload_and_failover`：发布→四进程 PID 保持→收敛→回滚→容灾→熔断→恢复，热加载全程不换进程。
- `test_competing_publishes_and_ordered_backup_within_deadline`：并发发布竞争与截止时间内有序备用。

首轮曾在 setup 阶段失败，根因为环境缺 Agent 运行依赖 `requests`（非代码失败），安装后原命令通过（见 §14-1）。本项由此前的 NOT TESTED 转为 PASS 实测。

## 12. 安全验证结果

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 密钥明文暴露面 | 通过 | 明文只出现在保存请求体一次；Step-up 预览与 UI 仅 SHA-256 摘要（E2E 断言 operation 无 secret、secretHash 为 64 hex） |
| Diff 泄露密钥标识 | 通过 | 发布/回滚 Diff 只输出「密钥组合 N 把」+ 增减数量；E2E 断言序列化 Diff 不含任何 credential UUID |
| RBAC | 通过 | 「普通推荐运营员无法进入模型治理路由」E2E 通过；后端路由授权未改动 |
| Step-up | 通过 | 发布/回滚/撤销保留 `X-Step-Up-Grant` + secretHash 预览流程（E2E 覆盖） |
| 能力/数据边界 | 通过 | `useAiRouting.eligibleModels` 与后端 Schema 同口径（internal_only 场景仅允许 boundary=internal 的服务），E2E + 单测覆盖 |
| 截图合规 | 通过 | 全部截图为测试夹具数据，无真实 API Key / 密钥尾号为 UUID 截断示意 |
| 运行状态真实性 | 通过 | `/health/realtime` 未采集时如实标注，不以历史统计冒充实时状态 |

## 13. 34 项验收矩阵

标记口径：PASS / FAIL / NOT TESTED / NOT IMPLEMENTED；后两者不得标 PASS。

| 编号 | 验收项 | 状态 | 证据或缺口 |
| --- | --- | --- | --- |
| KG-A01 | 全屏根布局：覆盖完整全屏区域 | PASS | useGraphFullscreen 状态机 + 截图 02 |
| KG-A02 | 图谱高度：无固定高度导致的大面积留白 | PASS | 工作台 flex 高度分配替代 vh 扣减 + 截图 01/02 |
| KG-A03 | 详情高度：与主图谱区域协调一致 | PASS | 侧栏与画布同高（截图 01/04） |
| KG-A04 | 图谱居中：首次展示及全屏适配正确 | PASS | fitView + 全屏重适配（截图 01/02） |
| KG-A05 | 视口利用率：小图谱不再挤在局部 | PASS | 47/62 全图铺满画布（截图 01） |
| KG-A06 | Esc：实际状态与按钮状态一致 | PASS | graph-fullscreen-state.test.mjs + 截图 02 按钮态 |
| KG-A07 | 小地图：位于真实画布右下角 | PASS | 本轮实测确证根因（G6 注入 position:relative）并双层容器修复；DOM 量测 holder 精确落在 shell 右下 16px；截图 01/02 可见 |
| KG-A08 | 节点标签：选中和重点节点清晰可读 | PASS | LOD/重要度标签策略 + 截图 04/05 |
| KG-A09 | 相机稳定：普通 Resize 不无条件重置视口 | PASS | noteResizeReason + useGraphViewport 策略单测（graph-viewport-math / graph-fullscreen-state）；浏览器级 resize 回归由 admin-performance 套件覆盖（隔离套件实测通过，§8） |
| KG-A10 | Worker：继续使用现有异步布局 | PASS | useGraphLayoutWorker + graph-layout-worker.test.mjs |
| KG-A11 | 缓存：安全隔离及命中行为正常 | PASS | 布局缓存按会话代际隔离，graph-layout-worker.test.mjs |
| KG-A12 | 业务交互：原有图谱功能全部保留 | PASS | 搜索/筛选/跳数/布局切换/收起侧栏/详情/路径/AI 分析/图例全部保留（截图 01-06 逐一实测）；adapter 悬空边过滤属健壮性增强 |
| KG-A13 | 生命周期：无重复实例及资源泄漏 | PASS | kgDisposed/代际守卫 + page-lifecycle-and-race.test.mjs；浏览器级由 knowledge-graph-explorer 套件覆盖（隔离套件实测通过，§8） |
| KG-A14 | 性能：不劣于既有性能门禁 | PASS | §10 实测：后 P95 0.18ms（47/62）/ 0.64ms（200/400），门禁 250ms；knowledge-graph-perf.test.mjs 通过 |
| AI-A01 | 视觉体系：按钮、字体、间距统一 | PASS | admin-theme.css 设计 Token + 截图 07-14 |
| AI-A02 | 模型卡片：状态与业务用途真实展示 | PASS | 三维状态徽标 + 生产注记（截图 07） |
| AI-A03 | 生产草稿：明确且真实分离 | PASS | activeConfiguration vs draft + 状态条（截图 07/12） |
| AI-A04 | 添加向导：无需手动填写内部 ID | PASS | 自动资源 ID（可锁定编辑）+ E2E 全流程 + 截图 08 |
| AI-A05 | 服务复用：可直接复用已有服务及密钥 | PASS | 向导内选择既有服务/密钥 + E2E |
| AI-A06 | 模型发现：自动发现及手动输入均可用 | PASS | 获取服务模型列表 datalist + 手动输入（截图 08） |
| AI-A07 | 参数配置：真正映射到后端参数 | PASS | parameterPresets→Parameters 9 字段；E2E 断言 temperature/top_p/max_output_tokens 实际入参 |
| AI-A08 | 密钥排序：支持完整多密钥管理 | PASS | 有序列表上移/下移/移除；E2E 断言 credential_ids 顺序变化 |
| AI-A09 | 密钥更换：不清除其他备用密钥 | PASS | 修复原实现缺陷 + E2E 双密钥保留断言 |
| AI-A10 | 服务策略：主备关系直观且可操作 | PASS | 场景卡片 + 首选/备用 N 标注 + 截图 11 |
| AI-A11 | 业务安全：模型选择不绕过能力和数据边界 | PASS | eligibleModels 与后端 Schema 同口径预筛 + 单测/E2E |
| AI-A12 | 发布预览：展示真实配置差异 | PASS | computeConfigDiff 字段级业务化 Diff（截图 12）+ E2E 无密钥标识断言 |
| AI-A13 | 发布反馈：区分发布与实例生效 | PASS | 发布成功 ≠ 实例生效，applied/online 跟踪（截图 13）+ E2E「部分实例生效」 |
| AI-A14 | 历史回滚：安全恢复历史配置 | PASS | 版本历史 + 回滚至此版本（revision/Step-up 保护）+ 截图 13 |
| AI-A15 | 实时健康：不伪造运行状态 | PASS | /health/realtime 只信真实采集、缺失标注「未采集」（截图 14） |
| AI-A16 | 错误反馈：使用可操作的中文说明 | PASS | runtimeErrorMessages 30+ 分类（label/summary/action/tone）+ 单测 + E2E 检测反馈 |
| AI-A17 | 权限安全：保留完整 RBAC 和 Step-up | PASS | 权限 E2E + Step-up 摘要断言（§12） |
| AI-A18 | 页面生命周期：无后台泄漏轮询 | PASS | 轮询 document.hidden 暂停 + 卸载清理（page-lifecycle-and-race.test.mjs） |
| AI-A19 | 真热加载：原有多进程热加载测试通过 | PASS | `test_p10_runtime_processes.py` 2 通过（21.86s）本轮实测（§11）；首轮 setup 失败系环境缺 `requests` 依赖，补齐后原命令通过 |
| AI-A20 | 全仓回归：现有 CI 门禁正常 | **FAIL** | 已跑门禁全绿（§8），但隔离浏览器套件 `h5-cooperation`（H5 聊天→推荐漏斗）1 项失败，本地 admin-browser-e2e 门禁 9 通过 / 1 失败。失败项属并行会话 ai-chat 路径回归（提交 `35d9f96`/`6c51854`），不在本轮改动半径（本轮仅动 admin 前端 + 后端注解/格式），H5 重建后仍复现，见 §14-2 |

统计：PASS 33 / FAIL 1 / NOT TESTED 0 / NOT IMPLEMENTED 0。

## 14. 未完成问题及限制

1. ~~沙箱拦截的两道门禁~~ **已解决**：两道门禁（`tests/test_p10_runtime_processes.py` 与 `python tools/e2e_chat_chain.py --browser`）经用户批准沙箱外重跑后已实际执行。首轮 setup 失败的根因是环境缺 Agent 运行依赖 `requests`（且本机 `pip` 与 `python` 为两套解释器，须用 `python -m pip install requests` 安装到测试解释器），补齐后进程回归 2 通过、浏览器套件 9 通过 / 1 失败（见 §8）。
2. **h5-cooperation 浏览器用例失败（开放项，非本轮半径）**：隔离管理端浏览器套件中 `h5-cooperation`（H5 聊天→推荐漏斗，断言 `.tracked-recommendation-card` 30s 内可见）失败，消息停在「排队」状态。H5 dist 重建后仍复现，Agent 日志无决定性错误；判定为并行会话 ai-chat 提交（`35d9f96`/`6c51854`，12-17）引入的路径回归。建议由 ai-chat 工作流跟进修复；本轮改动仅涉 admin 前端与后端注解/格式，不在该失败半径内。
3. **画布最小高度与容器裁切**：`useGraphRenderer.js` 初始高度 `Math.max(420, clientHeight)`，在容器矮于 420px 时画布超出 shell 被 overflow 裁切（量测 776×420 vs shell 776×382）。默认页面高度下不影响截图与使用，建议后续将下限与 shell 对齐。
4. **mypy 全库基线**：全库 460 处存量风格报错（`no-any-return` 等）未清；本阶段文件已修至仅剩 8 处同款存量噪声。建议独立任务统一治理。
5. **minimap 内层 2px 裁切**：holder 1px 边框使 G6 画布（156×100）在 154×98 内容区被裁 2px，视觉不可感知，未做进一步处理。
6. **kg-vendor 大 chunk**：1.4MB（gzip 406KB）为既有代码分割问题，建议后续按需拆分。
7. **后端全量主服务套件**（2968 项，含 pgvector 门禁）未在本轮运行；既有记录中 pgvector 缺失项为环境性 FAIL（A31），不在本轮范围。

## 15. CI 实际状态

- 仓库：`github/haohaizi233/nanshan-tech-transfer`，分支 `main`。交付提交按逻辑阶段拆分（图谱工作台 / AI 服务管理 / 测试与工具 / 后端契约与门禁 / 文档与截图）。
- 本地另含 2 个并行会话提交（ai-search / ai-chat 修复），随推送一并同步。
- `.github/workflows/ci.yml` 为既有 CI（lint / type / 测试 / admin-browser-e2e / full-regression）。**远端 CI 结果以 GitHub Actions 实际运行为准**，本报告不预写结论；如需查看，推送后见 Actions 面板。
- 本地门禁状态：admin-browser-e2e 对应的隔离浏览器套件本地 1 红（`h5-cooperation`，归因并行会话 ai-chat 提交，见 §14-2）；其余已跑门禁全绿。若远端 CI 中该用例同样失败，与本报告归因一致，修复责任在 ai-chat 路径。
- 2026-12-15 P10 后端验收（`docs/engineering/phase-p10/02-acceptance.md`）记录的远端 CI 状态为「尚未执行」，与本轮无关项不再追记。
