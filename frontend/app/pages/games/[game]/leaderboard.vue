<script setup lang="ts">
import { GAMES, type GameName } from '~/utils/types'

definePageMeta({
  validate: (route) => ['mystery', 'kitchen', 'quiz'].includes(String(route.params.game)),
})
const route = useRoute()
const game = computed(() => route.params.game as GameName)
useHead(() => ({ title: `${GAMES[game.value].title} leaderboard · AI Arcade` }))
</script>

<template>
  <div class="stack">
    <div class="row spread">
      <h1>{{ GAMES[game].icon }} {{ GAMES[game].title }}</h1>
      <div class="row">
        <NuxtLink :to="`/games/${game}`" class="btn small">Play</NuxtLink>
        <NuxtLink to="/" class="btn secondary small">← Back to games</NuxtLink>
      </div>
    </div>
    <LeaderboardTable :key="game" :game="game" />
  </div>
</template>
