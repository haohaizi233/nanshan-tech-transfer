import test from 'node:test'
import assert from 'node:assert/strict'
import { DETAIL_KEY_LABELS, formatDetailKey, formatDetailValue } from './opsLabels.js'

test('formatDetailKey maps known keys to Chinese and falls back cleanly', () => {
  assert.equal(formatDetailKey('templateId'), '短信模板 ID')
  assert.equal(formatDetailKey('chatWorkerHeartbeatFresh'), '心跳正常')
  assert.equal(formatDetailKey('customMetric'), 'customMetric')
  assert.ok(Object.keys(DETAIL_KEY_LABELS).length >= 30)
})

test('formatDetailValue formats booleans, empty values, and status enums', () => {
  assert.equal(formatDetailValue(true), '是')
  assert.equal(formatDetailValue(false), '否')
  assert.equal(formatDetailValue(null), '—')
  assert.equal(formatDetailValue(undefined), '—')
  assert.equal(formatDetailValue(''), '—')
  assert.equal(formatDetailValue('local'), '本地存储')
  assert.equal(formatDetailValue('unknown'), '未知')
  assert.equal(formatDetailValue('alive'), '运行中')
  assert.equal(formatDetailValue('stale'), '停滞')
  assert.equal(formatDetailValue(587), '587')
})
