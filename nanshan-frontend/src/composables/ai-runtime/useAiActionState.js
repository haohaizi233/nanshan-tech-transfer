/**
 * AI 管理页共享的「行动状态机」：busy / message / error 三态互斥展示。
 * 错误文案统一走 runtimeErrorMessages（后端 category → 可操作中文），
 * 未知错误走兜底，不把原始技术串直接抛给管理员。
 */

import { ref, shallowRef } from 'vue'
import { errorMeta, formatRetryAfter } from '../../utils/ai-runtime/runtimeErrorMessages.js'

export function useAiActionState() {
  const busy = ref(false)
  const message = shallowRef('')
  const error = shallowRef('')
  let mounted = true

  function clear() {
    message.value = ''
    error.value = ''
  }

  function toMessage(err) {
    const category = err?.details?.category
    if (category) {
      const meta = errorMeta(category)
      const retry = err?.details?.retryAfter ? ` ${formatRetryAfter(err.details.retryAfter)}` : ''
      return `${meta.summary}${retry}`.trim()
    }
    return err?.message || '操作未完成，请稍后重试'
  }

  /** 顺序执行一个写操作；重入时直接忽略（防连点） */
  async function run(fn) {
    if (busy.value || !mounted) return undefined
    busy.value = true
    clear()
    try {
      return await fn()
    } catch (err) {
      if (mounted && !err?.cancelled && err?.name !== 'AbortError') {
        error.value = toMessage(err)
      }
      return undefined
    } finally {
      if (mounted) busy.value = false
    }
  }

  function notify(text) {
    if (mounted) message.value = text
  }

  function fail(text) {
    if (mounted) error.value = text
  }

  function dispose() {
    mounted = false
  }

  return { busy, message, error, run, notify, fail, clear, dispose }
}
