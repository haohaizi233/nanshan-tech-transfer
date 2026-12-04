/**
 * Achievement metadata labels, status options, and formatting helpers.
 */
export const ACHIEVEMENT_STATUS_OPTIONS = [
  { value: 'draft', label: '草稿' },
  { value: 'pending_review', label: '待审核' },
  { value: 'published', label: '已发布' },
  { value: 'offline', label: '已下架' },
  { value: 'rejected', label: '已驳回' },
]

export const ACHIEVEMENT_MATURITY_LABELS = {
  '01_idea': '概念阶段',
  '02_lab': '实验室验证',
  '03_pilot_ready': '可中试',
  '04_pilot_done': '中试完成',
  '05_mass_ready': '量产准备',
}

export function useAchievementMeta() {
  const statusOptions = ACHIEVEMENT_STATUS_OPTIONS
  const maturityLabels = ACHIEVEMENT_MATURITY_LABELS

  function maturityLabel(value) {
    return maturityLabels[value] || value || '-'
  }

  function statusLabel(value) {
    const hit = statusOptions.find((item) => item.value === value)
    return hit ? hit.label : value || '-'
  }

  return {
    statusOptions,
    maturityLabels,
    maturityLabel,
    statusLabel,
  }
}
