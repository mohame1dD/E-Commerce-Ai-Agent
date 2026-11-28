import { useEffect, useState } from 'react'
import { Minus, Plus, Trash2 } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { api, fmtDate, imgUrl, money } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { useStore } from '../lib/store'
import { Empty, ErrorBox, PageTitle, RouteLine, SlotPicker, Spinner, Ticket, TicketTear, Totals } from '../components/ui'

export function CartPage() {
  const { t } = useI18n()
  const { refreshCart, user } = useStore()
  const [cart, setCart] = useState(null)
  const [err, setErr] = useState(null)
  const [code, setCode] = useState('')
  const [codeMsg, setCodeMsg] = useState(null)
  const load = () => api('/cart').then(setCart).catch(setErr)
  useEffect(() => { if (user) load() }, [user]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!user) return <div className="page py-10"><Empty title="Sign in to see your cart" action={<Link className="btn-primary" to="/login">Sign in</Link>} /></div>
  if (!cart) return <div className="page py-10">{err ? <ErrorBox error={err} /> : <Spinner />}</div>
  const act = async (fn) => { setErr(null); try { await fn(); await load(); refreshCart() } catch (e) { setErr(e) } }
  const applyCode = async (e) => {
    e.preventDefault(); setCodeMsg(null)
    try { await api('/cart/promo', { method: 'POST', body: { code } }); setCodeMsg({ ok: true, text: `${code.toUpperCase()} applied.` }); load() }
    catch (e2) { setCodeMsg({ ok: false, text: e2.message }) }
  }
  return (
    <div className="page py-6">
      <PageTitle title={t('cart')} />
      {!cart.items.length ? (
        <Empty title={t('emptyCart')} action={<Link to="/shop" className="btn-primary">{t('continueShopping')}</Link>}>Browse the shop or ask Nova for ideas.</Empty>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
          <ul className="flex min-w-0 flex-col gap-3">
            {cart.items.map((i) => (
              <li key={i.cart_item_id} className="card flex min-w-0 flex-wrap items-center gap-3 p-3 sm:flex-nowrap">
                <img src={imgUrl(i.image_url)} alt="" className="h-20 w-20 shrink-0 rounded-ctl border border-line bg-canvas object-cover" />
                <div className="min-w-0 flex-1 basis-40">
                  <Link to={`/product/${i.product_id}`} className="line-clamp-2 font-medium hover:underline">{i.name}</Link>
                  <p className="text-sm text-muted">{i.size} / {i.color}</p>
                  {!i.stock_ok && <p className="text-sm font-medium text-danger">Only {i.available} available</p>}
                </div>
                <div className="flex items-center gap-1 rounded-ctl border border-line">
                  <button className="p-2 disabled:opacity-40" aria-label="Decrease quantity" disabled={i.quantity <= 1} onClick={() => act(() => api(`/cart/items/${i.cart_item_id}`, { method: 'PATCH', body: { quantity: i.quantity - 1 } }))}><Minus className="h-4 w-4" /></button>
                  <span className="w-6 text-center text-sm font-semibold" aria-label="Quantity">{i.quantity}</span>
                  <button className="p-2" aria-label="Increase quantity" onClick={() => act(() => api(`/cart/items/${i.cart_item_id}`, { method: 'PATCH', body: { quantity: i.quantity + 1 } }))}><Plus className="h-4 w-4" /></button>
                </div>
                <span className="w-20 shrink-0 text-end font-semibold">{money(i.line_total)}</span>
                <button className="rounded-ctl p-2 text-muted hover:bg-canvas hover:text-danger" aria-label={`Remove ${i.name}`} onClick={() => act(() => api(`/cart/items/${i.cart_item_id}`, { method: 'DELETE' }))}><Trash2 className="h-4 w-4" /></button>
              </li>
            ))}
            <ErrorBox error={err} />
          </ul>
          <aside className="card flex h-fit flex-col gap-4 p-4">
            <Totals v={cart} />
            <p className={`text-sm ${cart.free_shipping.qualifies ? 'text-harbor-dark' : 'text-muted'}`}>
              {cart.free_shipping.qualifies ? 'Free standard and scheduled delivery on this order.' : `Add ${money(cart.free_shipping.amount_remaining)} more for free delivery.`}
            </p>
            <form onSubmit={applyCode} className="flex gap-2">
              <label htmlFor="promo" className="sr-only">Promotion code</label>
              <input id="promo" className="input" placeholder="Promotion code" value={code} onChange={(e) => setCode(e.target.value)} />
              <button className="btn-ghost shrink-0" disabled={!code}>Apply</button>
            </form>
            {codeMsg && <p className={`text-sm ${codeMsg.ok ? 'text-harbor-dark' : 'text-danger'}`}>{codeMsg.text}</p>}
            <Link to="/checkout" className="btn-signal w-full">{t('checkout')}</Link>
          </aside>
        </div>
      )}
    </div>
  )
}

