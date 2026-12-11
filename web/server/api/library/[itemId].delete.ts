import { getRouterParam } from 'h3'
import { getDb } from '../../utils/db'
import { requireUser } from '../../utils/auth'

export default defineEventHandler((event) => {
  const userId = requireUser(event)
  const itemId = getRouterParam(event, 'itemId')
  if (!itemId) return { ok: true }
  getDb().prepare('DELETE FROM library WHERE user_id=? AND item_id=?').run(userId, itemId)
  return { ok: true }
})
