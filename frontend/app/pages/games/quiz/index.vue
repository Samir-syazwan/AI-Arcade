<script setup lang="ts">
// Quiz Showdown: a TV game show in a 3D studio. The host speaks in a speech bubble, the question
// fills the screen with four big answer buttons (or keys 1–4, or the buzzers on the desk), and the
// three AI contestants' podiums light up only after the server's reveal. The page never sees the
// answer key or the panel's picks while a round is open; the server's clock decides what counts.
import type { Studio } from '~/three/quiz'
import type { Pick } from '~/three/engine'

useHead({ title: 'Quiz Showdown · AI Arcade' })
definePageMeta({ fullscreen: true })
const q = useQuiz()
const { game, lastRound, call, secondsLeft } = q
const audio = useGameAudioPage('quiz')
const board = ref<{ load: () => void } | null>(null)
const topic = ref('')
const hover = ref<Pick | null>(null)
const picked = ref<number | null>(null)
const LETTERS = ['A', 'B', 'C', 'D']
const OPTION_COLORS = ['#ff4f6d', '#3ea8ff', '#ffc53f', '#3fdc8a']
const NAMES: Record<string, string> = { player: 'You', rookie: 'Rookie', professor: 'Professor', joker: 'Joker' }
const LOOKS: Record<string, string> = { player: 'player', rookie: 'rookie', professor: 'professor', joker: 'joker' }

const current = computed(() => game.value?.current ?? null)
const ranked = computed(() =>
  Object.entries(game.value?.scores ?? {}).sort((a, b) => b[1] - a[1] || (a[0] === 'player' ? -1 : 1)),
)
const best = computed(() => ranked.value[0]?.[1] ?? 0)
const winners = computed(() => ranked.value.filter((r) => r[1] === best.value).map((r) => r[0]))
const playerWon = computed(() => game.value?.status === 'finished' && winners.value.includes('player'))
const canAnswer = computed(() => !!current.value && !call.busy.value && secondsLeft.value > 0 && picked.value === null)
const revealing = computed(() => !current.value && !!lastRound.value)
const timerPct = computed(() => (current.value && game.value ? Math.max(0, Math.min(1, secondsLeft.value / game.value.answer_seconds)) : 0))
// What the host says: the server's line for this question or reveal. Status lines below only
// describe the player's own action (locked in, waiting for the server), never a result.
const hostLine = computed(() => {
  if (!game.value) return ''
  if (current.value) return current.value.host
  if (lastRound.value) return lastRound.value.host
  if (game.value.round === 0) return `Welcome to Quiz Showdown! Tonight's topic: ${game.value.topic}. Five rounds, three rivals. Ready?`
  return `On to round ${game.value.round + 1}.`
})
const status = computed(() => {
  if (!current.value) return ''
  if (picked.value !== null && call.busy.value) return `Locked in ${LETTERS[picked.value]}… checking with the judges`
  if (secondsLeft.value === 0) return 'Time! Closing the round…'
  return ''
})
const showFinal = ref(false)

onMounted(async () => {
  await q.resume()
  if (!game.value) await q.loadTopics()
  showFinal.value = game.value?.status === 'finished'
})

// ---------------- 3D scene ----------------
let studio: Studio | null = null
let finalTimer: ReturnType<typeof setTimeout> | undefined
async function onReady(el: HTMLElement) {
  const { createStudio } = await import('~/three/quiz')
  studio = createStudio(el, onPick, (p) => (hover.value = p))
  syncScene()
}
onBeforeUnmount(() => {
  clearTimeout(finalTimer)
  studio?.dispose()
})

function revealView() {
  const r = lastRound.value!
  const picks: Record<string, number | null> = { player: r.late ? null : r.your_choice }
  for (const [who, p] of Object.entries(r.contestants)) picks[who] = p.choice
  return {
    round: r.round, rounds: game.value?.rounds ?? 5, question: r.question, options: r.options,
    correct: r.correct, yours: r.your_choice, late: r.late, picks, points: r.points,
  }
}

