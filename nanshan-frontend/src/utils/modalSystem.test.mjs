import test from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'

const srcRoot = join(import.meta.dirname, '..')

function collectVueFiles(dir) {
  const results = []
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry)
    if (statSync(full).isDirectory()) {
      results.push(...collectVueFiles(full))
    } else if (entry.endsWith('.vue')) {
      results.push(full)
    }
  }
  return results
}

test('BaseModal and BaseDrawer are globally registered with modal-system.css in main.js', () => {
  const mainJs = readFileSync(join(srcRoot, 'main.js'), 'utf8')
  assert.match(mainJs, /import BaseModal from '\.\/components\/common\/BaseModal\.vue'/)
  assert.match(mainJs, /import BaseDrawer from '\.\/components\/common\/BaseDrawer\.vue'/)
  assert.match(mainJs, /import '\.\/styles\/modal-system\.css'/)
  assert.match(mainJs, /app\.component\('BaseModal', BaseModal\)/)
  assert.match(mainJs, /app\.component\('BaseDrawer', BaseDrawer\)/)
})

test('all admin views and shared admin dialogs use BaseModal or BaseDrawer instead of legacy modal masks', () => {
  const targets = [
    ...collectVueFiles(join(srcRoot, 'views', 'admin')),
    join(srcRoot, 'components', 'admin', 'AdminStepUpDialog.vue'),
    join(srcRoot, 'components', 'layout', 'AdminHeader.vue'),
  ]
  const legacyMaskPattern = /\bclass="(modal-mask|drawer-mask|account-mask|stepup-backdrop|mask)"/
  for (const file of targets) {
    const content = readFileSync(file, 'utf8')
    assert.doesNotMatch(
      content,
      legacyMaskPattern,
      `${file} still uses a legacy modal/drawer mask instead of BaseModal/BaseDrawer`
    )
  }
})
