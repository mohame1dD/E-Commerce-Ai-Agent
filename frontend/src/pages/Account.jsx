import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, fmtDateTime, money } from '../lib/api'
import { LANGS, useI18n } from '../lib/i18n'
import { useStore } from '../lib/store'
import { Empty, ErrorBox, PageTitle, Spinner, StatusPill } from '../components/ui'
import { useFetch } from './Shop'

export function SupportPage() {
  const { t } = useI18n()
  const tickets = useFetch('/support/tickets', [])
  const returns = useFetch('/returns', [])
  const orders = useFetch('/orders', [])
  const nav = useNavigate()
  const [form, setForm] = useState({ subject: '', description: '', category: 'other', order_number: '' })
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setErr(null)
    try { const r = await api('/support/tickets', { method: 'POST', body: { ...form, order_number: form.order_number || null } }); nav(`/support/${r.ticket_number}`) }
    catch (e2) { setErr(e2) } finally { setBusy(false) }
  }
  return (
    <div className="page py-6">
      <PageTitle title={t('support')} />
      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <div className="flex min-w-0 flex-col gap-6">
          <section>
            <h2 className="mb-3 text-lg font-semibold">Your tickets</h2>
            {tickets.loading ? <Spinner /> : !tickets.data?.length ? <Empty title="No tickets">Open one here, or ask Nova to connect you with the team.</Empty> : (
              <ul className="flex flex-col gap-2">{tickets.data.map((tk) => (
                <li key={tk.ticket_number}><Link to={`/support/${tk.ticket_number}`} className="card flex min-w-0 flex-wrap items-center gap-3 p-3 hover:border-ink/40">
                  <span className="min-w-0 flex-1"><span className="block font-medium">{tk.subject}</span><span className="block text-[13px] text-muted">{tk.ticket_number}{tk.order_number ? `, order ${tk.order_number}` : ''}, updated {fmtDateTime(tk.updated_at)}</span></span>
                  <StatusPill status={tk.status} label={tk.status} />
                </Link></li>))}
              </ul>
            )}
          </section>
          <section>
            <h2 className="mb-3 text-lg font-semibold">Your returns</h2>
            {returns.loading ? <Spinner /> : !returns.data?.length ? <p className="text-sm text-muted">No returns. Start one from a delivered order.</p> : (
              <div className="table-wrap"><table className="table"><thead><tr><th>Return</th><th>Item</th><th>Order</th><th>Estimated refund</th><th>Status</th></tr></thead>
                <tbody>{returns.data.map((r) => <tr key={r.rma_number}><td>{r.rma_number}</td><td>{r.item}</td><td><Link className="underline" to={`/orders/${r.order_number}`}>{r.order_number}</Link></td><td>{money(r.estimated_refund)}</td><td><StatusPill status={r.status} label={r.status} /></td></tr>)}</tbody></table></div>
            )}
          </section>
        </div>
        <form onSubmit={submit} className="card flex h-fit flex-col gap-3 p-4">
          <h2 className="text-lg font-semibold">Contact customer care</h2>
          <label><span className="label">Topic</span><select className="input" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
            {[['delivery', 'Delivery'], ['damaged', 'Damaged item'], ['missing', 'Missing package'], ['refund', 'Refund'], ['payment', 'Payment'], ['product', 'Product question'], ['other', 'Other']].map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select></label>
          <label><span className="label">Order (optional)</span><select className="input" value={form.order_number} onChange={(e) => setForm({ ...form, order_number: e.target.value })}>
            <option value="">None</option>{(orders.data || []).map((o) => <option key={o.order_number}>{o.order_number}</option>)}</select></label>
          <label><span className="label">Subject</span><input className="input" required minLength={3} maxLength={200} value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })} /></label>
          <label><span className="label">Message</span><textarea dir="auto" className="input min-h-[120px]" required minLength={3} maxLength={4000} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></label>
          <ErrorBox error={err} />
          <button className="btn-primary" disabled={busy}>Send to customer care</button>
        </form>
      </div>
    </div>
  )
}

