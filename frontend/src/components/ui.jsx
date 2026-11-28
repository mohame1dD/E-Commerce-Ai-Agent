import { AlertCircle, Check, Loader2, MapPin, Package, Star, Truck, Warehouse } from 'lucide-react'
import { Link } from 'react-router-dom'
import { fmtDate, fmtDateTime, imgUrl, money } from '../lib/api'
import { useI18n } from '../lib/i18n'

export function Spinner({ label, className = '' }) {
  return (
    <div role="status" className={`flex items-center gap-2 text-sm text-muted ${className}`}>
      <Loader2 className="h-4 w-4 shrink-0 animate-spin" aria-hidden /> <span>{label || 'Loading'}</span>
    </div>
  )
}

export function ErrorBox({ error, onRetry }) {
  if (!error) return null
  return (
    <div role="alert" className="flex flex-wrap items-start gap-2 rounded-ctl border border-danger/30 bg-danger-soft px-3 py-2.5 text-sm text-danger">
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <span className="min-w-0 flex-1">{typeof error === 'string' ? error : error.message}</span>
      {onRetry && <button className="font-semibold underline" onClick={onRetry}>Try again</button>}
    </div>
  )
}

export function Empty({ title, children, action }) {
  return (
    <div className="card flex flex-col items-start gap-3 p-6 sm:p-8">
      <h3 className="text-lg font-semibold">{title}</h3>
      {children && <div className="max-w-prose text-muted">{children}</div>}
      {action}
    </div>
  )
}

export function Price({ price, original, className = '' }) {
  const sale = original != null && original > price
  return (
    <span className={`inline-flex flex-wrap items-baseline gap-x-2 ${className}`}>
      <span className={`font-semibold ${sale ? 'text-signal' : 'text-ink'}`}>{money(price)}</span>
      {sale && <s className="text-[13px] text-muted">{money(original)}</s>}
    </span>
  )
}

export function Stars({ rating, count }) {
  return (
    <span className="inline-flex items-center gap-1 text-[13px] text-muted" aria-label={`Rated ${rating} out of 5`}>
      <Star className="h-3.5 w-3.5 fill-ink text-ink" aria-hidden />
      <span className="font-medium text-ink">{Number(rating).toFixed(1)}</span>
      {count != null && <span>({count})</span>}
    </span>
  )
}

const PILL = {
  delivered: 'bg-harbor-soft text-harbor-dark', out_for_delivery: 'bg-harbor-soft text-harbor-dark',
  cancelled: 'bg-canvas text-muted', returned: 'bg-canvas text-muted', delivery_failed: 'bg-danger-soft text-danger',
  open: 'bg-signal-soft text-signal-dark', pending: 'bg-warn-soft text-warn', resolved: 'bg-harbor-soft text-harbor-dark', closed: 'bg-canvas text-muted',
  approved: 'bg-harbor-soft text-harbor-dark', draft: 'bg-warn-soft text-warn', inactive: 'bg-canvas text-muted',
  requested: 'bg-warn-soft text-warn',
}
export function StatusPill({ status, label }) {
  const { status: tr } = useI18n()
  return <span className={`inline-flex max-w-full items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${PILL[status] || 'bg-ink/5 text-ink'}`}>{label || tr(status)}</span>
}

export function ProductCard({ p, position, compact = false, action }) {
  return (
    <article className="card group flex min-w-0 flex-col overflow-hidden">
      <Link to={`/product/${p.product_id}`} className="relative block aspect-square bg-canvas" aria-label={p.name}>
        <img src={imgUrl(p.image_url)} alt={`${p.name} (illustrative image)`} loading="lazy" className="h-full w-full object-cover" />
        <span className="absolute start-2 top-2 flex flex-wrap gap-1">
          {position != null && <span className="rounded-md bg-ink px-1.5 py-0.5 text-[11px] font-semibold text-white">#{position}</span>}
          {p.on_sale && <span className="badge-sale">-{Math.round(p.discount_pct)}%</span>}
        </span>
      </Link>
      <div className={`flex min-w-0 flex-1 flex-col gap-1.5 ${compact ? 'p-2.5' : 'p-3'}`}>
        <Link to={`/product/${p.product_id}`} className={`line-clamp-2 font-medium leading-snug hover:underline ${compact ? 'text-[13px]' : 'text-sm'}`} title={p.name}>
          {p.name}
        </Link>
        <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
          <Price price={p.price} original={p.original_price} className={compact ? 'text-[13px]' : 'text-sm'} />
          <Stars rating={p.rating} count={compact ? undefined : p.review_count} />
        </div>
        {p.colors?.length > 0 && (
          <div className="flex flex-wrap items-center gap-1" aria-label="Available colours">
            {p.colors.slice(0, 6).map((c) => (
              <span key={c.name} title={c.name} className="h-3.5 w-3.5 rounded-full border border-ink/20" style={{ background: c.hex }} />
            ))}
          </div>
        )}
        {p.delivery && (
          <p className="text-[12px] text-harbor-dark">
            Est. by {fmtDate(p.delivery.estimated_arrival_by)}
          </p>
        )}
        {!p.in_stock && <p className="text-[12px] font-medium text-danger">Out of stock</p>}
        {action && <div className="mt-auto pt-1.5">{action}</div>}
      </div>
    </article>
  )
}

export function Ticket({ children, className = '' }) {
  return <div className={`ticket ${className}`}>{children}</div>
}
export const TicketTear = () => <div className="ticket-tear" aria-hidden />

export function RouteLine({ from, to, estimate, slot }) {
  const { t } = useI18n()
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 text-sm">
      <span className="inline-flex min-w-0 items-center gap-1.5"><Warehouse className="h-4 w-4 shrink-0 text-muted" aria-hidden />{from || 'NovaShip'}</span>
      <span className="hidden h-px min-w-[24px] flex-1 border-t-2 border-dotted border-ink/25 sm:block" aria-hidden />
      <span className="inline-flex min-w-0 items-center gap-1.5"><MapPin className="h-4 w-4 shrink-0 text-signal" aria-hidden />{to}</span>
      <span className="basis-full" />
      {slot ? (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-harbor-soft px-2.5 py-1 text-[13px] font-semibold text-harbor-dark">
          <Check className="h-3.5 w-3.5" aria-hidden />{t('confirmedSlot')}: {fmtDate(slot.date)} {slot.window}
        </span>
      ) : estimate ? (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-canvas px-2.5 py-1 text-[13px] font-medium text-ink">
          <Truck className="h-3.5 w-3.5" aria-hidden />{t('estimated')}: {fmtDate(estimate.from)} to {fmtDate(estimate.to)}
        </span>
      ) : null}
    </div>
  )
}

