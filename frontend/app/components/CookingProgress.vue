<script setup lang="ts">
// The kitchen's real progress, step by step, from the job's stage and event list: order in →
// pantry check → cooking (or revising, on a redo) → tasting → result. A step only turns green
// once the server has moved past it. Attempt dots show each judged attempt's actual score.
import type { KitchenJob } from '~/utils/types'

const props = defineProps<{ job: KitchenJob }>()
const ORDER = ['queued', 'inspecting', 'cooking', 'judging', 'final'] as const
type Step = (typeof ORDER)[number]

const current = computed<Step>(() => {
  const s = props.job.stage
  if (['served', 'refused', 'failed'].includes(props.job.status)) return 'final'
  if (s === 'inspecting' || s === 'cooking' || s === 'judging') return s
  return 'queued'
})
const idx = computed(() => ORDER.indexOf(current.value))
const finished = computed(() => current.value === 'final')
const label = (s: Step) => {
  if (s === 'queued') return '🧾 Order in'
  if (s === 'inspecting') return '🔍 Pantry check'
  if (s === 'cooking') return props.job.attempt > 1 && (idx.value >= 2) ? `🔁 Revising · try ${props.job.attempt}` : '🔥 Cooking'
  if (s === 'judging') return '🍷 Tasting'
  if (props.job.status === 'served') return '🍽 Served'
  if (props.job.status === 'refused') return '🚫 Refused'
  if (props.job.status === 'failed') return '🧯 Stopped'
  return '🍽 Result'
}
const state = (i: number) => (finished.value ? (i === ORDER.length - 1 ? 'final' : 'done') : i < idx.value ? 'done' : i === idx.value ? 'now' : 'todo')

// How long the current step has been running, timed from when this page first saw it.
const since = ref(Date.now())
const now = ref(Date.now())
let t: ReturnType<typeof setInterval> | undefined
watch(() => `${props.job.stage}:${props.job.attempt}`, () => (since.value = Date.now()))
onMounted(() => (t = setInterval(() => (now.value = Date.now()), 1000)))
onBeforeUnmount(() => clearInterval(t))
const elapsed = computed(() => Math.max(0, Math.round((now.value - since.value) / 1000)))
const NOW_TEXT: Record<string, string> = {
  queued: 'Your order is waiting for a free station…',
  inspecting: 'The pantry inspector is checking every item…',
  cooking: 'The chef is writing the recipe and the nutritionist will review it…',
  judging: 'The critic is tasting the finished recipe…',
}
</script>

<template>
  <div class="cooking-progress ov-surface" aria-live="polite">
    <ol class="cp-steps">
      <li v-for="(s, i) in ORDER" :key="s" :class="state(i)" :aria-current="state(i) === 'now' ? 'step' : undefined">
        <span class="cp-dot" aria-hidden="true" />{{ label(s) }}
      </li>
    </ol>
    <div class="cp-foot">
      <p v-if="!finished" class="small"><span class="spinner" aria-hidden="true" /> {{ NOW_TEXT[current] ?? 'Working…' }} <span class="muted mono">{{ elapsed }}s</span></p>
      <div class="cp-attempts" :aria-label="`Attempt ${job.attempt} of ${job.max_attempts}`">
        <span class="small muted">Attempts</span>
        <span
          v-for="n in job.max_attempts" :key="n" class="cp-try"
          :class="{ used: n <= job.attempt, pass: (job.attempts[n - 1]?.verdict?.score ?? 0) >= job.pass_score, fail: job.attempts[n - 1] && ((job.attempts[n - 1]?.verdict?.score ?? 0) < job.pass_score) }"
          :title="job.attempts[n - 1]?.verdict ? `Attempt ${n}: ${job.attempts[n - 1]!.verdict!.score}/10` : `Attempt ${n}`"
        >{{ job.attempts[n - 1]?.verdict?.score ?? (job.attempts[n - 1]?.allergy_hits.length ? '⚠' : n) }}</span>
        <span class="small muted">· pass {{ job.pass_score }}+</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.cooking-progress { padding: 0.7rem 0.9rem; width: min(760px, 100%); align-self: center; }
.cp-steps { display: flex; list-style: none; padding: 0; margin: 0; gap: 0.3rem; flex-wrap: wrap; }
.cp-steps li {
  flex: 1; min-width: 110px; display: flex; align-items: center; gap: 0.4rem; font-size: 0.85rem; font-weight: 700;
  padding: 0.35rem 0.6rem; border-radius: 10px; border: 1px solid var(--ov-line); opacity: 0.55;
}
.cp-steps li.done { opacity: 1; color: var(--ov-good); border-color: color-mix(in srgb, var(--ov-good) 50%, transparent); }
.cp-steps li.now { opacity: 1; color: var(--ov-accent); border-color: var(--ov-accent); box-shadow: 0 0 12px color-mix(in srgb, var(--ov-accent) 40%, transparent); }
.cp-steps li.final { opacity: 1; color: var(--ov-accent); border-color: var(--ov-accent); }
.cp-dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor; flex: none; }
.now .cp-dot { animation: cp-pulse 1s infinite; }
@keyframes cp-pulse { 50% { transform: scale(1.7); opacity: 0.5; } }
.cp-foot { display: flex; justify-content: space-between; align-items: center; gap: 0.6rem; flex-wrap: wrap; margin-top: 0.45rem; }
.cp-foot p { margin: 0; }
.cp-attempts { display: flex; align-items: center; gap: 0.3rem; }
.cp-try {
  display: inline-grid; place-items: center; width: 1.6rem; height: 1.6rem; border-radius: 50%; font: 800 0.75rem var(--mono);
  border: 1px solid var(--ov-line); opacity: 0.5;
}
.cp-try.used { opacity: 1; }
.cp-try.pass { background: var(--ov-good); color: #10200f; border-color: var(--ov-good); }
.cp-try.fail { background: color-mix(in srgb, var(--ov-bad) 75%, transparent); color: #fff; border-color: var(--ov-bad); }
@media (prefers-reduced-motion: reduce) { .now .cp-dot { animation: none; } }
</style>
