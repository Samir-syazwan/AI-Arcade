// Quiz Showdown calls. The page never knows the answer key: it sends a choice, the server
// says whether it was right and how many points everyone got. The countdown here is only a
// display; the server's own deadline decides whether an answer counts.
import type { QuizGame, QuizRound } from '~/utils/types'

const BASE = 'games/quiz/games'

export function useQuiz() {
  const game = ref<QuizGame | null>(null)
  const lastRound = ref<QuizRound | null>(null)
  const topics = ref<string[]>([])
  const call = useCall(8000)
  const secondsLeft = ref(0)
  let tick: ReturnType<typeof setInterval> | undefined

  function remember(g: QuizGame | null) {
    game.value = g
    if (g) sessionStorage.setItem(gameKey('quiz'), g.id)
    else sessionStorage.removeItem(gameKey('quiz'))
    startClock()
  }

  function startClock() {
    clearInterval(tick)
    const cur = game.value?.current
    if (!cur) {
      secondsLeft.value = 0
      return
    }
    const ends = Date.now() + cur.seconds_left * 1000
    secondsLeft.value = Math.ceil(cur.seconds_left)
    tick = setInterval(async () => {
      secondsLeft.value = Math.max(0, Math.ceil((ends - Date.now()) / 1000))
      if (secondsLeft.value === 0) {
        clearInterval(tick)
        await refresh() // the server closes the round and shows the answer
      }
    }, 250)
  }

  async function refresh() {
    if (!game.value) return
    const g = await call.run(() => api<QuizGame>(`${BASE}/${game.value!.id}`))
    if (g) {
      if (game.value?.current && !g.current && g.history.length) lastRound.value = g.history[g.history.length - 1] ?? null
      remember(g)
    }
  }

  async function loadTopics() {
    const data = await call.run(() => api<{ topics: string[] }>('games/quiz/topics'))
    if (data) topics.value = data.topics
  }

  async function resume() {
    const id = sessionStorage.getItem(gameKey('quiz'))
    if (!id) return
    const g = await call.run(() => api<QuizGame>(`${BASE}/${id}`))
    if (g) {
      lastRound.value = !g.current && g.history.length ? (g.history[g.history.length - 1] ?? null) : null
      remember(g)
    } else if (call.error.value?.status === 404) {
      call.error.value = null // quizzes live in memory: a restarted server forgets open games
      remember(null)
    }
  }

  async function start(topic: string) {
    lastRound.value = null
    const g = await call.run(() => api<QuizGame>(BASE, { body: { topic } }))
    if (g) remember(g)
  }

  // A lost reply (status 0) or a clash (409) means the server's copy decides: re-read the game
  // instead of sending the move again, so an answer is never counted twice.
  const unsure = () => call.error.value?.status === 409 || call.error.value?.status === 0

  async function next() {
    if (call.busy.value || !game.value) return
    const before = lastRound.value
    lastRound.value = null
    const g = await call.run(() => api<QuizGame>(`${BASE}/${game.value!.id}/next`, { body: {} }))
    if (g) remember(g)
    else if (unsure()) await refresh()
    else lastRound.value = before
  }

  async function answer(choice: number) {
    if (call.busy.value || !game.value?.current) return
    const g = await call.run(() => api<QuizGame>(`${BASE}/${game.value!.id}/answer`, { body: { choice } }))
    if (g) {
      lastRound.value = g.last_round ?? null
      remember(g)
    } else if (unsure()) {
      const err = call.error.value
      await refresh()
      if (game.value?.current) call.error.value = err // still open: let the player try again
    }
  }

  function quit() {
    clearInterval(tick)
    lastRound.value = null
    remember(null)
  }

  onBeforeUnmount(() => clearInterval(tick))
  return { game, lastRound, topics, call, secondsLeft, loadTopics, resume, start, next, answer, quit }
}