function syncScene() {
  if (!studio) return
  const g = game.value
  if (!g) return studio.idle()
  studio.setScores(g.scores)
  if (g.current) {
    studio.question(
      { round: g.current.round, rounds: g.rounds, topic: g.topic, question: g.current.question, options: g.current.options },
      secondsLeft.value, g.answer_seconds,
    )
  } else if (g.status === 'finished' && showFinal.value) {
    studio.finished(g.scores)
  } else if (lastRound.value) {
    studio.reveal(revealView())
  } else {
    studio.idle(g.topic.toUpperCase(), g.round === 0 ? 'Five rounds · 30 seconds each' : `Round ${g.round + 1} is coming up`)
  }
}
watch([() => game.value?.id, () => game.value?.current?.round, () => game.value?.status, lastRound, secondsLeft, showFinal], syncScene)

// New round: clear the local pick. Reveal: sound for right/wrong.
watch(() => current.value?.round, (r) => {
  if (r) {
    picked.value = null
    audio.play('open')
  }
})
watch(lastRound, (r) => {
  if (!r) return
  audio.play(r.your_choice === r.correct && !r.late ? 'success' : 'fail')
})
watch(secondsLeft, (s) => { if (current.value && s > 0 && s <= 5 && picked.value === null) audio.play('tick') })
watch(
  () => game.value?.status,
  (s, before) => {
    if (before === 'playing' && s === 'finished') {
      setTimeout(() => board.value?.load(), 300)
      clearTimeout(finalTimer)
      finalTimer = setTimeout(() => {
        showFinal.value = true
        audio.play(winners.value.includes('player') ? 'success' : 'reveal')
      }, lastRound.value ? 4500 : 0)
    }
    if (s !== 'finished') showFinal.value = false
  },
)

async function answer(i: number) {
  if (!canAnswer.value) return
  audio.unlock()
  audio.play('buzz')
  picked.value = i
  studio?.press(i)
  await q.answer(i)
  if (call.error.value && current.value) picked.value = null // not counted: the player may try again
}

function onPick(p: Pick) {
  if (p.kind === 'answer') answer(Number(p.id))
}

function onKey(e: KeyboardEvent) {
  const target = e.target as HTMLElement
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return
  const n = ['1', '2', '3', '4'].indexOf(e.key)
  if (n >= 0) answer(n)
  else if ((e.key === 'Enter' || e.key === ' ') && revealing.value && game.value?.status === 'playing' && target.tagName !== 'BUTTON') {
    e.preventDefault()
    q.next()
  }
}
onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))

function surprise() {
  const list = q.topics.value
  if (list.length) topic.value = list[Math.floor(Math.random() * list.length)]!
}
function startShow() {
  audio.unlock()
  audio.play('reveal')
  q.start(topic.value)
}
function playAgain() {
  clearTimeout(finalTimer)
  showFinal.value = false
  picked.value = null
  q.quit()
  q.loadTopics()
}
function optionClass(i: number) {
  const r = lastRound.value
  if (revealing.value && r) return { correct: i === r.correct, wrong: i === r.your_choice && i !== r.correct, faded: i !== r.correct && i !== r.your_choice }
  return { chosen: picked.value === i }
}
function whoPicked(i: number) {
  const r = lastRound.value
  if (!r || !revealing.value) return []
  return Object.entries(r.contestants).filter(([, p]) => p.choice === i).map(([who]) => who)
}
</script>

