<script setup lang="ts">
// The three AI contestants (and the player) as podium cards. While a round is open nothing about
// their answers is known on this page (the server keeps them until the reveal); after the
// server's reveal each card shows the contestant's own pick, whether it was right, and why.
import type { QuizRound } from '~/utils/types'

const props = defineProps<{ round: QuizRound | null; open: boolean; letters: string[]; picked: number | null }>()
const PANEL = [
  { id: 'rookie', name: 'Rookie', look: 'rookie', vibe: 'Eager, sometimes too fast' },
  { id: 'professor', name: 'Professor', look: 'professor', vibe: 'Calm and well read' },
  { id: 'joker', name: 'Joker', look: 'joker', vibe: 'Plays for laughs' },
]
const pick = (id: string) => props.round?.contestants[id] ?? null
const right = (id: string) => !!props.round && pick(id)?.choice === props.round.correct
</script>

<template>
  <ul class="podiums" aria-label="Contestants">
    <li v-for="c in PANEL" :key="c.id" class="podium ov-surface" :class="round && !open ? (right(c.id) ? 'right' : 'wrong') : ''">
      <CharacterPortrait :look="c.look" :size="46" :active="!!round && !open && right(c.id)" :dim="!!round && !open && !right(c.id)" />
      <div class="pod-body">
        <strong>{{ c.name }}</strong>
        <span v-if="open" class="small muted">{{ c.vibe }}</span>
        <template v-else-if="round && pick(c.id)">
          <span class="pod-pick">
            {{ pick(c.id)!.choice === null ? 'No answer' : `Picked ${letters[pick(c.id)!.choice!]}` }}
            <b>{{ right(c.id) ? `✓ +${round.points[c.id] ?? 0}` : '✗' }}</b>
          </span>
          <span class="pod-why">“{{ pick(c.id)!.reason }}”</span>
        </template>
        <span v-else class="small muted">{{ c.vibe }}</span>
      </div>
    </li>
    <li class="podium ov-surface you" :class="round && !open ? (round.your_choice === round.correct && !round.late ? 'right' : 'wrong') : ''">
      <CharacterPortrait look="player" :size="46" />
      <div class="pod-body">
        <strong>You</strong>
        <span v-if="open" class="small">{{ picked === null ? 'Choose an answer' : `Locked in: ${letters[picked]}` }}</span>
        <span v-else-if="round" class="pod-pick">
          {{ round.late ? 'Out of time' : round.your_choice === null ? 'No answer' : `Picked ${letters[round.your_choice]}` }}
          <b>{{ round.your_choice === round.correct && !round.late ? `✓ +${round.points.player ?? 0}` : '✗' }}</b>
        </span>
      </div>
    </li>
  </ul>
</template>

<style scoped>
.podiums { list-style: none; padding: 0; margin: 0; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0.45rem; }
.podium { display: flex; gap: 0.5rem; align-items: flex-start; padding: 0.5rem 0.6rem; border-radius: 14px; transition: box-shadow 0.3s, transform 0.3s; }
.podium.right { box-shadow: 0 0 0 2px var(--ov-good), 0 0 18px color-mix(in srgb, var(--ov-good) 50%, transparent); transform: translateY(-3px); }
.podium.wrong { box-shadow: 0 0 0 1px color-mix(in srgb, var(--ov-bad) 70%, transparent); }
.podium.you { border-color: #3ee6ff; }
.pod-body { display: flex; flex-direction: column; gap: 0.1rem; min-width: 0; font-size: 0.85rem; }
.pod-pick b { margin-left: 0.25rem; }
.right .pod-pick b { color: var(--ov-good); }
.wrong .pod-pick b { color: var(--ov-bad); }
.pod-why { font-size: 0.78rem; font-style: italic; opacity: 0.85; overflow-wrap: anywhere; }
@media (max-width: 900px) { .podiums { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (prefers-reduced-motion: reduce) { .podium { transition: none; } .podium.right { transform: none; } }
</style>
