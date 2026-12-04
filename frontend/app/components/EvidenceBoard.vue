<script setup lang="ts">
// A cork board for the player's own theory: suspect cards and the clues the server has
// confirmed, pinned anywhere, joined with red string. Only discovered evidence is ever on it.
// Cards move by dragging or with the arrow keys (Shift = bigger steps). The layout is saved on
// this device for this case. It is a thinking aid only: nothing here is sent to the server.
import type { MysteryGame } from '~/utils/types'
import { lookFor } from '~/utils/portraits'

const props = defineProps<{ game: MysteryGame }>()
const KEY = computed(() => `mm-board-${props.game.id}`)
const W = 1000
const H = 620

interface Card { id: string; kind: 'suspect' | 'clue'; title: string; text: string; look?: string }
const cards = computed<Card[]>(() => [
  ...props.game.suspects.map((s) => ({ id: `s:${s.id}`, kind: 'suspect' as const, title: s.name, text: s.role, look: lookFor(s.role, s.name) })),
  ...props.game.clues_found.map((c) => ({ id: `c:${c.id}`, kind: 'clue' as const, title: props.game.rooms.find((r) => r.id === c.room)?.name ?? c.room, text: c.text })),
])

const pos = ref<Record<string, { x: number; y: number }>>({})
const links = ref<[string, string][]>([])
const linking = ref(false)
const pickedForLink = ref<string | null>(null)
const boardEl = ref<HTMLElement | null>(null)

function defaults() {
  const out: Record<string, { x: number; y: number }> = {}
  let s = 0
  let c = 0
  for (const card of cards.value) {
    if (card.kind === 'suspect') out[card.id] = { x: 30 + (s++ % 5) * 192, y: 24 }
    else {
      out[card.id] = { x: 40 + (c % 4) * 235, y: 210 + Math.floor(c / 4) * 150 + (c % 2) * 14 }
      c++
    }
  }
  return out
}

function load() {
  const base = defaults()
  try {
    const saved = JSON.parse(localStorage.getItem(KEY.value) ?? '{}') as { pos?: typeof pos.value; links?: [string, string][] }
    const ids = new Set(cards.value.map((c) => c.id))
    pos.value = { ...base, ...Object.fromEntries(Object.entries(saved.pos ?? {}).filter(([k]) => ids.has(k))) }
    links.value = (saved.links ?? []).filter(([a, b]) => ids.has(a) && ids.has(b))
  } catch {
    pos.value = base
    links.value = []
  }
}
function save() {
  try {
    localStorage.setItem(KEY.value, JSON.stringify({ pos: pos.value, links: links.value }))
  } catch { /* storage full or private: keep for this visit */ }
}
onMounted(load)
// A newly found clue gets a free spot without moving the others.
watch(() => cards.value.length, () => {
  const base = defaults()
  for (const c of cards.value) if (!pos.value[c.id]) pos.value[c.id] = base[c.id]!
})

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v))
function move(id: string, dx: number, dy: number) {
  const p = pos.value[id]
  if (!p) return
  pos.value = { ...pos.value, [id]: { x: clamp(p.x + dx, 0, W - 170), y: clamp(p.y + dy, 0, H - 90) } }
}

let drag: { id: string; sx: number; sy: number; ox: number; oy: number; scale: number; moved: boolean } | null = null
function down(e: PointerEvent, id: string) {
  if (e.button !== 0) return
  const rect = boardEl.value!.getBoundingClientRect()
  const p = pos.value[id]!
  drag = { id, sx: e.clientX, sy: e.clientY, ox: p.x, oy: p.y, scale: W / rect.width, moved: false }
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
}
function moveDrag(e: PointerEvent) {
  if (!drag) return
  const dx = (e.clientX - drag.sx) * drag.scale
  const dy = (e.clientY - drag.sy) * drag.scale
  if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true
  pos.value = { ...pos.value, [drag.id]: { x: clamp(drag.ox + dx, 0, W - 170), y: clamp(drag.oy + dy, 0, H - 90) } }
}
function up(id: string) {
  if (!drag) return
  const wasDrag = drag.moved
  drag = null
  if (wasDrag) save()
  else if (linking.value) pick(id)
}

function pick(id: string) {
  if (!pickedForLink.value) return void (pickedForLink.value = id)
  if (pickedForLink.value !== id) {
    const a = pickedForLink.value
    const i = links.value.findIndex(([x, y]) => (x === a && y === id) || (x === id && y === a))
    links.value = i >= 0 ? links.value.filter((_, n) => n !== i) : [...links.value, [a, id]]
    save()
  }
  pickedForLink.value = null
}

function key(e: KeyboardEvent, id: string) {
  const step = e.shiftKey ? 40 : 10
  const d: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }
  if (d[e.key]) {
    e.preventDefault()
    move(id, ...d[e.key]!)
    save()
  } else if ((e.key === 'Enter' || e.key === ' ') && linking.value) {
    e.preventDefault()
    pick(id)
  }
}

