// Esc closes the top-most game overlay (a conversation, the notebook…), one at a time. While any
// overlay is open the in-game menu leaves Esc alone (GameMenu checks [data-esc-owner]).
type Closer = () => void
const stack: Closer[] = []
let listening = false

function onKey(e: KeyboardEvent) {
  if (e.key !== 'Escape' || e.defaultPrevented || !stack.length) return
  if (document.querySelector('dialog[open]')) return // a native dialog handles its own Esc
  e.preventDefault()
  stack[stack.length - 1]!()
}

export function useEscStack(open: Ref<boolean> | ComputedRef<boolean>, close: Closer) {
  const entry: Closer = () => close()
  const add = () => {
    if (!stack.includes(entry)) stack.push(entry)
    if (!listening && typeof window !== 'undefined') {
      window.addEventListener('keydown', onKey)
      listening = true
    }
  }
  const remove = () => {
    const i = stack.indexOf(entry)
    if (i >= 0) stack.splice(i, 1)
  }
  watch(open, (o) => (o ? add() : remove()), { immediate: true })
  onBeforeUnmount(remove)
}

/** Move focus into an overlay when it opens and back to where it was when it closes. */
export function useOverlayFocus(open: Ref<boolean> | ComputedRef<boolean>, el: Ref<HTMLElement | null>) {
  let before: HTMLElement | null = null
  watch(open, async (o) => {
    if (o) {
      before = document.activeElement as HTMLElement | null
      await nextTick()
      const target = el.value?.querySelector<HTMLElement>('[autofocus], input:not([disabled]), textarea:not([disabled])') ?? el.value
      target?.focus({ preventScroll: true })
    } else if (before && document.contains(before)) {
      before.focus({ preventScroll: true })
      before = null
    }
  }, { immediate: true })
}
