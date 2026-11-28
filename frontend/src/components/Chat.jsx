import { useCallback, useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { History, ImagePlus, Loader2, Maximize2, Plus, SendHorizontal, ThumbsDown, ThumbsUp, X } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { api, authedObjectUrl, streamPost, upload } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { useStore } from '../lib/store'
import { BlockList } from './blocks/Blocks'

const SUGGESTIONS = [
  "I'm looking for a black jacket under $50",
  'Where is my last order?',
  'I need a gift for my brother, budget $30',
  'wen sar talabe?',
]

const MAX_IMAGES = 4
const ACCEPT = 'image/jpeg,image/png,image/webp,image/gif'

export function AuthImage({ url, alt = '', className = '' }) {
  const [src, setSrc] = useState(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let live = true
    authedObjectUrl(url).then((u) => live && setSrc(u)).catch(() => live && setFailed(true))
    return () => { live = false }
  }, [url])
  if (failed) return <span className={`flex items-center justify-center bg-canvas text-[11px] text-muted ${className}`}>Image unavailable</span>
  if (!src) return <span className={`block animate-pulse bg-canvas ${className}`} aria-hidden />
  return <img src={src} alt={alt} className={className} />
}

function Bubble({ m, onSend, interactive, onFeedback }) {
  if (m.role === 'event') {
    return <div className="mx-auto max-w-[90%] rounded-full bg-warn-soft px-3 py-1 text-center text-[12px] text-warn">{m.content}</div>
  }
  const mine = m.role === 'user'
  const pics = m.attachments || []
  return (
    <div className={`flex min-w-0 flex-col gap-2 ${mine ? 'items-end' : 'items-start'}`}>
      {mine && pics.length > 0 && (
        <div className="flex max-w-[88%] flex-wrap justify-end gap-1.5">
          {pics.map((a) => a.preview
            ? <img key={a.attachment_id} src={a.preview} alt="Your photo" className="h-24 w-24 rounded-card border border-line object-cover" />
            : <AuthImage key={a.attachment_id} url={a.url} alt="Your photo" className="h-24 w-24 rounded-card border border-line object-cover" />)}
        </div>
      )}
      {m.content && (
        <div dir="auto" className={`min-w-0 max-w-[88%] rounded-card px-3.5 py-2.5 ${mine ? 'rounded-ee-sm bg-ink text-white' : 'rounded-es-sm border border-line bg-white'}`}>
          {mine ? <p className="wrap-anywhere whitespace-pre-wrap text-[15px]">{m.content}</p> : (
            <div className="md"><ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml>{m.content}</ReactMarkdown></div>
          )}
        </div>
      )}
      {!mine && m.blocks?.length > 0 && <div className="w-full min-w-0"><BlockList blocks={m.blocks} onSend={onSend} interactive={interactive} /></div>}
      {!mine && m.id && onFeedback && (
        <div className="flex gap-1 text-muted">
          <button className={`rounded p-1 hover:text-ink ${m.feedback === 1 ? 'text-harbor' : ''}`} aria-label="Helpful" onClick={() => onFeedback(m, 1)}><ThumbsUp className="h-3.5 w-3.5" /></button>
          <button className={`rounded p-1 hover:text-ink ${m.feedback === -1 ? 'text-danger' : ''}`} aria-label="Not helpful" onClick={() => onFeedback(m, -1)}><ThumbsDown className="h-3.5 w-3.5" /></button>
        </div>
      )}
    </div>
  )
}

