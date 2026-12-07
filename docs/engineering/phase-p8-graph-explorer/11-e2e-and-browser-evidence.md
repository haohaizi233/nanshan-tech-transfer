# 11. E2E 测试与浏览器实测说明

- **E2E 用例文件**：已新增 [knowledge-graph-explorer.spec.js](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/e2e/knowledge-graph-explorer.spec.js)，覆盖管理员登录、`/admin/knowledge-graph` 页面渲染、三标签页（`节点详情` / `路径分析` / `AI 分析`）及「关系治理」「产业供需分析」切换与零 5xx/控制台报错断言。
- **真实浏览器运行状态**：**BLOCKED**
  - **原因**：当前本地验证环境未启动带隔离测试账号（`e2e_admin` + `E2E_BROWSER_PASSWORD`）与完整 PostgreSQL/AI Agent/Nginx 的实时 E2E 服务，因此未执行真实浏览器 Playwright 运行与截图采集。
  - **后续触发条件**：部署至 Mac 测试环境或启动隔离 E2E Launcher 后，运行 `npx playwright test e2e/knowledge-graph-explorer.spec.js` 即可完成实时浏览器验收。
