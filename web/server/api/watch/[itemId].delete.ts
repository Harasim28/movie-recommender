import { getRouterParam } from 'h3'
import { getDb } from '../../utils/db'
import { requireUser } from '../../utils/auth'
import { resolveItemId } from '../../utils/catalog'

export default defineEventHandler((event) => {
  const itemId = getRouterParam(event, 'itemId') ? resolveItemId(getRouterParam(event, 'itemId')!) : null
  if (itemId) {
    const userId = requireUser(event)
    const db = getDb()
    db.prepare('DELETE FROM watch_events WHERE user_id=? AND item_id=?').run(userId, itemId)
    // Снятие галочки должно убирать и статус в библиотеке, иначе после
    // перезагрузки она снова «просмотрено».
    db.prepare('DELETE FROM library WHERE user_id=? AND item_id=? AND status=\'watched\'').run(userId, itemId)
  }
  return { ok: true }
})
