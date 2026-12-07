# 05. SmartTable 与侧栏布局性能报告

- **SmartTable 优化（[SmartTable.vue](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/components/SmartTable.vue)）**：
  - 新增 `mode`（`'auto' | 'fixed'`）与 `sampleRows`（默认最多采样 15 行）。
  - 增加有界 `textWidthCache`（上限 2000），`innerText` 替换为 `textContent`，分离 DOM Read 与 DOM Write 阶段，列宽未变时跳过 DOM 写入。
  - `ResizeObserver` 忽略纯高度变化与 `< 2px` 宽度抖动；侧栏动画期间（`dataset.sidebarAnimating === '1'`）暂停重算，动画结束后通过 `nanshan-sidebar-settled` 事件一次性校正；`onDeactivated` 时断开 Observer。
  - `MutationObserver` 忽略自身 `colgroup[data-smart-colgroup]` 变更。
- **侧栏 CSS 优化（[AdminSidebar.vue](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/components/layout/AdminSidebar.vue) / [AdminLayout.vue](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/layouts/AdminLayout.vue)）**：
  - 统一使用 `--sidebar-width: 239px` 与 `--sidebar-collapsed-width: 78px`，移除冲突宽度定义，支持 `@media (prefers-reduced-motion: reduce)`。
- **实测对比（`sidebar_toggle_on_table`，20 轮）**：
  - 常规环境：`layoutCount` P50 `12 → 8`（P95 `14 → 9`），`layoutDurationMs` P50 `48.87ms → 22.25ms`（-54.5%），LongTask P95 `1 → 0`（Max `2 → 0`）。
  - 100ms + 4x CPU：`layoutDurationMs` P50 `133.50ms → 79.88ms`（-40.2%），`layoutCount` P50 `8 → 6`。
