/* Structured assistant output. Every block is validated with zod before it is rendered by a dedicated React component;
   the LLM never produces HTML, and invalid or unknown blocks are dropped. */
import { useState } from 'react'
import { z } from 'zod'
import { AlertTriangle, BookOpen, CheckCircle2, Headset, ShoppingBag } from 'lucide-react'
import { Link } from 'react-router-dom'
import { fmtDate, imgUrl, money } from '../../lib/api'
import { useI18n } from '../../lib/i18n'
import { ProductCard, RouteLine, SlotPicker, StatusPill, Ticket, TicketTear, Timeline, Totals } from '../ui'

const num = z.number()
const productS = z.object({ product_id: num, name: z.string(), price: num, original_price: num.optional(), image_url: z.string(),
  rating: num, review_count: num.optional(), colors: z.array(z.object({ name: z.string(), hex: z.string() })).optional(),
  sizes: z.array(z.string()).optional(), in_stock: z.boolean().optional(), on_sale: z.boolean().optional(), discount_pct: num.optional() }).passthrough()
const slotS = z.object({ slot_id: num, date: z.string(), window: z.string(), weekday: z.string().optional(), remaining_capacity: num })
const SCHEMAS = {
  product_cards: z.object({ products: z.array(productS).min(1), positions: z.array(num).optional(), title: z.string().optional(), outfit_total: num.nullable().optional() }),
  comparison: z.object({ products: z.array(productS.extend({ specs: z.record(z.any()).optional() })).min(2), attributes: z.array(z.string()) }),
  cart: z.object({ items: z.array(z.object({ name: z.string(), size: z.string(), color: z.string(), quantity: num, line_total: num, image_url: z.string() }).passthrough()),
    subtotal: num, discount: num, total: num, shipping_fee: num.nullable(), free_shipping: z.object({ qualifies: z.boolean(), amount_remaining: num }).passthrough() }).passthrough(),
  delivery_slots: z.object({ purpose: z.string(), slots: z.array(slotS), alternatives: z.array(slotS).optional(), requested_unavailable: z.boolean().optional(),
    earliest_possible_date: z.string().optional(), note: z.string().nullable().optional(), order_number: z.string().nullable().optional() }),
  order_summary: z.object({ quote: z.object({ items: z.array(z.any()), total: num, subtotal: num, discount: num, shipping_fee: num.nullable(),
    address: z.object({ label: z.string(), city: z.string() }).passthrough() }).passthrough(), pending_action_id: z.string().nullable(), needs: z.array(z.string()).optional(), changes: z.array(z.string()).optional() }),
  confirmation: z.object({ pending_action_id: z.string(), title: z.string(), lines: z.array(z.string()), confirm_label: z.string().optional(), danger: z.boolean().optional() }),
  order_confirmation: z.object({ order_number: z.string(), total: num, items: z.array(z.any()), status: z.string() }).passthrough(),
  shipment_timeline: z.object({ order_number: z.string(), status: z.string(), tracking_number: z.string(), events: z.array(z.any()) }).passthrough(),
  handoff: z.object({ ticket_number: z.string(), expected_response: z.string().optional() }),
  sources: z.object({ items: z.array(z.object({ source_id: z.string(), title: z.string(), version: num.optional() })) }),
  notice: z.object({ level: z.string(), text: z.string() }),
}

export function validBlocks(blocks) {
  return (blocks || []).filter((b) => SCHEMAS[b?.type]?.safeParse(b.data).success)
}

function ProductCards({ d }) {
  return (
    <div className="min-w-0">
      {d.title && <p className="mb-2 text-sm font-semibold">{d.title}{d.outfit_total ? `: ${money(d.outfit_total)} total` : ''}</p>}
      <div className="grid grid-cols-[repeat(auto-fill,minmax(140px,1fr))] gap-2.5">
        {d.products.map((p, i) => <ProductCard key={p.product_id} p={p} position={d.positions?.[i]} compact />)}
      </div>
    </div>
  )
}

