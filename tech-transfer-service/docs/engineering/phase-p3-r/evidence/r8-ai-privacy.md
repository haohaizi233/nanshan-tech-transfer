# R8 AI 全链路隐私保护 — 修复证据（2026-11-30，CR-08）

测试先行：`tests/test_p3_ai_privacy_r8.py` 10 专项测试（R8.5 清单全覆盖），先红后绿。
全量回归（junitxml 机读）：`{'tests': 2608, 'failures': 0, 'errors': 0, 'skipped': 61}`
（不含 3 个实库重文件 27 测试，同样全绿）。Agent 契约 + R7.4 协议探测 15 passed。

## R8.1 收敛真实主路径（durable chat 不得只保护旧同步路径）

**缺陷**：`chat_store._insert_turn_messages` 已清洗，但 durable chat 路径
`chat_runs._messages()` / `chat_runs._finish_run()` **无任何清洗直写** `ai_chat_message` /
`ai_chat_turn`；legacy 路径的 turn 行（`complete_turn`/`fail_turn`/`append_turn`/`_finish_sync_turn`）
也存在 raw reply/cards 直写旁路。

**修复**（持久化边界同策略，用户输入边界保持产品隐私政策——原样保存）：

- `chat_runs._messages`：assistant 文本 + cards 递归清洗后入库（user 消息原样，与 legacy 一致）；
- `chat_runs._finish_run`：reply/cards/queryPlan 清洗后同时写 `ai_chat_message` 与 `ai_chat_turn`，杜绝旁路；
- `chat_runs._fail_locked`：错误文案清洗后落库（防御性）；
- `chat_store` 全部 turn 行写入点（complete/fail/append/finish_sync）+ `append_message` 对齐。

**测试**：durable 主链路（submit→claim→finish_run）与 legacy（start_turn→complete_turn）
双路断言——明文手机号/邮箱不出现在 assistant 内容与卡片（含嵌套），用户消息原样保留。

## R8.2 嵌套数据受控递归清洗

**缺陷**：`chat_store._sanitize_card` 只洗顶层指定字符串字段（嵌套 dict/list/富文本/OCR/
推荐依据全部绕过——advisorInsight 是 dict 时旧代码直接跳过）；`provider.evaluate_achievement`
成果评价输入**只清洗顶层字符串**（application_fields 列表、innovation_points 嵌套 dict 原样外发）。

**修复**：`modules/ai/privacy_sanitize.py` 受控递归清洗（dict/list/str，富文本/OCR 一视同仁）：

| 限制 | 常量 | 超限行为 |
|---|---|---|
| 最大递归深度 | DEFAULT_MAX_DEPTH=6 | `…[层级过深]` 标记截断 |
| 最大文本长度 | DEFAULT_MAX_TEXT=4000 | `…[截断]` 标记 |
| 最大候选数量 | DEFAULT_MAX_ITEMS=50 | `…[条目超限]` 标记 |
| 最大结构规模 | DEFAULT_MAX_NODES=500 | `…[结构超限]` 停止遍历 |

- `provider.evaluate_achievement` 模型输入边界改用 `sanitize_structure`（递归覆盖嵌套
  dict/list/富文本/OCR 文本/推荐依据）；
- `chat_store` 卡片清洗升级为整卡递归；掩码联系方式（138****1234）视为已脱敏保留，
  明文联系方式/邮箱/JWT/Bearer/URL 凭据参数剥离；
- **合法业务内容保留**（专项测试锁定）：专利号 CN202410123456.7、技术型号 ABC-1200型、
  正常金额 80万元、企业公开链接 https://example.com/tech/123 全链路往返不丢。

**测试**：嵌套 Snapshot（三层嵌套 dict/list/富文本/OCR）+ 四项限制逐一断言 +
LLM 实际请求 Payload 捕获（假 opener 截获 HTTP body，断言 payload 无明文联系方式、
合法内容在场）。

## R8.3 信任边界（分界定义，策略不同）

`modules/ai/privacy_sanitize.py` 模块文档固化七边界：

| 边界 | 策略 | 实现 |
|---|---|---|
| 用户输入边界 | 产品隐私政策：用户自己的输入原样保存 | chat_store/chat_runs user 消息不清洗 |
| 第三方模型输入边界 | 严格清洗，未经授权敏感数据不得外发 | provider 递归清洗；Agent `sanitize_text_for_llm`/`sanitize_history_messages`（本轮把后者接线到 `_process_ai_chat` 历史上下文入口——此前定义但未使用） |
| 模型输出边界 | 模型可能复读用户隐私 → 落库前清洗 | chat_runs/_finish_run、chat_store |
| 数据库持久化边界 | assistant 内容+卡片递归清洗（掩码保留/明文剥离） | 同上 |
| 用户可见输出边界 | 沿用既有权限门控（owner / accepted intent） | achievement detail contact_visible |
| 历史回放边界 | 读取时复核资源当前可见性与授权 | replay_guard（R8.4） |
| 日志边界 | 日志不得含用户原文联系方式 | 专项测试 caplog 锁定（现状已达标） |

## R8.4 历史卡片权限复核

**缺陷**：历史记录/多轮引用再次读取时不复核资源当前可见性——成果下架/删除后历史卡片
继续展示受限内容；对接撤回（权限撤销）后卡片 contact 块照常回放。

**修复**：`modules/ai/replay_guard.py`（可见性与 `get_achievement_detail` 一致：
`deleted_at IS NULL AND (status='published' OR owner=viewer)`）：

- `recheck_cards`：不可见成果卡片降级为 `{id, title, contentUnavailable: true}`（受限内容
  剥离）；可见但未授权（非 owner 且无 accepted/confirmed/completed 对接）→ 剥离 contact 块
  （敏感面 fail-closed：无法证明授权即剥离）；
- `chat_store._list_messages` / `get_turn` 读取路径接线（含 durable run_view 卡片）；
- `chat_context.load_context` 多轮引用边界：引用了当前不可见成果的轮次整行不进模型上下文；
  引用本身指向已下架内容时如实报错（"引用不属于可恢复的完整成功轮次"）。

**测试**：私有成果下架/删除 → 历史卡片降级（owner 本人仍可见自己的成果）；
权限撤销 → contact 剥离（accepted 对接存续时保留）。

## R8.5 专项测试矩阵（10/10 绿）

| 用例 | 覆盖点 |
|---|---|
| durable_chat_main_path_persists_sanitized | durable chat 主链路 |
| legacy_chat_path_persists_sanitized | legacy chat 路径 |
| nested_structure_recursive_sanitize_with_limits | 嵌套 Snapshot + 四项规模限制 |
| llm_request_payload_captured_without_private_contact | LLM 实际请求 Payload 捕获 |
| recommendation_explanation_and_history_sanitized | 推荐解释（matchReason/advisorInsight 嵌套）+ 历史对话 |
| delisted_achievement_history_card_degraded | 私有成果下架/删除 |
| permission_revoked_strips_contact_in_history | 权限撤销 |
| user_switch_isolation_and_generation_replay | 用户切换 + 会话代际回放过滤 |
| logs_do_not_contain_raw_private_data | 日志及缓存边界 |
| legal_technical_content_preserved_round_trip | 合法技术内容保留（专利号/型号/金额/公开链接） |

所有测试真实 PostgreSQL（临时库全量迁移重放），清洗/复核全部走真实代码路径，
非脱敏函数单测。
