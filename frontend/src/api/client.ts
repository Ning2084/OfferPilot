const TOKEN_KEY = 'offerpilot_token'

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string | null) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

function clearSessionAndGoLogin() {
  setToken(null)
  if (typeof window !== 'undefined' && !window.location.pathname.startsWith('/login')) {
    const next = encodeURIComponent(window.location.pathname + window.location.search)
    window.location.href = `/login?next=${next}`
  }
}

function extractErrorMessage(body: unknown, fallback: string): string {
  if (!body || typeof body !== 'object') return fallback
  const detail = (body as { detail?: unknown }).detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') {
    const d = detail as { message?: unknown; code?: unknown }
    if (typeof d.message === 'string') return d.message
  }
  try {
    return JSON.stringify(body)
  } catch {
    return fallback
  }
}

function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms))
}

export const GATEWAY_HINT =
  '后端暂时不可用（8011）。请确认已启动：uv run uvicorn offerpilot.main:app --reload --reload-dir src --host 127.0.0.1 --port 8011'

export function isBackendUnavailable(err: unknown): boolean {
  if (!(err instanceof Error)) return false
  const m = err.message
  return (
    m.includes('8011') ||
    m.includes('后端暂时不可用') ||
    m.includes('后端未就绪') ||
    m.includes('E_GATEWAY') ||
    m.includes('Failed to fetch') ||
    m.includes('NetworkError')
  )
}

/** Poll /api/health until Postgres-ready backend answers (cold start / compose race). */
export async function waitForBackend(opts?: {
  timeoutMs?: number
  intervalMs?: number
  onTick?: (elapsedMs: number) => void
}): Promise<boolean> {
  const timeoutMs = opts?.timeoutMs ?? 90_000
  const intervalMs = opts?.intervalMs ?? 1_500
  const start = Date.now()
  while (Date.now() - start < timeoutMs) {
    opts?.onTick?.(Date.now() - start)
    try {
      const res = await fetch('/api/health', { method: 'GET', cache: 'no-store' })
      if (res.ok) {
        const body = (await res.json().catch(() => null)) as { status?: string; postgres?: boolean } | null
        if (body?.status === 'ok' && body.postgres !== false) return true
        if (body?.status === 'ok') return true
      }
    } catch {
      /* still booting */
    }
    await sleep(intervalMs)
  }
  return false
}

/** Retry transient proxy failures while uvicorn --reload / docker is bouncing.
 *  Never retry mutating POSTs (e.g. /api/eval/run) — a 504 retry would start another full eval.
 */
async function fetchWithRetry(path: string, init: RequestInit, attempts = 6): Promise<Response> {
  const method = (init.method || 'GET').toUpperCase()
  const retryable = method === 'GET' || method === 'HEAD'
  const maxAttempts = retryable ? attempts : 1
  let lastErr: unknown
  for (let i = 0; i < maxAttempts; i++) {
    try {
      const res = await fetch(path, init)
      if (
        retryable &&
        (res.status === 502 || res.status === 503 || res.status === 504) &&
        i < maxAttempts - 1
      ) {
        await sleep(Math.min(2000, 400 * (i + 1)))
        continue
      }
      return res
    } catch (err) {
      lastErr = err
      if (retryable && i < maxAttempts - 1) {
        await sleep(Math.min(2000, 400 * (i + 1)))
        continue
      }
    }
  }
  throw lastErr instanceof Error ? lastErr : new Error(GATEWAY_HINT)
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers || {})
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  let res: Response
  try {
    res = await fetchWithRetry(path, { ...options, headers })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    if (err instanceof Error && err.name === 'AbortError') throw err
    throw new Error(GATEWAY_HINT)
  }
  if (!res.ok) {
    let message = res.statusText
    try {
      const body = await res.json()
      message = extractErrorMessage(body, message)
    } catch {
      /* ignore */
    }
    if (res.status === 401) {
      clearSessionAndGoLogin()
      throw new Error(message === '无效令牌' || message === '未登录' ? '登录已失效，请重新登录' : message)
    }
    if (res.status === 502 || res.status === 503 || res.status === 504) {
      throw new Error(GATEWAY_HINT)
    }
    throw new Error(typeof message === 'string' ? message : '请求失败')
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}
