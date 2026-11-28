import { Link, Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import { Empty, Spinner } from './components/ui'
import { useStore } from './lib/store'
import { AssistantPage, Catalog, Home, Login, ProductPage } from './pages/Shop'
import { CartPage, CheckoutPage } from './pages/Checkout'
import { OrderDetail, OrdersPage } from './pages/Orders'
import { NotificationsPage, ProfilePage, SupportPage, TicketPage } from './pages/Account'
import AdminRoutes from './pages/admin/Admin'

function RequireCustomer({ children }) {
  const { user, ready } = useStore()
  if (!ready) return <div className="page py-10"><Spinner /></div>
  if (!user) return <Navigate to="/login" replace />
  if (user.role !== 'customer') return <Navigate to="/admin" replace />
  return children
}

function NotFound() {
  return <div className="page py-10"><Empty title="Page not found" action={<Link to="/" className="btn-primary">Go home</Link>}>The link may be old or mistyped.</Empty></div>
}

export default function App() {
  const c = (el) => <RequireCustomer>{el}</RequireCustomer>
  return (
    <Routes>
      <Route path="admin/*" element={<AdminRoutes />} />
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="shop" element={<Catalog />} />
        <Route path="product/:id" element={<ProductPage />} />
        <Route path="login" element={<Login />} />
        <Route path="cart" element={<CartPage />} />
        <Route path="checkout" element={c(<CheckoutPage />)} />
        <Route path="orders" element={c(<OrdersPage />)} />
        <Route path="orders/:num" element={c(<OrderDetail />)} />
        <Route path="support" element={c(<SupportPage />)} />
        <Route path="support/:num" element={c(<TicketPage />)} />
        <Route path="profile" element={c(<ProfilePage />)} />
        <Route path="notifications" element={c(<NotificationsPage />)} />
        <Route path="assistant" element={c(<AssistantPage />)} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
