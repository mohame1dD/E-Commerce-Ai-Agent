const BASE = import.meta.env.VITE_API_BASE || '/api'

export class ApiError extends Error {
  constructor(status, body) {
    const err = body?.error || {}
    super(err.message || body?.detail || `Request failed (${status})`)
    this.status = status
    this.code = err.code
    this.details = err.details
  }
}

export function getToken() {
  try { return localStorage.getItem('ns_token') } catch { return null }
}
export function setToken(t) {
  try { t ? localStorage.setItem('ns_token', t) : localStorage.removeItem('ns_token') } catch { /* storage unavailable */ }
}

export async function api(path, { method = 'GET', body, headers = {}, form } = {}) {
  const h = { ...headers }
  const token = getToken()
  if (token) h.Authorization = `Bearer ${token}`
  let payload
  if (form) payload = form
  else if (body !== undefined) { h['Content-Type'] = 'application/json'; payload = JSON.stringify(body) }
  const res = await fetch(`${BASE}${path}`, { method, headers: h, body: payload })
  const text = await res.text()
  let data = null
  try { data = text ? JSON.parse(text) : null } catch { data = { detail: text } }
  if (!res.ok) {
    if (res.status === 401 && token) window.dispatchEvent(new Event('ns:unauthorized'))
    throw new ApiError(res.status, data)
  }
  return data
}

/** POST with Server-Sent Events response. onEvent receives parsed JSON events. */
export async function streamPost(path, body, onEvent, signal) {
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST', signal,
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` },
    body: JSON.stringify(body),
  })
  if (!res.ok || !res.body) {
    let data = null
    try { data = await res.json() } catch { /* ignore */ }
    throw new ApiError(res.status, data)
  }
  const reader = res.body.getReader()
  const dec = new TextDecoder()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    let i
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, i)
      buf = buf.slice(i + 2)
      const line = chunk.split('\n').find((l) => l.startsWith('data: '))
      if (line) { try { onEvent(JSON.parse(line.slice(6))) } catch { /* malformed event */ } }
    }
  }
}

export const money = (v, cur = 'USD') =>
  v == null || Number.isNaN(Number(v)) ? '' : new Intl.NumberFormat('en-US', { style: 'currency', currency: cur }).format(Number(v))

export const fmtDate = (iso, lang = 'en', opts = { weekday: 'short', day: 'numeric', month: 'short' }) => {
  if (!iso) return ''
  const d = iso.length === 10 ? new Date(iso + 'T12:00:00') : new Date(iso)
  try { return d.toLocaleDateString(lang === 'ar-LB' ? 'ar-LB' : lang, opts) } catch { return d.toDateString() }
}

export const fmtDateTime = (iso, lang = 'en') => {
  if (!iso) return ''
  try { return new Date(iso).toLocaleString(lang === 'ar-LB' ? 'ar-LB' : lang, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) } catch { return iso }
}

export const imgUrl = (u) => (u && u.startsWith('/api') ? u.replace(/^\/api/, BASE) : u)

/** Upload one file as multipart/form-data. */
export async function upload(path, file) {
  const form = new FormData()
  form.append('file', file)
  return api(path, { method: 'POST', form })
}

const blobCache = new Map()
/** Fetch a protected image with the auth header and return an object URL (cached). */
export async function authedObjectUrl(url) {
  if (blobCache.has(url)) return blobCache.get(url)
  const res = await fetch(imgUrl(url), { headers: { Authorization: `Bearer ${getToken()}` } })
  if (!res.ok) throw new Error('Image unavailable')
  const u = URL.createObjectURL(await res.blob())
  blobCache.set(url, u)
  return u
}
