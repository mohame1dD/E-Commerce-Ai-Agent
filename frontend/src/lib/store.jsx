import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, getToken, setToken } from './api'

const Ctx = createContext(null)

export function StoreProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(false)
  const [cartCount, setCartCount] = useState(0)
  const [unread, setUnread] = useState(0)
  const [chatOpen, setChatOpen] = useState(false)
  const [chatSeed, setChatSeed] = useState(null)
  const [toast, setToast] = useState(null)

  const refreshCart = useCallback(async () => {
    if (!getToken()) return setCartCount(0)
    try { const c = await api('/cart'); setCartCount(c.item_count) } catch { /* not a customer */ }
  }, [])
  const refreshNotifications = useCallback(async () => {
    if (!getToken()) return setUnread(0)
    try { const n = await api('/notifications'); setUnread(n.unread) } catch { /* ignore */ }
  }, [])

  useEffect(() => {
    const onUnauth = () => { setToken(null); setUser(null) }
    window.addEventListener('ns:unauthorized', onUnauth)
    ;(async () => {
      if (getToken()) {
        try { setUser(await api('/auth/me')) } catch { setToken(null) }
      }
      setReady(true)
    })()
    return () => window.removeEventListener('ns:unauthorized', onUnauth)
  }, [])

  useEffect(() => {
    if (user?.role !== 'customer') return
    refreshCart(); refreshNotifications()
    const id = setInterval(refreshNotifications, 20000)
    return () => clearInterval(id)
  }, [user, refreshCart, refreshNotifications])

  const login = async (email, password) => {
    const r = await api('/auth/login', { method: 'POST', body: { email, password } })
    setToken(r.token); setUser(r.user)
    return r.user
  }
  const logout = () => { setToken(null); setUser(null); setCartCount(0); setChatOpen(false) }
  const notify = (text, kind = 'ok') => { setToast({ text, kind, id: Date.now() }); setTimeout(() => setToast(null), 3200) }
  const openChat = (seed = null) => { setChatSeed(seed); setChatOpen(true) }

  return (
    <Ctx.Provider value={{ user, ready, login, logout, setUser, cartCount, refreshCart, unread, refreshNotifications,
      chatOpen, setChatOpen, openChat, chatSeed, setChatSeed, toast, notify }}>
      {children}
    </Ctx.Provider>
  )
}

export const useStore = () => useContext(Ctx)
