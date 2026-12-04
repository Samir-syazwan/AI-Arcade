<script setup lang="ts">
// The in-game menu on full-screen pages: what the site header offers elsewhere (player, account,
// sign out) plus leaderboards and the way back to the arcade. Esc opens it; Esc closes it again
// (native <dialog> behaviour). It never opens on top of another dialog, such as "Are you sure?".
import { GAMES, type GameName } from '~/utils/types'

const session = useSession()
const route = useRoute()
const menu = useGameMenu()
const dlg = ref<HTMLDialogElement | null>(null)
const signingOut = ref(false)
const games: GameName[] = ['mystery', 'kitchen', 'quiz']

watch(menu.open, (open) => {
  const d = dlg.value
  if (!d) return
  if (open && !d.open) d.showModal()
  if (!open && d.open) d.close()
})

function onKey(e: KeyboardEvent) {
  if (e.key !== 'Escape' || e.defaultPrevented) return
  if (dlg.value?.open) return // the dialog closes itself
  if (document.querySelector('dialog[open], [data-esc-owner]')) return // another dialog or game overlay is in charge of Esc
  e.preventDefault()
  menu.show()
}
onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey)
  menu.hide()
})
// Leaving the page through a menu link closes the menu.
watch(() => route.fullPath, () => menu.hide())

async function signOut() {
  signingOut.value = true
  try {
    await session.logout()
  } finally {
    signingOut.value = false
    menu.hide()
  }
}
</script>

<template>
  <dialog ref="dlg" class="game-menu" aria-labelledby="menu-h" @close="menu.hide()" @click.self="menu.hide()">
    <div class="menu-body">
      <div class="row spread">
        <h2 id="menu-h">⏸ Menu</h2>
        <span class="small muted"><kbd>Esc</kbd> to close</span>
      </div>
      <div v-if="session.user.value" class="who">
        <span class="avatar" aria-hidden="true">{{ session.user.value.username.slice(0, 1).toUpperCase() }}</span>
        <span>
          <strong>{{ session.user.value.username }}</strong><br />
          <span class="mono small muted">{{ session.user.value.game_id }}</span>
        </span>
      </div>
      <button class="btn" type="button" autofocus @click="menu.hide()">▶ Resume</button>
      <NuxtLink v-if="route.path !== '/'" to="/" class="btn secondary">🕹 Back to the arcade</NuxtLink>
      <h3 class="small muted">Leaderboards</h3>
      <div class="boards">
        <NuxtLink v-for="g in games" :key="g" :to="`/games/${g}/leaderboard`" class="btn secondary small">
          {{ GAMES[g].icon }} {{ GAMES[g].title }}
        </NuxtLink>
      </div>
      <h3 class="small muted">Settings</h3>
      <NuxtLink to="/account" class="btn secondary">⚙ Account settings</NuxtLink>
      <button class="btn secondary" type="button" :disabled="signingOut" @click="signOut">
        {{ signingOut ? 'Signing out…' : '🚪 Sign out' }}
      </button>
    </div>
  </dialog>
</template>

<style scoped>
.game-menu {
  border: 1px solid rgba(255, 255, 255, 0.16); border-radius: 18px; padding: 0; width: min(420px, 100% - 2rem);
  background: rgba(14, 11, 30, 0.94); color: var(--text); box-shadow: 0 24px 80px rgba(0, 0, 0, 0.6);
}
.game-menu::backdrop { background: rgba(4, 3, 12, 0.6); backdrop-filter: blur(4px); }
.menu-body { display: flex; flex-direction: column; gap: 0.6rem; padding: 1.3rem; }
.menu-body h2 { margin: 0; }
.menu-body h3 { margin: 0.5rem 0 0; text-transform: uppercase; letter-spacing: 0.06em; }
.menu-body .btn { justify-content: center; text-align: center; }
.who { display: flex; gap: 0.6rem; align-items: center; padding: 0.6rem; border-radius: 12px; background: rgba(255, 255, 255, 0.05); }
.avatar {
  width: 2.2rem; height: 2.2rem; border-radius: 50%; display: grid; place-items: center; font-weight: 800;
  background: linear-gradient(135deg, var(--pink), var(--cyan)); color: #120a1f;
}
.boards { display: grid; gap: 0.4rem; }
kbd { font-family: var(--mono); border: 1px solid var(--line); border-radius: 6px; padding: 0 0.35rem; }
</style>
