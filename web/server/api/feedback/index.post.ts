import { getDb, now } from '../../utils/db'
import { requireUser } from '../../utils/auth'
import { body, itemId, oneOf, signals } from '../../utils/validation'
import { resolveItemId } from '../../utils/catalog'

export default defineEventHandler(async (event) => {
  const userId = requireUser(event)
  const input = await body<{ itemId?: unknown, signal?: unknown }>(event)
  const id = resolveItemId(itemId(input.itemId))
  const signal = oneOf(input.signal, signals, 'signal')
  getDb().prepare('INSERT OR IGNORE INTO feedback(user_id,item_id,signal,created_at) VALUES(?,?,?,?)').run(userId, id, signal, now())
  return { ok: true }
})
