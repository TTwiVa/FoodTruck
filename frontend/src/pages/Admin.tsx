import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { api, ApiError, errorText } from '../api/client'
import OrderBuilder from '../components/OrderBuilder'
import { cookingLabels, money, Notice, orderNumber, paymentLabels, Pill, QueryStatus, time } from '../components/ui'
import { useQuery } from '../hooks/useQuery'
import type { AdminOrder, Business, Catalog, Cooking, Menu, MenuInput } from '../types/ordering'
import { readCatalog } from './Customer'

const readAdminCatalog = (signal: AbortSignal) => readCatalog(signal, true)
const readOrders = (signal: AbortSignal) => api<{ session_id: number | null; items: AdminOrder[] }>('/admin/orders', { signal })
const readSession = (signal: AbortSignal) => api<{ authenticated: boolean }>('/admin/me', { signal })

const links = [['/admin', '주문 대기열'], ['/admin/new-order', '현장 주문'],
  ['/admin/menus', '메뉴·재고'], ['/admin/business', '영업 관리']] as const

export function AdminLogin() {
  const [password, setPassword] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const navigate = useNavigate()

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (lock.current) return
    lock.current = true
    setBusy(true)
    setMessage('')
    try {
      await api('/admin/login', { method: 'POST', body: { password } })
      setPassword('')
      navigate('/admin', { replace: true })
    } catch (failure) {
      setMessage(failure instanceof ApiError && failure.status === 401
        ? '비밀번호를 확인해 주세요.' : errorText(failure))
    } finally { lock.current = false; setBusy(false) }
  }

  return <form className="panel compact form-grid login-panel" onSubmit={login}>
    <div><p className="kicker">FoodTruck 운영</p><h1>관리자 로그인</h1></div>
    <label>관리자 비밀번호<input type="password" autoComplete="current-password" required maxLength={256}
      value={password} onChange={event => setPassword(event.target.value)} disabled={busy} /></label>
    {message && <Notice warning>{message}</Notice>}
    <button disabled={busy}>{busy ? '로그인 중…' : '로그인'}</button>
    <Link to="/">손님 메뉴로 이동</Link>
  </form>
}

function AdminGate() {
  const auth = useQuery(readSession)
  const [expired, setExpired] = useState(false)
  const [logoutError, setLogoutError] = useState('')
  const [loggingOut, setLoggingOut] = useState(false)
  const logoutLock = useRef(false)
  useEffect(() => {
    const onExpired = () => setExpired(true)
    window.addEventListener('foodtruck:session-expired', onExpired)
    return () => window.removeEventListener('foodtruck:session-expired', onExpired)
  }, [])

  async function logout() {
    if (logoutLock.current) return
    logoutLock.current = true
    setLoggingOut(true)
    setLogoutError('')
    try {
      await api('/admin/logout', { method: 'POST' })
      setExpired(true)
    } catch (error) { setLogoutError(errorText(error)) }
    finally { logoutLock.current = false; setLoggingOut(false) }
  }

  if (expired || (auth.error instanceof ApiError && auth.error.status === 401)) {
    return <Navigate to="/admin/login" replace />
  }
  if (!auth.data?.authenticated) return <QueryStatus query={auth} />
  return <>
    <header className="admin-nav">
      <nav aria-label="운영 메뉴">{links.map(([path, title]) =>
        <NavLink to={path} key={path} end>{title}</NavLink>)}</nav>
      <button className="secondary" onClick={() => void logout()} disabled={loggingOut}>로그아웃</button>
    </header>
    {logoutError && <Notice warning>{logoutError}</Notice>}
    <Outlet />
  </>
}

export function AdminLayout() {
  const { pathname } = useLocation()
  return <AdminGate key={pathname} />
}

const filters = ['todo', 'RECEIVED', 'COOKING', 'COMPLETED', 'CANCELLED', 'all'] as const
type Filter = typeof filters[number]

