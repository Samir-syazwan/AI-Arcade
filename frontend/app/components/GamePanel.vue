<script setup lang="ts">
// A floating panel over the stage (the notebook, the order ticket, the evidence board). It does
// not cover the whole scene unless `wide`; Esc or the close button closes it and returns focus.
const props = withDefaults(defineProps<{ open: boolean; title: string; icon?: string; side?: 'left' | 'right' | 'center'; wide?: boolean; closable?: boolean }>(), {
  side: 'center', closable: true,
})
const emit = defineEmits<{ close: [] }>()
const el = ref<HTMLElement | null>(null)
const isOpen = computed(() => props.open)
const audio = useGameAudio()
useEscStack(computed(() => props.open && props.closable), () => emit('close'))
useOverlayFocus(isOpen, el)
watch(isOpen, (o) => audio.play(o ? 'open' : 'close'))
const id = `panel-${Math.random().toString(36).slice(2, 8)}`
</script>

<template>
  <Transition name="panel">
    <section
      v-if="open" ref="el" class="game-panel ov-surface" :class="[`side-${side}`, { wide }]" role="dialog"
      :aria-labelledby="id" tabindex="-1" :data-esc-owner="closable ? '' : undefined"
    >
      <header class="panel-head">
        <h2 :id="id"><span v-if="icon" aria-hidden="true">{{ icon }} </span>{{ title }}</h2>
        <slot name="actions" />
        <button v-if="closable" type="button" class="panel-x" aria-label="Close" @click="emit('close')">✕</button>
      </header>
      <div class="panel-body"><slot /></div>
      <footer v-if="$slots.footer" class="panel-foot"><slot name="footer" /></footer>
    </section>
  </Transition>
</template>

<style scoped>
.game-panel {
  position: absolute; z-index: 5; top: 4.2rem; bottom: 0.9rem; width: min(440px, calc(100% - 1.8rem));
  display: flex; flex-direction: column; padding: 0; overflow: hidden;
}
.side-left { left: 0.9rem; }
.side-right { right: 0.9rem; }
.side-center { left: 50%; transform: translateX(-50%); width: min(720px, calc(100% - 1.8rem)); }
.wide { width: min(1100px, calc(100% - 1.8rem)); }
.panel-head { display: flex; align-items: center; gap: 0.6rem; padding: 0.75rem 1rem; border-bottom: 1px solid var(--ov-line, rgba(255, 255, 255, 0.15)); }
.panel-head h2 { margin: 0; flex: 1; font-family: var(--ov-font, inherit); font-size: 1.2rem; color: var(--ov-accent, var(--yellow)); }
.panel-x {
  font: inherit; font-size: 1rem; width: 2rem; height: 2rem; border-radius: 10px; cursor: pointer;
  color: inherit; background: transparent; border: 1px solid var(--ov-line, rgba(255, 255, 255, 0.2));
}
.panel-x:hover { border-color: var(--ov-accent, var(--cyan)); }
.panel-body { flex: 1; overflow: auto; padding: 0.9rem 1rem; }
.panel-foot { padding: 0.7rem 1rem; border-top: 1px solid var(--ov-line, rgba(255, 255, 255, 0.15)); }
.panel-enter-active, .panel-leave-active { transition: opacity 0.22s ease, translate 0.22s ease; }
.panel-enter-from, .panel-leave-to { opacity: 0; translate: 0 14px; }
@media (max-width: 640px) { .game-panel { top: 3.6rem; left: 0.5rem; right: 0.5rem; width: auto; transform: none; } }
@media (prefers-reduced-motion: reduce) { .panel-enter-from, .panel-leave-to { translate: none; } }
</style>
