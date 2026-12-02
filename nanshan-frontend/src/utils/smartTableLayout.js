// 智能表格列宽分配算法：
// 结合列语义分类（ID / 操作 / 日期 / 状态徽章 / 人员 / 主文本）、P90 内容宽度测量、
// 最小/最大约束与容器可用宽度的弹性盈余/赤字分配，避免“过挤”或“过空”。

const ACTION_RE = /操作|复核结论/
const ID_RE = /^(意向\s*)?ID$|^目标ID$|^序号$|^浏览量$|^耗时$/
const DATETIME_RE = /时间|日期|手机号|联系方式|用户编号|账号/
const BADGE_RE = /状态|分类|类型|级别|处置|角色|来源|预算|地区/
const PERSON_RE = /提交人|发起人|操作人|申请人|联系人|姓名|部门|职务/

const TYPE_PRESETS = {
  action: { fixed: true, minWidth: 90, maxWidth: 340, growWeight: 0, noEllipsis: true },
  id: { fixed: false, minWidth: 58, maxWidth: 96, growWeight: 0, noEllipsis: false },
  datetime: { fixed: false, minWidth: 112, maxWidth: 176, growWeight: 0.2, noEllipsis: false },
  badge: { fixed: false, minWidth: 78, maxWidth: 150, growWeight: 0.35, noEllipsis: false },
  person: { fixed: false, minWidth: 84, maxWidth: 150, growWeight: 0.4, noEllipsis: false },
  primary: { fixed: false, minWidth: 110, maxWidth: 360, growWeight: 2.0, noEllipsis: false }
}

const clamp = (val, min, max) => Math.max(min, Math.min(val, max))

/**
 * 根据表头文案和列特征识别列语义与约束预设。
 */
export function classifyColumn(headerText = '', options = {}) {
  const label = String(headerText || '').trim()
  let colType = options.colType

  if (!colType) {
    if (options.hasButtons || ACTION_RE.test(label)) {
      colType = 'action'
    } else if (ID_RE.test(label)) {
      colType = 'id'
    } else if (DATETIME_RE.test(label)) {
      colType = 'datetime'
    } else if (BADGE_RE.test(label)) {
      colType = 'badge'
    } else if (PERSON_RE.test(label)) {
      colType = 'person'
    } else {
      colType = 'primary'
    }
  }

  const preset = TYPE_PRESETS[colType] || TYPE_PRESETS.primary
  return {
    colType,
    fixed: options.fixed ?? preset.fixed,
    minWidth: options.minWidth ?? preset.minWidth,
    maxWidth: options.maxWidth ?? preset.maxWidth,
    growWeight: options.growWeight ?? preset.growWeight,
    noEllipsis: options.noEllipsis ?? preset.noEllipsis
  }
}

/**
 * 计算数值数组的 p 分位数（默认 P90），避免单条超长脏数据撑爆整列。
 */
export function computePercentile(values = [], p = 0.9) {
  if (!values.length) {
    return 0
  }
  if (values.length <= 5) {
    return Math.max(...values)
  }
  const sorted = [...values].sort((a, b) => a - b)
  const idx = Math.min(sorted.length - 1, Math.max(0, Math.ceil(sorted.length * p) - 1))
  return sorted[idx]
}

/**
 * 计算所有列的最终像素宽度。
 * @param {Array<{headerText?: string, headerWidth?: number, contentWidths?: number[], padding?: number, hasButtons?: boolean, colType?: string, fixed?: boolean, minWidth?: number, maxWidth?: number, growWeight?: number}>} columns
 * @param {number} containerWidth
 * @returns {{ widths: number[], tableWidth: number, overflowX: boolean, specs: Array<object> }}
 */
