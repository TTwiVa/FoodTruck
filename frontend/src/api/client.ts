export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message)
  }
}

interface Options {
  method?: 'POST' | 'PATCH'
  body?: unknown
  key?: string
  signal?: AbortSignal
}

export async function apiResponse(path: string, options: Options = {}): Promise<Response> {
  const headers = new Headers({ Accept: 'application/json' })
  if (options.body !== undefined) headers.set('Content-Type', 'application/json')
  if (options.key) headers.set('Idempotency-Key', options.key)
  const result = await fetch('/api' + path, {
    method: options.method ?? 'GET',
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    headers,
    credentials: 'same-origin',
    cache: 'no-store',
    signal: options.signal,
  })
  if (!result.ok) {
    const payload = await result.json().catch(() => null)
    if (result.status === 401 && path.startsWith('/admin/') && path !== '/admin/login') {
      window.dispatchEvent(new Event('foodtruck:session-expired'))
    }
    throw new ApiError(result.status, payload?.error?.code ?? '',
      payload?.error?.message ?? '서버 응답을 확인할 수 없습니다.')
  }
  return result
}

export async function api<T>(path: string, options?: Options): Promise<T> {
  return (await apiResponse(path, options)).json() as Promise<T>
}

export function errorText(error: unknown) {
  return error instanceof ApiError ? error.message : '서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.'
}
