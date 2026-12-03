# Batch D：推荐记录、曝光、点击与合作归因闭环（04-recommendation-attribution）

- 提交：`71b51ae`
- 验证级别：`CODE_VERIFIED` + `UNIT_VERIFIED`

## 修复内容

1. **统一推荐回合与点击校验**：更新 `tech-transfer-service/core/request_schemas.py` 与 `routes/ai.py`：
   - `/ai/match` 统一落库 `ai_chat_turn` 记录，形成可追溯推荐批次。
   - 移除 `match-` 前缀点击旁路，确保点击事件必须绑定有效推荐记录。
   - 新增 `POST /ai/cards/impression` 曝光上报接口。
2. **合作归因事务隔离**：更新 `tech-transfer-service/modules/cooperation/service.py`，使用 `SAVEPOINT sp_ai_coop_attr` 与卡片归属校验包裹合作转化归因，防止归因异常污染合作创建主事务。
3. **小程序前端曝光埋点**：在 `南山小程序/南山/src/utils/aiImpression.js` 实现去重曝光上报，并接入 `src/subpackages/tech-transfer/pages/ai-match/ai-match.vue`。

## 测试证据

- `tech-transfer-service/tests/test_phase_p4_r2_batch_d_attribution.py`：全量回归通过（0 failed）。
- `南山小程序/南山`：`node --test tests/*.test.mjs` 470 passed, 0 failed。
