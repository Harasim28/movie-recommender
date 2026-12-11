import { getDb } from '../../utils/db'
import { publicUser, requireUser } from '../../utils/auth'

export default defineEventHandler((event) => {
  const userId = requireUser(event)
  const row = getDb().prepare('SELECT id, username, created_at FROM users WHERE id = ?').get(userId) as { id: number, username: string, created_at: string }
  return { user: publicUser(row) }
})
