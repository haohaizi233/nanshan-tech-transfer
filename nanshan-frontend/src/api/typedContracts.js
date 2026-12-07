/**
 * Typed DTO contract wrappers backed by OpenAPI-generated declarations
 * (`src/types/api-generated.d.ts`).
 */

/**
 * @typedef {import('../types/api-generated').AchievementCreateRequest} AchievementCreateRequest
 * @typedef {import('../types/api-generated').DemandCreateRequest} DemandCreateRequest
 * @typedef {import('../types/api-generated').AiChatRequest} AiChatRequest
 * @typedef {import('../types/api-generated').AiMatchRequest} AiMatchRequest
 */

import { api } from './client'

/**
 * @param {Record<string, unknown>} [params]
 * @returns {Promise<Record<string, unknown>>}
 */
export function fetchTransferFunnel(params) {
  return api('/admin/transfer-ops/funnel', { params })
}

/**
 * @param {Record<string, unknown>} body
 * @returns {Promise<Record<string, unknown>>}
 */
export function createTransferLead(body) {
  return api('/admin/transfer-ops/leads', { method: 'POST', body })
}

/**
 * @param {number} leadId
 * @param {Record<string, unknown>} body
 * @returns {Promise<Record<string, unknown>>}
 */
export function convertLeadToProject(leadId, body) {
  return api(`/admin/transfer-ops/leads/${leadId}/convert-project`, { method: 'POST', body })
}
