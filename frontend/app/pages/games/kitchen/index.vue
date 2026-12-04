<script setup lang="ts">
// Fridge Wars: a cooking competition in a 3D kitchen. Pick leftovers from the fridge (or the
// ingredient cards on the order ticket), mark allergies, and send the order. The four crew
// members work on the server; their portraits light up with the job's real stage, and each one
// presents their actual output once their step is done. Code checks allergies and the score.
import type { Kitchen, KitchenStage } from '~/three/kitchen'
import type { Pick } from '~/three/engine'
import { CREW, crewLine, crewState, iconFor, lastJudged, type CrewId } from '~/utils/crew'

useHead({ title: 'Fridge Wars · AI Arcade' })
definePageMeta({ fullscreen: true })
const k = useKitchen()
const { job, call, pollError } = k
const { notify, clear: clearNotes } = useNotify()
const audio = useGameAudioPage('kitchen')
const board = ref<{ load: () => void } | null>(null)

const MAX_ITEMS = 12
const PANTRY = ['eggs', 'rice', 'spinach', 'tomato', 'cheese', 'chicken', 'onion', 'garlic', 'carrot', 'mushroom', 'pasta', 'bell pepper', 'milk', 'tofu', 'bread', 'potato']
const ALLERGIES = ['dairy', 'egg', 'peanut', 'tree nut', 'gluten', 'fish', 'shellfish', 'soy', 'sesame', 'mustard']
const basket = ref<string[]>([])
const allergies = ref<string[]>([])
const custom = ref('')
const customError = ref('')
const hover = ref<Pick | null>(null)
const ticketOpen = ref(true)
const talkingTo = ref<CrewId | ''>('')
const presenting = ref(-1) // index into the presentation sequence after a dish is finished
const showResult = ref(false)

const ordering = computed(() => !job.value || job.value.status === 'new')
const finished = computed(() => !!job.value && ['served', 'refused', 'failed'].includes(job.value.status))
const sceneStage = computed<KitchenStage>(() => {
  const j = job.value
  if (!j || j.status === 'new') return 'idle'
  if (j.status === 'served' || j.status === 'refused' || j.status === 'failed') return j.status
  if (['inspecting', 'cooking', 'judging'].includes(j.stage)) return j.stage as KitchenStage
  return 'queued'
})
const judged = computed(() => (job.value ? lastJudged(job.value) : null))
const member = computed(() => CREW.find((c) => c.id === talkingTo.value) ?? null)

// After the dish is done, the crew present their own outputs in order, then the result.
const sequence = computed(() => (job.value ? CREW.filter((c) => crewState(job.value, c.id) === 'done') : []))
const presenter = computed(() => sequence.value[presenting.value] ?? null)
// The newest real output while cooking, shown as a speech bubble.
const latestLine = computed(() => {
  const j = job.value
  if (!j || ordering.value || finished.value) return null
  const done = CREW.filter((c) => crewState(j, c.id) === 'done')
  const last = done[done.length - 1]
  return last ? { member: last, text: crewLine(j, last) } : null
})

// ---------------- 3D scene ----------------
let kitchen: Kitchen | null = null
async function onReady(el: HTMLElement) {
  const { createKitchen } = await import('~/three/kitchen')
  kitchen = createKitchen(el, onPick, (p) => (hover.value = p))
  syncScene()
}
onBeforeUnmount(() => {
  kitchen?.dispose()
  clearNotes()
})

function syncScene() {
  if (!kitchen) return
  const j = job.value
  if (ordering.value) {
    kitchen.setOrder(basket.value)
    kitchen.setAllergies(allergies.value)
  } else if (j) {
    kitchen.setOrder(j.ingredients)
    kitchen.setAllergies(j.allergies)
  }
  kitchen.setStage(sceneStage.value, {
    score: judged.value?.verdict?.score ?? null,
    pass: j?.pass_score ?? 7,
    rejected: j?.pantry.rejected ?? [],
    setAside: (j?.pantry.set_aside ?? []).map((s) => s.item),
  })
}
watch([basket, allergies, () => job.value?.status, () => job.value?.stage, () => job.value?.attempts.length], syncScene, { deep: true })

