import type { Board, GameName } from '~/utils/types'

/** Read-only: the page can fetch a board but there is no call that sends a score. */
export function useLeaderboard(game: GameName) {
  const board = ref<Board | null>(null)
  const call = useCall()
  async function load() {
    const data = await call.run(() => api<Board>(`leaderboard/${game}`))
    if (data) board.value = data
  }
  return { board, call, load }
}
