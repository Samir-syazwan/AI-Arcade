<script setup lang="ts">
// The contextual conversation box at the bottom of the stage: portrait, name, role and what the
// character actually said (streamed live, or typed out and skippable). The page puts the
// question box or choices in the default slot. The scene stays visible above it.
const props = defineProps<{
  open: boolean
  name: string
  role?: string
  look: string
  text?: string
  live?: boolean
  thinking?: boolean
  thinkingLabel?: string
  closeLabel?: string
}>()
const emit = defineEmits<{ close: [] }>()
const box = ref<HTMLElement | null>(null)
const typer = ref<{ skip: () => void; typing: boolean } | null>(null)
const audio = useGameAudio()
const isOpen = computed(() => props.open)
useEscStack(isOpen, () => emit('close'))
useOverlayFocus(isOpen, box)
watch(isOpen, (o) => audio.play(o ? 'open' : 'close'))
const talking = computed(() => !!props.live || !!typer.value?.typing)
</script>

<template>
  <Transition name="dlg">
    <section
      v-if="open" ref="box" class="game-dialogue ov-surface" role="dialog" :aria-label="`Conversation with ${name}`"
      tabindex="-1" data-esc-owner
    >
      <div class="dlg-portrait">
        <CharacterPortrait :look="look" :size="92" frame="oval" :talking="talking" active />
      </div>
      <div class="dlg-body">
        <header class="dlg-head">
          <div>
            <h2 class="dlg-name">{{ name }}</h2>
            <p v-if="role" class="dlg-role">{{ role }}</p>
          </div>
          <div class="row" style="gap: 0.35rem">
            <button v-if="typer?.typing" type="button" class="btn secondary small" @click="typer?.skip()">Skip ⏭</button>
            <button type="button" class="btn secondary small" :aria-label="closeLabel ?? 'Close conversation'" @click="emit('close')">
              {{ closeLabel ?? 'Return' }} ✕
            </button>
          </div>
        </header>
 <slot name="before" />
        <div class="dlg-text" :class="{ empty: !text && !thinking }">
          <p v-if="thinking && !text" class="dlg-thinking" role="status">
            <span class="dots" aria-hidden="true"><i /><i /><i /></span> {{ thinkingLabel ?? `${name} is thinking…` }}
          </p>
          <p v-else-if="text"><TypeText ref="typer" :text="text" :live="live" /></p>
          <slot name="empty" />
        </div>
        <slot />
      </div>
    </section>
  </Transition>
</template>

<style scoped>
.game-dialogue {
  position: relative; display: flex; gap: 1rem; align-items: flex-start; width: min(880px, 100%); align-self: center;
  margin-top: auto; padding: 0.9rem 1.1rem; max-height: 62%; overflow: auto;
}
.dlg-portrait { flex: none; padding-top: 0.2rem; }
.dlg-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 0.5rem; }
.dlg-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 0.5rem; }
.dlg-name { margin: 0; font-family: var(--ov-font, inherit); font-size: 1.25rem; color: var(--ov-accent, var(--yellow)); letter-spacing: 0.02em; }
.dlg-role { margin: 0; font-size: 0.82rem; opacity: 0.8; text-transform: uppercase; letter-spacing: 0.08em; }
.dlg-text { font-family: var(--ov-font, inherit); font-size: 1.06rem; line-height: 1.5; min-height: 2.6em; }
.dlg-text p { margin: 0; white-space: pre-wrap; }
.dlg-text.empty { min-height: 0; }
.dlg-thinking { opacity: 0.85; font-style: italic; }
.dots { display: inline-flex; gap: 3px; margin-right: 0.3rem; vertical-align: middle; }
.dots i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; animation: dot 1.2s infinite ease-in-out; }
.dots i:nth-child(2) { animation-delay: 0.15s; }
.dots i:nth-child(3) { animation-delay: 0.3s; }
@keyframes dot { 0%, 80%, 100% { opacity: 0.25; transform: translateY(0); } 40% { opacity: 1; transform: translateY(-3px); } }
.dlg-enter-active, .dlg-leave-active { transition: transform 0.28s ease, opacity 0.28s ease; }
.dlg-enter-from, .dlg-leave-to { transform: translateY(24px); opacity: 0; }
@media (max-width: 640px) {
  .game-dialogue { flex-direction: column; gap: 0.5rem; max-height: 75%; }
  .dlg-portrait { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  .dots i { animation: none; opacity: 0.8; }
  .dlg-enter-active, .dlg-leave-active { transition: opacity 0.1s; }
  .dlg-enter-from, .dlg-leave-to { transform: none; }
}
</style>
