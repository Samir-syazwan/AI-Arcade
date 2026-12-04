<script setup lang="ts">
// Midnight Mansion: a cinematic detective game in a 3D house. Click a suspect (in the hall or the
// cast strip) to question them in a conversation box at the bottom of the scene; click a room to
// walk in and search it; keep the notebook and the evidence board; accuse when ready.
// The server decides everything: answers, clues, the verdict. The page shows only what it sends.
import type { Mansion, MansionData } from '~/three/mansion'
import type { Pick } from '~/three/engine'
import { lookFor } from '~/utils/portraits'

useHead({ title: 'Midnight Mansion · AI Arcade' })
definePageMeta({ fullscreen: true })
const m = useMystery()
const { game, call } = m
const { notify, clear: clearNotes } = useNotify()
const audio = useGameAudioPage('mansion')
const board = ref<{ load: () => void } | null>(null)

const MAX_Q = 200
type Panel = 'none' | 'room' | 'files' | 'notebook' | 'board' | 'accuse'
const panel = ref<Panel>('none')
const talkingTo = ref('') // suspect id in conversation
const roomId = ref('')
const question = ref('')
const filesQuery = ref('')
const accSuspect = ref('')
const accWeapon = ref('')
const hover = ref<Pick | null>(null)
const questionEl = ref<HTMLTextAreaElement | null>(null)
const showIntro = ref(false)
const showVerdict = ref(false)

const names = computed(() => Object.fromEntries((game.value?.suspects ?? []).map((s) => [s.id, s.name])))
const weapons = computed(() => Object.fromEntries((game.value?.weapons ?? []).map((w) => [w.id, w.name])))
const playing = computed(() => game.value?.status === 'playing')
const pending = computed(() => game.value?.pending_confirmation ?? null)
const locked = computed(() => call.busy.value || !playing.value || !!pending.value)
const searchedCount = computed(() => game.value?.rooms.filter((r) => r.searched).length ?? 0)
const suspect = computed(() => game.value?.suspects.find((s) => s.id === talkingTo.value) ?? null)
const room = computed(() => game.value?.rooms.find((r) => r.id === roomId.value) ?? null)

// What the suspect in conversation last said: the live stream, or their latest recorded answer.
const exchange = computed(() => {
  const g = game.value
  const id = talkingTo.value
  if (!g || !id) return { q: '', a: '', live: false, thinking: false }
  if (call.busy.value && m.streamingSuspect.value === id) {
    return { q: question.value, a: m.streaming.value, live: true, thinking: !m.streaming.value }
  }
  const h = g.history
  for (let i = h.length - 1; i >= 0; i--) {
    if (h[i]!.type === 'answer' && h[i]!.suspect === id) {
      const q = h[i - 1]?.type === 'question' ? h[i - 1]!.text : ''
      return { q, a: h[i]!.text, live: false, thinking: false }
    }
  }
  return { q: '', a: '', live: false, thinking: false }
})
const earlier = computed(() => {
  const h = game.value?.history ?? []
  const out: { q: string; a: string }[] = []
  for (let i = 0; i < h.length; i++) {
    if (h[i]!.type === 'question' && h[i]!.suspect === talkingTo.value) out.push({ q: h[i]!.text, a: h[i + 1]?.type === 'answer' ? h[i + 1]!.text : '' })
  }
  return out.slice(0, -1).reverse()
})
// Question ideas: the player's own words to edit, never facts about the case.
const IDEAS = ['Where were you at eleven o\'clock?', 'How did you get on with Lord Ashcombe?', 'Did you see anyone near the study?', 'What will you gain from his death?']

