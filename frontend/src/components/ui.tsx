import type { ReactNode } from 'react'
import { ApiError, errorText } from '../api/client'
import type { Cooking, Payment } from '../types/ordering'

const won = new Intl.NumberFormat('ko-KR')
const clock = new Intl.DateTimeFormat('ko-KR', {
  timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', second: '2-digit',
})
export const money = (value: number) => won.format(value) + '원'
export const orderNumber = (value: number) => String(value).padStart(3, '0')
export const time = (value: string | number) => clock.format(new Date(value))

export const cookingLabels: Record<Cooking, string> = {
  RECEIVED: '접수', COOKING: '조리 중', COMPLETED: '음식 준비 완료', CANCELLED: '주문 취소',
}
export const paymentLabels: Record<Payment, string> = { UNPAID: '미결제', PAID: '결제 완료', VOID: '결제 무효' }

export function Pill({ children, tone = 'plain' }: { children: ReactNode; tone?: string }) {
  return <span className={'pill ' + tone}>{children}</span>
}

export function Notice({ children, warning = false }: { children: ReactNode; warning?: boolean }) {
  return <div className={'notice' + (warning ? ' warning' : '')} role={warning ? 'alert' : 'status'}>{children}</div>
}

export function QueryStatus({ query, retry = true }: {
  query: { loading: boolean; data?: unknown; error?: unknown; updatedAt?: number; refresh: () => void }
  retry?: boolean
}) {
  if (query.error) {
    const connection = !(query.error instanceof ApiError) || query.error.status >= 500
    return <Notice warning>
      <strong>{connection ? '연결 확인 중' : '조회할 수 없습니다'}</strong>
      <p>{errorText(query.error)} {query.updatedAt && <>마지막 갱신 {time(query.updatedAt)}</>}</p>
      {retry && <button type="button" className="secondary" onClick={query.refresh}>다시 확인</button>}
    </Notice>
  }
  if (query.loading && !query.data) return <Notice>불러오는 중…</Notice>
  return null
}
