<script setup lang="ts">
// The emailed link is /reset-password#token=... The token is in the fragment, which browsers never
// send to a server or put in a Referer. We read it once and remove it from the address bar.
import type { PasswordRules } from '~/utils/types'

useHead({ title: 'Choose a new password · AI Arcade' })
const session = useSession()
const token = ref('')
const password = ref('')
const again = ref('')
const rules = ref<PasswordRules | null>(null)
const rulesBox = ref<{ allOk: boolean } | null>(null)
const done = ref(false)
const call = useCall()

onMounted(async () => {
  const match = /(?:^|&)token=([^&]+)/.exec(window.location.hash.slice(1))
  if (match?.[1]) token.value = decodeURIComponent(match[1])
  history.replaceState(null, '', window.location.pathname)
  try {
    rules.value = (await session.config()).rules
  } catch {
    /* defaults shown */
  }
})

async function submit() {
  const ok = await call.run(() =>
    api('auth/reset', { body: { token: token.value, password: password.value, password_again: again.value } }),
  )
  if (ok) {
    done.value = true
    password.value = ''
    again.value = ''
    token.value = ''
    session.user.value = null // every session was signed out by the reset
  }
}
</script>

<template>
  <div class="card narrow">
    <h1>Choose a new password</h1>
    <div v-if="done" class="notice ok" role="status">
      Password changed. You were signed out everywhere: <NuxtLink to="/login">sign in</NuxtLink> with the new password.
    </div>
    <div v-else-if="!token" class="notice error" role="alert">
      This link is missing its code. Open the link from your email again, or
      <NuxtLink to="/forgot-password">ask for a new one</NuxtLink>.
    </div>
    <form v-else novalidate @submit.prevent="submit">
      <div class="field">
        <label for="password">New password</label>
        <input id="password" v-model="password" type="password" autocomplete="new-password" required maxlength="256" />
      </div>
      <div class="field">
        <label for="again">Type it again</label>
        <input id="again" v-model="again" type="password" autocomplete="new-password" required maxlength="256" />
      </div>
      <PasswordRules ref="rulesBox" :password="password" :again="again" :rules="rules" />
      <ErrorNotice :error="call.error.value" />
      <button class="btn" type="submit" :disabled="!rulesBox?.allOk || call.busy.value">
        <span v-if="call.busy.value" class="spinner" aria-hidden="true" /> Save new password
      </button>
      <p v-if="call.error.value?.code === 'bad_reset_token'" class="small">
        <NuxtLink to="/forgot-password">Ask for a new link</NuxtLink>
      </p>
    </form>
  </div>
</template>

<style scoped>
.narrow { max-width: 460px; margin: 2rem auto; }
</style>