// Atmosphere only (what any visitor would see), never evidence: clues come from the server.
const ROOM_MOOD: Record<string, string> = {
  study: 'Rain streaks the tall window. Bookshelves and a heavy desk fill the room, lit by a single lamp.',
  kitchen: 'Copper pans hang over a scrubbed table. The old range ticks in the corner.',
  conservatory: 'Glass panes drum with rain. Palms and orchids crowd the paths between wrought-iron benches.',
  library: 'Shelves climb to the ceiling. Leather chairs face a cold hearth and a ladder rests against the far wall.',
}
const roomHistory = computed(() => (game.value?.history ?? []).filter((h) => h.type === 'search' && h.room === roomId.value))
const clueText = computed(() => Object.fromEntries((game.value?.clues_found ?? []).map((c) => [c.id, c.text])))
const lastFiles = computed(() => [...(game.value?.history ?? [])].reverse().find((h) => h.type === 'files') ?? null)

// ---------------- 3D scene ----------------
let mansion: Mansion | null = null
let host: HTMLElement | null = null
const PREVIEW: MansionData = {
  suspects: Array.from({ length: 5 }, (_, i) => ({ id: `p${i}`, name: '???', role: 'Suspect' })),
  rooms: [
    { id: 'study', name: 'The Study', searched: false }, { id: 'kitchen', name: 'The Kitchen', searched: false },
    { id: 'conservatory', name: 'The Conservatory', searched: false }, { id: 'library', name: 'The Library', searched: false },
  ],
  weapons: [],
}

async function build() {
  if (!host) return
  mansion?.dispose()
  const { createMansion } = await import('~/three/mansion')
  const g = game.value
  mansion = createMansion(host, g ? { suspects: g.suspects, rooms: g.rooms, weapons: g.weapons } : PREVIEW, onPick, (p) => (hover.value = p))
  if (g && !playing.value) mansion.verdict(g.status as 'won' | 'lost', [...g.history].reverse().find((h) => h.type === 'verdict')?.suspect)
}
function onReady(el: HTMLElement) {
  host = el
  build()
}
onBeforeUnmount(() => {
  mansion?.dispose()
  clearNotes()
})

// ---------------- interactions ----------------
function talkTo(id: string) {
  if (!game.value || !playing.value) return
  if (panel.value === 'accuse') {
    accSuspect.value = id
    return
  }
  panel.value = 'none'
  talkingTo.value = id
  mansion?.focus(id)
  mansion?.selectSuspect(id)
  nextTick(() => questionEl.value?.focus({ preventScroll: true }))
}
function endTalk() {
  talkingTo.value = ''
  mansion?.selectSuspect(null)
  mansion?.focus('overview')
}
async function visitRoom(id: string) {
  if (!game.value) return
  talkingTo.value = ''
  mansion?.selectSuspect(null)
  roomId.value = id
  panel.value = 'room'
  await mansion?.focus(id)
}
function openPanel(p: Panel) {
  if (p !== 'none') talkingTo.value = ''
  panel.value = panel.value === p ? 'none' : p
  if (p === 'accuse' && panel.value === 'accuse') mansion?.focus('table')
}
function closePanel() {
  if (panel.value === 'room' || panel.value === 'accuse') mansion?.focus('overview')
  panel.value = 'none'
}

async function onPick(p: Pick) {
  if (!game.value) return
  audio.play('click')
  if (p.kind === 'room') await visitRoom(p.id)
  else if (p.kind === 'suspect') talkTo(p.id)
  else if (p.kind === 'weapon' && playing.value) {
    accWeapon.value = p.id
    panel.value = 'accuse'
  }
}

