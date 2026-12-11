import { getDb } from '../../utils/db'
import { requireUser } from '../../utils/auth'

export default defineEventHandler((event) => {
  const row = getDb().prepare('SELECT json FROM prefs WHERE user_id=?').get(requireUser(event)) as { json: string } | undefined
  return { json: row ? JSON.parse(row.json) : {} }
})
