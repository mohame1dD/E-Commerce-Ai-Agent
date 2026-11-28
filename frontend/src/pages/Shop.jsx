import { useEffect, useMemo, useState } from 'react'
import { SlidersHorizontal, Sparkles, X } from 'lucide-react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, imgUrl } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { useStore } from '../lib/store'
import { Empty, ErrorBox, PageTitle, Price, ProductCard, Spinner, Stars } from '../components/ui'
import { ChatView } from '../components/Chat'
import usePhotoSearch from '../components/PhotoSearch'

function useFetch(path, deps = []) {
  const [state, set] = useState({ data: null, error: null, loading: true })
  const load = () => {
    set((s) => ({ ...s, loading: true, error: null }))
    api(path).then((data) => set({ data, error: null, loading: false })).catch((error) => set({ data: null, error, loading: false }))
  }
  useEffect(load, deps) // eslint-disable-line react-hooks/exhaustive-deps
  return { ...state, reload: load }
}
export { useFetch }

const CATEGORY_NAMES = { 'womens-clothing': "Women's clothing", 'mens-clothing': "Men's clothing", shoes: 'Shoes', bags: 'Bags',
  accessories: 'Accessories', sportswear: 'Sportswear', home: 'Home', 'electronics-accessories': 'Tech accessories' }

export function Home() {
  const { openChat, user } = useStore()
  const nav = useNavigate()
  const [ask, setAsk] = useState('')
  const sale = useFetch('/products?on_sale=true&sort=discount&page_size=8', [])
  const fresh = useFetch('/products?sort=newest&page_size=8', [])
  const tiles = useFetch('/products?sort=rating&page_size=48', [])
  const catTiles = useMemo(() => {
    const seen = {}
    for (const p of tiles.data?.items || []) if (!seen[p.category_slug]) seen[p.category_slug] = p
    return Object.keys(CATEGORY_NAMES).map((slug) => ({ slug, p: seen[slug] }))
  }, [tiles.data])
  const submitAsk = (e) => {
    e.preventDefault()
    if (!user) return nav('/login')
    openChat(ask.trim() || null); setAsk('')
  }
  return (
    <div>
      <section className="border-b border-line bg-white">
        <div className="page grid items-center gap-8 py-10 lg:grid-cols-[1.15fr_1fr] lg:py-14">
          <div className="min-w-0">
            <h1 className="max-w-[16ch] font-display text-[2.6rem] font-bold leading-[1.02] tracking-[-0.03em] sm:text-6xl" style={{ fontStretch: '80%' }}>
              Dressed by Friday. At the door by 15:00.
            </h1>
            <p className="mt-4 max-w-[52ch] text-lg text-muted">
              Clothes, shoes and home pieces with delivery you book to a three-hour window in Beirut, Dubai and Paris.
            </p>
            <form onSubmit={submitAsk} className="mt-6 flex max-w-xl flex-col gap-2 sm:flex-row">
              <label htmlFor="ask-nova" className="sr-only">Ask Nova</label>
              <input id="ask-nova" dir="auto" className="input min-h-[48px] flex-1" value={ask} onChange={(e) => setAsk(e.target.value)}
                placeholder="Try: a wedding outfit under $120 that arrives Thursday" />
              <button className="btn-signal min-h-[48px]"><Sparkles className="h-4 w-4" aria-hidden />Ask Nova</button>
            </form>
            <div className="mt-4 flex flex-wrap gap-2">
              <Link to="/shop" className="btn-primary">Browse the shop</Link>
              <Link to="/shop?on_sale=true" className="btn-ghost">See what's on sale</Link>
            </div>
          </div>
          <div className="grid min-w-0 grid-cols-3 grid-rows-2 gap-2.5" aria-hidden>
            {(sale.data?.items || []).slice(0, 3).map((p, i) => (
              <Link key={p.product_id} to={`/product/${p.product_id}`} tabIndex={-1}
                className={`overflow-hidden rounded-card border border-line bg-canvas ${i === 0 ? 'col-span-2 row-span-2' : ''}`}>
                <img src={imgUrl(p.image_url)} alt="" className="h-full w-full object-cover" />
              </Link>
            ))}
          </div>
        </div>
      </section>

      <section className="page py-10">
        <h2 className="mb-4 text-2xl font-semibold">Shop by category</h2>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {catTiles.map(({ slug, p }) => (
            <Link key={slug} to={`/shop?category=${slug}`} className="card group flex min-w-0 flex-col items-start gap-2 p-2.5 hover:border-ink/40 sm:flex-row sm:items-center sm:gap-3">
              {p ? <img src={imgUrl(p.image_url)} alt="" className="h-12 w-12 shrink-0 rounded-ctl bg-canvas object-cover" /> : <span className="h-12 w-12 shrink-0 rounded-ctl bg-canvas" />}
              <span className="min-w-0 font-medium leading-snug">{CATEGORY_NAMES[slug]}</span>
            </Link>
          ))}
        </div>
      </section>

      <ProductRow title="On sale now" link="/shop?on_sale=true&sort=discount" q={sale} />
      <ProductRow title="New in" link="/shop?sort=newest" q={fresh} />
    </div>
  )
}

