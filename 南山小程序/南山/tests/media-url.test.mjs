import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  isImageMedia,
  mediaDisplayUrl,
  resolveMediaUrl,
  splitDemandAttachments,
  withMediaAccessToken,
} from '../subpackages/tech-transfer/api/media-url.mjs'
import { resolveServiceOrigin } from '../subpackages/tech-transfer/api/api-origin.js'

test('relative file paths become absolute URLs for WeChat image tags', () => {
  const env = { hostMode: 'ainanshan', apiBase: 'https://api.example.com' }
  assert.equal(
    resolveMediaUrl('/api/tech-transfer/v1/files/12', env),
    'https://api.example.com/api/tech-transfer/v1/files/12',
  )
  assert.equal(resolveMediaUrl('wxfile://tmp/a.png', env), 'wxfile://tmp/a.png')
  assert.equal(resolveMediaUrl('https://cdn.example.com/a.png', env), 'https://cdn.example.com/a.png')
})

test('local host mode still follows the H5 tunnel origin rule', () => {
  assert.equal(
    resolveServiceOrigin(
      { appEnv: 'local', hostMode: 'local', apiBase: 'http://127.0.0.1:8787' },
      { protocol: 'http:', hostname: '192.168.1.8', port: '8077' },
    ),
    'http://192.168.1.8:8025',
  )
})

test('same-origin H5 deployment keeps pageLocation.origin so base /h5/ does not rewrite /api/ URLs', () => {
  const publicLoc = {
    protocol: 'https:',
    hostname: 'inanshan.sjhcip.com',
    port: '',
    origin: 'https://inanshan.sjhcip.com',
  }
  const env = { appEnv: 'local', hostMode: 'local' }
  assert.equal(
    resolveMediaUrl('/api/tech-transfer/v1/files/1486', env, publicLoc),
    'https://inanshan.sjhcip.com/api/tech-transfer/v1/files/1486',
  )
  for (const path of ['/api/tech-transfer/v1/capital-icons/poc.png', '/api/tech-transfer/v1/institutions/101/icon.png']) {
    assert.equal(resolveMediaUrl(path, env, publicLoc), `${publicLoc.origin}${path}`)
  }
  assert.equal(
    mediaDisplayUrl(
      { url: '/api/tech-transfer/v1/files/1486?variant=thumbnail' },
      { appEnv: 'production', hostMode: 'local' },
      '',
      publicLoc,
    ),
    'https://inanshan.sjhcip.com/api/tech-transfer/v1/files/1486?variant=thumbnail',
  )
})

