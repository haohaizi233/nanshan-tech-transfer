/**
 * P10-R1 / KG-UX-R1 交付截图采集（真实运行的 Vue 页面 + 测试数据 API mock）。
 *
 * 合规说明：
 * - 页面为实际构建产物在 Chromium 中运行（非静态原型、非截图拼接）。
 * - API 返回为确定性测试数据（约 47 节点 / 50 关系），不含任何真实密钥。
 * - 全屏 / 缩放 / 侧栏收起等均通过真实交互触发。
 *
 * 用法：node scripts/capture-delivery-screenshots.mjs
 * 前置：npx vite preview --port 4173
 */
import { mkdirSync } from 'node:fs'
import { chromium } from '@playwright/test'

const BASE = process.env.SHOT_BASE_URL || 'http://localhost:4173'
const OUT = '../docs/engineering/phase-p10-r1/screenshots'
const API = '**/api/tech-transfer/v1/**'
mkdirSync(OUT, { recursive: true })

// ---------- 测试数据（脱敏） ----------
const NODE_DEFS = [
  ['achievement', 1, '高性能钙钛矿光伏组件技术', 0, 12, 0.92, 'published', '南方科技大学清洁能源研究院'],
  ['institution', 11, '南方科技大学清洁能源研究院', 1, 9, 0.81, 'published', ''],
  ['institution', 12, '深圳先进光电子材料实验室', 1, 7, 0.74, 'published', ''],
  ['patent', 21, '一种钙钛矿封装结构', 1, 5, 0.66, 'published', ''],
  ['patent', 22, '光伏组件散热支架', 1, 4, 0.58, 'published', ''],
  ['inventor', 31, '陈研究员', 1, 6, 0.52, 'published', '南方科技大学'],
  ['inventor', 32, '李副研究员', 1, 5, 0.47, 'published', '南方科技大学'],
  ['technology', 41, '钙钛矿薄膜制备', 1, 8, 0.71, 'published', ''],
  ['technology', 42, '组件级热管理', 1, 6, 0.63, 'published', ''],
  ['demand', 51, '园区屋顶光伏改造需求', 1, 5, 0.55, 'published', '深圳湾科技园区'],
  ['demand', 52, '低碳建筑一体化需求', 1, 4, 0.49, 'published', ''],
  ['transfer_project', 61, '钙钛矿组件中试项目', 1, 4, 0.57, 'draft', ''],
  ['institution', 13, '大湾区新能源联合创新中心', 2, 5, 0.44, 'published', ''],
  ['institution', 14, '深圳市光伏行业协会', 2, 3, 0.36, 'published', ''],
  ['patent', 23, '薄膜沉积设备温控方法', 2, 3, 0.41, 'published', ''],
  ['patent', 24, '钙钛矿层缺陷检测装置', 2, 3, 0.39, 'published', ''],
  ['inventor', 33, '王工程师', 2, 3, 0.31, 'published', '深圳先进光电子材料实验室'],
  ['inventor', 34, '赵博士', 2, 2, 0.28, 'published', '大湾区新能源联合创新中心'],
  ['technology', 43, '缺陷钝化工艺', 2, 5, 0.46, 'published', ''],
  ['technology', 44, '封装胶膜材料', 2, 4, 0.38, 'published', ''],
  ['technology', 45, '最大功率点跟踪', 2, 3, 0.33, 'published', ''],
  ['demand', 53, '光伏建筑安全检测需求', 2, 3, 0.35, 'published', ''],
  ['demand', 54, '储能协同调度需求', 2, 2, 0.30, 'published', ''],
  ['achievement', 2, '柔性薄膜太阳能屋顶瓦', 2, 6, 0.61, 'published', '深圳先进光电子材料实验室'],
  ['achievement', 3, '建筑光伏一体化幕墙', 2, 5, 0.54, 'published', '大湾区新能源联合创新中心'],
  ['achievement', 4, '高效异质结电池片工艺', 2, 4, 0.49, 'published', '南方科技大学清洁能源研究院'],
  ['achievement', 5, '智能微网能量管理系统', 2, 4, 0.45, 'published', ''],
  ['transfer_project', 62, '幕墙光伏示范工程', 2, 3, 0.34, 'draft', ''],
  ['transfer_project', 63, '园区微网改造项目', 2, 2, 0.29, 'published', ''],
  ['institution', 15, '深港产学研合作基地', 3, 3, 0.27, 'published', ''],
  ['institution', 16, '岭南绿色建筑技术中心', 3, 2, 0.22, 'published', ''],
  ['patent', 25, '微网逆变器并离网切换', 3, 2, 0.25, 'published', ''],
  ['patent', 26, '屋顶瓦片卡接结构', 3, 2, 0.23, 'published', ''],
  ['patent', 27, '幕墙通风降噪构造', 3, 1, 0.19, 'published', ''],
  ['inventor', 35, '刘高级工程师', 3, 2, 0.21, 'published', ''],
  ['inventor', 36, '孙助理研究员', 3, 1, 0.17, 'published', ''],
  ['technology', 46, '并离网无缝切换', 3, 3, 0.26, 'published', ''],
  ['technology', 47, '轻质柔性基底', 3, 2, 0.22, 'published', ''],
  ['technology', 48, '低辐射镀膜玻璃', 3, 2, 0.20, 'published', ''],
  ['technology', 49, '园区用能预测', 3, 2, 0.18, 'published', ''],
  ['demand', 55, '零碳园区认证需求', 3, 2, 0.24, 'published', ''],
  ['demand', 56, '绿色建筑评级咨询需求', 3, 1, 0.16, 'published', ''],
  ['demand', 57, '园区充电设施扩容需求', 3, 1, 0.14, 'published', ''],
  ['achievement', 6, '园区综合能源托管方案', 3, 2, 0.27, 'draft', ''],
  ['achievement', 7, '建筑碳排放核算平台', 3, 2, 0.25, 'published', ''],
  ['achievement', 8, '光伏组件回收再利用工艺', 3, 1, 0.18, 'published', ''],
  ['inventor', 37, '周工程师', 3, 1, 0.13, 'published', ''],
]