async function ask() {
  const q = question.value.trim()
  if (!talkingTo.value || !q || locked.value) return
  audio.play('click')
  await m.ask(talkingTo.value, q)
  if (!call.error.value) question.value = ''
}
async function search() {
  if (!room.value || room.value.searched || locked.value) return
  audio.play('click')
  await m.search(room.value.id)
}
async function consult() {
  const q = filesQuery.value.trim()
  if (!q || locked.value) return
  await m.files(q)
  if (!call.error.value) filesQuery.value = ''
}
async function accuse() {
  if (!accSuspect.value || !accWeapon.value || locked.value) return
  audio.play('thunder')
  await m.accuse(accSuspect.value, accWeapon.value)
}
async function retry() {
  const out = await m.retry()
  if (out === 'recorded') {
    question.value = ''
    filesQuery.value = ''
    notify({ title: 'Already on file', text: 'The server had finished that move before the connection dropped. Nothing was sent twice.', icon: '✔', tone: 'good' })
  }
}
function newCase() {
  talkingTo.value = accSuspect.value = accWeapon.value = roomId.value = ''
  panel.value = 'none'
  showVerdict.value = false
  m.newCase()
}

// ---------------- reactions to server state ----------------
watch(() => game.value?.id, (id, before) => {
  if (id !== before) build()
  if (id && playing.value && !game.value!.history.length && sessionStorage.getItem(`mm-intro-${id}`) !== '1') showIntro.value = true
  if (id && !playing.value) showVerdict.value = true
})
watch(() => game.value?.rooms, (r) => r && mansion?.setRooms(r), { deep: true })
watch(accWeapon, (id) => mansion?.selectWeapon(id || null))
watch(() => (panel.value === 'accuse' ? accSuspect.value : null), (id) => { if (panel.value === 'accuse') mansion?.selectSuspect(id || null) })
watch(() => (m.streaming.value ? m.streamingSuspect.value : null), (id) => mansion?.talking(id))
// New evidence: a discovery pop-up per confirmed clue.
watch(() => game.value?.clues_found.map((c) => c.id) ?? [], (now, before) => {
  if (!before || !game.value || now.length <= before.length) return
  const roomNames = Object.fromEntries(game.value.rooms.map((r) => [r.id, r.name]))
  for (const c of game.value.clues_found.filter((x) => !before.includes(x.id))) {
    notify({ title: `Evidence found · ${roomNames[c.room] ?? c.room}`, text: c.text, icon: '📜', tone: 'clue', ms: 9000 })
  }
  audio.play('discover')
})
// A pending "Are you sure?" always brings the accusation panel back.
watch(pending, (p) => {
  if (p) {
    accSuspect.value = p.suspect
    accWeapon.value = p.weapon
    panel.value = 'accuse'
  }
}, { immediate: true })
watch(() => game.value?.status, (s, before) => {
  if (before === 'playing' && (s === 'won' || s === 'lost')) {
    panel.value = 'none'
    talkingTo.value = ''
    mansion?.verdict(s, accSuspect.value)
    audio.play(s === 'won' ? 'success' : 'fail')
    setTimeout(() => (showVerdict.value = true), 1600)
    setTimeout(() => board.value?.load(), 300)
  }
})
function beginCase() {
  showIntro.value = false
  if (game.value) sessionStorage.setItem(`mm-intro-${game.value.id}`, '1')
}

