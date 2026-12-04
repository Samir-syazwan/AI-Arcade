// What the Nuxt server may forward to the gateway, and how.
// The gateway checks everything again (sign-in, ownership, limits): this list only keeps
// the browser from reaching anything the pages do not use.

const GAME = '(mystery|kitchen|quiz)'
const ID = '[a-f0-9]{32}'

export const ALLOWED: ReadonlyArray<readonly [string, RegExp]> = [
  ['GET', /^health$/], // the gateway's own liveness answer ({ok, service}); game services stay hidden
  ['GET', /^auth\/config$/],
  ['POST', /^auth\/(register|login|refresh|logout|logout-all|forgot|reset)$/],
  ['GET', /^me$/],
  ['POST', /^me\/(password|username|delete)$/],
  ['GET', new RegExp(`^leaderboard\\/${GAME}$`)],
  ['GET', /^games\/quiz\/topics$/],
  ['POST', new RegExp(`^games\\/${GAME}\\/games$`)],
  ['GET', new RegExp(`^games\\/${GAME}\\/games\\/${ID}$`)],
  ['POST', new RegExp(`^games\\/mystery\\/games\\/${ID}\\/(ask|ask\\/stream|search|files|accuse|confirm)$`)],
  ['POST', new RegExp(`^games\\/kitchen\\/games\\/${ID}\\/cook$`)],
  ['POST', new RegExp(`^games\\/quiz\\/games\\/${ID}\\/(next|answer)$`)],
]

export const MAX_BODY_BYTES = 64 * 1024
export const SESSION_COOKIES = ['arcade_access', 'arcade_refresh'] as const
// Response headers the page may see. Everything else from the gateway stays here.
export const PASS_HEADERS = ['content-type', 'retry-after', 'cache-control', 'x-request-id'] as const

export function isAllowed(method: string, path: string): boolean {
  return ALLOWED.some(([m, re]) => m === method && re.test(path))
}

/** Only our own session cookies go to the gateway; any other cookie on the site does not. */
export function sessionCookies(header: string | undefined): string {
  if (!header) return ''
  return header
    .split(';')
    .map((part) => part.trim())
    .filter((part) => SESSION_COOKIES.some((name) => part.startsWith(`${name}=`)))
    .join('; ')
}

/** Headers sent to the gateway. Built from scratch: nothing the browser sent is copied blindly. */
export function gatewayHeaders(opts: {
  cookie?: string
  origin?: string
  clientIp?: string
  hasBody: boolean
}): Record<string, string> {
  const headers: Record<string, string> = { accept: 'application/json, application/x-ndjson' }
  const cookie = sessionCookies(opts.cookie)
  if (cookie) headers.cookie = cookie
  if (opts.origin) headers.origin = opts.origin
  // The gateway trusts this only because the request comes from its own proxy (TRUSTED_PROXIES).
  // We set it to the socket address; a value the browser sent is never passed on.
  if (opts.clientIp) headers['x-forwarded-for'] = opts.clientIp
  if (opts.hasBody) headers['content-type'] = 'application/json'
  return headers
}

function bareIp(ip: string): string {
  const v = ip.trim()
  return v.startsWith('::ffff:') ? v.slice(7) : v
}

/**
 * The player's IP for rate limits. Only when the request comes straight from one of our own
 * proxies (NUXT_TRUSTED_PROXIES, e.g. Caddy on 127.0.0.1) do we read X-Forwarded-For, and then
 * only its right-most entry: the one that proxy added. Earlier entries are whatever the client sent.
 */
export function clientIp(peer: string | undefined, forwarded: string | undefined, trusted: string): string | undefined {
  if (!peer) return undefined
  const p = bareIp(peer)
  const trustedSet = new Set(trusted.split(',').map(bareIp).filter(Boolean))
  if (!trustedSet.has(p) || !forwarded) return p
  const last = forwarded.split(',').map((x) => x.trim()).filter(Boolean).pop()
  return last ? bareIp(last) : p
}

export function errorBody(code: string, message: string) {
  return { error: { code, message } }
}

/**
 * Relay an NDJSON stream from the gateway so it always ends cleanly.
 * If the gateway connection breaks (before or after the first byte) or goes silent for `idleMs`,
 * the page gets one final `{"type":"error",...}` line and the stream closes, instead of a raw 500
 * or a request that never finishes.
 */
export function safeStream(upstream: ReadableStream<Uint8Array>, idleMs = 95_000): ReadableStream<Uint8Array> {
  const reader = upstream.getReader()
  const enc = new TextEncoder()
  let lastWasNewline = true
  const fail = (code: string, message: string) =>
    enc.encode(`${lastWasNewline ? '' : '\n'}${JSON.stringify({ type: 'error', code, message })}\n`)
  return new ReadableStream<Uint8Array>({
    async pull(controller) {
      let timer: ReturnType<typeof setTimeout> | undefined
      const idle = new Promise<'idle'>((resolve) => { timer = setTimeout(() => resolve('idle'), idleMs) })
      try {
        const next = await Promise.race([reader.read(), idle])
        if (next === 'idle') {
          controller.enqueue(fail('stream_idle', 'The story went quiet for too long. Your game is saved: try again.'))
          controller.close()
          void reader.cancel().catch(() => {})
          return
        }
        if (next.done) return controller.close()
        if (next.value.length) lastWasNewline = next.value[next.value.length - 1] === 10
        controller.enqueue(next.value)
      } catch {
        console.warn(JSON.stringify({ service: 'nuxt', event: 'gateway_stream_broken' }))
        controller.enqueue(fail('stream_broken', 'The connection to the game was cut. Your game is saved: try again.'))
        controller.close()
      } finally {
        clearTimeout(timer)
      }
    },
    cancel(reason) {
      return reader.cancel(reason)
    },
  })
}
