# 11. 内存与 300 轮循环压测及浸泡说明

1. **300 轮知识图谱进入-缩放-退出循环**（[r4-memory-kg-300.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-memory-kg-300.json)）：
   - `domNodes`：`876 → 876`（0 增长）；`liveDomNodes`：`423 → 423`（0 增长）；
   - `forcedGcHeapMB`：0 轮 `9.92 MB` → 30 轮 `11.96 MB` → 300 轮 **`13.12 MB`**（第 30→300 轮仅 +1.16 MB / +9.7%）；
   - `activeGraphInstances = 0`、`pendingGraphRafs = 0`、`pageErrors = []`。
2. **未执行项（严格标为 BLOCKED，不以高频循环替代）**：
   - **30 分钟持续操作浸泡测试**与 **30 分钟后台闲置测试**：因本地实时等待窗口限制未在本轮执行，需在专门性能测试机按 `P2` 脚本执行 30+30 分钟采样。
