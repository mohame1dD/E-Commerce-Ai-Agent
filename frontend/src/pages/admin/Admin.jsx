import { useEffect, useState } from 'react'
import {
  Activity, BookOpen, Boxes, CalendarClock, ClipboardList, Cpu, Inbox, LayoutDashboard, LogOut, Menu, Package, ScrollText, Truck, Users, X,
} from 'lucide-react'
import { Link, NavLink, Navigate, Outlet, Route, Routes, useParams } from 'react-router-dom'
import { api, fmtDate, fmtDateTime, imgUrl, money } from '../../lib/api'
import { useStore } from '../../lib/store'
import { Logo } from '../../components/Layout'
import { Empty, ErrorBox, PageTitle, Spinner, StatusPill, Timeline } from '../../components/ui'
import { useFetch } from '../Shop'
import { AuthImage } from '../../components/Chat'

const NAV = [
  ['', 'Overview', LayoutDashboard, 'staff'], ['products', 'Products', Package, 'admin'], ['inventory', 'Inventory', Boxes, 'staff'],
  ['customers', 'Customers', Users, 'staff'], ['orders', 'Orders', ClipboardList, 'staff'], ['shipments', 'Shipments', Truck, 'staff'],
  ['slots', 'Delivery slots', CalendarClock, 'staff'], ['kb', 'Knowledge base', BookOpen, 'staff'], ['agent', 'Agent configuration', Cpu, 'admin'],
  ['inbox', 'Support inbox', Inbox, 'staff'], ['monitoring', 'Monitoring', Activity, 'admin'], ['audit', 'Audit log', ScrollText, 'admin'],
]

function AdminLayout() {
  const { user, ready, logout } = useStore()
  const [open, setOpen] = useState(false)
  if (!ready) return <div className="page py-10"><Spinner /></div>
  if (!user) return <Navigate to="/login" replace />
  if (user.role === 'customer') return <Navigate to="/" replace />
  const items = NAV.filter(([, , , r]) => r === 'staff' || user.role === 'admin')
  const nav = (
    <nav className="flex flex-col gap-0.5" aria-label="Admin" onClick={(e) => e.target.closest('a') && setOpen(false)}>
      {items.map(([to, label, Icon]) => (
        <NavLink key={to} end={to === ''} to={`/admin/${to}`}
          className={({ isActive }) => `flex min-w-0 items-center gap-2.5 rounded-ctl px-3 py-2 text-sm font-medium ${isActive ? 'bg-ink text-white' : 'text-ink hover:bg-canvas'}`}>
          <Icon className="h-4 w-4 shrink-0" aria-hidden /><span className="truncate">{label}</span>
        </NavLink>
      ))}
    </nav>
  )
  return (
    <div className="flex min-h-[100dvh] flex-col">
      <header className="sticky top-0 z-40 border-b border-line bg-white">
        <div className="flex h-14 items-center gap-3 px-4">
          <button className="rounded-ctl p-2 hover:bg-canvas lg:hidden" onClick={() => setOpen(true)} aria-label="Open admin menu"><Menu className="h-5 w-5" /></button>
          <Logo />
          <span className="hidden rounded-full bg-canvas px-2.5 py-0.5 text-xs font-semibold text-muted sm:inline">{user.role === 'admin' ? 'Administrator' : 'Support'}</span>
          <div className="ms-auto flex min-w-0 items-center gap-2">
            <span className="hidden truncate text-sm text-muted md:inline">{user.full_name}</span>
            <button className="btn-ghost btn-sm" onClick={logout}><LogOut className="h-4 w-4" />Sign out</button>
          </div>
        </div>
      </header>
      <div className="flex min-w-0 flex-1">
        <aside className="sticky top-14 hidden h-[calc(100dvh-3.5rem)] w-60 shrink-0 overflow-y-auto border-e border-line bg-white p-3 lg:block">{nav}</aside>
        {open && (
          <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Admin menu">
            <button className="absolute inset-0 bg-ink/30" onClick={() => setOpen(false)} aria-label="Close menu" />
            <div className="relative h-full w-72 max-w-[85vw] overflow-y-auto bg-white p-3">
              <div className="mb-3 flex justify-end"><button className="rounded-ctl p-2 hover:bg-canvas" onClick={() => setOpen(false)} aria-label="Close menu"><X className="h-5 w-5" /></button></div>
              {nav}
            </div>
          </div>
        )}
        <main id="main" className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8"><Outlet /></main>
      </div>
    </div>
  )
}

const Loading = ({ q, children }) => q.loading ? <Spinner /> : q.error ? <ErrorBox error={q.error} onRetry={q.reload} /> : children(q.data)

function Kpi({ label, value, hint }) {
  return <div className="card min-w-0 p-4"><p className="text-sm text-muted">{label}</p><p className="mt-1 font-display text-2xl font-semibold">{value}</p>{hint && <p className="text-[12px] text-muted">{hint}</p>}</div>
}

