import assert from 'node:assert/strict'
import { test } from 'node:test'
import { analyzeCredentialImpact } from '../src/utils/ai-runtime/credentialImpact.js'

const draftModels = [
  { id: 'm1', name: '线上模型 A', credential_ids: ['k1'] },
  { id: 'm2', name: '草稿模型 B', credential_ids: ['k1'] },
  { id: 'm3', name: '其他模型', credential_ids: ['k2'] },
]
const activeModels = [{ id: 'm1', name: '线上模型 A', credential_ids: ['k1'] }]

test('credential used by production model -> clear warning, not reversible', () => {
  const r = analyzeCredentialImpact({ id: 'k1' }, { draftModels, activeModels })
  assert.equal(r.inProduction, true)
  assert.deepEqual(r.activeUsers, ['线上模型 A'])
  assert.deepEqual(r.draftOnly, ['草稿模型 B'])
  assert.equal(r.reversible, false)
  assert.match(r.summary, /线上模型/)
})

test('credential only in draft -> no production impact', () => {
  const r = analyzeCredentialImpact({ id: 'k2' }, { draftModels, activeModels })
  assert.equal(r.inProduction, false)
  assert.deepEqual(r.draftUsers, ['其他模型'])
  assert.match(r.summary, /草稿模型/)
})

test('unreferenced credential -> safe empty result', () => {
  const r = analyzeCredentialImpact({ id: 'k9' }, { draftModels, activeModels })
  assert.equal(r.inProduction, false)
  assert.equal(r.draftUsers.length, 0)
  assert.match(r.summary, /没有模型引用/)
})

test('missing credential -> safe empty result', () => {
  const r = analyzeCredentialImpact(null, { draftModels, activeModels })
  assert.equal(r.inProduction, false)
  assert.equal(r.draftUsers.length, 0)
})
