<script setup lang="ts">
// A dramatic moment: letterbox bars slide in and a centred card shows a title, the server's
// text and the next actions (the verdict, the final scores, a new room). Not a modal: the scene
// stays visible behind it, and Esc closes it when `closable`.
const props = withDefaults(defineProps<{ open: boolean; kicker?: string; title: string; tone?: 'good' | 'bad' | 'neutral'; closable?: boolean; low?: boolean }>(), {
  tone: 'neutral',
})
const emit = defineEmits<{ close: [] }>()
const el = ref<HTMLElement | null>(null)
const isOpen = computed(() => props.open)
useEscStack(computed(() => props.open && !!props.closable), () => emit('close'))
useOverlayFocus(isOpen, el)
const id = `cin-${Math.random().toString(36).slice(2, 8)}`
</script>

<template>
  <Transition name="cine">
    <div v-if="open" class="cinematic" :class="{ low }">
      <div class="bar top" aria-hidden="true" />
      <section ref="el" class="cine-card ov-surface" :class="tone" role="dialog" :aria-labelledby="id" tabindex="-1" :data-esc-owner="closable ? '' : undefined">
        <p v-if="kicker" class="cine-kicker">{{ kicker }}</p>
        <h2 :id="id" class="cine-title">{{ title }}</h2>
        <div class="cine-body"><slot /></div>
        <div v-if="$slots.actions" class="row cine-actions"><slot name="actions" /></div>
        <button v-if="closable" type="button" class="cine-x" aria-label="Close" @click="emit('close')">✕</button>
      </section>
      <div class="bar bottom" aria-hidden="true" />
    </div>
  </Transition>
</template>

<style scoped>
.cinematic { position: absolute; inset: 0; z-index: 6; display: grid; place-items: center; pointer-events: none; padding: 4.5rem 1rem; }
.cinematic.low { place-items: end center; }
.bar { position: absolute; left: 0; right: 0; height: 9%; background: #000; transition: transform 0.6s ease; }
.bar.top { top: 0; }
.bar.bottom { bottom: 0; }
.cine-card {
  position: relative; pointer-events: auto; text-align: center; max-width: 620px; width: 100%; max-height: 100%; overflow: auto;
  padding: 1.4rem 1.8rem; animation: cine-pop 0.5s cubic-bezier(0.2, 1.3, 0.4, 1);
}
.cine-card.good { box-shadow: 0 0 0 2px var(--ov-good, var(--green)), 0 20px 60px rgba(0, 0, 0, 0.6); }
.cine-card.bad { box-shadow: 0 0 0 2px var(--ov-bad, var(--red)), 0 20px 60px rgba(0, 0, 0, 0.6); }
.cine-kicker { margin: 0; font-size: 0.8rem; letter-spacing: 0.18em; text-transform: uppercase; opacity: 0.8; }
.cine-title { margin: 0.2rem 0 0.6rem; font-family: var(--ov-font, inherit); font-size: clamp(1.5rem, 3.6vw, 2.4rem); color: var(--ov-accent, var(--yellow)); }
.cine-body { font-size: 1rem; line-height: 1.5; }
.cine-actions { justify-content: center; margin-top: 1rem; }
.cine-x { position: absolute; top: 0.6rem; right: 0.6rem; font: inherit; width: 2rem; height: 2rem; border-radius: 10px; cursor: pointer; color: inherit; background: transparent; border: 1px solid var(--ov-line, rgba(255,255,255,0.2)); }
.cine-enter-from .bar.top, .cine-leave-to .bar.top { transform: translateY(-100%); }
.cine-enter-from .bar.bottom, .cine-leave-to .bar.bottom { transform: translateY(100%); }
.cine-enter-from .cine-card, .cine-leave-to .cine-card { opacity: 0; }
.cine-enter-active, .cine-leave-active { transition: opacity 0.4s; }
.cine-enter-active .cine-card, .cine-leave-active .cine-card { transition: opacity 0.4s; }
@keyframes cine-pop { from { transform: scale(0.9); opacity: 0; } to { transform: scale(1); opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .cine-card { animation: none; } .bar { transition: none; } }
</style>
