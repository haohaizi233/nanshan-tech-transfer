import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8')

test('content governance API exposes report submission and my reports', () => {
  const api = read('../subpackages/tech-transfer/api/content-governance.js')
  assert.match(api, /apiRequest\('POST', '\/reports'/)
  assert.match(api, /apiRequest\('GET', '\/me\/reports'/)
  assert.match(api, /REPORT_REASON_OPTIONS/)
})

test('report dialog is reusable and validates detail before submit', () => {
  const dialog = read('../subpackages/tech-transfer/components/report-dialog.vue')
  assert.match(dialog, /submitContentReport/)
  assert.match(dialog, /请填写举报说明/)
  assert.match(dialog, /\$emit\('submitted'\)/)
})

test('achievement detail has a report entry', () => {
  const page = read('../subpackages/tech-transfer/pages/achievement-detail/achievement-detail.vue')
  assert.match(page, /ReportDialog/)
  assert.match(page, /reportVisible/)
  assert.match(page, /target-type="achievement"/)
  assert.match(page, /class="report-entry"/)
})

test('demand and result detail pages have a report entry', () => {
  const page = read('../subpackages/tech-transfer/pages/dock-detail/dock-detail.vue')
  assert.match(page, /ReportDialog/)
  assert.match(page, /reportTargetType/)
  assert.match(page, /class="report-inline"/)
  // 举报入口必须在页面流内（固定浮动按钮在 H5 会被裁切到屏幕外）
  assert.doesNotMatch(page, /floating-report-btn/)
  assert.match(page, /target-type="reportTargetType"/)
})

test('admin content governance console replaces placeholder', () => {
  const view = read('../../../nanshan-frontend/src/views/admin/ContentView.vue')
  assert.match(view, /admin\/moderation\/records/)
  assert.match(view, /admin\/moderation\/sensitive-words/)
  assert.match(view, /admin\/reports/)
  assert.doesNotMatch(view, /该功能正在开发中/)
})
