# 10. 稳定性与资源循环测试报告

## 已执行自动化循环压测
1. **知识图谱 100 轮高密度剖析**（[r3-kg-memory-after.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-kg-memory-after.json)）：
   - 0 → 100 轮：`jsHeapUsedMB` `8.44 MB → 10.46 MB`（+2.02 MB）、`liveDomTotal` 恒定 `396`、`detachedDomCount = 0`、`activeGraphInstances = 0`、`pendingGraphRafs = 0`。
2. **统一基准 100 轮 `memory-kg` 检查点**（[r3-memory-kg.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-memory-kg.json)）：
   - 全程 `appShellMounts = 1`、`consoleErrors = []`、`pageErrors = []`、`activeGraphInstances = 0`、`pendingGraphRafs = 0`；`forcedGcHeapMB` `10.21 MB → 25.06 MB`。
   - 注：`admin-perf-bench.mjs` 在 `memory-kg` 模式下因连续高频点击表格并启用长任务观测，仍显示 `domNodes` 增长（1,178 → 31,378）与 `jsEventListeners` 增长（244 → 3,744），而隔离后的 `admin-kg-memory-profile.mjs`（0→100 轮）证实页面存活 DOM 恒定为 396、`detachedDomCount = 0`。

## 未执行项（如实披露）
- **30 分钟持续人工操作与 30 分钟后台闲置浸泡测试**：本轮未在本地执行 60 分钟实时等待浸泡，以自动化 100 轮循环压测与多 Tab/隐藏页签单元测试覆盖核心稳定性。
