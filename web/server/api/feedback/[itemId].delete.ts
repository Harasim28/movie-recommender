import { getQuery, getRouterParam } from 'h3'
import { getDb } from '../../utils/db'
import { requireUser } from '../../utils/auth'
import { oneOf, signals } from '../../utils/validation'

export default defineEventHandler((event) => {
  const signal = oneOf(getQuery(event).signal, signals, 'signal')
  const itemId = getRouterParam(event, 'itemId')
  if (itemId) getDb().prepare('DELETE FROM feedback WHERE user_id=? AND item_id=? AND signal=?').run(requireUser(event), itemId, signal)
  return { ok: true }
})
