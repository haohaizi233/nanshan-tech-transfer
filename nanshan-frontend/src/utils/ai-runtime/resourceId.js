/**
 * 自动资源 ID 生成（服务 / 模型）。
 *
 * 后端 Schema 约束（modules/ai_runtime/schema.py Slug）：
 *   ^[a-z0-9][a-z0-9_-]{0,63}$
 * 已存在资源的 ID 不得改变；普通用户无需手动填写内部 ID。
 */

const SLUG_PATTERN = /^[a-z0-9][a-z0-9_-]{0,63}$/

export function isValidResourceId(value) {
  return SLUG_PATTERN.test(String(value || ''))
}

function slugify(input) {
  const ascii = String(input || '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
  return ascii.slice(0, 40)
}

function shortSuffix(seed = '') {
  let hash = 2166136261
  const source = `${seed}:${Date.now().toString(36)}:${Math.random().toString(36).slice(2, 8)}`
  for (let i = 0; i < source.length; i += 1) {
    hash ^= source.charCodeAt(i)
    hash = Math.imul(hash, 16777619)
  }
  return (hash >>> 0).toString(36).slice(0, 6)
}

/**
 * 生成符合后端约束且在现有集合内唯一的资源 ID。
 * @param {string} prefix 语义前缀（如 'svc' / 'model'）
 * @param {Iterable<string>} existingIds 已占用 ID
 * @param {string} hint 可选的名称提示（英文部分进入 ID）
 */
export function generateResourceId(prefix = 'res', existingIds = [], hint = '') {
  const taken = new Set([...(existingIds || [])].map((item) => String(item)))
  const base = slugify(hint) || slugify(prefix) || 'res'
  let candidate = `${base}-${shortSuffix(hint)}`
  if (!isValidResourceId(candidate)) candidate = `res-${shortSuffix(hint)}`
  let attempt = 0
  while (taken.has(candidate) && attempt < 32) {
    candidate = `${base}-${shortSuffix(`${hint}:${attempt}`)}`
    attempt += 1
  }
  return candidate.slice(0, 64)
}
