import { getQuery } from 'h3'
import { getDb } from '../../utils/db'
import { requireUser } from '../../utils/auth'

export default defineEventHandler((event) => {
  const raw = Number(getQuery(event).limit ?? 50)
  const limit = Number.isFinite(raw) ? Math.min(100, Math.max(1, Math.trunc(raw))) : 50
  return { items: getDb().prepare('SELECT item_id AS itemId, source, watched_at AS watchedAt FROM watch_events WHERE user_id=? ORDER BY watched_at DESC LIMIT ?').all(requireUser(event), limit) }
})
