<script setup lang="ts">
// A painted head-and-shoulders portrait drawn in SVG from the character's look (no image files).
// It matches the outfit of the 3D figure, breathes gently when idle, and its mouth moves while
// the character is talking. Decorative: the name next to it is what screen readers read.
import { PORTRAITS, type PortraitKey } from '~/utils/portraits'

const props = withDefaults(defineProps<{ look: PortraitKey | string; size?: number; talking?: boolean; active?: boolean; dim?: boolean; frame?: 'oval' | 'round' | 'square' }>(), {
  size: 72, frame: 'round',
})
const s = computed(() => PORTRAITS[(props.look as PortraitKey)] ?? PORTRAITS.unknown)
const has = (x: string) => (s.value.extras as string[]).includes(x)
const uid = `p${Math.random().toString(36).slice(2, 8)}`
</script>

<template>
  <span
    class="portrait" :class="[frame, { talking, active, dim }]"
    :style="{ width: `${size}px`, height: `${size * (frame === 'oval' ? 1.22 : 1)}px` }" aria-hidden="true"
  >
    <svg viewBox="0 0 100 100" preserveAspectRatio="xMidYMid slice">
      <defs>
        <radialGradient :id="`${uid}-bg`" cx="50%" cy="35%" r="75%">
          <stop offset="0%" :stop-color="s.bg" stop-opacity="0.65" />
          <stop offset="100%" :stop-color="s.bg" />
        </radialGradient>
        <radialGradient :id="`${uid}-skin`" cx="45%" cy="40%" r="65%">
          <stop offset="0%" :stop-color="s.skin" />
          <stop offset="100%" :stop-color="s.skin" stop-opacity="0.82" />
        </radialGradient>
      </defs>
      <rect width="100" height="100" :fill="`url(#${uid}-bg)`" />
      <g class="bust">
        <!-- shoulders and coat -->
        <path d="M8 104 C10 80 24 72 50 70 C76 72 90 80 92 104 Z" :fill="s.coat" />
        <path d="M38 71 L50 88 L62 71 Z" :fill="s.collar" />
        <path v-if="has('apron')" d="M34 80 L66 80 L68 104 L32 104 Z" fill="#f4f1ea" opacity="0.95" />
        <path v-if="has('tie')" d="M48 74 L52 74 L54 92 L50 97 L46 92 Z" fill="#7a1f2a" />
        <path v-if="has('bowtie')" d="M41 73 L50 77 L59 73 L59 81 L50 77 L41 81 Z" fill="#c31f4a" />
        <path v-if="has('scarf')" d="M36 70 C44 78 56 78 64 70 L66 76 C56 84 44 84 34 76 Z" fill="#b8323a" />
        <g v-if="has('medals')"><circle cx="34" cy="86" r="3.2" fill="#d9b45a" /><circle cx="41" cy="88" r="3.2" fill="#c0c0c0" /><rect x="32.5" y="79" width="3" height="5" fill="#2a4f9a" /><rect x="39.5" y="81" width="3" height="5" fill="#9a2a2a" /></g>
        <g v-if="has('pearls')" fill="#f6f1e6"><circle v-for="i in 9" :key="i" :cx="38 + i * 2.6" :cy="74 + Math.sin((i / 10) * Math.PI) * 5" r="1.5" /></g>
        <rect v-if="has('badge')" x="60" y="82" width="8" height="10" rx="1.5" fill="#ffd23f" />
        <!-- neck and head -->
        <rect x="43" y="56" width="14" height="16" rx="5" :fill="s.skin" />
        <path v-if="s.hairStyle === 'long'" d="M27 40 C26 20 74 20 73 40 L76 74 C66 70 34 70 24 74 Z" :fill="s.hair" />
        <path v-if="s.hairStyle === 'ponytail'" d="M66 32 C80 34 82 52 74 62 C72 50 70 42 64 38 Z" :fill="s.hair" />
        <ellipse cx="50" cy="40" rx="18" ry="21" :fill="`url(#${uid}-skin)`" />
        <ellipse cx="32" cy="42" rx="3" ry="4.5" :fill="s.skin" />
        <ellipse cx="68" cy="42" rx="3" ry="4.5" :fill="s.skin" />
        <!-- hair -->
        <path v-if="s.hairStyle === 'short'" d="M31 38 C30 18 70 16 69 38 C66 28 58 24 50 25 C42 24 34 28 31 38 Z" :fill="s.hair" />
        <path v-else-if="s.hairStyle === 'slick'" d="M31 36 C31 17 70 17 69 36 C64 26 46 22 34 30 Z" :fill="s.hair" />
        <g v-else-if="s.hairStyle === 'bun'"><circle cx="50" cy="16" r="8" :fill="s.hair" /><path d="M31 38 C30 20 70 20 69 38 C64 28 36 28 31 38 Z" :fill="s.hair" /></g>
        <path v-else-if="s.hairStyle === 'long' || s.hairStyle === 'ponytail'" d="M31 40 C29 18 71 18 69 40 C64 26 40 24 31 40 Z" :fill="s.hair" />
        <g v-else-if="s.hairStyle === 'curly'" :fill="s.hair"><circle v-for="i in 7" :key="i" :cx="30 + i * 5.6" :cy="24 + Math.abs(i - 4) * 2" r="6" /></g>
        <g v-else-if="s.hairStyle === 'bald'" :fill="s.hair"><path d="M31 44 C31 36 33 33 35 31 L35 46 Z" /><path d="M69 44 C69 36 67 33 65 31 L65 46 Z" /></g>
        <!-- face -->
        <g class="eyes">
          <ellipse cx="43" cy="41" rx="2" ry="2.3" fill="#1d1612" />
          <ellipse cx="57" cy="41" rx="2" ry="2.3" fill="#1d1612" />
        </g>
        <path d="M39 36 Q43 34 47 36" stroke="#3a2a20" stroke-width="1.4" fill="none" />
        <path d="M53 36 Q57 34 61 36" stroke="#3a2a20" stroke-width="1.4" fill="none" />
        <path d="M50 42 L48 49 L52 49" stroke="#00000033" stroke-width="1.2" fill="none" />
        <g v-if="has('freckles')" fill="#b8643a" opacity="0.6"><circle cx="41" cy="47" r="0.8" /><circle cx="44" cy="48" r="0.8" /><circle cx="56" cy="48" r="0.8" /><circle cx="59" cy="47" r="0.8" /></g>
        <ellipse class="mouth" cx="50" cy="53.5" rx="4.2" ry="1.2" fill="#8a3a32" />
        <path v-if="has('moustache')" d="M42 51 C46 48 50 50 50 50 C50 50 54 48 58 51 C55 52 52 51 50 51.5 C48 51 45 52 42 51 Z" :fill="s.hair === '#c9c9c9' ? '#d0d0d0' : '#2a1d14'" />
        <path v-if="has('beard')" d="M34 46 C36 64 64 64 66 46 C62 58 38 58 34 46 Z" :fill="s.hair" />
        <g v-if="has('glasses')" stroke="#1d1d1d" stroke-width="1.4" fill="#ffffff22"><circle cx="43" cy="41" r="5" /><circle cx="57" cy="41" r="5" /><path d="M48 41 L52 41" /></g>
        <!-- hats -->
        <g v-if="s.hat === 'toque'"><rect x="35" y="16" width="30" height="8" fill="#f7f5f0" /><circle cx="40" cy="12" r="8" fill="#fff" /><circle cx="50" cy="8" r="9" fill="#fff" /><circle cx="60" cy="12" r="8" fill="#fff" /></g>
        <g v-else-if="s.hat === 'cap'"><path d="M31 30 C31 14 69 14 69 30 Z" fill="#1d3550" /><rect x="30" y="28" width="40" height="4" rx="2" fill="#13263a" /><circle cx="50" cy="22" r="2.4" fill="#ffd23f" /></g>
        <g v-else-if="s.hat === 'backcap'"><path d="M31 30 C31 14 69 14 69 30 Z" fill="#ff4f6d" /><path d="M64 28 L80 30 L66 32 Z" fill="#c43a52" /></g>
        <ellipse v-else-if="s.hat === 'beret'" cx="47" cy="22" rx="21" ry="7" fill="#7a1f2a" />
        <g v-else-if="s.hat === 'maid'"><path d="M34 27 C40 20 60 20 66 27 L64 30 L36 30 Z" fill="#f4f1ea" /></g>
        <g v-else-if="s.hat === 'jester'"><path d="M30 30 L22 8 L44 22 L50 4 L56 22 L78 8 L70 30 Z" fill="#c35bff" /><path d="M50 4 L56 22 L44 22 Z" fill="#ffd23f" /><circle cx="22" cy="8" r="3" fill="#ffd23f" /><circle cx="50" cy="4" r="3" fill="#3fdc8a" /><circle cx="78" cy="8" r="3" fill="#ffd23f" /></g>
      </g>
    </svg>
  </span>