export function Timeline({ events = [], current }) {
  const { status: tr } = useI18n()
  const list = [...events].reverse()
  return (
    <ol className="relative ms-2 border-s-2 border-line ps-5">
      {list.map((e, i) => (
        <li key={i} className="relative pb-4 last:pb-0">
          <span className={`absolute -start-[29px] top-1 flex h-4 w-4 items-center justify-center rounded-full border-2 ${e.is_exception ? 'border-danger bg-danger-soft' : i === 0 ? 'border-harbor bg-harbor' : 'border-line bg-white'}`} aria-hidden />
          <p className={`text-sm font-semibold ${e.is_exception ? 'text-danger' : ''}`}>{tr(e.status)}</p>
          <p className="text-[13px] text-muted">{e.description}</p>
          <p className="text-[12px] text-muted">{fmtDateTime(e.at)}{e.location ? `, ${e.location}` : ''}</p>
        </li>
      ))}
      {!list.length && <li className="text-sm text-muted">{tr(current)}</li>}
    </ol>
  )
}

export function SlotPicker({ slots = [], selected, onSelect, disabled }) {
  const byDate = slots.reduce((acc, s) => { (acc[s.date] ||= []).push(s); return acc }, {})
  return (
    <div className="flex flex-col gap-3">
      {Object.entries(byDate).map(([date, list]) => (
        <div key={date} className="min-w-0">
          <p className="mb-1.5 text-sm font-semibold">{fmtDate(date, undefined, { weekday: 'long', day: 'numeric', month: 'short' })}</p>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {list.map((s) => (
              <button key={s.slot_id} type="button" disabled={disabled} onClick={() => onSelect?.(s)} aria-pressed={selected === s.slot_id}
                className={`min-w-0 rounded-ctl border px-2 py-2 text-start text-[13px] transition-colors ${selected === s.slot_id ? 'border-harbor bg-harbor-soft text-harbor-dark' : 'border-line bg-white hover:border-ink/40'}`}>
                <span className="block font-semibold">{s.window}</span>
                <span className="block text-[12px] text-muted">{s.remaining_capacity} left</span>
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

export function Totals({ v }) {
  const { t } = useI18n()
  return (
    <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 text-sm">
      <dt className="text-muted">{t('subtotal')}</dt><dd className="text-end">{money(v.subtotal)}</dd>
      {v.discount > 0 && (<><dt className="text-muted">{t('discount')}{v.promo_code || v.promo?.code ? ` (${v.promo_code || v.promo?.code})` : ''}</dt><dd className="text-end text-signal">-{money(v.discount)}</dd></>)}
      {v.shipping_fee != null && (<><dt className="text-muted">{t('shipping')}</dt><dd className="text-end">{v.shipping_fee === 0 ? t('free') : money(v.shipping_fee)}</dd></>)}
      <dt className="pt-1.5 font-semibold">{t('total')}</dt><dd className="pt-1.5 text-end text-base font-semibold">{money(v.total)}</dd>
    </dl>
  )
}

export function PageTitle({ title, children }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <h1 className="min-w-0 text-2xl font-semibold sm:text-3xl">{title}</h1>
      {children}
    </div>
  )
}

export function OrderItemRow({ i }) {
  return (
    <div className="flex min-w-0 items-center gap-3">
      <img src={imgUrl(i.image_url)} alt="" className="h-14 w-14 shrink-0 rounded-ctl border border-line bg-canvas object-cover" />
      <div className="min-w-0 flex-1">
        <p className="line-clamp-2 text-sm font-medium">{i.name}</p>
        <p className="text-[13px] text-muted">{i.size} / {i.color} × {i.quantity}</p>
      </div>
      <span className="shrink-0 text-sm font-medium">{money(i.line_total)}</span>
    </div>
  )
}

export const PackageIcon = Package
