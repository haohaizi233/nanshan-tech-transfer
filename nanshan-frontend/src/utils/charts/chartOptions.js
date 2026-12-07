/**
 * ECharts Option 构建器（Batch C3–C7 / Batch I2）。
 * 纯函数，不依赖 Vue 组件实例，便于单测验证刻度、Tooltip、抽样与 dataZoom 行为。
 */

import { CHART_ANIMATION, CHART_COLORS, CHART_DIMENSIONS, CHART_TYPOGRAPHY } from './chartTheme.js'
import { computeNiceScale } from './chartDataAdapter.js'
import { escapeHtml, formatCompactAxis, formatNumber, isValidFiniteNumber } from './chartFormatters.js'

function computeVisibleMax(series, visibleKeys) {
  let maxVal = 0
  for (const s of series) {
    if (visibleKeys && !visibleKeys.has(s.key)) continue
    for (const v of s.data) {
      if (isValidFiniteNumber(v) && v > maxVal) {
        maxVal = v
      }
    }
  }
  return maxVal
}

function buildXAxisLabelInterval(totalPoints, windowDays) {
  if (totalPoints <= 10 || windowDays <= 7) return 0
  const maxLabels = windowDays >= 90 ? 10 : 8
  const step = Math.max(1, Math.ceil((totalPoints - 1) / (maxLabels - 1)))
  return (index) => index === 0 || index === totalPoints - 1 || index % step === 0
}

export function buildTrendOption({
  labels = [],
  dates = [],
  series = [],
  visibleKeys = null,
  windowDays = 7,
  reducedMotion = false,
} = {}) {
  const visibleMax = computeVisibleMax(series, visibleKeys)
  const yScale = computeNiceScale(visibleMax)
  const useZoom = windowDays >= 90 && labels.length > 31

  const echartsSeries = series
    .filter((s) => !visibleKeys || visibleKeys.has(s.key))
    .map((s) => {
      const isMutedZero = !s.isPrimary && s.isAllZero && visibleMax > 0
      return {
        id: s.key,
        name: s.name,
        type: 'line',
        smooth: false,
        showSymbol: !isMutedZero && labels.length <= 31,
        symbol: 'circle',
        symbolSize: isMutedZero ? 4 : CHART_DIMENSIONS.symbolSize,
        connectNulls: false,
        data: s.data,
        lineStyle: {
          color: s.color,
          width: s.isPrimary ? CHART_DIMENSIONS.primaryLineWidth : CHART_DIMENSIONS.secondaryLineWidth,
          type: s.dashed ? 'dashed' : 'solid',
          opacity: isMutedZero ? 0.45 : 1,
        },
        itemStyle: {
          color: s.color,
          borderColor: CHART_COLORS.surface,
          borderWidth: 1.5,
        },
        emphasis: {
          focus: 'series',
          scale: 1.35,
          lineStyle: {
            width: s.isPrimary ? 3 : 2.5,
            opacity: 1,
          },
        },
        areaStyle: s.isPrimary
          ? {
              color: {
                type: 'linear',
                x: 0,
                y: 0,
                x2: 0,
                y2: 1,
                colorStops: [
                  { offset: 0, color: CHART_COLORS.primaryAreaStart },
                  { offset: 1, color: CHART_COLORS.primaryAreaEnd },
                ],
              },
            }
          : undefined,
      }
    })

  return {
    animation: !reducedMotion,
    animationDuration: reducedMotion ? 0 : CHART_ANIMATION.duration,
    animationDurationUpdate: reducedMotion ? 0 : CHART_ANIMATION.updateDuration,
    animationEasing: CHART_ANIMATION.easing,
    grid: {
      top: 16,
      right: 18,
      bottom: useZoom ? 54 : 28,
      left: 14,
      containLabel: true,
    },
    tooltip: {
      trigger: 'axis',
      confine: true,
      backgroundColor: CHART_COLORS.tooltipBg,
      borderColor: CHART_COLORS.tooltipBorder,
      borderWidth: 1,
      padding: [10, 12],
      textStyle: {
        color: CHART_COLORS.ink,
        fontFamily: CHART_TYPOGRAPHY.fontFamily,
        fontSize: 12.5,
      },
      extraCssText: 'border-radius: 10px; box-shadow: 0 10px 26px -10px rgba(16, 29, 59, 0.22);',
      axisPointer: {
        type: 'line',
        lineStyle: {
          color: '#93B8EA',
          width: 1,
          type: 'dashed',
        },
      },
      formatter(params) {
        if (!Array.isArray(params) || params.length === 0) return ''
        const idx = params[0].dataIndex
        const headerDate = dates[idx] || labels[idx] || ''
        const seriesByKey = new Map(series.map((s) => [s.name, s]))

        const rows = params
          .map((p) => {
            const meta = seriesByKey.get(p.seriesName)
            const unit = meta?.unit ? ` ${escapeHtml(meta.unit)}` : ''
            const rawVal = p.value
            const formatted = isValidFiniteNumber(rawVal)
              ? `${formatNumber(rawVal)}${unit}`
              : '暂无数据'
            const color = escapeHtml(p.color || meta?.color || CHART_COLORS.primary)
            return (
              '<div style="display:flex;align-items:center;justify-content:space-between;gap:18px;line-height:1.75;">'
              + `<span style="display:inline-flex;align-items:center;gap:7px;color:${CHART_COLORS.muted};">`
              + `<i style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${color};"></i>`
              + `${escapeHtml(p.seriesName)}`
              + '</span>'
              + `<strong style="font-variant-numeric:tabular-nums;color:${CHART_COLORS.ink};font-weight:600;">${escapeHtml(formatted)}</strong>`
              + '</div>'
            )
          })
          .join('')

        return (
          `<div style="min-width:168px;">`
          + `<div style="margin-bottom:6px;padding-bottom:5px;border-bottom:1px solid #EEF3FA;font-weight:600;color:${CHART_COLORS.ink};">${escapeHtml(headerDate)}</div>`
          + rows
          + '</div>'
        )
      },
    },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: labels,
      axisLine: {
        lineStyle: { color: CHART_COLORS.splitAxisLine },
      },
      axisTick: {
        show: false,
      },
      axisLabel: {
        color: CHART_COLORS.axisText,
        fontFamily: CHART_TYPOGRAPHY.fontFamily,
        fontSize: CHART_TYPOGRAPHY.axisSize,
        margin: 10,
        hideOverlap: true,
        interval: buildXAxisLabelInterval(labels.length, windowDays),
      },
    },
    yAxis: {
      type: 'value',
      min: yScale.min,
      max: yScale.max,
      interval: yScale.interval,
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: {
        lineStyle: {
          color: CHART_COLORS.gridLine,
          type: 'solid',
        },
      },
      axisLabel: {
        color: CHART_COLORS.axisText,
        fontFamily: CHART_TYPOGRAPHY.fontFamily,
        fontSize: CHART_TYPOGRAPHY.axisSize,
        formatter: formatCompactAxis,
      },
    },
    dataZoom: useZoom
      ? [
          {
            type: 'inside',
            start: 0,
            end: 100,
            zoomOnMouseWheel: false,
            moveOnMouseMove: true,
          },
          {
            type: 'slider',
            height: 18,
            bottom: 6,
            borderColor: CHART_COLORS.dataZoomBorder,
            fillerColor: CHART_COLORS.dataZoomFiller,
            backgroundColor: '#F6F9FE',
            handleStyle: { color: CHART_COLORS.dataZoomHandle },
            showDetail: false,
            showDataShadow: false,
          },
        ]
      : [],
    series: echartsSeries,
  }
}
