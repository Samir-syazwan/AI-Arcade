<script setup lang="ts">
// The lobby: a full-screen 3D arcade hall with a cabinet per game. Hovering a cabinet lights it
// from above and shows what the game is; clicking it opens the game. Esc opens the menu (account,
// leaderboards, sign out). A list of plain links stays for keyboards and screen readers: focusing
// one lights its cabinet too.
import { GAMES, type GameName } from '~/utils/types'
import type { Lobby } from '~/three/lobby'

useHead({ title: 'Pick a game · AI Arcade' })
definePageMeta({ fullscreen: true })
const session = useSession()
const order: GameName[] = ['mystery', 'kitchen', 'quiz']

let lobby: Lobby | null = null
async function onReady(el: HTMLElement) {
  const { createLobby } = await import('~/three/lobby')
  lobby = createLobby(
    el,
    order.map((id) => ({ id, title: GAMES[id].title, tagline: GAMES[id].tagline, rules: GAMES[id].rules })),
    async (p) => {
      if (p.kind !== 'cabinet') return
      await lobby?.focus(p.id)
      await navigateTo(`/games/${p.id}`)
    },
  )
}
onBeforeUnmount(() => lobby?.dispose())
</script>

<template>
  <GameStage label="The arcade hall: one cabinet per game" theme="lobby" @ready="onReady">
    <div class="hud-top">
      <div>
        <p class="hud-title">Pick a game, <span class="neon">{{ session.user.value?.username }}</span></p>
        <p class="small hud-sub hud-pass">Point at a cabinet to see the game, click to play · <kbd>Esc</kbd> menu</p>
      </div>
    </div>
    <nav class="sr-only" aria-label="Games">
      <ul>
        <li v-for="g in order" :key="g">
          <NuxtLink :to="`/games/${g}`" @focus="lobby?.hover(g)" @blur="lobby?.hover(null)">
            Play {{ GAMES[g].title }}: {{ GAMES[g].tagline }} {{ GAMES[g].rules }}
          </NuxtLink>
        </li>
      </ul>
    </nav>
  </GameStage>
</template>

<style scoped>
.hud-sub { margin: 0.25rem 0 0; color: #d6d0f0; text-shadow: 0 1px 6px rgba(0, 0, 0, 0.9); }
kbd { font-family: var(--mono); border: 1px solid rgba(255, 255, 255, 0.3); border-radius: 6px; padding: 0 0.3rem; }
</style>
