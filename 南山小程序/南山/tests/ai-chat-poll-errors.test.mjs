import assert from 'node:assert/strict'
import test from 'node:test'
import * as poll from '../subpackages/tech-transfer/api/ai-chat-poll.mjs'

// R3：前端轮询错误分类（401/403/404/409/429/503/网络/协议）与有界退避。
// 历史缺陷：waitForTurnStatus 的 catch 只识别 chat_history_cleared，
// 其余错误全部静默吞掉并按固定 2s 间隔无限轮询（网络故障时放大为请求风暴，
// 登录失效时无限空转，轮次已清理时永远等不到终态）。

function err(code, extra = {}) {
  const e = new Error(extra.message || 'request failed')
  if (code) e.code = code
  Object.assign(e, extra)
  return e
}

test('auth 类错误（401/403/登录失效）必须终止轮询', () => {
  assert.equal(poll.classifyPollError(err('TT_COMMON_40102')).kind, 'auth')
  assert.equal(poll.classifyPollError(err('TT_AUTH_40104')).kind, 'auth')
  assert.equal(poll.classifyPollError(err('TT_COMMON_40301')).kind, 'auth')
  assert.equal(poll.classifyPollError(err('TT_AI_40101')).kind, 'auth')
  assert.equal(poll.classifyPollError(err('', { message: '登录已过期，请重新登录' })).kind, 'auth')
  for (const code of ['TT_COMMON_40102', 'TT_AUTH_40104', 'TT_COMMON_40301']) {
    assert.equal(poll.classifyPollError(err(code)).retryable, false, code)
  }
})

test('404/409 轮次不可用类错误必须终止轮询且不重试', () => {
  const notFound = poll.classifyPollError(err('TT_COMMON_40401'))
  assert.equal(notFound.kind, 'not_found')
  assert.equal(notFound.retryable, false)
  const conflict = poll.classifyPollError(err('TT_COMMON_40901'))
  assert.equal(conflict.kind, 'conflict')
  assert.equal(conflict.retryable, false)
})

test('429 与 retryAfter 必须归为限流且可重试', () => {
  assert.equal(poll.classifyPollError(err('TT_COMMON_42901')).kind, 'rate_limit')
  const withRetryAfter = poll.classifyPollError(err('TT_AI_50301', { retryAfter: 5 }))
  assert.equal(withRetryAfter.kind, 'rate_limit')
  assert.equal(withRetryAfter.retryable, true)
})

test('5xx 归为瞬时故障可重试，网络错误（无业务码）归为 network', () => {
  assert.equal(poll.classifyPollError(err('TT_AI_50301')).kind, 'transient')
  assert.equal(poll.classifyPollError(err('TT_AI_50201')).kind, 'transient')
  assert.equal(poll.classifyPollError(err('TT_AI_50401')).kind, 'transient')
  const network = poll.classifyPollError(new Error('request:fail timeout'))
  assert.equal(network.kind, 'network')
  assert.equal(network.retryable, true)
})

test('无法解析的协议异常归为 protocol 且计入退避', () => {
  assert.equal(poll.classifyPollError(err('TT_WEIRD_CODE')).kind, 'protocol')
  assert.equal(poll.classifyPollError(err('')).kind, 'network')
  assert.equal(poll.classifyPollError({}).kind, 'network')
})

test('chat_history_cleared 是独立终态分类', () => {
  const cleared = poll.classifyPollError(err('TT_AI_40401', { details: { reason: 'chat_history_cleared' } }))
  assert.equal(cleared.kind, 'history_cleared')
  assert.equal(cleared.retryable, false)
})

test('退避间隔指数增长且有上限（有界退避，不得无限放大）', () => {
  const base = poll.POLL_BASE_INTERVAL_MS
  const max = poll.POLL_MAX_BACKOFF_MS
  assert.equal(poll.nextPollDelay(1), base)
  assert.equal(poll.nextPollDelay(2), Math.min(base * 2, max))
  assert.equal(poll.nextPollDelay(3), Math.min(base * 4, max))
  for (let n = 1; n <= 40; n += 1) {
    const delay = poll.nextPollDelay(n)
    assert.ok(delay >= base, `第${n}次退避不得低于基准间隔`)
    assert.ok(delay <= max, `第${n}次退避不得超过上限 ${max}ms，实际 ${delay}`)
  }
})

test('retryAfter 参与退避但同样受上限约束', () => {
  const max = poll.POLL_MAX_BACKOFF_MS
  assert.equal(poll.nextPollDelay(1, { retryAfterMs: 10000 }), 10000)
  assert.equal(poll.nextPollDelay(1, { retryAfterMs: 600000 }), max)
  assert.equal(poll.nextPollDelay(1, { retryAfterMs: -5 }), poll.POLL_BASE_INTERVAL_MS)
})

test('连续失败上限存在且为有限值（禁止无限轮询）', () => {
  assert.ok(Number.isInteger(poll.POLL_MAX_CONSECUTIVE_ERRORS))
  assert.ok(poll.POLL_MAX_CONSECUTIVE_ERRORS >= 3)
  assert.ok(poll.POLL_MAX_CONSECUTIVE_ERRORS <= 15)
})
