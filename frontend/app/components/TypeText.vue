<script setup lang="ts">
// Text that types itself out (skippable with a click or the Skip button). Streaming text
// (`live`) is shown as it arrives with a caret instead. Screen readers get the whole text at
// once through a hidden live region, never letter by letter.
const props = withDefaults(defineProps<{ text: string; live?: boolean; cps?: number; announce?: boolean }>(), { cps: 55, announce: true })
const emit = defineEmits<{ done: [] }>()
const { animateText } = useGameSettings()
const audio = useGameAudio()
const shown = ref(0)
let timer: ReturnType<typeof setInterval> | undefined

const typing = computed(() => !props.live && shown.value < props.text.length)
const visible = computed(() => (props.live ? props.text : props.text.slice(0, shown.value)))

function stop() {
  clearInterval(timer)
  timer = undefined
}
function skip() {
  stop()
  shown.value = props.text.length
  emit('done')
}
function start() {
  stop()
  if (props.live) return
  if (!animateText.value) return skip()
  shown.value = 0
  const step = Math.max(1, Math.round(props.cps / 30))
  timer = setInterval(() => {
    shown.value = Math.min(props.text.length, shown.value + step)
    if (shown.value % 6 === 0) audio.play('type')
    if (shown.value >= props.text.length) {
      stop()
      emit('done')
    }
  }, 1000 / 30)
}

watch(() => props.text, (now, before) => {
  if (props.live) {
    shown.value = now.length // keep pace with the stream so the saved reply is not retyped
    return
  }
  // A finished stream turning into the saved answer should not retype what was already read.
  if (before && now.startsWith(before) && shown.value >= before.length) shown.value = now.length
  else start()
})
watch(() => props.live, (live) => { if (!live) shown.value = props.text.length })
onMounted(start)
onBeforeUnmount(stop)
defineExpose({ skip, typing })
</script>

<template>
  <span class="type-text" @click="typing && skip()">
    <span aria-hidden="true">{{ visible }}<span v-if="live || typing" class="type-caret">▍</span></span>
    <span v-if="announce" class="sr-only" aria-live="polite">{{ live ? '' : text }}</span>
    <span v-else class="sr-only">{{ text }}</span>
  </span>
</template>

<style scoped>
.type-caret { animation: tt-blink 1s steps(2) infinite; opacity: 0.8; margin-left: 1px; }
@keyframes tt-blink { 50% { opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .type-caret { animation: none; } }
</style>