// Keyboard shortcuts (not while typing): R rooms, F files, N notebook, B board, A accuse.
function onKey(e: KeyboardEvent) {
  const t = e.target as HTMLElement
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName) || e.ctrlKey || e.metaKey || e.altKey || !game.value) return
  const map: Record<string, Panel> = { r: 'room', f: 'files', n: 'notebook', b: 'board', a: 'accuse' }
  const p = map[e.key.toLowerCase()]
  if (!p || (!playing.value && p !== 'notebook' && p !== 'board')) return
  e.preventDefault()
  if (p === 'room') {
    const next = game.value.rooms.find((r) => !r.searched) ?? game.value.rooms[0]
    if (next) visitRoom(next.id)
  } else openPanel(p)
}
onMounted(() => {
  window.addEventListener('keydown', onKey)
  m.resume()
})
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <div class="game-solo">
    <GameStage label="Midnight Mansion, 3D view of the house" theme="mansion" @ready="onReady">
      <!-- HUD -->
      <div class="hud-top">
        <div>
          <p class="hud-title">🕯️ Midnight Mansion</p>
          <p v-if="game" class="case-title hud-pass">{{ game.title }}</p>
        </div>
        <div v-if="game" class="row" style="gap: 0.4rem">
          <span class="chip" :class="game.questions_left <= 3 ? 'danger' : game.questions_left <= 6 ? 'warn' : ''" :title="`${game.questions_left} questions left`">
            🕰 {{ game.questions_left }}/{{ game.questions_used + game.questions_left }}
          </span>
          <span class="chip" title="Rooms searched">🔦 {{ searchedCount }}/{{ game.rooms.length }}</span>
          <span class="chip" title="Clues found">📜 {{ game.clues_found.length }}</span>
        </div>
      </div>
      <GameSettings />
      <GameNotifications />

      <template v-if="game">
        <!-- Cast strip: every suspect, always one click away -->
        <nav class="cast" aria-label="Suspects">
          <button
            v-for="s in game.suspects" :key="s.id" type="button" class="cast-btn" :class="{ on: talkingTo === s.id || (panel === 'accuse' && accSuspect === s.id) }"
            :disabled="!playing" :aria-label="`${panel === 'accuse' ? 'Name' : 'Question'} ${s.name}, ${s.role}`" @click="talkTo(s.id)"
          >
            <CharacterPortrait :look="lookFor(s.role, s.name)" :size="50" frame="oval" :active="talkingTo === s.id" :talking="m.streamingSuspect.value === s.id && !!m.streaming.value" />
            <span class="cast-name">{{ s.name.split(' ').slice(-1)[0] }}</span>
          </button>
        </nav>

        <div class="toolbar" role="toolbar" aria-label="Detective tools">
          <button type="button" class="tool-btn" :disabled="!playing" @click="visitRoom((game.rooms.find((r) => !r.searched) ?? game.rooms[0])!.id)">🔦 Rooms <kbd>R</kbd></button>
          <button type="button" class="tool-btn" :aria-pressed="panel === 'files'" :disabled="!playing" @click="openPanel('files')">📁 Case files <kbd>F</kbd></button>
          <button type="button" class="tool-btn" :aria-pressed="panel === 'notebook'" @click="openPanel('notebook')">📓 Notebook <kbd>N</kbd></button>
          <button type="button" class="tool-btn" :aria-pressed="panel === 'board'" @click="openPanel('board')">🧩 Board <kbd>B</kbd></button>
          <button type="button" class="tool-btn accuse" :aria-pressed="panel === 'accuse'" :disabled="!playing" @click="openPanel('accuse')">⚖️ Accuse <kbd>A</kbd></button>
          <button v-if="playing" type="button" class="tool-btn" @click="mansion?.focus('overview')">🏚 Overview</button>
        </div>

        <p v-if="hover && playing && !talkingTo" class="chip hover-hint hud-pass">
          <template v-if="hover.kind === 'room'">🚪 Enter {{ hover.label }}</template>
          <template v-else-if="hover.kind === 'suspect'">{{ panel === 'accuse' ? '⚖️ Name' : '🗣 Question' }} {{ hover.label }}</template>
          <template v-else>⚖️ Choose {{ hover.label }} as the weapon</template>
        </p>

        <!-- Errors outside a conversation, with a safe retry -->
        <div v-if="call.error.value && !talkingTo && panel === 'none'" class="ov-surface err-float">
          <GameErrorBar :error="call.error.value" :can-retry="!!m.failed.value" :busy="call.busy.value" @retry="retry" @dismiss="m.dismissError" />
        </div>
      </template>

      <!-- Interrogation -->
      <GameDialogue
        :open="!!suspect" :name="suspect?.name ?? ''" :role="suspect?.role" :look="suspect ? lookFor(suspect.role, suspect.name) : 'unknown'"
        :text="exchange.a" :live="exchange.live" :thinking="exchange.thinking" close-label="Return" @close="endTalk"
      >
        <template #before>
          <p v-if="exchange.q" class="asked">You asked: “{{ exchange.q }}”</p>
          <p v-else-if="!exchange.a && !exchange.thinking && suspect" class="asked bio">{{ suspect.bio }}</p>
        </template>
        <GameErrorBar :error="call.error.value" :can-retry="!!m.failed.value" :busy="call.busy.value" @retry="retry" @dismiss="m.dismissError" />
        <form class="ask-form" @submit.prevent="ask">
          <label for="question" class="sr-only">Your question for {{ suspect?.name }}</label>
          <textarea
            id="question" ref="questionEl" v-model="question" :maxlength="MAX_Q" rows="2"
            :disabled="locked || (game?.questions_left ?? 0) === 0" :placeholder="game?.questions_left ? 'Ask a question… (Enter to ask)' : 'No questions left. Time to accuse someone.'"
            aria-describedby="q-count" @keydown.enter.exact.prevent="ask"
          />
          <button class="btn" type="submit" :disabled="locked || !question.trim() || (game?.questions_left ?? 0) === 0">
            Ask
          </button>
        </form>
        <div class="ask-meta">
          <span id="q-count" class="small muted">{{ question.length }}/{{ MAX_Q }} · {{ game?.questions_left }} question{{ game?.questions_left === 1 ? '' : 's' }} left · each question costs one</span>
          <div class="ideas" aria-label="Question ideas">
            <button v-for="i in IDEAS" :key="i" type="button" class="idea" :disabled="locked" @click="question = i; questionEl?.focus()">{{ i }}</button>
          </div>
        </div>
        <details v-if="earlier.length" class="earlier">
          <summary>Earlier answers ({{ earlier.length }})</summary>
          <ol>
            <li v-for="(x, i) in earlier" :key="i"><strong>“{{ x.q }}”</strong><br /><em>{{ x.a }}</em></li>
          </ol>
        </details>
      </GameDialogue>

      <!-- Room -->
      <GamePanel :open="panel === 'room' && !!room" :title="room?.name ?? ''" icon="🚪" side="left" @close="closePanel">
        <p class="mood">{{ ROOM_MOOD[roomId] ?? 'A quiet room in the old house, lit by a single lamp.' }}</p>
        <template v-if="roomHistory.length">
          <h3 class="sub">What you found</h3>
          <template v-for="(s, i) in roomHistory" :key="i">
            <p>{{ s.text }}</p>
            <ul v-if="s.clues?.length" class="found">
              <li v-for="id in s.clues" :key="id" class="parchment-card">📜 {{ clueText[id] ?? 'Evidence noted' }}</li>
            </ul>
          </template>
        </template>
        <GameErrorBar :error="call.error.value" :can-retry="!!m.failed.value" :busy="call.busy.value" @retry="retry" @dismiss="m.dismissError" />
        <BusyNote :busy="call.busy.value" :slow="call.slow.value" label="Searching every corner…" />
        <template #footer>
          <div class="row spread">
            <button v-if="room && !room.searched" class="btn" type="button" :disabled="locked" @click="search">🔦 Search the room</button>
            <span v-else class="small muted">✓ Searched. Searching costs no questions.</span>
            <div class="row" style="gap: 0.3rem">
              <button
                v-for="r in game?.rooms.filter((x) => x.id !== roomId) ?? []" :key="r.id" type="button" class="btn secondary small"
                :aria-label="`Go to ${r.name}`" @click="visitRoom(r.id)"
              >{{ r.searched ? '✓' : '🔦' }} {{ r.name.replace(/^The /, '') }}</button>
            </div>
          </div>
        </template>
      </GamePanel>

      <!-- Case files -->
      <GamePanel :open="panel === 'files'" title="Case files" icon="📁" side="left" @close="closePanel">
        <p class="small muted">Ask the archivist. Answers quote the police notes, the coroner's report and the will. Free: no questions used.</p>
        <form class="row files-form" @submit.prevent="consult">
          <label for="files-q" class="sr-only">Search the case files</label>
          <input id="files-q" v-model="filesQuery" type="search" maxlength="200" placeholder="tea, will, timeline…" :disabled="locked" autofocus />
          <button class="btn small" type="submit" :disabled="locked || !filesQuery.trim()">Search</button>
        </form>
        <GameErrorBar :error="call.error.value" :can-retry="!!m.failed.value" :busy="call.busy.value" @retry="retry" @dismiss="m.dismissError" />
        <BusyNote :busy="call.busy.value" :slow="call.slow.value" label="The archivist is reading…" />
        <article v-if="lastFiles" class="parchment-card file-answer">
          <p class="small"><strong>“{{ lastFiles.query }}”</strong></p>
          <p>{{ lastFiles.text }}</p>
          <p v-if="lastFiles.sources?.length" class="small">Sources: {{ lastFiles.sources.join(', ') }}</p>
        </article>
        <p class="small muted">Earlier searches are in the 📓 Notebook.</p>
      </GamePanel>

      <!-- Notebook -->
      <GamePanel :open="panel === 'notebook' && !!game" title="Detective's notebook" icon="📓" side="right" @close="closePanel">
        <EvidenceNotebook v-if="game" :game="game" @question="talkTo" @room="visitRoom" />
      </GamePanel>

      <!-- Evidence board -->
      <GamePanel :open="panel === 'board' && !!game" title="Evidence board" icon="🧩" wide @close="closePanel">
        <EvidenceBoard v-if="game" :game="game" />
      </GamePanel>

      <!-- Accusation -->
      <GamePanel :open="panel === 'accuse' && !!game" title="The accusation" icon="⚖️" side="right" :closable="!pending" @close="closePanel">
        <template v-if="pending">
          <p class="mood">{{ pending.question }}</p>
          <div class="charge parchment-card">
            <p><strong>{{ names[pending.suspect] }}</strong>, with the <strong>{{ weapons[pending.weapon] }}</strong>.</p>
          </div>
          <GameErrorBar :error="call.error.value" :can-retry="!!m.failed.value" :busy="call.busy.value" @retry="retry" @dismiss="m.dismissError" />
          <div class="row" style="justify-content: flex-end; margin-top: 0.8rem">
            <button class="btn secondary" type="button" :disabled="call.busy.value" @click="m.confirm(false)">Not yet</button>
            <button class="btn danger" type="button" :disabled="call.busy.value" @click="m.confirm(true)">
              <span v-if="call.busy.value" class="spinner" aria-hidden="true" /> Yes, accuse
            </button>
          </div>
        </template>
        <template v-else-if="game">
          <p class="small muted">One accusation only. Choose the suspect (or click them in the hall) and the weapon (or click it on the evidence table).</p>
          <fieldset class="pick-set">
            <legend>Who did it?</legend>
            <div class="pick-grid">
              <button
                v-for="s in game.suspects" :key="s.id" type="button" class="pick" :aria-pressed="accSuspect === s.id" :disabled="locked"
                @click="accSuspect = s.id"
              >
                <CharacterPortrait :look="lookFor(s.role, s.name)" :size="44" frame="oval" :active="accSuspect === s.id" />
                <span>{{ s.name }}</span>
              </button>
            </div>
          </fieldset>
          <fieldset class="pick-set">
            <legend>With what?</legend>
            <div class="pick-grid weapons">
              <button
                v-for="w in game.weapons" :key="w.id" type="button" class="pick" :aria-pressed="accWeapon === w.id" :disabled="locked"
                @click="accWeapon = w.id; mansion?.focus('table')"
              >{{ w.name }}</button>
            </div>
          </fieldset>
          <div class="review parchment-card">
            <p v-if="accSuspect && accWeapon">You will accuse <strong>{{ names[accSuspect] }}</strong> with the <strong>{{ weapons[accWeapon] }}</strong>.</p>
            <p v-else>Choose a suspect and a weapon.</p>
            <p class="small">Your case so far: {{ game.clues_found.length }} clue{{ game.clues_found.length === 1 ? '' : 's' }}, {{ searchedCount }}/{{ game.rooms.length }} rooms searched, {{ game.questions_used }} question{{ game.questions_used === 1 ? '' : 's' }} asked.</p>
          </div>
          <GameErrorBar :error="call.error.value" :can-retry="!!m.failed.value" :busy="call.busy.value" @retry="retry" @dismiss="m.dismissError" />
        </template>
        <template v-if="!pending" #footer>
          <button class="btn danger" type="button" :disabled="locked || !accSuspect || !accWeapon" @click="accuse">⚖️ Make the accusation</button>
        </template>
      </GamePanel>

      <!-- Title screen -->
      <CinematicOverlay :open="!game" kicker="A storm. A mansion. A body." title="Midnight Mansion">
        <p>Lord Ashcombe lies dead in his study. Five people were in the house tonight. Question them, search the rooms, read the case files, then name the killer and the weapon.</p>
        <p class="small muted">12 questions. One accusation. Every answer comes from the suspects themselves.</p>
        <ErrorNotice :error="call.error.value" />
        <BusyNote :busy="call.busy.value" :slow="call.slow.value" label="Opening the case file…" />
        <template #actions>
          <button class="btn" type="button" :disabled="call.busy.value" autofocus @click="audio.unlock(); m.start()">🕯️ Open a new case</button>
          <NuxtLink to="/games/mystery/leaderboard" class="btn secondary">Leaderboard</NuxtLink>
        </template>
      </CinematicOverlay>

      <!-- Case intro -->
      <CinematicOverlay :open="showIntro && !!game && playing" kicker="The case" :title="game?.title ?? ''" closable @close="beginCase">
        <p class="intro-text">{{ game?.intro }}</p>
        <p class="small muted">Click a suspect to question them · click a room to search it · N notebook · B evidence board</p>
        <template #actions><button class="btn" type="button" autofocus @click="beginCase">Begin the investigation</button></template>
      </CinematicOverlay>

      <!-- Verdict -->
      <CinematicOverlay
        :open="showVerdict && !!game && !playing" :kicker="game?.status === 'won' ? 'Case closed' : 'The killer walks free'"
        :title="game?.status === 'won' ? '⚖️ Justice is done' : '🌩 Wrong answer'" :tone="game?.status === 'won' ? 'good' : 'bad'" closable low
        @close="showVerdict = false"
      >
        <p class="intro-text">{{ game?.verdict }}</p>
        <p class="small muted">{{ game?.questions_used }} question{{ game?.questions_used === 1 ? '' : 's' }} asked · {{ game?.clues_found.length }} clues found</p>
        <LeaderboardTable ref="board" game="mystery" compact />
        <template #actions>
          <button class="btn" type="button" @click="newCase">New case</button>
          <button class="btn secondary" type="button" @click="showVerdict = false; panel = 'notebook'">Review the notebook</button>
        </template>
      </CinematicOverlay>
      <button v-if="game && !playing && !showVerdict" type="button" class="tool-btn verdict-reopen" @click="showVerdict = true">⚖️ Show the verdict</button>
    </GameStage>
  </div>
