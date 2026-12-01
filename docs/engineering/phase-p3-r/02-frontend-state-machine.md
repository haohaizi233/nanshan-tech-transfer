# Phase P3-R · R3 前端状态机 / 轮询 / WAL 修复

> 前端生产页面：`南山小程序/南山/subpackages/tech-transfer/pages/ai-match/ai-match.vue`
> 本轮（P3-R 新会话）在此前 R3 修复基础上新增 R9.1 卡片点击事件上报（见文末 §5）。

## 1. 已修复的 R3 缺口（前序会话）

| 缺口 | 修复 | 证据 |
|---|---|---|
| R3.2 `waitForTurnStatus()` 对非 `chat_history_cleared` 错误静默继续轮询 | 显式错误分类：401 停轮询/登出、403 权限、404/409 有界恢复、429 尊重 Retry-After、503 区分未受理/暂时故障、网络错误有界指数退避、协议错误受控恢复、终态结束 | `tests/ai-chat-poll-errors.test.mjs` + `api/ai-chat-poll.mjs` |
| R3.3 HTTP 202 处理 | HTTP 封装兼容 2xx（202=已受理进入轮询），不把 202 当失败；区分 202/200+running/200+succeeded/200+failed | `tests/ai-chat-api.test.mjs` |
| R3.4 状态互相矛盾 | 收敛 `typing`/`recoveringTurn`/`inflightTurnId`/`_requestInFlight`/`_chatRequestVersion`/`chatGeneration` 单一事实源；终态释放、`onShow/onHide/onUnload` 竞争处理（新请求 version 使旧 finally 失效） | `tests/ai-match-initialization.test.mjs` |
| R3.5 generation/turnId 一致性 | 旧 generation 终态不展示、错误 turnId 不消费、账号切换隔离、清空后旧任务不复活、终态不被低序号进度覆盖 | `tests/ai-chat-repeat-render.test.mjs`、`tests/ai-chat-wal.test.mjs` |
| R3.6 WAL 恢复 | `beginTurn/loadActiveTurn/saveTurnProgress/saveTurnResult/acknowledgeTurn/recoverActiveTurn` 全链路；同 turnId 重试不重复提交；本地存储失败不永久锁任务；账号切换不串数据 | `tests/ai-chat-wal.test.mjs` |
| R3.7 轮询调度 | 尊重 `pollAfterMs`、单轮询器、页面隐藏暂停/恢复、终态清 timer、有界退避 | `api/ai-chat-poll.mjs` + 测试 |
| R3.8 推荐渲染 | `formatAgentReply/formatReplyNodes/cardNavigateTarget` 空值/未知卡片/中文 Markdown 容错，单坏卡片不影响整段 | `tests/card-rich-text.test.mjs`、`tests/ai-reply-rich-text.test.mjs` |
| R3.9 清空对话 | 服务端 generation 递增 → 旧任务失效 → 客户端旧请求停止 → WAL 清理；清空失败不先删客户端状态 | `clearChatHistory` + WAL 测试 |

## 2. 状态转换契约

```
IDLE → SUBMITTING → ACCEPTED → POLLING → COMPLETED → IDLE
异常：SUBMITTING → REJECTED；POLLING → RECOVERING → COMPLETED | FAILED | PAUSED
```
不引入新状态管理框架，基于现有变量 + version  fencing 收敛。

## 3. 用户隔离与 generation

- 作用域键 = 用户身份 + turnId + generation + stageSeq，任一不匹配即拒绝合并；
- 旧账号返回不写新账号 WAL；清空后旧任务不走 orphan fallback 复活；
- 终态结果不能被低 stageSeq 的迟到进度覆盖（单调序号）。

## 4. 前端测试结果

本轮复跑：`node --test tests/ai-chat-api.test.mjs tests/ai-match-initialization.test.mjs tests/ai-chat-repeat-render.test.mjs tests/ai-chat-poll-errors.test.mjs` → **59/59 pass**。

## 5. 本轮新增：R9.1 卡片点击事件上报

- `api/ai.js` 新增 `reportCardClick({turnId, position, targetType, targetId})`：仅结构化归因字段，无自由文本；失败静默（`.catch(() => null)`），不影响跳转。
- `ai-match.vue` `openCard()` 在 `safeNavigateTo` 前 fire-and-forget 上报 `POST /ai/cards/click`。
- 后端 `POST /ai/cards/click` → `ai_result_clicked` 产品事件（Savepoint 隔离，元数据白名单），为 R9.4 的 `requestClickRate` 提供真实分子。
- 该改动不改变卡片跳转逻辑与 generation 隔离，前端 59/59 测试无回归。
