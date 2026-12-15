import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { api, ApiError, errorText } from '../api/client'
import OrderBuilder from '../components/OrderBuilder'
import { cookingLabels, money, Notice, orderNumber, paymentLabels, Pill, QueryStatus, time } from '../components/ui'
import { recentOrders } from '../hooks/useOrder'
import { useQuery } from '../hooks/useQuery'
import type { Business, Catalog, OrderDetail, OrderSummary, SessionOption } from '../types/ordering'

export async function readCatalog(signal: AbortSignal, operator = false) {
  const [catalog, business] = await Promise.all([
    api<Catalog>(operator ? '/admin/menus' : '/menus', { signal }),
    api<Business>('/business/status', { signal }),
  ])
  if (catalog.session_id !== business.session_id) {
    throw new ApiError(409, 'SESSION_CHANGED', '영업 회차가 변경되었습니다. 다시 확인해 주세요.')
  }
  return { catalog, business }
}

export function CustomerMenu() {
  const query = useQuery(readCatalog, 15000)
  const recent = recentOrders()
  const business = query.data?.business
  const open = business?.status === 'OPEN'
  const available = open && business.mobile_enabled && !query.error

  return <>
    <div className="page-heading">
      <div><p className="kicker">모바일 주문</p><h1>오늘의 메뉴</h1></div>
      {business && <Pill tone={available ? 'green' : ''}>
        {open ? (business.mobile_enabled ? '영업 중' : '모바일 주문 중단') : business.status === 'CLOSING' ? '주문 마감' : '영업 종료'}
      </Pill>}
    </div>
    <QueryStatus query={query} />
    <OrderBuilder catalog={query.data?.catalog} channel="mobile"
      available={Boolean(available)} limit={business?.mobile_max_quantity} refresh={query.refresh} />
    {query.updatedAt && <p className="freshness">메뉴 갱신 {time(query.updatedAt)}</p>}
    {!!recent.length && <section className="recent"><h2>최근 주문</h2>
      <div className="actions">{recent.map(item => <Link className="button secondary"
        key={item.public_id} to={'/orders/' + encodeURIComponent(item.public_id)}>
        {orderNumber(item.order_number)}번 주문</Link>)}</div></section>}
  </>
}

const finished = (order: OrderDetail) => order.status === 'CANCELLED' || order.payment_status === 'PAID'

function OrderStatusPage({ id }: { id: string }) {
  const load = useCallback((signal: AbortSignal) => api<OrderDetail>('/orders/' + encodeURIComponent(id), { signal }), [id])
  const query = useQuery(load, 5000, finished)
  const order = query.data

  return <>
    <div className="page-heading"><div><p className="kicker">주문 현황</p><h1>내 주문</h1></div>
      <Link className="button secondary" to="/">메뉴로 돌아가기</Link></div>
    <QueryStatus query={query} />
    {order && <div className="details-grid">
      <section className="panel order-ticket" aria-live="polite">
        <p>주문 번호</p><p className="order-number">{orderNumber(order.order_number)}</p>
        <Pill tone={order.status === 'CANCELLED' ? 'red' : 'green'}>
          {order.status === 'RECEIVED' ? '운영자 확인 대기' : cookingLabels[order.status]}
        </Pill>
        <p className="muted">결제 상태 · {paymentLabels[order.payment_status]}</p>
        {order.status === 'COMPLETED' && <p>주문 번호를 알려 주시고 음식을 수령해 주세요.</p>}
        {query.updatedAt && <p className="freshness">마지막 갱신 {time(query.updatedAt)}</p>}
      </section>
      <section className="panel">
        <h2>주문 상세</h2>
        <ul className="line-items">{order.items.map((item, index) => <li className="spread" key={index}>
          <span>{item.menu_name} × {item.quantity}<small>{item.unit_label}</small></span>
          <strong>{money(item.unit_price * item.quantity)}</strong>
        </li>)}</ul>
        <div className="spread total"><span>합계</span><strong>{money(order.total_price)}</strong></div>
        {order.status === 'COMPLETED' && order.payment_status === 'UNPAID' && <div className="payment-note">
          <h3>현장 결제 안내</h3><p>현장에서 카드로 결제하거나 계좌이체할 수 있습니다.</p>
          {order.payment_instructions ? <p>{order.payment_instructions.bank_name} {order.payment_instructions.bank_account}
            {' · '}{order.payment_instructions.account_holder}</p> : <p>계좌이체는 현장에서 문의해 주세요.</p>}
        </div>}
      </section>
      <p className="muted private-link">이 주문 주소를 다른 사람에게 공유하지 마세요.</p>
    </div>}
  </>
}

export function CustomerOrder() {
  const { publicId = '' } = useParams()
  return <OrderStatusPage key={publicId} id={publicId} />
}

const readSessions = (signal: AbortSignal) => api<{ items: SessionOption[] }>('/business/sessions', { signal })

export function CustomerLookup() {
  const query = useQuery(readSessions)
  const [session, setSession] = useState('')
  const [number, setNumber] = useState('')
  const [result, setResult] = useState<OrderSummary>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const sessions = query.data?.items ?? []
  const selected = session || String(sessions[0]?.session_id ?? '')
  useEffect(() => { setResult(undefined); setError('') }, [selected, number])

  async function lookup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setResult(undefined)
    setError('')
    setBusy(true)
    try {
      setResult(await api<OrderSummary>('/orders/lookup', {
        method: 'POST', body: { session_id: Number(selected), order_number: Number(number) },
      }))
    } catch (failure) {
      setError(failure instanceof ApiError && failure.status === 404 ? '해당 회차에서 주문 번호를 찾을 수 없습니다.' : errorText(failure))
    } finally { setBusy(false) }
  }

  return <>
    <div className="page-heading"><div><p className="kicker">현장 주문</p><h1>주문 번호 조회</h1></div></div>
    <QueryStatus query={query} />
    {query.data && !sessions.length && <Notice>조회할 영업 회차가 없습니다.</Notice>}
    {!!sessions.length && <form className="panel compact form-grid" onSubmit={lookup}>
      <label>영업 회차
        <select value={selected} onChange={event => setSession(event.target.value)} disabled={busy}>
          {sessions.map(item => <option key={item.session_id} value={item.session_id}>
            {item.business_date} · {item.session_id}회차 · {item.status === 'OPEN' ? '영업 중' : item.status === 'CLOSING' ? '주문 마감' : '영업 종료'}
          </option>)}
        </select>
      </label>
      <label>주문 번호
        <input inputMode="numeric" pattern="[0-9]{1,15}" placeholder="예 001" required value={number}
          onChange={event => setNumber(event.target.value)} disabled={busy} />
      </label>
      <button disabled={busy}>{busy ? '조회 중…' : '조회하기'}</button>
      {error && <Notice warning>{error}</Notice>}
      {result && <Notice><strong>{orderNumber(result.order_number)}번</strong> · {cookingLabels[result.status]}</Notice>}
    </form>}
  </>
}
