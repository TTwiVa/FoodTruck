import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { useOrder } from '../hooks/useOrder'
import type { Catalog, Receipt } from '../types/ordering'
import { money, Notice, orderNumber, Pill } from './ui'

type Cart = Record<number, { quantity: number; selectedPrice: number }>

export default function OrderBuilder({ catalog, channel, available, limit, refresh }: {
  catalog?: Catalog; channel: 'mobile' | 'walk-in'; available: boolean
  limit?: number; refresh: () => void
}) {
  const [cart, setCart] = useState<Cart>({})
  const [receipt, setReceipt] = useState<Receipt | null>(null)
  const navigate = useNavigate()
  const order = useOrder(channel, received => {
    setCart({})
    if (channel === 'mobile') navigate('/orders/' + encodeURIComponent(received.public_id))
    else { setReceipt(received); refresh() }
  }, refresh)
  const menus = catalog?.items ?? []
  const menuById = new Map(menus.map(menu => [menu.id, menu]))
  const items = Object.entries(cart).map(([id, item]) => ({ menu_id: Number(id), quantity: item.quantity }))
  const quantity = items.reduce((total, item) => total + item.quantity, 0)
  const total = items.reduce((sum, item) => sum + item.quantity * (menuById.get(item.menu_id)?.price ?? 0), 0)
  const priceChanged = items.some(item => menuById.has(item.menu_id) &&
    menuById.get(item.menu_id)?.price !== cart[item.menu_id].selectedPrice)
  const invalid = items.some(item => {
    const menu = menuById.get(item.menu_id)
    return !menu || menu.sold_out || (menu.remaining_quantity ?? 0) < item.quantity
  })
  const locked = order.busy || order.pending !== null

  function change(id: number, delta: number) {
    const menu = menuById.get(id)
    setCart(previous => {
      const next = (previous[id]?.quantity ?? 0) + delta
      if (delta > 0 && (!available || !menu || menu.sold_out || next > (menu.remaining_quantity ?? 0) ||
        (limit !== undefined && Object.values(previous).reduce((sum, line) => sum + line.quantity, 0) >= limit))) return previous
      const updated = { ...previous }
      if (next <= 0) delete updated[id]
      else updated[id] = { quantity: next, selectedPrice: menu?.price ?? previous[id].selectedPrice }
      return updated
    })
  }

  if (receipt) return <section className="panel receipt">
    <p>현장 주문 접수</p><p className="order-number">{orderNumber(receipt.order_number)}</p>
    <div className="actions"><button onClick={() => setReceipt(null)}>추가 현장 주문</button>
      <Link className="button secondary" to="/admin">대기열로 돌아가기</Link></div>
  </section>

  if (!catalog && !order.pending && !order.busy && !order.message) return null

  return <div className="order-builder">
    <section aria-label="주문 메뉴" className="menu-grid">
      {catalog && !menus.length && <Notice>등록된 판매 메뉴가 없습니다.</Notice>}
      {menus.map(menu => {
        const count = cart[menu.id]?.quantity ?? 0
        return <article className={'menu-card' + (menu.sold_out ? ' sold' : '')} key={menu.id}>
          <div className="spread"><span className="unit">{menu.unit_label}</span>
            <Pill tone={menu.sold_out ? '' : 'green'}>{menu.sold_out ? '품절' : '남은 수량 ' + menu.remaining_quantity}</Pill></div>
          <h2>{menu.name}</h2>
          <div className="spread menu-bottom"><strong>{money(menu.price)}</strong>
            <div className="stepper">
              <button type="button" className="secondary" aria-label={menu.name + ' 수량 빼기'}
                disabled={locked || count === 0} onClick={() => change(menu.id, -1)}>−</button>
              <output aria-label={menu.name + ' 선택 수량'}>{count}</output>
              <button type="button" className="secondary" aria-label={menu.name + ' 수량 추가'}
                disabled={locked || !available || menu.sold_out || count >= (menu.remaining_quantity ?? 0) ||
                  (limit !== undefined && quantity >= limit)}
                onClick={() => change(menu.id, 1)}>+</button>
            </div>
          </div>
        </article>
      })}
    </section>
    <aside className="panel checkout" aria-label="주문 내역">
      <h2>주문 내역</h2>
      {order.pending ? <p>확인 중인 주문 {order.pending.items.reduce((sum, item) => sum + item.quantity, 0)}개가 있습니다.</p>
        : !quantity ? <p className="muted">메뉴를 선택해 주세요.</p> : <ul className="line-items">
          {items.map(item => <li className="spread" key={item.menu_id}>
            <span>{menuById.get(item.menu_id)?.name ?? '판매 종료 메뉴'} × {item.quantity}</span>
            {!menuById.has(item.menu_id) && <button className="secondary" onClick={() => {
              setCart(previous => Object.fromEntries(Object.entries(previous).filter(([id]) => Number(id) !== item.menu_id)))
            }}>빼기</button>}
          </li>)}
        </ul>}
      {priceChanged && !order.pending && <Notice warning>가격이 변경되었습니다. 아래 합계를 확인해 주세요.</Notice>}
      {invalid && !order.pending && <Notice warning>재고가 변경되었습니다. 선택 수량을 확인해 주세요.</Notice>}
      {order.message && <Notice warning>{order.message}</Notice>}
      {!order.pending && <div className="spread total"><span>{quantity}개 · 합계</span><strong>{money(total)}</strong></div>}
      {limit !== undefined && !order.pending && <p className="muted limit">한 주문에 최대 {limit}개</p>}
      <button className="full" disabled={order.busy || (!order.pending &&
        (!available || invalid || !quantity || (limit !== undefined && quantity > limit)))}
        onClick={() => void order.submit(items)}>
        {order.busy ? '접수 확인 중…' : order.pending ? '같은 주문으로 다시 확인' : '주문 접수'}
      </button>
    </aside>
  </div>
}
