import { getQuery } from 'h3'
import { resolveItemId } from '../utils/catalog'

// Витринные карточки живут под cat:<id>, сервер хранит ml:<id>.
// Даём клиенту канонический ключ, чтобы лайк/просмотрено не пропадали.
export default defineEventHandler((event) => {
  const raw = String(getQuery(event).ids ?? '').trim()
  const ids = raw ? raw.split(',').map(s => s.trim()).filter(Boolean).slice(0, 100) : []
  const map: Record<string, string> = {}
  for (const id of ids) map[id] = resolveItemId(id)
  return map
})
