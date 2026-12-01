/**
 * AI 对话轮询错误分类与有界退避（R3，双端 H5 / 微信小程序通用纯逻辑）。
 *
 * waitForTurnStatus 每次 getChatTurn 异常都经 classifyPollError 分类：
 * - 终止类（retryable=false）：auth（登录失效）/ not_found / conflict（轮次不可用）
 *   / history_cleared（历史被清空）——各自走不同收尾，不得继续空转轮询
 * - 重试类（retryable=true）：rate_limit / transient / network / protocol
 *   ——按 nextPollDelay 有界指数退避重试，连续失败达 POLL_MAX_CONSECUTIVE_ERRORS
 *   后让位给页面恢复机制（scheduleTurnRecovery），禁止无限轮询
 *
 * 历史缺陷：catch 只识别 chat_history_cleared，其余错误静默吞掉并按固定 2s
 * 间隔无限轮询（网络故障时放大为请求风暴，登录失效时无限空转）。
 */

/** 基准轮询间隔（与 INFLIGHT_POLL_MS 对齐） */
export const POLL_BASE_INTERVAL_MS = 2000
/** 退避上限：任何情况下两次轮询间隔不得超过该值（有界退避） */
export const POLL_MAX_BACKOFF_MS = 30000
/** 连续失败上限：达到后停止本轮轮询，交由恢复机制稍后确认 */
export const POLL_MAX_CONSECUTIVE_ERRORS = 8

/** 从业务错误码解析 HTTP 语义状态（TT_XXX_50301 -> 503）；解析不出返回 0 */
export function statusFromCode(code) {
  const match = /_(\d{3})\d{2}$/.exec(String(code || ''))
  return match ? Number(match[1]) : 0
}

/**
 * 轮询错误分类。
 * @param {Error|{code?:string, message?:string, details?:object, retryAfter?:number, requestId?:string}} error
 * @returns {{kind: string, retryable: boolean}}
 *   kind: history_cleared | auth | not_found | conflict | rate_limit | transient | network | protocol
 */
export function classifyPollError(error) {
  const e = error || {}
  const code = String(e.code || '')
  const message = String(e.message || '')
  const status = statusFromCode(code)
  if (e.details && e.details.reason === 'chat_history_cleared') {
    return { kind: 'history_cleared', retryable: false }
  }
  if (
    status === 401 ||
    status === 403 ||
    /^TT_(?:COMMON|AUTH)_401/.test(code) ||
    /未登录|请先登录|登录已过期/.test(message)
  ) {
    return { kind: 'auth', retryable: false }
  }
  if (status === 404) return { kind: 'not_found', retryable: false }
  if (status === 409) return { kind: 'conflict', retryable: false }
  if (status === 429) return { kind: 'rate_limit', retryable: true }
  if (Number(e.retryAfter) > 0) return { kind: 'rate_limit', retryable: true }
  if (status >= 500) return { kind: 'transient', retryable: true }
  if (!code && !e.requestId) return { kind: 'network', retryable: true }
  return { kind: 'protocol', retryable: true }
}

/**
 * 有界指数退避：base * 2^(n-1)，上限 maxMs；retryAfterMs 尊重服务端要求但同样封顶。
 * @param {number} consecutiveErrors 连续失败次数（从 1 起）
 */
export function nextPollDelay(consecutiveErrors, { baseMs = POLL_BASE_INTERVAL_MS, maxMs = POLL_MAX_BACKOFF_MS, retryAfterMs = 0 } = {}) {
  const n = Math.max(1, Math.min(Math.floor(consecutiveErrors) || 1, 16))
  const backoff = Math.min(baseMs * 2 ** (n - 1), maxMs)
  const boundedRetryAfter = Math.min(Math.max(Number(retryAfterMs) || 0, 0), maxMs)
  return Math.min(Math.max(backoff, boundedRetryAfter), maxMs)
}