function Overview() {
  const q = useFetch('/admin/dashboard', [])
  return (
    <div>
      <PageTitle title="Overview" />
      <Loading q={q}>{(d) => {
        const max = Math.max(1, ...d.daily_orders.map((x) => x.orders))
        return (
          <div className="flex flex-col gap-6">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Kpi label="Orders, last 30 days" value={d.orders_30d} hint={`${d.orders_via_assistant_30d} placed through Nova`} />
              <Kpi label="Revenue, last 30 days" value={money(d.revenue_30d)} />
              <Kpi label="Open tickets" value={d.open_tickets} />
              <Kpi label="Conversations, last 30 days" value={d.conversations_30d} />
              <Kpi label="Active products" value={d.products} />
              <Kpi label="Customers" value={d.customers} />
              <Kpi label="Low stock variants" value={d.low_stock_variants} hint="1 to 3 available" />
              <Kpi label="Out of stock variants" value={d.out_of_stock_variants} />
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <section className="card p-4">
                <h2 className="mb-3 text-lg font-semibold">Orders per day</h2>
                {!d.daily_orders.length ? <p className="text-sm text-muted">No orders in this period.</p> : (
                  <div className="flex h-40 items-end gap-1.5" role="img" aria-label="Orders per day bar chart">
                    {d.daily_orders.map((x) => (
                      <div key={x.date} className="flex min-w-0 flex-1 flex-col items-center gap-1" title={`${x.date}: ${x.orders} orders, ${money(x.revenue)}`}>
                        <div className="w-full max-w-[28px] rounded-t bg-harbor" style={{ height: `${(x.orders / max) * 120}px` }} />
                        <span className="truncate text-[10px] text-muted">{x.date.slice(5)}</span>
                      </div>
                    ))}
                  </div>
                )}
              </section>
              <section className="card p-4">
                <h2 className="mb-3 text-lg font-semibold">Shipments by status</h2>
                <ul className="flex flex-col gap-2">
                  {Object.entries(d.shipments_by_status).map(([k, v]) => (
                    <li key={k} className="flex items-center justify-between gap-3 text-sm"><StatusPill status={k} /><span className="font-semibold">{v}</span></li>
                  ))}
                </ul>
              </section>
            </div>
          </div>
        )
      }}</Loading>
    </div>
  )
}

function Products() {
  const { notify } = useStore()
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const r = useFetch(`/admin/products?page=${page}${q ? `&q=${encodeURIComponent(q)}` : ''}`, [page, q])
  const [edit, setEdit] = useState(null)
  const [err, setErr] = useState(null)
  const save = async () => {
    setErr(null)
    try { await api(`/admin/products/${edit.id}`, { method: 'PATCH', body: { base_price: Number(edit.base_price), discount_pct: Number(edit.discount_pct), is_active: edit.is_active } }); setEdit(null); notify('Product updated'); r.reload() }
    catch (e) { setErr(e) }
  }
  return (
    <div>
      <PageTitle title="Products"><input className="input w-64 max-w-full" placeholder="Search name or SKU" onChange={(e) => { setPage(1); setQ(e.target.value) }} aria-label="Search products" /></PageTitle>
      <ErrorBox error={err} />
      <Loading q={r}>{(d) => (<>
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Product</th><th>Category</th><th>Base price</th><th>Discount</th><th>Price</th><th>Stock</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>{d.items.map((p) => (
            <tr key={p.id}>
              <td><div className="flex min-w-[220px] items-center gap-2.5"><img src={imgUrl(p.image_url)} alt="" className="h-10 w-10 shrink-0 rounded-md border border-line" /><span className="min-w-0"><span className="line-clamp-2 font-medium">{p.name}</span><span className="text-[12px] text-muted">{p.sku}, {p.warehouse}</span></span></div></td>
              <td>{p.category}</td>
              <td>{edit?.id === p.id ? <input className="input w-24" inputMode="decimal" value={edit.base_price} onChange={(e) => setEdit({ ...edit, base_price: e.target.value })} aria-label="Base price" /> : money(p.base_price)}</td>
              <td>{edit?.id === p.id ? <input className="input w-20" inputMode="decimal" value={edit.discount_pct} onChange={(e) => setEdit({ ...edit, discount_pct: e.target.value })} aria-label="Discount percent" /> : `${p.discount_pct}%`}</td>
              <td className="font-medium">{money(p.price)}</td>
              <td>{p.stock}</td>
              <td>{edit?.id === p.id ? <label className="flex items-center gap-1.5"><input type="checkbox" checked={edit.is_active} onChange={(e) => setEdit({ ...edit, is_active: e.target.checked })} />Active</label> : <StatusPill status={p.is_active ? 'approved' : 'inactive'} label={p.is_active ? 'Active' : 'Hidden'} />}</td>
              <td><div className="flex flex-wrap gap-1.5">{edit?.id === p.id ? (<><button className="btn-primary btn-sm" onClick={save}>Save</button><button className="btn-ghost btn-sm" onClick={() => setEdit(null)}>Cancel</button></>) : <button className="btn-ghost btn-sm" onClick={() => setEdit({ ...p })}>Edit</button>}</div></td>
            </tr>))}
          </tbody></table></div>
        <Pager page={page} setPage={setPage} total={d.total} size={25} />
      </>)}</Loading>
    </div>
  )
}

function Pager({ page, setPage, total, size }) {
  const pages = Math.max(1, Math.ceil(total / size))
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
      <button className="btn-ghost btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
      <span className="text-muted">Page {page} of {pages}, {total} total</span>
      <button className="btn-ghost btn-sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
    </div>
  )
}

