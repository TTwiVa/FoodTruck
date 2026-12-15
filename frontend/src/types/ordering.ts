export type Cooking = 'RECEIVED' | 'COOKING' | 'COMPLETED' | 'CANCELLED'
export type Payment = 'UNPAID' | 'PAID' | 'VOID'
export type BusinessState = 'OPEN' | 'CLOSING' | 'CLOSED'

export interface Business {
  session_id: number | null
  business_date: string | null
  status: BusinessState
  mobile_enabled: boolean
  mobile_max_quantity: number
}

export interface MenuInput {
  name: string
  unit_label: string
  price: number
  active: boolean
  display_order: number
}

export interface Menu extends MenuInput {
  id: number
  version: number
  remaining_quantity: number | null
  manual_sold_out: boolean | null
  inventory_version?: number | null
  sold_out: boolean
}

export interface Catalog {
  session_id: number | null
  items: Menu[]
}

export interface Choice { menu_id: number; quantity: number }

export interface Receipt {
  public_id: string
  order_number: number
  session_id: number
  status: Cooking
}

export interface Snapshot {
  menu_name: string
  unit_label: string
  unit_price: number
  quantity: number
}

export interface OrderSummary { order_number: number; status: Cooking }

export interface OrderDetail extends OrderSummary {
  version: number
  payment_status: Payment
  total_price: number
  items: Snapshot[]
  payment_instructions: { bank_name: string; bank_account: string; account_holder: string } | null
}

export interface AdminOrder extends Omit<OrderDetail, 'payment_instructions'> {
  id: number
  created_at: string
  source: 'MOBILE' | 'WALK_IN'
  payment_method: 'CARD' | 'BANK_TRANSFER' | null
  cooking_at: string | null
  completed_at: string | null
  paid_at: string | null
}

export interface SessionOption {
  session_id: number
  business_date: string
  status: BusinessState
}
