/**
 * 推荐运营 KPI 严格质量校验工具（Phase P9-Chart-R1-Hotfix Batch C4/C5）。
 * - 严格转化率必须位于 [0, 1]；
 * - 越界、负数、NaN、Infinity 一律标记为 anomaly（展示「数据异常」），绝不静默 clamp 为 0% 或 100%；
 * - 独立区分 uncollected（尚未采集）与 uncomputable（分母为 0 或缺失 -> 暂无数据）。
 */

import { isValidFiniteNumber, isValidNonNegativeInteger } from './chartFormatters.js'

export function evaluateStrictRate(
  value,
  {
    collected = true,
    collectionHealth = null,
    numerator = undefined,
    denominator = undefined,
    requireDenominator = true,
    tolerance = 0.0002,
  } = {},
) {
  if (collected === false) {
    return {
      status: 'uncollected',
      text: collectionHealth === 'unavailable' ? '统计暂不可用' : '尚未采集',
      isAnomaly: false,
      rawValue: null,
      reason: collectionHealth === 'unavailable' ? 'collection_unavailable' : 'not_collected',
      collectionHealth: collectionHealth || 'unavailable',
    }
  }

  const hasValue = value !== null && value !== undefined
  const hasDenominator = denominator !== undefined && denominator !== null
  const hasNumerator = numerator !== undefined && numerator !== null

  if (hasDenominator && !isValidNonNegativeInteger(denominator)) {
    return {
      status: 'anomaly',
      text: '数据异常',
      isAnomaly: true,
      rawValue: hasValue ? value : null,
      reason: 'invalid_denominator',
      collectionHealth,
    }
  }

  if (hasNumerator && !isValidNonNegativeInteger(numerator)) {
    return {
      status: 'anomaly',
      text: '数据异常',
      isAnomaly: true,
      rawValue: hasValue ? value : null,
      reason: 'invalid_numerator',
      collectionHealth,
    }
  }

  if (hasNumerator && hasDenominator && Number(numerator) > Number(denominator)) {
    return {
      status: 'anomaly',
      text: '数据异常',
      isAnomaly: true,
      rawValue: hasValue ? value : null,
      reason: 'numerator_gt_denominator',
      collectionHealth,
    }
  }

  if (!hasValue) {
    if (hasDenominator && Number(denominator) > 0 && hasNumerator) {
      return {
        status: 'anomaly',
        text: '数据异常',
        isAnomaly: true,
        rawValue: null,
        reason: 'missing_rate_with_counts',
        collectionHealth,
      }
    }
    return {
      status: 'uncomputable',
      text: '暂无数据',
      isAnomaly: false,
      rawValue: null,
      reason: hasDenominator && Number(denominator) === 0 ? 'zero_denominator' : 'missing_value',
      collectionHealth,
    }
  }

  if (!isValidFiniteNumber(value)) {
    return {
      status: 'anomaly',
      text: '数据异常',
      isAnomaly: true,
      rawValue: value,
      reason: 'non_finite_value',
      collectionHealth,
    }
  }

  const num = Number(value)
  if (num < 0 || num > 1) {
    return {
      status: 'anomaly',
      text: '数据异常',
      isAnomaly: true,
      rawValue: num,
      reason: 'out_of_range',
      collectionHealth,
    }
  }

  if (!hasDenominator) {
    if (requireDenominator) {
      return {
        status: 'anomaly',
        text: '数据异常',
        isAnomaly: true,
        rawValue: num,
        reason: 'missing_denominator',
        collectionHealth,
      }
    }
  } else if (Number(denominator) <= 0) {
    return {
      status: 'anomaly',
      text: '数据异常',
      isAnomaly: true,
      rawValue: num,
      reason: 'zero_denominator_with_value',
      collectionHealth,
    }
  } else if (hasNumerator) {
    const expected = Number(numerator) / Number(denominator)
    if (Math.abs(num - expected) > tolerance) {
      return {
        status: 'anomaly',
        text: '数据异常',
        isAnomaly: true,
        rawValue: num,
        reason: 'rate_mismatch',
        collectionHealth,
      }
    }
  }

  return {
    status: 'ok',
    text: `${(num * 100).toFixed(1)}%`,
    isAnomaly: false,
    rawValue: num,
    reason: 'ok',
    collectionHealth,
  }
}
