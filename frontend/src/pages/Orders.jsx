import { useEffect, useState } from 'react'
import { CheckCircle2 } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api, fmtDate, money } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { useStore } from '../lib/store'
import { Empty, ErrorBox, OrderItemRow, PageTitle, RouteLine, SlotPicker, Spinner, StatusPill, Ticket, TicketTear, Timeline, Totals } from '../components/ui'
import { useFetch } from './Shop'

export function OrdersPage() {
  const { t, status } = useI18n()
  const q = useFetch('/orders', [])
  return (
    <div className="page py-6">
      <PageTitle title={t('orders')} />
      {q.loading ? <Spinner /> : q.error ? <ErrorBox error={q.error} onRetry={q.reload} /> : !q.data.length ? (
        <Empty title="No orders yet" action={<Link to="/shop" className="btn-primary">Start shopping</Link>} />
      ) : (
        <ul className="flex flex-col gap-3">
          {q.data.map((o) => (
            <li key={o.order_number}>
              <Link to={`/orders/${o.order_number}`} className="card flex min-w-0 flex-wrap items-center gap-x-6 gap-y-2 p-4 hover:border-ink/40">
                <div className="min-w-0 flex-1 basis-56">
                  <p className="font-display text-base font-semibold">{o.order_number}</p>
                  <p className="line-clamp-1 text-sm text-muted">{o.items.map((i) => i.name).join(', ')}</p>
                </div>
                <div className="text-sm"><p className="text-muted">Placed</p><p>{fmtDate(o.placed_at)}</p></div>
                <div className="text-sm"><p className="text-muted">{o.shipment_status === 'delivered' ? 'Delivered' : 'Expected'}</p><p>{o.estimated_delivery ? fmtDate(o.estimated_delivery.to) : '–'}</p></div>
                <div className="text-sm font-semibold">{money(o.total)}</div>
                <StatusPill status={o.shipment_status || o.status} label={status(o.shipment_status || o.status)} />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

const PAY_STATUS = { pending_cod: 'paid to the courier on delivery', authorized_sim: 'authorized', captured_sim: 'paid',
  refunded_sim: 'refunded', voided_sim: 'cancelled' }

function Section({ title, children }) {
  return <section className="card p-4"><h3 className="mb-3 font-semibold">{title}</h3>{children}</section>
}

export function OrderDetail() {
  const { num } = useParams()
  const [sp] = useSearchParams()
  const { notify, openChat } = useStore()
  const q = useFetch(`/orders/${num}`, [num])
  const profile = useFetch('/profile', [])
  const [panel, setPanel] = useState(null)
  const [slots, setSlots] = useState(null)
  const [slot, setSlot] = useState(null)
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const [text, setText] = useState('')
  const [ret, setRet] = useState(null)
  useEffect(() => { setErr(null); setSlot(null); setText('') ; if (panel === 'reschedule') { setSlots(null); api(`/orders/${num}/slots`).then(setSlots).catch(setErr) }
    if (panel === 'return') api(`/orders/${num}/return-eligibility`).then(setRet).catch(setErr) }, [panel, num])
  if (q.loading) return <div className="page py-10"><Spinner /></div>
  if (q.error) return <div className="page py-10"><ErrorBox error={q.error} /></div>
  const o = q.data
  const s = o.shipment
  const el = o.eligibility
  const run = async (fn, msg) => { setBusy(true); setErr(null); try { await fn(); notify(msg); setPanel(null); q.reload() } catch (e) { setErr(e) } finally { setBusy(false) } }
  const canResched = el.reschedule.allowed || el.request_redelivery.allowed
  return (
    <div className="page py-6">
      {sp.get('placed') && (
        <div className="mb-4 flex items-center gap-2 rounded-card border border-harbor/40 bg-harbor-soft p-3 text-harbor-dark" role="status"><CheckCircle2 className="h-5 w-5 shrink-0" />Order placed. You'll get updates in your notifications.</div>
      )}
      <PageTitle title={`Order ${o.order_number}`}><StatusPill status={s?.status || o.status} /></PageTitle>
      <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
        <div className="flex min-w-0 flex-col gap-4">
          {s && (
            <Ticket>
              <div className="p-4">
                <p className="mb-1 text-[13px] text-muted">Tracking {s.tracking_number}, {s.method} delivery</p>
                <RouteLine from={s.ships_from} to={`${o.address.label}, ${o.address.city}`} slot={s.confirmed_slot}
                  estimate={s.status !== 'delivered' ? { from: s.estimated_from, to: s.estimated_to } : null} />
                {s.delay_reason && s.status !== 'delivered' && <p className="mt-2 text-sm text-warn">Delayed: {s.delay_reason}</p>}
              </div>
              <TicketTear />
              <div className="p-4"><Timeline events={s.events} current={s.status} /></div>
            </Ticket>
          )}
          <Section title="Items">
            <div className="flex flex-col gap-3">{o.items.filter((i) => i.status === 'active').map((i) => <OrderItemRow key={i.order_item_id} i={i} />)}</div>
          </Section>
          {panel === 'reschedule' && (
            <Section title={el.request_redelivery.allowed ? 'Request another delivery attempt' : 'Choose a new delivery time'}>
              {!slots ? <Spinner /> : (<>
                <p className="mb-3 text-sm text-muted">Earliest possible: {fmtDate(slots.earliest_possible_date)}. Reschedules left: {slots.reschedules_left}.</p>
                <SlotPicker slots={slots.slots} selected={slot?.slot_id} onSelect={setSlot} />
                <button className="btn-harbor mt-3" disabled={!slot || busy} onClick={() => run(() => api(`/orders/${num}/reschedule`, { method: 'POST', body: { slot_id: slot.slot_id } }), 'Delivery rescheduled')}>
                  {slot ? `Confirm ${fmtDate(slot.date)} ${slot.window}` : 'Select a time window'}
                </button>
              </>)}
            </Section>
          )}
          {panel === 'address' && (
            <Section title="Deliver to another saved address">
              <div className="flex flex-col gap-2">
                {(profile.data?.addresses || []).filter((a) => a.id !== o.address.address_id).map((a) => (
                  <button key={a.id} disabled={busy} className="btn-ghost justify-start text-start" onClick={() => run(() => api(`/orders/${num}/address`, { method: 'POST', body: { address_id: a.id } }), 'Address updated')}>
                    {a.label}: {a.line1}, {a.city}
                  </button>
                ))}
                {(profile.data?.addresses || []).length < 2 && <p className="text-sm text-muted">Add another address in your profile first.</p>}
              </div>
            </Section>
          )}
          {panel === 'instructions' && (
            <Section title="Courier instructions">
              <textarea className="input min-h-[90px]" maxLength={300} value={text} onChange={(e) => setText(e.target.value)} placeholder={o.delivery_instructions || 'e.g. leave with the concierge'} />
              <button className="btn-primary mt-3" disabled={!text.trim() || busy} onClick={() => run(() => api(`/orders/${num}/instructions`, { method: 'POST', body: { instructions: text } }), 'Instructions saved')}>Save instructions</button>
            </Section>
          )}
          {panel === 'cancel' && (
            <Section title="Cancel this order?">
              <p className="mb-3 text-sm">This releases all items and any booked delivery slot. It can't be undone.</p>
              <div className="flex flex-wrap gap-2">
                <button className="btn-danger" disabled={busy} onClick={() => run(() => api(`/orders/${num}/cancel`, { method: 'POST', body: {} }), 'Order cancelled')}>Cancel order</button>
                <button className="btn-ghost" onClick={() => setPanel(null)}>Keep order</button>
              </div>
            </Section>
          )}
          {panel === 'return' && (
            <Section title="Return an item">
              {!ret ? <Spinner /> : !ret.eligible ? <p className="text-sm">{ret.reason || 'No items on this order can be returned.'}</p> : (
                <ReturnForm ret={ret} busy={busy} onSubmit={(b) => run(() => api('/returns', { method: 'POST', body: { order_number: num, ...b } }), 'Return requested')} />
              )}
            </Section>
          )}
          {panel === 'problem' && (
            <Section title="Report a problem">
              <ProblemForm busy={busy} delivered={o.status === 'delivered'} onSubmit={(b) => run(() => api(`/orders/${num}/problem`, { method: 'POST', body: b }), 'Report sent to our team')} />
            </Section>
          )}
          <ErrorBox error={err} />
        </div>
        <aside className="flex h-fit flex-col gap-4">
          <div className="card p-4"><Totals v={o} /><p className="mt-2 text-[13px] text-muted">Payment: {o.payment_method === 'cod' ? 'Cash on delivery' : 'Online card (simulated)'}, {PAY_STATUS[o.payment_status] || o.payment_status}</p></div>
          <div className="card p-4 text-sm"><p className="font-semibold">Delivery address</p><p className="text-muted">{o.address.recipient}<br />{o.address.line1}{o.address.line2 ? `, ${o.address.line2}` : ''}<br />{o.address.city}</p>
            {o.delivery_instructions && <p className="mt-2"><span className="font-medium">Instructions:</span> {o.delivery_instructions}</p>}</div>
          <div className="card flex flex-col gap-2 p-4">
            <p className="font-semibold">Manage</p>
            {canResched && <button className="btn-ghost justify-start" onClick={() => setPanel('reschedule')}>{el.request_redelivery.allowed ? 'Request another attempt' : 'Change delivery time'}</button>}
            {(el.change_address_same_zone.allowed || el.change_address_any_zone.allowed) && <button className="btn-ghost justify-start" onClick={() => setPanel('address')}>Change delivery address</button>}
            {el.add_instructions.allowed && <button className="btn-ghost justify-start" onClick={() => setPanel('instructions')}>Add courier instructions</button>}
            {o.status === 'delivered' && <button className="btn-ghost justify-start" onClick={() => setPanel('return')}>Return an item</button>}
            <button className="btn-ghost justify-start" onClick={() => setPanel('problem')}>Report a problem</button>
            <button className="btn-ghost justify-start" onClick={() => openChat(`I have a question about order ${o.order_number}.`)}>Ask Nova about this order</button>
            {el.cancel.allowed && <button className="btn-ghost justify-start text-danger" onClick={() => setPanel('cancel')}>Cancel order</button>}
            {!el.cancel.allowed && o.status !== 'cancelled' && <p className="text-[13px] text-muted">{el.cancel.reason}</p>}
          </div>
        </aside>
      </div>
    </div>
  )
}

function ReturnForm({ ret, onSubmit, busy }) {
  const items = ret.items.filter((i) => i.eligible)
  const [item, setItem] = useState(items[0]?.order_item_id)
  const [reason, setReason] = useState('wrong_size')
  const [details, setDetails] = useState('')
  const cur = ret.items.find((i) => i.order_item_id === item)
  return (
    <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); onSubmit({ order_item_id: item, reason, details }) }}>
      <p className="text-sm text-muted">{ret.window_days_left} days left to return. Refund to {ret.refund_method}.</p>
      <label><span className="label">Item</span><select className="input" value={item} onChange={(e) => setItem(Number(e.target.value))}>{items.map((i) => <option key={i.order_item_id} value={i.order_item_id}>{i.name} ({i.size})</option>)}</select></label>
      <label><span className="label">Reason</span><select className="input" value={reason} onChange={(e) => setReason(e.target.value)}>
        {[['wrong_size', 'Wrong size'], ['changed_mind', 'Changed my mind'], ['not_as_described', 'Not as described'], ['damaged', 'Arrived damaged'], ['defective', 'Defective'], ['wrong_item', 'Wrong item sent'], ['other', 'Other']].map(([k, n]) => <option key={k} value={k}>{n}</option>)}
      </select></label>
      <label><span className="label">Details (optional)</span><textarea className="input" maxLength={1000} value={details} onChange={(e) => setDetails(e.target.value)} /></label>
      {cur && <p className="text-sm text-muted">Change-of-mind estimate: {money(cur.estimated_refund)} after a {money(cur.return_fee)} return fee. Damaged, defective or wrong items have no fee; the exact estimate is confirmed when you submit.</p>}
      <button className="btn-primary w-fit" disabled={busy || !item}>Request return</button>
    </form>
  )
}

function ProblemForm({ onSubmit, busy, delivered }) {
  const [type, setType] = useState(delivered ? 'missing_package' : 'late_delivery')
  const [desc, setDesc] = useState('')
  return (
    <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); onSubmit({ problem_type: type, description: desc }) }}>
      <label><span className="label">What happened?</span><select className="input" value={type} onChange={(e) => setType(e.target.value)}>
        {delivered && <option value="missing_package">Marked delivered but not received</option>}
        {delivered && <option value="damaged_item">An item arrived damaged</option>}
        {delivered && <option value="wrong_item">I received the wrong item</option>}
        <option value="late_delivery">Delivery is late</option><option value="other">Something else</option>
      </select></label>
      <label><span className="label">Describe the problem</span><textarea className="input min-h-[100px]" required minLength={3} maxLength={2000} value={desc} onChange={(e) => setDesc(e.target.value)} /></label>
      <button className="btn-primary w-fit" disabled={busy}>Send report</button>
    </form>
  )
}
