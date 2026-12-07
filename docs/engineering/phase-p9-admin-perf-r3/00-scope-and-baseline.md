# 00. P9-R3 范围与基线

- **项目**：南山科转通（`nanshan-tech-transfer`）
- **验收基线**：`a6ded096f2f0d65a3c8b1466f18f06aa5b6a331e`（Phase P9-R2）
- **P9-R3 实施提交序列**：
  - `8b0af66` — `fix(p9-r3-cache): isolate MAX_INFLIGHT fallback and aborted shared flights`
  - `4b605a9` — `fix(p9-r3-session): unify atomic session record and cross-tab refresh coordination`
  - `4e332b7` — `fix(p9-r3-kg-memory): harden G6 behavior/plugin teardown and canvas cleanup`
  - `f3f34cf` — `perf(p9-r3-kg-layout): add S/M/L adaptive layout convergence and stage telemetry`
  - `1f56ef4` — `fix(p9-r3-router): isolate concurrent navigation transactions and stale chunk side effects`
  - 最终验收提交 — `test(p9-r3-acceptance): complete P9-R3 benchmarks, memory evidence, and acceptance docs`

## 执行流程
缺陷复现 → CDP Profiling → 根因定位 → 回归测试 → 最小必要修复 → 性能复测 → 全量门禁验证。
