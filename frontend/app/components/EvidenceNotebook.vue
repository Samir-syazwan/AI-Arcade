<script setup lang="ts">
// The detective's notebook: everything the server has confirmed so far, nothing more. Evidence
// comes from clues_found, interviews and files from the game history, profiles from the public
// suspect list. Hidden facts never reach the page, so they cannot appear here.
import type { MysteryGame } from '~/utils/types'
import { lookFor } from '~/utils/portraits'

const props = defineProps<{ game: MysteryGame }>()
const emit = defineEmits<{ question: [id: string]; room: [id: string] }>()
type Tab = 'evidence' | 'suspects' | 'interviews' | 'rooms' | 'files' | 'progress'
const tab = ref<Tab>('evidence')
const TABS: [Tab, string][] = [
  ['evidence', '📜 Evidence'], ['suspects', '👥 Suspects'], ['interviews', '🗣 Interviews'],
  ['rooms', '🚪 Rooms'], ['files', '📁 Files'], ['progress', '🕰 Progress'],
]

const names = computed(() => Object.fromEntries(props.game.suspects.map((s) => [s.id, s.name])))
const rooms = computed(() => Object.fromEntries(props.game.rooms.map((r) => [r.id, r.name])))
const clueText = computed(() => Object.fromEntries(props.game.clues_found.map((c) => [c.id, c.text])))

// Question/answer pairs in order, from the history.
const interviews = computed(() => {
  const out: { suspect: string; q: string; a: string }[] = []
  const h = props.game.history
  for (let i = 0; i < h.length; i++) {
    const x = h[i]!
    if (x.type === 'question') {
      const a = h[i + 1]?.type === 'answer' ? h[i + 1]!.text : ''
      out.push({ suspect: x.suspect ?? '', q: x.text, a })
    }
  }
  return out
})
const asked = (id: string) => interviews.value.filter((x) => x.suspect === id).length
const searches = computed(() => props.game.history.filter((h) => h.type === 'search'))
const files = computed(() => props.game.history.filter((h) => h.type === 'files'))
const total = computed(() => props.game.questions_used + props.game.questions_left)
const pct = (a: number, b: number) => (b ? Math.round((a / b) * 100) : 0)

function onKey(e: KeyboardEvent) {
  const i = TABS.findIndex((t) => t[0] === tab.value)
  if (e.key === 'ArrowRight') tab.value = TABS[(i + 1) % TABS.length]![0]
  else if (e.key === 'ArrowLeft') tab.value = TABS[(i + TABS.length - 1) % TABS.length]![0]
  else return
  e.preventDefault()
  nextTick(() => (document.querySelector('.nb-tabs [aria-selected="true"]') as HTMLElement | null)?.focus())
}
</script>