function onPick(p: Pick) {
  audio.play('click')
  if (p.kind === 'fridge') {
    kitchen?.setFridge(!kitchen.fridgeOpen)
    if (kitchen?.fridgeOpen) kitchen.focusFridge()
    else kitchen?.overview()
    return
  }
  if (!ordering.value) return
  if (p.kind === 'ingredient') toggleItem(p.id)
  else if (p.kind === 'counter') removeItem(p.id)
  else if (p.kind === 'allergy') toggleAllergy(p.id)
  else if (p.kind === 'stove') startCooking()
}

function toggleItem(name: string) {
  if (basket.value.includes(name)) removeItem(name)
  else if (basket.value.length < MAX_ITEMS) basket.value = [...basket.value, name]
}
function removeItem(name: string) {
  basket.value = basket.value.filter((x) => x !== name)
}
function toggleAllergy(a: string) {
  allergies.value = allergies.value.includes(a) ? allergies.value.filter((x) => x !== a) : [...allergies.value, a]
}
function addCustom() {
  customError.value = ''
  for (const raw of custom.value.split(',')) {
    const name = raw.trim().toLowerCase().replace(/\s+/g, ' ')
    if (!name) continue
    if (!/^[a-z][a-z' -]{1,31}$/.test(name)) {
      customError.value = `“${raw.trim()}” is not an ingredient name (letters only, 2 to 32).`
      return
    }
    if (basket.value.length >= MAX_ITEMS) {
      customError.value = `The counter holds ${MAX_ITEMS} items.`
      return
    }
    if (!basket.value.includes(name)) basket.value = [...basket.value, name]
  }
  custom.value = ''
}
async function startCooking() {
  if (!basket.value.length || call.busy.value) return
  audio.unlock()
  audio.play('sizzle')
  kitchen?.setFridge(false)
  await k.cook(basket.value, allergies.value)
  if (!call.error.value) ticketOpen.value = false
}
function again() {
  k.reset()
  basket.value = []
  presenting.value = -1
  showResult.value = false
  talkingTo.value = ''
  ticketOpen.value = true
  kitchen?.overview()
}
function talk(id: CrewId) {
  presenting.value = -1
  talkingTo.value = talkingTo.value === id ? '' : id
}
function nextPresenter() {
  audio.play('click')
  if (presenting.value + 1 < sequence.value.length) presenting.value++
  else skipToResult()
}
function skipToResult() {
  presenting.value = -1
  showResult.value = true
}

onMounted(async () => {
  await k.resume()
  if (job.value && !ordering.value) ticketOpen.value = false
  if (finished.value) showResult.value = true // an old finished order: straight to the result
})

// Crew outputs arriving while the page watches: a short pop-up per finished step.
watch(() => (job.value ? CREW.map((c) => crewState(job.value, c.id)).join(',') : ''), (now, before) => {
  if (!before || !job.value || ordering.value) return
  const b = before.split(',')
  now.split(',').forEach((st, i) => {
    if (st === 'done' && b[i] !== 'done' && !finished.value) {
      notify({ title: `${CREW[i]!.title}: done`, text: crewLine(job.value, CREW[i]!), icon: '✅', tone: 'good', ms: 7000 })
      audio.play('discover')
    }
  })
})
watch(() => job.value?.stage, (s, before) => {
  if (s === 'cooking' && before !== 'cooking') audio.play('sizzle')
})
watch(() => job.value?.status, (s, before) => {
  if (before && ['queued', 'running'].includes(before) && finished.value) {
    talkingTo.value = ''
    audio.play(s === 'served' ? 'success' : 'fail')
    if (sequence.value.length) presenting.value = 0
    else showResult.value = true
    setTimeout(() => board.value?.load(), 300)
  }
})
</script>

<template>
  <div class="game-solo">
    <GameStage label="Fridge Wars, 3D kitchen" theme="kitchen" @ready="onReady">
      <div class="hud-top">
        <p class="hud-title">🍳 Fridge Wars</p>
        <div class="row" style="gap: 0.4rem">
          <span class="chip" title="Items on the counter">🧺 {{ ordering ? basket.length : job?.ingredients.length }}/{{ MAX_ITEMS }}</span>
          <span class="chip" :class="(ordering ? allergies : job?.allergies ?? []).length ? 'warn' : ''" title="Allergies">⚠️ {{ (ordering ? allergies : job?.allergies ?? []).length }}</span>
          <span v-if="job && !ordering" class="chip" title="Attempt">🔁 {{ job.attempt }}/{{ job.max_attempts }}</span>
          <span class="chip" title="Score needed to serve">🎯 {{ job?.pass_score ?? 7 }}+</span>
        </div>
      </div>
      <GameSettings />
      <GameNotifications />

      <!-- The crew -->
      <nav class="crew" aria-label="Kitchen crew">
        <button
          v-for="c in CREW" :key="c.id" type="button" class="crew-btn" :class="crewState(job, c.id)" :aria-pressed="talkingTo === c.id"
          :aria-label="`${c.title} ${c.name}: ${crewState(job, c.id)}`" @click="talk(c.id)"
        >
          <CharacterPortrait :look="c.look" :size="52" :active="talkingTo === c.id || presenter?.id === c.id" :talking="crewState(job, c.id) === 'working'" />
          <span class="crew-title">{{ c.title }}</span>
          <span class="crew-state" aria-hidden="true">
            {{ { idle: '·', waiting: '⏳', working: '🔥', done: '✅', skipped: '—' }[crewState(job, c.id)] }}
          </span>
        </button>
      </nav>

      <div class="toolbar" role="toolbar" aria-label="Kitchen controls">
        <button v-if="ordering" type="button" class="tool-btn" :aria-pressed="ticketOpen" @click="ticketOpen = !ticketOpen">🧾 Order ticket</button>
        <button type="button" class="tool-btn" @click="kitchen?.setFridge(true); kitchen?.focusFridge()">🧊 Open fridge</button>
        <button type="button" class="tool-btn" @click="kitchen?.setFridge(false); kitchen?.overview()">🍳 Kitchen view</button>
        <button v-if="finished && !showResult" type="button" class="tool-btn" @click="skipToResult">🍽 Show the result</button>
      </div>

      <p v-if="hover && ordering" class="chip hover-hint hud-pass">
        <template v-if="hover.kind === 'ingredient'">{{ basket.includes(hover.id) ? '↩ Put back' : '➕ Add' }} {{ hover.label }}</template>
        <template v-else-if="hover.kind === 'counter'">✖ Remove {{ hover.label }}</template>
        <template v-else-if="hover.kind === 'allergy'">{{ allergies.includes(hover.id) ? 'Remove' : 'Add' }} allergy: {{ hover.id }}</template>
        <template v-else-if="hover.kind === 'fridge'">🧊 Open / close the fridge</template>
        <template v-else-if="hover.kind === 'stove'">🔥 Start cooking</template>
      </p>

      <!-- While cooking: the newest real crew output and the live progress -->
      <div v-if="job && !ordering && !finished" class="hud-bottom cooking-row">
        <SpeechBubble v-if="latestLine && !talkingTo" :key="latestLine.member.id" :speaker="latestLine.member.title" :look="latestLine.member.look" :text="latestLine.text" compact />
        <ErrorNotice :error="pollError" />
        <CookingProgress :job="job" />
        <p class="small muted center">The crew works on the server: you can leave and come back.</p>
      </div>

      <!-- Talking to a crew member -->
      <GameDialogue
        :open="!!member && presenting < 0" :name="member?.name ?? ''" :role="member?.title" :look="member?.look ?? 'unknown'"
        :text="member ? crewLine(job, member) : ''" :thinking="false" @close="talkingTo = ''"
      >
        <template v-if="member?.id === 'chef' && job?.attempts.length">
          <details class="recipe-peek">
            <summary>Recipe for attempt {{ job.attempts[job.attempts.length - 1]!.attempt }}</summary>
            <ol><li v-for="(s, i) in job.attempts[job.attempts.length - 1]!.recipe.steps" :key="i">{{ s }}</li></ol>
          </details>
        </template>
        <p v-if="member && crewState(job, member.id) === 'idle'" class="small muted">Send an order to put me to work.</p>
      </GameDialogue>

      <!-- After the dish: each crew member presents their real output -->
      <GameDialogue
        :open="!!presenter" :name="presenter?.name ?? ''" :role="presenter?.title" :look="presenter?.look ?? 'unknown'"
        :text="presenter ? crewLine(job, presenter) : ''" close-label="Skip to result" @close="skipToResult"
      >
        <template v-if="presenter?.id === 'nutritionist' && job?.attempts.length && job.attempts[job.attempts.length - 1]!.allergy_hits.length">
          <p class="safety">⚠ Safety check (code): the recipe mentions {{ job.attempts[job.attempts.length - 1]!.allergy_hits.join(', ') }}, which you are allergic to. It was refused.</p>
        </template>
        <div class="row" style="justify-content: flex-end">
          <span class="small muted">{{ presenting + 1 }} / {{ sequence.length }}</span>
          <button type="button" class="btn" autofocus @click="nextPresenter">{{ presenting + 1 < sequence.length ? 'Next ▶' : 'See the result ▶' }}</button>
        </div>
      </GameDialogue>

      <!-- Order ticket -->
      <GamePanel :open="ordering && ticketOpen" title="Order ticket" icon="🧾" side="left" @close="ticketOpen = false">
        <h3 class="sub">Pick from the fridge <span class="small muted">({{ basket.length }}/{{ MAX_ITEMS }})</span></h3>
        <div class="ing-grid" role="group" aria-label="Ingredients">
          <button
            v-for="p in PANTRY" :key="p" type="button" class="ing-card" :aria-pressed="basket.includes(p)"
            :disabled="!basket.includes(p) && basket.length >= MAX_ITEMS" @click="audio.play('click'); toggleItem(p)"
          >
            <span class="ing-icon" aria-hidden="true">{{ iconFor(p) }}</span>{{ p }}
          </button>
        </div>
        <form class="field add-form" @submit.prevent="addCustom">
          <label for="custom">Something else?</label>
          <div class="row" style="flex-wrap: nowrap">
            <input id="custom" v-model="custom" type="text" maxlength="200" placeholder="frozen peas, lime" aria-describedby="custom-hint" />
            <button class="btn small" type="submit" :disabled="!custom.trim()">Add</button>
          </div>
          <p id="custom-hint" class="hint">Separate with commas. Letters only. The inspector leaves out anything that is not food.</p>
          <p v-if="customError" class="notice error small" role="alert">{{ customError }}</p>
        </form>
        <ul v-if="basket.filter((b) => !PANTRY.includes(b)).length" class="counter-list" aria-label="Your extra items">
          <li v-for="b in basket.filter((x) => !PANTRY.includes(x))" :key="b">{{ iconFor(b) }} {{ b }} <button type="button" class="x" :aria-label="`Remove ${b}`" @click="removeItem(b)">×</button></li>
        </ul>
        <h3 class="sub">Dietary needs <span class="small muted">(code checks every recipe)</span></h3>
        <div class="allergy-grid" role="group" aria-label="Allergies">
          <button v-for="a in ALLERGIES" :key="a" type="button" class="allergy" :aria-pressed="allergies.includes(a)" @click="audio.play('click'); toggleAllergy(a)">
            🚫 {{ a }}
          </button>
        </div>
        <ErrorNotice :error="call.error.value" />
        <BusyNote :busy="call.busy.value" :slow="call.slow.value" label="Sending your order to the kitchen…" />
        <template #footer>
          <div class="row spread">
            <span class="small muted">{{ basket.length ? basket.slice(0, 5).join(', ') + (basket.length > 5 ? '…' : '') : 'Nothing on the counter yet' }}</span>
            <button class="btn" type="button" :disabled="call.busy.value || !basket.length" @click="startCooking">🔥 Start cooking</button>
          </div>
        </template>
      </GamePanel>

      <!-- Idle tip when the ticket is closed -->
      <div v-if="ordering && !ticketOpen" class="ov-surface hud-bottom tip">
        <strong>What's in your fridge?</strong>
        <p class="small muted">Click the fridge to pick leftovers, tap the "No …" magnets for allergies, then click the stove, or open the 🧾 order ticket.</p>
      </div>

      <!-- The dish -->
      <CinematicOverlay
        :open="showResult && finished" :kicker="job?.status === 'served' ? 'The judges have spoken' : job?.status === 'refused' ? 'Sent back' : 'Kitchen trouble'"
        :title="job?.status === 'served' ? job.dish?.recipe.title ?? 'Served!' : job?.status === 'refused' ? '🚫 Dish refused' : '🧯 Nothing was served'"
        :tone="job?.status === 'served' ? 'good' : 'bad'" closable low @close="showResult = false"
      >
        <template v-if="job?.status === 'served' && job.dish">
          <div class="scorecard">
            <span class="score mono">{{ job.dish.verdict.score }}<small>/10</small></span>
            <span class="pill green">Served · pass mark {{ job.pass_score }}</span>
          </div>
          <div class="dish-grid">
            <section>
              <h3 class="sub">Ingredients</h3>
              <ul><li v-for="i in job.dish.recipe.ingredients" :key="i">{{ iconFor(i) }} {{ i }}</li></ul>
            </section>
            <section>
              <h3 class="sub">Method</h3>
              <ol><li v-for="(s, n) in job.dish.recipe.steps" :key="n">{{ s }}</li></ol>
            </section>
          </div>
          <p class="review"><strong>🥗 Nutritionist:</strong> about {{ job.dish.nutrition.calories_per_serving }} kcal per serving. {{ job.dish.nutrition.tip }}</p>
          <p class="review"><strong>🍷 Critic:</strong> “{{ job.dish.verdict.comment }}”</p>
        </template>
        <template v-else-if="job?.status === 'refused'">
          <p>{{ job.reason }}</p>
        </template>
        <template v-else>
          <p>{{ job?.error ?? 'Nothing was served. Try again.' }}</p>
        </template>
        <details v-if="job && job.attempts.length > 1" class="attempt-log">
          <summary>All {{ job.attempts.length }} attempts</summary>
          <ol>
            <li v-for="a in job.attempts" :key="a.attempt">
              <strong>{{ a.recipe.title }}</strong>
              <span v-if="a.verdict"> · {{ a.verdict.score }}/10: {{ a.verdict.comment }}</span>
              <span v-if="a.allergy_hits.length"> · contains {{ a.allergy_hits.join(', ') }}</span>
              <em v-if="a.decision === 'redo' && a.verdict"> Redo: {{ a.verdict.improvement }}</em>
            </li>
          </ol>
        </details>
        <p class="small muted">{{ job?.notice }}</p>
        <LeaderboardTable ref="board" game="kitchen" compact />
        <template #actions>
          <button class="btn" type="button" autofocus @click="again">Cook something else</button>
        </template>
      </CinematicOverlay>
    </GameStage>
  </div>
</template>

<style scoped>
.crew { display: flex; gap: 0.5rem; flex-wrap: wrap; }
.crew-btn {
  position: relative; font: inherit; color: var(--ov-text); background: rgba(20, 12, 6, 0.55); border: 1px solid var(--ov-line);
  border-radius: 14px; cursor: pointer; padding: 0.35rem 0.55rem; display: flex; flex-direction: column; align-items: center; gap: 0.2rem;
}
.crew-btn[aria-pressed='true'] { border-color: var(--ov-accent); }
.crew-btn.working { box-shadow: 0 0 14px rgba(255, 181, 71, 0.55); border-color: var(--ov-accent); }
.crew-btn.waiting :deep(.portrait), .crew-btn.skipped :deep(.portrait) { filter: grayscale(0.6) brightness(0.8); }
.crew-title { font-size: 0.7rem; font-weight: 800; letter-spacing: 0.04em; text-transform: uppercase; }
.crew-state { position: absolute; top: 0.15rem; right: 0.3rem; font-size: 0.85rem; }
.cooking-row { display: flex; flex-direction: column; gap: 0.5rem; align-items: center; }
.center { text-align: center; margin: 0; text-shadow: 0 1px 4px #000; }
.sub { font-size: 0.95rem; margin: 0.4rem 0 0.4rem; color: var(--ov-accent); }
.ing-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(92px, 1fr)); gap: 0.4rem; }
.ing-card {
  font: inherit; font-size: 0.8rem; font-weight: 700; color: #3a2410; cursor: pointer; text-transform: capitalize;
  display: flex; flex-direction: column; align-items: center; gap: 0.15rem; padding: 0.45rem 0.3rem; border-radius: 12px;
  background: linear-gradient(180deg, #fff7ea, #f6e3c4); border: 2px solid transparent; box-shadow: 0 2px 6px rgba(0, 0, 0, 0.35);
  transition: transform 0.15s;
}
.ing-card:hover:not(:disabled) { transform: translateY(-2px); }
.ing-card[aria-pressed='true'] { border-color: #e8762b; background: linear-gradient(180deg, #ffe7c2, #ffc98a); }
.ing-card:disabled { opacity: 0.45; cursor: not-allowed; }
.ing-icon { font-size: 1.6rem; line-height: 1; }
.add-form { margin-top: 0.7rem; }
.counter-list { list-style: none; padding: 0; margin: 0 0 0.6rem; display: flex; flex-wrap: wrap; gap: 0.3rem; }
.counter-list li { padding: 0.2rem 0.3rem 0.2rem 0.55rem; border-radius: 999px; background: rgba(255, 255, 255, 0.08); border: 1px solid var(--ov-line); font-size: 0.85rem; }
.x { font: inherit; background: none; border: 0; color: inherit; opacity: 0.7; cursor: pointer; padding: 0 0.3rem; }
.allergy-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(96px, 1fr)); gap: 0.35rem; margin-bottom: 0.6rem; }
.allergy {
  font: inherit; font-size: 0.8rem; font-weight: 700; color: inherit; cursor: pointer; padding: 0.35rem 0.4rem; border-radius: 10px;
  background: rgba(0, 0, 0, 0.25); border: 1px solid var(--ov-line); text-transform: capitalize;
}
.allergy[aria-pressed='true'] { background: #ffd23f; color: #3a2410; border-color: #ffd23f; }
.tip { max-width: 520px; }
.tip p { margin: 0.2rem 0 0; }
.recipe-peek summary { cursor: pointer; color: var(--ov-accent); font-size: 0.88rem; }
.recipe-peek ol { margin: 0.3rem 0 0; padding-left: 1.2rem; font-size: 0.9rem; }
.safety { margin: 0; padding: 0.45rem 0.6rem; border-radius: 10px; background: rgba(255, 107, 91, 0.15); border: 1px solid var(--ov-bad); font-size: 0.9rem; }
.scorecard { display: flex; align-items: center; justify-content: center; gap: 0.8rem; margin-bottom: 0.6rem; }
.score { font-size: 3rem; font-weight: 900; color: var(--ov-accent); line-height: 1; }
.score small { font-size: 1.2rem; opacity: 0.7; }
.dish-grid { display: grid; grid-template-columns: 1fr 1.6fr; gap: 1rem; text-align: left; }
.dish-grid ul, .dish-grid ol { margin: 0; padding-left: 1.1rem; font-size: 0.9rem; }
.dish-grid ul { list-style: none; padding-left: 0; }
.review { text-align: left; font-size: 0.92rem; margin: 0.5rem 0; }
.attempt-log { text-align: left; margin: 0.6rem 0; }
.attempt-log summary { cursor: pointer; color: var(--ov-accent); }
.attempt-log ol { padding-left: 1.2rem; font-size: 0.88rem; }
@media (max-width: 640px) {
  .dish-grid { grid-template-columns: 1fr; }
  .crew-title { display: none; }
}
</style>
