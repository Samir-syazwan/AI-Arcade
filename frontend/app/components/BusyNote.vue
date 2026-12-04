<script setup lang="ts">
defineProps<{ busy: boolean; slow?: boolean; label?: string }>()
</script>

<template>
  <p v-if="busy" class="muted small" role="status" aria-live="polite">
    <span class="spinner" aria-hidden="true" /> {{ label ?? 'Working…' }}
    <span v-if="slow"> The AI is taking longer than usual: hang on, or try again in a moment.</span>
  </p>
</template>
