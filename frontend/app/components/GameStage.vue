<script setup lang="ts">
// The 3D view of a game with a HUD layered on top. The scene itself is created by the page
// (on "ready"); this component only provides the box, the WebGL check and the overlay slot.
import { webglAvailable } from '~/three/engine'

defineProps<{ label: string; theme?: string }>()
const emit = defineEmits<{ ready: [host: HTMLElement] }>()
const host = ref<HTMLElement | null>(null)
const supported = ref(true)
const menu = useGameMenu()

onMounted(() => {
  supported.value = webglAvailable()
  if (supported.value && host.value) emit('ready', host.value)
})
</script>

<template>
  <section class="stage" :class="theme" :aria-label="label">
    <div v-if="supported" ref="host" class="stage-host" />
    <div v-else class="stage-fallback">
      <p>This 3D view needs WebGL, which this browser does not offer.</p>
      <p class="small muted">Every action is still available with the controls on this page.</p>
    </div>
    <div class="hud"><slot /></div>
    <button class="menu-btn" type="button" aria-label="Menu (Esc)" title="Menu (Esc)" @click="menu.show()">☰</button>
  </section>
</template>
