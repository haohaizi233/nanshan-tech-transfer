/**
 * 配置发布与回滚（含实例同步进度）。
 *
 * 流程契约（与后端 admin.publish 一致）：
 *   校验草稿（draft/validate）→ Step-up（admin_ai_runtime_publish）→ 发布 → 轮询实例生效进度。
 * 回滚复用同一发布通道（target 为历史版本号，purpose 为 admin_ai_runtime_rollback）。
 */

import { computed, shallowRef } from 'vue'
import { requestAdminStepUp } from '../../utils/adminStepUp'
import { AI_RUNTIME_BASE } from './useAiRuntimeConfig.js'

const SYNC_TICK_MS = 1000
const SYNC_MAX_TICKS = 8

export function useAiRuntimePublish({ config, actions, requests }) {
  const versions = shallowRef([])
  const instances = shallowRef([])
  let syncTimer
  let mounted = true

  const online = computed(() => instances.value.filter((row) => row.online))
  const applied = computed(() => online.value.filter(
    (row) => !row.last_error && row.applied_version === config.activeVersion.value,
  ))
  const syncDone = computed(() => online.value.length > 0 && online.value.every(
    (row) => row.applied_version === config.activeVersion.value && !row.last_error,
  ))

  async function loadVersions() {
    const rows = await (requests || config.requests).createChannel('versions').run(`${AI_RUNTIME_BASE}/versions`, {
      skipErrorToast: true,
    })
    if (rows && mounted) versions.value = rows
    return rows
  }

  async function loadInstances() {
    const rows = await (requests || config.requests).createChannel('instances').run(`${AI_RUNTIME_BASE}/instances`, {
      skipErrorToast: true,
    })
    if (rows && mounted) instances.value = rows
    return rows
  }

  async function validateDraft() {
    return config.requests.createChannel('write').run(`${AI_RUNTIME_BASE}/draft/validate`, {
      method: 'POST',
      body: { revision: config.revision.value },
      skipErrorToast: true,
    })
  }

  async function confirmed(path, purpose, target, description) {
    const body = {
      revision: config.revision.value,
      expectedActiveVersion: config.activeVersion.value,
    }
    const { stepUpGrant } = await requestAdminStepUp({
      purpose,
      targetResource: target,
      description,
      requestPayload: body,
    })
    if (!mounted) return null
    return config.requests.createChannel('write').run(`${AI_RUNTIME_BASE}${path}`, {
      method: 'POST',
      headers: { 'X-Step-Up-Grant': stepUpGrant },
      body,
      skipErrorToast: true,
    })
  }

  /** 发布草稿：先校验，再 Step-up 发布，最后跟踪实例同步 */
  async function publishDraft() {
    const validated = await validateDraft()
    if (!validated) return null
    const result = await confirmed(
      '/draft/publish',
      'admin_ai_runtime_publish',
      'draft',
      '确认将已保存的草稿发布到线上？发布后所有在线实例将热加载新配置。',
    )
    if (result) {
      await config.refresh()
      trackSync(result.version)
    }
    return result
  }

  /** 回滚到历史版本 */
  async function rollbackTo(version) {
    const result = await confirmed(
      `/versions/${version.id}/rollback`,
      'admin_ai_runtime_rollback',
      String(version.id),
      `确认将历史版本 ${version.id} 发布为新版本？当前草稿将被该版本内容覆盖。`,
    )
    if (result) {
      await config.refresh()
      trackSync(result.version)
    }
    return result
  }

  /** 发布后短暂轮询实例生效进度（8 秒内每秒一次；页面隐藏时暂停） */
  function trackSync(version) {
    clearTimeout(syncTimer)
    let checks = 0
    const tick = async () => {
      if (!mounted || typeof document !== 'undefined' && document.hidden) return
      try {
        await loadInstances()
        if (online.value.length && online.value.every((row) => row.applied_version === version && !row.last_error)) return
      } catch {
        if (mounted) actions.fail('暂时无法读取实例状态')
      }
      if (mounted && ++checks < SYNC_MAX_TICKS) syncTimer = setTimeout(tick, SYNC_TICK_MS)
    }
    syncTimer = setTimeout(tick, SYNC_TICK_MS)
  }

  function dispose() {
    mounted = false
    clearTimeout(syncTimer)
  }

  return {
    versions,
    instances,
    online,
    applied,
    syncDone,
    loadVersions,
    loadInstances,
    validateDraft,
    publishDraft,
    rollbackTo,
    trackSync,
    dispose,
    actions,
  }
}
