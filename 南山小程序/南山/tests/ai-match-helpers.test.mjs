import test from 'node:test'
import assert from 'node:assert/strict'
import {
  normalizeRecommendationCard,
  validateAiMatchPrompt,
} from '../subpackages/tech-transfer/utils/ai-match-helpers.mjs'

test('normalizeRecommendationCard extracts stable card fields and filters empty evidence', () => {
  const card = normalizeRecommendationCard({
    target_id: 42,
    target_type: 'achievement',
    title: '  AI 视觉质检系统  ',
    reason: '符合精密制造需求',
    org_name: '南山智造院',
    matchScore: 93.456,
    evidence: ['命中关键词: 视觉质检', '   ', '机构已认证'],
  })
  assert.deepEqual(card, {
    id: '42',
    targetType: 'achievement',
    title: 'AI 视觉质检系统',
    summary: '符合精密制造需求',
    orgName: '南山智造院',
    score: 93.46,
    evidence: ['命中关键词: 视觉质检', '机构已认证'],
  })
  assert.equal(normalizeRecommendationCard(null), null)
  assert.equal(normalizeRecommendationCard({ title: 'missing id' }), null)
})

test('validateAiMatchPrompt rejects blank and oversized inputs', () => {
  assert.equal(validateAiMatchPrompt('   ').ok, false)
  assert.equal(validateAiMatchPrompt('a'.repeat(501), 500).ok, false)
  const ok = validateAiMatchPrompt('  寻找固态电池电解质技术  ')
  assert.equal(ok.ok, true)
  assert.equal(ok.value, '寻找固态电池电解质技术')
})