test('achievement-list resets coverErrored on refresh, avoids Vue2 $set, and does not cache coverErrored', () => {
  const src = readFileSync(
    new URL('../subpackages/tech-transfer/pages/achievement-list/achievement-list.vue', import.meta.url),
    'utf8',
  )
  assert.doesNotMatch(src, /fields:\s*\[[^\]]*coverErrored/)
  assert.match(src, /if\s*\(reset\)\s*\{[\s\S]*?this\.coverErrored\s*=\s*\{\}/)
  assert.doesNotMatch(src, /\$set\(this\.coverErrored/)
})

test('display URL prefers the local temp path and appends access_token only for trusted internal files', () => {
  const env = { hostMode: 'ainanshan', apiBase: 'https://api.example.com' }
  assert.equal(
    mediaDisplayUrl({ localPath: 'wxfile://tmp/a.png', url: '/api/tech-transfer/v1/files/1' }, env, 'tok'),
    'wxfile://tmp/a.png',
  )
  assert.equal(
    withMediaAccessToken('https://api.example.com/api/tech-transfer/v1/files/1', 'tok', env),
    'https://api.example.com/api/tech-transfer/v1/files/1?access_token=tok',
  )
})

test('A01 security: zero credentials leaked to external, lookalike, credentialed, downgraded, or public URLs', () => {
  const env = { hostMode: 'ainanshan', apiBase: 'https://api.example.com' }
  const dummyAccessTok = 'dummy.access.jwt'
  const dummyFileTok = '42:12:9999999999:' + 'a'.repeat(64)

  // 1. Same-origin private file attaches token
  assert.equal(
    mediaDisplayUrl({ url: '/api/tech-transfer/v1/files/12' }, env, dummyAccessTok),
    'https://api.example.com/api/tech-transfer/v1/files/12?access_token=dummy.access.jwt',
  )

  // 2. Short-lived fileToken is preferred over access_token
  assert.equal(
    mediaDisplayUrl({ url: '/api/tech-transfer/v1/files/12', fileToken: dummyFileTok }, env, dummyAccessTok),
    `https://api.example.com/api/tech-transfer/v1/files/12?file_token=${encodeURIComponent(dummyFileTok)}`,
  )

  // 3. Same-origin public routes & explicit isPublic never receive tokens
  assert.equal(
    mediaDisplayUrl({ url: '/api/tech-transfer/v1/capital-icons/poc.png' }, env, dummyAccessTok),
    'https://api.example.com/api/tech-transfer/v1/capital-icons/poc.png',
  )
  assert.equal(
    mediaDisplayUrl({ url: '/api/tech-transfer/v1/files/12', isPublic: true }, env, dummyAccessTok),
    'https://api.example.com/api/tech-transfer/v1/files/12',
  )

  // 4. External URLs never receive tokens
  assert.equal(
    mediaDisplayUrl({ url: 'https://cdn.evil.example/img.png' }, env, dummyAccessTok),
    'https://cdn.evil.example/img.png',
  )

  // 5. Malicious lookalike prefix domain never receives tokens
  assert.equal(
    mediaDisplayUrl({ url: 'https://api.example.com.evil.com/api/tech-transfer/v1/files/12' }, env, dummyAccessTok),
    'https://api.example.com.evil.com/api/tech-transfer/v1/files/12',
  )

  // 6. URLs with embedded username/password never receive tokens
  assert.equal(
    withMediaAccessToken('https://user:pass@api.example.com/api/tech-transfer/v1/files/12', dummyAccessTok, env),
    'https://user:pass@api.example.com/api/tech-transfer/v1/files/12',
  )

  // 7. Protocol-relative URLs are not rewritten with trusted origin and never receive tokens
  assert.equal(
    mediaDisplayUrl({ url: '//evil.example/api/tech-transfer/v1/files/12' }, env, dummyAccessTok),
    '//evil.example/api/tech-transfer/v1/files/12',
  )

  // 8. HTTP downgrade when trusted origin is HTTPS never receives tokens
  assert.equal(
    mediaDisplayUrl({ url: 'http://api.example.com/api/tech-transfer/v1/files/12' }, env, dummyAccessTok),
    'http://api.example.com/api/tech-transfer/v1/files/12',
  )

  // 9. Path traversal / encoded slash never receives tokens
  assert.equal(
    withMediaAccessToken('https://api.example.com/api/tech-transfer/v1/files/12%2f..%2fevil', dummyAccessTok, env),
    'https://api.example.com/api/tech-transfer/v1/files/12%2f..%2fevil',
  )

  // 10. Preserves #fragment and avoids duplicate token params
  assert.equal(
    mediaDisplayUrl({ url: '/api/tech-transfer/v1/files/12?variant=thumbnail#preview' }, env, dummyAccessTok),
    'https://api.example.com/api/tech-transfer/v1/files/12?variant=thumbnail&access_token=dummy.access.jwt#preview',
  )
  assert.equal(
    withMediaAccessToken('https://api.example.com/api/tech-transfer/v1/files/12?access_token=old', dummyAccessTok, env),
    'https://api.example.com/api/tech-transfer/v1/files/12?access_token=old',
  )

  // 11. Refresh token is never attached
  const refreshPayload = Buffer.from(JSON.stringify({ sub: '1', type: 'refresh' })).toString('base64url')
  assert.equal(
    mediaDisplayUrl({ url: '/api/tech-transfer/v1/files/12' }, env, `hdr.${refreshPayload}.sig`),
    'https://api.example.com/api/tech-transfer/v1/files/12',
  )

  // 12. Account switch with empty token clears credentials
  assert.equal(
    mediaDisplayUrl({ url: '/api/tech-transfer/v1/files/12' }, env, ''),
    'https://api.example.com/api/tech-transfer/v1/files/12',
  )
})

test('demand attachments split images from downloadable files', () => {
  const split = splitDemandAttachments([
    { fileId: 1, role: 'image', name: 'a.png' },
    { fileId: 2, role: 'attachment', name: 'spec.pdf', mimeType: 'application/pdf' },
    { fileId: 3, role: 'attachment', name: 'photo.jpg' },
  ])
  assert.deepEqual(split.images.map((item) => item.fileId), [1, 3])
  assert.deepEqual(split.files.map((item) => item.fileId), [2])
  assert.equal(isImageMedia({ mimeType: 'image/jpeg' }), true)
})
