/**
 * 南山科转通后台统一图表视觉主题（Batch B）。
 * 对齐 AdminLayout / admin-theme.css 的政企科技运营风格，禁止在业务页面重复定义颜色。
 */

export const CHART_COLORS = Object.freeze({
  primary: '#2F80F7',
  primaryAreaStart: 'rgba(47, 128, 247, 0.16)',
  primaryAreaEnd: 'rgba(47, 128, 247, 0.01)',
  success: '#10B981',
  warning: '#F59E0B',
  danger: '#EF4444',
  secondary: '#8B5CF6',
  ink: '#101D3B',
  muted: '#64748B',
  axisText: '#64748B',
  gridLine: '#E5EDF7',
  splitAxisLine: '#DCE8FB',
  emptyArt: '#A3BFDF',
  surface: '#FFFFFF',
  tooltipBg: 'rgba(255, 255, 255, 0.98)',
  tooltipBorder: '#DCE8FB',
  dataZoomFiller: 'rgba(47, 128, 247, 0.10)',
  dataZoomBorder: '#C7DCFA',
  dataZoomHandle: '#2F80F7',
})

export const FUNNEL_STAGE_COLORS = Object.freeze([
  '#1D6FF2',
  '#2F80F7',
  '#529BFF',
  '#7BB4FF',
  '#A5CDFF',
  '#C7E0FF',
])

export const CHART_TYPOGRAPHY = Object.freeze({
  fontFamily: '"Microsoft YaHei", "PingFang SC", "Helvetica Neue", Arial, sans-serif',
  titleSize: 15,
  titleWeight: 600,
  subtitleSize: 12.5,
  legendSize: 12.5,
  axisSize: 11.5,
  summarySize: 23,
})

export const CHART_DIMENSIONS = Object.freeze({
  trendHeight: 286,
  emptyHeight: 210,
  primaryLineWidth: 2.25,
  secondaryLineWidth: 1.75,
  symbolSize: 5,
  cardPadding: '18px 22px',
})

export const CHART_ANIMATION = Object.freeze({
  duration: 260,
  updateDuration: 160,
  easing: 'cubicOut',
})
