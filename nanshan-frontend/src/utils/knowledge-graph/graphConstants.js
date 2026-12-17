export const ENTITY_REGISTRY = {
  achievement: {
    type: 'achievement',
    label: '科技成果',
    shortLabel: '成果',
    color: '#2BC39F',
    fillSoft: '#E9FAF5',
    stroke: '#1FA384',
    iconGlyph: '◆',
  },
  demand: {
    type: 'demand',
    label: '技术需求',
    shortLabel: '需求',
    color: '#F7A42F',
    fillSoft: '#FFF6E8',
    stroke: '#D98614',
    iconGlyph: '★',
  },
  institution: {
    type: 'institution',
    label: '科研机构',
    shortLabel: '机构',
    color: '#9175ED',
    fillSoft: '#F4F0FE',
    stroke: '#6F50D8',
    iconGlyph: '■',
  },
  inventor: {
    type: 'inventor',
    label: '发明人',
    shortLabel: '发明人',
    color: '#2F80F7',
    fillSoft: '#ECF4FF',
    stroke: '#1663D6',
    iconGlyph: '●',
  },
  technology: {
    type: 'technology',
    label: '技术主题',
    shortLabel: '技术主题',
    color: '#19BEC8',
    fillSoft: '#E8FAFB',
    stroke: '#0F98A1',
    iconGlyph: '◈',
  },
  patent: {
    type: 'patent',
    label: '专利',
    shortLabel: '专利',
    color: '#5375C9',
    fillSoft: '#EEF2FC',
    stroke: '#3B5BB0',
    iconGlyph: '▣',
  },
  transfer_project: {
    type: 'transfer_project',
    label: '转化项目',
    shortLabel: '项目',
    color: '#D977B5',
    fillSoft: '#FDF0F8',
    stroke: '#B95494',
    iconGlyph: '▲',
  },
}

export const RELATION_LABELS = {
  belongs_to_org: '所属机构',
  posted_by_org: '发布机构',
  in_technology: '涉及技术',
  requires_technology: '所需技术',
  matched_in_project: '项目转化',
  related_achievement: '相关成果',
  matched_demand: '匹配需求',
  invented_by: '发明人',
  cooperates_with: '合作关联',
  related_patent: '关联专利',
  ai_candidate: 'AI 推荐候选',
  related_to: '关联',
}

export const EDGE_SOURCE_META = {
  confirmed_fact: {
    label: '已核验事实',
    badge: '核心事实关系',
    stroke: '#7A96C4',
    lineDash: undefined,
    lineWidth: 1.6,
  },
  rule_inferred: {
    label: '规则推断',
    badge: '基于业务规则生成',
    stroke: '#5C85D6',
    lineDash: [5, 4],
    lineWidth: 1.4,
  },
  ai_suggested: {
    label: 'AI 建议（待核验）',
    badge: '模型推断，待人工审核',
    stroke: '#F59E0B',
    lineDash: [2, 3],
    lineWidth: 1.5,
  },
}

export const LAYOUT_OPTIONS = [
  { key: 'force', label: '自由探索', aux: '力导向网络' },
  { key: 'radial', label: '围绕中心', aux: '径向布局' },
  { key: 'dagre', label: '层级关系', aux: '业务链路' },
]

export function getEntityMeta(entityType) {
  return (
    ENTITY_REGISTRY[entityType] || {
      type: entityType || 'unknown',
      label: entityType || '实体',
      shortLabel: entityType || '实体',
      color: '#64748B',
      fillSoft: '#F1F5F9',
      stroke: '#475569',
      iconGlyph: '•',
    }
  )
}

export function getRelationLabel(relationType, fallback) {
  return RELATION_LABELS[relationType] || fallback || relationType || '关联'
}