function InventoryPage() {
  const { user, notify } = useStore()
  const [q, setQ] = useState('')
  const [low, setLow] = useState(false)
  const r = useFetch(`/admin/inventory?low_only=${low}${q ? `&q=${encodeURIComponent(q)}` : ''}`, [q, low])
  const [vals, setVals] = useState({})
  const [err, setErr] = useState(null)
  const save = async (row) => {
    setErr(null)
    try { const x = await api(`/admin/inventory/${row.inventory_id}`, { method: 'PATCH', body: { on_hand: Number(vals[row.inventory_id]) } }); notify(x.back_in_stock_notifications ? `Saved, ${x.back_in_stock_notifications} customers notified` : 'Stock saved'); setVals({ ...vals, [row.inventory_id]: undefined }); r.reload() }
    catch (e) { setErr(e) }
  }
  return (
    <div>
      <PageTitle title="Inventory">
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={low} onChange={(e) => setLow(e.target.checked)} />Low or out of stock only</label>
          <input className="input w-64 max-w-full" placeholder="Search product or SKU" onChange={(e) => setQ(e.target.value)} aria-label="Search inventory" />
        </div>
      </PageTitle>
      <ErrorBox error={err} />
      <p className="mb-3 text-sm text-muted">Restocking an item that was sold out notifies customers who asked for a back-in-stock alert.</p>
      <Loading q={r}>{(rows) => (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Product</th><th>Variant</th><th>Warehouse</th><th>On hand</th><th>Reserved</th><th>Available</th>{user.role === 'admin' && <th>Set on hand</th>}</tr></thead>
          <tbody>{rows.map((x) => (
            <tr key={x.inventory_id}>
              <td className="min-w-[200px]"><span className="line-clamp-2">{x.product}</span><span className="text-[12px] text-muted">{x.sku}</span></td>
              <td>{x.size} / {x.color}</td><td>{x.warehouse}</td><td>{x.on_hand}</td><td>{x.reserved}</td>
              <td><span className={x.available <= 0 ? 'font-semibold text-danger' : x.available <= 3 ? 'font-semibold text-warn' : ''}>{x.available}</span></td>
              {user.role === 'admin' && <td><div className="flex gap-1.5"><input className="input w-20" inputMode="numeric" aria-label="New on-hand quantity" value={vals[x.inventory_id] ?? ''} placeholder={String(x.on_hand)} onChange={(e) => setVals({ ...vals, [x.inventory_id]: e.target.value })} />
                <button className="btn-ghost btn-sm" disabled={vals[x.inventory_id] === undefined || vals[x.inventory_id] === ''} onClick={() => save(x)}>Save</button></div></td>}
            </tr>))}
          </tbody></table></div>
      )}</Loading>
    </div>
  )
}

function Customers() {
  const r = useFetch('/admin/customers', [])
  return (
    <div><PageTitle title="Customers" />
      <Loading q={r}>{(rows) => (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Name</th><th>Email</th><th>Language</th><th>Saved preferences</th><th>Orders</th><th>Lifetime value</th></tr></thead>
          <tbody>{rows.map((c) => <tr key={c.id}><td className="font-medium">{c.name}</td><td>{c.email}</td><td>{c.language}</td><td>{c.memory_consent ? 'Allowed' : 'Off'}</td><td>{c.orders}</td><td>{money(c.lifetime_value)}</td></tr>)}</tbody>
        </table></div>
      )}</Loading>
    </div>
  )
}

function Orders() {
  const [status, setStatus] = useState('')
  const [q, setQ] = useState('')
  const r = useFetch(`/admin/orders?${status ? `status=${status}&` : ''}${q ? `q=${encodeURIComponent(q)}` : ''}`, [status, q])
  return (
    <div>
      <PageTitle title="Orders">
        <div className="flex flex-wrap gap-2">
          <select className="input w-44" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status">
            <option value="">All statuses</option>{['confirmed', 'processing', 'packed', 'shipped', 'delivered', 'delivery_failed', 'cancelled', 'returned'].map((s) => <option key={s} value={s}>{s.replace('_', ' ')}</option>)}
          </select>
          <input className="input w-48" placeholder="Order number" onChange={(e) => setQ(e.target.value)} aria-label="Search order number" />
        </div>
      </PageTitle>
      <Loading q={r}>{(rows) => !rows.length ? <Empty title="No orders match" /> : (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Order</th><th>Customer</th><th>Placed</th><th>Status</th><th>Shipment</th><th>Items</th><th>Total</th><th>Payment</th><th>Channel</th></tr></thead>
          <tbody>{rows.map((o) => (
            <tr key={o.order_number}><td><Link className="whitespace-nowrap font-semibold underline-offset-2 hover:underline" to={`/admin/orders/${o.order_number}`}>{o.order_number}</Link></td><td>{o.customer}</td><td>{fmtDateTime(o.placed_at)}</td>
              <td><StatusPill status={o.status} /></td><td>{o.shipment_status && <StatusPill status={o.shipment_status} />}</td><td>{o.items}</td><td>{money(o.total)}</td><td>{o.payment === 'cod' ? 'Cash on delivery' : 'Card (simulated)'}</td><td>{o.via === 'assistant' ? 'Nova' : 'Website'}</td></tr>))}
          </tbody></table></div>
      )}</Loading>
    </div>
  )
}

function OrderView() {
  const { num } = useParams()
  const r = useFetch(`/admin/orders/${num}`, [num])
  return (
    <div><PageTitle title={`Order ${num}`}><Link to="/admin/orders" className="btn-ghost btn-sm">Back to orders</Link></PageTitle>
      <Loading q={r}>{(o) => (
        <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
          <div className="flex min-w-0 flex-col gap-4">
            <section className="card p-4"><h2 className="mb-2 font-semibold">Items</h2>
              <ul className="flex flex-col gap-1.5 text-sm">{o.items.map((i) => <li key={i.order_item_id} className={`flex justify-between gap-3 ${i.status !== 'active' ? 'text-muted line-through' : ''}`}><span className="min-w-0">{i.name} ({i.size} / {i.color}) × {i.quantity}</span><span className="shrink-0">{money(i.line_total)}</span></li>)}</ul>
              <p className="mt-3 text-sm font-semibold">Total {money(o.total)} <span className="font-normal text-muted">(shipping {money(o.shipping_fee)}, discount {money(o.discount)})</span></p></section>
            {o.shipment && <section className="card p-4"><h2 className="mb-2 font-semibold">Tracking {o.shipment.tracking_number}</h2><Timeline events={o.shipment.events} current={o.shipment.status} /></section>}
          </div>
          <aside className="flex flex-col gap-4">
            <div className="card p-4 text-sm"><p className="font-semibold">{o.customer.name}</p><p className="text-muted">{o.customer.email}</p><p className="mt-2">{o.address.line1}, {o.address.city}</p></div>
            <div className="card p-4 text-sm"><p className="mb-1 font-semibold">What can change now</p>
              <ul className="flex flex-col gap-1">{['cancel', 'modify_items', 'reschedule', 'change_address_same_zone', 'add_instructions'].map((k) => <li key={k}>{o.eligibility[k].allowed ? 'Yes' : 'No'}: {k.replaceAll('_', ' ')}{!o.eligibility[k].allowed && <span className="block text-[12px] text-muted">{o.eligibility[k].reason}</span>}</li>)}</ul></div>
          </aside>
        </div>
      )}</Loading>
    </div>
  )
}