<template>
  <div class="game-solo">
    <GameStage label="Quiz Showdown, 3D TV studio" theme="quiz" @ready="onReady">
      <div class="hud-top">
        <div>
          <p class="hud-title neon-title">🎤 Quiz Showdown</p>
          <p v-if="game" class="topic hud-pass">Topic: {{ game.topic }}</p>
        </div>
        <div v-if="game" class="row" style="gap: 0.4rem">
          <span class="chip" title="Round">🎬 Round {{ Math.max(game.round, 1) }}/{{ game.rounds }}</span>
          <span class="chip" title="Your score">⭐ {{ game.scores.player ?? 0 }}</span>
        </div>
      </div>
      <GameSettings />

      <template v-if="game && !(game.status === 'finished' && showFinal)">
        <div class="studio-row">
          <!-- Host -->
          <SpeechBubble v-if="hostLine" :key="hostLine" speaker="Your host" look="host" :text="hostLine" class="host" />
          <AnimatedScoreboard :scores="game.scores" :names="NAMES" :looks="LOOKS" :gained="revealing ? lastRound?.points : undefined" class="board-hud" />
        </div>

        <div class="cam-buttons">
          <button class="tool-btn" type="button" @click="studio?.overview()">🎥 Studio</button>
          <button class="tool-btn" type="button" @click="studio?.focusBuzzers()">🔴 Buzzers</button>
        </div>

        <p v-if="hover && hover.kind === 'answer' && canAnswer" class="chip hover-hint hud-pass">🔔 Buzz in with {{ hover.label }}</p>

        <div class="hud-bottom play-area">
          <ErrorNotice :error="call.error.value" />
          <!-- Open round or reveal -->
          <section v-if="current || revealing" class="question-card ov-surface" aria-labelledby="q-h">
            <div class="q-top">
              <span class="pill">Round {{ current?.round ?? lastRound?.round }} of {{ game.rounds }}</span>
              <div v-if="current" class="timer" :class="{ low: secondsLeft <= 5 }" role="timer" :aria-label="`${secondsLeft} seconds left`">
                <svg viewBox="0 0 36 36" aria-hidden="true">
                  <circle cx="18" cy="18" r="15.5" class="t-bg" />
                  <circle cx="18" cy="18" r="15.5" class="t-fg" :style="{ strokeDashoffset: `${97.4 * (1 - timerPct)}` }" />
                </svg>
                <span class="mono">{{ secondsLeft }}</span>
              </div>
              <span v-else class="pill" :class="lastRound!.late ? 'yellow' : lastRound!.your_choice === lastRound!.correct ? 'green' : 'red'">
                {{ lastRound!.late ? '⏱ Time’s up' : lastRound!.your_choice === lastRound!.correct ? '✔ Correct!' : '✘ Not this time' }}
              </span>
            </div>
            <h2 id="q-h" class="question">{{ current?.question ?? lastRound?.question }}</h2>
            <div class="answers" role="group" aria-label="Answers">
              <button
                v-for="(o, i) in current?.options ?? lastRound?.options ?? []" :key="i" type="button" class="answer" :class="optionClass(i)"
                :style="{ '--opt': OPTION_COLORS[i] }" :disabled="!canAnswer" :aria-keyshortcuts="String(i + 1)"
                :aria-pressed="picked === i" @click="answer(i)"
              >
                <span class="letter mono" aria-hidden="true">{{ LETTERS[i] }}</span>
                <span class="opt-text">{{ o }}</span>
                <span v-if="revealing" class="picks" aria-hidden="true">
                  <CharacterPortrait v-for="who in whoPicked(i)" :key="who" :look="LOOKS[who]!" :size="22" />
                </span>
                <span v-if="revealing && i === lastRound?.correct" class="sr-only">(correct answer)</span>
                <span v-if="revealing && i === lastRound?.your_choice" class="sr-only">(your answer)</span>
              </button>
            </div>
            <p v-if="status" class="small status" role="status"><span v-if="call.busy.value" class="spinner" aria-hidden="true" /> {{ status }}</p>
            <p v-else-if="current" class="small muted">Press 1–4, click an answer or slap a buzzer. One answer per round; the server's clock decides if it counts.</p>
            <div v-if="revealing && game.status === 'playing'" class="row next-row">
              <BusyNote :busy="call.busy.value" :slow="call.slow.value" label="Writing the next question…" />
              <button class="btn" type="button" :disabled="call.busy.value" autofocus @click="q.next">▶ Round {{ game.round + 1 }} of {{ game.rounds }}</button>
            </div>
          </section>

          <!-- Before round 1 / between rounds without a reveal -->
          <section v-else-if="game.status === 'playing'" class="question-card ov-surface center">
            <h2 class="question">{{ game.round === 0 ? 'The panel is ready.' : `Round ${game.round + 1} is next.` }}</h2>
            <BusyNote :busy="call.busy.value" :slow="call.slow.value" label="Writing the next question…" />
            <button class="btn big" type="button" :disabled="call.busy.value" autofocus @click="q.next">
              {{ game.round === 0 ? '▶ Start round 1' : `▶ Round ${game.round + 1} of ${game.rounds}` }}
            </button>
          </section>

          <QuizPodium :round="revealing ? lastRound : null" :open="!!current" :letters="LETTERS" :picked="picked" />
          <p v-if="game.notice" class="notice warn small" role="status">{{ game.notice }}</p>
        </div>
      </template>

      <!-- Title: pick a topic -->
      <CinematicOverlay :open="!game" kicker="Lights · Camera · Questions" title="Quiz Showdown">
        <p>Five rounds against three AI contestants: the eager Rookie, the know-it-all Professor and the Joker.</p>
        <form class="topic-form" @submit.prevent="startShow">
          <div class="row topics" role="group" aria-label="Suggested topics">
            <button
              v-for="t in q.topics.value" :key="t" type="button" class="btn small" :class="topic === t ? '' : 'secondary'"
              :aria-pressed="topic === t" @click="topic = t"
            >{{ t }}</button>
            <button v-if="q.topics.value.length" type="button" class="btn small secondary" @click="surprise">🎲 Surprise me</button>
          </div>
          <div class="field">
            <label for="topic">Or type your own</label>
            <input id="topic" v-model="topic" type="text" maxlength="40" placeholder="Dinosaurs" autofocus />
            <p class="hint">A subject name only, 2 to 40 letters. Four options, 30 seconds, 10 points per right answer.</p>
          </div>
          <ErrorNotice :error="call.error.value" />
          <BusyNote :busy="call.busy.value" :slow="call.slow.value" label="Writing the first question…" />
          <div class="row" style="justify-content: center">
            <button class="btn" type="submit" :disabled="call.busy.value || topic.trim().length < 2">🎬 Start the show</button>
            <NuxtLink to="/games/quiz/leaderboard" class="btn secondary">Leaderboard</NuxtLink>
          </div>
        </form>
      </CinematicOverlay>

      <!-- Final -->
      <CinematicOverlay
        :open="!!game && game.status === 'finished' && showFinal" kicker="That's the show!"
        :title="playerWon ? (winners.length > 1 ? '🤝 You share the crown!' : '🏆 You won the showdown!') : `🎉 ${winners.map((w) => NAMES[w] ?? w).join(' & ')} win${winners.length > 1 ? '' : 's'}!`"
        :tone="playerWon ? 'good' : 'neutral'"
      >
        <ol class="final-podium">
          <li v-for="([who, pts], i) in ranked" :key="who" :class="{ you: who === 'player', top: pts === best }">
            <span class="place mono">{{ i + 1 }}</span>
            <CharacterPortrait :look="LOOKS[who] ?? 'unknown'" :size="i === 0 ? 64 : 46" :active="pts === best" />
            <strong>{{ NAMES[who] ?? who }}</strong>
            <span class="mono pts">{{ pts }}</span>
          </li>
        </ol>
        <p>You scored <strong>{{ game?.scores.player ?? 0 }}</strong> points. They go on the Quiz Showdown leaderboard.</p>
        <LeaderboardTable ref="board" game="quiz" compact />
        <template #actions>
          <button class="btn" type="button" autofocus @click="playAgain">🔁 Play again</button>
          <NuxtLink to="/games/quiz/leaderboard" class="btn secondary">Full leaderboard</NuxtLink>
        </template>
      </CinematicOverlay>
    </GameStage>
  </div>
