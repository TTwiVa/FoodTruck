import { useEffect, useState } from 'react'
import { check } from '../api/status'
import type { Check, Result } from '../types/status'

const initial: Record<Check, Result> = { health: '확인 중', ready: '확인 중' }

export function useStatus() {
  const [status, setStatus] = useState(initial)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setStatus(initial)
    Promise.all([check('health', signal), check('ready', signal)]).then(([health, ready]) => {
      if (!signal.aborted) setStatus({ health, ready })
    })
    return () => controller.abort()
  }, [attempt])
  return { status, retry: () => setAttempt(value => value + 1) }
}
