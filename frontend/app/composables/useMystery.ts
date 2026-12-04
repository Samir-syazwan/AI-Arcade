// Midnight Mansion calls. The page only sends the player's moves; the server decides everything.
//
// Safe retry: when a move fails, the page remembers it. "Try again" first re-reads the game from
// the server. If the connection was cut mid-way (status 0), the server may already have finished
// the move (an interrogation keeps running on the server even if the reply stream breaks), so the
// page waits briefly and checks again before sending anything. A move the server already recorded
// is never sent twice, so a question is never charged twice.
import type { MysteryGame } from '~/utils/types'

const BASE = 'games/mystery/games'

type Move =
  | { kind: 'ask'; suspect: string; question: string }
  | { kind: 'search'; room: string }
  | { kind: 'files'; query: string }
  | { kind: 'accuse'; suspect: string; weapon: string }
  | { kind: 'confirm'; yes: boolean }

interface Failed { move: Move; history: number; pending: boolean; status: string; uncertain: boolean }

export type RetryOutcome = 'recorded' | 'resent' | 'failed' | 'none'

export function useMystery() {
  const game = ref<MysteryGame | null>(null)
  const streaming = ref('') // the suspect's reply as it arrives, word by word
  const streamingSuspect = ref('')
  const call = useCall()
  const failed = ref<Failed | null>(null)

  function remember(g: MysteryGame | null) {
    game.value = g
    if (g) sessionStorage.setItem(gameKey('mystery'), g.id)
    else sessionStorage.removeItem(gameKey('mystery'))
  }

  async function resume() {
    const id = sessionStorage.getItem(gameKey('mystery'))
    if (!id) return
    const g = await call.run(() => api<MysteryGame>(`${BASE}/${id}`))
    if (g) game.value = g
    else if (call.error.value?.status === 404) {
      call.error.value = null
      remember(null)
    }
  }

  const start = () => {
    failed.value = null
    return call.run(async () => remember(await api<MysteryGame>(BASE, { body: {} })))
  }

  function mark(move: Move, before: MysteryGame) {
    const err = call.error.value
    if (!err) {
      failed.value = null
      return
    }
    // 4xx answers are final (bad input, out of questions, rate limit): nothing to retry blindly.
    const retryable = err.status === 0 || err.status >= 500 || err.status === 429
    failed.value = retryable
      ? { move, history: before.history.length, pending: !!before.pending_confirmation, status: before.status, uncertain: err.status === 0 }
      : null
  }

  async function send(move: Move) {
    const g = game.value
    if (!g || call.busy.value) return // one move at a time: no double submissions
    if (move.kind === 'ask') {
      streaming.value = ''
      streamingSuspect.value = move.suspect
      await call.run(() =>
        apiStream(`${BASE}/${g.id}/ask/stream`, { suspect: move.suspect, question: move.question }, (event) => {
          if (event.type === 'token') streaming.value += event.text
          else if (event.type === 'retract') streaming.value = '' // the server's output check withdrew the reply
          else if (event.type === 'state') game.value = event.game
          else if (event.type === 'error') {
            // stream_broken / stream_idle come from our own proxy: the server may still finish.
            const cut = event.code === 'stream_broken' || event.code === 'stream_idle'
            throw new ApiError(cut ? 0 : 503, event.code ?? 'error', event.message)
          }
        }),
      )
      streaming.value = ''
      streamingSuspect.value = ''
    } else {
      const path = move.kind
      const body = move.kind === 'search' ? { room: move.room }
        : move.kind === 'files' ? { query: move.query }
          : move.kind === 'accuse' ? { suspect: move.suspect, weapon: move.weapon }
            : { confirm: move.yes }
      await call.run(async () => {
        game.value = await api<MysteryGame>(`${BASE}/${g.id}/${path}`, { body })
      })
    }
    mark(move, g)
  }

  const changed = (g: MysteryGame, f: Failed) =>
    g.history.length > f.history || !!g.pending_confirmation !== f.pending || g.status !== f.status

  async function retry(): Promise<RetryOutcome> {
    const f = failed.value
    const g0 = game.value
    if (!f || !g0 || call.busy.value) return 'none'
    // Re-read the game. If the connection was cut, give the server a few seconds to finish.
    for (let attempt = 0; attempt < (f.uncertain ? 4 : 1); attempt++) {
      if (attempt) await new Promise((r) => setTimeout(r, 2000))
      const g = await call.run(() => api<MysteryGame>(`${BASE}/${g0.id}`))
      if (!g) return 'failed'
      game.value = g
      if (changed(g, f)) {
        failed.value = null
        return 'recorded'
      }
    }
    await send(f.move)
    return call.error.value ? 'failed' : 'resent'
  }

  return {
    game, call, streaming, streamingSuspect, failed, resume, start, retry,
    ask: (suspect: string, question: string) => send({ kind: 'ask', suspect, question }),
    newCase: () => {
      failed.value = null
      remember(null)
    },
    search: (room: string) => send({ kind: 'search', room }),
    files: (query: string) => send({ kind: 'files', query }),
    accuse: (suspect: string, weapon: string) => send({ kind: 'accuse', suspect, weapon }),
    confirm: (yes: boolean) => send({ kind: 'confirm', yes }),
    dismissError: () => {
      call.error.value = null
      failed.value = null
    },
  }
}
