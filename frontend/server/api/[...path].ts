// The only way from the browser to the gateway.
// - Forwards approved (method, path) pairs only; the query string is never forwarded.
// - Keeps the session in HttpOnly cookies: the gateway's Set-Cookie is relayed, the page's JS never sees a token.
// - Streams NDJSON (Midnight Mansion's word-by-word replies) straight through.

export default defineEventHandler(async (event) => {
  const path = getRouterParam(event, 'path') ?? ''
  const method = event.method.toUpperCase()

  if (!isAllowed(method, path)) {
    setResponseStatus(event, 404)
    return errorBody('not_found', 'Not found.')
  }

  let body: Uint8Array | undefined
  if (method === 'POST') {
    body = (await readRawBody(event, false)) ?? undefined
    if (body && body.length > MAX_BODY_BYTES) {
      setResponseStatus(event, 413)
      return errorBody('too_large', 'That request is too big.')
    }
  }

  const config = useRuntimeConfig(event)
  const headers = gatewayHeaders({
    cookie: getRequestHeader(event, 'cookie'),
    origin: getRequestHeader(event, 'origin'),
    // Socket address, or the address our own HTTPS proxy (Caddy) reports. Never a value the browser chose.
    clientIp: clientIp(getRequestIP(event), getRequestHeader(event, 'x-forwarded-for'), String(config.trustedProxies)),
    hasBody: Boolean(body?.length),
  })

  let res: Response
  try {
    res = await fetch(`${config.gatewayUrl}/api/${path}`, {
      method,
      headers,
      body: body?.length ? new Uint8Array(body) : undefined,
      redirect: 'manual',
      signal: AbortSignal.timeout(Number(config.gatewayTimeoutMs)),
    })
  } catch (err) {
    const timedOut = err instanceof Error && err.name === 'TimeoutError'
    console.warn(JSON.stringify({ service: 'nuxt', event: timedOut ? 'gateway_timeout' : 'gateway_unavailable', path }))
    setResponseStatus(event, timedOut ? 504 : 503)
    return timedOut
      ? errorBody('timeout', 'The server took too long to answer. Try again.')
      : errorBody('gateway_unavailable', 'The arcade server is not reachable right now. Try again in a moment.')
  }

  setResponseStatus(event, res.status)
  for (const name of PASS_HEADERS) {
    const value = res.headers.get(name)
    if (value) setResponseHeader(event, name, value)
  }
  for (const cookie of res.headers.getSetCookie()) appendResponseHeader(event, 'set-cookie', cookie)

  const type = res.headers.get('content-type') ?? ''
  if (type.includes('application/x-ndjson') && res.body) {
    // h3 streams a returned ReadableStream chunk by chunk; safeStream makes sure it always ends cleanly.
    return safeStream(res.body)
  }
  return await res.text()
})