function Comparison({ d }) {
  const rows = d.attributes.slice(0, 10)
  const val = (p, a) => {
    const v = a in p ? p[a] : p.specs?.[a]
    if (a === 'price') return money(v)
    if (a === 'colors') return (v || []).map((c) => c.name).join(', ')
    if (a === 'in_stock') return v ? 'Yes' : 'No'
    if (Array.isArray(v)) return v.join(', ')
    return v == null ? '–' : String(v)
  }
  return (
    <div className="w-full overflow-x-auto rounded-card border border-line bg-white">
      <table className="w-full min-w-[480px] border-collapse text-[13px]">
        <thead>
          <tr>
            <th className="w-28 border-b border-line bg-canvas p-2 text-start font-semibold text-muted">Compare</th>
            {d.products.map((p) => (
              <th key={p.product_id} className="border-b border-s border-line p-2 text-start align-top font-semibold">
                <img src={imgUrl(p.image_url)} alt="" className="mb-1.5 h-14 w-14 rounded-md border border-line object-cover" />
                <Link to={`/product/${p.product_id}`} className="line-clamp-3 hover:underline">{p.name}</Link>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((a) => (
            <tr key={a}>
              <td className="border-b border-line bg-canvas p-2 font-medium capitalize text-muted">{a.replaceAll('_', ' ')}</td>
              {d.products.map((p) => <td key={p.product_id} className="border-b border-s border-line p-2 align-top">{val(p, a)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Cart({ d }) {
  return (
    <div className="card p-3">
      <p className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><ShoppingBag className="h-4 w-4" aria-hidden />Your cart</p>
      <ul className="mb-3 flex flex-col gap-2">
        {d.items.map((i, k) => (
          <li key={k} className="flex min-w-0 items-center gap-2.5">
            <img src={imgUrl(i.image_url)} alt="" className="h-10 w-10 shrink-0 rounded-md border border-line object-cover" />
            <span className="min-w-0 flex-1 text-[13px]"><span className="line-clamp-1 font-medium">{i.name}</span><span className="text-muted">{i.size} / {i.color} × {i.quantity}</span></span>
            <span className="shrink-0 text-[13px] font-medium">{money(i.line_total)}</span>
          </li>
        ))}
        {!d.items.length && <li className="text-[13px] text-muted">Empty</li>}
      </ul>
      <Totals v={d} />
      {d.items.length > 0 && (
        <p className={`mt-2 text-[12px] ${d.free_shipping.qualifies ? 'text-harbor-dark' : 'text-muted'}`}>
          {d.free_shipping.qualifies ? 'Qualifies for free standard and scheduled delivery.' : `${money(d.free_shipping.amount_remaining)} more for free delivery.`}
        </p>
      )}
    </div>
  )
}

function Slots({ d, onSend, disabled }) {
  const [sel, setSel] = useState(null)
  const list = d.slots.length ? d.slots : d.alternatives || []
  return (
    <div className="card p-3">
      {d.requested_unavailable && (
        <p className="mb-2 flex items-start gap-1.5 text-[13px] text-warn"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />The requested time isn't available. Closest options:</p>
      )}
      {d.note && <p className="mb-2 text-[13px] text-muted">{d.note}</p>}
      <SlotPicker slots={list.slice(0, 12)} selected={sel?.slot_id} disabled={disabled} onSelect={setSel} />
      {list.length === 0 && <p className="text-[13px] text-muted">No bookable slots in this period.</p>}
      {sel && (
        <button className="btn-harbor btn-sm mt-3 w-full sm:w-auto" disabled={disabled}
          onClick={() => onSend(`I'll take ${sel.weekday || ''} ${sel.date} ${sel.window} (slot_id ${sel.slot_id}).`)}>
          Choose {fmtDate(sel.date)} {sel.window}
        </button>
      )}
    </div>
  )
}

function OrderSummary({ d, onSend, disabled }) {
  const q = d.quote
  return (
    <Ticket className="p-0">
      <div className="p-3.5">
        <p className="mb-2 font-display text-base font-semibold">Order summary</p>
        {d.changes?.length > 0 && (
          <ul className="mb-2 rounded-ctl bg-warn-soft p-2 text-[13px] text-warn">{d.changes.map((c, i) => <li key={i}>{c}</li>)}</ul>
        )}
        <ul className="mb-3 flex flex-col gap-1.5 text-[13px]">
          {q.items.map((i, k) => (
            <li key={k} className="flex min-w-0 justify-between gap-3"><span className="min-w-0">{i.name} <span className="text-muted">({i.size} / {i.color}) × {i.quantity}</span></span><span className="shrink-0">{money(i.line_total)}</span></li>
          ))}
        </ul>
        <RouteLine from={`Ships from ${q.warehouses?.length > 1 ? 'several hubs' : 'NovaShip hub'}`} to={`${q.address.label}, ${q.address.city}`}
          slot={q.slot} estimate={q.delivery_estimate} />
      </div>
      <TicketTear />
      <div className="p-3.5">
        <Totals v={q} />
        {q.payment_method && <p className="mt-2 text-[13px] text-muted">Payment: {q.payment_method === 'cod' ? 'Cash on delivery' : 'Online card (simulated, no card data collected)'}</p>}
        {d.needs?.includes('payment_method') && <p className="mt-2 text-[13px] font-medium">Choose a payment method to continue.</p>}
        {d.pending_action_id && (
          <div className="mt-3 flex flex-wrap gap-2">
            <button className="btn-signal btn-sm" disabled={disabled} onClick={() => onSend('Yes, confirm and place the order.', d.pending_action_id)}>Confirm order</button>
            <button className="btn-ghost btn-sm" disabled={disabled} onClick={() => onSend("No, don't place it yet.")}>Not now</button>
          </div>
        )}
      </div>
    </Ticket>
  )
}

function Confirmation({ d, onSend, disabled }) {
  return (
    <div className={`card p-3.5 ${d.danger ? 'border-danger/40' : 'border-ink/20'}`}>
      <p className="mb-1.5 text-sm font-semibold">{d.title}</p>
      <ul className="mb-3 flex flex-col gap-1 text-[13px] text-ink">{d.lines.map((l, i) => <li key={i}>{l}</li>)}</ul>
      <div className="flex flex-wrap gap-2">
        <button className={`${d.danger ? 'btn-danger' : 'btn-primary'} btn-sm`} disabled={disabled} onClick={() => onSend(`Yes, confirm: ${d.title}.`, d.pending_action_id)}>
          {d.confirm_label || 'Confirm'}
        </button>
        <button className="btn-ghost btn-sm" disabled={disabled} onClick={() => onSend('No, leave it as it is.')}>Keep as is</button>
      </div>
    </div>
  )
}

function OrderConfirmation({ d }) {
  const s = d.shipment
  return (
    <Ticket>
      <div className="flex flex-wrap items-start justify-between gap-2 p-3.5">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-sm font-semibold text-harbor-dark"><CheckCircle2 className="h-4 w-4" aria-hidden />{d.title || 'Order placed'}</p>
          <p className="font-display text-lg font-semibold">{d.order_number}</p>
        </div>
        <StatusPill status={d.status} />
      </div>
      <TicketTear />
      <div className="flex flex-col gap-2 p-3.5">
        {s && <RouteLine from={s.ships_from} to={`${d.address?.label || ''} ${d.address?.city || ''}`} slot={s.confirmed_slot}
          estimate={{ from: s.estimated_from, to: s.estimated_to }} />}
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <span>Total <strong>{money(d.total)}</strong></span>
          <Link className="font-semibold text-harbor underline-offset-2 hover:underline" to={`/orders/${d.order_number}`}>View order</Link>
        </div>
      </div>
    </Ticket>
  )
}

function ShipmentTimeline({ d }) {
  return (
    <Ticket>
      <div className="flex flex-wrap items-start justify-between gap-2 p-3.5">
        <div className="min-w-0">
          <p className="text-[13px] text-muted">Order {d.order_number}, tracking {d.tracking_number}</p>
          <p className="font-display text-base font-semibold">{d.status_text}</p>
        </div>
        <StatusPill status={d.status} />
      </div>
      <TicketTear />
      <div className="p-3.5">
        <div className="mb-3">
          <RouteLine from="NovaShip" to={`${d.delivery_address?.label || ''}, ${d.delivery_address?.city || ''}`} slot={d.confirmed_slot}
            estimate={d.status !== 'delivered' ? { from: d.estimated_from, to: d.estimated_to } : null} />
          {d.delay_reason && <p className="mt-2 text-[13px] text-warn">Delay reason: {d.delay_reason}</p>}
        </div>
        <Timeline events={d.events} current={d.status} />
      </div>
    </Ticket>
  )
}

const Handoff = ({ d }) => (
  <div className="card flex items-start gap-2.5 border-harbor/40 bg-harbor-soft p-3 text-sm">
    <Headset className="mt-0.5 h-4 w-4 shrink-0 text-harbor-dark" aria-hidden />
    <p className="min-w-0">Transferred to our customer care team. Ticket <Link className="font-semibold underline" to={`/support/${d.ticket_number}`}>{d.ticket_number}</Link>. Reply expected {d.expected_response || 'soon'}.</p>
  </div>
)

const Sources = ({ d }) => (
  <div className="flex flex-wrap items-center gap-1.5 text-[12px] text-muted">
    <BookOpen className="h-3.5 w-3.5 shrink-0" aria-hidden />Sources:
    {d.items.map((s) => <span key={s.source_id} className="chip" title={s.source_id}>{s.title}{s.version ? ` v${s.version}` : ''}</span>)}
  </div>
)

const Notice = ({ d }) => (
  <div className={`rounded-ctl px-3 py-2 text-[13px] ${d.level === 'error' ? 'bg-danger-soft text-danger' : 'bg-warn-soft text-warn'}`} role="status">{d.text}</div>
)

const RENDER = { product_cards: ProductCards, comparison: Comparison, cart: Cart, delivery_slots: Slots, order_summary: OrderSummary,
  confirmation: Confirmation, order_confirmation: OrderConfirmation, shipment_timeline: ShipmentTimeline, handoff: Handoff, sources: Sources, notice: Notice }

export function BlockList({ blocks, onSend, interactive }) {
  useI18n()
  return (
    <div className="flex min-w-0 flex-col gap-2.5">
      {validBlocks(blocks).map((b, i) => {
        const C = RENDER[b.type]
        return <div key={i} className="min-w-0"><C d={b.data} onSend={onSend} disabled={!interactive} /></div>
      })}
    </div>
  )
}
