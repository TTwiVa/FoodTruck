import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'

interface State<T> { data?: T; error?: unknown; updatedAt?: number; loading: boolean }

export function useQuery<T>(
  load: (signal: AbortSignal) => Promise<T>,
  interval?: number,
  isFinal?: (data: T) => boolean,
) {
  const [state, setState] = useState<State<T>>({ loading: true })
  const run = useRef<() => void>(() => {})
  const refresh = useCallback(() => run.current(), [])

  useEffect(() => {
    let timer: number | undefined
    let active: AbortController | undefined
    let disposed = false
    let terminal = false
    let failures = 0
    const visible = () => document.visibilityState === 'visible'

    function clear() {
      window.clearTimeout(timer)
      timer = undefined
      active?.abort()
      active = undefined
    }

    async function request() {
      if (disposed || active || (interval !== undefined && !visible())) return
      window.clearTimeout(timer)
      const controller = new AbortController()
      active = controller
      setState(previous => ({ ...previous, loading: true }))
      let nextDelay = interval
      try {
        const data = await load(controller.signal)
        if (controller.signal.aborted || disposed) return
        failures = 0
        terminal = isFinal?.(data) ?? false
        setState({ data, updatedAt: Date.now(), loading: false })
      } catch (error) {
        if (controller.signal.aborted || disposed) return
        failures += 1
        terminal = error instanceof ApiError && error.status === 404
        nextDelay = failures === 1 ? 5000 : failures === 2 ? 10000 : 30000
        setState(previous => ({ ...previous, error, loading: false }))
      } finally {
        if (active === controller) {
          active = undefined
          if (!disposed && interval !== undefined && visible() && !terminal) {
            timer = window.setTimeout(request, nextDelay)
          }
        }
      }
    }

    function onVisibility() {
      if (!visible()) {
        clear()
        setState(previous => ({ ...previous, loading: false }))
      } else if (!terminal) {
        void request()
      }
    }

    // A manual refresh supersedes an earlier read, including a read started before a write.
    run.current = () => { clear(); void request() }
    setState({ loading: true })
    if (interval !== undefined) document.addEventListener('visibilitychange', onVisibility)
    void request()
    return () => {
      disposed = true
      run.current = () => {}
      clear()
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [load, interval, isFinal])

  return { ...state, refresh }
}
