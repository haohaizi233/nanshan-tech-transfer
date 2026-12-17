/**
 * 实时运行健康（/health/realtime）与运行事件。
 *
 * 数据口径：只信任真实采集的熔断器状态与可用密钥计数；
 * 「连接检测通过」不等价于「当前生产服务正常」，历史成功率也不直接等于实时健康。
 */

import { shallowRef } from 'vue'
import { AI_RUNTIME_BASE } from './useAiRuntimeConfig.js'

const POLL_MS = 30_000

export function useAiRuntimeHealth({ config }) {
  const realtime = shallowRef(null)
  const events = shallowRef([])
  let pollTimer
  let mounted = true

  async function loadRealtime() {
    const data = await config.requests.createChannel('health').run(`${AI_RUNTIME_BASE}/health/realtime`, {
      skipErrorToast: true,
    })
    if (data && mounted) realtime.value = data
    return data
  }

  async function loadEvents({ limit = 20 } = {}) {
    const data = await config.requests.createChannel('events').run(`${AI_RUNTIME_BASE}/events?limit=${limit}`, {
      skipErrorToast: true,
    })
    const rows = Array.isArray(data) ? data : data?.items || []
    if (mounted) events.value = rows
    return rows
  }

  /** /health/realtime 的模型行（可能不存在 = 尚未采集） */
  function rowFor(modelId) {
    return realtime.value?.models?.find((item) => item.modelId === modelId) || null
  }

  function startPolling(intervalMs = POLL_MS) {
    stopPolling()
    pollTimer = setInterval(() => {
      if (!mounted || (typeof document !== 'undefined' && document.hidden)) return
      loadRealtime().catch(() => {})
    }, intervalMs)
  }

  function stopPolling() {
    clearInterval(pollTimer)
    pollTimer = null
  }

  function dispose() {
    mounted = false
    stopPolling()
  }

  return { realtime, events, loadRealtime, loadEvents, rowFor, startPolling, stopPolling, dispose }
}
