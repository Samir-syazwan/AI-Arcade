// The Fridge Wars crew as characters. Everything a crew member "says" is built from the job the
// server returned (the pantry report, the recipe, the nutrition note, the critic's verdict) or is
// a plain statement of the job's current stage. No line claims work the server has not reported.
import type { KitchenJob } from '~/utils/types'

export type CrewId = 'inspector' | 'chef' | 'nutritionist' | 'critic'
export interface CrewMember { id: CrewId; name: string; title: string; look: string; stage: string; duty: string }

export const CREW: CrewMember[] = [
  { id: 'inspector', name: 'Inés Varga', title: 'Pantry Inspector', look: 'inspector', stage: 'inspecting', duty: 'I check that every item on the counter is real food and set aside anything you are allergic to.' },
  { id: 'chef', name: 'Chef Marco', title: 'Head Chef', look: 'chef', stage: 'cooking', duty: 'I write a recipe from what passes inspection. If the critic is unhappy, I get two more tries.' },
  { id: 'nutritionist', name: 'Dr. Lena Okafor', title: 'Nutritionist', look: 'nutritionist', stage: 'cooking', duty: 'I estimate the calories in each serving and add one healthy tip.' },
  { id: 'critic', name: 'Victor Sharpe', title: 'Food Critic', look: 'critic', stage: 'judging', duty: 'I taste only finished recipes and score them out of ten. Seven or more and the dish is served.' },
]

export type CrewState = 'idle' | 'waiting' | 'working' | 'done' | 'skipped'

const ACTIVE = new Set(['queued', 'running'])
const reached = (j: KitchenJob, stage: string) => j.events.some((e) => e.stage === stage) || j.stage === stage

export function lastAttempt(j: KitchenJob) {
  return j.attempts[j.attempts.length - 1] ?? null
}
export function lastJudged(j: KitchenJob) {
  return [...j.attempts].reverse().find((a) => a.verdict) ?? null
}

/** Whether the inspector's report is in: inspection has finished (a later stage was reached). */
export function inspected(j: KitchenJob) {
  return ['cooking', 'judging', 'served', 'refused'].some((s) => reached(j, s)) || j.status === 'served' || j.status === 'refused'
    || j.pantry.usable.length + j.pantry.rejected.length + j.pantry.set_aside.length > 0
}

export function crewState(j: KitchenJob | null, id: CrewId): CrewState {
  if (!j || j.status === 'new') return 'idle'
  const active = ACTIVE.has(j.status)
  if (id === 'inspector') return inspected(j) ? 'done' : active && j.stage === 'inspecting' ? 'working' : active ? 'waiting' : 'skipped'
  if (id === 'chef' || id === 'nutritionist') {
    if (active && j.stage === 'cooking') return 'working'
    if (j.attempts.length) return 'done'
    return active ? 'waiting' : 'skipped'
  }
  if (active && j.stage === 'judging') return 'working'
  if (lastJudged(j)) return 'done'
  return active ? 'waiting' : 'skipped'
}

/** The crew member's line for the dialogue box. */
export function crewLine(j: KitchenJob | null, m: CrewMember): string {
  const state = crewState(j, m.id)
  if (!j || state === 'idle') return m.duty
  if (state === 'working') {
    if (m.id === 'inspector') return `Checking your ${j.ingredients.length} item${j.ingredients.length === 1 ? '' : 's'} now…`
    if (m.id === 'chef') return j.attempt > 1 ? `Working on attempt ${j.attempt} of ${j.max_attempts}…` : 'At the stove, writing the recipe…'
    if (m.id === 'nutritionist') return 'Waiting for the chef\'s recipe to review it…'
    return `Tasting attempt ${j.attempt}…`
  }
  if (state === 'waiting') return m.id === 'inspector' ? 'Your order is in the queue.' : 'Not my turn yet.'
  if (state === 'skipped') {
    if (m.id === 'critic' && lastAttempt(j)?.allergy_hits.length) return 'The safety check stopped that recipe before it reached me. I never taste an unsafe dish.'
    return j.status === 'failed' ? 'The kitchen stopped before my step.' : 'Nothing reached me for this order.'
  }
  const p = j.pantry
  if (m.id === 'inspector') {
    const parts = [`Good to use: ${p.usable.length ? p.usable.join(', ') : 'nothing'}.`]
    if (p.rejected.length) parts.push(`Not food, left out: ${p.rejected.join(', ')}.`)
    if (p.set_aside.length) parts.push(`Set aside for your allergies: ${p.set_aside.map((s) => `${s.item} (${s.allergy})`).join(', ')}.`)
    return parts.join(' ')
  }
  const a = lastAttempt(j)!
  if (m.id === 'chef') return `Attempt ${a.attempt}: “${a.recipe.title}”. ${a.recipe.steps.length} steps, ${a.recipe.ingredients.length} ingredients.`
  if (m.id === 'nutritionist') return `About ${a.nutrition.calories_per_serving} kcal per serving. ${a.nutrition.tip}`
  const v = lastJudged(j)!
  const tail = v.decision === 'redo' ? ` To improve: ${v.verdict!.improvement}` : ''
  return `${v.verdict!.score}/10 for attempt ${v.attempt}. ${v.verdict!.comment}${tail}`
}

export const INGREDIENT_ICONS: Record<string, string> = {
  eggs: '🥚', egg: '🥚', rice: '🍚', spinach: '🥬', tomato: '🍅', cheese: '🧀', chicken: '🍗', onion: '🧅', garlic: '🧄',
  carrot: '🥕', mushroom: '🍄', pasta: '🍝', 'bell pepper': '🫑', milk: '🥛', tofu: '🍱', bread: '🍞', potato: '🥔',
  lime: '🍋', lemon: '🍋', fish: '🐟', shrimp: '🦐', beef: '🥩', apple: '🍎', banana: '🍌', corn: '🌽', peas: '🫛', butter: '🧈',
}
export const iconFor = (item: string) => INGREDIENT_ICONS[item] ?? INGREDIENT_ICONS[item.replace(/s$/, '')] ?? '🥫'
