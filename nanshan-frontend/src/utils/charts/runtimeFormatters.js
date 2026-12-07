/**
 * AI 运行态三态格式化工具（Phase P9-Chart-R1 Batch F）。
 * 严格区分：
 * - true  -> 正常（ok）
 * - false -> 已确认异常（danger）
 * - null / undefined / 未加载 -> 未检测（unknown）
 * - unknown / unavailable / not_configured / degraded -> 对应语义态
 */

import { isValidNonNegativeInteger } from './chartFormatters.js'

const SPECIAL_STATUS_MAP = {
  unknown: { text: '未检测', tone: 'unknown' },
  unavailable: { text: '暂不可用', tone: 'warn' },
  not_configured: { text: '未配置', tone: 'muted' },
  degraded: { text: '已降级', tone: 'warn' },
}

function formatTriStateBool(raw, { loaded = true, trueText = '正常', falseText = '异常' } = {}) {
  if (!loaded || raw === null || raw === undefined) {
    return { text: '未检测', tone: 'unknown' }
  }
  if (typeof raw === 'string') {
    const key = raw.trim().toLowerCase()
    if (key in SPECIAL_STATUS_MAP) {
      return SPECIAL_STATUS_MAP[key]
    }
    if (key === 'true' || key === 'ok' || key === 'alive' || key === 'ready') {
      return { text: trueText, tone: 'ok' }
    }
    if (key === 'false' || key === 'offline' || key === 'unreachable') {
      return { text: falseText, tone: 'danger' }
    }
  }
  if (raw === true) return { text: trueText, tone: 'ok' }
  if (raw === false) return { text: falseText, tone: 'danger' }
  return { text: '未检测', tone: 'unknown' }
}

function formatAgeSeconds(raw, { loaded = true } = {}) {
  if (!loaded || raw === null || raw === undefined) {
    return { text: '未检测', tone: 'unknown' }
  }
  if (typeof raw === 'number' && Number.isFinite(raw) && raw >= 0) {
    const sec = Math.round(raw)
    if (sec === 0) return { text: '0 秒', tone: 'ok' }
    return { text: `${sec} 秒`, tone: sec > 60 ? 'warn' : 'ok' }
  }
  return { text: '未检测', tone: 'unknown' }
}

export function formatRuntimeSnapshot(runtime, { loaded = true, error = false } = {}) {
  const effectiveLoaded = Boolean(loaded) && !error && Boolean(runtime && typeof runtime === 'object')
  const rt = effectiveLoaded ? runtime : {}

  const slots = rt.executionSlotsAvailable
  const slotsText = effectiveLoaded && isValidNonNegativeInteger(slots) ? `${slots}` : '未检测'
  const slotsTone = !effectiveLoaded || !isValidNonNegativeInteger(slots)
    ? 'unknown'
    : (slots > 0 ? 'ok' : 'warn')

  const evalRaw = rt.evaluationWorkerAlive
  let evalState
  if (!effectiveLoaded || evalRaw === null || evalRaw === undefined) {
    evalState = { text: '未检测', tone: 'unknown' }
  } else if (typeof evalRaw === 'string' && evalRaw.trim().toLowerCase() in SPECIAL_STATUS_MAP) {
    evalState = SPECIAL_STATUS_MAP[evalRaw.trim().toLowerCase()]
  } else {
    evalState = formatTriStateBool(evalRaw, { loaded: true, trueText: '存活', falseText: '离线' })
  }

  return [
    {
      key: 'aiChatReady',
      label: 'AI 对话就绪',
      ...formatTriStateBool(rt.readiness?.aiChatReady, { loaded: effectiveLoaded, trueText: '是', falseText: '未就绪' }),
    },
    {
      key: 'agentReachable',
      label: 'Agent 可达',
      ...formatTriStateBool(rt.agentReachable, { loaded: effectiveLoaded, trueText: '正常', falseText: '不可达' }),
    },
    {
      key: 'chatWorkerAlive',
      label: 'Chat Worker',
      ...formatTriStateBool(rt.chatWorkerAlive, { loaded: effectiveLoaded, trueText: '存活', falseText: '离线' }),
    },
    {
      key: 'chatWorkerHeartbeatFresh',
      label: 'Worker 心跳',
      ...formatTriStateBool(rt.chatWorkerHeartbeatFresh, { loaded: effectiveLoaded, trueText: '新鲜', falseText: '超时' }),
    },
    {
      key: 'executionSlotsAvailable',
      label: '可用执行槽位',
      text: slotsText,
      tone: slotsTone,
    },
    {
      key: 'oldestQueuedTaskAgeSeconds',
      label: '排队任务年龄',
      ...formatAgeSeconds(rt.oldestQueuedTaskAgeSeconds, { loaded: effectiveLoaded }),
    },
    {
      key: 'oldestRunningTaskAgeSeconds',
      label: '运行任务年龄',
      ...formatAgeSeconds(rt.oldestRunningTaskAgeSeconds, { loaded: effectiveLoaded }),
    },
    {
      key: 'evaluationWorkerAlive',
      label: '评估 Worker',
      ...evalState,
    },
  ]
}
