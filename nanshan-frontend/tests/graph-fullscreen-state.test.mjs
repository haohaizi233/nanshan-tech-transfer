import test from 'node:test'
import assert from 'node:assert/strict'
import { useGraphFullscreen } from '../src/composables/knowledge-graph/useGraphFullscreen.js'

// 极简 document 桩：验证 useGraphFullscreen 的单一数据源与 Esc 同步
function createDocumentStub() {
  const listeners = new Map()
  const doc = {
    fullscreenElement: null,
    exitFullscreenCalls: 0,
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set())
      listeners.get(type).add(fn)
    },
    removeEventListener(type, fn) {
      listeners.get(type)?.delete(fn)
    },
    emit(type) {
      for (const fn of listeners.get(type) || []) fn()
    },
    async exitFullscreen() {
      doc.exitFullscreenCalls += 1
      doc.fullscreenElement = null
      doc.emit('fullscreenchange')
    },
    listenerCount(type) {
      return listeners.get(type)?.size || 0
    },
  }
  return doc
}

test('useGraphFullscreen keeps a single source of truth and syncs on Esc', async () => {
  const doc = createDocumentStub()
  globalThis.document = doc
  const el = {
    requestFullscreenCalls: 0,
    async requestFullscreen() {
      el.requestFullscreenCalls += 1
      doc.fullscreenElement = el
      doc.emit('fullscreenchange')
    },
  }
  const changed = []
  const fs = useGraphFullscreen({ value: el }, { onChange: (active) => changed.push(active) })

  assert.equal(fs.isFullscreen.value, false)
  assert.equal(await fs.request(), true)
  assert.equal(fs.isFullscreen.value, true)
  assert.deepEqual(changed, [true])

  // 浏览器按 Esc 退出：fullscreenchange 同步，按钮状态不漂移
  doc.fullscreenElement = null
  doc.emit('fullscreenchange')
  assert.equal(fs.isFullscreen.value, false)
  assert.deepEqual(changed, [true, false])

  // 连续进入与退出
  await fs.toggle()
  assert.equal(fs.isFullscreen.value, true)
  await fs.toggle()
  assert.equal(fs.isFullscreen.value, false)

  // 失败路径：不吞异常，给出提示并保持真实状态
  el.requestFullscreen = async () => {
    const err = new Error('denied')
    err.name = 'NotAllowedError'
    throw err
  }
  assert.equal(await fs.request(), false)
  assert.equal(fs.isFullscreen.value, false)
  assert.match(fs.error.value, /全屏/)

  // fullscreenerror 事件同步
  doc.emit('fullscreenerror')
  assert.equal(fs.isFullscreen.value, false)

  // 清理监听
  fs.dispose()
  assert.equal(doc.listenerCount('fullscreenchange'), 0)
  assert.equal(doc.listenerCount('fullscreenerror'), 0)

  delete globalThis.document
})

test('useGraphFullscreen exits workspace fullscreen on deactivate', async () => {
  const doc = createDocumentStub()
  globalThis.document = doc
  const el = {
    async requestFullscreen() {
      doc.fullscreenElement = el
      doc.emit('fullscreenchange')
    },
  }
  const fs = useGraphFullscreen({ value: el })
  await fs.request()
  assert.equal(fs.isFullscreen.value, true)

  fs.deactivate()
  assert.equal(fs.isFullscreen.value, false)
  // deactivate 触发真实浏览器退出
  await new Promise((r) => setTimeout(r, 10))
  assert.equal(doc.fullscreenElement, null)
  fs.dispose()
  delete globalThis.document
})
