/**
 * ai-match.vue 对话轮次与卡片状态纯逻辑辅助函数（双端 H5 / 微信小程序通用）。
 */

export function createTurnId() {
  return 'ai_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 12)
}

export function isActiveRequestContext({
  alive = true,
  visible = true,
  scope = '',
  currentScope = '',
  generation = 0,
  currentGeneration = 0,
} = {}) {
  return Boolean(alive && visible && scope === currentScope && generation === currentGeneration)
}

export function mapCardList(cards, mapCardFn) {
  if (!Array.isArray(cards)) return []
  return cards.map((card) => (typeof mapCardFn === 'function' ? mapCardFn(card) : { ...card }))
}

export function normalizeHistoryMessages(messages, mapCardFn) {
  if (!Array.isArray(messages)) return []
  return messages.map((msg) => {
    const cards = Array.isArray(msg.cards) ? mapCardList(msg.cards, mapCardFn) : null
    return {
      ...msg,
      cards,
    }
  })
}

export function normalizeRecommendationCard(raw) {
  if (!raw || typeof raw !== 'object') {
    return null
  }
  const targetType = raw.targetType || raw.target_type || (raw.demandId ? 'demand' : 'achievement')
  const id = raw.id ?? raw.targetId ?? raw.target_id ?? null
  if (id === null || id === undefined || id === '') {
    return null
  }
  const scoreRaw = Number(raw.score ?? raw.matchScore ?? 0)
  const score = Number.isFinite(scoreRaw) ? Math.max(0, Math.min(100, Math.round(scoreRaw * 100) / 100)) : 0
  const evidence = Array.isArray(raw.evidence)
    ? raw.evidence.filter((item) => typeof item === 'string' && item.trim())
    : []

  return {
    id: String(id),
    targetType,
    title: String(raw.title || raw.name || '未命名推荐项').trim(),
    summary: String(raw.summary || raw.reason || '').trim(),
    orgName: String(raw.orgName || raw.org_name || '').trim(),
    score,
    evidence,
  }
}

export function validateAiMatchPrompt(text, maxLength = 500) {
  const cleaned = String(text || '').trim()
  if (!cleaned) {
    return { ok: false, reason: '请输入检索需求或技术关键词', value: '' }
  }
  if (cleaned.length > maxLength) {
    return { ok: false, reason: `输入内容不能超过 ${maxLength} 字`, value: cleaned.slice(0, maxLength) }
  }
  return { ok: true, reason: '', value: cleaned }
}