function Shipments() {
  const { user, notify } = useStore()
  const [status, setStatus] = useState('')
  const r = useFetch(`/admin/shipments${status ? `?status=${status}` : ''}`, [status])
  const [err, setErr] = useState(null)
  const sim = async (s, action, extra = {}) => {
    setErr(null)
    try { const x = await api(`/admin/shipments/${s.id}/simulate`, { method: 'POST', body: { action, ...extra } }); notify(action === 'delay' ? `Delay simulated, customer notified with ${x.alternatives.length} slot options` : `Shipment ${x.new_status.replaceAll('_', ' ')}`); r.reload() }
    catch (e) { setErr(e) }
  }
  return (
    <div>
      <PageTitle title="Shipments">
        <select className="input w-56" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status">
          <option value="">All statuses</option>{['order_confirmed', 'processing', 'packed', 'shipped', 'in_transit', 'at_local_distribution_center', 'out_for_delivery', 'delivered', 'delivery_failed', 'cancelled'].map((s) => <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>)}
        </select>
      </PageTitle>
      {user.role === 'admin' && <p className="mb-3 rounded-ctl bg-warn-soft px-3 py-2 text-sm text-warn">Carrier events are simulated in this demo. Use these buttons to move parcels along, cause a delay or a failed delivery attempt; customers get real notifications.</p>}
      <ErrorBox error={err} />
      <Loading q={r}>{(rows) => (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Order</th><th>Tracking</th><th>Status</th><th>Method</th><th>Delivery</th><th>Attempts</th><th>From</th>{user.role === 'admin' && <th>Simulate</th>}</tr></thead>
          <tbody>{rows.map((s) => (
            <tr key={s.id}><td><Link className="whitespace-nowrap font-semibold hover:underline" to={`/admin/orders/${s.order_number}`}>{s.order_number}</Link></td><td>{s.tracking_number}</td><td><StatusPill status={s.status} /></td><td>{s.method}</td>
              <td className="min-w-[150px]">{s.slot ? `${fmtDate(s.slot.date)} ${s.slot.window}` : `Est. ${fmtDate(s.estimated_from)} to ${fmtDate(s.estimated_to)}`}{s.delay_reason && <span className="block text-[12px] text-warn">{s.delay_reason}</span>}</td>
              <td>{s.attempts}</td><td>{s.warehouse}</td>
              {user.role === 'admin' && <td><div className="flex min-w-[220px] flex-wrap gap-1.5">
                <button className="btn-ghost btn-sm" disabled={['delivered', 'cancelled', 'delivery_failed', 'returned'].includes(s.status)} onClick={() => sim(s, 'advance')}>Advance</button>
                <button className="btn-ghost btn-sm" disabled={['delivered', 'cancelled', 'returned'].includes(s.status)} onClick={() => sim(s, 'delay', { days: 2, reason: 'Carrier capacity issue' })}>Delay 2 days</button>
                <button className="btn-ghost btn-sm" disabled={s.status !== 'out_for_delivery'} onClick={() => sim(s, 'fail_attempt', { reason: 'Recipient not available' })}>Fail attempt</button>
              </div></td>}
            </tr>))}
          </tbody></table></div>
      )}</Loading>
    </div>
  )
}