export function AdminQueue() {
  const query = useQuery(readOrders)
  const [filter, setFilter] = useState<Filter>('todo')
  const [cancelling, setCancelling] = useState<AdminOrder | null>(null)
  const [reason, setReason] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const orders = query.data?.items ?? []
  const visible = orders.filter(order => {
    if (filter === 'all') return true
    if (filter === 'todo') return order.status !== 'CANCELLED' && order.payment_status === 'UNPAID'
    return filter === order.status
  }).sort((a, b) => a.order_number - b.order_number)

  async function change(order: AdminOrder, status?: Cooking) {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    setMessage('')
    try {
      if (status) await api('/admin/orders/' + order.id + '/status', {
        method: 'PATCH', body: { status, expected_version: order.version },
      })
      else await api('/admin/orders/' + order.id + '/cancel', {
        method: 'POST', body: { reason: reason.trim(), expected_version: order.version },
      })
      setCancelling(null)
      setReason('')
      query.refresh()
    } catch (error) {
      setMessage(errorText(error))
      if (error instanceof ApiError && error.status === 409) {
        setCancelling(null)
        query.refresh()
      }
    } finally { lock.current = false; setBusy(false) }
  }

  return <>
    <div className="page-heading"><div><p className="kicker">운영자</p><h1>통합 주문 대기열</h1></div>
      <div className="actions"><button className="secondary" onClick={query.refresh}>목록 새로고침</button>
        <Link className="button" to="/admin/new-order">현장 주문</Link></div></div>
    <p className="muted">{query.data?.session_id ? '영업 ' + query.data.session_id + '회차' : '현장·모바일 주문'}{query.updatedAt && ' · 갱신 ' + time(query.updatedAt)}</p>
    <div className="filters" aria-label="주문 상태 필터">
      {filters.map(item => <button key={item} type="button" aria-pressed={filter === item}
        className={filter === item ? '' : 'secondary'}
        onClick={() => setFilter(item)}>{item === 'todo' ? '처리할 주문' : item === 'all' ? '전체' : cookingLabels[item]}</button>)}
    </div>
    <QueryStatus query={query} />
    {message && <Notice warning>{message}</Notice>}
    {query.data && !visible.length && <Notice>{query.data.session_id ? '해당 상태의 주문이 없습니다.' : '현재 영업 중인 회차가 없습니다.'}</Notice>}
    <section className="queue" aria-label="주문 목록">
      {visible.map(order => <article className="panel queue-card" key={order.id} aria-label={orderNumber(order.order_number) + '번 주문'}>
        <div className="spread"><h2>{orderNumber(order.order_number)}번</h2>
          <Pill>{order.source === 'MOBILE' ? '모바일' : '현장'}</Pill></div>
        <p className="muted">접수 {time(order.created_at)}</p>
        <div className="actions"><Pill tone={order.status === 'CANCELLED' ? 'red' : 'green'}>{cookingLabels[order.status]}</Pill>
          <Pill>{paymentLabels[order.payment_status]}</Pill></div>
        <ul className="line-items">{order.items.map((item, i) => <li key={i}>
          {item.menu_name} × {item.quantity} <small>{item.unit_label}</small></li>)}</ul>
        <div className="spread total"><span>합계</span><strong>{money(order.total_price)}</strong></div>
        <div className="actions">
          {order.status === 'RECEIVED' && <button disabled={busy} onClick={() => void change(order, 'COOKING')}>조리 시작</button>}
          {order.status === 'COOKING' && <button disabled={busy} onClick={() => void change(order, 'COMPLETED')}>조리 완료</button>}
          {order.status !== 'CANCELLED' && order.payment_status === 'UNPAID' &&
            <button className="secondary danger" disabled={busy} onClick={() => {
              setCancelling(order); setReason(''); setMessage('')
            }}>주문 취소</button>}
        </div>
        {cancelling?.id === order.id && <form className="form-grid cancel-form" onSubmit={event => {
          event.preventDefault()
          if (reason.trim()) void change(cancelling)
        }}>
          <p>{orderNumber(order.order_number)}번 주문을 취소하시겠어요?</p>
          <label>취소 사유<input autoFocus value={reason} maxLength={500} required disabled={busy}
            onChange={event => setReason(event.target.value)} /></label>
          <div className="actions"><button className="danger-fill" disabled={busy || !reason.trim()}>취소 확인</button>
            <button className="secondary" type="button" disabled={busy} onClick={() => setCancelling(null)}>돌아가기</button></div>
        </form>}
      </article>)}
    </section>
  </>
}

