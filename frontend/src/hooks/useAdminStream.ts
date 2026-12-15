import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { useQuery } from './useQuery'

type Listener = () => void
type Connection = 'connecting' | 'connected' | 'polling'
export const AdminChanges = createContext<(listener: Listener) => () => void>(() => () => {})

export function useAdminQuery<T>(load: (signal: AbortSignal) => Promise<T>) {
  const subscribe = useContext(AdminChanges)
  const query = useQuery(load)
  useEffect(() => subscribe(query.refresh), [subscribe, query.refresh])
  return query
}

export function useAdminStream(enabled: boolean, checkSession: Listener) {
  const listeners = useRef(new Set<Listener>())
  const [connection, setConnection] = useState<Connection>('connecting')
  const subscribe = useCallback((listener: Listener) => {
    listeners.current.add(listener)
    return () => { listeners.current.delete(listener) }
  }, [])

  useEffect(() => {
    if (!enabled) return
    let source: EventSource | undefined
    let retry: number | undefined
    let deadline: number | undefined
    let polling: number | undefined
    let debounce: number | undefined
    let disposed = false

    function refreshAll() {
      listeners.current.forEach(listener => listener())
    }

    function disconnected() {
      if (disposed) return
      if (deadline === undefined && polling === undefined) {
        setConnection('connecting')
        deadline = window.setTimeout(() => {
          deadline = undefined
          setConnection('polling')
          refreshAll()
          polling = window.setInterval(() => {
            checkSession()
            refreshAll()
          }, 5000)
        }, 10000)
      }
    }

    function connect() {
      if (disposed) return
      const stream = new EventSource('/api/admin/events')
      source = stream
      stream.onopen = () => {
        if (disposed || source !== stream) return
        window.clearTimeout(deadline)
        window.clearInterval(polling)
        window.clearTimeout(debounce)
        deadline = polling = debounce = undefined
        setConnection('connected')
        refreshAll()
      }
      stream.addEventListener('changed', () => {
        if (disposed || source !== stream || debounce !== undefined) return
        // All mounted lists refresh together. A batch can include more than one kind.
        debounce = window.setTimeout(() => {
          debounce = undefined
          refreshAll()
        }, 300)
      })
      stream.onerror = () => {
        if (disposed || source !== stream) return
        disconnected()
        checkSession()
        // Transient transport errors are retried by EventSource. An HTTP
        // gateway error can put it in CLOSED, which needs a new instance.
        if (stream.readyState === EventSource.CLOSED && retry === undefined) {
          retry = window.setTimeout(() => {
            retry = undefined
            connect()
          }, 3000)
        }
      }
    }

    disconnected()
    connect()
    return () => {
      disposed = true
      source?.close()
      window.clearTimeout(retry)
      window.clearTimeout(deadline)
      window.clearTimeout(debounce)
      window.clearInterval(polling)
    }
  }, [enabled, checkSession])

  return { connection, subscribe }
}
