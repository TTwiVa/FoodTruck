import type { AdminOrder, SessionOption } from './ordering'

export type PaymentMethod = 'CARD' | 'BANK_TRANSFER'

export interface HistoryOrder extends Omit<AdminOrder, 'version'> {
  session_id: number
  business_date: string
}

export interface SalesSummary {
  order_count: number
  paid_count: number
  unpaid_count: number
  cancelled_count: number
  order_total: number
  paid_total: number
  unpaid_total: number
  cancelled_total: number
  card_total: number
  bank_transfer_total: number
}

export interface HistoryPage {
  items: HistoryOrder[]
  summary: SalesSummary
  sessions: SessionOption[]
  page: number
  page_size: number
}

export interface CloseReview {
  session_id: number | null
  pending_count: number
  unpaid: { id: number; order_number: number; total_price: number }[]
  unpaid_total: number
}

export interface Settings {
  bank_name: string | null
  bank_account: string | null
  account_holder: string | null
  mobile_max_quantity: number
}
