# 10. 测试与验证记录

| 模块 | 执行命令 | 实测结果 |
| --- | --- | --- |
| 后端架构审计 | `python tools/architecture_audit.py --check` | PASS（`modules=28 edges=62 cycles=0`） |
| OpenAPI 契约检查 | `python tools/export_openapi.py --check` | PASS（`pathCount=267`, `schemaCount=74`） |
| 后端图谱单元测试 | `pytest tests/test_p8_graph_explorer_api.py tests/test_p8_knowledge_graph.py -q` | PASS（`11 passed in 1.06s`） |
| AI Agent 单元测试 | `pytest tests/test_p8_graph_rag.py tests/test_internal_stream.py -q` | PASS（`19 passed in 3.54s`） |
| 前端图谱单测与性能基准 | `node --test tests/knowledge-graph-adapter.test.mjs tests/knowledge-graph-perf.test.mjs` | PASS（`3 passed`） |
| 前端 ESLint | `npm run lint` (`eslint src`) | PASS（0 errors） |
| 前端生产构建 | `npm run build` (`vite build`) | PASS（`built in 1.65s`） |