const EDGE_DEFS = [
  [1, 'institution', 11, 'developed_by', '研发主体', 'confirmed_fact'],
  [1, 'institution', 12, 'co_developed_with', '联合研发', 'confirmed_fact'],
  [1, 'patent', 21, 'holds_patent', '核心专利', 'confirmed_fact'],
  [1, 'patent', 22, 'holds_patent', '相关专利', 'confirmed_fact'],
  [1, 'technology', 41, 'applies_tech', '应用技术', 'confirmed_fact'],
  [1, 'technology', 42, 'applies_tech', '应用技术', 'rule_inferred'],
  [1, 'inventor', 31, 'invented_by', '发明人', 'confirmed_fact'],
  [1, 'inventor', 32, 'invented_by', '发明人', 'confirmed_fact'],
  [1, 'demand', 51, 'matches_demand', '匹配需求', 'ai_suggested'],
  [1, 'transfer_project', 61, 'in_project', '进入中试', 'rule_inferred'],
  [1, 'achievement', 2, 'related_to', '同族成果', 'rule_inferred'],
  ['institution', 11, 'patent', 21, 'owns', '持有', 'confirmed_fact'],
  ['institution', 11, 'patent', 22, 'owns', '持有', 'confirmed_fact'],
  ['institution', 11, 'inventor', 31, 'employs', '任职', 'confirmed_fact'],
  ['institution', 11, 'inventor', 32, 'employs', '任职', 'confirmed_fact'],
  ['institution', 11, 'technology', 41, 'researches', '研究方向', 'confirmed_fact'],
  ['institution', 12, 'patent', 23, 'owns', '持有', 'confirmed_fact'],
  ['institution', 12, 'patent', 24, 'owns', '持有', 'confirmed_fact'],
  ['institution', 12, 'inventor', 33, 'employs', '任职', 'confirmed_fact'],
  ['institution', 12, 'technology', 43, 'researches', '研究方向', 'confirmed_fact'],
  ['institution', 12, 'achievement', 2, 'developed_by', '研发主体', 'confirmed_fact'],
  ['patent', 21, 'technology', 41, 'involves_tech', '涉及技术', 'confirmed_fact'],
  ['patent', 21, 'technology', 43, 'involves_tech', '涉及技术', 'rule_inferred'],
  ['patent', 22, 'technology', 42, 'involves_tech', '涉及技术', 'confirmed_fact'],
  ['patent', 23, 'technology', 43, 'involves_tech', '涉及技术', 'confirmed_fact'],
  ['patent', 24, 'technology', 43, 'involves_tech', '涉及技术', 'rule_inferred'],
  ['inventor', 31, 'patent', 21, 'invented_by', '发明', 'confirmed_fact'],
  ['inventor', 32, 'patent', 22, 'invented_by', '发明', 'confirmed_fact'],
  ['inventor', 33, 'patent', 23, 'invented_by', '发明', 'confirmed_fact'],
  ['inventor', 33, 'patent', 24, 'invented_by', '发明', 'confirmed_fact'],
  ['technology', 41, 'technology', 43, 'depends_on', '依赖', 'rule_inferred'],
  ['technology', 42, 'technology', 44, 'depends_on', '依赖', 'rule_inferred'],
  ['technology', 45, 'technology', 46, 'depends_on', '依赖', 'rule_inferred'],
  ['demand', 51, 'technology', 41, 'requires_tech', '需要技术', 'ai_suggested'],
  ['demand', 51, 'achievement', 2, 'matches_demand', '匹配成果', 'ai_suggested'],
  ['demand', 52, 'achievement', 3, 'matches_demand', '匹配成果', 'ai_suggested'],
  ['demand', 53, 'technology', 48, 'requires_tech', '需要技术', 'ai_suggested'],
  ['demand', 54, 'technology', 46, 'requires_tech', '需要技术', 'ai_suggested'],
  ['demand', 54, 'achievement', 5, 'matches_demand', '匹配成果', 'rule_inferred'],
  ['achievement', 2, 'technology', 47, 'applies_tech', '应用技术', 'confirmed_fact'],
  ['achievement', 2, 'patent', 26, 'holds_patent', '核心专利', 'confirmed_fact'],
  ['achievement', 3, 'technology', 48, 'applies_tech', '应用技术', 'confirmed_fact'],
  ['achievement', 3, 'institution', 13, 'developed_by', '研发主体', 'confirmed_fact'],
  ['achievement', 3, 'patent', 27, 'holds_patent', '相关专利', 'confirmed_fact'],
  ['achievement', 4, 'institution', 11, 'developed_by', '研发主体', 'confirmed_fact'],
  ['achievement', 4, 'technology', 41, 'applies_tech', '应用技术', 'rule_inferred'],
  ['achievement', 5, 'technology', 46, 'applies_tech', '应用技术', 'confirmed_fact'],
  ['achievement', 5, 'patent', 25, 'holds_patent', '核心专利', 'confirmed_fact'],
  ['transfer_project', 61, 'achievement', 1, 'tracks', '跟踪成果', 'confirmed_fact'],
  ['transfer_project', 63, 'achievement', 5, 'tracks', '跟踪成果', 'confirmed_fact'],
  // 游离节点接入（保证全图连通）
  ['institution', 14, 'technology', 42, 'researches', '研究方向', 'rule_inferred'],
  ['institution', 15, 'achievement', 4, 'developed_by', '研发主体', 'confirmed_fact'],
  ['institution', 16, 'achievement', 3, 'consults', '咨询支持', 'rule_inferred'],
  ['inventor', 35, 'patent', 25, 'invented_by', '发明', 'confirmed_fact'],
  ['inventor', 36, 'patent', 26, 'invented_by', '发明', 'confirmed_fact'],
  ['inventor', 37, 'patent', 27, 'invented_by', '发明', 'confirmed_fact'],
  ['achievement', 7, 'technology', 49, 'applies_tech', '应用技术', 'confirmed_fact'],
  ['achievement', 8, 'institution', 15, 'developed_by', '研发主体', 'rule_inferred'],
  ['demand', 55, 'achievement', 7, 'matches_demand', '匹配成果', 'ai_suggested'],
  ['demand', 56, 'technology', 48, 'requires_tech', '需要技术', 'ai_suggested'],
  ['demand', 57, 'achievement', 6, 'matches_demand', '匹配成果', 'ai_suggested'],
  ['achievement', 6, 'transfer_project', 63, 'in_project', '进入项目', 'rule_inferred'],
]

