/**
 * AI API —— 需求匹配（同步）+ 成果评估（异步任务）+ 自然语言对话
 *
 * 需求匹配 / 对话：同步经后端转发到 nanshan-ai-agent，直接返回成果卡片。
 * 成果评估：任务排队制——创建 202 queued / 去重命中 200；结果仅由 worker 写入，
 * 前端轮询展示，无 worker 时任务保持 queued（无假数据回填）。
 * 任务状态机：queued → running → succeeded | failed；queued 超时会被服务端
 * 清理并对外返回 stale 终态（前端展示"排队超时"，可重新发起）。
 * 提交走 WAL（ai-eval-wal.mjs）：先落本地意图再发请求，切页/杀进程后可恢复。
 * 轮询：2s 间隔，120s 上限；到期仍未终态由前端兜底转 stale，不会永远"排队中"。
 *
 * 运行时开关：AI_FEATURE_ENABLED=false 时本模块拒绝发起请求，
 * 页面与函数保留，后续打开开关即可恢复。
 */

import { apiRequest } from './client.js'
import { clearQueueState } from './ai-chat-queue.mjs'
import { clearTurns } from './ai-chat-wal.mjs'
import { loadActiveEval, saveEvalTask } from './ai-eval-wal.mjs'
import { getPageStateScope } from './page-state-cache.mjs'
import { AI_FEATURE_ENABLED } from '../../../config/feature-flags.js'

/** 任务处于未终态时前端轮询参数 */
export const POLL_INTERVAL_MS = 2000
export const POLL_MAX_MS = 120000

/** E5: AI 对话/匹配同步链路最长等待（与后端 MAX_REQUEST_SECONDS=60s 对齐，留 10s 余量） */
export const AI_CHAT_TIMEOUT_MS = 70000

export function isTerminalStatus(status) {
  return status === 'succeeded' || status === 'failed' || status === 'stale'
}

export function assertAiRuntimeEnabled() {
  if (AI_FEATURE_ENABLED) return
  const err = new Error('该功能即将开放')
  err.code = 'AI_DISABLED'
  throw err
}

// ── 需求匹配 ──────────────────────────────────────────────────

/**
 * 需求-成果匹配（同步）：把指定需求当成一次成果检索，返回命中的成果卡片。
 * 后端做角色校验（仅需求所有者）与状态校验（仅 published/matched），
 * 命中成果由 ai-agent 侧 status='published' 过滤，与前端成果列表可见集合一致。
 * @returns {Promise<{demandId, demandTitle, intent, agentMessage, cards:Array}>}
 */
export async function matchDemand(demandId) {
  assertAiRuntimeEnabled()
  return apiRequest('POST', '/ai/match', null, { demandId }, { timeout: AI_CHAT_TIMEOUT_MS })
}

// ── 成果评估 ──────────────────────────────────────────────────

/**
 * 发起成果四维评估任务（去重：同成果 10 分钟内未终态任务直接复用）
 * @returns {Promise<{taskId:number, status:string}>}
 */
export async function createEvaluationTask(achievementId) {
  assertAiRuntimeEnabled()
  return apiRequest('POST', '/ai/evaluation-tasks', null, { achievementId })
}

/**
 * WAL 恢复：补发一个"已记录意图但未拿到 taskId"的评估提交（切页/请求中断场景）。
 * 服务端同成果 10 分钟去重，重复补发幂等。返回恢复后的任务视图，无可恢复记录返回 null。
 * @returns {Promise<{taskId:number, status:string}|null>}
 */
export async function resumeEvaluationSubmission() {
  assertAiRuntimeEnabled()
  const entry = loadActiveEval()
  if (!entry || entry.status !== 'pending' || entry.taskId !== null) return null
  try {
    const task = await createEvaluationTask(entry.achievementId)
    saveEvalTask(entry.achievementId, task.taskId)
    return task
  } catch (e) {
    console.error('[ai] resumeEvaluationSubmission failed:', e)
    return null
  }
}

