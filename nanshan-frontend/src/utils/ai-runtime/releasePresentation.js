/**
 * P10-R2：发布与实例同步状态映射（纯函数）。
 * 核心语义：HTTP 发布成功 ≠ 配置版本生成 ≠ 实例接收 ≠ 实例应用 ≠ 全部生效。
 * 无法从接口确认的阶段明确标"未知"，不推断成功。
 */
export function resolvePublishPhases(result, { online, applied, instances, hasChanges }) {
  const requestOk = Boolean(result)
  const version = result?.version ?? null
  const onlineRows = online || []
  const appliedRows = applied || []
  const failedRows = onlineRows.filter((row) => row.last_error)
  const unknownRows = onlineRows.filter((row) => !row.last_error && row.applied_version !== version)
  return {
    request: requestOk ? 'success' : 'idle',
    versionGenerated: version != null ? 'success' : requestOk ? 'unknown' : 'idle',
    instancesReceived: onlineRows.length ? 'success' : requestOk ? 'unknown' : 'idle',
    instancesApplied: appliedRows.length === onlineRows.length && onlineRows.length
      ? 'success'
      : failedRows.length ? 'partial' : unknownRows.length ? 'pending' : 'unknown',
    onlineCount: onlineRows.length,
    appliedCount: appliedRows.length,
    failedCount: failedRows.length,
    pendingCount: unknownRows.length,
    hasChanges: Boolean(hasChanges),
    summary: !requestOk
      ? '尚未发布'
      : !onlineRows.length
        ? `已生成版本 ${version ?? '未知'}；暂无在线实例上报，实例生效状态未知`
        : failedRows.length
          ? `已生成版本 ${version ?? '未知'}；${failedRows.length} 个实例加载异常，${appliedRows.length}/${onlineRows.length} 已生效`
          : unknownRows.length
            ? `已生成版本 ${version ?? '未知'}；${unknownRows.length} 个实例仍在同步`
            : `版本 ${version ?? '未知'} 已在 ${appliedRows.length}/${onlineRows.length} 个在线实例生效`,
  }
}

export function summarizeInstances(instances = []) {
  return instances.map((row) => ({
    role: row.role || row.id,
    pid: row.pid ?? null,
    state: !row.online ? 'offline' : row.last_error ? 'error' : row.applied_version ? 'applied' : 'syncing',
    detail: !row.online ? '离线' : row.last_error ? String(row.last_error).slice(0, 120) : row.applied_version ? `版本 ${row.applied_version}` : '等待同步',
  }))
}
