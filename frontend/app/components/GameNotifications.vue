<script setup lang="ts">
// The pop-up stack at the top of the stage (useNotify). Announced politely to screen readers.
const { notes, dismiss } = useNotify()
</script>

<template>
  <div class="game-notes" aria-live="polite" aria-relevant="additions">
    <TransitionGroup name="note">
      <div v-for="n in notes" :key="n.id" class="game-note ov-surface" :class="n.tone ?? 'info'" role="status">
        <span v-if="n.icon" class="note-icon" aria-hidden="true">{{ n.icon }}</span>
        <div class="note-body">
          <strong>{{ n.title }}</strong>
          <p v-if="n.text">{{ n.text }}</p>
        </div>
        <button type="button" class="note-x" aria-label="Dismiss" @click="dismiss(n.id)">✕</button>
      </div>
    </TransitionGroup>
  </div>
</template>

<style scoped>
.game-notes { position: absolute; top: 4.2rem; left: 50%; transform: translateX(-50%); z-index: 7; display: grid; gap: 0.45rem; width: min(440px, calc(100% - 2rem)); pointer-events: none; }
.game-note { pointer-events: auto; display: flex; gap: 0.6rem; align-items: flex-start; padding: 0.6rem 0.8rem; border-left: 4px solid var(--ov-accent, var(--cyan)); }
.game-note.good { border-left-color: var(--ov-good, var(--green)); }
.game-note.warn { border-left-color: var(--yellow); }
.game-note.bad { border-left-color: var(--ov-bad, var(--red)); }
.game-note.clue { background: var(--parchment, #f3e9cf); color: #2a1f12; border-left-color: #8c1c1c; font-family: var(--ov-font, Georgia, serif); }
.note-icon { font-size: 1.4rem; line-height: 1; }
.note-body { flex: 1; min-width: 0; }
.note-body p { margin: 0.15rem 0 0; font-size: 0.9rem; }
.note-x { font: inherit; background: none; border: 0; color: inherit; opacity: 0.6; cursor: pointer; }
.note-enter-active, .note-leave-active { transition: all 0.3s ease; }
.note-enter-from { opacity: 0; transform: translateY(-12px); }
.note-leave-to { opacity: 0; transform: translateX(30px); }
@media (prefers-reduced-motion: reduce) { .note-enter-from, .note-leave-to { transform: none; } }
</style>
