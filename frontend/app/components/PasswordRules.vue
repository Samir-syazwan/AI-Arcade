<script setup lang="ts">
// Shown before the player types; ticks update live. The gateway checks the same rules again
// (including the common-password list, which is not sent to the page).
import type { PasswordRules } from '~/utils/types'

const props = defineProps<{
  password: string
  again?: string
  email?: string
  username?: string
  rules: PasswordRules | null
}>()

const checks = computed(() => {
  const r = props.rules ?? { min_length: 10, max_length: 256 }
  const p = props.password
  const lower = p.toLowerCase()
  const list = [
    { ok: p.length >= r.min_length && p.length <= r.max_length, text: `${r.min_length} to ${r.max_length} characters` },
    {
      ok: p.length > 0 && lower !== (props.email ?? '').trim().toLowerCase() && lower !== (props.username ?? '').trim().toLowerCase(),
      text: 'Not the same as your email or username',
    },
  ]
  if (props.again !== undefined) list.push({ ok: p.length > 0 && p === props.again, text: 'Both passwords match' })
  return list
})
const allOk = computed(() => checks.value.every((c) => c.ok))
defineExpose({ allOk })
</script>

<template>
  <div class="rules" aria-live="polite">
    <p class="small muted" style="margin-bottom: 0.3rem">Password rules:</p>
    <ul>
      <li v-for="c in checks" :key="c.text" :class="{ ok: c.ok }">
        <span aria-hidden="true">{{ c.ok ? '✔' : '○' }}</span>
        {{ c.text }}<span class="sr-only">{{ c.ok ? ' (met)' : ' (not met yet)' }}</span>
      </li>
      <li class="muted"><span aria-hidden="true">•</span> Not a common password (checked when you submit)</li>
    </ul>
    <p v-if="allOk" class="small" style="color: var(--green); margin: 0.25rem 0 0">Meets the rules ✔</p>
  </div>
</template>

<style scoped>
.rules { background: #0f0c22; border: 1px solid var(--line); border-radius: 10px; padding: 0.6rem 0.8rem; margin-bottom: 0.9rem; }
ul { list-style: none; margin: 0; padding: 0; font-size: 0.9rem; }
li { color: var(--muted); }
li.ok { color: var(--green); }
</style>