const center = (id: string) => {
  const p = pos.value[id]
  return p ? { x: p.x + 85, y: p.y + 12 } : { x: 0, y: 0 }
}
function reset() {
  pos.value = defaults()
  links.value = []
  save()
}
</script>

<template>
  <div class="board-wrap">
    <div class="row board-tools">
      <button type="button" class="btn small" :class="linking ? '' : 'secondary'" :aria-pressed="linking" @click="linking = !linking; pickedForLink = null">
        🧵 {{ linking ? 'Connecting: pick two cards' : 'Connect with string' }}
      </button>
      <button type="button" class="btn secondary small" @click="reset">Tidy the board</button>
      <span class="small muted">Drag cards, or focus one and use the arrow keys. Only confirmed evidence is pinned here.</span>
    </div>
    <div ref="boardEl" class="cork" role="application" aria-label="Evidence board" :style="{ aspectRatio: `${W} / ${H}` }">
      <svg class="strings" :viewBox="`0 0 ${W} ${H}`" preserveAspectRatio="none" aria-hidden="true">
        <line v-for="([a, b], i) in links" :key="i" :x1="center(a).x" :y1="center(a).y" :x2="center(b).x" :y2="center(b).y" />
      </svg>
      <div
        v-for="c in cards" :key="c.id" class="pin-card" :class="[c.kind, { picked: pickedForLink === c.id }]" tabindex="0"
        :style="{ left: `${((pos[c.id]?.x ?? 0) / W) * 100}%`, top: `${((pos[c.id]?.y ?? 0) / H) * 100}%` }"
        :aria-label="`${c.kind === 'suspect' ? 'Suspect' : 'Clue from'} ${c.title}: ${c.text}`"
        @pointerdown="down($event, c.id)" @pointermove="moveDrag" @pointerup="up(c.id)" @keydown="key($event, c.id)"
      >
        <span class="pin" aria-hidden="true" />
        <template v-if="c.kind === 'suspect'">
          <CharacterPortrait :look="c.look!" :size="40" frame="square" />
          <span><strong>{{ c.title }}</strong><br /><span class="small">{{ c.text }}</span></span>
        </template>
        <template v-else>
          <span><span class="clue-room">📌 {{ c.title }}</span>{{ c.text }}</span>
        </template>
      </div>
      <p v-if="!game.clues_found.length" class="cork-empty">Search rooms to pin evidence here.</p>
    </div>
  </div>
</template>

<style scoped>
.board-tools { margin-bottom: 0.6rem; gap: 0.5rem; align-items: center; }
.cork {
  position: relative; width: 100%; border-radius: 10px; overflow: hidden; touch-action: none;
  background: #a87a4f radial-gradient(circle at 30% 30%, #b98a5c 0 1px, transparent 2px) 0 0 / 9px 9px;
  box-shadow: inset 0 0 0 10px #5a3a1e, inset 0 0 40px rgba(0, 0, 0, 0.5);
}
.strings { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
.strings line { stroke: #c0182a; stroke-width: 3; stroke-linecap: round; filter: drop-shadow(0 2px 1px rgba(0, 0, 0, 0.4)); }
.pin-card {
  position: absolute; width: 17%; min-height: 3rem; display: flex; gap: 0.4rem; align-items: flex-start; cursor: grab; user-select: none;
  padding: 0.55rem 0.5rem 0.45rem; font: 0.74rem/1.3 Georgia, serif; color: #2a1f12; border-radius: 3px;
  background: #f4e8c8; box-shadow: 2px 4px 10px rgba(0, 0, 0, 0.45);
}
.pin-card.suspect { background: #efe6d6; width: 18%; }
.pin-card.clue:nth-of-type(odd) { transform: rotate(-1.5deg); }
.pin-card.clue:nth-of-type(even) { transform: rotate(1.2deg); }
.pin-card:active { cursor: grabbing; }
.pin-card:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
.pin-card.picked { box-shadow: 0 0 0 3px #c0182a, 2px 4px 10px rgba(0, 0, 0, 0.45); }
.pin { position: absolute; top: -5px; left: 50%; width: 12px; height: 12px; margin-left: -6px; border-radius: 50%; background: radial-gradient(circle at 35% 35%, #ff7a7a, #a10e1e); box-shadow: 0 2px 2px rgba(0, 0, 0, 0.5); }
.clue-room { display: block; font-size: 0.62rem; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase; color: #7a3a1b; }
.cork-empty { position: absolute; bottom: 1rem; left: 0; right: 0; text-align: center; color: #2a1a0c; font-family: Georgia, serif; font-weight: 700; }
@media (max-width: 700px) { .pin-card { font-size: 0.6rem; width: 24%; } .pin-card.suspect { width: 24%; } }
</style>