</template>

<style scoped>
.neon-title { color: #fff; text-shadow: 0 0 10px #7a5cff, 0 0 22px #ff4fa3; }
.topic { margin: 0.2rem 0 0; font-weight: 700; color: var(--ov-accent); text-shadow: 0 1px 6px #000; }
.studio-row { display: flex; justify-content: space-between; align-items: flex-start; gap: 0.8rem; }
.host { flex: 1; }
.play-area { display: flex; flex-direction: column; gap: 0.55rem; align-items: stretch; width: min(980px, 100%); align-self: center; }
.question-card { padding: 0.9rem 1.1rem; }
.question-card.center { text-align: center; }
.q-top { display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; }
.question { font-size: clamp(1.1rem, 2.4vw, 1.55rem); margin: 0.45rem 0 0.7rem; line-height: 1.3; }
.answers { display: grid; grid-template-columns: 1fr 1fr; gap: 0.5rem; }
.answer {
  position: relative; font: inherit; font-weight: 700; text-align: left; color: #fff; cursor: pointer; display: flex; align-items: center; gap: 0.6rem;
  padding: 0.75rem 0.85rem; border-radius: 14px; border: 2px solid var(--opt);
  background: linear-gradient(90deg, color-mix(in srgb, var(--opt) 35%, #120a30), #120a30 70%);
  transition: transform 0.12s, box-shadow 0.2s, opacity 0.3s;
}
.answer:hover:not(:disabled) { transform: translateY(-2px); box-shadow: 0 0 18px color-mix(in srgb, var(--opt) 60%, transparent); }
.answer:disabled { cursor: default; }
.answer.chosen { box-shadow: 0 0 0 3px #fff, 0 0 22px var(--opt); }
.answer.correct { border-color: var(--ov-good); background: linear-gradient(90deg, color-mix(in srgb, var(--ov-good) 55%, #0b2a1a), #0b2a1a); box-shadow: 0 0 22px color-mix(in srgb, var(--ov-good) 60%, transparent); animation: win 0.6s ease 2; }
.answer.wrong { border-color: var(--ov-bad); background: linear-gradient(90deg, color-mix(in srgb, var(--ov-bad) 45%, #2a0b14), #2a0b14); }
.answer.faded { opacity: 0.45; }
.letter { display: inline-grid; place-items: center; width: 2rem; height: 2rem; flex: none; border-radius: 9px; background: var(--opt); color: #0b0918; font-weight: 900; }
.opt-text { flex: 1; }
.picks { display: flex; gap: 2px; }
.timer { position: relative; width: 3.1rem; height: 3.1rem; display: grid; place-items: center; font-weight: 900; font-size: 1.1rem; }
.timer svg { position: absolute; inset: 0; transform: rotate(-90deg); }
.t-bg { fill: rgba(0, 0, 0, 0.4); stroke: rgba(255, 255, 255, 0.15); stroke-width: 3; }
.t-fg { fill: none; stroke: var(--ov-accent); stroke-width: 3; stroke-linecap: round; stroke-dasharray: 97.4; transition: stroke-dashoffset 0.25s linear; }
.timer.low .t-fg { stroke: var(--ov-bad); }
.timer.low span { color: var(--ov-bad); animation: pulse 0.5s ease-in-out infinite alternate; }
.status { margin: 0.5rem 0 0; color: var(--ov-accent); }
.question-card .small.muted { margin: 0.5rem 0 0; }
.next-row { justify-content: flex-end; margin-top: 0.6rem; align-items: center; }
.btn.big { font-size: 1.1rem; padding: 0.75rem 1.4rem; }
.topics { justify-content: center; margin: 0.6rem 0; }
.topic-form .field { text-align: left; }
.final-podium { list-style: none; padding: 0; margin: 0.4rem 0 0.8rem; display: flex; justify-content: center; align-items: flex-end; gap: 0.8rem; flex-wrap: wrap; }
.final-podium li { display: flex; flex-direction: column; align-items: center; gap: 0.2rem; padding: 0.5rem 0.7rem; border-radius: 14px; background: rgba(255, 255, 255, 0.05); min-width: 90px; }
.final-podium li.top { background: rgba(255, 210, 63, 0.14); box-shadow: 0 0 0 1px var(--ov-accent); }
.final-podium li.you strong { color: #3ee6ff; }
.place { font-weight: 900; opacity: 0.7; }
.pts { font-size: 1.3rem; font-weight: 900; color: var(--ov-accent); }
@keyframes win { 50% { transform: scale(1.03); } }
@keyframes pulse { to { transform: scale(1.15); } }
@media (max-width: 760px) {
  .answers { grid-template-columns: 1fr; }
  .studio-row { flex-direction: column; }
  .board-hud { width: 100%; }
}
@media (prefers-reduced-motion: reduce) {
  .answer, .t-fg { transition: none; }
  .answer.correct, .timer.low span { animation: none; }
}
</style>