</template>

<style scoped>
.case-title { margin: 0.2rem 0 0; font-family: var(--ov-font); font-style: italic; color: #e9d3a3; text-shadow: 0 1px 6px #000; }
.cast { display: flex; gap: 0.5rem; flex-wrap: wrap; }
.cast-btn {
  font: inherit; color: var(--ov-text); background: none; border: 0; cursor: pointer; padding: 0.2rem;
  display: flex; flex-direction: column; align-items: center; gap: 0.15rem; border-radius: 12px;
}
.cast-btn:disabled { cursor: default; opacity: 0.6; }
.cast-btn:hover:not(:disabled) :deep(.portrait) { transform: translateY(-2px); box-shadow: 0 0 0 2px var(--ov-accent); }
.cast-name { font: 700 0.72rem var(--ov-font); text-shadow: 0 1px 4px #000; }
.cast-btn.on .cast-name { color: var(--ov-accent); }
.tool-btn.accuse { border-color: rgba(224, 89, 74, 0.6); }
.err-float { align-self: center; width: min(560px, 100%); padding: 0.7rem 0.9rem; margin-top: auto; }
.asked { margin: 0; font-size: 0.88rem; font-style: italic; opacity: 0.8; }
.asked.bio { font-style: normal; }
.ask-form { display: flex; gap: 0.5rem; align-items: stretch; }
.ask-form textarea { flex: 1; min-height: 2.8rem; resize: vertical; font: inherit; border-radius: 10px; padding: 0.5rem 0.65rem; }
.ask-meta { display: flex; flex-direction: column; gap: 0.35rem; }
.ideas { display: flex; flex-wrap: wrap; gap: 0.3rem; }
.idea {
  font: inherit; font-size: 0.78rem; cursor: pointer; color: inherit; padding: 0.2rem 0.55rem; border-radius: 999px;
  background: rgba(226, 182, 90, 0.1); border: 1px solid var(--ov-line);
}
.idea:hover:not(:disabled) { border-color: var(--ov-accent); }
.idea:disabled { opacity: 0.5; }
.earlier summary { cursor: pointer; color: var(--ov-accent); font-size: 0.88rem; }
.earlier ol { margin: 0.4rem 0 0; padding-left: 1.2rem; display: grid; gap: 0.4rem; font-size: 0.9rem; }
.mood { font-family: var(--ov-font); font-style: italic; line-height: 1.55; }
.sub { font-family: var(--ov-font); color: var(--ov-accent); font-size: 1rem; margin: 0.8rem 0 0.3rem; }
.found { list-style: none; padding: 0; margin: 0.4rem 0 0.8rem; display: grid; gap: 0.45rem; }
.files-form { flex-wrap: nowrap; margin-bottom: 0.6rem; }
.files-form input { flex: 1; }
.file-answer { margin: 0.6rem 0; }
.file-answer p { margin: 0.25rem 0; }
.charge { margin: 0.6rem 0; text-align: center; font-size: 1.05rem; }
.pick-set { border: 0; padding: 0; margin: 0 0 0.8rem; }
.pick-set legend { font-family: var(--ov-font); font-weight: 700; color: var(--ov-accent); margin-bottom: 0.4rem; }
.pick-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(118px, 1fr)); gap: 0.4rem; }
.pick {
  font: inherit; font-size: 0.85rem; color: inherit; cursor: pointer; display: flex; align-items: center; gap: 0.4rem;
  padding: 0.4rem 0.5rem; border-radius: 10px; background: rgba(0, 0, 0, 0.25); border: 1px solid var(--ov-line); text-align: left;
}
.pick[aria-pressed='true'] { border-color: var(--ov-accent); box-shadow: 0 0 0 1px var(--ov-accent); color: var(--ov-accent); }
.pick:disabled { opacity: 0.5; cursor: not-allowed; }
.weapons .pick { justify-content: center; text-align: center; min-height: 2.6rem; }
.review p { margin: 0.2rem 0; }
.intro-text { font-family: var(--ov-font); font-size: 1.05rem; line-height: 1.6; text-align: left; white-space: pre-wrap; }
.verdict-reopen { position: absolute; bottom: 1rem; left: 50%; transform: translateX(-50%); z-index: 4; }
@media (max-width: 640px) {
  .cast-name { display: none; }
  .toolbar kbd { display: none; }
}
</style>
