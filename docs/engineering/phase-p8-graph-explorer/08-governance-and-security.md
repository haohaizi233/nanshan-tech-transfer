# 08. 图谱治理与安全边界

1. **服务间鉴权**：`nanshan-ai-agent` `/api/ai/graph-analyze` 通过 `authorize_service_call` 强制校验 `X-AI-Service-Key`，未携带或密钥错误返回 `401`。
2. **数据权限与防越权**：
   - `tech-transfer-service` 先在服务端基于授权公开子图构建 `context`，再传给 AI Agent。
   - 服务端与 AI Agent 双重执行白名单校验，剔除任何不在当前授权子图中的节点、边或路径。
3. **关系生命周期治理**：
   - AI 发现的潜在关系仅能以 `pending` 状态提交至「关系治理」页签，经人工审核通过（`approved`）后才参与正常检索与路径分析；支持人工撤销（`revoked`）。
4. **防提示注入与隐私保护**：
   - 节点标题/摘要被明确标记为不可信外部数据，禁止 LLM 执行其中指令；不在图谱上下文或错误提示中泄露凭据或敏感参数。
