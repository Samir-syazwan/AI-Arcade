<script setup lang="ts">
useHead({ title: 'Forgot password · AI Arcade' })
const email = ref('')
const sent = ref('')
const call = useCall()

async function submit() {
  const data = await call.run(() => api<{ message: string }>('auth/forgot', { body: { email: email.value } }))
  // Always the same answer, whether or not the email has an account.
  if (data) sent.value = data.message ?? 'If that email has an account, a link is on its way.'
}
</script>

<template>
  <div class="card narrow">
    <h1>Forgot password</h1>
    <p class="muted">Type your email. If it has an account, we send a link to choose a new password (valid for 30 minutes).</p>
    <div v-if="sent" class="notice ok" role="status">{{ sent }}</div>
    <form v-else novalidate @submit.prevent="submit">
      <div class="field">
        <label for="email">Email</label>
        <input id="email" v-model="email" type="email" autocomplete="email" required maxlength="320" />
      </div>
      <ErrorNotice :error="call.error.value" />
      <button class="btn" type="submit" :disabled="!email || call.busy.value">
        <span v-if="call.busy.value" class="spinner" aria-hidden="true" /> Send the link
      </button>
    </form>
    <p class="small" style="margin-top: 1rem"><NuxtLink to="/login">Back to sign in</NuxtLink></p>
  </div>
</template>

<style scoped>
.narrow { max-width: 460px; margin: 2rem auto; }
</style>
