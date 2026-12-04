// Route guard for the player's comfort: signed-out visitors go to /login.
// The gateway refuses every game call without a valid session anyway.
const PUBLIC = new Set(['/login', '/forgot-password', '/reset-password'])

export default defineNuxtRouteMiddleware(async (to) => {
  const session = useSession()
  if (!session.loaded.value) await session.load()

  if (PUBLIC.has(to.path)) {
    if (session.user.value && to.path === '/login') return navigateTo('/')
    return
  }
  if (!session.user.value) return navigateTo('/login')
})
