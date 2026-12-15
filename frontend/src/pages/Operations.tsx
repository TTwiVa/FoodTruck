import { useCallback, useRef, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'
import { api, apiResponse, errorText } from '../api/client'
import { methodLabels } from '../components/PaymentForm'
import { cookingLabels, money, Notice, orderNumber, paymentLabels, Pill, QueryStatus, time } from '../components/ui'
import { useAdminQuery } from '../hooks/useAdminStream'
import type { HistoryPage, Settings } from '../types/operations'

function todayInSeoul() {
  return new Date(Date.now() + 9 * 60 * 60 * 1000).toISOString().slice(0, 10)
}

const readSettings = (signal: AbortSignal) => api<Settings>('/admin/settings', { signal })

export function AdminSettings() {
  const query = useAdminQuery(readSettings)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<{ text: string; error: boolean }>()
  const lock = useRef(false)
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (lock.current) return
    const data = new FormData(event.currentTarget)
    lock.current = true
    setBusy(true)
    setFeedback(undefined)
    try {
      await api('/admin/settings', { method: 'PATCH', body: {
        bank_name: data.get('bank_name'), bank_account: data.get('bank_account'),
        account_holder: data.get('account_holder'), mobile_max_quantity: Number(data.get('mobile_max_quantity')),
      } })
      setFeedback({ text: '설정을 저장했습니다.', error: false })
      query.refresh()
    } catch (error) { setFeedback({ text: errorText(error), error: true }) }
    finally { setBusy(false); lock.current = false }
  }
  const data = query.data
  return <>
    <div className="page-heading"><h1>운영 설정</h1></div>
    <QueryStatus query={query} />
    {feedback && <Notice warning={feedback.error}>{feedback.text}</Notice>}
    {data && <form className="panel compact form-grid" onSubmit={save} key={JSON.stringify(data)}>
      <fieldset className="form-grid" disabled={busy}>
        <h2>계좌이체 안내</h2>
        <p className="muted">손님에게 계좌를 안내하려면 세 항목을 모두 입력해 주세요. 모두 비우면 안내가 해제됩니다.</p>
        <label>은행명<input name="bank_name" maxLength={60} defaultValue={data.bank_name ?? ''} /></label>
        <label>계좌번호<input name="bank_account" inputMode="tel" maxLength={40}
          pattern="[0-9][0-9\-]{1,38}[0-9]" defaultValue={data.bank_account ?? ''} /></label>
        <label>예금주<input name="account_holder" maxLength={80} defaultValue={data.account_holder ?? ''} /></label>
        <label>모바일 주문당 최대 수량<input name="mobile_max_quantity" type="number" required
          inputMode="numeric" min={1} max={10000} defaultValue={data.mobile_max_quantity} /></label>
        <button>설정 저장</button>
      </fieldset>
    </form>}
  </>
}

