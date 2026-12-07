# 11. 工程与 CI 回归门禁报告

## 前端门禁（`nanshan-frontend`）
- `npm run lint` (`eslint src`)：**PASS**（0 errors）
- `node --test src/utils/*.test.mjs tests/*.test.mjs`：**PASS**（**113 / 113 passed**，0 failed, 0 skipped）
- `npm run build` (`vite build`)：**PASS**（4.02s）
- Playwright 多 Tab 会话一致性（`admin-multitab-session-verify.mjs`）：**PASS**（5/5）
- Playwright 浏览器导航竞态（`admin-browser-race-verify.mjs`）：**PASS**（7/7）

## 后端门禁（`tech-transfer-service`）
- `ruff check .`：**PASS**
- `ruff format --check .`：**PASS**（421 files already formatted）
- `mypy modules/security core/jwt_utils.py core/middleware.py --ignore-missing-imports --no-strict-optional --show-error-codes`：**PASS**（26 source files, 0 issues）
- `python tools/export_openapi.py --check`：**PASS**（`OPENAPI_CHECK=PASS`）
- `python tools/ci_quality_gates.py`：**PASS**（`CI_QUALITY_GATES=PASS`）
- `python -m pytest tests/test_admin_notification_summary.py tests/test_static_asset_caching.py tests/test_p9_chart_statistics.py -q`：**PASS**（11 passed in 4.89s）

## 未在本机执行的门禁（如实披露）
- **本地可写 PostgreSQL 集成测试**：本机 `.env` 指向远端只读库（`183.36.37.85:19258`），未配置可写的 `SMS_TEST_POSTGRES_DSN`，需由 GitHub Actions CI 容器运行。
- **Docker Build 与 GitHub Actions 远端流水线**：需在推送至 GitHub `main` 后由远端 Workflow 触发验证。
