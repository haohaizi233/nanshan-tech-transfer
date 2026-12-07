export function dispatchAdminNotificationRefresh(reason = '') {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    const evt = typeof CustomEvent === 'function'
      ? new CustomEvent('nanshan-admin-notification-refresh', { detail: { reason } })
      : new Event('nanshan-admin-notification-refresh')
    window.dispatchEvent(evt)
  }
}

export function dispatchCacheInvalidated(tags = []) {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    const list = Array.isArray(tags) ? tags : [tags]
    const evt = typeof CustomEvent === 'function'
      ? new CustomEvent('nanshan-admin-cache-invalidated', { detail: { tags: list } })
      : new Event('nanshan-admin-cache-invalidated')
    window.dispatchEvent(evt)
  }
}
