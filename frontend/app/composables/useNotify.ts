// Pop-up notifications on the game stage (a clue found, a dish served). Each one disappears on
// its own after a few seconds or when dismissed. Text comes from server replies only.
export interface GameNote {
  id: number
  title: string
  text?: string
  icon?: string
  tone?: 'info' | 'good' | 'warn' | 'bad' | 'clue'
  ms?: number
}

let next = 1
export function useNotify() {
  const notes = useState<GameNote[]>('game-notes', () => [])
  function dismiss(id: number) {
    notes.value = notes.value.filter((n) => n.id !== id)
  }
  function notify(n: Omit<GameNote, 'id'>) {
    const id = next++
    notes.value = [...notes.value.slice(-3), { ...n, id }]
    setTimeout(() => dismiss(id), n.ms ?? 6000)
    return id
  }
  const clear = () => (notes.value = [])
  return { notes, notify, dismiss, clear }
}
