import { api } from './client'

export function searchKgEntities(params = {}, { signal } = {}) {
  return api('/admin/knowledge-graph/entities/search', { params, signal })
}

export function fetchKgSubgraph(params = {}, { signal } = {}) {
  return api('/admin/knowledge-graph/subgraph', { params, signal })
}

export function fetchKgNeighbors(params = {}, { signal } = {}) {
  return api('/admin/knowledge-graph/neighbors', { params, signal })
}

export function fetchKgEntityDetail(entityType, entityId, { signal } = {}) {
  return api(`/admin/knowledge-graph/entities/${entityType}/${entityId}`, { signal })
}

export function fetchKgStats({ signal } = {}) {
  return api('/admin/knowledge-graph/stats', { signal })
}

export function findKgPaths(body = {}, { signal } = {}) {
  return api('/admin/knowledge-graph/paths', { method: 'POST', body, signal })
}

export function analyzeKgWithAi(body = {}, { signal } = {}) {
  return api('/admin/knowledge-graph/ai/analyze', { method: 'POST', body, signal })
}

export function buildKgFromDb() {
  return api('/admin/knowledge-graph/build', { method: 'POST' })
}

export function fetchKgEdges(params = {}, { signal } = {}) {
  return api('/admin/knowledge-graph/edges', { params, signal })
}

export function createKgEdge(body = {}) {
  return api('/admin/knowledge-graph/edges', { method: 'POST', body })
}

export function reviewKgEdge(edgeId, decision) {
  return api(`/admin/knowledge-graph/edges/${edgeId}/review`, {
    method: 'POST',
    body: { decision },
  })
}

export function revokeKgEdge(edgeId) {
  return api(`/admin/knowledge-graph/edges/${edgeId}/revoke`, { method: 'POST' })
}

export function fetchIndustryIntelligence(params = {}, { signal } = {}) {
  return api('/admin/knowledge-graph/industry-intelligence', { params, signal })
}