export function TicketPage() {
  const { num } = useParams()
  const q = useFetch(`/support/tickets/${num}`, [num])
  const [body, setBody] = useState('')
  const [err, setErr] = useState(null)
  if (q.loading) return <div className="page py-10"><Spinner /></div>
  if (q.error) return <div className="page py-10"><ErrorBox error={q.error} /></div>
  const tk = q.data
  const send = async (e) => {
    e.preventDefault(); setErr(null)
    try { await api(`/support/tickets/${num}/messages`, { method: 'POST', body: { body } }); setBody(''); q.reload() } catch (e2) { setErr(e2) }
  }
  return (
    <div className="page max-w-3xl py-6">
      <PageTitle title={tk.subject}><StatusPill status={tk.status} label={tk.status} /></PageTitle>
      <p className="mb-4 text-sm text-muted">{tk.ticket_number}{tk.order_number ? `, order ${tk.order_number}` : ''}</p>
      <ol className="flex flex-col gap-3">
        {tk.messages.map((m, i) => (
          <li key={i} className={`card p-3 ${m.author_type === 'employee' ? 'border-harbor/40 bg-harbor-soft' : ''}`}>
            <p className="mb-1 text-[13px] font-semibold">{{ employee: 'NovaShip customer care', customer: 'You', assistant: 'Nova (assistant)' }[m.author_type] || m.author_type} <span className="font-normal text-muted">{fmtDateTime(m.created_at)}</span></p>
            <p dir="auto" className="whitespace-pre-wrap text-sm">{m.body}</p>
          </li>
        ))}
      </ol>
      {tk.status !== 'closed' && (
        <form onSubmit={send} className="mt-4 flex flex-col gap-2">
          <label htmlFor="reply" className="label">Reply</label>
          <textarea id="reply" dir="auto" className="input min-h-[90px]" value={body} onChange={(e) => setBody(e.target.value)} required maxLength={4000} />
          <ErrorBox error={err} />
          <button className="btn-primary w-fit">Send reply</button>
        </form>
      )}
    </div>
  )
}

const PREF_LABELS = { clothing_size: 'Clothing size', shoe_size: 'Shoe size (EU)', pants_size: 'Waist size', preferred_language: 'Language',
  preferred_colors: 'Favourite colours', favorite_categories: 'Favourite categories', usual_budget: 'Usual budget per item (USD)',
  preferred_delivery_times: 'Preferred delivery times', style_notes: 'Style notes' }

