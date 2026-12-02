import test from 'node:test'
import assert from 'node:assert/strict'
import {
  formatCheckTime,
  formatMetricValue,
  resolveWechatCardState,
} from './opsLabels.js'

test('resolveWechatCardState distinguishes configured, enabled, unverified, healthy, and error states', () => {
  assert.equal(resolveWechatCardState({ configured: false, enabled: false }).tone, 'neutral')
  assert.equal(resolveWechatCardState({ configured: false, enabled: false }).label, '未配置')

  assert.equal(resolveWechatCardState({ configured: true, enabled: false }).tone, 'neutral')
  assert.equal(resolveWechatCardState({ configured: true, enabled: false }).label, '已配置未启用')

  assert.equal(
    resolveWechatCardState({ configured: true, enabled: true, health: { status: 'unverified' } }).tone,
    'info',
  )
  assert.equal(
    resolveWechatCardState({ configured: true, enabled: true, health: { status: 'unverified' } }).label,
    '已启用 · 待检测',
  )

  assert.equal(
    resolveWechatCardState({ configured: true, enabled: true, health: { status: 'healthy' } }).tone,
    'success',
  )

  assert.equal(
    resolveWechatCardState(
      { configured: true, enabled: true },
      { status: 'unavailable', errorCode: 'INVALID_SECRET' },
    ).tone,
    'danger',
  )

  assert.equal(
    resolveWechatCardState(
      { configured: true, enabled: true },
      { status: 'unavailable', errorCode: 'NETWORK_ERROR', message: '无法连接微信服务器' },
    ).tone,
    'warning',
  )

  assert.equal(resolveWechatCardState({ configured: true, enabled: true }, null, true).label, '检测中…')
})

test('formatMetricValue preserves real 0 and maps null/undefined to empty label', () => {
  assert.equal(formatMetricValue(null), '暂无统计数据')
  assert.equal(formatMetricValue(undefined), '暂无统计数据')
  assert.equal(formatMetricValue(0), '0')
  assert.equal(formatMetricValue(12), '12')
})

test('formatCheckTime restores timestamp cleanly and handles unverified state', () => {
  assert.equal(formatCheckTime(null), '尚未检测')
  assert.equal(formatCheckTime('2026-12-02T08:30:00+00:00'), '2026-12-02 08:30:00')
})
