# 02. UI 视觉规范落地

1. **严格复用现有后台视觉体系**：
   - 保留 `AdminLayout.vue` 239px 深蓝渐变侧边栏、顶部导航与 `AdminPageHeading.vue` 标题区（`title="科技知识图谱"`）。
   - 复用 `admin-theme.css` 变量（`--admin-ink`、`--admin-muted`、`--admin-border`、`--admin-surface`、`--admin-primary`、`--admin-shadow`）与既有卡片、按钮（`.primary-btn` / `.default-btn`）、圆角体系。
2. **三层页面结构**：
   - 第一层：`AdminPageHeading`（标题 + 「自动构建」「同步图谱」主操作）。
   - 第二层：模块切换栏（`图谱探索` / `关系治理` / `产业供需分析`）与实时统计胶囊（已生效边、待审核 AI 边、公开成果/需求数）。
   - 第三层：探索工作区（左侧主画布 `GraphToolbar` + `GraphCanvas` + `GraphLegend`，右侧可折叠三标签侧栏：`节点详情` / `路径分析` / `AI 分析`）。
