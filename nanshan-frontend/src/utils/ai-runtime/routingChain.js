/**
 * P10-R2：业务策略调用链视图模型（纯函数）。
 * 只表达"配置顺序"，不伪造请求流、成功率或切换次数。
 */
export function buildRoutingChain(scene, route, { modelById = () => null, providerById = () => null } = {}) {
  const targets = route?.targets || []
  return {
    scene: scene?.label || scene?.code || '',
    description: scene?.description || '',
    internalOnly: Boolean(scene?.internalOnly),
    nodes: [
      { kind: 'entry', label: '入口', name: '业务请求', sub: scene?.code || '' },
      ...targets.map((id, index) => {
        const model = modelById(id)
        const provider = model ? providerById(model.provider_id) : null
        return {
          kind: 'model',
          label: index === 0 ? '首选' : `备用 ${index}`,
          name: model?.name || id,
          sub: provider?.name || '',
        }
      }),
    ],
    failover: Boolean(route?.automatic_failover),
    configured: targets.length,
    note: '上图表示配置的调用顺序，不代表实时请求已实际经过这些节点。',
  }
}
