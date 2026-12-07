/**
 * 推荐运营 KPI 严格质量校验工具（Phase P9-Chart-R1-Hotfix Batch C4/C5）。
 * - 严格转化率必须位于 [0, 1]；
 * - 越界、负数、NaN、Infinity 一律标记为 anomaly（展示「数据异常」），绝不静默 clamp 为 0% 或 100%；
 * - 独立区分 uncollected（尚未采集）与 uncomputable（分母为 0 或缺失 -> 暂无数据）。
 */

import { isValidFiniteNumber } from './chartFormatters.js'

export function evaluateStrictRate(value, { collected = true, denominator = null } = {}) {
  if (collected === false) {
    return {
      status: 'uncollected',
      text: '尚未采集',
      isAnomaly: false,
      rawValue: null,
    }
  }

  if (value === null || value === undefined) {
    return {
      status: 'uncomputable',
      text: '暂无数据',
      isAnomaly: false,
      rawValue: null,
    }
  }

  if (!isValidFiniteNumber(value)) {
    return {
      status: 'anomaly',
      text: '数据异常',
      isAnomaly: true,
      rawValue: value,
    }
  }

  const num = Number(value)
  if (num < 0 || num > 1) {
    return {
      status: 'anomaly',
      text: '数据异常',
      isAnomaly: true,
      rawValue: num,
    }
  }

  if (denominator !== null && denominator !== undefined && (!isValidFiniteNumber(denominator) || Number(denominator) <= 0)) {
    return {
      status: 'uncomputable',
      text: '暂无数据',
      isAnomaly: false,
      rawValue: null,
    }
  }

  return {
    status: 'ok',
    text: `${(num * 100).toFixed(1)}%`,
    isAnomaly: false,
    rawValue: num,
  }
}
