export interface AuthUser {
  id: number
  username: string
  createdAt: string
}

// Состояние сессии общее на приложение: шапка, профиль и карточки
// должны видеть один и тот же пользователь без повторных запросов.
export function useAuth() {
  const user = useState<AuthUser | null>('auth-user', () => null)
  const ready = useState<boolean>('auth-ready', () => false)
  const pending = useState<boolean>('auth-pending', () => false)

  async function loadMe(force = false) {
    if (ready.value && !force) return user.value
    pending.value = true
    try {
      const response = await $fetch<{ user: AuthUser }>('/api/auth/me')
      user.value = response.user
    } catch {
      user.value = null
    } finally {
      ready.value = true
      pending.value = false
    }
    return user.value
  }

  async function login(username: string, password: string) {
    const response = await $fetch<{ user: AuthUser }>('/api/auth/login', {
      method: 'POST',
      body: { username, password }
    })
    user.value = response.user
    ready.value = true
    return response.user
  }

  async function register(username: string, password: string) {
    const response = await $fetch<{ user: AuthUser }>('/api/auth/register', {
      method: 'POST',
      body: { username, password }
    })
    user.value = response.user
    ready.value = true
    return response.user
  }

  async function logout() {
    await $fetch('/api/auth/logout', { method: 'POST' }).catch(() => {})
    user.value = null
    ready.value = true
  }

  return { user, ready, pending, loadMe, login, register, logout }
}
