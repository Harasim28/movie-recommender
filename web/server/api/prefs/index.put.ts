import { getDb, now } from '../../utils/db'
import { requireUser } from '../../utils/auth'
import { body, error } from '../../utils/validation'

export default defineEventHandler(async (event) => {
  const userId = requireUser(event)
  const input = await body<unknown>(event)
  const json = JSON.stringify(input)
  if (Buffer.byteLength(json, 'utf8') > 32768) error('Preferences are too large')
  getDb().prepare('INSERT INTO prefs(user_id,json,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET json=excluded.json,updated_at=excluded.updated_at').run(userId, json, now())
  return { json: input }
})
