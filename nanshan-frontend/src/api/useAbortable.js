import { onBeforeUnmount, onDeactivated, ref } from 'vue'
import { api, getSessionGeneration } from './client'

export function isAbortedError(err) {
  return Boolean(err && err.name === 'AbortError')
}

export function isTimeoutError(err) {
  return Boolean(err && err.name === 'TimeoutError')
}

// 可取消的 API 请求 composable：
// - 支持多独立通道 createChannel()，避免详情/选项/列表请求互相取消
// - 每次 run() / runBatch() 自动取消同一通道的上一次在途请求，并追踪请求代次与会话代次
// - runDetailed() 明确区分 ok / aborted / stale / timeout / error，避免业务 null 与取消混淆
// - 组件卸载时（以及可选停用时）自动取消在途请求
export function useAbortable({ abortOnDeactivate = false } = {}) {
  const channels = new Map()
  let disposed = false

  function getChannelState(channelName = 'default') {
    let state = channels.get(channelName)
    if (!state) {
      state = { controller: ref(null), seq: 0 }
      channels.set(channelName, state)
    }
    return state
  }

  function abort(channelName) {
    if (channelName !== undefined) {
      const state = channels.get(channelName)
      if (state) {
        state.seq += 1
        if (state.controller.value) {
          state.controller.value.abort()
          state.controller.value = null
        }
      }
      return
    }
    for (const state of channels.values()) {
      state.seq += 1
      if (state.controller.value) {
        state.controller.value.abort()
        state.controller.value = null
      }
    }
  }

  async function runWithSignal(signal, path, options) {
    try {
      return await api(path, { ...options, signal })
    } catch (err) {
      if (isAbortedError(err)) {
        return null
      }
      throw err
    }
  }

  async function runOnChannel(channelName, path, options) {
    if (disposed) return null
    const state = getChannelState(channelName)
    if (state.controller.value) {
      state.controller.value.abort()
      state.controller.value = null
    }
    const seq = ++state.seq
    const startSessionGen = getSessionGeneration()
    const ac = new AbortController()
    state.controller.value = ac
    try {
      const result = await runWithSignal(ac.signal, path, options)
      if (disposed || seq !== state.seq || startSessionGen !== getSessionGeneration()) {
        return null
      }
      return result
    } finally {
      if (state.controller.value === ac) {
        state.controller.value = null
      }
    }
  }

  async function runDetailedOnChannel(channelName, path, options) {
    if (disposed) {
      return { status: 'stale', data: null, error: null, seq: 0 }
    }
    const state = getChannelState(channelName)
    if (state.controller.value) {
      state.controller.value.abort()
      state.controller.value = null
    }
    const seq = ++state.seq
    const startSessionGen = getSessionGeneration()
    const ac = new AbortController()
    state.controller.value = ac
    try {
      const data = await api(path, { ...options, signal: ac.signal })
      if (disposed || seq !== state.seq || startSessionGen !== getSessionGeneration()) {
        return { status: 'stale', data: null, error: null, seq }
      }
      return { status: 'ok', data, error: null, seq }
    } catch (err) {
      if (isAbortedError(err)) {
        return { status: 'aborted', data: null, error: err, seq }
      }
      if (disposed || seq !== state.seq || startSessionGen !== getSessionGeneration() || err?.code === 'STALE_SESSION') {
        return { status: 'stale', data: null, error: err, seq }
      }
      if (isTimeoutError(err)) {
        return { status: 'timeout', data: null, error: err, seq }
      }
      return { status: 'error', data: null, error: err, seq }
    } finally {
      if (state.controller.value === ac) {
        state.controller.value = null
      }
    }
  }

  async function runBatchOnChannel(channelName, fn) {
    if (disposed) return null
    const state = getChannelState(channelName)
    if (state.controller.value) {
      state.controller.value.abort()
      state.controller.value = null
    }
    const seq = ++state.seq
    const startSessionGen = getSessionGeneration()
    const ac = new AbortController()
    state.controller.value = ac
    const batchRun = (path, options) => runWithSignal(ac.signal, path, options)
    try {
      const result = await fn(batchRun, {
        signal: ac.signal,
        seq,
        isCurrent: () => !disposed && seq === state.seq && startSessionGen === getSessionGeneration(),
      })
      if (disposed || seq !== state.seq || startSessionGen !== getSessionGeneration()) {
        return null
      }
      return result
    } finally {
      if (state.controller.value === ac) {
        state.controller.value = null
      }
    }
  }

  function createChannel(channelName = 'default') {
    return {
      run: (path, options) => runOnChannel(channelName, path, options),
      runDetailed: (path, options) => runDetailedOnChannel(channelName, path, options),
      runBatch: (fn) => runBatchOnChannel(channelName, fn),
      abort: () => abort(channelName),
      nextSeq: () => {
        const state = getChannelState(channelName)
        return ++state.seq
      },
      isLatest: (seq) => {
        const state = getChannelState(channelName)
        return !disposed && seq === state.seq
      },
    }
  }

  if (abortOnDeactivate) {
    onDeactivated(() => abort())
  }

  onBeforeUnmount(() => {
    disposed = true
    abort()
  })

  return {
    run: (path, options) => runOnChannel('default', path, options),
    runDetailed: (path, options) => runDetailedOnChannel('default', path, options),
    runBatch: (fn) => runBatchOnChannel('default', fn),
    abort,
    createChannel,
    nextSeq: () => {
      const state = getChannelState('default')
      return ++state.seq
    },
    isLatest: (seq) => {
      const state = getChannelState('default')
      return !disposed && seq === state.seq
    },
    isAbortedError,
    isTimeoutError,
  }
}
