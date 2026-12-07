# 00. 专项治理范围与性能基线

- **仓库与分支**：`haohaizi233/nanshan-tech-transfer`，基线 `main` (`c4977c7`)，治理分支 `perf/phase-p9-admin-perf`。
- **分段提交**：
  - Stage 1 P0 (`d6a0216`): 权限快照缓存、快速路由守卫、即时导航反馈、SmartTable 布局与侧栏 CSS 治理。
  - Stage 2 P1 (`e951852`): 路由 Chunk 预加载、选择性 KeepAlive、Query Cache、请求瀑布按需加载、轻量后端通知聚合。
  - Stage 3 P2: 知识图谱拓扑/交互分离与增量渲染、Hashed 静态资源长缓存与 Chunk 异常自愈、性能观测与回归报告。
- **基线测量工具**：[admin-perf-bench.mjs](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/scripts/admin-perf-bench.mjs)（基于 Playwright + Chromium CDP + Vite 生产构建 `dist/`）。
- **原始证据**：[baseline.json](file:///d:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf/evidence/baseline.json)、[baseline-throttled.json](file:///d:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf/evidence/baseline-throttled.json)、[after.json](file:///d:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf/evidence/after.json)、[after-throttled.json](file:///d:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf/evidence/after-throttled.json)。