</template>

<style scoped>
.portrait {
  display: inline-block; flex: none; overflow: hidden; position: relative;
  border: 2px solid var(--ov-accent, rgba(255, 255, 255, 0.35)); box-shadow: 0 4px 14px rgba(0, 0, 0, 0.5);
  transition: transform 0.25s, box-shadow 0.25s, filter 0.25s;
}
.portrait.round { border-radius: 50%; }
.portrait.oval { border-radius: 50% / 45%; }
.portrait.square { border-radius: 12px; }
.portrait svg { width: 100%; height: 100%; display: block; }
.portrait.active { box-shadow: 0 0 0 3px var(--ov-accent, var(--yellow)), 0 6px 20px rgba(0, 0, 0, 0.6); transform: translateY(-2px); }
.portrait.dim { filter: grayscale(0.7) brightness(0.7); }
.bust { animation: breathe 4.5s ease-in-out infinite; transform-origin: 50% 100%; }
.talking .mouth { animation: talk 0.22s ease-in-out infinite alternate; transform-origin: 50px 53.5px; }
@keyframes breathe { 50% { transform: translateY(-0.8px) scale(1.006); } }
@keyframes talk { from { transform: scaleY(0.6); } to { transform: scaleY(2.6); } }
@media (prefers-reduced-motion: reduce) { .bust, .talking .mouth { animation: none; } }
</style>
