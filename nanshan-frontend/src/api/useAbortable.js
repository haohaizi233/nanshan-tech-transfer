import { onBeforeUnmount, ref } from 'vue'
import { api } from './client'

// 可取消的 API 请求 composable：
// - 每次 run() / runBatch() 自动取消上一次在途请求或批次，避免快速导航时旧响应覆盖新状态
// - runBatch(fn) 为同一批次内的并发请求（如 Promise.all）共享同一个 AbortController，互不取消
// - 组件卸载时自动取消在途请求
// - 被取消的请求 resolve 为 null（不抛错），调用方据此跳过状态写入
export function useAbortable() {
  const controller = ref(null)

  function abort() {
    if (controller.value) {
      controller.value.abort()
      controller.value = null
    }
  }

  async function runWithSignal(signal, path, options) {
    try {
      return await api(path, { ...options, signal })
    } catch (err) {
      if (err && err.name === 'AbortError') {
        return null
      }
      throw err
    }
  }

  async function run(path, options) {
    abort()
    const ac = new AbortController()
    controller.value = ac
    try {
      return await runWithSignal(ac.signal, path, options)
    } finally {
      if (controller.value === ac) {
        controller.value = null
      }
    }
  }

  async function runBatch(fn) {
    abort()
    const ac = new AbortController()
    controller.value = ac
    const batchRun = (path, options) => runWithSignal(ac.signal, path, options)
    try {
      return await fn(batchRun)
    } finally {
      if (controller.value === ac) {
        controller.value = null
      }
    }
  }

  onBeforeUnmount(abort)

  return { run, runBatch, abort }
}
