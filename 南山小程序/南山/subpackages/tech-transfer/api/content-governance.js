/**
 * 内容生态治理 API：用户举报入口
 * 后端契约：POST /reports、GET /me/reports（算法备案内容治理举证）
 */

import { apiRequest } from './client.js'

export const REPORT_REASON_OPTIONS = [
  { value: 'spam', label: '垃圾广告' },
  { value: 'illegal', label: '违法违规' },
  { value: 'infringement', label: '侵犯权益' },
  { value: 'false_info', label: '虚假信息' },
  { value: 'harassment', label: '骚扰辱骂' },
  { value: 'other', label: '其他问题' }
]

/** targetType: achievement / demand */
export async function submitContentReport({ targetType, targetId, reason, detail }) {
  return apiRequest('POST', '/reports', null, {
    targetType,
    targetId: Number(targetId),
    reason,
    detail: String(detail || '').trim(),
  })
}

export async function getMyContentReports(params = {}) {
  const { page = 1, pageSize = 10 } = params
  return apiRequest('GET', '/me/reports', { page, pageSize })
}
