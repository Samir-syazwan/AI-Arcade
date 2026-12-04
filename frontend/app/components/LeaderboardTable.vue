<script setup lang="ts">
// One game's board: top 10 (username + Game ID only) and the player's own rank.
import { GAMES, type GameName } from '~/utils/types'

const props = defineProps<{ game: GameName; compact?: boolean }>()
const { board, call, load } = useLeaderboard(props.game)
const SCORE: Record<GameName, string> = { mystery: 'Solved', kitchen: 'Points', quiz: 'Points' }
const RULE: Record<GameName, string> = {
  mystery: 'Most cases solved, then fewest questions used.',
  kitchen: 'Highest total critic score for served dishes, then fewest redos.',
  quiz: 'Most total points, then most games finished.',
}
onMounted(load)
defineExpose({ load })
</script>

<template>
  <section class="card" :aria-labelledby="`board-${game}`">
    <div class="row spread">
      <h2 :id="`board-${game}`">{{ compact ? 'Leaderboard' : `${GAMES[game].title} leaderboard` }}</h2>
      <button class="btn secondary small" type="button" :disabled="call.busy.value" @click="load">Refresh</button>
    </div>
    <p class="small muted">{{ RULE[game] }}</p>
    <BusyNote :busy="call.busy.value && !board" label="Loading the board…" />
    <ErrorNotice :error="call.error.value" />
    <template v-if="board">
      <div v-if="!board.entries.length" class="empty">No finished games yet. Be the first on the board!</div>
      <table v-else>
        <caption class="sr-only">Top players for {{ GAMES[game].title }}</caption>
        <thead>
          <tr>
            <th scope="col">#</th>
            <th scope="col">Player</th>
            <th v-if="!compact" scope="col">Game ID</th>
            <th scope="col" class="num">{{ SCORE[game] }}</th>
            <th scope="col" class="num">Games</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="e in board.entries" :key="e.game_id" :class="{ you: e.you }">
            <td class="mono">{{ e.rank }}</td>
            <td>{{ e.username }}<span v-if="e.you" class="pill yellow" style="margin-left: 0.4rem">you</span></td>
            <td v-if="!compact" class="mono small">{{ e.game_id }}</td>
            <td class="num mono">{{ e.score }}</td>
            <td class="num mono">{{ e.games }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="board.you && !board.entries.some((e) => e.you)" class="notice small">
        Your rank: <strong>#{{ board.you.rank }}</strong> of {{ board.players }} with {{ board.you.score }}
        ({{ board.you.games }} game{{ board.you.games === 1 ? '' : 's' }}).
      </p>
      <p v-else-if="!board.you" class="small muted">Finish a game to get on this board.</p>
    </template>
  </section>
</template>
