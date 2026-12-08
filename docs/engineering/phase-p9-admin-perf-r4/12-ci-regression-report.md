# 12. 分层工程门禁与 CI 回归报告

## L1 / L2 本地已执行门禁
- **前端（`nanshan-frontend`）**：
  - `npm run lint` (`eslint src`)：**PASS**（0 errors）
  - `node --test src/utils/*.test.mjs tests/*.test.mjs`：**PASS**（**118 / 118 passed**，0 failed, 0 skipped）
  - `npm run build` (`vite build`)：**PASS**（760ms）
  - `admin-multitab-session-verify.mjs`（真实 3-Tab）：**PASS**（6/6，[r4-multitab-session.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-multitab-session.json)）
  - `admin-browser-race-verify.mjs`（真实 Chromium 导航竞态）：**PASS**（7/7，[r4-browser-races.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-browser-races.json)）
- **后端（`tech-transfer-service`）**：
  - `ruff check .`：**PASS**
  - `ruff format --check .`：**WARN / 1 pre-existing file**（`modules/recommendation_ops/statistics/aggregation.py` 存在 R1 遗留的 1 处换行格式差异，其余 420 个文件已格式化；遵循不修改无关后端业务代码约束未改动）
  - `mypy modules/security core/jwt_utils.py core/middleware.py --ignore-missing-imports --no-strict-optional --show-error-codes`：**PASS**（26 files, 0 issues）
  - `python tools/export_openapi.py --check`：**PASS**（`OPENAPI_CHECK=PASS`）
  - `python tools/ci_quality_gates.py`：**PASS**（`CI_QUALITY_GATES=PASS`）
  - `python -m pytest tests/test_admin_notification_summary.py tests/test_static_asset_caching.py tests/test_p9_chart_statistics.py -q`：**PASS**（11 passed in 0.90s）

## 未在本机执行的门禁
- **PostgreSQL 集成测试**与 **Docker Build / GitHub Actions 远端流水线**：本机 `.env` 指向远端只读库，需推送至 GitHub `main` 后由远端 Actions 执行。
