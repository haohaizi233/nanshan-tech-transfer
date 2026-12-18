import assert from 'node:assert/strict'
import { test } from 'node:test'
import { resolveModelPresentationState, deriveOverview, PRESENTATION } from '../src/utils/ai-runtime/modelPresentation.js'
import { CONFIG_STATUS, VERIFY_STATUS, RUNTIME_STATUS } from '../src/utils/ai-runtime/modelStatus.js'

const status = (config, verify, runtime) => ({
  config: { key: config, label: config },
  verify: { key: verify, label: verify },
  runtime: { key: runtime, label: runtime },
})

test('realtime healthy + verified -> running with verified secondary', () => {
  const p = resolveModelPresentationState(status(CONFIG_STATUS.ACTIVE, VERIFY_STATUS.PASSED, RUNTIME_STATUS.HEALTHY))
  assert.equal(p.key, PRESENTATION.RUNNING)
  assert.equal(p.tone, 'success')
  assert.equal(p.secondary, '最近检测通过')
})

test('verified but not collected -> never claim production healthy', () => {
  const p = resolveModelPresentationState(status(CONFIG_STATUS.ACTIVE, VERIFY_STATUS.PASSED, RUNTIME_STATUS.NOT_COLLECTED))
  assert.equal(p.key, PRESENTATION.UNCOLLECTED)
  assert.notEqual(p.tone, 'success')
  assert.match(p.label, /暂无运行数据/)
})

test('not published -> 尚未上线, no runtime data implied', () => {
  const p = resolveModelPresentationState(status(CONFIG_STATUS.NOT_PUBLISHED, VERIFY_STATUS.UNTESTED, RUNTIME_STATUS.NOT_COLLECTED))
  assert.equal(p.key, PRESENTATION.NOT_LIVE)
  assert.equal(p.configLabel, '待发布')
})

test('draft disabled but still in production -> 待发布停用 with online note', () => {
  const p = resolveModelPresentationState(
    status(CONFIG_STATUS.PENDING_DISABLE, VERIFY_STATUS.PASSED, RUNTIME_STATUS.NOT_COLLECTED),
    { activeInUse: true },
  )
  assert.equal(p.key, PRESENTATION.ATTENTION)
  assert.equal(p.secondary, '线上仍在使用，发布后才会停止调用')
})

test('credential attention takes priority over healthy', () => {
  const p = resolveModelPresentationState(status(CONFIG_STATUS.ACTIVE, VERIFY_STATUS.PASSED, RUNTIME_STATUS.CREDENTIAL_ATTENTION))
  assert.equal(p.key, PRESENTATION.ATTENTION)
  assert.equal(p.tone, 'danger')
})

test('fallback and recovering are warned, not green', () => {
  assert.equal(resolveModelPresentationState(status(CONFIG_STATUS.ACTIVE, VERIFY_STATUS.PASSED, RUNTIME_STATUS.FALLBACK)).key, PRESENTATION.FALLBACK)
  assert.equal(resolveModelPresentationState(status(CONFIG_STATUS.ACTIVE, VERIFY_STATUS.PASSED, RUNTIME_STATUS.RECOVERING)).key, PRESENTATION.DEGRADED)
})

test('verify failure becomes secondary note; runtime truth preserved', () => {
  const p = resolveModelPresentationState(status(CONFIG_STATUS.ACTIVE, VERIFY_STATUS.FAILED, RUNTIME_STATUS.NOT_COLLECTED))
  assert.equal(p.label, '检测未通过')
  assert.equal(p.tone, 'danger')
})

test('stale verification -> need re-test', () => {
  const p = resolveModelPresentationState(status(CONFIG_STATUS.ACTIVE, VERIFY_STATUS.STALE, RUNTIME_STATUS.NOT_COLLECTED))
  assert.equal(p.secondary, '需要重新执行连接检测')
})

test('overview counts only real healthy; no fabricated percentage when uncollected', () => {
  const resolver = (m) => status(CONFIG_STATUS.ACTIVE, VERIFY_STATUS.PASSED, m.runtime)
  const overview = deriveOverview(
    [{ runtime: RUNTIME_STATUS.HEALTHY }, { runtime: RUNTIME_STATUS.NOT_COLLECTED }, { runtime: RUNTIME_STATUS.FALLBACK }],
    resolver,
  )
  assert.equal(overview.modelCount, 3)
  assert.equal(overview.healthy, 1)
  assert.equal(overview.uncollected, 1)
  assert.equal(overview.attention, 1)
  assert.equal(overview.healthPercent, null)
  assert.equal(deriveOverview([{ runtime: RUNTIME_STATUS.HEALTHY }], resolver).healthPercent, 100)
})
