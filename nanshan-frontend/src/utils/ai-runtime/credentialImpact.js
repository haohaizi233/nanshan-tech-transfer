/**
 * P10-R2：密钥撤销/更换前的真实依赖分析（纯函数）。
 * 只基于草稿与线上配置计算，不臆测后端未提供的信息。
 */
export function analyzeCredentialImpact(credential, { draftModels = [], activeModels = [] } = {}) {
  const id = credential?.id
  const draftUsers = draftModels.filter((m) => (m.credential_ids || []).includes(id))
  const activeUsers = activeModels.filter((m) => (m.credential_ids || []).includes(id))
  const activeIds = new Set(activeModels.map((m) => m.id))
  const inProduction = activeUsers.length > 0
  const draftOnly = draftUsers.filter((m) => !activeIds.has(m.id)).map((m) => m.name)
  return {
    draftUsers: draftUsers.map((m) => m.name),
    activeUsers: activeUsers.map((m) => m.name),
    inProduction,
    draftOnly,
    reversible: false, // 撤销不可直接逆转；需重新登记密钥
    summary: inProduction
      ? `该密钥被 ${activeUsers.length} 个线上模型使用，撤销后这些模型将失去可用密钥，需重新登记并发布。`
      : draftUsers.length
        ? `该密钥被 ${draftUsers.length} 个草稿模型使用，尚未发布到线上；撤销后需重新选择密钥。`
        : '当前没有模型引用该密钥，撤销不影响现有配置。',
  }
}
