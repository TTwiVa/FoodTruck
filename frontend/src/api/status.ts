import type { Check, Result } from '../types/status'

export async function check(name: Check, signal: AbortSignal): Promise<Result> {
  try {
    const response = await fetch('/api/' + name, { signal, cache: 'no-store' })
    if (response.status === 503) return '준비 안 됨'
    const expected = name === 'health' ? 'ok' : 'ready'
    if (response.ok && (await response.json()).status === expected) return '정상'
  } catch {
    // A failed request must never look like a successful check.
  }
  return '연결 오류'
}
