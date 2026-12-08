# 09. P1-D 真实性基准测试体系（`521a46e`）

[admin-perf-bench.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/scripts/admin-perf-bench.mjs) 升级内容：
1. **浏览器内部点击反馈**：在 `pointerdown` 捕获阶段记录时间戳，通过双 `requestAnimationFrame` 记录浏览器真实视觉反馈耗时 `browserVisualFeedbackMs`，与 Playwright 端到端 `visualFeedbackMs` 分开统计。
2. **Fresh Data Ready**：Mock 列表接口返回递增版本号 `[v<N>]`，避免仅以旧 DOM 存在误判刷新完成。
3. **Graph Interactive Ready**：移除 `.kg-zoom-dock button[title="放大"].click()` 的 `.catch(() => {})` 吞错逻辑，交互失败直接阻断测试。
4. **环境与原始采样绑定**：输出 `commitSha`、`scriptVersion`、`browserVersion`、`operatingSystem`、`cpuModel`、`totalMemGB`、`nodeVersion`、`viewport`、`warmupIterations`、`sampleCount` 与 `rawSamples`。
