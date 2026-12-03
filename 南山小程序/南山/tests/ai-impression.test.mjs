import assert from 'node:assert/strict'
import test from 'node:test'
import { createImpressionTracker } from '../subpackages/tech-transfer/api/ai-impression.mjs'

const card = { recommendationId: 'rec-example', targetType: 'achievement', targetId: 12, position: 1 }

test('rechecks the account and page scope when the visibility timer fires', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const sent = []
  let currentAccount = 'first'
  const tracker = createImpressionTracker(async (payload) => sent.push(payload))
  tracker.observe('card', card, 1, () => currentAccount === 'first')
  currentAccount = 'second'
  t.mock.timers.tick(750)
  assert.deepEqual(sent, [])
})

test('counts only continuously visible cards and keeps deduplication after re-render', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const sent = []
  const tracker = createImpressionTracker(async (payload) => sent.push(payload))
  tracker.observe('node', card, 0.49)
  t.mock.timers.tick(1000)
  tracker.observe('node', card, 0.6)
  t.mock.timers.tick(749)
  tracker.observe('node', card, 0.2)
  t.mock.timers.tick(1000)
  assert.deepEqual(sent, [])

  tracker.observe('node', card, 0.6)
  t.mock.timers.tick(750)
  await Promise.resolve()
  tracker.pause()
  tracker.observe('rerendered', card, 1)
  t.mock.timers.tick(1000)
  assert.deepEqual(sent, [card])
})

test('retries a failed impression once and cancels pending visibility on pause', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let calls = 0
  const tracker = createImpressionTracker(async () => {
    calls += 1
    throw new Error('unavailable')
  })
  tracker.observe('node', card, 1)
  tracker.pause()
  t.mock.timers.tick(1000)
  assert.equal(calls, 0)
  tracker.observe('node', card, 1)
  t.mock.timers.tick(750)
  await Promise.resolve()
  t.mock.timers.tick(1000)
  await Promise.resolve()
  t.mock.timers.tick(3000)
  assert.equal(calls, 2)
})
