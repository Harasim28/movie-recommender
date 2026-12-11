import { getDb } from '../../utils/db'
import { requireUser } from '../../utils/auth'

export default defineEventHandler(event => ({
  items: getDb().prepare('SELECT item_id AS itemId, signal, created_at AS createdAt FROM feedback WHERE user_id = ? ORDER BY created_at DESC').all(requireUser(event))
}))
