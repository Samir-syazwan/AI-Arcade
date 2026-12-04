<script setup lang="ts">
// A comic-style speech bubble with a small portrait: the quiz host's lines, a crew member's
// remark. The text is what the server sent; it types out unless the player turned that off.
withDefaults(defineProps<{ speaker: string; look?: string; text: string; tail?: 'left' | 'right' | 'bottom'; tone?: string; compact?: boolean }>(), {
  tail: 'left',
})
</script>

<template>
  <div class="bubble-wrap" :class="[`tail-${tail}`, tone, { compact }]">
    <CharacterPortrait v-if="look" :look="look" :size="compact ? 40 : 54" talking />
    <div class="speech ov-surface">
      <p class="speech-who">{{ speaker }}</p>
      <p><TypeText :text="text" /></p>
    </div>
  </div>
</template>

<style scoped>
.bubble-wrap { display: flex; align-items: flex-end; gap: 0.5rem; margin: 0; max-width: 520px; }
.tail-right { flex-direction: row-reverse; }
.speech { position: relative; margin: 0; padding: 0.6rem 0.85rem; border-radius: 16px; }
.speech p { margin: 0; font-size: 0.98rem; line-height: 1.4; }
.compact .speech p { font-size: 0.88rem; }
.speech .speech-who { font-weight: 800; font-size: 0.72rem; letter-spacing: 0.08em; text-transform: uppercase; color: var(--ov-accent, var(--yellow)); margin-bottom: 0.15rem; }
.speech::after {
  content: ''; position: absolute; bottom: 10px; width: 14px; height: 14px; background: inherit;
  border: inherit; border-width: 0 0 1px 1px; transform: rotate(45deg);
}
.tail-left .speech::after { left: -8px; }
.tail-right .speech::after { right: -8px; transform: rotate(-135deg); }
.tail-bottom { flex-direction: column-reverse; align-items: center; }
.tail-bottom .speech::after { left: calc(50% - 7px); bottom: -8px; transform: rotate(-45deg); }
</style>
