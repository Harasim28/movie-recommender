import { getDb } from '../../utils/db'
import { requireUser } from '../../utils/auth'

export default defineEventHandler(event => ({ items: getDb().prepare('SELECT item_id AS itemId, status, added_at AS addedAt, updated_at AS updatedAt FROM library WHERE user_id = ? ORDER BY updated_at DESC').all(requireUser(event)) }))
