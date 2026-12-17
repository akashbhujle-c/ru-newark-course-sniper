async function req(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
    credentials: 'same-origin',
  })
  let data = null
  try { data = await res.json() } catch { /* empty body */ }
  if (!res.ok) {
    const msg = data?.detail
      ? (typeof data.detail === 'string' ? data.detail : data.detail.map(d => d.msg).join('; '))
      : `HTTP ${res.status}`
    throw new Error(msg)
  }
  return data
}

export const api = {
  meta: () => req('GET', '/api/meta'),
  status: () => req('GET', '/api/status'),
  search: (q, year, term, campus) =>
    req('GET', `/api/search?${new URLSearchParams({ q, year, term, campus })}`),
  watches: () => req('GET', '/api/watches'),
  addWatch: (year, term, index, campus) => req('POST', '/api/watches', { year, term, index, campus }),
  setActive: (id, active) => req('PATCH', `/api/watches/${id}`, { active }),
  removeWatch: (id) => req('DELETE', `/api/watches/${id}`),
  checkNow: () => req('POST', '/api/check'),
  prefs: () => req('GET', '/api/preferences'),
  savePrefs: (p) => req('PUT', '/api/preferences', p),
  testNotify: (channels) => req('POST', '/api/notifications/test', channels ? { channels } : {}),
  events: (after = 0) => req('GET', `/api/events?after=${after}&limit=100`),
}

export function timeAgo(iso) {
  if (!iso) return 'never'
  const t = typeof iso === 'number' ? iso * 1000 : Date.parse(iso)
  const s = Math.round((Date.now() - t) / 1000)
  if (s < 0) return `in ${Math.abs(s)}s`
  if (s < 60) return `${s}s ago`
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  return new Date(t).toLocaleDateString()
}
