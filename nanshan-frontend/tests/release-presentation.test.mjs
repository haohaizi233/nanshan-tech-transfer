import assert from 'node:assert/strict'
import { test } from 'node:test'
import { resolvePublishPhases, summarizeInstances } from '../src/utils/ai-runtime/releasePresentation.js'

test('HTTP success with no instances -> applied state unknown, no fabricated success', () => {
  const r = resolvePublishPhases({ version: 5 }, { online: [], applied: [], hasChanges: false })
  assert.equal(r.instancesApplied, 'unknown')
  assert.match(r.summary, /状态未知/)
})

test('all instances applied -> success', () => {
  const online = [{ id: 'a' }, { id: 'b' }]
  const r = resolvePublishPhases({ version: 5 }, { online, applied: online, hasChanges: false })
  assert.equal(r.instancesApplied, 'success')
  assert.equal(r.appliedCount, 2)
})

test('partial failure -> partial with failed count', () => {
  const online = [{ id: 'a', last_error: 'timeout' }, { id: 'b' }]
  const r = resolvePublishPhases({ version: 5 }, { online, applied: [online[1]], hasChanges: false })
  assert.equal(r.instancesApplied, 'partial')
  assert.equal(r.failedCount, 1)
})

test('still syncing -> pending', () => {
  const r = resolvePublishPhases({ version: 5 }, { online: [{ id: 'a' }], applied: [], hasChanges: false })
  assert.equal(r.instancesApplied, 'pending')
})

test('instance summary states', () => {
  const rows = summarizeInstances([
    { role: 'api', online: true, applied_version: 5, pid: 1 },
    { role: 'chat', online: true, last_error: 'boom', pid: 2 },
    { role: 'eval', online: false },
  ])
  assert.deepEqual(rows.map((r) => r.state), ['applied', 'error', 'offline'])
})
