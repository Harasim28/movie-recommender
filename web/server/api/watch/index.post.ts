import { getDb, now } from '../../utils/db'
import { requireUser } from '../../utils/auth'
import { body, itemId } from '../../utils/validation'
import { resolveItemId } from '../../utils/catalog'

export default defineEventHandler(async (event) => {
  const userId = requireUser(event)
  const input = await body<{ itemId?: unknown, source?: unknown }>(event)
  const id = resolveItemId(itemId(input.itemId))
  const source = typeof input.source === 'string' ? input.source.slice(0, 64) : null
  const time = now()
  const db = getDb()
  db.exec('BEGIN')
  try {
    db.prepare('INSERT INTO library(user_id,item_id,status,added_at,updated_at) VALUES(?,?,?,?,?) ON CONFLICT(user_id,item_id) DO UPDATE SET status=\'watched\',updated_at=excluded.updated_at').run(userId, id, 'watched', time, time)
    db.prepare('INSERT OR IGNORE INTO watch_events(user_id,item_id,source,watched_at) VALUES(?,?,?,?)').run(userId, id, source, time)
    db.exec('COMMIT')
  } catch {
    db.exec('ROLLBACK')
    throw createError({ statusCode: 500, data: { error: 'Database error' } })
  }
  return { ok: true }
})
