# 06 — SmartTable 补丁与侧栏过渡回归（P1-05）

## 1. 修复位置

- `nanshan-frontend/src/components/SmartTable.vue`
- `nanshan-frontend/src/layouts/AdminLayout.vue`

## 2. 边界修复详情

1. **强化 `rowSignature` 与新行属性刷新**：
   - 将签名从「列数 + 行数 + 首行前 48 字符」升级为包含 `columnsVersion`、`dataVersion`、表头文本摘要、行数及首/中/尾抽样行文本与按钮标签集合。
   - 当列宽计算结果与上次一致但 `rowSignature` 发生变化（例如翻页后恰好列宽不变）时，仍对新 `tbody` 行执行 `data-smart-ellipsis` / `data-smart-no-ellipsis` 标记更新，避免整表重复测量宽度同时保证截断与 Tooltip 正确。
2. **MutationObserver 自身变更过滤**：
   - 新增 `isInternalColgroupNode(node)` 检查 `COLGROUP[data-smart-colgroup]` 及 `COL` 子节点；当 `childList` 变更的 `addedNodes`/`removedNodes` 全部属于内部 colgroup 时直接忽略，避免插入 `colgroup` 触发二次测量。
3. **缓存页面监听与内存治理**：
   - 将 `window` 的 `nanshan-sidebar-settled` 与 `scroll`（capture）监听器抽离为 `attachWindowListeners()` / `detachWindowListeners()`（带 `listenersAttached` 幂等守卫），在 `onDeactivated` 同步解绑、`onActivated` 重新绑定，并在 `onBeforeUnmount` 清空 `textWidthCache`。
4. **侧栏动画 `transitionend` 收敛**：
   - `AdminLayout.vue` 对 `.admin-main` 监听 `transitionend`（精确匹配 `event.target === mainRef.value && event.propertyName === 'margin-left'`），并保留 280ms 有界兜底定时器与 `sidebarToggleSeq` 防快速连击竞态，兼容 `prefers-reduced-motion: reduce` 与组件卸载清理。

## 3. 回归数据

- `src/utils/smartTableLayout.test.mjs`：4/4 通过。
- 常规环境 `achievements_requirements_institutions_users` 场景布局次数 `layoutCount P50 = 1`（优化前基线为 4）；`sidebar_toggle_on_table` P50 耗时 `315.71ms`（基线 `361.41ms`，P9 `360.83ms`）。
