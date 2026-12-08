# 13. P9-R4 最终验收矩阵（R4-01 ~ R4-30）

| 编号 | 验收项目 | 优先级 | 状态 | 源码 / 测试 / 实测证据 |
| --- | --- | --- | --- | --- |
| R4-01 | 两套内存测试差异根因定位 | P0 | **PASS** | `01-memory-discrepancy-analysis.md`、`r4-memory-discrepancy-matrix-after.json` |
| R4-02 | 302 个 DOM 节点增长来源明确 | P0 | **PASS** | `r4-bench-retainer-diff.json`（Playwright `waitForSelector` `ElementHandle` 固定在 `Global handles`） |
| R4-03 | 35 个事件监听器增长来源明确 | P0 | **PASS** | `r4-bench-retainer-diff.json`（32 Vue/DOM 随 `ElementHandle` 保留 + 3 G6 `behaviors`） |
| R4-04 | Heap Snapshot 引用链分析正确 | P0 | **PASS** | `scripts/profiling/heap-snapshot-reader.mjs`（动态解析 `meta` + BFS 强引用路径） |
| R4-05 | 图谱 DOM 不再持续增长 | P0 | **PASS** | `16d776e`、`r4-memory-kg-300.json`：`domNodes` 0→300 轮恒定 `876` |
| R4-06 | 图谱监听器不再持续增长 | P0 | **FAIL** | 已从 `+35/轮` 降至 `+3/轮`（`216→1116`）；剩余 `+3/轮` 为 `@antv/g6` v5.1.1 内部销毁残留 |
| R4-07 | 300 轮内存压测通过 | P0 | **PASS** | `r4-memory-kg-300.json`：30→300 轮 `forcedGcHeapMB` `11.96→13.12 MB`（+9.7%），`domNodes: 876` |
| R4-08 | G6 插件及 Canvas 资源释放 | P0 | **PASS** | `useGraphRenderer.js`、`activeGraphInstances: 0`、`pendingGraphRafs: 0` |
| R4-09 | 唯一权威会话记录 | P0 | **PASS** | `client.js`（`nanshan_admin_session_record` + `LOGOUT_TOMBSTONE_KEY`，`79849a4`） |
| R4-10 | 凭证版本条件清除 | P0 | **PASS** | `client.js`（`clearSessionIfCurrent`），`session-refresh-security.test.mjs` |
| R4-11 | 真实跨 Tab 竞态测试 | P0 | **PASS** | `admin-multitab-session-verify.mjs`（6/6 PASS，`r4-multitab-session.json`） |
| R4-12 | 跨会话敏感数据完全隔离 | P0 | **PASS** | `adminQueryCache.js` + `graphPositionCache.js` + `client.js` |
| R4-13 | Worker 布局计算卸载 | P1 | **PASS** | `knowledgeGraphLayout.worker.js` + `useGraphLayoutWorker.js`（`c159ca7`） |
| R4-14 | Worker 生命周期正确 | P0 | **PASS** | `useGraphLayoutWorker.js`（按需创建、`dispose()` 取消并 `terminate()`），`graph-layout-worker.test.mjs` |
| R4-15 | 旧布局计算真正可取消 | P1 | **PASS** | Worker 16-tick 让出循环检查 `cancelledTasks` + `graphGeneration`，`graph-layout-worker.test.mjs` |
| R4-16 | 图谱分帧渲染效果 | P1 | **PASS** | `r4-kg-scale.json` 1000 节点 `shellReadyMs` 降至 `45.22 ms` |
| R4-17 | 80 节点图谱性能（≤1.5s） | P1 | **PASS** | `r4-kg-scale.json`：**418.08 ms** |
| R4-18 | 200 节点图谱性能（≤1.5s） | P1 | **PASS** | `r4-kg-scale.json`：**486.95 ms** |
| R4-19 | 500 节点图谱性能（≤3s） | P1 | **PASS** | `r4-kg-scale.json`：**1,162.40 ms** |
| R4-20 | 1000 节点图谱性能（≤5s） | P1 | **PASS** | `r4-kg-scale.json`：**2,147.11 ms** |
| R4-21 | 弱性能环境主线程阻塞预算（≤150ms） | P1 | **FAIL** | `r4-throttled.json` KG `maxBlockingMs` 从 `2,491ms` 降至 **`297ms`**（Canvas2D 初始绘制仍 >150ms） |
| R4-22 | 普通导航回退根因定位 | P1 | **PASS** | `08-navigation-regression-analysis.md` |
| R4-23 | 普通导航反馈及骨架预算 | P1 | **PASS** | `r4-normal.json` `browserVisualFeedbackMs` P95 `31.1~37.0ms`（≤50ms）、`shellReadyMs` P95 `50.54~59.33ms`（≤150ms）；`r4-throttled.json` 普通列表 `shellReadyMs` P95 `97.50~216.59ms`（≤300ms） |
| R4-24 | Fresh Data Ready 真实验证 | P1 | **PASS** | `admin-perf-bench.mjs` 版本化列表 `[v<N>]` 与真实数据等待 |
| R4-25 | Graph Interactive Ready 真实验证 | P1 | **PASS** | `admin-perf-bench.mjs` 移除 `.catch(() => {})` 后真实点击缩放成功 |
| R4-26 | 性能证据完整版本绑定 | P1 | **PASS** | 全部证据含 `commitSha`、`browserVersion`、`cpuModel`、`rawSamples` |
| R4-27 | 30 分钟持续操作 | P1 | **BLOCKED** | 本地未执行 30 分钟实时等待浸泡 |
| R4-28 | 30 分钟闲置浸泡 | P1 | **BLOCKED** | 本地未执行 30 分钟实时等待浸泡 |
| R4-29 | 全量业务回归测试 | P0 | **PASS** | 前端 118/118 + 后端 11/11 + 多 Tab 6/6 + 导航竞态 7/7 |
| R4-30 | 远端 GitHub Actions | P0 | **BLOCKED** | 需推送至 GitHub `main` 后由远端 Workflow 执行 |

## 最终风险说明
- **第三方依赖残留（R4-06）**：`@antv/g6` v5.1.1 在 `behaviors` 销毁时仍保留约 `+3 listeners/轮`，100~300 轮压测下未导致 Heap 或 DOM 失控（300 轮 `forcedGcHeapMB` 仅 `13.12 MB`）。
- **4x CPU 下的 Canvas2D 绘制峰值（R4-21）**：Worker 卸载将 4x CPU 图谱最大主线程阻塞从 `2,491ms` 压缩至 `297ms`（8.4x），已无秒级卡死，但距 ≤150ms 理想阈值仍有差距。
