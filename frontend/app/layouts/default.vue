<script setup lang="ts">
const session = useSession()
const route = useRoute()
const signingOut = ref(false)
// Game screens fill the window; the header's links move into the in-game menu (Esc).
const fullscreen = computed(() => !!route.meta.fullscreen)

async function signOut() {
  signingOut.value = true
  try {
    await session.logout()
  } finally {
    signingOut.value = false
  }
}
</script>

<template>
  <a class="skip sr-only" href="#main">Skip to content</a>
  <header v-if="!fullscreen" class="site-header">
    <div class="container row spread">
      <NuxtLink to="/" class="brand" aria-label="AI Arcade home">
        <span aria-hidden="true">▶</span> AI <span class="neon">ARCADE</span>
      </NuxtLink>
      <nav v-if="session.user.value" aria-label="Main" class="row nav">
        <NuxtLink to="/" :aria-current="route.path === '/' ? 'page' : undefined">Games</NuxtLink>
        <NuxtLink to="/account" :aria-current="route.path === '/account' ? 'page' : undefined" class="who">
          <span class="avatar" aria-hidden="true">{{ session.user.value.username.slice(0, 1).toUpperCase() }}</span>
          <span>
            <strong>{{ session.user.value.username }}</strong>
            <span class="mono small muted"> {{ session.user.value.game_id }}</span>
          </span>
        </NuxtLink>
        <button class="btn secondary small" type="button" :disabled="signingOut" @click="signOut">
          {{ signingOut ? 'Signing out…' : 'Sign out' }}
        </button>
      </nav>
    </div>
  </header>
  <main id="main" :class="fullscreen ? 'page-full' : 'container page'" tabindex="-1">
    <slot />
  </main>
  <GameMenu v-if="fullscreen && session.user.value" />
  <footer v-if="!fullscreen" class="container small muted footer">
    Scores come only from the game servers. Allergy checks are automatic and not a guarantee.
  </footer>
</template>

<style scoped>
.site-header {
  border-bottom: 1px solid var(--line);
  background: rgba(13, 11, 26, 0.85);
  backdrop-filter: blur(6px);
  position: sticky;
  top: 0;
  z-index: 10;
  padding: 0.65rem 0;
}
.brand { font-family: var(--mono); font-weight: 800; font-size: 1.15rem; color: var(--text); text-decoration: none; letter-spacing: 0.08em; }
.nav a { color: var(--text); text-decoration: none; font-weight: 600; }
.nav a[aria-current='page'] { color: var(--yellow); }
.who { display: inline-flex; gap: 0.5rem; align-items: center; }
.avatar {
  width: 2rem; height: 2rem; border-radius: 50%; display: grid; place-items: center; font-weight: 800;
  background: linear-gradient(135deg, var(--pink), var(--cyan)); color: #120a1f;
}
.skip:focus { position: static; width: auto; height: auto; clip: auto; margin: 0.5rem; }
.footer { padding: 1rem 0 2rem; border-top: 1px solid var(--line); }
@media (max-width: 560px) { .who .mono { display: none; } }
</style>
