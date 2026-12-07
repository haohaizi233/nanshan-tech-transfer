# 00. 范围与基线说明（Phase P9-Chart-R1）

## 1. 任务背景与目标

Phase P9-Chart 已完成后台趋势图向 Apache ECharts 公共组件体系的迁移以及基础转化漏斗升级。本轮 **Phase P9-Chart-R1** 针对独立审查发现的数据真实性、统计口径一致性、图表状态机、请求竞态、生命周期、真实 PostgreSQL 集成验证与浏览器交互断言开展工程收口补丁。

## 2. 仓库与基线

- 仓库：`https://github.com/haohaizi233/nanshan-tech-transfer`
- 基线提交：`8d3da024b28987fe8c7351f427b0e272e7d2aed3`
- 本地验证环境：
  - Python `3.13.17`
  - Node.js `v26.13.0`
  - PostgreSQL `18.6`（本地运行，用于真实 SQL 集成测试与 `EXPLAIN (ANALYZE, BUFFERS)` 性能验证）
  - Docker：本机未安装 Docker CLI，容器镜像构建由 GitHub Actions CI `docker-build` 作业门禁执行。

## 3. 保留边界

- 保留南山科转通后台 UI 风格与 theme token；
- 保留 Apache ECharts 统计图表引擎与 AntV G6 知识图谱引擎分包；
- 保留 P9 前端性能优化成果与既有公共图表组件；
- 保留 P5-A `ai_recommendation_fact` 持久化架构与现有权限/业务流程。
