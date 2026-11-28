import { useState } from 'react'
import { Bell, LayoutDashboard, Menu, MessageCircle, Search, ShoppingBag, User, X } from 'lucide-react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { LANGS, useI18n } from '../lib/i18n'
import { useStore } from '../lib/store'
import { ChatPanel } from './Chat'

export function Logo({ light = false }) {
  return (
    <Link to="/" className="flex shrink-0 items-center gap-2" aria-label="NovaShip home">
      <svg viewBox="0 0 32 32" className="h-8 w-8" aria-hidden><rect width="32" height="32" rx="8" fill={light ? '#fff' : '#172033'} /><path d="M9 22V10l14 12V10" fill="none" stroke="#D6246E" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round" /></svg>
      <span className={`font-display text-xl font-bold tracking-tight ${light ? 'text-white' : 'text-ink'}`}>NovaShip</span>
    </Link>
  )
}

function SearchBox({ className = '' }) {
  const { t } = useI18n()
  const nav = useNavigate()
  const [q, setQ] = useState('')
  return (
    <form role="search" className={`relative min-w-0 ${className}`} onSubmit={(e) => { e.preventDefault(); nav(`/shop?q=${encodeURIComponent(q)}`) }}>
      <Search className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden />
      <label htmlFor="site-search" className="sr-only">{t('search')}</label>
      <input id="site-search" dir="auto" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('search')} className="input ps-9" />
    </form>
  )
}

