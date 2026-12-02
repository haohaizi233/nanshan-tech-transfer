import assert from 'node:assert/strict'
import test from 'node:test'

import {
  classifyColumn,
  computePercentile,
  computeSmartColumnWidths
} from './smartTableLayout.js'

test('classifyColumn identifies id, action, datetime, badge, person and primary columns', () => {
  assert.equal(classifyColumn('ID').colType, 'id')
  assert.equal(classifyColumn('意向 ID').colType, 'id')
  assert.equal(classifyColumn('操作').colType, 'action')
  assert.equal(classifyColumn('复核结论 / 操作').colType, 'action')
  assert.equal(classifyColumn('创建时间').colType, 'datetime')
  assert.equal(classifyColumn('状态').colType, 'badge')
  assert.equal(classifyColumn('提交人').colType, 'person')
  assert.equal(classifyColumn('成果名称').colType, 'primary')
})

test('computePercentile ignores a single extreme outlier when length > 5', () => {
  const widths = [80, 90, 95, 100, 105, 110, 115, 120, 125, 900]
  assert.equal(computePercentile(widths, 0.9), 125)
  assert.equal(computePercentile([50, 120], 0.9), 120)
  assert.equal(computePercentile([], 0.9), 0)
})

test('keeps ID compact and expands primary text columns on wide containers', () => {
  const cols = [
    { headerText: 'ID', headerWidth: 16, contentWidths: [28, 28, 28] },
    { headerText: '成果名称', headerWidth: 56, contentWidths: [140, 150, 160] },
    { headerText: '所属分类', headerWidth: 56, contentWidths: [12, 12, 12] },
    { headerText: '发布单位/团队', headerWidth: 88, contentWidths: [120, 130, 125] },
    { headerText: '提交人', headerWidth: 42, contentWidths: [80, 80, 80] },
    { headerText: '状态', headerWidth: 28, contentWidths: [48, 48, 48] },
    { headerText: '浏览量', headerWidth: 42, contentWidths: [14, 14, 14] },
    { headerText: '创建时间', headerWidth: 56, contentWidths: [110, 110, 110] },
    { headerText: '操作', headerWidth: 28, contentWidths: [110, 110, 110], hasButtons: true }
  ]

  const { widths, tableWidth, overflowX } = computeSmartColumnWidths(cols, 1200)
  assert.equal(overflowX, false)
  assert.equal(tableWidth, 1200)
  assert.ok(widths[0] <= 70, `ID column should stay compact, got ${widths[0]}`)
  assert.ok(widths[1] >= 220, `Primary title column should expand, got ${widths[1]}`)
  assert.ok(widths[8] >= 130 && widths[8] <= 150, `Action column should fit buttons, got ${widths[8]}`)
})

test('shrinks flexible columns gracefully on narrow viewports with zero horizontal overflow', () => {
  const cols = [
    { headerText: 'ID', headerWidth: 16, contentWidths: [28] },
    { headerText: '成果名称', headerWidth: 56, contentWidths: [260] },
    { headerText: '简介', headerWidth: 28, contentWidths: [260] },
    { headerText: '操作', headerWidth: 28, contentWidths: [140], hasButtons: true }
  ]

  const tight = computeSmartColumnWidths(cols, 540)
  assert.equal(tight.overflowX, false)
  assert.equal(tight.tableWidth, 540)
  assert.ok(tight.widths[3] >= 160, 'Fixed action column must not shrink below button width')

  const tiny = computeSmartColumnWidths(cols, 320)
  assert.equal(tiny.overflowX, false)
  assert.equal(tiny.tableWidth, 320)
})
