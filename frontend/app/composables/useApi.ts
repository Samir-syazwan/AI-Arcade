// One way to call /api from the page. Errors become ApiError with the gateway's code and message,
// a 429's Retry-After, and a friendly message for slow, busy or broken games.

export class ApiError extends Error {
  status: number
  code: string
  retryAfter: number | null
  constructor(status: number, code: string, message: string, retryAfter: number | null = null) {
    super(message)
    this.status = status
    this.code = code
    this.retryAfter = retryAfter
  }
}

const FRIENDLY: Record<number, string> = {
  502: 'The game ran into a problem. Try again.',
  503: 'That game is busy or not available right now. Try again in a moment.',
  504: 'The game took too long to answer. Try again.',
}

type Options = { method?: 'GET' | 'POST'; body?: unknown; noRefresh?: boolean }

let refreshing: Promise<boolean> | null = null

/** Swap the refresh cookie for a new access cookie. One request at a time, shared by all callers. */
export function refreshSession(): Promise<boolean> {
  refreshing ??= fetch('/api/auth/refresh', { method: 'POST', credentials: 'same-origin' })
    .then((r) => r.ok)
    .catch(() => false)
    .finally(() => {
      setTimeout(() => (refreshing = null), 0)
    })
  return refreshing
}

async function toError(res: Response): Promise<ApiError> {
  let code = 'error'
  let message = FRIENDLY[res.status] ?? 'Something went wrong. Please try again.'
  try {
    const data = await res.json()
    if (data?.error?.code) code = String(data.error.code)
    if (data?.error?.message && !(res.status >= 500 && !data.error.code)) message = String(data.error.message)
  } catch {
    /* not JSON: keep the friendly message */
  }
  const retry = Number(res.headers.get('retry-after'))
  return new ApiError(res.status, code, message, res.status === 429 && retry > 0 ? Math.ceil(retry) : null)
}

/** Called when the session cannot be renewed: forget the player and go to the sign-in page. */
function sessionEnded() {
  const session = useSession()
  if (session.user.value) {
    session.user.value = null
    session.expired.value = true
  }
  navigateTo('/login')
}

async function send(path: string, opts: Options): Promise<Response> {
  const hasBody = opts.body !== undefined
  let res: Response
  try {
    res = await fetch(`/api/${path}`, {
      method: opts.method ?? (hasBody ? 'POST' : 'GET'),
      headers: hasBody ? { 'content-type': 'application/json' } : undefined,
      body: hasBody ? JSON.stringify(opts.body) : undefined,
      credentials: 'same-origin',
    })
  } catch {
    // fetch() itself failed: no answer at all from this site. Either this computer is offline, or the arcade's
    // web server is not running or restarting (for example a developer's `nuxt dev` reloading).
    const offline = typeof navigator !== 'undefined' && navigator.onLine === false
    throw new ApiError(0, 'offline', offline
      ? 'You seem to be offline. Your game is saved on the server: reconnect and try again.'
      : 'The arcade server did not answer (it may be restarting). Your game is saved: try again in a moment.')
  }
  if (res.status === 401 && !opts.noRefresh && !path.startsWith('auth/')) {
    if (await refreshSession()) return send(path, { ...opts, noRefresh: true })
    sessionEnded()
  }
  return res
}

export async function api<T = any>(path: string, opts: Options = {}): Promise<T> {
  const res = await send(path, opts)
  if (!res.ok) throw await toError(res)
  return (await res.json()) as T
}

/** One NDJSON line to an event. A line cut off by a dropped connection is skipped, not thrown. */
function emit(line: string, onEvent: (event: any) => void) {
  if (!line.trim()) return
  let event: unknown
  try {
    event = JSON.parse(line)
  } catch {
    return
  }
  onEvent(event)
}

/** POST that answers with newline-delimited JSON. ``onEvent`` gets each event as it arrives. */
export async function apiStream(path: string, body: unknown, onEvent: (event: any) => void): Promise<void> {
  const res = await send(path, { method: 'POST', body })
  if (!res.ok) throw await toError(res)
  if (!res.body) throw new ApiError(502, 'bad_gateway', 'The reply was empty. Try again.')
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    let chunk: ReadableStreamReadResult<Uint8Array>
    try {
      chunk = await reader.read()
    } catch {
      throw new ApiError(0, 'stream_broken', 'The connection to the game was cut. Your game is saved: try again.')
    }
    const { value, done } = chunk
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''
    for (const line of lines) emit(line, onEvent)
  }
  emit(buffer, onEvent)
}

/** Track one call: busy flag, "this is slow" flag after a few seconds, and the last error. */
export function useCall(slowAfterMs = 6000) {
  const busy = ref(false)
  const slow = ref(false)
  const error = ref<ApiError | null>(null)
  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    busy.value = true
    slow.value = false
    error.value = null
    const timer = setTimeout(() => (slow.value = true), slowAfterMs)
    try {
      return await fn()
    } catch (err) {
      error.value = err instanceof ApiError ? err : new ApiError(0, 'error', 'Something went wrong. Please try again.')
      return undefined
    } finally {
      clearTimeout(timer)
      busy.value = false
      slow.value = false
    }
  }
  return { busy, slow, error, run }
}