export function LangSelect({ className = '' }) {
  const { lang, setLang, t } = useI18n()
  return (
    <label className={`inline-flex items-center ${className}`}>
      <span className="sr-only">{t('language')}</span>
      <select value={lang} onChange={(e) => setLang(e.target.value)} className="rounded-ctl border border-line bg-white px-2 py-1.5 text-sm">
        {LANGS.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
      </select>
    </label>
  )
}

const CATS = [['womens-clothing', 'Women'], ['mens-clothing', 'Men'], ['shoes', 'Shoes'], ['bags', 'Bags'], ['accessories', 'Accessories'],
  ['sportswear', 'Sportswear'], ['home', 'Home'], ['electronics-accessories', 'Tech accessories']]

export default function Layout() {
  const { t } = useI18n()
  const { user, logout, cartCount, unread, openChat, toast } = useStore()
  const [menu, setMenu] = useState(false)
  const loc = useLocation()
  const isStaff = user && user.role !== 'customer'
  const iconBtn = 'relative inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-ctl hover:bg-canvas'
  return (
    <div className="flex min-h-[100dvh] flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:start-2 focus:top-2 focus:z-50 focus:rounded-ctl focus:bg-white focus:p-2">Skip to content</a>
      <header className="sticky top-0 z-40 border-b border-line bg-white/95 backdrop-blur">
        <div className="page flex h-16 items-center gap-3">
          <button className={`${iconBtn} lg:hidden`} onClick={() => setMenu(true)} aria-label="Open menu"><Menu className="h-5 w-5" /></button>
          <Logo />
          <SearchBox className="mx-2 hidden flex-1 md:block lg:max-w-md" />
          <nav className="ms-auto hidden items-center gap-1 text-sm font-medium lg:flex" aria-label="Main">
            <NavLink to="/shop" className="rounded-ctl px-3 py-2 hover:bg-canvas">{t('shop')}</NavLink>
            {user?.role === 'customer' && <NavLink to="/orders" className="rounded-ctl px-3 py-2 hover:bg-canvas">{t('orders')}</NavLink>}
            {user?.role === 'customer' && <NavLink to="/support" className="rounded-ctl px-3 py-2 hover:bg-canvas">{t('support')}</NavLink>}
          </nav>
          <div className="ms-auto flex items-center gap-1 lg:ms-2">
            <LangSelect className="hidden sm:inline-flex" />
            {!isStaff && !loc.pathname.startsWith('/assistant') && (
              <button onClick={() => openChat()} className="btn-harbor btn-sm me-1 h-10 w-10 px-0 sm:w-auto sm:px-3" aria-label={t('askNova')}>
                <MessageCircle className="h-4 w-4" aria-hidden /><span className="hidden sm:inline">{t('askNova')}</span>
              </button>
            )}
            {isStaff && <Link to="/admin" className={iconBtn} aria-label={t('admin')}><LayoutDashboard className="h-5 w-5" /></Link>}
            {user?.role === 'customer' && (
              <Link to="/notifications" className={iconBtn} aria-label={`${t('notifications')} (${unread} unread)`}>
                <Bell className="h-5 w-5" />
                {unread > 0 && <span className="absolute end-1 top-1 min-w-[18px] rounded-full bg-signal px-1 text-center text-[11px] font-semibold leading-[18px] text-white">{unread > 9 ? '9+' : unread}</span>}
              </Link>
            )}
            <Link to="/cart" className={iconBtn} aria-label={`${t('cart')} (${cartCount})`}>
              <ShoppingBag className="h-5 w-5" />
              {cartCount > 0 && <span className="absolute end-1 top-1 min-w-[18px] rounded-full bg-ink px-1 text-center text-[11px] font-semibold leading-[18px] text-white">{cartCount}</span>}
            </Link>
            {user ? (
              <Link to={isStaff ? '/admin' : '/profile'} className={`${iconBtn} hidden sm:inline-flex`} aria-label={t('account')}><User className="h-5 w-5" /></Link>
            ) : (
              <Link to="/login" className="btn-primary btn-sm ms-1 h-10 w-10 whitespace-nowrap px-0 sm:w-auto sm:px-3" aria-label={t('signIn')}>
                <User className="h-4 w-4 sm:hidden" aria-hidden /><span className="hidden sm:inline">{t('signIn')}</span>
              </Link>
            )}
          </div>
        </div>
        <div className="page pb-2.5 md:hidden"><SearchBox /></div>
        {loc.pathname.startsWith('/shop') || loc.pathname === '/' ? (
          <nav className="page hidden gap-1 overflow-x-auto pb-2 text-sm lg:flex" aria-label="Categories">
            {CATS.map(([slug, name]) => <Link key={slug} to={`/shop?category=${slug}`} className="shrink-0 rounded-full px-3 py-1 text-muted hover:bg-canvas hover:text-ink">{name}</Link>)}
          </nav>
        ) : null}
      </header>

      {menu && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <button className="absolute inset-0 bg-ink/30" aria-label="Close menu" onClick={() => setMenu(false)} />
          <div className="relative flex h-full w-[86%] max-w-xs flex-col gap-1 overflow-y-auto bg-white p-4" onClick={(e) => e.target.closest('a') && setMenu(false)}>
            <div className="mb-3 flex items-center justify-between"><Logo /><button className={iconBtn} onClick={() => setMenu(false)} aria-label="Close menu"><X className="h-5 w-5" /></button></div>
            <Link to="/shop" className="rounded-ctl px-3 py-2.5 font-medium hover:bg-canvas">{t('shop')}</Link>
            {CATS.map(([slug, name]) => <Link key={slug} to={`/shop?category=${slug}`} className="rounded-ctl px-3 py-2 ps-6 text-muted hover:bg-canvas">{name}</Link>)}
            {user?.role === 'customer' && (<>
              <Link to="/orders" className="rounded-ctl px-3 py-2.5 font-medium hover:bg-canvas">{t('orders')}</Link>
              <Link to="/support" className="rounded-ctl px-3 py-2.5 font-medium hover:bg-canvas">{t('support')}</Link>
              <Link to="/profile" className="rounded-ctl px-3 py-2.5 font-medium hover:bg-canvas">{t('profile')}</Link>
              <Link to="/assistant" className="rounded-ctl px-3 py-2.5 font-medium hover:bg-canvas">{t('askNova')}</Link>
            </>)}
            <LangSelect className="mt-3" />
            {user && <button className="btn-ghost mt-3" onClick={() => { logout(); setMenu(false) }}>{t('signOut')}</button>}
          </div>
        </div>
      )}

      <main id="main" className="flex-1 pb-12">
        <Outlet />
      </main>

      <footer className="border-t border-line bg-white">
        <div className="page grid gap-6 py-8 text-sm text-muted sm:grid-cols-3">
          <div className="flex flex-col gap-2"><Logo /><p>Fashion and home, delivered to a time you choose in Beirut, Dubai and Paris.</p></div>
          <div className="flex flex-col gap-1.5">
            <p className="font-semibold text-ink">Help</p>
            <Link to="/support" className="hover:text-ink">Returns and support</Link>
            <Link to="/orders" className="hover:text-ink">Track an order</Link>
          </div>
          <div className="flex flex-col gap-1.5">
            <p className="font-semibold text-ink">About this demo</p>
            <p>Products, payments and carrier events are simulated. Product images are illustrative.</p>
          </div>
        </div>
      </footer>

      <ChatPanel />
      {toast && (
        <div role="status" className={`fixed bottom-20 start-1/2 z-50 max-w-[90vw] -translate-x-1/2 rounded-ctl px-4 py-2.5 text-sm font-medium text-white shadow-lg rtl:translate-x-1/2 ${toast.kind === 'error' ? 'bg-danger' : 'bg-ink'}`}>{toast.text}</div>
      )}
    </div>
  )
}
