<script setup lang="ts">
// A themed error with the way forward: the server's message (with the 429 countdown) and, when
// the move can be retried safely, a "Try again" button. The composable decides what retry does.
import type { ApiError } from '~/composables/useApi'

defineProps<{ error: ApiError | null; canRetry?: boolean; busy?: boolean; retryLabel?: string }>()
const emit = defineEmits<{ retry: []; dismiss: [] }>()
</script>

<template>
  <div v-if="error" class="error-bar">
    <ErrorNotice :error="error" />
    <div class="retry-row">
      <button v-if="canRetry" type="button" class="btn small" :disabled="busy" @click="emit('retry')">
        <span v-if="busy" class="spinner" aria-hidden="true" /> {{ retryLabel ?? '↻ Try again' }}
      </button>
      <button type="button" class="btn secondary small" :disabled="busy" @click="emit('dismiss')">Dismiss</button>
    </div>
  </div>
</template>

<style scoped>
.error-bar { display: grid; gap: 0.4rem; }
.error-bar :deep(.notice) { margin: 0; }
</style>
