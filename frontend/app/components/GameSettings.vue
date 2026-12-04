<script setup lang="ts">
// The ⚙ button on the stage: sound effects, music and text animation, saved on this device.
const { settings, set } = useGameSettings()
const audio = useGameAudio()
const open = ref(false)
const el = ref<HTMLElement | null>(null)
useEscStack(open, () => (open.value = false))
function toggle(key: 'sound' | 'music' | 'typewriter') {
  audio.unlock()
  set(key, !settings.value[key])
  audio.play('click')
}
function onDoc(e: PointerEvent) {
  if (open.value && el.value && !el.value.contains(e.target as Node)) open.value = false
}
onMounted(() => document.addEventListener('pointerdown', onDoc))
onBeforeUnmount(() => document.removeEventListener('pointerdown', onDoc))
</script>

<template>
  <div ref="el" class="game-settings" :data-esc-owner="open ? '' : undefined">
    <button type="button" class="settings-btn" :aria-expanded="open" aria-controls="game-settings-pop" aria-label="Sound and display settings" title="Settings" @click="open = !open">⚙</button>
    <div v-if="open" id="game-settings-pop" class="settings-pop ov-surface" role="group" aria-label="Settings">
      <label class="set-row"><input type="checkbox" :checked="settings.sound" @change="toggle('sound')" /> 🔊 Sound effects</label>
      <label class="set-row"><input type="checkbox" :checked="settings.music" @change="toggle('music')" /> 🎵 Music</label>
      <label class="set-row">
        <span>🔉 Volume</span>
        <input type="range" min="0" max="1" step="0.05" :value="settings.volume" aria-label="Volume" @input="set('volume', Number(($event.target as HTMLInputElement).value))" />
      </label>
      <label class="set-row"><input type="checkbox" :checked="settings.typewriter" @change="toggle('typewriter')" /> ⌨ Typewriter text</label>
      <p class="small muted" style="margin: 0.3rem 0 0">Your system's reduced-motion setting always shows text at once.</p>
    </div>
  </div>
</template>

<style scoped>
.game-settings { position: absolute; top: 0.9rem; right: 3.7rem; z-index: 8; }
.settings-btn {
  width: 2.4rem; height: 2.4rem; border-radius: 12px; cursor: pointer; font-size: 1.15rem; color: var(--text);
  background: rgba(10, 8, 22, 0.72); border: 1px solid rgba(255, 255, 255, 0.18);
}
.settings-btn:hover { border-color: var(--cyan); }
.settings-pop { position: absolute; right: 0; top: 2.9rem; width: 250px; display: grid; gap: 0.45rem; padding: 0.8rem; }
.set-row { display: flex; align-items: center; gap: 0.5rem; font-weight: 600; margin: 0; cursor: pointer; }
.set-row input[type='range'] { flex: 1; }
</style>
