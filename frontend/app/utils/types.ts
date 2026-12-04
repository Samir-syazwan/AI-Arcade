// Shapes the gateway and game services send. Results and scores are only ever displayed, never computed here.

export interface Player {
  id: string
  email: string
  username: string
  game_id: string
  role: string
  created_at: string
}

export interface PasswordRules {
  min_length: number
  max_length: number
  not_email_or_username: boolean
  not_common: boolean
  username_pattern: string
}

export type GameName = 'mystery' | 'kitchen' | 'quiz'

export const GAMES: Record<GameName, { title: string; tagline: string; rules: string; icon: string }> = {
  mystery: {
    title: 'Midnight Mansion',
    tagline: 'A detective case that remembers everything.',
    rules: 'Question suspects, search rooms and read the case files. You get 12 questions and one accusation.',
    icon: '🕯️',
  },
  kitchen: {
    title: 'Fridge Wars',
    tagline: 'An AI kitchen crew cooks your leftovers.',
    rules: 'List your leftovers and allergies. The chef cooks, the critic scores; 7 or more and the dish is served.',
    icon: '🍳',
  },
  quiz: {
    title: 'Quiz Showdown',
    tagline: 'Beat three AI contestants to the answer.',
    rules: 'Five rounds, four options, 30 seconds each. 10 points for every right answer.',
    icon: '🎤',
  },
}

export interface BoardEntry {
  rank: number
  username: string
  game_id: string
  score: number
  games: number
  you?: boolean
}

export interface Board {
  game: GameName
  entries: BoardEntry[]
  you: BoardEntry | null
  players: number
}

export interface GameResult {
  game_ref: string
  outcome: string
  points: number
  effort: number
}

// ---- Midnight Mansion ----
export interface MysteryHistory {
  type: 'question' | 'answer' | 'search' | 'files' | 'note' | 'verdict'
  text: string
  suspect?: string
  room?: string
  query?: string
  clues?: string[]
  sources?: string[]
  correct?: boolean
}

export interface MysteryClue {
  id: string
  text: string
  room: string
}

export interface MysteryGame {
  id: string
  title: string
  intro: string
  suspects: { id: string; name: string; role: string; bio: string }[]
  rooms: { id: string; name: string; searched: boolean }[]
  weapons: { id: string; name: string }[]
  clues_found: MysteryClue[]
  history: MysteryHistory[]
  questions_used: number
  questions_left: number
  status: 'playing' | 'won' | 'lost'
  pending_confirmation: { question: string; suspect: string; weapon: string } | null
  verdict: string | null
  result?: GameResult
}

// ---- Fridge Wars ----
export interface Recipe {
  title: string
  ingredients: string[]
  steps: string[]
}

export interface KitchenAttempt {
  attempt: number
  recipe: Recipe
  nutrition: { calories_per_serving: number; tip: string }
  allergy_hits: string[]
  verdict: { score: number; comment: string; improvement: string } | null
  decision: string
}

export interface KitchenJob {
  id: string
  status: 'new' | 'queued' | 'running' | 'served' | 'refused' | 'failed'
  stage: string
  attempt: number
  max_attempts: number
  pass_score: number
  ingredients: string[]
  allergies: string[]
  pantry: { usable: string[]; rejected: string[]; set_aside: { item: string; allergy: string }[] }
  attempts: KitchenAttempt[]
  dish: { recipe: Recipe; nutrition: KitchenAttempt['nutrition']; verdict: NonNullable<KitchenAttempt['verdict']> } | null
  reason: string | null
  error: string | null
  events: { stage: string; at: number }[]
  notice: string
  result?: GameResult
}

// ---- Quiz Showdown ----
export interface QuizPick {
  choice: number | null
  reason: string
}

export interface QuizRound {
  round: number
  question: string
  options: string[]
  correct: number
  your_choice: number | null
  late: boolean
  contestants: Record<string, QuizPick>
  points: Record<string, number>
  host: string
}

export interface QuizGame {
  id: string
  topic: string
  status: 'playing' | 'finished'
  round: number
  rounds: number
  points_per_answer: number
  answer_seconds: number
  scores: Record<string, number>
  history: QuizRound[]
  current: { round: number; question: string; options: string[]; host: string; seconds_left: number } | null
  notice?: string
  last_round?: QuizRound
  result?: GameResult
}
