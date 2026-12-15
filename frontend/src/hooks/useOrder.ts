import { useEffect, useRef, useState } from 'react'
import { api, ApiError, errorText } from '../api/client'
import type { Choice, Receipt } from '../types/ordering'

interface Attempt { key: string; items: Choice[] }
type Channel = 'mobile' | 'walk-in'
const savedKey = (channel: Channel) => 'foodtruck:pending:' + channel
const recentKey = 'foodtruck:recent-orders'

function readAttempt(channel: Channel): Attempt | null {
  try {
    const attempt = JSON.parse(sessionStorage.getItem(savedKey(channel)) ?? 'null') as Attempt | null
    if (attempt && typeof attempt.key === 'string' && Array.isArray(attempt.items) && attempt.items.length &&
      attempt.items.every(item => Number.isSafeInteger(item.menu_id) && item.menu_id > 0 &&
        Number.isSafeInteger(item.quantity) && item.quantity > 0)) return attempt
  } catch { /* Storage may be unavailable in private browsing. */ }
  return null
}

export function recentOrders(): Pick<Receipt, 'public_id' | 'order_number'>[] {
  try {
    const items = JSON.parse(localStorage.getItem(recentKey) ?? '[]') as Receipt[]
    return items.filter(item => /^[A-Za-z0-9_-]{22,128}$/.test(item.public_id) &&
      Number.isSafeInteger(item.order_number)).slice(0, 8)
  } catch { return [] }
}

export function useOrder(channel: Channel, onSuccess: (receipt: Receipt) => void, refresh: () => void) {
  const [pending, setPending] = useState(() => readAttempt(channel))
  const attempt = useRef(pending)
  const locked = useRef(false)
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  function record(value: Attempt | null) {
    const previous = attempt.current
    attempt.current = value
    if (mounted.current) setPending(value)
    try {
      if (value) sessionStorage.setItem(savedKey(channel), JSON.stringify(value))
      else if (readAttempt(channel)?.key === previous?.key) sessionStorage.removeItem(savedKey(channel))
    } catch { /* The current page can still retry the same request. */ }
  }

  async function submit(items: Choice[]) {
    if (locked.current || (!attempt.current && !items.length)) return
    locked.current = true
    setBusy(true)
    setMessage('')
    try {
      const current = attempt.current ?? { key: crypto.randomUUID(), items }
      record(current)
      const receipt = await api<Receipt>(channel === 'mobile' ? '/orders' : '/admin/orders', {
        method: 'POST', body: { items: current.items }, key: current.key,
      })
      if (channel === 'mobile') {
        try {
          localStorage.setItem(recentKey, JSON.stringify([
            { public_id: receipt.public_id, order_number: receipt.order_number },
            ...recentOrders().filter(previous => previous.public_id !== receipt.public_id),
          ].slice(0, 8)))
        } catch { /* The order URL is still available in the current tab. */ }
      }
      record(null)
      if (mounted.current) onSuccess(receipt)
    } catch (error) {
      // Gateways, lost responses, authentication and throttling cannot tell us
      // whether an earlier attempt with this key was committed.
      const rejected = error instanceof ApiError && Boolean(error.code) &&
        [404, 409, 422].includes(error.status)
      if (rejected) {
        record(null)
        if (mounted.current) refresh()
      }
      if (mounted.current) setMessage(rejected ? errorText(error) : '접수 여부를 확인하지 못했습니다. 같은 주문으로 접수 결과를 확인해 주세요.')
    } finally {
      locked.current = false
      if (mounted.current) setBusy(false)
    }
  }

  return { pending, busy, message, submit }
}
