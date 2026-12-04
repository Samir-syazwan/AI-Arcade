// Fridge Wars calls. Cooking runs as a background job on the server; the page polls its progress.
import type { KitchenJob } from '~/utils/types'

const BASE = 'games/kitchen/games'
const POLL_MS = 1500
const ACTIVE = new Set(['queued', 'running'])

export function useKitchen() {
  const job = ref<KitchenJob | null>(null)
  const call = useCall(15000)
  const pollError = ref<ApiError | null>(null)
  let timer: ReturnType<typeof setTimeout> | undefined

  function remember(j: KitchenJob | null) {
    job.value = j
    if (j) sessionStorage.setItem(gameKey('kitchen'), j.id)
    else sessionStorage.removeItem(gameKey('kitchen'))
  }

  function stop() {
    clearTimeout(timer)
    timer = undefined
  }

  function poll() {
    stop()
    if (!job.value || !ACTIVE.has(job.value.status)) return
    timer = setTimeout(async () => {
      try {
        job.value = await api<KitchenJob>(`${BASE}/${job.value!.id}`)
        pollError.value = null
      } catch (err) {
        pollError.value = err as ApiError // keep polling: a busy moment should not lose the dish
      }
      poll()
    }, pollError.value?.retryAfter ? pollError.value.retryAfter * 1000 : POLL_MS)
  }

  async function resume() {
    const id = sessionStorage.getItem(gameKey('kitchen'))
    if (!id) return
    const j = await call.run(() => api<KitchenJob>(`${BASE}/${id}`))
    if (j) {
      job.value = j
      poll()
    } else if (call.error.value?.status === 404) {
      call.error.value = null
      remember(null)
    }
  }

  /** New job, then send the leftovers. Two calls so a refused list does not burn a game. */
  async function cook(ingredients: string[], allergies: string[]) {
    if (call.busy.value) return // one order at a time
    await call.run(async () => {
      let current = job.value
      if (!current || current.status !== 'new') {
        current = await api<KitchenJob>(BASE, { body: {} })
        remember(current)
      }
      job.value = await api<KitchenJob>(`${BASE}/${current.id}/cook`, { body: { ingredients, allergies } })
    })
    // If the reply was lost (connection cut) or the order was already taken, the server's copy
    // decides: re-read the job instead of ordering twice.
    const err = call.error.value
    if (err && job.value && (err.status === 0 || err.status === 409 || err.status >= 500)) {
      try {
        const fresh = await api<KitchenJob>(`${BASE}/${job.value.id}`)
        job.value = fresh
        if (fresh.status !== 'new') call.error.value = null
      } catch { /* keep the original error on screen */ }
    }
    poll()
  }

  function reset() {
    stop()
    remember(null)
    pollError.value = null
  }

  onBeforeUnmount(stop)
  return { job, call, pollError, resume, cook, reset, active: computed(() => !!job.value && ACTIVE.has(job.value.status)) }
}
