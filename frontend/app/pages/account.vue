<script setup lang="ts">
import type { PasswordRules, Player } from '~/utils/types'

useHead({ title: 'Your account · AI Arcade' })
const session = useSession()
const user = computed(() => session.user.value)
const rules = ref<PasswordRules | null>(null)
onMounted(async () => {
  try {
    rules.value = (await session.config()).rules
  } catch {
    /* defaults shown */
  }
})

// ---- username ----
const newName = ref('')
const namePassword = ref('')
const nameCall = useCall()
const nameDone = ref(false)
async function changeName() {
  nameDone.value = false
  const data = await nameCall.run(() =>
    api<{ user: Player }>('me/username', { body: { current_password: namePassword.value, username: newName.value } }),
  )
  if (data) {
    session.user.value = data.user
    newName.value = ''
    namePassword.value = ''
    nameDone.value = true
  }
}

// ---- password ----
const current = ref('')
const next = ref('')
const nextAgain = ref('')
const rulesBox = ref<{ allOk: boolean } | null>(null)
const pwCall = useCall()
async function changePassword() {
  const ok = await pwCall.run(() =>
    api('me/password', { body: { current_password: current.value, new_password: next.value, new_password_again: nextAgain.value } }),
  )
  if (ok) {
    // Changing the password signs out every session, this one too.
    current.value = next.value = nextAgain.value = ''
    session.user.value = null
    session.expired.value = false
    await navigateTo('/login')
  }
}

// ---- sign out everywhere ----
const askEverywhere = ref(false)
const everywhereBusy = ref(false)
async function signOutEverywhere() {
  everywhereBusy.value = true
  try {
    await session.logout(true)
  } finally {
    everywhereBusy.value = false
    askEverywhere.value = false
  }
}

// ---- delete ----
const askDelete = ref(false)
const deletePassword = ref('')
const delCall = useCall()
async function deleteAccount() {
  const ok = await delCall.run(() => api('me/delete', { body: { password: deletePassword.value } }))
  if (ok) {
    deletePassword.value = ''
    askDelete.value = false
    session.user.value = null
    clearGameIds()
    await navigateTo('/login')
  }
}
</script>

<template>
  <div v-if="user" class="stack">
    <div class="row spread">
      <h1>Your account</h1>
      <NuxtLink to="/" class="btn secondary small">← Back to games</NuxtLink>
    </div>

    <section class="card" aria-labelledby="profile-h">
      <h2 id="profile-h">Profile</h2>
      <dl class="profile">
        <dt>Username</dt><dd>{{ user.username }}</dd>
        <dt>Game ID</dt><dd class="mono">{{ user.game_id }}</dd>
        <dt>Email</dt><dd>{{ user.email }} <span class="small muted">(never shown to other players)</span></dd>
        <dt>Joined</dt><dd>{{ new Date(user.created_at).toLocaleDateString() }}</dd>
      </dl>
    </section>

    <div class="grid grid-3">
      <section class="card" aria-labelledby="name-h">
        <h2 id="name-h">Change username</h2>
        <form novalidate @submit.prevent="changeName">
          <div class="field">
            <label for="new-name">New username</label>
            <input id="new-name" v-model="newName" type="text" autocomplete="username" maxlength="20" required />
            <p class="hint">3 to 20 letters, numbers or _.</p>
          </div>
          <div class="field">
            <label for="name-pw">Current password</label>
            <input id="name-pw" v-model="namePassword" type="password" autocomplete="current-password" required />
          </div>
          <ErrorNotice :error="nameCall.error.value" />
          <p v-if="nameDone" class="notice ok" role="status">Username changed.</p>
          <button class="btn" type="submit" :disabled="!newName || !namePassword || nameCall.busy.value">Save username</button>
        </form>
      </section>

      <section class="card" aria-labelledby="pw-h">
        <h2 id="pw-h">Change password</h2>
        <form novalidate @submit.prevent="changePassword">
          <div class="field">
            <label for="cur-pw">Current password</label>
            <input id="cur-pw" v-model="current" type="password" autocomplete="current-password" required />
          </div>
          <div class="field">
            <label for="new-pw">New password</label>
            <input id="new-pw" v-model="next" type="password" autocomplete="new-password" required maxlength="256" />
          </div>
          <div class="field">
            <label for="new-pw2">Type it again</label>
            <input id="new-pw2" v-model="nextAgain" type="password" autocomplete="new-password" required maxlength="256" />
          </div>
          <PasswordRules ref="rulesBox" :password="next" :again="nextAgain" :email="user.email" :username="user.username" :rules="rules" />
          <p class="hint">Saving signs you out on every device, including this one.</p>
          <ErrorNotice :error="pwCall.error.value" />
          <button class="btn" type="submit" :disabled="!current || !rulesBox?.allOk || pwCall.busy.value">Save password</button>
        </form>
      </section>

      <section class="card" aria-labelledby="danger-h">
        <h2 id="danger-h">Sessions and data</h2>
        <p class="small muted">Lost a device? Sign out everywhere ends every session at once.</p>
        <button class="btn secondary" type="button" @click="askEverywhere = true">Sign out everywhere</button>
        <hr class="sep" />
        <p class="small muted">Deleting your account removes your profile and your results from every leaderboard. It cannot be undone.</p>
        <button class="btn danger" type="button" @click="askDelete = true">Delete account…</button>
      </section>
    </div>

    <ConfirmDialog
      :open="askEverywhere" title="Sign out everywhere?" confirm-label="Sign out everywhere" :busy="everywhereBusy"
      @cancel="askEverywhere = false" @confirm="signOutEverywhere"
    >
      <p>Every device signed in to your account, including this one, will be signed out.</p>
    </ConfirmDialog>

    <ConfirmDialog
      :open="askDelete" title="Delete your account?" confirm-label="Delete for good" danger :busy="delCall.busy.value"
      @cancel="askDelete = false; deletePassword = ''; delCall.error.value = null" @confirm="deleteAccount"
    >
      <p>This removes your account and all your leaderboard results. It cannot be undone.</p>
      <div class="field">
        <label for="del-pw">Your password</label>
        <input id="del-pw" v-model="deletePassword" type="password" autocomplete="current-password" required />
      </div>
      <ErrorNotice :error="delCall.error.value" />
    </ConfirmDialog>
  </div>
</template>

<style scoped>
.profile { display: grid; grid-template-columns: max-content 1fr; gap: 0.4rem 1rem; margin: 0; }
.profile dt { color: var(--muted); }
.profile dd { margin: 0; }
.sep { border: 0; border-top: 1px solid var(--line); margin: 1rem 0; }
</style>