function ProductRow({ title, link, q }) {
  return (
    <section className="page py-6">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
        <h2 className="text-2xl font-semibold">{title}</h2>
        <Link to={link} className="text-sm font-semibold underline-offset-4 hover:underline">See all</Link>
      </div>
      {q.loading ? <Spinner /> : q.error ? <ErrorBox error={q.error} onRetry={q.reload} /> : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {q.data.items.map((p) => <ProductCard key={p.product_id} p={p} />)}
        </div>
      )}
    </section>
  )
}

const COLORS = ['Black', 'White', 'Navy', 'Blue', 'Grey', 'Beige', 'Brown', 'Green', 'Red', 'Pink', 'Gold', 'Silver']

export function Catalog() {
  const { t } = useI18n()
  const [sp, setSp] = useSearchParams()
  const [page, setPage] = useState(1)
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [showFilters, setShowFilters] = useState(false)
  const photo = usePhotoSearch()
  const params = Object.fromEntries(sp.entries())
  const key = sp.toString()
  useEffect(() => { setPage(1) }, [key])
  useEffect(() => {
    let off = false
    setLoading(true); setError(null)
    const qs = new URLSearchParams({ ...params, page: String(page), page_size: '24' })
    api(`/products?${qs}`).then((r) => { if (off) return; setTotal(r.total); setItems((prev) => (page === 1 ? r.items : [...prev, ...r.items])) })
      .catch((e) => !off && setError(e)).finally(() => !off && setLoading(false))
    return () => { off = true }
  }, [key, page]) // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k, v) => { const n = new URLSearchParams(sp); v ? n.set(k, v) : n.delete(k); setSp(n) }
  const filters = (
    <div className="flex flex-col gap-5">
      <div>
        <p className="label">{t('category')}</p>
        <div className="flex flex-col gap-1">
          <button className={`rounded-ctl px-2.5 py-1.5 text-start text-sm ${!params.category ? 'bg-ink text-white' : 'hover:bg-canvas'}`} onClick={() => set('category', '')}>{t('all')}</button>
          {Object.entries(CATEGORY_NAMES).map(([slug, n]) => (
            <button key={slug} className={`rounded-ctl px-2.5 py-1.5 text-start text-sm ${params.category === slug ? 'bg-ink text-white' : 'hover:bg-canvas'}`} onClick={() => set('category', slug)}>{n}</button>
          ))}
        </div>
      </div>
      <div>
        <p className="label">{t('price')}</p>
        <div className="grid grid-cols-2 gap-2">
          <input aria-label="Minimum price" className="input" inputMode="decimal" placeholder="Min" defaultValue={params.min_price || ''} onBlur={(e) => set('min_price', e.target.value)} />
          <input aria-label="Maximum price" className="input" inputMode="decimal" placeholder="Max" defaultValue={params.max_price || ''} onBlur={(e) => set('max_price', e.target.value)} />
        </div>
      </div>
      <div>
        <p className="label">{t('color')}</p>
        <div className="flex flex-wrap gap-1.5">
          {COLORS.map((c) => (
            <button key={c} onClick={() => set('color', params.color === c ? '' : c)} aria-pressed={params.color === c}
              className={`chip ${params.color === c ? 'border-ink bg-ink text-white' : ''}`}>{c}</button>
          ))}
        </div>
      </div>
      <div>
        <label className="label" htmlFor="f-size">{t('size')}</label>
        <input id="f-size" className="input" placeholder="e.g. M, 42" defaultValue={params.size || ''} onBlur={(e) => set('size', e.target.value)} />
      </div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={params.on_sale === 'true'} onChange={(e) => set('on_sale', e.target.checked ? 'true' : '')} className="h-4 w-4 accent-signal" />{t('onSale')}</label>
    </div>
  )
  const title = params.q ? `“${params.q}”` : CATEGORY_NAMES[params.category] || 'All products'
  return (
    <div className="page py-6">
      <PageTitle title={title}>
        <div className="flex flex-wrap items-center gap-2">
          {photo.button}
          <button className="btn-ghost btn-sm lg:hidden" onClick={() => setShowFilters(true)}><SlidersHorizontal className="h-4 w-4" />{t('filters')}</button>
          <label className="flex items-center gap-2 text-sm"><span className="text-muted">{t('sortBy')}</span>
            <select className="rounded-ctl border border-line bg-white px-2 py-1.5 text-sm" value={params.sort || 'relevance'} onChange={(e) => set('sort', e.target.value)}>
              <option value="relevance">Best match</option><option value="price_asc">Price: low to high</option><option value="price_desc">Price: high to low</option>
              <option value="rating">Top rated</option><option value="newest">Newest</option><option value="discount">Biggest discount</option>
            </select>
          </label>
        </div>
      </PageTitle>
      {photo.panel}
      <div className="grid gap-6 lg:grid-cols-[220px_1fr]">
        <aside className="hidden lg:block">{filters}</aside>
        {showFilters && (
          <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label={t('filters')}>
            <button className="absolute inset-0 bg-ink/30" aria-label="Close filters" onClick={() => setShowFilters(false)} />
            <div className="absolute inset-y-0 end-0 w-[86%] max-w-sm overflow-y-auto bg-white p-4">
              <div className="mb-4 flex items-center justify-between"><h2 className="text-lg font-semibold">{t('filters')}</h2><button className="p-2" onClick={() => setShowFilters(false)} aria-label="Close"><X className="h-5 w-5" /></button></div>
              {filters}
            </div>
          </div>
        )}
        <div className="min-w-0">
          <p className="mb-3 text-sm text-muted">{total} {t('results')}</p>
          {error && <ErrorBox error={error} />}
          {!loading && !error && !items.length && <Empty title="Nothing matches these filters">Remove a filter or ask Nova to suggest something close.</Empty>}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">
            {items.map((p) => <ProductCard key={p.product_id} p={p} />)}
          </div>
          {loading && <Spinner className="mt-4" />}
          {!loading && items.length < total && <button className="btn-ghost mt-6" onClick={() => setPage((p) => p + 1)}>{t('loadMore')}</button>}
        </div>
      </div>
    </div>
  )
}

