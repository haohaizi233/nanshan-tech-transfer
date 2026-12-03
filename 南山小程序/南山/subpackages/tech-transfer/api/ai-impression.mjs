export function recommendationCardPayload(message, card, position) {
  const recommendationId = message?.recommendationId
  if (!recommendationId || !['achievement', 'demand'].includes(card?.card_type) || !Number.isSafeInteger(card.id) || card.id < 1) {
    return null
  }
  return { recommendationId, targetType: card.card_type, targetId: card.id, position }
}

export function createImpressionTracker(report) {
  const visible = new Map()
  const attempts = new Map()
  const delivered = new Set()
  const pending = new Set()

  function schedule(node, entry, delay) {
    entry.timer = setTimeout(async () => {
      if (visible.get(node) !== entry || pending.has(entry.key) || delivered.has(entry.key)) return
      const count = attempts.get(entry.key) || 0
      if (count >= 2) return
      attempts.set(entry.key, count + 1)
      pending.add(entry.key)
      try {
        await report(entry.payload)
        delivered.add(entry.key)
      } catch {
        if (count === 0 && visible.get(node) === entry) schedule(node, entry, 1000)
      } finally {
        pending.delete(entry.key)
      }
    }, delay)
  }

  return {
    observe(node, payload, ratio) {
      const prior = visible.get(node)
      const key = payload && JSON.stringify([payload.recommendationId, payload.targetType, payload.targetId])
      if (key && ratio >= 0.5 && prior?.key === key) return
      if (prior) {
        clearTimeout(prior.timer)
        visible.delete(node)
      }
      if (!key || !(ratio >= 0.5) || delivered.has(key) || (attempts.get(key) || 0) >= 2) return
      const entry = { key, payload, timer: null }
      visible.set(node, entry)
      schedule(node, entry, 750)
    },
    pause() {
      for (const entry of visible.values()) clearTimeout(entry.timer)
      visible.clear()
    }
  }
}