export function AdminHistory() {
  const [params, setParams] = useSearchParams()
  const today = todayInSeoul()
  const start = params.get('start_date') ?? today
  const end = params.get('end_date') ?? start
  const session = params.get('session_id') ?? ''
  const page = Number(params.get('page')) || 1
  const endpoint = new URLSearchParams({ start_date: start, end_date: end, page: String(page) })
  if (session) endpoint.set('session_id', session)
  const key = endpoint.toString()
  const load = useCallback((signal: AbortSignal) => api<HistoryPage>('/admin/history?' + key, { signal }), [key])
  const query = useAdminQuery(load)
  const summary = query.data?.summary
  const [downloadError, setDownloadError] = useState('')
  const [downloading, setDownloading] = useState(false)
  const downloadLock = useRef(false)

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    setParams({ start_date: String(values.get('start')), end_date: String(values.get('end')) })
  }

  function changeScope(nextSession: string, nextPage: number) {
    const next = new URLSearchParams({ start_date: start, end_date: end, page: String(nextPage) })
    if (nextSession) next.set('session_id', nextSession)
    setParams(next)
  }

  async function download() {
    if (downloadLock.current) return
    downloadLock.current = true
    setDownloading(true)
    setDownloadError('')
    try {
      const result = await apiResponse('/admin/history.csv?' + key)
      const file = URL.createObjectURL(await result.blob())
      const link = document.createElement('a')
      link.href = file
      link.download = /filename="([^"]+)"/.exec(result.headers.get('Content-Disposition') ?? '')?.[1] ?? 'foodtruck.csv'
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(file), 1000)
    } catch (error) { setDownloadError(errorText(error)) }
    finally { setDownloading(false); downloadLock.current = false }
  }

  return <>
    <div className="page-heading"><div><p className="kicker">운영자</p><h1>주문·매출 이력</h1></div>
      <button onClick={() => void download()} disabled={downloading || !query.data || query.loading || !!query.error}>
        {downloading ? '다운로드 중…' : 'CSV 다운로드'}
      </button></div>
    <section className="panel history-filter">
      <form className="actions" onSubmit={apply} key={start + ':' + end}>
        <label>시작 영업일<input name="start" type="date" required defaultValue={start} /></label>
        <label>종료 영업일<input name="end" type="date" required defaultValue={end} /></label>
        <button className="secondary">기간 조회</button>
      </form>
      {query.data && <label>영업 회차<select value={session} onChange={event => changeScope(event.target.value, 1)}>
        <option value="">전체 회차</option>
        {query.data.sessions.map(item => <option key={item.session_id} value={item.session_id}>
          {item.business_date} · {item.session_id}회차 · {item.status === 'CLOSED' ? '종료' : item.status === 'CLOSING' ? '마감' : '영업 중'}
        </option>)}
      </select></label>}
    </section>
    <QueryStatus query={query} />
    {downloadError && <Notice warning>{downloadError}</Notice>}
    {summary && <section className="panel sales">
      <h2>조회 범위 합계</h2>
      <p className="muted">운영자가 기록한 매출입니다. 실제 금융 정산 결과와 차이가 있을 수 있습니다.</p>
      <dl className="stats">
        <div><dt>전체 주문</dt><dd>{money(summary.order_total)}</dd><small>{summary.order_count}건</small></div>
        <div className="sales-paid"><dt>결제 완료</dt><dd>{money(summary.paid_total)}</dd><small>{summary.paid_count}건</small></div>
        <div><dt>미결제</dt><dd>{money(summary.unpaid_total)}</dd><small>{summary.unpaid_count}건</small></div>
        <div><dt>취소</dt><dd>{money(summary.cancelled_total)}</dd><small>{summary.cancelled_count}건</small></div>
        <div><dt>카드</dt><dd>{money(summary.card_total)}</dd></div>
        <div><dt>계좌이체</dt><dd>{money(summary.bank_transfer_total)}</dd></div>
      </dl>
    </section>}
    {query.data && !query.data.items.length && <Notice>조회 범위에 주문이 없습니다.</Notice>}
    <section className="queue" aria-label="주문 이력">
      {query.data?.items.map(order => <article className="panel" key={order.id}>
        <div className="spread"><h2>{orderNumber(order.order_number)}번</h2><Pill>{order.source === 'MOBILE' ? '모바일' : '현장'}</Pill></div>
        <p className="muted">{order.business_date} · {order.session_id}회차</p>
        <div className="actions"><Pill>{cookingLabels[order.status]}</Pill>
          <Pill tone={order.payment_status === 'PAID' ? 'green' : ''}>{paymentLabels[order.payment_status]}</Pill>
          {order.payment_method && <Pill>{methodLabels[order.payment_method]}</Pill>}</div>
        <ul className="line-items">{order.items.map((item, i) => <li key={i}>
          {item.menu_name} × {item.quantity} · {money(item.unit_price)} / {item.unit_label}
        </li>)}</ul>
        <dl className="timeline">
          <div><dt>접수</dt><dd>{time(order.created_at)}</dd></div>
          <div><dt>조리</dt><dd>{order.cooking_at ? time(order.cooking_at) : '—'}</dd></div>
          <div><dt>완료</dt><dd>{order.completed_at ? time(order.completed_at) : '—'}</dd></div>
          <div><dt>결제</dt><dd>{order.paid_at ? time(order.paid_at) : '—'}</dd></div>
        </dl>
        <div className="spread total"><span>주문 금액</span><strong>{money(order.total_price)}</strong></div>
      </article>)}
    </section>
    {!!summary?.order_count && <div className="actions pages">
      <button className="secondary" disabled={page <= 1} onClick={() => changeScope(session, page - 1)}>이전</button>
      <span>{page} / {Math.ceil(summary.order_count / (query.data?.page_size ?? 25))}</span>
      <button className="secondary" disabled={page * (query.data?.page_size ?? 25) >= summary.order_count}
        onClick={() => changeScope(session, page + 1)}>다음</button>
    </div>}
  </>
}