export function ProfilePage() {
  const { t, setLang } = useI18n()
  const { logout, notify } = useStore()
  const p = useFetch('/profile', [])
  const prefs = useFetch('/profile/preferences', [])
  const [err, setErr] = useState(null)
  const [addr, setAddr] = useState(null)
  const [edit, setEdit] = useState({})
  if (p.loading) return <div className="page py-10"><Spinner /></div>
  if (p.error) return <div className="page py-10"><ErrorBox error={p.error} /></div>
  const d = p.data
  const save = async (body, msg = 'Saved') => { setErr(null); try { await api('/profile', { method: 'PUT', body }); notify(msg); p.reload(); prefs.reload() } catch (e) { setErr(e) } }
  const savePref = async (key) => {
    const raw = edit[key]
    const value = ['preferred_colors', 'favorite_categories'].includes(key) ? raw.split(',').map((x) => x.trim()).filter(Boolean) : key === 'usual_budget' ? Number(raw) : raw
    try { await api('/profile/preferences', { method: 'PUT', body: { key, value } }); setEdit({ ...edit, [key]: undefined }); prefs.reload(); notify('Preference saved') } catch (e) { setErr(e) }
  }
  const delPref = async (key) => { try { await api(`/profile/preferences/${key}`, { method: 'DELETE' }); prefs.reload() } catch (e) { setErr(e) } }
  const addAddress = async (e) => {
    e.preventDefault()
    try { await api('/profile/addresses', { method: 'POST', body: addr }); setAddr(null); p.reload(); notify('Address added') } catch (e2) { setErr(e2) }
  }
  const pv = prefs.data?.preferences || {}
  return (
    <div className="page py-6">
      <PageTitle title={d.user.full_name}><button className="btn-ghost btn-sm" onClick={logout}>{t('signOut')}</button></PageTitle>
      <ErrorBox error={err} />
      <div className="mt-4 grid gap-6 lg:grid-cols-2">
        <section className="card p-4">
          <h2 className="mb-3 text-lg font-semibold">Addresses</h2>
          <ul className="flex flex-col gap-2">{d.addresses.map((a) => (
            <li key={a.id} className="rounded-ctl border border-line p-3 text-sm"><p className="font-semibold">{a.label}{a.is_default ? ' (default)' : ''}</p><p className="text-muted">{a.line1}{a.line2 ? `, ${a.line2}` : ''}, {a.city}</p>
              <p className={`text-[13px] ${a.covered ? 'text-harbor-dark' : 'text-danger'}`}>{a.covered ? a.zone_name : 'Outside delivery zones'}</p></li>))}
          </ul>
          {!addr ? <button className="btn-ghost mt-3" onClick={() => setAddr({ label: 'Home', recipient: d.user.full_name, line1: '', city: '', country: 'LB', is_default: false })}>Add address</button> : (
            <form onSubmit={addAddress} className="mt-3 grid gap-2 sm:grid-cols-2">
              {[['label', 'Label'], ['recipient', 'Recipient'], ['line1', 'Street and building'], ['line2', 'Area (optional)'], ['city', 'City'], ['phone', 'Phone (optional)']].map(([k, n]) => (
                <label key={k} className="min-w-0"><span className="label">{n}</span><input className="input" value={addr[k] || ''} required={!['line2', 'phone'].includes(k)} onChange={(e) => setAddr({ ...addr, [k]: e.target.value })} /></label>
              ))}
              <label><span className="label">Country</span><select className="input" value={addr.country} onChange={(e) => setAddr({ ...addr, country: e.target.value })}><option value="LB">Lebanon</option><option value="AE">UAE</option><option value="FR">France</option></select></label>
              <div className="flex items-end gap-2"><button className="btn-primary">Save address</button><button type="button" className="btn-ghost" onClick={() => setAddr(null)}>{t('cancel')}</button></div>
            </form>
          )}
        </section>
        <section className="card p-4">
          <h2 className="mb-3 text-lg font-semibold">Settings</h2>
          <label className="block"><span className="label">{t('language')}</span>
            <select className="input" value={d.user.preferred_language} onChange={(e) => { setLang(e.target.value); save({ preferred_language: e.target.value }) }}>{LANGS.map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select></label>
          <p className="label mt-4">Notifications</p>
          {[['shipping_updates', 'Shipping updates (dispatched, out for delivery, delays)'], ['back_in_stock', 'Back-in-stock alerts'], ['promotions', 'Promotions']].map(([k, n]) => (
            <label key={k} className="flex items-center gap-2 py-1 text-sm"><input type="checkbox" className="h-4 w-4 accent-ink" checked={!!d.notification_prefs[k]} onChange={(e) => save({ notification_prefs: { [k]: e.target.checked } })} />{n}</label>
          ))}
          <p className="mt-1 text-[13px] text-muted">Order confirmations, failed deliveries and support replies are always sent.</p>
          <p className="label mt-4">Personalisation</p>
          <label className="flex items-start gap-2 py-1 text-sm"><input type="checkbox" className="mt-0.5 h-4 w-4 accent-ink" checked={d.history_consent} onChange={(e) => save({ history_consent: e.target.checked })} />Let Nova use my order history for recommendations</label>
        </section>
        <section className="card p-4 lg:col-span-2">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold">What Nova remembers</h2>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="h-4 w-4 accent-ink" checked={d.memory_consent}
              onChange={(e) => save({ memory_consent: e.target.checked }, e.target.checked ? 'Saved preferences turned on' : 'Saved preferences turned off and deleted')} />Allow saved preferences</label>
          </div>
          {!d.memory_consent ? <p className="text-sm text-muted">Off. Nova won't remember sizes or preferences between conversations. Turning this off deletes anything saved.</p> : (
            <div className="table-wrap"><table className="table"><thead><tr><th>Preference</th><th>Saved value</th><th className="w-48">Actions</th></tr></thead>
              <tbody>{Object.entries(PREF_LABELS).map(([k, n]) => (
                <tr key={k}><td className="font-medium">{n}</td>
                  <td>{edit[k] !== undefined ? <input className="input" value={edit[k]} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} aria-label={n} /> : (pv[k] != null ? (Array.isArray(pv[k]) ? pv[k].join(', ') : String(pv[k])) : <span className="text-muted">Not saved</span>)}</td>
                  <td><div className="flex flex-wrap gap-1.5">{edit[k] !== undefined ? (<><button className="btn-primary btn-sm" onClick={() => savePref(k)}>{t('save')}</button><button className="btn-ghost btn-sm" onClick={() => setEdit({ ...edit, [k]: undefined })}>{t('cancel')}</button></>) : (<>
                    <button className="btn-ghost btn-sm" onClick={() => setEdit({ ...edit, [k]: pv[k] != null ? (Array.isArray(pv[k]) ? pv[k].join(', ') : String(pv[k])) : '' })}>Edit</button>
                    {pv[k] != null && <button className="btn-ghost btn-sm text-danger" onClick={() => delPref(k)}>Delete</button>}</>)}</div></td></tr>))}
              </tbody></table></div>
          )}
        </section>
      </div>
    </div>
  )
}

