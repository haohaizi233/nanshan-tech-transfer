# 10. 遗留风险与后续建议

1. **本机 Docker 构建未在本机执行**：当前 Windows 工作站未安装 Docker CLI，容器构建与非 root 检查（`docker-build` 作业）需在推送后由 GitHub Actions CI 自动执行确认。
2. **100 万行 SQL 压测**：本机隔离 PostgreSQL 已完成 10,000 与 100,000 行 90 天窗口 `EXPLAIN (ANALYZE, BUFFERS)` 验证（均在 540ms 内）；若未来单季度推荐量接近 100 万行，建议针对 `funnel_core` 适当调高统计会话 `work_mem` 或增加按天物化汇总表。
3. **跨环境端到端全量 CI**：本机已完成后端统计/PG 集成/Ruff/Mypy/OpenAPI 与前端 Lint/单测/构建/Playwright 专项验证；推送后需以 GitHub Actions CI 流水线全绿作为远端最终闭环。