function buildNodes() {
  return NODE_DEFS.map(([entityType, entityId, label, hop, degree, importance, status, orgName]) => ({
    id: `${entityType}:${entityId}`,
    entityType,
    entityId,
    label,
    hop,
    degree,
    importance,
    status,
    orgName,
    summary: `${label}是围绕钙钛矿光伏与园区低碳方向的重点条目，已核验${degree}条关联事实，可供技术经理人进一步开展对接与转化评估。`,
  }))
}

function buildEdges() {
  // 两种元组格式：[srcType, srcId, dstType, dstId, relationType, label, source]
  //             与 [srcAchievementId, dstType, dstId, relationType, label, source]（源为成果简写）
  return EDGE_DEFS.map((def, index) => {
    let source
    let target
    let relationType
    let label
    let relationSource
    if (typeof def[0] === 'number') {
      const [srcId, dstType, dstId, rel, lbl, srcKind] = def
      source = `achievement:${srcId}`
      target = `${dstType}:${dstId}`
      relationType = rel
      label = lbl
      relationSource = srcKind
    } else {
      const [srcType, srcId, dstType, dstId, rel, lbl, srcKind] = def
      source = `${srcType}:${srcId}`
      target = `${dstType}:${dstId}`
      relationType = rel
      label = lbl
      relationSource = srcKind
    }
    return {
      id: `e${index + 1}`,
      source,
      target,
      relationType,
      relationLabel: label,
      relationSource,
      isAiCandidate: relationSource === 'ai_suggested',
    }
  })
}