export function NotificationsPage() {
  const { t } = useI18n()
  const { refreshNotifications, openChat } = useStore()
  const q = useFetch('/notifications', [])
  const readAll = async () => { await api('/notifications/read-all', { method: 'POST' }); q.reload(); refreshNotifications() }
  const open = async (n) => { if (!n.read) { await api(`/notifications/${n.id}/read`, { method: 'POST' }); refreshNotifications(); q.reload() } }
  return (
    <div className="page max-w-3xl py-6">
      <PageTitle title={t('notifications')}>{q.data?.unread > 0 && <button className="btn-ghost btn-sm" onClick={readAll}>Mark all as read</button>}</PageTitle>
      {q.loading ? <Spinner /> : !q.data.items.length ? <Empty title="You're all caught up">Order and delivery updates will appear here.</Empty> : (
        <ul className="flex flex-col gap-2">{q.data.items.map((n) => (
          <li key={n.id} className={`card p-4 ${!n.read ? 'border-ink/30' : ''}`} onClick={() => open(n)}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <p className="min-w-0 font-semibold">{!n.read && <span className="me-2 inline-block h-2 w-2 rounded-full bg-signal align-middle" aria-label="Unread" />}{n.title}</p>
              <span className="text-[12px] text-muted">{fmtDateTime(n.created_at)}</span>
            </div>
            <p className="mt-1 text-sm">{n.body}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {n.data?.order_number && <Link to={`/orders/${n.data.order_number}`} className="btn-ghost btn-sm">View order</Link>}
              {n.type === 'shipment_delayed' && n.data?.alternative_slots?.length > 0 && (
                <button className="btn-harbor btn-sm" onClick={() => openChat(`My order ${n.data.order_number} is delayed. What delivery slots can I choose instead?`)}>Choose another slot with Nova</button>
              )}
              {n.data?.ticket_number && <Link to={`/support/${n.data.ticket_number}`} className="btn-ghost btn-sm">Open ticket</Link>}
              {n.data?.product_id && <Link to={`/product/${n.data.product_id}`} className="btn-ghost btn-sm">View product</Link>}
            </div>
          </li>))}
        </ul>
      )}
    </div>
  )
}
