import { NavLink, Route, Routes } from 'react-router'
import StatusPage from './pages/StatusPage'

export default function App() {
  return <main>
    <header>
      <strong>FoodTruck</strong>
      <nav aria-label="화면 선택">
        <NavLink to="/" end>손님</NavLink>
        <NavLink to="/admin">운영자</NavLink>
      </nav>
    </header>
    <Routes>
      <Route path="/" element={<StatusPage title="손님 화면" />} />
      <Route path="/admin" element={<StatusPage title="운영자 화면" />} />
      <Route path="*" element={<h1>페이지를 찾을 수 없습니다.</h1>} />
    </Routes>
  </main>
}
