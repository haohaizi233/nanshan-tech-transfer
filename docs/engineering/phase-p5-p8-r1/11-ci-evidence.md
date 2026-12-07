# Phase P5-P8-R1 CI 运行证据台账

| 批次 | 提交 SHA | GitHub Actions Run | 关键门禁与结果 |
|---|---|---|---|
| Batch A | `2425785` | Run #209 | 5 个 Job 全通过；`Security Resource Scope Gate (P5-P8-R1 Batch A)` 0 skip |
| Batch B | `e971252` | Run #210 | 5 个 Job 全通过；`PostgreSQL pgvector & Embedding Worker Gate` 0 skip |
| Batch C | `8af95ab` | Run #212 | 5 个 Job 全通过；`PostgreSQL Transfer Closed-Loop & Match Worker Gate` 0 skip |
| Batch D | `75e3a84` | Run #215 | 5 个 Job 全通过；`PostgreSQL Knowledge Graph Gate` 0 skip |
| Batch E | `40a5153` | Run #217 | 6 个 Job 全通过（新增 `docker-build`）；`PostgreSQL Least Privilege & Observability Gate` 0 skip |
| Batch F | `27f21cf` | Run #218 | 6 个 Job 全通过；`OpenAPI & TypeScript contract drift gate` 0 drift |
| Batch G | 见最新 `main` HEAD | 本次提交触发 | 包含 `p5-p8-r1-workbench-kg.spec.js` Chromium E2E 与 `test_p5_p8_r1_zero_islands.py` |
