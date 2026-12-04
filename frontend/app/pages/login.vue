<script setup lang="ts">
import type { PasswordRules } from '~/utils/types'

useHead({ title: 'Sign in · AI Arcade' })
const session = useSession()
const mode = ref<'signin' | 'register'>('signin')
const rules = ref<PasswordRules | null>(null)
const resetEnabled = ref(true)
const call = useCall()

const email = ref('')
const password = ref('')
const username = ref('')
const again = ref('')
const rulesBox = ref<{ allOk: boolean } | null>(null)

const usernameOk = computed(() => /^[A-Za-z0-9_]{3,20}$/.test(username.value))
const canRegister = computed(
  () => email.value.trim() && usernameOk.value && rulesBox.value?.allOk && !call.busy.value,
)

onMounted(async () => {
  try {
    const cfg = await session.config()
    rules.value = cfg.rules
    resetEnabled.value = cfg.password_reset_enabled
  } catch {
    /* defaults are shown; the gateway checks the real rules on submit */
  }
})

function switchTo(next: 'signin' | 'register') {
  mode.value = next
  call.error.value = null
  password.value = ''
  again.value = ''
}

async function submit() {
  const done =
    mode.value === 'signin'
      ? await call.run(() => session.login(email.value, password.value).then(() => true))
      : await call.run(() => session.register(email.value, username.value, password.value, again.value).then(() => true))
  if (done) {
    password.value = ''
    again.value = ''
    await navigateTo('/')
  }
}
</script>

<template>
  <div class="auth">
    <div class="card intro">
      <h1>Insert coin <span class="neon">▶</span></h1>
      <p class="muted">Three AI games, one sign-in: a murder mystery, a kitchen battle and a quiz show.</p>
    </div>

    <div class="card">
      <div class="tabs" role="tablist" aria-label="Sign in or create an account">
        <button
          id="tab-signin" role="tab" type="button" :aria-selected="mode === 'signin'" aria-controls="auth-panel"
          :tabindex="mode === 'signin' ? 0 : -1" @click="switchTo('signin')"
        >Sign in</button>
        <button
          id="tab-register" role="tab" type="button" :aria-selected="mode === 'register'" aria-controls="auth-panel"
          :tabindex="mode === 'register' ? 0 : -1" @click="switchTo('register')"
        >Create account</button>
      </div>

      <div v-if="session.expired.value" class="notice warn" role="status">Your session ended. Please sign in again.</div>

      <form id="auth-panel" role="tabpanel" :aria-labelledby="mode === 'signin' ? 'tab-signin' : 'tab-register'" novalidate @submit.prevent="submit">
        <div class="field">
          <label for="email">Email</label>
          <input id="email" v-model="email" type="email" autocomplete="email" required maxlength="320" />
        </div>

        <div v-if="mode === 'register'" class="field">
          <label for="username">Username</label>
          <input
            id="username" v-model="username" type="text" autocomplete="username" required maxlength="20"
            :aria-invalid="username.length > 0 && !usernameOk" aria-describedby="username-hint"
          />
          <p id="username-hint" class="hint">3 to 20 letters, numbers or _. Shown on the leaderboards.</p>
        </div>

        <div class="field">
          <label for="password">Password</label>
          <input
            id="password" v-model="password" type="password" required maxlength="256"
            :autocomplete="mode === 'signin' ? 'current-password' : 'new-password'"
          />
        </div>

        <template v-if="mode === 'register'">
          <div class="field">
            <label for="again">Type the password again</label>
            <input id="again" v-model="again" type="password" autocomplete="new-password" required maxlength="256" />
          </div>
          <PasswordRules ref="rulesBox" :password="password" :again="again" :email="email" :username="username" :rules="rules" />
        </template>

        <ErrorNotice :error="call.error.value" />

        <div class="row spread">
          <button
            class="btn" type="submit"
            :disabled="mode === 'signin' ? !email || !password || call.busy.value : !canRegister"
          >
            <span v-if="call.busy.value" class="spinner" aria-hidden="true" />
            {{ mode === 'signin' ? 'Sign in' : 'Create account' }}
          </button>
          <NuxtLink v-if="mode === 'signin' && resetEnabled" to="/forgot-password" class="small">Forgot password?</NuxtLink>
          <span v-else-if="mode === 'signin'" class="small muted">Password reset is off</span>
        </div>
      </form>
    </div>
  </div>
</template>

<style scoped>
.auth { max-width: 460px; margin: 2rem auto; display: grid; gap: 1rem; }
.intro { text-align: center; }
.tabs { display: flex; gap: 0.25rem; margin-bottom: 1rem; background: #0f0c22; padding: 0.25rem; border-radius: 12px; }
.tabs button {
  flex: 1; font: inherit; font-weight: 700; color: var(--muted); background: none; border: 0;
  padding: 0.55rem; border-radius: 9px; cursor: pointer;
}
.tabs button[aria-selected='true'] { background: var(--panel-2); color: var(--text); box-shadow: 0 0 0 1px var(--line); }
</style>
