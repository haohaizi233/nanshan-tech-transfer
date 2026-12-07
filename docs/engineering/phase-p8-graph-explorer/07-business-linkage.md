# 07. 科技成果转化业务联动

在 `nanshan-frontend/src/components/knowledge-graph/GraphEntityPanel.vue` 与 `nanshan-frontend/src/views/admin/KnowledgeGraphView.vue` 打通以下业务动作：

1. **查看业务档案**：
   - `achievement` → 跳转 `/admin/achievements`（带 `keyword` 查询参数）
   - `demand` → 跳转 `/admin/requirements`
   - `institution` → 跳转 `/admin/institutions`
2. **发起双向匹配**：
   - 针对 `achievement` / `demand` 节点调用 `POST /admin/transfer-ops/matches/tasks`（携带幂等键 `kg-{entityType}-{entityId}-{timestamp}`）。
3. **创建转化线索**：
   - 调用 `typedContracts.js` 的 `createTransferLead`（`POST /admin/transfer-ops/leads`），以 `sourceType: 'manual'` 写入技术经理人转化漏斗。
4. **AI 建议关系入库治理**：
   - 在 `GraphAiAssistant.vue` 中点击提交候选关系时，调用 `createKgEdge` 以 `relationSource: 'ai_suggested'`、`reviewStatus: 'pending'` 进入「关系治理」待审核队列，不直接生效。