export function WalkIn() {
  const query = useQuery(readAdminCatalog)
  const catalog = query.data?.catalog
  return <>
    <div className="page-heading"><div><p className="kicker">운영자</p><h1>현장 주문</h1></div>
      <button className="secondary" onClick={query.refresh}>재고 새로고침</button></div>
    <QueryStatus query={query} />
    {query.data && query.data.business.status !== 'OPEN' && <Notice>영업 시작 후 주문을 받을 수 있습니다.</Notice>}
    <OrderBuilder catalog={catalog && { ...catalog, items: catalog.items.filter(menu => menu.active) }}
      channel="walk-in" available={query.data?.business.status === 'OPEN' && !query.error} refresh={query.refresh} />
  </>
}

function MenuEditor({ menu, onSave }: { menu?: Menu; onSave: (input: MenuInput) => Promise<boolean> }) {
  const [saving, setSaving] = useState(false)
  const lock = useRef(false)
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (lock.current) return
    const form = event.currentTarget
    const data = new FormData(form)
    lock.current = true
    setSaving(true)
    try {
      const success = await onSave({
        name: String(data.get('name')).trim(), unit_label: String(data.get('unit')).trim(),
        price: Number(data.get('price')), display_order: Number(data.get('position')), active: data.has('active'),
      })
      if (success && !menu) form.reset()
    } finally { setSaving(false); lock.current = false }
  }

  return <form className="form-grid" onSubmit={save}>
    <fieldset disabled={saving} className="form-grid">
      <div className="form-columns">
        <label>메뉴 이름<input name="name" required maxLength={120} defaultValue={menu?.name} /></label>
        <label>판매 단위<input name="unit" required maxLength={120} defaultValue={menu?.unit_label} /></label>
        <label>가격 (원)<input name="price" type="number" inputMode="numeric" required min={0}
          max={1000000000} defaultValue={menu?.price} /></label>
        <label>표시 순서<input name="position" type="number" inputMode="numeric" required min={0}
          max={1000000000} defaultValue={menu?.display_order ?? 0} /></label>
      </div>
      <label className="check"><input name="active" type="checkbox" defaultChecked={menu?.active ?? true} />판매 목록에 표시</label>
      <button>{saving ? '저장 중…' : menu ? '메뉴 저장' : '메뉴 추가'}</button>
    </fieldset>
  </form>
}

function InventoryEditor({ menu, save }: { menu: Menu; save: (body: object) => Promise<boolean> }) {
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (lock.current) return
    const form = event.currentTarget
    const data = new FormData(form)
    lock.current = true
    setBusy(true)
    try {
      const success = await save({
        delta: Number(data.get('delta')), reason: String(data.get('reason')).trim(),
        manual_sold_out: data.has('sold'), expected_version: menu.inventory_version,
      })
      if (success) form.reset()
    } finally { lock.current = false; setBusy(false) }
  }

  return <form className="inventory form-grid" onSubmit={submit}>
    <h3>현재 재고 {menu.remaining_quantity}개</h3>
    <fieldset disabled={busy} className="form-grid">
      <div className="form-columns">
        <label>재고 증감<input name="delta" type="number" required min={-1000000000}
          max={1000000000} defaultValue={0} /></label>
        <label>조정 사유<input name="reason" required maxLength={500} /></label>
      </div>
      <label className="check"><input name="sold" type="checkbox" defaultChecked={Boolean(menu.manual_sold_out)} />수동 품절 처리</label>
      <button className="secondary">{busy ? '적용 중…' : '재고 적용'}</button>
    </fieldset>
  </form>
}