/**
 * 查询评估任务（仅创建者可见）
 * @returns {Promise<{taskId, status, progressStage, evaluation, failReason, createdAt, finishedAt}>}
 * progressStage：后端实时执行阶段文案（正在读取成果数据 / AI正在分析技术内容 /
 * 正在生成评价报告 / 正在计算综合评分 / 正在保存评估结果），queued/running 时
 * 随轮询更新；无值（旧任务）时前端退回本地模拟文案
 * succeeded 时 evaluation: {achievementId, achievementTitle, scores:{techFeature,
 * applyScope, maturity, cooperation}, totalScore, conclusion, highlights}
 */
export async function getEvaluationTask(taskId) {
  assertAiRuntimeEnabled()
  return apiRequest('GET', `/ai/evaluation-tasks/${taskId}`)
}

/**
 * 评价历史记录：当前用户发起过的成果评价（分页倒序，列表不含 report 全文）。
 * achievementId 传空则返回全部成果的历史；入口摘要与历史列表共用本接口。
 * @returns {Promise<{list:Array<{evaluationId, taskId, achievementId, achievementTitle,
 *   totalScore, rating, ratingLabel, starScore, conclusion, createdAt}>, total, page, pageSize}>}
 */
export async function getEvaluationHistory(achievementId, page = 1, pageSize = 20) {
  assertAiRuntimeEnabled()
  const query = { page, pageSize }
  if (achievementId) query.achievementId = achievementId
  return apiRequest('GET', '/ai/evaluations', query)
}

// ── 自然语言对话（nanshan-ai-agent demo）─────────────────────

/**
 * 与 AI 助手对话：自然语言查询科技成果 / 技术需求。
 * 后端转发到 nanshan-ai-agent，返回 {success, intent, message, data:[卡片]}。
 * 卡片 card_type: 'achievement' | 'demand'。
 * @param {string} turnId 客户端在发送前持久化的幂等轮次 ID
 * @returns {Promise<{success:boolean, intent:string, message:string, data:Array}>}
 */
export async function chatWithAgent(message, turnId, reference) {
  assertAiRuntimeEnabled()
  return apiRequest('POST', '/ai/chat', null, { message, turnId: turnId || undefined, reference: reference || undefined }, {
    timeout: AI_CHAT_TIMEOUT_MS,
    headers: { Prefer: 'respond-async' },
  })
}

/** 查询指定 AI 对话轮次，供页面切换或请求超时后的 WAL 恢复使用。 */
export async function getChatTurn(turnId) {
  assertAiRuntimeEnabled()
  return apiRequest('GET', `/ai/chat/turns/${encodeURIComponent(String(turnId || ''))}`)
}

// ── 聊天记录持久化（切页/重登后历史不丢）─────────────────────

/**
 * 拉取当前用户的 AI 聊天历史（按时间升序）。
 * @returns {Promise<{messages:Array<{id,role,content,cards,createdAt}>}>}
 */
export async function getChatHistory() {
  assertAiRuntimeEnabled()
  return apiRequest('GET', '/ai/chat/messages')
}

export async function getCardViewCounts(cards) {
  assertAiRuntimeEnabled()
  return apiRequest('POST', '/ai/cards/view-counts', null, { cards }, { timeout: 10000 })
}

/**
 * R9.1 AI 推荐结果点击上报（统计事件，失败静默、不影响跳转）。
 * 仅传结构化归因字段，不传任何对话原文或自由文本。
 */
export function reportCardClick({ recommendationId, turnId, position, targetType, targetId }) {
  if (!AI_FEATURE_ENABLED) return
  try {
    return apiRequest(
      'POST',
      '/ai/cards/click',
      null,
      { recommendationId, turnId: turnId || null, position: position || null, targetType, targetId },
      { timeout: 5000 }
    ).catch(() => null)
  } catch (_) {
    return null
  }
}

export function reportCardImpression(payload) {
  assertAiRuntimeEnabled()
  const event = { ...payload, clientSource: 'h5' }
  // #ifdef MP-WEIXIN
  event.clientSource = 'mp-weixin'
  // #endif
  return apiRequest('POST', '/ai/cards/impression', null, event, { timeout: 5000 })
}

/**
 * 清空当前用户的 AI 聊天历史。
 * @returns {Promise<{deleted:number}>}
 */
export async function clearChatHistory() {
  assertAiRuntimeEnabled()
  const scope = getPageStateScope()
  const result = await apiRequest('DELETE', '/ai/chat/messages')
  clearTurns(undefined, scope)
  clearQueueState(undefined, scope)
  return result
}
