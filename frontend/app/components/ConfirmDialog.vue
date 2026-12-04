<script setup lang="ts">
// Native <dialog>: focus is trapped, Esc cancels, and the page behind is inert.
const props = defineProps<{
  open: boolean
  title: string
  confirmLabel?: string
  cancelLabel?: string
  danger?: boolean
  busy?: boolean
}>()
const emit = defineEmits<{ confirm: []; cancel: [] }>()
const dialog = ref<HTMLDialogElement | null>(null)

watch(
  () => props.open,
  (open) => {
    const el = dialog.value
    if (!el) return
    if (open && !el.open) el.showModal()
    if (!open && el.open) el.close()
  },
  { flush: 'post' },
)
onMounted(() => {
  if (props.open) dialog.value?.showModal()
})
</script>

<template>
  <dialog ref="dialog" :aria-labelledby="'dlg-title'" @cancel.prevent="emit('cancel')">
    <h2 id="dlg-title">{{ title }}</h2>
    <div class="stack"><slot /></div>
    <div class="row" style="justify-content: flex-end; margin-top: 1.25rem">
      <button type="button" class="btn secondary" :disabled="busy" @click="emit('cancel')">
        {{ cancelLabel ?? 'Cancel' }}
      </button>
      <button type="button" class="btn" :class="{ danger }" :disabled="busy" @click="emit('confirm')">
        <span v-if="busy" class="spinner" aria-hidden="true" />
        {{ confirmLabel ?? 'Confirm' }}
      </button>
    </div>
  </dialog>
</template>
