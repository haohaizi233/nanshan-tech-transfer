# 数据库迁移与全仓回归验证记录（08-migration-and-regression）

- 分支：`fix/phase-p4-r2-runtime-closure`
- 新增迁移：`tech-transfer-service/migrations/pg/047_phase_p4_r2_runtime_closure.sql`（历史迁移 `001`–`046` 未作任何修改）
- `modules/security/schema_gate.py` 与 `tests/test_migrations_fresh_replay.py` 已更新至基线 `"047"`。

## 本轮最新全量回归结果（实测）

| 工程目录 | 检查命令 | 最新实测结果 | 验证级别 |
|---|---|---|---|
| `tech-transfer-service` | `..\.venv\Scripts\python.exe -m ruff check .` | `All checks passed!` (exit 0) | `UNIT_VERIFIED` / 静态检查 |
| `tech-transfer-service` | `..\.venv\Scripts\python.exe -m ruff format --check .` | `348 files already formatted` (exit 0) | `UNIT_VERIFIED` / 静态检查 |
| `tech-transfer-service` | `..\.venv\Scripts\python.exe -m flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics` | `0` (exit 0) | `UNIT_VERIFIED` / 静态检查 |
| `tech-transfer-service` | `..\.venv\Scripts\python.exe -m mypy core/platform_config.py modules/system_management/config_service.py modules/identity/service.py` | `core/platform_config.py` 与 `config_service.py` 0 错误；`modules/identity/service.py` 存在 2 处历史 `no-any-return` | 静态类型检查 |
| `tech-transfer-service` | `..\.venv\Scripts\python.exe -m pytest tests -q` | `2566 passed, 142 skipped, 1 warning in 59.42s` (0 failed；142 个 PG/Redis 集成用例因本地无实时 PG/Redis 实例跳过) | `UNIT_VERIFIED`（本地无 PG/Redis） |
| `nanshan-ai-agent` | `..\.venv\Scripts\python.exe -m pytest -q` | `175 passed, 1 warning, 67 subtests passed in 4.53s` (0 failed) | `UNIT_VERIFIED` |
| `nanshan-frontend` | `node --test src/utils/*.test.mjs tests/*.test.mjs` | `65 passed, 0 failed` (`duration_ms 2591.757`) | `UNIT_VERIFIED` |
| `nanshan-frontend` | `npm run build` (`vite build`) | `129 modules transformed`, `built in 1.25s` (exit 0) | 构建验证 |
| `南山小程序/南山` | `node --test tests/*.test.mjs` | `470 passed, 0 failed` (`duration_ms 6498.4714`) | `UNIT_VERIFIED` |
