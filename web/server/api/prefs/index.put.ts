import { getDb, now } from '../../utils/db'
import { requireUser } from '../../utils/auth'
import { body, error } from '../../utils/validation'
import { resolveItemId } from '../../utils/catalog'

type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue }

function normalize(value: unknown): JsonValue {
  if (Array.isArray(value)) return value.map(normalize)
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([key, child]) => [key, /itemid|item_id/i.test(key) && typeof child === 'string' ? resolveItemId(child) : normalize(child)]))
  return value as JsonValue
}

export default defineEventHandler(async (event) => {
  const userId = requireUser(event)
  const input = await body<unknown>(event)
  const normalized = normalize(input)
  const json = JSON.stringify(normalized)
  if (Buffer.byteLength(json, 'utf8') > 32768) error('Preferences are too large')
  getDb().prepare('INSERT INTO prefs(user_id,json,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET json=excluded.json,updated_at=excluded.updated_at').run(userId, json, now())
  return { json: normalized }
})
