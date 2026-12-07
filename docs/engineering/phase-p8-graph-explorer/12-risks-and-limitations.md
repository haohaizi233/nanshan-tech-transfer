# 12. 风险、限制与 BLOCKED 项

1. **BLOCKED — 外部大模型真实凭据调用**：
   - 本轮 AI Agent 测试通过注入假 `llm_call` 与 `TestClient` 覆盖了意图识别、上下文裁剪、防幻觉白名单与降级逻辑；未在无外部 LLM Key 的本地环境调用真实第三方大模型。
2. **BLOCKED — 实时浏览器 E2E 与视觉截图对比**：
   - 如 `11-e2e-and-browser-evidence.md` 所述，未对实时运行中的前端页面执行 Playwright 截图对比。
3. **已知优化提示 — Vite 构建产物分包大小**：
   - `vite build` 提示 `KnowledgeGraphView-BdmH2qqL.js` 为 `1,462.70 kB`（gzip `421.34 kB`），系 `@antv/g6` v5 完整图引擎按路由懒加载独立打包所致（主入口 `index.js` 仅 `187.36 kB` / gzip `67.51 kB`），不影响其他后台页面首屏加载；后续如有需要可按需拆分子包。