<template>
  <div class="notebook">
    <div class="nb-tabs" role="tablist" aria-label="Notebook sections" @keydown="onKey">
      <button
        v-for="[id, label] in TABS" :key="id" type="button" role="tab" class="nb-tab" :aria-selected="tab === id"
        :tabindex="tab === id ? 0 : -1" @click="tab = id"
      >{{ label }}</button>
    </div>

    <div class="nb-page" role="tabpanel">
      <template v-if="tab === 'evidence'">
        <p class="small muted">{{ game.intro }}</p>
        <ul v-if="game.clues_found.length" class="nb-clues">
          <li v-for="c in game.clues_found" :key="c.id" class="parchment-card">
            <span class="clue-room">📌 {{ rooms[c.room] ?? c.room }}</span>{{ c.text }}
          </li>
        </ul>
        <p v-else class="muted">No evidence yet. Search the rooms or read the case files.</p>
      </template>

      <ul v-else-if="tab === 'suspects'" class="nb-people">
        <li v-for="s in game.suspects" :key="s.id">
          <CharacterPortrait :look="lookFor(s.role, s.name)" :size="58" frame="oval" />
          <div>
            <strong>{{ s.name }}</strong> <span class="small muted">· {{ s.role }}</span>
            <p class="small">{{ s.bio }}</p>
            <p class="small muted">{{ asked(s.id) ? `Questioned ${asked(s.id)} time${asked(s.id) === 1 ? '' : 's'}` : 'Not questioned yet' }}</p>
            <button v-if="game.status === 'playing'" type="button" class="btn secondary small" @click="emit('question', s.id)">🗣 Question</button>
          </div>
        </li>
      </ul>

      <template v-else-if="tab === 'interviews'">
        <ol v-if="interviews.length" class="nb-log">
          <li v-for="(x, i) in interviews" :key="i">
            <p class="q"><strong>You → {{ names[x.suspect] ?? x.suspect }}:</strong> {{ x.q }}</p>
            <p class="a">{{ x.a || '(no answer recorded)' }}</p>
          </li>
        </ol>
        <p v-else class="muted">No interviews yet. Click a suspect to question them.</p>
      </template>

      <ul v-else-if="tab === 'rooms'" class="nb-rooms">
        <li v-for="r in game.rooms" :key="r.id">
          <div class="row spread">
            <strong>{{ r.searched ? '✓' : '🔦' }} {{ r.name }}</strong>
            <button v-if="game.status === 'playing'" type="button" class="btn secondary small" @click="emit('room', r.id)">
              {{ r.searched ? 'Revisit' : 'Go search' }}
            </button>
          </div>
          <template v-for="(s, i) in searches.filter((x) => x.room === r.id)" :key="i">
            <p class="small">{{ s.text }}</p>
            <ul v-if="s.clues?.length" class="small found">
              <li v-for="id in s.clues" :key="id">📜 {{ clueText[id] ?? 'Evidence noted' }}</li>
            </ul>
          </template>
          <p v-if="!r.searched" class="small muted">Not searched yet.</p>
        </li>
      </ul>

      <template v-else-if="tab === 'files'">
        <ol v-if="files.length" class="nb-log">
          <li v-for="(f, i) in files" :key="i">
            <p class="q"><strong>📁 “{{ f.query }}”</strong></p>
            <p class="a">{{ f.text }}</p>
            <p v-if="f.sources?.length" class="small muted">Sources: {{ f.sources.join(', ') }}</p>
          </li>
        </ol>
        <p v-else class="muted">No files consulted yet. Use 📁 Case files.</p>
      </template>

      <div v-else class="nb-progress">
        <div>
          <p><strong>Questions</strong> {{ game.questions_used }} of {{ total }} used</p>
          <div class="meter" role="progressbar" :aria-valuenow="game.questions_used" aria-valuemin="0" :aria-valuemax="total"><span :style="{ width: `${pct(game.questions_used, total)}%` }" /></div>
        </div>
        <div>
          <p><strong>Rooms</strong> {{ game.rooms.filter((r) => r.searched).length }} of {{ game.rooms.length }} searched</p>
          <div class="meter" role="progressbar" :aria-valuenow="game.rooms.filter((r) => r.searched).length" aria-valuemin="0" :aria-valuemax="game.rooms.length"><span :style="{ width: `${pct(game.rooms.filter((r) => r.searched).length, game.rooms.length)}%` }" /></div>
        </div>
        <p><strong>Evidence</strong> {{ game.clues_found.length }} clue{{ game.clues_found.length === 1 ? '' : 's' }} found · <strong>Files</strong> {{ files.length }} consulted</p>
        <p><strong>Suspects questioned</strong> {{ game.suspects.filter((s) => asked(s.id)).length }} of {{ game.suspects.length }}</p>
        <p class="small muted">You have one accusation. Choose it when the evidence points one way.</p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.nb-tabs { display: flex; flex-wrap: wrap; gap: 0.3rem; margin-bottom: 0.8rem; }
.nb-tab {
  font: inherit; font-size: 0.85rem; font-weight: 700; cursor: pointer; color: inherit; opacity: 0.8;
  padding: 0.3rem 0.65rem; border-radius: 999px; background: transparent; border: 1px solid var(--ov-line);
}
.nb-tab[aria-selected='true'] { opacity: 1; background: var(--ov-accent); color: #22140c; border-color: var(--ov-accent); }
.nb-page { font-family: var(--ov-font); }
.nb-clues { list-style: none; padding: 0; margin: 0.6rem 0 0; display: grid; gap: 0.55rem; }
.nb-clues li:nth-child(odd) { transform: rotate(-0.5deg); }
.nb-clues li:nth-child(even) { transform: rotate(0.4deg); }
.clue-room { display: block; font-size: 0.72rem; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: #7a3a1b; margin-bottom: 0.15rem; }
.nb-people, .nb-rooms { list-style: none; padding: 0; margin: 0; display: grid; gap: 0.75rem; }
.nb-people li { display: flex; gap: 0.7rem; align-items: flex-start; }
.nb-people p { margin: 0.2rem 0; }
.nb-rooms li { padding-bottom: 0.6rem; border-bottom: 1px dashed var(--ov-line); }
.nb-rooms p { margin: 0.3rem 0; }
.found { margin: 0.2rem 0 0; padding-left: 1rem; }
.nb-log { padding-left: 1.2rem; margin: 0; display: grid; gap: 0.6rem; }
.nb-log p { margin: 0.1rem 0; }
.nb-log .a { font-style: italic; }
.nb-progress { display: grid; gap: 0.7rem; }
.nb-progress p { margin: 0 0 0.25rem; }
.meter { height: 8px; border-radius: 999px; background: rgba(255, 255, 255, 0.12); overflow: hidden; }
.meter span { display: block; height: 100%; background: var(--ov-accent); }
</style>
