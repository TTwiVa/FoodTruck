import { Link, NavLink, Outlet, Route, Routes, useLocation } from 'react-router'
import { AdminBusiness, AdminLayout, AdminLogin, AdminMenus, AdminQueue, WalkIn } from './pages/Admin'
import { AdminHistory, AdminSettings } from './pages/Operations'
import { CustomerLookup, CustomerMenu, CustomerOrder } from './pages/Customer'

function Shell() {
  const { pathname } = useLocation()
  const admin = pathname === '/admin' || pathname.startsWith('/admin/')
  return <>
    <header className="masthead"><div className="wrap bar">
      <Link to="/" className="brand"><span className="brand-mark" aria-hidden="true">F</span>FoodTruck</Link>
      <nav aria-label={admin ? '공개 메뉴' : '손님 메뉴'}>
        {admin ? <NavLink to="/" end>손님 메뉴</NavLink> : <>
          <NavLink to="/" end>메뉴</NavLink>
          <NavLink to="/lookup">번호 조회</NavLink>
        </>}
      </nav>
    </div></header>
    <main className={'wrap content ' + (admin ? 'operator' : 'customer')}><Outlet /></main>
    <footer className="wrap foot">{!admin && <Link to="/admin">운영자 화면</Link>}</footer>
  </>
}

export default function App() {
  return <Routes>
    <Route element={<Shell />}>
      <Route index element={<CustomerMenu />} />
      <Route path="lookup" element={<CustomerLookup />} />
      <Route path="orders/:publicId" element={<CustomerOrder />} />
      <Route path="admin/login" element={<AdminLogin />} />
      <Route path="admin" element={<AdminLayout />}>
        <Route index element={<AdminQueue />} />
        <Route path="new-order" element={<WalkIn />} />
        <Route path="menus" element={<AdminMenus />} />
        <Route path="business" element={<AdminBusiness />} />
        <Route path="history" element={<AdminHistory />} />
        <Route path="settings" element={<AdminSettings />} />
      </Route>
      <Route path="*" element={<h1>페이지를 찾을 수 없습니다.</h1>} />
    </Route>
  </Routes>
}