export function CheckoutPage() {
  const { t } = useI18n()
  const { refreshCart } = useStore()
  const nav = useNavigate()
  const [profile, setProfile] = useState(null)
  const [addressId, setAddressId] = useState(null)
  const [est, setEst] = useState(null)
  const [method, setMethod] = useState('standard')
  const [slots, setSlots] = useState(null)
  const [slot, setSlot] = useState(null)
  const [payment, setPayment] = useState(null)
  const [instructions, setInstructions] = useState('')
  const [quote, setQuote] = useState(null)
  const [holdToken, setHoldToken] = useState(null)
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const [idem] = useState(() => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random()))

  useEffect(() => { api('/profile').then((p) => { setProfile(p); setAddressId(p.addresses.find((a) => a.is_default)?.id || p.addresses[0]?.id) }).catch(setErr) }, [])
  useEffect(() => {
    if (!addressId) return
    setEst(null); setQuote(null); setSlot(null)
    api(`/checkout/estimates?address_id=${addressId}`).then(setEst).catch(setErr)
  }, [addressId])
  useEffect(() => {
    if (method !== 'scheduled' || !addressId) return
    setSlots(null)
    api(`/checkout/slots?address_id=${addressId}`).then(setSlots).catch(setErr)
  }, [method, addressId])
  useEffect(() => { setQuote(null) }, [method, slot, payment, instructions])

  const review = async () => {
    setErr(null); setBusy(true)
    try {
      const r = await api('/checkout/quote', { method: 'POST', body: { address_id: addressId, shipping_method: method, slot_id: method === 'scheduled' ? slot?.slot_id : null,
        payment_method: payment, delivery_instructions: instructions || null, hold_token: holdToken } })
      setQuote(r.quote); setHoldToken(r.hold_token)
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  const place = async () => {
    setErr(null); setBusy(true)
    try {
      const r = await api('/checkout/confirm', { method: 'POST', body: { quote, hold_token: holdToken }, headers: { 'Idempotency-Key': idem } })
      refreshCart(); nav(`/orders/${r.order.order_number}?placed=1`)
    } catch (e) {
      if (e.code === 'quote_changed') { setQuote(e.details.new_quote); setErr(new Error(`Your order changed: ${e.details.changes.join(' ')} Review and place it again.`)) }
      else setErr(e)
    } finally { setBusy(false) }
  }
  if (!profile) return <div className="page py-10">{err ? <ErrorBox error={err} /> : <Spinner />}</div>
  if (!profile.addresses.length) return <div className="page py-10"><Empty title="Add a delivery address first" action={<Link className="btn-primary" to="/profile">Add address</Link>} /></div>
  const canReview = addressId && payment && (method !== 'scheduled' || slot)
  const step = 'card p-4 sm:p-5'
  return (
    <div className="page py-6">
      <PageTitle title={t('checkout')} />
      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <div className="flex min-w-0 flex-col gap-4">
          <section className={step} aria-labelledby="h-addr">
            <h2 id="h-addr" className="mb-3 text-lg font-semibold">1. Delivery address</h2>
            <div className="grid gap-2 sm:grid-cols-2">
              {profile.addresses.map((a) => (
                <label key={a.id} className={`flex min-w-0 cursor-pointer gap-3 rounded-ctl border p-3 ${addressId === a.id ? 'border-ink' : 'border-line'} ${!a.covered ? 'opacity-60' : ''}`}>
                  <input type="radio" name="addr" className="mt-1 accent-ink" checked={addressId === a.id} disabled={!a.covered} onChange={() => setAddressId(a.id)} />
                  <span className="min-w-0 text-sm"><span className="block font-semibold">{a.label}</span><span className="block text-muted">{a.line1}, {a.city}</span>
                    {!a.covered && <span className="block text-danger">Outside our delivery zones</span>}</span>
                </label>
              ))}
            </div>
          </section>
          <section className={step} aria-labelledby="h-del">
            <h2 id="h-del" className="mb-3 text-lg font-semibold">2. Delivery</h2>
            {!est ? <Spinner /> : (
              <div className="flex flex-col gap-2">
                {est.options.map((o) => (
                  <label key={o.method} className={`flex min-w-0 cursor-pointer flex-wrap items-center gap-3 rounded-ctl border p-3 ${method === o.method ? 'border-ink' : 'border-line'}`}>
                    <input type="radio" name="method" className="accent-ink" checked={method === o.method} onChange={() => setMethod(o.method)} />
                    <span className="min-w-0 flex-1 text-sm"><span className="block font-semibold">{o.name}</span>
                      <span className="block text-muted">{o.supports_slot ? `Pick a date and window from ${fmtDate(o.estimated_from)}` : `Estimated ${fmtDate(o.estimated_from)} to ${fmtDate(o.estimated_to)}`}</span></span>
                    <span className="text-sm font-semibold">{o.fee === 0 ? t('free') : money(o.fee)}</span>
                  </label>
                ))}
                {method === 'scheduled' && (
                  <div className="mt-2">{!slots ? <Spinner /> : <SlotPicker slots={slots.slots.slice(0, 24)} selected={slot?.slot_id} onSelect={setSlot} />}</div>
                )}
                <label className="mt-2 block"><span className="label">Courier instructions (optional)</span>
                  <input className="input" maxLength={300} value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="e.g. call on arrival, 3rd floor" /></label>
              </div>
            )}
          </section>
          <section className={step} aria-labelledby="h-pay">
            <h2 id="h-pay" className="mb-3 text-lg font-semibold">3. Payment</h2>
            <div className="flex flex-col gap-2">
              {(est?.payment_options || []).map((o) => (
                <label key={o.code} className={`flex min-w-0 cursor-pointer gap-3 rounded-ctl border p-3 ${payment === o.code ? 'border-ink' : 'border-line'} ${!o.available ? 'opacity-60' : ''}`}>
                  <input type="radio" name="pay" className="mt-1 accent-ink" disabled={!o.available} checked={payment === o.code} onChange={() => setPayment(o.code)} />
                  <span className="min-w-0 text-sm"><span className="block font-semibold">{o.name}</span>
                    {o.simulated && <span className="block text-muted">Demo payment: no card details are collected or charged.</span>}
                    {!o.available && <span className="block text-danger">{o.reason}</span>}</span>
                </label>
              ))}
            </div>
          </section>
        </div>
        <aside className="flex h-fit flex-col gap-3 lg:sticky lg:top-24">
          {quote ? (
            <Ticket>
              <div className="p-4">
                <p className="mb-2 font-display text-lg font-semibold">Review your order</p>
                <ul className="mb-3 flex flex-col gap-1.5 text-sm">{quote.items.map((i) => <li key={i.variant_id} className="flex justify-between gap-3"><span className="min-w-0">{i.name} <span className="text-muted">× {i.quantity}</span></span><span className="shrink-0">{money(i.line_total)}</span></li>)}</ul>
                <RouteLine from="NovaShip" to={`${quote.address.label}, ${quote.address.city}`} slot={quote.slot} estimate={quote.delivery_estimate} />
              </div>
              <TicketTear />
              <div className="flex flex-col gap-3 p-4">
                <Totals v={quote} />
                <button className="btn-signal w-full" onClick={place} disabled={busy}>{busy ? 'Placing order…' : `${t('placeOrder')}: ${money(quote.total)}`}</button>
              </div>
            </Ticket>
          ) : (
            <div className="card flex flex-col gap-3 p-4">
              <p className="text-sm text-muted">Choose delivery and payment, then review the exact total before placing the order.</p>
              <button className="btn-primary w-full" disabled={!canReview || busy} onClick={review}>Review order</button>
            </div>
          )}
          <ErrorBox error={err} />
        </aside>
      </div>
    </div>
  )
}
