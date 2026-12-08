# 08. P1-C 普通后台导航性能回退分析与恢复

## 根因定位
R3 普通导航 P95 相比 R2 回退（如概览 ↔ 成果 `233.30ms → 369.22ms`，4x CPU 概览 `664.62ms → 2789.07ms`），主要由三项叠加造成：
1. R3 `admin-perf-bench.mjs` 在 `waitForSelector` 链路与跨轮累积的 `ElementHandle` DOM 节点使 Chromium 样式/布局树膨胀；
2. 每次 `getToken()` / `getSessionIdentity()` 重复同步读取并 `JSON.parse` 整个 `nanshan_admin_session_record`；
3. 知识图谱主线程同步计算与高开销布局在联合基准中造成主线程竞争。

## 恢复结果（`r4-normal.json` vs `r3-normal.json`）
- **概览 ↔ 成果** `dataReadyMs` P95：`369.22 ms → 80.92 ms`（`shellReadyMs` P95 **`50.54 ms`**）；
- **高频四列表** `dataReadyMs` P95：`317.48 ms → 85.26 ms`（`shellReadyMs` P95 **`54.55 ms`**）；
- **AI / 系统 Tab** `dataReadyMs` P95：`322.52 ms → 79.54 ms`（`shellReadyMs` P95 **`59.33 ms`**）；
- **4x CPU 概览 ↔ 成果** `dataReadyMs` P95：`2,789.07 ms → 241.60 ms`（`shellReadyMs` P95 **`216.59 ms`** ≤ 300ms 预算）。