export function ChatView({ variant = 'panel', onClose }) {
  const { t } = useI18n()
  const { user, chatSeed, setChatSeed, refreshCart, refreshNotifications } = useStore()
  const nav = useNavigate()
  const [convId, setConvId] = useState(() => { try { return Number(localStorage.getItem('ns_conv')) || null } catch { return null } })
  const [msgs, setMsgs] = useState([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState('')
  const [error, setError] = useState(null)
  const [llm, setLlm] = useState(null)
  const [showHistory, setShowHistory] = useState(false)
  const [history, setHistory] = useState([])
  const [pending, setPending] = useState([]) // [{attachment_id, preview, uploading, error}]
  const scroller = useRef(null)
  const inputRef = useRef(null)
  const fileRef = useRef(null)

  const addFiles = async (files) => {
    const list = Array.from(files || []).slice(0, MAX_IMAGES - pending.length)
    for (const f of list) {
      const key = `${Date.now()}-${f.name}`
      const preview = URL.createObjectURL(f)
      setPending((p) => [...p, { key, preview, uploading: true }])
      try {
        if (f.size > 8 * 1024 * 1024) throw new Error('Images must be under 8 MB.')
        const r = await upload('/chat/attachments', f)
        setPending((p) => p.map((x) => x.key === key ? { ...x, uploading: false, attachment_id: r.attachment_id } : x))
      } catch (e) {
        setPending((p) => p.filter((x) => x.key !== key))
        setError(e.message || 'Upload failed.')
      }
    }
    if (fileRef.current) fileRef.current.value = ''
  }

  useEffect(() => { api('/chat/status').then(setLlm).catch(() => {}) }, [])

  const load = useCallback(async (id) => {
    try {
      const r = await api(`/chat/conversations/${id}/messages`)
      setMsgs(r.messages)
    } catch { setConvId(null); try { localStorage.removeItem('ns_conv') } catch { /* */ } }
  }, [])

  useEffect(() => { if (convId && user) load(convId) }, [convId, user, load])
  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: 'smooth' }) }, [msgs, status])

  const ensureConv = async () => {
    if (convId) return convId
    const c = await api('/chat/conversations', { method: 'POST' })
    setConvId(c.id)
    try { localStorage.setItem('ns_conv', String(c.id)) } catch { /* */ }
    return c.id
  }

  const send = useCallback(async (text, confirmId) => {
    const msg = (text ?? input).trim()
    const ready = text == null ? pending.filter((p) => p.attachment_id) : []
    if ((!msg && !ready.length) || busy || pending.some((p) => p.uploading)) return
    setInput('')
    setPending([])
    setError(null)
    setBusy(true)
    setStatus(t('thinking'))
    const optimistic = { role: 'user', content: msg, tmp: true, attachments: ready.map((p) => ({ attachment_id: p.attachment_id, preview: p.preview })) }
    setMsgs((m) => [...m, optimistic, { role: 'assistant', content: '', streaming: true }])
    try {
      const id = await ensureConv()
      let final = null
      let streamed = ''
      await streamPost(`/chat/conversations/${id}/stream`, { message: msg, attachment_ids: ready.map((p) => p.attachment_id), meta: confirmId ? { confirm_action_id: confirmId, source: 'button' } : {} }, (ev) => {
        if (ev.type === 'status' || ev.type === 'tool') setStatus(ev.text)
        if (ev.type === 'delta') {
          streamed += ev.text
          setMsgs((m) => { const c = [...m]; c[c.length - 1] = { role: 'assistant', content: streamed, streaming: true }; return c })
        }
        if (ev.type === 'final') final = ev.message
        if (ev.type === 'error') throw Object.assign(new Error(ev.error.message), { code: ev.error.code })
      })
      if (final) setMsgs((m) => [...m.slice(0, -2).filter((x) => !x.tmp), { ...optimistic, tmp: false }, final])
      else setMsgs((m) => m.filter((x) => !x.streaming))
      refreshCart(); refreshNotifications()
    } catch (e) {
      setMsgs((m) => m.filter((x) => !x.streaming && !x.tmp))
      setError(e.message || 'Message failed to send.')
      setInput(msg)
      setPending(ready)
    } finally {
      setBusy(false); setStatus('')
      inputRef.current?.focus()
    }
  }, [input, busy, convId, pending]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (chatSeed && user) { const s = chatSeed; setChatSeed(null); send(s) }
  }, [chatSeed, user]) // eslint-disable-line react-hooks/exhaustive-deps

  const newChat = () => { setConvId(null); setMsgs([]); setError(null); try { localStorage.removeItem('ns_conv') } catch { /* */ } }
  const feedback = async (m, v) => {
    try { await api(`/chat/messages/${m.id}/feedback`, { method: 'POST', body: { value: m.feedback === v ? 0 : v } }); setMsgs((all) => all.map((x) => x.id === m.id ? { ...x, feedback: m.feedback === v ? null : v } : x)) } catch { /* */ }
  }
  const openHistory = async () => { setShowHistory((s) => !s); try { setHistory(await api('/chat/conversations')) } catch { /* */ } }

  if (!user || user.role !== 'customer') {
    return (
      <div className="flex h-full flex-col items-start gap-3 p-5">
        <h2 className="text-lg font-semibold">{t('assistantTitle')}</h2>
        <p className="text-muted">Sign in to chat with Nova about products, your cart, deliveries and orders.</p>
        <Link to="/login" className="btn-primary" onClick={onClose}>{t('signIn')}</Link>
      </div>
    )
  }
  const lastAssistantIdx = msgs.map((m) => m.role).lastIndexOf('assistant')

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex shrink-0 items-center gap-2 border-b border-line bg-white px-3 py-2.5">
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-harbor font-display text-sm font-bold text-white" aria-hidden>N</span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold">Nova</p>
          <p className="truncate text-[12px] text-muted">{llm && !llm.configured ? 'Language model not configured' : t('assistantHint')}</p>
        </div>
        <button className="rounded-ctl p-2 hover:bg-canvas" onClick={openHistory} aria-label="Conversation history"><History className="h-4 w-4" /></button>
        <button className="rounded-ctl p-2 hover:bg-canvas" onClick={newChat} aria-label={t('newChat')}><Plus className="h-4 w-4" /></button>
        {variant === 'panel' && <button className="hidden rounded-ctl p-2 hover:bg-canvas sm:block" aria-label="Open full page" onClick={() => { onClose?.(); nav('/assistant') }}><Maximize2 className="h-4 w-4" /></button>}
        {onClose && <button className="rounded-ctl p-2 hover:bg-canvas" onClick={onClose} aria-label="Close assistant"><X className="h-4 w-4" /></button>}
      </header>
      {showHistory && (
        <div className="max-h-56 shrink-0 overflow-y-auto border-b border-line bg-white p-2">
          {history.map((h) => (
            <button key={h.id} className={`block w-full truncate rounded-ctl px-2.5 py-2 text-start text-sm hover:bg-canvas ${h.id === convId ? 'font-semibold' : ''}`}
              onClick={() => { setConvId(h.id); try { localStorage.setItem('ns_conv', String(h.id)) } catch { /* */ } setShowHistory(false) }}>{h.title}</button>
          ))}
          {!history.length && <p className="p-2 text-sm text-muted">No earlier conversations.</p>}
        </div>
      )}
      <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-3 py-4" aria-live="polite">
        <div className={`mx-auto flex min-w-0 flex-col gap-4 ${variant === 'page' ? 'max-w-3xl' : ''}`}>
          {!msgs.length && (
            <div className="flex flex-col gap-3 pt-2">
              <p className="font-display text-xl font-semibold">Hi {user.full_name.split(' ')[0]}, what are you shopping for?</p>
              <p className="text-sm text-muted">I can find products, manage your cart, book a delivery time and sort out orders. English, Français, العربية, or Arabizi.</p>
              <div className="flex flex-wrap gap-2">
                {SUGGESTIONS.map((s) => <button key={s} dir="auto" className="chip px-3 py-1.5 text-[13px] text-ink hover:border-ink/40" onClick={() => send(s)}>{s}</button>)}
              </div>
            </div>
          )}
          {msgs.map((m, i) => (
            <Bubble key={m.id || `t${i}`} m={m} onSend={send} interactive={!busy && i === lastAssistantIdx} onFeedback={m.id ? feedback : null} />
          ))}
          {busy && status && (
            <div className="flex items-center gap-2 text-[13px] text-muted" role="status"><Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />{status}</div>
          )}
        </div>
      </div>
      {error && <div className="shrink-0 border-t border-danger/30 bg-danger-soft px-3 py-2 text-[13px] text-danger" role="alert">{error}</div>}
      <form className="shrink-0 border-t border-line bg-white p-2.5 pb-[max(0.625rem,env(safe-area-inset-bottom))]" onSubmit={(e) => { e.preventDefault(); send() }}
        onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); addFiles(e.dataTransfer.files) }}>
        {pending.length > 0 && (
          <div className={`mx-auto mb-2 flex flex-wrap gap-2 ${variant === 'page' ? 'max-w-3xl' : ''}`}>
            {pending.map((p) => (
              <div key={p.key} className="relative h-16 w-16 shrink-0">
                <img src={p.preview} alt="Attachment preview" className={`h-16 w-16 rounded-ctl border border-line object-cover ${p.uploading ? 'opacity-50' : ''}`} />
                {p.uploading && <Loader2 className="absolute inset-0 m-auto h-5 w-5 animate-spin text-ink" aria-label="Uploading" />}
                <button type="button" onClick={() => setPending((all) => all.filter((x) => x.key !== p.key))} aria-label="Remove image"
                  className="absolute -end-1.5 -top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-ink text-white"><X className="h-3 w-3" /></button>
              </div>
            ))}
          </div>
        )}
        <div className={`mx-auto flex items-end gap-2 ${variant === 'page' ? 'max-w-3xl' : ''}`}>
          <input ref={fileRef} type="file" accept={ACCEPT} multiple className="sr-only" id={`chat-file-${variant}`} onChange={(e) => addFiles(e.target.files)} />
          <label htmlFor={`chat-file-${variant}`} title="Attach a photo" aria-label="Attach a photo"
            className={`btn-ghost h-[44px] w-[44px] shrink-0 cursor-pointer px-0 ${pending.length >= MAX_IMAGES ? 'pointer-events-none opacity-40' : ''}`}>
            <ImagePlus className="h-4 w-4" />
          </label>
          <label htmlFor={`chat-input-${variant}`} className="sr-only">{t('typeMessage')}</label>
          <textarea id={`chat-input-${variant}`} ref={inputRef} dir="auto" rows={1} value={input} maxLength={4000} placeholder={t('typeMessage')}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }}
            onPaste={(e) => { const f = Array.from(e.clipboardData?.files || []).filter((x) => x.type.startsWith('image/')); if (f.length) { e.preventDefault(); addFiles(f) } }}
            className="input max-h-36 min-h-[44px] flex-1 resize-none" />
          <button type="submit" className="btn-signal h-[44px] w-[44px] shrink-0 px-0" disabled={busy || pending.some((p) => p.uploading) || (!input.trim() && !pending.length)} aria-label={t('send')}>
            <SendHorizontal className="h-4 w-4 rtl:-scale-x-100" />
          </button>
        </div>
      </form>
    </div>
  )
}

export function ChatPanel() {
  const { chatOpen, setChatOpen } = useStore()
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && setChatOpen(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [setChatOpen])
  if (!chatOpen) return null
  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Nova assistant">
      <button className="absolute inset-0 hidden bg-ink/30 sm:block" aria-label="Close assistant" onClick={() => setChatOpen(false)} />
      <div className="relative flex h-[100dvh] w-full flex-col bg-canvas shadow-2xl sm:w-[440px] sm:max-w-[92vw]">
        <ChatView variant="panel" onClose={() => setChatOpen(false)} />
      </div>
    </div>
  )
}
