import { getDb, now } from '../../utils/db'
import { requireUser } from '../../utils/auth'
import { body, itemId, oneOf, statuses } from '../../utils/validation'
import { resolveItemId } from '../../utils/catalog'

export default defineEventHandler(async (event) => {
  const userId = requireUser(event)
  const input = await body<{ itemId?: unknown, status?: unknown }>(event)
  const id = resolveItemId(itemId(input.itemId))
  const status = oneOf(input.status, statuses, 'status')
  const time = now()
  getDb().prepare('INSERT INTO library(user_id,item_id,status,added_at,updated_at) VALUES(?,?,?,?,?) ON CONFLICT(user_id,item_id) DO UPDATE SET status=excluded.status,updated_at=excluded.updated_at').run(userId, id, status, time, time)
  return { ok: true }
})
