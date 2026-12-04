<script setup lang="ts">
// Shows an ApiError. For a 429 it counts down the server's Retry-After: "Try again in N seconds".
import type { ApiError } from '~/composables/useApi'

const props = defineProps<{ error: ApiError | null }>()
const left = ref(0)
let timer: ReturnType<typeof setInterval> | undefined

watch(
  () => props.error,
  (err) => {
    clearInterval(timer)
    left.value = err?.retryAfter ?? 0
    if (left.value > 0) {
      timer = setInterval(() => {
        left.value = Math.max(0, left.value - 1)
        if (left.value === 0) clearInterval(timer)
      }, 1000)
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => clearInterval(timer))

// The gateway's text has a fixed "Try again in N seconds"; the live countdown below replaces it.
const headline = computed(() =>
  (props.error?.message ?? '').replace(/\s*Try again in .*$/i, '') || 'Too many attempts.',
)

function wait(seconds: number) {
  if (seconds < 90) return `${seconds} second${seconds === 1 ? '' : 's'}`
  const minutes = Math.ceil(seconds / 60)
  return `${minutes} minute${minutes === 1 ? '' : 's'}`
}
</script>

<template>
  <div v-if="error" class="notice" :class="error.status === 429 ? 'warn' : 'error'" role="alert">
    <template v-if="error.status === 429">
      <strong>Slow down.</strong>
      {{ headline }}
      <span v-if="left > 0"> Try again in {{ wait(left) }}.</span>
      <span v-else> You can try again now.</span>
    </template>
    <template v-else>{{ error.message }}</template>
  </div>
</template>
