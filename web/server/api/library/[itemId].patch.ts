import { getRouterParam } from 'h3'
import { getDb, now } from '../../utils/db'
import { requireUser } from '../../utils/auth'
import { body, oneOf, statuses } from '../../utils/validation'
import { resolveItemId } from '../../utils/catalog'

export default defineEventHandler(async (event) => {
  const userId = requireUser(event)
  const itemId = resolveItemId(getRouterParam(event, 'itemId')!)
  const input = await body<{ status?: unknown }>(event)
  const status = oneOf(input.status, statuses, 'status')
  getDb().prepare('UPDATE library SET status=?,updated_at=? WHERE user_id=? AND item_id=?').run(status, now(), userId, itemId)
  return { ok: true }
})