export function AdminMenus() {
  const query = useQuery(readAdminCatalog)
  const [feedback, setFeedback] = useState<{ text: string; error: boolean }>()
  async function mutate(path: string, method: 'POST' | 'PATCH', body: object) {
    setFeedback(undefined)
    try {
      await api(path, { method, body })
      setFeedback({ text: '저장했습니다.', error: false })
      return true
    } catch (error) {
      setFeedback({ text: errorText(error), error: true })
      return false
    } finally { query.refresh() }
  }

  return <>
    <div className="page-heading"><div><p className="kicker">운영자</p><h1>메뉴·재고 관리</h1></div>
      <button className="secondary" onClick={query.refresh}>새로고침</button></div>
    <QueryStatus query={query} />
    {feedback && <Notice warning={feedback.error}>{feedback.text}</Notice>}
    <section className="panel add-menu"><h2>새 메뉴</h2>
      <MenuEditor onSave={input => mutate('/admin/menus', 'POST', input)} /></section>
    <section className="queue" aria-label="등록 메뉴">
      {query.data?.catalog.items.map(menu => <article key={menu.id} className="panel" aria-label={menu.name + ' 관리'}>
        <div className="spread"><h2>{menu.name}</h2><Pill tone={menu.active ? 'green' : ''}>{menu.active ? '판매 활성' : '비활성'}</Pill></div>
        <MenuEditor key={menu.version} menu={menu} onSave={input =>
          mutate('/admin/menus/' + menu.id, 'PATCH', { ...input, expected_version: menu.version })} />
        {query.data?.business.status === 'OPEN' && menu.inventory_version != null
          ? <InventoryEditor key={menu.inventory_version} menu={menu}
            save={body => mutate('/admin/inventory/' + menu.id, 'PATCH', body)} />
          : <p className="muted">{menu.remaining_quantity != null ? '현재 재고 ' + menu.remaining_quantity + '개' : '현재 회차에 재고가 없습니다.'}</p>}
      </article>)}
    </section>
  </>
}

function StartBusiness({ catalog, open, busy }: { catalog: Catalog; open: (body: object) => Promise<void>; busy: boolean }) {
  const enabled = catalog.items.filter(menu => menu.active)
  if (!enabled.length) return <Notice>영업을 시작하려면 <Link to="/admin/menus">판매 메뉴</Link>를 추가해 주세요.</Notice>
  return <form className="panel compact form-grid" onSubmit={event => {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    void open({ inventory: enabled.map(menu => ({ menu_id: menu.id, quantity: Number(data.get(String(menu.id))) })) })
  }}>
    <h2>초기 재고 입력</h2>
    <fieldset disabled={busy} className="form-grid">
      {enabled.map(menu => <label key={menu.id}>{menu.name} 초기 재고
        <input name={String(menu.id)} type="number" min={0} max={1000000000} inputMode="numeric" required />
      </label>)}
      <button>영업 시작</button>
    </fieldset>
  </form>
}

export function AdminBusiness() {
  const query = useQuery(readAdminCatalog)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const lock = useRef(false)
  const business: Business | undefined = query.data?.business
  async function change(path: string, method: 'POST' | 'PATCH', body: object) {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    setMessage('')
    try { await api(path, { method, body }) }
    catch (error) { setMessage(errorText(error)) }
    finally { query.refresh(); setBusy(false); lock.current = false }
  }

  return <>
    <div className="page-heading"><div><p className="kicker">운영자</p><h1>영업 관리</h1></div>
      <button className="secondary" onClick={query.refresh}>상태 새로고침</button></div>
    <QueryStatus query={query} />
    {message && <Notice warning>{message}</Notice>}
    {query.data && business && (business.status === 'CLOSED' ?
      <div aria-busy={busy}><StartBusiness catalog={query.data.catalog} busy={busy}
        open={body => change('/admin/business/open', 'POST', body)} /></div>
      : <section className="panel compact">
        <Pill tone="green">{business.status === 'OPEN' ? '영업 중' : '주문 마감'}</Pill>
        <h2>{business.business_date} · {business.session_id}회차</h2>
        <p>모바일 주문 · {business.mobile_enabled ? '받는 중' : '중단'}</p>
        {business.status === 'OPEN' && <button disabled={busy} onClick={() =>
          void change('/admin/business/mobile', 'PATCH', { mobile_enabled: !business.mobile_enabled })}>
          {business.mobile_enabled ? '모바일 주문 중단' : '모바일 주문 재개'}
        </button>}
      </section>)}
  </>
}
