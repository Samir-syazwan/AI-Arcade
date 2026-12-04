// Open/closed state of the in-game menu (Esc), shared by the stage's menu button and the layout.
export function useGameMenu() {
  const open = useState<boolean>('game-menu-open', () => false)
  return {
    open,
    show: () => (open.value = true),
    hide: () => (open.value = false),
    toggle: () => (open.value = !open.value),
  }
}
