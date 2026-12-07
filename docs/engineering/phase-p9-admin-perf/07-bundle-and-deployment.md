# 07. Vite 构建与静态托管治理

- **生产构建产物观测（`vite build`，`2.33s`）**：
  - 主入口 JS `dist/assets/index-*.js`：`203.86 kB`（gzip `72.95 kB`），主入口 CSS：`33.87 kB`（gzip `7.91 kB`）。
  - 业务列表路由独立按需拆包：`AchievementView` `39.28 kB`（gzip `12.38 kB`）、`RequirementView` `22.63 kB`、`InstitutionView` `20.54 kB`、`OverviewView` `14.87 kB`、`UserView` `11.05 kB`。
  - 知识图谱与 `@antv/g6` 独立隔离在 `KnowledgeGraphView-*.js`（`1,463.73 kB` / gzip `421.66 kB`），不污染普通后台首屏。
- **静态资源缓存策略（[app.py](file:///d:/Users/Administrator/Desktop/南山小程序/tech-transfer-service/app.py#L245-L257)）**：
  - `/assets/*` 与 `/admin/assets/*`（均带 Vite 内容 hash）设置 `Cache-Control: public, max-age=31536000, immutable`。
  - `/admin/*` 回退的 `index.html` 保持 `Cache-Control: no-cache`，确保发版后立即感知新资源索引。
- **Chunk 失效自愈（[router/index.js](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/router/index.js#L381-L394)）**：
  - `router.onError` 捕获动态模块加载失败后，通过 `sessionStorage.nanshan_chunk_reloaded` 执行单会话一次安全刷新自愈。