export function computeSmartColumnWidths(columns, containerWidth) {
  if (!columns || !columns.length) {
    return { widths: [], tableWidth: 0, overflowX: false, specs: [] }
  }

  const safeContainer = Math.max(0, Math.floor(containerWidth || 0))
  const specs = columns.map((col) => classifyColumn(col.headerText, col))

  const preferred = columns.map((col, idx) => {
    const spec = specs[idx]
    const padding = col.padding ?? 24
    const contentP90 = computePercentile(col.contentWidths || [], 0.9)
    const intrinsic = Math.max(col.headerWidth || 0, contentP90) + padding
    if (spec.fixed) {
      return Math.max(spec.minWidth, Math.min(spec.maxWidth, intrinsic))
    }
    return clamp(intrinsic, spec.minWidth, spec.maxWidth)
  })

  const widths = [...preferred]
  const totalPreferred = widths.reduce((sum, w) => sum + w, 0)

  if (safeContainer > 0 && totalPreferred <= safeContainer) {
    // 场景 A：容器宽度充足，按 growWeight 分配盈余空间
    let extra = safeContainer - totalPreferred

    // Pass 1：优先把盈余分配给未达到 maxWidth 的弹性列
    const pass1Pools = widths.map((w, i) =>
      specs[i].growWeight > 0 ? Math.max(0, specs[i].maxWidth - w) : 0
    )
    const pass1WeightSum = specs.reduce(
      (sum, s, i) => sum + (pass1Pools[i] > 0 ? s.growWeight : 0),
      0
    )

    if (pass1WeightSum > 0 && extra > 0) {
      let distributed = 0
      specs.forEach((s, i) => {
        if (pass1Pools[i] > 0) {
          const share = Math.min(pass1Pools[i], extra * (s.growWeight / pass1WeightSum))
          widths[i] += share
          distributed += share
        }
      })
      extra = Math.max(0, extra - distributed)
    }

    // Pass 2：若仍有富余（例如宽屏下所有弹性列已达 maxWidth），继续按 growWeight 分配给弹性列，不撑大 ID / 操作列
    if (extra > 0.5) {
      const pass2WeightSum = specs.reduce((sum, s) => sum + (s.growWeight > 0 ? s.growWeight : 0), 0)
      if (pass2WeightSum > 0) {
        specs.forEach((s, i) => {
          if (s.growWeight > 0) {
            widths[i] += extra * (s.growWeight / pass2WeightSum)
          }
        })
      }
    }
  } else if (safeContainer > 0 && totalPreferred > safeContainer) {
    // 场景 B：容器较窄，严格保证不出现横向滚动条（sum === safeContainer）
    // Pass 1：先按可收缩空间比例把非固定列缩到 minWidth
    const deficit = totalPreferred - safeContainer
    const shrinkPools = widths.map((w, i) =>
      specs[i].fixed ? 0 : Math.max(0, w - specs[i].minWidth)
    )
    const totalShrinkPool = shrinkPools.reduce((sum, p) => sum + p, 0)

    if (totalShrinkPool > 0) {
      const actualReduction = Math.min(deficit, totalShrinkPool)
      widths.forEach((_, i) => {
        if (shrinkPools[i] > 0) {
          widths[i] -= actualReduction * (shrinkPools[i] / totalShrinkPool)
        }
      })
    }

    // Pass 2：若仍超出容器，继续把非固定列压到软下限 36px；仍不够则等比缩放全部列
    let remaining = widths.reduce((sum, w) => sum + w, 0) - safeContainer
    if (remaining > 0.5) {
      const softFloor = 36
      const extraPools = widths.map((w, i) =>
        specs[i].fixed ? 0 : Math.max(0, w - softFloor)
      )
      const extraPoolSum = extraPools.reduce((sum, p) => sum + p, 0)
      if (extraPoolSum > 0) {
        const cut = Math.min(remaining, extraPoolSum)
        widths.forEach((_, i) => {
          if (extraPools[i] > 0) {
            widths[i] -= cut * (extraPools[i] / extraPoolSum)
          }
        })
      }
    }

    const currentSum = widths.reduce((sum, w) => sum + w, 0)
    if (currentSum > safeContainer + 0.5) {
      const scale = safeContainer / currentSum
      widths.forEach((w, i) => {
        widths[i] = w * scale
      })
    }
  }

  const rounded = widths.map((w) => Math.max(24, Math.round(w)))
  let tableWidth = rounded.reduce((sum, w) => sum + w, 0)

  // 消除四舍五入偏差，严格保证 sum(rounded) === safeContainer 且永不横向溢出
  if (safeContainer > 0 && tableWidth !== safeContainer) {
    let diff = safeContainer - tableWidth
    const candidateIdx = rounded.reduce((best, w, i) => {
      if (diff < 0 && w <= 24) return best
      if (specs[i].growWeight > 0 && (best === -1 || w > rounded[best])) return i
      return best
    }, -1)
    const fallbackIdx =
      candidateIdx !== -1
        ? candidateIdx
        : rounded.reduce((best, w, i) => (best === -1 || w > rounded[best] ? i : best), -1)
    if (fallbackIdx !== -1) {
      rounded[fallbackIdx] = Math.max(24, rounded[fallbackIdx] + diff)
      tableWidth = rounded.reduce((sum, w) => sum + w, 0)
    }
  }

  return { widths: rounded, tableWidth, overflowX: false, specs }
}
