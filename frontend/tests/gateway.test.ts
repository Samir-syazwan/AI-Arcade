import { describe, expect, it } from 'vitest'
import { clientIp, gatewayHeaders, isAllowed, safeStream, sessionCookies } from '../server/utils/gateway'

describe('client IP for rate limits', () => {
  it('uses the socket address when no proxy is trusted', () => {
    expect(clientIp('203.0.113.9', '1.2.3.4', '')).toBe('203.0.113.9')
  })
  it('ignores X-Forwarded-For from an untrusted peer', () => {
    expect(clientIp('203.0.113.9', '127.0.0.1', '127.0.0.1')).toBe('203.0.113.9')
  })
  it("takes only the right-most entry from our own proxy", () => {
    expect(clientIp('::ffff:127.0.0.1', '6.6.6.6, 198.51.100.7', '127.0.0.1,::1')).toBe('198.51.100.7')
    expect(clientIp('::1', '198.51.100.7', '127.0.0.1,::1')).toBe('198.51.100.7')
  })
  it('falls back to the peer when the proxy sent nothing', () => {
    expect(clientIp('127.0.0.1', undefined, '127.0.0.1')).toBe('127.0.0.1')
    expect(clientIp(undefined, '1.2.3.4', '127.0.0.1')).toBeUndefined()
  })
})

const ID = 'a'.repeat(32)

describe('allow-list', () => {
  it.each([
    ['GET', 'auth/config'],
    ['POST', 'auth/login'],
    ['POST', 'auth/register'],
    ['POST', 'auth/refresh'],
    ['POST', 'auth/logout-all'],
    ['GET', 'me'],
    ['POST', 'me/delete'],
    ['GET', 'leaderboard/quiz'],
    ['GET', 'games/quiz/topics'],
    ['POST', 'games/mystery/games'],
    ['GET', `games/kitchen/games/${ID}`],
    ['POST', `games/mystery/games/${ID}/ask/stream`],
    ['POST', `games/mystery/games/${ID}/confirm`],
    ['POST', `games/kitchen/games/${ID}/cook`],
    ['POST', `games/quiz/games/${ID}/answer`],
    ['GET', 'health'],
  ])('forwards %s %s', (method, path) => {
    expect(isAllowed(method, path)).toBe(true)
  })

  it.each([
    ['POST', 'leaderboard/quiz'], // a page can never post a score
    ['POST', 'results'],
    ['GET', 'auth/login'],
    ['GET', 'games/chess/games'],
    ['POST', `games/quiz/games/${ID}/cook`], // another game's action
    ['GET', `games/mystery/games/${ID}/../../admin`],
    ['GET', 'games/mystery/games/not-an-id'],
    ['GET', `games/mystery/games/${ID.toUpperCase()}`],
    ['DELETE', `games/quiz/games/${ID}`],
    ['GET', 'games/quiz/health'],
    ['POST', 'health'],
    ['GET', 'health/x'],
    ['GET', 'me/'],
    ['GET', 'me?x=1'],
    ['GET', ''],
  ])('refuses %s %s', (method, path) => {
    expect(isAllowed(method, path)).toBe(false)
  })
})

describe('headers to the gateway', () => {
  it('passes only the arcade session cookies', () => {
    expect(sessionCookies('theme=dark; arcade_access=a.b.c; _ga=1; arcade_refresh=r')).toBe(
      'arcade_access=a.b.c; arcade_refresh=r',
    )
    expect(sessionCookies('arcade_accessX=1; fake_arcade_access=2')).toBe('')
    expect(sessionCookies(undefined)).toBe('')
  })

  it('builds headers from scratch', () => {
    const h = gatewayHeaders({ cookie: 'arcade_access=t; other=1', origin: 'http://localhost:3100', clientIp: '127.0.0.1', hasBody: true })
    expect(h).toEqual({
      accept: 'application/json, application/x-ndjson',
      cookie: 'arcade_access=t',
      origin: 'http://localhost:3100',
      'x-forwarded-for': '127.0.0.1',
      'content-type': 'application/json',
    })
    expect(gatewayHeaders({ hasBody: false })).toEqual({ accept: 'application/json, application/x-ndjson' })
  })
})

describe('safeStream (NDJSON relay always ends cleanly)', () => {
  const enc = new TextEncoder()
  async function readAll(s: ReadableStream<Uint8Array>) {
    const text = await new Response(s).text()
    return text.split('\n').filter(Boolean).map((l) => JSON.parse(l))
  }
  it('passes a healthy stream through unchanged', async () => {
    const up = new ReadableStream<Uint8Array>({
      start(c) { c.enqueue(enc.encode('{"type":"token","text":"Hi"}\n')); c.enqueue(enc.encode('{"type":"state"}\n')); c.close() },
    })
    expect(await readAll(safeStream(up))).toEqual([{ type: 'token', text: 'Hi' }, { type: 'state' }])
  })
  it('turns a connection cut after the first word into a final error event', async () => {
    let n = 0
    const up = new ReadableStream<Uint8Array>({
      pull(c) { if (n++ === 0) c.enqueue(enc.encode('{"type":"token","text":"Hi"}\n')); else c.error(new TypeError('terminated')) },
    })
    const events = await readAll(safeStream(up))
    expect(events[0]).toEqual({ type: 'token', text: 'Hi' })
    expect(events[1]).toMatchObject({ type: 'error', code: 'stream_broken' })
  })
  it('turns a cut before any byte into an error event', async () => {
    const up = new ReadableStream<Uint8Array>({ pull(c) { c.error(new TypeError('terminated')) } })
    expect(await readAll(safeStream(up))).toEqual([expect.objectContaining({ type: 'error', code: 'stream_broken' })])
  })
  it('ends a stream that goes silent', async () => {
    const up = new ReadableStream<Uint8Array>({ pull() { return new Promise(() => {}) } })
    expect(await readAll(safeStream(up, 30))).toEqual([expect.objectContaining({ type: 'error', code: 'stream_idle' })])
  })
  it('starts the error on a new line when cut mid-line', async () => {
    let n = 0
    const up = new ReadableStream<Uint8Array>({
      pull(c) { if (n++ === 0) c.enqueue(enc.encode('{"type":"tok')); else c.error(new Error('x')) },
    })
    const text = await new Response(safeStream(up)).text()
    expect(text.split('\n').filter(Boolean).at(-1)).toContain('stream_broken')
  })
})