export function ProductPage() {
  const { id } = useParams()
  const { t } = useI18n()
  const { user, refreshCart, notify, openChat } = useStore()
  const nav = useNavigate()
  const p = useFetch(`/products/${id}`, [id])
  const rev = useFetch(`/products/${id}/reviews?limit=6`, [id])
  const rel = useFetch(`/products/${id}/related`, [id])
  const [color, setColor] = useState(null)
  const [size, setSize] = useState(null)
  const [qty, setQty] = useState(1)
  const [adding, setAdding] = useState(false)
  const [err, setErr] = useState(null)
  useEffect(() => { setColor(null); setSize(null); setQty(1); window.scrollTo(0, 0) }, [id])
  if (p.loading) return <div className="page py-10"><Spinner /></div>
  if (p.error) return <div className="page py-10"><ErrorBox error={p.error} /></div>
  const d = p.data
  const col = color || d.colors[0]?.name
  const variants = d.variants.filter((v) => v.color === col)
  const v = variants.find((x) => x.size === size) || (variants.length === 1 ? variants[0] : null)
  const add = async () => {
    if (!user) return nav('/login')
    if (!v) return setErr('Choose a size first.')
    setAdding(true); setErr(null)
    try { await api('/cart/items', { method: 'POST', body: { variant_id: v.variant_id, quantity: qty } }); refreshCart(); notify(t('added')) }
    catch (e) { setErr(e.message) } finally { setAdding(false) }
  }
  const img = variants[0]?.image_url || d.image_url
  return (
    <div className="page py-6">
      <nav className="mb-4 text-sm text-muted" aria-label="Breadcrumb"><Link to="/shop" className="hover:text-ink">{t('shop')}</Link> / <Link to={`/shop?category=${d.category_slug}`} className="hover:text-ink">{d.category}</Link></nav>
      <div className="grid gap-8 lg:grid-cols-2">
        <div className="min-w-0">
          <div className="overflow-hidden rounded-card border border-line bg-white"><img src={imgUrl(img)} alt={`${d.name}, illustrative image`} className="aspect-square w-full object-cover" /></div>
          <p className="mt-2 text-[12px] text-muted">Illustrative image generated for this demo, not a product photo.</p>
        </div>
        <div className="flex min-w-0 flex-col gap-5">
          <div>
            <h1 className="text-2xl font-semibold sm:text-3xl">{d.name}</h1>
            <div className="mt-2 flex flex-wrap items-center gap-3"><Price price={d.price} original={d.original_price} className="text-xl" /><Stars rating={d.rating} count={d.review_count} />{d.on_sale && <span className="badge-sale">-{Math.round(d.discount_pct)}%</span>}</div>
          </div>
          <div>
            <p className="label">{t('color')}: <span className="font-normal text-muted">{col}</span></p>
            <div className="flex flex-wrap gap-2">
              {d.colors.map((c) => (
                <button key={c.name} onClick={() => { setColor(c.name); setSize(null) }} aria-pressed={col === c.name} aria-label={c.name}
                  className={`h-9 w-9 rounded-full border-2 ${col === c.name ? 'border-ink ring-2 ring-ink/20 ring-offset-2' : 'border-line'}`} style={{ background: c.hex }} />
              ))}
            </div>
          </div>
          <div>
            <p className="label">{t('size')}</p>
            <div className="flex flex-wrap gap-2">
              {variants.map((x) => (
                <button key={x.variant_id} onClick={() => setSize(x.size)} disabled={x.available <= 0} aria-pressed={v?.variant_id === x.variant_id}
                  className={`min-w-[52px] rounded-ctl border px-3 py-2 text-sm font-medium ${v?.variant_id === x.variant_id ? 'border-ink bg-ink text-white' : 'border-line bg-white hover:border-ink/40'} disabled:cursor-not-allowed disabled:text-muted/50 disabled:line-through`}>
                  {x.size}
                </button>
              ))}
            </div>
            {v && <p className="mt-2 text-[13px] text-muted">{v.available > 0 ? (v.available <= 3 ? `Only ${v.available} left` : 'In stock') : t('outOfStock')}</p>}
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <label className="w-24"><span className="label">{t('qty')}</span>
              <select className="input" value={qty} onChange={(e) => setQty(Number(e.target.value))}>{[1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}</select>
            </label>
            <button className="btn-signal min-h-[46px] flex-1 sm:flex-none sm:px-8" onClick={add} disabled={adding || (v && v.available <= 0)}>{t('addToCart')}</button>
            <button className="btn-ghost min-h-[46px]" onClick={() => user ? openChat(`Can product ${d.product_id} (${d.name}) arrive by this Friday? What sizes do you have?`) : nav('/login')}>Ask Nova about this</button>
          </div>
          <ErrorBox error={err} />
          {d.final_sale && <p className="rounded-ctl bg-warn-soft px-3 py-2 text-sm text-warn">Final sale: this item can't be returned unless it arrives damaged or incorrect.</p>}
          <div>
            <h2 className="mb-1.5 text-lg font-semibold">Details</h2>
            <p className="max-w-prose text-[15px] text-ink">{d.description}</p>
            <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
              {Object.entries(d.specs).filter(([k]) => k !== 'final_sale').map(([k, val]) => (
                <div key={k} className="contents"><dt className="capitalize text-muted">{k.replaceAll('_', ' ')}</dt><dd className="min-w-0">{Array.isArray(val) ? val.join(', ') : String(val)}</dd></div>
              ))}
              <dt className="text-muted">Ships from</dt><dd>{d.ships_from}</dd>
            </dl>
          </div>
        </div>
      </div>
      <section className="mt-10">
        <h2 className="mb-3 text-xl font-semibold">{t('reviews')}</h2>
        {rev.data && (
          <div className="grid gap-3 md:grid-cols-2">
            {rev.data.reviews.map((r, i) => (
              <article key={i} className="card p-4">
                <div className="flex flex-wrap items-center justify-between gap-2"><p className="font-semibold">{r.title}</p><Stars rating={r.rating} /></div>
                <p className="mt-1 text-sm" dir="auto">{r.body}</p>
                <p className="mt-2 text-[12px] text-muted">{r.author}, {r.date}</p>
              </article>
            ))}
          </div>
        )}
      </section>
      {rel.data && (
        <>
          <section className="mt-10"><h2 className="mb-3 text-xl font-semibold">Similar items</h2>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{rel.data.similar.map((x) => <ProductCard key={x.product_id} p={x} />)}</div></section>
          {rel.data.complementary.length > 0 && <section className="mt-10"><h2 className="mb-3 text-xl font-semibold">Goes well with</h2>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{rel.data.complementary.map((x) => <ProductCard key={x.product_id} p={x} />)}</div></section>}
        </>
      )}
    </div>
  )
}

export function Login() {
  const { login } = useStore()
  const nav = useNavigate()
  const [email, setEmail] = useState('lea@demo.novaship.io')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setErr(null)
    try { const u = await login(email, password); nav(u.role === 'customer' ? '/' : '/admin') } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }
  const demo = [['lea', 'Lea (Beirut, orders in progress)'], ['karim', 'Karim (Jounieh, Arabizi)'], ['sophie', 'Sophie (Paris, delayed parcel)'], ['omar', 'Omar (Dubai)'], ['maya', 'Maya (Tripoli, new customer)']]
  return (
    <div className="page grid gap-8 py-10 md:grid-cols-2">
      <form onSubmit={submit} className="card flex flex-col gap-4 p-6">
        <h1 className="text-2xl font-semibold">Sign in</h1>
        <div><label className="label" htmlFor="email">Email</label><input id="email" type="email" autoComplete="email" className="input" value={email} onChange={(e) => setEmail(e.target.value)} required /></div>
        <div><label className="label" htmlFor="pw">Password</label><input id="pw" type="password" autoComplete="current-password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} required /></div>
        <ErrorBox error={err} />
        <button className="btn-primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
      <div className="flex min-w-0 flex-col gap-3">
        <h2 className="text-lg font-semibold">Demo accounts</h2>
        <p className="text-sm text-muted">All demo accounts use the password shown in the README. Pick one to fill the email.</p>
        <div className="flex flex-col gap-2">
          {demo.map(([k, label]) => <button key={k} type="button" className="btn-ghost justify-start text-start" onClick={() => setEmail(`${k}@demo.novaship.io`)}>{label}</button>)}
          <button type="button" className="btn-ghost justify-start" onClick={() => setEmail('admin@novaship.io')}>Admin</button>
          <button type="button" className="btn-ghost justify-start" onClick={() => setEmail('support@novaship.io')}>Support employee</button>
        </div>
      </div>
    </div>
  )
}

export function AssistantPage() {
  return (
    <div className="page py-4">
      <div className="card flex h-[calc(100dvh-9.5rem)] min-h-[480px] flex-col overflow-hidden"><ChatView variant="page" /></div>
    </div>
  )
}
