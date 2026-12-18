/**
 * AI 管理页共享的「行动状态机」：busy / message / error 三态互斥展示。
 * 错误文案统一走 runtimeErrorMessages（后端 category → 可操作中文），
 * 未知错误走兜底，不把原始技术串直接抛给管理员。
 *
 * P10-R2：新增操作级 key 状态（isBusy(key) / runKey(key, fn)），用于把
 * "检测单个模型" 与 "保存草稿/发布" 解耦；全局 busy 保留用于写操作串行化，
 * 不破坏 revision 乐观锁与发布期间的写保护。
 */

import { ref, shallowRef } from 'vue'
import { errorMeta, formatRetryAfter } from '../../utils/ai-runtime/runtimeErrorMessages.js'

export function useAiActionState() {
  const busy = ref(false)
  const message = shallowRef('')
  const error = shallowRef('')
  const keyedBusy = ref(new Set())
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

  /**
   * 操作级状态键（例如 model:probe:<id>）：只读/独立操作可并行，
   * 但仍受全局 busy 约束——避免与草稿写操作 / 发布产生 revision 冲突。
   */
  function isBusy(key) {
    return keyedBusy.value.has(key)
  }

  async function runKey(key, fn) {
    if (!mounted || busy.value || keyedBusy.value.has(key)) return undefined
    const next = new Set(keyedBusy.value)
    next.add(key)
    keyedBusy.value = next
    try {
      return await fn()
    } catch (err) {
      if (mounted && !err?.cancelled && err?.name !== 'AbortError') {
        error.value = toMessage(err)
      }
      return undefined
    } finally {
      if (mounted) {
        const cleaned = new Set(keyedBusy.value)
        cleaned.delete(key)
        keyedBusy.value = cleaned
      }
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
    keyedBusy.value = new Set()
  }

  return { busy, message, error, keyedBusy, run, isBusy, runKey, notify, fail, clear, dispose }
}