const SUBGRAPH = { root: 'achievement:1', nodes: buildNodes(), edges: buildEdges() }

const DETAIL = (id) => ({
  neighborCounts: { institution: 3, patent: 4, technology: 6, inventor: 3, demand: 2, achievement: 2, transfer_project: 1 },
  sourceCounts: { confirmed_fact: 9, rule_inferred: 3, ai_suggested: 2 },
  centrality: 0.312,
})

// ---------- mock 路由 ----------
async function mockApi(page) {
  await page.addInitScript(() => localStorage.setItem('nanshan_admin_token', 'p10-delivery-fixture'))
  const aiState = {
    enabled: true, revision: 6, activeVersion: 3,
    draft: {
      providers: [
        { id: 'enterprise-gw', name: '企业模型网关', url: 'https://gw.internal.example/v1', boundary: 'internal', adapter: 'openai', enabled: true },
        { id: 'eval-gpu', name: '评估 GPU 集群', url: 'https://eval.internal.example/v1', boundary: 'internal', adapter: 'openai', enabled: true },
      ],
      models: [
        { id: 'chat-main', name: '智能对话主模型', provider_id: 'enterprise-gw', upstream_id: 'gpt-4o-mini', kind: 'generation', enabled: true, capabilities: ['text', 'json'], credential_ids: ['11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'], parameters: { temperature: 0.6, top_p: 1, max_output_tokens: 2048 }, context_window: 128000, output_limit: 4096 },
        { id: 'match-llm', name: '成果匹配模型', provider_id: 'enterprise-gw', upstream_id: 'gpt-4o', kind: 'generation', enabled: true, capabilities: ['text', 'json', 'stream'], credential_ids: ['11111111-1111-4111-8111-111111111111'], parameters: { temperature: 0.2, top_p: 0.9, max_output_tokens: 4096 }, context_window: 128000, output_limit: 8192 },
        { id: 'eval-report', name: '成果评估模型', provider_id: 'eval-gpu', upstream_id: 'qwen-max', kind: 'generation', enabled: true, capabilities: ['text', 'json', 'stream', 'reasoning'], credential_ids: ['33333333-3333-4333-8333-333333333333'], parameters: { temperature: 0.2, max_output_tokens: 4096, reasoning_effort: 'high' }, context_window: 32768, output_limit: 8192 },
        { id: 'embed-hash', name: '语义向量模型', provider_id: 'enterprise-gw', upstream_id: 'text-embedding-3-small', kind: 'embedding', enabled: true, capabilities: ['embedding'], credential_ids: ['11111111-1111-4111-8111-111111111111'], parameters: {}, context_window: 8192, output_limit: null },
      ],
      routes: [
        { scene: 'intent_routing', targets: ['chat-main', 'match-llm'], parameters: {}, automatic_failover: true, failure_threshold: 3, cooldown_seconds: 15, failure_window: 8, minimum_samples: 5, failure_rate_threshold: 0.7, recovery_successes: 1 },
        { scene: 'recommendation_rerank', targets: ['match-llm', 'chat-main'], parameters: {}, automatic_failover: true, failure_threshold: 3, cooldown_seconds: 20, failure_window: 8, minimum_samples: 5, failure_rate_threshold: 0.7, recovery_successes: 1 },
        { scene: 'achievement_evaluation', targets: ['eval-report'], parameters: {}, automatic_failover: true, failure_threshold: 4, cooldown_seconds: 30, failure_window: 10, minimum_samples: 6, failure_rate_threshold: 0.7, recovery_successes: 2 },
        { scene: 'graph_analysis', targets: ['chat-main'], parameters: {}, automatic_failover: true, failure_threshold: 3, cooldown_seconds: 15, failure_window: 8, minimum_samples: 5, failure_rate_threshold: 0.7, recovery_successes: 1 },
      ],
    },
    verified: {
      'chat-main': { fingerprint: 'f1', capabilities: ['text', 'json'] },
      'match-llm': { fingerprint: 'f2', capabilities: ['text', 'json', 'stream'] },
      'eval-report': { fingerprint: 'f3', capabilities: ['text', 'json', 'stream', 'reasoning'] },
      'embed-hash': { fingerprint: 'f4', capabilities: ['embedding'] },
    },
    embedding: { model: 'hash', dimensions: 64 },
    scenes: [
      { code: 'intent_routing', label: '智能对话 · 意图识别', capabilities: ['text', 'json'], internalOnly: false },
      { code: 'recommendation_rerank', label: '科技成果匹配', capabilities: ['text', 'json'], internalOnly: false },
      { code: 'achievement_evaluation', label: '成果智能评估', capabilities: ['text', 'json', 'stream'], internalOnly: true },
      { code: 'graph_analysis', label: '知识图谱分析', capabilities: ['text', 'json'], internalOnly: true },
    ],
  }
  const credentials = [
    { id: '11111111-1111-4111-8111-111111111111', provider_id: 'enterprise-gw' },
    { id: '22222222-2222-4222-8222-222222222222', provider_id: 'enterprise-gw' },
    { id: '33333333-3333-4333-8333-333333333333', provider_id: 'eval-gpu' },
  ]
  const versions = [
    { id: 3, published_at: '2026-12-10T09:30:00Z' },
    { id: 2, published_at: '2026-12-02T14:10:00Z' },
    { id: 1, published_at: '2026-11-25T10:00:00Z' },
  ]

  await page.route(API, async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname.slice('/api/tech-transfer/v1'.length)
    const payload = request.postDataJSON()
    const reply = (data) => route.fulfill({ status: 200, json: { code: 0, data } })

    if (path === '/admin/me/permissions') {
      return reply({ userId: 1, userNo: 'DELIVERY-ADMIN', displayName: '平台管理员', roleCode: 'super_admin', isPlatformAdmin: true, permissions: ['*'], authorizationVersion: 1, dataScope: 'all' })
    }
    // —— 知识图谱 ——
    if (path === '/admin/knowledge-graph/stats') {
      return reply({ approvedEdges: 50, pendingEdges: 12, publishedAchievements: 32, publishedDemands: 21 })
    }
    if (path === '/admin/knowledge-graph/entities/search') {
      const keyword = url.searchParams.get('keyword') || ''
      if (keyword.includes('先进')) {
        return reply({ list: [{ entityType: 'institution', entityId: 12, label: '深圳先进光电子材料实验室', status: 'published' }] })
      }
      return reply({ list: [{ entityType: 'achievement', entityId: 1, label: '高性能钙钛矿光伏组件技术', status: 'published' }] })
    }
    if (path === '/admin/knowledge-graph/subgraph') {
      const root = `${url.searchParams.get('entityType')}:${url.searchParams.get('entityId')}`
      return reply({ ...SUBGRAPH, root: SUBGRAPH.nodes.some((n) => n.id === root) ? root : SUBGRAPH.root })
    }
    if (path.startsWith('/admin/knowledge-graph/entities/')) return reply(DETAIL())
    if (path === '/admin/knowledge-graph/neighbors') return reply({ nodes: [], edges: [] })
    if (path === '/admin/knowledge-graph/edges') return reply([])
    if (path === '/admin/knowledge-graph/paths') {
      return reply({ found: true, paths: [{ nodeIds: ['achievement:1', 'technology:41', 'technology:43', 'institution:12'], edgeIds: ['e22', 'e23'] }] })
    }
    if (path === '/admin/knowledge-graph/ai/analyze') {
      return reply({
        intent: '关联解读',
        answer: '钙钛矿光伏组件技术以「钙钛矿薄膜制备」为主线，向「缺陷钝化工艺」延伸并由深圳先进光电子材料实验室承接工程化验证；与园区屋顶光伏改造需求存在匹配信号（AI 建议边待核验）。',
        limitations: ['AI 建议关系尚未经过人工核验，仅供决策参考。'],
        evidence: [{ edgeId: 'e22' }, { edgeId: 'e23' }],
        suggestedRelations: [{ source: 'achievement:1', target: 'demand:53', relationType: 'matches_demand' }],
        highlightNodeIds: ['achievement:1', 'technology:41', 'technology:43', 'institution:12'],
        highlightEdgeIds: ['e22', 'e23'],
      })
    }
    // —— AI 服务管理 ——
    if (path === '/admin/ai/runtime/config') {
      return reply({
        ...aiState,
        activeConfiguration: {
          version: aiState.activeVersion,
          contentHash: 'p10-delivery-hash',
          providers: aiState.draft.providers.slice(0, 1),
          models: aiState.draft.models.slice(0, 3).map((m) => ({ ...m, parameters: { ...m.parameters, temperature: 0.4 } })),
          routes: aiState.draft.routes,
          summary: { providerCount: 1, modelCount: 3, routeCount: 4 },
        },
        expectedRoles: ['api', 'chat-worker', 'eval-worker', 'ai-agent'],
      })
    }
    if (path === '/admin/ai/runtime/credentials') return reply(credentials)
    if (path === '/admin/ai/runtime/versions') return reply(versions)
    if (path === '/admin/ai/runtime/instances') {
      return reply([
        { id: 'api', role: 'api', pid: 4101, online: true, applied_version: 3 },
        { id: 'chat-worker', role: 'chat-worker', pid: 4102, online: true, applied_version: 3 },
        { id: 'eval-worker', role: 'eval-worker', pid: 4103, online: true, applied_version: 2, last_error: 'loading' },
        { id: 'ai-agent', role: 'ai-agent', pid: 4104, online: true, applied_version: 3 },
      ])
    }
    if (path === '/admin/ai/runtime/health/realtime') {
      return reply({
        configSource: 'active',
        observedAt: new Date().toISOString(),
        models: [
          { modelId: 'chat-main', providerId: 'enterprise-gw', circuit: 'closed', failures: 0, retryAt: null, usableCredentials: 2, observedAt: new Date().toISOString() },
          { modelId: 'match-llm', providerId: 'enterprise-gw', circuit: 'probing', failures: 2, retryAt: null, usableCredentials: 2, observedAt: new Date().toISOString() },
          { modelId: 'eval-report', providerId: 'eval-gpu', circuit: 'cooling', failures: 5, retryAt: new Date(Date.now() + 120000).toISOString(), usableCredentials: 1, observedAt: new Date().toISOString() },
          { modelId: 'embed-hash', providerId: 'enterprise-gw', circuit: 'closed', failures: 0, retryAt: null, usableCredentials: 2, observedAt: new Date().toISOString() },
        ],
        providers: [{ providerId: 'eval-gpu', cooling: true, cooldownUntil: new Date(Date.now() + 120000).toISOString(), usableCredentials: 1 }],
        recentEvents: [{ id: 1, model_id: 'eval-report', event: 'circuit_open', category: 'rate_limited', occurred_at: new Date().toISOString() }],
      })
    }
    if (path === '/admin/ai/runtime/events') {
      return reply([
        { llm_call_id: 'health-1', model_id: 'eval-report', status: 'circuit_open', error_category: 'rate_limited', created_at: new Date().toISOString() },
        { llm_call_id: 'c-1001', model_id: 'match-llm', status: 'succeeded', fallback_reason: 'timeout', error_category: null, created_at: new Date(Date.now() - 600000).toISOString() },
      ])
    }
    if (path === '/admin/ai/runtime/health') {
      return reply({
        windowHours: 24,
        models: [
          { model_id: 'chat-main', provider_id: 'enterprise-gw', attempts: 1284, successes: 1271, p50: 420, p95: 980, p99: 1580, first_token_p95: 310, fallback_attempts: 13 },
          { model_id: 'match-llm', provider_id: 'enterprise-gw', attempts: 866, successes: 851, p50: 510, p95: 1120, p99: 1870, first_token_p95: 340, fallback_attempts: 15 },
          { model_id: 'eval-report', provider_id: 'eval-gpu', attempts: 214, successes: 198, p50: 3200, p95: 6100, p99: 9200, first_token_p95: 890, fallback_attempts: 16 },
        ],
      })
    }
    if (path === '/admin/ai/runtime/usage') {
      return reply({ models: [
        { model_id: 'chat-main', usage_source: 'provider_reported', total_tokens: 1284000 },
        { model_id: 'match-llm', usage_source: 'provider_reported', total_tokens: 762000 },
      ] })
    }
    if (path === '/admin/ai/overview') {
      return reply({ runtime: { readiness: { aiChatReady: true }, chatWorkerCapacity: 4, executionSlotsAvailable: 2 } })
    }
    if (path === '/admin/ai/usage') {
      return reply({ chatTurns: 3821, evaluationTasks: 214, dataStatus: 'ok', usageSource: 'provider_reported', totalTokens: 2046000, reportedCalls: 1972, totalCalls: 2010 })
    }
    if (path === '/admin/system/overview') {
      return reply({ services: [
        { id: 'ai_agent', name: 'AI Agent 服务', type: 'worker', status: 'healthy', lastCheckedAt: new Date().toISOString() },
        { id: 'ai_chat_worker', name: 'AI Chat Worker', type: 'worker', status: 'healthy', lastCheckedAt: new Date().toISOString() },
        { id: 'ai_eval_worker', name: 'AI 评估 Worker', type: 'worker', status: 'degraded', reason: '评估队列积压 12 单', lastCheckedAt: new Date().toISOString() },
      ] })
    }
    if (path === '/admin/ai/runtime/draft' || path === '/admin/ai/runtime/draft/validate' || path === '/admin/ai/runtime/draft/publish') {
      return reply({ revision: 7, valid: true, version: 4 })
    }
    if (path === '/me/security') return reply({ stepUpMethods: ['password'] })
    if (path === '/me/security/step-up/prepare') return reply({ targetResource: payload.targetResource, requestDigest: 'p10-digest' })
    if (path === '/me/security/step-up/verify') return reply({ stepUpGrant: 'p10-grant' })
    return reply({})
  })
}

