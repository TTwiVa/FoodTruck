import { useState } from 'react'
import { money, orderNumber } from './ui'
import type { AdminOrder } from '../types/ordering'
import type { PaymentMethod } from '../types/operations'

export const methodLabels: Record<PaymentMethod, string> = { CARD: '카드', BANK_TRANSFER: '계좌이체' }

export default function PaymentForm({ order, busy, onConfirm, onBack }: {
  order: AdminOrder
  busy: boolean
  onConfirm: (method: PaymentMethod) => void
  onBack: () => void
}) {
  const [method, setMethod] = useState<PaymentMethod | ''>('')
  return <form className="form-grid cancel-form" onSubmit={event => {
    event.preventDefault()
    if (method && !busy) onConfirm(method)
  }}>
    <h3>{orderNumber(order.order_number)}번 · {money(order.total_price)}</h3>
    <label>결제 수단<select value={method} required disabled={busy}
      onChange={event => setMethod(event.target.value as PaymentMethod | '')}>
      <option value="">수단 선택</option>
      <option value="CARD">카드</option>
      <option value="BANK_TRANSFER">계좌이체</option>
    </select></label>
    {method && <p>{methodLabels[method]} 결제를 현장에서 확인한 뒤 기록해 주세요.</p>}
    <div className="actions"><button disabled={busy || !method}>결제 기록 확인</button>
      <button type="button" className="secondary" disabled={busy} onClick={onBack}>돌아가기</button></div>
  </form>
}
