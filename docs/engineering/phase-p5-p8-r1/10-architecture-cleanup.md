# P5-P8-R1 Batch F：前后端架构收口与契约防漂移（F01–F05）

## 1. 管理端通用分页/筛选 Composable 真实接线（F02）

- [useAdminListPage.js](../../../nanshan-frontend/src/composables/useAdminListPage.js) 已正式接入 [LogView.vue](../../../nanshan-frontend/src/views/admin/LogView.vue)，统一管理筛选状态、分页、重置与查询参数构建，消除了未接线的孤岛 Composable。
- 新增单元测试 [useAdminListPage.test.mjs](../../../nanshan-frontend/src/utils/useAdminListPage.test.mjs) 验证 `applyFilters`、`resetFilters`、`buildQueryParams` 及 `LogView.vue` 的实际引用。

## 2. 小程序辅助模块真实接线（F03–F04）

- [ai-match.vue](../../../南山小程序/南山/subpackages/tech-transfer/pages/ai-match/ai-match.vue) 已改为从 `../../utils/ai-match-helpers.mjs` 导入 `createTurnId`，移除页面内重复实现。
- [mine.vue](../../../南山小程序/南山/subpackages/tech-transfer/pages/mine/mine.vue) 已复用 `../../utils/mine-security-helpers.mjs`。
- 保持渐进式拆分策略，避免破坏 H5/微信小程序双端构建与全量 Node 测试。

## 3. OpenAPI 与 TypeScript DTO 防漂移门禁（F05）

- 在 [export_openapi.py](../../../tech-transfer-service/tools/export_openapi.py) 新增 `check_contracts()` 与 `--check` CLI 参数，支持跨平台换行符归一化比对。
- 重新导出并同步 [openapi.json](../../../docs/api/openapi.json) 与 [api-generated.d.ts](../../../nanshan-frontend/src/types/api-generated.d.ts)（覆盖 262 个路由路径、72 个 Schema，含 Batch C/D 新增接口）。
- 新增单元测试 [test_openapi_contract_drift.py](../../../tech-transfer-service/tests/test_openapi_contract_drift.py)，并在 `.github/workflows/ci.yml` 增加阻断门禁 `OpenAPI & TypeScript contract drift gate`。

## 4. 后端模块架构治理结果

- `tech-transfer-service/tools/architecture_audit.py --check` 保持 **0 个循环依赖**（28 个模块、58 条依赖边）。
- `tests/test_architecture_imports.py` 保持 **0 条 `core -> modules` 逆向依赖**。