// ---------- 采集 ----------
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

async function shoot(page, name) {
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: true })
  console.log('✓', name)
}

const browser = await chromium.launch({ headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  await mockApi(page)

  // ===== 知识图谱 =====
  await page.goto(`${BASE}/admin/knowledge-graph`)
  await page.getByRole('heading', { name: '科技知识图谱' }).waitFor()
  await sleep(2500) // 等待布局 Worker 迭代与首次 fitView
  await shoot(page, '01-knowledge-graph-normal')

  // 全屏（真实 Fullscreen API）
  await page.getByRole('button', { name: '全屏', exact: true }).click()
  await sleep(1800)
  await shoot(page, '02-knowledge-graph-fullscreen')
  await page.keyboard.press('Escape')
  await sleep(800)

  // 侧栏收起
  await page.locator('button[title="收起侧栏"]').click()
  await sleep(1200)
  await shoot(page, '03-knowledge-graph-sidebar-collapsed')
  await page.getByRole('button', { name: '展开详情' }).click()
  await sleep(800)

  // 节点选中 + 详情（点击画布节点，命中失败时保留根节点详情）
  const canvas = page.locator('.kg-canvas-shell canvas').first()
  const box = await canvas.boundingBox()
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2 - 40)
  await sleep(1200)
  await shoot(page, '04-knowledge-graph-node-selected')

  // 路径高亮：起点 = 根节点（更多操作 → 设为路径起点）
  await page.getByRole('button', { name: /更多操作/ }).click()
  await page.getByRole('menuitem', { name: '设为路径起点' }).click()
  await sleep(400)
  // 终点 = 搜索选中的机构节点
  await page.getByRole('combobox', { name: '搜索实体' }).fill('先进光电子')
  await page.getByRole('button', { name: '搜索', exact: true }).click()
  await page.locator('[role="listbox"] [role="option"]').first().click()
  await sleep(1800)
  await page.getByRole('button', { name: '节点详情' }).click()
  await page.getByRole('button', { name: /更多操作/ }).click()
  await page.getByRole('menuitem', { name: '设为路径终点' }).click()
  await sleep(400)
  await page.getByRole('button', { name: '查找路径' }).click()
  await sleep(1200)
  await shoot(page, '05-knowledge-graph-path-highlight')

  // AI 分析
  await page.getByRole('button', { name: 'AI 分析' }).click()
  await page.locator('textarea').fill('这项成果的技术链路与承接机构是什么？')
  await page.locator('button.primary-btn', { hasText: 'AI 分析' }).click()
  await sleep(1500)
  await shoot(page, '06-knowledge-graph-ai-analysis')

  // ===== AI 服务管理 =====
  await page.goto(`${BASE}/admin/ai/models`)
  await page.getByRole('heading', { name: '模型管理', exact: true }).waitFor()
  await sleep(1000)
  await shoot(page, '07-ai-model-management')

  await page.getByRole('button', { name: '添加模型' }).click()
  await page.getByLabel('显示名称').fill('园区图谱模型')
  await page.getByLabel('内部标识').fill('park-graph-demo')
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('combobox', { name: '连接服务' }).selectOption('enterprise-gw')
  await page.getByRole('combobox', { name: '上游模型标识' }).fill('gpt-4o-mini')
  await page.getByRole('combobox', { name: '添加访问密钥' }).selectOption({ index: 1 })
  await page.getByRole('combobox', { name: '添加访问密钥' }).selectOption({ index: 1 })
  await sleep(600)
  await shoot(page, '08-ai-add-model-wizard')

  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('combobox', { name: '回答风格' }).selectOption({ label: '严谨精确' })
  await sleep(600)
  await shoot(page, '09-ai-model-editor')
  await page.getByRole('button', { name: '取消' }).click()

  await page.getByRole('button', { name: '添加密钥' }).first().click()
  await sleep(600)
  await shoot(page, '10-ai-credential-management')
  await page.getByRole('button', { name: '取消' }).click()

  await page.goto(`${BASE}/admin/ai/service-policy`)
  await page.getByRole('heading', { name: '业务模型分配' }).waitFor()
  await sleep(1000)
  await shoot(page, '11-ai-service-policy')

  await page.getByRole('button', { name: /发布预览/ }).click()
  await sleep(800)
  await shoot(page, '12-ai-publish-review')

  await page.locator('summary', { hasText: '运行实例详情' }).click()
  await sleep(1200)
  await shoot(page, '13-ai-runtime-sync')

  await page.goto(`${BASE}/admin/ai/runtime`)
  await page.getByRole('heading', { name: '实时运行状态' }).waitFor()
  await sleep(1500)
  await shoot(page, '14-ai-runtime-monitor')

  // 多分辨率抽查（1280×800）
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.goto(`${BASE}/admin/knowledge-graph`)
  await sleep(2200)
  await shoot(page, 'extra-kg-1280x800')
  await page.goto(`${BASE}/admin/ai/models`)
  await sleep(1000)
  await shoot(page, 'extra-ai-1280x800')
} finally {
  await browser.close()
}
console.log('done ->', OUT)
