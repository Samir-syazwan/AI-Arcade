<script setup lang="ts">
// The studio scoreboard: the server's scores, counting up and re-ranking with a slide.
// It only animates numbers the server sent; it never computes a score itself.
const props = defineProps<{ scores: Record<string, number>; names: Record<string, string>; looks: Record<string, string>; gained?: Record<string, number> }>()
const shown = ref<Record<string, number>>({ ...props.scores })
let raf = 0
watch(() => ({ ...props.scores }), (target) => {
  cancelAnimationFrame(raf)
  if (prefersReducedMotion()) return void (shown.value = { ...target })
  const from = { ...shown.value }
  const t0 = performance.now()
  const step = (t: number) => {
    const k = Math.min(1, (t - t0) / 900)
    const e = 1 - (1 - k) ** 3
    shown.value = Object.fromEntries(Object.entries(target).map(([w, v]) => [w, Math.round((from[w] ?? 0) + (v - (from[w] ?? 0)) * e)]))
    if (k < 1) raf = requestAnimationFrame(step)
  }
  raf = requestAnimationFrame(step)
}, { deep: true })
onBeforeUnmount(() => cancelAnimationFrame(raf))
const ranked = computed(() => Object.entries(props.scores).sort((a, b) => b[1] - a[1] || (a[0] === 'player' ? -1 : 1)))
</script>

<template>
  <section class="scoreboard ov-surface" aria-label="Scoreboard">
    <h2 class="sb-title">Scoreboard</h2>
    <TransitionGroup tag="ol" name="rank" class="sb-list">
      <li v-for="([who], i) in ranked" :key="who" :class="{ you: who === 'player', lead: i === 0 && scores[who]! > 0 }">
        <span class="sb-rank mono">{{ i + 1 }}</span>
        <CharacterPortrait :look="looks[who] ?? 'unknown'" :size="28" />
        <span class="sb-name">{{ names[who] ?? who }}</span>
        <span v-if="gained?.[who]" class="sb-gain mono">+{{ gained[who] }}</span>
        <span class="sb-pts mono">{{ shown[who] ?? scores[who] }}</span>
      </li>
    </TransitionGroup>
  </section>
</template>

<style scoped>
.scoreboard { padding: 0.6rem 0.75rem; width: 220px; }
.sb-title { margin: 0 0 0.4rem; font-size: 0.75rem; letter-spacing: 0.16em; text-transform: uppercase; color: var(--ov-accent); }
.sb-list { list-style: none; padding: 0; margin: 0; display: grid; gap: 0.3rem; }
.sb-list li { display: flex; align-items: center; gap: 0.4rem; padding: 0.25rem 0.4rem; border-radius: 10px; background: rgba(255, 255, 255, 0.05); }
.sb-list li.you { box-shadow: inset 0 0 0 1px #3ee6ff; }
.sb-list li.lead .sb-rank { color: var(--ov-accent); }
.sb-rank { width: 1rem; font-weight: 800; opacity: 0.8; }
.sb-name { flex: 1; font-weight: 700; font-size: 0.88rem; }
.sb-pts { font-weight: 900; font-size: 1.05rem; min-width: 2.2rem; text-align: right; }
.sb-gain { color: var(--ov-good); font-size: 0.78rem; font-weight: 800; animation: gain 1.6s ease-out; }
@keyframes gain { from { transform: translateY(6px); opacity: 0; } 30% { opacity: 1; } }
.rank-move { transition: transform 0.6s ease; }
@media (prefers-reduced-motion: reduce) { .rank-move { transition: none; } .sb-gain { animation: none; } }
@media (max-width: 760px) { .scoreboard { width: auto; } }
</style>