function Slots() {
  const { user, notify } = useStore()
  const [zone, setZone] = useState('LB-GBEY')
  const r = useFetch(`/admin/slots?zone=${zone}`, [zone])
  const [err, setErr] = useState(null)
  const patch = async (s, body) => { setErr(null); try { await api(`/admin/slots/${s.id}`, { method: 'PATCH', body }); notify('Slot updated'); r.reload() } catch (e) { setErr(e) } }
  return (
    <div>
      <PageTitle title="Delivery slots">{r.data && <select className="input w-48" value={zone} onChange={(e) => setZone(e.target.value)} aria-label="Delivery zone">{r.data.zones.map((z) => <option key={z}>{z}</option>)}</select>}</PageTitle>
      <ErrorBox error={err} />
      <Loading q={r}>{(d) => {
        const byDate = d.slots.reduce((a, s) => { (a[s.date] ||= []).push(s); return a }, {})
        return (
          <div className="flex flex-col gap-3">
            <p className="text-sm text-muted">{d.zone.name}: next 14 days. Sundays and holidays have no slots.</p>
            {Object.entries(byDate).map(([date, list]) => (
              <section key={date} className="card p-3">
                <p className="mb-2 text-sm font-semibold">{fmtDate(date, 'en', { weekday: 'long', day: 'numeric', month: 'short' })}</p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
                  {list.map((s) => {
                    const pct = s.capacity ? Math.round((s.reserved / s.capacity) * 100) : 100
                    return (
                      <div key={s.id} className={`min-w-0 rounded-ctl border p-2.5 ${s.blocked ? 'border-danger/40 bg-danger-soft' : 'border-line'}`}>
                        <div className="flex items-center justify-between gap-2 text-sm"><span className="font-semibold">{s.window}</span><span className="text-muted">{s.reserved}/{s.capacity}</span></div>
                        <div className="my-1.5 h-1.5 overflow-hidden rounded-full bg-canvas"><div className={`h-full ${pct >= 100 ? 'bg-danger' : pct > 75 ? 'bg-warn' : 'bg-harbor'}`} style={{ width: `${Math.min(pct, 100)}%` }} /></div>
                        {user.role === 'admin' && (
                          <div className="flex flex-wrap gap-1.5">
                            <button className="btn-ghost btn-sm" onClick={() => patch(s, { capacity: s.capacity + 4 })}>+4 capacity</button>
                            <button className="btn-ghost btn-sm" onClick={() => patch(s, { is_blocked: !s.blocked })}>{s.blocked ? 'Unblock' : 'Block'}</button>
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              </section>
            ))}
          </div>
        )
      }}</Loading>
    </div>
  )
}

function KB() {
  const { user, notify } = useStore()
  const r = useFetch('/admin/kb', [])
  const [view, setView] = useState(null)
  const [form, setForm] = useState(null)
  const [file, setFile] = useState(null)
  const [err, setErr] = useState(null)
  const setStatus = async (d, status) => { setErr(null); try { await api(`/admin/kb/${d.id}/status`, { method: 'POST', body: { status } }); notify(`Document ${status}`); r.reload() } catch (e) { setErr(e) } }
  const open = async (d) => { try { setView(await api(`/admin/kb/${d.id}`)) } catch (e) { setErr(e) } }
  const submit = async (e) => {
    e.preventDefault(); setErr(null)
    try {
      if (file) {
        const fd = new FormData()
        Object.entries({ doc_key: form.doc_key, title: form.title, category: form.category, language: form.language, priority: form.priority }).forEach(([k, v]) => fd.append(k, v))
        fd.append('file', file)
        await api('/admin/kb/upload', { method: 'POST', form: fd })
      } else {
        await api('/admin/kb', { method: 'POST', body: { ...form, priority: Number(form.priority) } })
      }
      notify('Saved as draft. Approve it to make it live.'); setForm(null); setFile(null); r.reload()
    } catch (e2) { setErr(e2) }
  }
  return (
    <div>
      <PageTitle title="Knowledge base">{user.role === 'admin' && !form && <button className="btn-primary btn-sm" onClick={() => setForm({ doc_key: '', title: '', category: 'faq', language: 'en', priority: 50, content: '' })}>Add document</button>}</PageTitle>
      <p className="mb-3 text-sm text-muted">Nova only answers policy questions from approved documents. Approving a new version retires the previous one. Priority 100 marks official policy; it wins over FAQs and blog posts when they conflict.</p>
      <ErrorBox error={err} />
      {form && (
        <form onSubmit={submit} className="card mb-4 grid gap-3 p-4 sm:grid-cols-2">
          <label><span className="label">Document key (same key = new version)</span><input className="input" required pattern="[a-z0-9][a-z0-9-]{1,79}" value={form.doc_key} onChange={(e) => setForm({ ...form, doc_key: e.target.value })} /></label>
          <label><span className="label">Title</span><input className="input" required value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
          <label><span className="label">Category</span><select className="input" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>{['shipping', 'returns', 'refunds', 'orders', 'payment', 'discounts', 'sizing', 'care', 'support', 'faq', 'blog'].map((c) => <option key={c}>{c}</option>)}</select></label>
          <div className="grid grid-cols-2 gap-3">
            <label><span className="label">Language</span><select className="input" value={form.language} onChange={(e) => setForm({ ...form, language: e.target.value })}><option>en</option><option>ar</option><option>fr</option></select></label>
            <label><span className="label">Priority</span><input className="input" type="number" min="0" max="100" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })} /></label>
          </div>
          <label className="sm:col-span-2"><span className="label">Upload a file (.md, .txt, .pdf, .docx) or write below</span><input type="file" accept=".md,.txt,.pdf,.docx" onChange={(e) => setFile(e.target.files?.[0] || null)} className="block w-full text-sm" /></label>
          {!file && <label className="sm:col-span-2"><span className="label">Content (Markdown)</span><textarea dir="auto" className="input min-h-[160px]" required minLength={10} value={form.content} onChange={(e) => setForm({ ...form, content: e.target.value })} /></label>}
          <div className="flex gap-2 sm:col-span-2"><button className="btn-primary">Save draft</button><button type="button" className="btn-ghost" onClick={() => { setForm(null); setFile(null) }}>Cancel</button></div>
        </form>
      )}
      {view && (
        <section className="card mb-4 p-4">
          <div className="mb-2 flex flex-wrap items-start justify-between gap-2"><div className="min-w-0"><h2 className="text-lg font-semibold">{view.title}</h2><p className="text-sm text-muted">{view.doc_key} v{view.version}, {view.status}</p></div><button className="btn-ghost btn-sm" onClick={() => setView(null)}>Close</button></div>
          <pre dir="auto" className="max-h-96 overflow-auto whitespace-pre-wrap rounded-ctl bg-canvas p-3 text-sm">{view.content}</pre>
        </section>
      )}
      <Loading q={r}>{(rows) => (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Document</th><th>Category</th><th>Lang</th><th>Version</th><th>Priority</th><th>Status</th><th>Chunks</th><th>Actions</th></tr></thead>
          <tbody>{rows.map((d) => (
            <tr key={d.id}><td className="min-w-[200px]"><button className="text-start font-medium hover:underline" dir="auto" onClick={() => open(d)}>{d.title}</button><span className="block text-[12px] text-muted">{d.doc_key}, {d.source}</span></td>
              <td>{d.category}</td><td>{d.language}</td><td>v{d.version}</td><td>{d.priority}</td><td><StatusPill status={d.status} label={d.status} /></td><td>{d.chunks}</td>
              <td>{user.role === 'admin' && <div className="flex flex-wrap gap-1.5">{d.status !== 'approved' && <button className="btn-ghost btn-sm" onClick={() => setStatus(d, 'approved')}>Approve</button>}{d.status !== 'inactive' && <button className="btn-ghost btn-sm" onClick={() => setStatus(d, 'inactive')}>Deactivate</button>}</div>}</td></tr>))}
          </tbody></table></div>
      )}</Loading>
    </div>
  )
}

function AgentConfig() {
  const { notify } = useStore()
  const r = useFetch('/admin/agent-config', [])
  const [cfg, setCfg] = useState(null)
  const [faults, setFaults] = useState({})
  const [err, setErr] = useState(null)
  useEffect(() => { if (r.data) { setCfg({ provider: r.data.config.provider || r.data.env_provider, model: r.data.config.model || '', temperature: r.data.config.temperature ?? 0.3, max_tool_calls: r.data.config.max_tool_calls ?? 16, max_iterations: r.data.config.max_iterations ?? 8 }); setFaults(r.data.fault_injection || {}) } }, [r.data])
  const save = async () => {
    setErr(null)
    try { await api('/admin/agent-config', { method: 'PUT', body: { ...cfg, model: cfg.model || null, temperature: Number(cfg.temperature), max_tool_calls: Number(cfg.max_tool_calls), max_iterations: Number(cfg.max_iterations), fault_injection: faults } }); notify('Agent settings saved'); r.reload() }
    catch (e) { setErr(e) }
  }
  return (
    <div><PageTitle title="Agent configuration" />
      <ErrorBox error={err} />
      <Loading q={r}>{(d) => cfg && (
        <div className="grid gap-4 xl:grid-cols-2">
          <section className="card flex flex-col gap-3 p-4">
            <h2 className="text-lg font-semibold">Language model</h2>
            <label><span className="label">Provider</span><select className="input" value={cfg.provider} onChange={(e) => setCfg({ ...cfg, provider: e.target.value })}>
              {['anthropic', 'openai', 'google'].map((p) => <option key={p} value={p}>{p}{d.providers_configured[p] ? '' : ' (no API key in .env)'}</option>)}</select></label>
            <label><span className="label">Model (empty = {d.default_models[cfg.provider]} or LLM_MODEL from .env)</span><input className="input" value={cfg.model} onChange={(e) => setCfg({ ...cfg, model: e.target.value })} /></label>
            <div className="grid grid-cols-3 gap-3">
              <label><span className="label">Temperature</span><input className="input" type="number" step="0.1" min="0" max="1.5" value={cfg.temperature} onChange={(e) => setCfg({ ...cfg, temperature: e.target.value })} /></label>
              <label><span className="label">Max tool calls</span><input className="input" type="number" min="1" max="40" value={cfg.max_tool_calls} onChange={(e) => setCfg({ ...cfg, max_tool_calls: e.target.value })} /></label>
              <label><span className="label">Max steps</span><input className="input" type="number" min="1" max="15" value={cfg.max_iterations} onChange={(e) => setCfg({ ...cfg, max_iterations: e.target.value })} /></label>
            </div>
            <p className="text-[13px] text-muted">API keys are only read from the server's .env file and are never shown here. Embeddings: {d.embedding_provider}.</p>
            <h3 className="mt-2 font-semibold">Failure testing</h3>
            <p className="text-[13px] text-muted">Make a tool fail on purpose to see how Nova handles it. Turn this off after testing.</p>
            {['track_shipment', 'get_available_delivery_slots', 'search_products', 'confirm_order'].map((t) => (
              <label key={t} className="flex flex-wrap items-center justify-between gap-2 text-sm"><code>{t}</code>
                <select className="input w-40" value={faults[t] || ''} onChange={(e) => setFaults({ ...faults, [t]: e.target.value || undefined })}><option value="">Normal</option><option value="timeout">Time out</option><option value="error">Fail</option></select></label>
            ))}
            <button className="btn-primary w-fit" onClick={save}>Save settings</button>
          </section>
          <section className="card p-4">
            <h2 className="mb-2 text-lg font-semibold">Tools available to Nova ({d.tools.length})</h2>
            <ul className="flex max-h-[640px] flex-col gap-2 overflow-y-auto pe-1">
              {d.tools.map((t) => <li key={t.name} className="rounded-ctl border border-line p-2.5 text-sm"><p className="flex flex-wrap items-center gap-2"><code className="font-semibold">{t.name}</code><span className="chip">{t.category}</span>{t.consequential && <span className="chip border-signal/40 text-signal-dark">needs confirmation</span>}</p><p className="mt-1 text-[13px] text-muted">{t.description}</p></li>)}
            </ul>
          </section>
        </div>
      )}</Loading>
    </div>
  )
}

function InboxPage() {
  const [status, setStatus] = useState('')
  const r = useFetch(`/admin/tickets${status ? `?status=${status}` : ''}`, [status])
  return (
    <div>
      <PageTitle title="Support inbox"><select className="input w-40" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status"><option value="">All</option>{['open', 'pending', 'resolved', 'closed'].map((s) => <option key={s}>{s}</option>)}</select></PageTitle>
      <Loading q={r}>{(rows) => !rows.length ? <Empty title="No tickets" /> : (
        <ul className="flex flex-col gap-2">{rows.map((t) => (
          <li key={t.ticket_number}><Link to={`/admin/inbox/${t.ticket_number}`} className="card flex min-w-0 flex-wrap items-center gap-3 p-3 hover:border-ink/40">
            <span className="min-w-0 flex-1 basis-60"><span className="block font-medium">{t.subject}</span><span className="block text-[13px] text-muted">{t.ticket_number}, {t.customer}{t.order_number ? `, ${t.order_number}` : ''}, {fmtDateTime(t.updated_at)}</span></span>
            {t.is_handoff && <span className="chip border-harbor/40 text-harbor-dark">From Nova</span>}
            <span className="chip">{t.priority}</span><StatusPill status={t.status} label={t.status} />
          </Link></li>))}
        </ul>
      )}</Loading>
    </div>
  )
}

function TicketView() {
  const { num } = useParams()
  const { notify } = useStore()
  const r = useFetch(`/admin/tickets/${num}`, [num])
  const [body, setBody] = useState('')
  const [status, setStatus] = useState('')
  const [err, setErr] = useState(null)
  const reply = async (e) => { e.preventDefault(); setErr(null); try { await api(`/admin/tickets/${num}/reply`, { method: 'POST', body: { body, status: status || null } }); setBody(''); notify('Reply sent, the customer was notified'); r.reload() } catch (e2) { setErr(e2) } }
  return (
    <div><PageTitle title={`Ticket ${num}`}><Link to="/admin/inbox" className="btn-ghost btn-sm">Back to inbox</Link></PageTitle>
      <Loading q={r}>{(t) => (
        <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
          <div className="flex min-w-0 flex-col gap-3">
            <div className="flex flex-wrap items-center gap-2"><h2 className="min-w-0 text-lg font-semibold">{t.subject}</h2><StatusPill status={t.status} label={t.status} /><span className="chip">{t.priority}</span></div>
            <ol className="flex flex-col gap-2">{t.messages.map((m, i) => (
              <li key={i} className={`card p-3 ${m.author_type === 'employee' ? 'border-harbor/40 bg-harbor-soft' : ''}`}>
                <p className="mb-1 text-[13px] font-semibold">{{ employee: 'NovaShip staff', customer: t.customer.name, assistant: 'Nova (assistant)' }[m.author_type] || m.author_type} <span className="font-normal text-muted">{fmtDateTime(m.created_at)}</span></p>
                <p dir="auto" className="whitespace-pre-wrap text-sm">{m.body}</p>
                {m.attachment_ids?.length > 0 && <div className="mt-2 flex flex-wrap gap-2">{m.attachment_ids.map((id) => <AuthImage key={id} url={`/api/chat/attachments/${id}`} alt="Customer photo" className="h-24 w-24 rounded-ctl border border-line object-cover" />)}</div>}
              </li>))}
            </ol>
            <form onSubmit={reply} className="card flex flex-col gap-2 p-3">
              <label htmlFor="reply" className="label">Reply to {t.customer.name}</label>
              <textarea id="reply" dir="auto" className="input min-h-[110px]" required value={body} onChange={(e) => setBody(e.target.value)} />
              <div className="flex flex-wrap items-center gap-2"><select className="input w-48" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Set status"><option value="">Keep status / set pending</option><option value="resolved">Mark resolved</option><option value="closed">Close</option><option value="open">Reopen</option></select><button className="btn-primary">Send reply</button></div>
              <ErrorBox error={err} />
            </form>
          </div>
          <aside className="flex min-w-0 flex-col gap-3">
            {t.handoff_summary && (
              <section className="card p-4 text-sm">
                <h3 className="mb-2 font-semibold">Handoff from Nova</h3>
                <dl className="flex flex-col gap-2">
                  <div><dt className="text-muted">Verified customer</dt><dd>{t.handoff_summary.verified_customer?.name}, {t.handoff_summary.verified_customer?.email}</dd></div>
                  <div><dt className="text-muted">Reason</dt><dd>{t.handoff_summary.reason_for_transfer}</dd></div>
                  <div><dt className="text-muted">Problem</dt><dd dir="auto">{t.handoff_summary.problem_description}</dd></div>
                  <div><dt className="text-muted">Already tried</dt><dd>{(t.handoff_summary.actions_already_attempted || []).join(', ') || 'Nothing'}</dd></div>
                  <div><dt className="text-muted">Suggested next step</dt><dd>{t.handoff_summary.suggested_next_step}</dd></div>
                </dl>
                {t.handoff_summary.relevant_conversation?.length > 0 && (
                  <details className="mt-3"><summary className="cursor-pointer font-medium">Recent conversation</summary>
                    <ul className="mt-2 flex flex-col gap-1.5">{t.handoff_summary.relevant_conversation.map((m, i) => <li key={i} dir="auto" className="text-[13px]"><span className="font-semibold">{m.role === 'user' ? 'Customer' : 'Nova'}:</span> {m.text}</li>)}</ul></details>
                )}
              </section>
            )}
            <section className="card p-4 text-sm"><p className="font-semibold">{t.customer.name}</p><p className="text-muted">{t.customer.email}</p>
              {t.order && <><p className="mt-2 font-semibold">Order {t.order.order_number}</p><p>{t.order.status}, {money(t.order.total)}</p><Link to={`/admin/orders/${t.order.order_number}`} className="text-harbor underline">Open order</Link></>}</section>
          </aside>
        </div>
      )}</Loading>
    </div>
  )
}

function Monitoring() {
  const m = useFetch('/admin/monitoring', [])
  const turns = useFetch('/admin/agent-turns?limit=30', [])
  const logs = useFetch('/admin/tool-logs?limit=40', [])
  return (
    <div><PageTitle title="Monitoring"><button className="btn-ghost btn-sm" onClick={() => { m.reload(); turns.reload(); logs.reload() }}>Refresh</button></PageTitle>
      <Loading q={m}>{(d) => (
        <div className="flex flex-col gap-6">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Kpi label="Conversations" value={d.total_conversations} /><Kpi label="Agent replies" value={d.agent_turns} hint={`${d.turns_with_errors} with errors`} />
            <Kpi label="Avg response time" value={`${(d.avg_response_latency_ms / 1000).toFixed(1)} s`} hint={`p95 ${(d.p95_response_latency_ms / 1000).toFixed(1)} s`} />
            <Kpi label="Estimated LLM cost" value={`$${d.estimated_llm_cost_usd.toFixed(4)}`} hint={`${d.input_tokens.toLocaleString()} in / ${d.output_tokens.toLocaleString()} out tokens`} />
            <Kpi label="Successful tool calls" value={d.successful_tool_calls} /><Kpi label="Failed tool calls" value={d.failed_tool_calls} />
            <Kpi label="Orders placed by Nova" value={d.orders_placed_by_assistant} hint={`${d.failed_order_operations} failed order operations`} />
            <Kpi label="Human handoffs" value={d.human_handoffs} hint={`Feedback: ${d.feedback_positive} up, ${d.feedback_negative} down`} />
          </div>
          <p className="text-[13px] text-muted">{d.note}</p>
          <section><h2 className="mb-2 text-lg font-semibold">Tools</h2>
            <div className="table-wrap"><table className="table"><thead><tr><th>Tool</th><th>Calls</th><th>Succeeded</th><th>Success rate</th><th>Avg latency</th></tr></thead>
              <tbody>{d.tools.map((t) => <tr key={t.tool}><td><code>{t.tool}</code></td><td>{t.calls}</td><td>{t.success}</td><td>{Math.round((t.success / t.calls) * 100)}%</td><td>{t.avg_latency_ms} ms</td></tr>)}</tbody></table></div></section>
        </div>
      )}</Loading>
      <section className="mt-6"><h2 className="mb-2 text-lg font-semibold">Recent agent replies</h2>
        <Loading q={turns}>{(rows) => !rows.length ? <p className="text-sm text-muted">No agent activity yet.</p> : (
          <div className="table-wrap"><table className="table"><thead><tr><th>Time</th><th>Model</th><th>Latency</th><th>Steps</th><th>Tokens</th><th>Actions</th><th>Error</th></tr></thead>
            <tbody>{rows.map((t) => <tr key={t.id}><td>{fmtDateTime(t.at)}</td><td>{t.model}</td><td>{(t.latency_ms / 1000).toFixed(1)} s</td><td>{t.iterations}</td><td>{t.input_tokens}/{t.output_tokens}</td><td className="min-w-[240px] text-[13px]">{t.actions}</td><td className="text-[13px] text-danger">{t.error}</td></tr>)}</tbody></table></div>
        )}</Loading></section>
      <section className="mt-6"><h2 className="mb-2 text-lg font-semibold">Recent tool executions</h2>
        <Loading q={logs}>{(rows) => !rows.length ? <p className="text-sm text-muted">No tool calls yet.</p> : (
          <div className="table-wrap"><table className="table"><thead><tr><th>Time</th><th>Tool</th><th>Result</th><th>Latency</th><th>Arguments</th></tr></thead>
            <tbody>{rows.map((l) => <tr key={l.id}><td>{fmtDateTime(l.at)}</td><td><code>{l.tool}</code></td><td>{l.success ? <StatusPill status="approved" label="ok" /> : <StatusPill status="delivery_failed" label={l.error_code || 'failed'} />}</td><td>{l.latency_ms} ms</td>
              <td className="min-w-[260px] max-w-[420px]"><code className="block break-all text-[12px]">{JSON.stringify(l.arguments)}</code></td></tr>)}</tbody></table></div>
        )}</Loading></section>
    </div>
  )
}

function Audit() {
  const [q, setQ] = useState('')
  const r = useFetch(`/admin/audit-logs?limit=200${q ? `&action=${encodeURIComponent(q)}` : ''}`, [q])
  return (
    <div><PageTitle title="Audit log"><input className="input w-56" placeholder="Filter by action, e.g. order" onChange={(e) => setQ(e.target.value)} aria-label="Filter actions" /></PageTitle>
      <Loading q={r}>{(rows) => (
        <div className="table-wrap"><table className="table"><thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Entity</th><th>Details</th></tr></thead>
          <tbody>{rows.map((a) => <tr key={a.id}><td className="whitespace-nowrap">{fmtDateTime(a.at)}</td><td>{a.actor_type}{a.actor_user_id ? ` #${a.actor_user_id}` : ''}</td><td><code>{a.action}</code></td><td>{a.entity_type ? `${a.entity_type} ${a.entity_id}` : ''}</td>
            <td className="min-w-[240px] max-w-[460px]"><code className="block break-all text-[12px]">{JSON.stringify(a.details)}</code></td></tr>)}</tbody></table></div>
      )}</Loading>
    </div>
  )
}

export default function AdminRoutes() {
  return (
    <Routes>
      <Route element={<AdminLayout />}>
        <Route index element={<Overview />} />
        <Route path="products" element={<Products />} />
        <Route path="inventory" element={<InventoryPage />} />
        <Route path="customers" element={<Customers />} />
        <Route path="orders" element={<Orders />} />
        <Route path="orders/:num" element={<OrderView />} />
        <Route path="shipments" element={<Shipments />} />
        <Route path="slots" element={<Slots />} />
        <Route path="kb" element={<KB />} />
        <Route path="agent" element={<AgentConfig />} />
        <Route path="inbox" element={<InboxPage />} />
        <Route path="inbox/:num" element={<TicketView />} />
        <Route path="monitoring" element={<Monitoring />} />
        <Route path="audit" element={<Audit />} />
      </Route>
    </Routes>
  )
}
