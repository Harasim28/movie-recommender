import { getRouterParam } from 'h3'
import { getDb } from '../../utils/db'
import { requireUser } from '../../utils/auth'

export default defineEventHandler((event) => {
  const itemId = getRouterParam(event, 'itemId')
  if (itemId) getDb().prepare('DELETE FROM watch_events WHERE user_id=? AND item_id=?').run(requireUser(event), itemId)
  return { ok: true }
})
