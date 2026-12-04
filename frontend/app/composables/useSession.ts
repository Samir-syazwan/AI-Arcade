// The signed-in player, as the gateway reports it. The token itself is in an HttpOnly cookie
// the page cannot read; this holds only the public profile.
import type { Player, PasswordRules } from '~/utils/types'

export function useSession() {
  const user = useState<Player | null>('player', () => null)
  const loaded = useState<boolean>('player-loaded', () => false)
  const expired = useState<boolean>('session-expired', () => false)

  async function load(): Promise<Player | null> {
    try {
      user.value = (await api<{ user: Player }>('me')).user
    } catch {
      user.value = null
    }
    loaded.value = true
    return user.value
  }

  async function login(email: string, password: string) {
    user.value = (await api<{ user: Player }>('auth/login', { body: { email, password } })).user
    expired.value = false
  }

  async function register(email: string, username: string, password: string, passwordAgain: string) {
    user.value = (
      await api<{ user: Player }>('auth/register', {
        body: { email, username, password, password_again: passwordAgain },
      })
    ).user
    expired.value = false
  }

  async function logout(everywhere = false) {
    try {
      await api(everywhere ? 'auth/logout-all' : 'auth/logout', { body: {} })
    } finally {
      user.value = null
      clearGameIds()
      await navigateTo('/login')
    }
  }

  async function config(): Promise<{ password_reset_enabled: boolean; rules: PasswordRules }> {
    return api('auth/config')
  }

  return { user, loaded, expired, load, login, register, logout, config }
}

/** Remembered game IDs (not secret: they only work with this player's session). */
export function gameKey(game: string) {
  return `arcade:${game}`
}

export function clearGameIds() {
  if (import.meta.client) for (const g of ['mystery', 'kitchen', 'quiz']) sessionStorage.removeItem(gameKey(g))
}
